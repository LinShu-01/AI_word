"""Phase 1 · 消息渲染器骨架。

钉的是三件事：注册表分派、失败可见、"加一种消息不改主窗"。都是行为断言，不是 grep 字面。
"""
from brain.transport import protocol
from brain.transport.hub import BrainHub
from brain.transport.loopback import Loopback, pump_once
from hands.Bridge.bridge import HandsBridge
from hands.UI.Messages import Block, Message, default_registry
from hands.UI.transcript import Transcript


def _wire(start_ts=1000.0):
    """回环 + 一个假时钟（分隔条要可测，不能被真时间牵着）。"""
    logs = []
    log = lambda *a: logs.append(" ".join(str(x) for x in a))
    lb = Loopback()
    hub = BrainHub(log=log)
    clock = {"now": start_ts}
    tr = Transcript(registry=default_registry(log=log), log=log, clock=lambda: clock["now"])
    bridge = HandsBridge(lb.hands_side(), transcript=tr, log=log)
    return lb, hub, tr, bridge, logs, clock


def test_text_bubble_follows_sender_side():
    _, _, tr, bridge, _, _ = _wire()
    bridge.send_player_message("上官云梦", "你好")
    roles = [(b.role, b.side) for b in tr.blocks]
    assert roles == [("bubble", "player")], roles


def test_image_message_becomes_bubble_plus_media_row():
    _, _, tr, bridge, _, _ = _wire()
    bridge.send_player_message("李秋水", "给你看两样东西",
                               images=[{"name": "灵石", "count": 3}, {"name": "九转丹", "count": 1}])
    roles = [b.role for b in tr.blocks]
    assert roles == ["bubble", "media"], roles
    media = tr.blocks[1]
    assert media.text == "图片×2"
    assert [i["name"] for i in media.items] == ["灵石", "九转丹"]


def test_attachments_survive_the_roundtrip():
    """附件穿越 hub → 占位回复里能看到数量，证明协议→hub→agent 这条链没漏字段。"""
    lb, hub, tr, bridge, _, _ = _wire()
    bridge.send_player_message("上官云梦", "瞧瞧", images=[{"name": "灵石"}, {"name": "剑胚"}])
    pump_once(hub, lb.brain_side())
    reply = bridge.wait_reply("上官云梦")
    assert reply and "还看到 2 张图" in reply["text"], reply
    assert tr.blocks[-1].side == "npc"


def test_time_separator_appears_after_gap():
    _, _, tr, bridge, _, clock = _wire(start_ts=1000.0)
    bridge.send_player_message("上官云梦", "第一句")
    clock["now"] += 400          # 超过 gap_seconds=300
    bridge.send_player_message("上官云梦", "第二句")
    rows = [b for b in tr.blocks if b.role == "row"]
    assert len(rows) == 1, [b.role for b in tr.blocks]
    assert rows[0].side == "system"


def test_gap_below_threshold_adds_no_separator():
    _, _, tr, bridge, _, clock = _wire()
    bridge.send_player_message("上官云梦", "第一句")
    clock["now"] += 10
    bridge.send_player_message("上官云梦", "第二句")
    assert [b.role for b in tr.blocks] == ["bubble", "bubble"]


def test_unregistered_kind_is_visible_not_silent():
    """未注册类型必须上屏 + 留日志。Phase 3 的 gift_card 在注册之前走的就是这条兜底。"""
    _, _, tr, _, logs, _ = _wire()
    tr.ingest({"type": "event", "event": "npc_reply", "npc_id": "x", "side": "npc",
               "msg_kind": "gift_card", "gifts": [{"name": "灵石", "count": 2}]})
    assert tr.blocks[-1].role == "unknown"
    assert "gift_card" in tr.blocks[-1].text
    assert any("未注册的消息类型" in l for l in logs), logs


def test_missing_kind_marks_the_frame_instead_of_dropping_it():
    _, _, tr, _, logs, _ = _wire()
    tr.ingest({"type": "event", "event": "npc_reply", "npc_id": "x", "text": "漏了标记"})
    assert tr.blocks[-1].role == "unknown"
    assert any("帧缺 msg_kind/side" in l for l in logs), logs


def test_adding_a_new_kind_needs_only_a_register_call():
    """扩展点证明：往注册表塞第 4 种类型，Transcript 一行不改就能渲染它、且顺序正确。"""
    _, _, tr, bridge, _, clock = _wire()
    bridge.send_player_message("上官云梦", "先说一句")

    def render_card(msg: Message):
        gifts = msg.items("gifts")
        return [Block("card", msg.side, text=f"礼物×{len(gifts)}",
                      items=gifts, npc_id=msg.frame.get("npc_id", ""))]

    tr.registry.register("gift_card", render_card)
    clock["now"] += 1
    card = tr.ingest({"type": "event", "event": "npc_reply", "npc_id": "李秋水", "side": "npc",
                      "msg_kind": "gift_card", "gifts": [{"name": "灵石", "count": 2}]})
    assert card[0].role == "card" and card[0].text == "礼物×1"   # 渲染器自己数的是"几件物品"
    assert card[0].items[0]["count"] == 2                       # 数量字段原样传到视图模型
    assert [b.role for b in tr.blocks] == ["bubble", "card"]
    assert card[0].npc_id == "李秋水"


def test_empty_send_is_blocked_at_the_hands_side():
    _, _, tr, bridge, logs, _ = _wire()
    assert bridge.send_player_message("上官云梦", "   ") is None
    assert tr.blocks == []
    assert any("空消息" in l for l in logs), logs


def test_render_text_looks_like_a_chat_stream():
    _, _, tr, bridge, _, clock = _wire()
    bridge.send_player_message("上官云梦", "在吗", images=[{"name": "灵石", "count": 5}])
    clock["now"] += 400
    tr.ingest(protocol.npc_reply("上官云梦", "在的"))
    out = tr.render_text()
    assert "[我] 在吗" in out and "图片×1" in out and "灵石×5" in out
    assert "[上官云梦] 在的" in out
    assert "————" in out        # 分隔条也上屏
