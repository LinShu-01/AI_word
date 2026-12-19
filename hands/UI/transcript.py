"""UI.transcript —— 聊天消息流：一帧 → 若干可视块（Block）。

它**刻意不认识任何具体消息类型**：文本/图片/系统行/将来的礼物卡片全走注册表分派。
旧项目的反面教材是把这些都写进一个 3700 行的 ChatWindow，于是"加一种卡片"要改主窗。

时钟可注入：时间分隔条（微信那种）需要知道"上一条几点"，但渲染逻辑不该被真时钟牵着走。
"""
from __future__ import annotations

import time
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

from brain.transport import protocol

from .Messages import RendererRegistry, default_registry
from .Messages.base import Block, Message


class Transcript:
    def __init__(self, registry: Optional[RendererRegistry] = None, log: Callable[..., None] = print,
                 clock: Optional[Callable[[], float]] = None, gap_seconds: float = 300.0):
        self._log = log
        self._reg = registry if registry is not None else default_registry(log)
        self._clock = clock or time.time
        self._gap = gap_seconds
        self._last_ts: Optional[float] = None
        self._blocks: List[Block] = []

    @property
    def blocks(self) -> List[Block]:
        return list(self._blocks)

    def clear(self) -> int:
        """换存档：清掉整条消息流（返回清掉的块数）。上一档的对话不该出现在这一档的窗口里。"""
        n = len(self._blocks)
        self._blocks.clear()
        self._last_ts = None
        return n

    @property
    def registry(self) -> RendererRegistry:
        return self._reg

    def ingest(self, frame: Dict[str, Any]) -> List[Block]:
        """吃一帧，返回这一帧新增的可视块（含可能的时间分隔条）。"""
        kind = protocol.render_key(frame)
        side = protocol.sender_side(frame)
        if not kind or not side:
            self._log(f"[ui] 帧缺 msg_kind/side（{kind!r}/{side!r}）→ 可见占位行，不静默吞")
            return self._push([Block("unknown", side or "system", text="这条消息缺类型标记，未能渲染")], frame)

        now = self._clock()
        out: List[Block] = []
        if self._last_ts is not None and self._gap and now - self._last_ts >= self._gap:
            out += self._reg.render(Message("system", "system", {"text": self._stamp(now)}))
        self._last_ts = now
        out += self._reg.render(Message(kind, side, frame))
        if not out:
            self._log(f"[ui] {kind} 帧未产出可视行（内容为空）")
        return self._push(out, frame)

    def _push(self, blocks: List[Block], frame: Dict[str, Any]) -> List[Block]:
        npc_id = str(frame.get("npc_id", "")) if isinstance(frame, dict) else ""
        for b in blocks:
            if not b.npc_id:
                b.npc_id = npc_id
            self._blocks.append(b)
        return blocks

    def _stamp(self, now: float) -> str:
        prev = datetime.fromtimestamp(self._last_ts or now)
        cur = datetime.fromtimestamp(now)
        # 跨天要带日期，同一天只给时分（微信就是这么分的）
        return cur.strftime("%m-%d %H:%M") if prev.date() != cur.date() else cur.strftime("%H:%M")

    def render_text(self) -> str:
        """把消息流倒成文本——Python 桩阶段的"窗"。C# 侧换成按 role 挑控件，Block 不变。"""
        lines: List[str] = []
        for b in self._blocks:
            who = {"player": "我", "npc": b.npc_id or "对方", "system": ""}.get(b.side, b.side)
            if b.role == "row":
                lines.append(f"———— {b.text} ————")
            elif b.role == "unknown":
                lines.append(f"! {b.text}")
            elif b.role == "media":
                lines.append(f"[{who}] {b.text}  {'  '.join(_label(i) for i in b.items)}")
            else:
                lines.append(f"[{who}] {b.text}")
        return "\n".join(lines)


def _label(item: Dict[str, Any]) -> str:
    name = str(item.get("name", "?"))
    count = item.get("count")
    return f"{name}×{count}" if count else name
