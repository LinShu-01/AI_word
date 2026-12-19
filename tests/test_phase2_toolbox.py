"""Phase 2 · 功能盒「＋」：面板不认识动作名 + 没接线的动作必须给可见回执。

含一条回环链路上的真集成：点动作 → 上屏 → 发往大脑 → NPC 回话。
"""
import json

from brain.actions.registry import FILE_VERSION, ActionRegistry
from brain.transport import protocol
from brain.transport.hub import BrainHub
from brain.transport.loopback import Loopback, pump_once
from hands.Bridge.bridge import HandsBridge
from hands.UI.ToolBox import ToolBoxPanel
from hands.UI.transcript import Transcript


def _reg(tmp_path, extra=None):
    actions = [
        {"key": "lundao", "label": "论道", "icon": "book", "mode": "message", "text": "论道。"},
        {"key": "gift_pick", "label": "赠送", "icon": "gift", "mode": "panel"},
    ] + (extra or [])
    path = tmp_path / "actions.json"
    path.write_text(json.dumps({"version": FILE_VERSION, "actions": actions}, ensure_ascii=False),
                    encoding="utf-8")
    logs = []
    reg = ActionRegistry(path=path, log=lambda *a: logs.append(" ".join(str(x) for x in a)))
    return reg, logs


def test_panel_only_sees_key_label_icon(tmp_path):
    reg, logs = _reg(tmp_path)
    box = ToolBoxPanel(reg, log=lambda *a: logs.append(""))
    entries = box.entries()
    keys = [e["key"] for e in entries]
    # 用户清单里的两条都在，其余内置项补齐在后面
    assert keys[:2] == ["gift_pick", "lundao"] or keys[:2] == ["lundao", "gift_pick"], keys
    assert {"lundao", "gift_pick"} <= set(keys)
    assert entries[0] == box.entries()[0]
    lundao = [e for e in entries if e["key"] == "lundao"][0]
    assert lundao["label"] == "论道" and lundao["icon"] == "book"
    # mode/text 不外泄给面板：面板若开始读它们，就说明动作知识漏进 UI 了。
    # group 是排列用的展示字段；fill 标记例外——它只对 fill 动作出现，且不揭示台词。
    for e in entries:
        assert not (set(e) & {"mode", "text", "action", "target"}), e
        assert set(e) <= {"key", "label", "icon", "group", "fill", "hint"}, e


def test_message_action_becomes_a_player_message(tmp_path):
    reg, logs = _reg(tmp_path)
    frame = ToolBoxPanel(reg, log=lambda *a: None).pick("上官云梦", "lundao")
    assert protocol.kind(frame) == "player_message"
    assert frame["text"] == "论道。" and frame["side"] == "player"


def test_unwired_panel_action_gives_a_visible_receipt(tmp_path):
    """"赠送的界面还没接上"——旧项目被投诉过"点了没反应"，这条是硬约束。"""
    reg, logs = _reg(tmp_path)
    frame = ToolBoxPanel(reg, log=lambda *a: logs.append(" ".join(str(x) for x in a))).pick("李秋水", "gift_pick")
    assert protocol.kind(frame) == "system_note" and frame["msg_kind"] == protocol.SYSTEM
    assert "还没接上" in frame["text"]
    assert any("未注册处理器" in l for l in logs), logs


def test_panel_handler_seam_is_a_single_register(tmp_path):
    """Phase 3 的接缝：注册一个处理器就能改变行为，panel 代码不动。"""
    reg, logs = _reg(tmp_path)
    box = ToolBoxPanel(reg, log=lambda *a: None)
    box.register_panel("gift_pick", lambda npc, entry: protocol.player_message(
        npc, f"（开 {entry['label']} 面板）"))
    frame = box.pick("李秋水", "gift_pick")
    assert frame["text"] == "（开 赠送 面板）"


def test_unknown_key_is_reported_not_swallowed(tmp_path):
    reg, logs = _reg(tmp_path)
    frame = ToolBoxPanel(reg, log=lambda *a: logs.append(" ".join(str(x) for x in a))).pick("李秋水", "nope")
    assert "没有这个动作" in frame["text"]
    assert any("清单里没有动作" in l for l in logs), logs


def test_action_click_roundtrips_through_the_hub(tmp_path):
    """真集成：点功能盒条目 → 消息进大脑 → NPC 回话 → 两条都上屏、左栏刷新。"""
    reg, _ = _reg(tmp_path)
    logs = []
    log = lambda *a: logs.append(" ".join(str(x) for x in a))
    lb = Loopback()
    hub = BrainHub(log=log)
    tr = Transcript(log=log)
    bridge = HandsBridge(lb.hands_side(), transcript=tr, log=log, toolbox=ToolBoxPanel(reg, log=log))

    bridge.open_chat("上官云梦")
    bridge.run_action("上官云梦", "lundao")
    pump_once(hub, lb.brain_side())
    reply = bridge.wait_reply("上官云梦")

    assert reply and "论道。" in reply["text"]
    assert [b.role for b in tr.blocks] == ["bubble", "bubble"]
    rows = bridge.contacts.rows()
    assert rows[0]["npc_id"] == "上官云梦" and rows[0]["unread"] == 0   # 当前会话不涨红点


def test_action_without_target_npc_still_says_something(tmp_path):
    reg, logs = _reg(tmp_path)
    log = lambda *a: logs.append(" ".join(str(x) for x in a))
    lb = Loopback()
    bridge = HandsBridge(lb.hands_side(), transcript=Transcript(log=log), log=log,
                         toolbox=ToolBoxPanel(reg, log=log))
    frame = bridge.run_action("", "lundao")
    assert frame["event"] == "system_note" and "对话对象" in frame["text"]
    assert lb.brain_side().recv_nowait() is None, "回执不该发给大脑"
