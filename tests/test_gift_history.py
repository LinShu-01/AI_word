"""赠礼卡进历史（12-19 用户："聊天的赠送记录看不到"）。

以前赠礼只落了文字（玩家只送礼没打字时那条 text 还是空的）—— 一关游戏 / 一翻页，礼卡就没了：
历史回放只剩普通文字气泡、或者一个空泡。现在 messages 表多一列 gift_json：
`{gift_id, status, items}`（items 和送礼明细同形：item_name/count/icon/grade）；
送礼那一轮 attach_gift 挂到那条消息上，结论（gift_resolve / npc_gift_answer）出来再 set_gift_status；
历史回放（_history_frames）看到 gift 就还原成 GIFT 渲染键 → 同一套 gift 渲染器重画 bubble + card。
"""
import sqlite3

from brain.llm.base import Reply
from brain.storage.chat_store import ChatStore
from brain.transport import protocol
from brain.transport.hub import BrainHub
from brain.view import ViewSession

GIFTS = [{"item_name": "九转丹", "count": 2, "icon": "九转丹", "grade": 3}]


def _store(tmp_path, world="1001"):
    return ChatStore(world, log=lambda *a: None, root=tmp_path)


class _AcceptEngine:
    def reply(self, persona, history, npc_id="", facts=None, on_delta=None, **kw):
        return Reply(text="好，我收下。[收下]", model="测试档")


class _GiftBackEngine:
    """NPC 回话里写 [赠: …]：把 NPC 送玩家那条回复落库时也要带上礼卡。"""

    def reply(self, persona, history, npc_id="", facts=None, on_delta=None, **kw):
        return Reply(text="这颗丹你拿去。\n[赠: 六品蓄力丹×1]", model="测试档")


# ---- chat_store ----

def test_gift_json_roundtrip_and_status_update(tmp_path):
    st = _store(tmp_path)
    st.append_message("a", "user", "收好", gift={"gift_id": "g1", "status": "pending",
                                                "items": GIFTS})
    rows, _ = st.messages("a")
    assert rows[0]["gift"]["gift_id"] == "g1"
    assert rows[0]["gift"]["items"] == GIFTS
    assert st.set_gift_status("a", "g1", "accepted") > 0
    rows, _ = st.messages("a")
    assert rows[0]["gift"]["status"] == "accepted"
    # 没送过礼的普通消息：gift is None（旧行也一样）
    st.append_message("a", "user", "普通")
    rows, _ = st.messages("a")
    assert rows[-1]["gift"] is None
    st.close()


def test_attach_gift_goes_to_the_latest_row_of_that_role(tmp_path):
    st = _store(tmp_path)
    st.append_message("a", "user", "送你")
    st.append_message("a", "npc", "收下")
    assert st.attach_gift("a", "user", {"gift_id": "g1", "status": "accepted", "items": GIFTS})
    rows, _ = st.messages("a")
    assert rows[0]["role"] == "user" and rows[0]["gift"]["gift_id"] == "g1"
    assert rows[1]["gift"] is None
    st.close()


def test_old_db_without_gift_column_is_migrated(tmp_path):
    db = tmp_path / "1001.db"
    con = sqlite3.connect(str(db))
    con.execute("CREATE TABLE messages (seq INTEGER PRIMARY KEY AUTOINCREMENT, npc_id TEXT NOT NULL,"
                " role TEXT NOT NULL, text TEXT NOT NULL, items_json TEXT NOT NULL DEFAULT '',"
                " ts REAL NOT NULL)")
    con.execute("INSERT INTO messages(npc_id,role,text,items_json,ts) VALUES('a','user','老消息','',1)")
    con.commit()
    con.close()
    st = _store(tmp_path)          # 打开就补列
    rows, _ = st.messages("a")
    assert rows[0]["text"] == "老消息" and rows[0]["gift"] is None
    st.append_message("a", "user", "新")
    assert st.attach_gift("a", "user", {"gift_id": "g2", "status": "pending", "items": GIFTS})
    rows, _ = st.messages("a")
    assert rows[-1]["gift"]["gift_id"] == "g2"
    st.close()


# ---- hub → 落库 ----

def test_player_gift_turn_attaches_the_card_to_the_saved_row(tmp_path):
    st = _store(tmp_path)
    hub = BrainHub(log=lambda *a: None, engine=_AcceptEngine(), chat_store=st, compressor=None)
    hub.handle(protocol.player_message("a", "收好", gifts=GIFTS, gift_id="g1"))
    rows, _ = st.messages("a")
    user = rows[0]
    assert user["role"] == "user" and user["gift"]["gift_id"] == "g1"
    assert user["gift"]["status"] == "accepted"
    assert user["gift"]["items"] == GIFTS
    st.close()


def test_npc_gift_saves_pending_and_the_answer_updates_the_status(tmp_path):
    st = _store(tmp_path)
    hub = BrainHub(log=lambda *a: None, engine=_GiftBackEngine(), chat_store=st, compressor=None)
    a = hub._agent("a")             # 走 _new_agent：persist 接线就在
    a.bag = [{"item_name": "六品蓄力丹", "count": 1, "grade": 4, "icon": "六品蓄力丹"}]
    hub.handle(protocol.player_message("a", "在忙什么"))
    rows, _ = st.messages("a")
    npc = [r for r in rows if r["role"] == "npc"][-1]
    assert npc["gift"]["status"] == "pending"
    gid = npc["gift"]["gift_id"]
    assert npc["gift"]["items"][0]["item_name"] == "六品蓄力丹"
    ses = ViewSession(hub, log=lambda *x: None)
    ses.on_frame({"type": "event", "event": protocol.EV_NPC_GIFT_ANSWER, "npc_id": "a",
                  "gift_id": gid, "accepted": True, "side": "system", "msg_kind": "system"})
    rows, _ = st.messages("a")
    # 表态之后 NPC 又接了一句（新的 npc 行不带礼）；带礼的那条还是原来那条，状态变成 accepted
    carded = [r for r in rows if (r.get("gift") or {}).get("gift_id") == gid]
    assert len(carded) == 1 and carded[0]["gift"]["status"] == "accepted"
    st.close()


# ---- 回放 ----

def test_history_replay_restores_the_gift_card_and_its_state(tmp_path):
    st = _store(tmp_path)
    st.append_message("a", "user", "", gift={"gift_id": "g1", "status": "accepted",
                                             "items": [{"item_name": "灵石", "count": 50,
                                                        "icon": "灵石", "grade": 0}]})
    st.append_message("a", "npc", "收下了")
    st.append_message("a", "npc", "拿着。", gift={"gift_id": "ngt9", "status": "returned",
                                                 "items": GIFTS})
    hub = BrainHub(log=lambda *a: None, engine=None, chat_store=st, compressor=None)
    ses = ViewSession(hub, log=lambda *x: None)
    frames = ses._history_frames("a", 0)
    blocks = frames[0]["blocks"]
    cards = [b for b in blocks if b.get("role") == "card"]
    assert len(cards) == 2, cards
    p = cards[0]
    assert p["side"] == "player" and p["gift_status"] == "accepted"
    assert p["gift_id"] == "g1" and p["items"][0]["item_name"] == "灵石"
    assert p["items"][0]["icon"] == "灵石" and p["items"][0]["count"] == 50
    n = cards[1]
    assert n["side"] == "npc" and n["gift_status"] == "returned" and n["gift_id"] == "ngt9"
    assert n["items"][0]["item_name"] == "九转丹"
    # 没有礼的普通行仍是普通气泡
    assert any(b.get("role") == "bubble" and b.get("text") == "收下了" for b in blocks)
    st.close()


# ---- C# 契约 ----

def test_csharp_scroll_defer_and_usage_repaint_contract():
    from pathlib import Path
    p = (Path(__file__).resolve().parents[1] / "csharp" / "ui" / "Painter.cs").read_text(encoding="utf-8")
    assert "bool scrolling = _scrollMovedAt > 0f && Time.unscaledTime - _scrollMovedAt < 0.25f;" in p
    assert "if (_dirty && _open && !scrolling) { Rebuild(); _dirty = false; }" in p
    assert '"[ui] Rebuild " + _active + " 流 " + stream.Count + " 块耗时 "' in p
