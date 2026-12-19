"""view.npc_gift —— NPC 向玩家赠礼（玩家→NPC 那套的反向）。

三种起由（12-19 用户定）：
  1. 他想送——自主，凭他的性子和你们的情分；
  2. 他看玩家眼下的处境/修为用得着（前提是他**知道**——只准拿 system 里已有的资料说事）；
  3. 玩家开口索取——**不一定成**：按身份/关系、平日态度、话说得在不在理掷一次。

分工沿用 gift_persuade 那一套：
  · 模型决定"送什么、送不送"：在回话末尾写 `[赠: 名称×数量]`；能送的东西只有资料里的「随身之物」；
  · 程序管"成不成"：玩家在讨要 → 一次安静的判官（在要|说服力|理由）＋ 综合因素掷骰，
    没中就不算数（标记剥掉、不发帧）。
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Tuple

# 回话里的赠礼标记：`[赠: 六品蓄力丹×1、双桂草×2]`（全角冒号/顿号/逗号都认）
_MARK = re.compile(r"\[\s*赠\s*[:：]\s*([^\]\n]+?)\s*\]")
_ONE = re.compile(r"^\s*(.+?)\s*[×xX*]\s*(\d+)\s*$")


def _split(spec: str) -> List[Dict[str, Any]]:
    """`A×1、B×2` → [{item_name, count}]。数量缺省按 1；空名丢掉。"""
    out: List[Dict[str, Any]] = []
    for part in re.split(r"[、,，;；]+", spec or ""):
        part = part.strip()
        if not part:
            continue
        m = _ONE.match(part)
        name = (m.group(1) if m else part).strip()
        try:
            n = int(m.group(2)) if m else 1
        except (TypeError, ValueError):
            n = 1
        if not name or n <= 0:
            continue
        out.append({"item_name": name, "count": n})
    return out


def parse_mark(text: str) -> Tuple[List[Dict[str, Any]], str]:
    """回话里的 [赠: …] → (要送的明细, 剥掉标记后的正文)。没写标记 → ([], 原文)。"""
    raw = text or ""
    m = _MARK.search(raw)
    if not m:
        return [], raw
    items = _split(m.group(1))
    clean = _MARK.sub("", raw).strip()
    return items, clean


def inventory(bag: Any) -> Dict[str, Dict[str, Any]]:
    """NPC 的「随身之物」结构化表（双手随 npc_list 带来的 bag）→ {名字: 行}。

    bag 的行和玩家送礼明细同形：`{item_name, count, grade, icon}`（图标键走同一套
    PropsIconLoader.KeyOf）。空 = 不知道他有什么（这次不谈赠礼）。
    """
    out: Dict[str, Dict[str, Any]] = {}
    for it in bag if isinstance(bag, list) else []:
        if not isinstance(it, dict):
            continue
        name = str(it.get("item_name") or it.get("name") or "").strip()
        if not name:
            continue
        try:
            n = max(1, int(it.get("count", 1)))
        except (TypeError, ValueError):
            n = 1
        row = out.get(name)
        gr = it.get("grade", 0)
        grade = int(gr) if isinstance(gr, (int, float)) and not isinstance(gr, bool) else 0
        if row is None:
            out[name] = {"item_name": name, "count": n, "grade": grade,
                         "icon": str(it.get("icon") or "")}
        else:
            row["count"] += n
    return out


def inv_line(inv: Dict[str, Dict[str, Any]]) -> str:
    return "、".join(f"{k}×{v.get('count', 0)}" for k, v in inv.items())


def validate(items: List[Dict[str, Any]], inv: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """按随身之物核对：不在的丢掉、要多了按持有量截。返回能执行的那一份（空 = 送不成）。

    出来的明细和玩家送礼那份同形（item_name/count/icon/grade）——卡片画图标走同一套。
    """
    out: List[Dict[str, Any]] = []
    for it in items or []:
        name = str(it.get("item_name") or "").strip()
        row = inv.get(name) if isinstance(inv, dict) else None
        if not row:
            continue
        try:
            n = min(int(row.get("count", 0)), max(1, int(it.get("count", 1))))
        except (TypeError, ValueError):
            n = 1
        if n <= 0:
            continue
        out.append({"item_name": name, "count": n,
                    "icon": row.get("icon", ""), "grade": row.get("grade", 0)})
    return out


# ---- 舞台指示 ----

def offer_note(inv: Dict[str, int]) -> str:
    """不是讨要的普通回合：把「随身之物」摆给他看——想送就送，不想送就不写。"""
    return ("（你随身带着这些可以拿出手的东西：" + inv_line(inv) + "。"
            "若你此刻真心想送他些东西——出于心意，或看他的境界/处境用得着——"
            "就在回话末尾另起一行写 [赠: 名称×数量]（几样用、隔开）；"
            "这一行不是台词，不要念出来。不想送就别写，也别回回都送。）")


def ask_yes_note(why: str, inv: Dict[str, int]) -> str:
    """玩家开口讨要、掷骰掷中了：你舍得给。"""
    return ("（系统结算，不是玩家说的话，别复述也别引用：他刚开口向你讨要东西"
            + ("（" + why + "）" if why else "") + "，论情分、论他的身份，你舍得给。"
            "回话里应下来，并在末尾另起一行写 [赠: 名称×数量]，只能写你身上有的："
            + inv_line(inv) + "；这一行不是台词，不要念出来。）")


def ask_no_note(why: str) -> str:
    """玩家开口讨要、掷骰没中：你不愿给——婉拒，不写标记。"""
    return ("（系统结算，不是玩家说的话，别复述也别引用：他刚开口向你讨要东西"
            + ("（" + why + "）" if why else "") + "，你不愿给——舍不得、情分没到，或不爱被人开口要。"
            "回话里婉拒或推脱，不要写 [赠:…] 这种标记。）")


def looks_like_ask(text: str) -> bool:
    """粗筛：这句话像不像在开口讨要东西（漏了不要紧，只决定要不要多问判官一次）。"""
    t = str(text or "")
    if not t.strip():
        return False
    return bool(re.search(r"(给我|送我|借我|分我|讨|赏|施舍|有没有|能不能给|可否给|匀我|匀点|"
                          r"给点|送点|要点|讨点|借点|求[个点些]|赐)", t))


ASK_SYSTEM = ("你是一场对话的旁观判官。只做一件事：判断玩家这句话是不是在向对方讨要东西"
              "（要丹药、要法宝、借钱借物…），以及他说得有多在理。"
              "只输出一行结果，不扮演角色、不复述、不解释。")

_POWER_GUIDE = (
    "- 说服力：0~100 的整数。随口就要、没给理由 → 10~30；"
    "说得在理（我正缺这味药冲关 / 念着旧日情分 / 是道侣师徒间的照应）→ 40~70；"
    "说中了对方的处境或两人的情分（你腿上还有旧伤正用得上、当年若不是你…）→ 70~100；"
    "没在讨要就写 0。"
)


def ask_messages(persona: str, facts: Dict[str, str], text: str) -> List[Dict[str, str]]:
    """判官的两条消息（system + user）：只用中性 system，不进 NPC 人设历史。"""
    fac = "；".join(f"{k}：{v}" for k, v in (facts or {}).items()
                   if str(v or "").strip() and k != "随身之物")
    body = ["【对方是谁】" + str(persona or "某位修士"), "【他的资料】" + (fac or "（无）"),
            "【玩家说】「" + str(text or "").strip()[:400] + "」", "",
            "只输出一行，三栏用 | 隔开：在要|说服力|理由",
            "- 在要：1 = 这句话是在开口讨要东西；0 = 不是（闲聊、问价、道谢、谈别的）",
            _POWER_GUIDE,
            "- 理由：不超过 20 个字，说你凭哪一点判这个分",
            "例：1|45|开了口讨丹药，说是冲阶要用"]
    return [{"role": "system", "content": ASK_SYSTEM},
            {"role": "user", "content": "\n".join(body)}]
