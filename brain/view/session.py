"""view.session —— 一帧进来，"该画什么"出去。

双手（将来的 C#）只做两件事：把玩家输入编成帧、把收到的 Block 画出来。
所以这里把整条视图链（渲染器 + 消息流 + 左栏摘要）跑完，只把结果下发。
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

from brain.transport import protocol
from brain.transport.hub import BrainHub, _gift_names
from brain.view.outcome import Outcome
from hands.UI.Contacts import ConversationList
from hands.UI.Contacts.list import preview_from_blocks
from hands.UI.Messages import default_registry
from hands.UI.Messages.base import Message
from hands.UI.transcript import Transcript


class ViewSession:
    def __init__(self, hub: BrainHub, log: Callable[..., None] = print, toolbox=None,
                 registry=None):
        self._hub = hub
        self._log = log
        self.toolbox = toolbox
        self.transcript = Transcript(registry=registry if registry is not None else default_registry(log),
                                     log=log)
        self.contacts = ConversationList(log=log)
        self._world = ""
        # 长任务（导入世界观 / 手动压缩）的在途标记：防连点重复排队。
        # 导入会追加写 world.extend，同一勾选连点两次就写两遍；压缩连点也没意义。
        # key 用帧种类（导入不按 npc，压缩按 npc_id，各压各的互不挡）。
        self._busy_jobs: set = set()

    # 会等模型、不该堵在读循环里的请求帧。和 EV_PLAYER_MESSAGE 同一套 defer 机制：
    # 先推可见回执，再把慢活丢进 worker。加新帧只需往这里登记。
    _LONG_TASKS = frozenset({protocol.REQ_MOD_INTEL_IMPORT, protocol.REQ_COMPRESS})

    @staticmethod
    def _long_task_key(kind: str, frame: Dict[str, Any]) -> tuple:
        return (kind, str(frame.get("npc_id", "")) if kind == protocol.REQ_COMPRESS else "")

    @staticmethod
    def _long_task_note(kind: str) -> str:
        if kind == protocol.REQ_MOD_INTEL_IMPORT:
            return "正在把模组整理成设定，要等一会儿，写好了会告诉你——其间可以照常说话"
        return "正在整理和这位的记忆，稍等——其间可以照常说话"

    def boot(self) -> List[Dict[str, Any]]:
        """连上先推一帧：功能盒条目与模型档位都由大脑给，面板里不许写死名字。"""
        if self.toolbox is not None:
            # 补种要赶在列条目之前：内置新增动作是按 key 补进内存的，但 boot 只读一次，
            # 晚了这一局面板上就少一格（要等下次重连）。这里调一次是幂等的。
            flush = getattr(self.toolbox, "flush_seeds", None)
            if callable(flush):
                flush()
        actions = self.toolbox.entries() if self.toolbox is not None else []
        m = self._hub.models_frame() or {}
        frame = protocol.boot(actions, m.get("models"), m.get("active", ""),
                              m.get("default_context", 0), m.get("context_range"))
        rows = self.contacts.known_rows()
        self._log(f"[view] 下发 boot：{len(actions)} 个动作，"
                  f"{len(frame.get('models') or [])} 档模型（当前 {frame.get('active') or '未选'}）"
                  + (f"，{len(rows)} 位认识的人" if rows else ""))
        out = [frame]
        if rows:
            # 双手重连后不必等下一次 15 秒扫描才有左列
            out.append(protocol.contacts(rows))
        # 提示词页跟着 boot 推一份：界面打开时不必等一次往返，改完再靠 prompt_list 刷新
        out.append(self._hub.prompts_frame(""))
        # 聊天目录现值：设置页一打开就有初值（未设置时显示默认路径）
        out.append(self._hub.chat_dir_frame())
        # 分类名录跟着 boot 推一份：左栏筛选胶囊连上即有，不必等玩家点一次请求
        out.append(self._hub.categories_frame())
        return out

    def on_frame(self, frame: Dict[str, Any], emit=None, defer=None) -> List[Dict[str, Any]]:
        """双手来一帧 → 需要下发给双手的若干帧。

        两种用法，同一套逻辑：
        - 不传 `emit`/`defer`（回环、单测）：攒一个列表返回，回合就地跑完 —— 老口径不变；
        - 传了（真机 WS）：能立刻画的**立刻**推出去（玩家那句、"正在输入"、每一段增量），
          把等模型的脏活交给 `defer`。少了这套推送，玩家那句会憋到模型说完才上屏 ——
          回车后那几秒界面一片安静，看起来就像没发出去。
        `defer(work)` 里的 `work` 可能在工作线程执行，所以 `emit` 必须线程安全（由传输层保证）。

        **传了 emit 之后，返回值就没人接了**（传输层只信 emit）——哪条分支忘了 send，
        那条帧就在真机上凭空消失（contacts 帧就这么丢过一次，harness 抓的）。
        """
        out: List[Dict[str, Any]] = []
        push = emit if emit is not None else out.append

        def send(frames: List[Dict[str, Any]]) -> None:
            for f in frames:
                push(f)

        def sink_out(f: Dict[str, Any]) -> None:
            # hub 的流式回调（sink）：npc_typing / npc_append 本身是 chrome，_emit 原样放行；
            # 但 sink 里也有 system_note（「先把旧话收进记忆…」「已自动回顾 N 句」这类自动压缩提示）
            # ——它不经渲染就拍到 C#，界面只认得 ui_render 的 Block → 真机「收到不认识的帧：system_note」。
            # 所以 sink 也走 _emit（与 handle 返回值同一条渲染链）。
            send(self._emit(f))

        kind = protocol.kind(frame)

        if kind == protocol.REQ_RUN_ACTION:
            picked = self._pick(frame)
            if picked is None:
                self._log("[view] 动作由界面自行处理，无帧下发")
                return out
            k = protocol.kind(picked)
            if k == protocol.EV_PLAYER_MESSAGE:
                # 一句玩家话 → 直接进 hub 推回合
                return self.on_frame(picked, emit, defer)
            if k in (protocol.EV_FILL_TEXT, protocol.EV_SYSTEM_NOTE):
                # fill（半句台词回填）/ system_note（本地回执）→ 只给 UI
                # 渲染，不进 hub（hub 不认识这些帧，别让它瞎跑）
                send(self._show(picked))
                return out
            # ---- 原生动作帧（exec_native_action）----
            # 只做三件事：玩家那句上屏 → 帧发给 C# 弹游戏面板 → 一句等待提示。
            # **刻意不跑 LLM 回合**：玩家此刻还没在游戏面板里选，NPC 抢先说"好呀"
            # 会和面板里的真实结果打脸（真机：聊天里答应、论道界面显示拒绝）。
            # NPC 的回应等玩家操作完、下一句话再触发。
            nid = str(picked.get("npc_id") or "")
            say = str(picked.get("say") or "").strip()
            if say and nid:
                send(self._show(protocol.player_message(nid, say)))
            send([picked])
            label = str(picked.get("label") or picked.get("action_key") or "动作")
            # 用第三人称旁白而不是「系统提示」：玩家要的是「他在等我」的在场感。
            # 也不能让 NPC 说「我答应」——面板里答不答应由游戏数值决定，
            # 提前表态就会和面板结果打脸（真机：聊天里答应、论道界面显示拒绝）。
            # 原来写「他等着你先在界面上做选择」——真机上游戏常常几秒内就自己结算完，
            # 玩家还没点、NPC 已经开口，这句承诺了不存在的等待（2026-12-16 录像）。
            # 只陈述"界面开了"，不承诺等待。
            send(self._show(protocol.system_note(
                f"（{label}界面已开。）", nid)))
            # 动作一起手就并行准备"答应/拒绝"两版：结算通常还有 4~6 秒，够写完。
            try:
                self._hub.pregenerate(nid, label)
            except Exception as e:
                self._log(f"[view] 预生成没起来（不影响正常回复）：{type(e).__name__}")
            return out

        if kind == protocol.EV_NATIVE_ACTION_END:
            # 游戏内置动作结束了（C# 的 OnEnd 钩子回传）。
            # 这是 NPC 唯一该说话的时刻：面板已关、结果已定，不会和界面打脸。
            nid = str(frame.get("npc_id", "") or "").strip()
            label = str(frame.get("label", "") or "动作")
            if not nid:
                return out
            # 一次动作的全部说法都走 outcome.py：判定、上屏、喂模型、记经历各一句，
            # 口径只在那里定一次（2026-12-14：拒绝被写成"发生了"就是因为这里只写了成功那一支）。
            oc = Outcome.parse(frame)
            self._log(oc.debug())
            # 记一笔经历：这是"动作真的走完"的唯一时刻，比点下去那一刻准。
            # 成败跟着走——被拒的那次若也记成「玩家来找我双修」，长期记忆会变成"我们双修过"。
            self._hub.note_events(nid, [{"month": 0, "text": oc.event_text()}])
            shown = oc.shown()
            synthetic = protocol.player_message(nid, shown, synthetic=True)
            synthetic["model_text"] = oc.note()
            # 结算帧带上结局与动作名：hub 据此去取预生成稿（命中就不调模型）
            synthetic["verdict"] = oc.verdict
            synthetic["label"] = label

            def run_end_turn() -> None:
                for produced in self._hub.handle(synthetic, sink=sink_out):
                    send(self._emit(produced))

            if defer is None:
                run_end_turn()
            else:
                defer(run_end_turn)
            return out

        if kind == protocol.EV_NATIVE_GIFT_DONE:
            # 玩家走游戏自己的赠礼面板送完了：引擎已经判定收/拒，这里只让 NPC 针对**结果**说句话。
            # 与 exec_native_action 同理：事实来自引擎，不许模型倒推成"他一定很喜欢"。
            nid = str(frame.get("npc_id", "") or "").strip()
            summary = str(frame.get("summary", "") or "").strip()
            if not nid or not summary:
                self._log("[gift] 原生赠礼事件缺 npc_id/summary → 跳过（不发回合）")
                return out
            self._hub.note_events(nid, [{"month": 0, "text": "玩家当面赠了你东西（游戏已结算）。"}])
            shown = protocol.player_message(nid, "（赠礼已办结。）", synthetic=True)
            shown["model_text"] = ("游戏里的赠礼刚结束，客观结果：" + summary
                                   + "。按这个事实和你自己的性子回一句，不要另编过程，"
                                   "也不要替玩家下结论。")

            def run_gift_turn() -> None:
                for produced in self._hub.handle(shown, sink=sink_out):
                    send(self._emit(produced))

            if defer is None:
                run_gift_turn()
            else:
                defer(run_gift_turn)
            return out

        if kind == protocol.EV_NPC_GIFT_ANSWER:
            # 玩家在 NPC 送来的礼卡上点了「收下 / 谢绝」。流程和玩家送礼同一套：
            #   这侧回 gift_resolve(gid, accepted) → 双手按卡片挂在哪一侧判方向（npc 侧 = 反向转移）
            # 然后让 NPC 对玩家的表态接一句（合成结算回合，像 native_gift_done 那样）。
            nid = str(frame.get("npc_id", "") or "").strip()
            gid = str(frame.get("gift_id", "") or "").strip()
            accepted = bool(frame.get("accepted"))
            if not nid or not gid:
                self._log("[gift] npc_gift_answer 缺 npc_id/gift_id → 跳过")
                return out
            # 先把结算帧发出去（chrome → 原样推）：双手那边立即转移 + 卡片改状态
            send(self._emit(protocol.gift_resolve(gid, accepted)))
            try:
                store = getattr(self._hub, "chat_store", None)
                if store is not None:
                    store.set_gift_status(nid, gid, "accepted" if accepted else "returned")
            except Exception as e:
                self._log(f"[gift] {gid} 表态落库失败（不影响本轮）：{type(e).__name__}: {e}")
            nm = ""
            for b in self.transcript.blocks:
                if str(getattr(b, "gift_id", "") or "") == gid and getattr(b, "items", None):
                    nm = _gift_names(b.items)
                    break
            if accepted:
                shown_text = "（你收下了对方送的" + (nm or "礼") + "。）"
                model_text = ("（系统结算，不是玩家说的话：你送他的" + (nm or "东西") + "，他收下了。"
                              "按你的性子应一句——欣慰、淡淡叮嘱、或故作不以为意都行；不要写任何标记。）")
            else:
                shown_text = "（你谢绝了对方的礼。）"
                model_text = ("（系统结算，不是玩家说的话：你送他的" + (nm or "东西") + "，他谢绝了、没收。"
                              "按你的性子回一句——不以为意、有点失落、把东西收回都行；"
                              "别恼羞成怒，不要写任何标记。）")
            self._hub.note_events(nid, [{"month": 0,
                                         "text": ("玩家收下了你送的" if accepted else "玩家谢绝了你送的")
                                                 + (nm or "礼") + "。"}])
            shown = protocol.player_message(nid, shown_text, synthetic=True)
            shown["model_text"] = model_text

            def run_gift_answer() -> None:
                for produced in self._hub.handle(shown, sink=sink_out):
                    send(self._emit(produced))

            if defer is None:
                run_gift_answer()
            else:
                defer(run_gift_answer)
            return out

        if kind == protocol.EV_LOAD_HAPPENED:
            # 读档：hub 那边回滚草稿 + 清内存 agent；这一层把屏幕上还没固化的气泡也撤掉，
            # 否则玩家看着"已回到存档时刻"的回执、屏幕上却还挂着上一局的对话。
            for produced in self._hub.handle(frame):
                send(self._emit(produced))
            world = str(frame.get("world", "") or "").strip()
            if world:
                self._world = world   # hub 已按这个 world 换绑，别让下一条 npc_list 再"换一次档"
            nb = self.transcript.clear()
            nc = self.contacts.clear()
            self.contacts.restore(self._persisted_rows())
            if nb or nc:
                self._log(f"[view] 读档撤掉 {nb} 条气泡 / {nc} 位联系人（库里留下的是存档时刻的）")
            # 名录跟着档走：读档可能换了档（hub 已 bind_world + categories.set_world）——
            # 把这一档的分类名录重推一份，否则界面还拿着上一档/空名录（12-19 用户点名）。
            send([self._hub.categories_frame()])
            return out

        if kind == protocol.REQ_NPC_LIST:
            send(self._sync_known(frame))
            return out

        if kind == protocol.REQ_OPEN_NPC:
            nid = str(frame.get("npc_id", ""))
            if nid:
                self.contacts.open(nid)
            send(self._emit_contacts())
            if nid:
                # 微信行为：点开就把这个存档里聊过的翻出来，不用等玩家滚
                send(self._history_frames(nid, 0))
            return out

        if kind == protocol.REQ_HISTORY:
            nid = str(frame.get("npc_id", ""))
            send(self._history_frames(nid, int(frame.get("before_seq") or 0),
                                       int(frame.get("limit") or 100)))
            return out

        if kind == protocol.EV_PLAYER_MESSAGE:
            send(self._show(frame))                     # 玩家那句先上屏，不等模型
            npc = str(frame.get("npc_id", "") or "").strip()
            if self.contacts.is_dead(npc):
                # 死者只可单向留言：落库 + 可见回执，不跑模型 turn（不会有 NPC 回话/打字态）。
                for produced in self._hub.dead_message(frame, npc):
                    send(self._emit(produced))
                return out

            def run_turn() -> None:
                # 走 _emit：hub 这轮产的是 npc_reply / system_note，得先渲染成 Block 才轮到双手画。
                # sink 里那些（typing / append）已经是 chrome，原样推——两条路别混成一条。
                for produced in self._hub.handle(frame, sink=sink_out):
                    send(self._emit(produced))

            if defer is None:
                run_turn()
            else:
                defer(run_turn)                         # 模型那一段排到后面，读循环立刻回来
            return out

        if kind == protocol.EV_SYSTEM_NOTE:
            # 双手本地的回执（未接线的动作等）：只上屏，**不许下大脑**——大脑不认识它，
            # 发过去只会换回一条"未知帧类型"，把真正的提示盖掉。
            send(self._show(frame))
            return out

        if kind in self._LONG_TASKS:
            # 导入世界观（≤150s 上游生成）/ 手动压缩（等模型）：原地跑会堵住读循环，
            # 那几秒连"玩家那句上屏"都排队，界面看起来像整个模组卡死。
            # 和聊天同构：能立刻画的先推，慢活丢 defer 的 worker。
            key = self._long_task_key(kind, frame)
            if key in self._busy_jobs:
                # 连点保护：在途就只回一句可见的，不重复排队（导入重复跑会写两遍 world.extend）。
                send(self._emit(protocol.system_note("正在处理上一件，稍等就好", str(frame.get("npc_id", "")))))
                return out
            if defer is None:
                # 回环/单测没有 worker：保持老契约，同步跑完返回（行为逐字不变）。
                for produced in self._hub.handle(frame):
                    send(self._emit(produced))
                return out

            self._busy_jobs.add(key)
            send(self._emit(protocol.system_note(self._long_task_note(kind),
                                                 str(frame.get("npc_id", "")))))

            def run_long_task() -> None:
                # work 在工作线程执行；emit 由传输层保证线程安全（ws.py）。
                try:
                    for produced in self._hub.handle(frame):
                        send(self._emit(produced))
                except Exception as e:
                    # 失败不许静默：worker 的异常只会进日志，玩家那边要看到结果。
                    self._log(f"[view] 长任务 {kind} 没跑完：{type(e).__name__}: {e}")
                    send(self._emit(protocol.system_note(
                        f"处理没成：{type(e).__name__}: {e}", str(frame.get("npc_id", "")))))
                finally:
                    self._busy_jobs.discard(key)   # 异常路径也要清，否则永远显示"正在处理"

            defer(run_long_task)
            return out

        # 其它帧一律交给 hub：它必定给一条可见回执，不在这里发明第二套判断
        for produced in self._hub.handle(frame):
            send(self._emit(produced))
        return out

    def _emit(self, frame: Dict[str, Any]) -> List[Dict[str, Any]]:
        """装饰帧（模型清单）原样下发——它是画在框上的，不是消息；其余走渲染链上屏。"""
        return [frame] if protocol.is_chrome(frame) else self._show(frame)

    def _maybe_reset_world(self, frame: Dict[str, Any]) -> List[Dict[str, Any]]:
        """换存档检测：双手在 npc_list 里带上玩家 unitID 作为存档身份。返回要补发的帧。

        判据是「新旧都非空且不同」才清内存——
          · 空串 = 双手没探到身份（世界没加载），绝不清档（宁漏不可误删）；
          · 首个非空 world 只绑不清（刚连上，内存本就该是空的）。
        清的是内存（agents/transcript/contacts），聊天记录在库里：
        再回到这个存档时按 world 原样恢复（hub.bind_world + 按需回放）。
        大脑重启、同档重连也走一次绑定：内存空着，库里的记忆要接回来。

        **绑/换档后必须补发一份分类名录**（categories.json 一档一份，hub.bind_world 里
        `categories.set_world` 已经换了档）：不补的话界面还拿着 boot 时那份（未绑档的
        unknown 名录 = 各分类空）——玩家进存档后要再点一次「刷新关系」分类里才有人
        （12-19 用户点名）。返回值就是这一帧（可能为空列表）。
        """
        extra: List[Dict[str, Any]] = []

        def _bound() -> None:
            extra.append(self._hub.categories_frame())

        world = str(frame.get("world", "") or "").strip()
        if not world:
            return extra
        if not self._world:
            self._world = world
            self._hub.bind_world(world)
            self.contacts.restore(self._persisted_rows())
            self._log(f"[view] 存档身份 {world}（首次上报，接库不清洗）")
            _bound()
            return extra
        if world == self._world:
            if not self._hub.is_bound(world):
                self._hub.bind_world(world)
                self.contacts.restore(self._persisted_rows())
                self._log(f"[view] 大脑重连接回存档 {world}")
                _bound()
            return extra
        old = self._world
        self._world = world
        na = self._hub.bind_world(world)
        nb = self.transcript.clear()
        nc = self.contacts.clear()
        nr = self.contacts.restore(self._persisted_rows())
        self._log(f"[view] 换存档 {old}→{world}：清 {na} 个内存会话 / {nb} 条消息 / "
                  f"{nc} 位联系人（库里 {nr} 位的老对话已接回左列）")
        _bound()
        return extra

    def _persisted_rows(self) -> List[Dict[str, Any]]:
        store = getattr(self._hub, "chat_store", None)
        if store is None:
            return []
        try:
            return store.sessions()
        except Exception as e:
            self._log(f"[view] 读库内会话清单失败（左列等扫描回填）：{type(e).__name__}: {e}")
            return []

    def _history_frames(self, npc_id: str, before_seq: int, limit: int = 100) -> List[Dict[str, Any]]:
        """从库里翻这一位的聊天记录 → 渲染成 Block → history 帧（双手前插）。"""
        try:
            got = self._hub.history_rows(npc_id, before_seq, limit)
        except Exception as e:
            self._log(f"[view] 读 {npc_id} 的历史失败：{type(e).__name__}: {e}")
            return [protocol.system_note(f"翻不出旧记录：{e}", npc_id)]
        if got is None:
            if before_seq:
                return [protocol.system_note("这个存档的聊天库没接上，翻不了更早", npc_id)]
            return []
        rows = got["rows"]
        blocks: List[Any] = []
        for r in rows:
            role = str(r.get("role") or "")
            if role == "sys":
                # 游戏事件（论道结束等）：回放成系统行，不许画成玩家自己说的话
                side = protocol.SIDE_SYSTEM
                f = protocol.player_message(npc_id, r["text"], synthetic=True)
            elif role == "user":
                side = protocol.SIDE_PLAYER
                f = protocol.player_message(npc_id, r["text"])
            else:
                side = protocol.SIDE_NPC
                f = protocol.npc_reply(npc_id, r["text"])
            gift = r.get("gift") if isinstance(r.get("gift"), dict) else None
            if side != protocol.SIDE_SYSTEM:
                if gift and gift.get("items"):
                    # 赠礼卡（12-19）：和当时发出去的帧同一个形状（gift 渲染器 → bubble + card）
                    f["msg_kind"] = protocol.GIFT
                    f["gifts"] = gift["items"]
                    f["gift_id"] = str(gift.get("gift_id") or "")
                    f["gift_status"] = str(gift.get("status") or "accepted")
                else:
                    f["msg_kind"] = protocol.IMAGE if r.get("items") else protocol.TEXT
            if r.get("items"):
                f["images"] = r["items"]
            for b in self.transcript.registry.render(Message(f["msg_kind"], side, f)):
                b.npc_id = npc_id
                blocks.append(b)
        oldest = int(rows[0]["seq"]) if rows else int(before_seq or 0)
        return [protocol.history(npc_id, [b.to_wire() for b in blocks],
                                 bool(got["has_more"]), oldest)]

    def _sync_known(self, frame: Dict[str, Any]) -> List[Dict[str, Any]]:
        extra = self._maybe_reset_world(frame)   # 绑/换档时附带的新分类名录帧（可能为空）
        # 玩家自己那行资料（名字/境界/宗门…）：双手每 15 秒带一次，变了才落。
        if isinstance(frame.get("player"), list):
            self._hub.set_player_facts(frame["player"])
        items = frame.get("npcs")
        if not isinstance(items, list):
            self._log(f"[view] npc_list 的 npcs 不是数组（{type(items).__name__}）→ 不并表，回当前清单")
            return extra + self._emit_contacts()
        stat = self.contacts.sync_known(items)
        changed = 0
        with_facts = 0
        for it in items:
            if not isinstance(it, dict):
                continue
            nid = str(it.get("id", "") or "").strip()
            facts = protocol.as_facts(it.get("facts"))
            if facts:
                with_facts += 1
            bag = it.get("bag") if isinstance(it.get("bag"), list) else None
            if nid and self._hub.note_npc(nid, str(it.get("name", "")),
                                          str(it.get("relation", "")), facts, bag=bag):
                changed += 1
            # 经历随 npc_list 一起来（只在该位**有新事**时才带，平时不带 —— 通讯录 15 秒一刷，
            # 每人一份流水账会把这一帧撑爆）。去重交给库，这里只管转交。
            if nid and isinstance(it.get("events"), list):
                self._hub.note_events(nid, it["events"])
        if stat["added"] or changed:
            # 双手每 15 秒重报同一份名单，没变化也打一行就成了拿日志当心跳刷。
            # 首次连接必然 added 非 0，所以"有变化才说"不会把上线这件事弄哑。
            self._log(f"[view] 认识的人并上来了：新增 {stat['added']}、改动 {changed}、"
                      f"带游戏资料 {with_facts} 位、左列共 {stat['total']} 条")
        return extra + self._emit_contacts()

    def _emit_contacts(self) -> List[Dict[str, Any]]:
        rows = self.contacts.known_rows()
        return [protocol.contacts(rows)] if rows else []

    def _pick(self, frame: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        npc_id = str(frame.get("npc_id", ""))
        key = str(frame.get("key", ""))
        if self.toolbox is None:
            self._log("[view] 未接动作清单 → 给可见回执而不是静默")
            return protocol.system_note("功能盒还没接上", npc_id)
        return self.toolbox.pick(npc_id, key)

    def _show(self, frame: Dict[str, Any]) -> List[Dict[str, Any]]:
        blocks = self.transcript.ingest(frame)
        if not blocks:
            return []
        conv = self.contacts.ingest(frame, blocks)
        summary = preview_from_blocks(blocks) if conv is not None else ""
        return [protocol.ui_render(str(frame.get("npc_id", "")), protocol.sender_side(frame),
                                   summary, [b.to_wire() for b in blocks],
                                   str(frame.get("msg_id", "") or ""))]
