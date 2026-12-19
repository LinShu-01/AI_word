# 流式回话与「对方正在输入」

玩家原话：**「当玩家按下回车发送信息后，聊天框里面应该立刻出现玩家的信息，然后，下面有一行小子显示对面正在输入，最后流式输出答案」**

## 为什么做

旧形状是"一个回合跑完再回写"：`ws` 读到一帧 → `session.on_frame` 把整条链（含阻塞的模型请求）
同步跑完 → 返回一个帧列表 → 一次性 `send`。后果不是慢，是**看起来像没发出去**：按完回车那几秒
界面一片安静，玩家那句、"正在输入"、答案全在模型说完之后同时蹦出来。

这一条改的是**时机**，不是内容：帧还是那些帧，渲染器还是一个。

## 定稿的时序

| 时刻 | 大脑推的帧 | 双手做什么 |
|---|---|---|
| 回车 | `ui_render(side=player)` | 自己那句立刻上屏 |
| +ε | `npc_typing(on:true, msg_id:t7)` | 气泡下面加一行小字「对方正在输入…」 |
| 模型吐字中 | `npc_append(delta, seq, msg_id:t7)` ×N | 就地往最后那个气泡上接字 |
| 说完 | `npc_typing(on:false, msg_id:t7)` | 那行小字消失 |
| 收尾 | `ui_render(side=npc, msg_id:t7)` | **换掉**那个气泡（不是新起一句） |

`msg_id`（回合号 `t<n>`）是这条链的接缝：增量、开关、最终气泡认同一个号，双手才知道
"这几段字接进哪一句"、"最终这帧该替换谁而不是追加"。

## 传输层：emit / defer

- `serve_brain(..., session=...)` 给每条连接配两个队列：`out`（要下发的帧）+ `turns`（等模型的活）。
  `writer()` 只管发，`worker()` 用 `asyncio.to_thread` 跑那一回合。
  urllib 是阻塞的 —— 让它占着事件循环，玩家下一条消息连"上屏"都等不到。
- `ViewSession.on_frame(frame, emit=None, defer=None)`：给了 `emit` 就**边算边推**，
  不给（回环、单测）就攒成列表返回 —— 老口径一条没改，两套用法共用同一份分支逻辑。
- `emit` 契约是**线程安全**（`loop.call_soon_threadsafe`），因为模型回调来自工作线程。
- 下发失败 = 断了：打一行日志并关连接，不把帧堆在没人取的队列里假装还在聊。

## 流式那一段：节流与坏行

`OpenAICompatClient.chat(..., on_delta)` 才置 `stream:true`；不给回调就还是整段返回
（占位回复、单测、上游不支持时都走老路）。`_stream()` 读 SSE：

- `FLUSH_CHARS = 12` / `FLUSH_SECONDS = 0.09` —— 一个 token 一帧会把界面打进布局地狱，
  也会把 WS 变成每秒几十条小帧。攒够字数或到点才发一段，手感仍是"在打字"。
- `reasoning_content`（思考模型）不是正文，跳过；非 `data:` 行（心跳注释）静默跳过；
  `data:` 后面不是 JSON 才计数并打日志。
- **中途断开保留已到的字** + 一行 `话没说完（上游断了：…）` 的系统行。玩家已经看见的字不许吞回去。
- 最后仍会来一条全文 `npc_reply`：增量途中丢一帧不该让玩家永远看到半句话。

历史里仍然只记**整句**（`DialogueAgent.turn` 的注释钉住了）：一段一段塞进去，下一轮模型会把自己
没说过的半句当成自己说过的。

## 双手侧：只长最后一个气泡

`Painter` 加 `_npcThinking`（不能叫 typing，`_typing` 已经是"玩家在输入框里打字"）+
`_streamBlock/_streamId/_streamSeq` 一组状态。三条规矩：

1. **第一段增量新建的那个"半成品"气泡挂进 `_streams` 的 Block 列表**，不画浮层。
   整屏重建（换人、换主题、来新消息）也从它读 —— 玩家在模型说话间点开别人再回来，话还在往下长。
2. **后续增量走快路径 `GrowStream()`**：只重排那一个气泡的行、改它和 `_streamContent` 的高度。
   走 `Rebuild()` 的话左栏 60 行会话项要跟着重造，一秒十次这么干界面就只剩重建了。
3. 增量**不算未读、不刷左栏预览**（那是正式气泡的事）；滚动只在"本来就在底部"时跟着贴底，
   玩家翻上去看历史时不把他拽回来。

`ThinkingSeconds = 45` 是兜底：大脑断了或那一回合整个抛了，那行字不能一直挂着。

## 顺手抓到的一个真 bug（记下来，因为它只会在这种改动里出现）

改成推送式之后，`on_frame` 的**返回值没人接了**（传输层只信 `emit`）。`npc_list` / `open_npc` /
`system_note` 三条分支还是 `return self._sync_known(...)` 这种写法，于是 contacts 帧在真机上
**凭空消失**——左栏要等下一次 15 秒扫描才有东西。是 harness 那条"没等到 contacts 帧"抓的，
纯 Python 单测看不出来（列表模式返回值仍然是对的）。

修法：这几条分支一律 `send(...)` 再 `return out`，并在 docstring 写死"传了 emit 之后返回值没人接"。
补了 `test_state_frames_reach_the_client_not_just_the_return_value`（真 socket 上验）。

## 验证

- `python -m pytest tests -q` → **131 passed**（新增：SSE 节流 / 坏行留痕 / 断在半路保留已见的字 /
  空流不许装成正常回复 / hub 推帧顺序 / 增量不进记忆 / 占位回复也有"正在输入" /
  推送顺序（defer 那件活没跑时玩家那句已出）/ WS 上状态帧不丢 / 两侧帧名对齐）。
- harness（真 braind + 真千问 Flash）→ **18 项检查 0 项失败**，到达顺序实打实是
  `ui_render npc_typing npc_append×6 npc_typing ui_render`，且"增量拼起来 = 最终那句"。
- 部署：`pack_mod.py` → DLL md5 `d86eebcde2fefb1e606a92eb530f072b`，清单 md5 未变。

## 没验的（要实机）

1. **快路径在 IL2CPP + 真 Canvas 下的观感**：`GrowStream` 复用/新建行 `Text` 的抖动、
   气泡每帧重算网格的实际开销 —— 离线 harness 完全不画界面，这条只能上手看。
2. **滚轮与贴底的打架**：`PinStreamScroll` 用 `verticalNormalizedPosition > 0.02` 判"玩家在上看历史"，
   而滚轮归谁这事本身还挂在 `[wheel]` 探针上没定论。
3. **上游不流式时的降级形状**：这个地址（DashScope 兼容模式）支持 `stream`，别的玩家填的地址
   若不支持，`_stream` 会回"上游流式回了空（可关掉流式）"—— 目前没有"关掉流式"的开关，
   真遇到再说，别提前加。
4. 45 秒这个数：上游偶尔思考很久会误收那行字，需要真机样本定。
5. `MaxBlocks=200` 截断与流式气泡同时发生时（`RemoveAt(0)` 不动尾部，逻辑上安全），没实测。
