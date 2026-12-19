# 2026-12-14 · 动作结束判定卡死修复（结局"没用" + 面板延迟同源）

## 缘起（用户报告）

用户截图反馈两件事：① 上一轮做的"读真实结局"好像没用，NPC 收尾还是场面话；
② 用完功能盒动作、行动结束后，要等一段时间才能重新唤出聊天面板。

## 根因（日志实锤，同源一个 bug）

游戏日志 `MelonLoader_26-12-14_13-04-26.148.log`（13:04 局，就是 12:59 投放的包）：

```
13:06:31  isComplete 探测（UnitActionRoleDiscovery）= 0（未完成）
13:08:32  isComplete 探测（UnitActionRoleDiscovery）= 0（未完成）
```

两次论道之后再无「判定结束」「结局客观字段」行 —— 结束判定卡死，从头到尾没判过结束。

- 论道的基类 `isComplete` 游戏**从不置 1**（真正会置位的是专有标记 `isDiscoveryComplete`，Cecil 实证四类动作都有对应 bool 属性）。
- `Tick` 里 `if (st == 0) return;` **没有超时保底**（只有 `st<0` 读不到时才有 120s 兜底），论道正好落在 st==0 分支 → 永远等。
- 链条后果：
  1. 结束判定不来 → `ReadOutcome` 从没执行 → 结局字段没进收尾话（"没用"）；
  2. 结束回调不来 → `_open` 一直 false → `IsBusy` 20s 兜底过期前 F7 被 `Toggle()` 挡住（面板延迟）。
- 附带发现：12:41 日志 `双修…1.75s，被拒` —— `accepted = st>0 && elapsed>=3s` 的武断阈值把快速完成误判成"被拒"。
- 附带发现：12:41:34 判定结束报一次、12:41:39 游戏真 OnEnd 又报一次（截图里"双修结束了"出现两条）——
  `once` 只清了 Tick 的 `_pendCb`、没清 Watcher 的 `_pending`，两条结束路径各发一次。

## 改动（口径：用户拍板 12 秒保底 + 只透传数值不下结论）

| 文件 | 改动 |
|---|---|
| `csharp/GameAdapter/EndDecision.cs`（新增） | 纯判据 `Decide(state, elapsed, timeoutSec)` → (over, accepted)：标记置位即结束，否则 12s 硬保底；accepted 恒 true，不再用 elapsed<3s。无 Unity 依赖，harness 可离线测。 |
| `NativeActionExecutor.cs` | `ReadCompleteState(act, key)` 按动作键优先读专有 `isXxxComplete`，基类 `isComplete` 兜底；`Tick` 改用 `EndDecision`；加 `EndFallbackSeconds=12`；完成标记探测日志（专有/基类都可见）；结局读取仍在清 role 前抓。 |
| `NativeActionWatcher.cs` | 新增 `Cancel(label)`；`once` 闭包里调它，让 Tick 保底与 OnEnd 钩子互斥，只回报一次。 |
| harness `Program.cs` + csproj | Include `EndDecision.cs`，加 5 条判据检查。 |

**不动**：Python 侧协议/session（上一轮已加 outcome，够用）、`Painter.cs`、`IsBusy` 20s 兜底、他人文件。

## 验证

- 全量 **395 passed**（排除并行线遗留的 `test_hotkey_contract.py` 过时契约）；
- 主项目 C# 编译 **0 错误**（5 个既有死代码警告）；
- harness **43 项全过**（原 38 + 新 5）；
- **变异三轮全红**：去掉 12s 保底 / accepted 恢复 elapsed<3s / 标记置位不算结束 —— 各 2 failed，还原后 0 failed。

## 投放（2026-12-14）

- 用户确认连商汤 13:12 的 Python 改动一起重打大脑：`pack_brain.py → pack_mod.py` 两步完成。
- md5 全一致：大脑 exe `6a7b04ed…`（三处）、DLL `0f0e0e1e…`（两处）、清单 `4c8b2867…` 未变免重导。
- 本次大脑 exe 含：本线上一轮 outcome + 存档固化、商汤 13:12 提示词/`presence_penalty` 改动。
- `Mods/AIWordBridge.dll` 另一条 MelonLoader 通道未碰。

## 真机待验

- 点论道后：日志出现「完成标记探测（UnitActionRoleDiscovery/lundao）= …」，且无论标记是否置位，
  最迟 12s 出现「判定结束」+「结局客观字段（lundao）= …」——`ReadOutcome` 终于执行；
- NPC 收尾话带上真实数值（好感/经验等），但仍不下"你赢了/他答应了"的结论；
- 面板在判定结束时立即弹回（不必等满 20s），且聊天里只出现**一条**"XX结束了"（不再重复）；
- 1.75s 快速完成不再被误判成"没能开始"（accepted 恒 true）。

## 遗留

- 专有完成标记的语义（哪个值代表接受/胜负）仍未真机校准，本轮只保证"能判结束 + 数值透传"；
- 反复问同一问题答一样的修复来自商汤的提示词/参数改动（本轮大脑已带上），非本线改动。
