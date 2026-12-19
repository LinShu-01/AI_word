"""Phase 0 真链路测试：brain WS 服务 + hands WS 客户端，localhost 一条往返。

证明传输接缝（将来 C# 双手连的就是它）。用 asyncio.run，不依赖 pytest-asyncio。
"""
import asyncio
import json
import threading

import websockets

from brain.llm.base import Reply
from brain.transport.hub import BrainHub
from brain.view.session import ViewSession
from brain.transport import protocol
from brain.transport.ws import serve_brain, WsHands


async def _one_roundtrip():
    hub = BrainHub(log=lambda *a: None)
    server = await serve_brain(hub, port=8801)   # 换端口，避开 smoke 用的 8799
    try:
        async with WsHands("ws://127.0.0.1:8801") as hands:
            ok = await hands.roundtrip(protocol.player_message("李秋水", "网络那头的你好"))
            bad = await hands.roundtrip({"type": "event", "event": "no_such", "npc_id": "李秋水"})
    finally:
        server.close()
        await server.wait_closed()
    return ok, bad


def test_ws_roundtrip():
    ok, bad = asyncio.run(_one_roundtrip())
    assert ok["event"] == "npc_reply" and "网络那头的你好" in ok["text"]
    assert bad.get("error") is True   # 真链路上未知帧也不静默


async def _pushed_before_the_model_finishes():
    """真 WS 上验"边算边推"：模型卡住不动时，玩家那句也必须已经到手。

    老形状是整个回合跑完才回写，这条一跑就超时 —— 它钉的不是帧内容（那在
    test_view_session 里），而是读循环有没有把等模型的活撒手。
    """
    gate = threading.Event()

    class _Slow:
        def reply(self, persona, history, npc_id="", facts=None, on_delta=None):
            gate.wait(5)
            return Reply(text="说完了。")

    hub = BrainHub(log=lambda *a: None, engine=_Slow())
    s = ViewSession(hub, log=lambda *a: None)
    server = await serve_brain(hub, port=8807, session=s)
    try:
        ws = await websockets.connect("ws://127.0.0.1:8807")
        opened = [json.loads(await asyncio.wait_for(ws.recv(), 2)) for _ in range(4)]  # boot + 提示词 + 聊天目录 + 分类名录
        assert opened[0]["event"] == "boot"
        await ws.send(json.dumps(protocol.player_message("李秋水", "在吗"), ensure_ascii=False))
        mine = json.loads(await asyncio.wait_for(ws.recv(), 1))     # 模型还没开口
        assert mine["event"] == "ui_render" and mine["side"] == "player", mine
        assert not gate.is_set(), "这句是模型回完才到的话，推送就是假的"
        gate.set()
        rest = [json.loads(await asyncio.wait_for(ws.recv(), 5)) for _ in range(4)]
        await ws.close()
    finally:
        server.close()
        await server.wait_closed()
    return rest


def test_player_message_paints_before_the_reply_arrives():
    rest = asyncio.run(_pushed_before_the_model_finishes())
    assert [f["event"] for f in rest] == ["npc_typing", "npc_typing", "ui_render",
                                    "context_usage"], rest
    assert rest[0]["on"] is True and rest[1]["on"] is False
    assert rest[-2]["side"] == "npc" and rest[-2]["blocks"][0]["text"] == "说完了。"


async def _chrome_survives_the_socket():
    """推送式传输上线后，on_frame 的**返回值没人接**了：只 return 不 emit 的分支，
    那条帧就在真机上凭空消失（contacts 就这么丢过一次，harness 抓的）。这里钉在本地。"""
    hub = BrainHub(log=lambda *a: None)
    s = ViewSession(hub, log=lambda *a: None)
    server = await serve_brain(hub, port=8808, session=s)
    try:
        ws = await websockets.connect("ws://127.0.0.1:8808")
        opened = [json.loads(await asyncio.wait_for(ws.recv(), 2))["event"] for _ in range(4)]
        await ws.send(json.dumps(protocol.npc_list(
            [{"id": "1730157", "name": "上官云梦", "relation": "道友"}]), ensure_ascii=False))
        contacts = json.loads(await asyncio.wait_for(ws.recv(), 2))
        await ws.send(json.dumps(protocol.open_npc("1730157"), ensure_ascii=False))
        again = json.loads(await asyncio.wait_for(ws.recv(), 2))
        await ws.send(json.dumps(protocol.system_note("界面自己想说的一句话"), ensure_ascii=False))
        note = json.loads(await asyncio.wait_for(ws.recv(), 2))
        await ws.close()
    finally:
        server.close()
        await server.wait_closed()
    return opened, contacts, again, note


def test_state_frames_reach_the_client_not_just_the_return_value():
    opened, contacts, again, note = asyncio.run(_chrome_survives_the_socket())
    assert opened == ["boot", "prompts", "chat_dir", "categories"], opened
    assert contacts["event"] == "contacts"
    assert contacts["npcs"][0]["name"] == "上官云梦", contacts
    assert again["event"] == "contacts", "点开某人也要有回执帧（左列选中态靠它）"
    assert note["event"] == "ui_render" and note["side"] == "system", note
