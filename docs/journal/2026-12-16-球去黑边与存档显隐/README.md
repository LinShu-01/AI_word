# 12-16 悬浮球去黑边 + 只在进存档后显示

## 用户反馈（13:46）
- 四款球最外层黑色轮廓太多，要去掉。
- 悬浮球只有玩家进入"加载此 mod 的存档"时才该有，打开游戏（主界面）不该出现。

## 根因
### ① 黑边（双重来源）
1. **贴图自带**：上一轮裁圆半径取得偏大（jade 0.225 / taiji 0.125 / bamboo 0.37 / fu 0.235），
   把概念图球面外的深色墨晕/投影一起裁进了圆形贴图，贴到球上就是一圈黑边。
   放大网格确认：jade 亮玉球实际半径约 0.20、外面 0.20~0.225 是灰黑晕；
   fu 暗玉球 0.21~0.235 是深色投影；bamboo 0.33~0.37 是暗玻璃边。
2. **C# 外圈**：`BuildBall` 里 `OrbRim`（BallRim 深墨 0.06/0.11/0.09）用 `Stretch(rim,-4f,...)`
   外扩 4px，从贴图透明圆角边缘露出一圈深墨。

### ② 球在主界面就出现
`BuildBall` 写死 `_ballRoot.SetActive(true)`，面板一建好（主界面）球就常驻。
项目里已有现成的"进存档"判据：`NpcProbe.PlayerUnit()` 返回 null = 世界没加载
（Painter.ScanNow 同口径），可直接复用，不必另造钩子。

## 方案
### ① 去黑边
- 重裁四张贴图：半径收紧到亮球面边缘（jade 0.20 / taiji 0.115 / bamboo 0.34 / fu 0.215），
  圆蒙版外缘做羽化（feather）过渡透明，杜绝硬切边与残留暗晕。
- C# `OrbRim`：颜色从深墨改浅玉内环色（BallInner），并把外扩从 -4f 收到 0（不外扩），
  让贴图边缘即使半透也不露黑圈；兜底纯色球仍保留（贴图读不到时看得见）。

### ② 存档显隐
- Painter 加 `_worldReady`（bool）状态 + `ProbeWorldReady()`：节流（如 1s）调
  `NpcProbe.PlayerUnit() != null`，状态翻转时 `_ballRoot.SetActive(ready)` 并打日志，
  只在翻转时切，避免每帧 SetActive。
- `BuildBall` 初始不再写死 true，改为读当前 `_worldReady`（或默认 false，下一帧探测纠正）。
- 放 Tick 里在 `ProbeBall()` 之前调；主界面探测到 PlayerUnit==null → 球隐藏，
  进存档 → 球显示，退存档 → 球隐藏。F7 呼出面板逻辑不变（面板仍可在无球时开合）。

## 实际改动
### ① 去黑边
- 重裁四张 `assets/orbs/*.png`：半径收紧（jade 0.198 / taiji 0.113 / bamboo 0.335 / fu 0.212），
  圆缘高斯羽化过渡透明——概念图球面外的灰黑晕/投影留在蒙版外，预览确认四款边缘干净。
- `Painter.BuildBall`：`OrbRim` 从 `BallRim`(深墨 0.06/0.11/0.09) 改 `BallInner`(浅玉)
  + `Stretch(-4f)` 外扩改 `Stretch(0f)` 不外扩——贴图透明圆缘不再露黑圈；兜底纯色球保留。

### ② 存档显隐
- `Painter` 加 `_worldReady`/`_nextWorldProbe`/`WorldProbeSeconds=1f`；
  `ProbeWorldReady()` 节流 1s 调 `NpcProbe.PlayerUnit()!=null`（同 ScanNow 口径），
  只在翻转时 `_ballRoot.SetActive(ready)` + 打日志。放 Tick 里 `ProbeBall()` 之前。
- `BuildBall` 初始从写死 `SetActive(true)` 改 `SetActive(_worldReady)`——主界面建的球先藏。

## 验证
- 球契约 18 passed（新增 3：去黑边接线 / 贴图边缘像素亮度 / 存档显隐接线）、全量 **626 passed**、构建 0 错。
- 变异三连红：OrbRim 退回深墨外扩 / BuildBall 写死 true / 贴图边缘补暗晕——各 1 failed，还原全绿。

## 投放
待补（关游戏后双投 DLL + 四贴图，核 md5）。
