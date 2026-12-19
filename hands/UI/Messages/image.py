"""图片/附件条。Phase 3 的礼物卡片会长得很像它，但那是**另一个渲染器**（读 gifts 字段）。"""
from __future__ import annotations

from typing import List

from .base import Block, Message

KIND = "image"


def render(msg: Message) -> List[Block]:
    out: List[Block] = []
    caption = msg.text.strip()
    if caption:
        out.append(Block("bubble", msg.side, text=caption))
    pics = msg.items("images")
    if pics:
        # 只带名字/数量/品质这些字符串字段；取图与着色属 GameAdapter + C# 控件，不在视图模型里。
        out.append(Block("media", msg.side, text=f"图片×{len(pics)}", items=pics))
    return out
