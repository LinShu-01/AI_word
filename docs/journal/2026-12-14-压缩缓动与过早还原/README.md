# 2026-12-14 压缩常驻返修：缓动缩放 + 不再 20 秒提前弹回

## 用户诉求（原话要点 + 证据）
- 「我点了论道之后，界面一下就变了模型，没有丝滑流畅快速的缩变过程，甚至还有重叠」
- 「其次，我之后没有操作，等了一会，界面又刷的一下变了回来」
- 附两张真机截图（压缩瞬间聊天内容溢出压住论道窗；弹回后全尺寸聊天窗）和一段 QQ 窗口缩小/放大参考视频。
- 视频逐帧工具在本机不可用（无 ffprobe），按用户描述与截图对照实现连续缓动。

## 上一版为什么错（有代码出处，不是猜）
1. `Painter.EnterCompact()` 把 `_panel.sizeDelta` 从 1040×660 一帧改成 380×300，并同时切 `anchorMin/Max/pivot`。
   - 子控件（侧栏、消息流、输入框）是按 `PanelW/PanelH` 的固定坐标建的，**父面板缩小不会重排子控件** ⇒ 文字/气泡伸到父矩形外，压在中央论道窗上 —— 截图里的“重叠”。
   - 锚点/枢轴同帧跳变 ⇒ 视觉上是“刷的一下变模样”，没有位移/缩放过程。
2. `Painter.Tick()` 看门狗：`if (_inCompact && !NativeActionExecutor.IsBusy) ExitCompact(...)`；
   而 `NativeActionExecutor.IsBusy` 是 `_pendStart + 20.0f` 硬过期，跟动作有没有真结束无关。
   - 玩家在论道剧情里没操作，20 秒后就被强制还原 —— 用户说的“等了一会又刷的一下变了回来”。
   - Executor 自己的 `EndDecision` 已有 90s 硬保底，Painter 这层 20s 看门狗既过早又重复。

## 交互状态机（先定稿再写码，AGENTS §一.2）
```
           EnterCompact(label)                     End callback / F7 / reject
   FULL ────────────────────────► COMPACT ◄──────────────────────────────────┐
    ▲                                │                                       │
    │        AnimateCompact():       │  _inCompact = false                   │
    └────────────────────────────────┴───────────────────────────────────────-┘
             _compactVisual → 1（缩） / → 0（放），0.18s ease-out
```
- `_inCompact` = **逻辑目标**（true=第三层占用中，输入让位给游戏）；`_compactVisual` = **当前视觉插值**（0 全尺寸 / 1 角落小窗）。
- 全程 `SetActive(true)`：`_open` 不因动作变化；F7 在压缩态只切回全尺寸，不是“重新唤出”。
- 输入：压缩一开始就不抢焦点（`UpdateGate(_open && !_inCompact)` + `TryHoldFocus` 早退），不等动画播完。
- 不变量：不碰 `CanvasGroup.alpha` / `interactable` / `blocksRaycasts`；不切锚点与 pivot；只动 `localScale` 和 `anchoredPosition`。

## 本轮方案
1. `Painter` 用 `_panel.localScale` 等比缩到 `CompactScale`，并把中心点插值到“父面板左上角贴屏幕左上 14px”的锚点坐标；
   子控件留在 1040×660 的原始坐标系里，随父级一起缩 ⇒ **不会溢出重叠**。
2. `AnimateCompact()` 每帧用 `Time.unscaledDeltaTime / 0.18f` 推进，ease-out cubic；到达端点打一行日志，中途不重建 UI。
3. `ExitCompact()` 只翻目标位；动画由 Tick 统一跑，结束回调/F7/被拒/看门狗共用同一出口。
4. `NativeActionExecutor.IsBusy` 改为“动作登记还在” (`_pendCb != null`)，删 20s 硬过期；
   真结束后由钩子清登记，钩子丢了仍由 Executor 的 90s `EndDecision` 兜底，不会永久卡小窗。
5. `Restyle()` 在压缩态重建面板时，先记录目标再直接落到压缩位（不播一次多余动画），避免重建瞬间先全尺寸闪一下。

## 测试口径
- `tests/test_panel_persist.py` 反转旧断言：
  - 压缩只改 `localScale/anchoredPosition`，不切锚点/pivot，不碰交互开关；
  - 有缓动字段与逐帧推进，不是一帧跳变；
  - 看门狗跟“登记状态”走，`NativeActionExecutor.IsBusy` 里没有 `20.0` 硬过期；
  - 结束/F7/被拒三条路都经 `ExitCompact`。
- 变异校验（改回 sizeDelta 直跳 / 把 20s 过期放回）必须让测试变红，再还原。

## 实测结果（2026-12-14 18:5x 收工前）
- `dotnet build csharp/AIWord.csproj -c Release`：0 错误（3 条既存警告，与本次无关）。
- `python -m pytest tests/test_panel_persist.py -q`：**9 passed**。
- `python -m pytest -q`：**435 passed**（其它线同期改动已包含在内）。
- `dotnet harness --selftest`：**49 项检查 0 失败**。
- 变异校验两连红、已还原：
  ① `IsBusy` 放回 20s 硬过期 → `test_executor_busy_has_no_20s_hard_expiry` 红；
  ② `ApplyCompactVisual` 的 `Vector3.Lerp` 改成直跳 → `test_compact_is_eased_and_geometry_is_reversible` 红。

## 没验证的 / 需要真机
- QQ 视频没逐帧解析（本机没有 ffprobe/ffmpeg，命令被环境拦下），只按用户描述的“连续缩小放大”定手感；
  0.18s 快慢、缩到多大要真机看。
- 19:0x 用户确认关游戏后已跑 `python scripts/dev/deploy.py` 双投：
  `Mods\AIWordBridge.dll` `6c73af64…` → **`159a8ea36ea0bc6ac48677d7c64ba7af`**；
  官方包 `MOD_DngScv.dll` `fb40964b…` → **`de06f6dcd6ccbec64877b3773e6e518e`**；大脑 exe `b842187f…` 未动。
  独立复核新日志文案以 UTF-16 编进两份 DLL。真机手感仍待验：
  ① 论道发起时聊天连续缩到角落、不压中央窗；② 玩家不操作 20/30 秒不再突然弹回；
  ③ 真结束/选完选项后才缓动还原；④ F7 手动还原仍可用；⑤ 光标闪/打不了字/按键漏给游戏三件套不复发。

## 19:09 回归：F7 唤不出面板（已修，待重投）
- 真机反馈「我面板唤不出来了」。读码定位：`AnimateCompact()` 静止态也每帧 `ApplyCompactVisual()`，
  全新面板从没压缩过 ⇒ `_normalScale/_normalSize/_normalPos` 全是默认 0 ⇒ `localScale` 被写成 `Vector3.zero`，面板不可见也点不到。
- 修：加 `_geometryKnown` 门闩，`RememberNormalGeometry()` 才置真；`ApplyCompactVisual()` 与静止态重算都过门闩。
- 契约 +1（`test_virgin_panel_never_gets_zero_scale`，共 10 条）；变异去掉门闩必红，已还原。
- 构建 0 错；全量 **435 passed**；harness 49 项此前已过。
- **19:2x 已重投**：用户关游戏后跑 `deploy.py`，`Mods\AIWordBridge.dll`
  `159a8ea3…` → **`4d40eca4e75fb6825996fc2304e0d629`**；官方包
  `de06f6dc…` → **`14a563813e7634a675debc0fcfc22adb`**。两份均含 `_geometryKnown` 字段。
  大脑是商汤 19:0x 的 `2e0df00f…`，本轮未碰。真机五项待验（见上节）。

## 19:4x–19:5x 结束时机返修：CloseUIEnd 才是“剧情真完了”
### 用户原话与日志
- 「行动结束为什么没有立马扩大回来？我重新按下热键才回来」——论道。
- 「双修、邀约行动完了之后都会自动扩大回来，但是双修是对话和动画没有完就自动扩大回来了」。
- `MelonLoader\Latest.log`：19:38/19:44 两次论道都打了「已挂 DiscoveryEnd」但零回报，19:44:47 是 F7 手动还原；
  19:40 双修 1.8s 走 OnEnd，`isComplete=False/isTrainsComplete=False`。
- Cpp2IL 原版 `UnitActionRoleDiscovery.DiscoveryEnd()` 是 `ret` 空壳 ⇒ 之前的“真结束钩子”根本没用。

### 方案（不用定时器拍脑袋）
- 游戏关窗契约：`CloseUI → 动画 → CloseUIEnd → 摘登记`（PLATFORM_NOTES §241）；
  `EGameTypeData.CloseUIEnd.uiType.uiName` 可取窗名，`UIType` 剧情窗一族叫 `Drama*`。
- 新增 `DramaCloseWatcher`：订阅 `CloseUIEnd`，`uiName` 含 Drama 才认；逻辑结束只记账，面板还原等这个事件。
  保底：逻辑结束后 25s / 动作启动后 100s；F7 仍可手动还原。
- 论道逻辑回报若缺席，关窗时由 watcher 调 executor 的 `once` 补发一次，大脑也能及时收到结束帧。
- 双修逻辑结束照旧让 NPC 开口（本次不改大脑时序），但面板不再跟着 OnEnd 弹回。

### 验证与投放
- 主工程 0 错；相关 14 条契约通过；全量 **593 passed**；
  变异两连红（去掉 `CompactNeeded` / 去掉 CloseUIEnd 订阅）后还原；harness 49 项此前已过。
- 19:5x 关游戏后 `deploy.py` 双投：`Mods` `4d40eca4…` → **`10596c116e0fa9399bcef51a19b58deb`**，
  官方包 `14a56381…` → **`9d433af275c84cb51bdda4e5a44e9796`**；两份 221184 B，含新符号。
- **没验的**：`CloseUIEnd` 在真机是否真按预期发、 Drama 窗名实际值（日志会打 `uiName`）、
  25s/100s 保底是否会被玩家撞见；这些都要下一局真机看。

## 20:3x 关窗判定再返修：uiName 真机恒空，改看剧情窗对象
### 上一版的错
- 真机 20:25–20:32 日志：每个行动都来多组 `CloseUIEnd`，但 **`uiName=""` 一次都没变过**。
  我按 `IndexOf("Drama")` 过滤，等于把全部关窗事件丢掉 → 面板只能等 25s 逻辑保底。
- 用户原话：「现在任何行动结束后，画面不会扩大回来」；截图里世界地图早已恢复，聊天仍缩在左上。
  日志 20:32:39 是玩家自己按 F7 才还原的。

### 新判据
- `UITypeBase.uiName` 在 Cecil 里确实是属性，但真机反射读出来恒空，不再当判据；
  `CloseUIEnd` 保留订阅只作旁证日志（仍打 uiName，方便以后取证）。
- 每 0.2s 查 `UnityEngine.Object.FindObjectsOfType<UIDramaBase>()` 里 `activeInHierarchy` 的实例：
  **先看到窗出现（`_seenVisible`），窗消失才还原**。武装后 2s 宽限，防 `CreateAction` 异步开窗误判。
- `UIBase : MonoBehaviour` 已用 Cecil 确认，泛型检测可用；25s/100s 两条保底不变。

### 验证 / 待真机
- 构建 0 错、相关 16 条通过、harness 49 项 0 失败、全量 **595 passed**。
- 变异两连红：换掉检测类型 / 在事件回调里直接 `Close(name)`，均已还原。
- **已投放（20:5x）**：商汤 20:50 关游戏后跑的 `deploy.py` 与源码同源，
  `Mods`=`8da519e1…`（222208 B）、官方包=`10018dc3…`；我又跑一遍确认 md5 旧=新、无双通道漂移。
  产物级核对：两份 DLL 均含 `_seenVisible`/`FindObjectsOfType`/`UIDramaBase`，源码里 49 条中文文案有 17 条命中字节
  （含 `剧情窗已消失`/`场景里有 `/`旁证不判还原`）。大脑 `65c1e5e4…` 未碰。
- **真机待验**：看日志是否出现 `[drama] 场景里有 N 个可见剧情窗` 与 `剧情窗已关（剧情窗已消失）`；
  若只有保底日志，说明场景检测没找到对象，下一轮要把检测降到更底层的 UIBase/GameObject。

## 21:0x 还原太早返修：行动是两段 UI，结果确认框还没关
### 用户原话与截图
- 「论道快成功了，只是我还没有点击确认就扩大回来了」「双修动画都还没有过就扩大回来了」
  「邀约刚对完话，还没有点确认，确认之后的流程还没有走，画面就回来了」。
- 截图：屏幕中央带"确定"按钮的结果框（"对方拒绝了你的请求！"），聊天全尺寸盖在上面。
- 日志：20:56:53 / 20:58:19 / 21:00:39 三次均 `剧情窗已关（剧情窗已消失）` 后 2–3s 就还原。

### 根因
- 行动是**两段 UI**：① `UIDramaBase` 剧情对话；② 关掉后另弹的结果/确认框（Cecil 查 `UIType`
  有 `CheckPopup`/`CheckPopup1`/`CheckPopupTip`，但 `CloseUIEnd.uiName` 真机恒空，确认不了具体窗）。
- 上一版只盯第①段，窗一消失就还原，抢在第②段结果框前 —— 这正是最初"双修动画没完就扩大"的同一个病根。

### 方案（不猜窗名，用差分）
- 武装时记 `g.ui.allUI` 开窗基线（InputGateProbe.OpenNames 现成接口）。
- 剧情窗消失后：若相对基线**有新窗**（结果框等）→继续缩，并打一条带窗名的日志供取证；
  新窗全关→还原；若 2.5s 内没冒出任何新窗（无结果阶段）→直接还原（放宽自 0.6s，防结果框晚弹被抢跑）。25s/100s 保底不变。
- 排除基线里的常驻窗和名字含 AIWord 的自家窗，避免把聊天面板自己算进去。

### 验证 / 投放
- 构建 0 错；相关 17 条通过；全量 **596 passed**；变异两连红后还原。
- **21:19 已投放**：用户授权直接结束游戏（pid 23972），`deploy.py` 双构建 0 错双投成功。
  `Mods`=`aa51d636…`（224256 B）、官方包=`ccff5386…`（同源）。产物级核对：两份都含
  `_seenExtraUi`/`ExtraUiSinceBaseline`/`ResultBoxGrace`/`_dramaGoneAt`/`_uiBaseline`/`OpenNames`，
  中文文案命中 21 条（含 `剧情对话已关，但结果/确认窗还开着`、`剧情窗与结果确认窗都已关`、
  `剧情窗已消失且无结果确认窗`）。大脑 `65c1e5e4…`（商汤线）未碰。
- 真机重点：结果框出来时聊天是否保持缩着、点完确定是否自动还原；
  日志 `剧情对话已关，但结果/确认窗还开着（…）` 里的**窗名要抄回来**，供下一轮做白名单精修。

