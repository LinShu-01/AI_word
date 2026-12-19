# 2026-12-14 面板常驻（游戏功能面板弹出时聊天不消失）

## 需求原话（用户 12-14 17:0x）
- 上一轮对标 agent_loop 截图："行动界面弹出来聊天界面也不会消失"。
- 本轮实测反馈："点论道后卡了一秒不够流畅→聊天界面显示→出现论道界面→流畅过完之后想打开聊天界面打不开→过一会才可以打开→然后 NPC 发消息回馈"。
- 用户全权委托：优先修"面板常驻/随时能开"，其余（卡顿/选项演绎）本轮不动。

## 诊断（日志 + 代码 + 交接单历史三方印证）

16:54:38 那场论道的 `MelonLoader/Latest.log`：

| 现象 | 根因 | 位置 |
|---|---|---|
| 聊天界面消失 | `TakeExecNativeAction` 成功后 `_open=false; _root.SetActive(false)` | Painter.cs:683-684 |
| 想开打不开、"过一会才可以" | `Toggle()` 里 `if (!_open && IsBusy) return`，IsBusy 最长锁 20s（实际判定 12s） | Painter.cs:232-236 / NativeActionExecutor.cs:131-138 |
| 卡一秒 | `CreateAction` 同步阻塞 ~0.74s（38.608→39.347），游戏原生 API，主线程纪律不许挪后台 | NativeActionExecutor.cs:517 |
| "游戏功能界面还没关" | 16:54:49.719 玩家按 F7 想开面板被门挡下的那一行 | Painter.cs:234 |
| NPC 最后有回馈 | 12s 保底判定结束 → 回调 `_open=true; SetActive(true)` → 发 native_action_end | Painter.cs:663-675 |

### 历史翻车（交接单 2795-2854，必读）
"界面不消失"做过两次、真机翻车两次、回滚成"收起"：
- 第一次 `CanvasGroup.alpha=0.35 + interactable=false + blocksRaycasts=false` → 输入框点不到、打不了字。
- 第二次只降 alpha → EventSystem 每帧重判，光标一直闪、按键漏给游戏。
- 用户本轮明确推翻"Overlay 做不到常驻"的旧结论：翻车真因是**降 alpha 却留交互开关导致 EventSystem 抖**，不是 Overlay 天生不行。已有 `PointerOnPanel`/`UpdateGate`/`FocusGuard` 门控基础可做"可见但输入让位"。

## 交互方案（先定稿，状态机）

目标：**第二层（聊天）可见但不抢第三层（游戏功能界面）的输入**。
用户层级纪律：x 层唤出 x+1 层后，操作只反馈在 x+1 层；第二层看得见、但键盘/鼠标/焦点全部让位。

```
          exec_native_action 成功
  [IDLE 面板正常] ──────────────────> [ACTION 面板半透明常驻]
   _open=true, alpha=1                _open 保持 true（不 SetActive false）
   UpdateGate(_open)=on               alpha=0.35（只降透明度）
   可打字/可点                         Blur + _wantType=false（焦点让位）
                                      UpdateGate(false)→取键/滚轮/焦点/世界掩码全撤
          ────── 动作结束回调 / 20s 兜底 ──────>
  [IDLE] ← alpha=1, 重新 UpdateGate(_open), 焦点不自动抢（玩家点一下才打字）
```

关键取舍（避历史坑）：
1. **不 SetActive(false)** —— 面板根节点一直在，消除"收起再弹出"延迟和 F7 被门挡。
2. **只改 CanvasGroup.alpha，绝不反复切 interactable/blocksRaycasts**（历史两次翻车都栽在这里）。
   让位靠"失焦 + UpdateGate 撤补丁"实现，不靠关 raycast。
3. **边沿切换**：进 ACTION 只调一次、退出只调一次；Tick 里只做幂等对齐（`if` 变化才动）。
4. **兜底**：`IsBusy` 20s 自动过期；即使结束回调丢失，Tick 也能把 alpha 恢复回来，不会永久半透明。
5. **焦点**：让位期间 `_wantType=false`，FocusGuard 不弹回游戏抢选中；退出后不自动抢焦点，避免和游戏 G:btnOK 互抢导致光标闪。

## 本轮改动范围（动手前声明）
- `csharp/ui/Painter.cs`：加 `_inAction` 状态 + 半透明边沿切换 + `Toggle()` 去掉 IsBusy 硬门（改成让位态语义）+ Tick 幂等兜底。
- **不动**：`NativeActionExecutor.cs`、`EndDecision.cs`、`DramaOptionCapture.cs`、`ChoiceBuffer.cs`、所有 Python、清单、他人文件。
- 验证：主工程 build 0 错误；harness 不涉及 Painter（只测纯逻辑核）；pytest 相关契约；真机待用户验。
- 回滚条件：真机若再出"光标闪/打不了字/按键漏给游戏"，按交接单历史口径回滚到 `SetActive(false)`。

## 未验证的点（真机待验）
- 论道面板弹出后聊天是否半透明留着、游戏按钮是否点得动、键盘是否归游戏。
- 论道结束后聊天是否立刻回 alpha=1、能否直接打字。
- 双修（LastHasAnimation=true，有收尾动画）时半透明聊天是否盖住动画——历史记录里用户接受"盖一层"。

## 进度
- [x] 诊断 + 状态机定稿
- [ ] 实现 Painter.cs
- [ ] build + harness + pytest
- [ ] 关游戏投放、校 md5
- [ ] 真机待用户验
