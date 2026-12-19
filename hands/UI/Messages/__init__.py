"""UI.Messages —— 消息渲染器家族 + 装配点。

装配点集中在这里：加一种新消息 = 新写一个渲染器文件 + `default_registry` 里加一行。
transcript 和主窗永远不改——这是本目录存在的唯一理由。
"""
from __future__ import annotations

from .base import Block, Message
from .registry import RendererRegistry

__all__ = ["Block", "Message", "RendererRegistry", "default_registry"]


def default_registry(log=print) -> RendererRegistry:
    from . import gift, image, system, text

    reg = RendererRegistry(log)
    reg.register(text.KIND, text.render)
    reg.register(image.KIND, image.render)
    reg.register(gift.KIND, gift.render)
    reg.register(system.KIND, system.render)
    return reg
