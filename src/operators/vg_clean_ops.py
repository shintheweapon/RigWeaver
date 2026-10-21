"""
Remove Empty Groups and Select Used Bones for RigWeaver.

Remove Empty Groups deletes the vertex groups of the selected meshes that hold
no weight. A group is empty when no vertex has a weight above 0 in it: it has
no vertices, or all of them are at 0. Locked groups, and groups that a
modifier, physics or particle setting, shape key or Geometry Nodes attribute
input names, can be kept even when empty.

Select Used Bones selects the deform bones whose groups hold weight on the
selected meshes, and deselects the other bones of those armatures.
"""
from __future__ import annotations

import bpy
from bpy.types import Operator

from .distribute_weights_ops import (
    ARMATURE_FIXES, ARMATURE_PROBLEMS, armature_problem, enter_weight_paint_with,
)
from .weight_transfer_ops import _source_armatures


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def group_max_weights(obj: bpy.types.Object) -> dict[int, float]:
    """
    Find the highest weight of each vertex group of a mesh.

    Parameters
    ----------
    obj : bpy.types.Object
        A mesh object; its mesh data must be current (Object Mode).

    Returns
    -------
    dict of int to float
        Group index to its highest weight, for every group with at least one
        assigned vertex. Groups with no vertices are absent.
    """
    highest: dict[int, float] = {}
    for vertex in obj.data.vertices:
        for element in vertex.groups:
            if element.weight > highest.get(element.group, -1.0):
                highest[element.group] = element.weight
    return highest


def _named_groups(struct, depth: int = 0) -> set[str]:
    """Names in the string settings of ``struct`` whose identifier mentions
    ``vertex_group``, one level into its non-ID pointer settings."""
    names: set[str] = set()
    for prop in struct.bl_rna.properties:
        if prop.type == 'STRING' and 'vertex_group' in prop.identifier:
            value = getattr(struct, prop.identifier, "")
            if value:
                names.add(value)
        elif prop.type == 'POINTER' and depth == 0 and prop.identifier != 'rna_type':
            sub = getattr(struct, prop.identifier, None)
            if sub is not None and not isinstance(sub, bpy.types.ID) and hasattr(sub, 'bl_rna'):
                names |= _named_groups(sub, depth + 1)
    return names


def used_group_names(obj: bpy.types.Object) -> set[str]:
    """
    List the vertex group names that something on the object refers to.

    Parameters
    ----------
    obj : bpy.types.Object
        A mesh object.

    Returns
    -------
    set of str
        Names set in its modifiers' vertex group settings (with their physics
        and particle settings one level down), in its shape keys, and in its
        Geometry Nodes modifier inputs that read an attribute.
    """
    names: set[str] = set()
    for modifier in obj.modifiers:
        names |= _named_groups(modifier)
        if modifier.type == 'NODES':
            for key in modifier.keys():
                if key.endswith('_attribute_name'):
                    socket = key[:-len('_attribute_name')]
                    if modifier.get(socket + '_use_attribute') and modifier[key]:
                        names.add(modifier[key])
    keys = obj.data.shape_keys
    if keys is not None:
        names |= {block.vertex_group for block in keys.key_blocks if block.vertex_group}
    return names


def empty_groups(obj: bpy.types.Object, keep_locked: bool,
                 keep_used: bool) -> tuple[list[str], list[str]]:
    """
    Sort a mesh's empty vertex groups into those to remove and those to keep.

    Parameters
    ----------
    obj : bpy.types.Object
        A mesh object in Object Mode.
    keep_locked : bool
        Keep empty groups that are locked.
    keep_used : bool
        Keep empty groups that :func:`used_group_names` lists.

    Returns
    -------
    tuple of (list of str, list of str)
        The names to remove and the names kept, each in group order.
    """
    highest = group_max_weights(obj)
    used = used_group_names(obj) if keep_used else set()
    removable: list[str] = []
    kept: list[str] = []
    for group in obj.vertex_groups:
        if highest.get(group.index, 0.0) > 0.0:
            continue
        if (keep_locked and group.lock_weight) or group.name in used:
            kept.append(group.name)
        else:
            removable.append(group.name)
    return removable, kept


def _selected_meshes(context) -> list[bpy.types.Object]:
    """The selected mesh objects."""
    return [obj for obj in context.selected_objects if obj.type == 'MESH']


def used_bones(meshes: list[bpy.types.Object]) -> dict[bpy.types.Object, set[str]]:
    """
    Find the deform bones whose vertex groups hold weight on the given meshes.

    Parameters
    ----------
    meshes : list of bpy.types.Object
        Mesh objects in Object Mode or Weight Paint mode.

    Returns
    -------
    dict of bpy.types.Object to set of str
        Each armature that deforms one of the meshes, to the names of its
        bones with Deform on whose group has a weight above 0 on any of the
        meshes it deforms. An armature with no such bone maps to an empty set.
    """
    used: dict[bpy.types.Object, set[str]] = {}
    for obj in meshes:
        names = {obj.vertex_groups[index].name
                 for index, weight in group_max_weights(obj).items() if weight > 0.0}
        for armature in _source_armatures(obj):
            deform = {bone.name for bone in armature.data.bones if bone.use_deform}
            used.setdefault(armature, set()).update(names & deform)
    return used


def _meshes_for_selection(context) -> list[bpy.types.Object]:
    """The selected meshes, with the active object first when it is a mesh."""
    meshes = _selected_meshes(context)
    active = context.object
    if active is not None and active.type == 'MESH' and active not in meshes:
        meshes.insert(0, active)
    return meshes


# ---------------------------------------------------------------------------
# Operator
# ---------------------------------------------------------------------------

class RIG_WEAVER_OT_remove_empty_groups(Operator):
    """Delete the vertex groups of the selected meshes in which no vertex has a weight above 0"""
    bl_idname = "rig_weaver.remove_empty_groups"
    bl_label = "Remove Empty Groups"
    bl_description = (
        "Delete the vertex groups of the selected meshes in which no vertex has a "
        "weight above 0"
    )
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT' and bool(_selected_meshes(context))

    def execute(self, context):
        props = context.scene.rig_weaver_props
        meshes = _selected_meshes(context)
        removed = kept = cleaned = 0
        for obj in meshes:
            names, keep = empty_groups(obj, props.clean_keep_locked, props.clean_keep_used)
            for name in names:
                obj.vertex_groups.remove(obj.vertex_groups[name])
            removed += len(names)
            kept += len(keep)
            cleaned += bool(names)

        if not removed:
            self.report({'WARNING'}, f"RigWeaver: No empty groups to remove (kept {kept}).")
            return {'CANCELLED'}
        self.report(
            {'INFO'},
            f"RigWeaver: Removed {removed} empty group(s) from {cleaned} mesh(es); kept {kept}.",
        )
        return {'FINISHED'}


class RIG_WEAVER_OT_select_used_bones(Operator):
    """Select the deform bones whose vertex groups hold weight on the selected meshes"""
    bl_idname = "rig_weaver.select_used_bones"
    bl_label = "Select Used Bones"
    bl_description = (
        "Select the deform bones whose vertex groups have a weight above 0 on the "
        "selected meshes, and deselect the other bones of their armatures. From "
        "Object Mode it switches the armature to Pose Mode; in Weight Paint it also "
        "selects the armature, so the selected bones show"
    )
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return (context.mode in ('OBJECT', 'PAINT_WEIGHT')
                and bool(_meshes_for_selection(context)))

    def execute(self, context):
        used = used_bones(_meshes_for_selection(context))
        if not used:
            self.report({'WARNING'}, "RigWeaver: No selected mesh has an armature.")
            return {'CANCELLED'}
        if not any(used.values()):
            self.report({'WARNING'},
                        "RigWeaver: No vertex group with weight matches a deform bone.")
            return {'CANCELLED'}

        for armature, names in used.items():
            for bone in armature.data.bones:
                bone.select = bone.name in names
                bone.select_head = bone.select_tail = bone.select
        summary = ", ".join(f"{len(names)} in '{armature.name}'" for armature, names in used.items())
        shown, problems = _show_selection(context, list(used))
        message = " ".join(part for part in (
            f"RigWeaver: Selected used deform bones: {summary}.", shown, *problems) if part)
        if problems:
            self.report({'WARNING'}, message)
        else:
            self.report({'INFO'}, message)
        return {'FINISHED'}


def _show_selection(context, armatures: list[bpy.types.Object]) -> tuple[str, list[str]]:
    """
    Switch to where the armatures' bone selection shows.

    From Object Mode, the armatures that can be selected enter Pose Mode
    together (the first becomes active; the meshes are deselected, so only the
    armatures stay selected). In Weight
    Paint, the active mesh's armature is selected and Weight Paint entered
    again when that armature is not in Pose Mode yet.

    Parameters
    ----------
    context : bpy.types.Context
        The current context, in Object Mode or Weight Paint.
    armatures : list of bpy.types.Object
        The armatures whose bones were selected.

    Returns
    -------
    tuple of (str, list of str)
        A sentence saying where the selection shows, and one sentence for each
        armature that cannot be selected (hidden, or selection disabled).
    """
    problems = {armature: armature_problem(armature) for armature in armatures}
    notes = [f"'{armature.name}': {ARMATURE_PROBLEMS[problem]}. {ARMATURE_FIXES[problem]}."
             for armature, problem in problems.items() if problem]
    showable = [armature for armature in armatures if not problems[armature]]

    if context.mode == 'OBJECT':
        if not showable:
            return "", notes
        for obj in context.selected_objects:
            if obj.type == 'MESH':
                obj.select_set(False)
        for armature in showable:
            armature.select_set(True)
        context.view_layer.objects.active = showable[0]
        bpy.ops.object.mode_set(mode='POSE')
        return "Showing them in Pose Mode.", notes

    # Weight Paint: the active mesh's armature has to be in Pose Mode
    obj = context.object
    own = [armature for armature in _source_armatures(obj) if armature in armatures]
    if not own or own[0] not in showable:
        return "", notes
    if own[0].mode != 'POSE':
        enter_weight_paint_with(context, obj, own[0])
    return "Showing them in Weight Paint.", notes


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

classes = (RIG_WEAVER_OT_remove_empty_groups, RIG_WEAVER_OT_select_used_bones)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
