"""
Distribute Weights for RigWeaver: move weight from a source vertex group onto
the selected bones of the mesh's armature, by position.

Each selected bone takes weight from its nearest unselected parent bone (or from
one named group). On each vertex, the source keeps a share of its weight and the
rest goes to the bones within reach, split by distance in the rest pose. Each
bone reaches its length times Reach, and the amount moved fades to nothing at
that edge with the same falloff as Auto-Rig's weights. Each vertex keeps its
total weight, and every other group stays as it is.
"""
from __future__ import annotations

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, StringProperty
from bpy.types import Operator

from .mesh_gen_ops import _distance_to_segment
from .weight_transfer_ops import _source_armatures


SOURCE_ITEMS = [
    ('PARENT', "Parent Bones",
     "Each selected bone takes weight from its nearest unselected parent bone"),
    ('GROUP', "Group",
     "All selected bones take weight from one vertex group"),
]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def target_bones(armature: bpy.types.Object) -> tuple[list[bpy.types.Bone], list[bpy.types.Bone]]:
    """
    Find the selected bones of an armature.

    Parameters
    ----------
    armature : bpy.types.Object
        An armature object.

    Returns
    -------
    tuple of (list of bpy.types.Bone, list of bpy.types.Bone)
        The selected bones with Deform on, then the selected bones with Deform
        off, each in bone order.
    """
    selected = [bone for bone in armature.data.bones if bone.select]
    return ([bone for bone in selected if bone.use_deform],
            [bone for bone in selected if not bone.use_deform])


def sources_for(bones: list[bpy.types.Bone], mode: str,
                group: str = "") -> dict[str, list[bpy.types.Bone]]:
    """
    Find the source group of each target bone.

    Parameters
    ----------
    bones : list of bpy.types.Bone
        The target bones.
    mode : str
        ``'PARENT'``: each bone's source is its nearest parent bone that is not
        selected. ``'GROUP'``: every bone's source is ``group``.
    group : str, optional
        The source group name in ``'GROUP'`` mode.

    Returns
    -------
    dict of str to list of bpy.types.Bone
        Source group name to the target bones it feeds, in bone order.

    Raises
    ------
    ValueError
        In ``'PARENT'`` mode, when a bone has no unselected parent. In
        ``'GROUP'`` mode, when no group is named or the group is one of the
        target bones.
    """
    if mode == 'GROUP':
        if not group:
            raise ValueError("Choose a source group.")
        if any(bone.name == group for bone in bones):
            raise ValueError(f"The source group '{group}' is one of the selected bones.")
        return {group: list(bones)}

    plan: dict[str, list[bpy.types.Bone]] = {}
    for bone in bones:
        parent = bone.parent
        while parent is not None and parent.select:
            parent = parent.parent
        if parent is None:
            raise ValueError(f"The bone '{bone.name}' has no unselected parent bone.")
        plan.setdefault(parent.name, []).append(bone)
    return plan


def _falloff(distance: float, radius: float) -> float:
    """Auto-Rig's envelope falloff: 1 at the bone, 0 at ``radius`` and beyond."""
    t = distance / radius
    return 0.0 if t >= 1.0 else (1.0 - t * t) ** 2


def distribute(mesh_obj: bpy.types.Object, armature: bpy.types.Object,
               plan: dict[str, list[bpy.types.Bone]], keep: float, reach: float,
               selected_only: bool) -> dict[str, int]:
    """
    Move weight from each source group onto its target bones' groups.

    On a vertex with weight ``w`` in a source group, each target bone ``i`` has
    the falloff ``e_i`` of its distance to the vertex, within a radius of the
    bone's length times ``reach``. With ``m`` the largest ``e_i``, the source
    gives ``w * (1 - keep) * m``, and bone ``i``'s group gets the part
    ``e_i / sum(e)`` of it, added to its weight. Distances use the mesh's own
    vertex positions and the bones' rest positions.

    Parameters
    ----------
    mesh_obj : bpy.types.Object
        A mesh object in Object Mode or Weight Paint mode.
    armature : bpy.types.Object
        The armature the bones belong to.
    plan : dict of str to list of bpy.types.Bone
        Source group name to its target bones, as :func:`sources_for` returns.
    keep : float
        The share of the source weight the source keeps at a bone, 0 to 1.
    reach : float
        Each bone's reach, as a multiple of its length.
    selected_only : bool
        Change only the selected vertices.

    Returns
    -------
    dict of str to int
        ``vertices``: the vertices that changed; ``sources`` and ``bones``: the
        numbers of source groups and target bones.

    Raises
    ------
    ValueError
        When a source group is missing, or a source or target group is locked.
        Nothing is changed then.
    """
    groups = mesh_obj.vertex_groups
    for source, bones in plan.items():
        if source not in groups:
            raise ValueError(f"The mesh has no vertex group '{source}'.")
        locked = [name for name in [source] + [bone.name for bone in bones]
                  if name in groups and groups[name].lock_weight]
        if locked:
            raise ValueError(f"The vertex group '{locked[0]}' is locked.")

    to_mesh = mesh_obj.matrix_world.inverted() @ armature.matrix_world
    changes: dict[str, dict[int, float]] = {}
    changed: set[int] = set()
    for source, bones in plan.items():
        source_index = groups[source].index
        target_indices = [groups[bone.name].index if bone.name in groups else None
                          for bone in bones]
        segments = []
        for bone in bones:
            head = to_mesh @ bone.head_local
            tail = to_mesh @ bone.tail_local
            segments.append((head, tail, max((tail - head).length * reach, 1e-6)))

        for vertex in mesh_obj.data.vertices:
            if selected_only and not vertex.select:
                continue
            weights = {element.group: element.weight for element in vertex.groups}
            w = weights.get(source_index, 0.0)
            if w <= 0.0:
                continue
            falloffs = [_falloff(_distance_to_segment(vertex.co, head, tail), radius)
                        for head, tail, radius in segments]
            strongest = max(falloffs)
            if strongest <= 0.0:
                continue
            moved = w * (1.0 - keep) * strongest
            if moved <= 0.0:
                continue
            total = sum(falloffs)
            changes.setdefault(source, {})[vertex.index] = w - moved
            for bone, index, e in zip(bones, target_indices, falloffs):
                if e > 0.0:
                    current = weights.get(index, 0.0) if index is not None else 0.0
                    changes.setdefault(bone.name, {})[vertex.index] = current + moved * e / total
            changed.add(vertex.index)

    for name, weights in changes.items():
        group = groups.get(name) or groups.new(name=name)
        for index, weight in weights.items():
            group.add([index], weight, 'REPLACE')
    return {
        'vertices': len(changed),
        'sources': len(plan),
        'bones': sum(len(bones) for bones in plan.values()),
    }


def mesh_armature(obj: bpy.types.Object) -> bpy.types.Object | None:
    """
    Find the armature whose selected bones Distribute Weights uses.

    Parameters
    ----------
    obj : bpy.types.Object
        A mesh object.

    Returns
    -------
    bpy.types.Object or None
        The first of the mesh's armatures with a selected bone, else its first
        armature, or None when it has none.
    """
    armatures = _source_armatures(obj)
    for armature in armatures:
        if any(bone.select for bone in armature.data.bones):
            return armature
    return armatures[0] if armatures else None


# ---------------------------------------------------------------------------
# Operator
# ---------------------------------------------------------------------------

class RIG_WEAVER_OT_distribute_weights(Operator):
    """Move weight from a source group onto the selected bones, by position"""
    bl_idname = "rig_weaver.distribute_weights"
    bl_label = "Distribute Weights"
    bl_description = (
        "Move weight from a source group onto the selected bones of the mesh's "
        "armature, split by distance. The source keeps a share, and each vertex "
        "keeps its total weight"
    )
    bl_options = {'REGISTER', 'UNDO'}

    source: EnumProperty(
        name="Source",
        description="Where the selected bones take their weight from",
        items=SOURCE_ITEMS,
        default='PARENT',
    )
    source_group: StringProperty(
        name="Source Group",
        description="The vertex group the selected bones take weight from",
    )
    keep: FloatProperty(
        name="Keep",
        description="The share of its weight the source keeps at a bone",
        default=0.3, min=0.0, max=1.0, subtype='FACTOR',
    )
    reach: FloatProperty(
        name="Reach",
        description=(
            "How far each bone takes weight, as a multiple of its length. The "
            "amount moved fades to nothing at that distance"
        ),
        default=1.5, min=0.01, soft_max=5.0,
    )
    selected_only: BoolProperty(
        name="Selected Only",
        description="Change only the selected vertices",
        default=False,
    )

    @classmethod
    def poll(cls, context):
        obj = context.object
        return obj is not None and obj.type == 'MESH' and obj.mode in ('OBJECT', 'WEIGHT_PAINT')

    def draw(self, context):
        # Adjust Last Operation: the group picker only in Group mode, as in the panel
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False
        layout.prop(self, "source")
        if self.source == 'GROUP' and context.object is not None:
            layout.prop_search(self, "source_group", context.object, "vertex_groups")
        layout.prop(self, "keep", slider=True)
        layout.prop(self, "reach")
        layout.prop(self, "selected_only")

    def execute(self, context):
        obj = context.object
        armature = mesh_armature(obj)
        if armature is None:
            self.report({'ERROR'}, "RigWeaver: The mesh has no armature.")
            return {'CANCELLED'}
        bones, ignored = target_bones(armature)
        if not bones:
            self.report({'ERROR'}, "RigWeaver: Select one or more deform bones.")
            return {'CANCELLED'}
        try:
            plan = sources_for(bones, self.source, self.source_group)
            counts = distribute(obj, armature, plan, self.keep, self.reach, self.selected_only)
        except ValueError as error:
            self.report({'ERROR'}, f"RigWeaver: {error}")
            return {'CANCELLED'}

        if not counts['vertices']:
            self.report({'WARNING'}, "RigWeaver: No vertex within reach had source weight.")
            return {'CANCELLED'}
        message = (
            f"RigWeaver: Moved weight on {counts['vertices']} vertices from "
            f"{counts['sources']} source group(s) to {counts['bones']} bone(s)."
        )
        if ignored:
            self.report({'WARNING'}, f"{message} Ignored {len(ignored)} non-deform bone(s).")
        else:
            self.report({'INFO'}, message)
        return {'FINISHED'}


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

classes = (RIG_WEAVER_OT_distribute_weights,)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
