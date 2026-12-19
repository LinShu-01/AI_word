# 2026-12-15 悬浮球尺寸与形态（太大 / 圆下藏方 / 展开时缩到消失）

## 需求（用户真机截图，13:50）

1. 球太大：第一张图（面板收起）球明显偏大；第二张图（面板展开时缩到 0.55 倍）才是"正常大小"。
2. 圆形下面藏着个方形：球的外圈能看到方块角。
3. 玩家呼出聊天界面时，球应**缩小到不见**，而不是现在这样"大圆缩成小圆"。

## 状态机定稿（先定稿再写码）

| fold | 场景 | 球 | 面板 |
|---|---|---|---|
| 1 | 玩家收起 / 行动占用 | scale=1，正常尺寸 48px，可见、可拖 | 缩到球位（BallSize/PanelW），藏球后 |
| 0 | 玩家呼出面板 | scale=0，完全消失 | 全尺寸原位 |
| 0↔1 | 过渡（smoothstep 0.36s） | 同一个 fold 反向驱动，球变小同时面板变大 | 同左 |

- 唯一驱动量仍是 `fold = EaseInOut(max(_compactVisual, 1-_openVisual))`，不加第二套状态。
- 球对象始终 `SetActive(true)`（不用显隐开关）；"消失"靠 localScale=0 实现——避免过去的显隐切换闪烁。
- 兜底方块（OrbFallback）内缩量按球径比例，使**方块对角线 ≤ 玉底圆直径**，四角永远藏在圆内：
  内缩 p ≥ BallSize×(1−1/√2)/2 ≈ 0.147×BallSize，取 0.16×BallSize 留余量。
- 「语」字与红点按新球径等比缩小，否则字撑爆球。

## 地盘

`csharp/ui/Painter.cs`、`tests/test_orb_ball.py`、CHANGELOG、本 journal、`协作交接.md`。
判定层（DramaCloseWatcher/NativeActionExecutor）与大脑不碰。

## 验证 / 投放 / 真机结果

**验证**：构建 0 错；全量 **615 passed**；球/面板/关窗契约 **29 条**全过。
变异三连红后均还原：① 球径改回 84 → 1 failed；② 展开缩放改回 0.55 待命 → 1 failed（`.....F....`）；
③ 兜底内缩改回 4px → 1 failed。还原后 `grep MUTANT` = 0、构建 0 错、全量 615 passed。

**投放（13:5x，先确认 guigubahuang/AIWordBrain 进程均 0）**：`python scripts/dev/deploy.py` 双构建双投：
- `Mods\AIWordBridge.dll` = **`7047e47fd9be5bce9120fb90aec5f9de`**（229376 B，游戏 MelonLoader 实际加载）
- 官方包 `MOD_DngScv.dll` = **`eb7ec0992e45e2bfe996b0b7f9ca490b`**（同源同批）
- 产物核对：构建产物与游戏目录哈希逐字节一致；`BallSize`/`BallEdgePad` 符号在两份 DLL 内。
- 大脑/判定层未碰。

**待真机验**：① 球是正常小玉球（42 设计px）、圆外不再露方块角；② 呼出面板时球缩到完全不见、
收起/行动结束时从球位长回正常大小；③ 论道/双修/邀约时机仍准；④ 三件套（字越框/打不了字/按键漏给游戏）不复发。
