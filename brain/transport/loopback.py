"""transport.loopback —— 进程内回环传输（Phase 0 用它跑通闭环，无需端口/网络）。

两端各拿一个队列：hands 往 a 投、从 b 取；brain 从 a 取、往 b 投。
真实部署时换成 ws 传输（见 ws.py），业务层（hub/agent/bridge）一字不改——这就是分层的意义。
"""
from __future__ import annotations
from typing import Any, Dict, List
import queue


class Loopback:
    """返回一对 (brain_side, hands_side)，每个是 send/recv 的对象。"""

    def __init__(self):
        self._to_brain: "queue.Queue[Dict[str, Any]]" = queue.Queue()
        self._to_hands: "queue.Queue[Dict[str, Any]]" = queue.Queue()

    def brain_side(self):
        return _End(self._to_brain, self._to_hands)

    def hands_side(self):
        return _End(self._to_hands, self._to_brain)


class _End:
    def __init__(self, inbox: "queue.Queue", outbox: "queue.Queue"):
        self._inbox = inbox
        self._outbox = outbox

    def send(self, frame: Dict[str, Any]) -> None:
        self._outbox.put(frame)

    def recv_nowait(self):
        try:
            return self._inbox.get_nowait()
        except queue.Empty:
            return None


def pump_once(hub, brain_end) -> List[Dict[str, Any]]:
    """把 brain 侧此刻排着的入向帧各处理一遍，产出帧回投 brain 侧 outbox（即 hands 的收件箱）。
    返回本轮产出的帧，便于测试断言。"""
    produced: List[Dict[str, Any]] = []
    while True:
        f = brain_end.recv_nowait()
        if f is None:
            break
        outs = hub.handle(f)
        for o in outs:
            brain_end.send(o)
            produced.append(o)
    return produced
