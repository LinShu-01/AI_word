# 2026-12-18 · 礼物图标落盘（含历史回放）+ 聊天面板居中方案 D

## 用户原话

> @截图1 还是没有图标 @截图2 界面位置怎么歪了，重新设计示意图让我选

追问后用户拍板：
- 面板位置：**D 屏幕正中**（上轮方案 D 是"主面板左移 240 + 弹窗靠下"，真机看下来贴左上发歪，用户这轮要的是**整体正中**）。
- 图标范围：**连历史回放也要图标**（重开游戏读历史卡片也要显示真图，不只是本次会话）。

## 真机取证

- `Latest.log 21:40`：送礼/转移本身是好的（`真实转移完成：1 件`、`卡片 → accepted`）。问题只在图标。
- 截图1红圈：礼物卡片只有"六"字品质色块 + 文字，没有真道具图标。
- 截图2：聊天面板紧贴屏幕左上角（左边距≈0、偏上），标题栏 `压缩上下文` 旁有一排 `| \ \ \ \` 字符。

## 根因（图标）

上一轮"送礼卡片物品图标"走的取图路子是错的：

1. 选物面板格子能显示图标，走的是 `PropsIconLoader.TryNativeIcon(row.Props, …)` —— 游戏原生 `UIIconTool.CreatePropsIcon` 控件，里面是真 Sprite。
2. 但聊天卡片走的是 `PropsIconLoader.ByIcon(icon字符串)` → `Resources.FindObjectsOfTypeAll<Sprite>()` 建索引 → 按字符串模糊匹配。
3. 这游戏道具图标装在 `SpriteAtlas` 里（真机日志有 `Fatury SpriteAtlas prefetch`），`FindObjectsOfTypeAll<Sprite>()` 索引不到 → 返回 null → 卡片降级成品质色首字块"六"。且这条路径**静默失败**，连日志都不打，所以上一轮真机没暴露。

## 方案

### 图标：送礼那一刻从原生控件抠真 Sprite 落盘，卡片/历史回放读盘

关键洞察：**玩家送礼的瞬间，选物面板格子刚用原生控件渲染出真图标**，那一刻能拿到真 Sprite 对象。把它按图标键落盘成 PNG（复用 `PortraitCache` 已验证的 `ImageConversion.EncodeToPNG` + `LoadImage`），之后卡片和历史回放都按同一个图标键读盘。

1. `PropsIconLoader`：
   - `SetDir(dir)`：`UserData/AIWord/gift_icons/`，由 `Runtime.Boot` 设置。
   - `Remember(iconKey, sprite)`：从 Sprite（含 atlas 子图 `rect`）截出方图 → PNG 落盘 + 进内存缓存。atlas 子图要按 `sprite.rect` 裁，不能直接 blit 整张大图。
   - `ByIcon(icon)` 改为：内存缓存命中 → 磁盘读 PNG（`LoadImage`）→ 原有内存 Sprite 索引兜底 → null。
   - 全程日志：落盘几张、读盘命中几张，失败可见（不许静默）。
2. `GiftPickerPanel.Render()`：原生图标控件建好后（`c.Native != null`），从控件的 `Image` 组件取 `sprite`，按 `IconKey(row.PropsItem)` 调 `Remember`。
3. 文件名用图标键的十六进制编码（icon 字符串可能含路径分隔符等非法字符，不能直接当文件名）。
4. 大脑侧不用改：`gift.py` / `Block.to_wire()` 已把 `icon` 字段原样透传，卡片渲染已有 `it.Icon`。

**为什么这样能覆盖历史回放**：图标键存在消息明细里（落库），真图存在磁盘文件里（按图标键命名）。重开游戏后卡片渲染时 `it.Icon` 还在 → 按同一键读盘 → 真图恢复。不依赖运行时背包对象。

**降级链**：原生图标有 → 落盘；卡片读盘失败（文件没落、损坏）→ 退品质色首字块，绝不空着。

### 面板：方案 D 屏幕正中

- 上轮加的 `PanelLeftShift = 240` + `anchoredPosition = (-240, 0)` 归零，恢复 `Vector2.zero`（面板锚点本来就是屏幕中心 0.5/0.5）。
- 选物弹窗上轮的 `new Vector2(0f, -14f)` 归零，恢复居中 `Vector2.zero`。
- 副作用：球态收放动画用 `_normalPos` 还原，归零后动画仍正确（读的是 Build 时的面板位置）。

### 层级（本轮追加，用户澄清后成为重点）

用户中途澄清："游戏详情那些应该位于聊天界面的上层，不应该被聊天界面覆盖，而是覆盖聊天界面。" —— 这不是位置问题，是层级问题。

- 根因：我们是 `ScreenSpaceOverlay` Canvas（`sortingOrder=900`）。Overlay 在 Unity 里恒定渲染在所有相机 UI 之上，sortingOrder 只在 Overlay 之间比较 → 游戏详情浮层（`ScreenSpaceCamera`）无论怎么调 order 都翻不过来。参考项目 agent_loop 能让后开的游戏窗盖住聊天窗，是因为它把聊天窗做进了游戏 UI 体系（`g.ui.OpenUI` + UIBase，同层自动排序）；AI_word 没有那套预制体注册，不能照搬。
- 改法：新增 `GameCameraProbe.FindUiCamera()` —— 从现成 ScreenSpaceCamera Canvas 的 `worldCamera`、或所有正交且 cullingMask 含 UI 层的相机里挑 depth 最高的一台。探到就把自建 Canvas 从 Overlay 降到该相机的 `ScreenSpaceCamera` + `sortingOrder=1`（低），让游戏后激活/更高 order 的详情浮层能盖住聊天面板。
- **降级（必须保留）**：探不到（或相机是透视）就维持 Overlay + 900。理由：ScreenSpaceCamera 的屏幕→canvas 坐标换算 `mouse/sf - 设计半宽` 只在正交相机下成立，透视相机会让球拖动/面板命中错位（12-15 拖动崩溃旧坑）。宁可继续被盖也不让坐标崩。
- GraphicRaycaster 在 ScreenSpaceCamera 下自动用 `canvas.worldCamera` 做射线；这版 UGUI 的 `eventCamera` 是只读属性（成员表特殊），不去设它。
- 相机探测全程打日志（`[ui] 相机 … mode/order/mask`），真机一次就能看清游戏到底几台相机、UI 在哪台、降层是否生效。

## 实现记录

- `PropsIconLoader`：重写。新增 `SetDir` / `Remember`（原生控件里取 Image.sprite → 按 `sp.rect` GPU blit 裁 96² 方图 → `EncodeToPNG` 落盘，每键只落一次，失败留日志）/ `ByIcon`（内存 → 磁盘 `LoadImage` → 旧 Sprite 索引兜底 → null，全程日志）。图标键 hex 编码当文件名（避免路径分隔符/中文）。`Get` 也改走 `ByIcon`。atlas 子图用各版本都在的 `sp.rect`，不用废弃的 `textureRect`（平台笔记：成员表特殊）。
- `GiftPickerPanel.Render()`：原生图标控件新建时（`c.NativeKey != row.Name`）调 `Remember(IconKey(row.PropsItem), c.Native)` —— 送礼那一刻真图标必然已渲染，是抠图最佳时机。
- `Runtime.Boot`：`PropsIconLoader.SetDir(root + "/UserData/AIWord/gift_icons")`。
- `Painter.Build()`：面板 `anchoredPosition = Vector2.zero`（撤左移 240）；Canvas 按相机探测结果降层或维持 Overlay。
- `Painter.cs` 顶部：删 `PanelLeftShift` 常量；新增 `GameUiSortOrder = 1`。
- 新增 `csharp/GameAdapter/GameCameraProbe.cs`。
- `tests/test_gift_flow.py`：位置测试改名并改为钉"居中+降层+降级"；新增 `test_csharp_gift_icon_persists_to_disk_for_history_replay` 钉落盘全链路。

## 验证

- C# `dotnet build -c Release`：**0 error / 4 既有 warning**。
- `test_gift_flow.py`：**22 passed**。相关组（gift + view_session + chat_store）80 passed。
- 全量：**655 passed**（中途一次 1 failed 是预生成线 21:5x 编辑中间态，已收敛）。
- 变异四连红并还原：①丢弃相机探测结果（层级不降）②卡片读盘分支短路（历史无图标）③送礼时不抠图落盘 ④atlas 裁切改成 blit 整图（截错图）。另修正了两条写弱的断言（字面存在 ≠ 逻辑生效）。

## 没验证的（真机冒烟清单）

- 送礼卡片显示真道具图标（不是"六"字色块）；重开游戏读历史仍有真图标。
- `gift_icons/` 目录出现 PNG，日志有 `[gift] 图标落盘 …`。
- 层级：日志应出现 `[ui] 选 UI 相机 …` 与 `聊天 Canvas 降到游戏相机层`（降层成功）；或 `[ui] 没探到正交 UI 相机 → 维持 Overlay`（降级）。真机把鼠标悬停在游戏物品上，看游戏详情浮层是否盖住聊天面板。
- 降层成功后球拖动/面板命中/打字不回退（坐标没崩）——这是本改动最大风险点。
- 面板在屏幕正中，不再贴左上。
- 标题栏那排 `| \ \ \ \`：确认是"压缩上下文"进度字符还是绘制错位——不属于本条改动，若仍异常另登记。
- atlas 子图截取方向是否正确（portrait 那边实证"方向天然正立别补 flips"，这里 atlas rect 的 blit 上下方向要真机确认，若图标上下颠倒按日志调 scale/offset）。

## 改动文件

- `csharp/GameAdapter/PropsIconLoader.cs`（重写：落盘 + 读盘 + 日志）
- `csharp/GameAdapter/GameCameraProbe.cs`（新增）
- `csharp/ui/GiftPickerPanel.cs`（Render 中 Remember）
- `csharp/app/Runtime.cs`（Boot 设 gift_icons 目录）
- `csharp/ui/Painter.cs`（居中 + Canvas 降层/降级 + 删左移常量）
- `tests/test_gift_flow.py`（位置契约改名 + 落盘链路契约）
- 文档：本 journal / CHANGELOG / 协作交接 / 工作记忆
