"""E4 热键契约（傍晚移植清单 §三.3 里"最便宜"那条：钉住 配置键 ↔ Toggle）。

为什么值得单独一份：这条链上五个事实分散在**四个文件的字面**里，任何一处改名都不会有编译错误，
只会变成"按了没反应"或"重启之后按键又变回 F7"——而这两句都是玩家说的，不是日志说的。

    config.json 的 "hotkey" ── Config.Load/Apply/ToDict
                          └── MenuPanel 换键写回 + Runtime.SetHotkey 立即生效
                          └── Runtime 每帧 Input.GetKeyDown(_hotkey) → Painter.Toggle()
                          └── Toggle 里开=武装打字、收=交还键位

口径说清楚：**这些是字面断言，只能防"改漏了"，不证明手感对**（手感要真机，见 tests/README.md）。
所以这里不测"按下去爽不爽"，只测四处拼写有没有散开、顺序有没有倒。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = (ROOT / "csharp" / "app" / "Config.cs").read_text(encoding="utf-8")
RUNTIME = (ROOT / "csharp" / "app" / "Runtime.cs").read_text(encoding="utf-8")
MENU = (ROOT / "csharp" / "ui" / "MenuPanel.cs").read_text(encoding="utf-8")
PAINTER = (ROOT / "csharp" / "ui" / "Painter.cs").read_text(encoding="utf-8")
PACK = (ROOT / "scripts" / "dev" / "pack_mod.py").read_text(encoding="utf-8")


def _fn(src, signature):
    """取一个方法的函数体（到那一级缩进的右花括号为止），免得断言漂到隔壁方法去。"""
    head = src[src.index(signature):]
    return head[:head.index("\n        }")]


def test_the_config_key_is_spelled_the_same_everywhere():
    """`"hotkey"` 这个字面必须在"读、写内存、落盘、界面写回"四处都出现——
    少一处不会报错，只会"改了不生效"或"重启回到 F7"。"""
    assert CONFIG.count('"hotkey"') >= 3, "Config 里读(Load)/改(Apply)/写(ToDict) 三处键名要一致"
    assert '"hotkey"' in MENU, "设置页写回的必须是同一个键名"
    assert 'Json.Str(d, "hotkey"' in CONFIG and 'if (key == "hotkey")' in CONFIG


def test_the_default_key_agrees_in_three_places():
    """出厂默认 F7 有三处说法：Config 字段、Runtime 兜底（名字认不出时用哪把）、给玩家的投放说明。
    对不上就是"日志说用 F7，实际按 F7 没反应"。"""
    assert 'public string Hotkey = "F7";' in CONFIG
    assert RUNTIME.count("KeyCode.F7") >= 2, "初始值与 TryParse 失败后的兜底要同一把"
    assert "默认 F7" in PACK, "投放说明里的默认键要和代码一致"
    assert '认不出' in RUNTIME and '→ 用 F7' in RUNTIME, "兜底要留一行日志，否则静默换键没人知道"


def test_escape_cannot_be_bound_as_a_hotkey():
    """ESC 是收面板的层序键。把它绑成唤出键，"进入与退出对称"就废了——
    所以拒绝必须发生在写盘之前（顺序反了就会留下一个 ESC 的配置）。"""
    refuse = MENU.index("hit == KeyCode.Escape")
    write = MENU.index('_cfg.Patch(_log, new[] { "hotkey"')
    assert refuse < write, "ESC 的拒绝要在落盘之前"
    assert "不能当热键" in MENU


def test_rebinding_both_persists_and_applies_immediately():
    """换键必须两件事都做：写回 config（重启也认）+ 立刻生效（不必重开游戏）。
    只做前者 = 玩家以为没换上；只做后者 = 重启就打回 F7。"""
    tick = _fn(MENU, "public void Tick()")
    patch = tick.index('_cfg.Patch(_log, new[] { "hotkey"')
    apply = tick.index("_applyHotkey(hit)")
    assert patch < apply, "先落盘再生效：中途抛异常时配置里仍是旧键，不会出现「配置新键、手上旧键」"
    assert "EndCapture();" in tick, "认完键要退出捕获态，否则下一次按键还被吃掉"
    assert "public static void SetHotkey(KeyCode key" in RUNTIME
    assert "ApplyHotkey(KeyCode key)" in PAINTER, "换键回调要从界面接到 Runtime，中间不能断"


def test_the_press_actually_opens_the_panel():
    """键按下之后调用的是谁——这一行漂走（比如改成了 ToggleMenu 之类），面板就不开了。"""
    assert "Input.GetKeyDown(_hotkey)" in RUNTIME
    assert "_painter.Toggle();" in RUNTIME
    assert "旧版输入模块不可用，热键失效" in RUNTIME, "读不到键要报一行，且只报一次"


def test_opening_arms_typing_and_closing_returns_the_keys():
    """进出对称（光标闪烁线 12-14 修正口径）：开面板**不自动抢焦点**——
    真机证明自动 `_wantType = _field != null` 会和游戏 `G:btnOK` 互抢，光标闪、打不进字；
    现在由玩家点输入框（`TryHoldFocus` 鼠标判定）才武装打字。
    收面板 = `Blur()` 交还键位并清掉 `_wantType`（否则焦点留在看不见的框上，键位说不清归谁）。"""
    toggle = _fn(PAINTER, "public void Toggle()")
    # 打开分支：故意不武装打字，只重置抢焦点计数、等玩家点输入框。
    assert "_wantType = false;" in toggle, "打开不能自动抢焦点——这是防光标闪的关键，别改回旧断言"
    assert "_wantType = _field != null;" not in toggle, "旧行为（打开就抢焦点）不得回归"
    assert "Blur();" in toggle, "收起必须交还焦点"
    assert toggle.index("if (!_open)") < toggle.index("Blur();"), "Blur 只能在收起那一支里"
    assert "_focusTry = 0;" in toggle, "重新打开要重置抢焦点计数"
    # 打字意图改由点击输入框武装（TryHoldFocus 的鼠标判定）。
    hold = _fn(PAINTER, "private void TryHoldFocus()")
    assert "_wantType = on;" in hold, "点输入框才武装打字：入口在 TryHoldFocus，不在 Toggle"
