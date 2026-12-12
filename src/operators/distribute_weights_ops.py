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

import math

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, StringProperty
from bpy.types import Operator

from ..mesh_geometry import _distance_to_segment
from .weight_transfer_ops import _source_armatures


SOURCE_ITEMS = [
    ('PARENT', "Parent Bones",
     "Each selected bone takes weight from its nearest unselected parent "
     "bone, e.g. sleeve bones from the forearm"),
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
               selected_only: bool) -> dict:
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
    dict
        ``vertices``: the number of vertices that changed; ``sources`` and
        ``bones``: the numbers of source groups and target bones; ``weighted``:
        the number of vertices with source weight; ``unselected``: how many of
        those were skipped for not being selected; ``received``: bone name to
        the total weight it received.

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
    weighted: set[int] = set()
    unselected: set[int] = set()
    received = {bone.name: 0.0 for bones in plan.values() for bone in bones}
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
            weights = {element.group: element.weight for element in vertex.groups}
            w = weights.get(source_index, 0.0)
            if w <= 0.0:
                continue
            weighted.add(vertex.index)
            if selected_only and not vertex.select:
                unselected.add(vertex.index)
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
                    received[bone.name] += moved * e / total
            changed.add(vertex.index)

    for name, weights in changes.items():
        group = groups.get(name) or groups.new(name=name)
        for index, weight in weights.items():
            group.add([index], weight, 'REPLACE')
    return {
        'vertices': len(changed),
        'sources': len(plan),
        'bones': sum(len(bones) for bones in plan.values()),
        'weighted': len(weighted),
        'unselected': len(unselected),
        'received': received,
    }


def reach_report(mesh_obj: bpy.types.Object, armature: bpy.types.Object,
                 plan: dict[str, list[bpy.types.Bone]], reach: float) -> list[dict]:
    """
    Measure, for each target bone, how far its nearest source-weighted vertex is.

    A bone receives weight only from vertices nearer than its length times
    ``reach``, where :func:`_falloff` is above 0.

    Parameters
    ----------
    mesh_obj : bpy.types.Object
        A mesh object in Object Mode or Weight Paint mode.
    armature : bpy.types.Object
        The armature the bones belong to.
    plan : dict of str to list of bpy.types.Bone
        Source group name to its target bones, as :func:`sources_for` returns.
    reach : float
        Each bone's reach, as a multiple of its length.

    Returns
    -------
    list of dict
        One entry per bone, in plan order: ``bone`` and ``source`` (names);
        ``weighted``, the number of vertices with source weight; ``nearest``,
        the distance from the bone to the nearest of them (None when there are
        none); ``needed``, the Reach above which that vertex is reached (nearest
        divided by the bone's length, None when there are none); ``reaches``,
        whether ``reach`` already reaches it.
    """
    groups = mesh_obj.vertex_groups
    to_mesh = mesh_obj.matrix_world.inverted() @ armature.matrix_world
    rows = []
    for source, bones in plan.items():
        group = groups.get(source)
        cos = []
        if group is not None:
            cos = [vertex.co for vertex in mesh_obj.data.vertices
                   if any(e.group == group.index and e.weight > 0.0 for e in vertex.groups)]
        for bone in bones:
            head = to_mesh @ bone.head_local
            tail = to_mesh @ bone.tail_local
            length = max((tail - head).length, 1e-6)
            nearest = min((_distance_to_segment(co, head, tail) for co in cos), default=None)
            needed = None if nearest is None else nearest / length
            rows.append({
                'bone': bone.name,
                'source': source,
                'weighted': len(cos),
                'nearest': nearest,
                'needed': needed,
                'reaches': needed is not None and needed < reach,
            })
    return rows


def reach_text(needed: float) -> str:
    """``needed`` rounded up to 2 decimal places, for messages."""
    return f"{math.ceil(needed * 100 - 1e-9) / 100:.2f}"


def nothing_moved_reason(counts: dict, rows: list[dict], keep: float,
                         selected_only: bool) -> str:
    """
    Say why a run moved no weight.

    Parameters
    ----------
    counts : dict
        What :func:`distribute` returned for the run.
    rows : list of dict
        :func:`reach_report` for the same bones and Reach.
    keep : float
        The run's Source Keeps.
    selected_only : bool
        The run's Only Selected Vertices.

    Returns
    -------
    str
        The first that applies: no source weight, Source Keeps at 1, no
        selected vertex with source weight, or every vertex beyond reach (with
        the Reach above which the nearest one is reached).
    """
    if not counts['weighted']:
        sources = ", ".join(sorted({f"'{row['source']}'" for row in rows}))
        return f"No vertex has weight in {sources}."
    if keep >= 1.0:
        return "Source Keeps is 1, so nothing moves."
    if selected_only and counts['unselected'] == counts['weighted']:
        return "Only Selected Vertices is on, and no selected vertex has source weight."
    needed = min((row['needed'] for row in rows if row['needed'] is not None), default=None)
    if needed is None:
        return "Every vertex with source weight is beyond reach."
    return ("Every vertex with source weight is beyond reach. "
            f"Raise Reach above {reach_text(needed)}.")


def no_weight_note(row: dict, reach: float) -> str:
    """
    Say why one bone received no weight.

    Parameters
    ----------
    row : dict
        The bone's :func:`reach_report` entry.
    reach : float
        The run's Reach.

    Returns
    -------
    str
        "no vertex has weight in 'S'" when its source has none, "needs Reach
        above N" when its nearest source-weighted vertex is out of reach, or
        "no selected vertex within reach" otherwise.
    """
    if row['needed'] is None:
        return f"no vertex has weight in '{row['source']}'"
    if row['needed'] >= reach:
        return f"needs Reach above {reach_text(row['needed'])}"
    return "no selected vertex within reach"


# Why an armature's bones can't be clicked in Weight Paint, and the fix
ARMATURE_PROBLEMS = {
    'HIDDEN': "The armature is hidden",
    'UNSELECTABLE': "The armature can't be selected",
}
ARMATURE_FIXES = {
    'HIDDEN': "Unhide it in the Outliner",
    'UNSELECTABLE': "Turn its selection on in the Outliner",
}


def armature_problem(armature: bpy.types.Object) -> str | None:
    """
    Check that an armature can be selected, so it can enter Pose Mode.

    Parameters
    ----------
    armature : bpy.types.Object
        The mesh's armature.

    Returns
    -------
    str or None
        ``'HIDDEN'`` when it is not visible, ``'UNSELECTABLE'`` when its
        selection is disabled, or None when it can be selected.
    """
    if not armature.visible_get():
        return 'HIDDEN'
    if armature.hide_select:
        return 'UNSELECTABLE'
    return None


def enter_weight_paint_with(context: bpy.types.Context, obj: bpy.types.Object,
                            armature: bpy.types.Object) -> None:
    """
    Enter Weight Paint on a mesh with its armature selected too.

    Selecting the armature before entering Weight Paint puts it in Pose Mode,
    so its bones can be clicked and their selection shows.

    Parameters
    ----------
    context : bpy.types.Context
        The current context.
    obj : bpy.types.Object
        The mesh; it becomes active and ends in Weight Paint.
    armature : bpy.types.Object
        Its armature, which must pass :func:`armature_problem`.
    """
    if obj.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    armature.select_set(True)
    obj.select_set(True)
    context.view_layer.objects.active = obj
    bpy.ops.object.mode_set(mode='WEIGHT_PAINT')


# The last Check Reach result: {'key': what it was made with, 'rows': reach_report}
_reach_check: dict = {}


def reach_check_key(obj: bpy.types.Object, bones: list[bpy.types.Bone], props) -> tuple:
    """The mesh, bones and settings a Check Reach result was made with."""
    return (obj.name, tuple(bone.name for bone in bones), props.distribute_source,
            props.distribute_group, round(props.distribute_reach, 6))


def reach_check_state(obj: bpy.types.Object, bones: list[bpy.types.Bone],
                      props) -> tuple[str, list[dict]]:
    """
    Look up the last Check Reach result.

    Parameters
    ----------
    obj : bpy.types.Object
        The active mesh.
    bones : list of bpy.types.Bone
        The selected target bones.
    props : RigWeaverProperties
        The scene settings.

    Returns
    -------
    tuple of (str, list of dict)
        ``'none'`` before any check, ``'stale'`` when the mesh, the bones or
        the settings changed since, or ``'current'`` with its rows.
    """
    if not _reach_check:
        return 'none', []
    if _reach_check['key'] != reach_check_key(obj, bones, props):
        return 'stale', []
    return 'current', _reach_check['rows']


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
        "keeps its total weight. Select the new bones in Weight Paint mode with "
        "Ctrl+click"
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
        name="Source Keeps",
        description=(
            "How much of its weight the source bone keeps on vertices at a new "
            "bone. 0.3 keeps 30% and moves 70%; 0 moves all of it; 1 moves nothing. "
            "Further from the bones, less moves"
        ),
        default=0.3, min=0.0, max=1.0, subtype='FACTOR',
    )
    reach: FloatProperty(
        name="Reach (× Bone Length)",
        description=(
            "How far from each new bone vertices give it weight, as a multiple of "
            "that bone's length. At 1.5, a 0.2 m bone reaches 0.3 m. Raise it when "
            "a bone gets no weight; Check Reach shows how much"
        ),
        default=1.5, min=0.01, soft_max=5.0,
    )
    selected_only: BoolProperty(
        name="Only Selected Vertices",
        description=(
            "Change only the selected vertices (selected in Edit Mode, or with the "
            "vertex selection mask in Weight Paint). Off: every vertex within reach"
        ),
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
            rows = reach_report(obj, armature, plan, self.reach)
            reason = nothing_moved_reason(counts, rows, self.keep, self.selected_only)
            self.report({'WARNING'}, f"RigWeaver: {reason}")
            return {'CANCELLED'}
        empty = {name for name, weight in counts['received'].items() if weight <= 0.0}
        message = (
            f"RigWeaver: Moved weight on {counts['vertices']} vertices from "
            f"{counts['sources']} source group(s) to {counts['bones'] - len(empty)} bone(s)."
        )
        notes = []
        if empty:
            # Only the bones that got nothing are measured
            empty_plan = {source: [bone for bone in bones if bone.name in empty]
                          for source, bones in plan.items()}
            rows = reach_report(obj, armature,
                                {source: bones for source, bones in empty_plan.items() if bones},
                                self.reach)
            listed = ", ".join(f"{row['bone']} ({no_weight_note(row, self.reach)})"
                               for row in rows[:3])
            more = f", and {len(rows) - 3} more" if len(rows) > 3 else ""
            notes.append(f"{len(rows)} bone(s) got no weight: {listed}{more}.")
        if ignored:
            notes.append(f"Ignored {len(ignored)} non-deform bone(s).")
        if notes:
            self.report({'WARNING'}, " ".join([message] + notes))
        else:
            self.report({'INFO'}, message)
        return {'FINISHED'}


class RIG_WEAVER_OT_distribute_check_reach(Operator):
    """Show which selected bones are too far from vertices with source weight"""
    bl_idname = "rig_weaver.distribute_check_reach"
    bl_label = "Check Reach"
    bl_description = (
        "For each selected bone, check whether vertices with source weight are "
        "within its reach, and show the Reach a bone needs when they are not. "
        "Changes nothing"
    )

    @classmethod
    def poll(cls, context):
        return RIG_WEAVER_OT_distribute_weights.poll(context)

    def execute(self, context):
        obj = context.object
        props = context.scene.rig_weaver_props
        armature = mesh_armature(obj)
        if armature is None:
            self.report({'ERROR'}, "RigWeaver: The mesh has no armature.")
            return {'CANCELLED'}
        bones, _ = target_bones(armature)
        if not bones:
            self.report({'ERROR'}, "RigWeaver: Select one or more deform bones.")
            return {'CANCELLED'}
        try:
            plan = sources_for(bones, props.distribute_source, props.distribute_group)
        except ValueError as error:
            self.report({'ERROR'}, f"RigWeaver: {error}")
            return {'CANCELLED'}
        rows = reach_report(obj, armature, plan, props.distribute_reach)
        _reach_check.clear()
        _reach_check.update(key=reach_check_key(obj, bones, props), rows=rows)
        reaching = sum(row['reaches'] for row in rows)
        self.report(
            {'INFO'} if reaching == len(rows) else {'WARNING'},
            f"RigWeaver: {reaching} of {len(rows)} bone(s) reach vertices with source weight.",
        )
        return {'FINISHED'}


class RIG_WEAVER_OT_weight_paint_bones(Operator):
    """Enter Weight Paint with the mesh's armature selected, so bones can be clicked"""
    bl_idname = "rig_weaver.weight_paint_bones"
    bl_label = "Enter Weight Paint"
    bl_description = (
        "Select the mesh's armature together with the mesh and enter Weight Paint, "
        "so Ctrl+click selects bones"
    )
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return RIG_WEAVER_OT_distribute_weights.poll(context)

    def execute(self, context):
        obj = context.object
        armature = mesh_armature(obj)
        if armature is None:
            self.report({'ERROR'}, "RigWeaver: The mesh has no armature.")
            return {'CANCELLED'}
        problem = armature_problem(armature)
        if problem:
            self.report({'ERROR'},
                        f"RigWeaver: {ARMATURE_PROBLEMS[problem]}. {ARMATURE_FIXES[problem]}.")
            return {'CANCELLED'}
        enter_weight_paint_with(context, obj, armature)
        return {'FINISHED'}


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

classes = (
    RIG_WEAVER_OT_distribute_weights,
    RIG_WEAVER_OT_distribute_check_reach,
    RIG_WEAVER_OT_weight_paint_bones,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
