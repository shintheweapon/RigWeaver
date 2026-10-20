"""
RigWeaver
Bone extraction and simulation proxy mesh tools.
"""

bl_info = {
    "name": "RigWeaver",
    "author": "theweapon",
    "version": (0, 2, 0),
    "blender": (4, 5, 0),
    "location": "View3D > Sidebar > RigWeaver",
    "description": "Bone extraction and simulation proxy mesh tools",
    "category": "Rigging",
}

if "bpy" in locals():
    import importlib
    from . import operators, prefs, ui, translations
    importlib.reload(prefs)
    importlib.reload(operators.extract_ops)
    importlib.reload(operators.mesh_gen_ops)
    importlib.reload(operators.rig_from_mesh_ops)
    importlib.reload(operators.vg_select_ops)
    importlib.reload(operators.weight_transfer_ops)
    importlib.reload(operators.connect_bones_ops)
    importlib.reload(operators.vg_clean_ops)
    importlib.reload(operators)
    importlib.reload(ui.panel)
    importlib.reload(ui)
    importlib.reload(translations)
else:
    from . import operators, prefs, ui, translations

import bpy


def register():
    bpy.app.translations.register(__name__, translations.translations_dict)
    bpy.utils.register_class(prefs.RIG_WEAVER_preferences)
    operators.register()
    ui.register()


def unregister():
    ui.unregister()
    operators.unregister()
    bpy.utils.unregister_class(prefs.RIG_WEAVER_preferences)
    bpy.app.translations.unregister(__name__)


if __name__ == "__main__":
    register()
