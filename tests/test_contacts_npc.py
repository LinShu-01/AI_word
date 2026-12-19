"""通讯录：双手报「游戏里有谁」→ 左列有得点 → 人设用真名而不是 unitID。

钉的是三件会静默出错的事：采集为空把已知的人抹掉、`contacts` 被当消息渲染成一条
"未知消息"、模型自称一串 unitID 数字。
"""
import json

from brain.agent.dialogue import DialogueAgent
from brain.llm.base import Reply
from brain.prompts.store import PromptStore
from brain.transport import protocol
from brain.transport.hub import BrainHub
from brain.view import ViewSession
from hands.UI.Contacts import ConversationList


def _wire(frame):
    return json.loads(json.dumps(frame, ensure_ascii=False))


def _session(logs, tmp_path=None):
    log = lambda *a: logs.append(" ".join(str(x) for x in a))
    # 提示词单独给一份临时根：不注入的话 hub 会走真实数据根，测试就把玩家写的覆盖读进来了
    prompts = None if tmp_path is None else PromptStore(log=log, root=tmp_path / "prompts")
    hub = BrainHub(log=log, prompts=prompts)
    return ViewSession(hub, log=log)


def _known(nid, name, relation="", facts=None):
    row = {"id": nid, "name": name, "relation": relation}
    if facts:
        row["facts"] = [{"k": k, "v": v} for k, v in facts.items()]
    return row


def test_npc_list_downlinks_a_contacts_chrome_frame(tmp_path):
    logs = []
    s = _session(logs)
    outs = [_wire(f) for f in s.on_frame(protocol.npc_list([_known("1730157", "李秋水", "师傅")]))]
    assert [o["event"] for o in outs] == ["contacts"], outs
    # contacts 帧新增 is_dead（死者单向发送用）；活体默认 0。
    assert outs[0]["npcs"] == [{"id": "1730157", "name": "李秋水", "relation": "师傅", "is_dead": 0}]
    assert protocol.is_chrome(outs[0])


def test_contacts_frame_never_becomes_a_message(tmp_path):
    logs = []
    s = _session(logs)
    outs = [_wire(f) for f in s.on_frame(protocol.npc_list([_known("a", "上官云梦")]))]
    assert all(o["event"] != protocol.EV_UI_RENDER for o in outs), "装饰帧走进了消息流"


def test_empty_collection_never_erases_known_people():
    """死者 / 世界没加载时采集是空的，不能当「通讯录清空」。"""
    logs = []
    s = _session(logs)
    s.on_frame(protocol.npc_list([_known("a", "李秋水"), _known("b", "上官云梦")]))
    outs = [_wire(f) for f in s.on_frame(protocol.npc_list([]))]
    rows = outs[0]["npcs"] if outs else []
    assert {r["id"] for r in rows} == {"a", "b"}, rows


def test_people_you_talked_to_stay_on_top():
    logs = []
    s = _session(logs)
    s.on_frame(protocol.npc_list([_known("a", "李秋水"), _known("b", "上官云梦")]))
    s.on_frame(protocol.npc_reply("b", "许久不见"))
    outs = [_wire(f) for f in s.on_frame(protocol.npc_list([]))]
    assert [r["id"] for r in outs[0]["npcs"]] == ["b", "a"]


def test_open_npc_marks_whom_we_are_talking_to():
    logs = []
    s = _session(logs)
    s.on_frame(protocol.npc_list([_known("a", "李秋水")]))
    outs = [_wire(f) for f in s.on_frame(protocol.open_npc("a"))]
    assert s.contacts.active == "a"
    assert outs[0]["event"] == "contacts"


def test_malformed_entries_are_dropped_but_the_rest_survives():
    logs = []
    s = _session(logs)
    outs = [_wire(f) for f in s.on_frame(protocol.npc_list([{"name": "没 id"}, "不是对象",
                                                            _known("a", "李秋水")]))]
    assert [r["id"] for r in outs[0]["npcs"]] == ["a"]
    assert any("丢弃" in l for l in logs), logs


def test_non_list_payload_says_so_instead_of_going_silent():
    logs = []
    s = _session(logs)
    s.on_frame(protocol.npc_list([_known("a", "李秋水")]))
    outs = [_wire(f) for f in s.on_frame({"type": "request", "method": "npc_list", "npcs": "不是数组"})]
    assert [r["id"] for r in outs[0]["npcs"]] == ["a"]
    assert any("不是数组" in l for l in logs), logs


def test_boot_replays_known_people_so_reconnect_is_not_blank(tmp_path):
    logs = []
    s = _session(logs, tmp_path)
    s.on_frame(protocol.npc_list([_known("a", "李秋水")]))
    events = [f["event"] for f in s.boot()]
    assert events == ["boot", "contacts", "prompts", "chat_dir", "categories"]


class FakeEngine:
    def __init__(self):
        self.personas = []
        self.npc_ids = []
        self.facts = []

    def reply(self, persona, history, npc_id="", facts=None, on_delta=None):
        self.personas.append(persona)
        self.npc_ids.append(npc_id)
        self.facts.append(dict(facts or {}))
        return Reply(text="嗯。")


def test_the_model_is_told_a_name_not_a_unit_id():
    logs = []
    log = lambda *a: logs.append(" ".join(str(x) for x in a))
    eng = FakeEngine()
    hub = BrainHub(log=log, engine=eng)
    s = ViewSession(hub, log=log)
    s.on_frame(protocol.npc_list([_known("1730157", "李秋水", "师傅",
                                        {"性别": "女", "境界": "炼气期三层"})]))
    s.on_frame(protocol.player_message("1730157", "师父安好"))
    assert eng.personas == ["李秋水（与玩家是师傅）"], eng.personas
    assert eng.facts == [{"性别": "女", "境界": "炼气期三层"}], "游戏资料没跟到引擎，模型就只剩一个名字"


def test_facts_reach_the_system_prompt_in_order(tmp_path):
    """探来的资料要真的进 system，且顺序 = 双手给的顺序（system 里的呈现次序是有意义的）。"""
    import pathlib

    from brain.prompts.store import PromptStore

    st = PromptStore(log=lambda *a: None, root=pathlib.Path(tmp_path))
    facts = {"性别": "女", "境界": "凝丹期", "宗门": "天山派", "对你的态度": "亲近"}
    trace = {}
    out = st.compose("李秋水", "李秋水", facts, trace)
    assert "性别是女" in out and "宗门是天山派" in out, out
    assert out.index("性别是女") < out.index("境界是凝丹期") < out.index("宗门是天山派")
    # 兜底段现在有出厂文本（2026-12-14），所以来源是"兜底"而不是"空/游戏资料"。
    assert trace["persona_src"] == "兜底" and trace["facts"] == 4, trace


def test_written_persona_wins_over_game_facts(tmp_path):
    """玩家写了这一位的人设时，人写的那段排在游戏资料前面，且来源不再算"空"。"""
    import pathlib

    from brain.prompts.store import PromptStore

    st = PromptStore(log=lambda *a: None, root=pathlib.Path(tmp_path))
    st.write("persona.李秋水", "说话短，爱讽刺，称玩家「小贼」。")
    trace = {}
    out = st.compose("李秋水", "李秋水", {"性别": "女"}, trace)
    assert out.index("小贼") < out.index("性别是女"), out
    assert trace["persona_src"] == "自建", trace


def test_empty_facts_do_not_add_a_line(tmp_path):
    """一个都没探到时别写「你在游戏里的样子：」空段——那是给模型看的废话。"""
    import pathlib

    from brain.prompts.store import PromptStore

    st = PromptStore(log=lambda *a: None, root=pathlib.Path(tmp_path))
    trace = {}
    out = st.compose("李秋水", "李秋水", {"性别": "  ", "境界": ""}, trace)
    assert "你在游戏里的样子" not in out, out
    assert trace["persona_src"] == "兜底" and trace["facts"] == 0, trace


def test_identity_change_is_reported_once():
    a = DialogueAgent("1730157")
    assert a.set_identity("李秋水", "师傅") is True
    assert a.set_identity("李秋水", "师傅") is False
    assert a.persona == "李秋水（与玩家是师傅）"


def test_unknown_relation_does_not_leak_a_label():
    cl = ConversationList()
    cl.sync_known([_known("a", "李秋水", "None")])
    assert cl.rows()[0]["relation"] == "None"   # 清单里原样留着，由双手决定怎么显示
    a = DialogueAgent("a")
    a.set_identity("李秋水", "None")
    assert a.persona == "李秋水", a.persona
