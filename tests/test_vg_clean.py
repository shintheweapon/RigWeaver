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


if __name__ == '__main__':
    unittest.main()
