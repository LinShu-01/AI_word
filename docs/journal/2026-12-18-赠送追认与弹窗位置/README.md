# 2026-12-18 赠送追认 + 选物弹窗位置

## 用户原话
> @image×3 1.这个信息的展示位置歪了，你思考几个位置然后让我选择，而且我还发现了，信息页面有点被覆盖。2.这个赠送出去的物品被退回后，哪怕我通过话语让npc同意收下，也无法让npc真正获得。
> （选择）位置=D（主面板略左移、弹窗靠下，右侧游戏详情完整露出）；追认=话语追认。

## 真机取证（本次日志，非推测）
- `MelonLoader/Latest.log 20:49:05`：`[gift] 转移规划失败（背包没动）：可送数量不足：? 还差 1`
- `UserData/AIWord/braind.log 20:49:05`：`[gift] … 决定=收下`
- 因果链：大脑判「收下」→ C# 取卡片明细时物品名变成 `?` → 匹配不到背包道具 → 转移规划失败 → 卡片被判 returned。
- 截图2那句「礼物没送到，转移规则失败（背包没动）：可送数量不足？」就是这条；截图3玩家再说「你先拿着」，普通文本不带礼物字段，大脑不发 resolve，所以仍不转移。

## 根因（bug，必修）
`csharp/bridge/Block.cs` 里 `Json.Str(m, "name", "?")` 读的 key 是 `name`，但大脑 gifts 明细唯一键是 `item_name`，取不到落默认值 `?`。
修法：先读 `item_name`，`name` 兜底，仍取不到保留 `?`（失败可见，不静默）。

## 位置决策：D
聊天主面板整体**略左移**，选物弹窗**靠下**弹出，让出屏幕右侧游戏原生物品详情面板。示意图已给用户看过，用户选 D。

## 话语追认：交互状态机（先定稿再写码）

```
[礼物卡 = returned]
   │ 玩家在原会话再说一句（普通文本，不带礼物附件）
   ▼
[C# SendInput] 附 gift_reconfirm{gift_id, gifts}（仅当同会话 + 非墓碑）
   ▼
[大脑 hub._turn] 追加只给模型看的 note：
   「玩家在劝你收下刚才那份 X。按你的性子决定是否改口；
     确实要表态就在末尾另起一行写 [收下]/[婉拒]；在聊别的就别写标记。」
   ├─ [收下] → gift_resolve(gid, accepted=True, reconfirm=True)
   │           → C# Reopen + Claim + 真实转移 → 卡片 accepted，清掉追认态
   ├─ [婉拒] → gift_resolve(gid, accepted=False, reconfirm=True)
   │           → 卡片保持 returned，玩家可再劝
   └─ 无标记 → 不发 resolve（玩家可能在聊别的），保持安静
```

硬约束：
1. 追认只在**原会话**有效（`npcKey == _active`），换会话不触发。
2. 撤回墓碑 `_recalled` / 过期墓碑 `_expired` 的 gid **永不追认**。
3. 一次追认只转移一次：`Reopen` 后 `Claim` 一次性；同一 gid 只收口一次。
4. 标记在**落库前**剥离（复用 `strip_gift_mark`），历史/库/下一轮模型输入都看不到 `[收下]`。
5. 追认 note 只给模型，不上屏、不落库。
6. 首次赠送没标记仍按婉拒收口（卡片必须有个结果）；**追认没标记则不发 resolve**（卡片已是终态，且玩家可能在聊别的）。

## 实现落点
- 根因：`csharp/bridge/Block.cs` 改读 `item_name`，`name` 仅作旧帧兜底。
- 协议：`protocol.py` 的 `player_message` 加 `reconfirm` 参数、`gift_resolve` 加 `reconfirm` 标志；`Protocol.cs` 加 `PlayerMessageReconfirm`（msg_kind 仍 text）。
- 大脑：`hub.py` 加 `reconfirm_note()`；`_turn` 识别 reconfirm 帧，写标记才发 resolve（带 reconfirm=True），闲聊不发。标记落库前剥离。
- 双手：`GiftCards.Reopen()` 解封一次性锁（墓碑卡不救）、Fire 保留 entry；`Painter` 加 `_returnedGifts`（按会话存退回卡明细）、`SendInput` 无新礼物时附追认上下文、`TakeGiftResolve` 核 gid 防伪造 + Reopen + 转移；Tick 清墓碑。
- 位置 D：`Painter.PanelLeftShift=240f`（面板左移，RememberNormalGeometry 记入正常位）、`GiftPickerPanel` 弹窗 y=-14f 靠下。

## 验证（已跑）
- `dotnet build -c Release`：0 error / 4 既有 warning。
- `tests/test_gift_flow.py` 19 条（新增 7 条：追认 note/发不发 resolve/婉拒/根因/伪造 gid/位置）；相关 44 passed；全量 **650 passed**。
- 变异四连红并逐条还原：① player_message 丢 reconfirm ② 追认没标记也发 resolve ③ Block 读回 name ④ 去掉伪造 gid 核对 —— 对应测试均失败。

## 没验证的（真机冒烟清单，待用户从 Steam 重启后验）
- 退回后再说「你收下吧」→ NPC 改口收下 → 物品**真的**转移（背包 -1 / NPC +1）。
- 撤回后追认被硬拦，物品不动且有回执。
- 换会话聊天不触发追认（不弹 note、不发 resolve）。
- 追认连续两次「收下」只转移一次。
- 位置 D：右侧游戏物品详情不再被聊天面板压住。
- 关键日志行：`[gift] … 留下可追认的退回卡`、`… 这句附上追认上下文`、`… 话语追认 → 解封一次性锁`、`… 真实转移完成`。
