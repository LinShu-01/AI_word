# 2026-12-19 · 赠礼卡进历史 + 翻消息不卡

## 用户原话
> 现在有两个问题，1.聊天的赠送记录看不到。2.我现在翻消息有时候会卡，能不能优化？

录屏 `QQ20261219-152900.mp4`（15:24–15:30 那局：频繁切会话 + 翻历史）。

## ① 赠送记录看不到

**根因**：赠礼只落了文字。玩家只送礼不打字时那条 message 的 `text` 是空串；`gifts` 只活在
触发帧和 `ui_render` 里，从没进库 → 一关游戏 / 一翻页，礼卡就没了（NPC 送的礼卡同理，只剩他的台词）。

**改法**
- `brain/storage/chat_store.py`
  - `messages` 表加 `gift_json TEXT NOT NULL DEFAULT ''`；`_open()` 用 `PRAGMA table_info(messages)`
    发现缺列就 `ALTER TABLE messages ADD COLUMN gift_json …`（老库无损迁移）。
  - `append_message(..., gift=None)`；`messages()` 解析 `d["gift"]`。
    **列名改按 `cursor.description` 取**——老库 ALTER 加的列排在最后，写死
    `["seq","npc_id","role","text","items_json","gift_json","ts"]` 会把 ts 的浮点当 JSON 去解（自测抓到）。
  - 新增 `attach_gift(npc_id, role, gift)`（挂到该角色最近一条消息上）、
    `set_gift_status(npc_id, gift_id, status)`（按 gift_id 改那张卡的状态）。
  - gift 形状：`{gift_id, status, items}`，`items` 和送礼明细同形（item_name/count/icon/grade）。
- `brain/transport/hub.py` `_turn`
  - 玩家送礼：结论出来（`gift_resolve`：accepted / returned；撤回 recalled）后 `attach_gift(…,"user",…)`；
    追认（reconfirm）时对原卡 `set_gift_status(…, accepted/returned)`。
  - NPC 送礼：`reply_frame` 出 GIFT 卡那刻 `attach_gift(…,"npc",{status:"pending"})`。
- `brain/view/session.py`
  - `EV_NPC_GIFT_ANSWER` → `chat_store.set_gift_status(gid, accepted/returned)`。
  - `_history_frames`：行里有 `gift` → `msg_kind=GIFT` + `gifts/gift_id/gift_status` →
    同一个 gift 渲染器重画 bubble + card（玩家侧空 text 只出卡）。
- `tests/test_gift_history.py`（7 条）：roundtrip+改状态、attach 到该角色最近一条、老库迁移、
  玩家送礼 accepted、NPC 送礼 pending→answer→accepted、回放还原两张卡（player accepted 灵石×50 /
  npc returned 九转丹）、C# 契约。

## ② 翻消息卡（优化）

`csharp/ui/Painter.cs`
- **滚动中让路**：Tick 里用 `_scrollSeenPos` / `_scrollMovedAt` 跟 `_streamScroll.verticalNormalizedPosition`；
  最近 0.25s 内动过就**不 Rebuild**（`_dirty` 留着，滚停立刻补上）；Rebuild 末尾 `_scrollSeenPos = -1f`
  防「重建后位置被我们改过」被误当成玩家在滚。
- **`TakeUsage` 不再 `_dirty = true`**（整屏重建）→ 直接 `PaintUsage()`（只重画顶栏那条）。
  历史全画（上百个 Block）之后，每次 `_dirty` 重建都贵。
- **Rebuild 耗时日志**：>40ms 打 `[ui] Rebuild <npc> 流 N 块耗时 Xms`（诊断；下轮真机看还卡不卡）。
- 没做（可作下轮）：虚拟化列表、单条气泡局部刷新。

## 验证

- 全量 **706 passed**；`dotnet build -c Release` 0 错（4 个既有 warning）。
- 投放（15:44）：`Mods\AIWordBridge.dll` `2a7a7c4b…` → `adcdeca9…`（285696 B）、
  官方包 `9d8b0f9c…` → `064d5a19…`；大脑 `7532cf62…`（11138900 B）四处一致；字节池有「块耗时」。

## 真机待验

1. 重进会话 / 翻页后能看到礼卡：玩家卡「赠送：…」+ 图标 + 已收下/已退回；NPC 卡的图标与状态。
2. 翻消息不卡：滚的时候不触发整屏重建；日志里若出现 `[ui] Rebuild … 块耗时 …ms` 把数字发回
   （>100ms 说明还得上虚拟化）。
3. 新消息 / 使用率更新 / 打字态仍正常（滚动停下后补重建）。
