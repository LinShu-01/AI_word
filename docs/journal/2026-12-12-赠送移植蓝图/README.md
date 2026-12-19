# 赠送系统 · 移植蓝图（新项目 AI_word）

> 目标：把本会话亲手做的"赠送 + 双向礼物卡片 + 原生交互桥接"迁到干净骨架上，UI 改走**微信桌面版**风格。
> 原则：自己做的功能可完整移植；旧项目（agent_loop）的架构只借鉴思想、不照抄实现。

---

## 0. UI 蓝本（对齐微信截图）

微信桌面版三大块，正好接住我们已有的能力：

| 微信元素 | 我们对应 | 状态 |
|---|---|---|
| 左侧会话列表（头像 + 名字 + 时间 + 最后一条预览） | 通讯录/联系人列表 | 有雏形（分类/头像补齐） |
| 头像右上**未读红点数字** | 传音未读角标 | ✅ 已实现，直接移植 |
| 右侧**气泡聊天窗**（绿=我右、白=对方左，带头像、时间分隔条） | 对话窗气泡 | 有，但要重构成"消息类型渲染器" |
| 气泡里多种**消息类型**：文本 / 语音 / 图片 / 文件 / 转账 | 文本 / 图片附件 / **礼物卡片** / 行动记录 | 礼物卡片 = 我们的 GiftCard |
| 底部输入栏 + 一排工具图标 +「＋」 | 输入框 + **功能盒「＋」** | ✅ 功能盒已实现，直接移植 |

**关键结构决定（吸取旧项目教训）**：聊天窗**不要写成 3700 行的 ChatWindow**。
做一个**消息类型渲染器注册表**：每种消息（文本/图片/礼物卡片/语音/系统行）一个独立渲染文件，
按消息 kind 分派。加一种消息 = 加一个渲染器，不改主窗。

---

## 1. 架构映射（旧文件 → 新位置）

| 旧（agent_loop） | 新（AI_word） | 说明 |
|---|---|---|
| `ChatActionPanel`（功能盒） | `hands/UI/ToolBox/` | 「＋」弹层，声明式动作清单 |
| `GiftPickerPanel`（选物面板） | `hands/UI/GiftPicker/` | 背包选物：图标/搜索/分类/数量 |
| `PropsIconLoader` | `hands/GameAdapter/IconProbe.cs` | ★ 取图属于"猜游戏API"，关进适配层 |
| `GiftAttachPreview`（附件条） | `hands/UI/GiftPicker/` 内 | 输入栏上方附件胶囊 |
| `GiftCards`（状态机） | `hands/UI/GiftCard/State.cs` | 卡片状态注册表 |
| 卡片渲染（散在 ChatWindow） | `hands/UI/Messages/GiftCardMessage.cs` | 一个消息类型一个渲染器 |
| `EconomyTool` give/take/decline | `hands/` 工具执行 + `brain/tools/` 注册 | 转移原语留 hands，决策在 brain |
| `NativeGiftWatcher`/`NativeInteractionWatcher` | `hands/Patches/` + `hands/GameAdapter/` | 补丁逐个隔离；动作类探测 |
| `ws_channel` 里 gifts/gift_id/native_event | `brain/transport/protocol.py` + `rpc/gift.py` | 拆出协议与功能 RPC |
| `chat_actions.py`（声明式清单） | `brain/tools/` 或 `brain/config` 可编辑清单 | 加动作不改代码 |

---

## 2. 礼物卡片状态机（双向，微信"转账"式）

```
                 ┌──────── 出向(我→NPC) ────────┐
  选物→连话发出 → 待领取 ──NPC take──▶ 已收下
                        ──NPC decline─▶ 已退回
                        ──我点撤回───▶ 已撤回   （撤回后 NPC 再 take 被硬拦）
                        ──过N游戏日──▶ 已过期退回

                 ┌──────── 入向(NPC→我) ────────┐
  AI 调 give 落卡 → 待领取 ──我点收下──▶ 已收下(此刻才真实转移)
                        ──我点拒收───▶ 已婉拒
                        ──过N游戏日──▶ 已过期
```
- **意向单模型**：待领取期间东西不离开原持有方；"收下/take"才真转移。退回/撤回/过期=没动过，零吞道具。
- 卡片在**消息流里占一行**（微信转账那种居中/侧边卡片），不是浮层。

---

## 3. 协议（brain ↔ hands，帧字段）

- `player_message`：`{npc_id, text, images?, gifts?:[{item_name,count}], gift_id?}`
- `npc_initiative`（经历注入）：`{npc_id, intent: native_event|gift_done|…, reason, unit_id, same_grid}`
- `call_tool`：`economy_item {op: give|take|decline, items, gift_id?}`
- 纪律：字段名两侧唯一来源（`protocol.py` 定义），版本戳对齐（旧项目栽过 exe 落后一版）。

---

## 4. 移植分期（每步都真机冒烟，别一把梭）

- **Phase 0 · 最小闭环**：brain↔hands 一条消息往返（发文本→NPC回文本），验证分层与调度。先不碰赠送。
- **Phase 1 · 消息渲染器骨架**：文本/图片/系统行三类消息走"注册表分派"，聊天窗不再是巨型类。
- **Phase 2 · 功能盒 + 未读角标**：移植已实现的「＋」功能盒与头像未读数（这俩现成）。
- **Phase 3 · 出向赠送**：选物面板(GameAdapter 取图) → 附件条 → player_message.gifts → NPC take/decline → 卡片状态。
- **Phase 4 · 入向赠送**：AI give 落入向卡片 → 玩家点收下才转移。
- **Phase 5 · 撤回 + 游戏日过期**：卡片按钮 + Tick。
- **Phase 6 · 原生交互桥接**：GameAdapter 探测动作类有无 OnEnd（★ 先探测再打补丁，别重蹈 Chat 崩溃），逐个隔离挂载。

---

## 5. 可移植 vs 只模仿不照抄

**可完整移植（本会话你亲手做的）**：功能盒声明式清单、未读角标、礼物卡片状态机、双向 give/take/decline 转移链、图标探测思路。

**只模仿思想、要重写形状（旧项目/原作者的）**：
- 别把 UI 堆成 ChatWindow/ChatPresenter 那种 3700 行巨类 → 用消息渲染器注册表。
- 别把协议/调度/RPC 塞一个 ws_channel → transport 拆 protocol/scheduler/rpc。
- 别把取图/动作类探测散在业务里 → 全进 GameAdapter。
- 别一把 PatchAll → 补丁逐个 try + patch 前校验方法存在。
- 别拿字面测试当集成测试 → 每 Phase 配真机冒烟清单。

---

## 6. 未决问题（开工前定）

- 微信式"语音/通话时长"气泡要不要做？游戏语境里对应什么（传音=语音？）——先不扩，Phase 1 只做文本/图片/卡片。
- 会话列表与"通讯录"是同一个还是两个入口？微信是"会话"和"通讯录"分开，旧项目是合的。
- 礼物卡片在微信是居中气泡；我们出向/入向是否也左右分侧（跟随发送方）？建议跟随，和气泡一致。

---

## 7. 收尾（本蓝图本身）

- 这是设计定稿，不是代码。开工写 Phase 0 前，先照 `docs/DEV_RULES.md` 建当日的实现 journal。
- 平台坑一律先查 `docs/PLATFORM_NOTES.md`（尤其取图、补丁、UI 渲染那几条）。
