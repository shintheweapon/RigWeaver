# Tests for Bone Length: selected bones get one length, or their lengths are
# scaled; heads, directions and roll stay, and connected children stay in place

import unittest

import bpy
from mathutils import Vector


def new_scene():
    """Empty the current file."""
    bpy.ops.wm.read_factory_settings(use_empty=True)


def armature_in_edit_mode():
    """
    Create an armature, in Edit Mode, with:

    - ``a`` (0,0,0)-(0,0,1), roll 0.3, with a connected child ``b``
      (0,0,1)-(0,1,2) and an unconnected child ``c`` (0,0,1)-(1,0,1);
    - ``arm.L`` (1,0,0)-(2,0,0) with a connected child ``hand.L``
      (2,0,0)-(3,0,0), and the mirror pair ``arm.R`` / ``hand.R`` at -X;
    - ``spare`` (0,2,0)-(0,2,1).

    Returns
    -------
    bpy.types.Object
        The armature, active, in Edit Mode, with nothing selected and X-Axis
        Mirror off.
    """
    data = bpy.data.armatures.new("Arm")
    obj = bpy.data.objects.new("Arm", data)
    bpy.context.scene.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.mode_set(mode='EDIT')
    bones = data.edit_bones

    def bone(name, head, tail, parent=None, connect=False, roll=0.0):
        b = bones.new(name)
        b.head, b.tail, b.roll = head, tail, roll
        if parent is not None:
            b.parent = bones[parent]
            b.use_connect = connect
        return b

    bone("a", (0, 0, 0), (0, 0, 1), roll=0.3)
    bone("b", (0, 0, 1), (0, 1, 2), "a", connect=True)
    bone("c", (0, 0, 1), (1, 0, 1), "a")
    for side, sign in (("L", 1), ("R", -1)):
        bone("arm." + side, (sign, 0, 0), (2 * sign, 0, 0))
        bone("hand." + side, (2 * sign, 0, 0), (3 * sign, 0, 0), "arm." + side, connect=True)
    bone("spare", (0, 2, 0), (0, 2, 1))
    data.use_mirror_x = False
    select([])
    return obj


def select(names):
    """Select exactly the named bones."""
    for b in bpy.context.object.data.edit_bones:
        b.select = b.select_head = b.select_tail = b.name in names


def edit_bone(name):
    return bpy.context.object.data.edit_bones[name]


def ends(name):
    b = edit_bone(name)
    return b.head.copy(), b.tail.copy()


class SetLengthTest(unittest.TestCase):

    def setUp(self):
        new_scene()
        self.obj = armature_in_edit_mode()
        self.addCleanup(lambda: bpy.ops.object.mode_set(mode='OBJECT'))

    def test_set_keeps_head_direction_and_roll(self):
        select(["a", "spare"])
        self.assertEqual(bpy.ops.rig_weaver.set_bone_length(mode='SET', length=2.0), {'FINISHED'})
        a = edit_bone("a")
        self.assertAlmostEqual(a.length, 2.0, places=5)
        self.assertEqual(a.head, Vector((0, 0, 0)))
        self.assertAlmostEqual((a.tail - Vector((0, 0, 2))).length, 0.0, places=5)
        self.assertAlmostEqual(a.roll, 0.3, places=5)
        self.assertAlmostEqual(edit_bone("spare").length, 2.0, places=5)

    def test_scale_multiplies_each_length(self):
        select(["a", "arm.L"])
        bpy.ops.rig_weaver.set_bone_length(mode='SCALE', factor=0.5)
        self.assertAlmostEqual(edit_bone("a").length, 0.5, places=5)
        self.assertAlmostEqual(edit_bone("arm.L").length, 0.5, places=5)

    def test_connected_child_is_disconnected_and_stays(self):
        before = ends("b")
        select(["a"])
        bpy.ops.rig_weaver.set_bone_length(mode='SET', length=2.0)
        self.assertFalse(edit_bone("b").use_connect)
        self.assertEqual(ends("b"), before)

    def test_unconnected_child_stays(self):
        before = ends("c")
        select(["a"])
        bpy.ops.rig_weaver.set_bone_length(mode='SET', length=2.0)
        self.assertEqual(ends("c"), before)

    def test_selected_parent_and_child_both_change_child_keeps_head(self):
        select(["a", "b"])
        bpy.ops.rig_weaver.set_bone_length(mode='SET', length=0.5)
        self.assertAlmostEqual(edit_bone("a").length, 0.5, places=5)
        self.assertAlmostEqual(edit_bone("b").length, 0.5, places=5)
        self.assertEqual(edit_bone("b").head, Vector((0, 0, 1)))

    def test_unselected_bones_stay(self):
        before = ends("spare")
        select(["a"])
        bpy.ops.rig_weaver.set_bone_length(mode='SET', length=2.0)
        self.assertEqual(ends("spare"), before)


class MirrorTest(unittest.TestCase):
    """With X-Axis Mirror on, Blender also changes each bone's mirror bone."""

    def setUp(self):
        new_scene()
        self.obj = armature_in_edit_mode()
        self.obj.data.use_mirror_x = True
        self.addCleanup(lambda: bpy.ops.object.mode_set(mode='OBJECT'))

    def test_both_sides_scaled_once(self):
        select(["arm.L", "arm.R"])
        bpy.ops.rig_weaver.set_bone_length(mode='SCALE', factor=0.5)
        self.assertAlmostEqual(edit_bone("arm.L").length, 0.5, places=5)
        self.assertAlmostEqual(edit_bone("arm.R").length, 0.5, places=5)

    def test_mirror_bones_connected_child_stays(self):
        before = ends("hand.R")
        select(["arm.L"])
        bpy.ops.rig_weaver.set_bone_length(mode='SET', length=2.0)
        self.assertAlmostEqual(edit_bone("arm.R").length, 2.0, places=5)
        self.assertEqual(ends("hand.R"), before)
        self.assertFalse(edit_bone("hand.R").use_connect)


class AvailabilityTest(unittest.TestCase):

    def setUp(self):
        new_scene()
        self.obj = armature_in_edit_mode()

    def test_not_in_object_mode(self):
        bpy.ops.object.mode_set(mode='OBJECT')
        self.assertFalse(bpy.ops.rig_weaver.set_bone_length.poll())

    def test_nothing_selected_cancels(self):
        self.addCleanup(lambda: bpy.ops.object.mode_set(mode='OBJECT'))
        self.assertEqual(bpy.ops.rig_weaver.set_bone_length(), {'CANCELLED'})


if __name__ == '__main__':
    unittest.main()
