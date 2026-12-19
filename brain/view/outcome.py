"""view.outcome —— 把「游戏里发生了什么」翻成三句不同的话，口径只在这里定一次。

同一件事要落到三个地方，三处说法必须一致：

    shown  玩家看到的系统行——人话，不带字段名、不带数字
    note   喂给模型这一轮的话——必须说清"成了/没成/判不出"，并挡住它替玩家定调
    event  长期经历（记进库里）——成败要跟着走，否则回放时记忆会变成"我们双修过"

为什么单列一个模块（2026-12-14 真机）：这段逻辑原来散在 `ViewSession` 里，
每次都只写了"成功"那一支。现实里被拒、被强制、字段读不到各有各的说法，
漏一支就出现"仇人妻子拒了双修，NPC 演成被强行按在云雨之中"这种事。
所以这里把**判定**与**措辞**都做成表，新增动作只往表里加一行，不再加分支。

三条不变式（`tests/test_action_outcome_contract.py` 用遍历钉住）：
1. `shown` 只可能是四种模板之一，且**不含任何游戏字段名与数值**；
2. `note` 必须带判定词（成了／没成／结果没读出来），模型不用猜；
3. `event` 的成败与判定一致，`accepted=False` 时绝不说"成了"。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Tuple

# 成功判据：这些布尔里有一个真就是成，全部假就是没成，一个都没有 = 判不出。
# 口径保守——只有"全都说假"才敢说没成，宁可说"读不出来"也不替玩家下定论。
# （agent_loop 血泪：isInviteComplete 曾把接受误判成拒绝，所以不用单字段定生死。）
SUCCESS_FLAGS = ("isComplete", "isDiscoveryComplete", "isTrainsComplete",
                 "isDrillComplete", "isInviteComplete")

# 认识的数值字段。**只进日志**，不进任何一句自然语言——
# 上一版把它们拼进文本，NPC 就学会说"那些冷冰冰的数字增减"（2026-12-14 用户反馈）。
NUMBERS = {"intim": "好感变动", "intim_raw": "邀约好感原值",
           "ability_exp": "经验变动", "cost_energy": "精力消耗"}

# 认识的其它字段（只用于日志可读性，不参与判定）
OTHER = {"forceAgree": "强制同意", "isNPCReduceIntim": "有好感惩罚条件", "isAward": "有奖励"}

# 三态 × 是否受理 → 人话。表驱动：新增说法只改这里，别在业务代码里加 if。
_PHRASE = {
    (True, True): "（{label}成了）",
    (True, False): "（{label}没成）",
    (True, None): "（{label}结束了，结果没读出来）",
    (False, True): "（{label}没能开始）",
    (False, False): "（{label}没能开始）",
    (False, None): "（{label}没能开始）",
}

# 玩家提请的那几种，才有"应不应下"这回事；论道/切磋是双方一起办的事，说"对方没应下"是硬凑。
_PHRASE_FAILED_PETITION = "（{label}没成，对方没应下）"
_PHRASE_REJECTED_PETITION = "（{label}没能开始——游戏没让现在做）"

# 玩家在面板里亲口点的选项原文：那是他最重的表态，比任何判定字段都直接。
_PHRASE_CHOICE = "（你在{label}里当面选了：「{choice}」）"

# 开头这句「系统结算」是必须的：这帧以"他这一轮的输入"身份进模型，
# 真机上模型把「论道成了」当成玩家说的话，回了一句「好一个"论道成了"」。
# 得先讲清楚这是系统的结算，不是他开口。
_NOTE_HEAD = "（系统结算，不是他说的话，别复述也别引用；这一轮只回应这件事，别另起话题："

# accepted=False 不是"对方拒绝"，而是**游戏根本没让这件事开始**
# （2026-12-16 真机：临近过月时游戏要求先过月，动作创建不出来）。
# 原来写"对方没有应下"，NPC 就说成"你心神不宁"——把游戏限制说成了人的态度。
_NOTE_REJECTED = (_NOTE_HEAD + "这次{label}没能开始——游戏没让这件事发生"
                   "（常见原因：临近过月要先过月、或眼下条件不满足），不是他拒绝了。"
                   "别提什么心神不宁、也别问他答不答应；一句带过就好（改日再说、眼下不宜）。{choice}）")
# 「他」= 玩家，「你」= 这位 NPC。为什么必须这么写：
# 原来一律说"对方应下了"，模型分不清"对方"指谁——邀约被拒那轮它答成
# 「你如今根基未稳，若那时应了我」（把拒绝方说成了申请方）。玩家是"提请求的那方"，
# 能答应的只有 NPC 自己，所以结算必须把人称钉死。
_PETITION = ("双修", "邀约")      # 玩家发起、由 NPC 决定答不答应的那几种

_NOTE_DONE = _NOTE_HEAD + "{what}，事情就照这个定了。{choice}）"
_NOTE_FAILED = (_NOTE_HEAD + "{what}，事情没发生。"
                "先把这件事认在自己身上——是你这边没答应，别写成他放弃了、他心不静、他力不能及。"
                "愿意给个理由就说你自己的（今日不想、不合时宜），不愿给就一句带过。"
                "**只说一到两句、不超过三十字**；不解释原因，也别提他的状态"
                "（他无意/他很急/他心神不宁 这类都不行）。"
                "更别编具体过程——几招几式、谁受了伤、经脉断没断，这些都没发生过。{choice}）")

_NOTE_UNKNOWN = (_NOTE_HEAD + "游戏里的{label}界面打开过，但没读到玩家选了什么，也没读到游戏的判定——他还没有当面表态。"
                 "你怎么回应都行，但别替他决定答应还是拒绝，也别说『罢了/心意未决』这类收尾话；"
                 "像真人一样，看他接着怎么做再说。{choice}）")
_NOTE_CHOICE = "（刚才在游戏里，你针对{label}当着对方的面选了：「{choice}」。对方会照这个结果回应你。）"


_ID_HINTS = ("drama_option", "agentloop_", "_opt_", "option_", "/ ")
_CJK = range(0x4E00, 0xA000)


def looks_like_human_choice(text: str) -> bool:
    """捕获到的那串东西，像不像"玩家在面板里看到并点下的那句话"。

    2026-12-14 真机：邀约成功的结算里塞进了
    `drama_option217011 / agentloop_team_opt_182` —— 那是控件的内部名，不是选项文字。
    拿它当"他当面选了 X"喂给模型，模型对着一句乱码自由发挥，答出了一盘棋。
    宁可说"没抓到你选了什么"，也不能把内部标识当成人话递进去。
    """
    t = (text or "").strip()
    if not t or len(t) > 30:
        return False
    low = t.lower()
    if any(h in low for h in _ID_HINTS):
        return False
    if not any(ord(ch) in _CJK for ch in t):
        return False          # 中文游戏里，选项不可能一个汉字都没有
    return True


@dataclass(frozen=True)
class Outcome:
    """一次游戏动作的结局。`parse()` 之外不该有别处碰原始 dict。"""

    label: str = "动作"
    accepted: bool = True          # 双手受理（ok）：只代表"动作创建成功、界面弹出过"
    verdict: Optional[bool] = None  # 游戏判定：成 / 没成 / 判不出
    choice: str = ""
    numbers: Dict[str, str] = field(default_factory=dict)
    unknown: Tuple[str, ...] = ()

    # ---- 判定 ----

    @staticmethod
    def _verdict(raw: Dict[str, Any]) -> Optional[bool]:
        if raw.get("forceAgree") is True:
            return True
        vals = [raw[k] for k in SUCCESS_FLAGS if isinstance(raw.get(k), bool)]
        if not vals:
            return None
        return True if any(vals) else False

    @classmethod
    def parse(cls, frame: Dict[str, Any]) -> "Outcome":
        raw = frame.get("outcome")
        raw = raw if isinstance(raw, dict) else {}
        raw_choice = raw.get("player_choice")
        raw_choice = str(raw_choice).strip() if raw_choice else ""
        choice = raw_choice if looks_like_human_choice(raw_choice) else ""
        bad_choice = raw_choice if raw_choice and not choice else ""
        numbers: Dict[str, str] = {}
        unknown = []
        for k, v in raw.items():
            if k == "player_choice" or k in SUCCESS_FLAGS:
                continue
            if k in NUMBERS and isinstance(v, (int, float)) and not isinstance(v, bool):
                numbers[NUMBERS[k]] = f"{v:+d}" if isinstance(v, int) else str(v)
            elif k in OTHER and isinstance(v, bool):
                numbers[OTHER[k]] = "是" if v else "否"
            else:
                unknown.append(f"{k}={v!r}")
        if bad_choice:
            unknown.append(f"player_choice={bad_choice!r}（看着不是人话，不采用）")
        return cls(label=str(frame.get("label") or "动作"),
                   accepted=bool(frame.get("ok", True)),
                   verdict=cls._verdict(raw), choice=choice,
                   numbers=numbers, unknown=tuple(unknown))

    # ---- 三句不同的话 ----

    def shown(self) -> str:
        """玩家看到的系统行：人话，没有字段名，没有数字。"""
        if self.accepted and self.choice:
            return _PHRASE_CHOICE.format(label=self.label, choice=self.choice)
        if not self.accepted:
            return _PHRASE_REJECTED_PETITION.format(label=self.label)
        if self.verdict is False:
            # 从玩家视角，“对方”就是这位 NPC——拒绝就是拒绝，不必因为动作类型改口。
            return _PHRASE_FAILED_PETITION.format(label=self.label)
        return _PHRASE[(self.accepted, self.verdict)].format(label=self.label)

    def note(self) -> str:
        """喂给模型这一轮的话：判定要说死，选择原文要带上。"""
        choice = _NOTE_CHOICE.format(label=self.label, choice=self.choice) if self.choice else ""
        if not self.accepted:
            return _NOTE_REJECTED.format(label=self.label, choice=choice)
        if self.verdict is True:
            return _NOTE_DONE.format(what=self._what(True), choice=choice)
        if self.verdict is False:
            return _NOTE_FAILED.format(what=self._what(False), choice=choice)
        return _NOTE_UNKNOWN.format(label=self.label, choice=choice)

    def _what(self, ok: bool) -> str:
        """成败一律落在"你（这位 NPC）应没应"上。

        2026-12-16 真机：论道没成时，NPC 写成「许是我落子太急，扰了你的清静」——
        绕开"是不是我不答应"，去解释成对方的缘故，玩家读到的意思就反了
        （"明明是她拒绝，怎么说成我不愿意"）。
        这四种动作都是“他提、你定”，游戏判 False 就等于你那一边没过，所以直接认下来。
        """
        if self.label in _PETITION:
            return "他这次" + self.label + ("，你应下了" if ok else "，你没应下")
        return "这次" + self.label + ("成了" if ok else "你没应下")


    def event_text(self) -> str:
        """写进长期经历的话。成败跟着走，否则回放时记忆会变成"我们做过"。"""
        tail = "（没成）" if self.verdict is False else ""
        return f"玩家来找我{self.label}{tail}"

    def debug(self) -> str:
        """一行可 grep 的日志：判定、数值、**没认识的字段**。

        未知字段必须露面——下一双双手加了新结局字段、而这里没跟上时，
        真机日志会直接告出来，不用等玩家发现 NPC 演错了。
        """
        bits = [f"action={self.label}", f"accepted={self.accepted}",
                f"verdict={self.verdict}"]
        if self.choice:
            bits.append(f"choice={self.choice}")
        if self.numbers:
            bits.append("、".join(f"{k}{v}" for k, v in self.numbers.items()))
        if self.unknown:
            bits.append("没认识的字段：" + "，".join(self.unknown) + "（补进 outcome.py 的标签表）")
        return "[outcome] " + "｜".join(bits)
