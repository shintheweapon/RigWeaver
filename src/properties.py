"""
RigWeaver's scene settings: one group, ``Scene.rig_weaver_props``, with the
options of every tool. The panels show them and pass them to the commands.
"""
from __future__ import annotations
import math

import bpy
from bpy.props import (
    BoolProperty, EnumProperty, FloatProperty, IntProperty, PointerProperty, StringProperty,
)
from bpy.types import PropertyGroup

from .operators.bone_length_ops import MODE_ITEMS as LENGTH_MODE_ITEMS


# ---------------------------------------------------------------------------
# Properties
# ---------------------------------------------------------------------------

def _rig_prop_update(self, context):
    """Recompute the rig preview cache when a geometry-affecting property changes."""
    if self.ui_rig_preview_active:
        from .operators import rig_from_mesh_ops
        rig_from_mesh_ops._update_rig_preview_cache(context)


def _on_auto_rig_update(self, context):
    """Deactivate envelope preview when Auto-Rig is turned off."""
    if not self.mesh_auto_rig and self.ui_envelope_preview_active:
        from .operators import mesh_gen_ops
        mesh_gen_ops.deactivate_envelope_preview(self, context)


def _is_mesh(self, obj):
    """Allow only mesh objects as the weight transfer source."""
    return obj.type == 'MESH'


def _on_mesh_prop_update(self, context):
    """Live-regenerate ~RW_PREVIEW when a geometry-affecting property changes."""
    if bpy.data.objects.get("~RW_PREVIEW") is None:
        return
    from .operators import mesh_gen_ops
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

    # ── Convex Collidable (the panel passes the name to the operator) ───────
    collidable_name: StringProperty(
        name="Name",
        description="Name of the new object; Set Collision later adds the type and bone",
        default="Chest_hull",
    )
    ui_expand_collidable: BoolProperty(
        name="Convex Collidable",
        default=True,
    )


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

def register():
    bpy.utils.register_class(RigWeaverProperties)
    bpy.types.Scene.rig_weaver_props = bpy.props.PointerProperty(
        type=RigWeaverProperties
    )


def unregister():
    if hasattr(bpy.types.Scene, "rig_weaver_props"):
        del bpy.types.Scene.rig_weaver_props
    bpy.utils.unregister_class(RigWeaverProperties)
