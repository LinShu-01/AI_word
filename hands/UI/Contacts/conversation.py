"""Contacts.conversation —— 左栏一条会话的状态。

未读数是**视图状态**，不进 protocol：它由"帧到达时这条会话是不是打开的"决定。
把它做成协议字段的话，将来 C# 侧要自己算一遍，两处算法迟早不一致。
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Conversation:
    npc_id: str
    name: str = ""
    preview: str = ""
    last_ts: float = 0.0
    unread: int = 0
    relation: str = ""
    known: bool = False   # 游戏里确有此人（来自 npc_list），不是只被消息带出来的名字
    is_dead: bool = False  # 游戏里这位已故（npc_list.is_dead）：只可单向留言，不产生 NPC 回话

    def __post_init__(self) -> None:
        self.name = self.name or self.npc_id

    def bump_unread(self) -> None:
        self.unread += 1

    def read(self) -> None:
        self.unread = 0
