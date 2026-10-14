# RigWeaver's add-on preferences: options Blender remembers between sessions
# (when it saves its preferences)

from typing import Optional

import bpy
from bpy.props import BoolProperty

# Used when the add-on has no preferences entry (for example in tests)
DEFAULT_SET_CONNECTED = True


class RIG_WEAVER_preferences(bpy.types.AddonPreferences):
    """Options of the RigWeaver add-on"""
    bl_idname = __package__

    connect_set_connected: BoolProperty(
        name="Set Connected",
        description=(
            "After Connect to Child moves a bone's tail onto its child's head, "
            "also tick the child's Connected option"
        ),
        default=DEFAULT_SET_CONNECTED,
    )

    def draw(self, context):
        self.layout.prop(self, "connect_set_connected")


def get(context: bpy.types.Context) -> Optional[RIG_WEAVER_preferences]:
    """
    Find the add-on's preferences.

    Parameters
    ----------
    context : bpy.types.Context
        Current Blender context.

    Returns
    -------
    RIG_WEAVER_preferences or None
        The preferences, or None when the add-on has no preferences entry.
    """
    addon = context.preferences.addons.get(__package__)
    return addon.preferences if addon is not None else None


def set_connected(context: bpy.types.Context) -> bool:
    """
    Read the Set Connected choice of Connect to Child.

    Parameters
    ----------
    context : bpy.types.Context
        Current Blender context.

    Returns
    -------
    bool
        The saved choice, or the default (on) when the add-on has no
        preferences entry.
    """
    options = get(context)
    return options.connect_set_connected if options is not None else DEFAULT_SET_CONNECTED
