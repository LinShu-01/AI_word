"""“剧情真的完了”由剧情窗对象是否还显示决定（2026-12-14 20:3x 返修）。

19:4x 第一版拿 `CloseUIEnd` 的 `uiName` 过滤 Drama*，真机日志证明这个字段恒为空串，
事件全被丢掉，只剩 25s 保底 → 玩家以为行动结束后面板永远不还原。
现在改成场景检测：先看到 `UIDramaBase` 出现，它消失（对话/关窗动画播完）才还原。

本组是接线字面测试；真机时序仍靠投放后的日志/肉眼验。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _read(*parts):
    return (ROOT.joinpath(*parts)).read_text(encoding="utf-8")


def _code_only(block):
    return "\n".join(ln.split("//")[0] for ln in block.splitlines())


def test_watcher_detects_visible_drama_objects_not_event_name():
    src = _code_only(_read("csharp", "GameAdapter", "DramaCloseWatcher.cs"))
    assert "FindObjectsOfType<UIDramaBase>()" in src, "直接查场景里的剧情窗对象"
    assert "activeInHierarchy" in src, "只认还在显示的窗（关窗动画未完时仍算在）"
    assert "_seenVisible" in src and "_seenVisible = true" in src, "必须先看到窗出现"
    assert "!busy && _seenVisible" in src, "只有看到过窗且现已静默才算关完，防异步开窗时误判"


def test_close_ui_end_is_evidence_only():
    """事件还订阅、还记日志，但绝不再拿它单独决定还原。"""
    src = _code_only(_read("csharp", "GameAdapter", "DramaCloseWatcher.cs"))
    assert "g.events.On(EGameType.CloseUIEnd" in src, "订阅保留作旁证"
    handler = src[src.index("private static void OnCloseUiEnd"):]
    handler = handler[:handler.index("private static void Close(")]
    assert "Close(" not in handler, "事件回调里不许直接判还原（uiName 真机恒空）"
    assert '"uiName"' in handler, "名字仍记进日志，方便真机取证"


def test_watcher_has_two_fallbacks_and_pending_flag():
    src = _code_only(_read("csharp", "GameAdapter", "DramaCloseWatcher.cs"))
    assert "AfterLogicalFallback = 25f" in src, "逻辑结束后 25s 保底"
    assert "AbsoluteFallback = 100f" in src, "动作启动后 100s 绝对保底，防检测失效"
    assert "CompactNeeded" in src and "_armed && !_closed" in src, "未关完就保持压缩"


def test_tick_polls_scene_and_guards_early_close():
    raw = _read("csharp", "GameAdapter", "DramaCloseWatcher.cs")
    tick = raw[raw.index("public static void Tick()"):]
    tick = tick[:tick.index("/// <summary>面板还原后复位")]
    src = _code_only(tick)
    assert "VisualPollSeconds" in src, "场景检测要节流，不能每帧扫对象"
    assert "ArmGraceSeconds" in src, "武装后要留缓冲，防 CreateAction 异步开窗误判"
    assert "ExtraUiSinceBaseline()" in src, "剧情窗关后还要看结果确认窗"


def test_two_stage_ui_result_box_delays_restore():
    """21:0x 真机：剧情对话关掉后另弹带确定按钮的结果框，不能抢在它前面还原。
    12-16 返修：结果框一关就立刻 Close（零稳定期）导致玩家对话还在播面板已长回——
    现在两条关闭分支统一走 ResultBoxGrace 静默期，busy 再起要重算。"""
    src = _code_only(_read("csharp", "GameAdapter", "DramaCloseWatcher.cs"))
    assert "_uiBaseline" in src and "InputGateProbe.OpenNames(ui)" in src, "武装时记录开窗基线"
    extra = src[src.index("private static string[] ExtraUiSinceBaseline()"):]
    extra = extra[:extra.index("private static int CountVisibleDrama()")]
    assert 'AIWord.InputGateProbe.OpenNames(ui) ?? new string[0]' in extra, "对比当前开窗"
    assert "inBase" in extra, "基线里的常驻窗不算流程"
    assert 'IndexOf("AIWord"' in extra, "自己的面板窗不算流程"
    tick = src[src.index("public static void Tick()"):]
    tick = tick[:tick.index("public static void Release()")]   # 只截 Tick 本身，别把 Release 的重置算进来（否则假绿）
    assert "bool busy = visible > 0 || extra.Length > 0" in tick, \
        "剧情窗或结果框任一开着都算流程还在走"
    assert "if (busy)" in tick and "_dramaGoneAt = -1f" in tick, \
        "又冒出新窗必须作废旧静默计时（分段对话不抢跑）"
    assert 'Close("剧情窗与结果确认窗都已关' in tick, "结果窗也关完才还原"
    assert 'Close("剧情窗已消失且无结果确认窗' in tick, "没结果框的动作用静默延时还原"
    # 两条分支都必须在同一个静默判定块里，不能有一条零延时立刻 Close
    assert "!busy && _seenVisible" in tick, "两条分支统一：先静默、再判定"
    assert "now - _dramaGoneAt >= ResultBoxGrace" in tick, \
        "无论有没有结果框，都要静默够 ResultBoxGrace 才还原"
    assert "ResultBoxGrace" in src, "结果框观察期要够长，不能抢在确认框前还原"


def test_executor_arms_and_feeds_logical_end_to_watcher():
    src = _read("csharp", "GameAdapter", "NativeActionExecutor.cs")
    take = src[src.index("public static bool TryStart"):]
    take = take[:take.index("/// <summary>玩家发起的动作角色族启动")]
    assert "DramaCloseWatcher.Arm(" in take, "启动时要武装观察器"
    assert "DramaCloseWatcher.LogicalEnd(l)" in take, "逻辑结束只记账，不直接还原面板"
    assert "onDramaClosed" in take, "论道逻辑永不结束时，UI 关完要补发回报"


def test_painter_releases_watcher_on_exit():
    src = _read("csharp", "ui", "Painter.cs")
    fn = src[src.index("private void ExitCompact(string why)"):]
    fn = fn[:fn.index("/// <summary>smoothstep（t²(3-2t)")]
    assert "DramaCloseWatcher.Release()" in _code_only(fn), "面板还原后必须复位观察器"
