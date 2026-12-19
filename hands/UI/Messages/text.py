"""文本气泡（微信里的普通对话）。"""
from __future__ import annotations

from typing import List

from .base import Block, Message

KIND = "text"


def render(msg: Message) -> List[Block]:
    text = msg.text.strip()
    if not text:
        # 空文本不占一行——但 transcript 会为一帧零产出留日志，不静默。
        return []
    return [Block("bubble", msg.side, text=text)]
