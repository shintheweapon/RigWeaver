# Changelog

## 0.2.0

### Added
- **Transfer Weights:** the active mesh receives a source mesh's deform bone weights, matched by group name, from the
  source's rest shape. Other groups on the active mesh are kept.
- **Remove Empty Groups:** deletes the vertex groups of the selected meshes in which no vertex has a weight above 0.
  Locked groups and groups used by modifiers, cloth, soft body or particle settings, shape keys or Geometry Nodes
  inputs are kept (both options on by default).
- **Select Used Bones:** selects the deform bones whose groups hold weight on the selected meshes, then shows them:
  Pose Mode from Object Mode, or the armature selected in Weight Paint.
- **Connect to Child:** moves each selected bone's tail onto its only child's head, optionally marking the child
  Connected. The child does not move.
- **Distribute Weights:** moves weight from a source group (each bone's nearest unselected parent, or one named group)
  onto the selected bones by distance in the rest pose, the source keeping a share. Each vertex keeps its total
  weight. **Check Reach** lists the bones no weighted vertex can reach, and **Enter Weight Paint** gets the mesh and
  its armature ready.
- **Bone Length:** Set Length or Scale Length for the selected bones in Edit Mode. Connected children are disconnected
  first, so they stay where they are.
- **Proxy mesh ribbons:** **Ribbon Roll** turns each ribbon around its bones like a bone Roll; **Extend Start** and
  **Extend End** lengthen ribbons past the first bone's head and the last bone's tail; **Ribbon Columns** splits each
  ribbon into columns across its width.
- **Make Convex Collidable:** wraps the selected vertices in a closed convex hull of at most 256 triangles, for Havok
  cloth collidables.
- **Vertex Group Select filter:** the group list has a name filter (`*` and `?` as wildcards), and **All** and **None**
  act only on the groups it shows. Groups checked before stay checked.

### Changed
- The proxy mesh is built from the rest pose, so it is the same whatever the pose, and in world space, so a moved,
  rotated or scaled armature gets its proxy in the right place. Ribbon Width is a world length.
- Connected Surface and Connected Loop give one welded piece.
- Update Mesh keeps the mesh's material slots and vertex group names.
- Update Rig removes only its own bone groups; other vertex groups stay.
- Proxy meshes and rigs remember their source object by reference, so renaming it no longer breaks Update Mesh or
  Update Rig. Links made by 0.1.0 still work and are upgraded on the next update.
- AUTO up axis takes the main axis closest to vertical.
- The rig preview follows the active mesh.
- Leaving Pose Mode discards the proxy mesh preview.
- The package is named `rig_weaver-<version>.zip`.

### Fixed
- On open surfaces, the panels outside the first and last chains: Natural Cubic no longer folds them back, and
  Catmull-Rom no longer squeezes them.
- After a file is loaded, no stale rig preview arrowheads or proxy mesh preview remain.
- Tree mode names the reason when it can't build a mesh.
- Vertex Group Select warns when the mesh has no vertex weights.
- Command names and tooltips show in Chinese.

## 0.1.0

First release: Extract Deforming Bones, Generate Proxy Mesh, Generate Rig from Mesh, and Vertex Group Select + Mix.
See the [v0.1.0 release](https://github.com/shintheweapon/RigWeaver/releases/tag/v0.1.0).
