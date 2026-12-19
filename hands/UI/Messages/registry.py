"""UI.Messages.registry —— msg_kind → 渲染器 的注册表。

加一种消息的标准姿势 = 新写一个渲染器文件 + `register` 一行。transcript 与主窗都不认识具体类型，
所以不会因为多了种卡片而去改聊天窗（旧项目的病根就在这）。
"""
from __future__ import annotations

from typing import Callable, Dict, List

from .base import Block, Message


class RendererRegistry:
    def __init__(self, log=print):
        self._renderers: Dict[str, Callable[[Message], List[Block]]] = {}
        self._log = log

    def register(self, kind: str, renderer: Callable[[Message], List[Block]] | None = None):
        """可直接调用，也可当装饰器：`@reg.register("image")`。"""
        if renderer is None:
            def deco(fn: Callable[[Message], List[Block]]) -> Callable[[Message], List[Block]]:
                self.register(kind, fn)
                return fn
            return deco
        if kind in self._renderers:
            self._log(f"[ui] 渲染器重复注册：{kind!r}，后者覆盖前者")
        self._renderers[kind] = renderer
        return renderer

    def kinds(self) -> List[str]:
        return sorted(self._renderers)

    def render(self, msg: Message) -> List[Block]:
        fn = self._renderers.get(msg.kind)
        if fn is None:
            # 失败可见：未注册的类型画一条占位行，而不是静默吞成"没有这条消息"。
            # 旧项目送礼物时卡片没弹出来、又没有任何提示，就是这么丢的。
            self._log(f"[ui] 未注册的消息类型：{msg.kind!r} → 出可见占位行")
            return [Block("unknown", msg.side, text=f"暂不支持的消息类型：{msg.kind}")]
        return list(fn(msg))
