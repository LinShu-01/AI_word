# 2026-12-14 22:3x · 面板缩成小球（不再是左上小窗 + 独立球两套）

## 用户原话 + 硬证据
> 我看不到悬浮球；之前我们这种小窗其实也可以改为朝着小球原本的位置缩小成小球，结束就正常从小球扩大回来

视频 `QQ20261214-222603.mp4` 逐帧 + `MelonLoader/Latest.log` 22:23–22:30：

- 球**建出来了**：`[22:23:45] [ui] 玉佩悬浮球已建（圆形精灵=可用），贴右边缘`；
- 但视频里右侧边缘**没有球**：用户全程面板开着，球显隐被绑死在 `_openVisual`（只有 F7 收起才显）；
- 论道/邀约时走的是另一条 `EnterCompact`：把面板缩到**左上角 374×238 小窗**，跟球完全无关。
- 结论：两套互斥形态并存 → 玩家要么看到左上小窗、要么看到球，永远看不到"面板缩成球"。

## 交互定稿（状态机）

```
正常态        fold=1 全尺寸面板在屏幕中间，球隐藏
  │ 行动开始(论道/双修/邀约)  /  F7 收起  /  点球关闭
  │ 0.45s smoothstep：面板整块缩小 + 位置插值到球锚点；球同步放大显形
  ▼
球态          fold=0 玉佩球在右边缘（或玩家拖到的位置），面板缩到球大小藏在球后
  │ 行动结束(剧情窗关完 + 动作登记清，沿用已过关的 DramaCloseWatcher)  /  F7  /  点球
  │ 0.45s smoothstep：球缩小消失，面板从球位长回原尺寸/原位
  ▼
正常态
```

- **一个轴**：`_openVisual`（0=球态，1=展开）驱动所有形态；`_compactVisual` 退为历史兼容字段，
  `EnterCompact` 只翻 `_inCompact`、让位输入、不再强制展开或记角落位。
- **动作期间的球态可拖动**：`ProbeBall` 早退条件从"球可见"去掉，改为任何非拖动期都允许抓球；
  短按=展开面板（玩家主动要看就给看，不替他决定），拖动=吸附边缘。
- **不碰 alpha/interactable/blocksRaycasts/锚点/pivot**（历史翻车禁区），失败日志照旧可见。
- 判定层（`DramaCloseWatcher`/`NativeActionExecutor`）**一个字不改**——用户刚认可时机。

## 代码改动
- `csharp/ui/Painter.cs`
  - `ApplyVisual()`：球显隐与缩放由 `_openVisual` 统一驱动；面板终点 = 球位 + `BallSize/PanelW`，
    去掉 `CompactAnchorPos()` 这条左上角落位路径；缩放仍整块等比（`localScale`），位置逐帧插值。
  - `EnterCompact()`：删掉"球态先瞬间展开 + 记几何"的旧补丁（会让球态下论道闪一下面板）；
    `_normalPos/_normalSize` 只在 Build/Restyle 记，绝不被球位污染。
  - `ExitCompact()`：只需翻目标位，动画交给 Tick；不再写回可能被污染的角落几何。
  - `ProbeBall()`：球态可见才抓球 → 改为球是目标态或过渡态都可抓，动作期间也能拖。
  - `SyncBallBadge()`：红点在球态亮，条件从 `!_open` 改为 `fold<1`（与球显隐同源）。
- `tests/test_panel_persist.py`、`tests/test_orb_ball.py`：契约从"缩到角落"改为"缩到球位"。

## 没验证的 / 待真机
- 真机手感：球是否一眼可见、拖动是否跟手、松手是否吸边；动画是否连续无跳帧。
- 低帧率下 smoothstep 0.45s 是否仍能看到过渡帧（上一轮视频证明 20fps 够）。
- IL2CPP 下 `CircleSprite` 若失败会降级方块球（已有兜底）。

## 收工回执（22:3x）
- **改动文件**：`csharp/ui/Painter.cs`（字段/EnterCompact/ExitCompact/ApplyVisual/AnimateVisual/BuildBall/SyncBallBadge）、
  `tests/test_panel_persist.py`、`tests/test_orb_ball.py`、`tests/test_drama_close_watcher.py`（只改截断标记）、
  `docs/CHANGELOG.md`、本 journal、`协作交接.md`。判定层（DramaCloseWatcher/NativeActionExecutor）与大脑**一个字没碰**。
- **球常驻**：`BuildBall` 里 `SetActive(true)`，`ApplyVisual` 删掉按 `_openVisual` 的显隐互斥；
  球展开时缩到 0.55× 待命（不再藏起来），收起/行动时 1×；呼吸光晕保留。
- **单一折叠度**：`fold = EaseInOut(max(_compactVisual, 1-_openVisual))`；
  面板 `localScale=Lerp(1, BallSize/PanelW, fold)`、`anchoredPosition=Lerp(_normalPos, _ballPos, fold)`。
  锚点/pivot/alpha/交互开关全程不碰。删掉 `CompactAnchorPos()`/`CompactScale`/`CompactPad`/
  `OpenEnterScale`/`OpenEnterSlide`（真机上两套终点并存 = 球看不到的根因）。
- **球态下论道**：不再强制 `_openVisual=1` 闪全尺寸面板，`RememberNormalGeometry()` 只在全尺寸态调用。
- **红点**：`(!_open || _inCompact) && total>0`，两种球态都提示。
- **验证**：构建 0 错；全量 **610 passed / 0 failed**；面板+球契约 19 条全绿；
  变异三连红后还原：① 建球不常驻 → 1 failed；② 折叠度只看行动 → 1 failed；
  ③ 面板不缩到球位 → 2 failed。
- **投放（22:3x，游戏进程 0 已确认）**：`python scripts/dev/deploy.py` 双构建双投。
  `Mods\AIWordBridge.dll` = **`3b1ed3a12d36be0a155cda72e50afc48`**（228352 B，游戏实际加载）；
  官方包 `MOD_DngScv.dll` = **`469410a82463a6da33c255669414632d`**（同源同批）。
  产物级核对（UTF-16 字符串池）：`朝玉佩球缩成小球`/`已从玉佩球长回全尺寸`/`点玉佩球`/`玉佩悬浮球已建` 均命中，
  旧符号 `CompactAnchorPos`/`CompactScale`/`OpenEnterScale` 全清。
- **待真机验**：① 进游戏先看到右侧玉佩球（不是空屏）；② 论道/双修/邀约时面板朝球缩成小球；
  ③ 结束从球长回原位；④ F7 与点球都顺滑；⑤ 球可拖、松手吸边；⑥ 三件套不复发、时机仍准。
