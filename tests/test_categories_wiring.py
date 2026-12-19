"""契约：分类名录接到大脑调度与 C# 界面的接线形状（WorkBuddy）。

分两段：
- Python 侧跑真实 hub/session，钉"帧进→名录落盘→回执+新帧""名录注入 facts""boot 带帧"；
- C# 侧读源码钉接线（UI 长什么样以真机为准，tests/README.md 口径：钉机制不钉像素）。

特别注意关系方向坑（旧 D7）：师傅不能被判成徒弟——`NpcProbe` 必须读玩家簿。
这条在 AI_word 已是正确实现，这里加契约防后来人改回去。
"""
from __future__ import annotations

from pathlib import Path

from brain.storage.contacts_store import ContactsStore
from brain.transport import protocol
from brain.transport.hub import BrainHub
from brain.view.session import ViewSession

ROOT = Path(__file__).resolve().parents[1]


def _hub(tmp_path, world="w1", log=None):
    cat = ContactsStore(root=tmp_path / "categories", world=world)
    hub = BrainHub(log=log or (lambda *a: None), category_service=cat)
    return hub, cat


# ---- Python 接线 ----

def test_protocol_category_frames_are_requests_and_chrome_event(tmp_path):
    for make, method in [
        (protocol.category_list, protocol.REQ_CATEGORY_LIST),
        (lambda: protocol.category_create("x"), protocol.REQ_CATEGORY_CREATE),
        (lambda: protocol.category_delete("x"), protocol.REQ_CATEGORY_DELETE),
        (lambda: protocol.category_add("x", [{"npc_id": "甲"}]), protocol.REQ_CATEGORY_ADD),
        (lambda: protocol.category_remove("x", "甲"), protocol.REQ_CATEGORY_REMOVE),
        (lambda: protocol.category_import("x", [{"npc_id": "甲"}], ["甲"]), protocol.REQ_CATEGORY_IMPORT),
    ]:
        f = make()
        assert f["type"] == "request" and f["method"] == method
    ev = protocol.categories([])
    assert ev["event"] == protocol.EV_CATEGORIES and protocol.is_chrome(ev)


def test_hub_dispatches_category_create_and_list(tmp_path):
    hub, cat = _hub(tmp_path)
    out = hub.handle(protocol.category_create("酒肉朋友"))
    assert any("已建分类" in f.get("text", "") for f in out if f["event"] == "system_note")
    assert any(f["event"] == protocol.EV_CATEGORIES for f in out)
    assert "酒肉朋友" in [c["name"] for c in cat.list_categories()]
    out = hub.handle(protocol.category_list())
    assert len(out) == 1 and out[0]["event"] == protocol.EV_CATEGORIES


def test_hub_category_errors_are_visible_not_silent(tmp_path):
    hub, _ = _hub(tmp_path)
    out = hub.handle(protocol.category_create("道侣"))  # 撞内置名 → ValueError
    assert any("没办成" in f.get("text", "") for f in out if f["event"] == "system_note")


def test_hub_import_carries_need_confirm_on_frame(tmp_path):
    hub, cat = _hub(tmp_path)
    cat.add_members("道侣", ["甲"])
    cat.remove_member("道侣", "甲")
    out = hub.handle(protocol.category_import("道侣", [{"npc_id": "甲"}]))
    cat_frames = [f for f in out if f["event"] == protocol.EV_CATEGORIES]
    assert cat_frames and cat_frames[0].get("category") == "道侣"
    assert [x["npc_id"] for x in cat_frames[0].get("need_confirm", [])] == ["甲"]
    assert any("要点确认" in f.get("text", "") for f in out if f["event"] == "system_note")


def test_player_names_injected_as_fact_not_empty_key(tmp_path):
    """名录作为一条 fact 进 system；不在任何名录时不写键（空写在 L1 差分里会多一次撤发）。"""
    hub, cat = _hub(tmp_path)
    cat.add_members("道侣", ["甲"])
    hub.note_npc("甲", "李秋水", "道侣", {"境界": "筑基"})
    a = hub._agent("甲")
    assert a.facts.get("境界") == "筑基"
    assert a.facts.get("玩家对他的归类") == "道侣"
    hub.note_npc("乙", "乙某", "", {"境界": "练气"})
    assert "玩家对他的归类" not in hub._agent("乙").facts


def test_boot_carries_categories_frame(tmp_path):
    hub, _ = _hub(tmp_path)
    s = ViewSession(hub, log=lambda *a: None)
    events = [f["event"] for f in s.boot()]
    assert events[-1] == protocol.EV_CATEGORIES


def test_entering_a_save_pushes_that_worlds_category_roster(tmp_path):
    """12-19 用户点名：进存档后上次分好的类要直接看得见，不用再点一次「刷新关系」。

    根因：boot 推的名录是"还没绑档"那份（unknown，空）；进存档那一下 hub.bind_world 把
    categories.set_world 换到这一档的 categories.json，但**没有把新名录再推给界面**
    → C# 手里还是空名录，各分类里没人，要再点一次刷新才回来。
    """
    cat = ContactsStore(root=tmp_path / "categories", world="w1")
    cat.add_members("道侣", ["xlAnX5"])     # 上次玩：把李秋水分进「道侣」（已落盘）
    cat.set_world("")                        # 这次重开：还停在"未绑档"那份（unknown）
    hub = BrainHub(log=lambda *a: None, category_service=cat)
    s = ViewSession(hub, log=lambda *a: None)
    out = s.on_frame(protocol.npc_list([], "w1"))          # 进存档（npc_list 带世界 id）
    frames = [f for f in out if f.get("event") == protocol.EV_CATEGORIES]
    assert frames, "进存档/绑档后必须把这一档的分类名录推给界面"
    mates = [c for c in frames[-1]["categories"] if c["name"] == "道侣"][0]["members"]
    assert [m["npc_id"] for m in mates] == ["xlAnX5"], "上次分好的人要在（不是空名录）"


def test_switching_world_pushes_the_new_worlds_roster(tmp_path):
    cat = ContactsStore(root=tmp_path / "categories", world="w1")
    cat.add_members("道侣", ["甲"])
    cat.set_world("w2")
    cat.add_members("师傅", ["乙"])
    cat.set_world("w1")
    hub = BrainHub(log=lambda *a: None, category_service=cat)
    s = ViewSession(hub, log=lambda *a: None)
    s.on_frame(protocol.npc_list([], "w1"))
    out = s.on_frame(protocol.npc_list([], "w2"))          # 换档
    frames = [f for f in out if f.get("event") == protocol.EV_CATEGORIES]
    assert frames, "换档后要推新档的名录（上一档的自建类不能留在界面）"
    names = {c["name"]: [m["npc_id"] for m in c["members"]] for c in frames[-1]["categories"]}
    assert names.get("师傅") == ["乙"] and names.get("道侣") == []


def test_load_happened_repushes_category_roster(tmp_path):
    """读档（EV_LOAD_HAPPENED）同样要重推名录——它可能换了档/回了旧存档。"""
    cat = ContactsStore(root=tmp_path / "categories", world="w1")
    cat.add_members("道侣", ["甲"])
    hub = BrainHub(log=lambda *a: None, category_service=cat)
    s = ViewSession(hub, log=lambda *a: None)
    s.on_frame(protocol.npc_list([], "w1"))
    out = s.on_frame(protocol.load_happened("w1"))
    assert any(f.get("event") == protocol.EV_CATEGORIES for f in out),         "读档后要把这一档的分类名录重推给界面"


def test_switch_world_switches_category_file(tmp_path):
    hub, cat = _hub(tmp_path, world="A")
    hub.handle(protocol.category_create("A档专属"))
    hub.bind_world("B")
    assert "A档专属" not in [c["name"] for c in cat.list_categories()]
    assert cat.world == "B"


# ---- C# 接线（读源码，钉机制不钉像素）----

def test_relation_direction_reads_player_book_not_the_other():
    """旧六项修复②：关系读对方簿 → 师傅被判成徒弟。NpcProbe 必须 `rel.GetRelation(u)`。"""
    probe = (ROOT / "csharp" / "GameAdapter" / "NpcProbe.cs").read_text(encoding="utf-8")
    assert "player.data.unitData.relationData" in probe or "UnitData(player), \"relationData\"" in probe
    assert 'Call(rel, "GetRelation", u)' in probe, "关系方向：玩家簿读对方（GetRelation(u)）"
    assert 'relCn=="情人"' not in probe  # 注释里也不许把情人单列（实现是 Lover→道侣）
    assert '"Lover", "道侣"' in probe and '"Married", "道侣"' in probe


def test_protocol_cs_has_category_frames():
    p = (ROOT / "csharp" / "bridge" / "Protocol.cs").read_text(encoding="utf-8")
    for method in ("category_list", "category_create", "category_import", "categories"):
        assert method in p, f"C# 协议缺帧 {method}"


def test_painter_handles_categories_frame_and_category_filter_exists():
    painter = (ROOT / "csharp" / "ui" / "Painter.cs").read_text(encoding="utf-8")
    assert "EvCategories" in painter, "Painter 要接管 categories 帧"
    assert "TakeCategories" in painter, "名录帧要有接管函数"
    filt = (ROOT / "csharp" / "ui" / "CategoryFilter.cs")
    assert filt.exists(), "筛选 UI 独立文件要有"
    body = filt.read_text(encoding="utf-8")
    assert "ImportFromGame" in body, "轻 UI 要有导入入口（文案已缩为「导入关系」适配竖栏）"
    assert "need_confirm" in body, "墓碑确认浮层要读 need_confirm"
