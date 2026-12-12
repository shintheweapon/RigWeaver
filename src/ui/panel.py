"""
N-panel for the RigWeaver addon.
Visible in the 3D Viewport sidebar when the active object is an armature.
"""
import json

import bpy
from bpy.app.translations import pgettext_iface as iface_
from bpy.types import Panel

from .. import prefs
from ..operators import distribute_weights_ops, vg_select_ops

try:
    import numpy as _np
    _PANEL_NUMPY_OK = True
except ImportError:
    _PANEL_NUMPY_OK = False


class RIG_WEAVER_UL_vg_list(bpy.types.UIList):
    """Scrollable vertex-group list with checkbox toggle buttons."""
    bl_idname = "RIG_WEAVER_UL_vg_list"
    use_filter_show = True

    def draw_filter(self, context, layout):
        # The filter lives on the object (not the list's own filter_name),
        # so All and None can act on what it shows
        layout.prop(context.object, "vg_filter", text="", icon='VIEWZOOM')

    def filter_items(self, context, data, propname):
        shown = set(vg_select_ops.filtered_group_names(data))
        groups = getattr(data, propname)
        flags = [self.bitflag_filter_item if vg.name in shown else 0 for vg in groups]
        return flags, []

    def draw_item(self, context, layout, data, item, icon,
                  active_data, active_propname, index=0):
        obj = data
        vg = item
        selected = set(json.loads(obj.vg_selected_groups))
        chk = 'CHECKBOX_HLT' if vg.name in selected else 'CHECKBOX_DEHLT'
        layout.operator(
            "rig_weaver.vg_toggle",
            text=vg.name, icon=chk, emboss=False,
        ).group_name = vg.name


class VIEW3D_PT_rig_weaver(Panel):
    bl_label = "RigWeaver"
    bl_idname = "VIEW3D_PT_rig_weaver"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "RigWeaver"

    @classmethod
    def poll(cls, context):
        return context.object is not None and context.object.type == 'ARMATURE'

    def draw(self, context):
        layout = self.layout
        props = context.scene.rig_weaver_props
        mode = context.object.mode

        # ── Extract ────────────────────────────────────────────────────────
        box = layout.box()
        row = box.row()
        row.prop(
            props, "ui_expand_extract",
            icon='TRIA_DOWN' if props.ui_expand_extract else 'TRIA_RIGHT',
            icon_only=True, emboss=False,
        )
        row.label(text=iface_("Extract Deforming Bones"), icon='ARMATURE_DATA')

        if props.ui_expand_extract:
            if mode != 'OBJECT':
                box.label(text=iface_("Requires Object Mode"), icon='INFO')
                box.operator(
                    "object.mode_set", text=iface_("Enter Object Mode"),
                    icon='OBJECT_DATA',
                ).mode = 'OBJECT'
            else:
                box.prop(props, "retarget_meshes")
                box.prop(props, "auto_bone_orientation")
                box.prop(props, "connect_child_bones")
                row = box.row()
                row.scale_y = 1.3
                row.operator("rig_weaver.extract_used_armature",
                             text=iface_("Extract Deforming Bones"), icon='LINKED')

        layout.separator()

        # ── Generate Mesh ──────────────────────────────────────────────────
        box = layout.box()
        row = box.row()
        row.prop(
            props, "ui_expand_generate",
            icon='TRIA_DOWN' if props.ui_expand_generate else 'TRIA_RIGHT',
            icon_only=True, emboss=False,
        )
        row.label(text=iface_("Generate Mesh"), icon='MESH_DATA')

        if props.ui_expand_generate:
            if mode != 'POSE':
                box.label(text=iface_("Requires Pose Mode"), icon='INFO')
                box.operator(
                    "object.mode_set", text=iface_("Enter Pose Mode"),
                    icon='POSE_HLT',
                ).mode = 'POSE'
            else:
                mesh_mode = props.mesh_mode
                box.prop(props, "mesh_mode")

                # Mode-specific options
                if mesh_mode == 'INDIVIDUAL':
                    box.prop(props, "mesh_split_objects")
                elif mesh_mode == 'SURFACE_SPLIT':
                    box.prop(props, "mesh_strip_gap_factor")
                elif mesh_mode == 'TREE':
                    box.prop(props, "mesh_tree_alpha_factor")

                # U/V resolution + interpolation controls (grouped by axis)
                if mesh_mode not in ('INDIVIDUAL', 'TREE'):
                    u_box = box.box()
                    u_box.label(text=iface_("Longitudinal (Along Chain)"))
                    u_col = u_box.column()
                    u_col.use_property_split = True
                    u_col.use_property_decorate = False
                    u_col.prop(props, "mesh_bone_subdivisions")
                    u_col.prop(props, "mesh_row_interpolation")

                    v_box = box.box()
                    v_box.label(text=iface_("Lateral (Between Chains)"))
                    v_col = v_box.column()
                    v_col.use_property_split = True
                    v_col.use_property_decorate = False
                    v_col.prop(props, "mesh_panel_resolution")
                    v_col.prop(props, "mesh_lateral_interpolation")
                    if props.mesh_lateral_interpolation != 'LINEAR':
                        v_col.prop(
                            props, "mesh_lateral_cr_strength", slider=True)
                else:
                    box.prop(props, "mesh_bone_subdivisions")
                    # Ribbons split both ways: rows above, columns here
                    if mesh_mode == 'INDIVIDUAL':
                        box.prop(props, "mesh_ribbon_columns")

                # Ribbon width, roll, extension and columns: not used in TREE mode
                if mesh_mode != 'TREE':
                    box.prop(props, "mesh_ribbon_width")
                    box.prop(props, "mesh_ribbon_roll")
                    box.prop(props, "mesh_ribbon_extend_start")
                    box.prop(props, "mesh_ribbon_extend_end")
                    # Individual mode draws it under Longitudinal Subdivisions
                    if mesh_mode != 'INDIVIDUAL':
                        box.prop(props, "mesh_ribbon_columns")

                # Output options — compact two-column toggle row
                row = box.row(align=True)
                row.prop(props, "mesh_triangulate", toggle=True)
                row.prop(props, "mesh_generate_uvs", toggle=True)

                box.separator(factor=0.5)

                # Rigging
                box.prop(props, "mesh_auto_rig")
                if props.mesh_auto_rig:
                    box.prop(props, "mesh_envelope_factor")
                    preview_icon = 'HIDE_OFF' if props.ui_envelope_preview_active else 'HIDE_ON'
                    box.operator(
                        "rig_weaver.preview_envelope_weights",
                        text=iface_("Preview Envelope Weight Radius"),
                        icon=preview_icon,
                    )

                # Subdivision Surface
                row = box.row(align=True)
                row.prop(props, "mesh_add_subsurf", toggle=True)
                if props.mesh_add_subsurf:
                    row.prop(props, "mesh_subsurf_levels")

                # Output name + action buttons
                box.prop(props, "mesh_output_name")
                box.prop(props, "mesh_set_parent")
                row = box.row(align=True)
                row.scale_y = 1.3
                row.operator("rig_weaver.preview_proxy_mesh",
                             text=iface_("Preview"), icon='HIDE_OFF')
                row.operator("rig_weaver.generate_mesh",
                             text=iface_("Generate Proxy Mesh"), icon='OUTLINER_OB_MESH')
                row.operator("rig_weaver.update_mesh", text=iface_(
                    "Update Mesh"), icon='FILE_REFRESH')
                if bpy.data.objects.get("~RW_PREVIEW"):
                    discard_row = box.row()
                    discard_row.alert = True
                    discard_row.operator(
                        "rig_weaver.discard_preview_mesh",
                        text=iface_("Discard Preview"), icon='X',
                    )

        layout.separator()

        # ── Connect to Child ───────────────────────────────────────────────
        box = layout.box()
        row = box.row()
        row.prop(
            props, "ui_expand_connect",
            icon='TRIA_DOWN' if props.ui_expand_connect else 'TRIA_RIGHT',
            icon_only=True, emboss=False,
        )
        row.label(text=iface_("Connect to Child"), icon='CON_FOLLOWPATH')

        if props.ui_expand_connect:
            if mode != 'EDIT':
                box.label(text=iface_("Requires Edit Mode"), icon='INFO')
                box.operator(
                    "object.mode_set", text=iface_("Enter Edit Mode"),
                    icon='EDITMODE_HLT',
                ).mode = 'EDIT'
            else:
                # Set Connected is an add-on preference, so Blender remembers it
                options = prefs.get(context)
                if options is not None:
                    box.prop(options, "connect_set_connected")
                row = box.row()
                row.scale_y = 1.3
                row.operator("rig_weaver.connect_to_child",
                             text=iface_("Connect to Child"), icon='CON_FOLLOWPATH')

        # ── Bone Length ────────────────────────────────────────────────────
        box = layout.box()
        row = box.row()
        row.prop(
            props, "ui_expand_length",
            icon='TRIA_DOWN' if props.ui_expand_length else 'TRIA_RIGHT',
            icon_only=True, emboss=False,
        )
        row.label(text=iface_("Bone Length"), icon='DRIVER_DISTANCE')

        if props.ui_expand_length:
            if mode != 'EDIT':
                box.label(text=iface_("Requires Edit Mode"), icon='INFO')
                box.operator(
                    "object.mode_set", text=iface_("Enter Edit Mode"),
                    icon='EDITMODE_HLT',
                ).mode = 'EDIT'
            else:
                box.row().prop(props, "length_mode", expand=True)
                if props.length_mode == 'SET':
                    box.prop(props, "length_value")
                else:
                    box.prop(props, "length_factor")
                row = box.row()
                row.scale_y = 1.3
                op = row.operator("rig_weaver.set_bone_length",
                                  text=iface_("Set Bone Length"), icon='DRIVER_DISTANCE')
                op.mode = props.length_mode
                op.length = props.length_value
                op.factor = props.length_factor


class VIEW3D_PT_rig_from_mesh(Panel):
    """RigWeaver — Generate a bone cage armature from the active mesh."""
    bl_label = "RigWeaver"
    bl_idname = "VIEW3D_PT_rig_from_mesh"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "RigWeaver"

    @classmethod
    def poll(cls, context):
        return context.object is not None and context.object.type == 'MESH'

    def draw(self, context):
        layout = self.layout
        props = context.scene.rig_weaver_props
        obj = context.object

        box = layout.box()
        row = box.row()
        row.prop(
            props, "ui_expand_rig_from_mesh",
            icon='TRIA_DOWN' if props.ui_expand_rig_from_mesh else 'TRIA_RIGHT',
            icon_only=True, emboss=False,
        )
        row.label(text=iface_("Generate Rig from Mesh"), icon='ARMATURE_DATA')

        if not props.ui_expand_rig_from_mesh:
            return

        if obj.mode != 'OBJECT':
            box.label(text=iface_("Requires Object Mode"), icon='INFO')
            box.operator(
                "object.mode_set", text=iface_("Enter Object Mode"),
                icon='OBJECT_DATA',
            ).mode = 'OBJECT'
            return

        # ── Algorithm ──────────────────────────────────────────────────────
        row = box.row(align=True)
        row.prop(props, "rig_chains")
        row.prop(props, "rig_bones_per_chain")

        box.prop(props, "rig_up_axis")

        if props.rig_up_axis == 'AUTO' and not _PANEL_NUMPY_OK:
            row = box.row()
            row.alert = True
            row.label(text=iface_("AUTO requires NumPy"), icon='ERROR')

        box.separator(factor=0.5)

        # ── Source mesh ────────────────────────────────────────────────────
        box.prop(props, "rig_auto_weights")
        if props.rig_auto_weights:
            box.prop(props, "rig_envelope_factor")
        box.prop(props, "rig_set_parent")

        box.separator(factor=0.5)

        # ── Output + actions ───────────────────────────────────────────────
        box.prop(props, "rig_output_name")

        preview_icon = 'HIDE_OFF' if props.ui_rig_preview_active else 'HIDE_ON'
        box.operator(
            "rig_weaver.preview_rig_from_mesh",
            text=iface_("Preview Rig"),
            icon=preview_icon,
        )

        row = box.row(align=True)
        row.scale_y = 1.3
        row.operator(
            "rig_weaver.generate_rig_from_mesh",
            text=iface_("Generate Rig"),
            icon='ARMATURE_DATA',
        )
        row.operator(
            "rig_weaver.update_rig_from_mesh",
            text=iface_("Update Rig"),
            icon='FILE_REFRESH',
        )


class VIEW3D_PT_weight_transfer(Panel):
    """RigWeaver: copy deform bone weights from a source mesh to the active mesh."""
    # Same header as VIEW3D_PT_rig_from_mesh; the box names the tool
    bl_label = "RigWeaver"
    bl_idname = "VIEW3D_PT_weight_transfer"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "RigWeaver"

    @classmethod
    def poll(cls, context):
        return context.object is not None and context.object.type == 'MESH'

    def draw(self, context):
        layout = self.layout
        props = context.scene.rig_weaver_props
        obj = context.object

        box = layout.box()
        row = box.row()
        row.prop(
            props, "ui_expand_transfer",
            icon='TRIA_DOWN' if props.ui_expand_transfer else 'TRIA_RIGHT',
            icon_only=True, emboss=False,
        )
        row.label(text=iface_("Transfer Weights"), icon='MOD_DATA_TRANSFER')

        if props.ui_expand_transfer:
            self._draw_transfer(box, props, obj)
        self._draw_distribute(layout.box(), props, obj)

    @staticmethod
    def _draw_transfer(box, props, obj):
        if obj.mode != 'OBJECT':
            box.label(text=iface_("Requires Object Mode"), icon='INFO')
            box.operator(
                "object.mode_set", text=iface_("Enter Object Mode"),
                icon='OBJECT_DATA',
            ).mode = 'OBJECT'
            if obj.mode == 'WEIGHT_PAINT':
                # Select Used Bones also works here
                box.separator()
                box.operator("rig_weaver.select_used_bones",
                             text=iface_("Select Used Bones"), icon='BONE_DATA')
            return

        col = box.column()
        col.use_property_split = True
        col.use_property_decorate = False
        col.prop(props, "transfer_source")
        col.prop(props, "transfer_vert_mapping")

        box.prop(props, "transfer_normalize")
        box.prop(props, "transfer_add_armature")

        row = box.row()
        row.scale_y = 1.3
        row.operator("rig_weaver.transfer_weights",
                     text=iface_("Transfer Weights"), icon='MOD_DATA_TRANSFER')

        box.separator()
        box.prop(props, "clean_keep_locked")
        box.prop(props, "clean_keep_used")
        box.operator("rig_weaver.remove_empty_groups",
                     text=iface_("Remove Empty Groups"), icon='GROUP_VERTEX')
        box.operator("rig_weaver.select_used_bones",
                     text=iface_("Select Used Bones"), icon='BONE_DATA')

    @staticmethod
    def _draw_distribute(box, props, obj):
        row = box.row()
        row.prop(
            props, "ui_expand_distribute",
            icon='TRIA_DOWN' if props.ui_expand_distribute else 'TRIA_RIGHT',
            icon_only=True, emboss=False,
        )
        row.label(text=iface_("Distribute Weights"), icon='BONE_DATA')

        if not props.ui_expand_distribute:
            return

        if obj.mode not in ('OBJECT', 'WEIGHT_PAINT'):
            box.label(text=iface_("Requires Object Mode or Weight Paint"), icon='INFO')
            return

        dw = distribute_weights_ops
        armature = dw.mesh_armature(obj)
        if armature is None:
            box.label(text=iface_("The mesh has no armature"), icon='ERROR')
            return

        # The hint for the current step: get into Weight Paint with the bones clickable
        problem = dw.armature_problem(armature)
        if obj.mode == 'OBJECT':
            box.label(text=iface_("Select the new bones in Weight Paint"), icon='INFO')
        elif armature.mode != 'POSE' and not problem:
            box.label(text=iface_("The armature isn't selected"), icon='INFO')
        if problem and (obj.mode == 'OBJECT' or armature.mode != 'POSE'):
            box.label(text=iface_(dw.ARMATURE_PROBLEMS[problem]), icon='ERROR')
            box.label(text=iface_(dw.ARMATURE_FIXES[problem]))
        elif obj.mode == 'OBJECT':
            box.operator("rig_weaver.weight_paint_bones",
                         text=iface_("Enter Weight Paint"), icon='WPAINT_HLT')
        elif armature.mode != 'POSE':
            box.operator("rig_weaver.weight_paint_bones",
                         text=iface_("Make Bones Selectable"), icon='RESTRICT_SELECT_OFF')

        bones = dw.target_bones(armature)[0]
        plan = None
        if not bones:
            if obj.mode == 'WEIGHT_PAINT' and armature.mode == 'POSE':
                box.label(text=iface_("Ctrl+click the new bones"), icon='INFO')
        else:
            try:
                plan = dw.sources_for(bones, props.distribute_source, props.distribute_group)
            except ValueError as error:
                box.label(text=str(error), icon='ERROR')
            else:
                # What will happen: each source and how many bones it feeds
                col = box.column(align=True)
                sources = list(plan.items())
                for source, targets in sources[:4]:
                    col.label(text=iface_("{source} → {count} bone(s)").format(
                        source=source, count=len(targets)), icon='BONE_DATA')
                if len(sources) > 4:
                    col.label(text=iface_("+{count} more").format(count=len(sources) - 4))

        box.row().prop(props, "distribute_source", expand=True)
        col = box.column()
        if props.distribute_source == 'GROUP':
            col.prop_search(props, "distribute_group", obj, "vertex_groups")
        col.prop(props, "distribute_keep", slider=True)
        col.prop(props, "distribute_reach")
        box.prop(props, "distribute_selected_only")
        if props.distribute_selected_only and obj.mode == 'WEIGHT_PAINT':
            box.prop(obj.data, "use_paint_mask_vertex")

        row = box.row()
        row.scale_y = 1.3
        row.enabled = plan is not None
        op = row.operator("rig_weaver.distribute_weights",
                          text=iface_("Distribute Weights"), icon='BONE_DATA')
        op.source = props.distribute_source
        op.source_group = props.distribute_group
        op.keep = props.distribute_keep
        op.reach = props.distribute_reach
        op.selected_only = props.distribute_selected_only
        row = box.row()
        row.enabled = plan is not None
        row.operator("rig_weaver.distribute_check_reach",
                     text=iface_("Check Reach"), icon='VIEWZOOM')

        if plan is None:
            return
        state, rows = dw.reach_check_state(obj, bones, props)
        if state == 'stale':
            box.label(text=iface_("Settings changed: check again"), icon='INFO')
        elif state == 'current':
            reaching = sum(r['reaches'] for r in rows)
            col = box.column(align=True)
            col.label(text=iface_("{reaching} of {total} bones reach source weight").format(
                reaching=reaching, total=len(rows)),
                icon='CHECKMARK' if reaching == len(rows) else 'ERROR')
            for r in rows:
                if r['reaches']:
                    continue
                if r['needed'] is None:
                    text = iface_("{bone}: no source weight").format(bone=r['bone'])
                else:
                    text = iface_("{bone}: needs Reach above {reach}").format(
                        bone=r['bone'], reach=dw.reach_text(r['needed']))
                col.label(text=text)


class VIEW3D_PT_collidable(Panel):
    """RigWeaver: wrap the selected vertices in a convex collidable hull."""
    # Same header as VIEW3D_PT_rig_from_mesh; the box names the tool
    bl_label = "RigWeaver"
    bl_idname = "VIEW3D_PT_collidable"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "RigWeaver"

    @classmethod
    def poll(cls, context):
        return context.object is not None and context.object.type == 'MESH'

    def draw(self, context):
        props = context.scene.rig_weaver_props
        box = self.layout.box()
        row = box.row()
        row.prop(
            props, "ui_expand_collidable",
            icon='TRIA_DOWN' if props.ui_expand_collidable else 'TRIA_RIGHT',
            icon_only=True, emboss=False,
        )
        row.label(text=iface_("Convex Collidable"), icon='MESH_ICOSPHERE')

        if not props.ui_expand_collidable:
            return

        if context.object.mode != 'EDIT':
            box.label(text=iface_("Requires Edit Mode"), icon='INFO')
            box.operator(
                "object.mode_set", text=iface_("Enter Edit Mode"),
                icon='EDITMODE_HLT',
            ).mode = 'EDIT'
            return

        box.label(text=iface_("Select the vertices to cover"), icon='INFO')
        box.prop(props, "collidable_name")
        row = box.row()
        row.scale_y = 1.3
        row.operator("rig_weaver.make_convex_collidable",
                     text=iface_("Make Convex Collidable"),
                     icon='MESH_ICOSPHERE').name = props.collidable_name


class VIEW3D_PT_vg_select(Panel):
    """RigWeaver — Vertex Group Multi-Select (active mesh in Edit Mode)."""
    bl_label = "Vertex Group Select"
    bl_idname = "VIEW3D_PT_vg_select"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "RigWeaver"

    @classmethod
    def poll(cls, context):
        return (context.object is not None
                and context.object.type == 'MESH'
                and context.object.mode in ('EDIT', 'WEIGHT_PAINT'))

    def draw(self, context):
        layout = self.layout
        obj = context.object

        # ── Weight Paint mode: preview is active ───────────────────────────
        if obj.mode == 'WEIGHT_PAINT':
            layout.label(text=iface_(
                "Previewing mixed weights"), icon='HIDE_OFF')
            layout.operator(
                "rig_weaver.vg_preview_mix",
                text=iface_("Exit Preview"),
                icon='LOOP_BACK',
            )
            layout.separator()
            layout.operator(
                "rig_weaver.vg_mix_groups",
                text=iface_("Mix into Group"),
                icon='AUTOMERGE_ON',
            )
            return

        # ── Edit Mode ──────────────────────────────────────────────────────
        if not obj.vertex_groups:
            layout.label(text=iface_("No vertex groups"), icon='INFO')
            return

        # All / None bulk buttons.
        row = layout.row(align=True)
        row.operator("rig_weaver.vg_select_all",  text=iface_("All"))
        row.operator("rig_weaver.vg_select_none", text=iface_("None"))

        # Scrollable group list (filter rendered inside list header by draw_filter).
        layout.template_list(
            "RIG_WEAVER_UL_vg_list", "",
            obj, "vertex_groups",
            obj, "vg_active_index",
            rows=6, maxrows=12,
        )

        # ── Mix Checked Groups ─────────────────────────────────────────────
        layout.separator()
        box = layout.box()
        box.label(text=iface_("Mix Checked Groups"), icon='AUTOMERGE_ON')
        box.prop(obj, "vg_mix_blend_mode")
        preview_icon = 'HIDE_OFF' if obj.vg_mix_preview_active else 'HIDE_ON'
        box.operator(
            "rig_weaver.vg_preview_mix",
            text=iface_("Preview Mix"),
            icon=preview_icon,
        )
        box.prop(obj, "vg_mix_target_name", text="Target")
        box.prop(obj, "vg_mix_remove_srcs")
        row = box.row()
        row.scale_y = 1.3
        row.operator("rig_weaver.vg_mix_groups", text=iface_("Mix into Group"),
                     icon='AUTOMERGE_ON')


def register():
    bpy.utils.register_class(RIG_WEAVER_UL_vg_list)
    bpy.utils.register_class(VIEW3D_PT_rig_weaver)
    bpy.utils.register_class(VIEW3D_PT_rig_from_mesh)
    bpy.utils.register_class(VIEW3D_PT_weight_transfer)
    bpy.utils.register_class(VIEW3D_PT_collidable)
    bpy.utils.register_class(VIEW3D_PT_vg_select)


def unregister():
    bpy.utils.unregister_class(VIEW3D_PT_vg_select)
    bpy.utils.unregister_class(VIEW3D_PT_collidable)
    bpy.utils.unregister_class(VIEW3D_PT_weight_transfer)
    bpy.utils.unregister_class(VIEW3D_PT_rig_from_mesh)
    bpy.utils.unregister_class(VIEW3D_PT_rig_weaver)
    bpy.utils.unregister_class(RIG_WEAVER_UL_vg_list)
