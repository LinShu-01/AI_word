"""进存档预加载契约（12-19 流畅度线）。

钉住三件会让"首次唤出面板卡数秒"复发的事：
· 没进存档就上报名单 / 头像泵等面板打开才跑 → 按 Q 那一刻才开始排队；
· 通讯录每 15 秒重报同一份名单还整屏重建 → 翻历史被拽回、点击顿一下；
· 预加载把头像/名单提前备好后，旧写法回归要能当场测出来。

只 grep 接线形状，画面流畅度仍以真机为准（tests/README.md 口径）。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAINTER = (ROOT / "csharp" / "ui" / "Painter.cs").read_text(encoding="utf-8")


def _fn(signature):
    head = PAINTER[PAINTER.index(signature):]
    return head[:head.index("\n        }")]


def test_npc_scan_runs_after_entering_save_even_if_panel_closed():
    fn = _fn("private void TryScanNpcs()")
    assert "if (!_worldReady || !_link.IsUp) return;" in fn, \
        "进存档就该扫，不能等面板打开"
    assert "if (!_open || !_link.IsUp) return;" not in fn, \
        "旧的 !_open 早退会让 9 位记忆/头像都挤在按 Q 那一刻"
    assert "ScanNow();" in fn


def test_avatar_pump_warms_up_before_panel_open():
    fn = _fn("private void AvatarTick()")
    assert "if (!_built || !_worldReady) return;" in fn, \
        "头像泵要在进存档后就跑，面板没开也预热离屏槽"
    assert "if (!_open || !_built) return;" not in fn, \
        "旧写法让 9 个头像排队渲、每渲好一个整屏重建"
    assert "PortraitCache.PumpLoad();" in fn and "PortraitCache.PumpCapture();" in fn


def test_contacts_rebuild_only_when_content_changed():
    fn = _fn("private void TakeContacts(Frame f)")
    assert "bool changed = false;" in fn
    assert "if (changed) _dirty = true;" in fn
    assert fn.count("_dirty = true;") == 1, \
        "不能留无条件重建：每 15 秒重报同一份名单会白重建整屏"
    # 变化判据要覆盖会改变画面的四类字段
    assert "_names.TryGetValue" in fn
    assert "_relations.TryGetValue" in fn
    assert "_dead.Contains(id)" in fn
    assert "EnsureRow(id)" in fn
