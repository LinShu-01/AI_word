"""Phase 0 真链路冒烟：起 brain WS 服务 + hands 客户端，走 localhost 跑一条往返。

跑法（AI_word 根目录）：python scripts/smoke_ws.py
"""
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from brain.transport.hub import BrainHub
from brain.transport import protocol
from brain.transport.ws import serve_brain, WsHands


async def run():
    hub = BrainHub(log=lambda *a: print(*a))
    server = await serve_brain(hub, port=8799)
    print("brain WS 已监听 127.0.0.1:8799")
    try:
        async with WsHands() as hands:
            reply = await hands.roundtrip(protocol.player_message("上官云梦", "隔了网络也通吗"))
            print("收到回复 →", reply["text"])
            bad = await hands.roundtrip({"type": "event", "event": "no_such", "npc_id": "上官云梦"})
            print("未知帧 →", bad.get("text"), "| error=", bad.get("error"))
    finally:
        server.close()
        await server.wait_closed()


if __name__ == "__main__":
    asyncio.run(run())
