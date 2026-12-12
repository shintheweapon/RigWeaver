"""
RigWeaver — UI translations.

Add new locales by extending the _ZH_HANS dict below and registering the
locale code in `translations_dict`.
"""

_ZH_HANS: dict[tuple[str, str], str] = {
    # --- Panel & section headers ---
    ("*", "RigWeaver"):                 "RigWeaver",
    ("*", "Extract Deforming Bones"):     "提取形变骨骼",
    ("*", "Generate Mesh"):             "生成网格",
    ("*", "Generate Rig from Mesh"):    "从网格生成绑定",
    ("*", "Vertex Group Select"):       "顶点组选择",

    # --- Mode-gate buttons ---
    ("*", "Requires Object Mode"):      "需要物体模式",
    ("*", "Enter Object Mode"):         "切换至物体模式",
    ("*", "Requires Pose Mode"):        "需要姿态模式",
    ("*", "Enter Pose Mode"):           "切换至姿态模式",

    # --- VG panel UI ---
    ("*", "Previewing mixed weights"):  "正在预览权重混合",
    ("*", "Exit Preview"):              "退出预览",
    ("*", "Mix into Group"):            "混合到组",
    ("*", "No vertex groups"):          "无顶点组",
    ("*", "All"):                       "全选",
    ("*", "None"):                      "全不选",
    ("*", "Mix Checked Groups"):        "混合已选组",
    ("*", "Preview Mix"):               "预览混合",
    ("*", "Target"):                    "目标",

    # --- Operator labels ---
    ("*", "Generate Proxy Mesh"):       "生成简化网格",
    ("*", "Preview Mesh"):              "预览网格",
    ("*", "Preview"):                   "预览",
    ("*", "Discard Preview"):           "退出预览",
    ("*", "Update Mesh"):               "更新网格",
    ("*", "Preview Envelope Weight Radius"):     "预览封套权重半径",
    ("*", "Toggle Vertex Group"):       "切换顶点组",
    ("*", "Generate Rig"):              "生成绑定",
    ("*", "Generate Rig from Mesh"):    "从网格生成绑定",
    ("*", "Preview Rig"):               "预览绑定",
    ("*", "Update Rig"):                "更新绑定",
    ("*", "Set as Parent"):             "设为父级",
    ("*", "AUTO requires NumPy"):       "自动模式需要 NumPy",

    # --- Extract properties ---
    ("*", "Retarget Meshes"):           "重定向网格绑定",
    ("*", "Auto Bone Orientation"):     "自动骨骼朝向",
    ("*", "Connect Child Bones"):       "连接子骨骼",
    ("*", "Separate Objects"):          "分离为单独对象",
    ("*", "Triangulate Face"):               "三角化面",
    ("*", "Output Name"):               "输出名称",

    # --- Mesh gen properties ---
    ("*", "Mode"):                      "模式",
    ("*", "Longitudinal (Along Chain)"): "纵向（沿骨骼链）",
    ("*", "Lateral (Between Chains)"):   "横向（链间）",
    ("*", "Lateral Columns"):            "横向列数",
    ("*", "Longitudinal Subdivisions"):  "纵向细分",
    ("*", "Longitudinal Interpolation"): "纵向插值",
    ("*", "Lateral Interpolation"):      "横向插值",
    ("*", "Linear"):                    "线性",
    ("*", "Catmull-Rom"):               "Catmull-Rom 样条",
    ("*", "Natural Cubic"):             "自然三次样条",
    ("*", "Straight lines between bone midpoints along the chain"):
        "骨骼链上各骨骼中点间以直线连接",
    ("*", "C1 Smooth spline through bone midpoints, removes angular kinks "
     "where bones meet"):
        "通过骨骼中点的 C1 平滑样条，消除骨骼连接处的折角",
    ("*", "C2 smooth spline through chain midpoints, smoothest longitudinal profile"):
        "通过骨骼链中点的 C2 平滑样条，提供最平滑的纵向轮廓",
    ("*", "Straight lines between adjacent chain columns, flat-sided panels"):
        "相邻骨骼链间以直线连接，生成平面面板",
    ("*", "C1 smooth spline through all chain positions, curved contour "
     "with continuous tangents"):
        "通过所有骨骼链位置的 C1 平滑样条，是切线连续的曲线轮廓",
    ("*", "C2 smooth spline, curvature is also continuous at every chain; "
     "the mathematically smoothest possible contour curve"):
        "C2 平滑样条，各骨骼链位置的曲率连续，是数学上的最平滑曲线轮廓",
    ("*", "Lateral Strength"):          "横向强度",
    ("*", "Blend between straight (Linear) and curved (spline) surface profile. "
          "0 = fully straight, 1 = full spline curvature."):
        "表面轮廓在直线（线性）与曲线（样条）之间的混合程度。0 = 完全直线，1 = 完整样条曲率。",
    ("*", "Ribbon Width"):              "带状宽度",
    ("*", "Ribbon Roll"):               "带状扭转",
    ("*", "Extend Start"):              "起始延伸",
    ("*", "Extend End"):                "末端延伸",
    ("*", "Ribbon Columns"):            "带状列数",
    ("*", "Gap Factor"):                "间隙系数",
    ("*", "Bridge Filter"):             "桥接过滤",
    ("*", "Weight Radius"):             "权重半径",
    ("*", "Auto-Rig"):                  "自动绑定",
    ("*", "Generate UVs"):              "生成UV",
    ("*", "Subdivision Surface"):       "细分曲面",
    ("*", "Levels"):                    "级别",

    # --- Rig from Mesh properties ---
    ("*", "Chains"):                    "骨骼链数量",
    ("*", "Bones per Chain"):           "每链骨骼数",
    ("*", "Up Axis"):                   "上方朝向轴",
    ("*", "Assign Weights"):            "分配权重",
    ("*", "Auto"):                      "自动",

    # --- VG select properties ---
    ("*", "Group Name"):                "组名",
    ("*", "Blend Mode"):                "混合模式",
    ("*", "Target Group"):              "目标组",
    ("*", "Remove Source Groups❗"):      "删除源组❗",

    # --- mesh_mode enum ---
    ("*", "Individual Strips (hair)"):         "独立条带（头发）",
    ("*", "Connected Surface (plane)"):         "连接曲面（平面式）",
    ("*", "Connected Loop (skirt)"):            "封闭环形曲面（裙子）",
    ("*", "Auto-Split Surface (box pleats)"):        "自动分割曲面（箱型褶皱）",
    ("*", "Tree Surface (non-uniform chain layout)"):              "树状曲面（非均匀骨骼链布局）",

    # --- vg blend mode enum ---
    ("*", "Max"):                       "最大值",
    ("*", "Average"):                   "平均值",
    ("*", "Add"):                       "叠加",
    ("*", "Min"):                       "最小值",

    # -----------------------------------------------------------------------
    # Tooltips, operator bl_description
    # -----------------------------------------------------------------------
    ("*", "Build a reduced armature from bones that actually deform meshes. "
          "Optionally retarget mesh Armature modifiers to the new armature."):
        "从实际参与网格变形的骨骼中构建精简骨架，并可将网格的骨架修改器重定向至新骨架。",

    ("*", "Create a surface mesh from the selected bone chains in Pose Mode. "
          "Single chain produces a ribbon; multiple chains produce a connected "
          "cross-section surface. Intended as a low-poly simulation cage."):
        "在姿态模式下从选中的骨骼链生成曲面网格。单条骨骼链生成条带状网格，多条骨骼链则生成连接的截面曲面，适合用作低面数的模拟用网格笼。",

    ("*", "RigWeaver: Natural Cubic interpolation requires NumPy, not available in this Blender build."):
        "RigWeaver：自然三次样条插值依赖 NumPy，但当前 Blender 版本未提供该模块。",

    ("*", "Regenerate geometry of existing proxy mesh object(s) from this armature "
          "using current settings and selected bones, preserving modifiers, transforms, "
          "material slots and vertex group names (non-bone groups come back empty)"):
        "使用当前设置和选中的骨骼，重新生成现有简化网格对象的几何体，并保留修改器、变换、材质槽和顶点组名称（非骨骼顶点组会被清空）。",

        ("*", "Generate a wireframe preview of the proxy mesh shape. "
         "No rigging or modifiers are applied. Adjust settings and preview again "
         "to iterate, then click Generate Proxy Mesh to commit."):
    "生成简化网格形状的线框预览。不应用绑定或修改器。可反复调整设置并重新预览，确认后点击“生成简化网格”提交。",

    ("*", "Toggle a wireframe overlay in the viewport showing the weight radius "
          "used for bone weight assignment. Radius = bone length × Weight Radius"):
        "在视口中切换线框叠加层，显示骨骼权重分配半径。半径 = 骨骼长度 × 权重半径",

    ("*", "Delete the wireframe preview mesh"):  "删除线框预览网格",

    ("*", "Toggle this vertex group in/out of the active selection set"):
        "将此顶点组移入选集或移出",

    ("*", "Check the vertex groups the filter shows (all when there is no filter)"):
        "勾选过滤后显示的顶点组（无过滤时为全部）",
    ("*", "Uncheck the vertex groups the filter shows (all when there is no filter)"):
        "取消勾选过滤后显示的顶点组（无过滤时为全部）",
    ("*", "Show only the vertex groups whose names match (* and ? are wildcards)"):
        "只显示名称匹配的顶点组（* 和 ? 为通配符）",

    ("*", "Toggle a live Weight Paint preview of the blended vertex group weights"):
        "开关混合顶点组权重的实时权重绘制预览",

    ("*", "Merge checked vertex groups into a single target group"):
        "将勾选的顶点组合并至同一目标组",

    # -----------------------------------------------------------------------
    # Tooltips, property descriptions
    # -----------------------------------------------------------------------
    ("*", "Update Armature modifiers on connected meshes to point to the new "
          "reduced armature instead of the original"):
        "更新关联网格上的骨架修改器，使其指向新的精简骨架而非原始骨架",

    ("*", "Recalculate bone rolls on the reduced armature so the local Z axis "
          "aligns with global +Z (same as FBX import 'Automatic Bone Orientation')"):
        "重新计算精简骨架上的骨骼滚动角，使局部 Z 轴与全局 +Z 对齐（与 FBX 导入的“自动骨骼朝向”同效）",

    ("*", "Connect child bones to their parents in the reduced armature. "
          "Each parent's tail snaps to the child's head, matching Blender's "
          "own Connect operation so bone positions are preserved. Bones whose "
          "direct parent was skipped are left unconnected to avoid wrong positions"):
        "将精简骨架中的子骨骼连接至其父骨骼。每块父骨骼的尾部将吸附至子骨骼的头部"
        "（与 Blender 自身的连接操作一致），从而保留骨骼位置。"
        "直接父骨骼被跳过的骨骼将保持未连接状态，以避免位置错误",

    ("*", "Create one mesh object per chain instead of merging all ribbons into "
          "a single object (only active when Individual Chains is on)"):
        "为每条骨骼链单独创建网格对象，而非合并为单一网格（仅在“独立条带”模式下生效）",

    ("*", "Convert all quad faces to triangles in the generated mesh"):
        "将生成网格中的所有四边面转换为三角面",

    ("*", "Quad columns per panel in the lateral direction (between adjacent "
          "chains). 1 = single column."):
        "每个面板横向（相邻骨骼链之间）的四边形列数，1 = 单列",

    ("*", "Subdivisions per bone segment in the longitudinal direction (along "
          "the chain). 1 = one row per bone, 2+ = interpolated rows within "
          "each segment."):
        "每段骨骼纵向（沿骨骼链方向）的细分数，1 = 每段一行，2 及以上 = 段内插值多行",

    ("*", "Curve shape used between bone midpoints along each chain (longitudinal direction). "
     "Has no effect when Longitudinal Subdivisions is 1."):
        "沿每条骨骼链在骨骼中点之间使用的曲线形状（纵向）。当纵向细分为 1 时无效果。",

    ("*", "Curve shape used between adjacent chains (lateral direction; "
     "controls the surface contour)."):
        "在相邻骨骼链之间使用的曲线形状，用于控制表面轮廓。",

    ("*", "Width of the ribbon mesh generated from a single bone chain"):
        "单条骨骼链生成的带状网格宽度",

    ("*", "Turn each ribbon around its bones. At 0 the ribbon's width runs "
          "along each bone's X axis. A positive angle turns it the same way "
          "as a positive bone Roll in Edit Mode"):
        "让每条带状网格绕其骨骼转动。为 0 时带状宽度沿每根骨骼的 X 轴方向。正角度与编辑模式中骨骼扭转（滚动）为正时的转动方向相同",

    ("*", "Lengthen each ribbon past the first bone's head by this distance, "
          "along that bone"):
        "让每条带状网格沿第一根骨骼方向，越过其头部延长此距离",

    ("*", "Lengthen each ribbon past the last bone's tail by this distance, "
          "along that bone"):
        "让每条带状网格沿最后一根骨骼方向，越过其尾端延长此距离",

    ("*", "Split each ribbon into this many columns across its width. "
          "1 = one quad wide"):
        "将每条带状网格沿宽度方向分成此数量的列。1 = 一个四边形宽",

    ("*", "A gap larger than this multiple of the median inter-chain distance "
          "is treated as a strip boundary"):
        "相邻骨骼链间距超过中位链间距的此倍数时，视为条带分界",

    ("*", "Circumradius threshold as a multiple of the median edge length. "
          "Higher values keep more triangles; lower values prune long bridging edges."):
        "外接圆半径阈值，以中位边长的倍数表示。值越大保留三角面越多，值越小则裁剪较长桥接边。",

    ("*", "Radius of each bone's weight influence as a multiple of the bone's "
          "length. Vertices outside all influence zones fall back to the nearest bone."):
        "每块骨骼权重影响范围的半径，以骨骼长度的倍数表示。超出所有影响范围的顶点将归属至最近骨骼。",

    ("*", "Create one vertex group per bone (inverse-distance weights) and add "
          "an Armature modifier pointing to the source armature, making the "
          "generated mesh immediately deform-ready."):
        "为每块骨骼创建顶点组（距离反比权重），并添加指向源骨架的骨架修改器，使生成网格可立即用于变形。",

    ("*", "Create a UV Map for the generated mesh."):
        "为生成网格创建 UV 贴图。",

    ("*", "Add a Subdivision Surface modifier to the generated mesh"):
        "为生成网格添加表面细分修改器",

    ("*", "Viewport subdivision levels (1 = light smooth, 2–3 = heavier)"):
        "视图细分级别（1 = 轻度平滑，2–3 = 强度较高）",

    ("*", "Base name for generated mesh object(s). In Separate Objects mode "
          "this becomes a prefix: OutputName_BoneName"):
        "生成网格对象的基础名称。在“分离对象”模式下，该名称将作为前缀使用，实际名称为：基础名_骨骼名（下划线自动添加）",

    ("*", "Whether the viewport envelope radius overlay is currently displayed"):
        "控制是否在视口中显示权重半径叠加层",

    ("*", "Whether the rig cage preview overlay is currently displayed"):
        "控制是否在视口中显示绑定笼预览叠加层",

    ("*", "Name of the vertex group to toggle"):    "要切换的顶点组的名称",

    ("*", "JSON list of vertex group names active in the RigWeaver selector"):
        "RigWeaver 选择器中当前活跃顶点组名称的 JSON 列表",

    ("*", "How to combine weights from multiple groups"): "多组权重的合并方式",
    ("*", "Name for the new merged vertex group"):        "新合并顶点组的名称",

    ("*", "Delete the checked source groups after mixing"):
        "混合后删除已勾选的源顶点组",

    ("*", "Whether the mix preview is currently displayed"): "当前是否显示混合预览",
    ("*", "Active index for vertex group UIList"):           "当前活跃顶点组列表的索引",

    # -----------------------------------------------------------------------
    # Tooltips, enum item descriptions
    # -----------------------------------------------------------------------
    ("*", "One ribbon per chain (hair, fur, loose strands)"):
        "每条骨骼链生成一条带状网格（适合头发、毛发、离散链条）",

    ("*", "Panels between sorted adjacent chains (flat panels, even chain spacing)"):
        "在排序后的相邻骨骼链之间生成面板（适合均匀间距的非闭合布局）",

    ("*", "Closed surface, last chain connects back to first (skirts, rings, cylinders)"):
        "封闭曲面，末端骨骼链与首端相连（适合裙子、环形、圆柱体）",

    ("*", "Connected surface with automatic gap detection "
          "(inner/outer loop layouts, box pleats)"):
        "带自动间隙检测的连接曲面（适合内外双层布局、箱型褶皱）",

    ("*", "Sample-point triangulation for branching or irregular layouts (capes, fans)"):
        "基于采样点的三角剖分，适用于分支或不规则布局（如披风、扇形等非均匀骨骼链结构）",

    ("*", "World +X is up"):          "全局 +X 轴朝上",
    ("*", "World -X is up"):          "全局 -X 轴朝上",
    ("*", "World +Y is up"):          "全局 +Y 轴朝上",
    ("*", "World -Y is up"):          "全局 -Y 轴朝上",
    ("*", "World +Z is up"):          "全局 +Z 轴朝上",
    ("*", "World -Z is up"):          "全局 -Z 轴朝上",

    ("*", "Strongest weight wins"):      "取最大权重",
    ("*", "Mean of all weights"):        "取所有权重的平均值",
    ("*", "Sum, clamped to 1.0"):        "权重叠加，上限为 1.0",
    ("*", "Weakest weight wins"):        "取最小权重",

    # -----------------------------------------------------------------------
    # Tooltips, Generate Rig from Mesh
    # -----------------------------------------------------------------------
    ("*", "Toggle a viewport overlay showing where the generated bones will be "
          "placed. Updates live as Chains, Bones per Chain, and Up Axis change."):
        "开关视图叠加层，预览骨骼的生成位置。会根据骨骼链数量、每链骨骼数和上朝向轴而实时更新。",

    ("*", "Generate a bone cage armature from the active mesh using cylindrical "
          "decomposition. Bones radiate around the mesh's up axis from top to bottom."):
        "使用圆柱分解法从当前激活的网格生成笼状骨架，骨骼按网格上朝向轴从顶到底进行辐射性分布。",

    ("*", "Regenerate the existing bone cage armature in-place using the current "
          "settings, preserving the Armature modifier on the source mesh."):
        "使用当前设置原地更新现有笼状骨架，保留源网格上的骨架修改器。",

    ("*", "Parent the mesh to the generated armature so it follows it in "
          "the outliner hierarchy. World transform is preserved."):
        "将网格设为生成骨架的子对象，使其在大纲层级中跟随骨架，并保持世界变换不变。",

    ("*", "Number of radial bone chains distributed around the mesh"):
        "沿网格分布的放射状骨骼链的数量",

    ("*", "Number of bones per chain (height subdivisions from top to bottom)"):
        "每条骨骼链的骨骼数量（由顶到底的细分数）",

    ("*", "Axis that points from the bottom to the top of the garment. "
          "AUTO takes the mesh's main axis closest to vertical, via PCA (requires NumPy)."):
        "从服装底部指向顶部的轴向。AUTO 模式通过 PCA 取网格最接近竖直方向的主轴（需要 NumPy）。",

    ("*", "Create one vertex group per bone and add an Armature modifier "
          "to the source mesh, making it immediately deform-ready."):
        "为每块骨骼创建顶点组，并向源网格添加骨架修改器，使其可立即用于变形。",

    ("*", "Radius of each bone's weight influence as a multiple of the bone's length. "
          "Vertices outside all zones fall back to the nearest bone."):
        "每块骨骼权重影响范围的半径，以骨骼长度的倍数表示。不从属于任何范围的顶点将被分配至最近的骨骼。",

    ("*", "Base name for the generated armature object and its bones"):
        "生成的骨架对象及其骨骼的词干名称",

    ("*", "The mesh's main axis closest to vertical, via PCA (requires NumPy)"):
        "通过 PCA 取网格最接近竖直方向的主轴（需要 NumPy）",

    # -----------------------------------------------------------------------
    # Transfer Weights (terms Blender already translates use Blender's words)
    # -----------------------------------------------------------------------
    ("*", "Transfer Weights"):              "传递权重",
    ("*", "Source"):                        "源",
    ("*", "Vertex Mapping"):                "顶点映射",
    ("*", "Normalize Weights"):             "规格化权重",
    ("*", "Add Armature Modifier"):         "添加骨架修改器",

    ("*", "Mesh whose deform bone weights are copied to the active mesh"):
        "将其形变骨骼权重复制到当前激活网格的源网格",

    ("*", "How each target vertex finds its source weights"):
        "每个目标顶点获取源权重的方式",

    ("*", "Make the copied bone weights of each vertex add up to 1"):
        "使每个顶点复制得到的骨骼权重之和为 1",

    ("*", "Point an Armature modifier on the active mesh at the source's armature, "
          "reusing one that already does"):
        "让当前激活网格上的骨架修改器指向源网格的骨架（已有指向该骨架的修改器时直接沿用）",

    ("*", "Copy the source mesh's deform bone weights to the active mesh, matched by "
          "group name. Other groups on the active mesh are kept."):
        "将源网格的形变骨骼权重按组名复制到当前激活网格，激活网格上的其他顶点组保持不变。",

    # -----------------------------------------------------------------------
    # Connect to Child
    # -----------------------------------------------------------------------
    ("*", "Connect to Child"):              "连接到子骨骼",
    # Command name in menus and search (Blender looks it up under "Operator")
    ("Operator", "Connect to Child"):       "连接到子骨骼",
    ("*", "Set Connected"):                 "设为相连项",
    ("*", "Requires Edit Mode"):            "需要编辑模式",
    ("*", "Enter Edit Mode"):               "切换至编辑模式",

    ("*", "Move each selected bone's tail onto the head of its only child, so the "
          "child stays where it is. Bones with several children are skipped"):
        "将每块选中骨骼的尾部移到其唯一子骨骼的头部，子骨骼位置保持不变。有多个子骨骼的骨骼将被跳过",

    ("*", "After Connect to Child moves a bone's tail onto its child's head, "
          "also tick the child's Connected option"):
        "“连接到子骨骼”将骨骼尾部移到子骨骼头部后，同时勾选子骨骼的“相连项”",

    # -----------------------------------------------------------------------
    # Bone Length ("Set" alone is Blender's 开始, so the modes say "Length")
    # -----------------------------------------------------------------------
    ("*", "Bone Length"):                   "骨骼长度",
    ("*", "Set Bone Length"):               "设置骨骼长度",
    ("Operator", "Set Bone Length"):        "设置骨骼长度",
    ("*", "Set Length"):                    "设置长度",
    ("*", "Scale Length"):                  "缩放长度",

    ("*", "Every selected bone gets the same length"):
        "每块选中骨骼设为相同长度",

    ("*", "Each selected bone's length is multiplied by the factor"):
        "每块选中骨骼的长度乘以系数",

    ("*", "Give every selected bone one length, or scale each bone's own length"):
        "为所有选中骨骼设置同一长度，或按系数缩放每块骨骼自身的长度",

    ("*", "The length every selected bone gets"):
        "每块选中骨骼得到的长度",

    ("*", "What each selected bone's length is multiplied by"):
        "每块选中骨骼的长度所乘的系数",

    ("*", "Change the length of the selected bones. Each bone keeps its head and "
          "direction; connected children are disconnected first so they stay in place"):
        "修改选中骨骼的长度。每块骨骼的头部和方向保持不变；开启相连项的子骨骼会先关闭相连项，以保持原位",

    # -----------------------------------------------------------------------
    # Convex Collidable (Blender's own word for Convex Hull is 凸壳)
    # -----------------------------------------------------------------------
    ("*", "Make Convex Collidable"):        "生成凸壳碰撞体",
    ("Operator", "Make Convex Collidable"): "生成凸壳碰撞体",
    ("*", "Convex Collidable"):             "凸壳碰撞体",
    ("*", "Select the vertices to cover"):  "选择要包住的顶点",

    ("*", "Make a convex hull of the selected vertices, at most 256 triangles, as a new object"):
        "将选中顶点生成凸壳（最多 256 个三角面），作为新物体",

    ("*", "Name of the new object; Set Collision later adds the type and bone"):
        "新物体的名称；之后 Set Collision 会加上类型和骨骼",

    # -----------------------------------------------------------------------
    # Remove Empty Groups
    # -----------------------------------------------------------------------
    ("*", "Remove Empty Groups"):           "移除空顶点组",
    # Command name in menus and search (Blender looks it up under "Operator")
    ("Operator", "Remove Empty Groups"):    "移除空顶点组",
    ("*", "Keep Locked Groups"):            "保留已锁定的组",
    ("*", "Keep Groups Used by Modifiers"): "保留修改器使用的组",

    ("*", "Delete the vertex groups of the selected meshes in which no vertex has a "
          "weight above 0"):
        "删除所选网格中没有任何顶点权重大于 0 的顶点组",

    ("*", "Remove Empty Groups leaves locked vertex groups in place"):
        "“移除空顶点组”保留已锁定的顶点组",

    ("*", "Remove Empty Groups leaves groups that a modifier, cloth, soft body or "
          "particle setting, shape key or Geometry Nodes attribute input names"):
        "“移除空顶点组”保留被修改器、布料、软体或粒子设置、形态键或几何节点属性输入引用的组",

    # Select Used Bones
    ("*", "Select Used Bones"):             "选择已使用的骨骼",
    ("Operator", "Select Used Bones"):      "选择已使用的骨骼",

    ("*", "Select the deform bones whose vertex groups have a weight above 0 on the "
          "selected meshes, and deselect the other bones of their armatures. From "
          "Object Mode it switches the armature to Pose Mode; in Weight Paint it also "
          "selects the armature, so the selected bones show"):
        "选择在所选网格上顶点组权重大于 0 的形变骨骼，并取消选择其骨架中的其他骨骼。"
        "在物体模式下会把骨架切换到姿态模式；在权重绘制模式下会同时选中骨架，以便显示选中的骨骼",

    # -----------------------------------------------------------------------
    # Distribute Weights
    # -----------------------------------------------------------------------
    ("*", "Distribute Weights"):            "分配权重",
    # Command names in menus and search (Blender looks them up under "Operator")
    ("Operator", "Distribute Weights"):     "分配权重",
    ("Operator", "Check Reach"):            "检查范围",
    ("Operator", "Enter Weight Paint"):     "进入权重绘制",
    ("*", "Parent Bones"):                  "父骨骼",
    ("*", "Group"):                         "组",
    ("*", "Source Group"):                  "源顶点组",
    ("*", "Source Keeps"):                  "源保留",
    ("*", "Reach (× Bone Length)"):         "范围（× 骨骼长度）",
    ("*", "Only Selected Vertices"):        "仅选中的顶点",
    ("*", "Requires Object Mode or Weight Paint"): "需要物体模式或权重绘制模式",
    ("*", "Check Reach"):                   "检查范围",
    ("*", "Enter Weight Paint"):            "进入权重绘制",
    ("*", "Make Bones Selectable"):         "使骨骼可选",

    # Panel hints
    ("*", "The mesh has no armature"):      "网格没有骨架",
    ("*", "Select the new bones in Weight Paint"): "在权重绘制模式下选择新骨骼",
    ("*", "The armature isn't selected"):   "骨架未被选中",
    ("*", "The armature is hidden"):        "骨架已隐藏",
    ("*", "The armature can't be selected"): "骨架不可选",
    ("*", "Unhide it in the Outliner"):     "请在大纲视图中取消隐藏",
    ("*", "Turn its selection on in the Outliner"): "请在大纲视图中开启其可选性",
    ("*", "Ctrl+click the new bones"):      "按 Ctrl+点击 选择新骨骼",
    ("*", "{source} → {count} bone(s)"):    "{source} → {count} 块骨骼",
    ("*", "+{count} more"):                 "还有 {count} 项",
    ("*", "Settings changed: check again"): "设置已更改：请重新检查",
    ("*", "{reaching} of {total} bones reach source weight"):
        "{total} 块骨骼中有 {reaching} 块能触及源权重",
    ("*", "{bone}: no source weight"):      "{bone}：没有源权重",
    ("*", "{bone}: needs Reach above {reach}"): "{bone}：范围需大于 {reach}",

    ("*", "Where the selected bones take their weight from"):
        "选中骨骼的权重来源",

    ("*", "Each selected bone takes weight from its nearest unselected parent "
          "bone, e.g. sleeve bones from the forearm"):
        "每块选中骨骼从离它最近的未选中父骨骼获取权重，例如袖子骨骼从前臂获取",

    ("*", "All selected bones take weight from one vertex group"):
        "所有选中骨骼从同一个顶点组获取权重",

    ("*", "The vertex group the selected bones take weight from"):
        "选中骨骼获取权重的顶点组",

    ("*", "How much of its weight the source bone keeps on vertices at a new "
          "bone. 0.3 keeps 30% and moves 70%; 0 moves all of it; 1 moves nothing. "
          "Further from the bones, less moves"):
        "在新骨骼处的顶点上，源骨骼保留多少权重。0.3 表示保留 30%、移走 70%；0 表示全部移走；"
        "1 表示不移动。离骨骼越远，移走的越少",

    ("*", "How far from each new bone vertices give it weight, as a multiple of "
          "that bone's length. At 1.5, a 0.2 m bone reaches 0.3 m. Raise it when "
          "a bone gets no weight; Check Reach shows how much"):
        "每块新骨骼从多远的顶点获取权重，以该骨骼长度的倍数表示。为 1.5 时，0.2 m 的骨骼"
        "可触及 0.3 m。骨骼没有得到权重时调大此值；“检查范围”会显示所需数值",

    ("*", "Change only the selected vertices (selected in Edit Mode, or with the "
          "vertex selection mask in Weight Paint). Off: every vertex within reach"):
        "只修改选中的顶点（在编辑模式中选择，或在权重绘制中用顶点选择遮罩选择）。"
        "关闭时：修改范围内的所有顶点",

    ("*", "Move weight from a source group onto the selected bones of the mesh's "
          "armature, split by distance. The source keeps a share, and each vertex "
          "keeps its total weight. Select the new bones in Weight Paint mode with "
          "Ctrl+click"):
        "将源顶点组的权重按距离分配到网格骨架的选中骨骼上。源保留一部分权重，每个顶点的权重总和不变。"
        "在权重绘制模式下按 Ctrl+点击 选择新骨骼",

    ("*", "For each selected bone, check whether vertices with source weight are "
          "within its reach, and show the Reach a bone needs when they are not. "
          "Changes nothing"):
        "检查每块选中骨骼的范围内是否有带源权重的顶点，没有时显示该骨骼所需的范围。不做任何修改",

    ("*", "Select the mesh's armature together with the mesh and enter Weight Paint, "
          "so Ctrl+click selects bones"):
        "同时选中网格的骨架和网格并进入权重绘制，以便按 Ctrl+点击 选择骨骼",
}

translations_dict: dict[str, dict] = {
    "zh_CN":   _ZH_HANS,
    "zh_HANS": _ZH_HANS,
}


def with_command_entries(table: dict[tuple[str, str], str],
                         commands) -> dict[tuple[str, str], str]:
    """
    Add each command's name and tooltip under the command's own context.

    Blender looks up a command's tooltip, and its name in menus and F3 search,
    in the command's translation context ("Operator"), not the default one.
    The texts above are under the default context, so each one a command uses
    is copied to that context.

    Parameters
    ----------
    table : dict of (str, str) to str
        A locale's table, keyed by (context, English).
    commands : iterable of bpy.types.Struct
        The registered commands' RNA types (``bpy.ops.<prefix>.<name>.get_rna_type()``).

    Returns
    -------
    dict of (str, str) to str
        A copy of ``table`` with the added entries. Texts with no default-context
        entry, and texts that already have one in the command's context, are
        left as they are.
    """
    result = dict(table)
    for rna in commands:
        for text in (rna.name, rna.description):
            key = (rna.translation_context, text)
            if ("*", text) in result and key not in result:
                result[key] = result[("*", text)]
    return result
