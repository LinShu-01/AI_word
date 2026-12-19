# 2026-12-19 降层与点击两全：详情盖聊天 + 按钮能点

## 一句话
用户要「游戏详情浮层盖住聊天面板」，我 12-18 23:1x 为修点击把它回退成 Overlay，等于把这个需求弄丢了。本轮改成两全：**恢复降层 + 新增点击优先补丁**，两个都成立，不再二选一。

## 用户原话与纠偏
- 12-19 真机截图（红圈标出右上角被聊天面板压住的游戏详情浮层）：「这个详情位置怎么又跟第一次一样了？我不是说了是详情覆盖聊天界面吗？」
- 纠偏：上一轮把「先恢复点击」理解成「放弃详情覆盖」。用户说的「不关详情的事」是指点击 bug 不该甩锅给详情需求，不是让详情压回下层。

## 真矛盾与真根因（都是日志实证，不是猜）
- **渲染层矛盾**：我们是 `ScreenSpaceOverlay`(order=900) 时，Overlay 恒定渲染在所有相机 UI 之上，游戏详情浮层（`ScreenSpaceCamera`）order 再高也翻不过来 → 详情必被聊天盖。要详情盖聊天，就得降到 `ScreenSpaceCamera` + 低 order。
- **点击根因**：12-18 降层版真机点击探针显示——我们的 Image **在射线命中列表里**，只是排在游戏全屏门控窗 `Mask`(order=10400，借来挡键盘的，同一台 cam=Camera) 后面；InputModule 取第一个命中 → 点击落 Mask 上，我们的按钮全失效。打字走几何抢焦点（不依赖射线），故症状是「只有打字能用」。
- 结论：**几何没坏、坐标没崩，纯粹是射线排序**。所以不该回退渲染层，该改射线排序。

## 方案（本轮实现）
1. **恢复降层**（`Painter.Build`）：重建 `GameCameraProbe.FindUiCamera()`（从现成 ScreenSpaceCamera Canvas 的 worldCamera 或正交+含 UI 层的相机里挑 depth 最高）；探到 → `ScreenSpaceCamera`+order=1+worldCamera；探不到 → Overlay+900 兜底（防 12-15 拖动坐标崩旧坑）。`UiCamera()` 22:2x 的相机参数修复保留。
2. **点击优先补丁**（新 `csharp/GameAdapter/ClickPriority.cs`）：patch `EventSystem.RaycastAll` 的 postfix——面板开着 + 指针命中我们面板（`Runtime.IsOurUi` 判归属）+ 我们不在最前时，把我们的命中按原相对顺序提到列表最前，其余保持原序（稳定重排）。指针不在面板上 → 零改动，游戏照常点。
   - **只重排 EventSystem 交给 InputModule 的射线结果**：不改 Canvas 渲染层级、不改 sortingOrder、不碰 Mask 或任何游戏对象 ⇒ 详情照旧盖聊天，按钮同时能点。
   - 生命周期绑门控开合：`Runtime.UpdateGate` 装、`ReleaseGatePatches` 撤（3s 宽限，连按 F7 不反复装卸）。每个 RaycastAll 重载单独 try，装不上打一行日志降级，不崩。
   - 用 `__args` 取第二个参数（`List<RaycastResult>`）：这版 UGUI 的参数形状 unhollower 包装可能变，按位置取 object[] 最稳。

## 验证
- `dotnet build -c Release` 0 错 / 4 既有 warning。
- 全量 `py -3 -m pytest tests -q` **668 passed**（原 665；本轮改 1 条、新增 1 条）。
- 契约更新：`test_csharp_panel_centered_and_canvas_drops_to_game_layer`（降层+降级+相机探测）、`test_click_priority_patch_keeps_buttons_clickable_under_dropped_canvas`（补丁目标/归属判定/稳定重排/生命周期四段接线）。
- 变异两连红并还原：①去掉相机探测结果（不降层）→ 首条红；②破坏稳定重排（丢掉我们命中）→ 次条红。还原后 2 passed，源码已核对。

## 待真机（当前游戏 PID 18304 开着，未投放）
从 Steam 重启后验：
1. 鼠标悬停游戏物品，**详情浮层盖住聊天面板**（红圈那种不再被压）。
2. 面板内会话列表/功能盒/发送/选物「完成」等按钮**都能点**。
3. 打字/回车、悬浮球拖动/吸附、滚轮不回退。
4. 面板收起后 `[click]` 补丁撤净、游戏本身照常点。
关键日志：`[ui] 相机 … mode=ortho` + `聊天 Canvas 降到游戏相机层` + `[click] 点击优先补丁已挂 N 条` + 头几次 `[click] 面板命中提到射线最前`。

## 地盘
`csharp/ui/Painter.cs`、`csharp/GameAdapter/GameCameraProbe.cs`（重建）、`csharp/GameAdapter/ClickPriority.cs`（新）、`csharp/app/Runtime.cs`、`tests/test_gift_flow.py`、本 journal。未碰任何大脑/商汤文件。
