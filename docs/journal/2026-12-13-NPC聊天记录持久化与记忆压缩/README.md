# NPC 聊天记录持久化 + 记忆压缩（上下文条）

## 需求原话（2026-12-13）

> 每次玩家进存档后，都能看到之前和 npc 的聊天记录，就像微信里聊天一样，可以随时翻出聊天记录。
> 存储位置默认在 C 盘，也可更改存储路径——这也是"记忆"。
> 需要记忆压缩功能，像 Qoder 一样：参考目前上下文多少？点击即可压缩。
> 压缩方式参考人脑的时间记忆机制。

## 已确认口径（AskUserQuestion）

1. **按存档隔离**：记录跟着存档身份（world = 玩家 unitID）走。重进同一存档 → 全量可翻；
   换到别的存档 → 看到的是那个存档自己的记录。落盘保留现有"内存清档"语义，只是清之前先存、回来时再取。
2. **只压模型记忆**：聊天记录本身永远完整落盘，微信式翻阅不受压缩影响；
   压缩只改变"喂给模型的内容"（原文 → 摘要）。
3. **聊天页顶栏 + 点击压缩**：标题栏常驻一条"上下文 xx%"（仿 Qoder 输入框旁的用量条），
   点一下即触发压缩；压缩动作与回执都发生在聊天页。

## 现状（调研结论，勿再翻）

- 历史只在内存：`brain/agent/dialogue.py` 的 `history`；换存档 `_maybe_reset_world`
  （`brain/view/session.py`）清 agents/transcript/contacts 三处，无落盘可恢复。
- 落盘仅四类：actions/models/keys/prompts，全在 `%LOCALAPPDATA%\AI_word`（`brain/storage/paths.py`，
  `AI_WORD_HOME` 可覆盖）。**没有聊天存储路径配置**。
- 上下文只有截断：`brain/llm/context.py` 超预算从最老丢、最多 40 条；无摘要压缩
  （`prompts/store.py` 文件头明说 compaction 机制还没有，给了才"编辑不生效"）。
- 存档身份链现成：`NpcProbe.Collect` 取玩家 unitID → `npc_list` 帧 `world` 字段（15 秒节流）。
- C# 无场景钩子，"进存档"的判据就是 world 从无到有（`Painter.TryScanNpcs` / session 侧首次非空 world）。

## 设计

### 存储（brain/storage/chat_store.py，SQLite）

- 每存档一个库：`<聊天目录>/<world 安全化>.db`。world 含非法字符只替换不拒（日志留痕）。
- 表：
  - `messages(seq, role, text, items_json, ts)` —— 原文永不删，压缩只推进覆盖水位。
  - `sessions(npc_id, name, relation, summary, covered_seq, last_ts)` —— 每位 NPC 的会话状态。
- 默认目录 = 数据根 `chats/`（Windows 即 C 盘 `%LOCALAPPDATA%\AI_word\chats`）；
  可改：数据根 `settings.json` 的 `chat_dir`，设置页读写（存储归大脑，C# 只是入口——
  避免两侧各存一份路径对不上）。
- 失败可见：建库/写盘/读盘失败 → 日志一行 + 系统回执，聊天本身不受影响（落盘是增强不是依赖）。

### 回放的挂载点

- 换档（world 变化或大脑重连）：内存照旧清空，但 `hub.bind_world(world)` 后按需恢复——
  `_agent()` 首次触达某 NPC 时从库里读「摘要 + 未覆盖原文」进内存；
  `open_npc` 时把该 NPC 最近 N 条渲染成 Block 下发（历史气泡），"加载更早"分页前插。
- 通讯录：`sessions` 表带 name/relation，进档即可回填左列，不等 15 秒扫描。
- 落盘时机：`DialogueAgent.turn` 成功后经回调 `persist(role, text, items)` 写库——
  和"失败不留假记忆"同一条纪律：模型没回话，玩家那句照样落（他确实说过）。

### 记忆压缩（人脑时间衰减模型）

- 分级保留：越新的记忆越具体。
  - 最近 `KEEP_RECENT=12` 条：逐字保留（短期记忆）；
  - 更早的未覆盖消息：折进一段滚动摘要（长期记忆），摘要本身再超预算时先压摘要（细节自然模糊）。
- 触发：
  - 手动（点顶栏上下文条）：立即把可压部分折进摘要；
  - 自动兜底：`build_messages` 超预算要丢原文时，先压后丢——被丢的进摘要而不是消失。
- 压缩用当前档位模型跑一次「前情提要」请求；模型不可用时给可见回执，不假装压过。
- 拼装位置（前缀缓存纪律）：摘要**并入 system 尾部**（不另起中段消息——部分上游不认对话中间的
  system）。摘要只在压缩那一刻变，比逐字对话稳定，缓存语义天然成立。
- 上下文占用 = 本轮实发字符 / 档位预算，`context_usage` 帧推给顶栏；压缩后立刻重推。

### 帧协议新增（protocol.py 唯一事实源，两侧同步）

| 帧 | 方向 | 字段 |
|---|---|---|
| `context_usage` (chrome) | brain→hands | npc_id, used_pct, msgs, covered, chars |
| `compress` | hands→brain | npc_id |
| `history` (chrome) | brain→hands | npc_id, blocks[], has_more, oldest_seq |
| `req_history` | hands→brain | npc_id, before_seq, limit |
| `chat_dir_get` / `chat_dir_set` | hands→brain | path（回执走 system_note + chat_dir 帧） |
| `chat_dir` (chrome) | brain→hands | path, default |

### 交互状态机（顶栏上下文条）

```
[显示 xx%] --点击--> [记忆整理中…（禁用点击）] --成功--> [显示 yy%] + 系统行「已回顾前 N 句，压成 M 字摘要」
                                        --失败--> [显示 xx%] + 系统行「没压成：<原因>」
（无对话记录时点击 → 系统行「还没有聊过，没什么可压」）
```
- 0% 也显示（否则玩家不知道这条能不能点）；模型回合进行中点击 → 排队回执不静默。

### 设置页

- 新增「聊天记录存放目录」行：显示现值（未设置时显示默认路径 + "默认"标记）、
  输入框改路径、保存 → 大脑校验（绝对路径、可建目录、可写）→ 回执带新路径；
  迁移不做（改路径 = 新记录去新目录，旧库留在原地并在回执里说清）。

## 测试 / 冒烟

- 契约测试（tests/test_chat_store.py 新增）：
  - 写入→reset→bind_world→history 完整回放；换 world 不串档（变异：删 bind → 红）。
  - 压缩后：raw 仍在库、covered 前进、build_messages 用摘要不用被覆盖原文。
  - 落盘失败（目录不可写）→ 聊天照常 + 有回执，不崩。
  - 分页 has_more/oldest_seq 正确。
- 真机冒烟（做完跑；唤出面板按玩家设的键，默认 F7，**本机 config 实际是 Q**）：
  - [x] 真机：面板连上大脑（"已连接"）、进档左列有人、气泡上屏、设置页出现目录小节（10:2x 截图）
  - [ ] 真机：目录框可见可编辑（Well 遮挡修复待投放）→ 保存回执带新路径、目录里出现 `<world>.db`
  - [ ] 聊几句 → 退出存档重进 → 左列有人、点开见历史气泡、能翻更早
  - [ ] 换另一个存档 → 看不到上一档记录；换回 → 又都在
  - [ ] 顶栏百分比随对话增长；点击 → 整理中 → 下降 + 系统行
  - [ ] 设置页改路径 → 新记录落新目录（目录里出现 <world>.db）
  - 没验的：存档被删后 unitID 复用串档（概率低，记录接受此风险）、多开实例并发写库

## 实现补记（收口时）

与设计的差异（都朝"更不坏"改）：
- 摘要**并入 system 尾部**，不再另起中段消息（部分上游不认对话中间的 system）；缓存语义反而更对。
- 水位 `agent.covered` 统一为**内存条目数**；库里的 `covered_seq` 只是恢复游标，恢复段整体在摘要之外。
- `boot` 多推一帧 `chat_dir`（设置页一打开就有初值）。
- Python 桩（`HandsBridge.wait_reply` / `WsHands.roundtrip`）按 `is_chrome` 分诊新装饰帧，与 C# 同口径。
- 自动兜底触发口径 = 上一轮 service 报过"上下文满了"（`agent.needs_compress`），下一句开口前折摘要。

验证记录：
- 全量 Python 177 通过（新增 `tests/test_chat_store.py` 18 条）。
- 变异校验五连，全部红：删落盘 `_save` / 删摘要注入 / 删 open_npc 回放 / 删回合用量帧 / 压缩器罢工。
- `dotnet build`（主工程 + harness）0 警 0 错。
- 测试隔离：`tests/conftest.py`  autouse 把 `AI_WORD_HOME` 指到 tmp，聊天库不再写真实用户目录。

## 真机第一轮（12-13 10:2x，用户截图）

**通了**：F7 开面板、右上"已连接"、通讯录进档即有人（逍遥散仙/仇人妻子/步思菱）、
玩家气泡上屏、标题行「上下文 —（可点）」已出现、设置页出现「聊天记录存放目录」小节。

**坏了**：目录输入框整块深灰、看不到字也改不了（用户圈图）。根因两处叠加：
1. **Well 建晚盖死输入框**：我在 `OpenSettings` 里先 `MakeInput` 后 `Well`——UGUI 后建的兄弟
   画在上层，一块青竹 `InkDim`(0.40,0.48,0.43) 板糊在框上，字/光标/点击全被压住。
   旁边的气泡色框走 `Field()`（Well 先建）所以没事。**教训：摆位重叠的兄弟节点，创建顺序=渲染顺序，
   背板类永远先建**（应进 PLATFORM_NOTES）。
2. **InkOn 阈值盲区**：`grayscale>0.55` 判浅底深字，青竹白底 (0.97,0.99,0.97) 算出 0.547
   掉进深底分支配近白字——没有板子也会字隐形。

**修复**（已编译 0 警 0 错，待投放）：Well 挪到框前建 + 目录框显式压深字色；
`UiKit.InkOn/InkDimOn` 阈值 0.55→0.50（夜读 0.215 不受影响）。

**没验的**：修复后真机显示与编辑、保存回执；点击压缩、翻页、重进存档回放仍未走到。

**修复投放**（10:40，用户关游戏后）：`pack_mod.py` 完成——游戏包 DLL md5 `f21e7720…`
与 `csharp/bin/Release` 构建产物一致、`ModCode/dll/` 仅一个 DLL、exe 不变（`8070a9b3…`）。
这份 DLL 同时含本线的 Well 遮挡/字色修复与提示词线的热键文案。待用户重开游戏复验：
目录框可见可编辑 → 保存回执 → 点击压缩 → 翻页 → 重进存档回放。

## 真机第二轮（12-13 10:50，记忆条改版）

用户对照 Qoder 截图提的口径：进度条形状（实心=已用、斜纹=余量），右侧文字「压缩上下文」。
- 改版：标题行 128×18 的条 + 墨色填充 + 五条 24° 斜纹随水位挪动 + 右侧文字；整条含文字可点。
  斜纹用"建一次、SetActive 挪位"而不是建/销——Destroy 帧末生效会留幽灵叠影（§一.2）。
  无数据显示「压缩上下文（—）」；点击后文字变「记忆整理中…」，斜纹收起。
- 投放：DLL md5 `6ce51cfd…`（10:50），exe 不变；`test_view_session` 双侧帧名契约 17 绿。
- 没验的：改版后的真机观感（斜纹密度、条与标题的视觉平衡）——重开游戏看效果。

## 部署记录（12-13 10:22，游戏关闭后）

- 停掉 8799 残留源码大脑 → `pack_brain.py` + `pack_mod.py` 出包投放。
- 第一次 pack_brain 产物是坏包（`--clean` 并发竞态，归档缺 `base_library.zip`，
  症状 `No module named 'encodings'`）；全新 workpath 重打后完好。
- 包内 exe 离线冒烟：boot 帧序列 `[boot, prompts, chat_dir]`、`chat_dir_get` 回默认 C 盘路径。
- 最终判据：游戏包 `MOD_DngScv.dll` md5 `15c09242…` = 构建产物；`AIWordBrain.exe` md5 `8070a9b3…`
  = dist 副本。**游戏内唤出键（本机 Q）+ 记忆功能真机冒烟未做**（清单见上）。

## 决策记录

- 为什么 SQLite 不 JSONL：分页/水位/会话状态都是查询形状，JSONL 全量重写随聊天记录线性变慢。
- 为什么按存档隔离不跨档：unitID 换档即失效（PLATFORM_NOTES §通讯录.48），跨档认人=串档事故的源头。
- 为什么路径设置放大脑侧：写库的是大脑；C# 存一份会出现"改了设置大脑没挪"的双源分裂。
- 压缩只动模型记忆不动落盘：玩家要的是微信（原文永远在），模型要的是省窗（摘要够用）。
