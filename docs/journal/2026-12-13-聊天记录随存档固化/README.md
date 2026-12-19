# 聊天记录随存档固化 / 读档回滚（两阶段提交）

## 需求原话（2026-12-13 21:4x）

> 聊天记录会一直在。假如我现在和 NPC 聊天，然后没有保存就退出来了，进入存档之后发现什么都回退了，
> 但聊天记录还有——不合理。只有保存之后，聊天记录才会在下次及以后看到，没保存就退出应该没有。

用户拍板：**自动存档也算保存**（跟游戏状态口径一致）。

## 根因（查证结论，勿再翻）

- 每句话经 `DialogueAgent._save` → `hub._persist` → `chat_store.append_message` **当场 commit**（旧 `chat_store.py`）；
  后来 `close()` 也不回滚，进程退出 SQLite 里照样留着。
- 换档检测只看玩家 unitID（`session._maybe_reset_world`）：**同一存档退出再进 unitID 不变 → 不清 → 草稿被当历史回放**。
- AI_word C# 侧原本没有任何 `SaveData` / `IntoWorld` 钩子；大脑根本不知道游戏存没存。
- 来源项目 agent_loop 已解决同问题：`g.events.On(EGameType.SaveData/IntoWorld)` → 发 `save_happened`/`load_happened`，
  Python 侧 `flush_all`（存档固化）/ `discard_all`（读档丢弃）。同游戏同版本，实机跑过 —— 照搬语义，不发明新机制。

## 设计：用 SQLite 自己的事务当"草稿层"

- `ChatStore` 去掉每条写入后的 `commit()`；事务从第一条写入就开着（sqlite3 默认 deferred）。
  - **同一连接读得到草稿** → 玩家聊完立刻能翻（微信体验不变）。
  - **别的连接 / 进程读不到** → 没存档就退出 = 磁盘上没发生过（正是用户要的）。
- 新增 `checkpoint()` = `commit()`（存档固化），`discard()` = `rollback()`（读档丢弃）；`close()` 先 rollback。
- `save_happened` → checkpoint；`load_happened` → discard + `hub.reset()` + 清 transcript/contacts。
- 读档帧带 `world`：非空且与现绑不同 → `bind_world` 换档；空 → 只丢草稿不换绑（进世界那一刻 unitID 常还没就绪）。
- 存档帧**不换绑**（存档不是"世界换了"的证据；同 agent_loop 的 fail-safe 口径）。
- 经历（events）、会话名/关系、压缩摘要走同一个事务，与聊天同寿命；分类/模型/提示词是玩家配置，不随存档回滚。

## 帧协议（protocol.py / C# Protocol.cs 两侧同形状）

| 帧 | 方向 | 字段 |
|---|---|---|
| `save_happened` | C# → brain | world（玩家 unitID，读不到空串） |
| `load_happened` | C# → brain | world（同上） |

C# `SaveHook.cs`：`g.events.On(EGameType.SaveData, ...)` / `EGameType.IntoWorld`，各自 try、装不上只留日志；
`Runtime.Boot` 里装、`Shutdown` 里撤。断连时存档事件会丢一次 → 日志留痕（下次存档一并带上）。

## 测试 / 验证

- 新增 `tests/test_save_scoped_chat.py` 8 条：草稿同连接可见/磁盘不可见、close 丢弃、checkpoint 固化、
  discard 回到存档点、save/load 事件接线、view 清屏、无库留日志、经历同寿命。全量 **382 passed**。
- 变异校验三轮，全部红：① checkpoint 不 commit（4 红）② discard 不 rollback（2 红）③ hub 不路由（4 红）；复原后 8 绿。
- C#：`dotnet build csharp/AIWord.csproj` 0 错误（2 个既有 CS0649 警告）；harness `--selftest` 31 项全过，
  含 4 条新帧形状检查。Cecil 核过 `g.events.On(String, Action<ETypeData>, Int32, Boolean)` 与
  `EGameType.SaveData/IntoWorld` 是字符串属性（非枚举）——照 agent_loop 用隐式转 Il2Cpp delegate 才编译过。

## 旧测试适配

- `test_switch_world_restores_contacts` 原来 close 后期望数据还在；新语义 close=丢弃，补一行 `checkpoint()` 表示"这档存过"。

## 投放回执（2026-12-14）

用户关游戏、商汤收工后完成两步投放：

- `pack_brain.py` → `pack_mod.py`（大脑改了必须先重打 exe，否则包里是旧大脑）。
- 大脑 exe 三处一致 `d8c327ec…`；DLL 两处一致 `e046576e…`；清单 `4c8b2867…` 未变、免重导；四名对齐 `Mod_DngScv`。
- 投放前复核：386 passed、C# 0 错误 0 警告、harness 31 项全过。
- `Mods/AIWordBridge.dll` 那条通道未动（仍在）；两层面板时删它或 `--remove-melon-copy` 重跑。

## 没验的（诚实列出）

- **真机未验**：看不到游戏内实际 SaveData/IntoWorld 触发时序；断连时丢一次存档事件的实际影响；
  三档连续切换 + 读档回旧档的完整回放。
- 自动存档频繁的游戏里，草稿窗口可能很短（几次自动存档就把对话固化了）——这是用户选的口径，不是 bug。

## 日志锚点

`[save] 存档/进世界事件 → 大脑 已送达`、`[hub] 存档钩子：已随游戏存档保存 N 项写入`、
`[hub] 读档钩子：已回到存档时刻，没存的对话已丢弃 N 项写入`、`[view] 读档撤掉 N 条气泡`。
