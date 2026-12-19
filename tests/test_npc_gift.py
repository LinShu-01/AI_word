"""NPC 向玩家赠礼（12-19）契约：和玩家送礼**同一套**卡 / 同一套结算帧 / 同一套图标。

流程（双臂一个方向）：
  模型回话末尾写 [赠: 名称×数量] → hub 按 bag 核对并补 icon/grade → npc_reply 带 GIFT 渲染键
  （bubble + card，side=npc，gift_status=pending）→ 玩家在卡上点「收下 / 谢绝」→ 双手发
  npc_gift_answer → 大脑回 gift_resolve（和玩家送礼同一个结算帧）→ 双手按卡片侧决定方向
  （npc 侧 → PropsTransfer.GiveFromNpc 反向转移）→ 大脑让 NPC 接一句（合成结算回合）。
"""
from pathlib import Path

from brain.agent.dialogue import DialogueAgent
from brain.llm.base import Reply
import brain.transport.hub as hub_mod
from brain.transport import protocol
from brain.transport.hub import BrainHub
from brain.view import ViewSession
from brain.view import npc_gift as ng
from hands.UI.Messages import Message
from hands.UI.Messages.gift import render

ROOT = Path(__file__).resolve().parents[1]
NPC = "上官惜雪"
BAG = [
    {"item_name": "六品蓄力丹", "count": 1, "grade": 4, "icon": "六品蓄力丹"},
    {"item_name": "双桂草", "count": 2, "grade": 1, "icon": "双桂草"},
]


def source(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


class _Engine:
    def __init__(self, text: str = "拿着吧。"):
        self.text = text
        self.calls = []

    def reply(self, persona, history, npc_id="", facts=None, on_delta=None, **kw):
        self.calls.append({"history": list(history), "facts": dict(facts or {})})
        return Reply(text=self.text, model="测试档")


class _AskEngine(_Engine):
    """带判官口子的引擎（hub._judge_once 认 _models/_client）。"""

    def __init__(self, text: str, judge_text: str):
        super().__init__(text)
        self.judge_text = judge_text
        self.judge_calls = []
        outer = self

        class _Client:
            def chat(self, entry, messages, key, on_delta=None):
                outer.judge_calls.append(messages)
                return Reply(text=outer.judge_text)

        class _Models:
            def active(self): return {"id": "x", "label": "判官档", "context_window": 65536, "model": "m"}
            def ready(self, e): return True, ""
            def key_for(self, mid): return "k"

        self._client = _Client()
        self._models = _Models()


def _hub(engine, npc=NPC):
    logs = []
    hub = BrainHub(log=lambda *a: logs.append(" ".join(str(x) for x in a)), engine=engine)
    a = DialogueAgent(npc, engine=engine)
    a.facts = {"对你的态度": "亲近"}
    a.bag = [dict(r) for r in BAG]
    a.relation = "道侣"
    hub._agents[npc] = a
    return hub, a, logs


def _answer(npc: str, gid: str, accepted: bool) -> dict:
    return {"type": "event", "event": protocol.EV_NPC_GIFT_ANSWER, "npc_id": npc,
            "gift_id": gid, "accepted": accepted, "side": "system", "msg_kind": "system"}


# ---- 纯函数 ----

def test_parse_mark_reads_items_and_strips_the_line():
    items, clean = ng.parse_mark("这颗丹你拿着。\n[赠: 六品蓄力丹×1、双桂草×2]")
    assert items == [{"item_name": "六品蓄力丹", "count": 1}, {"item_name": "双桂草", "count": 2}]
    assert clean == "这颗丹你拿着。"
    assert ng.parse_mark("没写标记") == ([], "没写标记")
    # 全角冒号 / x 写法 / 没写数量按 1
    items, _ = ng.parse_mark("[赠：六品蓄力丹 x2，双桂草]")
    assert items == [{"item_name": "六品蓄力丹", "count": 2}, {"item_name": "双桂草", "count": 1}]


def test_inventory_comes_from_the_bag_and_validate_keeps_icon_and_grade():
    inv = ng.inventory(BAG)
    assert inv["六品蓄力丹"] == {"item_name": "六品蓄力丹", "count": 1, "grade": 4,
                              "icon": "六品蓄力丹"}
    got = ng.validate([{"item_name": "六品蓄力丹", "count": 5},
                       {"item_name": "九转还魂丹", "count": 1}], inv)
    assert got == [{"item_name": "六品蓄力丹", "count": 1, "icon": "六品蓄力丹", "grade": 4}]
    assert ng.validate([{"item_name": "九转还魂丹", "count": 1}], inv) == []
    assert ng.inventory(None) == {} and ng.inventory([]) == {}


def test_looks_like_ask_only_filters_obvious_requests():
    assert ng.looks_like_ask("能给我点丹药吗") is True
    assert ng.looks_like_ask("借我几块灵石") is True
    assert ng.looks_like_ask("今天天气不错") is False


# ---- hub：自主 / 看玩家需要 ----

def test_spontaneous_gift_makes_the_same_card_shape_as_the_player_gift():
    eng = _Engine("这颗丹你拿去。\n[赠: 六品蓄力丹×1]")
    hub, a, logs = _hub(eng)
    out = hub.handle(protocol.player_message(NPC, "最近修炼可还顺？"))
    # 模型收到了舞台指示（随身之物 + [赠: …] 写法）
    seen = eng.calls[0]["history"][-1]["text"]
    assert "六品蓄力丹×1" in seen and "[赠:" in seen
    reply = [f for f in out if f["event"] == protocol.EV_NPC_REPLY]
    assert len(reply) == 1
    r = reply[0]
    assert "[赠" not in r["text"] and r["text"] == "这颗丹你拿去。"
    assert r["msg_kind"] == protocol.GIFT
    assert r["gifts"] == [{"item_name": "六品蓄力丹", "count": 1, "icon": "六品蓄力丹", "grade": 4}]
    assert r["gift_id"].startswith("ng")
    assert r.get("gift_status", "pending") == "pending"     # 和玩家送礼那张卡同一个状态
    # 没有直接转移帧：等玩家在卡上表态
    assert all(f["event"] not in ("npc_gift", protocol.EV_NPC_GIFT_ANSWER) for f in out)
    # 落库/记忆里控制标记已剥净
    assert all("[赠" not in m["text"] for m in a.history)


def test_npc_gift_card_renders_on_the_npc_side_like_the_player_card():
    f = protocol.npc_reply(NPC, "拿着。", msg_id="t1", msg_kind=protocol.GIFT,
                           gifts=[{"item_name": "六品蓄力丹", "count": 1,
                                   "icon": "六品蓄力丹", "grade": 4}],
                           gift_id="ngt1")
    blocks = render(Message("gift", f["side"], f))
    assert [(b.role, b.side) for b in blocks] == [("bubble", "npc"), ("card", "npc")]
    wire = blocks[1].to_wire()
    assert wire["gift_id"] == "ngt1" and wire["gift_status"] == "pending"
    assert wire["items"][0]["icon"] == "六品蓄力丹" and wire["items"][0]["grade"] == 4


def test_session_renders_npc_card_pending_then_answer_goes_through_gift_resolve():
    eng = _Engine("拿着。\n[赠: 双桂草×2]")
    hub, a, logs = _hub(eng)
    ses = ViewSession(hub)
    out = ses.on_frame(protocol.player_message(NPC, "在忙什么"))
    cards = [b for f in out if f.get("event") == protocol.EV_UI_RENDER
             for b in f.get("blocks", []) if b.get("role") == "card"]
    assert len(cards) == 1 and cards[0]["side"] == "npc"
    assert cards[0]["gift_status"] == "pending" and cards[0]["items"][0]["icon"] == "双桂草"
    gid = cards[0]["gift_id"]
    before = len(eng.calls)
    out2 = ses.on_frame(_answer(NPC, gid, True))
    res = [f for f in out2 if f.get("event") == protocol.EV_GIFT_RESOLVE]
    assert len(res) == 1 and res[0]["gift_id"] == gid and res[0]["accepted"] is True
    assert out2.index(res[0]) == 0, "结算帧先发（双手立刻转移+改卡），NPC 接话随后"
    assert len(eng.calls) == before + 1
    seen = eng.calls[-1]["history"][-1]["text"]
    assert "收下" in seen and "双桂草×2" in seen


def test_declined_answer_tells_him_it_was_refused():
    eng = _Engine("拿着。\n[赠: 双桂草×2]")
    hub, a, logs = _hub(eng)
    ses = ViewSession(hub)
    out = ses.on_frame(protocol.player_message(NPC, "在忙什么"))
    gid = next(b["gift_id"] for f in out if f.get("event") == protocol.EV_UI_RENDER
               for b in f.get("blocks", []) if b.get("role") == "card")
    out2 = ses.on_frame(_answer(NPC, gid, False))
    res = next(f for f in out2 if f.get("event") == protocol.EV_GIFT_RESOLVE)
    assert res["accepted"] is False
    seen = eng.calls[-1]["history"][-1]["text"]
    assert "谢绝" in seen and "双桂草×2" in seen


def test_no_bag_means_no_gift_talk_at_all():
    eng = _Engine("拿着。\n[赠: 六品蓄力丹×1]")
    hub, a, logs = _hub(eng)
    a.bag = []
    out = hub.handle(protocol.player_message(NPC, "在忙什么"))
    assert all(f["event"] != protocol.EV_NPC_GIFT_ANSWER for f in out)
    r = next(f for f in out if f["event"] == protocol.EV_NPC_REPLY)
    assert r["msg_kind"] == protocol.TEXT      # 没武装 → 不剥标记也不成卡
    assert "[赠" not in eng.calls[0]["history"][-1]["text"]


def test_mark_for_something_he_does_not_have_is_void():
    eng = _Engine("拿着。\n[赠: 九转还魂丹×1]")
    hub, a, logs = _hub(eng)
    out = hub.handle(protocol.player_message(NPC, "在忙什么"))
    r = next(f for f in out if f["event"] == protocol.EV_NPC_REPLY)
    assert r["msg_kind"] == protocol.TEXT and "[赠" not in r["text"]
    assert any("随身之物" in l for l in logs)


def test_cooldown_stops_him_from_shoving_gifts_every_turn():
    eng = _Engine("拿着。\n[赠: 六品蓄力丹×1]")
    hub, a, logs = _hub(eng)
    out1 = hub.handle(protocol.player_message(NPC, "第一句"))
    assert any(f["event"] == protocol.EV_NPC_REPLY and f.get("msg_kind") == protocol.GIFT
               for f in out1)
    blocked = 0
    while not any(f["event"] == protocol.EV_NPC_REPLY and f.get("msg_kind") == protocol.GIFT
                  for f in hub.handle(protocol.player_message(NPC, f"闲聊{blocked}"))):
        # 冷却中：模型这次收到的舞台指示里没有 [赠: …] 的写法
        assert "[赠:" not in eng.calls[-1]["history"][-1]["text"]
        blocked += 1
        assert blocked <= hub_mod._NPC_GIFT_COOLDOWN, "冷却应当有限，到点又摆出来"
    assert blocked == hub_mod._NPC_GIFT_COOLDOWN


# ---- hub：玩家开口讨要（不一定成）----

def test_asking_is_refused_when_the_roll_misses_and_his_mark_is_ignored(monkeypatch):
    eng = _AskEngine("……拿去吧。\n[赠: 六品蓄力丹×1]", judge_text="1|95|开了口讨丹药")
    hub, a, logs = _hub(eng)
    monkeypatch.setattr(hub_mod.random, "random", lambda: 0.99)
    out = hub.handle(protocol.player_message(NPC, "能给我点丹药吗"))
    assert eng.judge_calls, "讨要要先问判官"
    assert any("讨要概率" in l and "不给" in l for l in logs), logs
    r = next(f for f in out if f["event"] == protocol.EV_NPC_REPLY)
    assert r["msg_kind"] == protocol.TEXT and "[赠" not in r["text"]
    # 模型收到的结算指示是"婉拒"
    assert "不愿给" in eng.calls[0]["history"][-1]["text"]
    assert any("没掷中" in l for l in logs)


def test_asking_succeeds_when_the_roll_lands_and_tells_him_to_write_the_mark(monkeypatch):
    eng = _AskEngine("罢了，你拿去。\n[赠: 六品蓄力丹×1]", judge_text="1|80|开了口讨丹药")
    hub, a, logs = _hub(eng)
    monkeypatch.setattr(hub_mod.random, "random", lambda: 0.0)
    out = hub.handle(protocol.player_message(NPC, "能给我点丹药吗"))
    note = eng.calls[0]["history"][-1]["text"]
    assert "舍得给" in note and "[赠:" in note
    r = next(f for f in out if f["event"] == protocol.EV_NPC_REPLY)
    assert r["msg_kind"] == protocol.GIFT and r["gifts"][0]["count"] == 1
    assert any("讨要概率" in l for l in logs)


def test_judge_saying_not_asking_falls_back_to_a_plain_offer(monkeypatch):
    eng = _AskEngine("拿着。\n[赠: 六品蓄力丹×1]", judge_text="0|0|只是闲聊")
    hub, a, logs = _hub(eng)
    out = hub.handle(protocol.player_message(NPC, "有没有空聊两句"))
    assert any(f["event"] == protocol.EV_NPC_REPLY and f.get("msg_kind") == protocol.GIFT
               for f in out)
    assert "随身带着" in eng.calls[0]["history"][-1]["text"]


def test_judge_unavailable_blocks_gift_talk_instead_of_guessing():
    eng = _Engine("拿着。\n[赠: 六品蓄力丹×1]")   # 没有判官口子 → _judge_ask 返 None
    hub, a, logs = _hub(eng)
    out = hub.handle(protocol.player_message(NPC, "能给我点丹药吗"))
    r = next(f for f in out if f["event"] == protocol.EV_NPC_REPLY)
    assert r["msg_kind"] == protocol.TEXT
    assert "[赠:" not in eng.calls[0]["history"][-1]["text"]


# ---- 不干扰正向赠礼 ----

def test_player_gift_turn_does_not_also_arm_the_npc_gift():
    eng = _Engine("好，我收下。[收下]")
    hub, a, logs = _hub(eng)
    out = hub.handle(protocol.player_message(
        NPC, "收好", gifts=[{"item_name": "九转丹", "count": 2}], gift_id="g1"))
    assert any(f["event"] == protocol.EV_GIFT_RESOLVE for f in out)
    assert not any(f["event"] == protocol.EV_NPC_REPLY and f.get("msg_kind") == protocol.GIFT
                   for f in out)
    note = eng.calls[0]["history"][-1]["text"]
    assert "[赠:" not in note


# ---- 同一套：C# 接线（字面契约）----

def test_csharp_reuses_one_resolve_and_picks_direction_by_card_side():
    p = source("csharp/ui/Painter.cs")
    take = p[p.index("private void TakeGiftResolve(Frame f)"):]
    take = take[:take.index("private void RememberReturned")]
    assert "bool fromNpc" in take and 'b.Side == "npc"' in take
    assert "PropsTransfer.GiveFromNpc(npcKey, items" in take
    assert "PropsTransfer.Give(npcKey, items" in take
    # 玩家对 NPC 礼的表态：Claim 一次 + 注册回写 + 发 npc_gift_answer
    ans = p[p.index("private void AnswerNpcGift("):]
    ans = ans[:ans.index("private string kvKeyForGift")]
    assert "GiftCards.Claim(gid)" in ans and "GiftCards.Register(gid" in ans
    assert "Protocol.NpcGiftAnswer(npcId, gid, accepted)" in ans
    # 卡片按钮：NPC 侧 pending 才有 收下/谢绝，玩家侧 pending 仍是 撤回
    card = p[p.index('if (b.Role == "card")', p.index("private float Bubble(")):]
    assert '!mine && b.GiftStatus == "pending"' in card
    assert '"收下"' in card and '"谢绝"' in card
    assert 'mine && b.GiftStatus == "pending"' in card and '"撤回"' in card
    pr = source("csharp/bridge/Protocol.cs")
    assert 'EvNpcGiftAnswer = "npc_gift_answer"' in pr
    assert "public static string NpcGiftAnswer(" in pr


def test_csharp_bag_carries_icon_and_grade_and_card_text_is_not_duplicated():
    pr = source("csharp/bridge/Protocol.cs")
    assert "public sealed class BagItem" in pr and "public List<BagItem> Bag;" in pr
    assert '"item_name"' in pr and '"icon"' in pr and '"grade"' in pr and '"bag"' in pr
    np = source("csharp/GameAdapter/NpcProbe.cs")
    assert "PropsProbe.SnapshotOf(u, null)" in np
    assert "NpcFacts.BagItems(bagRows)" in np and "Bag = " in np
    f = source("csharp/GameAdapter/NpcFacts.cs")
    assert '"随身之物"' in f and "BagItems(" in f and "BagText(" in f
    assert "PropsIconLoader.KeyOf(r.PropsItem, r.Name)" in f
    p = source("csharp/ui/Painter.cs")
    assert 'sb.Length > 0 && b.Role != "card"' in p, "礼物卡正文已含物品名，Line 不再并一遍"
