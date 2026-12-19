"""transport.hub —— 大脑侧调度核心（传输无关）。

职责：吃一个入向帧 → 分派 → 产出 0~N 个出向帧。它**不知道**底下是回环队列还是 WebSocket，
所以能被纯函数式单测（Phase 0 的关键：先证明闭环逻辑，再证明传输）。

模型相关的三帧（set_model / model_save / model_delete）都在这里落定：它们的产物是
"界面装饰帧 + 一行回执"，不该渗进对话回合。
scheduler（并发/锁/节流）Phase 0 用不上，先留一个 seam 注释，Phase 2 再填。
"""
from __future__ import annotations

import random
import re
import threading
import time
from typing import Any, Callable, Dict, List, Optional

from ..agent.dialogue import DialogueAgent
from ..llm.compressor import Compressor
from ..llm.context import budget_chars
from ..llm.service import LLMService
from ..prompts.store import (BASE_ALLOWANCE, GROUPS, PromptStore, allowance_for,
                             default_store)
from . import rpc as _rpc
from ..storage import settings
from ..storage.chat_store import open_store
from ..storage.contacts_store import ContactsStore
from . import protocol


# 结算回合里"把没成说成是对方不愿意"的常见句式。
# 靠提示词约束不干净（真机反复，离线复现不了），所以命中就重写一遍——最多两次，不会再拖。
# 判"这句有没有替玩家定性"：**不能用固定短语**——真机写的是「你今日确实无意」，
# 按 "你无意" 子串匹配就漏了（中间隔了"今日确实"）。改成：自称 + 十二字内 + 定性词。
_ATTR_RE = re.compile(
    r"(你|道友)[^。！？]{0,12}(无意|无心|不愿|神色|心境|心神|执意|决意|既已|既然|既如此|心不静)")


def _attributes_to_player(text: str) -> bool:
    return bool(_ATTR_RE.search(text or ""))


# 赠礼决定：让模型在回话末尾写一个标记，解析后从玩家可见正文里剥掉。
# 不接通用 function-calling 是因为这一档只需要一个二值决定；给所有上游加 tools 字段
# 会让不支持的档位整条 400，代价远大于收益（见 client.py 对未知参数的降级）。
_GIFT_MARK = re.compile(r"\[\s*(收下|婉拒)\s*\]")

# NPC 向玩家赠礼：送成一次后歇几轮（回合数），免回回都往人手里塞东西（12-19）。
_NPC_GIFT_COOLDOWN = 8


def gift_note(gifts: Any) -> str:
    """只给模型看的舞台指示。不进玩家气泡、不落库、不进长期记忆。"""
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
        rows.append(f"{name}×{n}")
    if not rows:
        return ""
    return ("（玩家当面赠你：" + "、".join(rows) + "。按你的性子和你们的情分，"
            "你可以收下，也可以婉拒。回话末尾另起一行，只写 [收下] 或 [婉拒] 作为决定；"
            "这一行不是台词，不要念出来。）")


def gift_decision(text: str) -> tuple:
    """返回 (accepted, 剥掉标记后的正文, 有没有写标记)。没写一律按婉拒（物品不动，零风险）。"""
    found = _GIFT_MARK.findall(text or "")
    clean = _GIFT_MARK.sub("", text or "").strip()
    return (bool(found) and found[-1] == "收下", clean, bool(found))


def _gift_names(gifts: Any) -> str:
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
        rows.append(f"{name}×{n}")
    return "、".join(rows)


def reconfirm_accept_note(gifts: Any) -> str:
    """追认：掷中了 → 改口收下。结果由程序定（见 view/gift_persuade.py），模型只管把话说圆。"""
    return ("（系统结算，不是玩家说的话，别复述也别引用；这一轮只回应这件事："
            "对方刚才这番话说到你心上了——你改口收下了这份礼（" + _gift_names(gifts) + "）。"
            "用一两句应下，可以给自己找个台阶；别写成“你执意如此”这种把话推回给对方的说法，"
            "也不要说“我本不想收”；不要写任何标记。）")


def reconfirm_refuse_note(gifts: Any) -> str:
    """追认：没说到点上（或概率没中）→ 仍然不收。"""
    return ("（系统结算，不是玩家说的话，别复述也别引用；这一轮只回应这件事："
            "对方刚才这番话没说到你心上——你还是不收这份礼（" + _gift_names(gifts) + "）。"
            "用一两句婉拒（心意领了/留着自用/眼下不宜），别松口，也别训人；不要写任何标记。）")


def _spoken(text: str) -> bool:
    """这句话里有没有"说出口的话"（去掉括号旁白后还剩字）。"""
    import re as _re
    rest = _re.sub(r"（[^）]*）|\([^)]*\)", "", text or "")
    return bool(rest.strip())

class BrainHub:
    def __init__(self, log=print, models=None, engine=None, prompts: Optional[PromptStore] = None,
                 chat_store: Any = None, compressor: Any = None, settings_store: Any = None,
                 category_service: Any = None):
        self._agents: Dict[str, DialogueAgent] = {}
        # 预生成稿：动作一开始就并行备好"答应 / 拒绝"两版，结束时直接用。
        # key=(npc_id, label)，value={"accept": (text, ts), "refuse": (text, ts)}
        self._pregen: Dict[Any, Dict[str, Any]] = {}
        self._pregen_lock = threading.Lock()
        # 每次起手/玩家插话都 +1：备稿线程写完时对不上号就丢掉（旧历史的稿不能拿来答新话）
        self._pregen_gen: Dict[Any, int] = {}
        self._turn_no = 0
        # 玩家撤回过的礼物 gid（双手同步过来的）。在途那一轮据此改成"撤回"口径——
        # 撤回可能落在 NPC 那轮还没说完的 1~2 秒里（12-18 用户点出的窗口）。
        self._recalled_gifts: set = set()
        # NPC 向玩家赠礼：每位上次送出的回合号（冷却用；换档清空）。
        self._npc_gift_at: Dict[str, int] = {}
        self._log = log
        self._models = models
        self._prompts = prompts
        self._engine = engine if engine is not None or models is None else LLMService(models, log=log, prompts=self._prompts)
        # 聊天记录落盘（按存档隔离）。None = 还没绑档 / 库打不开：聊天照常，只是不落盘。
        self.chat_store = chat_store
        self._settings = settings_store if settings_store is not None else settings
        # 玩家分类名录（按存档隔离）。None = 没接（分类帧会给可见回执，不静默）。
        self.categories = category_service if category_service is not None else ContactsStore(log=log)
        self._compressor = compressor if compressor is not None else (
            Compressor(models, log=log, engine=self._engine) if models is not None else None)
        self.world = ""
        # 玩家自己那行资料（名字/境界/宗门…）。双手随 npc_list 报一次，这里广播给所有 agent。
        self.player_facts: Dict[str, str] = {}

    def is_bound(self, world: str) -> bool:
        """绑过就算，哪怕库没开成——否则一个坏目录会让每 15 秒的 npc_list 反复重试并刷屏。"""
        return self.world == (world or "").strip() and bool(world)

    def bind_world(self, world: str) -> int:
        """绑到一个存档身份：清内存会话（原语义不变），记录改从库里按需恢复。
        返回清掉的内存会话数。落盘不在这清——"换档清记忆"清的是**内存**，玩家要的是回来还在。"""
        world = (world or "").strip()
        if not world or self.is_bound(world):
            return 0
        n = self.reset()
        self.world = world
        if self.chat_store is not None:
            self.chat_store.close()
        self.chat_store = open_store(world, log=self._log)
        if self.chat_store is not None:
            self._log(f"[hub] 绑档 {world} → {self.chat_store.path}")
        # 分类名录同刻切档：上一档自建的分类不能出现在这一档（unitID 复用=不同的人）
        if self.categories is not None:
            self.categories.set_world(world)
        return n

    def _store(self) -> PromptStore:
        """进程内同一份缓存：设置页写完，下一句拼 system 必须看到新内容。"""
        return self._prompts if self._prompts is not None else default_store(self._log)

    # ---- 预生成：动作一起手就备好两版，结束时即时出话 ----

    PREGEN_TTL = 120.0        # 超过两分钟的备选稿作废（话说完了、情境也变了）

    def pregenerate(self, npc_id: str, label: str) -> None:
        """动作刚开始就并行准备"答应 / 拒绝"两版回复（后台线程，不阻塞）。

        为什么不等结束再生成：云端首字 1.4~1.8 秒，加上全文 2~3 秒；
        而动作从发起到结算通常有 4~6 秒——这段时间足够把两版都写好。
        结束后按结局取对应那版，玩家几乎感觉不到等待。
        """
        if not npc_id or not label or self._engine is None:
            return
        a = self._agent(npc_id)
        try:
            from brain.view.outcome import Outcome
            framed = {"label": label, "ok": True}
            notes = {
                "accept": Outcome.parse(dict(framed, outcome={"isComplete": True})).note(),
                "refuse": Outcome.parse(dict(framed, outcome={"isComplete": False})).note(),
            }
        except Exception as e:
            self._log(f"[pregen] 生成提示词失败（跳过）：{type(e).__name__}: {e}")
            return

        key = (npc_id, label)
        with self._pregen_lock:
            gen = self._pregen_gen.get(key, 0) + 1
            self._pregen_gen[key] = gen
            self._pregen.pop(key, None)      # 新一轮的稿没过期这一说：旧槽先清

        def work() -> None:
            got: Dict[str, Any] = {}
            for kind, note in notes.items():
                try:
                    r = a.preview(note)
                    if r.ok and r.text.strip():
                        got[kind] = (r.text.strip(), time.time())
                except Exception as e:
                    self._log(f"[pregen] {npc_id}/{label} {kind} 失败：{type(e).__name__}: {e}")
            with self._pregen_lock:
                if self._pregen_gen.get(key) != gen:
                    # 写完这段时间里玩家又插了话、或又开了同一个动作 → 这份稿对不上现在的话
                    return
                slot = self._pregen.setdefault(key, {})
                slot.update(got)
            if got:
                self._log(f"[pregen] {npc_id}/{label} 备好 {len(got)} 版"
                          f"（{'/'.join(sorted(got))}）")

        try:
            threading.Thread(target=work, name="pregen", daemon=True).start()
        except Exception as e:
            self._log(f"[pregen] 起线程失败（不影响正常回复）：{type(e).__name__}")

    def take_pregen(self, npc_id: str, label: str, verdict: Any) -> Optional[str]:
        """取出与结局匹配的预生成稿；没有/过期就返回 None。

        取走即整槽作废：备稿只属于这一次动作。留着的话，120 秒内
        同一个动作再来一次（同一 NPC 同一结局）会把上一轮的旧话再说一遍。
        """
        if verdict is True:
            kind = "accept"
        elif verdict is False:
            kind = "refuse"
        else:
            with self._pregen_lock:
                self._pregen.pop((npc_id, label), None)
            return None
        with self._pregen_lock:
            slot = self._pregen.pop((npc_id, label), None) or {}
        got = slot.get(kind)
        if not got:
            return None
        text, ts = got
        if time.time() - ts > self.PREGEN_TTL:
            return None
        return text

    def _drop_pregen(self, npc_id: str) -> None:
        """这位的备稿全作废：玩家又开了口，起手时那份历史已经旧了。

        不丢的后果：结算时拿"起手那会儿"的备稿回话，玩家刚才说的话像没被听见。
        """
        with self._pregen_lock:
            for key in [k for k in self._pregen if k[0] == npc_id]:
                self._pregen.pop(key, None)
            for key in [k for k in self._pregen_gen if k[0] == npc_id]:
                self._pregen_gen[key] += 1

    def _agent(self, npc_id: str) -> DialogueAgent:
        a = self._agents.get(npc_id)
        if a is None:
            a = self._new_agent(npc_id)
            self._agents[npc_id] = a
        return a

    # ---- 赠礼被婉拒后的"话语追认"：先听懂这句话，再按综合因素摇一次概率 ----

    # ---- 赠礼撤回：玩家把还在"待领取"的礼收了回去（双手同步过来） ----

    def _is_recalled(self, gid: str) -> bool:
        return bool(gid) and gid in self._recalled_gifts

    def _gift_recall(self, frame: Dict[str, Any]) -> List[Dict[str, Any]]:
        """双手：玩家点了某张"待领取"卡上的撤回。记下墓碑，在途那轮据此改口径。

        不发回执/不另上屏：卡片的可见回执由双手本地给（"这份礼已撤回，物品没有转移"）。
        若那轮还没定论，_turn 里会把刚写下的那句（多半是"收下"）撤掉、按撤回重说一句，
        且不再发 gift_resolve；若那轮已经说完，就只是记一笔（晚到的 resolve 双手也会用墓碑拦）。
        """
        gid = str(frame.get("gift_id") or "").strip()
        npc_id = str(frame.get("npc_id") or "").strip()
        if not gid:
            self._log("[gift] 撤回同步缺 gift_id → 忽略")
            return []
        self._recalled_gifts.add(gid)
        if len(self._recalled_gifts) > 256:
            self._recalled_gifts.pop()      # 只用来认"此刻还没定论的那几张"，旧的丢了不碍事
        self._log(f"[gift] 撤回同步 {gid}（{npc_id or '?'}）→ 大脑记下：这一轮若还没说完，按撤回重说")
        return []

    def _undo_last_npc(self, agent: DialogueAgent, npc_id: str, text: str) -> None:
        """把刚记下的那句 NPC 回复撤回（内存历史 + 库各一条）。

        只给"话已写出、但事情反转了"的撤回场景用：赠礼被玩家撤回，那句"收下"不算数。
        内存丢末尾那一条（agent.turn 刚 append 的 npc 行）；库里删这位最近一条 npc 行。
        """
        try:
            if agent.history and agent.history[-1].get("role") == "npc":
                agent.history.pop()
        except Exception as e:
            self._log(f"[gift] {npc_id} 撤回回退内存历史失败：{type(e).__name__}: {e}")
        if self.chat_store is not None:
            try:
                self.chat_store.drop_last_message(npc_id, "npc")
            except Exception as e:
                self._log(f"[gift] {npc_id} 撤回回退落库失败：{type(e).__name__}: {e}")

    def _judge_once(self, msgs: List[Dict[str, str]], tag: str) -> Optional[Dict[str, Any]]:
        """安静地问一次判官（中性 system、不入历史、不流式）→ 解析出 `在…|说服力|理由`。

        看不懂 / 没回话 / 档位没就绪 → None（调用方按"没问出结果"收场）。
        """
        eng = self._engine
        models = getattr(eng, "_models", None)
        client = getattr(eng, "_client", None)
        if models is None or client is None:
            return None
        try:
            entry = models.active()
            if entry is None:
                return None
            ok, why = models.ready(entry)
        except Exception as e:
            self._log(f"[gift] {tag}评估跳过：档位读不到（{type(e).__name__}: {e}）")
            return None
        if not ok:
            self._log(f"[gift] {tag}评估跳过：档位没就绪（{why}）")
            return None
        from ..view import gift_persuade as gp
        try:
            out = client.chat(entry, msgs, models.key_for(entry["id"]))
        except Exception as e:
            self._log(f"[gift] {tag}评估请求炸了（{type(e).__name__}: {e}）")
            return None
        if not out.ok:
            self._log(f"[gift] {tag}评估没回话（{out.error}）")
            return None
        j = gp.parse_judge(getattr(out, "text", ""))
        if j is None:
            self._log(f"[gift] {tag}评估看不懂它回的行：{str(getattr(out, 'text', ''))[:60]!r}")
            return None
        return j

    def _judge_persuade(self, a: Optional[DialogueAgent], gifts: Any,
                        text: str) -> Optional[Dict[str, Any]]:
        """让判官回一行 `在劝|说服力|理由`；看不懂/没回话 → None（按"没在劝"处理）。"""
        if a is None or not str(text or "").strip():
            return None
        from ..view import gift_persuade as gp
        last = ""
        for h in reversed(getattr(a, "history", None) or []):
            if h.get("role") == "npc" and str(h.get("text") or "").strip():
                last = str(h["text"]).strip()
                break
        msgs = gp.judge_messages(a.persona, a.facts, gifts, text, last)
        j = self._judge_once(msgs, "追认")
        if j is None:
            return None
        self._log(f"[gift] 追认评估：在劝={'是' if j['persuading'] else '否'}"
                  f"｜说到点子 {j['power']} 分（{j['why'] or '—'}）")
        return j

    def _judge_ask(self, a: Optional[DialogueAgent], text: str) -> Optional[Dict[str, Any]]:
        """判官：玩家这句话是不是在开口向他讨要东西（`在要|说服力|理由`）。None = 判不了。"""
        if a is None or not str(text or "").strip():
            return None
        from ..view import npc_gift as ng
        j = self._judge_once(ng.ask_messages(a.persona, a.facts, text), "讨要")
        if j is None:
            return None
        self._log(f"[gift] 讨要评估：在要={'是' if j['persuading'] else '否'}"
                  f"｜说服力 {j['power']} 分（{j['why'] or '—'}）")
        return j

    def _npc_gift_note(self, npc_id: str, text: str) -> tuple:
        """NPC 向玩家赠礼的舞台指示 → (note, allow)。

        · 玩家像在开口讨要 → 判官定"是不是"＋说服力，程序按 关系/态度/说服力 掷一次：
          掷中 → 指示他应下并写 [赠: …]；没中 → 指示他婉拒，且 allow=False（写了也不算数）。
        · 不是讨要 → 只把「随身之物」摆给他看：想送就写 [赠: …]（自主 / 看玩家需要）。
        这位没东西可送（npc_list 带来的 bag 是空的）→ ("", False)：这一轮不谈赠礼。
        """
        from ..view import gift_persuade as gp
        from ..view import npc_gift as ng
        a = self._agent(npc_id)
        inv = ng.inventory(getattr(a, "bag", None))
        if not inv:
            return "", False
        if self._turn_no - self._npc_gift_at.get(npc_id, -10 ** 6) < _NPC_GIFT_COOLDOWN:
            return "", False       # 刚送过：歇几轮，别回回都往人手里塞东西
        if ng.looks_like_ask(text):
            j = self._judge_ask(a, text)
            if j is None:
                return "", False   # 拿不准是不是讨要 → 这轮不谈赠礼（宁可不送）
            if j.get("persuading"):
                base, why = gp.base_chance(getattr(a, "relation", ""),
                                           str((a.facts or {}).get("对你的态度", "")), None)
                p = gp.accept_chance(base, j.get("power", 0))
                r = random.random()
                ok = r < p
                self._log(f"[gift] {npc_id} 玩家讨要概率：底子 {base:.2f}（{why or '无加成'}）"
                          f"＋说服力 {j.get('power', 0)} → 概率 {p:.2f} → 掷 {r:.2f} → "
                          f"{'给' if ok else '不给'}")
                if ok:
                    return ng.ask_yes_note(str(j.get("why") or ""), inv), True
                return ng.ask_no_note(str(j.get("why") or "")), False
        return ng.offer_note(inv), True

    def _roll_reconfirm(self, a: DialogueAgent, gifts: Any,
                        judge: Dict[str, Any]) -> bool:
        """综合因素 → 概率 → 掷一次。日志把每一分都摊开，方便下一局校准。"""
        from ..view import gift_persuade as gp
        base, why = gp.base_chance(getattr(a, "relation", ""),
                                   str((a.facts or {}).get("对你的态度", "")), gifts)
        p = gp.accept_chance(base, judge.get("power", 0))
        r = random.random()
        ok = r < p
        self._log(f"[gift] 追认概率：底子 {base:.2f}（{why or '无加成'}）"
                  f"＋说服力 {judge.get('power', 0)} → 概率 {p:.2f} → 掷 {r:.2f} → "
                  f"{'收下' if ok else '仍不收'}")
        return ok

    def _new_agent(self, npc_id: str) -> DialogueAgent:
        a = DialogueAgent(npc_id, engine=self._engine,
                          persist=(self._persist(npc_id) if self.chat_store is not None else None))
        if self.chat_store is not None:
            # 重进存档：模型记忆从库里回来（摘要 + 未覆盖原文）。读坏了不拦聊天——
            # 宁可这位暂时"忘了你"，也不能让一个坏库把所有对话卡死。
            try:
                summary, _db_covered, msgs = self.chat_store.history_for_agent(npc_id)
                if summary or msgs:
                    a.restore(summary, msgs)
                    self._log(f"[hub] {npc_id} 的记忆从库里回来了："
                              f"摘要 {len(summary)} 字 + 原文 {len(msgs)} 条")
                a.events = self.chat_store.recent_events(npc_id, 6)
            except Exception as e:
                self._log(f"[hub] {npc_id} 恢复记忆失败（当新会话继续）：{type(e).__name__}: {e}")
        a.player_facts = self.player_facts
        return a

    def _persist(self, npc_id: str) -> Callable[[str, str, List[Dict[str, Any]]], None]:
        store = self.chat_store

        def save(role: str, text: str, items: List[Dict[str, Any]]) -> None:
            store.append_message(npc_id, role, text, items)

        return save

    def note_npc(self, npc_id: str, name: str = "", relation: str = "",
                 facts: Optional[Dict[str, str]] = None,
                 bag: Optional[List[Dict[str, Any]]] = None) -> bool:
        """双手报来"这个 id 是谁"。返回 persona 是否真的变了（变了我才打日志）。

        unitID 是一串数字，直接当人设会让模型自称「1730157」——名字必须从这里进来。
        `facts` 变了不打日志：它每 15 秒随通讯录重报一次，绝大多数时候一个字都没变。
        `bag` = 这位的「随身之物」结构化表（item_name/count/grade/icon）：facts 那行字给人看，
        bag 给 NPC 赠礼用（明细要带图标与品阶，和玩家送礼那份同形）。None = 这轮没带，不动旧值。
        """
        a = self._agent(npc_id)
        if isinstance(bag, list):
            a.bag = [dict(r) for r in bag if isinstance(r, dict)]
        merged = dict(facts or {})
        # 玩家名录（分类移植）：这个人被玩家列进的自建/内置分类，作为一条 fact 进 system。
        # 真相在 categories.json，不经 C# 回环；空则不写键（不在任何名录是常态，写空再撤会多一次差分撤发）。
        if self.categories is not None and npc_id:
            try:
                tags = self.categories.categories_of(npc_id)
                if tags:
                    merged["玩家对他的归类"] = "、".join(tags)
            except Exception as e:
                self._log(f"[hub] {npc_id} 玩家名录注入失败（聊天照常）：{type(e).__name__}: {e}")
        if merged or facts is not None:
            if a.set_facts(merged):
                # 资料缺项要说出来（2026-12-14 仇人妻子那轮）：她不说话是因为 facts 里
                # 根本没有"关系"，NPC 只能靠一个名字猜。缺了就在日志里点名，
                # 一眼看出是"双手没探到"还是"提示词没用到"，别让它静默降级。
                # 只说**真的缺**的：名字/关系是 set_identity 单独送进来的，不在这张 facts 表里，
                # 原来把它们也算成"缺"→ 每个 NPC 都刷一行"缺 名字、关系、态度"，纯属虚报
                # （真机 21:56 一整屏都是这句，会把人引去查根本不存在的洞）。
                miss = [k for k in ("境界", "宗门", "性格", "对你的态度") if k not in merged]
                if not relation:
                    miss.append("关系")
                if miss:
                    self._log(f"[facts] {npc_id} 缺 {('、'.join(miss))} → 这几项只能靠兜底，"
                              f"现场有 {(len(merged))} 项：{'、'.join(sorted(merged))}")
        changed = a.set_identity(name, relation)
        if self.chat_store is not None and (name or relation):
            # 名字/关系跟着落库：重进存档时左列与摘要请求都靠它认人（失败不拦聊天）
            try:
                self.chat_store.upsert_session(npc_id, name=name, relation=relation)
            except Exception as e:
                self._log(f"[hub] {npc_id} 身份落库失败：{type(e).__name__}: {e}")
        return changed

    def set_player_facts(self, rows: Any) -> None:
        """双手报来"玩家是谁"。空表 = 没探到：清掉，别留着上一局的旧身份。"""
        got = {}
        if isinstance(rows, list):
            for r in rows:
                if not isinstance(r, dict):
                    continue
                k = str(r.get("k") or "").strip()
                v = str(r.get("v") or "").strip()
                if k and v:
                    got[k] = v
        if got == self.player_facts:
            return
        self.player_facts = got
        for a in self._agents.values():
            a.player_facts = got
        if got:
            self._log("[hub] 玩家资料已更新：" + "，".join(f"{k}是{v}" for k, v in got.items()))

    def note_events(self, npc_id: str, rows: Any) -> int:
        """双手报来这位今天/这个月经历过什么。返回真正入库的新条数（0 = 都是旧的）。

        为什么要去重而不是靠双手"只发新的"：探针每轮都可能把最近几条重报一遍，
        让它自己记住发过什么，等于把一份状态复制到进程外；唯一索引在库里只认内容。
        """
        if not npc_id or not isinstance(rows, list) or not rows:
            return 0
        if self.chat_store is None:
            return 0
        try:
            added = self.chat_store.append_events(npc_id, rows)
        except Exception as e:
            self._log(f"[hub] {npc_id} 经历入库失败（聊天照常）：{type(e).__name__}: {e}")
            return 0
        if added:
            a = self._agents.get(npc_id)
            if a is not None:
                try:
                    a.events = self.chat_store.recent_events(npc_id, 6)
                except Exception as e:
                    self._log(f"[hub] {npc_id} 经历重读失败：{type(e).__name__}: {e}")
            self._log(f"[hub] {npc_id} 新经历 {added} 条（已入库）")
        return added

    def history_rows(self, npc_id: str, before_seq: int = 0,
                     limit: int = 100) -> Optional[Dict[str, Any]]:
        """翻库要的数据（渲染归视图层）：{"rows": [...], "has_more": bool}。
        None = 这一档没接上库——调用方给可见回执。读炸由调用方兜（同样要可见）。"""
        if self.chat_store is None:
            return None
        rows, has_more = self.chat_store.messages(npc_id, before_seq, limit)
        return {"rows": rows, "has_more": has_more}

    def emit_usage(self, npc_id: str, reply: Any = None, pending: bool = False) -> Dict[str, Any]:
        a = self._agents.get(npc_id)
        pct = -1
        msgs = 0
        if reply is not None and getattr(reply, "ok", False) and getattr(reply, "usage_pct", -1) >= 0:
            pct = int(reply.usage_pct)
            msgs = int(getattr(reply, "sent_msgs", 0))
        elif a is not None and a.last_usage >= 0:
            pct = a.last_usage
            msgs = len(a.history)
        elif a is not None and a.history:
            pct, msgs = 0, len(a.history)
        if a is not None and pct >= 0:
            a.last_usage = pct
        return protocol.context_usage(npc_id, pct, msgs, pending=pending)

    def reset(self) -> int:
        """换存档：丢掉所有 NPC 的会话记忆与身份缓存，返回清掉的个数。

        为什么必须清：unitID 在不同存档里会复用，`_agents[npc_id]` 留着 = 新档的
        某人继承了旧档同名 id 那位的对话历史和好感事实——串档记忆比"忘了你"更糟。
        提示词用户覆盖**不在这里清**（那是玩家写的东西，不是这个存档的记忆）。
        """
        n = len(self._agents)
        self._agents.clear()
        self._recalled_gifts.clear()     # 换档后旧的 gid 不再有意义（也防集合越攒越大）
        self._npc_gift_at.clear()        # 冷却按回合号算，跨档没有意义
        return n

    def models_frame(self) -> Optional[Dict[str, Any]]:
        """档位清单帧。boot 和"之后"是同一形状，双手只需一个渲染入口。"""
        if self._models is None:
            return None
        s = self._models.snapshot()
        return protocol.model_list(s["models"], s["active"], s["default_context"],
                                   s["context_range"])

    def prompts_frame(self, npc_id: str = "") -> Dict[str, Any]:
        """提示词页那份清单：分组 + 每条现值。和档位一样，首次与之后同一形状。"""
        st = self._store()
        rows = []
        for it in st.items(npc_id):
            r = dict(it)
            key = str(it.get("key", ""))
            r["text"] = st.text(key)
            # 文件名给出去：段大到界面画不动时，玩家得知道去哪改（改完下一句就生效，不用重启）。
            p = st.path(key)
            r["file"] = str(p) if p is not None else ""
            r["allowance"] = st.allowance(key)
            rows.append(r)
        return protocol.prompts(rows, [list(g) for g in GROUPS], npc_id)

    def handle(self, frame: Dict[str, Any],
               sink: Optional[Callable[[Dict[str, Any]], None]] = None) -> List[Dict[str, Any]]:
        """一帧进来 → 出向帧。`sink` 给了就**边算边推**（打字状态与流式增量走 sink，
        不憋在返回值里）—— 回车后玩家那句要立刻上屏，等模型说完才返回是另一回事。"""
        k = protocol.kind(frame)
        npc_id = str(frame.get("npc_id", ""))
        if k == protocol.EV_PLAYER_MESSAGE:
            return self._turn(frame, npc_id, sink)
        if k == protocol.EV_GIFT_RECALL:
            return self._gift_recall(frame)
        if k in (protocol.EV_SAVE_HAPPENED, protocol.EV_LOAD_HAPPENED):
            return self._world_event(k, frame)
        if k in (protocol.REQ_SET_MODEL, protocol.REQ_MODEL_SAVE, protocol.REQ_MODEL_DELETE):
            return self._models_edit(k, frame, npc_id)
        if k == protocol.REQ_PROMPT_LIST:
            return [self.prompts_frame(npc_id)]
        if k in (protocol.REQ_PROMPT_SAVE, protocol.REQ_PROMPT_RESET):
            return self._prompts_edit(k, frame, npc_id)
        if k == protocol.REQ_COMPRESS:
            return self._compress(npc_id)
        if k in (protocol.REQ_CHAT_DIR_GET, protocol.REQ_CHAT_DIR_SET):
            return self._chat_dir_edit(k, frame)
        if k in (protocol.REQ_CATEGORY_LIST, protocol.REQ_CATEGORY_CREATE, protocol.REQ_CATEGORY_DELETE,
                 protocol.REQ_CATEGORY_ADD, protocol.REQ_CATEGORY_REMOVE, protocol.REQ_CATEGORY_IMPORT):
            return self._categories_edit(k, frame, npc_id)
        if k == protocol.EV_EXEC_NATIVE_ACTION:
            # 原生动作启动：Brain → C#，让 C# 真启动游戏内置面板（论道/双修/切磋/邀约）。
            # 同时把 say 字段转成 player_message 进回合 → NPC 按自己的处境回应。
            # 返回值：[exec_native_action 帧（让 C# 启动动作）] + _turn 结果（NPC 回应）
            say = str(frame.get("say", "") or "").strip()
            results: List[Dict[str, Any]] = [frame]   # 先把 exec_native_action 帧发回 C#
            if say and npc_id:
                self._log(f"[hub] exec_native_action say={say!r} → 自动进回合")
                results.extend(self._turn(protocol.player_message(npc_id, say), npc_id, sink))
            elif not say:
                self._log(f"[hub] exec_native_action 没带 say → 不进回合")
            elif not npc_id:
                self._log(f"[hub] exec_native_action 缺 npc_id → say 不进回合")
            return results
        # 外置注册表（transport/rpc）：功能模块自己认领自己的帧，别再往这个 switch 里堆。
        # 必须放在"未知帧"兜底**之前**，且返回 None 时要交回这里 —— 兜底那条可见回执是铁律 6。
        handled = _rpc.dispatch(self, k, frame, npc_id)
        if handled is not None:
            return handled
        # 未知帧：明确拒绝 + 留痕（旧项目栽过静默吞成空结果）
        self._log(f"[hub] 未知帧类型：{k!r}（不静默，回 error）")
        return [protocol.error(npc_id, f"未知帧类型: {k or frame.get('type')}")]

    def _world_event(self, k: str, frame: Dict[str, Any]) -> List[Dict[str, Any]]:
        """存档/读档钩子：把聊天记录的寿命绑到游戏存档上。

        - save_happened：commit 本局草稿（自动存档也算——和游戏状态口径一致）。
        - load_happened：rollback 草稿 + 清内存 agent，下次碰到谁就从库里恢复到存档时刻。
        两者都不换 world 绑定：进世界那一刻身份可能还没就绪（unitID 读不到），
        换档由随后 15 秒的 npc_list 世界差分去做——这里只管"这一档的草稿要不要"。
        """
        saving = k == protocol.EV_SAVE_HAPPENED
        world = str(frame.get("world", "") or "").strip()
        # 读档带了新的存档身份 → 直接换绑：旧档草稿随 close 回滚，新档库当场接上。
        # 读不到身份就别换（进世界那一刻 unitID 常常还没挂上），只回滚当前档草稿。
        switched = False
        if not saving and world and not self.is_bound(world):
            self.bind_world(world)
            switched = True
        if self.chat_store is None:
            self._log(f"[hub] {'存档' if saving else '读档'}钩子：本档没接上聊天库，跳过"
                      f"（world={world or '未报'}）")
            return []
        try:
            n = self.chat_store.checkpoint() if saving else self.chat_store.discard()
        except Exception as e:
            # 失败不许静默：commit/rollback 炸了要给玩家看，不能假装存过
            self._log(f"[hub] {'固化' if saving else '丢弃'}草稿失败：{type(e).__name__}: {e}")
            return [protocol.system_note(f"{'保存' if saving else '读档'}聊天记录没成："
                                          f"{type(e).__name__}: {e}")]
        if not saving:
            self.reset()   # 内存 agent 带着草稿对话，必须清；库已经回到存档时刻
        verb = "已随游戏存档保存" if saving else "已回到存档时刻，没存的对话已丢弃"
        self._log(f"[hub] {'存档' if saving else '读档'}钩子：{verb} {n} 项写入"
                  f"（world={world or '未报'}{'，换档' if switched else ''}）")
        return []

    def dead_message(self, frame: Dict[str, Any], npc_id: str) -> List[Dict[str, Any]]:
        """已故者的单向留言：玩家这句照常落库（翻记录能翻到），但不跑模型、不产生回话。
        死者不会回话——这是游戏事实的重现，不是模型失败。"""
        text = str(frame.get("text", "") or "")
        images = frame.get("images") or []
        if npc_id and self.chat_store is not None:
            try:
                self.chat_store.append_message(npc_id, "user", text, images)
            except Exception as e:
                self._log(f"[hub] {npc_id} 留言落库失败（仍上屏）：{type(e).__name__}: {e}")
        self._log(f"[hub] {npc_id} 已故，单向留言 {len(text)} 字（不跑模型）")
        return [protocol.system_note("对方已故，留言已记下，不会收到回复。", npc_id)]

    def _turn(self, frame: Dict[str, Any], npc_id: str,
              sink: Optional[Callable[[Dict[str, Any]], None]] = None) -> List[Dict[str, Any]]:
        text = str(frame.get("text", ""))
        # model_text：同一帧里"只给模型看的那份"（游戏事件带指令/数值时用）。
        # 它进这一轮的模型输入，但不进历史、不落库、不上屏——否则以后每轮都在念旧指令。
        prompt_text = str(frame.get("model_text") or text)
        gifts = frame.get("gifts") if isinstance(frame.get("gifts"), list) else []
        gift_id = str(frame.get("gift_id") or "")
        reconfirm = bool(frame.get("reconfirm")) and bool(gifts) and bool(gift_id)
        gift_state: Dict[str, Any] = {"accepted": False, "marked": False}

        def strip_gift_mark(text: str) -> str:
            # 决定在**落库前**取走：agent.turn 会把归一后的正文写进 history 和库，
            # 事后只改 r.text 会让下一轮模型继续读到 [收下] 这种控制标记。
            acc, clean, marked = gift_decision(text)
            gift_state["accepted"] = acc
            gift_state["marked"] = marked
            return clean

        reconfirm_verdict: Optional[bool] = None   # 追认再判定的结果（True 收下 / False 仍不收）
        note = ""
        if reconfirm and npc_id:
            # 被婉拒后玩家又说了一句：先听懂它是不是在劝收下（判官），再按综合因素摇一次概率。
            # 不是劝（应声/道谢/聊别的）→ note 留空：当普通聊天，不动那张卡
            # （12-18 真机：一句「嗯，好的」被上一版当成劝，模型写了 [收下] 就把礼收下了）。
            judge = self._judge_persuade(self._agent(npc_id), gifts, text)
            if judge and judge.get("persuading"):
                reconfirm_verdict = self._roll_reconfirm(self._agent(npc_id), gifts, judge)
                note = (reconfirm_accept_note(gifts) if reconfirm_verdict
                        else reconfirm_refuse_note(gifts))
        elif gifts and gift_id:
            note = gift_note(gifts)
        # ---- NPC 向玩家赠礼（12-19）：普通回合才谈（没在送礼、不是结算、也不是追认） ----
        npc_gift_state: Dict[str, Any] = {"items": [], "allow": False, "armed": False}

        def strip_npc_gift_mark(text: str) -> str:
            from ..view import npc_gift as ng
            items, clean = ng.parse_mark(text)
            if items:
                npc_gift_state["items"] = items
            return clean

        if npc_id and not gifts and not reconfirm and not frame.get("synthetic"):
            gnote, gok = self._npc_gift_note(npc_id, text)
            if gnote:
                note = gnote
                npc_gift_state["armed"] = True
                npc_gift_state["allow"] = bool(gok)
        if note:
            prompt_text = prompt_text + "\n" + note
        if not npc_id:
            # 失败可见：不静默丢。给玩家的话要说人话，字段名留在日志里。
            self._log("[hub] 丢弃：player_message 缺 npc_id")
            return [protocol.error("", "先选一位道友，再说话")]
        if not frame.get("synthetic"):
            # 玩家在动作起手之后又说了话（这是普通发言，不是结算）：起手时的备稿已旧 → 作废
            self._drop_pregen(npc_id)
        self._turn_no += 1
        turn_id = f"t{self._turn_no}"     # 双手靠它把增量和最终那个气泡对上号
        sent = [0]
        pre: List[Dict[str, Any]] = []
        a0 = self._agent(npc_id)
        # 主动压缩：上下文窗口 205k，等"被截断"才压等于永远不压（真机摘要长期 0 字，历史一路全长）。
        # 超过这个条数就先折一次，让 covered 真正起作用（见 llm/service.py 的切片）。
        LONG_HISTORY = 40
        if (a0.needs_compress or len(a0.history) > LONG_HISTORY) and not a0.pending                 and self._compressor is not None:
            # 上一轮就"上下文满了"：不等玩家点，先替他把旧话折进摘要（被丢的进摘要而不是消失）
            a0.needs_compress = False
            pre.append(protocol.system_note(
                "上下文满了，先自动整理和这位的记忆…" if a0.needs_compress
                else "聊得够多了，先把旧话收进记忆…", npc_id))
            try:
                summary, covered, folded, err = self._compressor.compress(a0)
            except Exception as e:
                summary, covered, folded, err = "", a0.covered, 0, f"{type(e).__name__}: {e}"
            if folded > 0 and not err:
                a0.summary, a0.covered = summary, covered
                if self.chat_store is not None:
                    try:
                        self.chat_store.upsert_session(npc_id, summary=summary, covered_seq=covered)
                    except Exception as e:
                        self._log(f"[hub] {npc_id} 摘要落库失败（内存已生效）：{type(e).__name__}: {e}")
                self._log(f"[hub] {npc_id} 已自动回顾 {folded} 句 → 摘要 {len(summary)} 字")
                pre.append(protocol.system_note(f"已自动回顾 {folded} 句 → 摘要 {len(summary)} 字", npc_id))
            elif err:
                pre.append(protocol.system_note(f"自动整理没成：{err}", npc_id))

        def on_delta(piece: str) -> None:
            if sink is None:
                return
            if gift_id and self._is_recalled(gift_id):
                return     # 玩家已撤回：后面这些字（多半是"收下……"）不许再往屏幕上送
            sent[0] += 1
            sink(protocol.npc_append(npc_id, piece, sent[0], turn_id))

        if sink is not None:
            sink(protocol.npc_typing(npc_id, True, turn_id))
        # 结算回合（synthetic）才做“归因”校验：这类话一旦说成“你执意如此”，
        # 玩家看到的就是“明明她拒绝、却像是我拒绝”。校验放在落盘之前（agent.turn 内）。
        agent = self._agent(npc_id)
        cached = None
        if frame.get("synthetic"):
            try:
                cached = self.take_pregen(npc_id, str(frame.get("label") or ""), frame.get("verdict"))
            except Exception:
                cached = None
        if cached:
            # 命中预生成：不用等模型，立刻出话（玩家能感觉到"秒回"的只有这一处）。
            self._log(f"[pregen] {npc_id}/{frame.get('label')} 命中，直接用备稿")
            if sink is not None:
                sink(protocol.npc_append(npc_id, cached, 1, turn_id))
                sent[0] = 1
            r = agent.turn_cached(prompt_text, cached,
                                  role="sys" if frame.get("synthetic") else "user",
                                  store_text=text if prompt_text != text else None)
        else:
            r = agent.turn(
                prompt_text, attachments=frame.get("images"),
                on_delta=on_delta if sink is not None else None,
                role="sys" if frame.get("synthetic") else "user",
                store_text=text if prompt_text != text else None,
                validator=_attributes_to_player if frame.get("synthetic") else None,
                hint=("（重写：这件事是你自己没答应。只说你自己的态度，一到两句；"
                      "不许出现“你执意/你既已/你无意/你心神”这类替他定性的话。）"),
                normalize=(strip_gift_mark if (gifts and gift_id)
                           else (strip_npc_gift_mark if npc_gift_state["armed"] else None)),
                model_text=prompt_text if prompt_text != text else None)
        # 12-18：玩家在 NPC 开口前点了撤回（1~2 秒的窗口）——刚才那轮写下的（多半是"收下"）不算数：
        # 从内存历史与库里撤掉，改按"对方把礼收了回去"重说一句；也不再发 gift_resolve（卡已是 recalled）。
        recalled_gift = bool(gifts and gift_id and not reconfirm and self._is_recalled(gift_id))
        if recalled_gift and r.ok:
            self._undo_last_npc(agent, npc_id, r.text)
            shown_r = "（你把递出去的礼又收了回去）"
            note_r = ("（系统结算，不是玩家说的话，别复述也别引用；这一轮只回应这件事："
                      "对方把刚才那份礼（" + _gift_names(gifts) + "）又收了回去——你还没来得及收下，"
                      "东西回了他的手。按你的性子回一句（一愣、不解、无所谓、松口气都行）；"
                      "别说道谢、别问他还送不送，也不要写任何标记。）")
            r = agent.turn(note_r, role="sys", store_text=shown_r, model_text=note_r)
            self._log(f"[gift] {gift_id} 撤回落在 NPC 回话途中 → 那句「收下」撤回，按撤回重说")
        if sent[0]:
            self._log(f"[hub] {npc_id} 流式 {sent[0]} 段，共 {len(r.text)} 字")
        gift_frames: List[Dict[str, Any]] = []
        if reconfirm:
            # 追认的"收不收"是程序按综合因素掷出来的（reconfirm_verdict）——模型只负责把话说圆。
            # 没在劝（None）就不碰那张卡；掷了但模型没出词也不 resolve（卡保持原状，下次再说）。
            if reconfirm_verdict is None:
                self._log(f"[gift] {gift_id} 追认：这句没在劝收下 → 不发 resolve（当作普通聊天）")
            elif not r.ok:
                self._log(f"[gift] {gift_id} 追认判定={'收下' if reconfirm_verdict else '婉拒'}"
                          f" 但模型没出词 → 不发 resolve，卡保持原状")
            else:
                accepted = bool(reconfirm_verdict)
                self._log(f"[gift] {gift_id} 追认决定={'收下' if accepted else '婉拒'}")
                gift_frames.append(protocol.gift_resolve(gift_id, accepted, reconfirm=True))
        elif gifts and gift_id:
            if recalled_gift:
                # 已撤回：卡在双手那边已是 recalled 终态，不发 resolve（别再"婉拒/收下"一次）。
                self._log(f"[gift] {gift_id} 玩家已撤回 → 不发 resolve（撤回指令已同步到大脑）")
            else:
                accepted = bool(gift_state["accepted"]) and r.ok
                marked = bool(gift_state["marked"])
                if not marked:
                    self._log(f"[gift] {gift_id} 没给出收/拒标记 → 按婉拒（物品不动）")
                else:
                    self._log(f"[gift] {gift_id} 决定={'收下' if accepted else '婉拒'}")
                # 无论模型成功与否都要收口卡片：挂着待领取会让玩家永远不知道结果。
                gift_frames.append(protocol.gift_resolve(
                    gift_id, accepted, reason="" if marked else "没明说，按婉拒"))
        # ---- 赠礼卡进历史（12-19 用户："聊天的赠送记录看不到"）：明细 + 结果钉在这条消息上，
        # 回放（_history_frames）时才重新画得出那张卡。以前只存了文字，一关游戏/一翻页礼就没了。
        if self.chat_store is not None and gift_id:
            gs = ""
            if reconfirm:
                if reconfirm_verdict is not None and r.ok:
                    gs = "accepted" if reconfirm_verdict else "returned"
            elif recalled_gift:
                gs = "recalled"
            elif gifts:
                gs = "accepted" if (gift_state["accepted"] and r.ok) else "returned"
            if gs:
                try:
                    if reconfirm:
                        self.chat_store.set_gift_status(npc_id, gift_id, gs)
                    else:
                        self.chat_store.attach_gift(
                            npc_id, "sys" if frame.get("synthetic") else "user",
                            {"gift_id": gift_id, "status": gs, "items": list(gifts)})
                except Exception as e:
                    self._log(f"[gift] {gift_id} 赠礼落库失败（不影响本轮）：{type(e).__name__}: {e}")
        # ---- NPC 送出的礼（12-19）：标记已在 normalize（落库前）剥掉，这里只认"算不算数"。
        # 走的是和玩家送礼同一套卡：pending → 玩家点「收下/谢绝」→ npc_gift_answer → gift_resolve。
        npc_gift_items: List[Dict[str, Any]] = []
        if npc_gift_state["armed"] and r.ok and npc_gift_state["items"]:
            if not npc_gift_state["allow"]:
                self._log(f"[gift] {npc_id} 玩家讨要没掷中，但模型仍写了 [赠] → 不算数（标记已剥）")
            else:
                from ..view import npc_gift as ng
                inv = ng.inventory(getattr(agent, "bag", None))
                npc_gift_items = ng.validate(npc_gift_state["items"], inv)
                if not npc_gift_items:
                    self._log(f"[gift] {npc_id} [赠] 里写的都不在「随身之物」里 → 作废："
                              f"{npc_gift_state['items']}")
        if r.ok:
            self._log(f"[reply] {npc_id}：{r.text}")
            # 只发括号旁白的，等于没回话（真机 22:29 连着三条只有「（轻叹一声…）」）。
            # 提示词已在禁，但说归说；这里落一行可数，别再靠人眼发现。
            if not _spoken(r.text):
                self._log(f"[reply] {npc_id} 这条只有旁白没有话 → 计入空回，别当成正常回复")
            # 玄学填空与替玩家定性：两种反复出现、但靠采样才能看清发生率的毛病。
            # 只在命中时落一行，方便按轮统计——**不再为单次样本改措辞**（真机对照证明越加规则越差）。
            hw = [w for w in ("道不同", "道心", "参悟", "机缘", "心性") if w in r.text]
            ba = [w for w in ("你犹豫", "你心下", "你不敢", "你没胆", "你既无意") if w in r.text]
            if hw or ba:
                self._log(f"[quality] {npc_id} "
                          + (f"玄学填空×{len(hw)}（{('、'.join(hw))}）" if hw else "")
                          + ("；" if hw and ba else "")
                          + (f"替玩家定性×{len(ba)}（{('、'.join(ba))}）" if ba else ""))
        if sink is not None:
            for f in pre:
                sink(f)
        if sink is not None:
            # 收尾这一行要在正式气泡上屏之前：留着它，玩家会看到"正在输入"压在完成的气泡下面。
            sink(protocol.npc_typing(npc_id, False, turn_id))
        # scheduler 接缝：将来这里排队/加锁/节流，Phase 0 直接回
        if not r.ok:
            who = r.model or "模型"
            self._log(f"[hub] {npc_id} 这轮没出词：{r.error}")
            # 礼物也要收口：模型失败不等于玩家该永远看着一张“待领取”的卡。
            return gift_frames + [protocol.system_note(f"{who} 没回话：{r.error}", npc_id)]
        if getattr(r, "truncated", 0) > 0:
            # 截断式丢旧话只该发生一次：记下它，下一句开口前先折进摘要。
            # 用结构化字段而不是 note 文案——文案是给玩家看的、会改（曾把 "上下文满了"
            # 改成诚实的人话，若靠文案判断自动压缩就悄悄废了）。
            self._agent(npc_id).needs_compress = True
        reply_frame = protocol.npc_reply(npc_id, r.text, msg_id=turn_id)
        if npc_gift_items:
            gid = "ng" + turn_id          # 同轮唯一；卡片与这一批物品钉在一起
            reply_frame["msg_kind"] = protocol.GIFT
            reply_frame["gifts"] = npc_gift_items
            reply_frame["gift_id"] = gid
            # 不写 gift_status：gift 渲染器缺省给 pending —— 和玩家送礼那张卡同一个状态，
            # 双手那边 pending 的非玩家侧卡片就画「收下 / 谢绝」。
            self._npc_gift_at[npc_id] = self._turn_no
            self._log(f"[gift] {npc_id} 送玩家：{_gift_names(npc_gift_items)}（{gid}）待玩家定夺")
            if self.chat_store is not None:
                try:
                    self.chat_store.attach_gift(npc_id, "npc", {
                        "gift_id": gid, "status": "pending", "items": npc_gift_items})
                except Exception as e:
                    self._log(f"[gift] {gid} NPC 赠礼落库失败（不影响本轮）：{type(e).__name__}: {e}")
        out = gift_frames + [reply_frame] \
            + ([] if sink is not None else pre)
        if r.note:
            out.append(protocol.system_note(r.note, npc_id))
        # 顶栏那条"上下文 xx%"每回合跟着刷新——玩家看的是现值，不是上一轮的旧数
        out.append(self.emit_usage(npc_id, r))
        return out

    def _models_edit(self, k: str, frame: Dict[str, Any], npc_id: str) -> List[Dict[str, Any]]:
        if self._models is None:
            self._log(f"[hub] 收到 {k} 但大脑没接模型清单")
            return [protocol.system_note("模型清单没接上", npc_id)]
        if k == protocol.REQ_SET_MODEL:
            err = self._models.set_active(str(frame.get("id", "")))
            note = protocol.system_note(err, npc_id) if err else self._switch_note(frame)
        elif k == protocol.REQ_MODEL_SAVE:
            err, entry = self._models.save(frame.get("entry") or {})
            if err:
                self._log(f"[hub] 档位保存被拒：{err}")
                note = protocol.system_note(f"没存进去：{err}", npc_id)
            else:
                note = protocol.system_note(f"已保存「{entry.get('label', '')}」", npc_id)
        else:
            rid = str(frame.get("id", ""))
            label = (self._models.get(rid) or {}).get("label", rid)
            err = self._models.delete(rid)
            note = protocol.system_note(err or f"已删除「{label}」", npc_id)
        out: List[Dict[str, Any]] = [note]
        lst = self.models_frame()
        if lst is not None:
            out.append(lst)
        return out

    def _prompts_edit(self, k: str, frame: Dict[str, Any],
                      npc_id: str) -> List[Dict[str, Any]]:
        """提示词改完的产物 = 一行回执 + 新的清单帧（和档位那条链同一个形状）。

        清单帧必发：`persona.<npc>` 是**保存才出现**的行，不重推界面就少一行，
        玩家会以为"新建人设没生效"。
        """
        st = self._store()
        key = str(frame.get("key", ""))
        who = str(frame.get("npc_id", "") or npc_id)
        if k == protocol.REQ_PROMPT_SAVE:
            body = str(frame.get("text", ""))
            was = st.allowance(key) if st.is_edited(key) else BASE_ALLOWANCE
            err = st.write(key, body)
            note = f"已保存「{key}」（{len(body)} 字），下一句就生效"
            if err:
                note = f"没存进去：{err}"
            else:
                cap = allowance_for(len(body))
                if cap > was:
                    note += f"；本段上限自动扩到 {cap} 字"
                if len(body) > 400:
                    warn = self._budget_warn(body)
                    if warn:
                        note += "；" + warn
        else:
            err = st.reset(key)
            if err:
                note = f"没恢复成：{err}"
            else:
                back = len(st.text(key).strip())
                note = (f"已把「{key}」恢复出厂（内置 {back} 字）" if back
                        else f"已把「{key}」恢复出厂（这段默认不拼）")
        self._log(f"[hub] 提示词 {k}：{key} → {note}")
        return [protocol.system_note(note, who), self.prompts_frame(who)]

    def _budget_warn(self, body: str) -> str:
        """提示词不限字数，但**代价要说破**：这段每轮都重发，太大会把对话预算挤光。
        在这里（保存那一刻）提醒比每轮提醒有用 —— 玩家还来得及换个档位或删两段。"""
        if self._models is None:
            return ""
        entry = self._models.active() or {}
        cap = budget_chars(entry)
        if cap <= 0 or len(body) * 2 < cap:
            return ""
        return (f"这一段占了当前档位（{entry.get('label', '?')}）预算 {cap} 字的 "
                f"{len(body) * 100 // cap}%，对话会被挤掉 —— 要更大的窗口就换档位")

    def _compress(self, npc_id: str) -> List[Dict[str, Any]]:
        """点顶栏"上下文 xx%"→ 把该 NPC 的旧对话折进摘要。全程可见：进行中/成功/失败都有回执。"""
        if not npc_id:
            return [protocol.system_note("先选一位道友，再压记忆")]
        a = self._agents.get(npc_id)
        if a is None or (not a.history and not a.summary):
            return [protocol.system_note("还没和这位聊过，没什么可压", npc_id)]
        if a.pending:
            return [protocol.system_note("这位正在整理记忆，稍等一句", npc_id)]
        if self._compressor is None:
            return [protocol.system_note("模型清单没接上，压不了记忆", npc_id)]
        a.pending = True
        out: List[Dict[str, Any]] = [protocol.system_note("正在整理和这位的记忆…", npc_id),
                                     self.emit_usage(npc_id, pending=True)]
        try:
            summary, covered, folded, err = self._compressor.compress(a)
        except Exception as e:
            summary, covered, folded, err = "", a.covered, 0, f"{type(e).__name__}: {e}"
        a.pending = False
        if err:
            self._log(f"[hub] {npc_id} 压缩失败：{err}")
            out.append(protocol.system_note(f"记忆没压成：{err}", npc_id))
            out.append(self.emit_usage(npc_id))
            return out
        if folded <= 0:
            out.append(protocol.system_note("最近就是全部，没什么可压", npc_id))
            out.append(self.emit_usage(npc_id))
            return out
        a.summary, a.covered = summary, covered
        if self.chat_store is not None:
            try:
                self.chat_store.upsert_session(npc_id, summary=summary, covered_seq=covered)
            except Exception as e:
                self._log(f"[hub] {npc_id} 摘要落库失败（内存已生效）：{type(e).__name__}: {e}")
        self._log(f"[hub] {npc_id} 记忆压缩：折进 {folded} 条 → 摘要 {len(summary)} 字")
        out.append(protocol.system_note(
            f"已回顾前 {folded} 句，压成 {len(summary)} 字摘要（聊天记录本身没删）", npc_id))
        out.append(self.emit_usage(npc_id))
        return out

    def categories_frame(self) -> Dict[str, Any]:
        """名录帧。没接分类服务也回一份空的（不静默——界面据此知道可以建分类了）。"""
        rows = []
        if self.categories is not None:
            try:
                rows = self.categories.list_categories()
            except Exception as e:
                self._log(f"[hub] 分类名录读取失败：{type(e).__name__}: {e}")
        return protocol.categories(rows)

    def _categories_edit(self, k: str, frame: Dict[str, Any],
                         npc_id: str) -> List[Dict[str, Any]]:
        """分类写操作的产物 = 一行回执 + 新名录帧（和档位/提示词那条链同一形状）。
        失败不许静默：ValueError 转成玩家看得见的文案；成功也逐条说清改了什么。
        """
        svc = self.categories
        if svc is None:
            return [protocol.system_note("分类名录没接上", npc_id)]
        name = str(frame.get("name", ""))
        try:
            if k == protocol.REQ_CATEGORY_LIST:
                return [self.categories_frame()]
            if k == protocol.REQ_CATEGORY_CREATE:
                r = svc.create_category(name)
                note = f"已建分类「{r['name']}」"
            elif k == protocol.REQ_CATEGORY_DELETE:
                r = svc.delete_category(name)
                note = (f"已删分类「{r['name']}」" if r.get("deleted")
                        else f"分类「{r['name']}」本来就不在")
            elif k == protocol.REQ_CATEGORY_ADD:
                r = svc.add_members(name, frame.get("items"), str(frame.get("source") or "manual"))
                note = f"「{name}」加了 {r['added']} 人（现在 {r['count']} 人）"
            elif k == protocol.REQ_CATEGORY_REMOVE:
                r = svc.remove_member(name, str(frame.get("npc_id", "")))
                note = (f"已把 {frame.get('npc_id', '')} 从「{name}」移出，"
                        "并记一笔——下次导入要你确认才回来" if r.get("removed")
                        else f"{frame.get('npc_id', '')} 本来就不在「{name}」")
            else:  # REQ_CATEGORY_IMPORT
                r = svc.import_members(name, frame.get("candidates"), frame.get("confirm"))
                bits = [f"「{name}」刷新：新拉 {len(r['added'])} 人"]
                if r["need_confirm"]:
                    bits.append(f"{len(r['need_confirm'])} 人你曾删过，要点确认才回来")
                if r["skipped"]:
                    bits.append(f"跳过 {r['skipped']} 位（已在册）")
                note = "；".join(bits)
            self._log(f"[hub] 分类 {k}：{note}")
            out: List[Dict[str, Any]] = [protocol.system_note(note, npc_id)]
            # 导入带墓碑待确认：把名单也下发，C# 据此弹确认浮层（不静默、不丢候选）
            if k == protocol.REQ_CATEGORY_IMPORT:
                f = self.categories_frame()
                f["need_confirm"] = r["need_confirm"]
                f["category"] = name
                out.append(f)
            else:
                out.append(self.categories_frame())
            return out
        except (ValueError, TypeError) as e:
            self._log(f"[hub] 分类 {k} 被拒：{e}")
            return [protocol.system_note(f"没办成：{e}", npc_id), self.categories_frame()]

    def _chat_dir_edit(self, k: str, frame: Dict[str, Any]) -> List[Dict[str, Any]]:
        info = self._settings.chat_dir_info(log=self._log)
        if k == protocol.REQ_CHAT_DIR_SET:
            err = self._settings.set_chat_dir(str(frame.get("path", "")), log=self._log)
            if err:
                return [protocol.system_note(f"目录没改：{err}"), self.chat_dir_frame()]
            info = self._settings.chat_dir_info(log=self._log)
            note = (f"聊天目录已改到 {info['path']} —— 新记录从这里起生效，"
                    "旧记录留在原目录（要搬就整份拷走）")
            return [protocol.system_note(note), self.chat_dir_frame()]
        return [self.chat_dir_frame()]

    def chat_dir_frame(self) -> Dict[str, Any]:
        info = self._settings.chat_dir_info(log=self._log)
        return protocol.chat_dir(info["path"], info["default"],
                                 bool(info.get("is_default", True)), info.get("hint", ""))

    def _switch_note(self, frame: Dict[str, Any]) -> Dict[str, Any]:
        """切换成功也要说话：档位没密钥时现在就讲，别等玩家发完一句才发现它不回。"""
        entry = self._models.active() or {}
        label = str(entry.get("label", ""))
        ok, why = self._models.ready(entry)
        return protocol.system_note(f"已切到 {label}" if ok else f"已切到 {label}，但{why}",
                                    str(frame.get("npc_id", "")))
