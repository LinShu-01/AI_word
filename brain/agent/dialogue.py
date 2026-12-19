"""agent.dialogue —— 一个 NPC 的对话回合（大脑最小核）。

记忆就是这个类唯一的资产：`history` 是一条条经历（用户说的、自己回的）。
"说什么"由注入的 `engine` 决定——没注入就是占位回复（Phase 0 的闭环测试和没配模型时的兜底），
注入了 `LLMService` 就吃真模型。回合逻辑不知道对面是模型还是函数，加/换模型因此不动这里。

**失败不留假记忆**：模型没回话时，玩家那句留在历史里（他确实说过），但不写一条编造的回复，
否则下一轮模型会把自己没说过的话当成自己说的。
"""
from __future__ import annotations
import inspect
from typing import Any, Dict, List, Optional

from brain.llm.base import Reply


class DialogueAgent:
    def __init__(self, npc_id: str, persona: str = "", engine: Any = None,
                 persist: Any = None):
        self.npc_id = npc_id
        self.persona = persona or npc_id
        # 关系词（道侣/师傅/仇人…）：话语追认算"底子"要用（见 view/gift_persuade.py）
        self.relation = ""
        self.engine = engine
        self.history: List[Dict[str, Any]] = []   # 最小记忆：{role, text, items?}
        # 双手探来的客观资料（性别/境界/宗门…）。玩家没写人设时它是唯一的角色信息。
        self.facts: Dict[str, str] = {}
        # NPC 的「随身之物」结构化表（双手随 npc_list 带来的 bag：item_name/count/grade/icon）。
        # facts["随身之物"] 是同一份快照给人看的字；这里是给 NPC 赠礼（明细要带图标/品阶）用的。
        self.bag: List[Dict[str, Any]] = []
        # 记忆压缩水位（见 llm/compressor.py）：summary 覆盖 history 前 covered 条。
        # 落盘水位（seq）在库里，内存里这份只数条目——恢复时未覆盖段已截好。
        self.summary = ""
        self.covered = 0
        # 游戏日志里"这位自己经历过的事"（`chat_store.events`，与对话分表）。
        # 它不是谁说的话，所以不进 history —— 只拼进 system 的一段。
        self.events: List[Dict[str, Any]] = []
        # 玩家在这局里的样子（名字/境界/宗门…）。由双手探来、hub 广播给每个 agent。
        # 空 = 还没探到：那就只写"关于玩家"那段文字，不编身份。
        self.player_facts: Dict[str, str] = {}
        self.last_usage = -1     # 上一轮实发/预算（顶栏百分比在没新回合时的现值）
        self.needs_compress = False   # 上一轮被截断过 → 下一句开口前先自动折一次摘要
        self.pending = False     # 压缩进行态：防连点把同一批消息压两遍
        self._persist_fail = ""
        self._takes_cache: Dict[str, bool] = {}
        # 每条真实发生的消息写库一次（hub 接线）。落盘失败不许崩聊天。
        self._persist = persist

    def restore(self, summary: str, msgs: List[Dict[str, Any]]) -> None:
        """重进存档：从库里捞回模型记忆（摘要 + 未覆盖原文）。
        covered 归 0 —— 恢复段整体在摘要之外，水位数的是**本次内存里**被摘要盖住的条数。"""
        self.summary = summary or ""
        self.covered = 0
        out: List[Dict[str, Any]] = []
        for m in msgs:
            raw = str(m.get("role") or "")
            role = raw if raw in ("user", "npc", "sys") else ("npc" if raw else "npc")
            e: Dict[str, Any] = {"role": role, "text": str(m.get("text", ""))}
            if m.get("items"):
                e["items"] = m["items"]
            out.append(e)
        self.history = out

    def _save(self, role: str, text: str, items: Optional[List[Dict[str, Any]]] = None) -> None:
        if self._persist is None:
            return
        try:
            self._persist(role, text, items or [])
        except Exception as e:
            # 失败可见但不带走聊天：这一句内存里还在，只是没落盘
            self._persist_fail = f"{type(e).__name__}: {e}"

    def set_facts(self, facts: Dict[str, str]) -> bool:
        """资料变了才返回 True（变了才打日志，别每 15 秒刷一行）。"""
        new = {str(k).strip(): str(v).strip() for k, v in (facts or {}).items()
               if str(k).strip() and str(v).strip()}
        if new == self.facts:
            return False
        self.facts = new
        return True

    def set_identity(self, name: str = "", relation: str = "") -> bool:
        """双手报来真身后改人设。返回是否真的变了（调用方据此决定要不要打日志）。

        关系要带上：模型知道"这是徒弟"和只知道"这是李秋水"，回话的分寸完全不同。
        """
        persona = (name or "").strip() or self.npc_id
        rel = (relation or "").strip()
        if rel and rel not in ("陌生", "None"):
            persona = f"{persona}（与玩家是{rel}）"
            self.relation = rel
        else:
            self.relation = ""
        if persona == self.persona:
            return False
        self.persona = persona
        return True

    def turn(self, player_text: str, attachments: Optional[List[Dict[str, Any]]] = None,
             on_delta: Any = None, role: str = "user",
             store_text: Optional[str] = None,
             validator: Any = None, hint: str = "", normalize: Any = None,
             model_text: Optional[str] = None) -> Reply:
        """`on_delta` 给了就把流式回调一路传到模型客户端（界面要边到边画）。

        历史里仍然只记**整句**：一段一段塞进去会让下一轮模型把自己没说过的半句当成说过的。
        """
        items = [i for i in (attachments or []) if isinstance(i, dict)]
        # role="sys"：这一句是程序替游戏事件造的，不是玩家打的字（见 protocol.player_message）。
        # 对模型它仍然算"这一轮的输入"，但记忆和库里要留下"这是事件"的身份，回放才不会
        # 画成玩家气泡（2026-12-14 用户点名：分清谁发的）。
        # store_text：落库/进历史的那份（人话）。player_text 只用于**这一轮**的模型输入——
        # 游戏事件帧带着给模型的指令与数值，那些不该变成以后每轮都在念的旧记忆。
        kept = player_text if store_text is None else store_text
        entry: Dict[str, Any] = {"role": role, "text": kept}
        if items:
            entry["items"] = items
        self.history.append(entry)
        # 先落盘：模型没回话它也是"确实发生过"的事实（和失败不留假记忆同一条纪律）
        self._save(role, kept, items)
        # 模型看的是临时副本：舞台指示/客观结果只在这一轮出现，历史与库里仍是玩家可见正文。
        model_history = self.history
        if model_text is not None:
            model_history = list(self.history)
            model_history[-1] = dict(entry)
            model_history[-1]["text"] = str(model_text)
        reply = self._compose_reply(player_text, len(items), on_delta, history=model_history)
        # normalize 在历史/落库之前跑：赠礼的 [收下]/[婉拒] 是控制标记，不是 NPC 说出口的话。
        # 事后从 r.text 剥只会改屏幕，库和下一轮喂给模型的 history 里仍留着标记。
        if reply.ok and normalize is not None:
            reply.text = str(normalize(reply.text))
        # 校验不过就再要一遍——**在落盘之前**。落盘后重写只能改屏幕，改不了记忆和库
        # （2026-12-16：先写后重写，历史里仍是那句“你执意如此”）。
        if reply.ok and validator is not None and hint:
            try:
                bad = bool(validator(reply.text))
            except Exception:
                bad = False
            if bad:
                again = self._compose_reply(hint)
                if again.ok and normalize is not None:
                    again.text = str(normalize(again.text))
                if again.ok and again.text.strip() and not validator(again.text):
                    reply = again
        if reply.ok:
            # 记入自己这句（持久经历，后续回合可见）
            self.history.append({"role": "npc", "text": reply.text})
            self._save("npc", reply.text)
        return reply

    def turn_cached(self, player_text: str, reply_text: str, role: str = "sys",
                    store_text: Optional[str] = None) -> Reply:
        """用预生成好的回复走完一轮（不再调模型）。

        记账与 turn 完全一致：这句（role=sys 的系统结算）入历史并落库，
        回复也入历史并落库——差别只在回复是现成的，不是现生成的。
        """
        kept = player_text if store_text is None else store_text
        self.history.append({"role": role, "text": kept})
        self._save(role, kept, [])
        self.history.append({"role": "npc", "text": reply_text})
        self._save("npc", reply_text)
        return Reply(text=reply_text)

    def preview(self, text: str) -> Reply:
        """只组装一次、不落历史也不落库（预生成用）。

        与 turn 的区别：turn 会把这句当玩家发言记下来；预生成的两版是"备选稿"，
        不能污染记忆——真用哪一版由结算时决定。
        在**副本**上拼、不往 self.history 里塞了再删：备稿跑在后台线程，
        同一时刻玩家可能正发话，往共享列表里 append/del 会把那一轮的记录删掉。
        """
        hist = list(self.history)
        hist.append({"role": "sys", "text": text})
        return self._compose_reply(text, history=hist)

    def retry_with_hint(self, hint: str) -> Reply:
        """带着一句额外要求重写一遍（不入历史、不落库）。

        用途：结算回合里，模型把"她没答应"写成"你执意如此"——这类归因靠提示词约束不干净
        （真机反复出现，离线又复现不了，是采样概率）。命中后由调用方再要一遍。
        """
        before = len(self.history)
        self.history.append({"role": "user", "text": hint})
        try:
            return self._compose_reply(hint)
        finally:
            del self.history[before:]

    def _takes(self, name: str) -> bool:
        """老注入方（测试假引擎）不认识新键：按签名探测，宁可漏传摘要也不炸回合。
        不用 try/TypeError 兜底——那会把引擎**内部**的 TypeError 当成"不认识参数"，整回合重跑一遍。"""
        # 缓存必须**按参数名**存：原先只存一个布尔，查过 summary 之后再问 events
        # 会直接沿用上一个答案，于是把 events 塞给不认识的引擎 → 整回合 TypeError。
        if name in self._takes_cache:
            return self._takes_cache[name]
        try:
            sig = inspect.signature(self.engine.reply)
            ok = name in sig.parameters or any(
                p.kind == p.VAR_KEYWORD for p in sig.parameters.values())
        except (TypeError, ValueError):
            ok = True
        self._takes_cache[name] = ok
        return ok

    def _compose_reply(self, player_text: str, n_images: int = 0, on_delta: Any = None,
                       history: Optional[List[Dict[str, Any]]] = None) -> Reply:
        if self.engine is not None:
            hist = self.history if history is None else history
            # npc_id 要传下去：玩家能在设置里给某一位单写人设，不传就只能全员共用兜底那段。
            # facts 也要传：通讯录里探到的境界/宗门是模型唯一能抓住的"我是谁"。
            # summary/covered 是压缩后的长期记忆。
            if self._takes("summary"):
                # events 按签名探测再传：老引擎不认识就把整回合炸掉，宁可少带这段经历。
                extra = {"events": self.events} if self._takes("events") else {}
                if self._takes("player_facts"):
                    extra["player_facts"] = self.player_facts
                return self.engine.reply(self.persona, hist, npc_id=self.npc_id,
                                         facts=self.facts, on_delta=on_delta,
                                         summary=self.summary, covered=self.covered, **extra)
            return self.engine.reply(self.persona, hist, npc_id=self.npc_id,
                                     facts=self.facts, on_delta=on_delta)
        # ★ 占位：没接引擎（没配模型 / 单测）时也要给一句像人的话，而不是空结果。
        # 附件计数出现在占位回复里，是为了能断言"附件真穿越了传输"——不是给用户看的功能。
        seen = len([h for h in self.history if h["role"] == "user"])
        tail = f"（还看到 {n_images} 张图）" if n_images else ""
        return Reply(text=f"（{self.persona}·占位回复 第{seen}句）我听见你说：{player_text}{tail}")
