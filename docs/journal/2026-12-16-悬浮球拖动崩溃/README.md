# 2026-12-16 悬浮球拖动崩溃（真根因：IL2CPP 下 Canvas transform 强转失败）

## 用户反馈
视频 `QQ20261216-031848.mp4`：「还是不行」——球显示正常，但鼠标拖不动。
上一轮（12-15 拖动返修）已把命中/换算改成引擎 `RectTransformUtility` API，真机仍失败。

## 先定稿：交互状态机（沿用已认可的方案，不新增状态）
```
收起态 fold≈1（球可见，正常大小）
  按下命中球 ──> 记录 offset ──> 拖动中：每帧 _ballPos = Clamp(鼠标换算 + offset)
     ├─ 抬起且位移<6 ─> 点击 → Toggle 展开面板（球随 fold→0 缩到消失）
     └─ 抬起且位移≥6 ─> 吸附最近左/右边缘
展开态 fold≈0（球 scale=0 隐藏）→ 拒绝命中
缩放方向：ApplyVisual 用 Lerp(_normalPos, _ballPos, fold) + 等比缩放
          → 面板永远朝球位缩、从球位长；拖动改 _ballPos 后锚点自动跟随（用户 12-15 已认可「这次可以」）
```
本轮**不改状态机**，只修「换算/命中实现」——让上面的流程真正跑起来。

## 证据链（日志实锤，不再猜）
`MelonLoader/Latest.log` 本局（03:16 启动、视频 03:18）：
- `[03:16:31.884] 玉佩悬浮球已建（精灵=procedural，兜底=实心玉块），球位画布坐标=761,72 scale=1.00`
- `[03:17:39] 点球未命中 鼠标=(1275,81) 球框=(0,0)-(0,0) 第1次` —— GetWorldCorners 全 0
- `[03:18:36.223] 悬浮球拖动异常：Specified cast is not valid.` ——**连续 9 次**，正是玩家拖球的 9 帧
- 视频逐帧：球心换算回 2560×1440 屏幕 = (800+761)×1.6=2497, (450+72)×1.6=835，与截图球位吻合
  → 证明 `_ballPos` + `scaleFactor` + DesignW/H 这套纯数值是**准的**

## 根因
`Build()` 里 `new GameObject("AIWordUI")` 再 `AddComponent<Canvas>()`。Unity 文档说 Canvas 有
`[RequireComponent(typeof(RectTransform))]`，但**真机 IL2CPP + MelonLoader 下这个自动替换没生效**：
`_canvas.transform` 运行时不是 RectTransform → `(RectTransform)_canvas.transform` 抛 InvalidCastException。
连带 `GetWorldCorners`/`RectangleContainsScreenPoint`/`ScreenPointToLocalPointInRectangle` 全部不可靠
（球框返回 0,0）。上一轮把「手算」换成「引擎 API」正是踩进这个坑。

## 改法（全部用已验证的纯数值，不碰 RectTransform 世界矩阵）
1. `BallHit`：删 `RectangleContainsScreenPoint`，改**纯几何距离**判定——
   球心屏幕 = (Screen.width/2 + _ballPos.x×sf, Screen.height/2 + _ballPos.y×sf)，
   命中半径 = BallSize/2×sf×fold + 宽容 pad。留 fold<0.5 拒绝命中（展开态球不可见）。
2. `ScreenToCanvas`：删 `(RectTransform)_canvas.transform` cast 与引擎 API，回到
   `mouse/sf - DesignW×0.5f`（出屏返修已证明 sf 与 DesignW/H 准确；之前的坑是读 canvas.rect，不是这条公式）。
3. 诊断日志：命中失败时打「算出的球心屏幕 + 命中半径 + 鼠标」，不再是全 0 的 GetWorldCorners。
4. `ApplyVisual` 缩放方向**一个字不动**（用户已认可）。

## 验证 / 投放 / 真机结果
- `dotnet build csharp/AIWord.csproj -c Release`：**0 错误**（3 个旧警告与本轮无关）。
- 全量测试：**619 passed / 0 failed**；球/面板/关窗契约 **31 条**全绿。
- 契约新增/更新钉住：① `BallScreenCenter` 纯数值公式（屏幕中心+球位×sf）；
  ② `BallHit` 用圆心距离、禁 `RectTransformUtility`/`GetWorldCorners`、保留 fold<0.5 展开态拒绝；
  ③ `ScreenToCanvas` 禁 cast/禁引擎 API、用 `mouse/sf-半宽`；④ 诊断日志打数值球心/半径、禁 GetWorldCorners。
- 变异三连红后均还原：① ScreenToCanvas 改回 cast+引擎 API → 1 failed；② BallHit 改回 RectangleContainsScreenPoint → 1 failed；③ 球心公式符号翻转 → 1 failed。还原后 MUTANT=0、构建 0 错、全量 619 passed。

- **投放（先确认 guigubahuang/AIWordBrain 进程均 0）**：`python scripts/dev/deploy.py` 双构建双投：
  - `Mods\AIWordBridge.dll` = **`e5021a9f66058f1675124bf14e0090e8`**（231424 B，游戏 MelonLoader 实际加载）
  - 官方包 `MOD_DngScv.dll` = **`d914dac2715cc1665bfaecac0c54e0c6`**（230912 B，同源同批）
  - 哈希与构建产物逐字节一致。产物核对：新符号 `BallScreenCenter`/`球心=`/`半径=`/`点球未命中` 全命中两份 DLL；
    旧崩溃源 `ScreenPointToLocalPointInRectangle` 已清除。
  - 说明：投放前游戏 Mods 已是 `e5021a9f…`（并行会话用同一份最新源码投过），本轮重建后哈希相同，
    证明游戏加载的就是含本轮修复的版本；官方包同步为 `d914dac2…`。大脑/判定层未碰。

**待真机验**：① 球能拖动、松手吸附边缘；② 面板放大/缩小仍以球为起点/终点，拖到新位置锚点跟随；
③ 若仍拖不动，发 `Latest.log` 里 `[ui] 点球未命中`（现在打球心屏幕+半径+鼠标）或 `抓住玉佩球` 行，
数值一眼定位命中区算得对不对；④ 时机与三件套不复发。
