"""Phase 2 · 左栏会话列表 + 未读红点。

预览来自渲染结果（Block），所以这里都是"过一遍 Transcript 再进左栏"的真链路写法。
"""
from brain.transport import protocol
from hands.Bridge.bridge import HandsBridge
from hands.UI.Contacts import ConversationList
from hands.UI.Messages import default_registry
from hands.UI.transcript import Transcript


class Clock:
    def __init__(self, now=1_700_000_000.0):
        self.now = now

    def __call__(self):
        return self.now


def _wire(active=""):
    logs = []
    log = lambda *a: logs.append(" ".join(str(x) for x in a))
    clock = Clock()
    tr = Transcript(registry=default_registry(log=log), log=log, clock=clock)
    cl = ConversationList(log=log, clock=clock, active=active)
    return tr, cl, logs, clock


def _show(tr, cl, frame):
    cl.ingest(frame, tr.ingest(frame))


def test_npc_message_in_another_chat_bumps_unread():
    tr, cl, _, _ = _wire(active="上官云梦")
    _show(tr, cl, protocol.npc_reply("李秋水", "许久不见"))
    assert cl.rows()[0]["unread"] == 1
    assert cl.unread_total() == 1


def test_message_in_the_open_chat_does_not_bump():
    tr, cl, _, _ = _wire(active="李秋水")
    _show(tr, cl, protocol.npc_reply("李秋水", "在呢"))
    assert cl.rows()[0]["unread"] == 0


def test_my_own_message_never_bumps():
    tr, cl, _, _ = _wire()
    _show(tr, cl, protocol.player_message("李秋水", "我说的话"))
    assert cl.rows()[0]["unread"] == 0
    assert cl.rows()[0]["preview"] == "我说的话"


def test_opening_a_chat_clears_the_badge():
    tr, cl, _, _ = _wire()
    _show(tr, cl, protocol.npc_reply("李秋水", "有事相托"))
    _show(tr, cl, protocol.npc_reply("李秋水", "再托一件"))
    assert cl.rows()[0]["unread"] == 2
    cl.open("李秋水")
    assert cl.rows()[0]["unread"] == 0 and cl.unread_total() == 0
    assert cl.active == "李秋水"


def test_image_message_previews_as_a_picture_tag():
    tr, cl, _, _ = _wire()
    _show(tr, cl, protocol.player_message("李秋水", "看这两样",
                                         images=[{"name": "灵石"}, {"name": "九转丹"}]))
    assert cl.rows()[0]["preview"] == "[图片×2]"


def test_single_image_previews_as_one_picture():
    tr, cl, _, _ = _wire()
    _show(tr, cl, protocol.player_message("李秋水", "给你", images=[{"name": "灵石"}]))
    assert cl.rows()[0]["preview"] == "[图片]"


def test_long_text_is_truncated_for_the_row():
    tr, cl, _, _ = _wire()
    _show(tr, cl, protocol.npc_reply("李秋水", "山" * 40))
    preview = cl.rows()[0]["preview"]
    assert preview.endswith("…") and len(preview) == 25


def test_system_rows_do_not_touch_the_list():
    tr, cl, _, _ = _wire()
    _show(tr, cl, protocol.system_note("「赠送」的界面还没接上", "李秋水"))
    assert cl.conversations() == []


def test_frame_without_npc_id_is_logged_not_silently_dropped():
    tr, cl, logs, _ = _wire()
    frame = {"type": "event", "event": "npc_reply", "side": "npc",
             "msg_kind": "text", "text": "我不知道是谁发的"}
    assert cl.ingest(frame, tr.ingest(frame)) is None
    assert any("没有 npc_id" in l for l in logs), logs


def test_most_recent_conversation_on_top():
    tr, cl, _, clock = _wire()
    _show(tr, cl, protocol.npc_reply("李秋水", "先"))
    clock.now += 60
    _show(tr, cl, protocol.npc_reply("上官云梦", "后"))
    assert [r["name"] for r in cl.rows()] == ["上官云梦", "李秋水"]


def test_unregistered_kind_keeps_the_old_preview_but_still_counts_unread():
    """Contacts 不认识 gift_card（Phase 3 才注册）→ 不许把预览刷成空，也不许吞掉未读。"""
    tr, cl, logs, _ = _wire()
    _show(tr, cl, protocol.player_message("李秋水", "早"))
    _show(tr, cl, {"type": "event", "event": "npc_reply", "npc_id": "李秋水", "side": "npc",
                   "msg_kind": "gift_card", "gifts": [{"name": "灵石"}]})
    row = cl.rows()[0]
    assert row["preview"] == "早"
    assert row["unread"] == 1
    assert any("保留旧预览" in l for l in logs), logs


def test_registered_card_kind_gets_a_card_preview():
    """注册之后预览自动跟上——Contacts 一行没改。"""
    tr, cl, _, _ = _wire()
    from hands.UI.Messages import Block

    def render_card(msg):
        gifts = msg.items("gifts")
        return [Block("card", msg.side, text=f"礼物 {len(gifts)} 种")]

    tr.registry.register("gift_card", render_card)
    _show(tr, cl, {"type": "event", "event": "npc_reply", "npc_id": "李秋水", "side": "npc",
                   "msg_kind": "gift_card", "gifts": [{"name": "灵石", "count": 2}]})
    assert cl.rows()[0]["preview"] == "[礼物 1 种]"


# ---- 方向性：冒烟里踩过的一次投错方向，钉住 ----

def test_initiative_from_brain_side_lands_in_the_list():
    """NPC 主动开口的帧由 brain 侧投出（brain→hands）→ 双手 recv 后左栏出现红点。"""
    from brain.transport.loopback import Loopback
    logs = []
    log = lambda *a: logs.append(" ".join(str(x) for x in a))
    lb = Loopback()
    tr = Transcript(registry=default_registry(log=log), log=log)
    cl = ConversationList(log=log)
    bridge = HandsBridge(lb.hands_side(), transcript=tr, log=log, contacts=cl)
    lb.brain_side().send(protocol.npc_reply("李秋水", "听闻你今日论道"))
    assert bridge.recv() is not None
    assert cl.rows()[0]["unread"] == 1 and cl.rows()[0]["preview"] == "听闻你今日论道"


def test_reply_injected_from_the_wrong_side_is_rejected_visibly():
    """npc_reply 是出向帧。双手侧误投时 hub 必须报错，而不是当成一次正常回合（冒烟里就是这么露馅的）。"""
    from brain.transport.loopback import Loopback, pump_once
    from brain.transport.hub import BrainHub
    logs = []
    log = lambda *a: logs.append(" ".join(str(x) for x in a))
    lb = Loopback()
    hub = BrainHub(log=log)
    lb.hands_side().send(protocol.npc_reply("李秋水", "我把出向帧投反了"))
    outs = pump_once(hub, lb.brain_side())
    assert outs and outs[0].get("error") is True, outs
    assert any("未知帧类型" in l for l in logs), logs
