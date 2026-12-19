"""契约（WorkBuddy 2026-12-14）：原生动作结局 + 玩家选项原文透传给 NPC 收尾。

背景：功能盒打通了"点论道→启动游戏面板→结束回调→NPC 收尾"，但结束帧只带 `ok`
（引擎受理），NPC 不知道玩家在游戏面板里到底选了"一同论道"还是"没兴趣"，收尾只能说场面话。

口径（用户 12-14 拍板，推翻旧做法）：
  · 旧做法读 isComplete/isInviteComplete 字段猜结论——来源项目踩过把接受误判成拒绝的坑；
  · 新做法由 C# 捕获玩家点的**选项原文**（outcome.player_choice），原样喂给 AI，
    AI 模仿人聊天答应/拒绝本来就做得好，程序只采集不下结论、也不再自我设限说"别照搬数值"。

钉四件事（tests/README.md 口径：行为测试 + 变异要逼红）：
1. protocol.native_action_end 带 outcome 时帧里有、不带时帧里没有（向后兼容）；
2. session 把 outcome.player_choice 当"玩家已表态"的第一等事实原样拼进合成话；
3. 其余客观数值作背景事实附上，但不再出现"自己拿捏/别照搬"的设限措辞；
4. 未认识的键、错误类型一律忽略；经历记录仍中性不变；旧的无选项行为逐字兼容。
"""
from __future__ import annotations

from brain.transport import protocol
from brain.view import ViewSession


class _Hub:
    def __init__(self):
        self.chat_store = None
        self.calls = []
        self.events = []

    def handle(self, frame, sink=None):
        self.calls.append(frame)
        return []

    def note_events(self, npc_id, events):
        self.events.append((npc_id, events))


def _session():
    return ViewSession(_Hub(), log=lambda *a: None)


def _synthetic_text(hub):
    """on_frame 后**喂给模型**的那份文本（EV_NATIVE_ACTION_END 分支造的）。

    2026-12-14 起一帧分两路：`text` 是上屏/回放的人话，`model_text` 才带指令与数值。
    这一组测试断的是"模型看到了什么"，所以取 model_text。
    """
    assert len(hub.calls) == 1, hub.calls
    f = hub.calls[0]
    return str(f.get("model_text") or f.get("text", ""))


# ---- 1. 协议向后兼容 ----

def test_native_action_end_without_outcome_is_unchanged():
    f = protocol.native_action_end("n1", "论道", True)
    assert f["event"] == protocol.EV_NATIVE_ACTION_END
    assert f["npc_id"] == "n1" and f["label"] == "论道" and f["ok"] is True
    assert "outcome" not in f, "没结局字段时不许多带一个空键（旧调用行为逐字不变）"


def test_native_action_end_carries_outcome_verbatim():
    out = {"isDiscoveryComplete": True, "intim": 30, "ability_exp": 15}
    f = protocol.native_action_end("n1", "论道", True, outcome=out)
    assert f["outcome"] == out
    assert f["outcome"] is not out, "传的是副本，别让调用方之后改动污染帧"


def test_empty_outcome_does_not_add_key():
    f = protocol.native_action_end("n1", "论道", True, outcome={})
    assert "outcome" not in f, "空 outcome 等于没有——别给模型一个空壳"


# ---- 2/3. session 把结局事实带给 NPC 收尾 ----

def test_player_choice_is_fed_verbatim_as_the_primary_fact():
    """核心诉求：玩家点的选项原文当第一等事实原样喂进去，让 AI 自己演绎同意/拒绝。"""
    hub = _Hub()
    s = ViewSession(hub, log=lambda *a: None)
    s.on_frame(protocol.native_action_end(
        "n1", "论道", True,
        outcome={"player_choice": "没兴趣", "isDiscoveryComplete": False}))
    text = _synthetic_text(hub)
    assert "没兴趣" in text, "玩家点的选项原文必须原样出现"
    assert "选了" in text and "当着对方的面" in text, "要点明这是玩家已当众表态，AI 才据此回应"
    assert "回应" in text, "要让 AI 知道对方会照这个结果回应"


def test_numbers_go_to_the_log_not_into_anyones_mouth():
    """数值只进日志，不进玩家看的句子、也不进模型的话（2026-12-14 用户反馈“人味”）。

    上一版把「好感变动+30」拼进喂模型的文本，NPC 学会了说
    「那些冷冰冰的数字增减」——它把游戏 UI 当台词念。
    判定靠成/没成，数值留给排查。
    """
    logs = []
    hub = _Hub()
    s = ViewSession(hub, log=lambda *a: logs.append(" ".join(str(x) for x in a)))
    s.on_frame(protocol.native_action_end(
        "n1", "论道", True,
        outcome={"isDiscoveryComplete": True, "intim": 30, "ability_exp": 15, "isAward": True}))
    text = _synthetic_text(hub)
    assert "好感变动+30" not in text and "经验变动+15" not in text, text
    assert any("好感变动+30" in l for l in logs), "数值要留在日志里可查"
    for verdict in ("你赢了", "他答应了", "对方同意"):
        assert verdict not in text, f"程序不许替模型下结论：{verdict}"


def test_agree_choice_and_refuse_choice_both_reach_ai():
    """同意/拒绝两种选项原文都要能透传——截图2里两种都有贴切反馈的前提。"""
    for choice in ("一同论道", "没兴趣"):
        hub = _Hub()
        s = ViewSession(hub, log=lambda *a: None)
        s.on_frame(protocol.native_action_end(
            "n1", "论道", True, outcome={"player_choice": choice}))
        text = _synthetic_text(hub)
        assert choice in text, f"选项 {choice} 没透传：{text}"


def test_outcome_does_not_change_the_rejected_case_wording():
    hub = _Hub()
    s = ViewSession(hub, log=lambda *a: None)
    s.on_frame(protocol.native_action_end(
        "n1", "双修", False, outcome={"isTrainsComplete": False}))
    text = _synthetic_text(hub)
    # 2026-12-16 改口径：动作没创建不是“对方拒绝”，而是游戏没让这件事发生
    assert "没能开始" in text and "游戏没让这件事发生" in text, text


# ---- 4. 未知键 / 错类型忽略；经历保持中性 ----

def test_unknown_or_wrong_typed_outcome_keys_are_ignored():
    """认识的键才转述；不认识的必须进日志点名，别静默吞掉。"""
    logs = []
    hub = _Hub()
    s = ViewSession(hub, log=lambda *a: logs.append(" ".join(str(x) for x in a)))
    s.on_frame(protocol.native_action_end(
        "n1", "切磋", True,
        outcome={"topSecretField": "x", "isDrillComplete": True, "intim": "30", "cost_energy": 5}))
    text = _synthetic_text(hub)
    assert "topSecretField" not in text, "游戏内部字段不许原样倒给模型"
    assert "好感变动" not in text, "字符串不是数字，别当变动值转述"
    joined = " ".join(logs)
    assert "精力消耗+5" in joined, "认识的数值要出现在日志里"
    assert "topSecretField" in joined, "不认识的字段要在日志里点名（下一双双手加字段时靠它现形）"


def test_experience_stays_neutral_even_with_a_win_outcome():
    """经历只记"玩家来找我做了什么"，不记事实的胜负——否则被拒/输掉也会被记成发生过。"""
    hub = _Hub()
    s = ViewSession(hub, log=lambda *a: None)
    s.on_frame(protocol.native_action_end(
        "n1", "论道", True, outcome={"isDiscoveryComplete": True, "intim": 30}))
    assert len(hub.events) == 1
    npc, events = hub.events[0]
    assert npc == "n1"
    assert events == [{"month": 0, "text": "玩家来找我论道"}], events


def test_outcome_of_wrong_type_is_treated_as_absent():
    """outcome 不是 dict（比如 C# 发了个字符串）时，老行为照常，不崩。"""
    for bad in ("30", 30, [1, 2]):
        hub = _Hub()
        s = ViewSession(hub, log=lambda *a: None)
        s.on_frame({"type": "event", "event": protocol.EV_NATIVE_ACTION_END,
                    "npc_id": "n1", "label": "论道", "ok": True, "outcome": bad})
        text = _synthetic_text(hub)
        assert "游戏里还记下" not in text, f"非 dict 的 outcome 应被忽略：{bad}"
        # 12-14 17:30：旧的"（论道结束了）"会让 AI 脑补成"罢了，你心意未决"=替玩家判拒绝。
        # 现在没抓到选项时明说"结果未知、别替他决定"。
        assert "没读到玩家选了什么" in text, text
        assert "别替他决定答应还是拒绝" in text, text


def test_synthetic_frame_is_drawn_as_a_system_row():
    """游戏事件帧自己就带着"这是系统行"的身份，界面不必猜（2026-12-14）。"""
    f = protocol.player_message("n1", "（论道结束了）", synthetic=True)
    assert f["side"] == protocol.SIDE_SYSTEM and f["msg_kind"] == protocol.SYSTEM
    assert f.get("synthetic") is True
    real = protocol.player_message("n1", "在吗")
    assert real["side"] == protocol.SIDE_PLAYER and "synthetic" not in real


def test_displayed_text_has_no_game_fields():
    """上屏那句是人话，不许把「完成标记否、好感变动+0」倒给玩家（2026-12-14）。"""
    hub = _Hub()
    s = ViewSession(hub, log=lambda *a: None)
    s.on_frame(protocol.native_action_end(
        "n1", "论道", True, outcome={"isDiscoveryComplete": False, "intim": 0, "isAward": True}))
    shown = str(hub.calls[0].get("text", ""))
    assert "记下" not in shown and "好感变动" not in shown and "完成标记" not in shown, shown
    assert shown.startswith("（") and "论道" in shown, shown


# ---- 5. 成败三态：拒绝不许被写成"结束了"（2026-12-14 用户点名）----

def _shown_of(hub):
    return str(hub.calls[0].get("text", ""))


def test_rejected_dual_is_not_reported_as_done():
    """真机：仇人妻子拒了双修，游戏给 isComplete=False/isTrainsComplete=False，
    上屏却是「（双修结束了）」，NPC 于是演成"被强行…余韵未散"。"""
    hub = _Hub()
    s = ViewSession(hub, log=lambda *a: None)
    s.on_frame(protocol.native_action_end(
        "n1", "双修", True, outcome={"isComplete": False, "isTrainsComplete": False, "intim": -1}))
    shown = _shown_of(hub)
    assert "没成" in shown and "应下" in shown, shown
    assert "结束了" not in shown, f"拒绝不许写成结束：{shown}"
    model_text = _synthetic_text(hub)
    assert "你没应下" in model_text, model_text
    assert "认在自己身上" in model_text, model_text


def test_rejected_invite_is_not_reported_as_agreed():
    hub = _Hub()
    s = ViewSession(hub, log=lambda *a: None)
    s.on_frame(protocol.native_action_end(
        "n1", "邀约", True,
        outcome={"isComplete": False, "isInviteComplete": False,
                 "forceAgree": False, "isNPCReduceIntim": True}))
    shown = _shown_of(hub)
    assert "没成" in shown, shown


def test_successful_action_says_it_happened():
    hub = _Hub()
    s = ViewSession(hub, log=lambda *a: None)
    s.on_frame(protocol.native_action_end(
        "n1", "双修", True, outcome={"isComplete": True, "isTrainsComplete": True}))
    assert "成了" in _shown_of(hub)


def test_missing_flags_stay_undecided_and_never_guess():
    """没有成败字段（旧版双手/读不到）= 判不出，不许猜成或没成。"""
    hub = _Hub()
    s = ViewSession(hub, log=lambda *a: None)
    s.on_frame(protocol.native_action_end("n1", "论道", True, outcome={}))
    shown = _shown_of(hub)
    assert "没成" not in shown and "成了" not in shown, shown
    assert "结果没读出来" in shown or "结束了" in shown, shown
