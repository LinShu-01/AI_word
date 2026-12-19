"""Phase 1 · 新消息类型穿越真传输。

证明：加了 msg_kind / images 之后，`ws.py` 一字不改仍能带过去并渲染成功——
传输层不认识消息类型，这正是注册表分派成立的前提。
"""
import asyncio

from brain.transport import protocol
from brain.transport.hub import BrainHub
from brain.transport.ws import WsHands, serve_brain
from hands.UI.transcript import Transcript


async def _roundtrip_with_images():
    hub = BrainHub(log=lambda *a: None)
    server = await serve_brain(hub, port=8802)   # 避开 smoke 的 8799 与 ws 测试的 8801
    try:
        async with WsHands("ws://127.0.0.1:8802") as hands:
            tr = Transcript(log=lambda *a: None)
            frame = protocol.player_message("李秋水", "这两样给你瞧瞧",
                                           images=[{"name": "灵石", "count": 2},
                                                   {"name": "九转丹", "count": 1}])
            tr.ingest(frame)
            reply = await hands.roundtrip(frame)
            tr.ingest(reply)
    finally:
        server.close()
        await server.wait_closed()
    return tr, reply


def test_image_frames_survive_real_websocket():
    tr, reply = asyncio.run(_roundtrip_with_images())
    assert [b.role for b in tr.blocks] == ["bubble", "media", "bubble"]
    assert "还看到 2 张图" in reply["text"]        # 附件名/数量真到了大脑
    assert tr.blocks[2].side == "npc"
