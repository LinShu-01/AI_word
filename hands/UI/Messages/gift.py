"""礼物消息渲染器：一条玩家消息里"配的话" + 一张礼物卡片。

卡片自己占一个 Block(role=card)，不塞进气泡正文 —— 状态（待领取/已收下/已退回）
后面要就地回写，混在文本里就没法只改那一行了。
"""
from __future__ import annotations

from typing import List

from .base import Block, Message

KIND = "gift"


def _names(gifts: List[dict]) -> str:
    parts = []
    for g in gifts:
        name = str(g.get("item_name") or g.get("name") or "").strip()
        if not name:
            continue
        try:
            n = int(g.get("count", 1))
        except (TypeError, ValueError):
            n = 1
        parts.append(name + ("×" + str(n) if n > 1 else ""))
    return "、".join(parts)


def render(msg: Message) -> List[Block]:
    out: List[Block] = []
    caption = msg.text.strip()
    if caption:
        out.append(Block("bubble", msg.side, text=caption))
    gifts = msg.items("gifts")
    if gifts:
        # 状态由造帧方给（NPC→玩家 的卡一上来是「赠予中」，双手转移成功后再回写 accepted）；
        # 玩家送的卡照旧 pending。
        status = str(msg.frame.get("gift_status") or "pending")
        out.append(Block("card", msg.side, text="赠送：" + _names(gifts), items=gifts,
                         gift_id=str(msg.frame.get("gift_id") or ""), gift_status=status))
    return out
