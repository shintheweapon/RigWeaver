"""
Connect to Child for RigWeaver: move each selected bone's tail onto its
child's head, so the child stays where it is.

Blender's own Connect (Ctrl+P > Connected, or the Connected checkbox) moves
the child's head to the parent's tail instead.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import bpy
from bpy.types import Operator

from .. import prefs


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

@dataclass
class ConnectResult:
    """What ``_connect_tails_to_children`` did."""
    connected: list[str] = field(default_factory=list)
    several_children: list[str] = field(default_factory=list)
    zero_length: list[str] = field(default_factory=list)
    no_child: int = 0


def _connect_tails_to_children(bones, set_connected: bool) -> ConnectResult:
    """
    Move each bone's tail onto the head of its only child.

    Parameters
    ----------
    bones : iterable of bpy.types.EditBone
        The bones whose tails move (Edit Mode).
    set_connected : bool
        Also tick the child's Connected option. Nothing moves when it is set,
        because the tail is already on the child's head.

    Returns
    -------
    ConnectResult
        The bones that were moved, and those left alone: with several
        children, with a child starting at the bone's own head (the bone would
        have zero length), or with no child.
    """
    result = ConnectResult()
    for bone in bones:
        children = bone.children
        if not children:
            result.no_child += 1
            continue
        if len(children) > 1:
            result.several_children.append(bone.name)
            continue
        child = children[0]
        if (child.head - bone.head).length < 1e-6:
            result.zero_length.append(bone.name)
            continue
        bone.tail = child.head.copy()
        if set_connected:
            child.use_connect = True
        result.connected.append(bone.name)
    return result


# ---------------------------------------------------------------------------
# Operator
# ---------------------------------------------------------------------------

class BONE_OT_connect_to_child(Operator):
    """Move each selected bone's tail onto its child's head"""
    bl_idname = "rig_weaver.connect_to_child"
    bl_label = "Connect to Child"
    bl_description = (
        "Move each selected bone's tail onto the head of its only child, so the "
        "child stays where it is. Bones with several children are skipped"
    )
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return (context.object is not None
                and context.object.type == 'ARMATURE'
                and context.mode == 'EDIT_ARMATURE')

    def execute(self, context):
        result = _connect_tails_to_children(
            list(context.selected_editable_bones), prefs.set_connected(context))

        skipped = []
        if result.several_children:
            skipped.append("several children: " + ", ".join(sorted(result.several_children)))
        if result.zero_length:
            skipped.append("child starts at the bone's head: " + ", ".join(sorted(result.zero_length)))

        if not result.connected:
            message = "RigWeaver: No selected bone with one child to connect."
            if skipped:
                message += " Skipped (" + "; ".join(skipped) + ")."
            self.report({'WARNING'}, message)
            return {'CANCELLED'}

        message = f"RigWeaver: Connected {len(result.connected)} bone(s)."
        if skipped:
            message += " Skipped (" + "; ".join(skipped) + ")."
        self.report({'WARNING'} if skipped else {'INFO'}, message)
        return {'FINISHED'}


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

classes = (BONE_OT_connect_to_child,)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
