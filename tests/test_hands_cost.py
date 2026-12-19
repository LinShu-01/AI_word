"""双手侧的每帧代价：补丁只在面板开着时挂着，前缀不许逼 Harmony 每次调用现造对象。

这批是**接线字面测试**（只防"改漏了/又挂回去"，不证明功能对）—— 因为这几条的形状一旦回退，
症状是"游戏整体变卡"，没人会怀疑到一行 `postfix:` 上。真机口径见
docs/journal/2026-12-13-清理与卡顿/：InputSDK.GetKey 每秒被问六万多次，InputBase.Update 两万次，
补丁只要常驻，玩家正常走路就在替我们的空判断付钱。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _read(*parts):
    return (ROOT.joinpath(*parts)).read_text(encoding="utf-8")


def test_scroll_probe_is_gone():
    """14 个"只计数不改行为"的补丁里，UIScrollRectCenterOnChild.ScrollRectOnValueChanged
    一跳就是上万次 —— 它要回答的问题早被 CameraCtrl 那条答完了（实机跳过 63 次）。"""
    assert not (ROOT / "csharp" / "GameAdapter" / "ScrollProbe.cs").exists()
    assert "ScrollProbe" not in _read("csharp", "app", "Runtime.cs")
    assert "ScrollProbe" not in _read("csharp", "ui", "Painter.cs")


def test_mute_prefix_allocates_nothing():
    """`object[] __args` 和 `MethodBase __originalMethod` 是 Harmony 每次调用现造的参数。
    六万次/秒 = 六万个垃圾，掉帧就掉在这儿。计数改在静态字段上，前缀本身只读一个 bool。"""
    src = _read("csharp", "GameAdapter", "InputMutePatch.cs").split("class InputMutePatch")[1]
    for m in ("SkipGetKey", "SkipGetKeyDown", "SkipGetKeyUp"):
        assert "public static bool %s(ref bool __result)" % m in src, "前缀只要 __result，别要每次现造的那两个参数"
    assert src.count("public static bool Skip") == 3, "前缀只有这三条，别再给热方法加签名"
    assert "HarmonyMethod(" in src and "postfix:" not in src, \
        "热方法上挂 postfix 就是给它加一次委托调用 + 一次装箱"
    assert 'Names = { "GetKey", "GetKeyDown", "GetKeyUp" }' in src, "只补证明有效又不改行为的那三条"
    assert "InputBase" not in src, \
        "InputBase.Update 是每个单位都在跑的收键更新，打字时整段跳过 = 一帧几百个单位不跑"


def test_patches_follow_the_panel():
    """挂载/撤销都走 UpdateGate 那一次翻转：常驻补丁是卡顿，永不撤销是退出后键位失灵。
    12-16 补：收起时只关判据、3s 后真撤，连按 F7 不再反复 patch/unpatch。"""
    rt = _read("csharp", "app", "Runtime.cs")
    assert "InputMutePatch.SetOpen(true, _log);" in rt
    assert "WorldWheelGate.SetOpen(true, _log);" in rt
    assert "FocusGuard.SetOpen(true, _log);" in rt
    assert "InputMutePatch.SetOpen(false, _log, true);" in rt
    assert "WorldWheelGate.SetOpen(false, _log, true);" in rt
    assert "FocusGuard.SetOpen(false, _log, true);" in rt
    assert "InputMutePatch.TryInstall" not in rt and "WorldWheelGate.TryInstall" not in rt, \
        "启动就挂 = 面板一次都没开过也在付费"
    assert "InputMutePatch.Uninstall(_log);" in rt and "WorldWheelGate.Uninstall(_log);" in rt
    assert "ReleaseGatePatches();" in rt, "宽限到期/退 MOD 必须真撤干净"


def test_gate_unpatch_is_deferred_but_bounded():
    """真机 22:03 连按 F7 每 0.6s 装卸 8+ 补丁 → 可见卡顿。判据立刻关、补丁宽限撤；
    宽限必须有上限，否则又变回"常驻补丁 = 正常走路也在付钱"。"""
    rt = _read("csharp", "app", "Runtime.cs")
    assert "GatePatchGraceSeconds = 3f" in rt
    body = rt[rt.index("public static void UpdateGate(bool open)"):]
    body = body[:body.index("public static void Tick()")]
    assert "_gateUnpatchAt = Time.realtimeSinceStartup + GatePatchGraceSeconds;" in body
    assert "Time.realtimeSinceStartup >= _gateUnpatchAt" in body
    assert "WorldInputGate.Release(_log);" in body, "世界输入必须当场还给玩家，不能跟着补丁一起等"
    for name in ("InputMutePatch", "WorldWheelGate", "FocusGuard"):
        src = _read("csharp", "GameAdapter", name + ".cs")
        assert "bool deferUninstall = false" in src
        assert "else if (!deferUninstall) Uninstall" in src, name + " 的宽限分支不能照旧卸补丁"
    assert "ReleaseGatePatches();" in rt[rt.index("public static void Shutdown()"):]


def test_wheel_gate_scans_types_once_and_unpatches_on_close():
    src = _read("csharp", "GameAdapter", "WorldWheelGate.cs")
    assert "_scanned = true;" in src, "每次开面板都反射一遍类型 = 打开那一下自己先卡一下"
    assert "public static void SetOpen(bool open, Action<string> log, bool deferUninstall = false)" in src
    assert "_harmony.Unpatch(mi" in src


def test_focus_probe_does_not_run_when_closed():
    """GetComponentsInChildren 在 il2cpp 上每次现造一个组件数组。面板收着的时候
    根本没有焦点可找，先在这儿挡掉，别让"什么都没干"的帧也产生垃圾。"""
    src = _read("csharp", "ui", "Painter.cs")
    body = src.split("private bool AnyFieldFocused()")[1]
    assert "if (!_open || _root == null) return false;" in body.split("try")[0]


def test_no_periodic_reflection_of_the_whole_assembly():
    """InputGateProbe 那套"每 3 秒采一次 + 扫一遍名字含 Input 的类型"是探测用的，
    问题答完就该删；留着就是主线程上每 3 秒一次的全程序集反射。"""
    src = _read("csharp", "GameAdapter", "InputGateProbe.cs")
    assert "public static void Watch" not in src
    assert "DumpOnce" not in src
    assert "OpenNames" in src, "WorldInputGate 强清还要靠它列出现在开着哪些窗"
    assert "InputGateProbe.Watch" not in _read("csharp", "ui", "Painter.cs")
