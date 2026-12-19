"""契约（WorkBuddy 2026-12-13）：导入关系改成「点击即实时重扫」+ 修换真身根因。

真机：游戏原生亲属树一大片人，通讯录只采到 3 人、导入只进 1 位。
反编实锤（reference/decomp_tmp/built_types.txt 的 UnitNames/FriendNames）：
  · 游戏本体用 GetUnit(text, true) 双参把关系容器 id 换真身；
  · 好友簿用 GetIntimUnitData(true, false)。
NpcProbe 旧版用单参 GetUnit(id)、好友簿 (false, false) → 容器里的人全换不回真身，
被当「死者」丢弃，只剩好友/仇人簿那几位。

本轮钉四件事（读源码钉机制，不钉像素，tests/README.md 口径）：
1. 换真身双参 GetUnit(id, true) 优先 + 单参兜底；
2. 好友簿第一参 true（含隐藏单位）；
3. 点「导入关系」先强制实时重扫（Func<int> rescan 回调），不吃旧缓存；
4. 重扫人数进可见回执（采到 N 位 / 导入几类几人），且诊断日志带容器 id 分母。
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _src(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def test_getunit_uses_two_arg_overload_with_single_fallback():
    """换真身：双参 GetUnit(id, true) 优先（反编同款），单参兜底；不许只剩单参。"""
    probe = _src("csharp/GameAdapter/NpcProbe.cs")
    assert 'Call(unitMgr, "GetUnit", id, true)' in probe, "双参 GetUnit(id,true) 精确按 unitID 查"
    assert 'Call(unitMgr, "GetUnit", id)' in probe, "单参兜底仍在"
    # 双参调用必须写在单参之前（优先命中正确的重载）
    two = probe.index('Call(unitMgr, "GetUnit", id, true)')
    one = probe.index('Call(unitMgr, "GetUnit", id)')
    assert two < one, "双参必须在单参之前尝试"
    assert "ResolveUnit" in probe, "换真身逻辑收进独立函数，供容器/兜底两路共用"
    # 容器和关系记录兜底两路都要走 ResolveUnit
    assert probe.count("Resolve(unitMgr, ids, playerId, id, tal)") >= 2, "容器和记录簿都经统一 Resolve"


def test_friend_book_includes_hidden_units_and_dead():
    """好友簿第一参 true（含隐藏单位）、第二参 true（含死者 isContainsDieUnit）——
    已故好友/道侣也要导进来（用户定案），不能只留活着的。"""
    probe = _src("csharp/GameAdapter/NpcProbe.cs")
    assert 'Call(rel, "GetIntimUnitData", true, true)' in probe, "好友簿含隐藏单位与死者"


def test_diagnostic_reports_container_ids_vs_failed_resolve():
    """诊断带容器 id 数做分母，真机一次就能看出是不是 GetUnit 重载没匹配。"""
    probe = _src("csharp/GameAdapter/NpcProbe.cs")
    assert "tal.ContainerIds++" in probe, "容器每条 id 都计数"
    assert "public int ContainerIds" in probe, "Tally 带容器计数"
    assert "容器 id " in probe and "换真身失败 " in probe, "日志输出容器 id 数 vs 换真身失败数"


def test_import_click_forces_realtime_rescan():
    """点导入关系 = 强制实时重扫一次（Func<int> rescan），不吃 15 秒缓存。"""
    filt = _src("csharp/ui/CategoryFilter.cs")
    assert "Func<int> _rescan" in filt, "分类持有重扫回调"
    assert "int scanned = _rescan();" in filt, "导入开头就重扫"
    # 重扫必须在用 _known 算候选之前
    call = filt.index("int scanned = _rescan();")
    loop = filt.index("foreach (var kv in _known)", call)
    assert call < loop, "先重扫再用最新数据算候选"

    painter = _src("csharp/ui/Painter.cs")
    assert "new CategoryFilter(link.Send, log, delegate { _dirty = true; }, ScanNow)" in painter, \
        "Painter 把 ScanNow 注入为重扫回调"
    assert "private int ScanNow()" in painter, "ScanNow 返回采到的人数"
    assert "ScanNow();" in painter, "节流的 TryScanNpcs 也复用同一份扫描"
    assert "if (now < _nextNpcScan) return;" in painter, "定时扫描仍节流（重扫走另一条强制路径）"


def test_rescan_count_in_visible_receipt():
    """回执带重扫人数 + 导入几类几人，让玩家看到「点了确实在动态检测」。"""
    filt = _src("csharp/ui/CategoryFilter.cs")
    assert "已实时重扫" in filt, "日志写明重扫"
    assert "已重扫世界关系" in filt, "提示卡写明重扫"
    assert "+ people + \" 位到 \" + n + \" 个分类" in filt, "回执报导入几类几人"
    assert "scanned < 0" in filt, "世界没就绪时回执明说，不假装扫到 0 人"
