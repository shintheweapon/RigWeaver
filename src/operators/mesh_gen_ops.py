"""
Operator: Generate a low-poly surface mesh from selected pose bones.

Intended for cloth / softbody simulation setups. No vertex groups or
weights are created — the mesh is plain geometry that follows the bone
positions at the moment of generation.

Single chain → flat quad-strip ribbon (width = mesh_ribbon_width).
Multiple chains → connected cross-section surface with graduated dropout
for chains of unequal length.
"""
from __future__ import annotations

import math
from types import SimpleNamespace

from mathutils import Matrix, Vector

import bmesh
import bpy
from bpy.app.handlers import persistent
from bpy.types import Operator

from .. import links

try:
    import gpu
    from gpu_extras.batch import batch_for_shader
    _GPU_AVAILABLE = True
except ImportError:
    _GPU_AVAILABLE = False

try:
    import numpy as _np
    _NUMPY_AVAILABLE = True
except ImportError:
    _np = None
    _NUMPY_AVAILABLE = False

_PREVIEW_OBJ_NAME = "~RW_PREVIEW"
_PREVIEW_COLLECTION_NAME = "_RW_Preview"
_last_geometry_error: str = ""   # set by _tree_surface_mesh; read by callers


def _get_or_create_preview_collection(context) -> "bpy.types.Collection":
    """Return the dedicated preview collection, creating it if needed."""
    coll = bpy.data.collections.get(_PREVIEW_COLLECTION_NAME)
    if coll is None:
        coll = bpy.data.collections.new(_PREVIEW_COLLECTION_NAME)
    if _PREVIEW_COLLECTION_NAME not in context.scene.collection.children:
        context.scene.collection.children.link(coll)
    return coll


def _discard_preview() -> None:
    """Remove the preview object and its dedicated collection if present."""
    obj = bpy.data.objects.get(_PREVIEW_OBJ_NAME)
    if obj is not None:
        mesh = obj.data
        bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.meshes.remove(mesh)
    coll = bpy.data.collections.get(_PREVIEW_COLLECTION_NAME)
    if coll is not None and len(coll.objects) == 0:
        bpy.data.collections.remove(coll)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _build_chains(selected: set) -> list[list]:
    """
    Decompose the selected pose-bone set into chains.

    A chain is a maximal path of selected bones where every bone except the
    last has exactly one selected child.  A bone is a chain start when:
      - its parent is not in the selected set  (root of selection), OR
      - its parent has more than one selected child  (branch point)
    """
    chain_starts = [
        b for b in selected
        if (b.parent not in selected)
        or (sum(1 for c in b.parent.children if c in selected) > 1)
    ]

    chains: list[list] = []
    for start in chain_starts:
        chain: list = []
        cur = start
        visited: set = set()
        while cur in selected and cur not in visited:
            visited.add(cur)
            chain.append(cur)
            sel_children = [c for c in cur.children if c in selected]
            cur = sel_children[0] if len(sel_children) == 1 else None
        if chain:
            chains.append(chain)

    return chains


def _world_chains(chains: list[list], matrix_world: Matrix) -> list[list]:
    """
    Copy pose-bone chains into world space, at the bones' rest positions.

    Rest positions are in armature space; the generated mesh sits at the
    world origin, so every position the geometry code reads is moved into
    world space here. The rest pose is used whatever the current pose is, so
    the proxy matches what the Armature modifier deforms from.

    Parameters
    ----------
    chains : list of list of bpy.types.PoseBone
        Chains from ``_build_chains``.
    matrix_world : mathutils.Matrix
        The armature object's world matrix.

    Returns
    -------
    list of list of types.SimpleNamespace
        The same chains, each bone with ``name``, ``parent``, ``head``,
        ``tail`` (world rest positions) and ``x_axis`` (unit world direction
        of the bone's rest X axis).
    """
    rotation = matrix_world.to_3x3()
    return [
        [
            SimpleNamespace(
                name=pb.name,
                parent=pb.parent,
                head=matrix_world @ pb.bone.head_local,
                tail=matrix_world @ pb.bone.tail_local,
                x_axis=(rotation @ pb.bone.matrix_local.col[0].xyz).normalized(),
            )
            for pb in chain
        ]
        for chain in chains
    ]


def _sort_chains(chains: list[list], parent_bone) -> list[list]:
    """
    Order chains by physical adjacency using a nearest-neighbour walk.

    Starting from the chain whose root is furthest from the centroid of all
    roots (a stable extreme-end seed), each step picks the closest unvisited
    chain by 3D distance between first-bone tails.  This is robust to wide
    arcs, partial circles, and any arrangement where atan2 seam detection
    fails.

    parent_bone is accepted for API compatibility but is no longer used.
    """
    if len(chains) <= 1:
        return chains

    roots = [Vector(c[0].tail) for c in chains]
    centroid = sum(roots, Vector()) / len(roots)

    # Seed from the chain whose root is most distant from the centroid so the
    # walk always starts at a natural edge of the arrangement.
    start = max(range(len(chains)), key=lambda i: (roots[i] - centroid).length)

    remaining = list(range(len(chains)))
    remaining.remove(start)
    ordered = [chains[start]]
    last_root = roots[start]

    while remaining:
        nearest = min(remaining, key=lambda i: (roots[i] - last_root).length)
        ordered.append(chains[nearest])
        last_root = roots[nearest]
        remaining.remove(nearest)

    return ordered


def _split_into_strips(chains: list[list], gap_factor: float) -> list[list[list]]:
    """
    Split a sorted chain list into strips wherever the gap between consecutive
    chain roots exceeds gap_factor * median inter-chain distance.
    Returns a list of strips (each strip is a list of chains).
    """
    if len(chains) <= 1:
        return [chains]

    roots = [Vector(c[0].tail) for c in chains]
    dists = [(roots[i + 1] - roots[i]).length for i in range(len(chains) - 1)]
    median_dist = sorted(dists)[len(dists) // 2]
    threshold = gap_factor * median_dist

    strips, current = [], [chains[0]]
    for i, d in enumerate(dists):
        if d > threshold:
            strips.append(current)
            current = [chains[i + 1]]
        else:
            current.append(chains[i + 1])
    strips.append(current)
    return strips


def _distance_to_segment(pos: Vector, head: Vector, tail: Vector) -> float:
    """Shortest distance from pos to the line segment head→tail."""
    seg = tail - head
    seg_len_sq = seg.length_squared
    if seg_len_sq < 1e-10:
        return (pos - head).length
    fac = max(0.0, min(1.0, (pos - head).dot(seg) / seg_len_sq))
    return (pos - (head + seg * fac)).length


def _assign_bone_vertex_groups(
    mesh_obj: "bpy.types.Object",
    verts: list[Vector],
    chains: list[list],
    envelope_factor: float = 1.5,
) -> None:
    """
    Create one vertex group per bone and assign envelope-style weights.

    Each bone's radius = bone_length × envelope_factor.
    Falloff: w = (1 - (d/r)²)², reaching exactly zero at the envelope boundary.
    Vertices outside all envelopes fall back to the nearest bone (weight 1.0).
    Weights are normalised to sum to 1.0 per vertex.
    """
    all_bones = [bone for chain in chains for bone in chain]

    vgs = []
    # Pre-convert bone positions to Vectors and compute lengths once (O(B) not O(V*B))
    bone_data: list[tuple[Vector, Vector, float]] = []
    for bone in all_bones:
        vg = (mesh_obj.vertex_groups.get(bone.name)
              or mesh_obj.vertex_groups.new(name=bone.name))
        vgs.append(vg)
        head = Vector(bone.head)
        tail = Vector(bone.tail)
        bone_data.append((head, tail, (tail - head).length))

    for vi, pos in enumerate(verts):
        weights = []
        for head, tail, bone_len in bone_data:
            d = _distance_to_segment(pos, head, tail)
            r = max(bone_len * envelope_factor, 1e-6)
            t = d / r
            weights.append(0.0 if t >= 1.0 else (1.0 - t * t) ** 2)

        total = sum(weights)
        if total < 1e-6:
            # Vertex outside all envelopes → assign fully to nearest bone
            nearest = min(range(len(bone_data)),
                          key=lambda i: _distance_to_segment(
                              pos, bone_data[i][0], bone_data[i][1]))
            vgs[nearest].add([vi], 1.0, 'REPLACE')
        else:
            for vg, w in zip(vgs, weights):
                weight = w / total
                if weight > 0.001:
                    vg.add([vi], weight, 'REPLACE')


def _catmull_rom_point(
    p0: Vector, p1: Vector, p2: Vector, p3: Vector, t: float
) -> Vector:
    """Evaluate a Catmull-Rom spline at t ∈ [0, 1] between p1 and p2."""
    t2 = t * t
    t3 = t2 * t
    return 0.5 * (
        (2.0 * p1)
        + (-p0 + p2) * t
        + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2
        + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3
    )


def _cr_col(
    all_levels: "list[list[Vector]]",
    N: int,
    global_t: float,
    depth: int,
    use_loop: bool,
) -> "list[Vector]":
    """
    Sample the global Catmull-Rom spline through all chain columns at global_t.

    Chain i is at integer parameter i. For a loop the chain index wraps
    modulo N. For an open surface the segment is clamped to the first or last
    pair of chains, so a global_t past either end extrapolates along the end
    segment; the control point past each end is the end chain mirrored
    through its neighbour (2 * end - neighbour).

    Parameters
    ----------
    all_levels : list of list of mathutils.Vector
        Row positions of each chain, in chain order.
    N : int
        Number of chains, at least 2.
    global_t : float
        Spline parameter; may be fractional (e.g. i + 0.5 for the midpoint
        between chains i and i+1) or outside [0, N - 1] for an open surface.
    depth : int
        Number of rows to sample.
    use_loop : bool
        Treat the chains as a closed loop.

    Returns
    -------
    list of mathutils.Vector
        One position per row.
    """
    s = int(math.floor(global_t))
    if use_loop:
        lt = global_t - s

        def point(k: int, d: int) -> Vector:
            return _pos(all_levels[k % N], d)
    else:
        s = max(0, min(s, N - 2))
        lt = global_t - s

        def point(k: int, d: int) -> Vector:
            if k < 0:
                return 2.0 * _pos(all_levels[0], d) - _pos(all_levels[1], d)
            if k > N - 1:
                return 2.0 * _pos(all_levels[N - 1], d) - _pos(all_levels[N - 2], d)
            return _pos(all_levels[k], d)
    return [
        _catmull_rom_point(
            point(s - 1, d),
            point(s, d),
            point(s + 1, d),
            point(s + 2, d),
            lt,
        )
        for d in range(depth)
    ]


def _solve_nc_spline_M(
    pts_np: "_np.ndarray",
    use_loop: bool,
) -> "_np.ndarray":
    """Solve for the second derivatives M of the natural cubic spline.

    pts_np: (N, 3) array of chain positions at a single row depth.
    use_loop: True → periodic (cyclic) boundary conditions for a closed cage;
              False → natural end conditions (M[0] = M[N-1] = 0).

    Returns M: (N, 3) second derivatives at each knot (uniform h=1 parameterisation).
    """
    N = len(pts_np)
    if use_loop:
        # Cyclic tridiagonal N×N: diagonal=4, off-diagonals=1 (including corners)
        b = 6.0 * (
            _np.roll(pts_np, -1, axis=0)
            - 2.0 * pts_np
            + _np.roll(pts_np,  1, axis=0)
        )
        A = 4.0 * _np.eye(N)
        for k in range(N):
            A[k, (k + 1) % N] += 1.0
            A[k, (k - 1) % N] += 1.0
        return _np.linalg.solve(A, b)
    else:
        if N <= 2:
            return _np.zeros((N, 3))
        # Interior tridiagonal (N-2)×(N-2); M[0]=M[N-1]=0
        b = 6.0 * (pts_np[2:] - 2.0 * pts_np[1:-1] + pts_np[:-2])
        n = N - 2
        A = 4.0 * _np.eye(n)
        for k in range(n - 1):
            A[k, k + 1] = A[k + 1, k] = 1.0
        M = _np.zeros((N, 3))
        M[1:-1] = _np.linalg.solve(A, b)
        return M


def _nc_eval(
    global_t: float,
    pts_np: "_np.ndarray",
    M_np: "_np.ndarray",
    use_loop: bool,
) -> "_np.ndarray":
    """
    Evaluate the natural cubic spline at global_t.

    For a loop, indices wrap modulo N. For an open surface the nearest end
    segment is used, and the position along it is taken after clamping, so a
    global_t past either end extrapolates along that segment (outer panel
    boundaries).

    Parameters
    ----------
    global_t : float
        Spline parameter; chain i is at i.
    pts_np : numpy.ndarray
        (N, 3) chain positions at one row depth.
    M_np : numpy.ndarray
        (N, 3) second derivatives from ``_solve_nc_spline_M``.
    use_loop : bool
        Treat the chains as a closed loop.

    Returns
    -------
    numpy.ndarray
        The (3,) position.
    """
    N = len(pts_np)
    s = int(math.floor(global_t))
    lt = global_t - s
    if use_loop:
        s = s % N
        p0, p1 = pts_np[s], pts_np[(s + 1) % N]
        m0, m1 = M_np[s],   M_np[(s + 1) % N]
    else:
        s = max(0, min(s, N - 2))
        lt = global_t - s
        p0, p1 = pts_np[s], pts_np[s + 1]
        m0, m1 = M_np[s],   M_np[s + 1]
    b = (p1 - p0) - (2.0 * m0 + m1) / 6.0
    c = m0 / 2.0
    d = (m1 - m0) / 6.0
    return p0 + b * lt + c * lt * lt + d * lt * lt * lt


def _natural_cubic_levels(
    base_levels: list[Vector],
    subdivisions: int,
) -> list[Vector]:
    """Sample an open natural cubic spline through base_levels.

    The spline is evaluated across each consecutive base-level pair with
    `subdivisions` samples per segment, preserving the same output length as
    the existing linear and Catmull-Rom paths in `_chain_levels()`.
    """
    if subdivisions <= 1 or len(base_levels) <= 1:
        return base_levels

    pts_np = _np.array([list(pos) for pos in base_levels], dtype=float)
    M_np = _solve_nc_spline_M(pts_np, use_loop=False)

    result = [base_levels[0]]
    for i in range(len(base_levels) - 1):
        for s in range(1, subdivisions + 1):
            result.append(
                Vector(_nc_eval(i + s / subdivisions,
                       pts_np, M_np, use_loop=False))
            )
    return result


def _chain_levels(
    chain: list,
    subdivisions: int = 1,
    row_interp: str = 'LINEAR',
) -> list[Vector]:
    """
    Return world-space row positions for the cross-section mesh.

    With subdivisions=1: N+2 levels for N bones — one extension before the
    first bone, one midpoint per bone, one extension after the last.
    With subdivisions>1: each segment is split into that many parts using the
    chosen row_interp method (LINEAR, CATMULL_ROM, or NATURAL_CUBIC).
    Note: all methods collapse to the same base levels when subdivisions=1.
    """
    v_first = Vector(chain[0].tail) - Vector(chain[0].head)
    v_last = Vector(chain[-1].tail) - Vector(chain[-1].head)
    ext_top = Vector(chain[0].head) - v_first * 0.5
    ext_bottom = Vector(chain[-1].tail) + v_last * 0.5
    midpoints = [(Vector(b.head) + Vector(b.tail)) * 0.5 for b in chain]
    base_levels = [ext_top] + midpoints + [ext_bottom]

    if subdivisions <= 1:
        return base_levels

    if row_interp == 'NATURAL_CUBIC':
        return _natural_cubic_levels(base_levels, subdivisions)

    result = [base_levels[0]]
    n = len(base_levels)

    if row_interp == 'CATMULL_ROM':
        for i in range(n - 1):
            p0 = base_levels[max(i - 1, 0)]
            p1 = base_levels[i]
            p2 = base_levels[i + 1]
            p3 = base_levels[min(i + 2, n - 1)]
            for s in range(1, subdivisions + 1):
                result.append(_catmull_rom_point(
                    p0, p1, p2, p3, s / subdivisions))
    else:  # LINEAR
        for i in range(n - 1):
            a, b = base_levels[i], base_levels[i + 1]
            for s in range(1, subdivisions + 1):
                result.append(a.lerp(b, s / subdivisions))

    return result


def _mesh_numpy_requirement_message(props, chains_count: int | None = None) -> str | None:
    """Return a user-facing NumPy requirement message for mesh generation.

    Natural cubic interpolation is only relevant for multi-chain surface modes.
    Single-chain ribbon generation and INDIVIDUAL mode do not need NumPy for
    interpolation, even if a natural-cubic enum item is currently selected.
    """
    if props.mesh_mode == 'TREE':
        return "RigWeaver: TREE mode requires NumPy — not available in this Blender build."

    if props.mesh_mode not in ('SURFACE', 'SURFACE_LOOP', 'SURFACE_SPLIT'):
        return None

    if chains_count is not None and chains_count <= 1:
        return None

    if (
        props.mesh_row_interpolation == 'NATURAL_CUBIC'
        or props.mesh_lateral_interpolation == 'NATURAL_CUBIC'
    ):
        return (
            "RigWeaver: Natural Cubic interpolation requires NumPy — "
            "not available in this Blender build."
        )

    return None


def _width_axis(bone, roll: float) -> Vector:
    """
    Return the direction a ribbon's width runs across one bone.

    Parameters
    ----------
    bone : types.SimpleNamespace
        A bone from ``_world_chains``.
    roll : float
        Angle in radians to turn the bone's X axis around the bone. A positive
        angle turns it the same way as a positive bone Roll.

    Returns
    -------
    mathutils.Vector
        The bone's X axis turned by ``roll``.
    """
    x_axis = Vector(bone.x_axis)
    if roll == 0.0:
        return x_axis
    direction = (Vector(bone.tail) - Vector(bone.head)).normalized()
    return Matrix.Rotation(roll, 3, direction) @ x_axis


def _ribbon_from_chain(
    chain: list,
    width: float,
    subdivisions: int,
    vert_list: list[Vector],
    face_list: list[tuple[int, ...]],
    uv_list: list[tuple[float, float]] | None = None,
    roll: float = 0.0,
    extend_start: float = 0.0,
    extend_end: float = 0.0,
    columns: int = 1,
) -> None:
    """
    Build a flat quad-strip ribbon along a single bone chain.

    Vertices are offset ±half the width along each bone's X axis (world
    space), turned around the bone by ``roll``. Both directions are
    perpendicular to the bone. An extension continues the first bone back
    past its head, or the last bone on past its tail, with the same number
    of rows as a bone. ``columns`` splits the width into that many quads.

    Parameters
    ----------
    chain : list of types.SimpleNamespace
        Bones from ``_world_chains``, root first.
    width : float
        Ribbon width.
    subdivisions : int
        Rows each bone segment is split into.
    vert_list : list of mathutils.Vector
        Receives the vertices: columns + 1 per cross section, right to left.
    face_list : list of tuple of int
        Receives the faces, as indices into ``vert_list``.
    uv_list : list of tuple of float, optional
        Receives one (u, v) per vertex.
    roll : float, optional
        Angle in radians to turn the ribbon around its bones (Ribbon Roll).
    extend_start : float, optional
        Distance to extend the ribbon before the first bone's head (Extend
        Start).
    extend_end : float, optional
        Distance to extend the ribbon past the last bone's tail (Extend End).
    columns : int, optional
        Quads across the ribbon's width (Ribbon Columns).
    """
    half = width / 2.0
    base = len(vert_list)

    cross_sections: list[tuple[Vector, Vector]] = []
    first = chain[0]
    if extend_start > 0.0:
        head_pos = Vector(first.head)
        direction = (Vector(first.tail) - head_pos).normalized()
        start_pos = head_pos - direction * extend_start
        x_axis = _width_axis(first, roll)
        for s in range(subdivisions):
            cross_sections.append(
                (start_pos.lerp(head_pos, s / subdivisions), x_axis))
    for bone in chain:
        head_pos = Vector(bone.head)
        tail_pos = Vector(bone.tail)
        x_axis = _width_axis(bone, roll)
        for s in range(subdivisions):
            t = s / subdivisions
            cross_sections.append((head_pos.lerp(tail_pos, t), x_axis))
    last = chain[-1]
    tail_pos = Vector(last.tail)
    x_axis = _width_axis(last, roll)
    cross_sections.append((tail_pos, x_axis))
    if extend_end > 0.0:
        direction = (tail_pos - Vector(last.head)).normalized()
        end_pos = tail_pos + direction * extend_end
        for s in range(1, subdivisions + 1):
            cross_sections.append(
                (tail_pos.lerp(end_pos, s / subdivisions), x_axis))

    n_sections = len(cross_sections)
    for idx, (pos, x_axis) in enumerate(cross_sections):
        v = idx / max(n_sections - 1, 1)
        # Right edge (u = 1) first, across to the left edge (u = 0)
        for c in range(columns + 1):
            vert_list.append(pos + x_axis * (half * (1.0 - 2.0 * c / columns)))
            if uv_list is not None:
                uv_list.append((1.0 - c / columns, v))

    k = columns + 1
    for i in range(n_sections - 1):
        for c in range(columns):
            face_list.append((
                base + i * k + c,
                base + (i + 1) * k + c,
                base + (i + 1) * k + c + 1,
                base + i * k + c + 1,
            ))


def _pos(levels: list[Vector], d: int) -> Vector:
    """Return levels[d], clamping to the last entry when d is out of range."""
    return levels[d] if d < len(levels) else levels[-1]


def _interpolate_levels(
    levels_A: list[Vector],
    levels_B: list[Vector],
    resolution: int,
) -> list[list[Vector]]:
    """Return (resolution - 1) intermediate level-lists linearly interpolated
    between levels_A and levels_B.  resolution=1 returns [].

    When one list is shorter, its last position is reused for missing depths
    so that dropout tapering is preserved in interpolated columns.
    """
    if resolution <= 1:
        return []
    max_depth = max(len(levels_A), len(levels_B))
    return [
        [_pos(levels_A, d).lerp(_pos(levels_B, d), step / resolution)
         for d in range(max_depth)]
        for step in range(1, resolution)
    ]


def _fill_columns(
    all_columns: list[list[Vector]],
    real_len_left: int,
    real_len_right: int,
    vert_list: list[Vector],
    face_list: list[tuple[int, ...]],
    uv_list: list[tuple[float, float]] | None = None,
    close_loop: bool = False,
) -> None:
    """
    Build vertices and faces for a sequence of level-columns.

    Adjacent columns of different lengths are joined by a triangle where the
    shorter one ends (graduated dropout).

    Parameters
    ----------
    all_columns : list of list of mathutils.Vector
        Ordered level-position lists, one per column.
    real_len_left, real_len_right : int
        Bone counts of the two bounding real chains (not used).
    vert_list : list of mathutils.Vector
        Receives the vertices, one per column position.
    face_list : list of tuple of int
        Receives the faces, as indices into ``vert_list``.
    uv_list : list of tuple of float, optional
        Receives one (u, v) per vertex: u runs across the columns and v down
        the longest column.
    close_loop : bool, optional
        Also join the last column back to the first. u then runs from 0 at the
        first column to (n - 1) / n at the last, and the closing faces need
        ``_assign_uvs(..., wrap_u=True)``.
    """
    n_cols = len(all_columns)
    max_depth = max(len(c) for c in all_columns)

    # Build local vertex map: (col_idx, depth) → index in vert_list
    col_vert_map: dict[tuple[int, int], int] = {}
    for ci, col in enumerate(all_columns):
        u = ci / n_cols if close_loop else ci / max(n_cols - 1, 1)
        for d, pos in enumerate(col):
            col_vert_map[(ci, d)] = len(vert_list)
            vert_list.append(pos)
            if uv_list is not None:
                uv_list.append((u, d / max(max_depth - 1, 1)))

    for ci in range(n_cols if close_loop else n_cols - 1):
        nxt = (ci + 1) % n_cols
        len_left = len(all_columns[ci])
        len_right = len(all_columns[nxt])

        for d in range(max_depth):
            l_curr = d <= len_left - 1
            r_curr = d <= len_right - 1
            l_next = (d + 1) <= len_left - 1
            r_next = (d + 1) <= len_right - 1

            if not l_curr or not r_curr:
                continue

            if l_next and r_next:
                face_list.append((
                    col_vert_map[(ci, d)],
                    col_vert_map[(ci, d + 1)],
                    col_vert_map[(nxt, d + 1)],
                    col_vert_map[(nxt, d)],
                ))
            elif l_next:
                face_list.append((
                    col_vert_map[(ci, d)],
                    col_vert_map[(ci, d + 1)],
                    col_vert_map[(nxt, d)],
                ))
            elif r_next:
                face_list.append((
                    col_vert_map[(ci, d)],
                    col_vert_map[(nxt, d + 1)],
                    col_vert_map[(nxt, d)],
                ))


def _cross_section_mesh(
    chains: list[list],
    close_loop: bool,
    resolution: int,
    vert_list: list[Vector],
    face_list: list[tuple[int, ...]],
    subdivisions: int = 1,
    uv_list: list[tuple[float, float]] | None = None,
    row_interp: str = 'LINEAR',
    lateral_interp: str = 'LINEAR',
    lateral_cr_strength: float = 1.0,
) -> None:
    """
    Build a connected cross-section mesh from multiple chains of any length.

    Each chain owns one panel centred on itself.  Panel boundaries are at the
    midpoint between the chain and each neighbour; outer boundaries are
    extrapolated by the same half-step outward.  This gives N panels for N
    chains (vs N-1 in an edge-aligned scheme) and each bone runs through the
    centre of its panel — matching the single-chain ribbon behaviour.

    Adjacent panels share their boundary vertices, so the strip is one piece.

    Parameters
    ----------
    chains : list of list
        Bone chains, sorted by adjacency; each bone has ``head`` and ``tail``.
    close_loop : bool
        Connect the last chain back to the first (cylindrical surfaces). Takes
        effect with 3 or more chains.
    resolution : int
        Quad columns per panel in the lateral direction.
    vert_list : list of mathutils.Vector
        Receives the vertices.
    face_list : list of tuple of int
        Receives the faces, as indices into ``vert_list``.
    subdivisions : int, optional
        Row subdivisions per bone segment in the longitudinal direction.
    uv_list : list of tuple of float, optional
        Receives one (u, v) per vertex; see ``_fill_columns``.
    row_interp : str, optional
        Interpolation along each chain: 'LINEAR', 'CATMULL_ROM' or
        'NATURAL_CUBIC'.
    lateral_interp : str, optional
        Interpolation across adjacent chains: 'LINEAR', 'CATMULL_ROM' or
        'NATURAL_CUBIC'.
    lateral_cr_strength : float, optional
        Blend factor for the smooth lateral modes (0 = linear, 1 = full spline).
    """
    N = len(chains)
    all_levels = [_chain_levels(c, subdivisions, row_interp) for c in chains]
    use_loop = close_loop and N >= 3

    def _mid_col(LA, LB, depth):
        """Midpoint column between two level-lists, truncated to `depth`."""
        return [(_pos(LA, d) + _pos(LB, d)) * 0.5 for d in range(depth)]

    def _extrap_col(L_inner, L_outer, depth):
        """Extrapolate half a step outward from L_inner away from L_outer."""
        return [_pos(L_inner, d) * 1.5 - _pos(L_outer, d) * 0.5
                for d in range(depth)]

    def _lin_boundary(i, side, depth):
        """Linear (midpoint / extrapolated) panel boundary for chain i."""
        if side == 'left':
            if use_loop:
                return _mid_col(all_levels[(i - 1) % N], all_levels[i], depth)
            return (_extrap_col(all_levels[0], all_levels[1], depth)
                    if i == 0
                    else _mid_col(all_levels[i - 1], all_levels[i], depth))
        else:  # 'right'
            if use_loop:
                return _mid_col(all_levels[i], all_levels[(i + 1) % N], depth)
            return (_extrap_col(all_levels[N - 1], all_levels[N - 2], depth)
                    if i == N - 1
                    else _mid_col(all_levels[i], all_levels[i + 1], depth))

    # Pre-solve natural cubic spline (once per _cross_section_mesh call, not per panel)
    nc_data: "list[tuple] | None" = None
    if lateral_interp == 'NATURAL_CUBIC':
        max_d = max(len(lv) for lv in all_levels)
        nc_data = []
        for d in range(max_d):
            pts = _np.array([list(_pos(all_levels[k], d))
                            for k in range(N)], dtype=float)
            nc_data.append((pts, _solve_nc_spline_M(pts, use_loop)))

    def _nc_col_at(global_t: float, depth: int) -> "list[Vector]":
        """Sample the pre-solved natural cubic spline at global_t for all row depths."""
        return [
            Vector(_nc_eval(global_t, nc_data[d][0], nc_data[d][1], use_loop))
            for d in range(depth)
        ]

    strip_columns: list[list[Vector]] = []
    for i in range(N):
        depth = len(all_levels[i])
        # exact chain position — always a vertex
        center_col = all_levels[i][:depth]

        if lateral_interp == 'CATMULL_ROM':
            # Model chain index as the global spline parameter (chain i → t=i).
            # Each panel spans t ∈ [i-0.5, i+0.5].  Sample the global Catmull-Rom
            # through all N chain columns at the correct parameter values so that
            # panel boundaries lie on the smooth spline, not on chord midpoints.
            sm_left = _cr_col(all_levels, N, i - 0.5,
                              depth, use_loop)
            sm_right = _cr_col(all_levels, N, i + 0.5,
                               depth, use_loop)
            sm_left_int = [_cr_col(all_levels, N, i - 0.5 + s / (2 * resolution), depth, use_loop)
                           for s in range(1, resolution)]
            sm_right_int = [_cr_col(all_levels, N, i + s / (2 * resolution),       depth, use_loop)
                            for s in range(1, resolution)]

        elif lateral_interp == 'NATURAL_CUBIC':
            # Same panel-parameter scheme as CATMULL_ROM, using the C2-continuous
            # natural cubic spline pre-solved above.  Chain i sits at t=i; panel
            # boundaries at t=i±0.5 lie on the smooth spline through all N chains.
            sm_left = _nc_col_at(i - 0.5,               depth)
            sm_right = _nc_col_at(i + 0.5,               depth)
            sm_left_int = [_nc_col_at(i - 0.5 + s / (2 * resolution), depth)
                           for s in range(1, resolution)]
            sm_right_int = [_nc_col_at(i + s / (2 * resolution),        depth)
                            for s in range(1, resolution)]

        if lateral_interp in ('CATMULL_ROM', 'NATURAL_CUBIC'):
            if lateral_cr_strength >= 1.0:
                left_col = sm_left
                right_col = sm_right
                left_interp = sm_left_int
                right_interp = sm_right_int
            else:
                # Blend smooth spline toward linear boundaries for partial strength
                lin_left = _lin_boundary(i, 'left',  depth)
                lin_right = _lin_boundary(i, 'right', depth)
                lin_li = _interpolate_levels(lin_left,  center_col, resolution)
                lin_ri = _interpolate_levels(center_col, lin_right, resolution)
                t_inv = 1.0 - lateral_cr_strength

                def _blend(sm, lin):
                    return [_pos(sm, d).lerp(_pos(lin, d), t_inv) for d in range(depth)]

                left_col = _blend(sm_left,  lin_left)
                right_col = _blend(sm_right, lin_right)
                left_interp = [_blend(c, l)
                               for c, l in zip(sm_left_int,  lin_li)]
                right_interp = [_blend(c, r)
                                for c, r in zip(sm_right_int, lin_ri)]

        else:  # LINEAR
            left_col = _lin_boundary(i, 'left',  depth)
            right_col = _lin_boundary(i, 'right', depth)
            left_interp = _interpolate_levels(
                left_col,   center_col, resolution)
            right_interp = _interpolate_levels(
                center_col, right_col,  resolution)

        # Panel i's left boundary holds the same positions as panel i-1's
        # right boundary; keep one column (the longer) so the panels share
        # vertices instead of leaving a seam.
        if strip_columns:
            if len(left_col) > len(strip_columns[-1]):
                strip_columns[-1] = left_col
        else:
            strip_columns.append(left_col)
        strip_columns += left_interp + [center_col] + right_interp + [right_col]

    if use_loop:
        # The last right boundary is the first left boundary
        closing = strip_columns.pop()
        if len(closing) > len(strip_columns[0]):
            strip_columns[0] = closing
    _fill_columns(strip_columns, len(chains[0]), len(chains[-1]),
                  vert_list, face_list, uv_list, close_loop=use_loop)


# ---------------------------------------------------------------------------
# Tree Surface helpers (Bowyer-Watson Delaunay + alpha-shape filter)
# ---------------------------------------------------------------------------

def _bowyer_watson(pts2d: list[tuple[float, float]]) -> list[tuple[int, int, int]]:
    """
    Incremental Bowyer-Watson Delaunay triangulation.
    Returns a list of (i, j, k) index triples into pts2d.
    """
    import math

    def _circumcircle(ax, ay, bx, by, cx, cy):
        D = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
        if abs(D) < 1e-10:
            return None
        ux = ((ax*ax + ay*ay)*(by - cy) + (bx*bx + by*by)
              * (cy - ay) + (cx*cx + cy*cy)*(ay - by)) / D
        uy = ((ax*ax + ay*ay)*(cx - bx) + (bx*bx + by*by)
              * (ax - cx) + (cx*cx + cy*cy)*(bx - ax)) / D
        r2 = (ax - ux)**2 + (ay - uy)**2
        return ux, uy, r2

    n = len(pts2d)
    if n < 3:
        return []

    xs = [p[0] for p in pts2d]
    ys = [p[1] for p in pts2d]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    dx = (max_x - min_x) or 1.0
    dy = (max_y - min_y) or 1.0
    delta = max(dx, dy) * 10.0
    mid_x = (min_x + max_x) / 2.0
    # Super-triangle vertex indices: n, n+1, n+2
    pts = list(pts2d) + [
        (mid_x - 20.0 * delta, min_y - delta),
        (mid_x,                max_y + 20.0 * delta),
        (mid_x + 20.0 * delta, min_y - delta),
    ]
    super_idx = {n, n + 1, n + 2}

    cc = _circumcircle(*pts[n], *pts[n + 1], *pts[n + 2])
    triangles: list[list] = [
        [n, n + 1, n + 2, cc[0], cc[1], cc[2]]] if cc else []

    for pi in range(n):
        px, py = pts[pi]
        bad = [t for t in triangles
               if t[5] is not None and (px - t[3])**2 + (py - t[4])**2 < t[5]]

        edge_count: dict[tuple[int, int], int] = {}
        for t in bad:
            for edge in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
                key = (min(edge), max(edge))
                edge_count[key] = edge_count.get(key, 0) + 1
        boundary = [e for e, cnt in edge_count.items() if cnt == 1]

        for t in bad:
            triangles.remove(t)

        for (ei, ej) in boundary:
            c = _circumcircle(*pts[ei], *pts[ej], px, py)
            if c is None:
                continue
            triangles.append([ei, ej, pi, c[0], c[1], c[2]])

    result = []
    for t in triangles:
        if super_idx & {t[0], t[1], t[2]}:
            continue
        i, j, k = t[0], t[1], t[2]
        ax, ay = pts[i]
        bx, by = pts[j]
        cx, cy = pts[k]
        # Signed area positive = CCW; swap i,j to enforce CCW winding
        if (bx - ax) * (cy - ay) - (by - ay) * (cx - ax) < 0:
            i, j = j, i
        result.append((i, j, k))
    return result


def _alpha_filter(
    pts2d: list[tuple[float, float]],
    triangles: list[tuple[int, int, int]],
    alpha: float,
) -> list[tuple[int, int, int]]:
    """Remove triangles whose circumradius exceeds alpha."""
    import math

    def _circumradius(ax, ay, bx, by, cx, cy) -> float:
        a = math.hypot(bx - cx, by - cy)
        b = math.hypot(ax - cx, ay - cy)
        c = math.hypot(ax - bx, ay - by)
        area2 = abs((bx - ax) * (cy - ay) - (cx - ax) * (by - ay))
        if area2 < 1e-10:
            return float('inf')
        return (a * b * c) / (2.0 * area2)

    return [(i, j, k) for (i, j, k) in triangles
            if _circumradius(*pts2d[i], *pts2d[j], *pts2d[k]) <= alpha]


def _tree_surface_mesh(
    chains: list[list],
    subdivisions: int,
    alpha_factor: float,
    vert_list: list[Vector],
    face_list: list[tuple[int, ...]],
    uv_list: list[tuple[float, float]] | None = None,
) -> None:
    """
    Sample-point Delaunay triangulation for irregular/branching chain layouts.

    1. Collect 3D level positions from all chains via _chain_levels.
    2. Project to 2D via PCA (NumPy SVD on centred points).
    3. Bowyer-Watson Delaunay on the 2D projection.
    4. Alpha-shape filter: remove triangles with circumradius >
       alpha_factor × median edge length.
    5. Emit to vert_list / face_list.
    """
    global _last_geometry_error
    _last_geometry_error = ""

    pts3d: list[Vector] = []
    for chain in chains:
        pts3d.extend(_chain_levels(chain, subdivisions))

    if len(pts3d) < 3:
        _last_geometry_error = (
            f"Tree mode needs at least 3 sample points "
            f"({len(pts3d)} found). Add more chains or increase Subdivisions."
        )
        return

    arr = _np.array([(v.x, v.y, v.z) for v in pts3d], dtype=float)
    centroid = arr.mean(axis=0)
    centered = arr - centroid
    _, _, Vt = _np.linalg.svd(centered, full_matrices=False)
    pts2d = [(float(row[0]), float(row[1])) for row in centered @ Vt[:2].T]

    tris = _bowyer_watson(pts2d)
    if not tris:
        _last_geometry_error = (
            "Tree mode triangulation produced no triangles. "
            "Sample points may be collinear or degenerate."
        )
        return

    edge_lengths = []
    for (i, j, k) in tris:
        for (a, b) in ((i, j), (j, k), (k, i)):
            dx = pts2d[a][0] - pts2d[b][0]
            dy = pts2d[a][1] - pts2d[b][1]
            edge_lengths.append(math.hypot(dx, dy))
    if not edge_lengths:
        _last_geometry_error = "Tree mode produced no valid edges (degenerate geometry)."
        return
    median_edge = sorted(edge_lengths)[len(edge_lengths) // 2]
    alpha = alpha_factor * median_edge

    tris = _alpha_filter(pts2d, tris, alpha)
    if not tris:
        _last_geometry_error = (
            f"Bridge Filter removed all triangles "
            f"(factor {alpha_factor:.2f}). Try a higher Bridge Filter value."
        )
        return

    if uv_list is not None:
        xs2 = [p[0] for p in pts2d]
        ys2 = [p[1] for p in pts2d]
        u_min, u_range = min(xs2), (max(xs2) - min(xs2)) or 1.0
        v_min, v_range = min(ys2), (max(ys2) - min(ys2)) or 1.0

    base = len(vert_list)
    for i, pt in enumerate(pts3d):
        vert_list.append(pt)
        if uv_list is not None:
            uv_list.append(((pts2d[i][0] - u_min) / u_range,
                            (pts2d[i][1] - v_min) / v_range))
    for (i, j, k) in tris:
        face_list.append((base + i, base + j, base + k))


# ---------------------------------------------------------------------------
# Triangulation helper
# ---------------------------------------------------------------------------

def _triangulate_faces(
    faces: list[tuple[int, ...]],
) -> list[tuple[int, ...]]:
    """Split every quad into two triangles; triangles pass through unchanged."""
    result: list[tuple[int, ...]] = []
    for f in faces:
        if len(f) == 4:
            a, b, c, d = f
            result.append((a, b, c))
            result.append((a, c, d))
        else:
            result.append(f)
    return result


# ---------------------------------------------------------------------------
# Object creation helper
# ---------------------------------------------------------------------------

def _create_mesh_object(
    name: str,
    verts: list[Vector],
    faces: list[tuple[int, ...]],
    source_obj,
    context,
) -> "bpy.types.Object":
    """
    Create a named mesh object from raw geometry and link it to the same
    collections as source_obj.  Blender auto-appends .001 / .002 etc. when
    the name is already taken, so no manual collision handling is needed.
    """
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([v.to_tuple() for v in verts], [], faces)
    mesh.validate(verbose=False)
    mesh.update()
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    for coll in source_obj.users_collection:
        coll.objects.link(obj)
    obj.matrix_world = Matrix.Identity(4)
    links.set_link(obj, links.PROXY_SOURCE, source_obj)
    return obj


def _assign_uvs(
    mesh_obj: "bpy.types.Object",
    uv_list: list[tuple[float, float]],
    wrap_u: bool = False,
) -> None:
    """
    Assign per-vertex UV coordinates to a newly created mesh object.

    Parameters
    ----------
    mesh_obj : bpy.types.Object
        The mesh object; a "UVMap" layer is added to its mesh.
    uv_list : list of tuple of float
        One (u, v) per vertex, by vertex index.
    wrap_u : bool, optional
        The mesh is a closed loop whose first column has u = 0. A face whose u
        values span more than 0.5 crosses that seam, so its corners with
        u < 0.5 get u + 1 and the face runs up to u = 1.
    """
    mesh = mesh_obj.data
    uv_layer = mesh.uv_layers.new(name="UVMap")
    for poly in mesh.polygons:
        loop_indices = range(poly.loop_start, poly.loop_start + poly.loop_total)
        uvs = [uv_list[mesh.loops[li].vertex_index] for li in loop_indices]
        us = [u for u, _ in uvs]
        if wrap_u and max(us) - min(us) > 0.5:
            uvs = [(u + 1.0 if u < 0.5 else u, v) for u, v in uvs]
        for li, uv in zip(loop_indices, uvs):
            uv_layer.data[li].uv = uv


# ---------------------------------------------------------------------------
# Operator
# ---------------------------------------------------------------------------

def _replace_mesh_data(
    obj: "bpy.types.Object",
    verts: list[Vector],
    faces: list[tuple[int, ...]],
) -> None:
    """
    Swap the geometry of an existing mesh object in-place, preserving the object.

    The new mesh keeps the old mesh's material slots and the object's vertex
    group names (in order, with their locks). The groups come back empty: the
    vertices are new, so old weights would land on the wrong vertices. Auto-Rig
    then refills the bone groups by name; other groups, such as a cloth pin
    group, stay for their modifiers and are repainted by hand.

    Parameters
    ----------
    obj : bpy.types.Object
        The proxy mesh object to update.
    verts : list of mathutils.Vector
        The new vertex positions.
    faces : list of tuple of int
        The new faces, as vertex indices.
    """
    old_mesh = obj.data
    groups = [(g.name, g.lock_weight) for g in obj.vertex_groups]
    new_mesh = bpy.data.meshes.new(old_mesh.name)
    new_mesh.from_pydata([v.to_tuple() for v in verts], [], faces)
    new_mesh.validate(verbose=False)
    new_mesh.update()
    bm = bmesh.new()
    bm.from_mesh(new_mesh)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(new_mesh)
    bm.free()
    for material in old_mesh.materials:
        new_mesh.materials.append(material)
    obj.data = new_mesh
    bpy.data.meshes.remove(old_mesh)
    obj.vertex_groups.clear()
    for name, locked in groups:
        obj.vertex_groups.new(name=name).lock_weight = locked


def _build_geometry(
    props,
    chains: list[list],
) -> "tuple[list, list, list | None, list] | None":
    """
    Run the mode-switch geometry generation for combined-object modes.
    Returns (verts, faces, uvs, chains_used), or None if no geometry produced.
    Triangulation is applied when props.mesh_triangulate is set.
    """
    mode = props.mesh_mode
    all_verts: list[Vector] = []
    all_faces: list[tuple[int, ...]] = []
    all_uvs: "list[tuple[float, float]] | None" = (
        [] if props.mesh_generate_uvs else None
    )
    chains_used: list[list] = []

    if mode == 'INDIVIDUAL':
        for chain in chains:
            _ribbon_from_chain(chain, props.mesh_ribbon_width,
                               props.mesh_bone_subdivisions,
                               all_verts, all_faces, all_uvs,
                               roll=props.mesh_ribbon_roll,
                               extend_start=props.mesh_ribbon_extend_start,
                               extend_end=props.mesh_ribbon_extend_end,
                               columns=props.mesh_ribbon_columns)
        chains_used.extend(chains)

    elif mode in ('SURFACE', 'SURFACE_LOOP', 'SURFACE_SPLIT'):
        first_parent = chains[0][0].parent
        common_parent = (
            first_parent
            if all(c[0].parent == first_parent for c in chains)
            else None
        )
        sorted_chains = _sort_chains(chains, common_parent)
        strips = (
            _split_into_strips(sorted_chains, props.mesh_strip_gap_factor)
            if mode == 'SURFACE_SPLIT'
            else [sorted_chains]
        )
        loop = (mode == 'SURFACE_LOOP')
        for strip in strips:
            if len(strip) == 1:
                _ribbon_from_chain(strip[0], props.mesh_ribbon_width,
                                   props.mesh_bone_subdivisions,
                                   all_verts, all_faces, all_uvs,
                                   roll=props.mesh_ribbon_roll,
                                   extend_start=props.mesh_ribbon_extend_start,
                                   extend_end=props.mesh_ribbon_extend_end,
                                   columns=props.mesh_ribbon_columns)
            else:
                _cross_section_mesh(
                    strip, loop, props.mesh_panel_resolution,
                    all_verts, all_faces,
                    subdivisions=props.mesh_bone_subdivisions,
                    uv_list=all_uvs,
                    row_interp=props.mesh_row_interpolation,
                    lateral_interp=props.mesh_lateral_interpolation,
                    lateral_cr_strength=props.mesh_lateral_cr_strength,
                )
            chains_used.extend(strip)

    elif mode == 'TREE':
        global _last_geometry_error
        _last_geometry_error = ""
        _tree_surface_mesh(
            chains, props.mesh_bone_subdivisions, props.mesh_tree_alpha_factor,
            all_verts, all_faces, all_uvs,
        )
        chains_used.extend(chains)

    if not all_faces:
        return None

    if props.mesh_triangulate:
        all_faces = _triangulate_faces(all_faces)

    return all_verts, all_faces, all_uvs, chains_used


def _apply_subsurf(obj: "bpy.types.Object", levels: int) -> None:
    """
    Add a Subdivision Surface modifier at the given level, or update the existing
    one.  Always positioned before any Armature modifier in the stack so the
    deformation order is Subsurf → Armature.
    """
    existing = next((m for m in obj.modifiers if m.type == 'SUBSURF'), None)
    if existing:
        existing.levels = levels
        existing.render_levels = levels
        mod = existing
    else:
        mod = obj.modifiers.new(name="Subdivision", type='SUBSURF')
        mod.levels = levels
        mod.render_levels = levels

    # Move Subsurf before any Armature modifier
    mod_names = [m.name for m in obj.modifiers]
    mod_idx = mod_names.index(mod.name)
    armature_idx = next(
        (i for i, m in enumerate(obj.modifiers) if m.type == 'ARMATURE'), None
    )
    if armature_idx is not None and mod_idx > armature_idx:
        obj.modifiers.move(mod_idx, armature_idx)


def _apply_post_processing(
    obj: "bpy.types.Object",
    verts: list[Vector],
    uvs: "list[tuple[float, float]] | None",
    chains_used: list[list],
    props,
    source_obj: "bpy.types.Object",
    *,
    reuse_armature_mod: bool = False,
) -> None:
    """Assign subdivision, UVs, and auto-rig to a mesh object."""
    if props.mesh_add_subsurf:
        _apply_subsurf(obj, props.mesh_subsurf_levels)
    if uvs:
        # Only a Connected Loop of 3 or more chains is closed (see use_loop
        # in _cross_section_mesh)
        _assign_uvs(obj, uvs, wrap_u=(
            props.mesh_mode == 'SURFACE_LOOP' and len(chains_used) >= 3))
    if props.mesh_auto_rig:
        _assign_bone_vertex_groups(
            obj, verts, chains_used, props.mesh_envelope_factor)
        if not reuse_armature_mod or not any(
            m.type == 'ARMATURE' for m in obj.modifiers
        ):
            obj.modifiers.new(
                name="Armature", type='ARMATURE').object = source_obj


class BONE_OT_generate_mesh(Operator):
    """Generate a low-poly quad mesh from the selected pose bones"""
    bl_idname = "rig_weaver.generate_mesh"
    bl_label = "Generate Proxy Mesh"
    bl_description = (
        "Create a surface mesh from the selected bone chains in Pose Mode. "
        "Single chain produces a ribbon; multiple chains produce a connected "
        "cross-section surface. Intended as a low-poly simulation cage."
    )
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        if context.object is None or context.object.type != 'ARMATURE':
            return False
        if context.mode != 'POSE' or not context.selected_pose_bones:
            return False
        try:
            props = context.scene.rig_weaver_props
            selected = set(context.selected_pose_bones)
            message = _mesh_numpy_requirement_message(
                props, len(_build_chains(selected)))
            if message is not None and not _NUMPY_AVAILABLE:
                return False
        except AttributeError:
            pass
        return True

    def execute(self, context):
        props = context.scene.rig_weaver_props

        selected = set(context.selected_pose_bones)
        chains = _world_chains(
            _build_chains(selected), context.object.matrix_world)
        if not chains:
            self.report({'ERROR'}, "RigWeaver: No chains found in selection.")
            return {'CANCELLED'}

        message = _mesh_numpy_requirement_message(props, len(chains))
        if message is not None and not _NUMPY_AVAILABLE:
            self.report({'ERROR'}, message)
            return {'CANCELLED'}

        _discard_preview()

        source_obj = context.object
        mode = props.mesh_mode

        # ------------------------------------------------------------------
        # Single chain → always a ribbon regardless of mode
        # ------------------------------------------------------------------
        if len(chains) == 1:
            verts: list[Vector] = []
            faces: list[tuple[int, ...]] = []
            uvs: list[tuple[float, float]] | None = (
                [] if props.mesh_generate_uvs else None)
            _ribbon_from_chain(chains[0], props.mesh_ribbon_width,
                               props.mesh_bone_subdivisions, verts, faces, uvs,
                               roll=props.mesh_ribbon_roll,
                               extend_start=props.mesh_ribbon_extend_start,
                               extend_end=props.mesh_ribbon_extend_end,
                               columns=props.mesh_ribbon_columns)
            if not faces:
                self.report(
                    {'ERROR'}, "RigWeaver: No geometry could be generated.")
                return {'CANCELLED'}
            if props.mesh_triangulate:
                faces = _triangulate_faces(faces)
            obj = _create_mesh_object(
                props.mesh_output_name, verts, faces, source_obj, context)
            _apply_post_processing(obj, verts, uvs, chains, props, source_obj)
            if props.mesh_set_parent:
                obj.parent = source_obj
                obj.parent_type = 'OBJECT'
                obj.matrix_parent_inverse = source_obj.matrix_world.inverted()
            bpy.ops.pose.select_all(action='DESELECT')
            context.view_layer.objects.active = obj
            obj.select_set(True)
            self.report({'INFO'}, f"RigWeaver: Created '{obj.name}'.")
            return {'FINISHED'}

        # ------------------------------------------------------------------
        # INDIVIDUAL + Separate Objects → one object per chain
        # ------------------------------------------------------------------
        if mode == 'INDIVIDUAL' and props.mesh_split_objects:
            created: list = []
            for chain in chains:
                verts = []
                faces = []
                uvs = [] if props.mesh_generate_uvs else None
                _ribbon_from_chain(chain, props.mesh_ribbon_width,
                                   props.mesh_bone_subdivisions, verts, faces, uvs,
                                   roll=props.mesh_ribbon_roll,
                                   extend_start=props.mesh_ribbon_extend_start,
                                   extend_end=props.mesh_ribbon_extend_end,
                                   columns=props.mesh_ribbon_columns)
                if props.mesh_triangulate:
                    faces = _triangulate_faces(faces)
                if faces:
                    obj = _create_mesh_object(
                        f"{props.mesh_output_name}_{chain[0].name}", verts, faces, source_obj, context
                    )
                    _apply_post_processing(
                        obj, verts, uvs, [chain], props, source_obj)
                    if props.mesh_set_parent:
                        obj.parent = source_obj
                        obj.parent_type = 'OBJECT'
                        obj.matrix_parent_inverse = source_obj.matrix_world.inverted()
                    created.append(obj)
            if not created:
                self.report(
                    {'ERROR'}, "RigWeaver: No geometry could be generated.")
                return {'CANCELLED'}
            bpy.ops.pose.select_all(action='DESELECT')
            for obj in created:
                obj.select_set(True)
            context.view_layer.objects.active = created[-1]
            self.report({'INFO'},
                        f"RigWeaver: Created {len(created)} object(s) from {len(chains)} chain(s).")
            return {'FINISHED'}

        # ------------------------------------------------------------------
        # All other modes → single combined object
        # ------------------------------------------------------------------
        result = _build_geometry(props, chains)
        if result is None:
            msg = _last_geometry_error or "No geometry could be generated."
            self.report({'ERROR'}, f"RigWeaver: {msg}")
            return {'CANCELLED'}
        all_verts, all_faces, all_uvs, chains_used = result

        obj = _create_mesh_object(
            props.mesh_output_name, all_verts, all_faces, source_obj, context)
        _apply_post_processing(obj, all_verts, all_uvs,
                               chains_used, props, source_obj)
        if props.mesh_set_parent:
            obj.parent = source_obj
            obj.parent_type = 'OBJECT'
            obj.matrix_parent_inverse = source_obj.matrix_world.inverted()

        bpy.ops.pose.select_all(action='DESELECT')
        context.view_layer.objects.active = obj
        obj.select_set(True)
        self.report({'INFO'},
                    f"RigWeaver: Created '{obj.name}' with {len(all_faces)} face(s) "
                    f"from {len(chains)} chain(s).")
        return {'FINISHED'}


class BONE_OT_update_mesh(Operator):
    """Regenerate geometry of existing proxy mesh object(s) in-place, preserving modifiers"""
    bl_idname = "rig_weaver.update_mesh"
    bl_label = "Update Mesh"
    bl_description = (
        "Regenerate geometry of existing proxy mesh object(s) from this armature "
        "using current settings and selected bones, preserving modifiers, transforms, "
        "material slots and vertex group names (non-bone groups come back empty)"
    )
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        if context.mode != 'POSE':
            return False
        obj = context.object
        if obj is None or obj.type != 'ARMATURE':
            return False
        if not context.selected_pose_bones:
            return False
        try:
            props = context.scene.rig_weaver_props
            selected = set(context.selected_pose_bones)
            message = _mesh_numpy_requirement_message(
                props, len(_build_chains(selected)))
            if message is not None and not _NUMPY_AVAILABLE:
                return False
        except AttributeError:
            pass
        return bool(links.linked_objects(obj, links.PROXY_SOURCE, 'MESH'))

    def execute(self, context):
        props = context.scene.rig_weaver_props

        selected = set(context.selected_pose_bones)
        chains = _world_chains(
            _build_chains(selected), context.object.matrix_world)
        if not chains:
            self.report({'ERROR'}, "RigWeaver: No chains found in selection.")
            return {'CANCELLED'}

        message = _mesh_numpy_requirement_message(props, len(chains))
        if message is not None and not _NUMPY_AVAILABLE:
            self.report({'ERROR'}, message)
            return {'CANCELLED'}

        _discard_preview()

        source_obj = context.object
        mode = props.mesh_mode

        tagged = links.linked_objects(source_obj, links.PROXY_SOURCE, 'MESH')
        # Links written by an older RigWeaver hold a name; store a reference
        for o in tagged:
            links.set_link(o, links.PROXY_SOURCE, source_obj)

        # ------------------------------------------------------------------
        # INDIVIDUAL + Separate Objects → match by name, create if missing
        # ------------------------------------------------------------------
        if mode == 'INDIVIDUAL' and props.mesh_split_objects:
            updated, created = 0, 0
            for chain in chains:
                verts: list[Vector] = []
                faces: list[tuple[int, ...]] = []
                uvs: list[tuple[float, float]] | None = (
                    [] if props.mesh_generate_uvs else None
                )
                _ribbon_from_chain(chain, props.mesh_ribbon_width,
                                   props.mesh_bone_subdivisions, verts, faces, uvs,
                                   roll=props.mesh_ribbon_roll,
                                   extend_start=props.mesh_ribbon_extend_start,
                                   extend_end=props.mesh_ribbon_extend_end,
                                   columns=props.mesh_ribbon_columns)
                if props.mesh_triangulate:
                    faces = _triangulate_faces(faces)
                if not faces:
                    continue
                target_name = f"{props.mesh_output_name}_{chain[0].name}"
                existing = next(
                    (o for o in tagged if o.name == target_name), None)
                if existing:
                    _replace_mesh_data(existing, verts, faces)
                    _apply_post_processing(
                        existing, verts, uvs, [chain], props, source_obj,
                        reuse_armature_mod=True)
                    if props.mesh_set_parent:
                        existing.parent = source_obj
                        existing.parent_type = 'OBJECT'
                        existing.matrix_parent_inverse = source_obj.matrix_world.inverted()
                    updated += 1
                else:
                    obj = _create_mesh_object(
                        target_name, verts, faces, source_obj, context)
                    _apply_post_processing(
                        obj, verts, uvs, [chain], props, source_obj)
                    if props.mesh_set_parent:
                        obj.parent = source_obj
                        obj.parent_type = 'OBJECT'
                        obj.matrix_parent_inverse = source_obj.matrix_world.inverted()
                    created += 1
            self.report(
                {'INFO'},
                f"RigWeaver: Updated {updated}, created {created} object(s).")
            return {'FINISHED'}

        # ------------------------------------------------------------------
        # All other modes → update the first tagged object in-place
        # ------------------------------------------------------------------
        if not tagged:
            self.report(
                {'ERROR'}, "RigWeaver: No proxy mesh found to update. Use Generate Proxy Mesh instead.")
            return {'CANCELLED'}

        result = _build_geometry(props, chains)
        if result is None:
            msg = _last_geometry_error or "No geometry could be generated."
            self.report({'ERROR'}, f"RigWeaver: {msg}")
            return {'CANCELLED'}
        all_verts, all_faces, all_uvs, chains_used = result

        target = tagged[0]
        _replace_mesh_data(target, all_verts, all_faces)
        target.name = props.mesh_output_name
        target.data.name = props.mesh_output_name
        _apply_post_processing(
            target, all_verts, all_uvs, chains_used, props, source_obj,
            reuse_armature_mod=True)
        if props.mesh_set_parent:
            target.parent = source_obj
            target.parent_type = 'OBJECT'
            target.matrix_parent_inverse = source_obj.matrix_world.inverted()

        bpy.ops.pose.select_all(action='DESELECT')
        context.view_layer.objects.active = target
        target.select_set(True)
        self.report(
            {'INFO'},
            f"RigWeaver: Updated '{target.name}' with {len(all_faces)} face(s) "
            f"from {len(chains)} chain(s).")
        return {'FINISHED'}


# ---------------------------------------------------------------------------
# Envelope preview — viewport draw overlay
# ---------------------------------------------------------------------------

_envelope_draw_handle = None  # module-level handle; one active per Blender session


def deactivate_envelope_preview(props, context) -> None:
    """Remove the envelope draw handler and clear the active flag."""
    global _envelope_draw_handle
    if _envelope_draw_handle is not None:
        bpy.types.SpaceView3D.draw_handler_remove(
            _envelope_draw_handle, 'WINDOW')
        _envelope_draw_handle = None
    props.ui_envelope_preview_active = False
    for area in context.screen.areas:
        if area.type == 'VIEW_3D':
            area.tag_redraw()


def _draw_envelope_circles() -> None:
    """
    SpaceView3D POST_VIEW callback.

    Draws three orthogonal wire circles at each selected pose bone's rest head
    and tail in world space.  Radius = bone_length × mesh_envelope_factor, matching
    the weight calculation in _assign_bone_vertex_groups exactly.
    """
    if not _GPU_AVAILABLE:
        return

    context = bpy.context
    obj = context.object
    if obj is None or obj.type != 'ARMATURE' or obj.mode != 'POSE':
        return

    props = context.scene.rig_weaver_props
    factor = props.mesh_envelope_factor
    matrix = obj.matrix_world

    shader = gpu.shader.from_builtin('UNIFORM_COLOR')
    shader.bind()
    shader.uniform_float("color", (0.9, 0.5, 0.1, 0.7))
    gpu.state.blend_set('ALPHA')
    gpu.state.line_width_set(1.5)

    N = 32
    angles = [2.0 * math.pi * i / N for i in range(N + 1)]

    for pb in obj.pose.bones:
        if not pb.bone.select:
            continue
        head_w = matrix @ pb.bone.head_local
        tail_w = matrix @ pb.bone.tail_local
        r = (tail_w - head_w).length * factor
        if r < 1e-6:
            continue

        for center in (head_w, tail_w):
            for ax0, ax1 in ((0, 1), (1, 2), (0, 2)):
                verts = []
                for a in angles:
                    v = [0.0, 0.0, 0.0]
                    v[ax0] = math.cos(a) * r
                    v[ax1] = math.sin(a) * r
                    verts.append((center[0] + v[0],
                                  center[1] + v[1],
                                  center[2] + v[2]))
                batch = batch_for_shader(shader, 'LINE_STRIP', {"pos": verts})
                batch.draw(shader)

    gpu.state.blend_set('NONE')
    gpu.state.line_width_set(1.0)


class BONE_OT_preview_envelope_weights(Operator):
    bl_idname = "rig_weaver.preview_envelope_weights"
    bl_label = "Preview Envelope Weight Radius"
    bl_description = (
        "Toggle a wireframe overlay in the viewport showing the weight radius "
        "used for bone weight assignment. Radius = bone length × Weight Radius"
    )
    bl_options = {'REGISTER'}

    @classmethod
    def poll(cls, context):
        if not _GPU_AVAILABLE:
            return False
        return (context.object is not None
                and context.object.type == 'ARMATURE')

    def execute(self, context):
        global _envelope_draw_handle
        props = context.scene.rig_weaver_props

        if _envelope_draw_handle is not None:
            deactivate_envelope_preview(props, context)
        else:
            _envelope_draw_handle = bpy.types.SpaceView3D.draw_handler_add(
                _draw_envelope_circles, (), 'WINDOW', 'POST_VIEW')
            props.ui_envelope_preview_active = True

        for area in context.screen.areas:
            if area.type == 'VIEW_3D':
                area.tag_redraw()
        return {'FINISHED'}


def _run_preview(context) -> None:
    """Silently regenerate ~RW_PREVIEW if it already exists.

    Called from property update= callbacks.  Never creates the preview object —
    only updates an existing one.  All errors are swallowed so that a bad
    context (wrong mode, no selection, etc.) never shows a popup.
    """
    try:
        existing = bpy.data.objects.get(_PREVIEW_OBJ_NAME)
        if existing is None or existing.type != 'MESH':
            return

        props = context.scene.rig_weaver_props
        selected = set(context.selected_pose_bones)   # AttributeError if not POSE
        chains = _world_chains(
            _build_chains(selected), context.object.matrix_world)
        if not chains:
            return

        msg = _mesh_numpy_requirement_message(props, len(chains))
        if msg and not _NUMPY_AVAILABLE:
            return

        if len(chains) == 1:
            verts: list[Vector] = []
            faces: list[tuple[int, ...]] = []
            _ribbon_from_chain(
                chains[0], props.mesh_ribbon_width,
                props.mesh_bone_subdivisions, verts, faces, None,
                roll=props.mesh_ribbon_roll,
                extend_start=props.mesh_ribbon_extend_start,
                extend_end=props.mesh_ribbon_extend_end,
                columns=props.mesh_ribbon_columns,
            )
            if props.mesh_triangulate:
                faces = _triangulate_faces(faces)
        else:
            result = _build_geometry(props, chains)
            if result is None:
                return
            verts, faces, _, _ = result

        if not faces:
            return

        _replace_mesh_data(existing, verts, faces)
        existing.display_type = 'WIRE'
    except Exception:
        return


class BONE_OT_preview_proxy_mesh(Operator):
    """Preview proxy mesh shape as wireframe — no rigging or modifiers applied"""
    bl_idname = "rig_weaver.preview_proxy_mesh"
    bl_label = "Preview Mesh"
    bl_description = (
        "Generate a wireframe preview of the proxy mesh shape. "
        "No rigging or modifiers are applied. Adjust settings and preview again "
        "to iterate, then click Generate Proxy Mesh to commit."
    )
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        if context.object is None or context.object.type != 'ARMATURE':
            return False
        if context.mode != 'POSE' or not context.selected_pose_bones:
            return False
        try:
            props = context.scene.rig_weaver_props
            selected = set(context.selected_pose_bones)
            message = _mesh_numpy_requirement_message(
                props, len(_build_chains(selected)))
            if message is not None and not _NUMPY_AVAILABLE:
                return False
        except AttributeError:
            pass
        return True

    def execute(self, context):
        props = context.scene.rig_weaver_props
        selected = set(context.selected_pose_bones)
        chains = _world_chains(
            _build_chains(selected), context.object.matrix_world)
        if not chains:
            self.report({'ERROR'}, "RigWeaver: No chains found in selection.")
            return {'CANCELLED'}

        message = _mesh_numpy_requirement_message(props, len(chains))
        if message is not None and not _NUMPY_AVAILABLE:
            self.report({'ERROR'}, message)
            return {'CANCELLED'}

        source_obj = context.object

        # Build geometry — always a single combined object for the preview
        if len(chains) == 1:
            verts: list[Vector] = []
            faces: list[tuple[int, ...]] = []
            _ribbon_from_chain(chains[0], props.mesh_ribbon_width,
                               props.mesh_bone_subdivisions, verts, faces, None,
                               roll=props.mesh_ribbon_roll,
                               extend_start=props.mesh_ribbon_extend_start,
                               extend_end=props.mesh_ribbon_extend_end,
                               columns=props.mesh_ribbon_columns)
            if props.mesh_triangulate:
                faces = _triangulate_faces(faces)
        else:
            result = _build_geometry(props, chains)
            if result is None:
                msg = _last_geometry_error or "No geometry could be generated."
                self.report({'ERROR'}, f"RigWeaver: {msg}")
                return {'CANCELLED'}
            verts, faces, _, _ = result

        if not faces:
            self.report(
                {'ERROR'}, "RigWeaver: No geometry could be generated.")
            return {'CANCELLED'}

        # Create or update the preview object in-place
        existing = bpy.data.objects.get(_PREVIEW_OBJ_NAME)
        if existing is not None and existing.type == 'MESH':
            _replace_mesh_data(existing, verts, faces)
            obj = existing
        else:
            obj = _create_mesh_object(
                _PREVIEW_OBJ_NAME, verts, faces, source_obj, context)
            obj["rig_weaver_preview"] = True
            # Move out of source collections into the dedicated preview collection
            preview_coll = _get_or_create_preview_collection(context)
            for coll in list(obj.users_collection):
                coll.objects.unlink(obj)
            preview_coll.objects.link(obj)

        obj.display_type = 'WIRE'

        obj.select_set(True)
        self.report(
            {'INFO'},
            "RigWeaver: Preview updated — adjust settings and preview again, "
            "or click Generate Proxy Mesh to commit."
        )
        return {'FINISHED'}


class BONE_OT_discard_preview_mesh(Operator):
    """Delete the wireframe preview mesh object"""
    bl_idname = "rig_weaver.discard_preview_mesh"
    bl_label = "Discard Preview"
    bl_description = "Delete the wireframe preview mesh"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return bpy.data.objects.get(_PREVIEW_OBJ_NAME) is not None

    def execute(self, context):
        if bpy.data.objects.get(_PREVIEW_OBJ_NAME) is None:
            return {'CANCELLED'}
        _discard_preview()
        return {'FINISHED'}


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

classes = (
    BONE_OT_generate_mesh,
    BONE_OT_update_mesh,
    BONE_OT_preview_envelope_weights,
    BONE_OT_preview_proxy_mesh,
    BONE_OT_discard_preview_mesh,
)


@persistent
def _on_load_post_envelope_preview(_filepath):
    """Clear stale envelope preview draw handler when a new file is loaded."""
    global _envelope_draw_handle
    if _envelope_draw_handle is not None:
        try:
            bpy.types.SpaceView3D.draw_handler_remove(
                _envelope_draw_handle, 'WINDOW')
        except Exception:
            pass
        _envelope_draw_handle = None
    try:
        _discard_preview()
    except Exception:
        pass
    try:
        bpy.context.scene.rig_weaver_props.ui_envelope_preview_active = False
    except Exception:
        pass


@persistent
def _on_depsgraph_discard_preview(scene, depsgraph) -> None:
    """
    Discard the proxy mesh preview once Blender leaves Pose Mode.

    A ``depsgraph_update_post`` handler, registered with the add-on. Leaving
    Pose Mode (for Object Mode, Edit Mode or Weight Paint) updates the
    depsgraph, and by then ``bpy.context.mode`` names the new mode.

    Parameters
    ----------
    scene : bpy.types.Scene
        The updated scene (unused).
    depsgraph : bpy.types.Depsgraph
        The updated dependency graph (unused).
    """
    if bpy.context.mode == 'POSE':
        return
    if bpy.data.objects.get(_PREVIEW_OBJ_NAME) is not None:
        _discard_preview()


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.app.handlers.load_post.append(_on_load_post_envelope_preview)
    bpy.app.handlers.depsgraph_update_post.append(_on_depsgraph_discard_preview)


def unregister():
    global _envelope_draw_handle
    if _envelope_draw_handle is not None:
        bpy.types.SpaceView3D.draw_handler_remove(
            _envelope_draw_handle, 'WINDOW')
        _envelope_draw_handle = None
    if _on_load_post_envelope_preview in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_on_load_post_envelope_preview)
    if _on_depsgraph_discard_preview in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.remove(_on_depsgraph_discard_preview)
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
