"""系统行（居中、非气泡）：时间分隔条是它第一个真实来源。"""
from __future__ import annotations

from typing import List

from .base import Block, Message

KIND = "system"


def render(msg: Message) -> List[Block]:
    label = msg.text.strip() or "—"
    return [Block("row", msg.side or "system", text=label)]
