# NPC 聊天记录持久化与记忆压缩

> 现状文档：这功能现在怎么工作。设计沿革见 `docs/journal/2026-12-13-NPC聊天记录持久化与记忆压缩/`。

## 一句话

聊天记录按存档落盘（SQLite），重进存档可微信式翻阅；喂给模型的旧对话可折成滚动摘要，
入口是聊天面板标题行的"上下文 xx%"条（点击即压）。

## 数据在哪

- 默认目录：`%LOCALAPPDATA%\AI_word\chats\`（Windows 即 C 盘）；每存档一个库 `<world>.db`，
  `world` = 玩家 unitID（`NpcProbe` 采集，随 `npc_list` 上报）。
- 可改：设置页「聊天记录存放目录」→ 大脑 `settings.json` 的 `chat_dir`（保存时校验绝对路径+可写）。
  改目录只影响新记录，旧库留在原地。
- 表：`messages`（原文，永不删）、`sessions`（name/relation/summary/covered/last_ts）、`meta`。

## 进存档后发生了什么

1. 首个非空 `world` 上报 → `hub.bind_world`：内存清空语义不变，但聊天库接上；
   库里聊过的人直接回填左列（不等 15 秒扫描）。
2. 首次触达某 NPC → 从库里恢复模型记忆（摘要 + 未覆盖原文）。
3. 每条真实发生的消息（含失败回合里玩家那句）写库一次。
4. 点开某人 → `history` 帧把最近一页记录渲染成 Block 前进气泡流；
   顶部"加载更早的消息"按 `before_seq` 分页。

## 记忆压缩（人脑时间衰减）

- 分级：最近 12 条逐字（短时记忆）；更早的由当前档位模型折进一段滚动摘要（长时记忆）；
  摘要超 1200 字再压摘要（回忆的回忆，细节自然再糊）。
- 触发：点顶栏记忆条（手动）；上一轮发生过截断 → 下一句开口前自动折（兜底，不再无声丢旧话）。
- 注入：摘要并入 system 尾部（只在压缩那一刻变，比逐字对话稳定，前缀缓存成立）。
- 顶栏百分比 = 本轮实发字符 / 档位预算，每回合随 `context_usage` 帧刷新。

## 失败可见

- 库打不开/写失败/读坏：日志一行 + 系统回执，聊天照常（落盘是增强不是依赖）。
- 没模型点压缩：回执"压不了记忆"；模型没回话：回执"没压成"，绝不谎称压过。
- 目录校验不过：回执带原因，不改值。

## 关键代码位置

- `brain/storage/chat_store.py`、`brain/storage/settings.py`
- `brain/llm/compressor.py`、`brain/llm/context.py`（摘要注入 + used_pct）
- `brain/transport/hub.py`（bind_world / _compress / history_rows / emit_usage）
- `brain/view/session.py`（换档绑定、open_npc 回放、_history_frames）
- `csharp/ui/Painter.cs`（记忆条 / TakeHistory / 加载更早）、`csharp/ui/MenuPanel.cs`（目录设置）
