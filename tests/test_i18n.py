# Tests for the Simplified Chinese interface of Transfer Weights and Connect to
# Child: every text they show has a translation in the context Blender looks it
# up in

import unittest

import bpy

from src import prefs

# Texts the panels pass through iface_ (default context)
PANEL_LABELS = (
    "Transfer Weights", "Requires Object Mode", "Enter Object Mode",
    "Connect to Child", "Requires Edit Mode", "Enter Edit Mode",
    "Remove Empty Groups", "Distribute Weights", "Requires Object Mode or Weight Paint",
    "Check Reach", "Enter Weight Paint", "Make Bones Selectable",
    "The mesh has no armature", "Select the new bones in Weight Paint",
    "The armature isn't selected", "The armature is hidden",
    "The armature can't be selected", "Unhide it in the Outliner",
    "Turn its selection on in the Outliner",
    "Ctrl+click the new bones", "{source} → {count} bone(s)", "+{count} more",
    "Settings changed: check again", "{reaching} of {total} bones reach source weight",
    "{bone}: no source weight", "{bone}: needs Reach above {reach}",
    "Select Used Bones", "Bone Length", "Set Bone Length",
    "Convex Collidable", "Select the vertices to cover", "Make Convex Collidable",
)
COMMANDS = ("transfer_weights", "connect_to_child", "remove_empty_groups",
            "distribute_weights", "distribute_check_reach", "weight_paint_bones",
            "select_used_bones", "set_bone_length", "make_convex_collidable")


def missing_translations():
    """
    List the Transfer Weights and Connect to Child texts that stay English in
    Chinese.

    Option names and tooltips and their choices are looked up in the option's
    own context, the command label under 'Operator', the command tooltip and
    panel labels with no context.

    Returns
    -------
    list of str
        "kind: text" for each text without a translation.
    """
    tr = bpy.app.translations
    missing = []

    def check(kind, text, translate):
        if text and translate(text) == text:
            missing.append(f"{kind}: {text}")

    scene_options = [p for p in bpy.context.scene.rig_weaver_props.bl_rna.properties
                     if p.identifier.startswith(('transfer_', 'clean_', 'distribute_', 'length_',
                                                   'mesh_ribbon_', 'collidable_'))]
    preference_options = [p for p in prefs.RIG_WEAVER_preferences.bl_rna.properties
                          if p.identifier.startswith('connect_')]
    # Adjust Last Operation shows the commands' own options
    command_options = [p for name in COMMANDS
                       for p in getattr(bpy.ops.rig_weaver, name).get_rna_type().properties
                       if p.identifier != 'rna_type']
    for prop in scene_options + preference_options + command_options:
        ctx = prop.translation_context
        check('option', prop.name, lambda t: tr.pgettext_iface(t, ctx))
        check('option tooltip', prop.description, lambda t: tr.pgettext_tip(t, ctx))
        if prop.type == 'ENUM':
            for item in prop.enum_items:
                check('choice', item.name, lambda t: tr.pgettext_iface(t, ctx))
                check('choice tooltip', item.description, lambda t: tr.pgettext_tip(t, ctx))
    for name in COMMANDS:
        rna = getattr(bpy.ops.rig_weaver, name).get_rna_type()
        check('command', rna.name, lambda t: tr.pgettext_iface(t, 'Operator'))
        check('command tooltip', rna.description, tr.pgettext_tip)
    for label in PANEL_LABELS:
        check('panel', label, tr.pgettext_iface)
    return sorted(set(missing))


class ChineseTests(unittest.TestCase):

    def setUp(self):
        view = bpy.context.preferences.view
        self.saved = (view.language, view.use_translate_interface, view.use_translate_tooltips)
        view.language = 'zh_HANS'
        view.use_translate_interface = True
        view.use_translate_tooltips = True

    def tearDown(self):
        view = bpy.context.preferences.view
        view.language, view.use_translate_interface, view.use_translate_tooltips = self.saved

    def test_new_texts_have_chinese(self):
        self.assertEqual(missing_translations(), [])

    def test_every_command_in_its_own_context(self):
        # Blender translates a command's tooltip, and its name in menus and F3
        # search, in the command's translation context ("Operator"), not the
        # default one
        tr = bpy.app.translations
        missing = []
        for name in dir(bpy.ops.rig_weaver):
            rna = getattr(bpy.ops.rig_weaver, name).get_rna_type()
            ctx = rna.translation_context
            if tr.pgettext_iface(rna.name, ctx) == rna.name:
                missing.append(f"name: {name}")
            if tr.pgettext_tip(rna.description, ctx) == rna.description:
                missing.append(f"tooltip: {name}")
        self.assertEqual(missing, [])


if __name__ == '__main__':
    unittest.main()
