"""llm.service —— 把 registry + context + client 串成 agent 要的引擎。

`DialogueAgent` 只认一件事：`reply(persona, history) -> Reply`。
所以"没配模型"和"上游炸了"在这里就变成可读的一句话，agent 与 hub 不必知道模型存在过。
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

from .base import Reply
from .client import OpenAICompatClient
from .context import MAX_HISTORY_ENTRIES, budget_chars, build_messages


class LLMService:
    def __init__(self, registry, log: Callable[..., None] = print, client: Any = None,
                 prompts: Any = None):
        self._models = registry
        self._log = log
        self._client = client if client is not None else OpenAICompatClient(log=log)
        # 传了才用：设置页注入自定义 store 时，聊天拼装必须看同一份，否则改完还是不生效。
        self._prompts = prompts

    def reply(self, persona: str, history: List[Dict[str, Any]], npc_id: str = "",
              facts: Optional[Dict[str, str]] = None,
              on_delta: Optional[Callable[[str], None]] = None,
              summary: str = "", covered: int = 0,
              events: Optional[List[Dict[str, Any]]] = None,
              player_facts: Optional[Dict[str, str]] = None) -> Reply:
        entry = self._models.active()
        if entry is None:
            self._log("[llm] 没有可用档位 → 回可见提示，不假装成功")
            return Reply(error="还没有可用的模型档位（去「模型管理」加一个）")
        ok, why = self._models.ready(entry)
        if not ok:
            self._log(f"[llm] 档位 {entry.get('id')} 未就绪：{why}")
            return Reply(error=why, model=str(entry.get("label", "")))

        trace: Dict[str, Any] = {}
        # 摘要覆盖的前 covered 条不再重发（2026-12-16）：`covered` 一路传到这里却从没被用过，
        # 于是"记忆压缩"只是往 system 里多塞一段摘要，历史反而一段没少——压了等于没压。
        # 库里原文不动（面板翻记录仍读全量），这里只决定"这一轮喂给模型多少"。
        # 先按"摘要水位"切掉已被覆盖的旧话，**再**套条数上限。
        # 反过来是错的（12-18 21:35 真机）：82 条长历史先被截成最近 24 条，
        # 再按 covered=69 去切 → 整段切空，模型只收到 system、连玩家这一句都没收到，
        # 于是赠礼答成了前情提要里的旧话题（"对方婉拒了这份礼"，话却对不上）。
        if covered and covered > 0:
            # 水位可能比内存历史还长（换档/重建的边界）：夹到"至少留下这一轮那句"。
            cut = min(int(covered), max(0, len(history) - 1))
            history = list(history)[cut:]
        else:
            history = list(history)
        pre_dropped = 0
        if len(history) > MAX_HISTORY_ENTRIES:
            pre_dropped = len(history) - MAX_HISTORY_ENTRIES
            history = history[-MAX_HISTORY_ENTRIES:]
        messages, dropped, stats = build_messages(entry, persona, history, npc_id, facts, trace,
                                                  store=self._prompts, summary=summary,
                                                  events=events, player_facts=player_facts)
        dropped += pre_dropped   # 自己那道上限丢的也要算进去，否则界面会说"没裁过"
        # 玩家改完提示词最想知道的就是"这次到底带没带上"，静默拼装等于让他猜。
        self._log(f"[prompt] 「{persona}」人设来源={trace.get('persona_src', '?')}"
                  f"（游戏资料 {trace.get('facts', 0)} 项）｜system {trace.get('chars', 0)} 字")
        self._log(f"[llm] {entry.get('label')} 发 {len(messages)} 段"
                  + (f"，裁掉 {dropped} 条旧对话" if dropped else ""))
        out = self._client.chat(entry, messages, self._models.key_for(entry["id"]),
                                on_delta=on_delta)
        out.model = str(entry.get("label", ""))
        out.usage_pct = int(stats.get("used_pct", -1))
        out.sent_msgs = int(stats.get("msgs", 0))
        # 结构化记录"裁了几条"给 hub 判断要不要自动折摘要。别再从 note 文案反推——
        # 文案是给玩家看的、会改；这个字段才是稳定的内部信号（见 llm.base.Reply）。
        out.truncated = int(dropped)
        if out.ok and dropped:
            # 旧话并没丢：下一句开口前 hub 会把它折进摘要。文案要说人话，别再吓唬
            # 玩家"上下文满了"——顶栏用量版本里那句话是撒谎（实测 1% 也报过）。
            out.note = "较早的话已收进记忆，最近的都带上了"
        # system 自己就把这一档的窗口吃光了：对话每句都会被裁掉，模型等于在跟陌生人聊天。
        # 这种配错要说破，静默降级只会让玩家以为模型笨。
        used, cap = int(trace.get("chars") or 0), budget_chars(entry)
        if out.ok and cap > 0 and used * 10 >= cap * 9:
            self._log(f"[prompt] 提示词 {used} 字 ≥ 这一档预算 {cap} 字的九成 → 对话会被挤光")
            out.note = ((out.note + "；") if out.note else "") + \
                f"提示词占了 {used} 字，这一档只够留给对话 {max(0, cap - used)} 字" \
                "——换更大上下文窗口的档位，或精简那段设定"
        return out
