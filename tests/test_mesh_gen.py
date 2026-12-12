# Tests for Generate Proxy Mesh: world placement, welded panels, spline edges

import math
import unittest

import bpy
import numpy as np
from mathutils import Vector

from src import mesh_geometry
from src.operators import mesh_gen_ops


def new_scene():
    """Empty the current file."""
    bpy.ops.wm.read_factory_settings(use_empty=True)


def armature_with_chains(chains, location=(0, 0, 0), rotation_z=0.0, scale=1.0):
    """
    Create an armature whose chains hang down from a shared root bone.

    Parameters
    ----------
    chains : list of tuple
        One ``(x, y, bone_count)`` per chain; each bone is 0.5 long and points
        down -Z from z = 2.
    location, rotation_z, scale
        The armature object's transform (rotation about Z, in radians).

    Returns
    -------
    bpy.types.Object
        The armature, active, in Pose Mode, with every chain bone selected and
        the root bone not selected.
    """
    arm_data = bpy.data.armatures.new("Arm")
    arm_obj = bpy.data.objects.new("Arm", arm_data)
    bpy.context.scene.collection.objects.link(arm_obj)
    arm_obj.location = location
    arm_obj.rotation_euler = (0.0, 0.0, rotation_z)
    arm_obj.scale = (scale, scale, scale)
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode='EDIT')
    root = arm_data.edit_bones.new("root")
    root.head = (0, 0, 2.2)
    root.tail = (0, 0, 2.4)
    for ci, (x, y, count) in enumerate(chains):
        parent = root
        for li in range(count):
            eb = arm_data.edit_bones.new(f"c{ci}_{li}")
            eb.head = (x, y, 2.0 - 0.5 * li)
            eb.tail = (x, y, 1.5 - 0.5 * li)
            eb.parent = parent
            parent = eb
    bpy.ops.object.mode_set(mode='POSE')
    for bone in arm_data.bones:
        bone.select = bone.name != "root"
    return arm_obj


def generate(**settings):
    """
    Run Generate Proxy Mesh with the given RigWeaver properties.

    Returns
    -------
    bpy.types.Object
        The generated mesh object.
    """
    props = bpy.context.scene.rig_weaver_props
    for name, value in settings.items():
        setattr(props, name, value)
    assert bpy.ops.rig_weaver.generate_mesh() == {'FINISHED'}
    return bpy.context.view_layer.objects.active


class WorldSpaceTest(unittest.TestCase):
    """The proxy mesh follows the armature object's transform."""

    def setUp(self):
        new_scene()
        self.arm_obj = armature_with_chains(
            [(0.3, 0.0, 3)], location=(2, 0, 0), rotation_z=math.radians(90), scale=0.5)
        self.bones = [self.arm_obj.pose.bones[f"c0_{i}"] for i in range(3)]
        matrix = self.arm_obj.matrix_world
        self.segments = [(matrix @ pb.head, matrix @ pb.tail) for pb in self.bones]

    def test_ribbon_lies_on_bones_at_ribbon_width(self):
        obj = generate(mesh_mode='SURFACE', mesh_ribbon_width=0.1,
                       mesh_bone_subdivisions=2, mesh_auto_rig=False)
        verts = [obj.matrix_world @ v.co for v in obj.data.vertices]
        # _ribbon_from_chain writes each cross section as a (right, left) pair
        for right, left in zip(verts[0::2], verts[1::2]):
            centre = (right + left) / 2
            distance = min(mesh_geometry._distance_to_segment(centre, head, tail)
                           for head, tail in self.segments)
            self.assertLess(distance, 1e-5)
            self.assertAlmostEqual((right - left).length, 0.1, places=5)

    def test_preview_lies_on_bones(self):
        bpy.context.scene.rig_weaver_props.mesh_ribbon_width = 0.1
        self.assertEqual(bpy.ops.rig_weaver.preview_proxy_mesh(), {'FINISHED'})
        obj = bpy.data.objects[mesh_gen_ops._PREVIEW_OBJ_NAME]
        for v in obj.data.vertices:
            distance = min(mesh_geometry._distance_to_segment(obj.matrix_world @ v.co, head, tail)
                           for head, tail in self.segments)
            self.assertLess(distance, 0.05 + 1e-5)

    def test_auto_rig_follows_posed_bone(self):
        obj = generate(mesh_mode='SURFACE', mesh_ribbon_width=0.1,
                       mesh_bone_subdivisions=2, mesh_auto_rig=True)
        posed = self.bones[1]
        posed.rotation_mode = 'XYZ'
        posed.rotation_euler = (math.radians(40), 0.0, 0.0)
        bpy.context.view_layer.update()
        evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
        arm_matrix = self.arm_obj.matrix_world
        moved = 0.0
        for v in obj.data.vertices:
            # Expected: the weighted sum of each bone's rest-to-pose transform
            expected = Vector()
            total = 0.0
            for g in v.groups:
                pb = self.arm_obj.pose.bones[obj.vertex_groups[g.group].name]
                skin = (arm_matrix @ pb.matrix @ pb.bone.matrix_local.inverted()
                        @ arm_matrix.inverted())
                expected += g.weight * (skin @ v.co)
                total += g.weight
            expected /= total
            actual = evaluated.vertices[v.index].co
            self.assertLess((actual - expected).length, 1e-4)
            moved = max(moved, (actual - v.co).length)
        self.assertGreater(moved, 0.05)


class RestPoseTest(unittest.TestCase):
    """The proxy mesh is built from the bones' rest pose, whatever the pose."""

    def setUp(self):
        new_scene()
        self.arm_obj = armature_with_chains(
            [(0.3, 0.0, 3), (0.6, 0.0, 3)], location=(1, 2, 0), rotation_z=math.radians(30))
        posed = self.arm_obj.pose.bones["c0_1"]
        posed.rotation_mode = 'XYZ'
        posed.rotation_euler = (math.radians(60), 0.0, 0.0)
        bpy.context.view_layer.update()
        matrix = self.arm_obj.matrix_world
        self.rest_segments = [
            (matrix @ pb.bone.head_local, matrix @ pb.bone.tail_local)
            for pb in self.arm_obj.pose.bones if pb.name != "root"]

    def assert_on_rest_bones(self, obj, tolerance):
        for v in obj.data.vertices:
            distance = min(mesh_geometry._distance_to_segment(obj.matrix_world @ v.co, head, tail)
                           for head, tail in self.rest_segments)
            self.assertLess(distance, tolerance)

    def test_ribbons_lie_on_rest_bones(self):
        # Ribbon centres lie on the bones; each side is half a Ribbon Width away
        obj = generate(mesh_mode='INDIVIDUAL', mesh_split_objects=False, mesh_ribbon_width=0.1,
                       mesh_bone_subdivisions=2, mesh_auto_rig=False)
        self.assert_on_rest_bones(obj, 0.05 + 1e-5)

    def test_surface_stays_in_the_rest_plane(self):
        # Both chains hang in the armature's local plane y = 0
        obj = generate(mesh_mode='SURFACE', mesh_auto_rig=False)
        to_local = self.arm_obj.matrix_world.inverted()
        for v in obj.data.vertices:
            self.assertAlmostEqual((to_local @ (obj.matrix_world @ v.co)).y, 0.0, places=5)


class RibbonRollTest(unittest.TestCase):
    """Ribbon Roll turns each ribbon around its bones like a bone Roll."""

    SUBDIVISIONS = 2

    def setUp(self):
        new_scene()
        self.arm_obj = armature_with_chains(
            [(0.3, 0.0, 3), (0.6, 0.2, 3)], location=(1, 2, 0),
            rotation_z=math.radians(35), scale=0.5)
        self.set_rolls(0.4)

    def set_rolls(self, roll):
        """Give every bone the same Edit Mode roll and select the chains again."""
        bpy.context.view_layer.objects.active = self.arm_obj
        bpy.ops.object.mode_set(mode='EDIT')
        for eb in self.arm_obj.data.edit_bones:
            eb.roll = roll
        bpy.ops.object.mode_set(mode='POSE')
        for bone in self.arm_obj.data.bones:
            bone.select = bone.name != "root"

    def chain_bones(self, ci):
        return [self.arm_obj.data.bones[f"c{ci}_{i}"] for i in range(3)]

    def world_x(self, bone):
        return (self.arm_obj.matrix_world.to_3x3() @ bone.matrix_local.col[0].xyz).normalized()

    def width_directions(self, obj, chain_ids):
        """
        Pair each cross section of the ribbons with the bone it belongs to.

        Returns
        -------
        list of tuple
            ``(bone name, unit right-minus-left direction, centre, width)``.
        """
        verts = [obj.matrix_world @ v.co for v in obj.data.vertices]
        sections = list(zip(verts[0::2], verts[1::2]))
        per_chain = 3 * self.SUBDIVISIONS + 1
        result = []
        for n, ci in enumerate(chain_ids):
            bones = self.chain_bones(ci)
            for k, (right, left) in enumerate(sections[n * per_chain:(n + 1) * per_chain]):
                bone = bones[min(k // self.SUBDIVISIONS, len(bones) - 1)]
                result.append((bone.name, (right - left).normalized(),
                               (right + left) / 2, (right - left).length))
        return result

    def assert_matches_bone_roll(self, obj, chain_ids, roll):
        # Oracle: the bones' own X axes after adding the same roll in Edit Mode
        found = self.width_directions(obj, chain_ids)
        self.set_rolls(0.4 + roll)
        matrix = self.arm_obj.matrix_world
        for name, direction, centre, width in found:
            bone = self.arm_obj.data.bones[name]
            self.assertLess((direction - self.world_x(bone)).length, 1e-5)
            self.assertLess(mesh_geometry._distance_to_segment(
                centre, matrix @ bone.head_local, matrix @ bone.tail_local), 1e-5)
            self.assertAlmostEqual(width, 0.1, places=5)

    def select_chain(self, ci):
        for bone in self.arm_obj.data.bones:
            bone.select = bone.name.startswith(f"c{ci}_")

    def test_single_chain(self):
        for degrees in (90, -45):
            with self.subTest(roll=degrees):
                self.set_rolls(0.4)
                self.select_chain(0)
                obj = generate(mesh_mode='SURFACE', mesh_ribbon_width=0.1,
                               mesh_ribbon_roll=math.radians(degrees),
                               mesh_bone_subdivisions=self.SUBDIVISIONS, mesh_auto_rig=False)
                self.assert_matches_bone_roll(obj, [0], math.radians(degrees))

    def test_individual_chains(self):
        obj = generate(mesh_mode='INDIVIDUAL', mesh_split_objects=False, mesh_ribbon_width=0.1,
                       mesh_ribbon_roll=math.radians(90),
                       mesh_bone_subdivisions=self.SUBDIVISIONS, mesh_auto_rig=False)
        # Chains come from a set, so find which chain each ribbon was built from
        first = obj.matrix_world @ obj.data.vertices[0].co
        order = sorted((0, 1), key=lambda ci: (
            self.arm_obj.matrix_world @ self.chain_bones(ci)[0].head_local - first).length)
        self.assert_matches_bone_roll(obj, order, math.radians(90))

    def test_zero_roll_follows_bone_x(self):
        self.select_chain(0)
        obj = generate(mesh_mode='SURFACE', mesh_ribbon_width=0.1, mesh_ribbon_roll=0.0,
                       mesh_bone_subdivisions=self.SUBDIVISIONS, mesh_auto_rig=False)
        self.assert_matches_bone_roll(obj, [0], 0.0)

    def test_preview_follows_roll(self):
        self.select_chain(0)
        props = bpy.context.scene.rig_weaver_props
        props.mesh_mode = 'SURFACE'
        props.mesh_ribbon_width = 0.1
        props.mesh_ribbon_roll = 0.0
        props.mesh_bone_subdivisions = self.SUBDIVISIONS
        self.assertEqual(bpy.ops.rig_weaver.preview_proxy_mesh(), {'FINISHED'})
        # Changing the setting redraws the open preview
        props.mesh_ribbon_roll = math.radians(90)
        obj = bpy.data.objects[mesh_gen_ops._PREVIEW_OBJ_NAME]
        self.assert_matches_bone_roll(obj, [0], math.radians(90))


class RibbonExtendTest(unittest.TestCase):
    """Extend Start and Extend End lengthen each ribbon along its end bones."""

    SUBDIVISIONS = 2
    BONES = 3

    def setUp(self):
        new_scene()
        self.arm_obj = armature_with_chains(
            [(0.3, 0.0, self.BONES), (0.6, 0.0, self.BONES)], location=(1, 2, 0),
            rotation_z=math.radians(35), scale=0.5)

    def select_chain(self, ci):
        for bone in self.arm_obj.data.bones:
            bone.select = bone.name.startswith(f"c{ci}_")

    def ends(self, ci):
        """World head and unit direction of the first bone, tail and direction of the last."""
        matrix = self.arm_obj.matrix_world
        first = self.arm_obj.data.bones[f"c{ci}_0"]
        last = self.arm_obj.data.bones[f"c{ci}_{self.BONES - 1}"]
        head, first_tail = matrix @ first.head_local, matrix @ first.tail_local
        last_head, tail = matrix @ last.head_local, matrix @ last.tail_local
        return head, (first_tail - head).normalized(), tail, (tail - last_head).normalized()

    @staticmethod
    def sections(obj):
        """Return (centre, right minus left) per cross section."""
        verts = [obj.matrix_world @ v.co for v in obj.data.vertices]
        return [((r + l) / 2, r - l) for r, l in zip(verts[0::2], verts[1::2])]

    def assert_extended(self, sections, ci, start, end):
        sub = self.SUBDIVISIONS
        self.assertEqual(len(sections), (self.BONES + 2) * sub + 1)
        head, first_dir, tail, last_dir = self.ends(ci)
        centres = [c for c, _ in sections]
        for s in range(sub + 1):
            # Start rows run evenly from the start point up to the first head
            expected = head - first_dir * start * (1 - s / sub)
            self.assertLess((centres[s] - expected).length, 1e-5)
            # End rows run evenly from the last tail out to the end point
            expected = tail + last_dir * end * (s / sub)
            self.assertLess((centres[-1 - sub + s] - expected).length, 1e-5)

    def test_single_chain(self):
        self.select_chain(0)
        obj = generate(mesh_mode='SURFACE', mesh_ribbon_extend_start=0.2,
                       mesh_ribbon_extend_end=0.3,
                       mesh_bone_subdivisions=self.SUBDIVISIONS, mesh_auto_rig=False)
        self.assert_extended(self.sections(obj), 0, 0.2, 0.3)

    def test_individual_chains(self):
        obj = generate(mesh_mode='INDIVIDUAL', mesh_split_objects=False,
                       mesh_ribbon_extend_start=0.2, mesh_ribbon_extend_end=0.3,
                       mesh_bone_subdivisions=self.SUBDIVISIONS, mesh_auto_rig=False)
        sections = self.sections(obj)
        per_chain = (self.BONES + 2) * self.SUBDIVISIONS + 1
        self.assertEqual(len(sections), 2 * per_chain)
        # Chains come from a set, so match each ribbon to the nearest chain start
        for n in range(2):
            ribbon = sections[n * per_chain:(n + 1) * per_chain]
            ci = min((0, 1), key=lambda c: (self.ends(c)[0] - ribbon[0][0]).length)
            with self.subTest(chain=ci):
                self.assert_extended(ribbon, ci, 0.2, 0.3)

    def test_zero_adds_no_rows(self):
        self.select_chain(0)
        obj = generate(mesh_mode='SURFACE', mesh_ribbon_extend_start=0.0,
                       mesh_ribbon_extend_end=0.0,
                       mesh_bone_subdivisions=self.SUBDIVISIONS, mesh_auto_rig=False)
        sections = self.sections(obj)
        self.assertEqual(len(sections), self.BONES * self.SUBDIVISIONS + 1)
        head, _, tail, _ = self.ends(0)
        self.assertLess((sections[0][0] - head).length, 1e-5)
        self.assertLess((sections[-1][0] - tail).length, 1e-5)

    def test_extension_follows_ribbon_roll(self):
        self.select_chain(0)
        obj = generate(mesh_mode='SURFACE', mesh_ribbon_width=0.1,
                       mesh_ribbon_roll=math.radians(90), mesh_ribbon_extend_start=0.2,
                       mesh_ribbon_extend_end=0.3,
                       mesh_bone_subdivisions=self.SUBDIVISIONS, mesh_auto_rig=False)
        widths = [w for _, w in self.sections(obj)]
        sub = self.SUBDIVISIONS
        # The start rows share the first bone's width, the end rows the last bone's
        for s in range(sub):
            self.assertLess((widths[s] - widths[sub]).length, 1e-5)
        for s in range(1, sub + 1):
            self.assertLess((widths[-s] - widths[-sub - 1]).length, 1e-5)

    def test_auto_rig_weights_extension_to_end_bones(self):
        self.select_chain(0)
        obj = generate(mesh_mode='SURFACE', mesh_ribbon_extend_start=0.2,
                       mesh_ribbon_extend_end=0.3,
                       mesh_bone_subdivisions=self.SUBDIVISIONS, mesh_auto_rig=True)
        sub = self.SUBDIVISIONS
        count = len(obj.data.vertices) // 2

        def groups(section):
            return {obj.vertex_groups[g.group].name
                    for side in (0, 1) for g in obj.data.vertices[section * 2 + side].groups}
        # The outermost rows are weighted to their end bone alone
        self.assertEqual(groups(0), {"c0_0"})
        self.assertEqual(groups(count - 1), {f"c0_{self.BONES - 1}"})
        for s in range(sub):
            self.assertIn("c0_0", groups(s))
            self.assertIn(f"c0_{self.BONES - 1}", groups(count - 1 - s))

    def test_preview_follows_extend_end(self):
        self.select_chain(0)
        props = bpy.context.scene.rig_weaver_props
        props.mesh_mode = 'SURFACE'
        props.mesh_bone_subdivisions = self.SUBDIVISIONS
        self.assertEqual(bpy.ops.rig_weaver.preview_proxy_mesh(), {'FINISHED'})
        props.mesh_ribbon_extend_start = 0.2
        props.mesh_ribbon_extend_end = 0.3
        obj = bpy.data.objects[mesh_gen_ops._PREVIEW_OBJ_NAME]
        self.assert_extended(self.sections(obj), 0, 0.2, 0.3)


class RibbonColumnsTest(unittest.TestCase):
    """Ribbon Columns splits each ribbon evenly across its width."""

    SUBDIVISIONS = 2
    BONES = 3
    COLUMNS = 4

    def setUp(self):
        new_scene()
        self.arm_obj = armature_with_chains(
            [(0.3, 0.0, self.BONES), (0.6, 0.0, self.BONES)], location=(1, 2, 0),
            rotation_z=math.radians(35), scale=0.5)

    def select_chain(self, ci):
        for bone in self.arm_obj.data.bones:
            bone.select = bone.name.startswith(f"c{ci}_")

    def generate_columns(self, **settings):
        return generate(mesh_ribbon_width=0.1, mesh_ribbon_columns=self.COLUMNS,
                        mesh_bone_subdivisions=self.SUBDIVISIONS, mesh_auto_rig=False,
                        **settings)

    def rows(self, obj):
        """Split the world vertices into rows of COLUMNS + 1, right to left."""
        verts = [obj.matrix_world @ v.co for v in obj.data.vertices]
        k = self.COLUMNS + 1
        self.assertEqual(len(verts) % k, 0)
        return [verts[i:i + k] for i in range(0, len(verts), k)]

    def assert_even_rows(self, rows):
        for row in rows:
            steps = [b - a for a, b in zip(row, row[1:])]
            for step in steps:
                self.assertLess((step - steps[0]).length, 1e-5)
            self.assertAlmostEqual((row[0] - row[-1]).length, 0.1, places=5)

    def test_rows_split_evenly_with_roll_and_extend(self):
        self.select_chain(0)
        obj = self.generate_columns(mesh_mode='SURFACE', mesh_ribbon_roll=math.radians(90),
                                    mesh_ribbon_extend_start=0.2, mesh_ribbon_extend_end=0.3)
        rows = self.rows(obj)
        self.assertEqual(len(rows), (self.BONES + 2) * self.SUBDIVISIONS + 1)
        self.assert_even_rows(rows)
        self.assertEqual(len(obj.data.polygons), (len(rows) - 1) * self.COLUMNS)
        self.assertEqual(piece_count(obj), 1)

    def test_middle_column_on_bones(self):
        self.select_chain(0)
        obj = self.generate_columns(mesh_mode='SURFACE')
        matrix = self.arm_obj.matrix_world
        segments = [(matrix @ b.head_local, matrix @ b.tail_local)
                    for b in self.arm_obj.data.bones if b.name.startswith("c0_")]
        for row in self.rows(obj):
            middle = row[self.COLUMNS // 2]
            distance = min(mesh_geometry._distance_to_segment(middle, head, tail)
                           for head, tail in segments)
            self.assertLess(distance, 1e-5)

    def test_uvs_run_right_to_left(self):
        self.select_chain(0)
        obj = self.generate_columns(mesh_mode='SURFACE', mesh_generate_uvs=True)
        me = obj.data
        uv = me.uv_layers["UVMap"].data
        k = self.COLUMNS + 1
        for p in me.polygons:
            for li in p.loop_indices:
                c = me.loops[li].vertex_index % k
                self.assertAlmostEqual(uv[li].uv.x, 1.0 - c / self.COLUMNS, places=5)

    def test_individual_chains(self):
        obj = self.generate_columns(mesh_mode='INDIVIDUAL', mesh_split_objects=False)
        rows = self.rows(obj)
        per_chain = self.BONES * self.SUBDIVISIONS + 1
        self.assertEqual(len(rows), 2 * per_chain)
        self.assert_even_rows(rows)
        self.assertEqual(len(obj.data.polygons), 2 * (per_chain - 1) * self.COLUMNS)
        self.assertEqual(piece_count(obj), 2)

    def test_preview_follows_columns(self):
        self.select_chain(0)
        props = bpy.context.scene.rig_weaver_props
        props.mesh_mode = 'SURFACE'
        props.mesh_ribbon_width = 0.1
        props.mesh_bone_subdivisions = self.SUBDIVISIONS
        props.mesh_ribbon_columns = 1
        self.assertEqual(bpy.ops.rig_weaver.preview_proxy_mesh(), {'FINISHED'})
        props.mesh_ribbon_columns = self.COLUMNS
        obj = bpy.data.objects[mesh_gen_ops._PREVIEW_OBJ_NAME]
        rows = self.rows(obj)
        self.assertEqual(len(rows), self.BONES * self.SUBDIVISIONS + 1)
        self.assert_even_rows(rows)


class RecordingLayout:
    """Stand-in for a panel layout that records ``prop`` calls in draw order."""

    def __init__(self, names):
        object.__setattr__(self, "names", names)

    def prop(self, data, name, *args, **kwargs):
        self.names.append(name)

    def __getattr__(self, attr):
        # box(), row(), column(), operator() and the rest: nested layouts
        # draw into the same list; other calls draw nothing
        return lambda *args, **kwargs: RecordingLayout(self.names)

    def __setattr__(self, attr, value):
        pass


class PanelOrderTest(unittest.TestCase):
    """Ribbon Columns sits under Longitudinal Subdivisions in Individual mode."""

    def setUp(self):
        new_scene()
        armature_with_chains([(0.3, 0.0, 2)])

    def drawn(self, mode):
        """Return the setting names the RigWeaver panel draws, in order."""
        from src.ui.panel import VIEW3D_PT_rig_weaver
        bpy.context.scene.rig_weaver_props.mesh_mode = mode
        names = []
        panel = type("Panel", (), {"layout": RecordingLayout(names)})()
        VIEW3D_PT_rig_weaver.draw(panel, bpy.context)
        return names

    def test_individual_under_longitudinal_subdivisions(self):
        names = self.drawn('INDIVIDUAL')
        self.assertEqual(names.count("mesh_ribbon_columns"), 1)
        at = names.index("mesh_bone_subdivisions")
        self.assertEqual(names[at + 1], "mesh_ribbon_columns")

    def test_surface_after_extend_end(self):
        names = self.drawn('SURFACE')
        self.assertEqual(names.count("mesh_ribbon_columns"), 1)
        at = names.index("mesh_ribbon_extend_end")
        self.assertEqual(names[at + 1], "mesh_ribbon_columns")

    def test_tree_hides_it(self):
        self.assertNotIn("mesh_ribbon_columns", self.drawn('TREE'))


class TreeErrorTest(unittest.TestCase):
    """A Tree mode failure reaches the user with its reason."""

    def test_bridge_filter_removed_everything(self):
        new_scene()
        armature_with_chains([(0.0, 0.0, 2), (0.3, 0.0, 2), (0.6, 0.0, 2)])
        props = bpy.context.scene.rig_weaver_props
        props.mesh_mode = 'TREE'
        props.mesh_tree_alpha_factor = 0.1
        with self.assertRaises(RuntimeError) as caught:
            bpy.ops.rig_weaver.generate_mesh()
        self.assertIn("Bridge Filter removed all triangles", str(caught.exception))


class PreviewOutsidePoseTest(unittest.TestCase):
    """Leaving Pose Mode discards the proxy mesh preview."""

    def setUp(self):
        # Loading factory settings keeps only persistent handlers
        new_scene()
        self.arm_obj = armature_with_chains([(0.3, 0.0, 2)])
        self.assertEqual(bpy.ops.rig_weaver.preview_proxy_mesh(), {'FINISHED'})

    def assert_discarded(self):
        self.assertIsNone(bpy.data.objects.get(mesh_gen_ops._PREVIEW_OBJ_NAME))
        self.assertIsNone(bpy.data.collections.get(mesh_gen_ops._PREVIEW_COLLECTION_NAME))

    def test_object_mode(self):
        bpy.ops.object.mode_set(mode='OBJECT')
        self.assert_discarded()

    def test_edit_mode(self):
        bpy.ops.object.mode_set(mode='EDIT')
        self.assert_discarded()

    def test_weight_paint_from_pose_mode(self):
        # The armature stays in Pose Mode while the mesh is weight painted
        mesh = bpy.data.objects.new("Plane", bpy.data.meshes.new("Plane"))
        bpy.context.scene.collection.objects.link(mesh)
        mesh.select_set(True)
        bpy.context.view_layer.objects.active = mesh
        bpy.ops.object.mode_set(mode='WEIGHT_PAINT')
        self.assertEqual(self.arm_obj.mode, 'POSE')
        self.assert_discarded()

    def test_pose_change_keeps_preview(self):
        self.arm_obj.pose.bones["c0_0"].location.x = 0.1
        bpy.context.view_layer.update()
        self.assertIsNotNone(bpy.data.objects.get(mesh_gen_ops._PREVIEW_OBJ_NAME))


class UpdateMeshKeepsTest(unittest.TestCase):
    """Update Mesh keeps the proxy's material slots and vertex group names."""

    def setUp(self):
        new_scene()
        self.arm_obj = armature_with_chains([(0.3, 0.0, 3), (0.6, 0.0, 3)])
        self.obj = generate(mesh_mode='SURFACE', mesh_auto_rig=True)
        self.material = bpy.data.materials.new("Cloth")
        self.obj.data.materials.append(self.material)
        pin = self.obj.vertex_groups.new(name="pin")
        pin.add([0, 1], 1.0, 'REPLACE')
        pin.lock_weight = True
        self.names_before = [g.name for g in self.obj.vertex_groups]
        bpy.context.view_layer.objects.active = self.arm_obj
        bpy.ops.object.mode_set(mode='POSE')
        for bone in self.arm_obj.data.bones:
            bone.select = bone.name != "root"
        self.assertEqual(bpy.ops.rig_weaver.update_mesh(), {'FINISHED'})

    def weights(self, name):
        index = self.obj.vertex_groups[name].index
        return [g.weight for v in self.obj.data.vertices for g in v.groups if g.group == index]

    def test_material_slots_kept(self):
        self.assertEqual(list(self.obj.data.materials), [self.material])

    def test_group_names_kept_in_order_without_copies(self):
        self.assertEqual([g.name for g in self.obj.vertex_groups], self.names_before)

    def test_other_groups_empty_and_still_locked(self):
        self.assertEqual(self.weights("pin"), [])
        self.assertTrue(self.obj.vertex_groups["pin"].lock_weight)

    def test_bone_groups_refilled(self):
        for name in self.names_before:
            if name != "pin":
                with self.subTest(group=name):
                    self.assertTrue(self.weights(name))


def piece_count(obj):
    """
    Count the connected pieces of a mesh object.

    Returns
    -------
    int
        The number of groups of vertices linked by edges.
    """
    links = {v.index: set() for v in obj.data.vertices}
    for e in obj.data.edges:
        a, b = e.vertices
        links[a].add(b)
        links[b].add(a)
    seen = set()
    pieces = 0
    for start in links:
        if start in seen:
            continue
        pieces += 1
        stack = [start]
        while stack:
            vi = stack.pop()
            if vi not in seen:
                seen.add(vi)
                stack.extend(links[vi] - seen)
    return pieces


def euler_characteristic(obj):
    """Return vertex count minus edge count plus face count: 1 for a sheet, 0 for an open tube."""
    me = obj.data
    return len(me.vertices) - len(me.edges) + len(me.polygons)


LATERAL_MODES = ('LINEAR', 'CATMULL_ROM', 'NATURAL_CUBIC')


class WeldedSurfaceTest(unittest.TestCase):
    """Connected Surface and Connected Loop give one piece."""

    def setUp(self):
        new_scene()

    def generate_each_lateral_mode(self, chains, **settings):
        """Yield (lateral mode, generated object) for every lateral interpolation."""
        arm_obj = armature_with_chains(chains)
        for lateral in LATERAL_MODES:
            # Generate leaves the new mesh active and the bones deselected
            bpy.context.view_layer.objects.active = arm_obj
            for bone in arm_obj.data.bones:
                bone.select = bone.name != "root"
            obj = generate(mesh_lateral_interpolation=lateral, mesh_auto_rig=False, **settings)
            yield lateral, obj

    def test_surface_is_one_sheet(self):
        chains = [(-0.5, 0.0, 2), (0.0, 0.0, 2), (0.5, 0.0, 2)]
        for lateral, obj in self.generate_each_lateral_mode(chains, mesh_mode='SURFACE'):
            with self.subTest(lateral=lateral):
                self.assertEqual(piece_count(obj), 1)
                self.assertEqual(euler_characteristic(obj), 1)

    def test_unequal_chains_are_one_piece(self):
        chains = [(-0.5, 0.0, 3), (0.0, 0.0, 1), (0.5, 0.0, 2), (1.0, 0.0, 3)]
        for lateral, obj in self.generate_each_lateral_mode(chains, mesh_mode='SURFACE'):
            with self.subTest(lateral=lateral):
                self.assertEqual(piece_count(obj), 1)
                self.assertTrue(any(len(p.vertices) == 3 for p in obj.data.polygons))

    def test_loop_is_one_open_tube(self):
        chains = [(math.cos(a), math.sin(a), 2) for a in (0, math.pi / 2, math.pi, 1.5 * math.pi)]
        for lateral, obj in self.generate_each_lateral_mode(chains, mesh_mode='SURFACE_LOOP'):
            with self.subTest(lateral=lateral):
                self.assertEqual(piece_count(obj), 1)
                self.assertEqual(euler_characteristic(obj), 0)

    def test_loop_uvs_cross_the_seam_once(self):
        chains = [(math.cos(a), math.sin(a), 2) for a in (0, math.pi / 2, math.pi, 1.5 * math.pi)]
        for lateral, obj in self.generate_each_lateral_mode(
                chains, mesh_mode='SURFACE_LOOP', mesh_generate_uvs=True):
            with self.subTest(lateral=lateral):
                uv = obj.data.uv_layers["UVMap"].data
                spans = []
                for p in obj.data.polygons:
                    us = [uv[li].uv.x for li in p.loop_indices]
                    spans.append(max(us) - min(us))
                self.assertLess(max(spans), 0.5)
                self.assertAlmostEqual(max(uv[li].uv.x for li in range(len(uv))), 1.0, places=5)


def lateral_samplers(points):
    """
    Return the open-surface lateral splines through ``points``, one row deep.

    Returns
    -------
    dict of str to callable
        'NATURAL_CUBIC' and 'CATMULL_ROM', each mapping a parameter t to a
        position (chain i is at t = i).
    """
    pts = np.array([list(p) for p in points], dtype=float)
    second = mesh_geometry._solve_nc_spline_M(pts, False)
    levels = [[p] for p in points]
    n = len(points)
    return {
        'NATURAL_CUBIC': lambda t: Vector(mesh_geometry._nc_eval(t, pts, second, False)),
        'CATMULL_ROM': lambda t: mesh_geometry._cr_col(levels, n, t, 1, False)[0],
    }


class SplineEdgeTest(unittest.TestCase):
    """The smooth lateral splines extend half a step past the outer chains."""

    def test_straight_chains_extend_half_a_step(self):
        points = [Vector((float(x), 0.0, 0.0)) for x in range(4)]
        for name, sample in lateral_samplers(points).items():
            with self.subTest(spline=name):
                self.assertAlmostEqual(sample(-0.5).x, -0.5, places=6)
                self.assertAlmostEqual(sample(3.5).x, 3.5, places=6)
                for i, p in enumerate(points):
                    self.assertLess((sample(float(i)) - p).length, 1e-6)

    def test_two_chains_extend_half_a_step(self):
        points = [Vector((0.0, 0.0, 0.0)), Vector((1.0, 0.0, 0.0))]
        for name, sample in lateral_samplers(points).items():
            with self.subTest(spline=name):
                self.assertAlmostEqual(sample(-0.5).x, -0.5, places=6)
                self.assertAlmostEqual(sample(1.5).x, 1.5, places=6)

    def test_columns_on_an_arc_keep_their_order(self):
        points = [Vector((math.cos(a), math.sin(a), 0.0)) for a in (0.0, 0.6, 1.2, 1.8)]
        # Panel columns as _cross_section_mesh samples them, resolution 2
        ts = [i - 0.5 + s / 4 for i in range(4) for s in range(4)] + [3.5]
        for name, sample in lateral_samplers(points).items():
            with self.subTest(spline=name):
                cols = [sample(t) for t in ts]
                steps = [b - a for a, b in zip(cols, cols[1:])]
                for a, b in zip(steps, steps[1:]):
                    self.assertGreater(a.dot(b), 0.0)


if __name__ == '__main__':
    unittest.main()
