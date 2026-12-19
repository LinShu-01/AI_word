"""Contacts.list —— 左栏会话列表（微信桌面版那块）。

规则（跟微信一致）：
- 最后一条消息决定预览与时间；图片显示成 `[图片]`。
- **不在当前会话时来对方消息 → 红点 +1**；打开该会话 → 清零。
- 自己发的消息不产生红点。
- 系统行（回执/分隔条）不改列表——它不是"某人跟你说了话"。
"""
from __future__ import annotations

import time
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

from brain.transport import protocol

from .conversation import Conversation

PREVIEW_LIMIT = 24


class ConversationList:
    def __init__(self, log: Callable[..., None] = print,
                 clock: Optional[Callable[[], float]] = None, active: str = ""):
        self._log = log
        self._clock = clock or time.time
        self._items: Dict[str, Conversation] = {}
        self._active = active

    @property
    def active(self) -> str:
        return self._active

    def conversations(self) -> List[Conversation]:
        return sorted(self._items.values(), key=lambda c: (-c.last_ts, c.name or c.npc_id))

    def sync_known(self, items: List[Dict[str, Any]]) -> Dict[str, int]:
        """并上游戏里认识的人。**只增不改时间、绝不删**。

        为什么不删：`GetUnit(id)` 对死者返回 null、世界没加载时整份采集是空的，把这些当成
        "通讯录清空"会把唯一还能证明"他是我道侣"的快照抹掉（参考项目实机结论）。
        换存档的 id 复用**不走这里的删除**——由 `clear()` 在确认换档时整表作废。
        """
        added = updated = skipped = 0
        for it in items or []:
            if not isinstance(it, dict):
                skipped += 1
                continue
            nid = str(it.get("id", "") or "").strip()
            if not nid:
                skipped += 1
                continue
            conv = self.touch(nid)
            name = str(it.get("name", "") or "").strip()
            rel = str(it.get("relation", "") or "").strip()
            dead = bool(it.get("is_dead", 0))
            changed = (bool(name and name != conv.name) or bool(rel and rel != conv.relation)
                       or dead != conv.is_dead)
            if not conv.known:
                added += 1
            elif changed:
                updated += 1
            conv.known = True
            if name:
                conv.name = name
            if rel:
                conv.relation = rel
            conv.is_dead = dead   # 每次扫描都对齐（死者可能复活/活者可能亡故）
        if skipped:
            self._log(f"[contacts] npc_list 有 {skipped} 条没有 id/不是对象 → 丢弃（其余照常并上）")
        return {"added": added, "updated": updated, "total": len(self._items)}

    def known_rows(self) -> List[Dict[str, Any]]:
        """下发给双手的左列身份（顺序 = conversations 的顺序）。is_dead 让 UI 灰头像/单向发送。"""
        return [{"id": c.npc_id, "name": c.name, "relation": c.relation,
                 "is_dead": 1 if c.is_dead else 0}
                for c in self.conversations()]

    def is_dead(self, npc_id: str) -> bool:
        """这位在游戏里是否已故（供单向发送判定：死者只留言、不触发 NPC 回话）。"""
        c = self._items.get(str(npc_id or "").strip())
        return bool(c and c.is_dead)

    def unread_total(self) -> int:
        return sum(c.unread for c in self._items.values())

    def touch(self, npc_id: str) -> Conversation:
        c = self._items.get(npc_id)
        if c is None:
            c = Conversation(npc_id=npc_id)
            self._items[npc_id] = c
        return c

    def ingest(self, frame: Dict[str, Any], blocks: Optional[List[Any]] = None) -> Optional[Conversation]:
        """上屏的一帧顺带更新左栏。

        预览取自**渲染出来的 Block**，不是自己解析帧：否则 Contacts 就得认识每种消息的字段，
        加一种卡片要改两个地方（旧项目的老毛病）。`blocks` 缺省时只更新排序，不改预览。
        """
        side = protocol.sender_side(frame)
        npc_id = str(frame.get("npc_id", "") or "").strip()
        if side == protocol.SIDE_SYSTEM:
            return None
        if not npc_id:
            self._log("[contacts] 帧没有 npc_id → 无法归入会话，已留痕")
            return None

        conv = self.touch(npc_id)
        conv.last_ts = self._clock()
        preview = preview_from_blocks(blocks or [])
        if preview:
            conv.preview = preview
        else:
            self._log(f"[contacts] {npc_id} 的一帧没渲染出可预览内容 → 保留旧预览（未读仍计）")
        if side == protocol.SIDE_NPC and npc_id != self._active:
            conv.bump_unread()
        return conv

    def open(self, npc_id: str) -> Conversation:
        """点开会话：设为当前 + 清红点（微信行为）。"""
        self._active = npc_id
        conv = self.touch(npc_id)
        conv.read()
        return conv

    def close(self) -> None:
        self._active = ""

    def restore(self, rows: List[Dict[str, Any]]) -> int:
        """重进存档：把库里有聊天记录的人先摆回左列（known=False，扫描到才标"在游戏里"）。
        微信重开不用等好友上线才有会话。"""
        n = 0
        for r in rows or []:
            if not isinstance(r, dict):
                continue
            nid = str(r.get("npc_id", "") or "").strip()
            if not nid:
                continue
            c = self.touch(nid)
            c.name = str(r.get("name") or "").strip() or nid
            c.relation = str(r.get("relation") or "").strip()
            c.last_ts = float(r.get("last_ts") or 0.0)
            n += 1
        return n

    def clear(self) -> int:
        """换存档：整张表作废（返回清掉的条数）。id 复用带来的串档风险由调用方
        在**确认换档**（新旧 world 都非空且不同）时才触发，见 view.session。"""
        n = len(self._items)
        self._items.clear()
        self._active = ""
        return n

    def rows(self) -> List[Dict[str, Any]]:
        return [{"name": c.name, "preview": c.preview, "time": self._stamp(c.last_ts),
                 "unread": c.unread, "npc_id": c.npc_id, "relation": c.relation,
                 "known": c.known} for c in self.conversations()]

    def render_text(self) -> str:
        lines = []
        for r in self.rows():
            mark = f"({r['unread']})" if r["unread"] else "    "
            star = "*" if r["npc_id"] == self._active else " "
            lines.append(f"{star} {mark} {r['time']:>5}  {r['name']}：{r['preview']}")
        return "\n".join(lines) if lines else "（还没有会话）"

    def _stamp(self, ts: float) -> str:
        """时间标签跟注入的时钟比"是不是今天"，否则测试里的假时钟会永远显示成旧日期。"""
        if not ts:
            return ""
        d = datetime.fromtimestamp(ts)
        today = datetime.fromtimestamp(self._clock()).date()
        return d.strftime("%H:%M") if d.date() == today else d.strftime("%m-%d")


def preview_from_blocks(blocks: List[Any]) -> str:
    """从渲染块里挑一句预览。附件/卡片优先于配文（左栏要点出"这条有东西"）。

    公开给 `brain.view.session` 用：下发给双手的 summary 与左栏预览必须是同一套算法。
    """
    for b in blocks:
        if b.role == "media":
            n = len(b.items)
            return f"[图片×{n}]" if n > 1 else "[图片]"
        if b.role == "card":
            return f"[{b.text}]" if b.text else "[卡片]"
    for b in blocks:
        if b.role == "bubble" and b.text:
            return _cut(b.text)
    return ""


def _cut(text: str) -> str:
    text = text.strip().replace("\n", " ")
    return text if len(text) <= PREVIEW_LIMIT else text[:PREVIEW_LIMIT] + "…"
