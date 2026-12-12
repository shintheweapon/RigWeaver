"""
Bone Length for RigWeaver: give the selected bones one length, or scale each
bone's length by a factor.

Each bone keeps its head, direction and roll; Blender moves the tail. Children
with Connected on are disconnected first, so they stay where they are (Blender
would otherwise move a connected child's head with its parent's tail). With the
armature's X-Axis Mirror on, Blender also changes each bone's mirror bone, so
the mirror bones' connected children are disconnected too.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import bpy
from bpy.props import EnumProperty, FloatProperty
from bpy.types import Operator


MODE_ITEMS = [
    ('SET', "Set Length", "Every selected bone gets the same length"),
    ('SCALE', "Scale Length", "Each selected bone's length is multiplied by the factor"),
]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

@dataclass
class LengthResult:
    """What ``_set_lengths`` did."""
    changed: list[str] = field(default_factory=list)
    disconnected: list[str] = field(default_factory=list)


def _mirror_bones(armature: bpy.types.Armature, bones) -> list:
    """
    Find the mirror bones Blender changes along with ``bones``.

    Parameters
    ----------
    armature : bpy.types.Armature
        The armature data in Edit Mode.
    bones : list of bpy.types.EditBone
        The selected bones.

    Returns
    -------
    list of bpy.types.EditBone
        With X-Axis Mirror on, each bone's mirror bone (by its flipped name,
        e.g. ``arm.L`` and ``arm.R``) that exists and is not in ``bones``;
        otherwise an empty list.
    """
    if not armature.use_mirror_x:
        return []
    names = {bone.name for bone in bones}
    mirrors = []
    for bone in bones:
        name = bpy.utils.flip_name(bone.name)
        if name != bone.name and name not in names and name in armature.edit_bones:
            mirrors.append(armature.edit_bones[name])
            names.add(name)
    return mirrors


def _set_lengths(armature: bpy.types.Armature, bones, mode: str, length: float,
                 factor: float) -> LengthResult:
    """
    Change the bones' lengths, keeping their connected children in place.

    Parameters
    ----------
    armature : bpy.types.Armature
        The armature data in Edit Mode.
    bones : list of bpy.types.EditBone
        The bones to change.
    mode : str
        ``'SET'``: every bone gets ``length``. ``'SCALE'``: each bone's length
        is multiplied by ``factor``.
    length : float
        The length for ``'SET'``.
    factor : float
        The factor for ``'SCALE'``.

    Returns
    -------
    LengthResult
        The bones changed and the child bones disconnected.
    """
    result = LengthResult()
    # Every target first: with X-Axis Mirror on, setting one side also sets
    # the other, so a bone-by-bone scale would apply twice
    targets = [(bone, length if mode == 'SET' else bone.length * factor) for bone in bones]
    for bone in list(bones) + _mirror_bones(armature, bones):
        for child in bone.children:
            if child.use_connect:
                child.use_connect = False
                result.disconnected.append(child.name)
    for bone, target in targets:
        bone.length = target
        result.changed.append(bone.name)
    return result


# ---------------------------------------------------------------------------
# Operator
# ---------------------------------------------------------------------------

class RIG_WEAVER_OT_set_bone_length(Operator):
    """Change the length of the selected bones"""
    bl_idname = "rig_weaver.set_bone_length"
    bl_label = "Set Bone Length"
    bl_description = (
        "Change the length of the selected bones. Each bone keeps its head and "
        "direction; connected children are disconnected first so they stay in place"
    )
    bl_options = {'REGISTER', 'UNDO'}

    mode: EnumProperty(
        name="Mode",
        description="Give every selected bone one length, or scale each bone's own length",
        items=MODE_ITEMS,
        default='SET',
    )
    length: FloatProperty(
        name="Length",
        description="The length every selected bone gets",
        default=0.1, min=0.0001, subtype='DISTANCE', unit='LENGTH',
    )
    factor: FloatProperty(
        name="Factor",
        description="What each selected bone's length is multiplied by",
        default=0.5, min=0.0001,
    )

    @classmethod
    def poll(cls, context):
        return (context.object is not None
                and context.object.type == 'ARMATURE'
                and context.mode == 'EDIT_ARMATURE')

    def draw(self, context):
        # Adjust Last Operation: only the value the mode uses
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False
        layout.prop(self, "mode")
        layout.prop(self, "length" if self.mode == 'SET' else "factor")

    def execute(self, context):
        bones = list(context.selected_editable_bones)
        if not bones:
            self.report({'WARNING'}, "RigWeaver: Select one or more bones.")
            return {'CANCELLED'}
        result = _set_lengths(context.object.data, bones, self.mode, self.length, self.factor)
        message = f"RigWeaver: Changed the length of {len(result.changed)} bone(s)."
        if result.disconnected:
            message += (
                f" Disconnected {len(result.disconnected)} child bone(s) so they stay in "
                "place; Connect to Child can join them again."
            )
        self.report({'INFO'}, message)
        return {'FINISHED'}


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

classes = (RIG_WEAVER_OT_set_bone_length,)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
