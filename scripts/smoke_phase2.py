"""Phase 2 冒烟：功能盒「＋」+ 左栏会话列表（未读红点）。

跑法（AI_word 根目录）：
    python scripts/smoke_phase2.py
用户数据写到 scratch/ai_word_home（可用环境变量 AI_WORD_HOME 改）。
"""
import asyncio
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("AI_WORD_HOME", str(ROOT / "scratch" / "ai_word_home"))
sys.path.insert(0, str(ROOT))

from brain.actions import ActionRegistry          # noqa: E402
from brain.storage import data_root               # noqa: E402
from brain.transport import protocol              # noqa: E402
from brain.transport.hub import BrainHub          # noqa: E402
from brain.transport.loopback import Loopback, pump_once  # noqa: E402
from brain.transport.ws import WsHands, serve_brain  # noqa: E402
from hands.Bridge.bridge import HandsBridge        # noqa: E402
from hands.UI.Contacts import ConversationList     # noqa: E402
from hands.UI.Messages import default_registry     # noqa: E402
from hands.UI.ToolBox import ToolBoxPanel          # noqa: E402
from hands.UI.transcript import Transcript         # noqa: E402

LOGS = []


def log(*a):
    line = " ".join(str(x) for x in a)
    LOGS.append(line)
    print("   ·", line)


def show(title, bridge):
    print(f"\n--- {title} ---")
    print("左栏：")
    print(bridge.contacts.render_text())
    print("消息流：")
    tail = bridge.transcript.render_text().splitlines()[-3:]
    print("\n".join(tail))
    print(f"未读合计：{bridge.contacts.unread_total()}")


def build_bridge():
    lb = Loopback()
    hub = BrainHub(log=log)
    tr = Transcript(registry=default_registry(log=log), log=log)
    contacts = ConversationList(log=log)
    reg = ActionRegistry(log=log)
    bridge = HandsBridge(lb.hands_side(), transcript=tr, log=log, contacts=contacts,
                         toolbox=ToolBoxPanel(reg, log=log))
    return lb, hub, bridge, reg


def exchange(bridge, hub, lb, npc, text=None, key=None):
    if key:
        bridge.run_action(npc, key)
    else:
        bridge.send_player_message(npc, text)
    pump_once(hub, lb.brain_side())
    bridge.wait_reply(npc)


def main():
    print(f"用户数据根：{data_root()}\n清单文件：{ActionRegistry().path}")
    lb, hub, bridge, reg = build_bridge()

    print("\n== 1) 功能盒条目（全部来自 JSON，面板不认识动作名）==")
    for e in bridge.toolbox.entries():
        print(f"   [{e['icon']:>7}] {e['label']}")

    bridge.open_chat("上官云梦")
    print("\n== 2) 点「论道」：message 模式直接成一句玩家话 ==")
    exchange(bridge, hub, lb, "上官云梦", key="lundao")
    show("论道之后", bridge)

    print("\n== 3) 另一位的消息到达 → 左栏红点 ==")
    # NPC 主动开口：帧从 brain 侧投进双手收件箱（Phase 6 的原生经历注入走同一条路）
    lb.brain_side().send(protocol.npc_reply("李秋水", "听闻你今日论道，我也想听听"))
    bridge.recv()
    show("李秋水找我（我没在这个会话）", bridge)

    print("\n== 4) 点开李秋水 → 红点清零 ==")
    bridge.open_chat("李秋水")
    show("打开李秋水", bridge)

    print("\n== 5) 点「赠送」：panel 模式还没接线 → 必须给可见回执 ==")
    bridge.run_action("李秋水", "gift_pick")
    show("点了赠送", bridge)

    print("\n== 6) 用户往 JSON 里加一条自定义动作，代码一字未动 ==")
    path = Path(reg.path)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["actions"].append({"key": "hike", "label": "同游", "icon": "mountain",
                            "mode": "message", "text": "一起去山里走走？"})
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    reg.reload()
    for e in bridge.toolbox.entries():
        print(f"   [{e['icon']:>7}] {e['label']}")
    exchange(bridge, hub, lb, "李秋水", key="hike")
    show("点「同游」", bridge)

    print("\n== 7) 坏清单（把文件写坏）→ 退回种子且不动你的文件 ==")
    backup = path.read_text(encoding="utf-8")
    path.write_text("{ 手滑打坏了", encoding="utf-8")
    reg.reload()
    print(f"   还能用的动作：{'、'.join(reg.keys()[:3])}…（共 {len(reg.keys())} 个）")
    path.write_text(backup, encoding="utf-8")
    reg.reload()

    print("\n== 8) 真 WS 链路走一遍动作消息 ==")
    asyncio.run(ws_check())

    print("\n失败可见的日志锚点：")
    for line in LOGS[-14:]:
        print("   ", line)


async def ws_check():
    hub = BrainHub(log=log)
    server = await serve_brain(hub, port=8799)
    reg = ActionRegistry(log=log)
    try:
        async with WsHands() as hands:
            tr = Transcript(registry=default_registry(log=log), log=log)
            contacts = ConversationList(log=log)
            bridge = HandsBridge(_SendOnly(hands), transcript=tr, log=log, contacts=contacts,
                                 toolbox=ToolBoxPanel(reg, log=log))
            frame = bridge.toolbox.pick("上官云梦", "spar")
            bridge._present(frame, to_brain=False)
            reply = await hands.roundtrip(frame)
            contacts.ingest(reply, tr.ingest(reply))
            print(tr.render_text())
            print(contacts.render_text())
    finally:
        server.close()
        await server.wait_closed()


class _SendOnly:
    """功能盒的发送口接真 WS 客户端（渲染与发送各走各的）。"""

    def __init__(self, ws):
        self._ws = ws

    def send(self, frame):
        import json as _json
        asyncio.get_event_loop().create_task(self._ws.send(_json.dumps(frame)))

    def recv_nowait(self):
        return None


if __name__ == "__main__":
    main()
