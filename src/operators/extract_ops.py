"""
Operator: Extract a reduced armature containing only the bones that
have vertex weights (i.e. actually deform a mesh).

NOTE: edit_bone.collections is NOT accessed at all in this operator.
Calling len(edit_bone.collections) triggers EditBone_collections_begin ->
rna_Bone_collections_get which causes a C-level EXCEPTION_ACCESS_VIOLATION
that cannot be caught by Python try/except. The reduced armature is a clean
skeleton; run Analyze afterward to get BoneUtil_* collections on it.
"""
from __future__ import annotations
import json
import math

import bpy
from bpy.props import (
    BoolProperty, EnumProperty, FloatProperty, IntProperty, PointerProperty, StringProperty,
)
from bpy.types import Operator, PropertyGroup
from mathutils import Vector

from .bone_length_ops import MODE_ITEMS as LENGTH_MODE_ITEMS


# ---------------------------------------------------------------------------
# Properties
# ---------------------------------------------------------------------------

def _rig_prop_update(self, context):
    """Recompute the rig preview cache when a geometry-affecting property changes."""
    if self.ui_rig_preview_active:
        from . import rig_from_mesh_ops
        rig_from_mesh_ops._update_rig_preview_cache(context)


def _on_auto_rig_update(self, context):
    """Deactivate envelope preview when Auto-Rig is turned off."""
    if not self.mesh_auto_rig and self.ui_envelope_preview_active:
        from . import mesh_gen_ops
        mesh_gen_ops.deactivate_envelope_preview(self, context)


def _is_mesh(self, obj):
    """Allow only mesh objects as the weight transfer source."""
    return obj.type == 'MESH'


def _on_mesh_prop_update(self, context):
    """Live-regenerate ~RW_PREVIEW when a geometry-affecting property changes."""
    if bpy.data.objects.get("~RW_PREVIEW") is None:
        return
    from . import mesh_gen_ops
    mesh_gen_ops._run_preview(context)


class RigWeaverProperties(PropertyGroup):
    retarget_meshes: BoolProperty(
        name="Retarget Meshes",
        description=(
            "Update Armature modifiers on connected meshes to point to "
            "the new reduced armature instead of the original"
        ),
        default=False,
    )
    auto_bone_orientation: BoolProperty(
        name="Auto Bone Orientation",
        description=(
            "Recalculate bone rolls on the reduced armature so the local Z axis "
            "aligns with global +Z (same as FBX import 'Automatic Bone Orientation')"
        ),
        default=False,
    )
    connect_child_bones: BoolProperty(
        name="Connect Child Bones",
        description=(
            "Connect child bones to their parents in the reduced armature. "
            "Each parent's tail snaps to the child's head, matching Blender's "
            "own Connect operation so bone positions are preserved. Bones whose "
            "direct parent was skipped are left unconnected to avoid wrong positions"
        ),
        default=False,
    )
    mesh_mode: EnumProperty(
        name="Mode",
        items=[
            ('INDIVIDUAL',    "Individual Strips (hair)",
             "One ribbon per chain (hair, fur, loose strands)"),
            ('SURFACE',       "Connected Surface (plane)",
             "Panels between sorted adjacent chains (flat panels, even chain spacing)"),
            ('SURFACE_LOOP',  "Connected Loop (skirt)",
             "Closed surface, last chain connects back to first (skirts, rings, cylinders)"),
            ('SURFACE_SPLIT', "Auto-Split Surface (box pleats)",
             "Connected surface with automatic gap detection (inner/outer loop layouts, box pleats)"),
            ('TREE',          "Tree Surface (non-uniform chain layout)",
             "Sample-point triangulation for branching or irregular layouts (capes, fans)"),
        ],
        default='SURFACE',
        update=_on_mesh_prop_update,
    )
    mesh_split_objects: BoolProperty(
        name="Separate Objects",
        description=(
            "Create one mesh object per chain instead of merging all ribbons "
            "into a single object (only active when Individual Chains is on)"
        ),
        default=False,
    )
    mesh_triangulate: BoolProperty(
        name="Triangulate Face",
        description="Convert all quad faces to triangles in the generated mesh",
        default=False,
        update=_on_mesh_prop_update,
    )
    mesh_panel_resolution: IntProperty(
        name="Lateral Columns",
        description=(
            "Quad columns per panel in the lateral direction (between adjacent "
            "chains). 1 = single column."
        ),
        default=2,
        min=1,
        max=16,
        update=_on_mesh_prop_update,
    )
    mesh_bone_subdivisions: IntProperty(
        name="Longitudinal Subdivisions",
        description=(
            "Subdivisions per bone segment in the longitudinal direction (along "
            "the chain). 1 = one row per bone, 2+ = interpolated rows within "
            "each segment."
        ),
        default=2,
        min=1,
        max=16,
        update=_on_mesh_prop_update,
    )
    mesh_row_interpolation: EnumProperty(
        name="Longitudinal Interpolation",
        description=(
            "Curve shape used between bone midpoints along each chain (longitudinal direction). "
            "Has no effect when Longitudinal Subdivisions is 1."
        ),
        items=[
            ('LINEAR',      "Linear",
             "Straight lines between bone midpoints along the chain"),
            ('CATMULL_ROM', "Catmull-Rom",
             "C1 Smooth spline through bone midpoints, removes angular kinks "
             "where bones meet"),
            ('NATURAL_CUBIC', "Natural Cubic",
             "C2 smooth spline through chain midpoints, smoothest longitudinal profile"),
        ],
        default='LINEAR',
        update=_on_mesh_prop_update,
    )
    mesh_lateral_interpolation: EnumProperty(
        name="Lateral Interpolation",
        description=(
            "Curve shape used between adjacent chains (lateral direction; "
            "controls the surface contour)."
        ),
        items=[
            ('LINEAR',        "Linear",
             "Straight lines between adjacent chain columns, flat-sided panels"),
            ('CATMULL_ROM',   "Catmull-Rom",
             "C1 smooth spline through all chain positions, curved contour "
             "with continuous tangents"),
            ('NATURAL_CUBIC', "Natural Cubic",
             "C2 smooth spline, curvature is also continuous at every chain; "
             "the mathematically smoothest possible contour curve"),
        ],
        default='LINEAR',
        update=_on_mesh_prop_update,
    )
    mesh_lateral_cr_strength: FloatProperty(
        name="Lateral Strength",
        description=(
            "Blend between straight (Linear) and curved (spline) surface profile. "
            "0 = fully straight, 1 = full spline curvature."
        ),
        default=1.0,
        min=0.0,
        max=1.0,
        update=_on_mesh_prop_update,
    )
    mesh_ribbon_width: FloatProperty(
        name="Ribbon Width",
        description="Width of the ribbon mesh generated from a single bone chain",
        default=0.1,
        min=0.001,
        soft_max=1.0,
        unit='LENGTH',
        update=_on_mesh_prop_update,
    )
    mesh_ribbon_roll: FloatProperty(
        name="Ribbon Roll",
        description=(
            "Turn each ribbon around its bones. At 0 the ribbon's width runs "
            "along each bone's X axis. A positive angle turns it the same way "
            "as a positive bone Roll in Edit Mode"
        ),
        default=0.0,
        min=-math.pi,
        max=math.pi,
        subtype='ANGLE',
        update=_on_mesh_prop_update,
    )
    mesh_ribbon_extend_start: FloatProperty(
        name="Extend Start",
        description=(
            "Lengthen each ribbon past the first bone's head by this distance, "
            "along that bone"
        ),
        default=0.0,
        min=0.0,
        soft_max=1.0,
        unit='LENGTH',
        update=_on_mesh_prop_update,
    )
    mesh_ribbon_extend_end: FloatProperty(
        name="Extend End",
        description=(
            "Lengthen each ribbon past the last bone's tail by this distance, "
            "along that bone"
        ),
        default=0.0,
        min=0.0,
        soft_max=1.0,
        unit='LENGTH',
        update=_on_mesh_prop_update,
    )
    mesh_ribbon_columns: IntProperty(
        name="Ribbon Columns",
        description=(
            "Split each ribbon into this many columns across its width. "
            "1 = one quad wide"
        ),
        default=1,
        min=1,
        max=16,
        update=_on_mesh_prop_update,
    )
    mesh_strip_gap_factor: FloatProperty(
        name="Gap Factor",
        description=(
            "A gap larger than this multiple of the median inter-chain distance "
            "is treated as a strip boundary"
        ),
        default=2.0,
        min=1.1,
        soft_max=10.0,
        update=_on_mesh_prop_update,
    )
    mesh_tree_alpha_factor: FloatProperty(
        name="Bridge Filter",
        description=(
            "Circumradius threshold as a multiple of the median edge length. "
            "Higher values keep more triangles; lower values prune long bridging edges."
        ),
        default=2.0,
        min=0.1,
        soft_max=10.0,
        update=_on_mesh_prop_update,
    )
    mesh_envelope_factor: FloatProperty(
        name="Weight Radius",
        description=(
            "Radius of each bone's weight influence as a multiple of the bone's length. "
            "Vertices outside all influence zones fall back to the nearest bone."
        ),
        default=1.5,
        min=0.1,
        soft_max=5.0,
    )
    mesh_auto_rig: BoolProperty(
        name="Auto-Rig",
        description=(
            "Create one vertex group per bone (inverse-distance weights) and add "
            "an Armature modifier pointing to the source armature, making the "
            "generated mesh immediately deform-ready."
        ),
        default=False,
        update=_on_auto_rig_update,
    )
    mesh_generate_uvs: BoolProperty(
        name="Generate UVs",
        description="Create a UV Map for the generated mesh.",
        default=False,
    )
    mesh_add_subsurf: BoolProperty(
        name="Subdivision Surface",
        description="Add a Subdivision Surface modifier to the generated mesh",
        default=False,
    )
    mesh_subsurf_levels: IntProperty(
        name="Levels",
        description="Viewport subdivision levels (1 = light smooth, 2–3 = heavier)",
        default=1,
        min=1,
        max=3,
    )
    mesh_output_name: StringProperty(
        name="Output Name",
        description=(
            "Base name for generated mesh object(s). "
            "In Separate Objects mode this becomes a prefix: OutputName_BoneName"
        ),
        default="proxy_mesh",
    )
    mesh_set_parent: BoolProperty(
        name="Set as Parent",
        description=(
            "Parent the mesh to the generated armature so it follows it in "
            "the outliner hierarchy. World transform is preserved."
        ),
        default=False,
    )
    # JSON-serialised list of weighted bone names, cached between runs
    last_weighted_bones: StringProperty(default="[]")

    # UI state — collapsed/expanded section headers
    ui_expand_extract: BoolProperty(
        name="Extract Deforming Bones", default=True)
    ui_expand_generate: BoolProperty(name="Generate Mesh", default=True)

    # UI state — envelope preview overlay active
    ui_envelope_preview_active: BoolProperty(
        name="Envelope Preview Active",
        description="Whether the viewport envelope radius overlay is currently displayed",
        default=False,
    )

    # ── Generate Rig from Mesh ────────────────────────────────────────────────
    rig_chains: IntProperty(
        name="Chains",
        description="Number of radial bone chains distributed around the mesh",
        default=8,
        min=2,
        max=32,
        update=_rig_prop_update,
    )
    rig_bones_per_chain: IntProperty(
        name="Bones per Chain",
        description="Number of bones per chain (height subdivisions from top to bottom)",
        default=3,
        min=1,
        max=8,
        update=_rig_prop_update,
    )
    rig_up_axis: EnumProperty(
        name="Up Axis",
        description=(
            "Axis that points from the bottom to the top of the garment. "
            "AUTO takes the mesh's main axis closest to vertical, via PCA (requires NumPy)."
        ),
        items=[
            ('AUTO', "Auto",  "The mesh's main axis closest to vertical, via PCA (requires NumPy)"),
            ('+X',   "+X",    "World +X is up"),
            ('-X',   "-X",    "World -X is up"),
            ('+Y',   "+Y",    "World +Y is up"),
            ('-Y',   "-Y",    "World -Y is up"),
            ('+Z',   "+Z",    "World +Z is up"),
            ('-Z',   "-Z",    "World -Z is up"),
        ],
        default='+Z',
        update=_rig_prop_update,
    )
    rig_auto_weights: BoolProperty(
        name="Assign Weights",
        description=(
            "Create one vertex group per bone and add an Armature modifier "
            "to the source mesh, making it immediately deform-ready."
        ),
        default=True,
    )
    rig_envelope_factor: FloatProperty(
        name="Weight Radius",
        description=(
            "Radius of each bone's weight influence as a multiple of the bone's length. "
            "Vertices outside all zones fall back to the nearest bone."
        ),
        default=1.5,
        min=0.1,
        soft_max=5.0,
    )
    rig_output_name: StringProperty(
        name="Output Name",
        description="Base name for the generated armature object and its bones",
        default="rig",
    )
    rig_set_parent: BoolProperty(
        name="Set as Parent",
        description=(
            "Parent the mesh to the generated armature so it follows it in "
            "the outliner hierarchy. World transform is preserved."
        ),
        default=False,
    )
    ui_expand_rig_from_mesh: BoolProperty(
        name="Generate Rig from Mesh",
        default=True,
    )
    ui_rig_preview_active: BoolProperty(
        name="Rig Preview Active",
        description="Whether the rig cage preview overlay is currently displayed",
        default=False,
    )

    # ── Transfer Weights ──────────────────────────────────────────────────────
    transfer_source: PointerProperty(
        name="Source",
        description="Mesh whose deform bone weights are copied to the active mesh",
        type=bpy.types.Object,
        poll=_is_mesh,
    )
    # Blender's own vertex mapping choices (Data Transfer), same names
    transfer_vert_mapping: EnumProperty(
        name="Vertex Mapping",
        description="How each target vertex finds its source weights",
        items=[
            ('TOPOLOGY', "Topology",
             "Copy from identical topology meshes"),
            ('NEAREST', "Nearest Vertex",
             "Copy from closest vertex"),
            ('EDGE_NEAREST', "Nearest Edge Vertex",
             "Copy from closest vertex of closest edge"),
            ('EDGEINTERP_NEAREST', "Nearest Edge Interpolated",
             "Copy from interpolated values of vertices from closest point on closest edge"),
            ('POLY_NEAREST', "Nearest Face Vertex",
             "Copy from closest vertex of closest face"),
            ('POLYINTERP_NEAREST', "Nearest Face Interpolated",
             "Copy from interpolated values of vertices from closest point on closest face"),
            ('POLYINTERP_VNORPROJ', "Projected Face Interpolated",
             "Copy from interpolated values of vertices from point on closest face hit by "
             "normal-projection"),
        ],
        default='POLYINTERP_NEAREST',
    )
    transfer_normalize: BoolProperty(
        name="Normalize Weights",
        description="Make the copied bone weights of each vertex add up to 1",
        default=True,
    )
    transfer_add_armature: BoolProperty(
        name="Add Armature Modifier",
        description=(
            "Point an Armature modifier on the active mesh at the source's armature, "
            "reusing one that already does"
        ),
        default=True,
    )
    clean_keep_locked: BoolProperty(
        name="Keep Locked Groups",
        description="Remove Empty Groups leaves locked vertex groups in place",
        default=True,
    )
    clean_keep_used: BoolProperty(
        name="Keep Groups Used by Modifiers",
        description=(
            "Remove Empty Groups leaves groups that a modifier, cloth, soft body or "
            "particle setting, shape key or Geometry Nodes attribute input names"
        ),
        default=True,
    )
    ui_expand_transfer: BoolProperty(
        name="Transfer Weights",
        default=True,
    )

    # ── Distribute Weights (the panel passes these to the operator) ─────────
    distribute_source: EnumProperty(
        name="Source",
        description="Where the selected bones take their weight from",
        items=[
            ('PARENT', "Parent Bones",
             "Each selected bone takes weight from its nearest unselected parent "
             "bone, e.g. sleeve bones from the forearm"),
            ('GROUP', "Group",
             "All selected bones take weight from one vertex group"),
        ],
        default='PARENT',
    )
    distribute_group: StringProperty(
        name="Source Group",
        description="The vertex group the selected bones take weight from",
    )
    distribute_keep: FloatProperty(
        name="Source Keeps",
        description=(
            "How much of its weight the source bone keeps on vertices at a new "
            "bone. 0.3 keeps 30% and moves 70%; 0 moves all of it; 1 moves nothing. "
            "Further from the bones, less moves"
        ),
        default=0.3, min=0.0, max=1.0, subtype='FACTOR',
    )
    distribute_reach: FloatProperty(
        name="Reach (× Bone Length)",
        description=(
            "How far from each new bone vertices give it weight, as a multiple of "
            "that bone's length. At 1.5, a 0.2 m bone reaches 0.3 m. Raise it when "
            "a bone gets no weight; Check Reach shows how much"
        ),
        default=1.5, min=0.01, soft_max=5.0,
    )
    distribute_selected_only: BoolProperty(
        name="Only Selected Vertices",
        description=(
            "Change only the selected vertices (selected in Edit Mode, or with the "
            "vertex selection mask in Weight Paint). Off: every vertex within reach"
        ),
        default=False,
    )
    ui_expand_distribute: BoolProperty(
        name="Distribute Weights",
        default=True,
    )

    # ── Connect to Child (Set Connected is an add-on preference, prefs.py) ──
    ui_expand_connect: BoolProperty(
        name="Connect to Child",
        default=True,
    )

    # ── Bone Length (the panel passes these to the operator) ───────────────
    length_mode: EnumProperty(
        name="Mode",
        description="Give every selected bone one length, or scale each bone's own length",
        items=LENGTH_MODE_ITEMS,
        default='SET',
    )
    length_value: FloatProperty(
        name="Length",
        description="The length every selected bone gets",
        default=0.1, min=0.0001, subtype='DISTANCE', unit='LENGTH',
    )
    length_factor: FloatProperty(
        name="Factor",
        description="What each selected bone's length is multiplied by",
        default=0.5, min=0.0001,
    )
    ui_expand_length: BoolProperty(
        name="Bone Length",
        default=True,
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _collect_weighted_names(armature_obj: bpy.types.Object) -> set[str]:
    """
    Scan all mesh objects whose Armature modifier targets armature_obj.
    Return the set of bone names that have at least one vertex weight > 0.
    """
    bone_names: set[str] = {b.name for b in armature_obj.data.bones}
    weighted: set[str] = set()

    for obj in bpy.context.scene.objects:
        if obj.type != 'MESH':
            continue
        for mod in obj.modifiers:
            if mod.type == 'ARMATURE' and mod.object == armature_obj:
                weighted_indices = {
                    g.group
                    for v in obj.data.vertices
                    for g in v.groups
                    if g.weight > 0.0
                }
                for vg in obj.vertex_groups:
                    if vg.index in weighted_indices and vg.name in bone_names:
                        weighted.add(vg.name)
                break  # only one Armature modifier needed per mesh

    return weighted


def _walk_ancestors(
    name: str,
    parent_name_map: dict[str, str | None],
):
    """Yield each ancestor of *name* from immediate parent up to the root."""
    current = parent_name_map.get(name)
    while current is not None:
        yield current
        current = parent_name_map.get(current)


def _topo_sort(
    used_names: set[str],
    parent_name_map: dict[str, str | None],
) -> list[str]:
    """Return used bone names in parent-before-child order."""
    ordered: list[str] = []
    visited: set[str] = set()

    def visit(name: str) -> None:
        if name in visited:
            return
        visited.add(name)
        # Walk up past any non-weighted intermediates to the nearest used ancestor
        for ancestor in _walk_ancestors(name, parent_name_map):
            if ancestor in used_names:
                visit(ancestor)  # ensure ancestor is ordered before this bone
                break
        ordered.append(name)

    for name in used_names:
        visit(name)
    return ordered


def _find_used_parent(
    name: str,
    parent_name_map: dict[str, str | None],
    used_names: set[str],
) -> str | None:
    """
    Walk up the hierarchy from `name` and return the nearest ancestor
    whose name is in used_names, or None if no such ancestor exists.
    The bone itself is not considered.
    """
    return next(
        (a for a in _walk_ancestors(name, parent_name_map) if a in used_names),
        None,
    )


# ---------------------------------------------------------------------------
# Operator
# ---------------------------------------------------------------------------

class BONE_OT_extract_used_armature(Operator):
    """Create a new armature containing only bones that have vertex weights"""
    bl_idname = "rig_weaver.extract_used_armature"
    bl_label = "Extract Deforming Bones"
    bl_description = (
        "Build a reduced armature from bones that actually deform meshes. "
        "Optionally retarget mesh Armature modifiers to the new armature."
    )
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return (
            context.object is not None
            and context.object.type == 'ARMATURE'
            and context.object.mode == 'OBJECT'
        )

    def execute(self, context):
        source_obj = context.object
        props = context.scene.rig_weaver_props

        # --- Determine used bone names ---
        # Always re-analyse so the result reflects the current vertex-weight state.
        # (A stale cached value would silently omit bones that gained weights since
        # the last run, causing them to be skipped during extraction.)
        used_names = _collect_weighted_names(source_obj)
        props.last_weighted_bones = json.dumps(sorted(used_names))

        if not used_names:
            self.report(
                {'ERROR'}, "RigWeaver: No bones with vertex weights found.")
            return {'CANCELLED'}

        # Filter to bones that actually exist in the armature
        existing = {b.name for b in source_obj.data.bones}
        used_names = used_names & existing

        if not used_names:
            self.report(
                {'ERROR'}, "RigWeaver: No matching bones found in armature.")
            return {'CANCELLED'}

        # --- Snapshot source edit-bone data ---
        # Must enter Edit Mode on source to read edit_bones (roll is only on EditBone).
        # parent_name_map is also built here from edit_bones so both data structures
        # share the same data source and are guaranteed consistent.
        bpy.ops.object.select_all(action='DESELECT')
        source_obj.select_set(True)
        context.view_layer.objects.active = source_obj
        if 'FINISHED' not in bpy.ops.object.mode_set(mode='EDIT'):
            self.report(
                {'ERROR'}, "RigWeaver: Could not enter Edit Mode on source armature.")
            return {'CANCELLED'}

        # Build parent map from ALL edit bones (not just weighted ones) so that
        # _find_used_parent can walk through non-weighted intermediates correctly.
        parent_name_map: dict[str, str | None] = {
            eb.name: eb.parent.name if eb.parent else None
            for eb in source_obj.data.edit_bones
        }

        # Pre-compute each deforming bone's nearest deforming ancestor as a plain
        # string — resolved entirely before any new-armature edit bones exist, so
        # there are no Blender wrapper references that could go stale later.
        final_parent_map: dict[str, str | None] = {
            name: _find_used_parent(name, parent_name_map, used_names)
            for name in used_names
        }

        # Iterative topological sort over the collapsed hierarchy (BFS).
        # final_parent_map already has no non-deforming intermediates, so a
        # simple BFS from roots is sufficient. Using BFS instead of the
        # recursive _topo_sort avoids hitting Python's recursion limit for
        # deeply nested armatures (chains longer than ~1000 deforming bones).
        _children: dict[str, list[str]] = {n: [] for n in final_parent_map}
        for _bname, _bpar in final_parent_map.items():
            if _bpar is not None:
                _children[_bpar].append(_bname)
        ordered: list[str] = [n for n, p in final_parent_map.items() if p is None]
        _i = 0
        while _i < len(ordered):
            ordered.extend(_children[ordered[_i]])
            _i += 1

        source_edit_data: dict[str, dict] = {}
        for name in ordered:
            try:
                eb = source_obj.data.edit_bones[name]
                source_edit_data[name] = {
                    'head': eb.head.copy(),
                    'tail': eb.tail.copy(),
                    'roll': eb.roll,
                    'use_connect': eb.use_connect,
                    'parent_name': eb.parent.name if eb.parent else None,
                }
            except (KeyError, AttributeError):
                pass

        if 'FINISHED' not in bpy.ops.object.mode_set(mode='OBJECT'):
            self.report(
                {'ERROR'}, "RigWeaver: Could not return to Object Mode after reading source armature.")
            return {'CANCELLED'}

        # --- Create new armature object ---
        new_arm_data = bpy.data.armatures.new(
            f"{source_obj.data.name}_Reduced")
        new_obj = bpy.data.objects.new(
            f"{source_obj.name}_Reduced", new_arm_data)

        for coll in source_obj.users_collection:
            coll.objects.link(new_obj)

        new_obj.location = source_obj.location.copy()
        new_obj.rotation_euler = source_obj.rotation_euler.copy()
        new_obj.rotation_quaternion = source_obj.rotation_quaternion.copy()
        new_obj.scale = source_obj.scale.copy()
        new_obj.show_in_front = True

        # --- Populate bones in Edit Mode on the new armature ---
        bpy.ops.object.select_all(action='DESELECT')
        new_obj.select_set(True)
        context.view_layer.objects.active = new_obj
        if 'FINISHED' not in bpy.ops.object.mode_set(mode='EDIT'):
            self.report(
                {'ERROR'}, "RigWeaver: Could not enter Edit Mode on new armature.")
            return {'CANCELLED'}

        created_names: set[str] = set()

        for name in ordered:
            data = source_edit_data.get(name)
            if data is None:
                continue

            new_eb = new_arm_data.edit_bones.new(name)
            new_eb.head = data['head']
            new_eb.tail = data['tail']
            new_eb.roll = data['roll']

            # Assign parent using the pre-computed final_parent_map (plain strings)
            # and a live edit_bones lookup — avoids any stale Python wrapper issue
            # that can arise when new bones are added to the collection.
            direct_parent = data['parent_name']
            used_parent = final_parent_map.get(name)
            if used_parent and used_parent in created_names:
                parent_eb = new_arm_data.edit_bones[used_parent]
                new_eb.parent = parent_eb
                if used_parent == direct_parent:
                    # No intermediates skipped — honour connect_child_bones normally.
                    should_connect = props.connect_child_bones or data['use_connect']
                    if should_connect:
                        # Blender-style connect: snap parent's tail to child's head
                        # BEFORE setting use_connect. Without this, Blender enforces
                        # the constraint by moving the child's head to the parent's
                        # tail instead — the opposite direction from the UI Connect
                        # operation, causing the bone to appear at a wrong position.
                        parent_eb.tail = new_eb.head
                        new_eb.use_connect = True
                    else:
                        new_eb.use_connect = False
                else:
                    # Intermediates were skipped. Snapping the head to a distant
                    # ancestor's tail would place the bone at the wrong position,
                    # so always leave a gap regardless of connect_child_bones.
                    new_eb.use_connect = False
            else:
                new_eb.use_connect = False

            # NOTE: edit_bone.collections is deliberately NOT accessed here.
            # Any access (len, iteration) triggers a C-level crash in Blender 4.5.

            created_names.add(name)

        # --- Auto bone orientation (optional) ---
        # Matches Blender FBX import "Automatic Bone Orientation".
        # Step 1: non-end bones → tail toward average child head.
        # Step 2: end bones with a parent → inherit parent's corrected direction.
        # Step 3: recalculate roll so local Z aligns with global +Z.
        if props.auto_bone_orientation:
            # Build parent→children map once (O(N)) to avoid O(N²) scan per bone.
            children_map: dict = {}
            for eb in new_arm_data.edit_bones:
                if eb.parent is not None:
                    children_map.setdefault(eb.parent, []).append(eb)

            # Step 1: non-end bones
            for new_eb in new_arm_data.edit_bones:
                children = children_map.get(new_eb, [])
                if not children:
                    continue
                avg_child_head = sum(
                    (c.head for c in children), Vector((0.0, 0.0, 0.0))
                ) / len(children)
                direction = avg_child_head - new_eb.head
                if direction.length > 1e-6:
                    bone_len = (new_eb.tail - new_eb.head).length
                    new_eb.tail = new_eb.head + direction.normalized() * bone_len

            # Step 2: end bones — inherit parent's already-corrected direction
            for new_eb in new_arm_data.edit_bones:
                children = children_map.get(new_eb, [])
                if children or not new_eb.parent:
                    continue  # not an end bone, or no parent to inherit from
                parent_dir = new_eb.parent.tail - new_eb.parent.head
                if parent_dir.length > 1e-6:
                    bone_len = (new_eb.tail - new_eb.head).length
                    new_eb.tail = new_eb.head + parent_dir.normalized() * bone_len

            # Step 3: recalculate rolls
            for eb in new_arm_data.edit_bones:
                eb.select = True
            with context.temp_override(active_object=new_obj):
                bpy.ops.armature.calculate_roll(type='GLOBAL_POS_Z')

        # --- Return to Object Mode ---
        if 'FINISHED' not in bpy.ops.object.mode_set(mode='OBJECT'):
            self.report(
                {'ERROR'}, "RigWeaver: Could not return to Object Mode after building new armature.")
            return {'CANCELLED'}

        bpy.ops.object.select_all(action='DESELECT')
        new_obj.select_set(True)
        context.view_layer.objects.active = new_obj

        bone_count = len(created_names)
        self.report(
            {'INFO'}, f"RigWeaver: Created '{new_obj.name}' with {bone_count} bone(s).")

        # --- Retarget meshes ---
        if props.retarget_meshes:
            retarget_count = 0
            for obj in context.scene.objects:
                if obj.type != 'MESH':
                    continue
                for mod in obj.modifiers:
                    if mod.type == 'ARMATURE' and mod.object == source_obj:
                        mod.object = new_obj
                        retarget_count += 1
                        # Also reparent the mesh if it is currently parented
                        # to the source armature, preserving world transform.
                        if obj.parent == source_obj:
                            world_mat = obj.matrix_world.copy()
                            obj.parent = new_obj
                            obj.matrix_parent_inverse = (
                                new_obj.matrix_world.inverted() @ world_mat
                            )
                        break
            if retarget_count:
                self.report(
                    {'INFO'},
                    f"RigWeaver: Retargeted {retarget_count} mesh(es) to '{new_obj.name}'.",
                )

        return {'FINISHED'}


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

classes = (RigWeaverProperties, BONE_OT_extract_used_armature)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.rig_weaver_props = bpy.props.PointerProperty(
        type=RigWeaverProperties
    )


def unregister():
    if hasattr(bpy.types.Scene, "rig_weaver_props"):
        del bpy.types.Scene.rig_weaver_props
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
