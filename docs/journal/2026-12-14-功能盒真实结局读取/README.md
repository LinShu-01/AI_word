# 功能盒 · 读真实结局（Trae 原生动作线续作）

> 用户指派：「接受 trce（Trae）的工作，继续完善功能盒」→ 选定方向 = **读真实结局**。
> 让论道/切磋/双修/邀约结束后，NPC 收尾能说游戏判定的真结果，而不是只说「（论道结束了）」。

## 现状与根因

Trae 已打通整条链路：点论道 → C# 真启动游戏面板 → 结束回调 → NPC 收尾。
但结束帧 `native_action_end` 只带 `ok`（= 引擎受理，不是胜负/答应），
大脑只能合成一句中性的「（论道结束了）」——NPC 不知道游戏判定到底怎样，收尾全是场面话。

## 探测（Cecil 实跑游戏程序集，不裸猜）

四个动作实例都有客观结果字段：

| 动作 | 类 | 可读字段 |
|---|---|---|
| 论道 | `UnitActionRoleDiscovery` | `isDiscoveryComplete` / `addIntim`(好感) / `addAbilityExp`(经验) / `isAward` / `discoveryEffect` |
| 双修 | `UnitActionRoleTrains` | `isTrainsComplete` / `customAddIntim` / `trainsEffect` |
| 切磋 | `UnitActionRoleDrill` | `isDrillComplete` / `unitHMS`/`toUnitHMS`(Il2Cpp 数组) / `costEnergy` |
| 邀约 | `UnitActionRoleInvite` | `isInviteComplete` / `forceAgree` / `isNPCReduceIntim` |

## 核心口径：只读事实，不下结论

来源项目 agent_loop 的真机血泪：`isInviteComplete` 曾把"接受"误判成"拒绝"，
`isDrillComplete` 语义没有真机样本（切磋结局最终靠"玩家选的选项"捕获，不是读字段）。

所以本轮**绝不**把字段翻译成"你赢了/他答应了"，而是：
- C# 把客观字段原样塞进帧的 `outcome`（布尔 + 整数），打一行探测日志 `结局客观字段（论道）= ...`；
- 大脑把 outcome 忠实转述成中文事实（"好感变动+30、论道完成标记是"），并明确附一句
  "这些只是数值，具体谁占上风、对方什么态度，你自己拿捏，别照搬数值"；
- 经历记录保持中性（仍记"玩家来找我论道"，不记胜负）。
- 语义校准留给真机：看一行探测日志，确认哪个字段对应哪种结局，再决定是否升级成判据。

血量 `unitHMS` 是 Il2CppStructArray，读取复杂且语义（血量）≠ 胜负，**本轮不读**，只用标量字段。

## 改了哪些文件

| 文件 | 改动 |
|---|---|
| `csharp/GameAdapter/NativeActionExecutor.cs` | 新增 `ReadOutcome()` 反射读客观字段；结束时（清 role 前）抓取；回调签名加 outcome；记 `_pendActionKey` |
| `csharp/GameAdapter/NativeActionWatcher.cs` | 回调加 outcome 参数 + `readOutcome` provider（钩子路径也能读） |
| `csharp/ui/Painter.cs` | 回调 lambda 收 outcome 并传给 Protocol.NativeActionEnd |
| `csharp/bridge/Protocol.cs` | `NativeActionEnd` 加可选 `outcome` 字典参数（有内容才写键，向后兼容） |
| `brain/transport/protocol.py` | `native_action_end` 加可选 `outcome` 参数 + `Optional` 导入 |
| `brain/view/session.py` | `EV_NATIVE_ACTION_END` 分支把 outcome 拼进合成话；新增 `_describe_outcome()` 白名单转述 |
| `csharp/tests/harness/Program.cs` | +7 项帧形状检查（outcome 嵌套对象往返） |
| `tests/test_native_action_outcome.py` | 新增 8 条契约测试 |

## 怎么验的

- 新测试 8 条全绿；**变异三轮全红**：① protocol 不写 outcome → 4 failed；
  ② session 不转述 → 3 failed；③ describe_outcome 不过滤未知键 → 1 failed；还原后 8 passed。
- 全量 pytest（排除一条与本轮无关的过时契约，见下）：**392 passed**。
- C# `dotnet build` 0 错误（5 个既有死代码警告）；harness `--selftest` **38 项全过**（原 31 + 新 7）。

## 一个与本轮无关的既有失败

`tests/test_hotkey_contract.py::test_opening_arms_typing_and_closing_returns_the_keys`
断言 `Toggle()` 打开时 `_wantType = _field != null;`（旧行为"打开就自动抢焦点"），
但光标线已把 `Toggle()` 改成 `_wantType = false;`（修光标闪烁，点输入框才抢焦点）。
本轮改 Painter.cs 只在 655/672/673 行的回调 lambda，没碰 227 行的 Toggle()，
故此失败是光标线遗留的过时测试。已记交接单，**未擅自改他人名下文件**。

## 投放回执（2026-12-14 12:59）

- 用户关游戏、进程确认全退后，两步打包 `pack_brain.py → pack_mod.py` 完成。
- md5 全一致：大脑 exe `0d249f19…`（三处）、DLL `539316a5…`（两处）、清单 `4c8b2867…` 未变免重导。
- 投放前复核：全量（排除 hotkey 过时契约）392 passed、C# 0 错误、harness 38 项全过。
- `Mods/AIWordBridge.dll` 另一条 MelonLoader 通道未碰；双层面板时删它或 `--remove-melon-copy`。

## 真机待验（投放后）

- 点论道 → 结束后日志出现 `结局客观字段（lundao）= isComplete=..., isDiscoveryComplete=..., intim=...`；
- NPC 收尾话里带真实数值转述，且不把数值照搬成"你赢了/他答应了"；
- 被拒路径仍说"没能开始"；换档/读档语义不受影响（本轮没动存档逻辑）。

## 没做的

- `unitHMS`/`toUnitHMS` 血量数组不读（Il2CppStructArray，语义≠胜负，待真机确认需要再接）。
- 不把任何字段升级成"接受/拒绝"判据——那需要真机样本校准，本轮只铺数据通道。
