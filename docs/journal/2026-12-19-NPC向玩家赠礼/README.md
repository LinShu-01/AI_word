# 2026-12-19 · NPC 向玩家赠礼（反向）：他想送 / 看玩家需要 / 玩家开口讨要（不一定成）

## 用户原话
> 现在增加功能，npc也有向我赠送物品的权限和行为，赠送理由要么是他想给我送，
> 或者是认为玩家当前的状况，修为需要他送一些东西（前提是npc知道），
> 或者玩家亲自索取（不一定成功，根据各种因素，身份，亲密度等等）

## 设计（三种起由，一套骨架）

| 起由 | 谁决定 | 程序做什么 |
|---|---|---|
| 他想送（自主） | 模型：回话末尾写 `[赠: 名称×数量]` | 核对「随身之物」→ 成卡 → 反向转移 |
| 看玩家的处境/修为用得着 | 模型（只能拿 system 里**已有的资料**说事：玩家境界/宗门在 `player_facts`，他自己的在 `facts`） | 同上 |
| 玩家开口索取 | 判官（`在要|说服力|理由`）＋程序掷骰 | 掷中：指示他应下并写 `[赠: …]`；没中：指示他婉拒，写了也不算数 |

沿用 gift_persuade 那套「模型管说什么，程序管成不成」：判官是一次**安静的** `client.chat`
（中性 system、不入历史、不流式）；概率是 `gift_persuade.base_chance(关系, 态度)` ＋ `accept_chance(底子, 说服力)`。

## 大脑侧

- **`brain/view/npc_gift.py`（新）**：`parse_mark`（`[赠: …]` → items + 剥标记正文）、
  `inventory` / `inv_line` / `validate`（按「随身之物」核对：不在的丢、要多的截到持有量）、
  `looks_like_ask`（粗筛：像讨要才多问判官一次）、`offer_note` / `ask_yes_note` / `ask_no_note`、
  `ask_messages`（判官提示词，复用 `gift_persuade.parse_judge` 的 `在X|说服力|理由` 格式）。
- **`brain/transport/protocol.py`**：`EV_NPC_GIFT = "npc_gift"`（进 `CHROME_KINDS`：只给双手收口，不是气泡）；
  `npc_gift(npc_id, gift_id, items)` 造帧。
- **`brain/transport/hub.py`**
  - `_judge_once`：把「取档位→client.chat→parse_judge」抽出来，`_judge_persuade` 与新的 `_judge_ask` 共用；
  - `_npc_gift_note(npc_id, text)` → `(note, allow)`：没「随身之物」fact → `("", False)`；
    `_NPC_GIFT_COOLDOWN = 8` 轮内刚送过 → 不谈；`looks_like_ask` → `_judge_ask` → 掷骰（日志 `[gift] … 玩家讨要概率：底子 … ＋说服力 … → 概率 … → 掷 … → 给/不给`）；
  - `_turn`：仅在**普通回合**（`not gifts and not reconfirm and not synthetic`）武装；
    `strip_npc_gift_mark` 作为 `normalize`（落库前剥标记）；回复后按 `allow` + `validate` 定 items；
    `npc_reply` 帧改 `msg_kind=GIFT` + `gifts` + `gift_id="ng"+turn_id` + `gift_status="gifting"`，
    并在其后追加 `npc_gift` 帧（**卡片先上屏、再改状态**）；送成后记 `_npc_gift_at[npc_id] = turn_no`；
  - `_npc_gift_at` 随 `reset()` 清空（换档不继承冷却）。
- **`hands/UI/Messages/gift.py`**：卡片状态改读 `msg.frame["gift_status"]`（缺省仍 `pending`）——
  NPC 的卡一上来是 `gifting`（赠予中），玩家送的卡照旧待领取。

## C# 侧（双手）

- **`PropsTransfer`**：原 `Give`（玩家→NPC）抽成 `Move(fromNpc, …)`，`Give = Move(false,…)`、
  **`GiveFromNpc = Move(true,…)`**——只换 from/to（data / dp），拆栈、回滚、灵石那条链同一套。
- **`PropsProbe.SnapshotOf(unit, log)`**：任意单位背包快照（`Snapshot(log)` 改走它）；NPC 的走这里。
- **`NpcFacts`**：新增资料行 **「随身之物」**=`名×数量、…`（`PropsProbe.SnapshotOf(unit, null)`，最多 8 种，多的写「等」；读不到不写这条 + `Once` 日志）。
  → 进 `facts` → system 里「你在游戏里的样子：…，随身之物是…」。**这就是"NPC 知道他有什么"的唯一来源。**
- **`Protocol.cs`**：`EvNpcGift = "npc_gift"`。
- **`Painter`**：`Apply` 接 `EvNpcGift` → `TakeNpcGift`：解析 `items` → `PropsTransfer.GiveFromNpc(npcId, …)` →
  成：`SetGiftStatus(gid,"accepted")` + Note「对方送的东西已收进你的背包。」；
  败：`SetGiftStatus(gid,"failed")` + Note 带原因 + `[gift] … NPC 反向转移失败：…`。
  `GiftStatusText` 加 `gifting`→「赠予中」、`failed`→「没能送成」。

## 验证

- `tests/test_npc_gift.py`（新，15 条）：标记解析/全角写法、inventory+validate 截断、looks_like_ask、
  自主送→GIFT 帧 + npc_gift 帧 + 顺序 + 剥标记（历史/库无 `[赠`）、卡片渲染（npc 侧、gifting）、
  session 级 ui_render 卡 → npc_gift 顺序、没随身之物不乱谈、写了没有的东西作废、冷却（`_NPC_GIFT_COOLDOWN` 轮）、
  讨要没掷中→忽略标记+婉拒指示、讨要掷中→舍得给+标记、判官说没在要→落回普通 offer、
  判官不可用→不谈（宁可不送）、玩家送礼那轮不武装、C# 字面契约。
- 改了一条旧契约：`test_csharp_inventory_transfer_uses_engine_split_and_rolls_back` 的 `playerData/npcData/dp`
  → `fromData/toData/fromDp`（Move 重构后的实际符号）+ 双向断言。
- 全量 **692 passed**（677 → +15）。**C# 未编译/未投放**（游戏当时开着）。
- 变异思路（未逐一做）：把 `allow` 忽略/去掉冷却/不去重 validate，对应用例应变红。

## 没验的（真机清单）

1. 背包里真读到「随身之物」：通讯录日志 `带游戏资料 N 位` 不变，但 system 里应多一行「随身之物是…」；
   NPC 背包为空/读不到 → 日志 `[facts] 随身之物读不到/是空的 → 这位不会主动赠礼`（Once）。
2. 自主送：多聊几句（道侣/亲近），某轮回话后出现 NPC 侧卡片「赠送：…」→ 状态「已收下」，玩家背包里真的多出来；
   日志 `[gift] <id> 送玩家：…（ngtN）` + `[gift] 反向转移完成：… 给的 N 件已入玩家背包`。
3. 玩家讨要（"给我点丹药"）：日志 `[gift] 讨要评估：在要=是｜说服力 …` +
   `[gift] … 玩家讨要概率：底子 … → 概率 … → 掷 … → 给/不给`；不给时回话是婉拒、没有卡。
4. 转移失败（数量不足/背包满）→ 卡片「没能送成」+ Note 原因，NPC 背包不能少东西。
5. 冷却：送成一次后 8 轮内不再摆出 `[赠: …]` 指示。


## 投放回执（12-27）

- 用户「游戏关了」→ 复核进程=0、DLL 可写；`deploy.py`：dotnet 0 错 / 4 个既有 warning；
  `Mods\AIWordBridge.dll` `f330e957…` → `4b7f9cb8…`；官方包 `MOD_DngScv.dll` `ca2702eb…` → `edbe4601…`（均 282112 B，同源同批）。
- `pack_brain.py` → 11135203 B `3ef93028…`，四处一致（`dist/brain`、`dist/Mod_DngScv/ModAssets`、游戏 `ModExportData\Mod_DngScv\ModAssets`、游戏 `Mods`）。
- 字节池复核：DLL 含 `TakeNpcGift`/`GiveFromNpc`/`npc_gift`/`随身之物`/`gifting`/`failed`；exe 含 `npc_gift`。全量 pytest **692 passed**。
- 零真机——待重启游戏按上文「没验的（真机清单）」逐条看。
