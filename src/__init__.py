"""
RigWeaver
Bone extraction and simulation proxy mesh tools.
"""

bl_info = {
    "name": "RigWeaver",
    "author": "shintheweapon",
    "version": (0, 2, 0),
    "blender": (4, 5, 0),
    "location": "View3D > Sidebar > RigWeaver",
    "description": "Bone extraction and simulation proxy mesh tools",
    "category": "Rigging",
}

if "bpy" in locals():
    import importlib
    from . import mesh_geometry, operators, prefs, properties, ui, translations
    importlib.reload(prefs)
    importlib.reload(mesh_geometry)
    importlib.reload(operators.extract_ops)
    importlib.reload(operators.mesh_gen_ops)
    importlib.reload(operators.rig_from_mesh_ops)
    importlib.reload(operators.vg_select_ops)
    importlib.reload(operators.weight_transfer_ops)
    importlib.reload(operators.connect_bones_ops)
    # vg_clean_ops imports from distribute_weights_ops, so after it
    importlib.reload(operators.distribute_weights_ops)
    importlib.reload(operators.vg_clean_ops)
    importlib.reload(operators.bone_length_ops)
    importlib.reload(operators.collidable_ops)
    importlib.reload(operators)
    # After the operators, as it imports bone_length_ops
    importlib.reload(properties)
    importlib.reload(ui.panel)
    importlib.reload(ui)
    importlib.reload(translations)
else:
    from . import operators, prefs, properties, ui, translations

import bpy


def register():
    bpy.utils.register_class(prefs.RIG_WEAVER_preferences)
    properties.register()
    operators.register()
    ui.register()
    # After the commands, so their names and tooltips can be added in the
    # context Blender looks them up in
    commands = [getattr(bpy.ops.rig_weaver, name).get_rna_type()
                for name in dir(bpy.ops.rig_weaver)]
    bpy.app.translations.register(__name__, {
        locale: translations.with_command_entries(table, commands)
        for locale, table in translations.translations_dict.items()
    })


def unregister():
    bpy.app.translations.unregister(__name__)
    ui.unregister()
    operators.unregister()
    properties.unregister()
    bpy.utils.unregister_class(prefs.RIG_WEAVER_preferences)


if __name__ == "__main__":
    register()
