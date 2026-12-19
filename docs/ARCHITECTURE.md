# 架构

## 数据流（一条玩家消息的一生）

```
玩家在游戏里操作
  → hands/Bridge (C# WS 客户端) 发 player_message 帧
  → brain/transport 协议层收帧 → 回合调度
  → brain/agent 跑一个回合（组上下文 → 调模型 → 需要就发 tool_call）
  → tool_call 回 hands/ 执行（只读或改游戏世界，主线程）→ 结果回大脑
  → 产出 npc_reply → 发回 C# → hands/UI 渲染
```

## 模块边界（刻意拆细，别长成巨型类）

### brain/（Python 大脑）
- `agent/` —— 对话回合、记忆、上下文投影（L1 差分段）。
- `tools/` —— 工具注册表 + schema。**加工具 = 加一条注册**，不改调度。
- `actions/` —— **玩家**能点的动作清单（与 tools 区分：tools 给模型用）。用户可编辑 JSON + 校验 + 补齐。
- `llm/` —— 模型档位（`registry`，玩家可编辑）、上下文裁剪（`context`）、上游调用（`client`）、编排（`service`）。
  **密钥只活在大脑侧的 `model_keys.json`**，下发给双手的快照只有 `has_key`。
- `transport/` —— **拆三块，别写成一个 2600 行的 ws_channel**：
  - `protocol.py`：消息帧的定义/编解码（唯一协议事实源）。**路由键 `event` 与渲染键 `msg_kind` 都在造帧处定**，
    UI 侧只查表、不猜类型（旧项目带附件的消息在 UI 里靠 `if images` 现推，改一处漏一处）。
  - `scheduler.py`：回合并发/锁/节流（谁在跑、排队、忙态）。
  - `rpc/`：各功能的请求处理分文件（gift.py / contact.py / intel.py…），别堆一个 handle_request 大 switch。
- `storage/` —— 持久化，写用户数据根（更新不覆盖）。`paths.data_root()` 是唯一来源，`AI_WORD_HOME` 可覆盖。
- `config/` `prompts/` —— 配置白名单 + 可编辑提示词。

### hands/（视图模型层：渲染器与投影，Python 侧）

> 名字里的"双手"指的是职责（决定画什么），不是运行位置。真正碰游戏 API 的那一半在 `csharp/`。

- `GameAdapter/` —— **所有"猜游戏 API"的地方都关在这**：取物品图标、探字段、找动作类方法。
  统一"探测 + 降级 + 留痕"，猜错返回 null/默认值并打日志，**绝不让不确定性渗进业务/UI 代码**。
- `Patches/` —— Harmony 补丁。每类补丁一个文件、独立 try；注册失败只记日志不抛穿。
- `UI/` —— **一个小面板/卡片一个文件**（旧项目 ChatWindow 3700 行的反面）：
  - `UI/Messages/`：**消息类型渲染器**，一种消息一个文件（text/image/system，Phase 3 加 gift_card）。
    渲染器只产出视图模型 `Block(role, side, text, items)`，**不碰坐标与对齐**（布局属窗的决定）。
  - `UI/transcript.py`：消息流。只按 `msg_kind` 查注册表分派，**不认识任何具体消息类型**。
  - `UI/Contacts/`：左栏会话列表（预览 + 未读红点）。未读属视图状态，**不进 protocol**。
  - `UI/ToolBox/`：「＋」功能盒，只渲染 `key/label/icon`；未接线的动作出可见回执。
  - 渲染（画行/气泡/卡片）、交互（事件回调）、布局（坐标）尽量分离。
  - 浮层（礼物卡片、选物面板、附件条）各自成类，通过一个小的"注册表"回写状态（见 GiftCards 那种粒度）。
- `Bridge/` —— WS 客户端 + 主线程调度器。

## 扩展点（加功能的标准姿势）

| 要加的东西 | 动哪里 | 不该动的 |
|---|---|---|
| 一个新工具 | `brain/tools/` 注册一条 | 调度、UI |
| 一个新的玩家主动动作 | 用户数据根的 `actions.json` 加一条（`brain/actions/`） | 面板代码——`ToolBoxPanel` 只读 key/label/icon |
| 一个新界面型动作（如赠送选物） | `box.register_panel(key, handler)` | 功能盒本体 |
| 会话列表多一种预览形状 | 该消息的渲染器（返回对应 role 的 Block） | `hands/UI/Contacts/`（它只认 Block.role） |
| 一段新上下文（如某类记忆） | `brain/agent/` 加一个 provider 差分段 | 工具表（摘表会废前缀缓存） |
| 一个新 UI 浮层 | `hands/UI/` 新增一个文件 | 已有的巨型类 |
| 一个新的模型档位 | 用户数据根的 `models.json` 加一条（`brain/llm/registry.py` 校验） | hub 路由、client——它们只认 `active()` 的形状 |
| 一种新消息（如礼物卡片） | `hands/UI/Messages/` 加一个渲染器 + `default_registry` 一行注册；造帧处定 `msg_kind` | `transcript.py`、`ws.py`、hub 的路由 |

## 前缀缓存纪律（省 token 的架构级约束）

- **工具表恒定**：只读工具"关掉"时不摘表，在 executor 里返回明确 error——摘表会让上游前缀缓存全废。
- **上下文分段差分**：稳定段（世界事实、身份）变化极少 → 走缓存；易变段每轮重算。
- 新增上下文段时先想：它是稳定的还是易变的？放错地方 = 每轮烧钱。
