"""llm.compressor —— 把旧对话折进滚动摘要（人脑时间衰减模型）。

口径（journal 2026-12-13）：越新的记忆越具体，越旧的自然模糊——
- 最近 KEEP_RECENT 条逐字保留（短时记忆，正在聊的事不能糊）；
- 更早的折进一段摘要（长时记忆，只留主干）；
- 摘要本身再超预算时先压摘要（回忆的回忆会再失真一次，方向不变：细节掉、主干留）。

**只压模型记忆**：落盘原文永不删，这里产出的是"喂给模型的那份"。
失败不假装：模型不可用时回错误文案，界面给可见回执——静默的"压过了"比压不下更坏。
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from brain.llm.base import Reply

KEEP_RECENT = 12           # 逐字保留的最近条数（内部条目，一问一答算两条）
SUMMARY_SOFT_CHARS = 1200  # 摘要超过这个长度就先压摘要（≈600 token）
BATCH_ENTRIES = 60         # 一次请求最多吃这么多条，防超长历史把压缩本身撑爆

_SUMMARY_SYSTEM = (
    "你是对话记录整理器。只做一件事：按用户给的格式要求，把对话压成一段前情提要。"
    "不扮演角色、不续写对话、不加评论、不寒暄。压不下时必须保留主干，不许只写一句就交差。"
)

_INSTRUCTION = (
    "请把下面的对话记录压缩成一段「前情提要」，供之后接着聊时参考。要求：\n"
    "1. 用第三人称称玩家，也用第三人称称那位角色；\n"
    "2. 保留：双方约定、玩家透露过的事实与偏好、关系变化、情绪与冲突、未说完的话题；\n"
    "3. 丢弃：寒暄、重复内容、客套话；\n"
    "4. 只输出提要正文，不要标题、不要解释、不超过 {cap} 字。"
)


def splittable(entries: List[Dict[str, Any]], covered: int = 0) -> List[Dict[str, Any]]:
    """可以被折进摘要的条目（最老那批，不含最近 KEEP_RECENT 条）。"""
    return entries[:-KEEP_RECENT] if len(entries) > KEEP_RECENT else []


def _render(entries: List[Dict[str, Any]]) -> str:
    lines = []
    for e in entries:
        who = "玩家" if e.get("role") == "user" else "我"
        text = str(e.get("text", "")).strip()
        items = e.get("items") or []
        if items:
            text = f"{text}（附 {len(items)} 张图）".strip()
        if text:
            lines.append(f"{who}：{text}")
    return "\n".join(lines)


class Compressor:
    """`client` 缺省时复用聊天引擎那份（同一个上游、同一条日志路径）。"""

    def __init__(self, models: Any, log=print, client: Any = None, engine: Any = None):
        self._models = models
        self._log = log
        self._engine = engine
        self._client = client

    def _client_of(self):
        if self._client is not None:
            return self._client
        eng = getattr(self, "_engine", None)
        if eng is not None and getattr(eng, "_client", None) is not None:
            return eng._client
        from brain.llm.client import OpenAICompatClient
        self._client = OpenAICompatClient(log=self._log)
        return self._client

    def compress(self, agent: Any) -> Tuple[str, int, int, str]:
        """返回 (新摘要, 新水位条数, 本次折叠条数, 错误文案)。错误空串 = 成功。
        新水位 = 摘要已覆盖到的**内存条目数**（agent.covered 直接对齐它）。"""
        entry = self._ready_entry()
        if isinstance(entry, str):
            return "", agent.covered, 0, entry

        hist: List[Dict[str, Any]] = list(agent.history)
        old = splittable(hist)
        fold = old[agent.covered:]
        if not fold:
            return agent.summary, agent.covered, 0, ""

        # 摘要过长先压摘要（细节再糊一层，主干留下）
        base = agent.summary
        if len(base) > SUMMARY_SOFT_CHARS:
            base = self._ask(entry, agent, base, SUMMARY_SOFT_CHARS // 2) or base

        body = _render(fold[:BATCH_ENTRIES])
        merged = (f"已有前情提要：\n{base}\n\n新增对话记录：\n{body}" if base else body)
        out = self._ask(entry, agent, merged, SUMMARY_SOFT_CHARS)
        if out is None:
            return "", agent.covered, 0, "模型没回话，记忆没压成（聊天记录本身不受影响）"
        # 缩水保险（2026-12-14 真机）：上游会把整段记忆压成一句话，一次丢掉几十轮的约定。
        # 旧摘要已经有肉（≥150 字）而新摘要不到它一半 → 判定为"压坏了"，留旧的。
        # 这一段折叠的原文还在库里（原文永不删），只是模型记忆里不再重复一遍。
        if len(base) >= 150 and len(out) < max(80, len(base) // 2):
            self._log(f"[compress] 摘要从 {len(base)} 字缩到 {len(out)} 字 → 判定压坏，保留旧摘要")
            return base, len(old), len(fold), ""
        return out, len(old), len(fold), ""

    def _ready_entry(self) -> Any:
        """档位可用就返回 entry，否则返回一句错误文案（调用方据此早退）。"""
        if self._models is None:
            return "还没有可用的模型档位（去「模型管理」加一个），压不了记忆"
        entry = self._models.active()
        if entry is None:
            return "还没有可用的模型档位（去「模型管理」加一个），压不了记忆"
        ok, why = self._models.ready(entry)
        return why if not ok else entry

    def _ask(self, entry: Dict[str, Any], agent: Any, src: str, cap: int) -> Optional[str]:
        # 摘要器**用自己的 system**，不许借用聊天人设（2026-12-14 真机）：
        # 人设里写着"一到三句""问一句答一句就够"，模型照着人设写摘要，572 字的记忆
        # 被压成一句「李秋水传音道，气息已平…」（29 字），上下文全丢，NPC 开始复读最近两轮。
        msgs = [
            {"role": "system", "content": _SUMMARY_SYSTEM},
            {"role": "user", "content": _INSTRUCTION.format(cap=cap)
             + chr(10) + chr(10) + src},
        ]
        try:
            out: Reply = self._client_of().chat(entry, msgs, self._models.key_for(entry["id"]))
        except Exception as e:
            self._log(f"[compress] 请求炸了：{type(e).__name__}: {e}")
            return None
        if not out.ok:
            self._log(f"[compress] 模型没回话：{out.error}")
            return None
        return out.text.strip()
