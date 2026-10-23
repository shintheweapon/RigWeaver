# Tests for Convex Collidable: the selected vertices of a mesh in Edit Mode
# become a closed convex hull of at most 256 triangles, as a new object, and
# the source mesh stays as it was

import unittest

import bmesh
import bpy
from mathutils import Vector


def new_scene():
    """Empty the current file."""
    bpy.ops.wm.read_factory_settings(use_empty=True)


def sphere_in_edit_mode(segments=96, rings=48):
    """
    Create a moved, turned and scaled UV sphere in a collection of its own,
    in Edit Mode with its upper half (local z > 0) selected.

    Returns
    -------
    bpy.types.Object
        The sphere, active and selected.
    """
    collection = bpy.data.collections.new("Body")
    bpy.context.scene.collection.children.link(collection)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=segments, ring_count=rings)
    obj = bpy.context.object
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    obj.location = (1, 2, 3)
    obj.rotation_euler = (0.3, 0, 0.5)
    obj.scale = (0.3, 0.2, 0.5)
    bpy.context.view_layer.update()
    bpy.ops.object.mode_set(mode='EDIT')
    select(obj, lambda co: co.z > 0)
    return obj


def select(obj, keep):
    """Select exactly the vertices whose local position passes ``keep``."""
    bm = bmesh.from_edit_mesh(obj.data)
    for v in bm.verts:
        v.select = keep(v.co)
    bm.select_flush(True)
    bmesh.update_edit_mesh(obj.data)


def selected_world_points(obj):
    bm = bmesh.from_edit_mesh(obj.data)
    return [obj.matrix_world @ v.co for v in bm.verts if v.select]


def bounds(points):
    low = Vector([min(p[i] for p in points) for i in range(3)])
    high = Vector([max(p[i] for p in points) for i in range(3)])
    return low, high


def world_verts(obj):
    return [obj.matrix_world @ v.co for v in obj.data.vertices]


class ConvexCollidableTest(unittest.TestCase):

    def setUp(self):
        new_scene()
        self.source = sphere_in_edit_mode()
        self.points = selected_world_points(self.source)
        self.before = [v.co.copy() for v in self.source.data.vertices]
        self.selection = [v.select for v in bmesh.from_edit_mesh(self.source.data).verts]
        self.assertEqual(bpy.ops.rig_weaver.make_convex_collidable(name="Chest_hull"),
                         {'FINISHED'})
        self.hull = bpy.data.objects["Chest_hull"]

    def test_closed_triangles_within_cap(self):
        mesh = self.hull.data
        self.assertTrue(all(len(p.vertices) == 3 for p in mesh.polygons))
        self.assertLessEqual(len(mesh.polygons), 256)
        bm = bmesh.new()
        bm.from_mesh(mesh)
        self.assertTrue(all(len(e.link_faces) == 2 for e in bm.edges))
        bm.free()

    def test_convex(self):
        verts = world_verts(self.hull)
        low, high = bounds(verts)
        tolerance = 1e-3 * (high - low).length
        mesh = self.hull.data
        for poly in mesh.polygons:
            origin = mesh.vertices[poly.vertices[0]].co
            worst = max(poly.normal.dot(v.co - origin) for v in mesh.vertices)
            self.assertLess(worst, tolerance)

    def test_within_the_selection(self):
        low, high = bounds(self.points)
        margin = 0.01 * (high - low).length
        for v in world_verts(self.hull):
            for i in range(3):
                self.assertGreaterEqual(v[i], low[i] - margin)
                self.assertLessEqual(v[i], high[i] + margin)

    def test_origin_at_centre_without_rotation_or_scale(self):
        low, high = bounds(world_verts(self.hull))
        self.assertLess((self.hull.location - (low + high) / 2).length, 1e-5)
        self.assertEqual(tuple(self.hull.rotation_euler), (0.0, 0.0, 0.0))
        self.assertEqual(tuple(self.hull.scale), (1.0, 1.0, 1.0))

    def test_in_the_source_collection(self):
        self.assertEqual([c.name for c in self.hull.users_collection], ["Body"])

    def test_source_unchanged(self):
        self.assertEqual([v.co.copy() for v in self.source.data.vertices], self.before)
        self.assertEqual([v.select for v in self.source.data.vertices], self.selection)

    def test_hull_active_in_object_mode(self):
        self.assertEqual(self.source.mode, 'OBJECT')
        self.assertEqual(bpy.context.view_layer.objects.active, self.hull)
        self.assertEqual(bpy.context.selected_objects, [self.hull])

    def test_second_run_gets_blender_suffix(self):
        bpy.context.view_layer.objects.active = self.source
        bpy.ops.object.mode_set(mode='EDIT')
        bpy.ops.rig_weaver.make_convex_collidable(name="Chest_hull")
        self.assertIn("Chest_hull.001", bpy.data.objects)


class SmallSelectionTest(unittest.TestCase):

    def test_hull_within_cap_is_kept_whole(self):
        new_scene()
        source = sphere_in_edit_mode(16, 8)
        count = len({tuple(round(c, 6) for c in p) for p in selected_world_points(source)})
        bpy.ops.rig_weaver.make_convex_collidable(name="Small")
        hull = bpy.data.objects["Small"]
        # Every selected vertex of a sphere's upper half lies on its hull
        self.assertEqual(len(hull.data.vertices), count)
        self.assertEqual(len(hull.data.polygons), 94)


class RefusedTest(unittest.TestCase):

    def setUp(self):
        new_scene()
        self.source = sphere_in_edit_mode()
        self.addCleanup(lambda: bpy.ops.object.mode_set(mode='OBJECT'))

    def assertRefused(self, **kwargs):
        objects = len(bpy.data.objects)
        self.assertEqual(bpy.ops.rig_weaver.make_convex_collidable(**kwargs), {'CANCELLED'})
        self.assertEqual(len(bpy.data.objects), objects)
        self.assertEqual(self.source.mode, 'EDIT')

    def test_empty_name(self):
        self.assertRefused(name="  ")

    def test_collision_prefix(self):
        self.assertRefused(name="collision_convexgeom_Chest")

    def test_three_vertices(self):
        bm = bmesh.from_edit_mesh(self.source.data)
        chosen = {v.index for v in bm.verts[:3]}
        select(self.source, lambda co: False)
        bm = bmesh.from_edit_mesh(self.source.data)
        for v in bm.verts:
            v.select = v.index in chosen
        bmesh.update_edit_mesh(self.source.data)
        self.assertRefused(name="Few")

    def test_flat_selection(self):
        bpy.ops.object.mode_set(mode='OBJECT')
        bpy.ops.mesh.primitive_cube_add()
        self.source = bpy.context.object
        bpy.ops.object.mode_set(mode='EDIT')
        select(self.source, lambda co: co.z > 0)
        self.assertRefused(name="Flat")


class AvailabilityTest(unittest.TestCase):

    def test_not_in_object_mode(self):
        new_scene()
        bpy.ops.mesh.primitive_cube_add()
        self.assertFalse(bpy.ops.rig_weaver.make_convex_collidable.poll())


if __name__ == '__main__':
    unittest.main()
