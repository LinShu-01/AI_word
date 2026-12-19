"""动作真结束钩子 + 不替玩家做决定（2026-12-14 17:30）。

真机 17:20 那场论道的三宗罪（用户原话："既催玩家，又替玩家做决定，最后还要过一遍流程"）：
  1. 12s 保底在玩家读剧情时就强行收尾 → 催玩家；
  2. Take() 提前解除武装 → 玩家 36s 真点的选项全丢 → NPC 没 player_choice；
  3. 大脑把"没抓到选项"演绎成"罢了，你心意未决" → 替玩家判了拒绝。

修复：
  · Cecil 实证论道类的真结束点是 DiscoveryEnd()（它没有 OnEnd，OnEndCall 是基类委托、真机从不走）。
    改挂它 = 玩家按自己节奏走完剧情，游戏自己结束才回报。
  · 保底 12s → 90s 且只兜底（钩子为主路径）。
  · 大脑侧 choice 为空时明说"结果未知、别替他决定"，不说收尾话。

接线字面测试，防回退。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _read(*parts):
    return (ROOT.joinpath(*parts)).read_text(encoding="utf-8")


def test_discovery_hooks_real_end_method():
    """论道必须挂 DiscoveryEnd()，不是 OnEndCall（那个真机从不走）。"""
    src = _read("csharp", "GameAdapter", "NativeActionWatcher.cs")
    assert '"DiscoveryEnd"' in src, "论道的真结束方法名要传给 HookOne"
    assert "typeof(UnitActionRoleDiscovery), \"论道\", postfix, log, \"DiscoveryEnd\"" in src, \
        "论道要挂 DiscoveryEnd"
    # 不能再退化成只挂 OnEndCall 的那种写法作为论道唯一路径
    line = [ln for ln in src.splitlines() if "UnitActionRoleDiscovery" in ln and "HookOne" in ln]
    assert line and "DiscoveryEnd" in line[0], "论道的 HookOne 调用必须带 DiscoveryEnd"


def test_hook_one_supports_custom_method():
    """HookOne 要支持 customMethod 参数，否则论道的 DiscoveryEnd 挂不上。"""
    src = _read("csharp", "GameAdapter", "NativeActionWatcher.cs")
    assert "string customMethod = null" in src
    assert 'customMethod != null ? AccessTools.Method(type, customMethod)' in src


def test_fallback_is_long_and_documented():
    """保底要足够长（>=60s）且定位为兜底，不是催玩家的主路径。"""
    src = _read("csharp", "GameAdapter", "NativeActionExecutor.cs")
    import re
    m = re.search(r"private const double EndFallbackSeconds = ([\d.]+);", src)
    assert m, "找不到保底常量"
    assert float(m.group(1)) >= 60, "保底太短会催玩家（真机 12s 踩过）"


def test_brain_does_not_decide_for_player_when_choice_missing():
    """大脑侧没抓到选项时不许替玩家判接受/拒绝。"""
    # 措辞已搬到 brain/view/outcome.py（三态 + 三种说法一处定义，2026-12-14）。
    src = _read("brain", "view", "outcome.py")
    assert "别替他决定答应还是拒绝" in src, "要明确告诉 AI 别替玩家决定"
    assert "（论道结束了）" not in src, "旧的空 headline 会让 AI 脑补成拒绝"
