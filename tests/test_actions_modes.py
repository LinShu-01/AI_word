"""功能盒的四种 mode：message / fill / panel / action。

对照旧项目 `1022521` 的功能清单补的（UI 由用户自己实现，这里只钉大脑侧链路）：
- fill 只回填、**不发**——旧项目面板点下去直接当发言发掉半句话；
- action 走执行表，**没接线必须说出来**，不许假装执行成功；
- 分组只影响排列，不影响派发与用例。
"""
import json

import pytest

from brain.actions.registry import FILE_VERSION, TEXT_MAX, ActionRegistry
from brain.actions.runner import ActionRunner
from brain.transport import protocol
from hands.UI.ToolBox import ToolBoxPanel


def _mk(tmp_path, actions, log=None):
    path = tmp_path / "actions.json"
    path.write_text(json.dumps({"version": FILE_VERSION, "actions": actions}, ensure_ascii=False),
                    encoding="utf-8")
    logs = []
    log = log or (lambda *a: logs.append(" ".join(str(x) for x in a)))
    return ActionRegistry(path=path, log=log), logs


# ---- fill ----

def test_fill_replies_with_a_fill_frame_not_a_message(tmp_path):
    reg, _ = _mk(tmp_path, [{"key": "ask", "label": "讨要", "mode": "fill", "text": "你那件",
                             "hint": "补上想要的东西"}])
    frame = ToolBoxPanel(reg, log=lambda *a: None).pick("李秋水", "ask")
    assert protocol.kind(frame) == protocol.EV_FILL_TEXT
    assert frame["fill"] is True and frame["text"] == "你那件"
    assert frame["hint"] == "补上想要的东西"
    # 这条铁律：fill 绝不能变成一条已经发出去的消息
    assert frame.get("msg_kind") is None and frame["event"] != protocol.EV_PLAYER_MESSAGE


def test_fill_without_text_is_dropped_from_the_list(tmp_path):
    reg, logs = _mk(tmp_path, [{"key": "bad", "label": "坏", "mode": "fill", "text": "   "}])
    assert "bad" not in reg.keys()
    assert any("没有 text" in l for l in logs), logs


def test_fill_still_needs_a_target(tmp_path):
    reg, _ = _mk(tmp_path, [{"key": "ask", "label": "讨要", "mode": "fill", "text": "你那件"}])
    frame = ToolBoxPanel(reg, log=lambda *a: None).pick("", "ask")
    assert protocol.kind(frame) == protocol.EV_SYSTEM_NOTE and "对话对象" in frame["text"]


# ---- send 兼容 ----

def test_send_is_an_alias_of_message(tmp_path):
    reg, _ = _mk(tmp_path, [{"key": "s", "label": "说", "mode": "send", "text": "你好"}])
    frame = ToolBoxPanel(reg, log=lambda *a: None).pick("甲", "s")
    assert protocol.kind(frame) == protocol.EV_PLAYER_MESSAGE and frame["text"] == "你好"


def test_overlong_text_is_rejected_with_a_reason(tmp_path):
    reg, logs = _mk(tmp_path, [{"key": "long", "label": "长", "mode": "message",
                                "text": "字" * (TEXT_MAX + 1)}])
    assert "long" not in reg.keys()
    assert any("上限" in l for l in logs), logs


# ---- action ----

def test_action_without_runner_says_so(tmp_path):
    reg, _ = _mk(tmp_path, [{"key": "bow", "label": "行礼", "mode": "action", "action": "bow"}])
    frame = ToolBoxPanel(reg, log=lambda *a: None).pick("甲", "bow")
    assert protocol.kind(frame) == protocol.EV_SYSTEM_NOTE and "没接到执行器" in frame["text"]


def test_action_key_not_registered_is_visible(tmp_path):
    reg, logs = _mk(tmp_path, [{"key": "bow", "label": "行礼", "mode": "action", "action": "bow"}])
    box = ToolBoxPanel(reg, log=lambda *a: logs.append(" ".join(str(x) for x in a)),
                       runner=ActionRunner(log=lambda *a: logs.append(" ".join(str(x) for x in a))))
    frame = box.pick("甲", "bow")
    assert "还没接到执行器" in frame["text"]
    assert any("没有接线" in l for l in logs), logs


def test_registered_action_runs_and_returns_its_frame(tmp_path):
    reg, _ = _mk(tmp_path, [{"key": "bow", "label": "行礼", "mode": "action", "action": "bow"}])
    seen = []
    r = ActionRunner(log=lambda *a: None)
    r.register("bow", lambda npc, entry: (seen.append((npc, entry["key"])),
                                          protocol.system_note("行了一礼", npc))[1])
    frame = ToolBoxPanel(reg, log=lambda *a: None, runner=r).pick("甲", "bow")
    assert frame["text"] == "行了一礼" and seen == [("甲", "bow")]


def test_action_exception_is_reported_not_swallowed(tmp_path):
    reg, _ = _mk(tmp_path, [{"key": "bow", "label": "行礼", "mode": "action", "action": "bow"}])
    r = ActionRunner(log=lambda *a: None)
    r.register("bow", lambda npc, entry: (_ for _ in ()).throw(RuntimeError("没了")))
    frame = ToolBoxPanel(reg, log=lambda *a: None, runner=r).pick("甲", "bow")
    assert "没执行成" in frame["text"] and "RuntimeError" in frame["text"]


def test_action_key_falls_back_to_entry_key(tmp_path):
    """`action` 字段可省，省了就用 `key` 当执行键。

    以前这里要求必须写 `action`，结果内置动作改成 action 模式却没写该字段时，
    整条被丢掉、面板凭空少五格——那种静默失败比"点了没接线"糟得多。"""
    reg, _ = _mk(tmp_path, [{"key": "bow", "label": "行礼", "mode": "action"}])
    assert "bow" in reg.keys()
    r = ActionRunner(log=lambda *a: None)
    seen = []
    r.register("bow", lambda npc, entry: (seen.append(entry["key"]),
                                          protocol.system_note("行了一礼", npc))[1])
    out = ToolBoxPanel(reg, log=lambda *a: None, runner=r).pick("甲", "bow")
    assert out["text"] == "行了一礼" and seen == ["bow"]


# ---- 分组 / 排序 ----

def test_group_and_order_sort_entries(tmp_path):
    reg, _ = _mk(tmp_path, [
        {"key": "b", "label": "B", "mode": "message", "text": "b", "group": "同行", "order": 10},
        {"key": "a", "label": "A", "mode": "message", "text": "a", "group": "互动", "order": 20},
        {"key": "c", "label": "C", "mode": "message", "text": "c", "group": "互动", "order": 10},
    ])
    order = [e["key"] for e in reg.entries() if e["key"] in {"a", "b", "c"}]
    assert order == ["c", "a", "b"], order          # 互动组内按 order，再同行

    box = ToolBoxPanel(reg, log=lambda *a: None)
    e = [x for x in box.entries() if x["key"] == "c"][0]
    assert e["group"] == "互动"


def test_bad_order_keeps_the_action(tmp_path):
    reg, _ = _mk(tmp_path, [{"key": "a", "label": "A", "mode": "message", "text": "a", "order": "第二"}])
    assert "a" in reg.keys()
    assert reg.get("a")["order"] == 99


# ---- 内置补齐写回 ----

def test_new_seed_is_written_back_without_touching_user_entries(tmp_path):
    reg, _ = _mk(tmp_path, [{"key": "lundao", "label": "论道", "mode": "message", "text": "我改过的"}])
    assert "spar" in reg.seeds_added()
    assert reg.persist_seeds() == ""
    data = json.loads((tmp_path / "actions.json").read_text(encoding="utf-8"))
    keys = [a["key"] for a in data["actions"]]
    assert keys[0] == "lundao" and "spar" in keys
    assert [a for a in data["actions"] if a["key"] == "lundao"][0]["text"] == "我改过的"
    assert reg.seeds_added() == []


def test_broken_file_is_never_rewritten(tmp_path):
    p = tmp_path / "actions.json"
    p.write_text("{ 坏掉的", encoding="utf-8")
    reg = ActionRegistry(path=p, log=lambda *a: None)
    assert reg.seeds_added() == []          # 坏文件不记"待写回"
    assert reg.persist_seeds() == ""
    assert p.read_text(encoding="utf-8") == "{ 坏掉的"


def test_flush_seeds_is_idempotent(tmp_path):
    reg, _ = _mk(tmp_path, [{"key": "lundao", "label": "论道", "mode": "message", "text": "x"}])
    box = ToolBoxPanel(reg, log=lambda *a: None)
    box.flush_seeds()
    first = (tmp_path / "actions.json").read_text(encoding="utf-8")
    box.flush_seeds()
    assert (tmp_path / "actions.json").read_text(encoding="utf-8") == first


# ---- action 模式：执行表机制（当前无内置动作走这条路） ----

def test_no_talk_only_actions_in_seed(tmp_path):
    """用户 2026-12-13 定：凡是一句玩家话就能表达的动作（讨要、我去寻你）不进功能盒。

    注意**不是禁 action 模式**：论道/切磋/邀约/双修/组队走原生动作，打字做不出来，
    正该留在面板上。这里禁的是"点了只是替玩家说一句"的那类条目。"""
    from brain.actions.registry import SEED_ACTIONS
    keys = {a["key"] for a in SEED_ACTIONS}
    assert "visit" not in keys and "ask_gift" not in keys, SEED_ACTIONS


def test_no_fill_entries_in_seed(tmp_path):
    """同理：fill（半句回填）也没有内置条目——玩家自己打字更直接。"""
    from brain.actions.registry import SEED_ACTIONS
    assert not [a for a in SEED_ACTIONS if a["mode"] == "fill"], SEED_ACTIONS


def test_action_still_reaches_the_agent_when_written_by_hand(tmp_path):
    """机制还在：玩家手写一条 action（未接线）→ 点它得到可见回执，不静默、不进回合。"""
    from brain.actions.runner import ActionRunner
    from brain.transport.hub import BrainHub
    from brain.view import ViewSession

    path = tmp_path / "actions.json"
    path.write_text(json.dumps({"version": FILE_VERSION, "actions": [
        {"key": "bow", "label": "行礼", "mode": "action", "action": "bow"},
    ]}, ensure_ascii=False), encoding="utf-8")
    logs = []
    log = lambda *a: logs.append(" ".join(str(x) for x in a))
    reg = ActionRegistry(path=path, log=log)
    s = ViewSession(BrainHub(log=log), log=log,
                    toolbox=ToolBoxPanel(reg, log=log, runner=ActionRunner(log=log)))
    assert any(a["key"] == "bow" for a in s.boot()[0]["actions"])
    outs = s.on_frame({"type": "request", "method": protocol.REQ_RUN_ACTION,
                       "npc_id": "李秋水", "key": "bow"})
    # 回执走渲染链后是 ui_render（正文在 blocks 里），不是裸 system_note
    blob = json.dumps(outs, ensure_ascii=False)
    assert "还没接到执行器" in blob, outs


def test_untagged_entries_keep_the_file_order(tmp_path):
    """没写 group/order 时按清单里的先后排，不要按 key 重排。

    按 key 兜底会把「赠送、论道、切磋…」变成字母序——玩家明明按顺手顺序写的文件，
    面板却自己换了一个顺序，而且改文件也改不回来。
    """
    reg, _ = _mk(tmp_path, [
        {"key": "z_first", "label": "甲", "mode": "message", "text": "1"},
        {"key": "a_second", "label": "乙", "mode": "message", "text": "2"},
        {"key": "m_third", "label": "丙", "mode": "message", "text": "3"},
    ])
    mine = [e["key"] for e in reg.entries() if e["key"] in {"z_first", "a_second", "m_third"}]
    assert mine == ["z_first", "a_second", "m_third"], mine
