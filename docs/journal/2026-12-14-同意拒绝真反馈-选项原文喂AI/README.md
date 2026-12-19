# 2026-12-14 · 功能盒同意/拒绝真反馈：捕获选项原文喂 AI

## 用户诉求（两张 agent_loop 参照图）
- 图1：游戏行动面板弹出时，聊天界面半透明留在后面不消失（本轮**不做**，排下一轮试轻量方案）。
- 图2：论道后 NPC 照真实结果说话——"来，你与我论道一场"（同意）/ "不巧，这个月你身上事忙…"（拒绝）。

## 两个质疑推翻了我的旧结论（关键，别走回头路）
1. **"同样是 AI，模仿人聊天答应/拒绝你肯定做得很好，为什么游戏里的做不到？"**
   → 对。不是 AI 能力问题，是**没把'玩家选了什么'喂给它**。
   旧做法让 C# 读 `isComplete`/`isInviteComplete` 字段猜结论（来源项目踩过把接受误判成拒绝），
   是让程序做语义判断，错。新做法：**捕获玩家实际点的选项原文，原样喂 AI，AI 自己演绎**。
2. **"面板不消失肯定有人解决过，提更好的想法"** → 旧结论"Overlay 做不到常驻"下太早：
   翻车真因是 `CanvasGroup` 降 alpha 却留交互开关导致 EventSystem 抖，非 Overlay 天生不行。
   AI_word 已有 `PointerOnPanel`/`UpdateGate`/`FocusGuard` 门控基础，轻量方案下轮真机试。

## 做法
程序只采集、不下结论：
- **Cecil 先探测**（游戏程序集）：`UIDramaBase.ClickOption(ConfDramaOptionsItem)` prefix、
  `ConfDramaOptionsItem.text`（选项原文）/`id` 都在——与来源项目 `BattleFlowClickHook` 同一挂点，真机验证过。
- **C# 新增**：
  - `csharp/GameAdapter/DramaOptionCapture.cs`：按名反射挂 `ClickOption` prefix，读 `text`，恒放行、全程 try，
    装不上只日志退回场面话。Boot 时装（`Runtime.cs` 逐个 try）。
  - `csharp/GameAdapter/ChoiceBuffer.cs`（纯逻辑，harness 可测）：Arm/Take 严格配对——动作启动 Arm 清残留，
    结束时 Take 取走即清空（幂等），未武装的点击全丢弃（平时点剧情不污染），相邻重复去重。
  - `NativeActionExecutor`：TryStart 成功点 `Buffer.Arm()`；`ReadOutcome` 把选项塞进 `outcome["player_choice"]`
    （Tick/Watcher 两条结束路径都调它，Take 幂等保证只上报一次）。
- **Python `brain/view/session.py`**：`EV_NATIVE_ACTION_END` 把 `player_choice` 当第一等事实原样拼进合成话
  （"你针对论道当着对方的面选了：「没兴趣」。对方会照这个结果回应你。"），删掉旧的"自己拿捏/别照搬数值"
  自我设限措辞。其余客观数值作背景附上。经历记录保持中性（`玩家来找我论道`），不污染长期记忆。

## 验证
- 全量 pytest **399 passed**（排除过时的 hotkey 契约）；C# 构建 0 错误；harness **49 项全过**（新增 6 项 ChoiceBuffer）。
- **变异全红**：C# 三项（Note 无守卫 / Arm 不清残留 / 去相邻去重）+ Python 一项（不读 player_choice）分别逼红，还原全绿。
- 测试文件 `tests/test_native_action_outcome.py` 更新：删旧"别照搬数值"断言，新增"选项原文原样透传/同意拒绝两种都透传/无自我设限措辞"。

## 投放（两步，md5 全一致）
- 大脑 exe `5f8510a680d7c686649fcebb878b368b`（三处一致）；DLL `929457430e2ad8bdc41b49082f79851a`（两处一致）；
  清单 `4c8b286753504bb5c9835cd8ee991483` 未变免重导。
- 打包前游戏/大脑进程均退出；源码稳定（本线 15:18-15:21，无更晚并行改动）。

## 真机待验
- 点论道/双修，游戏面板里选"一同论道"或"没兴趣"→ 日志出现
  `玩家点的选项原文 = "..."` → NPC 收尾说出贴切的话（同意/拒绝分明），不再是场面话。
- 面板常驻：本轮未改，仍是"点动作收起、结束弹回"。下一轮试轻量方案。

## 遗留
- `test_hotkey_contract.py` 过时契约（光标线 `Painter.Toggle` 改后未同步）仍是 full pytest 唯一红，未擅改他人文件。
- `Mods/AIWordBridge.dll` 那条 MelonLoader 通道未碰，双层面板删它即可。
