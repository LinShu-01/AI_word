# 上下文假满文案修复 + 40 条上限放宽（2026-12-13 21:1x）

## 问题（有实据，不是猜）

玩家截图：才聊几句，气泡里就冒出「上下文满了，早先 1 条 没带给模型」，而顶栏同时显示
「压缩上下文 1%」——两句当面对打。

只读查用户库 `C:/Users/boy/AppData/Local/AI_word/chats/TruSly.db`（`mode=ro`，没碰正在用的 DB）：

- 李秋水 `npc=xlAnX5`：**47 条消息**、`covered=0`、`summary` 563 字。
- `history_for_agent` 把 47 条全喂给 `build_messages` → `to_chat` 合并连续同一方 →
  `context.py:114` 的 `body = full[-MAX_TURNS_KEPT(40):]` 砍掉最老的那些 → `dropped>0`。
- `service.py:53` 于是打出「上下文满了…」。

**结论**：触发的是**条数硬上限 40**，不是字符预算（1% 空得很），也不是压缩水位 bug。
文案「上下文满了」在撒谎——旧话并没丢，下一句开口前会被折进摘要。

## 改法（用户拍板 ①+②）

### ① 文案与内部信号解耦（关键，不能只改字符串）

`hub.py:331` 靠 `if "上下文满了" in r.note` 置 `needs_compress`，触发下一句开口前的自动压缩。
**直接改文案会把这条内部信号一起改断，自动压缩就废了**——比原问题更糟。

所以：

- `brain/llm/base.py` 的 `Reply` 加字段 `truncated: int = 0`——结构化记录"这轮裁了几条"，
  语义和 `usage_pct`/`sent_msgs` 一样是给内部看的，不进气泡。
- `service.py`：`out.truncated = dropped`；玩家文案改成「较早的话已收进记忆，最近的都带上了」
  （诚实：旧话确实会进摘要，不是丢）。只在 `dropped>0` 时给。
- `hub.py`：触发判断改成 `if getattr(r, "truncated", 0) > 0`，不再读 note 文字。
  `needs_compress` 那条自动压缩提示文案保持原样（那是压缩真发生了，措辞没错）。

兼容：外部 stub engine（测试里一大堆）返回的 `Reply` 不带 truncated → 默认 0 → 不触发压缩。
旧测试 `_FailingNoteEngine` 那种靠文案触发的桩会失效——**这是故意的**，测试要改成带
`truncated=3`，正好证明"信号不再依赖文案"。

### ② 放宽条数上限

`context.py:22` `MAX_TURNS_KEPT 40 → 80`。字符预算裁剪逻辑（`avail`/`budget_chars`）原样兜底，
所以放宽不会撑爆窗口——只是让"条数假满"在正常聊天里几乎不再出现（80 条≈40 轮）。

## 刻意不碰

- C# `StreamRows=14` / 翻页按钮（用户本轮只选 ①+②，③ 暂缓）。
- 字符预算、`lean()`、提示词库、功能盒 A 组、异步推帧那几段。
- 压缩本身（`compressor.py`/`hub` 压缩流程）——它工作正常。

## 验收口径

1. `service.py` 产出的 note 不再含"上下文满了"（用假 engine 或真 build_messages 造 dropped）。
2. `hub.handle` 在 `Reply(truncated=3, note="随便写点")` 时仍置 `needs_compress` 并自动压缩；
   在 `Reply(note="上下文满了…")` 但 `truncated=0` 时**不**触发——证明解耦。
3. `MAX_TURNS_KEPT==80`；超 80 条仍会 dropped（有上限，不是无限）。
4. 全量 pytest 绿、dotnet build 0 警 0 错；变异验证改回文案判断/去掉 truncated 必须红。
5. 真机（投放后）：47 条那位不再冒"上下文满了"；若真到 80 条，文案是诚实的人话。
