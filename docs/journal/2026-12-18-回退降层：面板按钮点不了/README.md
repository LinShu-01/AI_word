# 回退降层：唤出面板后按钮全点不了（2026-12-18 23:1x）

## 用户反馈
「我聊天界面点击不了了，哪都点击不了」→ 澄清后：「聊天框除了可以打字，其他什么都点不了，游戏肯定可以正常玩」「上一次就没有问题，应该是商汤改的出问题了」「不关详情的事」。

## 状态机 / 意图（先定稿再写码）
用户要的：唤出聊天面板后，会话列表、功能盒、发送按钮等全部可点；打字保持正常；游戏本身不受影响。
用户明确放弃：让游戏详情浮层盖住聊天面板（"不关详情的事"）。

## 真机日志实证（MelonLoader Latest.log，23:13 启动那一局）

| 时间 | 日志 | 含义 |
|---|---|---|
| 23:13:33.766 | `游戏相层 Canvas=Mask order=10400 cam=Camera ortho=True depth=10` | 游戏有个全屏门控窗 Mask，相机层、order 10400 |
| 23:13:33.766 | `聊天 Canvas 降到游戏相机层：cam=Camera order=1` | 我们被降到同一台相机、order 1 |
| 23:14:55.455 | `点击探针 @(1268,91) 命中 4 个：G:textOK/层5/深7 G:btnOK/层5/深5 Image/层5/深1 G:goBG/层5/深1` | 射线最上层是游戏 UI，没有我们的对象 |
| 23:15:40.684 | `已开 Mask 借门控` | 面板打开即借 Mask 窗 |
| 23:16:43.029 | `点在聊天框=True（此刻选中=没有）` | 点输入框，几何判定命中，但 EventSystem 没选中任何东西 → 射线被打到别处 |

## 根因
22:0x 为满足"游戏详情浮层盖住聊天"，把聊天 Canvas 从 `ScreenSpaceOverlay(order=900)` 降到
`ScreenSpaceCamera(order=1)`。但游戏自己的全屏门控窗 `Mask` 是 `order=10400`、同一台 `cam=Camera`。
同相机层里 sortingOrder 10400 远大于 1 → **Mask 盖在聊天面板之上，EventSystem 射线先命中 Mask，
我们的按钮全部收不到点击**。

为什么只有打字能用：输入框焦点由 `TryHoldFocus` 用 `RectTransformUtility.RectangleContainsScreenPoint`
（几何判定，不走射线）+ `Select()` 主动抢；按钮走 UGUI 射线 → 被吃。这正是"打字正常、其它全点不了"。

**不是商汤 22:3x 的两处改动**（球藏面板 `SetActive`、门控 `FoldNow()<1`）：那两处都不碰画布层级与射线。
真正根因是 22:0x 的降层本身。用户记忆里"上一次没问题"与 22:0x 降层后连出两次点击回归吻合。

## 改了什么
- `csharp/ui/Painter.cs`：
  - 删除 `GameUiSortOrder = 1` 常量；`Build()` 固定 `RenderMode.ScreenSpaceOverlay` + `sortingOrder=NormalSortOrder(900)`，不再调 `FindUiCamera`、不再设 `worldCamera/planeDistance`。
  - `UiCamera()` 保留（Overlay 下返回 null，22:2x 的回车/'图标键'修复自动保持正确，无需回退）。
  - 失败可见：日志 `聊天 Canvas 固定 Overlay order=900（回退降层：游戏全屏 Mask 吃点击）`。
- 删 `csharp/GameAdapter/GameCameraProbe.cs`：降层回退后无任何调用方，SDK 默认 glob，留着是死代码。
- `tests/test_gift_flow.py`：`test_csharp_panel_centered_and_canvas_dropped_to_game_layer` →
  `..._fixed_overlay`，断言改为钉住"固定 Overlay + 不得降层"（含跨文件守卫：不得出现
  `GameCameraProbe.FindUiCamera`/`ScreenSpaceCamera` 赋值/`GameUiSortOrder`）。

## 代价（明确记录）
游戏详情浮层重新会被聊天面板盖住——用户 23:1x 明确"不关详情的事，先恢复点击"。
若要恢复"详情盖住聊天"，正确方向是把聊天窗做进游戏 UI 体系（`g.ui.OpenUI`，参考 agent_loop），
而不是自建 Canvas 降层——降层必被游戏全屏窗遮挡，此路已证伪。

## 怎么验的
- `dotnet build -c Release`：0 错（4 个既有 warning）。
- 全量 `py -3 -m pytest tests -q`：**665 passed / 1 warning**。
- 变异验证：把 `RenderMode.ScreenSpaceOverlay` 改回 `ScreenSpaceCamera` → 该契约测试立刻红（F）；还原后绿。

## 待真机确认（用户从 Steam 重启游戏）
1. 唤出面板后：会话列表、功能盒、发送按钮、关闭按钮全部可点。
2. 打字仍正常（回车能发、输入框有光标）。
3. 悬浮球拖动/吸附、缩回/展开不回退。
4. 游戏详情浮层会被聊天盖住（已知代价，用户接受）。

## 地盘
只动 `csharp/ui/Painter.cs`（层级常量 + Build 画布设置）、删 `csharp/GameAdapter/GameCameraProbe.cs`、
`tests/test_gift_flow.py`、本 journal + CHANGELOG + 协作交接单。没碰商汤的球藏面板/概率追认逻辑、
没碰图标/回车/图标键兜底、没碰球位/吸附/样式/头像/主题/提示词/预生成/压缩。
