# RigWeaver

Bone extraction and simulation proxy mesh tools for Blender.

RigWeaver helps you:

- extract only deforming bones into a clean reduced armature,
- generate or update proxy meshes from selected pose-bone chains,
- generate/update a cage rig from mesh,
- multi-select and mix vertex groups faster.

---

## English

### 1. Requirements

- Blender 4.5.0+
- RigWeaver extension package (`dist\rig_weaver-<version>.zip`)
- Optional: NumPy (needed for some AUTO/TREE features)
- Optional: GPU support for viewport preview overlays

### 2. Install

1. Build package:
   - Run `.\build.ps1` in the repo folder (PowerShell).
2. Install in Blender:
   - `Edit > Preferences > Get Extensions`, menu at the top right, `Install from Disk`
   - Select the built zip: `dist\rig_weaver-<version>.zip`.
   - Or drag and drop `rig_weaver-<version>.zip` into the viewport.
3. Open `3D Viewport > Sidebar (N) > RigWeaver`.

Build:

- `build.ps1` runs Blender's extension build on `src` and writes `dist\rig_weaver-<version>.zip`, then checks the zip's layout. It needs the path to your blender.exe: pass it with `-Blender "<path to blender.exe>"`, or put it on the first line of `build.local.txt` next to `build.ps1` (git-ignored, so the path stays on your machine).

### 3. Main Workflows

#### A. Extract Deforming Bones (Armature, Object Mode)

1. Select an armature.
2. In `RigWeaver > Extract Deforming Bones`:
   - optional: `Retarget Meshes`
   - optional: `Auto Bone Orientation`
   - optional: `Connect Child Bones`
3. Click `Extract Deforming Bones`.

Result:

- Creates a reduced armature with only actually weighted/deforming bones.

#### B. Generate Proxy Mesh (Armature, Pose Mode)

1. Select armature, switch to Pose Mode.
2. Select pose bones/chains.
3. In `RigWeaver > Generate Mesh`, set:
   - `Mode` (Individual / Surface / Loop / Auto-Split / Tree)
   - longitudinal/lateral interpolation and resolution options
   - `Ribbon Width`, `Ribbon Roll`, `Extend Start`, `Extend End` and `Ribbon Columns` for ribbons (Individual mode, a
     single chain, or a lone chain in Auto-Split):
     - `Ribbon Roll` turns each ribbon around its bones, the same way as a bone Roll
     - `Extend Start` and `Extend End` lengthen each ribbon past the first bone's head and the last bone's tail, by a
       distance, along those bones
     - `Ribbon Columns` splits each ribbon into that many columns across its width
   - optional `Auto-Rig`, `Generate UVs`, `Subdivision Surface`
4. Click `Preview` to iterate.
5. Click `Generate Proxy Mesh` to commit, or `Update Mesh` to regenerate existing proxy. Update Mesh keeps the
   proxy's material slots and vertex group names; `Auto-Rig` refills the bone groups, and other groups (such as a cloth
   pin group) come back empty for repainting, since the vertices are new.
6. Click `Discard Preview` to remove wireframe preview manually. Leaving Pose Mode (for Object Mode, Edit Mode or
   Weight Paint) also discards it.

Result:

- Generates low-poly proxy geometry for simulation or rig workflows.
- The proxy follows the selected bones' rest pose, whatever pose the armature is in, so the Armature modifier deforms
  it from the right shape.

#### C. Generate Rig from Mesh (Mesh, Object Mode)

1. Select mesh object.
2. In `RigWeaver > Generate Rig from Mesh`, set:
   - `Chains`
   - `Bones per Chain`
   - `Up Axis` (`AUTO` takes the mesh's main axis closest to vertical, so a short wide skirt still points up;
     requires NumPy)
   - optional weights/parent options
3. Click `Preview Rig`. While it is on, the preview follows whichever mesh is active.
4. Click `Generate Rig` or `Update Rig`.

Result:

- Builds/updates a radial cage armature from mesh shape.

#### D. Vertex Group Select + Mix (Mesh, Edit/Weight Paint)

1. Select mesh with vertex groups.
2. Enter Edit Mode.
3. In `Vertex Group Select`, check groups (`All` and `None` act on the groups the list's filter shows; groups checked
   earlier stay checked), set:
   - `Blend Mode`
   - `Target`
   - `Remove Source Groups`
4. Click `Preview Mix` (enters Weight Paint preview).
5. Click `Mix into Group` to commit.

Result:

- Quickly combines multiple groups into one target group.

#### E. Transfer Weights (Mesh, Object Mode)

1. Select the mesh that should receive the weights (Object Mode).
2. In `RigWeaver > Transfer Weights`, set:
   - `Source`: a mesh deformed by an armature (Armature modifier or armature parent)
   - `Vertex Mapping` (default `Nearest Face Interpolated`)
   - optional `Normalize Weights`, `Add Armature Modifier`
3. Click `Transfer Weights`.

Result:

- The active mesh receives the source's deform bone weights, matched by group name, from the source's rest shape. Other groups on the active mesh (e.g. a pin group) are kept.

Remove Empty Groups (in the same box):

1. Select one or more meshes (Object Mode).
2. Optional: `Keep Locked Groups` and `Keep Groups Used by Modifiers` (both on by default). The second keeps groups named by a modifier, a cloth, soft body or particle setting (e.g. a cloth pin group), a shape key, or a Geometry Nodes attribute input.
3. Click `Remove Empty Groups`.

Result:

- Every vertex group of the selected meshes in which no vertex has a weight above 0 is deleted, apart from the kept ones. Groups with a weight above 0 anywhere stay.

Select Used Bones (in the same box; also shown in Weight Paint):

1. Select one or more meshes (Object Mode or Weight Paint).
2. Click `Select Used Bones`.

Result:

- In each armature that deforms the selected meshes, the bones with Deform on whose vertex group has a weight above 0 on any of those meshes are selected, and every other bone is deselected. From Object Mode it then switches those armatures to Pose Mode, where the selection shows, and deselects the meshes, so only the armatures stay selected; in Weight Paint it selects the armature too (as `Make Bones Selectable` does), so the selected bones show there. An armature that is hidden or cannot be selected keeps its new bone selection, and the report says how to fix it.

#### F. Connect to Child (Armature, Edit Mode)

1. Select an armature and enter Edit Mode.
2. Select the parent bones whose tails should meet their child's head.
3. In `RigWeaver > Connect to Child`, set `Set Connected` (on by default; Blender remembers it between sessions).
4. Click `Connect to Child`.

Result:

- Each selected bone with one child gets its tail moved onto that child's head; the child does not move. With `Set Connected`, the child is also marked Connected. Bones with several children, or whose child starts at their own head, are left alone and named in the report.

#### G. Distribute Weights (Mesh, Object Mode or Weight Paint)

Moves weight from a source group onto new bones by position, e.g. a sleeve weighted to the forearm onto sleeve bones parented to the forearm.

1. Make the mesh active and open `RigWeaver > Distribute Weights`. The box shows the next step:
   - In Object Mode, click `Enter Weight Paint`. It selects the mesh's armature too, so its bones can be clicked.
   - In Weight Paint with the armature not selected, click `Make Bones Selectable`.
2. Ctrl+click the new bones (Shift+Ctrl+click adds more). The box lists each source and how many bones it feeds, e.g. `L_Forearm → 4 bone(s)`.
3. Set:
   - `Source`: `Parent Bones` (each selected bone takes weight from its nearest unselected parent bone, so both sides work in one run) or `Group` (one vertex group for all selected bones)
   - `Source Keeps`: how much of its weight the source keeps on vertices at a new bone; 0.3 keeps 30% and moves 70% (default 0.3)
   - `Reach (× Bone Length)`: how far from each new bone vertices give it weight, as a multiple of that bone's length (default 1.5)
   - optional `Only Selected Vertices`: change only the selected vertices (selected in Edit Mode, or with the vertex selection mask in Weight Paint, whose toggle then shows in the box)
4. Optional: click `Check Reach`. It lists the selected bones that no vertex with source weight is within reach of, with the `Reach` each one needs.
5. Click `Distribute Weights`. `Adjust Last Operation` changes `Source Keeps` and `Reach` afterwards.

Result:

- On each vertex with source weight within a bone's reach, the source keeps `Source Keeps` of its weight at the bone, and the rest goes to the selected bones, more to the nearer bone. The amount moved fades to nothing at the edge of the reach. Distances use the mesh's own vertex positions and the bones' rest positions.
- Each vertex keeps its total weight, and every other group stays as it is. Missing bone groups are created.
- A locked source or target group stops the run with nothing changed.

When a bone gets no weight, the report says why: raise `Reach` above the value it names (`Check Reach` shows it before running), or untick `Only Selected Vertices` when no selected vertex has source weight.

#### H. Bone Length (Armature, Edit Mode)

1. Select an armature, enter Edit Mode and select the bones.
2. In `RigWeaver > Bone Length`, choose:
   - `Set Length`: every selected bone gets the same `Length` (default 0.1 m), or
   - `Scale Length`: each selected bone's length is multiplied by `Factor` (default 0.5).
3. Click `Set Bone Length`. `Adjust Last Operation` changes the value afterwards.

Result:

- Each selected bone keeps its head, direction and roll; its tail moves along the bone.
- Children with Connected on are disconnected first, so they stay exactly where they are; unconnected children never move. A selected child keeps its head, so it no longer touches a parent whose length changed. `Connect to Child` can join bones again.
- With the armature's X-Axis Mirror on, Blender also changes each bone's mirror bone (e.g. `arm.R` for `arm.L`); its connected children are disconnected too, and selecting both sides still scales each bone once.

#### I. Convex Collidable (Mesh, Edit Mode)

Makes a convex geometry collidable for Havok cloth (Tlarok's Havok physics exporter).

1. Select the body mesh, enter Edit Mode and select the vertices the collidable should cover, e.g. the chest.
2. In `RigWeaver > Convex Collidable`, set `Name` (default `Chest_hull`). Leave out `collision_`.
3. Click `Make Convex Collidable`.
4. With the new object active, use Tlarok's `Set Collision` (type Convex Geometry) to add the type and the bone: `Chest_hull` becomes `collision_convexgeom_Chest_hull_<bone>001`.

Result:

- A new object wraps the selected vertices in a closed convex hull of at most 256 triangles (Havok's limit for convex geometry). A larger hull is simplified (Decimate, then a new hull), which can move its surface by a few millimetres.
- Its origin is at the hull's centre, with no rotation and a scale of 1, in the source's collection. It has no parent, modifier or material. When the name is taken, Blender adds `.001`.
- The hull follows the mesh's Edit Mode shape (its rest shape). The source mesh is unchanged.
- Afterwards the hull is active in Object Mode, ready for `Set Collision`.

### 4. GIF Walkthrough Slots (docs/media)

#### Proxy Preview -> Generate Cycle

![Proxy Preview to Generate](docs/media/proxy-preview-generate.gif)

#### Proxy Update Cycle

![Proxy Update Mesh](docs/media/proxy-update-cycle.gif)

#### Rig From Mesh Preview -> Generate/Update

![Rig From Mesh Preview to Generate/Update](docs/media/rig-from-mesh-preview-generate.gif)

#### Vertex Group Preview Mix -> Commit

![Vertex Group Mix Workflow](docs/media/vg-mix-workflow.gif)

### 5. Mode/Context Requirements

- `Extract Deforming Bones`: active object must be Armature in Object Mode.
- `Generate Mesh` / `Preview Mesh` / `Update Mesh`: Armature in Pose Mode with selected pose bones.
- `Generate Rig from Mesh`: active object must be Mesh in Object Mode.
- `Vertex Group Select`: Mesh in Edit Mode or Weight Paint Mode.
- `Transfer Weights`: active object must be Mesh in Object Mode; the source must be another mesh deformed by an armature.
- `Remove Empty Groups`: one or more selected meshes, in Object Mode.
- `Select Used Bones`: one or more selected meshes deformed by an armature, in Object Mode or Weight Paint mode.
- `Connect to Child`: Armature in Edit Mode with selected bones.
- `Bone Length`: Armature in Edit Mode with selected bones.
- `Convex Collidable`: Mesh in Edit Mode with at least 4 selected vertices around a volume.
- `Distribute Weights`: active object must be Mesh in Object Mode or Weight Paint mode, deformed by an armature with selected deform bones. Bones are clicked in Weight Paint with the armature also selected; `Enter Weight Paint` sets this up.

### 6. NumPy/GPU Notes

- NumPy is required for:
  - `Tree` mesh mode in proxy generation,
  - `AUTO` up-axis in rig-from-mesh.
- GPU preview availability affects overlay preview operators.

### 7. Project Structure

```python
.
├─ build.ps1
├─ dist/
├─ src/
│  ├─ __init__.py
│  ├─ blender_manifest.toml
│  ├─ mesh_geometry.py
│  ├─ prefs.py
│  ├─ properties.py
│  ├─ translations.py
│  ├─ operators/
│  │  ├─ bone_length_ops.py
│  │  ├─ collidable_ops.py
│  │  ├─ connect_bones_ops.py
│  │  ├─ distribute_weights_ops.py
│  │  ├─ extract_ops.py
│  │  ├─ mesh_gen_ops.py
│  │  ├─ rig_from_mesh_ops.py
│  │  ├─ vg_clean_ops.py
│  │  ├─ vg_select_ops.py
│  │  └─ weight_transfer_ops.py
│  └─ ui/
│     └─ panel.py
└─ tests/
   ├─ run_tests.py
   └─ test_*.py
```

---

## 中文

### 1. 环境要求

- Blender 4.5.0+
- RigWeaver 扩展包（`dist\rig_weaver-<version>.zip`）
- 可选：NumPy（部分 AUTO/TREE 功能需要）
- 可选：GPU 预览叠加支持

### 2. 安装

1. 打包：
   - 在仓库文件夹中运行 `.\build.ps1`（PowerShell）。
2. 在 Blender 安装：
   - `编辑 > 偏好设置 > 获取扩展`，右上角菜单，`从磁盘安装`
   - 选择生成的 zip：`dist\rig_weaver-<version>.zip`。
   - 或者拖拽 `rig_weaver-<version>.zip` 到 Blender。
3. 打开 `3D 视图 > 侧边栏(N) > RigWeaver`。

构建：

- `build.ps1` 对 `src` 运行 Blender 的扩展构建，生成 `dist\rig_weaver-<version>.zip`，并检查 zip 的结构。需要 blender.exe 的路径：用 `-Blender "<blender.exe 的路径>"` 指定，或写在 `build.ps1` 旁 `build.local.txt` 的第一行（该文件被 git 忽略，路径只留在你的电脑上）。

### 3. 核心流程

#### A. 提取形变骨骼（骨架对象，物体模式）

1. 选中骨架对象。
2. 在 `RigWeaver > 提取形变骨骼` 中按需设置：
   - `重定向网格绑定`
   - `自动骨骼朝向`
   - `连接子骨骼`
3. 点击 `提取形变骨骼`。

结果：

- 生成仅包含实际参与权重变形骨骼的精简骨架。

#### B. 生成简化网格（骨架对象，姿态模式）

1. 选中骨架并切换到姿态模式。
2. 选择骨骼/骨骼链。
3. 在 `RigWeaver > 生成网格` 设置：
   - `模式`（独立条带 / 连接曲面 / 封闭环形 / 自动分割 / 树状）
   - 纵向/横向插值与分辨率
   - 带状网格（独立条带模式、单条骨骼链，或自动分割中单独的一条骨骼链）的 `带状宽度`、`带状扭转`、`起始延伸`、`末端延伸` 和 `带状列数`：
     - `带状扭转` 让每条带状网格绕其骨骼转动，方向与骨骼扭转相同
     - `起始延伸` 和 `末端延伸` 让每条带状网格沿第一根和最后一根骨骼方向，越过第一根骨骼的头部和最后一根骨骼的尾端延长指定距离
     - `带状列数` 将每条带状网格沿宽度方向分成该数量的列
   - 可选 `自动绑定`、`生成UV`、`细分曲面`
4. 点击 `预览` 反复预览。
5. 点击 `生成简化网格` 提交，或 `更新网格` 更新现有网格。更新网格会保留材质槽和顶点组名称；`自动绑定` 会重新填充骨骼顶点组，其他顶点组（如布料固定组）因顶点已重建而被清空，需要重新绘制。
6. 需要时点击 `退出预览` 手动退出线框预览。离开姿态模式（切换到物体模式、编辑模式或权重绘制）时也会自动退出预览。

结果：

- 生成用于模拟或绑定流程的低模简化网格。
- 简化网格始终按所选骨骼的静止姿态生成，与骨架当前姿态无关，因此骨架修改器从正确的形状开始变形。

#### C. 从网格生成绑定（网格对象，物体模式）

1. 选中网格对象。
2. 在 `RigWeaver > 从网格生成绑定` 设置：
   - `骨骼链数量`
   - `每链骨骼数`
   - `上方朝向轴`（自动模式取网格最接近竖直方向的主轴，短而宽的裙子也能正确朝上；需要 NumPy）
   - 自动权重/父子关系
3. 点击 `预览绑定`。预览开启时，会跟随当前活动网格更新。
4. 点击 `生成绑定` 或 `更新绑定`。

结果：

- 根据网格形状生成/更新放射式骨架笼。

#### D. 顶点组选择与混合（网格对象，编辑/权重绘制）

1. 选中带顶点组的网格。
2. 进入编辑模式。
3. 在 `顶点组选择` 中勾选（`全部` 和 `无` 只作用于列表过滤后显示的顶点组；之前已勾选的保持勾选）并设置：
   - `混合模式`
   - `目标`
   - `删除源组❗`
4. 点击 `预览混合`（进入权重绘制预览）。
5. 点击 `混合到组` 提交。

结果：

- 快速将多个顶点组混合到目标组。

#### E. 传递权重（网格对象，物体模式）

1. 选中要接收权重的网格（物体模式）。
2. 在 `RigWeaver > 传递权重` 设置：
   - `源`：由骨架变形的网格（骨架修改器或骨架父级）
   - `顶点映射`（默认 `最近的面插值`）
   - 可选 `规格化权重`、`添加骨架修改器`
3. 点击 `传递权重`。

结果：

- 当前激活网格按组名获得源网格的形变骨骼权重（取自源网格的静止形状）。激活网格上的其他顶点组（如固定组）保持不变。

移除空顶点组（在同一面板中）：

1. 选中一个或多个网格（物体模式）。
2. 可选：`保留已锁定的组` 和 `保留修改器使用的组`（默认都开启）。后者保留被修改器、布料、软体或粒子设置（如布料固定组）、形态键或几何节点属性输入引用的组。
3. 点击 `移除空顶点组`。

结果：

- 所选网格中没有任何顶点权重大于 0 的顶点组会被删除（保留的组除外）。在任何地方有大于 0 权重的组保持不变。

选择已使用的骨骼（在同一面板中；权重绘制模式下也会显示）：

1. 选中一个或多个网格（物体模式或权重绘制模式）。
2. 点击 `选择已使用的骨骼`。

结果：

- 在变形所选网格的每个骨架中，顶点组在任一所选网格上有大于 0 的权重、且开启了形变的骨骼会被选中，其他骨骼全部取消选择。在物体模式下，随后会把这些骨架切换到姿态模式以显示选择结果，并取消选择网格，只保留骨架的选中状态；在权重绘制模式下会同时选中骨架（与 `使骨骼可选` 相同），使选中的骨骼可见。骨架被隐藏或不可选时，其骨骼仍会被选中，报告会说明如何处理。

#### F. 连接到子骨骼（骨架对象，编辑模式）

1. 选中骨架并进入编辑模式。
2. 选中尾部要接到子骨骼头部的父骨骼。
3. 在 `RigWeaver > 连接到子骨骼` 设置 `设为相连项`（默认开启；Blender 会在不同会话间记住此设置）。
4. 点击 `连接到子骨骼`。

结果：

- 每块只有一个子骨骼的选中骨骼，其尾部移到该子骨骼的头部，子骨骼位置不变。开启 `设为相连项` 时，子骨骼同时标记为相连。有多个子骨骼、或子骨骼从其头部开始的骨骼保持不变，并在报告中列出。

#### G. 分配权重（网格对象，物体模式或权重绘制模式）

按位置将源顶点组的权重移到新骨骼上，例如把权重在前臂上的袖子分给以前臂为父级的袖子骨骼。

1. 激活网格并打开 `RigWeaver > 分配权重`。面板会显示下一步：
   - 物体模式下，点击 `进入权重绘制`。它会同时选中网格的骨架，以便点选骨骼。
   - 在权重绘制模式下而骨架未被选中时，点击 `使骨骼可选`。
2. 按 Ctrl+点击 选择新骨骼（Shift+Ctrl+点击 追加）。面板会列出每个源及其分给的骨骼数，例如 `L_Forearm → 4 块骨骼`。
3. 设置：
   - `源`：`父骨骼`（每块选中骨骼从离它最近的未选中父骨骼获取权重，左右两侧可一次完成）或 `群组`（所有选中骨骼共用一个顶点组）
   - `源保留`：在新骨骼处的顶点上，源保留多少权重；0.3 表示保留 30%、移走 70%（默认 0.3）
   - `范围（× 骨骼长度）`：每块新骨骼从多远的顶点获取权重，以该骨骼长度的倍数表示（默认 1.5）
   - 可选 `仅选中的顶点`：只修改选中的顶点（在编辑模式中选择，或在权重绘制中用顶点选择遮罩选择，其开关会显示在面板中）
4. 可选：点击 `检查范围`。它会列出范围内没有带源权重顶点的选中骨骼，以及每块骨骼所需的 `范围`。
5. 点击 `分配权重`。之后可在 `调整上一步操作` 中修改 `源保留` 和 `范围`。

结果：

- 在骨骼范围内有源权重的每个顶点上，源在骨骼处保留 `源保留` 比例的权重，其余分给选中的骨骼，离得越近分得越多。移动的权重在范围边缘逐渐减为零。距离使用网格自身的顶点位置和骨骼的静止位置。
- 每个顶点的权重总和不变，其他顶点组保持不变。缺少的骨骼顶点组会自动创建。
- 源或目标顶点组已锁定时不做任何修改并报错。

骨骼没有得到权重时，报告会说明原因：把 `范围` 调到它给出的数值以上（运行前可用 `检查范围` 查看），或者在没有选中顶点带源权重时取消勾选 `仅选中的顶点`。

#### H. 骨骼长度（骨架对象，编辑模式）

1. 选中骨架，进入编辑模式并选中骨骼。
2. 在 `RigWeaver > 骨骼长度` 选择：
   - `设置长度`：所有选中骨骼设为相同的 `长度`（默认 0.1 m），或
   - `缩放长度`：每块选中骨骼的长度乘以 `系数`（默认 0.5）。
3. 点击 `设置骨骼长度`。之后可在 `调整上一步操作` 中修改数值。

结果：

- 每块选中骨骼的头部、方向和扭转(滚动)保持不变，尾端沿骨骼方向移动。
- 开启相连项的子骨骼会先关闭相连项，因此保持原位；未相连的子骨骼不会移动。选中的子骨骼保持头部位置，因此父骨骼长度改变后两者不再相接。可用 `连接到子骨骼` 重新连接。
- 骨架开启 X 轴镜像时，Blender 会同时修改每块骨骼的镜像骨骼（如 `arm.L` 对应 `arm.R`）；其开启相连项的子骨骼也会关闭相连项；两侧都选中时每块骨骼只缩放一次。

#### I. 凸壳碰撞体（网格对象，编辑模式）

为 Havok 布料生成凸几何体碰撞体（配合 Tlarok 的 Havok physics exporter）。

1. 选中身体网格，进入编辑模式，选中碰撞体要包住的顶点，例如胸部。
2. 在 `RigWeaver > 凸壳碰撞体` 设置 `名称`（默认 `Chest_hull`），不要加 `collision_`。
3. 点击 `生成凸壳碰撞体`。
4. 新物体处于激活状态时，用 Tlarok 的 `Set Collision`（类型 Convex Geometry）加上类型和骨骼：`Chest_hull` 变为 `collision_convexgeom_Chest_hull_<骨骼>001`。

结果：

- 新物体用封闭的凸壳包住选中顶点，最多 256 个三角面（Havok 凸几何体的上限）。较大的凸壳会被简化（先精简再重新生成凸壳），表面可能移动几毫米。
- 原点位于凸壳中心，无旋转，缩放为 1，与源网格在同一集合中；没有父级、修改器或材质。名称已被占用时，Blender 会加上 `.001`。
- 凸壳按网格在编辑模式下的形状（静置形状）生成，源网格保持不变。
- 完成后凸壳在物体模式下处于激活状态，可直接使用 `Set Collision`。

### 4. GIF 演示

将文件放入下列路径后，README 会自动显示。

#### 简化预览 -> 提交生成

![Proxy Preview to Generate](docs/media/proxy-preview-generate.gif)

#### 简化网格更新流程

![Proxy Update Mesh](docs/media/proxy-update-cycle.gif)

#### 从网格生成绑定 预览 -> 生成和更新

![Rig From Mesh Preview to Generate/Update](docs/media/rig-from-mesh-preview-generate.gif)

#### 顶点组预览混合 -> 提交

![Vertex Group Mix Workflow](docs/media/vg-mix-workflow.gif)

### 5. 模式要求

- `提取形变骨骼`：激活对象为骨架，且在物体模式。
- `生成网格` / `预览网格` / `更新网格`：骨架对象 + 姿态模式 + 已选骨骼。
- `从网格生成绑定`：激活对象为网格，且在物体模式。
- `顶点组选择`：网格对象，编辑模式或权重绘制模式。
- `传递权重`：激活对象为网格，且在物体模式；源须是另一个由骨架变形的网格。
- `移除空顶点组`：选中一个或多个网格，物体模式。
- `连接到子骨骼`：骨架对象 + 编辑模式 + 已选骨骼。
- `骨骼长度`：骨架对象 + 编辑模式 + 已选骨骼。
- `凸壳碰撞体`：网格对象 + 编辑模式 + 至少 4 个围成体积的已选顶点。
- `选择已使用的骨骼`：选中一个或多个由骨架变形的网格，物体模式或权重绘制模式。
- `分配权重`：激活对象为网格，在物体模式或权重绘制模式，由骨架变形且骨架有已选的形变骨骼。骨骼在权重绘制模式下点选，此时骨架也须被选中；`进入权重绘制` 会完成这些设置。

### 6. NumPy/GPU 说明

- NumPy 用于：
  - 简化网格 `Tree` 模式，
  - 从网格生成绑定时的自动上朝向轴的检测。
- 叠加层预览功能依赖于 GPU 的预览能力。

### 7. 目录结构

```python
.
├─ build.ps1
├─ dist/
├─ src/
│  ├─ __init__.py
│  ├─ blender_manifest.toml
│  ├─ mesh_geometry.py
│  ├─ prefs.py
│  ├─ properties.py
│  ├─ translations.py
│  ├─ operators/
│  │  ├─ bone_length_ops.py
│  │  ├─ collidable_ops.py
│  │  ├─ connect_bones_ops.py
│  │  ├─ distribute_weights_ops.py
│  │  ├─ extract_ops.py
│  │  ├─ mesh_gen_ops.py
│  │  ├─ rig_from_mesh_ops.py
│  │  ├─ vg_clean_ops.py
│  │  ├─ vg_select_ops.py
│  │  └─ weight_transfer_ops.py
│  └─ ui/
│     └─ panel.py
└─ tests/
   ├─ run_tests.py
   └─ test_*.py
```
