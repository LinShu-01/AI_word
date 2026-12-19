"""transport.rpc —— 请求帧的注册式分派（替代 hub.handle 里越堆越长的 switch）。

旧项目 `ws_channel.py` 长到 2600 行、一个方法一个 `elif`，加一种消息要翻几百行找位置。
新项目 `hub.handle` 现在也是同样的形状，所以这里先立一个**外置注册表**：
功能模块自己 `@handler("xxx")`，hub 只在"谁都不认"之前问一句。

接入 hub 只有三行（见 `hub.handle` 里那段），而且**必须放在未知帧兜底之前**——
兜底那条会给玩家一条可见回执，这是铁律 6，不能被注册表抢着返回 None 之后漏掉。
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

Handler = Callable[[Any, Dict[str, Any], str], Optional[List[Dict[str, Any]]]]
_HANDLERS: Dict[str, Handler] = {}


def handler(method: str) -> Callable[[Handler], Handler]:
    def deco(fn: Handler) -> Handler:
        _HANDLERS[method] = fn
        return fn
    return deco


def dispatch(hub: Any, method: str, frame: Dict[str, Any], npc_id: str) -> Optional[List[Dict[str, Any]]]:
    fn = _HANDLERS.get(method)
    if fn is None:
        return None            # 交回 hub：它会给一条"未知帧类型"的可见回执
    return fn(hub, frame, npc_id)


def methods() -> List[str]:
    return sorted(_HANDLERS)


from . import intel as _intel  # noqa: E402,F401  导入即注册内置处理器（放在最后避免成环）
