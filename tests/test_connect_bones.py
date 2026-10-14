# Tests for Connect to Child: selected bones' tails move onto their children's heads

import unittest

import bpy

from src import prefs
from src.operators import connect_bones_ops

PACKAGE = 'src'


def new_scene():
    """Empty the current file."""
    bpy.ops.wm.read_factory_settings(use_empty=True)


def preferences_entry(test):
    """
    Give the add-on a preferences entry, as Blender does when it is enabled.

    Parameters
    ----------
    test : unittest.TestCase
        The entry is removed again when this test ends.

    Returns
    -------
    bpy.types.AddonPreferences
        The add-on's preferences.
    """
    addons = bpy.context.preferences.addons
    if PACKAGE not in addons.keys():
        addons.new().module = PACKAGE
    test.addCleanup(lambda: addons.remove(addons[PACKAGE]) if PACKAGE in addons.keys() else None)
    return addons[PACKAGE].preferences


def armature_in_edit_mode():
    """
    Create an armature, in Edit Mode, with:

    - a chain ``a`` > ``b`` > ``c`` with a gap between each tail and the next head;
    - ``fork`` with two children ``f1`` and ``f2``;
    - ``z`` whose only child ``zc`` starts at ``z``'s head;
    - ``end`` with no child.

    Returns
    -------
    bpy.types.Object
        The armature, active, in Edit Mode, with nothing selected.
    """
    arm_data = bpy.data.armatures.new("Arm")
    arm_obj = bpy.data.objects.new("Arm", arm_data)
    bpy.context.scene.collection.objects.link(arm_obj)
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode='EDIT')
    bones = arm_data.edit_bones

    def bone(name, head, tail, parent=None):
        eb = bones.new(name)
        eb.head, eb.tail, eb.parent = head, tail, parent
        return eb

    a = bone("a", (0, 0, 0), (0, 0, 0.8))
    b = bone("b", (0, 0.2, 1), (0, 0.2, 1.8), a)
    bone("c", (0, 0.4, 2), (0, 0.4, 2.7), b)
    fork = bone("fork", (2, 0, 0), (2, 0, 1))
    bone("f1", (2, -0.3, 1.2), (2, -0.3, 2), fork)
    bone("f2", (2, 0.3, 1.2), (2, 0.3, 2), fork)
    z = bone("z", (3, 0, 0), (3, 0, 1))
    bone("zc", (3, 0, 0), (3, 0, -1), z)
    bone("end", (4, 0, 0), (4, 0, 1))
    select(arm_obj, ())
    return arm_obj


def select(arm_obj, names):
    """Select exactly the named edit bones (bodies only)."""
    for eb in arm_obj.data.edit_bones:
        eb.select = eb.name in names
        eb.select_head = eb.select_tail = False


def ends(arm_obj):
    """Return {bone name: (head, tail)} as tuples, for comparing."""
    return {eb.name: (tuple(eb.head), tuple(eb.tail)) for eb in arm_obj.data.edit_bones}


class ConnectToChildTest(unittest.TestCase):

    def setUp(self):
        new_scene()
        self.arm_obj = armature_in_edit_mode()
        self.bones = self.arm_obj.data.edit_bones

    def test_chain_tails_move_to_child_heads(self):
        select(self.arm_obj, ("a", "b"))
        before = ends(self.arm_obj)
        self.assertEqual(bpy.ops.rig_weaver.connect_to_child(), {'FINISHED'})
        self.assertEqual(tuple(self.bones["a"].tail), tuple(self.bones["b"].head))
        self.assertEqual(tuple(self.bones["b"].tail), tuple(self.bones["c"].head))
        self.assertTrue(self.bones["b"].use_connect)
        self.assertTrue(self.bones["c"].use_connect)
        for name, (head, _) in before.items():
            self.assertEqual(tuple(self.bones[name].head), head, name)

    def test_result_stays_after_leaving_edit_mode(self):
        select(self.arm_obj, ("a",))
        bpy.ops.rig_weaver.connect_to_child()
        bpy.ops.object.mode_set(mode='OBJECT')
        bpy.ops.object.mode_set(mode='EDIT')
        bones = self.arm_obj.data.edit_bones
        self.assertLess((bones["a"].tail - bones["b"].head).length, 1e-6)
        self.assertTrue(bones["b"].use_connect)

    def test_set_connected_off(self):
        preferences_entry(self).connect_set_connected = False
        select(self.arm_obj, ("a", "b"))
        bpy.ops.rig_weaver.connect_to_child()
        self.assertEqual(tuple(self.bones["a"].tail), tuple(self.bones["b"].head))
        self.assertFalse(self.bones["b"].use_connect)
        self.assertFalse(self.bones["c"].use_connect)

    def test_no_preferences_entry_means_set_connected(self):
        self.assertIsNone(prefs.get(bpy.context))
        self.assertTrue(prefs.set_connected(bpy.context))

    def test_skipped_and_untouched_bones(self):
        select(self.arm_obj, ("a", "fork", "z", "end"))
        before = ends(self.arm_obj)
        result = connect_bones_ops._connect_tails_to_children(
            list(bpy.context.selected_editable_bones), True)
        self.assertEqual(result.connected, ["a"])
        self.assertEqual(result.several_children, ["fork"])
        self.assertEqual(result.zero_length, ["z"])
        self.assertEqual(result.no_child, 1)
        after = ends(self.arm_obj)
        for name in before:
            if name != "a":
                self.assertEqual(after[name], before[name], name)

    def test_nothing_to_connect_cancels(self):
        select(self.arm_obj, ("fork", "end"))
        before = ends(self.arm_obj)
        # A warning report, not an error, so the call returns instead of raising
        self.assertEqual(bpy.ops.rig_weaver.connect_to_child(), {'CANCELLED'})
        self.assertEqual(ends(self.arm_obj), before)

    def test_poll_needs_edit_mode(self):
        bpy.ops.object.mode_set(mode='OBJECT')
        self.assertFalse(bpy.ops.rig_weaver.connect_to_child.poll())
        bpy.ops.object.mode_set(mode='POSE')
        self.assertFalse(bpy.ops.rig_weaver.connect_to_child.poll())


if __name__ == '__main__':
    unittest.main()
