# Tests for Generate Rig and Update Rig: vertex groups on the source mesh

import unittest

import bmesh
import bpy

from src import links
from src.operators import rig_from_mesh_ops


def new_scene():
    """Empty the current file."""
    bpy.ops.wm.read_factory_settings(use_empty=True)


def skirt_with_pin():
    """
    Add a cylinder mesh with a ``pin`` vertex group weighted 0.7 on vertex 0.

    Returns
    -------
    bpy.types.Object
        The cylinder, active and selected, in Object Mode.
    """
    bpy.ops.mesh.primitive_cylinder_add(vertices=16, depth=2)
    mesh_obj = bpy.context.object
    mesh_obj.name = "Skirt"
    mesh_obj.vertex_groups.new(name="pin").add([0], 0.7, 'REPLACE')
    return mesh_obj


def group_weight(mesh_obj, vertex_index, group_name):
    """
    Return the weight of one vertex in one group.

    Returns
    -------
    float or None
        The weight, or None when the vertex is not in the group.
    """
    group_index = mesh_obj.vertex_groups[group_name].index
    for g in mesh_obj.data.vertices[vertex_index].groups:
        if g.group == group_index:
            return g.weight
    return None


class UpdateRigVertexGroupsTest(unittest.TestCase):
    """Update Rig replaces the bone groups and keeps every other group."""

    def setUp(self):
        new_scene()
        self.props = bpy.context.scene.rig_weaver_props
        self.props.rig_chains = 8
        self.props.rig_auto_weights = True
        self.mesh_obj = skirt_with_pin()
        self.assertEqual(bpy.ops.rig_weaver.generate_rig_from_mesh(), {'FINISHED'})
        self.arm_obj = links.linked_objects(self.mesh_obj, links.RIG_SOURCE, 'ARMATURE')[0]
        self.old_bones = {b.name for b in self.arm_obj.data.bones}
        # Fewer chains, so some old bone names do not come back
        self.props.rig_chains = 4
        bpy.context.view_layer.objects.active = self.mesh_obj
        self.assertEqual(bpy.ops.rig_weaver.update_rig_from_mesh(), {'FINISHED'})
        self.new_bones = {b.name for b in self.arm_obj.data.bones}

    def test_other_group_keeps_its_weight(self):
        self.assertIn("pin", self.mesh_obj.vertex_groups)
        self.assertAlmostEqual(group_weight(self.mesh_obj, 0, "pin"), 0.7, places=5)

    def test_old_bone_groups_are_gone(self):
        groups = {g.name for g in self.mesh_obj.vertex_groups}
        self.assertTrue(self.old_bones - self.new_bones)
        self.assertFalse((self.old_bones - self.new_bones) & groups)
        self.assertEqual(groups - self.new_bones, {"pin"})

    def test_bone_weights_add_up_to_one(self):
        bone_indices = {self.mesh_obj.vertex_groups[n].index for n in self.new_bones}
        for v in self.mesh_obj.data.vertices:
            total = sum(g.weight for g in v.groups if g.group in bone_indices)
            self.assertAlmostEqual(total, 1.0, places=4)


def open_ring(radius_bottom, radius_top, height):
    """
    Vertices of an open ring (a cone without caps) standing on world Z.

    Returns
    -------
    list of mathutils.Vector
        The ring's vertices.
    """
    mesh = bpy.data.meshes.new("Ring")
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=False, segments=16, radius1=radius_bottom,
                          radius2=radius_top, depth=height)
    bm.to_mesh(mesh)
    bm.free()
    return [v.co.copy() for v in mesh.vertices]


class AutoUpAxisTest(unittest.TestCase):
    """AUTO takes the mesh's main axis closest to vertical."""

    def setUp(self):
        new_scene()

    def assert_up_is_z(self, verts):
        up = rig_from_mesh_ops._get_up_vector(verts, 'AUTO')
        self.assertAlmostEqual(up.z, 1.0, places=5)

    def test_wide_short_skirt(self):
        # Wider than tall: the greatest spread is sideways
        self.assert_up_is_z(open_ring(1.0, 0.8, 0.4))

    def test_tall_narrow_ring(self):
        self.assert_up_is_z(open_ring(0.3, 0.25, 2.0))


class RigPreviewFollowsTest(unittest.TestCase):
    """While the rig preview is on, it follows the active mesh."""

    def setUp(self):
        new_scene()
        self.first = skirt_with_pin()
        bpy.ops.mesh.primitive_cylinder_add(vertices=16, depth=1, location=(5, 0, 0))
        self.second = bpy.context.object
        bpy.context.view_layer.objects.active = self.first
        # Background Blender has no GPU, so the preview's draw handler is
        # stood in for; the cache and the follow handler are real
        rig_from_mesh_ops._rig_preview_handle = object()
        self.addCleanup(self.stop_preview)
        rig_from_mesh_ops._update_rig_preview_cache(bpy.context)
        rig_from_mesh_ops._follow_active_mesh(True)

    @staticmethod
    def stop_preview():
        rig_from_mesh_ops._rig_preview_handle = None
        rig_from_mesh_ops._follow_active_mesh(False)

    def expected_heads(self, obj):
        props = bpy.context.scene.rig_weaver_props
        levels = rig_from_mesh_ops._compute_rig_bone_positions(obj, props)
        return [chain[0].to_tuple() for chain in levels]

    def cached_heads(self):
        per_chain = bpy.context.scene.rig_weaver_props.rig_bones_per_chain
        return [head for head, _ in rig_from_mesh_ops._rig_preview_lines[::per_chain]]

    def test_handler_is_added(self):
        self.assertIn(rig_from_mesh_ops._on_depsgraph_rig_preview,
                      bpy.app.handlers.depsgraph_update_post)

    def test_switching_mesh_redraws_for_the_new_mesh(self):
        self.assertEqual(self.cached_heads(), self.expected_heads(self.first))
        bpy.context.view_layer.objects.active = self.second
        rig_from_mesh_ops._on_depsgraph_rig_preview(bpy.context.scene, None)
        self.assertEqual(self.cached_heads(), self.expected_heads(self.second))

    def test_same_mesh_is_not_recomputed(self):
        calls = []
        original = rig_from_mesh_ops._compute_rig_bone_positions
        def counting(*args):
            calls.append(args)
            return original(*args)
        rig_from_mesh_ops._compute_rig_bone_positions = counting
        self.addCleanup(setattr, rig_from_mesh_ops, '_compute_rig_bone_positions', original)
        rig_from_mesh_ops._on_depsgraph_rig_preview(bpy.context.scene, None)
        self.assertEqual(calls, [])

    def test_deactivating_removes_the_handler(self):
        # The stand-in is not a real draw handler, so it is cleared first
        rig_from_mesh_ops._rig_preview_handle = None
        rig_from_mesh_ops.deactivate_rig_preview(bpy.context.scene.rig_weaver_props, bpy.context)
        self.assertNotIn(rig_from_mesh_ops._on_depsgraph_rig_preview,
                         bpy.app.handlers.depsgraph_update_post)


if __name__ == '__main__':
    unittest.main()
