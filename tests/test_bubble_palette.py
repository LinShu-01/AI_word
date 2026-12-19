"""气泡调色板：设置页那排预设的测试。

钉四类会静默出错的事：色块画的颜色和上屏的不是一个算法（点了发现变色不对）、
预设被旧的手打 hex 压住（点了没反应）、config 键名两侧不一致（写了读不到）、
以及把 hex 输入又抬回主路径（玩家又被要求记 #RRGGBB）。

外加两类**行为**判据（12-13 实机翻车补的，光看接线看不出来）：
预设算出来必须真是那个色相、而且不许把界面底色一起刷掉。
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MENU = (ROOT / "csharp" / "ui" / "MenuPanel.cs").read_text(encoding="utf-8")
THEME = (ROOT / "csharp" / "ui" / "Theme.cs").read_text(encoding="utf-8")
PAINTER = (ROOT / "csharp" / "ui" / "Painter.cs").read_text(encoding="utf-8")
CONFIG = (ROOT / "csharp" / "app" / "Config.cs").read_text(encoding="utf-8")


def _code(src):
    """去掉整行注释：注释里提一句 `t.Theirs` 不该被当成"还在用气泡色刷界面"。"""
    return "\n".join(l for l in src.splitlines() if not l.strip().startswith("//"))


def _fn(src, signature):
    """取某个方法的函数体（到那一级缩进的右花括号为止），免得断言漂到隔壁方法去。"""
    head = src[src.index(signature):]
    return head[:head.index("\n        }")]


# 表里那列色相是**度数**。引擎那个 HSVToRGB 吃 0..1，喂度数会回白或算出负分量
# （负数上 GPU 夹成 0 = 纯黑）—— 12-13 实机"整排色块全黑"就是这么来的。
def _hsv(h_deg, s, v):
    h = (h_deg % 360.0) / 60.0
    i, f = int(h), h - int(h)
    p, q, t = v * (1 - s), v * (1 - s * f), v * (1 - s * (1 - f))
    return [(v, t, p), (q, v, p), (p, v, t), (p, q, v), (t, p, v), (v, p, q)][i]


def _bubbles():
    out = []
    for m in re.finditer(r'new Bubble\("([^"]*)", "([^"]*)", ([\d.]+)f, ([\d.]+)f, ([\d.]+)f\)', THEME):
        if m.group(1):
            out.append((m.group(1), float(m.group(3)), float(m.group(4)), float(m.group(5))))
    return out


def _pair(key, hue, sat, val, dark):
    """照 Theme.BubblePair 那三步重算一遍：明度按主题推、我方再走一档。"""
    v = min(max(0.20 + val * 0.55, 0.20), 0.86) if dark else val
    mine = _hsv(hue, min(sat * 1.45, 1.0), min(max(v + 0.10, 0), 1) if dark else max(v - 0.16, 0))
    return mine, _hsv(hue, sat, v)


def test_swatch_math_keeps_the_hue_it_advertises():
    """每个预设算出来必须带那个色相：朱砂红、黛蓝蓝、青瓷绿。
    色相单位喂错会得到纯黑或纯白（三通道相等），这一条直接红。"""
    dom = {"qingci": 1, "yuebai": 2, "dailan": 2, "zhusha": 0, "yanzhi": 0, "moyu": 1}
    rows = _bubbles()
    assert len(rows) == len(dom), f"预设表被改动过：{[r[0] for r in rows]}"
    for key, hue, sat, val in rows:
        for dark in (False, True):
            for c in _pair(key, hue, sat, val, dark):
                assert min(c) >= 0.0, f"{key} 算出负分量 {c}（上屏会被夹成黑）"
                assert max(c) - min(c) >= 0.06, f"{key} dark={dark} 得到无彩色 {c}"
            theirs = _pair(key, hue, sat, val, dark)[1]
            assert max(range(3), key=lambda i: theirs[i]) == dom[key], f"{key} 色相跑偏：{theirs}"


def test_bubbles_stay_off_the_panel_base():
    """气泡和它落上去的底必须分得开：要么明度差一档，要么有 chroma。
    夜读底板灰度 0.143，深色预设照浅主题的明度落上去就是"糊成一片"。"""
    for panel_gray, dark in ((0.917, False), (0.143, True)):
        for key, hue, sat, val in _bubbles():
            _, theirs = _pair(key, hue, sat, val, dark)
            gap = abs(sum(theirs) / 3 - panel_gray)
            assert gap >= 0.12 or max(theirs) - min(theirs) >= 0.06, \
                f"{key} 在 dark={dark} 时和底板只差 {gap:.2f} 且无彩"


def test_the_two_sides_of_a_preset_are_distinguishable():
    """我方/对方两侧要看得出不是同一块：任一通道的差够一档即算分开。
    只看灰度会误判 —— 我方饱和度更高，灰度可能持平但一眼看得出更浓。"""
    for dark in (False, True):
        for key, hue, sat, val in _bubbles():
            mine, theirs = _pair(key, hue, sat, val, dark)
            gap = max(abs(a - b) for a, b in zip(mine, theirs))
            assert gap >= 0.06, f"{key} dark={dark} 两侧同色（最大通道差 {gap:.3f}）"


def test_hue_math_is_ours_not_the_engines():
    """不许再回落到 `Color.HSVToRGB`：它的色相区间和越界行为跟着 Unity 版本变，
    桩程序看不出来，只有实机能看出来 —— 那就别把正确性押在它身上。"""
    assert "Color.HSVToRGB" not in _code(THEME)
    assert "private static Color Hsv(float hDeg" in THEME


def test_bubble_color_paints_bubbles_only():
    """气泡色（Mine/Theirs）只许出现在气泡上。卡片底、输入框、消息流、主按钮、选中条
    一旦读它，玩家挑个深色预设就等于把整个界面刷黑。界面走 Surface、强调走 Accent。"""
    menu = _code(MENU)
    assert not re.search(r"(?<![A-Za-z_])(?:t|ThemeOf\(\))\.(Mine|Theirs)\b", menu), \
        "MenuPanel 又拿气泡色当界面色了"
    assert "t.Surface = t.Theirs;" in THEME and "t.Accent = t.Mine;" in THEME, \
        "Surface/Accent 必须在 ByKey 里定稿，晚于它就又被预设覆盖"
    painter = _code(PAINTER)
    for name in ("BgMine", "BgTheirs"):
        for line in painter.splitlines():
            if name in line:
                assert ("private Color " + name) in line or "? BgMine : BgTheirs" in line, \
                    f"Painter 里 {name} 用到了气泡以外的地方：{line.strip()}"


def test_toggling_custom_survives_the_card_rebuild():
    """展开/收起要重造卡片，而 CloseSettings 会把 _customWanted 清回 null。
    意图写在 CloseSettings 之前 = 被清掉 = 玩家点「自定义…」毫无反应（12-13 实机）。"""
    body = _fn(MENU, "private void ToggleCustom()")
    assert "CloseSettings();" in body and "_customWanted = want;" in body
    assert body.index("CloseSettings();") < body.index("_customWanted = want;"), \
        "_customWanted 必须写在 CloseSettings 之后，否则立刻被清成 null"


def test_expanded_card_makes_room_for_the_row():
    """展开自定义行要多占 52：卡片高度必须跟着长，且折叠态在造卡片之前定。
    顶边按默认高度定住，只往下长 —— 用 (_panelH - setH)/2 定位会让卡片每次往上跳一格。"""
    head = MENU[MENU.index("private void OpenSettings()"):]
    assert "_custom ? SetH + 52f : SetH" in head
    assert head.index("_custom = _customWanted") < head.index("Card(\"Settings\""), \
        "折叠态晚于造卡片就来不及影响高度"
    assert "(_panelH - SetH) * 0.5f" in head, "顶边要定住，别跟着新高度重新居中"


def test_bubble_text_follows_the_bubble_base():
    """深色气泡（墨玉）在浅主题下会配到深字 —— 字色必须按气泡底推，不能跟主题走。"""
    assert "UiKit.InkOn(bg)" in PAINTER
    assert "t.color = UiKit.InkOn(_streamMine ? BgMine : BgTheirs);" in PAINTER


def test_swatches_come_from_the_theme_table():
    """色块必须由 `Theme.Bubbles` 驱动、用 `BubblePair` 算色。
    在 MenuPanel 里另写一组 hex，就是第二套真相 —— 换主题时它不会跟着推。"""
    assert "foreach (Theme.Bubble b in Theme.Bubbles)" in MENU
    assert "Theme.BubblePair(b.Key, t, out bm, out bt)" in MENU


def test_swatch_shows_both_bubbles():
    """色块左半必须盖"我方"色：只画单色的色块是骗人的，玩家要点下去才知道那一会长成什么样。"""
    assert 'UiKit.MakeImage("Half", sw.GetComponent<RectTransform>(), bm, false)' in MENU


def test_picking_a_preset_clears_the_custom_hex():
    """FromConfig 里手打 hex 的优先级高于预设。选预设时不清那两笔，
    玩家点了色块却什么都没变 —— 按项目规矩这算 bug，不算已知限制。"""
    pick = MENU[MENU.index("private void PickBubble"):]
    body = pick[:pick.index("\n        }")]
    assert '"bubble_mine", ""' in body and '"bubble_theirs", ""' in body


def test_config_key_is_wired_in_all_three_places():
    """读、写回、首次落盘三处都得认 `bubble_preset`。少一处就是"设置页改了、下局又回到旧值"。"""
    assert CONFIG.count('"bubble_preset"') == 3, "Load / Apply / ToDict 三处缺一处"


def test_hex_input_stays_a_folding_item():
    """hex 输入只能待在「自定义…」折叠项里，不许再抬回主路径，也不许把
    "填 #RRGGBB" 写回小节标题 —— 那正是这次要改掉的东西。"""
    assert "Label(\"消息气泡颜色\", ref y);" in MENU
    assert "填 #RRGGBB" not in MENU
    assert 'if (_custom)' in MENU and '"CustomToggle"' in MENU
