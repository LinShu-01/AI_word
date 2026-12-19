"""面板常驻契约（2026-12-14 18:5x 返修：缓动缩放 + 不再 20 秒提前弹回）。

上一版把父面板 sizeDelta 一帧改成 380×300，子控件仍按 1040×660 固定坐标排版
→ 真机截图里文字溢出压住论道窗（重叠）。同时 Painter 看门狗用 IsBusy 的 20s
硬过期，玩家还在论道读选项就被强制还原（"没操作，等了一会刷的一下变回来"）。

本轮定稿：
  · 压缩 = localScale + anchoredPosition 的 0.18s ease-out，锚点/pivot 全程不动；
  · 子控件留在原坐标系随父级等比缩，根除重叠；
  · IsBusy = 动作登记还在，掐时间只由 Executor 的 90s EndDecision 做；
  · 全程 SetActive(true)，不用重新按 F7，不碰 alpha/interactable/blocksRaycasts。

这批是接线字面测试（防改漏），真机手感靠投放后的冒烟清单验。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _read(*parts):
    return (ROOT.joinpath(*parts)).read_text(encoding="utf-8")


def _fn(src, sig):
    return src[src.index(sig):]


def _code_only(block):
    return "\n".join(ln.split("//")[0] for ln in block.splitlines())


def test_action_start_compacts_panel_without_hiding():
    """成功分支：不隐藏面板，改为 EnterCompact 缩到角落。"""
    src = _read("csharp", "ui", "Painter.cs")
    take = _fn(src, "private void TakeExecNativeAction(Frame f)")
    take = take[:take.index("private void Apply(Frame f)")]
    start = take.index("if (ok)")
    end = take.index("else", start)
    code = _code_only(take[start:end])
    assert "SetActive(false)" not in code, "成功分支不许隐藏面板——这是'要重新唤出'的根因"
    assert "EnterCompact(" in code, "成功分支要进入压缩常驻态"


def test_compact_scales_whole_panel_without_touching_interaction():
    """压缩只动 localScale/anchoredPosition，不切锚点/pivot，不碰交互开关。"""
    src = _read("csharp", "ui", "Painter.cs")
    fn = _fn(src, "private void EnterCompact(string label)")
    fn = fn[:fn.index("/// <summary>第三层结束")]
    code = _code_only(fn)
    for banned in ("alpha", "interactable", "blocksRaycasts", "CanvasGroup", "SetActive(false)",
                   "sizeDelta", "anchorMin", "anchorMax", "pivot"):
        assert banned not in code, f"EnterCompact 不许碰 {banned}（一改就是跳变/重叠/抢焦点）"
    assert "_root.SetActive(true)" in code, "压缩态面板仍 active"
    assert "_inCompact = true" in code and "Blur()" in code, "压缩即让位给游戏输入"


def test_compact_is_eased_and_geometry_is_reversible():
    """缓动字段 + 逐帧推进 + 等比缩放；原几何记得住，动画终点能回去。"""
    src = _read("csharp", "ui", "Painter.cs")
    assert "private const float CompactAnimSeconds = 0.45f;" in src, \
        "压缩必须是 0.45s smoothstep（22:0x 真机逐帧证明 0.26s cubic 掉帧时折叠成瞬移）"
    # 22:3x：旧的左上角落位 CompactAnchorPos/CompactScale/CompactPad 必须删干净——
    # 行动占用现在缩到球位，两套终点并存就是"球看不到"的根因。
    for sym in ("CompactAnchorPos", "CompactScale", "CompactPad"):
        assert sym not in src, f"角落位符号 {sym} 必须删掉，终点只能是球位"
    enter = _fn(src, "private void EnterCompact(string label)")
    enter = enter[:enter.index("/// <summary>第三层结束")]
    assert "RememberNormalGeometry()" in enter, "压缩前要记原始几何"

    anim = _fn(src, "private void AnimateVisual()")
    anim = anim[:anim.index("public void Toggle()")]
    acode = _code_only(anim)
    assert "Mathf.MoveTowards" in acode and "Time.unscaledDeltaTime" in acode, \
        "必须逐帧推进，不能一帧跳到球位"
    assert "ApplyVisual()" in acode, "每帧要把插值写回面板"

    apply = _fn(src, "private void ApplyVisual()")
    apply = apply[:apply.index("/// <summary>每帧推进压缩/还原")]
    pcode = _code_only(apply)
    assert "_panel.localScale =" in pcode and "BallSize / PanelW" in pcode, \
        "整块等比缩到球大小，子控件才不会溢出重叠"
    assert "_panel.anchoredPosition =" in pcode and "Vector2.Lerp(_normalPos, _ballPos, fold)" in pcode, \
        "位置要从原位连续插值到球位"
    assert "EaseInOut(" in pcode, "缓动必须走 ease-in-out，不是线性硬拖"


def test_ease_curve_is_smoothstep_not_steep_cubic():
    """22:0x 真机逐帧：cubic ease-in-out 中段两帧冲 22%→80%，掉帧折叠成瞬移。
    改 smoothstep（t²(3-2t)，中段导数仅 1.5），配 0.45s，低帧率下每帧进度都 <0.2。"""
    src = _read("csharp", "ui", "Painter.cs")
    fn = _fn(src, "private static float EaseInOut(float t)")
    fn = fn[:fn.index("/// <summary>把视觉插值写回面板")]
    code = _code_only(fn)
    assert "Mathf.Clamp01(t)" in code, "输入要先夹到 0..1"
    assert "t * t * (3f - 2f * t)" in code, "必须是 smoothstep，中段比 cubic 平"
    assert "4f * t * t * t" not in code and "Mathf.Pow" not in code, \
        "不许退回中段过陡的 cubic ease-in-out（掉帧会瞬移）"


def test_f7_open_close_are_animated_not_instant():
    """21:4x 流畅度：F7 呼出/收起从 SetActive 瞬变改成 0.2s 弹出/收拢，但焦点即时让位。"""
    src = _read("csharp", "ui", "Painter.cs")
    assert "private const float OpenAnimSeconds = 0.36f;" in src, \
        "呼出动画时长 0.36s smoothstep（22:0x 从 0.2s cubic 放宽）"
    # 22:3x：入场起点是球的位置与大小，旧的 0.82×/下滑 12px 必须删掉。
    assert "OpenEnterScale" not in src and "OpenEnterSlide" not in src, \
        "呼出起点只能是球位，不许再留抽象的 0.82×/下滑常量"
    assert "private float _openVisual = 0f;" in src, \
        "初值 0=收起态（球显/面板隐），进游戏先看到球而不是空面板"

    toggle = _fn(src, "public void Toggle()")
    toggle = toggle[:toggle.index("// ---- 数据进面板")]
    tcode = _code_only(toggle)
    assert "if (_open && _root != null) _root.SetActive(true);" in tcode, \
        "展开必须立刻可见（收起态隐藏要交给动画终点）"
    assert "_root.SetActive(_open)" not in tcode, "Toggle 不许再瞬变 SetActive(_open)"
    assert "Blur();" in tcode, "收起的焦点让位必须即时，不能等动画"

    anim = _fn(src, "private void AnimateVisual()")
    anim = anim[:anim.index("public void Toggle()")]
    acode = _code_only(anim)
    assert "_openVisual = Mathf.MoveTowards" in acode, "呼出/收起必须逐帧推进"
    assert "if (!_open && _openVisual <= 0f" in acode, "收起动画播到终点才隐藏根节点"
    assert "false &&" not in acode, "隐藏条件不能被短路骗过"
    assert "_root.SetActive(false);" in acode, "确实要隐藏根节点"


def test_virgin_panel_never_gets_zero_scale():
    """19:09 回归：全新面板没压缩过，静止态每帧写回会把 localScale 写成 0，面板再也唤不出。"""
    src = _read("csharp", "ui", "Painter.cs")
    remember = _fn(src, "private void RememberNormalGeometry()")
    remember = remember[:remember.index("/// <summary>论道等第三层占用")]
    assert "_geometryKnown = true" in _code_only(remember), "记原几何时必须置门闩"

    apply = _fn(src, "private void ApplyVisual()")
    apply = apply[:apply.index("/// <summary>每帧推进压缩/还原")]
    assert "!_geometryKnown" in _code_only(apply), "原几何无效时 ApplyVisual 必须早退"

    anim = _fn(src, "private void AnimateVisual()")
    anim = anim[:anim.index("public void Toggle()")]
    assert "else if (_geometryKnown)" in _code_only(anim), "静止态重算也要过门闩"


def test_toggle_f7_manually_restores_compact():
    """压缩态按 F7 = 手动还原全尺寸（结束钩子丢了的逃生口）。"""
    src = _read("csharp", "ui", "Painter.cs")
    toggle = _fn(src, "public void Toggle()")
    toggle = toggle[:toggle.index("// ---- 数据进面板")]
    code = _code_only(toggle)
    assert "if (_inCompact" in code and "ExitCompact(" in code, "F7 要能手动还原压缩态"
    assert "_compactVisual > 0f" in code, "还原动画途中按 F7 也要能强制回全尺寸"


def test_tick_gate_watchdog_and_animation():
    """门控让位给游戏；看门狗跟动作登记走；每帧推缓动。"""
    src = _read("csharp", "ui", "Painter.cs")
    tick = _fn(src, "public void Tick()")
    tick = tick[:tick.index("private void StreamTick()")]
    code = _code_only(tick)
    assert "Runtime.UpdateGate(FoldNow() < 1f)" in code,         "门控判据 = 面板真的展开着（fold<1）；收成球（含动作结束'保持小球'）就交还键位"
    assert "Runtime.UpdateGate(_open" not in code, "不许再拿逻辑位 _open 当门控判据"
    assert "NativeActionExecutor.IsBusy" in code and "ExitCompact(" in code, "看门狗仍在"
    assert "DramaCloseWatcher.Tick()" in code, "每帧要推进 CloseUIEnd 观察与保底"
    assert "DramaCloseWatcher.CompactNeeded" in code, "只有剧情窗真关完才还原，逻辑结束不算"
    assert "AnimateVisual()" in code, "Tick 必须推进缓动，否则只有目标位没有动画"
    assert "20" not in code, "Painter 不许再自己掐 20 秒死线"


def test_gate_follows_actual_fold_not_the_logical_open_flag():
    """12-18 真机（22:12:27）：动作结束"保持小球"时 _inCompact 撤了、_open 仍 true →
    `_open && !_inCompact` 仍是 true → 门控被留着（日志紧接「取键静音已挂 3 条」）。

    判据统一成"面板真的展开着"= FoldNow() < 1，与 ApplyVisual 同一把尺子
    （fold = EaseInOut(max(_compactVisual, 1 - _openVisual))：0=全尺寸，1=球）。
    """
    src = _read("csharp", "ui", "Painter.cs")
    fn = _fn(src, "private float FoldNow()")
    fn = fn[:fn.index("/// <summary>把视觉插值写回面板")]
    fcode = _code_only(fn)
    assert "EaseInOut(Mathf.Max(_compactVisual, 1f - _openVisual))" in fcode,         "必须与 ApplyVisual/球命中共用同一个折叠度式子"
    tick = _fn(src, "public void Tick()")
    tick = tick[:tick.index("private void StreamTick()")]
    tcode = _code_only(tick)
    gate = [l for l in tcode.splitlines() if "UpdateGate(" in l]
    assert len(gate) == 1 and "FoldNow() < 1f" in gate[0], "门控只看面板是否真的展开着"
    assert "_open" not in gate[0] and "_inCompact" not in gate[0],         "门控判据不许再退回到 _open / _inCompact 这类逻辑位"


def test_executor_busy_has_no_20s_hard_expiry():
    """IsBusy 只看登记在不在；掐时间只允许 Executor 的 90s EndDecision 做。"""
    src = _read("csharp", "GameAdapter", "NativeActionExecutor.cs")
    fn = _fn(src, "public static bool IsBusy")
    fn = fn[:fn.index("/// <summary>读动作实例的游戏完成标记")]
    code = _code_only(fn)
    assert "_pendCb != null" in code, "IsBusy 必须跟动作登记走"
    for banned in ("20.0", "realtimeSinceStartup"):
        assert banned not in code, f"IsBusy 不许再自带 {banned} 硬过期"


def test_end_callback_and_reject_restore():
    """逻辑结束不再直接还原；被拒路径才立刻清残留。"""
    src = _read("csharp", "ui", "Painter.cs")
    take = _fn(src, "private void TakeExecNativeAction(Frame f)")
    take = take[:take.index("private void Apply(Frame f)")]
    assert "ExitCompact(lbl" not in take, "逻辑结束不许直接还原——双修 OnEnd 比对话/动画早 1.8s"
    assert "等剧情窗关完再还原面板" in take, "逻辑结束只回报大脑，不还原面板"
    assert "ExitCompact(label" in take, "被拒路径要清残留"
    assert "DramaCloseWatcher.Release()" in take, "被拒时不再等 CloseUIEnd"


def test_restyle_while_compact_does_not_flash_full_size():
    """压缩态换配色重建：新面板直接落角落位，别先全尺寸闪一下。"""
    src = _read("csharp", "ui", "Painter.cs")
    fn = _fn(src, "private void Restyle()")
    fn = fn[:fn.index("private void ApplyHotkey")]
    code = _code_only(fn)
    assert "RememberNormalGeometry()" in code, "重建后要重记新面板原几何"
    assert "_compactVisual = 1f" in code and "ApplyVisual()" in code, \
        "重建后直接落到压缩终点，不播多余动画"


def test_no_half_transparent_residue():
    """旧半透明机制符号必须删干净。"""
    src = _read("csharp", "ui", "Painter.cs")
    for sym in ("EnterActionLayer", "ExitActionLayer", "SetActionLayer", "_inAction"):
        assert sym not in src, f"半透明残留符号 {sym} 必须删干净"
