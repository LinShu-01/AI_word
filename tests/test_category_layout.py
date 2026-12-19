"""契约：分类导航改成微信式竖排 + 新建入口（WorkBuddy，2026-12-13）。

钉机制不钉像素（tests/README.md）：
- 竖排用 y 步进、不是旧版 x 铺排（`x > 380f break` 已删）；
- 「＋新建」确实发 category_create 帧（真落盘由大脑做）；
- Painter 让出最左竖栏、会话列与聊天区起点右移；
- 导入游戏关系入口没丢、浮层互斥、换配色重挂判据还在。

UI 长什么样以真机为准，这里只防"改漏了"。
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _src(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def test_rail_is_vertical_y_step_not_horizontal_x_packing():
    body = _src("csharp/ui/CategoryFilter.cs")
    assert "RebuildRail" in body, "横排 RebuildBar 要换成竖排 RebuildRail"
    assert "RebuildBar" not in body, "旧的横排铺排函数要删干净"
    assert "UiKit.MakeScroll(\"CatScroll\"" in body, "分类格进 ScrollRect 才能滚"
    assert ") + 4f;" in body or "y += ch + 4f;" in body, "竖排必须按 y 累加格高"
    assert "_railContent.sizeDelta = new Vector2(0f," in body, "content 高度按行数设"
    # 病根字面不许回来：224 栏里 x 铺到 380 的溢出逻辑
    assert "380f" not in body and "x += Mathf.Min" not in body


def test_new_category_entry_sends_create_frame():
    body = _src("csharp/ui/CategoryFilter.cs")
    assert "ShowNewDialog" in body and "NewCatCard" in body, "要有新建浮层"
    assert "DoCreate" in body and "Protocol.CategoryCreate(name)" in body, "确认要发建类帧"
    assert "UiKit.MakeInput(\"Name\"" in body, "要能输入名字"
    assert "CloseNewDialog();" in body and "CloseConfirm();" in body, "两个浮层互斥"


def test_painter_reserves_left_rail_and_shifts_both_columns():
    body = _src("csharp/ui/Painter.cs")
    assert "RailW" in body and "RailGap" in body, "要有竖栏宽度常量"
    assert "_cats.Attach(panel, Gap, bodyY, RailW, bodyH - MenuClearH" in body, \
        "竖栏挂最左且给 ☰ 让位"
    assert "float listX = Gap + RailW + RailGap;" in body, "会话列从竖栏右侧起步"
    assert "ScrollBox(\"Sidebar\", panel, BgSide, listX, bodyY, SideW, bodyH" in body, \
        "会话列占满整列（catH 那 40px 让回来了）"
    assert "float x = Gap + RailW + RailGap + SideW + Gap;" in body, "聊天区起点右移"
    assert "const float catH = 40f;" not in body, "旧的顶部胶囊占位高度要删"


def test_import_entry_and_restyle_remount_survive():
    body = _src("csharp/ui/CategoryFilter.cs")
    assert "UiKit.MakeButton(\"ImportCat\"" in body and "ImportFromGame" in body, "导入入口保留"
    # 12-16 真机 bug：换配色后左栏整条没了。根因是 Attach 里只判 `_rail != null`，
    # 而 Destroy 延迟到帧末 → 同帧 Build 里旧 rail 还 `!= null` → 早退、新画布不挂栏。
    # 修法：判据必须是"旧 rail 的 parent 是不是本次的 panel"，并用 ReferenceEquals 绕开假 null。
    assert "if (_rail != null) return;" not in body, \
        "不许只判假 null 早退——Destroy 延迟期间旧 rail 仍 != null，会把新画布的竖栏短路掉"
    attach = body[body.index("public void Attach("):]
    attach = attach[:attach.index("private void RebuildRail()")]
    assert "ReferenceEquals(_rail.parent, panel)" in attach, \
        "重挂判据必须是'旧 rail 还挂在这次传进来的 panel 上'，同画布才早退、换画布必重挂"
    assert "_newCard = null;" in attach and "_confirmCard = null;" in attach, \
        "换画布要清掉失效浮层引用（不靠延迟销毁的假 null）"
    assert "_needConfirm" in body and "Confirm(true)" in body, "墓碑确认还在"
    assert "UiKit.InkOn(" in body, "字色由底色推，不写死"
