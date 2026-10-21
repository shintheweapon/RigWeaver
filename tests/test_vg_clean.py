# Tests for Remove Empty Groups: vertex groups with no weight above 0 are
# deleted from the selected meshes

import unittest

import bpy

from src.operators import vg_clean_ops


def new_scene():
    """Empty the current file."""
    bpy.ops.wm.read_factory_settings(use_empty=True)


def mesh_with_groups(name="Mesh", location=(0.0, 0.0, 0.0)):
    """
    Add a cube with these vertex groups:

    - ``weighted``: vertex 0 at 0.5;
    - ``tiny``: vertex 1 at 0.001;
    - ``zero``: vertices 0 to 3 at 0;
    - ``unassigned``: no vertices.

    Returns
    -------
    bpy.types.Object
        The cube, selected and active, in Object Mode.
    """
    bpy.ops.mesh.primitive_cube_add(location=location)
    obj = bpy.context.object
    obj.name = name
    obj.vertex_groups.new(name="weighted").add([0], 0.5, 'REPLACE')
    obj.vertex_groups.new(name="tiny").add([1], 0.001, 'REPLACE')
    obj.vertex_groups.new(name="zero").add([0, 1, 2, 3], 0.0, 'REPLACE')
    obj.vertex_groups.new(name="unassigned")
    return obj


def names(obj):
    return [group.name for group in obj.vertex_groups]


def set_options(keep_locked=True, keep_used=True):
    props = bpy.context.scene.rig_weaver_props
    props.clean_keep_locked = keep_locked
    props.clean_keep_used = keep_used


class RemoveEmptyGroupsTest(unittest.TestCase):

    def setUp(self):
        new_scene()
        self.obj = mesh_with_groups()
        set_options()

    def test_empty_and_zero_groups_are_removed(self):
        self.assertEqual(bpy.ops.rig_weaver.remove_empty_groups(), {'FINISHED'})
        self.assertEqual(names(self.obj), ["weighted", "tiny"])

    def test_max_weights_cover_assigned_groups_only(self):
        highest = vg_clean_ops.group_max_weights(self.obj)
        by_name = {self.obj.vertex_groups[i].name: w for i, w in highest.items()}
        self.assertEqual(set(by_name), {"weighted", "tiny", "zero"})
        self.assertAlmostEqual(by_name["weighted"], 0.5)
        self.assertEqual(by_name["zero"], 0.0)

    def test_nothing_to_remove_cancels(self):
        bpy.ops.rig_weaver.remove_empty_groups()
        self.assertEqual(bpy.ops.rig_weaver.remove_empty_groups(), {'CANCELLED'})
        self.assertEqual(names(self.obj), ["weighted", "tiny"])

    def test_locked_group_kept_with_the_option_on(self):
        self.obj.vertex_groups["zero"].lock_weight = True
        bpy.ops.rig_weaver.remove_empty_groups()
        self.assertEqual(names(self.obj), ["weighted", "tiny", "zero"])

    def test_locked_group_removed_with_the_option_off(self):
        self.obj.vertex_groups["zero"].lock_weight = True
        set_options(keep_locked=False)
        bpy.ops.rig_weaver.remove_empty_groups()
        self.assertEqual(names(self.obj), ["weighted", "tiny"])


class UsedGroupsTest(unittest.TestCase):
    """Empty groups named by a modifier, physics, shape key or Geometry Nodes."""

    def setUp(self):
        new_scene()
        self.obj = mesh_with_groups()
        set_options()

    def check(self, kept_name):
        """The group is kept with the option on and removed with it off."""
        self.assertIn(kept_name, vg_clean_ops.used_group_names(self.obj))
        bpy.ops.rig_weaver.remove_empty_groups()
        self.assertIn(kept_name, names(self.obj))
        set_options(keep_used=False)
        bpy.ops.rig_weaver.remove_empty_groups()
        self.assertNotIn(kept_name, names(self.obj))

    def test_mask_modifier(self):
        self.obj.modifiers.new("Mask", 'MASK').vertex_group = "zero"
        self.check("zero")

    def test_cloth_pin_group(self):
        self.obj.modifiers.new("Cloth", 'CLOTH').settings.vertex_group_mass = "unassigned"
        self.check("unassigned")

    def test_shape_key(self):
        self.obj.shape_key_add(name="Basis")
        self.obj.shape_key_add(name="Key").vertex_group = "zero"
        self.check("zero")

    def geometry_nodes(self, use_attribute):
        tree = bpy.data.node_groups.new("GN", 'GeometryNodeTree')
        tree.interface.new_socket("Geometry", in_out='INPUT', socket_type='NodeSocketGeometry')
        socket = tree.interface.new_socket("Factor", in_out='INPUT', socket_type='NodeSocketFloat')
        tree.interface.new_socket("Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')
        modifier = self.obj.modifiers.new("GN", 'NODES')
        modifier.node_group = tree
        modifier[socket.identifier + "_use_attribute"] = use_attribute
        modifier[socket.identifier + "_attribute_name"] = "unassigned"

    def test_geometry_nodes_attribute_input(self):
        self.geometry_nodes(use_attribute=True)
        self.check("unassigned")

    def test_geometry_nodes_name_not_in_use_does_not_keep(self):
        self.geometry_nodes(use_attribute=False)
        self.assertNotIn("unassigned", vg_clean_ops.used_group_names(self.obj))
        bpy.ops.rig_weaver.remove_empty_groups()
        self.assertNotIn("unassigned", names(self.obj))


class SelectionTest(unittest.TestCase):

    def setUp(self):
        new_scene()
        set_options()
        self.first = mesh_with_groups("First")
        self.second = mesh_with_groups("Second", location=(3.0, 0.0, 0.0))
        self.other = mesh_with_groups("Other", location=(6.0, 0.0, 0.0))
        for obj in (self.first, self.second, self.other):
            obj.select_set(obj is not self.other)
        bpy.context.view_layer.objects.active = self.first

    def test_every_selected_mesh_is_cleaned(self):
        bpy.ops.rig_weaver.remove_empty_groups()
        self.assertEqual(names(self.first), ["weighted", "tiny"])
        self.assertEqual(names(self.second), ["weighted", "tiny"])

    def test_unselected_mesh_is_untouched(self):
        bpy.ops.rig_weaver.remove_empty_groups()
        self.assertEqual(names(self.other), ["weighted", "tiny", "zero", "unassigned"])

    def test_unavailable_without_a_selected_mesh(self):
        for obj in (self.first, self.second, self.other):
            obj.select_set(False)
        self.assertFalse(bpy.ops.rig_weaver.remove_empty_groups.poll())

    def test_unavailable_in_edit_mode(self):
        bpy.ops.object.mode_set(mode='EDIT')
        try:
            self.assertFalse(bpy.ops.rig_weaver.remove_empty_groups.poll())
        finally:
            bpy.ops.object.mode_set(mode='OBJECT')


def rig_with_meshes():
    """
    Add an armature with bones ``used``, ``zero``, ``nondeform``, ``other``
    and ``used2``, and two cubes it deforms:

    - ``M1``: ``used`` at 0.5, ``zero`` at 0, ``nondeform`` at 1 (that bone has
      Deform off);
    - ``M2``: ``used2`` at 0.2.

    Returns
    -------
    tuple of (bpy.types.Object, bpy.types.Object, bpy.types.Object)
        The armature, M1 and M2. Both meshes are selected, M1 is active, and
        the bone ``other`` starts selected.
    """
    data = bpy.data.armatures.new("Arm")
    armature = bpy.data.objects.new("Arm", data)
    bpy.context.scene.collection.objects.link(armature)
    bpy.context.view_layer.objects.active = armature
    bpy.ops.object.mode_set(mode='EDIT')
    for i, name in enumerate(("used", "zero", "nondeform", "other", "used2")):
        bone = data.edit_bones.new(name)
        bone.head, bone.tail = (i, 0, 0), (i, 0, 1)
    bpy.ops.object.mode_set(mode='OBJECT')
    data.bones["nondeform"].use_deform = False
    for bone in data.bones:
        bone.select = bone.name == "other"
    meshes = []
    for name, groups in (("M1", {"used": 0.5, "zero": 0.0, "nondeform": 1.0}),
                         ("M2", {"used2": 0.2})):
        bpy.ops.mesh.primitive_cube_add()
        obj = bpy.context.object
        obj.name = name
        obj.modifiers.new("Armature", 'ARMATURE').object = armature
        for group, weight in groups.items():
            obj.vertex_groups.new(name=group).add([0], weight, 'REPLACE')
        meshes.append(obj)
    for obj in bpy.context.view_layer.objects:
        obj.select_set(obj in meshes)
    bpy.context.view_layer.objects.active = meshes[0]
    return armature, meshes[0], meshes[1]


def selected_bones(armature):
    return sorted(bone.name for bone in armature.data.bones if bone.select)


class SelectUsedBonesTest(unittest.TestCase):

    def setUp(self):
        new_scene()
        self.armature, self.m1, self.m2 = rig_with_meshes()

    def test_bones_of_every_selected_mesh_are_selected_and_others_deselected(self):
        # zero (weight 0), nondeform (Deform off) and other (was selected) end unselected
        self.assertEqual(bpy.ops.rig_weaver.select_used_bones(), {'FINISHED'})
        self.assertEqual(selected_bones(self.armature), ["used", "used2"])

    def test_only_the_selected_meshes_count(self):
        self.m2.select_set(False)
        bpy.ops.rig_weaver.select_used_bones()
        self.assertEqual(selected_bones(self.armature), ["used"])

    def test_object_mode_switches_to_pose_mode(self):
        bpy.ops.rig_weaver.select_used_bones()
        try:
            self.assertEqual(bpy.context.mode, 'POSE')
            self.assertEqual(bpy.context.object, self.armature)
            self.assertEqual(sorted(pb.name for pb in bpy.context.selected_pose_bones),
                             ["used", "used2"])
            # The meshes are deselected, so only the armature shows as selected
            self.assertEqual([obj.name for obj in bpy.context.selected_objects],
                             [self.armature.name])
        finally:
            bpy.ops.object.mode_set(mode='OBJECT')

    def test_every_armature_enters_pose_mode(self):
        bpy.ops.object.armature_add(location=(0, 3, 0))
        second = bpy.context.object
        second.data.bones["Bone"].name = "used2"
        self.m2.modifiers[0].object = second
        bpy.ops.object.mode_set(mode='OBJECT')
        for obj in bpy.context.view_layer.objects:
            obj.select_set(obj in (self.m1, self.m2))
        bpy.context.view_layer.objects.active = self.m1
        bpy.ops.rig_weaver.select_used_bones()
        try:
            self.assertEqual((self.armature.mode, second.mode), ('POSE', 'POSE'))
        finally:
            bpy.ops.object.mode_set(mode='OBJECT')

    def test_weight_paint_without_the_armature_makes_its_bones_show(self):
        bpy.ops.object.mode_set(mode='WEIGHT_PAINT')
        self.assertEqual(self.armature.mode, 'OBJECT')
        try:
            self.assertEqual(bpy.ops.rig_weaver.select_used_bones(), {'FINISHED'})
            self.assertEqual(self.m1.mode, 'WEIGHT_PAINT')
            self.assertEqual(self.armature.mode, 'POSE')
            self.assertEqual(selected_bones(self.armature), ["used", "used2"])
        finally:
            bpy.ops.object.mode_set(mode='OBJECT')

    def test_hidden_armature_bones_are_selected_but_mode_stays(self):
        self.armature.hide_set(True)
        self.assertEqual(bpy.ops.rig_weaver.select_used_bones(), {'FINISHED'})
        self.assertEqual(bpy.context.mode, 'OBJECT')
        self.assertEqual(selected_bones(self.armature), ["used", "used2"])
        # Nothing switched, so the meshes keep their selection
        self.assertTrue(self.m1.select_get() and self.m2.select_get())

    def test_runs_in_weight_paint_mode(self):
        self.armature.select_set(True)
        bpy.ops.object.mode_set(mode='WEIGHT_PAINT')
        try:
            self.assertEqual(bpy.ops.rig_weaver.select_used_bones(), {'FINISHED'})
            self.assertEqual(selected_bones(self.armature), ["used", "used2"])
        finally:
            bpy.ops.object.mode_set(mode='OBJECT')

    def test_mesh_without_armature_changes_nothing(self):
        for obj in (self.m1, self.m2):
            obj.modifiers.clear()
        self.assertEqual(bpy.ops.rig_weaver.select_used_bones(), {'CANCELLED'})
        self.assertEqual(selected_bones(self.armature), ["other"])

    def test_no_used_deform_bone_changes_nothing(self):
        self.m2.select_set(False)
        self.m1.vertex_groups["used"].add([0], 0.0, 'REPLACE')
        self.assertEqual(bpy.ops.rig_weaver.select_used_bones(), {'CANCELLED'})
        self.assertEqual(selected_bones(self.armature), ["other"])


if __name__ == '__main__':
    unittest.main()
