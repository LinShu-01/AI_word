# 2026-12-15 悬浮球不可见（返修：程序化圆精灵在 IL2CPP 下渲染空白）

## 现象
用户重开游戏后截图反馈"界面上还是没有悬浮小球"。截图 1920×1081，右侧边缘、画面中部均放大检查过，无球。

## 定位（证据链，不靠猜）
1. DLL 哈希 = `3b1ed3a1…`（22:3x 投的那版），官方包 `469410a8…`——**新 DLL 确实加载了**（日志 `[13:06:42] AIWordBridge v0.1.0`、新日志措辞"朝玉佩球缩成小球"出现）。
2. 日志 `[13:06:46.186] [ui] 玉佩悬浮球已建（圆形精灵=可用），贴右边缘`——球创建了，`CircleSprite()` 也返回了非 null。
3. 几何日志 `面板左上角=2399,8`：屏幕 2560×1440、scale=1.60、设计坐标球位 x=740 → 屏幕 x≈2464；收起态缩成球后面板左上角≈2399，**和球位吻合**，证明 fold=1 生效、`_ballPos` 正确。
4. 放大截图球落点（右侧 x≈1848@1920 宽）：只有树与"2天"字样，**没有玉绿圆**。

结论：球对象 active、位置对、缩放对，但**两图层被替换成一张 IL2CPP 下渲染为空白的运行时精灵**。
根因在 `BuildBall`：`sprite = CircleSprite()` 只要非 null 就 `overrideSprite = sprite`，
而 `Sprite.Create(Texture2D.Apply)` 生成的纹理在真机可能全透明（日志"可用"只代表没抛异常）。
旧注释承诺的"失败降级纯色方块"因此永远走不到——sprite 非 null 时反而把能显示的纯色 Image 覆盖成透明。

## 状态机 / 交互
不变。仍是一轴 `fold = max(行动占用, 玩家收起)`；球常驻；面板缩到球位、从球长回。
本轮只修"球的图层可见性"，判定层（DramaCloseWatcher/NativeActionExecutor）一个字不碰。

## 改法
- `UiKit.CircleSprite()` 生成后自检：纹理中心像素 alpha 必须 > 0 且 RGB 非全黑才算可用；
  更稳的做法是**优先用 Unity 内置白色圆精灵**（`Resources.GetBuiltinResource<Sprite>("UI/Skin/Knob.psd")`
  或 UISprite），只有内置也拿不到才退回程序化，再退回 null（纯色方块）。
- `BuildBall` 增加**兜底层**：无论 sprite 是否可用，先铺一层不透明的纯色玉底 Image（方块），
  再叠圆精灵；这样即使精灵透明，玩家至少看到一个实心玉块，而不是"什么都没有"。
- "语"字颜色从米白调深（深墨），保证在浅色游戏背景上有对比度。
- 加一行诊断日志：球的屏幕坐标 + 用了哪种精灵（builtin/procedural/fallback），下次真机一眼定位。
- 契约测试：钉住"必须有兜底纯色层、不能无条件覆盖成程序化精灵、精灵来源可诊断"。

## 验证
- `dotnet build csharp/AIWord.csproj -c Release`：**0 错误**（3 个旧警告与本次无关）。
- 全量 pytest：**612 passed / 0 failed**；球+面板契约 **22 条**全绿。
- 变异三连红后均还原：
  ① 去掉内置精灵优先 → 1 failed；
  ② 去掉兜底实心玉块 → 1 failed；
  ③ 篆字改回米白 → 1 failed。
- 产物级核对（UTF-16 字符串池）：`OrbFallback`/`Knob.psd`/`兜底=实心玉块`/`精灵=` 全部命中两份 DLL。

## 投放回执（13:2x，先确认 guigubahuang/AIWordBrain 进程均 0）
- `python scripts/dev/deploy.py` 双构建双投：
  - `Mods\AIWordBridge.dll` = **`4f861bf534ea22c117098414ff70e94c`**（228864 B，游戏 MelonLoader 实际加载）
  - 官方包 `MOD_DngScv.dll` = **`dbca9a7697a188fccfa49ffef50db149`**（同源同批）
- 大脑未碰；判定层（DramaCloseWatcher/NativeActionExecutor）一个字没改。

## 待真机验（用户重开游戏）
① 进游戏右侧先看到一个实心玉色小球（带深墨"语"字，拖/吸边若可用更好）；
② 若球是方块而非正圆 → 说明内置 Knob 也没拿到，看建球日志的 `精灵=` 字段判断级别（builtin/procedural/none）；
③ 论道/双修/邀约时面板朝球缩、结束长回，时机仍准；
④ 三件套（字越框/打不了字/按键漏给游戏）不复发。
任何一项不对，把截图 + `Latest.log` 里 `[ui] 玉佩悬浮球已建` 那一行发我，日志已带精灵来源与球位，可一眼定位。

---

## 二次定位（13:30，上一轮根因判断被真机推翻）

**上一轮改错了方向**。新 DLL（`4f861bf5…`）的建球诊断日志直接给出真因：

```
[13:26:49.870] [ui] 玉佩悬浮球已建（精灵=procedural，兜底=实心玉块），球位画布坐标=1220,115 scale=1.00
```

- 正确球位应是 **(740, 72)**：`referenceResolution=1600×900`，x=1600/2−18−42=740，y=900×0.08=72。
- 实际 **(1220, 115)**：1220=2560/2−60、115=1440×0.08 → 建球时 `canvas.GetComponent<RectTransform>().rect`
  读到的是**屏幕像素 2560×1440**，而 UI 的 anchoredPosition 坐标系是 **1600×900 设计坐标**。
- 换算：球中心屏幕 x = 1280 + 1220×1.6 = **3232**，屏幕宽才 2560 → **整颗球在屏幕右侧之外**。
- 我上一轮把几何日志"面板左上角=2399"误读成"球位正确"——反算 2399 恰对应球位 1220 出屏
  （1280+1220×1.6−832≈2400）。那是**出屏证据**，被我读反了。这是本轮最该记的教训：
  **诊断数字必须正反各算一遍再下结论，不能顺着自己已有的假设找支持。**

**真正病根**：`BuildBall` 用运行时 `canvas.rect` 算球位，而这一帧 CanvasScaler 可能尚未把 rect
缩放到 referenceResolution——时序不稳定：22:3x 那局恰好读到 1600（球位 740），13:26 这局读到 2560（球位 1220 出屏）。
同一处隐患还在 `ClampBall`/`ClampBallY`/拖动吸附（都读 canvas.rect）与 `ScreenToCanvas`（用 cr.width/res.x 比例）。

**正确修法**：球位与坐标换算全部改用**固定设计坐标系**，不再依赖运行时 rect 的时序值：
- 新增 `DesignW=1600f, DesignH=900f`（与 `CanvasScaler.referenceResolution` 一致，加测试钉住）；
- `BuildBall` 默认球位、`ClampBall`、`ClampBallY`、拖动吸附一律用 DesignW/DesignH；
- `ScreenToCanvas` 改用 `_canvas.scaleFactor`（CanvasScaler 真实算出的缩放）反算，不再用 cr/screen 比例。
- 上一轮的兜底玉块/内置圆精灵/深墨字**保留**（本轮问题与它们无关，且能防另一种"透明球"）。

**查证业界做法（用户要求"多看看其他游戏/应用怎么做"，13:3x）**：
- Unity 官方论坛高赞贴《Keep OnDrag UI Panel within Screen Bounds Completely》
  （https://forum.unity.com/threads/883419/、discussions.unity.com/threads/883419/3）：
  边界钳制用 `CanvasScaler.referenceResolution.x/y / 2`，**不用** `canvas.rect`：
  `halfWidth = referenceResolution.x/2; x = Clamp(x, -halfWidth+size/2, halfWidth-size/2)`。
- Unity 官方文档《Designing UI for Multiple Resolutions》+《CanvasScaler》：
  Scale With Screen Size 模式下坐标以 referenceResolution 为基准，缩放由 CanvasScaler 负责；
  `canvas.rect` 在布局未更新时可能仍是屏幕像素，正是本轮踩的时序坑。
- 另一路"锚点贴边"（`anchorMin=anchorMax=(1,0.5)`）虽更省事，但**不适用**：
  面板收起要缩到球位、展开从球长回，两者必须共用中心锚点坐标系，改球锚点会让展开插值错位。
- 坐标换算（ScreenToCanvas）用 `canvas.scaleFactor` 反算，不混用屏幕像素/设计坐标。

**验证 / 投放回执（13:3x）**：
- `dotnet build` **0 错误**；球/面板/关窗测试单跑 **29 passed 全绿**；球契约含新增出屏回归 **23 条**。
- 全量 `614 passed / 1 failed`——唯一红是 `test_action_outcome_contract.py::test_failure_note_forbids_speaking_for_the_player`，
  该文件 `stat` = 13:33:28（提示词线正在编辑的中间态），与本次 C# UI 改动无关，已在 `协作交接.md` §二 登记 **P-08**，未顺手改。
- 变异三连红后均还原：① 球位改回出屏值 1220 → 1 failed；② ClampBall 改回读 canvas.rect → 1 failed；
  ③ ScreenToCanvas 改回 rect 比例 → 1 failed。还原后 `grep MUTANT`=0、构建 0 错。
- 投放（13:3x，先确认 guigubahuang/AIWordBrain 进程均 0）：`python scripts/dev/deploy.py` 双构建双投：
  - `Mods\AIWordBridge.dll` = **`1202d56aa619dc2eeaa00d9b675136b8`**（游戏 MelonLoader 实际加载）
  - 官方包 `MOD_DngScv.dll` = **`33544247db280fa2fadbc36525d662ee`**
  - 产物级核对：新日志"球位画布坐标"UTF-16 命中、DesignW/scaleFactor 符号在。
- 大脑、判定层、提示词一个字没碰。

**待真机验**：重开游戏看右侧球位日志应回到 `740,72`（不再 1220,115），球出现在右边缘；
若仍是 1220 说明加载了旧 DLL（查 md5 是否 `1202d56a…`）；论道缩放与时机、三件套照旧复核。
