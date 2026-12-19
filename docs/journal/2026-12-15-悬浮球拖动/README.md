# 2026-12-15 悬浮球拖动（拖不动 + 缩放必须来自/朝向球）

## 需求（用户 14:32）

1. 小球要能被鼠标拖动（现状拖不动）。
2. **缩放方向约束**：面板放大/缩小必须以球为中心——从球的位置长出来、朝球的位置缩回去。
   拖到新位置后，缩放的锚点也要跟着到新位置，不能仍用旧位置。
3. 若做不到，继续查其他游戏怎么做的。

## 业界查证（Unity 官方论坛 / UGUI 拖拽帖，14:32）

- **命中**：`RectTransformUtility.RectangleContainsScreenPoint(rect, screenPoint, camera)`——引擎按 rect 世界四角判断，
  Overlay 下 camera 传 null。比手写 GetWorldCorners 包围盒更准（旋转/缩放/pivot 都对）。
- **坐标换算**：`RectTransformUtility.ScreenPointToLocalPointInRectangle(canvasRect, screenPoint, null, out local)`
  一步得到画布局部坐标，Overlay 下 local 即 anchoredPosition 坐标系。省掉手算 scaleFactor/半宽。
- **拖动偏移**：按下时记 `offset = rect.anchoredPosition - local`，拖动时 `anchoredPosition = local + offset`，
  这样 grabbing 点不会跳到球心（避免"一按球就跳"）。
- **约束**：用 `referenceResolution/2` + 球半径钳制（已有 ClampBall，沿用）。

## 拖不动的根因分析（待真机日志确认）

日志 14:30:13 面板收起后近两分钟无任何"点玉佩球/球吸附"记录 → ProbeBall 未触发或 BallHit 恒 false。
可疑点：
- `BallHit` 手写 `GetWorldCorners` 包围盒 + 固定 pad=10，球缩到 42px 后屏幕命中区仅约 67px，
  且 corners 在 scale 变化/重建时序下可能不是屏幕坐标。
- 展开态球 scale=0 时 corners 重合在球心，点面板中心会误命中（反向 bug）。
- `ScreenToCanvas` 手算 `mouse/sf - DesignW/2` 依赖 sf 稳定；引擎 API 更可靠。

## 状态机定稿（先定稿再写码）

- 命中：`RectangleContainsScreenPoint(_ballRect, mouse, null)`；仅在球足够大（fold>0.5）时响应。
- 拖动：按下记 offset（引擎换算），拖动中 `anchoredPosition=local+offset` 并即时写 `_ballPos`，
  每帧 ApplyVisual 读同一个 `_ballPos` → 缩放锚点自动跟着球，满足"来自/朝向球"。
- 抬起：位移<阈值=点击展开；否则吸附最近边缘；缩放锚点用吸附后的最终位置。
- 面板缩放：`ApplyVisual` 保持 `Lerp(_normalPos,_ballPos,fold)` + `Lerp(1,BallSize/PanelW,fold)`，
  以球为原点；不改 pivot（子控件是固定坐标，改 pivot 会全盘错位）。
- 不新增 MonoBehaviour/事件接口（IL2CPP 风险），仍自判鼠标。

## 地盘

`csharp/ui/Painter.cs`、`tests/test_orb_ball.py`、CHANGELOG、本 journal、`协作交接.md`。
判定层与大脑不碰。

## 验证 / 投放 / 真机结果

**业界查证落地**（用户要求"继续查其他游戏怎么做的"）：Unity 官方论坛拖拽帖的共识是
命中走 `RectTransformUtility.RectangleContainsScreenPoint`、坐标走 `ScreenPointToLocalPointInRectangle`
（Overlay camera 传 null），按下记 offset 拖动时 `anchoredPosition=local+offset`。本轮全部采用。

**改法**：
- `BallHit` → 引擎 API；展开态（fold<0.5）拒绝命中，避免点面板中心误触球。
- `ScreenToCanvas` → 引擎 API 一步换算，scaleFactor 仅兜底防 NaN。
- `ProbeBall` 按住时记 offset（含引擎换算），拖动每帧写回 `_ballPos`；加限次诊断日志：
  "点球未命中"带鼠标坐标与球框、"抓住玉佩球"、"吸附…缩放锚点已跟随"带位移——下次真机一眼定位。
- 缩放方向保持并钉死：`ApplyVisual` 用 `Lerp(_normalPos,_ballPos,fold)` + `Lerp(1,BallSize/PanelW,fold)`，
  拖动写回同一个 `_ballPos`，面板从球长出来/朝球缩回去，拖到哪锚点跟到哪。不改 pivot（子控件固定坐标会错位）。

**验证**：构建 0 错；全量 **617 passed**；球/面板契约 **24 条**全过；新增 3 条契约
（引擎 API 命中+展开拒绝、坐标引擎换算、面板缩放以球为锚）。
变异三连红后均还原：① 命中改回手算四角 → 1 failed；② 去掉展开态拒绝 → 1 failed；
③ 坐标换算改回手算 → 1 failed。还原后 MUTANT=0、构建 0 错、全量 617 passed。

**投放（14:3x，先确认 guigubahuang/AIWordBrain 进程均 0）**：`python scripts/dev/deploy.py` 双构建双投：
- `Mods\AIWordBridge.dll` = **`c0bf3d17166bc839332779b5c677ddbd`**（游戏 MelonLoader 实际加载）
- 官方包 `MOD_DngScv.dll` = **`2ed7e3e591a43c2a79bef95671edc3c4`**（同源同批）
- 产物核对：游戏目录哈希 = 构建产物哈希；`RectangleContainsScreenPoint`/`ScreenPointToLocalPointInRectangle`
  UTF-8 命中、`点球未命中`/`抓住玉佩球`/`缩放锚点已跟随` UTF-16 命中。
- 覆盖前游戏目录是 `285ef20d…`（提示词线 12-15 投的本地化探针版），本次从最新共享源码重建，两边改动都含。

**待真机验**：① 球能拖动、松手吸附边缘；② 面板从球长出/朝球缩回，拖到新位置后缩放锚点跟着到新位置；
③ 若仍拖不动，把 `Latest.log` 里 `[ui] 点球未命中`/`抓住玉佩球` 那几行发我——日志带鼠标坐标与球框，
一眼定位卡在哪。④ 判定层时机与三件套不复发。
