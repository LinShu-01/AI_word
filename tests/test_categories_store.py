"""契约：通讯录分类名录（categories.json）的判据与落盘。

移植自 linshu-fix c7ad5c7+a2ae392，按同批用例形状钉住语义。
这些是**功能内核**：关系映射、导入三分、墓碑、存档隔离——翻车了玩家会看到
"点完闪一下又变回去""删过的人自己跑回来""上一档的分类串到这一档"。
"""
from __future__ import annotations

from brain.storage.contacts_store import (
    BUILTIN_CATEGORIES, RESERVED_NAMES, ContactsStore,
    categories_of_game_relation, relation_category, validate_name,
)


def _svc(tmp_path, world="w1"):
    return ContactsStore(root=tmp_path / "categories", world=world)


def test_builtin_categories_match_game_no_lover():
    """内置六类，**没有情人**——游戏把 Lover/Married 都算道侣，单列会造游戏 UI 里不存在的类。"""
    assert BUILTIN_CATEGORIES == ("道侣", "亲人", "结义", "师傅", "徒弟", "仇人")
    assert "情人" not in BUILTIN_CATEGORIES
    assert "情人" not in RESERVED_NAMES  # 情人不是保留名：它压根不是分类，自建可叫这个名也不冲突


def test_relation_mapping_folds_lover_into_spouse_and_flags_enemy():
    """情人→道侣；一大堆亲族→亲人；负好感+正式关系并存（师傅且仇人两条）。"""
    assert relation_category("情人") == "道侣"
    assert relation_category("Married") is None  # 映射表吃中文标签，英文由 C# NpcProbe 先转
    assert relation_category("道侣") == "道侣"
    assert relation_category("父母") == "亲人" and relation_category("兄弟姐妹") == "亲人"
    assert relation_category("结义") == "结义"
    assert relation_category("陌生") is None
    assert categories_of_game_relation("师傅", 0) == ["师傅"]
    assert categories_of_game_relation("师傅", -3) == ["师傅", "仇人"]
    assert categories_of_game_relation("", -3) == ["仇人"]


def test_validate_name_covers_builtin_reserved_dup_and_length():
    assert validate_name("") == "分类名不能为空"
    assert "过长" in validate_name("一二三四五六七八九十十一十二十三")
    assert "内置" in validate_name("道侣")
    assert "保留" in validate_name("全部") and "保留" in validate_name("好友")
    assert "已存在" in validate_name("酒肉朋友", existing=["酒肉朋友"])
    assert validate_name("酒肉朋友") is None


def test_list_categories_always_has_six_builtins_in_fixed_order(tmp_path):
    svc = _svc(tmp_path)
    rows = svc.list_categories()
    assert [r["name"] for r in rows[:6]] == list(BUILTIN_CATEGORIES)
    assert all(r["builtin"] and r["count"] == 0 for r in rows[:6])


def test_create_and_delete_custom_category(tmp_path):
    svc = _svc(tmp_path)
    assert svc.create_category("酒肉朋友")["created"] is True
    assert "酒肉朋友" in [r["name"] for r in svc.list_categories()]
    try:
        svc.create_category("酒肉朋友")
        assert False, "重名应拒"
    except ValueError:
        pass
    assert svc.delete_category("酒肉朋友")["deleted"] is True
    assert svc.delete_category("酒肉朋友")["deleted"] is False  # 幂等
    try:
        svc.delete_category("道侣")
        assert False, "内置分类不许删"
    except ValueError:
        pass


def test_import_splits_silent_skip_and_tombstone(tmp_path):
    """导入三分：新人名静默拉入；已在册跳过；墓碑里的不 confirm 就不复活。"""
    svc = _svc(tmp_path)
    svc.add_members("道侣", ["甲"], source="manual")
    svc.remove_member("道侣", "乙")  # 给乙立墓碑（乙从没在册也立，旧语义：删过就记）
    svc.add_members("道侣", ["丙"])
    svc.remove_member("道侣", "丙")  # 丙真删过 → 墓碑
    r = svc.import_members("道侣", ["甲", "乙", "丙", "丁"])
    # 甲已在册→Skip；乙/丙都删过（remove_member 对不在册的人也立墓碑，保护"删过"意图）→NeedConfirm；
    # 丁从未操作→静默拉入。
    assert r["added"] == ["丁"]
    assert "甲" not in r["added"] and "丙" not in r["added"]
    assert {x["npc_id"] for x in r["need_confirm"]} == {"乙", "丙"}
    assert r["skipped"] == 1


def test_import_resurrects_tombstoned_only_when_confirmed(tmp_path):
    """墓碑成员：不 confirm 绝不静默回来；confirm 点名才拉入并销墓碑。"""
    svc = _svc(tmp_path)
    svc.add_members("道侣", ["甲"])
    svc.remove_member("道侣", "甲")
    assert any(m["npc_id"] == "甲" for m in svc.list_categories()[0]["removed"])
    first = svc.import_members("道侣", ["甲"])
    assert first["added"] == [] and first["need_confirm"][0]["npc_id"] == "甲"
    assert "甲" not in [m["npc_id"] for m in svc.list_categories()[0]["members"]]
    second = svc.import_members("道侣", ["甲"], confirm=["甲"])
    assert second["added"] == ["甲"]
    assert "甲" in [m["npc_id"] for m in svc.list_categories()[0]["members"]]
    assert not any(m["npc_id"] == "甲" for m in svc.list_categories()[0]["removed"])


def test_re_add_clears_tombstone_without_confirm(tmp_path):
    """显式 add（玩家手动加回）不需要墓碑确认——那是"我就要他回来"的直接意图。"""
    svc = _svc(tmp_path)
    svc.add_members("亲人", ["甲"])
    svc.remove_member("亲人", "甲")
    svc.add_members("亲人", ["甲"])
    assert not any(m["npc_id"] == "甲" for m in svc.list_categories()[1]["removed"])


def test_one_npc_can_be_in_many_categories(tmp_path):
    svc = _svc(tmp_path)
    svc.add_members("道侣", ["甲"])
    svc.add_members("师傅", ["甲"])
    svc.create_category("酒肉朋友")
    svc.add_members("酒肉朋友", ["甲"])
    assert set(svc.categories_of("甲")) == {"道侣", "师傅", "酒肉朋友"}


def test_worlds_are_isolated(tmp_path):
    """换档换文件：上一档自建的分类不能出现在这一档。"""
    a = ContactsStore(root=tmp_path / "categories", world="world-A")
    b = ContactsStore(root=tmp_path / "categories", world="world-B")
    a.create_category("A档专属")
    b.create_category("B档专属")
    assert "A档专属" not in [c["name"] for c in b.list_categories()]
    assert "B档专属" not in [c["name"] for c in a.list_categories()]
    assert a.categories_of("任何人") == []
    b.add_members("道侣", ["甲"])
    assert a.categories_of("甲") == [] and b.categories_of("甲") == ["道侣"]


def test_corrupt_json_is_empty_not_crash(tmp_path):
    """fail-closed 读侧：坏 JSON 当空表，不抛——一颗坏字节不该让整个分类页打不开。"""
    svc = _svc(tmp_path)
    svc.create_category("正常")
    p = svc._path()
    p.write_text("{坏掉的 json", encoding="utf-8")
    assert [c["name"] for c in svc.list_categories()] == list(BUILTIN_CATEGORIES)


def test_import_skips_bad_candidates_without_dirtying(tmp_path):
    """坏候选（空名/非对象/超长 id）跳过，不写盘、不牵连好条目。"""
    svc = _svc(tmp_path)
    r = svc.import_members("道侣", ["", "X" * 65, {"npc_id": "甲"}, 123, None])
    assert r["added"] == ["甲"]
    assert svc.categories_of("甲") == ["道侣"]
