"""
Convex Collidable for RigWeaver: wrap the vertices selected in Edit Mode in a
convex hull of at most 256 triangles, as a new object.

Havok cloth takes convex geometry collidables of at most 256 triangles. The
hull is named only; Tlarok's Set Collision adds the ``collision_`` type and
the bone. The source mesh is read, never changed.
"""
from __future__ import annotations

import bmesh
import bpy
from bpy.props import StringProperty
from bpy.types import Operator
from mathutils import Vector


MAX_TRIANGLES = 256
# Decimate overshoots a little; aim just under the cap
_DECIMATE_MARGIN = 0.98
_MAX_ROUNDS = 10
_RESERVED_PREFIX = "collision_"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def selected_world_points(obj: bpy.types.Object) -> list[Vector]:
    """
    Read the positions of the selected vertices of a mesh in Edit Mode.

    Parameters
    ----------
    obj : bpy.types.Object
        A mesh object in Edit Mode.

    Returns
    -------
    list of mathutils.Vector
        The selected vertices in world space, in their Edit Mode (rest) shape.
    """
    bm = bmesh.from_edit_mesh(obj.data)
    matrix = obj.matrix_world
    return [matrix @ v.co for v in bm.verts if v.select]


def convex_hull(points) -> bmesh.types.BMesh:
    """
    Build the convex hull of points as triangles.

    Parameters
    ----------
    points : iterable of mathutils.Vector
        The points to wrap.

    Returns
    -------
    bmesh.types.BMesh
        The hull: points inside it removed, degenerate faces dissolved, every
        face a triangle. The caller frees it.
    """
    bm = bmesh.new()
    verts = [bm.verts.new(p) for p in points]
    result = bmesh.ops.convex_hull(bm, input=verts, use_existing_faces=False)
    unused = {g for g in result["geom_interior"] + result["geom_unused"]
              if isinstance(g, bmesh.types.BMVert)}
    bmesh.ops.delete(bm, geom=list(unused), context='VERTS')
    bmesh.ops.dissolve_degenerate(bm, dist=1e-6, edges=bm.edges[:])
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    return bm


def is_closed(bm: bmesh.types.BMesh) -> bool:
    """
    Tell whether a mesh encloses a volume.

    Parameters
    ----------
    bm : bmesh.types.BMesh
        The mesh.

    Returns
    -------
    bool
        True when it has faces and every edge joins exactly two of them. A
        flat or straight-line selection gives an open hull.
    """
    return bool(bm.faces) and all(len(e.link_faces) == 2 for e in bm.edges)


def cap_triangles(bm: bmesh.types.BMesh, cap: int = MAX_TRIANGLES) -> bmesh.types.BMesh | None:
    """
    Reduce a convex hull to at most ``cap`` triangles.

    Each round decimates the hull (Collapse) on a temporary object and builds
    the hull of what is left, so the result stays convex.

    Parameters
    ----------
    bm : bmesh.types.BMesh
        A hull from :func:`convex_hull`. It is freed when a round replaces it.
    cap : int
        The most triangles the result may have.

    Returns
    -------
    bmesh.types.BMesh or None
        A hull of at most ``cap`` triangles (``bm`` itself when it already
        has no more), or None when it is still over the cap after the last
        round.
    """
    for _ in range(_MAX_ROUNDS):
        if len(bm.faces) <= cap:
            return bm
        mesh = bpy.data.meshes.new("~RW_DECIMATE")
        bm.to_mesh(mesh)
        temp = bpy.data.objects.new("~RW_DECIMATE", mesh)
        bpy.context.scene.collection.objects.link(temp)
        try:
            modifier = temp.modifiers.new("Decimate", 'DECIMATE')
            modifier.ratio = cap / len(bm.faces) * _DECIMATE_MARGIN
            evaluated = temp.evaluated_get(bpy.context.evaluated_depsgraph_get())
            points = [v.co.copy() for v in evaluated.data.vertices]
        finally:
            bpy.data.objects.remove(temp)
            bpy.data.meshes.remove(mesh)
        bm.free()
        bm = convex_hull(points)
    if len(bm.faces) <= cap:
        return bm
    bm.free()
    return None


def make_hull_object(bm: bmesh.types.BMesh, name: str, collections) -> bpy.types.Object:
    """
    Turn a hull into an object with its origin at the hull's centre.

    Parameters
    ----------
    bm : bmesh.types.BMesh
        The hull, in world space. It is moved to the origin, written and freed.
    name : str
        Name for the object and its mesh. Blender adds ``.001`` when it is
        taken.
    collections : iterable of bpy.types.Collection
        The collections the object is linked to.

    Returns
    -------
    bpy.types.Object
        The new object, located at the hull's bounding-box centre, with no
        rotation and a scale of 1.
    """
    low = Vector([min(v.co[i] for v in bm.verts) for i in range(3)])
    high = Vector([max(v.co[i] for v in bm.verts) for i in range(3)])
    centre = (low + high) / 2
    bmesh.ops.translate(bm, vec=-centre, verts=bm.verts[:])
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.location = centre
    for collection in collections:
        collection.objects.link(obj)
    return obj


def name_problem(name: str) -> str | None:
    """
    Check a collidable name.

    Parameters
    ----------
    name : str
        The name asked for.

    Returns
    -------
    str or None
        Why the name can't be used, or None when it can.
    """
    if not name.strip():
        return "Enter a name."
    if name.startswith(_RESERVED_PREFIX):
        return "Leave out collision_; Set Collision adds it and the bone."
    return None


# ---------------------------------------------------------------------------
# Operator
# ---------------------------------------------------------------------------

class RIG_WEAVER_OT_make_convex_collidable(Operator):
    """Make a convex hull of the selected vertices, at most 256 triangles, as a new object"""
    bl_idname = "rig_weaver.make_convex_collidable"
    bl_label = "Make Convex Collidable"
    bl_description = (
        "Make a convex hull of the selected vertices, at most 256 triangles, as a new object"
    )
    bl_options = {'REGISTER', 'UNDO'}

    name: StringProperty(
        name="Name",
        description="Name of the new object; Set Collision later adds the type and bone",
        default="Chest_hull",
    )

    @classmethod
    def poll(cls, context):
        return (context.object is not None
                and context.object.type == 'MESH'
                and context.mode == 'EDIT_MESH')

    def execute(self, context):
        problem = name_problem(self.name)
        if problem:
            self.report({'WARNING'}, f"RigWeaver: {problem}")
            return {'CANCELLED'}
        source = context.object
        points = selected_world_points(source)
        if len(points) < 4:
            self.report({'WARNING'}, "RigWeaver: Select at least 4 vertices around a volume.")
            return {'CANCELLED'}
        bm = convex_hull(points)
        if not is_closed(bm):
            bm.free()
            self.report({'WARNING'},
                        "RigWeaver: The selected vertices are flat; select vertices around a volume.")
            return {'CANCELLED'}
        bm = cap_triangles(bm)
        if bm is None:
            self.report({'WARNING'},
                        f"RigWeaver: The hull could not be reduced to {MAX_TRIANGLES} triangles.")
            return {'CANCELLED'}
        triangles = len(bm.faces)
        hull = make_hull_object(bm, self.name, source.users_collection)

        # Object Mode with the hull active, ready for Set Collision
        bpy.ops.object.mode_set(mode='OBJECT')
        for obj in context.selected_objects:
            obj.select_set(False)
        hull.select_set(True)
        context.view_layer.objects.active = hull
        self.report({'INFO'}, f"RigWeaver: Made '{hull.name}' with {triangles} triangles.")
        return {'FINISHED'}


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

classes = (RIG_WEAVER_OT_make_convex_collidable,)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
