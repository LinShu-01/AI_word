"""聊天记录持久化 + 记忆压缩的契约测试（journal 2026-12-13）。

钉的是四件事：
1. 按存档隔离：写进 A 档的记录不会出现在 B 档；重进 A 档能原样回来。
2. 原文永不删：压缩只推进模型侧水位，翻记录吃的还是全量。
3. 摘要真的进上下文：build_messages 带 summary 时 system 里能翻出来。
4. 失败可见：没模型时点压缩要回一句人话，不静默。
"""
import json

from brain.agent.dialogue import DialogueAgent
from brain.llm.base import Reply
from brain.llm.compressor import Compressor, KEEP_RECENT
from brain.llm.context import build_messages
from brain.storage.chat_store import ChatStore, safe_world
from brain.transport import protocol
from brain.transport.hub import BrainHub
from brain.view import ViewSession


def _store(tmp_path, world="1001"):
    return ChatStore(world, log=lambda *a: None, root=tmp_path)


def test_messages_roundtrip_with_pagination(tmp_path):
    st = _store(tmp_path)
    for i in range(5):
        st.append_message("a", "user", f"第{i}句")
        st.append_message("a", "npc", f"回{i}")
    rows, has_more = st.messages("a", 0, 4)
    assert has_more and len(rows) == 4
    assert [r["text"] for r in rows] == ["第3句", "回3", "第4句", "回4"], rows  # 升序=时间序
    older, has_more2 = st.messages("a", rows[0]["seq"], 4)
    assert [r["text"] for r in older] == ["第1句", "回1", "第2句", "回2"] and has_more2, older
    st.close()


def test_upsert_session_only_touches_given_fields(tmp_path):
    st = _store(tmp_path)
    st.upsert_session("a", name="李秋水", relation="师傅")
    st.upsert_session("a", summary="前情")
    s = st.session("a")
    assert s["name"] == "李秋水" and s["relation"] == "师傅" and s["summary"] == "前情"
    st.close()


def test_items_json_survives(tmp_path):
    st = _store(tmp_path)
    st.append_message("a", "user", "看图", [{"name": "灵石", "count": 2}])
    rows, _ = st.messages("a")
    assert rows[0]["items"] == [{"name": "灵石", "count": 2}]
    st.close()


def test_safe_world_never_escapes_dir():
    assert safe_world("../evil") == ".._evil"
    assert "/" not in safe_world("../evil") and "\\" not in safe_world("..\\evil")
    assert safe_world("") == "unknown"


class _EchoEngine:
    """占位引擎：reply 成功即返回整句，history 里攒够才谈压缩。"""

    def __init__(self):
        self.seen = []

    def reply(self, persona, history, npc_id="", facts=None, on_delta=None,
              summary="", covered=0):
        self.seen.append({"summary": summary, "n": len(history)})
        return Reply(text="嗯。")


class _SumClient:
    def __init__(self, text="前情：玩家聊过修炼。"):
        self.text = text
        self.calls = []

    def chat(self, entry, messages, key, on_delta=None):
        self.calls.append(messages)
        return Reply(text=self.text)


_MODELS = {"active": {"id": "x", "label": "X", "context_window": 65536}}


class _Models:
    def active(self):
        return dict(_MODELS["active"])

    def ready(self, entry):
        return True, ""

    def key_for(self, mid):
        return "k"


def _agent_with(n):
    a = DialogueAgent("a", persona="李秋水")
    for i in range(n):
        a.history.append({"role": "user" if i % 2 == 0 else "npc", "text": f"句{i}"})
    return a


def test_compressor_folds_only_old_entries(tmp_path):
    a = _agent_with(KEEP_RECENT + 6)
    c = Compressor(_Models(), log=lambda *a_: None, client=_SumClient())
    summary, covered, folded, err = c.compress(a)
    assert err == "" and summary and folded == 6 and covered == 6
    src = c._client_of().calls[0][-1]["content"]
    assert "句0" in src and "句5" in src
    assert "句6" not in src, "最近 KEEP_RECENT 条不许被折进摘要"


def test_compressor_without_model_is_visible(tmp_path):
    a = _agent_with(KEEP_RECENT + 6)
    summary, covered, folded, err = Compressor(None, log=lambda *a_: None).compress(a)
    assert err and folded == 0 and summary == ""


def test_compressor_nothing_to_fold(tmp_path):
    a = _agent_with(4)
    summary, covered, folded, err = Compressor(_Models(), log=lambda *a_: None,
                                               client=_SumClient()).compress(a)
    assert err == "" and folded == 0, "刚聊几句就点压缩：不该谎称压过了"


def test_summary_rides_in_system_tail():
    entry = {"context_window": 65536}
    msgs, dropped, stats = build_messages(entry, "李秋水",
                                          [{"role": "user", "text": "你好"}],
                                          summary="前情：玩家送过灵石。")
    assert msgs[0]["role"] == "system" and "前情：玩家送过灵石。" in msgs[0]["content"]
    assert msgs[-1]["content"] == "你好"
    assert stats["used_pct"] >= 0 and stats["budget"] > 0


# ---- hub/session 接线 ----

def _hub(tmp_path, world="1001", engine=None):
    logs = []
    log = lambda *a: logs.append(" ".join(str(x) for x in a))
    hub = BrainHub(log=log, engine=engine or _EchoEngine(),
                   chat_store=_store(tmp_path, world), compressor=None)
    hub.world = world
    return hub, logs


def test_written_records_survive_reset(tmp_path):
    hub, _ = _hub(tmp_path)
    hub.handle(protocol.player_message("a", "还记得吗"))
    hub.reset()                       # 换档语义：内存清空
    assert hub._agents == {}
    rows, _ = hub.chat_store.messages("a")
    assert [r["role"] for r in rows] == ["user", "npc"], "落盘没接上或写漏了"
    a = hub._agent("a")               # 按需恢复：首次触达就从库里接回
    assert [h["text"] for h in a.history] == ["还记得吗", "嗯。"], "reset 后没从库里恢复记忆"
    hub.handle(protocol.player_message("a", "重进后再聊"))
    rows, _ = hub.chat_store.messages("a")
    assert [r["text"] for r in rows] == ["还记得吗", "嗯。", "重进后再聊", "嗯。"]


def test_worlds_do_not_bleed(tmp_path):
    hub_a, _ = _hub(tmp_path / "root", "1001")
    hub_b, _ = _hub(tmp_path / "root", "2002")
    hub_a.handle(protocol.player_message("a", "甲档的话"))
    hub_b.handle(protocol.player_message("a", "乙档的话"))
    rows_a, _ = hub_a.chat_store.messages("a")
    rows_b, _ = hub_b.chat_store.messages("a")
    assert [r["text"] for r in rows_a] == ["甲档的话", "嗯。"]
    assert [r["text"] for r in rows_b] == ["乙档的话", "嗯。"], "串档了"


def test_open_npc_replays_history(tmp_path):
    logs = []
    log = lambda *a: logs.append(" ".join(str(x) for x in a))
    hub = BrainHub(log=log, engine=_EchoEngine(), chat_store=_store(tmp_path))
    hub.world = "1001"
    s = ViewSession(hub, log=log)
    hub.handle(protocol.player_message("a", "早"))
    s.transcript._blocks.clear()
    out = s.on_frame(protocol.open_npc("a"))
    kinds = [protocol.kind(f) for f in out]
    assert "history" in kinds, out
    h = [f for f in out if protocol.kind(f) == "history"][0]
    texts = [b["text"] for b in h["blocks"]]
    assert "早" in texts and "嗯。" in texts
    assert h["has_more"] is False and h["oldest_seq"] > 0


def test_compress_click_reports_and_updates_usage(tmp_path):
    logs = []
    log = lambda *a: logs.append(" ".join(str(x) for x in a))
    eng = _EchoEngine()
    hub = BrainHub(log=log, models=_Models(), engine=eng,
                   chat_store=_store(tmp_path),
                   compressor=Compressor(_Models(), log=log, client=_SumClient()))
    hub.world = "1001"
    for i in range(KEEP_RECENT + 4):
        hub.handle(protocol.player_message("a", f"聊{i}"))
    out = hub.handle(protocol.compress("a"))
    kinds = [protocol.kind(f) for f in out]
    assert kinds == ["system_note", "context_usage", "system_note", "context_usage"], out
    notes = [f["text"] for f in out if protocol.kind(f) == "system_note"]
    assert any("正在整理" in t for t in notes) and any("已回顾" in t for t in notes)
    a = hub._agent("a")
    assert a.summary and a.covered > 0
    # 压缩后的回合要把摘要带上（签名探测那条链）
    eng.seen.clear()
    hub.handle(protocol.player_message("a", "压完再聊"))
    assert eng.seen[-1]["summary"], "摘要没注入下一回合"


def test_compress_without_history_is_visible(tmp_path):
    hub, _ = _hub(tmp_path)
    out = hub.handle(protocol.compress("nobody"))
    assert protocol.kind(out[0]) == "system_note"
    assert "聊过" in out[0]["text"] or "没" in out[0]["text"], out


def test_switch_world_restores_contacts(tmp_path, monkeypatch):
    from brain.storage import settings as S
    monkeypatch.setattr(S, "chat_dir", lambda: tmp_path)   # 测试不碰真用户目录
    st = _store(tmp_path, "1001")
    st.append_message("a", "user", "早")
    st.upsert_session("a", name="李秋水", relation="师傅")
    st.checkpoint()   # 这一档是"存过"的：先固化，再模拟重进
    st.close()
    logs = []
    log = lambda *a: logs.append(" ".join(str(x) for x in a))
    hub = BrainHub(log=log, engine=_EchoEngine())
    s = ViewSession(hub, log=log)
    s.on_frame(protocol.npc_list([], "1001"))
    rows = s.contacts.rows()
    assert any(r["name"] == "李秋水" for r in rows), \
        f"重进存档左列没接回老对话：{rows}"
    assert hub.chat_store is not None and hub.world == "1001"


def test_auto_compress_after_truncation(tmp_path):
    """上一轮发生截断（truncated>0）→ 下一句开口前自动折摘要，不等玩家点（被丢的进摘要而不是消失）。

    注意：触发信号是 Reply.truncated 这个结构化字段，**不是** note 文案——文案给玩家看、会改。
    """
    class _FullNoteEngine:
        def reply(self, persona, history, npc_id="", facts=None, on_delta=None,
                  summary="", covered=0):
            return Reply(text="嗯。", note="较早的话已收进记忆，最近的都带上了", truncated=3)

    logs = []
    log = lambda *a: logs.append(" ".join(str(x) for x in a))
    hub = BrainHub(log=log, models=_Models(), engine=_FullNoteEngine(),
                   chat_store=_store(tmp_path),
                   compressor=Compressor(_Models(), log=log, client=_SumClient()))
    hub.world = "1001"
    for i in range(KEEP_RECENT + 2):
        hub.handle(protocol.player_message("a", f"聊{i}"))
    a = hub._agent("a")
    assert a.needs_compress is True
    hub.handle(protocol.player_message("a", "满了之后的一句"))
    assert a.summary, "自动兜底没把摘要写回来"
    assert any("已自动回顾" in l for l in logs), logs


def test_each_turn_refreshes_context_usage(tmp_path):
    """顶栏百分比必须跟着每回合走：删掉 `emit_usage(npc_id, r)` 这条接线，此测试要红。"""
    class R:
        def active(self):
            return {"id": "x", "label": "X", "base_url": "https://x/v1", "model": "m",
                    "context_window": 8192}

        def ready(self, entry):
            return True, ""

        def key_for(self, mid):
            return "k"

    class Stub:
        def chat(self, entry, messages, key, on_delta=None):
            return Reply(text="听见了")

    from brain.llm.service import LLMService
    hub = BrainHub(log=lambda *a: None, models=R(),
                   engine=LLMService(R(), log=lambda *a: None, client=Stub()),
                   chat_store=_store(tmp_path))
    hub.world = "1001"
    out = hub.handle(protocol.player_message("a", "在吗"))
    usage = [f for f in out if protocol.kind(f) == protocol.EV_CONTEXT_USAGE]
    assert usage and usage[-1]["used_pct"] >= 0, out


def test_chat_dir_frames(tmp_path):
    class FakeSettings:
        def __init__(self):
            self.dir = str(tmp_path / "chats")

        def chat_dir_info(self, log=print):
            return {"path": self.dir, "default": str(tmp_path / "def"),
                    "is_default": False, "hint": ""}

        def set_chat_dir(self, raw, log=print):
            if "坏" in raw:
                return "这个目录建不开"
            self.dir = raw
            return None

    logs = []
    hub = BrainHub(log=lambda *a: logs.append(" ".join(map(str, a))),
                   settings_store=FakeSettings())
    out = hub.handle(protocol.chat_dir_get())
    assert protocol.kind(out[0]) == "chat_dir" and out[0]["is_default"] is False
    out = hub.handle(protocol.chat_dir_set("坏路径"))
    assert protocol.kind(out[0]) == "system_note" and "没改" in out[0]["text"], out
    out = hub.handle(protocol.chat_dir_set(str(tmp_path / "new")))
    assert out[-1]["path"] == str(tmp_path / "new")


# ---- 经历：与对话分表的第二本记忆 ----

def test_events_are_deduped_by_content(tmp_path):
    """探针每轮可能重报同样几条：去重必须落在库里，不能指望双手自己记得发过什么。"""
    s = _store(tmp_path, "w")
    rows = [{"month": 14, "text": "我与李秋水进行了双修！"},
            {"month": 15, "text": "在一处灵气充裕的区域中修炼，修为有进"}]
    assert s.append_events("n1", rows) == 2
    assert s.append_events("n1", rows) == 0        # 一模一样再报一次 → 一条都不进
    assert s.append_events("n1", [{"month": 16, "text": "新事"}]) == 1


def test_events_do_not_pollute_the_chat_transcript(tmp_path):
    """经历不是谁说的话：它绝不能出现在翻记录的气泡里。"""
    s = _store(tmp_path, "w")
    s.append_events("n1", [{"month": 1, "text": "初入八荒。"}])
    msgs, more = s.messages("n1")
    assert msgs == [] and more is False
    summary, _cov, hist = s.history_for_agent("n1")
    assert summary == "" and hist == []


def test_recent_events_come_back_oldest_first(tmp_path):
    s = _store(tmp_path, "w")
    s.append_events("n1", [{"month": 3, "text": "丙"}, {"month": 1, "text": "甲"}])
    s.append_events("n1", [{"month": 2, "text": "乙"}])
    assert [e["text"] for e in s.recent_events("n1", 3)] == ["甲", "乙", "丙"]
    assert [e["text"] for e in s.recent_events("n1", 1)] == ["丙"]


def test_events_block_is_empty_without_data():
    """没经历就不许留一个空标题——空段会教模型去编。"""
    from brain.llm.context import events_block
    assert events_block([]) == ""
    assert events_block(None) == ""
    assert events_block([{"month": 0, "text": "   "}]) == ""


def test_events_block_says_whose_memories_these_are():
    """游戏日志是以"我"写的；必须说清这个"我"是他本人，否则他会把玩家干的事认成自己干的。"""
    from brain.llm.context import events_block
    text = events_block([{"month": 14, "text": "我与李秋水进行了双修！"}])
    assert "以「我」为你" in text
    assert "双修" in text and "年" in text and "月" in text
    assert "没记在这里的" in text          # 防编的口子必须留着


def test_events_reach_the_system_prompt(tmp_path):
    """端到端：双手在 npc_list 里带 events → 入库 → 下一轮 system 里就有这段。"""
    s = _store(tmp_path, "w")
    hub = BrainHub(log=lambda *a: None, models=None, chat_store=s, compressor=None)
    hub.bind_world("w")
    vs = ViewSession(hub, log=lambda *a: None)

    vs.on_frame(protocol.npc_list(
        [{"id": "n1", "name": "李秋水", "relation": "道侣",
          "events": [{"month": 14, "text": "我与李秋水进行了双修！"}]}], world="w"))

    # bind_world 会换掉 store 实例（旧的那个被 close），要读 hub 手上那份
    assert [e["text"] for e in hub.chat_store.recent_events("n1", 5)] == ["我与李秋水进行了双修！"]
    a = hub._agent("n1")
    assert a.events and a.events[0]["text"].startswith("我与李秋水")


def test_month_text_is_one_assumption_in_one_place():
    """月序换算目前是**未验证的假设**（1 基、12 月为一年）。真机对不上时只改这一处。"""
    from brain.llm.context import _month_text
    assert _month_text(1) == "1年1月 "
    assert _month_text(12) == "1年12月 "
    assert _month_text(13) == "2年1月 "
    assert _month_text(0) == ""            # 不知道就别编时间


def test_native_action_end_is_recorded_as_an_experience(tmp_path):
    """原生动作**走完**时记一笔经历（不是点下去那一刻）。

    为什么大脑要自己记：游戏的经历簿是懒加载的（`GetLogDataSync` 对玩家和 NPC 都返回空，
    只有打开过「经历」页才进内存），所以不能等它。而"玩家来找我做了什么"大脑确定知道。
    措辞必须中性——`ok` 只是引擎受理，记成"我答应了"会把被拒的论道也记成发生过。
    """
    s = _store(tmp_path, "w")
    hub = BrainHub(log=lambda *a: None, models=None, chat_store=s, compressor=None)
    vs = ViewSession(hub, log=lambda *a: None)
    vs.on_frame(protocol.native_action_end("n1", "双修", ok=True))

    rows = s.recent_events("n1", 5)
    assert [r["text"] for r in rows] == ["玩家来找我双修"], rows
    assert rows[0]["month"] == 0          # 月份未知就不带，不猜


# ---- 经历必须跟着存档走：没存档 = 没发生 ----

def test_events_are_dropped_when_nothing_was_saved(tmp_path):
    """进程退出/换档时没存档 → 这段时间写进去的经历不能留下来。

    为什么必须有这条：经历是"发生过的事"，玩家没存档就重进，世界回到存档时刻，
    他却记得那件没发生的事——那比失忆更糟。
    """
    s = ChatStore("w", log=lambda *a: None, root=tmp_path)
    assert s.append_events("n1", [{"month": 0, "text": "与玩家双修"}]) == 1
    assert [r["text"] for r in s.recent_events("n1")] == ["与玩家双修"]   # 本局看得到（草稿）
    s.close()                                                          # 没存档就退出

    again = ChatStore("w", log=lambda *a: None, root=tmp_path)
    assert again.recent_events("n1") == [], "没存档的经历不该留在库里"
    again.close()


def test_events_survive_when_the_game_saved(tmp_path):
    s = ChatStore("w", log=lambda *a: None, root=tmp_path)
    s.append_events("n1", [{"month": 0, "text": "与玩家双修"}])
    assert s.checkpoint() == 1          # 游戏存档
    s.close()

    again = ChatStore("w", log=lambda *a: None, root=tmp_path)
    assert [r["text"] for r in again.recent_events("n1")] == ["与玩家双修"]
    again.close()


def test_load_rolls_back_unsaved_experiences(tmp_path):
    s = ChatStore("w", log=lambda *a: None, root=tmp_path)
    s.append_events("n1", [{"month": 0, "text": "存档前发生的事"}])
    s.checkpoint()
    s.append_events("n1", [{"month": 0, "text": "存档后没再存的事"}])
    assert s.discard() >= 1             # 读档：回到存档时刻

    texts = [r["text"] for r in s.recent_events("n1")]
    assert texts == ["存档前发生的事"], texts
    s.close()


def test_player_facts_broadcast_and_can_be_cleared(tmp_path):
    """双手每 15 秒报一次；空表 = 没探到 → 必须清掉，别拿上一局的旧身份冒充这一局。"""
    s = _store(tmp_path, "w")
    hub = BrainHub(log=lambda *a: None, models=None, chat_store=s, compressor=None)
    a = hub._agent("n1")

    hub.set_player_facts([{"k": "名字", "v": "檩树"}, {"k": "境界", "v": "元婴"}])
    assert a.player_facts == {"名字": "檩树", "境界": "元婴"}

    hub.set_player_facts([])
    assert a.player_facts == {}, "清空没生效，会带着上一局的身份说话"


def test_compressor_uses_its_own_system_not_the_chat_persona():
    """摘要器不许拿聊天人设当 system（2026-12-14 真机）。

    人设里写着"一到三句""问一句答一句就够"，模型照着人设写摘要，
    572 字的记忆被压成一句 29 字，上下文全丢 → NPC 开始复读最近两轮。
    """
    from brain.llm.compressor import _SUMMARY_SYSTEM
    a = _agent_with(KEEP_RECENT + 6)
    c = Compressor(_Models(), log=lambda *a_: None, client=_SumClient())
    c.compress(a)
    msgs = c._client_of().calls[0]
    assert msgs[0]["role"] == "system"
    assert msgs[0]["content"] == _SUMMARY_SYSTEM
    assert "李秋水" not in msgs[0]["content"], "聊天人设又混进摘要器的 system 了"
    assert "{who}" not in msgs[1]["content"], "指令里留了没填的占位符"


def test_compressor_keeps_old_summary_when_output_collapses():
    """上游把整段记忆压成一句话时，不许覆盖旧摘要（一次就丢几十轮约定）。"""
    a = _agent_with(KEEP_RECENT + 6)
    a.summary = "旧" * 300                      # 已经有肉
    c = Compressor(_Models(), log=lambda *a_: None, client=_SumClient(text="嗯，聊过。"))
    summary, covered, folded, err = c.compress(a)
    assert err == "" and folded == 6
    assert summary == "旧" * 300, "摘要被压成一句话时应当保留旧的"
    assert covered == 6, "水位仍要前进，否则下一轮重压同一段"


def test_short_summary_is_accepted_when_there_was_nothing_before():
    """旧摘要本来就没有（头一次压），短是正常的，不许误判成压坏。"""
    a = _agent_with(KEEP_RECENT + 6)
    c = Compressor(_Models(), log=lambda *a_: None, client=_SumClient(text="前情：聊过修炼。"))
    summary, covered, folded, err = c.compress(a)
    assert err == "" and summary == "前情：聊过修炼。" and folded == 6


def test_summary_watermark_reaches_the_database(tmp_path):
    """压缩后水位必须落库（2026-12-14 真机）。

    之前只落 summary 不落 covered_seq，重启后 `history_for_agent` 从 0 起回放全量，
    摘要 + 全部原文一起喂进去 → 上下文立刻又"满"，每轮重压一遍，
    摘要被反复覆盖成一句话（真机 572 字 → 1168 字 → 29 字）。
    """
    hub, logs = _hub(tmp_path)
    for i in range(KEEP_RECENT + 4):
        hub.handle(protocol.player_message("a", f"第{i}句"))
    a = hub._agent("a")
    c = Compressor(_Models(), log=lambda *x: None, client=_SumClient(text="前情：" + "事" * 200))
    summary, covered, folded, err = c.compress(a)
    assert err == "" and folded > 0
    hub.chat_store.upsert_session("a", summary=summary, covered_seq=covered)   # hub 的落库形态
    saved = hub.chat_store.session("a")
    assert int(saved["covered_seq"]) == covered > 0, "水位没落库"
    _, covered_back, rest = hub.chat_store.history_for_agent("a")
    assert covered_back == covered
    assert len(rest) == KEEP_RECENT, "水位之后只该剩最近这几条"


def test_game_event_is_stored_as_sys_not_as_the_player(tmp_path):
    """游戏事件不许在库里冒充玩家发言（2026-12-14 用户点名）。

    真机库里 5 条被记成 user 的「（论道结束了）…」玩家一个字都没打过，
    回放时画成他自己的气泡，谁也分不清哪句是谁说的。
    """
    hub, _ = _hub(tmp_path)
    sess = ViewSession(hub, log=lambda *x: None)
    sess.on_frame(protocol.native_action_end("a", "论道", True,
                                             outcome={"isDiscoveryComplete": False}))
    sess.on_frame(protocol.player_message("a", "我去寻你"))
    rows, _ = hub.chat_store.messages("a")
    roles = [r["role"] for r in rows]
    assert roles == ["sys", "npc", "user", "npc"], roles
    assert rows[0]["text"].startswith("（论道"), rows[0]
    assert "没成" in rows[0]["text"], "outcome 说 False，就不许写成成功"


def test_sys_rows_replay_as_system_lines(tmp_path):
    """回放时 sys 要画成系统行，玩家气泡照旧（换档重看不许失真）。"""
    hub, _ = _hub(tmp_path)
    sess = ViewSession(hub, log=lambda *x: None)
    sess.on_frame(protocol.native_action_end("a", "论道", True))
    sess.on_frame(protocol.player_message("a", "嗯"))
    frames = sess._history_frames("a", 0)
    sides = [b["side"] for b in frames[0]["blocks"]]
    assert "system" in sides and "player" in sides, sides
    assert sides.index("system") < sides.index("player"), "事件应排在玩家发言之前"


def test_covered_entries_are_not_resent_to_the_model():
    """摘要覆盖过的旧话不再重发（2026-12-16）。

    原来 covered 一路传到 service 却没人用：压缩只是往 system 多塞一段摘要，
    历史一段没少——“压了等于没压”。库里原文不动，只决定这一轮喂给模型多少。
    """
    from brain.llm.service import LLMService
    seen = {}

    class _Client:
        def chat(self, entry, messages, key, on_delta=None):
            seen["msgs"] = messages
            return Reply(text="嗯。")

    class _Reg:
        def active(self): return {"id": "x", "label": "X", "context_window": 65536, "model": "m"}
        def ready(self, e): return True, ""
        def key_for(self, mid): return "k"

    hist = [{"role": "user" if i % 2 == 0 else "npc", "text": f"第{i}句"} for i in range(10)]
    svc = LLMService(_Reg(), log=lambda *a: None, client=_Client())
    svc.reply("李秋水", hist, summary="前情提要", covered=6)
    blob = "\n".join(m["content"] for m in seen["msgs"])
    for i in range(6):
        assert f"第{i}句" not in blob, f"第{i}句已被摘要覆盖，不该再发"
    assert "第6句" in blob and "前情提要" in blob, blob


def test_covered_slice_happens_before_the_length_cap():
    """长历史：先按摘要水位切、再套条数上限（12-18 21:35 真机）。

    原来顺序反了——先截成最近 MAX_HISTORY_ENTRIES 条，再按 covered 去切。
    covered 是"压缩那一刻从头数到哪一条"（≈ len-12，必然大于 len-24），
    于是每次都把截剩的那段切空：模型只收到 system，**连玩家这一句都没收到**。
    真机后果：赠礼那轮话跟礼物完全对不上（"对方婉拒了这份礼"），系统行说婉拒、
    NPC 说的却是前情提要里的旧话题。
    """
    from brain.llm.service import LLMService
    from brain.llm.context import MAX_HISTORY_ENTRIES
    seen = {}

    class _Client:
        def chat(self, entry, messages, key, on_delta=None):
            seen["msgs"] = messages
            return Reply(text="嗯。")

    class _Reg:
        def active(self): return {"id": "x", "label": "X", "context_window": 65536, "model": "m"}
        def ready(self, e): return True, ""
        def key_for(self, mid): return "k"

    n = MAX_HISTORY_ENTRIES + 16
    hist = [{"role": "user" if i % 2 == 0 else "npc", "text": f"第{i}句"} for i in range(n)]
    svc = LLMService(_Reg(), log=lambda *a: None, client=_Client())
    svc.reply("李秋水", hist, summary="前情提要", covered=n - 12)
    body = seen["msgs"][1:]
    blob = "\n".join(m["content"] for m in body)
    assert body, "被摘要覆盖之后整段历史切空了：模型连这一轮的话都没收到"
    assert "第0句" not in blob and f"第{n - 13}句" not in blob, "已被摘要覆盖的旧话不该再发"
    assert f"第{n - 12}句" in blob and f"第{n - 1}句" in blob, blob[-200:]


def test_long_history_triggers_a_proactive_fold(tmp_path):
    """上下文窗口那么大，等“被截断”才压等于永远不压（真机摘要长期 0 字）。"""
    hub, logs = _hub(tmp_path)
    a = hub._agent("a")
    for i in range(45):
        a.history.append({"role": "user" if i % 2 == 0 else "npc", "text": f"句{i}"})
    hub._compressor = Compressor(_Models(), log=lambda *x: None, client=_SumClient(text="前情：" + "事" * 200))
    hub.handle(protocol.player_message("a", "还在吗"))
    assert int((hub.chat_store.session("a") or {}).get("covered_seq") or 0) > 0, "长历史没有触发压缩"
    assert any("先把旧话收进记忆" in l or "已自动回顾" in l for l in logs), logs[-6:]


def test_proactive_fold_notice_is_rendered_not_raw_system_note(tmp_path):
    """自动压缩的提示必须经渲染链出 ui_render，不能把裸 `system_note` 事件拍给 C#。

    12-19 真机截图：「收到不认识的帧：system_note」连成一串。根因：`hub._turn` 的 `pre` 提示
    （「聊得够多了，先把旧话收进记忆…」「已自动回顾 N 句 → 摘要 M 字」）是经 `sink` 直接推的，
    而 `sink` 拿到的是原始 emit —— 绕过了 `_emit` 的渲染（C# 只认 ui_render 的 Block）。
    这里钉：带 emit 的流式路径上，sink 出来的也是渲染过的 ui_render。
    """
    from brain.view import ViewSession
    hub = BrainHub(log=lambda *a: None, engine=_EchoEngine(),
                   chat_store=_store(tmp_path, "1001"), compressor=None)
    hub.world = "1001"
    hub._compressor = Compressor(_Models(), log=lambda *x: None,
                                 client=_SumClient(text="前情：" + "事" * 200))
    a = hub._agent("a")
    for i in range(45):
        a.history.append({"role": "user" if i % 2 == 0 else "npc", "text": f"句{i}"})
    s = ViewSession(hub, log=lambda *a: None)
    sent, deferred = [], []
    s.on_frame(protocol.player_message("a", "还在吗"), emit=sent.append, defer=deferred.append)
    for job in deferred:
        job()
    kinds = [f.get("event") for f in sent]
    assert "system_note" not in kinds, f"裸 system_note 又拍到 C# 了：{kinds}"
    blob = json.dumps(sent, ensure_ascii=False)
    assert "先把旧话收进记忆" in blob and "已自动回顾" in blob, blob[:400]
    rendered = [f for f in sent if f.get("event") == "ui_render"
                and any("收进记忆" in b.get("text", "") or "已自动回顾" in b.get("text", "")
                        for b in f.get("blocks", []))]
    assert rendered, "压缩提示没变成 ui_render 的文本块"


def test_attributing_reply_is_rewritten_once(tmp_path):
    """结算回合把“没成”说成“你执意如此” → 重写一次（2026-12-16 真机反复出现）。

    提示词已经写到“别提他的状态”仍会偶发（采样概率，离线复现不了），
    所以落到代码兜底：命中就再要一遍，最多一次，不会无限拖。
    """
    calls = {"n": 0}

    class _Engine:
        def reply(self, persona, history, **kw):
            calls["n"] += 1
            if calls["n"] == 1:
                return Reply(text="随你吧。既然你执意如此，我也无意强留。")
            return Reply(text="今日心境未平，便不去了。你自去歇息。")

    hub = BrainHub(log=lambda *a: None, engine=_Engine(),
                   chat_store=_store(tmp_path, "1001"), compressor=None)
    hub.world = "1001"
    from brain.view import ViewSession
    sess = ViewSession(hub, log=lambda *a: None)
    sess.on_frame(protocol.native_action_end("a", "论道", True,
                                             outcome={"isComplete": False}))
    rows, _ = hub.chat_store.messages("a")
    npc = [r["text"] for r in rows if r["role"] == "npc"]
    assert npc and "你执意" not in npc[-1], npc
    assert calls["n"] == 2, f"应重写一次，实际调用 {calls['n']} 次"


def test_attribution_detection_survives_filler_words():
    """真机写的是「你今日确实无意」——按固定短语会漏（2026-12-16）。

    检测必须允许自称与定性词之间插入修饰语，否则“你今日确实无意”这种就逃过去了。
    """
    from brain.transport.hub import _attributes_to_player as hit
    for bad in ("看来你今日确实无意论道。", "我看你神色疏淡，显然无心于此。",
                "你既已决意，我又何必再劝。", "道友既如此，我也不便多留。"):
        assert hit(bad), bad
    for ok in ("是我今日心绪未平，不便论道。", "今日累了，改日再说。",
               "你自去歇息吧。", "此事便作罢。"):
        assert not hit(ok), ok


def test_pregenerated_reply_is_used_without_calling_the_model(tmp_path):
    """动作起手先备两版，结算时直接取——这是唯一能做到"秒回"的地方（2026-12-18）。

    每 NPC 常驻生成太贵（9 人 × 2 = 18 次），所以只在**动作起手**时并行备一版，
    结算通常还有 4~6 秒，够写完。
    """
    import time as _t
    calls = {"n": 0}

    class _Engine:
        def reply(self, persona, history, **kw):
            calls["n"] += 1
            # 备稿时看到的提示词里带着"成了/没成"，据此给不同稿子
            blob = history[-1]["text"] if history else ""
            return Reply(text="应下了。" if "成了" in blob else "这回不成。")

    logs = []
    hub = BrainHub(log=lambda *a: logs.append(" ".join(str(x) for x in a)), engine=_Engine(),
                   chat_store=_store(tmp_path, "1001"), compressor=None)
    hub.world = "1001"
    from brain.view import ViewSession
    sess = ViewSession(hub, log=lambda *a: None)
    hub.pregenerate("a", "论道")
    _t.sleep(0.2)          # 备稿是后台线程，等它写完
    before = calls["n"]
    assert before == 2, f"起手应备好两版（accept/refuse），实际调了 {before} 次：{logs[-4:]}"
    assert any("备好 2 版" in l for l in logs), logs[-3:]
    sess.on_frame(protocol.native_action_end("a", "论道", True, outcome={"isComplete": False}))
    rows, _ = hub.chat_store.messages("a")
    npc = [r["text"] for r in rows if r["role"] == "npc"]
    assert npc and "不成" in npc[-1], npc
    # 命中备稿 = 这一次结算**不再调模型**。写 `<= before + 1` 曾经把 NameError 吞了：
    # 备稿线程每次都炸（hub.py 漏 import time），退回现场生成也算"过"。
    assert calls["n"] == before, f"命中备稿后不该再调模型：{calls['n']} vs {before}"
    assert any("命中" in l for l in logs), logs[-3:]
