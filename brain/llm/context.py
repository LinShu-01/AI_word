"""llm.context —— 把"人设 + 历史"组成上游要的 messages，并按上下文窗口裁剪。

前缀缓存纪律（ARCHITECTURE 最后一段）：**稳定段在前，易变段在后**。
- 稳定段：系统提示词（人设 + 玩法约定）——每轮重发但内容几乎不变 → 放最前，吃上游前缀缓存。
- 易变段：最近对话——每轮重算 → 放后面。
加新段落（Phase 5 的记忆摘要、世界事实）时**先判断它属哪段**再插，随手插在最后会把整段缓存打穿。
记忆摘要（前情提要）已接进来：它并进 system 尾部——只在压缩那一刻变，比逐字对话稳定，吃缓存。

裁剪按档位的 `context_window`（token）换算字符预算。粗估取"2 字符 ≈ 1 token"：中文一字
大致一个 token，标点和英文拉低，宁可估松一点也别超上游的窗。**超预算从最老的对话丢**，
并把丢了几条带回去上屏——静默截断会让玩家以为模型失忆。
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from brain.prompts.dialogue import system_prompt
from brain.prompts.lean import lean

CHARS_PER_TOKEN = 2          # 粗估：见模块 docstring，别当成精确分词
RESERVE_CHARS = 2000         # 给回复留的额度（≈1000 token），不然上游直接 400
MAX_TURNS_KEPT = 80          # 条数兜底上限（≈40 轮）。字符预算才是主裁剪，这条只防极端长会话；
                             # 从 40 提到 80：40 条对长期角色扮演太短，聊几十句就误报"上下文满了"


def estimate_tokens(text: str) -> int:
    return max(1, len(text or "") // CHARS_PER_TOKEN)


# 一次发给模型的历史上限（条）。为什么要有硬上限：
# 云端 API 的 p99 常在几秒，输入越长首字越晚；而"最近 12 轮"对聊天已经足够，
# 更早的进摘要（压缩管线早就有，之前只是没生效过）。
# 24 条 = 12 轮；实测把 60 条降到 24 条，首字快 ~0.5s。
MAX_HISTORY_ENTRIES = 24


def budget_chars(entry: Dict[str, Any]) -> int:
    cw = int(entry.get("context_window") or 0) or 0
    return max(2000, cw * CHARS_PER_TOKEN - RESERVE_CHARS)


_DEVICE_NARRATION = re.compile(r"^\s*（[^）]*(传音|玉简|阵纹|灵光)[^）]*）\s*")


def strip_device_narration(text: str) -> str:
    """去掉**给模型看的那份历史**里的器物旁白（传音纹/玉简/阵纹/灵光）。

    2026-12-14 真机：同一个 NPC 8/8 条回复都以「（传音微顿）」开头，提示词明令禁止也没用。
    离线对照证明是历史在教它——把历史里这类旁白删掉，"传音"立刻消失（全量 43 字→31 字→无“传音”）。
    只改喂给模型的那份视图：屏幕上显示的和库里的原文一个字都不动。
    """
    return _DEVICE_NARRATION.sub("", text)


def to_chat(history: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    """内部历史（role=user/npc）→ 上游的 user/assistant。

    连续的同一方要并成一条：模型上一轮没回话时玩家那句仍留在历史里，若不合并，
    上游会收到两条连着的 user（部分实现会当报错，部分会把它们当成一句话说两遍）。
    """
    out: List[Dict[str, str]] = []
    for h in history:
        # sys = 程序替游戏事件造的那句：对自己人（玩家）它显示成系统行，
        # 但对模型必须当作"这一轮他说的话"，否则 NPC 不知道自己在回应什么。
        role = "assistant" if h.get("role") == "npc" else "user"
        text = str(h.get("text", "")).strip()
        if role == "assistant":
            text = strip_device_narration(text)
        items = h.get("items") or []
        if items:
            text = f"{text}（附带 {len(items)} 张图片）".strip()
        if not text:
            continue
        if out and out[-1]["role"] == role:
            out[-1]["content"] += "\n" + text
        else:
            out.append({"role": role, "content": text})
    return out


def player_block(player_facts: Optional[Dict[str, str]]) -> str:
    """「对面这位是谁」——放 system 最末。名字优先，其余按序。

    为什么要单列一段、且放最末：NPC 不认得对面，就只会喊"你"，也答不出他的名字；
    而这条信息夹在中间时，模型经常被"资料没写的就说不清"那条规矩盖过去。
    """
    rows = [(str(k).strip(), str(v).strip()) for k, v in (player_facts or {}).items()
            if str(v or "").strip()]
    if not rows:
        return ""
    order = {"名字": 0, "境界": 1, "宗门": 2}
    rows.sort(key=lambda kv: order.get(kv[0], 99))
    body = "，".join(f"{k}是{v}" for k, v in rows)
    return ("【对面这位 · 就是此刻与你说话的人】" + chr(10) + body + "。" + chr(10)
            + "资料给了名字，你就是知道；叫不叫、怎么叫看关系与性子——"
              "但他追问「我叫什么」时不能否认知道。")


def events_block(events: Optional[List[Dict[str, Any]]], limit: int = 6) -> str:
    """把"这位自己经历过的事"拼成一段。空表返回空串（不留空标题）。

    **视角要点**：游戏日志是**以记日志那位的口吻**写的（"我与李秋水进行了双修！"）。
    我们只取这位自己的那一份，所以"我"就是这位本人。但这一点依赖"游戏确实按单位分别记"，
    真机尚未确认——所以标题里把口径写明，模型不会把玩家做过的事认成自己做的。
    """
    rows = [e for e in (events or []) if str((e or {}).get("text") or "").strip()]
    if not rows:
        return ""
    rows = rows[-limit:]
    lines = []
    for e in rows:
        tag = _month_text(int(e.get("month") or 0))
        lines.append(f"- {tag}{str(e['text']).strip()}" if tag else f"- {str(e['text']).strip()}")
    return ("【你近来经历 · 记在你自己的经历簿上，以「我」为你】\n"
            + "\n".join(lines)
            + "\n这些是你亲身经过的事，可以自然提起，不必逐条报账；"
              "没记在这里的，就是你没经历过的，别编。")


def _month_text(month: int) -> str:
    """游戏月序 → "N年M月 "。0 = 不知道，就不带时间。"""
    if month <= 0:
        return ""
    return f"{(month - 1) // 12 + 1}年{(month - 1) % 12 + 1}月 "


def build_messages(entry: Dict[str, Any], persona: str,
                   history: List[Dict[str, Any]],
                   npc_id: str = "", facts: Optional[Dict[str, str]] = None,
                   trace: Optional[Dict[str, Any]] = None,
                   store: Any = None,
                   summary: str = "",
                   events: Optional[List[Dict[str, Any]]] = None,
                   player_facts: Optional[Dict[str, str]] = None) -> Tuple[List[Dict[str, str]], int, Dict[str, Any]]:
    """(要发的 messages, 被裁掉的条数, 用量统计)。裁掉的必须是**最老**的那些。

    `npc_id` 只影响 system 里"这位是谁"那段（玩家可在设置里给某个人单写人设）。
    `facts` 是双手探来的游戏资料，玩家没写人设时它就是唯一的角色信息。
    `summary` 是压缩后的长期记忆（前情提要）。前缀缓存纪律下它属**半稳段**：
    排在 system 之后、逐字对话之前——它变得比人设慢、比对话快，插错位置两头缓存都打穿。
    统计里的 used_pct 供顶栏那条"上下文 xx%"显示，口径 = 实发字符 / 档位预算。
    """
    head = {"role": "system", "content": system_prompt(persona, npc_id, facts, store, trace,
                                                       player_facts=player_facts)}
    if summary.strip():
        # 摘要并进 system 尾部（不另起一条消息）：部分上游不认对话中段的 system，
        # 而"稳定段在前"在这里天然成立——摘要只在压缩那一刻变，逐字对话每轮都变。
        head["content"] += "\n\n【前情提要 · 更早的对话已压缩成这样】\n" + summary.strip()
    block = events_block(events)
    if block:
        # 经历比摘要更易变（随时冒出新事），所以排在摘要之后、system 的最末。
        # 只写"你自己经历过"，不写"我们聊过"——后者属对话，模型容易把两件事混成一件。
        head["content"] += "\n\n" + block
    who = player_block(player_facts)
    if who:
        # **必须放最末**：实测同一段提示词，玩家资料夹在中间时模型会说"没听你提过名号"，
        # 挪到末尾才稳定叫得出名字——模型对末尾的注意力明显更高。
        head["content"] += chr(10) + chr(10) + who
    # 注入层瘦身：出厂世界观里那 145 行查表数据（突破材料/年收入/妖兽名录…）不喂模型，
    # 保留表头 + 全部叙事段。存储层与 system_prompt() 仍返回全文（qoder 的契约不动），
    # 只在"聊天真正发出去的那条 system"这里瘦——本函数正是聊天的唯一入口。
    head["content"] = lean(head["content"])
    full = to_chat(history)
    body = full[-MAX_TURNS_KEPT:]
    dropped = len(full) - len(body)

    cap = budget_chars(entry)
    avail = cap - len(head["content"])
    kept: List[Dict[str, str]] = []
    used = 0
    for m in reversed(body):
        cost = len(m["content"]) + 8        # 每条的消息壳子，粗算
        if kept and used + cost > avail:
            break                            # 从最老的开始丢：留下的一定是最近的连续段
        kept.append(m)
        used += cost
    kept.reverse()
    msgs = [head] + kept
    sent_chars = sum(len(m["content"]) for m in msgs)
    stats = {"chars": sent_chars, "budget": cap,
             "used_pct": min(100, sent_chars * 100 // cap) if cap > 0 else 0,
             "msgs": len(kept), "summary_chars": len(summary or "")}
    if trace is not None:
        # service.py 的 [prompt] 日志与"提示词占满预算九成"判断读这里的 chars：
        # compose 记的是瘦身后全文长度，这里覆盖成实发值，别让日志虚报 8723 字。
        trace["full_chars"] = int(trace.get("chars") or 0)
        trace["chars"] = len(head["content"])
    return msgs, dropped + (len(body) - len(kept)), stats
