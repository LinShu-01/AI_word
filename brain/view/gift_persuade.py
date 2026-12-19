"""view.gift_persuade —— 赠礼被婉拒后，玩家"再用话劝一次"的再判定。

为什么要有这一块（2026-12-18 真机）：被婉拒后玩家只回了一句「嗯，好的」（应声，不是劝），
上一版把"要不要改口"整个交给模型在回话末尾写 [收下]/[婉拒]——模型把应声也当成劝，
一句「你执意如此，我便不推了」就把丹收下了。

用户定的规矩：
  1. 只有**真的在劝**（讲理由、摆好处、表心意）才重新判一次；寒暄、应声、聊别的 → 不动那张卡；
  2. 结果是**概率**，不是模型一句话定死；综合因素：关系、平日态度、这份礼的分量；
  3. 玩家的话说到点子上（正缺它突破 / 受伤要它 / 情分上正需要）→ 概率升高。

分工：
  · "听懂这句话"——一次安静的判官调用（中性 system、只回一行 `在劝|说服力|理由`），
    由 `judge_messages` / `parse_judge` 定形。看不懂就按"没在劝"（宁可不改口，不误收）；
  · "综合因素 + 掷骰"——留在程序里（`base_chance` / `accept_chance`），纯函数、可测、日志可查。
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

JUDGE_SYSTEM = (
    "你是一场对话的旁观判官。只做一件事：判断玩家在被婉拒之后说的那句话，"
    "是不是在劝对方收下这份礼、说得有多在理。只输出一行结果，不扮演角色、不复述、不解释。"
)

# 一句话里"讲到对方真正的处境/需要"才给高分；没在劝一律 0。
_POWER_GUIDE = (
    "- 说服力：0~100 的整数。只说了“你收下吧 / 拿着吧”这种请求、没给理由 → 10~30；"
    "讲了一份说得通的心意或好处（我特意为你寻的、留着有备无患）→ 40~65；"
    "说中了对方真正的处境或需要（正卡在瓶颈缺它冲关、带着伤正用得上、情分上正缺这一份）→ 70~100；"
    "没在劝就写 0。"
)


def _gift_line(gifts: Any) -> str:
    rows = []
    for g in gifts if isinstance(gifts, list) else []:
        if not isinstance(g, dict):
            continue
        name = str(g.get("item_name") or g.get("name") or "").strip()
        if not name:
            continue
        try:
            n = max(1, int(g.get("count", 1)))
        except (TypeError, ValueError):
            n = 1
        gd = g.get("grade")
        rows.append(f"{name}×{n}" + (f"（品阶 {gd}）" if isinstance(gd, (int, float)) and not isinstance(gd, bool) else ""))
    return "、".join(rows)


def judge_messages(persona: str, facts: Dict[str, str], gifts: Any, text: str,
                   last_npc: str = "") -> List[Dict[str, str]]:
    """给判官的两条消息（system + user）。与 NPC 人设无关：用的是中性 system。"""
    fac = "；".join(f"{k}：{v}" for k, v in (facts or {}).items() if str(v or "").strip())
    body = ["【对方是谁】" + str(persona or "某位修士"), "【她的资料】" + (fac or "（无）"),
            "【这份礼】" + (_gift_line(gifts) or "（没说是什么）")]
    if str(last_npc or "").strip():
        body.append("【刚才婉拒她时，她说】「" + str(last_npc).strip()[:200] + "」")
    body.append("【被婉拒后，玩家说】「" + str(text or "").strip()[:400] + "」")
    body.append("")
    body.append("只输出一行，三栏用 | 隔开：在劝|说服力|理由")
    body.append("- 在劝：1 = 这句话是在劝对方收下（讲理由、摆好处、表心意、请求）；"
                "0 = 不是（只是应一声、道谢、聊别的、作罢）")
    body.append(_POWER_GUIDE)
    body.append("- 理由：不超过 20 个字，说你凭哪一点判这个分")
    body.append("例：1|72|点中她卡在瓶颈正缺固本丹药")
    return [{"role": "system", "content": JUDGE_SYSTEM},
            {"role": "user", "content": "\n".join(body)}]


_ONE_LINE = re.compile(r"([01])\s*[|｜]\s*(\d{1,3})\s*(?:[|｜]\s*(.*))?")


def parse_judge(raw: str) -> Optional[Dict[str, Any]]:
    """一行 `在劝|说服力|理由` → {"persuading", "power", "why"}；看不懂 → None。

    看不懂按"没在劝"处理（调用方见 None 即当普通聊天）——宁可这次不收，
    也不能因为判官回了一句废话就把礼收下了。
    """
    for line in str(raw or "").splitlines():
        m = _ONE_LINE.search(line)
        if not m:
            continue
        persuading = m.group(1) == "1"
        try:
            power = int(m.group(2))
        except (TypeError, ValueError):
            power = 0
        power = 0 if not persuading else max(0, min(100, power))
        return {"persuading": persuading, "power": power,
                "why": (m.group(3) or "").strip()[:40]}
    return None


# ---- 综合因素 → 概率 ----

# 关系 → 底子加减。子串匹配（"上官惜雪（与玩家是道侣）" 这种整串进来也能认）。
_REL = (
    ("道侣", 0.15), ("夫妻", 0.15), ("夫君", 0.15), ("娘子", 0.15),
    ("师傅", 0.08), ("师父", 0.08), ("徒弟", 0.08),
    ("义父", 0.08), ("义母", 0.08), ("亲", 0.06), ("结义", 0.08), ("好友", 0.06),
    ("仇", -0.20),
)
# 平日态度（NpcFacts.Attitude 的五档）
_ATT = {"亲近": 0.10, "友善": 0.05, "泛泛": 0.0, "冷淡": -0.05, "仇视": -0.15}


def _top_grade(gifts: Any) -> Optional[int]:
    gs = []
    for g in gifts if isinstance(gifts, list) else []:
        if isinstance(g, dict) and isinstance(g.get("grade"), (int, float)) and not isinstance(g.get("grade"), bool):
            gs.append(int(g["grade"]))
    return max(gs) if gs else None


def base_chance(relation: str, attitude: str, gifts: Any) -> Tuple[float, str]:
    """「被劝动」的底子 = 关系 + 平日态度 + 这份礼的分量。返回 (0~0.6, 来由)。

    只做小幅加减：真正决定成不成的是那一席话（说服力），底子只回答
    "同样一番话，对道侣开口比对仇人开口管不管用"。
    """
    p = 0.08
    bits = []
    rel = str(relation or "")
    for kw, d in _REL:
        if kw in rel:
            p += d
            bits.append(f"{kw}{d:+.2f}")
            break
    att = str(attitude or "").strip()
    if att in _ATT:
        p += _ATT[att]
        bits.append(f"{att}{_ATT[att]:+.2f}")
    g = _top_grade(gifts)
    if g is not None:
        # 越贵重越"受之有愧"（真机：她嫌六品筑基丹太贵不肯要，怕折了你的福气）。
        d = round((3 - g) * 0.02, 2)
        if d:
            p += d
            bits.append(f"品阶{g}{d:+.2f}")
    p = max(0.0, min(0.6, p))
    return p, "，".join(bits)


def accept_chance(base: float, power: int) -> float:
    """综合概率 = 底子 + (1−底子) × 说服力 × 0.9；封顶 0.90（再动心也不到十成）。"""
    try:
        pw = int(power)
    except (TypeError, ValueError):
        pw = 0
    pw = max(0, min(100, pw))
    p = base + (1.0 - base) * (pw / 100.0) * 0.9
    return max(0.02, min(0.90, p))
