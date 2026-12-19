# 2026-12-19 · 「收到不认识的帧：system_note」：自动压缩提示要经渲染链出 ui_render

## 用户原话
> 顺便把「收到不认识的帧：system_note」也修了吧，让自动压缩提示能正常渲染。

（此前 10:0x 截图里，聊天流里一串「收到不认识的帧：system_note」；旁边才是「已建分类「测试」」等正常行。）

## 根因
`hub._turn` 里自动压缩的两条提示是 `protocol.system_note(...)`，放进 `pre` 列表；
流式路径（有 `sink`）用 `sink(f)` 直接推：

- `hub._turn`：`if sink is not None: for f in pre: sink(f)`；`out` 里 `+ ([] if sink is not None else pre)`。
- 而 `session.on_frame` 给 hub 的 `sink` 是**裸的 `push`**（= `emit` 或 `out.append`），
  **不经过 `self._emit` 的渲染链**（`_emit`：chrome 原样放行；其余 → `_show` → transcript → `ui_render`）。
- C# 只认 `ui_render` 的 Block；收到裸 `system_note` 事件 → `收到不认识的帧：system_note`。

（`npc_typing` / `npc_append` 是 chrome，裸推没问题；只有 `system_note` 这类非 chrome 的会被打回来。）

## 修（`brain/view/session.py`）
`on_frame` 里加一个走渲染的 sink 包装，三处 `sink=push` 全换成它：

```python
def sink_out(f):
    send(self._emit(f))   # chrome 原样；system_note → _show → ui_render 块
```
→ `hub.handle(synthetic, sink=sink_out)`（动作结算）、`hub.handle(shown, sink=sink_out)`（原生赠礼）、
`hub.handle(frame, sink=sink_out)`（玩家发言）。

## 验证
- 新 `tests/test_chat_store.py::test_proactive_fold_notice_is_rendered_not_raw_system_note`：
  长历史 → 自动压缩；带 `emit` 的流式路径上 `sent` 里**没有** `system_note` 事件，
  且「先把旧话收进记忆」「已自动回顾」出现在 `ui_render` 的 blocks 文本里。
- 全量 **673 passed**。

## 投放（12-19 10:4x，游戏进程 0）
- 仅大脑改（Python）：`pack_brain` → `099e4edf…`（11127247 B）四处一致（dist / dist包 / 官方包 / `Mods`），冒烟 OK；
- DLL 未变（仍 `49768213…` / `53c51cb1…`）；`test_brain_bundle`+`test_dual_channel` 13 passed。

## 没验的
真机：长聊触发自动压缩时，聊天流里应出现正常居中的系统行「已自动回顾 N 句 → 摘要 M 字」（或「先把旧话收进记忆…」），
不再有「收到不认识的帧：system_note」。
