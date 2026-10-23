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

import bpy
from bpy.types import Operator
from mathutils import Vector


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

classes = (BONE_OT_extract_used_armature,)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
