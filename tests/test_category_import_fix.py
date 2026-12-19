"""契约（WorkBuddy 2026-12-13）：修竖栏字体溢出 + 导入关系断点。

真机两问题：①「导入游戏关系」6 字在 88px 竖栏溢出；②点导入没反应。
查链结论：爬取能力在（NpcProbe），断在 ImportFromGame 只按关系中文名映射，
好友/仇人/未收录枚举全跳过 → 候选 0 →只写日志、面板零提示。

本轮钉四件事（读源码钉机制，不钉像素，tests/README.md 口径）：
1. 仇人靠玩家好感 <0 判（镜像 linshu-fix CategoriesOf），不是往关系表里塞"仇人"键；
2. 好感由采集侧直接喂、随 npc_list 上报，方向是"玩家.relationData.GetIntim(对方)"；
3. 候选 0 时弹可见提示卡（ShowNotice），不再静默；且三浮层互斥；
4. 导入按钮文案缩短 + 字号压小，根治竖栏溢出。
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _src(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def test_enemy_is_by_negative_intim_not_relation_label():
    """仇人判据：intim<0；不能靠 relation 中文名（仇人簿 GetRelation 多为 None）。"""
    body = _src("csharp/ui/CategoryFilter.cs")
    assert "CategoriesOf" in body, "要有独立的关系→多分类判据函数"
    assert "intim < 0" in body, "仇人必须靠负好感判"
    assert 'outp.Add("仇人")' in body, "负好感要归进仇人类"
    assert 'RelToCat' in body and '"仇人"' not in body.split("private static readonly Dictionary")[1].split("};")[0], \
        "仇人不许塞进关系中文名映射表（那个键永远匹配不到）"
    # 一个人可同时归正式分类与仇人（ CategoriesOf 返回 list 而非单值）
    assert "foreach (string cat in CategoriesOf" in body, "一人可归多类"


def test_intim_collected_player_viewer_direction_and_reported():
    """方向铁律：玩家是 viewer，GetIntim(对方)；且随 npc_list 上报、采集侧直接喂 UI。"""
    probe = _src("csharp/GameAdapter/NpcProbe.cs")
    assert 'Call(rel, "GetIntim", u)' in probe, "采集玩家对这位的好感（rel=玩家.relationData）"
    assert "Intim = IntOf" in probe, "好感进 NpcRef"
    assert "IntOf" in probe and "catch { return 0; }" in probe, "拿不到好感当 0、绝不抛"

    proto = _src("csharp/bridge/Protocol.cs")
    assert "public int Intim;" in proto, "NpcRef 带好感字段"
    assert '{ "intim", n.Intim }' in proto, "npc_list 帧上报好感"

    painter = _src("csharp/ui/Painter.cs")
    assert "_cats.SetIntim(intimRows)" in painter, "采集侧把好感直接喂分类 UI，不绕大脑"
    assert "foreach (var n in npcs)" in painter, "好感来自本轮采集名单"


def test_zero_candidates_shows_visible_notice_not_silent():
    """候选 0 必须给可见回执；不借大脑 system_note、不发假导入帧。"""
    body = _src("csharp/ui/CategoryFilter.cs")
    assert "ShowNotice(hint)" in body, "候选 0 要弹可见提示卡"
    assert 'MakeImage("NoticeCard"' in body and "NoticeOk" in body, "提示卡要有知道按钮"
    assert "byCat.Count == 0" in body, "候选 0 分支还在"
    assert "Protocol.SystemNote" not in body, "不能自造大脑方向的 system_note"
    # 三浮层互斥：新建/墓碑/提示卡彼此关掉
    assert body.count("CloseNotice();") >= 3, "打开另外两个浮层都要先关提示卡（含自身入口）"


def test_import_button_fits_narrow_rail():
    """竖栏 88px：文案缩短到 4 字、字号压到 13，防溢出边框。"""
    body = _src("csharp/ui/CategoryFilter.cs")
    # 12-19 用户拍板：按钮叫「刷新关系」——这个动作就是「捕获实时关系然后刷新」。
    assert '"刷新关系"' in body and '"导入关系"' not in body and '"导入游戏关系"' not in body,         "按钮文案 = 刷新关系（4 字，不再叫导入）"
    assert "impLabel.fontSize = 13" in body, "刷新按钮字号降到 13"


def test_stale_world_members_dropped_on_full_scan():
    """换存档后上一档的人不能留在导入候选里（SetIntim 全量对齐清陈旧键）。"""
    body = _src("csharp/ui/CategoryFilter.cs")
    assert "if (!live.Contains(k)) stale.Add(k)" in body, "清掉不在本轮名单的关系键"
    assert "foreach (var k in stale) _known.Remove(k)" in body, "陈旧键要从 _known 移除"
