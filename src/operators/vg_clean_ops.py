"""
Remove Empty Groups for RigWeaver: delete the vertex groups of the selected
meshes that hold no weight.

A group is empty when no vertex has a weight above 0 in it: it has no
vertices, or all of them are at 0. Locked groups, and groups that a modifier,
physics or particle setting, shape key or Geometry Nodes attribute input names,
can be kept even when empty.
"""
from __future__ import annotations

import bpy
from bpy.types import Operator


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


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

classes = (RIG_WEAVER_OT_remove_empty_groups,)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
