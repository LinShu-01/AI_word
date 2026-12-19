# 欠账修复：Launcher 自启大脑 + 换存档重置

## 需求

CHANGELOG 三条"还欠的"里，审计后两条仍真实存在（`_ensure_id` 已在
菜单与设置一期修掉并有测试钉住；流式上屏已做；ProbeClick 是发布前摘除项，本轮不动）：

1. **`Launcher.cs` 自启大脑**：现在每次进游戏要手动 `python scripts/braind.py`。
2. **换存档后 unitID 失效没做重置**：大脑常驻，换存档后左列还挂着上一档的人、
   记忆也串档（unitID 会复用）。

## 决策

### 换存档重置：身份随 npc_list 走，不加新帧

- 存档身份 = **玩家 unitID**（与旧项目同口径）。`NpcProbe.Collect` 本来就摸到
  playerUnit，改成同时输出 `worldId`；`npc_list` 帧带 `world` 字段。
  **为什么不加独立帧**：npc_list 每 15 秒就在发，复用同一条链路 = 双手侧零新状态机；
  代价是换档后最长 15 秒窗口旧人还在列上——骨架阶段可接受，日志写明。
- 大脑侧 `ViewSession` 记 `_world`：**两边都非空且不同才重置**；
  探不到身份（空串）绝不清档（宁漏一次重置，不可误删记忆——失败姿态与旧项目一致）。
- 重置范围 = hub 的 agents（含 facts/记忆）、transcript、contacts 三处；
  **提示词用户覆盖不清**（那是玩家写的东西，不是这个存档的记忆）。
- 无持久化：sessions 现在只在内存，重置 = 清内存，没有落盘文件要动。

### Launcher：配置驱动，纯核 + 接线分层

- `config.json` 新增 `brain_autostart`（默认 true）/ `brain_python`（默认 "python"）/
  `braind`（braind.py 路径，默认空 = 不自启但**打一行说清去哪配**——失败可见）。
- 探测顺序：端口通 → 跳过（"大脑已在跑"）；不通且配了路径 → `Process.Start`，
  stdout/stderr 逐行泵到 `UserData/AIWord/braind.log`；**谁生的谁埋**：
  只杀自己拉起的进程，玩家手动开的 braind 退出游戏不动它。
- 判据（该不该拉、为什么跳过）切进纯函数 `LauncherCore.Decide`，harness 可测；
  拉进程/泵日志在 `Launcher` 接线层。

## 改动清单

- C#：`GameAdapter/NpcProbe.cs`（Collect 输出 worldId）、`bridge/Protocol.cs`、
  `ui/Painter.cs`（透传）、`app/Config.cs`（三键）、`app/Launcher.cs`（新）、
  `app/Runtime.cs`（Boot/Shutdown 接线）、`tests/harness`（LauncherCore 断言）。
- Python：`transport/protocol.py`（npc_list 带 world）、`transport/hub.py`（reset）、
  `view/session.py`（换档判定 + 三处清空 + 日志）、`hands/UI/Contacts/list.py`、
  `hands/UI/transcript.py`（各加 clear）。
- 测试：`tests/test_view_session.py` 加换档组；harness 加 LauncherCore 组。

## 验证计划 / 结果

- [x] Python 定向 + 变异（两个变异都被捕获：永不重置 → 红；删空 world 保护 → 红）
- [x] dotnet build 主工程 + harness 均 0 警 0 错
- [x] harness 连真 braind 走一遍：24 项全过（含 LauncherCore 6 项纯核断言）
- [x] AI_word 全量 Python 139 通过
- [ ] 真机：换存档 15 秒内左列换人；游戏退出后手动 braind 不被杀 —— **未上机**（需进游戏实测）

## 落地补充（实现时确定的细节）

- 换档判定落在 `ViewSession._maybe_reset_world`，`_sync_known` 开头调；清三处
  （`hub.reset()` / `transcript.clear()` / `contacts.clear()`），提示词覆盖不动。
- `NpcProbe.Collect` 改签名带 `out worldId`；世界没加载返回 null 时 worldId 为空串，
  大脑据此**绝不清档**（空 ≠ 换档）。
- `LauncherCore.Decide` 判据顺序 = 日志优先级：autostart 开关 > 端口占用 > 路径缺失 > 拉。
  `Launcher` 接线层「谁生的谁埋」：只 `Kill` 自己 `_proc`，外部 braind 不动。
- braind 自己 `sys.path.insert` 仓库根，所以拉进程不设工作目录也能 import brain.*。
- 已知代价（骨架阶段接受）：换档靠 15 秒一次的 npc_list 携带身份，最坏 15 秒窗口旧人还在列上。
