"""左栏与消息流的滚动：滚轮命中区、拖拽手感、贴底时机。

三件事都会静默退化，而且都不在编译器的射程里：
① ScrollRect 挂在一块没有图形的节点上 → 指针落在行缝里时事件冒泡不到它，
   表现是"在字上能滚、在缝里没反应"，看起来像"滚轮偶尔失灵"；
② `scroll.viewport` 不赋值 → ScrollRect 自己退化成拿本体当视口（看不出问题），
   但任何读 `scroll.viewport` 的判据都会走 null 分支 —— 贴底保护因此永远为真；
③ 整屏重建无条件贴底 + StopMovement → 玩家往上翻历史时被反复拽回底部，
   正在滑的惯性也被掐断，这就是"拖动不流畅"。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KIT = (ROOT / "csharp" / "ui" / "UiKit.cs").read_text(encoding="utf-8")
PAINTER = (ROOT / "csharp" / "ui" / "Painter.cs").read_text(encoding="utf-8")


def _fn(src, signature):
    head = src[src.index(signature):]
    return head[:head.index("\n        }")]


def test_both_scroll_boxes_have_a_hit_plate():
    """滚轮和拖拽要落在整块区域上都算数，不只是压在字上才算。
    `UiKit.MakeScroll` 与 `Painter.ScrollBox` 是两份实现，两边都得补。"""
    for src, where in ((KIT, "public static RectTransform MakeScroll"),
                       (PAINTER, "private RectTransform ScrollBox")):
        body = _fn(src, where)
        assert "catcher.raycastTarget = true;" in body, f"{where} 没有透明命中板"
        assert "AddComponent<ScrollRect>()" in body


def test_scroll_viewport_is_wired():
    """viewport 留 null 时 ScrollRect 看着能用，但 `scroll.viewport == null` 这类判据全会走空分支。"""
    assert KIT.count("scroll.viewport = viewport;") == 1
    assert PAINTER.count("scroll.viewport = viewport;") == 1


def test_rebuild_follows_the_bottom_only_when_already_there():
    """重建前停在哪儿才决定重建后贴不贴底；不许再出现无条件那句。"""
    body = _fn(PAINTER, "private void Rebuild()")
    assert "bool stick = _stickBottom" in body
    assert "verticalNormalizedPosition <= 0.02f" in body
    assert "if (stick && _streamScroll != null)" in body
    assert "if (_streamScroll != null) { _streamScroll.verticalNormalizedPosition = 0f;" not in body, \
        "又写回无条件贴底了 —— 玩家往上翻会被每次 _dirty 拽回去"


def test_stick_is_demanded_once_and_consumed():
    """换人和自己发一句要贴底，但只能贴这一次：Rebuild 用完必须清掉，
    否则它变成又一个"永远贴底"的开关，和上一条白改。"""
    assert PAINTER.count("_stickBottom = true;") == 3, "字段初值 + OpenChat + SendInput，多一处就是有人又加了个永久贴底开关"
    assert "_stickBottom = true;" in _fn(PAINTER, "private void OpenChat")
    assert "_stickBottom = true;" in _fn(PAINTER, "private void SendInput")
    assert "_stickBottom = false;" in _fn(PAINTER, "private void Rebuild()")


def test_stream_pin_still_respects_the_reader():
    """增量长字那条路本来就有"翻上去别拽回来"，它依赖 viewport 非空 —— 别把它改回无条件。"""
    body = _fn(PAINTER, "private void PinStreamScroll()")
    assert "if (!fits && _streamScroll.verticalNormalizedPosition > 0.02f) return;" in body


def test_the_wheel_only_gets_taken_over_on_a_real_scroll():
    """没真滚就不接管 —— 长期挂住相机是玩家动不了的事故。"""
    body = _fn(PAINTER, "public bool WheelIsOurs()")
    assert "Mathf.Abs(d) >= 0.01f" in body


def test_the_gate_does_not_read_the_api_it_screens():
    """自己拦了自己的轴，判据就不能再读那个轴 —— 否则读到被抹成 0 的值，开关永久关闭。
    判据分两半：位置（PointerOnPanel，不碰滚轮）+ 滚没滚（mouseScrollDelta，没被拦）。"""
    ours = _fn(PAINTER, "public bool WheelIsOurs()")
    assert "Input.mouseScrollDelta.y" in ours
    assert 'Input.GetAxis("Mouse ScrollWheel")' not in ours, "又去读被自己拦掉的 GetAxis 了"
    on = _fn(PAINTER, "public bool PointerOnPanel()")
    assert "mouseScrollDelta" not in on and "GetAxis" not in on, "位置判据里不许掺滚轮"


def test_the_axis_screen_is_a_postfix_and_gets_removed():
    """拦轴必须用**后缀**：真值在 __result 里，前缀拿不到（拿不到就得再读一次被拦的 API）。
    而且引擎方法上的补丁必须随面板收起撤干净 —— 别的 MOD 也读这两个出口。"""
    gate = (ROOT / "csharp" / "GameAdapter" / "WorldWheelGate.cs").read_text(encoding="utf-8")
    assert "postfix: new HarmonyMethod" in gate
    assert gate.count('TryScreen(log, "GetAxis"') == 1 and 'TryScreen(log, "GetAxisRaw"' in gate
    assert "_harmony.Unpatch(mi, HarmonyPatchType.All, _harmony.Id); n++;" in gate
    assert "_axisPatched.Clear();" in gate


def test_the_axis_screen_leaves_a_trail():
    """万一游戏用的是自定义轴名（不含 Scroll/Wheel），拦截会静默无效。
    所以面板上问过的其他轴名必须进日志 —— 下一轮不用再猜。"""
    gate = (ROOT / "csharp" / "GameAdapter" / "WorldWheelGate.cs").read_text(encoding="utf-8")
    assert "_otherAxes.Add(axisName)" in gate
    assert "面板上问过的其他轴" in gate
    assert '"FixedUpdate"' in gate, "CameraCtrl 三个更新口都得在目标里（真机那次漏了 FixedUpdate）"


def test_focus_grab_never_gives_up():
    """真机：玩家点了聊天框却一个字打不进，日志里那句「连抓 60 帧都没握住焦点（此刻选中=G:btnOK）
    → 撒手」就是全部反馈。游戏的确认框会把 EventSystem 的选中按回 `btnOK`，60 帧正好抢不过，
    而撒手把 `_wantType` 一起清了——玩家必须再点一次才知道要重试，看起来就是"面板坏了"。
    钉三件事：① 不许再有撒手分支；② 周期里必须补 `ActivateInputField()`（只 Select 抢不回键盘）；
    ③ 抢不到必须留日志，且是持续留（不是只报一次），否则"抢不到"在日志里是沉默的。"""
    body = _fn(PAINTER, "private void TryHoldFocus()")
    assert "撒手，键位归游戏" not in body
    # 抢焦点抢不成就清 `_wantType`，等于要玩家再点一次才知道要重试 —— 那是静默失败。
    # 但 catch 里那一处是合法的：自抓机制本身坏了，确实该把键位交还游戏。
    give_up = body.find("_wantType = false;")
    assert give_up < 0 or give_up > body.index("catch (Exception e)"), "抢不到不许撒手"
    assert "ActivateInputField()" in body and "% 15 == 0" in body, "光 Select() 抢不回键盘"
    assert body.count("_log(\"[ui] 焦点") + body.count("_log(\"[ui] 仍在抢焦点") >= 2, "抢不到要持续报，不是只报一次"
