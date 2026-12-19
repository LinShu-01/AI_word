"""模组情报数据层的回归测试。

断言逐条对着旧项目 `linshu-fix` 的 `tests/test_mod_intel_store.py` 搬，
但钉的是**行为**不是实现形状。最有信息量的一条是 `test_heard_is_not_known`：
传闻级只给名字，NPC 不许能报出功能——那是这个功能存在的唯一理由。
"""
from __future__ import annotations

import json

import pytest

from brain.storage.mod_intel_store import (
    DISCIPLINE_TAIL, HIDDEN, MAX_DESC, MAX_MODS, PUBLIC, RUMOR, ModIntelStore,
)


def mk(path, items=None, **kw):
    st = ModIntelStore(path=path, **kw)
    if items is not None:
        st.set_enabled(True)
        st.replace_mods(items)
    return st


def one(name, desc="能让传音气泡显示头像", **kw):
    return dict({"name": name, "desc": desc}, **kw)


def test_roundtrip_and_default_kind(tmp_path):
    p = tmp_path / "mod_intel.json"
    st = mk(p, [one("轻功补丁")])
    st2 = ModIntelStore(path=p)
    assert st2.is_enabled() is True
    got = st2.list_mods()
    assert got[0]["name"] == "轻功补丁"
    assert got[0]["kind"] == "melon", "没给来源就默认是 MelonLoader 模组"
    assert got[0]["visibility"] == RUMOR, "玩家没表过态就是传闻级"


def test_truncation_and_dedup(tmp_path):
    p = tmp_path / "mod_intel.json"
    items = [one(f"模组{i}", "字" * 900) for i in range(60)]
    items.append(one("模组3"))
    items.append({"name": "   ", "desc": "空名"})
    st = mk(p, items)
    assert st.count() == MAX_MODS, "60 条要截到 40，否则差分段撑爆"
    assert all(len(m["desc"]) <= MAX_DESC + 1 for m in st.list_mods()), "描述要截，+1 是省略号"
    names = [m["name"] for m in st.list_mods()]
    assert names.count("模组3") == 1, "重名只留第一条"


def test_disabled_empties_the_summary_but_keeps_data(tmp_path):
    p = tmp_path / "mod_intel.json"
    st = mk(p, [one("轻功补丁")])
    st.set_level("轻功补丁", PUBLIC)
    assert st.summary() != ""
    st.set_enabled(False)
    assert st.summary() == "", "关了就不许往上下文里拼东西"
    assert st.count() == 1, "关开关只关注入，数据必须留在盘上（重开不必重扫）"
    st.set_enabled(True)
    assert "轻功补丁" in st.summary()
    assert st.level_of("轻功补丁") == PUBLIC, "重开不该把玩家定的等级洗掉"


def test_over_budget_says_so_instead_of_dropping_quietly(tmp_path):
    p = tmp_path / "mod_intel.json"
    st = mk(p, [one(f"甲{i}", "很长的一段说明" * 12) for i in range(12)])
    for i in range(12):
        st.set_level(f"甲{i}", PUBLIC)
    s = st.summary()
    assert "……" in s, "超预算要留'还有'的记号，静默丢会让 NPC 以为自己知道全部"
    assert len(s) < 12 * 84 + 200


def test_broken_file_degrades_to_empty_not_crash(tmp_path, capsys):
    p = tmp_path / "mod_intel.json"
    p.write_text("{这不是 json", encoding="utf-8")
    logs = []
    st = ModIntelStore(path=p, log=logs.append)
    assert st.list_mods() == []
    assert st.summary() == ""
    assert any("读不动" in x for x in logs), "坏文件必须留一行，不许静默当没扫过"


def test_public_rumor_hidden_three_levels(tmp_path):
    p = tmp_path / "mod_intel.json"
    st = mk(p, [one("共识款", "能把地图网格画得更细"),
                one("传闻款", "据说能自动炼丹"),
                one("保密款", "其实是个修改器")])
    st.set_level("共识款", PUBLIC)
    st.set_level("保密款", HIDDEN)
    s = st.summary()
    assert "共识款：能把地图网格画得更细" in s
    assert DISCIPLINE_TAIL in s, "自律指令尾必须跟着进上下文，否则 NPC 会把说明书念出来"
    assert "自动炼丹" not in s, "传闻级只给名字，不许带描述"
    assert "保密款" not in s and "修改器" not in s
    assert "隐藏" not in s and "有东西被藏" not in s, "提示'有东西被隐藏'本身就是泄露"
    assert st.brief("共识款")["desc"]
    assert st.brief("传闻款") == {"name": "传闻款", "kind": "melon", "visibility": RUMOR}
    assert st.brief("保密款") is None, "工具层要像这个模组不存在"
    # 面板是玩家在管东西，保密档也必须看得见、能改回来
    assert {m["name"] for m in st.list_mods()} == {"共识款", "传闻款", "保密款"}


def test_heard_is_not_known(tmp_path):
    """本功能的核心不变式：只被提过名字 ≠ 知道它能干什么。"""
    p = tmp_path / "mod_intel.json"
    st = mk(p, [one("自动炼丹", "一键产出九转金丹")])
    assert st.level_of("自动炼丹") == RUMOR
    assert "九转金丹" not in st.summary()
    assert "desc" not in st.brief("自动炼丹"), "传闻级的工具返回里连描述字段都不该出现"


def test_rumor_is_not_written_to_disk(tmp_path):
    p = tmp_path / "mod_intel.json"
    st = mk(p, [one("轻功补丁")])
    doc = json.loads(p.read_text(encoding="utf-8"))
    assert doc["visibility"] == {}, "默认档不写键：文件里只留玩家真正改过的"
    st.set_level("轻功补丁", RUMOR)
    doc = json.loads(p.read_text(encoding="utf-8"))
    assert "轻功补丁" not in doc["visibility"], "改回默认就该把键删掉，别留一堆 rumor 噪声"


def test_rescan_keeps_levels_and_clears_orphans(tmp_path):
    p = tmp_path / "mod_intel.json"
    st = mk(p, [one("老款"), one("走款")])
    st.set_level("老款", HIDDEN)
    st.set_level("走款", HIDDEN)
    st.replace_mods([one("老款"), one("新款")])
    assert st.level_of("老款") == HIDDEN, "重扫不许把玩家的保密档冲回默认"
    doc = json.loads(p.read_text(encoding="utf-8"))
    assert "走款" not in doc["visibility"], "消失的模组要清掉孤儿等级键，否则名字复用会捡到旧档"


def test_bad_level_rejected(tmp_path):
    p = tmp_path / "mod_intel.json"
    st = mk(p, [one("轻功补丁")])
    with pytest.raises(ValueError):
        st.set_level("轻功补丁", "secret")
    assert st.set_level("没这个人", PUBLIC)["saved"] is False


def test_legacy_hidden_list_migrates(tmp_path):
    p = tmp_path / "mod_intel.json"
    p.write_text(json.dumps({
        "version": 1, "enabled": True,
        "mods": [{"name": "旧保密", "kind": "melon", "author": "", "version": "", "desc": "内容"}],
        "hidden": ["旧保密"],
    }, ensure_ascii=False), encoding="utf-8")
    st = ModIntelStore(path=p)
    assert st.level_of("旧保密") == HIDDEN
    assert st.brief("旧保密") is None


def test_game_rich_text_is_stripped_before_it_reaches_anyone(tmp_path):
    """真机实测：游戏里的模组名自带 TMP 标记——
    `<size=25><color=#FF0000>种族框架</color></size>`。原样进提示词模型会照着念，
    进界面会把行高撑坏。剥在 store 入口，面板/摘要/工具三条出口就都是干净的。"""
    st = mk(tmp_path / "i.json", [{
        "name": "<size=25><color=#FF0000>种族框架</color></size>",
        "desc": "本模组<b>仅为框架</b>，需要搭配种族扩展使用。",
    }])
    rows = st.list_mods()
    assert rows[0]["name"] == "种族框架", rows[0]["name"]
    assert "<" not in rows[0]["desc"] and "仅为框架" in rows[0]["desc"]
    assert "<" not in st.summary()


def test_rescan_reports_what_changed(tmp_path):
    """换模组之后重扫，光报总数没用——得说清新增/掉了哪几个，
    玩家才知道"扫到了新的"而不是"列表没动"。"""
    st = mk(tmp_path / "i.json", [{"name": "甲"}, {"name": "乙"}])
    got = st.replace_mods([{"name": "乙"}, {"name": "丙"}, {"name": "丁"}])
    assert set(got["added"]) == {"丙", "丁"} and got["removed"] == ["甲"], got
    same = st.replace_mods([{"name": "乙"}, {"name": "丙"}, {"name": "丁"}])
    assert same["added"] == [] and same["removed"] == []
    # 等级跟着名字走：留下来的乙不许被重扫冲掉，新来的丙走默认传闻
    st.set_level("乙", HIDDEN)
    st.replace_mods([{"name": "乙"}, {"name": "丙"}, {"name": "丁"}])
    assert st.level_of("乙") == HIDDEN and st.level_of("丙") == RUMOR
