"""
Operators: Generate a low-poly surface mesh from selected pose bones.

Intended for cloth / softbody simulation setups. The geometry itself is
built by ``mesh_geometry``; this module reads the settings, turns the
geometry into mesh objects (UVs, Subdivision Surface, Auto-Rig weights and
the Armature modifier), and holds the Generate, Update and Preview
operators, the wireframe preview and the envelope overlay.

Single chain: flat quad-strip ribbon (width = mesh_ribbon_width).
Multiple chains: connected cross-section surface with graduated dropout
for chains of unequal length.
"""
from __future__ import annotations

import math

from mathutils import Matrix, Vector

import bmesh
import bpy
from bpy.app.handlers import persistent
from bpy.types import Operator

from .. import links, mesh_geometry
from ..mesh_geometry import (
    _NUMPY_AVAILABLE,
    RibbonSettings,
    _build_chains,
    _cross_section_mesh,
    _distance_to_segment,
    _ribbon_from_chain,
    _sort_chains,
    _split_into_strips,
    _tree_surface_mesh,
    _triangulate_faces,
    _world_chains,
)

try:
    import gpu
    from gpu_extras.batch import batch_for_shader
    _GPU_AVAILABLE = True
except ImportError:
    _GPU_AVAILABLE = False

_PREVIEW_OBJ_NAME = "~RW_PREVIEW"
_PREVIEW_COLLECTION_NAME = "_RW_Preview"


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


def _ribbon_settings(props) -> RibbonSettings:
    """
    Read the ribbon settings from the RigWeaver scene settings.

    Parameters
    ----------
    props : RigWeaverProperties
        ``scene.rig_weaver_props``.

    Returns
    -------
    RibbonSettings
        The settings every ribbon of one Generate, Update or Preview uses.
    """
    return RibbonSettings(
        width=props.mesh_ribbon_width,
        subdivisions=props.mesh_bone_subdivisions,
        roll=props.mesh_ribbon_roll,
        extend_start=props.mesh_ribbon_extend_start,
        extend_end=props.mesh_ribbon_extend_end,
        columns=props.mesh_ribbon_columns,
    )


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
    ribbon = _ribbon_settings(props)
    all_verts: list[Vector] = []
    all_faces: list[tuple[int, ...]] = []
    all_uvs: "list[tuple[float, float]] | None" = (
        [] if props.mesh_generate_uvs else None
    )
    chains_used: list[list] = []

    if mode == 'INDIVIDUAL':
        for chain in chains:
            _ribbon_from_chain(chain, ribbon, all_verts, all_faces, all_uvs)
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
                _ribbon_from_chain(strip[0], ribbon, all_verts, all_faces, all_uvs)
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
        ribbon = _ribbon_settings(props)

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
            _ribbon_from_chain(chains[0], ribbon, verts, faces, uvs)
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
                _ribbon_from_chain(chain, ribbon, verts, faces, uvs)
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
            msg = mesh_geometry._last_geometry_error or "No geometry could be generated."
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
        ribbon = _ribbon_settings(props)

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
                _ribbon_from_chain(chain, ribbon, verts, faces, uvs)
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
            msg = mesh_geometry._last_geometry_error or "No geometry could be generated."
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
        ribbon = _ribbon_settings(props)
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
            _ribbon_from_chain(chains[0], ribbon, verts, faces, None)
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
        ribbon = _ribbon_settings(props)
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
            _ribbon_from_chain(chains[0], ribbon, verts, faces, None)
            if props.mesh_triangulate:
                faces = _triangulate_faces(faces)
        else:
            result = _build_geometry(props, chains)
            if result is None:
                msg = mesh_geometry._last_geometry_error or "No geometry could be generated."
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
