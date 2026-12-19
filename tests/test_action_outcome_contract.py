"""行动结局的**契约测试**：钉的是"这一类问题不会再回来"，不是某一个动作。

2026-12-14 真机：仇人妻子拒了双修/邀约，上屏却写「（双修结束了）」，NPC 只能演成发生过。
根因不是某一支写错，而是**口径散在业务代码里，只写了成功那一支**。
修法是把判定与措辞收进 `brain/view/outcome.py`，这里用遍历把三条不变式钉死：

1. 上屏那句只可能是四种模板之一，且**不含游戏字段名、不含数字**；
2. 喂模型那句必须带判定（成了／没成／结果没读出来），模型不用猜；
3. 经历那句的成败必须与判定一致，`accepted=False` 时绝不说"成了"。

再加一条跨语言契约：**C# 侧上报的结局键，必须在 Python 这边的标签表里出现过**。
以后双手加了新字段而大脑没跟上时，这条会直接红——不用等玩家发现 NPC 演错。
"""
import re

import pytest

from brain.view.outcome import NUMBERS, OTHER, SUCCESS_FLAGS, Outcome

# 上屏允许的四种样子（顺序固定，别新增第五种而不改这里）
_SHOWN_OK_CHOICE = re.compile(r"^（你在.+?里当面选了：「.*」）$")
_SHOWN_DONE = re.compile(r"^（.+?成了）$")
_SHOWN_FAILED = re.compile(r"^（.+?没成(，对方没应下)?）$")
_SHOWN_UNKNOWN = re.compile(r"^（.+?结束了，结果没读出来）$")
_SHOWN_REJECTED = re.compile(r"^（.+?没能开始(——游戏没让现在做|，对方没有应下)?）$")

ACTIONS = ("论道", "双修", "切磋", "邀约", "组队", "一个将来才有的动作")
STATES = [(True, True), (True, False), (True, None), (False, True), (False, False), (False, None)]

# 这些字眼一旦出现在上屏文本里，就是把游戏内部当人话说了
FIELD_WORDS = ("isComplete", "isDiscoveryComplete", "isTrainsComplete", "isDrillComplete",
               "isInviteComplete", "forceAgree", "isNPCReduceIntim",
               "完成标记", "变动", "记下", "intim", "ability_exp")


def _frame(label, accepted, verdict, choice="", extra=None):
    outcome = {}
    if verdict is True:
        outcome["isComplete"] = True
    elif verdict is False:
        outcome["isComplete"] = False
        outcome["isDiscoveryComplete"] = False
    outcome.update(extra or {})
    if choice:
        outcome["player_choice"] = choice
    return {"label": label, "ok": accepted, "outcome": outcome}


@pytest.mark.parametrize("label", ACTIONS)
@pytest.mark.parametrize("accepted,verdict", STATES)
def test_shown_is_one_of_four_human_sentences(label, accepted, verdict):
    oc = Outcome.parse(_frame(label, accepted, verdict))
    shown = oc.shown()
    assert any(p.match(shown) for p in (_SHOWN_DONE, _SHOWN_FAILED,
                                        _SHOWN_UNKNOWN, _SHOWN_REJECTED)), f"多出了新说法：{shown}"


@pytest.mark.parametrize("label", ACTIONS)
@pytest.mark.parametrize("accepted,verdict", STATES)
def test_shown_never_leaks_game_internals(label, accepted, verdict):
    oc = Outcome.parse(_frame(label, accepted, verdict,
                             extra={"intim": -1, "ability_exp": 0, "forceAgree": False}))
    shown = oc.shown()
    for bad in FIELD_WORDS:
        assert bad not in shown, f"上屏出现了游戏内部字样「{bad}」：{shown}"
    assert not re.search(r"\d", shown.replace("「", "").replace("」", "")), f"上屏出现数字：{shown}"


@pytest.mark.parametrize("label", ACTIONS)
@pytest.mark.parametrize("accepted,verdict", STATES)
def test_note_always_tells_the_model_the_verdict(label, accepted, verdict):
    oc = Outcome.parse(_frame(label, accepted, verdict))
    note = oc.note()
    if not accepted or verdict is None:
        assert ("没读到" in note or "没能开始" in note), f"判不出时要说明白：{note}"
    elif verdict is False:
        # 判定词允许两种写法：双方动作说“没成”，请求类动作说“你没应下”（人称要钉死）
        assert ("没成" in note or "你没应下" in note), f"没成必须说死：{note}"
        assert "事情没发生" in note, f"没成必须写清后果：{note}"
    else:
        assert ("成了" in note or "你应下了" in note), f"成了要说得出：{note}"


@pytest.mark.parametrize("label", ACTIONS)
@pytest.mark.parametrize("accepted,verdict", STATES)
def test_event_text_matches_the_verdict(label, accepted, verdict):
    oc = Outcome.parse(_frame(label, accepted, verdict))
    text = oc.event_text()
    if verdict is False:
        assert text.endswith("（没成）"), f"被拒的经历必须带（没成）：{text}"
    else:
        assert "（没成）" not in text, f"没判成没成就别写没成：{text}"
    assert "成了" not in text, "经历只记「玩家来找我做了什么」，不替它下结论"


def test_rejected_action_never_says_it_happened():
    """真机原案：仇人妻子拒了双修，上屏必须说没成。"""
    oc = Outcome.parse(_frame("双修", True, False))
    assert "没成" in oc.shown() and "结束了" not in oc.shown()
    assert oc.event_text() == "玩家来找我双修（没成）"


def test_accepted_but_unreadable_flags_never_guess():
    oc = Outcome.parse({"label": "论道", "ok": True, "outcome": {}})
    assert oc.verdict is None
    assert "成了" not in oc.shown() and "没成" not in oc.shown()


def test_choice_wins_over_verdict_for_display():
    """玩家当面点的选项是他最重的表态：显示用他选的那句，判定字段不覆盖它。"""
    oc = Outcome.parse(_frame("论道", True, False, choice="没兴趣"))
    assert "没兴趣" in oc.shown()
    assert "没能开始" not in oc.shown()


def test_bad_type_is_not_treated_as_a_number():
    oc = Outcome.parse(_frame("切磋", True, True, extra={"intim": "30"}))
    assert not oc.numbers, "字符串不是数字，别当变动值转述"
    assert any("intim" in u for u in oc.unknown), "认不出类型也要在日志里点名"


def test_numbers_stay_in_the_log_and_never_in_speech():
    oc = Outcome.parse(_frame("论道", True, True, extra={"intim": 30, "ability_exp": 15}))
    for text in (oc.shown(), oc.note()):
        assert "好感变动" not in text and "30" not in text
    assert "好感变动+30" in oc.debug()


# ---- 跨语言契约：双手上报的键，大脑这边必须认识 ----

def _cs_outcome_keys():
    import pathlib
    src = pathlib.Path(__file__).resolve().parents[1] / "csharp" / "GameAdapter" / "NativeActionExecutor.cs"
    text = src.read_text(encoding="utf-8")
    # TryReadBool(t, act, F, "isXxx", outc) / TryReadInt(t, act, F, "addXxx", outc, "alias")
    keys = set(re.findall(r'TryRead(?:Bool|Int)\(t, act, F, "(\w+)"', text))
    aliases = set(re.findall(r'TryReadInt\(t, act, F, "\w+", outc, "(\w+)"', text))
    extra = set(re.findall(r'outc\["(\w+)"\] =', text))
    return keys, aliases, extra


def test_every_csharp_outcome_key_is_known_to_the_brain():
    """双手加了新结局字段而大脑没跟上 → 这条红，而不是等玩家发现 NPC 演错。"""
    keys, aliases, extra = _cs_outcome_keys()
    known = set(SUCCESS_FLAGS) | set(NUMBERS) | set(OTHER) | set(aliases) | extra | {"player_choice"}
    # C# 读的原名（addIntim 等）先映射成别名再比
    # C# 侧读的游戏原字段名（读出来就改名成 intim/ability_exp/cost_energy），大脑认别名即可
    raw = {"addIntim", "customAddIntim", "addAbilityExp", "costEnergy"}
    unknown = {k for k in keys if k not in known and k not in raw}
    assert not unknown, f"这些结局字段大脑不认识，补进 outcome.py 的标签表：{sorted(unknown)}"


# ---- 选项原文的边界：内部标识不许当成人话 ----

def test_control_id_is_never_treated_as_the_players_words():
    """真机原案：邀约成功的结算里塞进 `drama_option217011 / agentloop_team_opt_182`。

    那是控件内部名，不是选项文字。拿它当"他当面选了 X"喂模型，
    模型对着一句乱码自由发挥，答出了一盘棋。
    """
    from brain.view.outcome import looks_like_human_choice
    for bad in ("drama_option217011 / agentloop_team_opt_182", "drama_option810022",
                "agentloop_team_opt_182", "option_1", "OK"):
        assert not looks_like_human_choice(bad), bad
    for ok in ("一同前往", "没兴趣", "愿意", "自去忙吧"):
        assert looks_like_human_choice(ok), ok


def test_bad_choice_falls_back_to_the_verdict_and_is_logged():
    oc = Outcome.parse({"label": "邀约", "ok": True,
                        "outcome": {"isInviteComplete": True,
                                    "player_choice": "drama_option217011 / x"}})
    assert "没选" not in oc.shown() and "drama_option" not in oc.shown(), oc.shown()
    assert "成了" in oc.shown(), oc.shown()
    assert "player_choice" in oc.debug() and "不采用" in oc.debug(), oc.debug()
    assert "drama_option" not in oc.note(), oc.note()


def test_note_orders_the_model_to_answer_only_this_event():
    """结算那一轮没有"他说的新话"，不约束就会漂（真机漂出一盘棋、或把上一句再念一遍）。"""
    oc = Outcome.parse({"label": "邀约", "ok": True, "outcome": {"isInviteComplete": True}})
    assert "只回应这件事" in oc.note() and "别另起话题" in oc.note(), oc.note()


def test_person_names_are_pinned_for_request_type_actions():
    """“对方”到底指谁必须写死（2026-12-14 真机）。

    邀约被拒那轮，模型答成「你如今根基未稳，若那时应了我」——它把拒绝方说成了申请方。
    根因：结算语里一律写“对方没应下”，而“对方”对 NPC 来说就是玩家，语义正好颠倒。
    """
    done = Outcome.parse({"label": "邀约", "ok": True, "outcome": {"isInviteComplete": True}}).note()
    fail = Outcome.parse({"label": "邀约", "ok": True, "outcome": {"isInviteComplete": False}}).note()
    assert "你应下了" in done and "他没" not in done, done
    assert "你没应下" in fail, fail
    assert "对方没应下" not in fail, f"“对方”会被人称歧义带偏：{fail}"


def test_success_does_not_claim_the_player_accepted():
    """成功时是 NPC 应下了，不许写成“他应下了”。"""
    for label in ("论道", "切磋"):
        note = Outcome.parse({"label": label, "ok": True,
                              "outcome": {"isDiscoveryComplete": True,
                                          "isDrillComplete": True}}).note()
        assert "他应下" not in note, note


def test_rejection_is_always_attributed_to_the_npc():
    """四种动作都是“他提、你定”，游戏判 False 就是 NPC 这边没过（2026-12-16 真机）。

    论道没成时，NPC 曾写「许是我落子太急，扰了你的清静」——绕开“是不是我不答应”，
    去解释成对方的缘故，玩家读到的意思就反了（“明明是她拒绝，怎么说成我不愿意”）。
    """
    for label in ("论道", "切磋", "邀约", "双修"):
        shown = Outcome.parse({"label": label, "ok": True,
                               "outcome": {"isComplete": False}}).shown()
        assert "对方没应下" in shown, shown
        note = Outcome.parse({"label": label, "ok": True,
                              "outcome": {"isComplete": False}}).note()
        assert "你没应下" in note, note


def test_failure_note_forbids_speaking_for_the_player():
    """真机：论道没成，NPC 开口就说“你心下犹豫”——它没看见，也不该替玩家表态。"""
    oc = Outcome.parse({"label": "论道", "ok": True, "outcome": {"isComplete": False}})
    assert "别写成他放弃了" in oc.note() or "别替他定性" in oc.note(), oc.note()


def test_action_not_started_is_not_told_as_a_refusal():
    """游戏没让动作开始 ≠ 对方拒绝（2026-12-16 真机）。

    临近过月时游戏要求先过月，动作创建不出来（ok=False）。旧口径写“对方没有应下”，
    NPC 就说成“你心神不宁”——把游戏限制说成了人的态度。
    """
    oc = Outcome.parse({"label": "论道", "ok": False, "outcome": {}})
    assert "游戏没让现在做" in oc.shown(), oc.shown()
    note = oc.note()
    assert "游戏没让这件事发生" in note and "不是他拒绝了" in note, note
    assert "对方没有应下" not in note and "没应下" not in note, note
