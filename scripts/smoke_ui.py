"""Phase 1 冒烟：控制台里看"消息流"（渲染器分派 / 附件条 / 时间分隔条 / 未知类型兜底）。

跑法（AI_word 根目录）：
    python scripts/smoke_ui.py          # 回环链路 + 真 WS 链路各跑一遍
"""
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from brain.transport import protocol
from brain.transport.hub import BrainHub
from brain.transport.loopback import Loopback, pump_once
from brain.transport.ws import WsHands, serve_brain
from hands.Bridge.bridge import HandsBridge
from hands.UI.Messages import Block, Message, default_registry
from hands.UI.transcript import Transcript

LOGS = []


def log(*a):
    line = " ".join(str(x) for x in a)
    LOGS.append(line)
    print("   ·", line)


class Clock:
    """假时钟：时间分隔条要可演示，不能被真时间牵着。"""

    def __init__(self, now=1_700_000_000.0):
        self.now = now

    def __call__(self):
        return self.now


def new_wire(clock):
    lb = Loopback()
    hub = BrainHub(log=log)
    tr = Transcript(registry=default_registry(log=log), log=log, clock=clock)
    return lb, hub, tr, HandsBridge(lb.hands_side(), transcript=tr, log=log)


def exchange(bridge, hub, lb, npc, text, images=None):
    """发一句、泵一次、收一句——上屏由 Transcript 负责。"""
    bridge.send_player_message(npc, text, images=images)
    pump_once(hub, lb.brain_side())
    reply = bridge.wait_reply(npc)
    if reply is None:
        log("[smoke] 没收到回复（闭环断了）")


def loopback_demo():
    clock = Clock()
    lb, hub, tr, bridge = new_wire(clock)

    print("== 1) 纯文本：我右、对方左 ==")
    exchange(bridge, hub, lb, "上官云梦", "在忙吗")
    print(tr.render_text(), "\n")

    print("== 2) 带两张附件：气泡 + 附件条（图名/数量来自帧，取图留给 C#）==")
    exchange(bridge, hub, lb, "上官云梦", "这两样你看看",
             images=[{"name": "灵石", "count": 2}, {"name": "九转丹", "count": 1}])
    print(tr.render_text(), "\n")

    print("== 3) 隔 6 分钟再开口：插一条时间分隔条 ==")
    clock.now += 360
    exchange(bridge, hub, lb, "上官云梦", "看完了吗")
    print(tr.render_text(), "\n")

    print("== 4) 未注册的消息类型：可见兜底，不静默吞 ==")
    tr.ingest({"type": "event", "event": "npc_reply", "npc_id": "上官云梦",
               "side": "npc", "msg_kind": "gift_card", "gifts": [{"name": "灵石", "count": 2}]})
    print(tr.render_text(), "\n")

    print("== 5) 只加一条注册（Transcript 一字未改），同一种帧重放就成卡片 ==")

    def render_card(msg: Message):
        gifts = msg.items("gifts")
        total = sum(int(g.get("count", 1) or 1) for g in gifts)
        return [Block("card", msg.side, text=f"礼物卡片 {len(gifts)} 种 · 共 {total} 件", items=gifts)]

    tr.registry.register("gift_card", render_card)
    tr.ingest({"type": "event", "event": "npc_reply", "npc_id": "上官云梦",
               "side": "npc", "msg_kind": "gift_card", "gifts": [{"name": "灵石", "count": 2}]})
    print(tr.render_text(), "\n")

    print("== 6) 空发送 ==")
    bridge.send_player_message("上官云梦", "   ")


async def ws_demo():
    """新消息类型穿越真 WebSocket：ws.py 为 Phase 1 一字未改。"""
    clock = Clock()
    hub = BrainHub(log=log)
    server = await serve_brain(hub, port=8799)
    print("\n== 7) 真 WS 链路带附件 ==")
    try:
        async with WsHands() as hands:
            tr = Transcript(registry=default_registry(log=log), log=log, clock=clock)
            frame = protocol.player_message("李秋水", "隔了网络也带图",
                                           images=[{"name": "灵石", "count": 3}])
            tr.ingest(frame)
            reply = await hands.roundtrip(frame)
            if reply is None:
                log("[smoke] WS 无回复")
            else:
                tr.ingest(reply)
            print(tr.render_text())
    finally:
        server.close()
        await server.wait_closed()


if __name__ == "__main__":
    loopback_demo()
    asyncio.run(ws_demo())
    print("\n失败可见的日志锚点：")
    for line in LOGS:
        print("   ", line)
