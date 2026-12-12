# Tests for Vertex Group Select's All and None: with a filter typed, they act
# only on the groups the filter shows; groups checked earlier outside the
# filter stay checked

import json
import unittest

import bmesh
import bpy

# Group name -> the cube vertex it holds (each on its own vertex)
GROUPS = {"hair_a": 0, "Hair_B": 1, "Spine": 2, "Neck": 3}


def cube_in_edit_mode(extra_empty=False):
    """
    Add a cube with the GROUPS, each holding one vertex at weight 1, and enter
    Edit Mode.

    Parameters
    ----------
    extra_empty : bool
        Also add ``hair_empty``, a group with no vertices.

    Returns
    -------
    bpy.types.Object
        The cube, active, in Edit Mode, nothing checked, no filter.
    """
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_cube_add()
    obj = bpy.context.object
    for name, vi in GROUPS.items():
        obj.vertex_groups.new(name=name).add([vi], 1.0, 'REPLACE')
    if extra_empty:
        obj.vertex_groups.new(name="hair_empty")
    bpy.ops.object.mode_set(mode='EDIT')
    return obj


def checked(obj):
    return set(json.loads(obj.vg_selected_groups))


def selected_vertices(obj):
    bm = bmesh.from_edit_mesh(obj.data)
    return {v.index for v in bm.verts if v.select}


class AllNoneFilterTests(unittest.TestCase):

    def test_all_without_filter_checks_every_group(self):
        # Control: the behaviour before the change
        obj = cube_in_edit_mode()
        bpy.ops.rig_weaver.vg_select_all()
        self.assertEqual(checked(obj), {"hair_a", "Hair_B", "Spine", "Neck"})

    def test_all_checks_shown_groups_and_keeps_earlier_checks(self):
        obj = cube_in_edit_mode()
        obj.vg_selected_groups = json.dumps(["Spine"])
        obj.vg_filter = "hair"
        bpy.ops.rig_weaver.vg_select_all()
        self.assertEqual(checked(obj), {"hair_a", "Hair_B", "Spine"})

    def test_all_selects_the_vertices_of_the_checked_groups(self):
        obj = cube_in_edit_mode()
        obj.vg_selected_groups = json.dumps(["Spine"])
        obj.vg_filter = "hair"
        bpy.ops.rig_weaver.vg_select_all()
        self.assertEqual(selected_vertices(obj), {0, 1, 2})

    def test_none_unchecks_only_shown_groups(self):
        obj = cube_in_edit_mode()
        obj.vg_selected_groups = json.dumps(["hair_a", "Hair_B", "Spine", "Neck"])
        obj.vg_filter = "hair"
        bpy.ops.rig_weaver.vg_select_none()
        self.assertEqual(checked(obj), {"Spine", "Neck"})
        self.assertEqual(selected_vertices(obj), {2, 3})

    def test_none_without_filter_unchecks_every_group(self):
        obj = cube_in_edit_mode()
        obj.vg_selected_groups = json.dumps(["hair_a", "Hair_B", "Spine", "Neck"])
        bpy.ops.rig_weaver.vg_select_none()
        self.assertEqual(checked(obj), set())
        self.assertEqual(selected_vertices(obj), set())

    def test_wildcard_and_case(self):
        obj = cube_in_edit_mode()
        obj.vg_filter = "h*_b"
        bpy.ops.rig_weaver.vg_select_all()
        self.assertEqual(checked(obj), {"Hair_B"})

    def test_no_match_changes_nothing(self):
        obj = cube_in_edit_mode()
        obj.vg_selected_groups = json.dumps(["Spine"])
        obj.vg_filter = "xyz"
        bpy.ops.rig_weaver.vg_select_all()
        self.assertEqual(checked(obj), {"Spine"})
        bpy.ops.rig_weaver.vg_select_none()
        self.assertEqual(checked(obj), {"Spine"})

    def test_group_with_no_vertices(self):
        obj = cube_in_edit_mode(extra_empty=True)
        obj.vg_filter = "hair"
        bpy.ops.rig_weaver.vg_select_all()
        self.assertEqual(checked(obj), {"hair_a", "Hair_B", "hair_empty"})
        self.assertEqual(selected_vertices(obj), {0, 1})


if __name__ == '__main__':
    unittest.main()
