"""storage.chat_store —— 聊天记录的落盘（每存档一个 SQLite 库）。

为什么 SQLite 不 JSONL：分页翻记录、压缩水位、会话状态都是查询形状；JSONL 想翻更早
就得全量读进来，且追加与改状态要重写整文件，随聊天记录线性变慢。
每存档一个库文件：按存档隔离是硬口径（unitID 换档即失效），分库让"这档的记录"
在文件系统层面就成立，删档/搬家/排障都是删一个文件的事。

**原文永不删**：压缩只推进 sessions.covered_seq（模型侧的水位），微信式翻阅吃的还是全量。
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import settings

SCHEMA_VERSION = 1

_DDL = """
CREATE TABLE IF NOT EXISTS messages (
  seq        INTEGER PRIMARY KEY AUTOINCREMENT,
  npc_id     TEXT NOT NULL,
  role       TEXT NOT NULL,
  text       TEXT NOT NULL,
  items_json TEXT NOT NULL DEFAULT '',
  gift_json  TEXT NOT NULL DEFAULT '',
  ts         REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_msg ON messages(npc_id, seq);
CREATE TABLE IF NOT EXISTS sessions (
  npc_id      TEXT PRIMARY KEY,
  name        TEXT NOT NULL DEFAULT '',
  relation    TEXT NOT NULL DEFAULT '',
  summary     TEXT NOT NULL DEFAULT '',
  covered_seq INTEGER NOT NULL DEFAULT 0,
  last_ts     REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT NOT NULL);
-- 经历：游戏日志里"这位自己经历过的事"。**刻意与 messages 分表**——
-- 塞进 messages 会在翻记录时被当聊天气泡画出来，而它根本不是谁说的话。
-- sig 是内容指纹：探针每轮可能重复上报同几条，靠唯一索引去重，不靠调用方自觉。
CREATE TABLE IF NOT EXISTS events (
  ev_id  INTEGER PRIMARY KEY AUTOINCREMENT,
  npc_id TEXT NOT NULL,
  month  INTEGER NOT NULL DEFAULT 0,
  text   TEXT NOT NULL,
  sig    TEXT NOT NULL,
  ts     REAL NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_ev ON events(npc_id, sig);
"""

DDL_PRAGMA = "PRAGMA journal_mode=WAL"


def _sig(month: int, text: str) -> str:
    """内容指纹。同日同文算同一条——同一个月里同样一句话，重复报上来就是同一条事。"""
    return hashlib.sha1(f"{int(month)}|{text}".encode("utf-8")).hexdigest()[:16]


def safe_world(world: str) -> str:
    """存档身份 → 文件名。只洗掉路径非法字符，不拒绝：world 是游戏给的数字串，
    真出现怪形状宁可留痕地替换，也别让一次采集失败把聊天记录能力整个弄没。"""
    s = re.sub(r"[^0-9A-Za-z._-]", "_", (world or "").strip())
    return (s or "unknown")[:64]


class ChatStore:
    """一个存档的聊天库。`root` 只为测试注入，默认每次现取生效目录（改路径下一句就换）。"""

    def __init__(self, world: str, log=print, root: Optional[Path] = None):
        self.world = (world or "").strip()
        self._log = log
        base = Path(root) if root is not None else settings.chat_dir()
        self.path = base / f"{safe_world(self.world)}.db"
        self._lock = threading.Lock()
        self._conn: Optional[sqlite3.Connection] = None
        # 未固化计数：本局聊了多少句还没随存档落定。存档 commit 归零、读档 rollback 归零。
        self._pending = 0
        self._open()

    # ---- 连接 ----

    def _open(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.execute(DDL_PRAGMA)
        self._conn.executescript(_DDL)
        # 12-19 赠礼也要进历史：老库（DDL 里没这一列）补一列 gift_json —— 只加不改，旧行默认空串。
        try:
            cols = [r[1] for r in self._conn.execute("PRAGMA table_info(messages)").fetchall()]
            if "gift_json" not in cols:
                self._conn.execute("ALTER TABLE messages ADD COLUMN gift_json TEXT NOT NULL DEFAULT ''")
                self._conn.commit()
        except sqlite3.Error as e:
            self._log(f"[chat] gift_json 列迁移失败（历史里的礼卡回放会缺）：{e}")
        got = self._conn.execute("SELECT v FROM meta WHERE k='version'").fetchone()
        if got is None:
            self._conn.execute("INSERT INTO meta(k,v) VALUES('version',?)",
                               (str(SCHEMA_VERSION),))
        self._conn.commit()

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                try:
                    # 没随存档固化的一律丢弃（进程退出/换档都走这里）。
                    self._conn.rollback()
                except sqlite3.Error:
                    pass
                try:
                    self._conn.close()
                except sqlite3.Error:
                    pass
                self._conn = None
                self._pending = 0

    # ---- 存档语义：固化 / 丢弃 ----

    def checkpoint(self) -> int:
        """游戏存档触发：把本局所有未固化写入落定。返回这次固化的条数。

        事务从本档第一条写入就开着（sqlite3 默认 deferred），同一连接读得到草稿，
        别的连接/进程看不到——这正是"没存档就退出等于没发生"的落点。commit 之后
        草稿成为正式历史，换档/重启/读档都能从库里取回。
        """
        with self._lock:
            if self._conn is None:
                return 0
            n = self._pending
            self._conn.commit()
            self._pending = 0
            return n

    def discard(self) -> int:
        """读档/进世界触发：丢弃未固化草稿，库回到上一次存档的样子。返回丢弃条数。"""
        with self._lock:
            if self._conn is None:
                return 0
            n = self._pending
            self._conn.rollback()
            self._pending = 0
            return n

    # ---- 写 ----

    def append_message(self, npc_id: str, role: str, text: str,
                       items: Optional[List[Dict[str, Any]]] = None,
                       ts: Optional[float] = None,
                       gift: Optional[Dict[str, Any]] = None) -> int:
        payload = json.dumps(items, ensure_ascii=False) if items else ""
        gpayload = json.dumps(gift, ensure_ascii=False) if gift else ""
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO messages(npc_id,role,text,items_json,gift_json,ts) VALUES(?,?,?,?,?,?)",
                (npc_id, role, text or "", payload, gpayload,
                 ts if ts is not None else time.time()))
            self._conn.execute(
                "UPDATE sessions SET last_ts=? WHERE npc_id=?",
                (ts if ts is not None else time.time(), npc_id))
            self._pending += 1
            return int(cur.lastrowid)

    def drop_last_message(self, npc_id: str, role: str = "npc") -> int:
        """删掉这位最近的一条该角色的消息（返回 0/1）。

        只给"话已写出、事情反转了"的撤回场景用：赠礼被玩家撤回 → 那句"收下"不算数，
        历史和库里都不能留着（否则下一轮模型会以为自己真的收过）。
        """
        with self._lock:
            row = self._conn.execute(
                "SELECT seq FROM messages WHERE npc_id=? AND role=? ORDER BY seq DESC LIMIT 1",
                (npc_id, role)).fetchone()
            if row is None:
                return 0
            self._conn.execute("DELETE FROM messages WHERE seq=?", (int(row[0]),))
            self._pending += 1
            return 1

    def append_events(self, npc_id: str, rows: List[Dict[str, Any]]) -> int:
        """把游戏经历写进库，返回**真正新增**的条数（重复的同一条不会再加一遍）。

        探针不知道"哪些发过了"最省事：让它每轮把最近几条都报上来，
        去重交给唯一索引。调用方据此判断"这一轮有没有新事"。
        """
        if not npc_id or not rows:
            return 0
        added = 0
        now = time.time()
        with self._lock:
            for r in rows:
                text = str((r or {}).get("text") or "").strip()
                if not text:
                    continue
                month = int((r or {}).get("month") or 0)
                sig = _sig(month, text)
                cur = self._conn.execute(
                    "INSERT OR IGNORE INTO events(npc_id,month,text,sig,ts) VALUES(?,?,?,?,?)",
                    (npc_id, month, text, sig, now))
                added += 1 if cur.rowcount > 0 else 0
            if added:
                self._conn.execute("UPDATE sessions SET last_ts=? WHERE npc_id=?", (now, npc_id))
                self._pending += added
            return added

    def recent_events(self, npc_id: str, limit: int = 6) -> List[Dict[str, Any]]:
        """这位最近的经历，**按时间正序**（最老的在前）——拼进提示词时读起来才像一条线。"""
        if not npc_id or limit <= 0:
            return []
        with self._lock:
            rows = self._conn.execute(
                "SELECT month,text FROM events WHERE npc_id=? ORDER BY month DESC, ev_id DESC LIMIT ?",
                (npc_id, int(limit))).fetchall()
        return [{"month": int(m), "text": str(t)} for m, t in reversed(rows)]

    def upsert_session(self, npc_id: str, name: str = "", relation: str = "",
                       summary: Optional[str] = None,
                       covered_seq: Optional[int] = None) -> None:
        """只覆盖传了值的列（None = 不动）：并表时后报的字段不许把先写的抹掉。"""
        with self._lock:
            row = self._conn.execute("SELECT * FROM sessions WHERE npc_id=?",
                                     (npc_id,)).fetchone()
            if row is None:
                self._conn.execute(
                    "INSERT INTO sessions(npc_id,name,relation,summary,covered_seq,last_ts)"
                    " VALUES(?,?,?,?,?,?)",
                    (npc_id, name, relation, summary or "", int(covered_seq or 0), time.time()))
            else:
                sets, vals = [], []
                if name:
                    sets.append("name=?"); vals.append(name)
                if relation:
                    sets.append("relation=?"); vals.append(relation)
                if summary is not None:
                    sets.append("summary=?"); vals.append(summary)
                if covered_seq is not None:
                    sets.append("covered_seq=?"); vals.append(int(covered_seq))
                if sets:
                    vals.append(npc_id)
                    self._conn.execute(
                        f"UPDATE sessions SET {','.join(sets)} WHERE npc_id=?", vals)
            self._pending += 1

    # ---- 读 ----

    def session(self, npc_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            cur = self._conn.execute("SELECT * FROM sessions WHERE npc_id=?", (npc_id,))
            row = cur.fetchone()
            if row is None:
                return None
            cols = [d[0] for d in cur.description]
            return dict(zip(cols, row))

    def sessions(self) -> List[Dict[str, Any]]:
        with self._lock:
            cur = self._conn.execute("SELECT * FROM sessions ORDER BY last_ts DESC")
            cols = [d[0] for d in cur.description]
            return [dict(zip(cols, r)) for r in cur.fetchall()]

    def messages(self, npc_id: str, before_seq: int = 0, limit: int = 100) -> Tuple[List[Dict[str, Any]], bool]:
        """(升序消息, 还有没有更早的)。before_seq<=0 = 取最近一页。"""
        n = max(1, int(limit))
        with self._lock:
            if before_seq and before_seq > 0:
                cur = self._conn.execute(
                    "SELECT * FROM messages WHERE npc_id=? AND seq<? ORDER BY seq DESC LIMIT ?",
                    (npc_id, int(before_seq), n + 1))
            else:
                cur = self._conn.execute(
                    "SELECT * FROM messages WHERE npc_id=? ORDER BY seq DESC LIMIT ?",
                    (npc_id, n + 1))
            rows = cur.fetchall()
            # 列名按游标描述拿，别写死顺序：老库补的 gift_json 是 ALTER 加在**最后**的
            # （写死 ["…","gift_json","ts"] 会把 ts 的浮点当 JSON 去解）。
            cols = [d[0] for d in cur.description]
        has_more = len(rows) > n
        out = []
        for r in rows[:n]:
            d = dict(zip(cols, r))
            try:
                d["items"] = json.loads(d.pop("items_json") or "[]")
            except json.JSONDecodeError:
                d["items"] = []
                self._log(f"[chat] {npc_id} 第{d['seq']}条的附件JSON坏了 → 按无附件回放")
            # 赠礼卡（12-19）：{gift_id, status, items:[{item_name,count,icon,grade}]}；没送过礼的旧行是 None
            try:
                d["gift"] = json.loads(d.pop("gift_json") or "null")
            except json.JSONDecodeError:
                d["gift"] = None
                self._log(f"[chat] {npc_id} 第{d['seq']}条的赠礼JSON坏了 → 按普通消息回放")
            out.append(d)
        out.reverse()
        return out, has_more

    def attach_gift(self, npc_id: str, role: str, gift: Dict[str, Any]) -> int:
        """把一份赠礼明细挂到这位**最近一条**该角色的消息上（刚 append_message 写下的那条）。
        回放历史时才画得出那张卡与它的状态。返回挂上的 seq（0 = 没找到那条消息）。"""
        with self._lock:
            row = self._conn.execute(
                "SELECT seq FROM messages WHERE npc_id=? AND role=? ORDER BY seq DESC LIMIT 1",
                (npc_id, role)).fetchone()
            if row is None:
                return 0
            self._conn.execute(
                "UPDATE messages SET gift_json=? WHERE seq=?",
                (json.dumps(gift, ensure_ascii=False), int(row[0])))
            self._pending += 1
            return int(row[0])

    def set_gift_status(self, npc_id: str, gift_id: str, status: str) -> int:
        """改一张已落库的赠礼卡的状态（accepted / returned / recalled）。按 gift_id 找那一行。"""
        if not npc_id or not gift_id:
            return 0
        with self._lock:
            rows = self._conn.execute(
                "SELECT seq, gift_json FROM messages WHERE npc_id=? AND gift_json<>''",
                (npc_id,)).fetchall()
            for seq, raw in rows:
                try:
                    g = json.loads(raw)
                except (TypeError, json.JSONDecodeError):
                    continue
                if str((g or {}).get("gift_id") or "") != gift_id:
                    continue
                g["status"] = status
                self._conn.execute(
                    "UPDATE messages SET gift_json=? WHERE seq=?",
                    (json.dumps(g, ensure_ascii=False), int(seq)))
                self._pending += 1
                return int(seq)
        return 0

    def history_for_agent(self, npc_id: str) -> Tuple[str, int, List[Dict[str, Any]]]:
        """(摘要, 库内覆盖水位 seq, 水位之后的消息)。模型记忆恢复用——被覆盖的原文不进内存，
        库里永远留着给玩家翻。内存侧的 covered 计数由调用方归 0（恢复段全在摘要之外）。"""
        s = self.session(npc_id) or {}
        summary = str(s.get("summary") or "")
        covered = int(s.get("covered_seq") or 0)
        with self._lock:
            rows = self._conn.execute(
                "SELECT seq,role,text,items_json,ts FROM messages"
                " WHERE npc_id=? AND seq>? ORDER BY seq", (npc_id, covered)).fetchall()
        msgs = []
        for seq, role, text, items_json, ts in rows:
            try:
                items = json.loads(items_json or "[]")
            except json.JSONDecodeError:
                items = []
            m = {"seq": seq, "role": role, "text": text, "ts": ts}
            if items:
                m["items"] = items
            msgs.append(m)
        return summary, covered, msgs


def open_store(world: str, log=print, root: Optional[Path] = None) -> Optional[ChatStore]:
    """打不开就返回 None 并留一行日志——聊天照常跑，只是这一档不落盘（失败可见，不静默）。"""
    if not (world or "").strip():
        return None
    try:
        st = ChatStore(world, log=log, root=root)
        log(f"[chat] 已接上聊天库 {st.path}")
        return st
    except (OSError, sqlite3.Error) as e:
        log(f"[chat] 打不开 {world} 的聊天库：{type(e).__name__}: {e}（本档聊天记录不落盘，内存照常）")
        return None
