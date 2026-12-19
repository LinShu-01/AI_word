"""契约（2026-12-19 商汤小浣熊）：新建分类后没有「拉人」入口。

背景：刷新关系只按「游戏里的关系」自动归内置六类；自建分类（比如新建的「测试」）没人可归，
之前也没有任何入口能手动加人 → 玩家建完类里永远是空的（12-19 用户：「新建关系之后好像也没有
拉人的入口」）。

本轮钉两道：
- C# 左栏多一格「＋拉人」→ 弹一张卡列认识的人（名字来自 Painter 的 _names）→ 点名字发
  category_add（source=manual）；已在本类的再点一下发 category_remove；
- Python 侧 category_add 回来的是「回执 + 新名录帧」，新加的人要出现在该分类 members 里。
"""
from __future__ import annotations

from pathlib import Path

from brain.storage.contacts_store import ContactsStore
from brain.transport import protocol
from brain.transport.hub import BrainHub

ROOT = Path(__file__).resolve().parents[1]


def _src(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def test_csharp_rail_has_add_member_entry():
    body = _src("csharp/ui/CategoryFilter.cs")
    assert '"＋拉人"' in body and "PickCat" in body, "左栏底部要有「＋拉人」按钮"
    assert "ShowMemberPicker" in body and "BuildMemberPicker" in body, "点了要弹选人卡"
    assert 'Protocol.CategoryAdd(cat, items, "manual")' in body, "点名字 → category_add（manual）"
    assert "Protocol.CategoryRemove(cat, npcId)" in body, "已在的再点一下 → category_remove"
    assert "BindNames" in body and "_nameOf" in body, "要能叫出名字（unitID 玩家不认识）"
    p = _src("csharp/ui/Painter.cs")
    assert "_cats.BindNames(_names)" in p, "Painter 把 id→名字表绑给分类栏"


def test_hub_add_member_returns_receipt_and_new_roster(tmp_path):
    cat = ContactsStore(root=tmp_path / "categories", world="w1")
    hub = BrainHub(log=lambda *a: None, category_service=cat)
    hub.handle(protocol.category_create("测试"))
    out = hub.handle(protocol.category_add("测试", [{"npc_id": "甲"}], "manual"))
    notes = [f for f in out if f.get("event") == "system_note"]
    assert any("加了" in f.get("text", "") for f in notes), notes
    frame = [f for f in out if f.get("event") == protocol.EV_CATEGORIES][-1]
    roster = [c for c in frame["categories"] if c["name"] == "测试"][0]
    assert [m["npc_id"] for m in roster["members"]] == ["甲"]


def test_filter_uses_real_membership_not_first_category_map():
    """12-19 真机「拉不进去」：拉人卡里 ✓ 已在，左栏选「测试」下面却没人。

    根因：Keep() 拿 `_memberOf[npcId] == _selected` 判成员——而 `_memberOf` 只记**第一个**分类
    （道侣在内置序里靠前）。一个人同时在「道侣」和「测试」时，它记的是"道侣"，选「测试」全被滤掉。
    改成查这个分类的真成员表（InCategory）。
    """
    body = _src("csharp/ui/CategoryFilter.cs")
    assert "return InCategory(_selected, npcId);" in body, "按分类真成员表判"
    assert "_memberOf[npcId] == _selected" not in body, "不许再用'第一个分类'的映射当成员判据"
