"""Phase 0 闭环测试：一条消息往返 + 记忆 + 未知帧不静默。

这是"真集成冒烟"的最小版（进程内跑真 hub/agent/bridge，不是 grep 字面）。
"""
from brain.transport.hub import BrainHub
from brain.transport.loopback import Loopback, pump_once
from hands.Bridge.bridge import HandsBridge


def _wire():
    lb = Loopback()
    hub = BrainHub(log=lambda *a: None)
    bridge = HandsBridge(lb.hands_side())
    return lb, hub, bridge


def test_roundtrip():
    lb, hub, bridge = _wire()
    bridge.send_player_message("上官云梦", "你好")
    pump_once(hub, lb.brain_side())
    reply = bridge.wait_reply("上官云梦")
    assert reply is not None, "没收到 npc_reply（闭环断了）"
    assert reply["event"] == "npc_reply"
    assert "你好" in reply["text"]


def test_memory_persists_across_turns():
    lb, hub, bridge = _wire()
    bridge.send_player_message("李秋水", "第一句")
    pump_once(hub, lb.brain_side()); bridge.wait_reply("李秋水")
    bridge.send_player_message("李秋水", "第二句")
    pump_once(hub, lb.brain_side())
    reply = bridge.wait_reply("李秋水")
    # 占位回复里带"第N句"，第二句应是第 2 次收到玩家话 → 证明 agent 记忆在累积
    assert "第2句" in reply["text"], reply["text"]


def test_unknown_frame_not_silent():
    lb, hub, bridge = _wire()
    lb.hands_side().send({"type": "event", "event": "no_such", "npc_id": "x"})
    outs = pump_once(hub, lb.brain_side())
    assert len(outs) == 1
    assert outs[0].get("error") is True, "未知帧必须可见地回 error，不许静默吞"
