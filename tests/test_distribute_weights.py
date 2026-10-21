# Tests for Distribute Weights: weight moves from a source group onto the
# selected bones by distance, the source keeps a share, and each vertex keeps
# its total

import math
import unittest

import bmesh
import bpy
from mathutils import Matrix, Vector

from src.operators import distribute_weights_ops
from src.operators.mesh_gen_ops import _distance_to_segment

KEEP = 0.3
REACH = 1.5
SLEEVE_BONES = ("S1", "S2")


def new_scene():
    """Empty the current file."""
    bpy.ops.wm.read_factory_settings(use_empty=True)


def arm_rig():
    """
    Add a two-sided arm: an armature and a tube mesh along X.

    Each side (``.L`` at +X, ``.R`` at -X) has UpperArm, Forearm (child of
    UpperArm) and two sleeve bones S1 and S2 (children of Forearm) above the
    forearm at z 0.3. Upper arm vertices are UpperArm 1; forearm vertices are
    Forearm 0.8 and UpperArm 0.2.

    Returns
    -------
    tuple of (bpy.types.Object, bpy.types.Object)
        The mesh (active, Object Mode) and the armature.
    """
    arm_data = bpy.data.armatures.new("Arm")
    armature = bpy.data.objects.new("Arm", arm_data)
    bpy.context.scene.collection.objects.link(armature)
    bpy.context.view_layer.objects.active = armature
    bpy.ops.object.mode_set(mode='EDIT')
    for side, sign in (("L", 1), ("R", -1)):
        bones = arm_data.edit_bones
        upper = bones.new("UpperArm." + side)
        upper.head, upper.tail = (0, 0, 0), (sign, 0, 0)
        fore = bones.new("Forearm." + side)
        fore.head, fore.tail, fore.parent = (sign, 0, 0), (sign * 2, 0, 0), upper
        for name, start in zip(SLEEVE_BONES, (1.2, 1.5)):
            bone = bones.new(f"{name}.{side}")
            bone.head, bone.tail = (sign * start, 0, 0.3), (sign * (start + 0.3), 0, 0.3)
            bone.parent = fore
    bpy.ops.object.mode_set(mode='OBJECT')

    mesh = bpy.data.meshes.new("Tube")
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=False, segments=12, radius1=0.3, radius2=0.3,
                          depth=4, matrix=Matrix.Rotation(math.pi / 2, 4, 'Y'))
    long_edges = [e for e in bm.edges if abs(e.verts[0].co.x - e.verts[1].co.x) > 1]
    bmesh.ops.subdivide_edges(bm, edges=long_edges, cuts=19)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new("Tube", mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.modifiers.new("Armature", 'ARMATURE').object = armature
    groups = obj.vertex_groups
    for side in "LR":
        groups.new(name="UpperArm." + side)
        groups.new(name="Forearm." + side)
    for v in mesh.vertices:
        side = "L" if v.co.x >= 0 else "R"
        if abs(v.co.x) < 1:
            groups["UpperArm." + side].add([v.index], 1.0, 'REPLACE')
        else:
            groups["Forearm." + side].add([v.index], 0.8, 'REPLACE')
            groups["UpperArm." + side].add([v.index], 0.2, 'REPLACE')
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    return obj, armature


def select_bones(armature, names):
    """Select exactly the named bones."""
    for bone in armature.data.bones:
        bone.select = bone.name in names


def snapshot(obj):
    """Each vertex's weights as {group name: weight}."""
    names = {g.index: g.name for g in obj.vertex_groups}
    return [{names[e.group]: e.weight for e in v.groups} for v in obj.data.vertices]


def run(**options):
    """Run Distribute Weights with the test defaults and the given options."""
    settings = dict(source='PARENT', keep=KEEP, reach=REACH)
    settings.update(options)
    return bpy.ops.rig_weaver.distribute_weights(**settings)


def vertex_at(obj, point):
    """The vertex nearest ``point``."""
    return min(obj.data.vertices, key=lambda v: (v.co - Vector(point)).length)


class DistributeTest(unittest.TestCase):
    """Parent mode on both sides at once."""

    def setUp(self):
        new_scene()
        self.obj, self.armature = arm_rig()
        select_bones(self.armature, [f"{n}.{s}" for n in SLEEVE_BONES for s in "LR"])
        self.before = snapshot(self.obj)
        self.assertEqual(run(), {'FINISHED'})
        self.after = snapshot(self.obj)

    def test_totals_are_unchanged(self):
        for before, after in zip(self.before, self.after):
            self.assertAlmostEqual(sum(after.values()), sum(before.values()), places=5)

    def test_other_groups_are_unchanged(self):
        for before, after in zip(self.before, self.after):
            for name in ("UpperArm.L", "UpperArm.R"):
                self.assertEqual(after.get(name), before.get(name))

    def test_source_keeps_its_share_at_a_bone(self):
        vertex = vertex_at(self.obj, (1.4, 0, 0.3))
        self.assertLess((vertex.co - Vector((1.4, 0, 0.3))).length, 1e-5)
        self.assertAlmostEqual(self.after[vertex.index]["Forearm.L"], 0.8 * KEEP, places=5)

    def test_nearer_bone_gets_more(self):
        weights = self.after[vertex_at(self.obj, (1.4, 0, 0.3)).index]
        self.assertGreater(weights["S1.L"], weights["S2.L"])
        weights = self.after[vertex_at(self.obj, (1.8, 0, 0.3)).index]
        self.assertGreater(weights["S2.L"], weights.get("S1.L", 0.0))

    def test_vertices_beyond_reach_are_unchanged(self):
        bones = [self.armature.data.bones[f"{n}.L"] for n in SLEEVE_BONES]
        beyond = [v for v in self.obj.data.vertices if v.co.x >= 1 and all(
            _distance_to_segment(v.co, b.head_local, b.tail_local) >= b.length * REACH
            for b in bones)]
        self.assertTrue(beyond)
        for v in beyond:
            self.assertEqual(self.after[v.index], self.before[v.index])

    def test_each_side_feeds_only_its_own_bones(self):
        for v, weights in zip(self.obj.data.vertices, self.after):
            other = "R" if v.co.x >= 0 else "L"
            for name in SLEEVE_BONES:
                self.assertNotIn(f"{name}.{other}", weights)
        self.assertTrue(any("S1.R" in weights for weights in self.after))


class OptionsTest(unittest.TestCase):

    def setUp(self):
        new_scene()
        self.obj, self.armature = arm_rig()
        select_bones(self.armature, ["S1.L", "S2.L"])
        self.before = snapshot(self.obj)

    def test_keep_one_changes_nothing(self):
        self.assertEqual(run(keep=1.0), {'CANCELLED'})
        self.assertEqual(snapshot(self.obj), self.before)

    def test_group_mode_matches_parent_mode(self):
        self.assertEqual(run(source='GROUP', source_group="Forearm.L"), {'FINISHED'})
        by_group = snapshot(self.obj)
        new_scene()
        self.obj, self.armature = arm_rig()
        select_bones(self.armature, ["S1.L", "S2.L"])
        self.assertEqual(run(), {'FINISHED'})
        self.assertEqual(snapshot(self.obj), by_group)

    def test_selected_only_leaves_other_vertices(self):
        for v in self.obj.data.vertices:
            v.select = v.co.x > 1.5
        self.assertEqual(run(selected_only=True), {'FINISHED'})
        after = snapshot(self.obj)
        for v in self.obj.data.vertices:
            if not v.select:
                self.assertEqual(after[v.index], self.before[v.index])
        self.assertNotEqual(after, self.before)

    def test_posing_does_not_change_the_result(self):
        self.assertEqual(run(), {'FINISHED'})
        rest = snapshot(self.obj)
        new_scene()
        self.obj, self.armature = arm_rig()
        select_bones(self.armature, ["S1.L", "S2.L"])
        for name in ("Forearm.L", "S1.L"):
            pose_bone = self.armature.pose.bones[name]
            pose_bone.rotation_mode = 'XYZ'
            pose_bone.rotation_euler = (0.4, 0.0, 1.0)
        bpy.context.view_layer.update()
        self.assertEqual(run(), {'FINISHED'})
        self.assertEqual(snapshot(self.obj), rest)

    def test_runs_in_weight_paint_mode(self):
        bpy.ops.object.mode_set(mode='WEIGHT_PAINT')
        self.assertEqual(run(), {'FINISHED'})
        bpy.ops.object.mode_set(mode='OBJECT')
        self.assertIn("S1.L", self.obj.vertex_groups)
        self.assertNotEqual(snapshot(self.obj), self.before)

    def test_non_deform_bones_are_ignored(self):
        self.armature.data.bones["S2.L"].use_deform = False
        self.assertEqual(run(), {'FINISHED'})
        self.assertIn("S1.L", self.obj.vertex_groups)
        self.assertNotIn("S2.L", self.obj.vertex_groups)


class ErrorsTest(unittest.TestCase):
    """Each error cancels and leaves the weights unchanged."""

    def setUp(self):
        new_scene()
        self.obj, self.armature = arm_rig()
        select_bones(self.armature, ["S1.L", "S2.L"])
        self.before = snapshot(self.obj)
        self.groups_before = [g.name for g in self.obj.vertex_groups]

    def assert_cancelled(self, **options):
        # An error report raises in a background run
        with self.assertRaises(RuntimeError):
            run(**options)
        self.assertEqual(snapshot(self.obj), self.before)
        self.assertEqual([g.name for g in self.obj.vertex_groups], self.groups_before)

    def test_no_armature(self):
        self.obj.modifiers.clear()
        self.assert_cancelled()

    def test_no_selected_bones(self):
        select_bones(self.armature, [])
        self.assert_cancelled()

    def test_bone_without_unselected_parent(self):
        select_bones(self.armature, ["UpperArm.L", "Forearm.L", "S1.L"])
        self.assert_cancelled()

    def test_missing_source_group(self):
        self.assert_cancelled(source='GROUP', source_group="Nope")

    def test_locked_source(self):
        self.obj.vertex_groups["Forearm.L"].lock_weight = True
        self.assert_cancelled()

    def test_locked_target(self):
        self.obj.vertex_groups.new(name="S1.L").lock_weight = True
        self.before = snapshot(self.obj)
        self.groups_before.append("S1.L")
        self.assert_cancelled()


class SourcesForTest(unittest.TestCase):

    def setUp(self):
        new_scene()
        self.obj, self.armature = arm_rig()

    def test_nearest_unselected_ancestor(self):
        # S1.L sits under Forearm.L; with Forearm.L selected too, both come
        # from UpperArm.L
        select_bones(self.armature, ["Forearm.L", "S1.L"])
        bones, _ = distribute_weights_ops.target_bones(self.armature)
        plan = distribute_weights_ops.sources_for(bones, 'PARENT')
        self.assertEqual({k: [b.name for b in v] for k, v in plan.items()},
                         {"UpperArm.L": ["Forearm.L", "S1.L"]})


def add_far_bone(armature):
    """
    Add ``Far.L``, a child of Forearm.L 0.7 above the tube's top, 0.3 long.

    Its nearest source-weighted vertex is 0.7 away, so it needs a Reach above
    0.7 / 0.3.
    """
    bpy.context.view_layer.objects.active = armature
    bpy.ops.object.mode_set(mode='EDIT')
    bone = armature.data.edit_bones.new("Far.L")
    bone.head, bone.tail = (1.5, 0, 1.0), (1.8, 0, 1.0)
    bone.parent = armature.data.edit_bones["Forearm.L"]
    bpy.ops.object.mode_set(mode='OBJECT')


FAR_NEEDED = 0.7 / 0.3


class ReachTest(unittest.TestCase):
    """Reach report, the reasons nothing moved, and Check Reach."""

    def setUp(self):
        new_scene()
        self.obj, self.armature = arm_rig()
        add_far_bone(self.armature)
        bpy.context.view_layer.objects.active = self.obj

    def plan(self, names, mode='PARENT', group=""):
        select_bones(self.armature, names)
        bones, _ = distribute_weights_ops.target_bones(self.armature)
        return distribute_weights_ops.sources_for(bones, mode, group)

    def report(self, names, reach=REACH):
        return {row['bone']: row for row in distribute_weights_ops.reach_report(
            self.obj, self.armature, self.plan(names), reach)}

    def test_needed_reach(self):
        rows = self.report(["S1.L", "Far.L"])
        self.assertAlmostEqual(rows["Far.L"]['needed'], FAR_NEEDED, places=4)
        self.assertFalse(rows["Far.L"]['reaches'])
        self.assertTrue(rows["S1.L"]['reaches'])

    def test_reach_just_above_needed_gives_weight(self):
        select_bones(self.armature, ["Far.L"])
        self.assertEqual(run(reach=FAR_NEEDED * 1.01), {'FINISHED'})
        self.assertIn("Far.L", self.obj.vertex_groups)

    def test_reach_just_below_needed_gives_none(self):
        select_bones(self.armature, ["Far.L"])
        self.assertEqual(run(reach=FAR_NEEDED * 0.99), {'CANCELLED'})
        self.assertNotIn("Far.L", self.obj.vertex_groups)

    def reason(self, names, keep=KEEP, reach=REACH, selected_only=False, mode='PARENT', group=""):
        plan = self.plan(names, mode, group)
        counts = distribute_weights_ops.distribute(
            self.obj, self.armature, plan, keep, reach, selected_only)
        self.assertEqual(counts['vertices'], 0)
        rows = distribute_weights_ops.reach_report(self.obj, self.armature, plan, reach)
        return distribute_weights_ops.nothing_moved_reason(counts, rows, keep, selected_only)

    def test_reason_no_source_weight(self):
        self.obj.vertex_groups.new(name="Empty")
        self.assertEqual(self.reason(["S1.L"], mode='GROUP', group="Empty"),
                         "No vertex has weight in 'Empty'.")

    def test_reason_keep_one(self):
        self.assertEqual(self.reason(["S1.L"], keep=1.0),
                         "Source Keeps is 1, so nothing moves.")

    def test_reason_no_selected_vertex(self):
        for v in self.obj.data.vertices:
            v.select = False
        self.assertEqual(
            self.reason(["S1.L"], selected_only=True),
            "Only Selected Vertices is on, and no selected vertex has source weight.")

    def test_reason_beyond_reach(self):
        self.assertEqual(
            self.reason(["Far.L"]),
            "Every vertex with source weight is beyond reach. Raise Reach above 2.34.")

    def test_note_for_a_bone_that_got_nothing(self):
        counts = distribute_weights_ops.distribute(
            self.obj, self.armature, self.plan(["S1.L", "Far.L"]), KEEP, REACH, False)
        self.assertGreater(counts['received']["S1.L"], 0.0)
        self.assertEqual(counts['received']["Far.L"], 0.0)
        row = self.report(["Far.L"])["Far.L"]
        self.assertEqual(distribute_weights_ops.no_weight_note(row, REACH),
                         "needs Reach above 2.34")

    def test_run_with_a_bone_out_of_reach_still_finishes(self):
        # The bone that got nothing is named in the warning, and gets no group
        select_bones(self.armature, ["S1.L", "Far.L"])
        self.assertEqual(run(), {'FINISHED'})
        self.assertIn("S1.L", self.obj.vertex_groups)
        self.assertNotIn("Far.L", self.obj.vertex_groups)

    def test_check_reach_result_goes_out_of_date(self):
        props = bpy.context.scene.rig_weaver_props
        props.distribute_source = 'PARENT'
        props.distribute_reach = REACH
        select_bones(self.armature, ["S1.L", "Far.L"])
        self.assertEqual(bpy.ops.rig_weaver.distribute_check_reach(), {'FINISHED'})
        bones, _ = distribute_weights_ops.target_bones(self.armature)
        state, rows = distribute_weights_ops.reach_check_state(self.obj, bones, props)
        self.assertEqual(state, 'current')
        self.assertEqual([row['reaches'] for row in rows], [True, False])
        props.distribute_reach = 3.0
        self.assertEqual(distribute_weights_ops.reach_check_state(self.obj, bones, props)[0],
                         'stale')


class WeightPaintBonesTest(unittest.TestCase):
    """Enter Weight Paint / Make Bones Selectable leaves the bones clickable."""

    def setUp(self):
        new_scene()
        self.obj, self.armature = arm_rig()

    def assert_bones_clickable(self):
        self.assertEqual(self.obj.mode, 'WEIGHT_PAINT')
        self.assertEqual(self.armature.mode, 'POSE')
        self.assertEqual(bpy.context.view_layer.objects.active, self.obj)

    def test_from_object_mode(self):
        self.assertEqual(bpy.ops.rig_weaver.weight_paint_bones(), {'FINISHED'})
        self.assert_bones_clickable()

    def test_from_weight_paint_without_the_armature(self):
        bpy.ops.object.mode_set(mode='WEIGHT_PAINT')
        self.assertEqual(self.armature.mode, 'OBJECT')
        self.assertEqual(bpy.ops.rig_weaver.weight_paint_bones(), {'FINISHED'})
        self.assert_bones_clickable()

    def assert_refused(self):
        with self.assertRaises(RuntimeError):
            bpy.ops.rig_weaver.weight_paint_bones()
        self.assertEqual(self.obj.mode, 'OBJECT')
        self.assertEqual(self.armature.mode, 'OBJECT')

    def test_hidden_armature(self):
        self.armature.hide_set(True)
        self.assertEqual(distribute_weights_ops.armature_problem(self.armature), 'HIDDEN')
        self.assert_refused()

    def test_unselectable_armature(self):
        self.armature.hide_select = True
        self.assertEqual(distribute_weights_ops.armature_problem(self.armature),
                         'UNSELECTABLE')
        self.assert_refused()


if __name__ == '__main__':
    unittest.main()
