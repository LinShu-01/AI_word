# 2026-12-14 21:4x · 面板动画流畅度（呼出/缩小/扩大都要丝滑）

## 用户原话
> 这会时机把握得不错，我们接下来优化一下流畅度，现在界面的呼出，缩小，扩大，没有流畅丝滑的感觉

时机（DramaCloseWatcher 两段 UI 判定）真机过关，本轮**只碰视觉层**，绝不改判定。

## 三个不丝滑的代码证据
1. **缩小/扩大**：`CompactAnimSeconds = 0.18f` 太短；缓动是 `1-(1-t)³`（ease-out），
   第一帧 t≈0.09（60fps 单帧 0.0167/0.18）就跳到 e≈0.25，起步猛、收尾拖 → "刷一下"。
2. **呼出/收起**：`Toggle()` 里 `_root.SetActive(_open)` 瞬变，完全没有动画，面板直接闪现/消失。
3. **缩放起点**：即使有缓动，呼出也没有"从哪来"的过程（没有入场缩放）。

## 改法（保持历史禁区：不碰 alpha/interactable/blocksRaycasts/锚点/pivot）
1. **换缓动曲线**：ease-out → **ease-in-out**（`t<0.5 ? 4t³ : 1-(-2t+2)³/2`），
   起步慢、中段快、收尾慢，才是"丝滑弹出"的手感；时长 0.18s → 0.26s（呼出/收起 0.2s）。
2. **F7 呼出/收起也走动画**：新增 `_openVisual`（0=收起，1=展开）+ `OpenAnimSeconds`，
   Toggle 不再瞬间 `SetActive`，改成翻目标位、由 Tick 每帧推进；
   收起动画播完才真正 `SetActive(false)`（门控 `Runtime.UpdateGate(_open …)` 不受影响，
   因为根 active 与否不改 `_open` 语义）。
3. **入场缩放**：呼出时 scale 从 `0.82×` 缓到 1，位置从略下方 +12px 滑入 —— 用 localScale +
   anchoredPosition，仍是整块等比，子控件不重排、不重叠。
4. **缩小/扩大**：沿用 `_compactVisual` 的 0.26s ease-in-out，锚点/pivot 依旧不动。

## 验证（21:4x 实跑）
- 主工程构建 0 错；C# harness 49 项 0 失败；面板契约 12 条 + 关窗时机 7 条全绿；全量 **601 passed**。
- 变异三连红后均还原：① 曲线换回 ease-out → `test_ease_in_out_curve_both_ends_soft` 红；
  ② Toggle 改回 `SetActive(_open)` → `test_f7_open_close_are_animated_not_instant` 红；
  ③ 隐藏条件加 `false &&` 短路 → 同条红（断言已加严，不接受短路骗过）。
- **已投放 21:4x**：`Mods`=`431bf6dd…`（225280 B）、官方包=`609117e8…`（同源）。
  产物级核对两份都含 `EaseInOut`/`OpenAnimSeconds`/`OpenEnterScale`/`OpenEnterSlide`/`_openVisual`/`AnimateVisual`/`ApplyVisual`。
  大脑 `899e3dbf…`（商汤线）未碰。

## 22:0x 追加：真机逐帧推翻"曲线错"的判断 + 悬浮玉佩球

### 缓动瞬移真因（视频逐帧 + 日志时间戳双证据）
- ffmpeg 30fps 抽用户演示视频，量聊天面板宽度：1.57s=553px → 1.60s=223px，一帧跳完、0 过渡。
- 但日志：缩小 09.214 开始→09.383 结束（169ms）、还原 12.970→13.151（181ms）——**动画确实跑了**。
- 算 ease-in-out cubic 逐帧进度（`Mathf.MoveTowards` + `unscaledDeltaTime/0.26`）：
  30fps 下 `[0.008, 0.065, 0.221, 0.523, 0.805, ...]`——中段两帧冲 22%→80%；
  游戏在论道切场景掉帧时，30fps 视频只采到 1-2 帧 → 折叠成"瞬移"。
- 修法：曲线 cubic → **smoothstep**（t²(3-2t)，中段导数 1.5 vs cubic ~2），
  时长 0.26→**0.45s**（呼出 0.2→0.36s）。20fps 下 smoothstep 每帧进度 <0.2，有 ~9 个可见帧。

### 悬浮玉佩球（用户选：水墨玉佩球 / 右侧可拖动吸附 / 自判鼠标）
- 外观：墨色描边圈 + 青碧玉底 + 米白篆「语」+ 未读红点；圆用 `UiKit.CircleSprite()` 程序化生成，
  Sprite.Create 失败降级方块（IL2CPP API 被裁兜底）。
- 交互：`ProbeBall()` 自判鼠标按下/拖动/抬起（不注入 MonoBehaviour 拖拽事件）；短按=展开面板，
  拖动过=吸附最近左右边缘；球只在收起态显示，由 `_openVisual` 与面板互斥。
- 展开=面板从球的位置/大小（BallSize/PanelW）长出来；关闭=缩回球位。`ApplyVisual` 统一驱动。
- 兼容：球态下论道触发 → EnterCompact 先瞬时展开到位再记几何（否则把球位当正常位，还原停球上）；
  Build 时就记几何（否则球态下 ApplyVisual 早退、展开面板不动）；球红点接 `_unread` 汇总。

### 验证 / 投放（22:1x）
- 构建 0 错、harness 49 项 0 失败、全量 **609 passed**、球契约 7 条；
  变异三连红（cubic 回退 / 球恒显 / 吸附常量短路）后均还原。
- 已双投：`Mods`=`97851601…`（228864 B）、官方包=`c8eb8d6c…`；产物级核对含 `_ballRoot`/`ProbeBall`/
  `CircleSprite`/`SyncBallBadge` 与并行线 `LooksLikeHuman`（没覆盖商汤 C# 过滤）。大脑 `e33a5c5f…` 未碰。

### 待真机
- 进游戏先看到玉佩球（不是空面板）；点球弹面板 / 关面板缩回球，动画连续。
- 球可拖、松手吸边；缩小/扩大不再瞬移；F7 与球点击都 work、三件套不复发、时机仍准。
- 若圆精灵在此包被裁 → 球会显示成方块（功能在、只是不圆），告诉我再换方案。
