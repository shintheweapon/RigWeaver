# Tests for the links between RigWeaver's objects: they survive renames, and
# links written by an older RigWeaver (object names) still work

import unittest

import bpy

from src import links
from test_mesh_gen import armature_with_chains, generate, new_scene
from test_rig_from_mesh import skirt_with_pin


def select_chains(arm_obj):
    """Make the armature active in Pose Mode with its chain bones selected."""
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode='POSE')
    for bone in arm_obj.data.bones:
        bone.select = bone.name != "root"


class ProxyLinkTest(unittest.TestCase):
    """A proxy mesh stays linked to its armature."""

    def setUp(self):
        new_scene()
        self.arm_obj = armature_with_chains([(0.3, 0.0, 3), (0.6, 0.0, 3)])
        self.proxy = generate(mesh_mode='SURFACE', mesh_auto_rig=False)

    def test_link_is_an_object_reference(self):
        self.assertIs(self.proxy[links.PROXY_SOURCE], self.arm_obj)

    def test_update_mesh_after_renaming_the_armature(self):
        self.arm_obj.name = "Renamed"
        select_chains(self.arm_obj)
        self.assertTrue(bpy.ops.rig_weaver.update_mesh.poll())
        self.assertEqual(bpy.ops.rig_weaver.update_mesh(), {'FINISHED'})

    def test_old_name_link_still_updates_and_becomes_a_reference(self):
        self.proxy[links.PROXY_SOURCE] = self.arm_obj.name
        select_chains(self.arm_obj)
        self.assertEqual(bpy.ops.rig_weaver.update_mesh(), {'FINISHED'})
        self.assertIs(self.proxy[links.PROXY_SOURCE], self.arm_obj)


class RigLinkTest(unittest.TestCase):
    """A generated rig stays linked to its mesh."""

    def setUp(self):
        new_scene()
        self.mesh_obj = skirt_with_pin()
        self.assertEqual(bpy.ops.rig_weaver.generate_rig_from_mesh(), {'FINISHED'})
        self.arm_obj = links.linked_objects(self.mesh_obj, links.RIG_SOURCE, 'ARMATURE')[0]
        bpy.context.view_layer.objects.active = self.mesh_obj

    def test_link_is_an_object_reference(self):
        self.assertIs(self.arm_obj[links.RIG_SOURCE], self.mesh_obj)

    def test_update_rig_after_renaming_the_mesh(self):
        self.mesh_obj.name = "Renamed"
        self.assertTrue(bpy.ops.rig_weaver.update_rig_from_mesh.poll())
        self.assertEqual(bpy.ops.rig_weaver.update_rig_from_mesh(), {'FINISHED'})

    def test_old_name_link_still_updates_and_becomes_a_reference(self):
        self.arm_obj[links.RIG_SOURCE] = self.mesh_obj.name
        self.assertEqual(bpy.ops.rig_weaver.update_rig_from_mesh(), {'FINISHED'})
        self.assertIs(self.arm_obj[links.RIG_SOURCE], self.mesh_obj)


class GetLinkTest(unittest.TestCase):

    def setUp(self):
        new_scene()

    def test_missing_or_unknown_link(self):
        obj = bpy.data.objects.new("A", None)
        self.assertIsNone(links.get_link(obj, links.PROXY_SOURCE))
        obj[links.PROXY_SOURCE] = "no such object"
        self.assertIsNone(links.get_link(obj, links.PROXY_SOURCE))


if __name__ == '__main__':
    unittest.main()
