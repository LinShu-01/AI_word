# Phase 1 · 消息渲染器骨架

## 需求原话

用户要在旧项目 `agent_loop` 之外自建同类项目（`E:\AI_word`），赠送系统按
[移植蓝图](../2026-12-12-赠送移植蓝图/README.md) 分期走。Phase 0（最小闭环）已跑通。
本轮用户回话只有一个字：**「行」**——同意我提的顺序：先做 Phase 1，LLM 接缝稍后。

蓝图里 Phase 1 的定义：**文本 / 图片 / 系统行三类消息走"注册表分派"，聊天窗不再是巨型类**。

## 这一层要防的病（来自旧项目）

- `ChatWindow` / `ChatPresenter` 各 ~3700 行：每种消息的形状都写进主窗，加一种消息就改主窗。
- 赠送卡片当年是散在 ChatWindow 里的一堆 `Append*`，改一处碰全局。

## 决策

1. **两级键分离**：`event` 是**路由**键（brain 的 hub 用它分派），`msg_kind` 是**渲染**键
   （hands 的注册表用它选渲染器）。旧项目两者混在一个 `ws_channel` 大 switch 里。
2. **渲染器只产出内容结构（Block），不碰坐标/对齐**：布局是窗（将来是 C# 侧控件）的事。
   这样蓝图 §6 里那个未决问题（礼物卡片出向/入向要不要左右分侧）不会渗进渲染器层，
   以后改对齐不动任何渲染器。
3. **每个渲染器自己认识自己的字段**：`Message.items(field)` 由渲染器挑字段名
   （image 读 `images`，Phase 3 的卡片读 `gifts`）。transcript 不做"猜字段"的归一化，
   避免旧项目那种一处映射错、处处错。
4. **未注册的 msg_kind → 可见占位行 + 日志**，不许当空消息吞（DEV_RULES §五）。
   这同时是 Phase 3 的接缝证明：注册 `gift_card` 那天，transcript 一行不改。
5. **系统行的第一个真实来源 = 时间分隔条**（微信式），由 transcript 用可注入时钟产生；
   Phase 1 不在 protocol 里加 `npc_media` / `system_note` 这类**暂时没人发**的帧构造器（不留死代码）。
6. **附件走已有链路**：`player_message.images` 已存在，本轮让 hub 把附件数量记进 agent 记忆
   并在占位回复里体现——这是"附件真穿越了传输"的最小可证伪证据，不是新功能。

## 冒烟清单（本轮为纯 Python 层，真机留到 C# 双手接管那天）

功能：消息渲染器注册表 + transcript 消息流
验到哪：
  - [x] `scripts/smoke_ui.py`：控制台里跑出「我」右、「对方」左、附件条、时间分隔条、未注册类型可见占位
  - [x] 回环链路：带 2 张附件的消息 → 占位回复确认收到 2 张（附件穿越 hub）
  - [x] 真 WS 链路（localhost:8799）：同上，`ws.py` 一字未改
  - [x] 空消息（无文字无附件）在 bridge 就被拦下并有日志，不产生空行
  - [x] 契约变异校验：见下"踩的坑/校验"
没验什么（诚实列出）：
  - 真 Unity 渲染（本轮只有视图模型 Block，没有控件）——要等 C# 侧 `hands/UI/Messages/*.cs`
  - 图标取图（属 Phase 3 + GameAdapter，本轮 Block 里只带 name/count/grade 字符串）
  - 礼物卡片渲染器本身（Phase 3 注册），本轮只证明"未注册时有可见兜底"
  - 会话列表、未读角标（Phase 2）
日志锚点：`[ui] 未注册的消息类型` / `[ui] 帧缺 msg_kind/side` / `[ui] … 未产出可视行` / `[bridge] 空消息`

## 踩的坑 / 校验

- **第一版把 `msg_kind` 恒写成 `text`**（`player_message` 里图省事固定类型）。结果带附件的消息被当纯文本渲染，
  附件条整条不出来。测试 `test_image_message_becomes_bubble_plus_media_row` 先抓到。
  修法：类型在**造帧处**决定——`"msg_kind": IMAGE if images else TEXT`。UI 侧永远不猜。
  （这正是"字段名/判定两侧唯一来源"那条纪律的又一次兑现。）
- `hands/UI/` 起初缺 `__init__.py`，`from hands.UI.transcript import Transcript` 导不进来（已补）。
- **变异即红**（DEV_RULES §四）三发全中：
  | 改坏什么 | 变红的测试 |
  |---|---|
  | 删掉 `image` 渲染器的注册 | image 附件条 / render_text / 真 WS 带图 —— 3 红 |
  | `player_message` 的 `msg_kind` 写死成 `TEXT` | 同上 3 红 |
  | transcript 去掉时间分隔条分支 | 分隔条 / render_text —— 2 红 |
- 变异脚本自己漏了一步：改完 `transcript.py` 忘了备份就还原，靠 grep 发现 `if False:` 残留后手工改回。
  教训：**改前先逐文件备份，还原后 grep 确认**，别信"我记得改过哪几个"。


## 未验证 / 待办

- Block → Unity 控件的映射表（role → 预制件）还没写，属 C# 侧第一轮。
- 渲染器需要不需要"分组连续同侧消息"（微信连续消息省头像）——等真机看效果再定，先不加。
