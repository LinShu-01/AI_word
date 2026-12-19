"""Phase 0 冒烟：进程内跑一条消息往返（hands 发 → brain 处理 → hands 收）。

跑法（在 AI_word 根目录）：python scripts/smoke.py
证明：protocol / hub / agent / bridge 的分层闭环通了。传输用回环，真 WS 见 ws.py。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from brain.transport.hub import BrainHub
from brain.transport.loopback import Loopback, pump_once
from hands.Bridge.bridge import HandsBridge


def main():
    lb = Loopback()
    hub = BrainHub(log=lambda *a: print(*a))
    bridge = HandsBridge(lb.hands_side())

    npc = "上官云梦"
    for msg in ["今日天气不错", "我送你一枚丹药"]:
        bridge.send_player_message(npc, msg)
        pump_once(hub, lb.brain_side())
        reply = bridge.wait_reply(npc)
        print(f"玩家 → {msg}")
        print(f"{npc} → {reply['text'] if reply else '（无回复！）'}")
        print("-" * 40)

    # 未知帧不静默：应回一条 error
    lb.hands_side().send({"type": "event", "event": "no_such_thing", "npc_id": npc})
    outs = pump_once(hub, lb.brain_side())
    print("未知帧 →", outs[0].get("text"), "| error=", outs[0].get("error"))


if __name__ == "__main__":
    main()
