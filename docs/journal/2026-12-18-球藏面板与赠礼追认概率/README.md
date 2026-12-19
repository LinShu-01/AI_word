# 2026-12-18 · 球里藏着聊天框 + 赠礼"话语追认"改成概率再判定

## 用户原话
> 1.当我点击行为后，聊天框收回，明显可以看到悬浮球里面藏着聊天框。
> 2.聊天逻辑不对，我这里并没有想用话再让她收下的意思，但是却收下了，你去看看判定逻辑是不是我想要的：
> 原本不想要的，玩家可以用过话语有概率让npc收下，但不是百分百，应该有个综合因素决定npc收下礼物的概率，
> 而玩家如果说话说到点子上（比如，修为瓶颈需要它？受伤了需要它？增加感情需要他？等等）会让这个概率上升然后进行再次判定

---

## 1. 球里藏着聊天框

### 现象 / 根因
截图红圈：右上球的位置，玉球里透出一小块"迷你聊天框"。

`Painter.ApplyVisual` 把面板整块等比缩到 `BallSize/PanelW`（42px 宽）并平移到球位
（`fold = max(_compactVisual, 1 - _openVisual)`），但**面板根节点 `_root` 一直 active**：
- 之前"收起"路径（`_open=false`）会在 `AnimateVisual` 末尾 `_root.SetActive(false)`；
- 行动占用（`EnterCompact`）是 `_open=true` 走的，`! _open` 分支永远不成立 → 根节点保持激活；
- 12-16 起"动作结束不自动长回、保持小球"（`_stayCompact`）→ 这个状态会**一直留着**。

球贴图（玉球）是半透明圆 → 42px 的缩微面板就在球里透出来。

### 修
`ApplyVisual` 里：`fold ≥ 0.999`（完全折起）→ `_root.SetActive(false)`；`fold < 0.999` → 恢复。
只看 `_root`（面板根节点），**`_ballRoot` 一字节没动**（球常驻）。
展开/还原动画第一帧 fold 就 <0.999 → 当场恢复，观感不变。
（`Toggle()` 切 F7 / `ExitCompact` byPlayer 本来就 `_root.SetActive(true)`，不用改。）

测试：`test_orb_ball.py::test_folded_panel_hides_so_the_ball_does_not_show_a_mini_chat`
钉住 `bool wantShow = fold < 0.999f;` + `_root.SetActive(wantShow)` + 不动球。

---

## 2. 赠礼"话语追认"：从"模型写标记决定"改成"判官听懂 + 综合因素掷概率"

### 真机现场（22:13，`braind.log` / `messages` 表）
```
22:13:09  mine 送 六品筑基丹 → NPC 婉拒（"…我受之有愧，怕折了你的福气"）  [gift] 83f5… 决定=婉拒
22:13:45  mine 说："嗯，好的"   (C# 给这张退回卡附了 reconfirm)
22:13:48  [gift] 83f5… 追认决定=收下
          NPC："你执意如此，我便不推了。但这丹我收着，不是白收的。…"
```
玩家只是应了一声，**并没有劝** → 礼却被收下了。

### 为什么
上一版 `reconfirm_note` 把"要不要改口"整个交给模型：回话末尾写 `[收下]`/`[婉拒]` 就是决定
（`gift_decision` 取最后一个标记）。两个毛病：
1. 一句应声也能被它当成"劝"（提示词说了"若在聊别的就不要写标记"，但那是自觉，不是判断）；
2. 收/拒是模型一句话 **100%** 定的，没有"综合因素"、没有概率、不能"再说一次更在理的话"再判。

### 新规矩（用户定的）
1. 只有**真的在劝**（讲理由、摆好处、表心意、请求）才重新判一次；应声、道谢、聊别的 → **不动那张卡**；
2. 结果是**概率**：底子（关系、平日态度、礼的分量）＋ 这一席话的说服力；
3. 说到点子上（正缺它突破 / 受伤要用 / 情分上正需要）→ 概率升高；
4. 概率封顶 0.90 —— "不是百分百"。

### 落地（`brain/view/gift_persuade.py` + `hub._turn`）

**第一步 · 判官（安静的一次调用，中性 system，不入历史、不流式）**
`hub._judge_persuade(agent, gifts, text)` → `gift_persuade.judge_messages(...)`：
给【对方是谁（persona）/ 她的资料 facts / 这份礼 / 她刚才婉拒的原话 / 玩家被拒后说的话】，
只要求回一行 `在劝|说服力|理由`，例如 `1|72|说她卡在瓶颈正缺固本丹药`。
`parse_judge` 认不出 → `None` → 按"没在劝"（宁可这次不收，不能因判官回废话而收下）。
失败（档位没就绪 / 网络 / 没回话）同样当"没在劝"，各留一行 `[gift] 追认评估…` 日志。

**第二步 · 综合因素 → 概率（纯函数，可测）**
```
底子 base = 0.08
  + 关系：道侣/夫妻 +0.15；师傅/徒弟/义父母/亲/结义 +0.08（结义/好友 +0.06 见代码）；仇 -0.20
  + 对你的态度：亲近 +0.10；友善 +0.05；冷淡 -0.05；仇视 -0.15
  + 礼物品阶 grade：越贵越"受之有愧" → (3 - grade) × 0.02
  （夹到 0 ~ 0.6）
概率 P = base + (1 - base) × 说服力/100 × 0.9   夹到 0.02 ~ 0.90
掷一次 random() < P → 收下 / 仍不收
```
日志把每一分摊开：
`[gift] 追认评估：在劝=是｜说到点子 72 分（…）` → `[gift] 追认概率：底子 0.31（道侣+0.15，亲近+0.10）＋说服力 72 → 概率 0.76 → 掷 0.41 → 收下`。

**第三步 · 按掷出的结果说话（模型不再写标记）**
- 中：`reconfirm_accept_note` —— "对方刚才这番话说到你心上了——你改口收下了…（别写成"你执意如此"）"；
- 不中：`reconfirm_refuse_note` —— "对方这番话没说到你心上——你还是不收…"；
- 没在劝：`note=""` → 照普通聊天回（prompt 里一个字都不加），不发 resolve。

**resolve**：`reconfirm=True`，`accepted=` 掷出的结果；模型没出词不发（卡保持原状）。
C# 侧不变（仍按 `reconfirm` 核对 `_returnedGifts`、`Reopen` 解一次性锁、真转移）。

**顺带**：`DialogueAgent.relation`（`set_identity` 时记下关系词）——底子要用。
`reconfirm_note` 删掉（不再用）。

### 例子（同一句「你收下吧」不同底子）
- 道侣 亲近 底子 0.33，说服力 25 → 0.33+0.67×0.25×0.9 ≈ **0.48**；
- 泛泛 0.08，说服力 25 → 0.08+0.92×0.225 ≈ **0.29**；
- 道侣 亲近 说服力 85（"你正卡瓶颈，这丹固本，正合用"） → 0.33+0.67×0.85×0.9 ≈ **0.84**；
- 「嗯，好的」→ 判官 0 → **不判、不动卡**。

### 验证
- 新 `gift_persuade` 单测组（在 `tests/test_gift_flow.py`）：
  `test_persuade_judge_parses_one_line_and_refuses_garbage`、
  `test_persuade_chance_rises_with_factors_and_power_and_never_certain`、
  `test_reconfirm_small_talk_does_not_touch_the_card`（复现真机「嗯，好的」→ 不动卡）、
  `test_reconfirm_persuaded_win_accepts_the_gift`（掷 0.0 → 收下，resolve reconfirm=True）、
  `test_reconfirm_persuaded_but_roll_loses_still_refuses`（掷 0.999 → 婉拒 resolve）、
  `test_reconfirm_notes_tell_the_result_without_markers`。
- 删/改旧的 4 条"标记制"测试（reconfirm_note / 写标记才 resolve / 没标记不动 / 拒也 resolve）。
- 全量 **660 passed**（22:3x，含 WorkBuddy 22:2x 的 657 底子）；`dotnet build` 0 错 4 既有 warning。

### 未投放（用户游戏进程在 PID 30676）
- `pack_brain.py` 已出 `dist/brain/AIWordBrain.exe` = `50d46e3e…`（11124376 B），冒烟 OK；
- 还没跑 `deploy.py`、没拷四处（exe 被占）；**关游戏后**一并投（会把 WorkBuddy 22:2x 待投的 C# 改动一起带出去）。

### 没验的 / 留给真机
- 判官在真模型上的稳定性（会不会回 2 行、会不会把"嗯，好的"判成 1）→ 看 `[gift] 追认评估：…` 行；
- 概率手感（底子/系数要不要调）→ 日志里已有底子、说服力、概率、掷点四件；
- 「不是劝」那条只做"不判不动卡"，不另外解释；
- 同一张卡可反复劝，每劝一次重新掷（没做衰减，觉得太易愿再调）。


---

## 3. 门控判据统一成「面板真的展开着」（fold < 1）

**来源**：上一条修"球里藏面板"时顺带发现——同一个"折叠态"里还漏了一处。

### 现象 / 证据（12-18 22:12 真机）
```
[ui] 第三层结束（剧情窗已关闭）：聊天保持小球，按 F7 或点球再展开
[gate] 取键静音已挂 3 条（面板开着期间生效，收起即撤）
```
动作结束"保持小球"之后，门控（取键静音/滚轮/FocusGuard/世界掩码）又被挂上了——而
12-17 那份交接写的是"输入已交还，按键不受影响"。

### 根因
`Painter.Tick` 里：`Runtime.UpdateGate(_open && !_inCompact);`
- `ExitCompact` 程序收尾（非玩家）只把 `_inCompact = false`、`_stayCompact = true`，**`_open` 还是 true**
  （面板是从展开态被行动占用拉走的，`TakeExecNativeAction` 当初 `_open = true`）。
- 于是 `_open && !_inCompact` = true → 门控接着挂着，直到玩家按 F7。
- 键盘 WASD 不走 InputSDK（只挡手柄键那 3 条补丁），所以平时没被咬到；手柄/滚轮/焦点仍被占着。

### 修
`Painter` 新增一个和 `ApplyVisual` 同一式子的折叠度：
```csharp
private float FoldNow() { return EaseInOut(Mathf.Max(_compactVisual, 1f - _openVisual)); }
```
`Tick` 里门控改成：`Runtime.UpdateGate(FoldNow() < 1f);`
- 0=全尺寸展开 → 门控开；1=收成球（玩家收起 / 行动占用 / 动作结束"保持小球"）→ 门控关；
- 动画途中 fold∈(0,1) → 门控保持开，收拢/展开的那 0.4s 里键盘不来回抖。
不再看 `_open` / `_inCompact` 这两个逻辑位。

### 测试
- `tests/test_panel_persist.py::test_tick_gate_watchdog_and_animation` 断言改新判据；
- 新增 `test_gate_follows_actual_fold_not_the_logical_open_flag`：`FoldNow()` 与 ApplyVisual 同一式子；
  Tick 里唯一一处 `UpdateGate(` 必须是 `FoldNow() < 1f`，且该行不许出现 `_open`/`_inCompact`。
- 全量 **661 passed**；`dotnet build` 0 错。

### 投放（22:5x，游戏已关）
`deploy.py` 双通道同源构建：`Mods\AIWordBridge.dll`=`dc7abbcf…`、官方包 `MOD_DngScv.dll`=`96672f84…`
（一并把 WorkBuddy 22:2x 待投的降层回归修复带出）；大脑 `50d46e3e…` 四处一致（`pack_brain` 22:3x 那版，未再改 Python）。
此版 DLL 字节池命中 `FoldNow`/`UpdateGate`。


---

## 4. 撤回是墓碑：撤回过的礼，没有任何 NPC 还能收下（含话语追认）

用户提醒："物品如果被我撤回了，那么也没有什么 npc 能收的可能了。"
核了一遍：已经自洽，三道闸都在 C# 侧（撤回不是状态，是墓碑 `_recalled`）：

1. 撤回入口只在 `pending` 卡上（`b.GiftStatus == "pending"`），一点 `GiftCards.Recall(gid)` → `_recalled.Add(gid)` + 卡只到 "recalled"；
2. 晚到的 `gift_resolve`（哪怕 accepted）进 `TakeGiftResolve` 第一道就撞 `GiftCards.IsRecalled(gid)` → "已被玩家撤回 → 拒绝晚到的转移"，不动背包；
3. 话语追认：`SendInput` 附 reconfirm 前核 `!IsRecalled && !IsExpired`；`GiftCards.Reopen` 也拒绝墓碑卡；Tick 每帧把撤回/过期的从 `_returnedGifts` 清掉。
   → 撤回后：没有追认、没有 resolve 能过、没有转移。

新增契约 `tests/test_gift_flow.py::test_recalled_gift_can_never_be_accepted_again` 钉住这三条顺序
（全量 **662 passed**）。

**唯一的窗口（没堵，想堵再说）**：在 NPC 还没回话的那 1~2 秒里点撤回，模型已经写完的回复
嘴上仍可能说"收下"——但转移会被 `IsRecalled` 拦下，并补一行「这份礼你已经撤回了，物品没有转移。」


---

## 5. 撤回同步到大脑：那 1~2 秒里 NPC 不许嘴上说「收下」

用户要求：「让撤回事件同步到大脑侧，避免 NPC 在那 1~2 秒内还口头说'收下'」。

### 问题
玩家送完礼到 NPC 开口有 1~2 秒；这时点「撤回」，C# 只是本地记墓碑 + 拦晚到的转移
（物品确实不动），但**大脑不知道**：模型那句「好，我收下」照样说完。
结果是：系统行说「已撤回、物品没转移」，NPC 口里却"收下"了。

### 方案
**新增帧 `gift_recall`（双手→大脑）**——`Protocol.GiftRecall(npcId, gid)`；撤回按钮回调里
紧跟 `GiftCards.Recall(gid)` 之后 `_link.Send(...)`，日志 `[gift] 撤回已同步给大脑 …`。
`protocol.gift_recall()` 是同一形状的 Python 侧造帧（测试用）。

**hub**
- `handle`：`EV_GIFT_RECALL → _gift_recall()`：把 gid 记进 `self._recalled_gifts`（上限 256，换档 `reset()` 清空），回 `[]`（不另上屏——本地回执已有），日志 `[gift] 撤回同步 <gid> → 大脑记下…`。
- 在途那一轮（`_turn` 里 `gifts and gift_id and not reconfirm`）：
  - `on_delta` 里 `_is_recalled(gift_id)` → 不再把后续增量送屏幕（多半正写到"收下"）；
  - `agent.turn` 返回后 `recalled_gift and r.ok`：
    1. `_undo_last_npc(agent, npc_id, r.text)` —— 内存 `history.pop()` 末尾那条 npc + `chat_store.drop_last_message(npc_id, "npc")` 删库里那条；
    2. 用 `agent.turn(note_r, role="sys", store_text="（你把递出去的礼又收了回去）", model_text=note_r)` 重说一句：
       note 说清「对方把礼（…）又收了回去——你还没来得及收下，东西回了他的手」；
    3. 不再发 `gift_resolve`（`elif gifts and gift_id:` 分支见 `recalled_gift` 跳过，日志「玩家已撤回 → 不发 resolve」）；
    4. 最终 `npc_reply` 仍带原来的 `msg_id=turn_id` → 双手 TakeRender 把流式那块**换成**重说的全文。
- `ChatStore.drop_last_message(npc_id, role)`（新）：删最近一条该角色消息，返回 0/1。

### 验证
- `test_gift_recall_frame_is_synced_to_the_brain`（帧形状 + hub 记下 + 日志）
- `test_recall_during_the_turn_drops_the_accepting_reply`（`_SeqEngine` 两句：第一句"好，我收下。[收下]"被撤掉重说；第二次调用提示词含"又收了回去"；历史/库里都没有"收下"；无 `gift_resolve`）
- `test_csharp_recall_button_syncs_the_recall_to_the_brain`（`EvGiftRecall`/`GiftRecall` 常量+builder；按钮回调里 `GiftCards.Recall` 之后发）
- 全量 **665 passed**；`dotnet build` 0 错。

### 投放（23:0x，游戏进程 0）
`pack_brain` → 大脑 `04014088…`（11123495 B）四处一致；`deploy.py` → `Mods\AIWordBridge.dll`=`12c7304f…`、官方包 `MOD_DngScv.dll`=`e7a76abf…`（273408 B）；字节池命中 `GiftRecall`/`EvGiftRecall`；冒烟 OK。

### 没验的
真机：送完礼立刻点撤回 → 应看到 `[gift] 撤回已同步给大脑 <gid>` + `[gift] <gid> 撤回落在 NPC 回话途中 → 那句「收下」撤回，按撤回重说`；
面板上那句气泡被换成"又收回去"的回应。若撤回在 NPC 说完之后才点：日志只有「撤回同步…」一行，行为同前（墓碑拦转移）。
