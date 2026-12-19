"""赠送功能契约：意向单 → NPC 收拒 → 真实转移 → 撤回/过期/原生旁路。

除了 Python 侧的行为断言，也钉 C# 接线的关键形状：字面测试只防改漏，
真正的行为仍要靠 journal 里的真机冒烟清单。
"""
from pathlib import Path

from brain.agent.dialogue import DialogueAgent
from brain.llm.base import Reply
from brain.transport import protocol
from brain.transport.hub import (BrainHub, gift_decision, gift_note,
                                reconfirm_accept_note, reconfirm_refuse_note)
import brain.transport.hub as hub_mod
from brain.view import ViewSession
from hands.UI.Messages import Message, default_registry
from hands.UI.Messages.gift import render

ROOT = Path(__file__).resolve().parents[1]
GIFT_FRAMES = [{"item_name": "九转丹", "count": 2}]


def source(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


class _Engine:
    """只回固定那句话的引擎，用来看模型到底收到了什么、记忆里留下了什么。"""

    def __init__(self, text: str = "东西我收下了。", error: str = ""):
        self.text = text
        self.error = error
        self.calls = []

    def reply(self, persona, history, npc_id="", facts=None, on_delta=None, **kwargs):
        self.calls.append({"history": list(history), "kwargs": dict(kwargs)})
        return Reply(text=self.text, error=self.error, model="测试档")


def _hub(tmp_path, engine, npc="李秋水"):
    logs, saved = [], []

    def persist(role, text, items):
        saved.append((role, text))

    hub = BrainHub(log=lambda *a: logs.append(" ".join(str(x) for x in a)), engine=engine)
    hub._agents[npc] = DialogueAgent(npc, engine=engine, persist=persist)
    return hub, logs, saved


def test_gift_frame_is_its_own_render_key():
    f = protocol.player_message("李秋水", "收好", gifts=GIFT_FRAMES, gift_id="g1")
    assert f["msg_kind"] == protocol.GIFT
    assert f["gifts"] == GIFT_FRAMES and f["gift_id"] == "g1"
    assert protocol.is_chrome(protocol.gift_resolve("g1", True)) is True
    assert protocol.native_gift_done("李秋水", "已收下 2 件")["event"] == "native_gift_done"


def test_gift_message_renders_caption_and_one_card_without_leaking_fields():
    f = protocol.player_message("李秋水", "收好", gifts=GIFT_FRAMES, gift_id="g1")
    blocks = render(Message("gift", f["side"], f))
    assert [(b.role, b.side) for b in blocks] == [("bubble", "player"), ("card", "player")]
    assert "九转丹×2" in blocks[1].text
    card = blocks[1].to_wire()
    assert card["gift_id"] == "g1" and card["gift_status"] == "pending"
    # 普通气泡不许因为加了礼物字段就多出两个空键（C# 和回放历史都吃过这个亏）
    assert set(blocks[0].to_wire()) == {"role", "side", "text", "items", "npc_id"}


def test_decision_uses_last_mark_and_strips_it_from_the_body():
    acc, clean, marked = gift_decision("先[婉拒]吧，算了[收下]\n[收下]")
    assert acc is True and marked is True and "[" not in clean
    acc, clean, marked = gift_decision("这件我不要")
    assert acc is False and marked is False and clean == "这件我不要"
    note = gift_note(GIFT_FRAMES)
    assert "九转丹" in note and "2" in note
    assert "[收下]" in note and "[婉拒]" in note   # 两个选项都要给模型，别诱导它只会收


def test_hub_accepts_gift_and_strips_the_mark_before_memory(tmp_path):
    eng = _Engine("好，我收下。[收下]")
    hub, logs, saved = _hub(tmp_path, eng)
    out = hub.handle(protocol.player_message(
        "李秋水", "收好", gifts=GIFT_FRAMES, gift_id="g1"))
    resolve = [f for f in out if f["event"] == protocol.EV_GIFT_RESOLVE]
    reply = [f for f in out if f["event"] == protocol.EV_NPC_REPLY]
    assert len(resolve) == 1 and resolve[0]["accepted"] is True
    assert resolve[0]["gift_id"] == "g1"
    assert len(reply) == 1 and "[收下]" not in reply[0]["text"]
    assert all("[收下]" not in text for _, text in saved), saved
    assert any("九转丹×2" in c["history"][-1]["text"] for c in eng.calls), eng.calls


def test_missing_mark_defaults_to_decline_with_a_reason(tmp_path):
    hub, logs, _ = _hub(tmp_path, _Engine("这东西我看看就好。"))
    out = hub.handle(protocol.player_message(
        "李秋水", "送你", gifts=GIFT_FRAMES, gift_id="g2"))
    resolve = next(f for f in out if f["event"] == protocol.EV_GIFT_RESOLVE)
    assert resolve["accepted"] is False
    assert "没明说" in resolve["reason"]
    assert any("按婉拒" in line for line in logs)


def test_failed_model_still_closes_the_card(tmp_path):
    eng = _Engine("", error="上游没回话")
    hub, logs, _ = _hub(tmp_path, eng)
    out = hub.handle(protocol.player_message(
        "李秋水", "送你", gifts=GIFT_FRAMES, gift_id="g3"))
    kinds = [f["event"] for f in out]
    assert protocol.EV_GIFT_RESOLVE in kinds, out
    assert next(f for f in out if f["event"] == protocol.EV_GIFT_RESOLVE)["accepted"] is False
    assert kinds[-1] == protocol.EV_SYSTEM_NOTE, kinds


class _JudgeEngine(_Engine):
    """带"判官客户端"的假引擎：_models/_client 是 hub._judge_persuade 认的两个口子。"""

    def __init__(self, reply_text: str, judge_text: str = ""):
        super().__init__(reply_text)
        self.judge_text = judge_text
        self.judge_calls = []
        outer = self

        class _Client:
            def chat(self, entry, messages, key, on_delta=None):
                outer.judge_calls.append(messages)
                return Reply(text=outer.judge_text)

        class _Models:
            def active(self): return {"id": "x", "label": "判官档", "context_window": 65536, "model": "m"}
            def ready(self, e): return True, ""
            def key_for(self, mid): return "k"

        self._client = _Client()
        self._models = _Models()


def test_persuade_judge_parses_one_line_and_refuses_garbage():
    from brain.view.gift_persuade import parse_judge
    j = parse_judge("1|72|点中她卡在瓶颈正缺固本丹药")
    assert j == {"persuading": True, "power": 72, "why": "点中她卡在瓶颈正缺固本丹药"}
    j = parse_judge("0|55|只是应了一声")
    assert j["persuading"] is False and j["power"] == 0      # 没在劝 → 说服力一律归零
    assert parse_judge("她说：好的。") is None                # 看不懂 → None（当没在劝）


def test_persuade_chance_rises_with_factors_and_power_and_never_certain():
    """综合因素只做底子；真正拉高的是"说到点子上"（说服力），且封顶不到十成。"""
    from brain.view.gift_persuade import base_chance, accept_chance
    lover, _ = base_chance("上官惜雪（与玩家是道侣）", "亲近", GIFT_FRAMES)
    stranger, _ = base_chance("", "泛泛", GIFT_FRAMES)
    enemy, _ = base_chance("仇人", "仇视", GIFT_FRAMES)
    assert lover > stranger > enemy
    assert accept_chance(lover, 90) > accept_chance(lover, 20) > accept_chance(lover, 0)
    assert accept_chance(lover, 100) <= 0.90, "再说得动心也不能保证百分百"


def test_reconfirm_small_talk_does_not_touch_the_card(tmp_path):
    """玩家只是应了一声：复现 12-18 22:13 真机（一句「嗯，好的」把六品筑基丹收下了）。

    判官判"没在劝" → 当普通聊天，不动卡，也不往提示词里塞追认指示。
    """
    eng = _JudgeEngine("嗯。", "0|0|只是应了一声，没有劝")
    hub, logs, saved = _hub(tmp_path, eng)
    out = hub.handle(protocol.player_message(
        "李秋水", "嗯，好的", gifts=GIFT_FRAMES, gift_id="g1", reconfirm=True))
    assert all(f["event"] != protocol.EV_GIFT_RESOLVE for f in out), out
    assert any("没在劝" in line for line in logs), logs[-4:]
    # 喂给模型的最后一句就是玩家原话：没追加任何"改口/收下"的舞台指示
    assert eng.calls[-1]["history"][-1]["text"] == "嗯，好的"
    assert any("判官" not in (m["content"]) for m in eng.judge_calls[-1]), eng.judge_calls[-1]


def test_reconfirm_persuaded_win_accepts_the_gift(tmp_path, monkeypatch):
    # 说到点子 + 掷中 → 收下。裁决由程序掷（不是模型写 [收下] 定死的）。
    monkeypatch.setattr(hub_mod.random, "random", lambda: 0.0)
    eng = _JudgeEngine("罢了，既是你这般说，我便收下。", "1|85|说中她卡在瓶颈正缺固本丹药")
    hub, logs, saved = _hub(tmp_path, eng)
    out = hub.handle(protocol.player_message(
        "李秋水", "你正卡在瓶颈，这丹固本培元，正合用，收下吧",
        gifts=GIFT_FRAMES, gift_id="g1", reconfirm=True))
    resolves = [f for f in out if f["event"] == protocol.EV_GIFT_RESOLVE]
    assert len(resolves) == 1 and resolves[0]["accepted"] is True
    assert resolves[0]["gift_id"] == "g1" and resolves[0]["reconfirm"] is True
    assert any("追认概率" in l and "→ 收下" in l for l in logs), logs[-5:]
    last = eng.calls[-1]["history"][-1]["text"]
    assert "改口收下" in last and "[收下]" not in last    # 结果写给模型，不再让它自己写标记
    assert all("改口收下" not in t for _, t in saved)       # 舞台指示不进库


def test_reconfirm_persuaded_but_roll_loses_still_refuses(tmp_path, monkeypatch):
    # 在劝、但没说到点上/没掷中：还是不发（resolve accepted=False 把卡维持在 returned）。
    monkeypatch.setattr(hub_mod.random, "random", lambda: 0.999)
    eng = _JudgeEngine("心领了，这丹你留着自己用吧。", "1|25|只说了句收下吧，没给理由")
    hub, logs, _ = _hub(tmp_path, eng)
    out = hub.handle(protocol.player_message(
        "李秋水", "收下吧", gifts=GIFT_FRAMES, gift_id="g1", reconfirm=True))
    r = next(f for f in out if f["event"] == protocol.EV_GIFT_RESOLVE)
    assert r["accepted"] is False and r["reconfirm"] is True
    assert "没说到你心上" in eng.calls[-1]["history"][-1]["text"]


class _SeqEngine(_Engine):
    """按调用次序一句一句回（看"撤回后重说"这种多次调用的测试）。"""

    def __init__(self, texts):
        super().__init__(texts[0])
        self._texts = list(texts)
        self._n = 0

    def reply(self, persona, history, npc_id="", facts=None, on_delta=None, **kwargs):
        t = self._texts[min(self._n, len(self._texts) - 1)]
        self._n += 1
        self.calls.append({"history": list(history), "kwargs": dict(kwargs)})
        return Reply(text=t, model="测试档")


def test_gift_recall_frame_is_synced_to_the_brain(tmp_path):
    """12-18：撤回要同步给大脑（新增 gift_recall 帧）；hub 记下墓碑、回 []、留一行日志。"""
    hub, logs, _ = _hub(tmp_path, _Engine("嗯。"))
    f = protocol.gift_recall("李秋水", "g9")
    assert f["event"] == protocol.EV_GIFT_RECALL and f["npc_id"] == "李秋水" and f["gift_id"] == "g9"
    assert hub.handle(f) == []
    assert "g9" in hub._recalled_gifts
    assert any("撤回同步 g9" in l for l in logs), logs[-3:]


def test_recall_during_the_turn_drops_the_accepting_reply(tmp_path):
    """撤回同步到大脑：NPC 那轮还在说的 1~2 秒里玩家点了撤回 → 那句「收下」不许留下。

    12-18 用户："让撤回事件同步到大脑侧，避免 NPC 在那 1~2 秒内还口头说'收下'"。
    做法：刚写下的回复从内存历史与库里撤掉，按"对方把礼收了回去"重说一句；也不再发 resolve。
    """
    from brain.storage.chat_store import ChatStore
    logs = []
    eng = _SeqEngine(["好，我收下。[收下]", "咦……怎么又收回去了？那便当我没说。"])
    st = ChatStore("1001", log=lambda *a: None, root=tmp_path)
    hub = BrainHub(log=lambda *a: logs.append(" ".join(str(x) for x in a)),
                   engine=eng, chat_store=st, compressor=None)
    hub.world = "1001"
    hub.handle(protocol.gift_recall("a", "g1"))      # 撤回帧先到（玩家在回话途中点的）
    out = hub.handle(protocol.player_message("a", "", gifts=GIFT_FRAMES, gift_id="g1"))
    assert all(f["event"] != protocol.EV_GIFT_RESOLVE for f in out), "已撤回不许再发 resolve"
    reply = [f for f in out if f["event"] == protocol.EV_NPC_REPLY]
    assert len(reply) == 1 and reply[0]["text"] == "咦……怎么又收回去了？那便当我没说。"
    assert any("撤回落在 NPC 回话途中" in l for l in logs), logs[-4:]
    # 第二次调用才是按撤回说的；喂给模型的提示词里写着"又收了回去"
    assert len(eng.calls) == 2
    assert "又收了回去" in eng.calls[1]["history"][-1]["text"]
    # 历史 + 库里都不留那句「收下」（不然下一轮模型会以为自己真收过）
    hist = [h["text"] for h in hub._agents["a"].history]
    assert not any("收下" in t for t in hist), hist
    rows, _ = st.messages("a")
    assert not any("收下" in r["text"] for r in rows), [r["text"] for r in rows]
    assert rows[-1]["role"] == "npc" and rows[-1]["text"].startswith("咦")
    assert any("收了回去" in r["text"] for r in rows), [r["text"] for r in rows]
    st.close()


def test_csharp_recall_button_syncs_the_recall_to_the_brain():
    p = source("csharp/ui/Painter.cs")
    pr = source("csharp/bridge/Protocol.cs")
    assert 'EvGiftRecall = "gift_recall"' in pr
    assert "public static string GiftRecall(string npcId, string giftId)" in pr
    assert "Protocol.GiftRecall(npcId, gid)" in p
    at = p.index("GiftCards.Recall(gid);")
    assert at < p.index("Protocol.GiftRecall(npcId, gid)") < p.index("_log, 0);", at),         "撤回同步必须落在同一个撤回按钮回调里、紧跟 GiftCards.Recall 之后"


def test_reconfirm_notes_tell_the_result_without_markers():
    a = reconfirm_accept_note(GIFT_FRAMES)
    r = reconfirm_refuse_note(GIFT_FRAMES)
    assert "九转丹×2" in a and "改口收下" in a and "不要写任何标记" in a
    assert "九转丹×2" in r and "还是不收" in r and "不要写任何标记" in r


def test_native_gift_gets_a_reply_without_a_second_transfer(tmp_path):
    eng = _Engine("既已收下，便多谢了。")
    hub, logs, _ = _hub(tmp_path, eng)
    session = ViewSession(hub, log=lambda *a: logs.append(" ".join(str(x) for x in a)))
    sent = []
    session.on_frame(protocol.native_gift_done(
        "李秋水", "已收下 2 件、婉拒 0 件"), emit=sent.append)
    assert any("已收下 2 件" in c["history"][-1]["text"] for c in eng.calls), eng.calls
    assert all(f["event"] != protocol.EV_GIFT_RESOLVE for f in sent), sent
    assert any(f["event"] == protocol.EV_UI_RENDER for f in sent), sent


# ---- C# 接线：只钉真实分支，不钉排版空格 ----

def test_csharp_protocol_carries_gift_id_and_both_events():
    p = source("csharp/bridge/Protocol.cs")
    assert 'EvGiftResolve = "gift_resolve"' in p
    assert 'EvNativeGiftDone = "native_gift_done"' in p
    assert '"msg_kind", "gift"' in p
    assert 'f["gifts"]' in p and 'f["gift_id"] = giftId' in p
    b = source("csharp/bridge/Block.cs")
    assert 'Json.Str(d, "gift_id"' in b and 'Json.Str(d, "gift_status"' in b


def test_csharp_only_transfers_on_accept_and_blocks_late_or_twice():
    p = source("csharp/ui/Painter.cs")
    assert 'if (key == "gift_pick")' in p
    assert 'Protocol.PlayerMessage(_active, text, gifts, gid)' in p
    assert 'if (accepted)' in p and 'PropsTransfer.Give(' in p
    assert 'GiftCards.IsRecalled(gid)' in p and 'GiftCards.IsExpired(gid)' in p
    assert 'if (!GiftCards.Claim(gid))' in p
    assert 'GiftCards.Register(gid, GameDayProbe.Current()' in p


def test_recalled_gift_can_never_be_accepted_again():
    """撤回过的礼物，就没有任何 NPC 还能收下的可能（连话语追认也不行）。

    12-18 用户提醒："物品如果被我撤回了，那么也没有什么 npc 能收的可能了"。
    撤回是墓碑不是状态，三道闸都在 C#：
    1) 撤回按钮只在 pending 卡上，一点立刻 `_recalled.Add(gid)`；
    2) 晚到的 resolve（哪怕 accepted）进 TakeGiftResolve 第一道就撞 IsRecalled → 拒绝转移；
    3) 话语追认：SendInput 附 reconfirm 前核 `!IsRecalled`；Reopen 也拒绝墓碑卡。
    """
    p = source("csharp/ui/Painter.cs")
    g = source("csharp/ui/GiftCards.cs")
    assert "_recalled.Add(gid)" in g and "_recalled.Contains(gid)" in g
    assert 'b.GiftStatus == "pending"' in p and "GiftCards.Recall(gid)" in p,         "撤回入口只在 pending 卡上"
    take = p[p.index("private void TakeGiftResolve(Frame f)"):]
    take = take[:take.index("private void RememberReturned")]
    assert take.index("GiftCards.IsRecalled(gid)") < take.index("if (accepted)"),         "晚到的 accept 必须在转移之前先被撤回墓碑拦掉"
    assert "!GiftCards.IsRecalled(rec.Gid) && !GiftCards.IsExpired(rec.Gid)" in p,         "撤回/过期过的卡不许附话语追认"
    assert "if (_recalled.Contains(gid) || _expired.Contains(gid)) return false;" in g,         "Reopen 不许复活墓碑卡"


def test_csharp_inventory_transfer_uses_engine_split_and_rolls_back():
    t = source("csharp/GameAdapter/PropsTransfer.cs")
    assert 'PropsProbe.Call(fromData, "CostPropItem", 10001' in t
    assert 'PropsProbe.Call(toData, "RewardPropMoney"' in t
    assert 'PropsProbe.Call(fromDp, "DelProps", p.Sole, p.Take)' in t
    import re
    assert not re.search(r"\.propsCount\s*=\s*take\b", t)   # 注释里那句警告不算
    assert '先只读规划再落刀' in t
    assert '转移失败，已回滚' in t
    # 12-19 双向：NPC→玩家走同一个 Move，只换 from/to（Give=Move(false,…)，GiveFromNpc=Move(true,…)）
    assert 'GiveFromNpc(' in t and 'Move(true,' in t and 'Move(false,' in t


def test_csharp_native_watcher_observes_without_mutating():
    w = source("csharp/GameAdapter/NativeGiftWatcher.cs")
    assert 'UnitActionRoleGive' in w and '"OnEnd"' in w
    assert 'Protocol.NativeGiftDone(' in w
    assert 'global::HarmonyLib.Harmony(HarmonyId)' in w
    r = source("csharp/app/Runtime.cs")
    assert 'NativeGiftWatcher.Install(log)' in r and 'NativeGiftWatcher.Uninstall()' in r


def test_csharp_gift_cards_expire_and_forget_nothing():
    c = source("csharp/ui/GiftCards.cs")
    assert 'ExpireDays = 3' in c
    assert '_expired.Add(gid)' in c and '_claimed.Clear()' in c
    picker = source("csharp/ui/GiftPickerPanel.cs")
    assert 'Cols = 4' in picker and 'Rows = 3' in picker
    assert 'int slot = i;' in picker   # 十二格共享循环变量：不拷就全点最后一格


def test_csharp_block_reads_item_name_not_plain_name():
    # 根因回归：明细唯一键是 item_name，只读 name 会把名字吞成 ?，明明收下却转移失败。
    b = source("csharp/bridge/Block.cs")
    assert 'Json.Str(m, "item_name", "")' in b
    assert 'Json.Str(m, "name", "?")' in b          # 旧帧兜底仍在
    assert b.index('"item_name"') < b.index('Json.Str(m, "name", "?")')


def test_csharp_reconfirm_reopens_and_guards_forged_gids():
    p = source("csharp/ui/Painter.cs")
    assert 'bool reconfirm = Json.Flag(f.Data, "reconfirm", false)' in p
    assert 'GiftCards.Reopen(gid' in p
    # 追认必须核对"这张卡确实在本会话被退回过"，不能凭空造 gid 转走东西
    assert 'rec.Gid != gid' in p and '防伪造 transfer' in p
    assert 'PlayerMessageReconfirm(_active, text, reconfirmGifts, reconfirmGid)' in p
    c = source("csharp/ui/GiftCards.cs")
    assert 'internal static bool Reopen(' in c and '_claimed.Remove(gid)' in c
    assert '_recalled.Contains(gid) || _expired.Contains(gid)' in c   # 墓碑卡不救
    pr = source("csharp/bridge/Protocol.cs")
    assert 'PlayerMessageReconfirm(' in pr and '{ "reconfirm", true }' in pr
    assert '"msg_kind", "text"' in pr   # 追认帧仍是普通气泡，不画新卡


def test_csharp_panel_centered_and_canvas_drops_to_game_layer():
    """面板回正中 + Canvas 降到游戏相机层（12-19 两全方案定稿）。
    用户要「游戏详情浮层盖住聊天」→ 必须降层（Overlay 恒定盖住相机 UI，详情翻不过来）。
    12-18 曾因降层后 Mask(order=10400)吃点击而回退 Overlay，那是二选一的错法：
    12-19 改为降层 + ClickPriority 补丁（重排射线命中），详情盖聊天与按钮能点同时成立。"""
    p = source("csharp/ui/Painter.cs")
    # ① 面板居中：不再有左移常量与负位移
    assert 'PanelLeftShift' not in p
    assert 'panel.anchoredPosition = Vector2.zero;' in p
    # ② Canvas 降层：探正交 UI 相机 → ScreenSpaceCamera + 低 order；否则 Overlay 兜底
    assert 'GameUiSortOrder = 1' in p
    assert 'RenderMode.ScreenSpaceCamera' in p
    assert '_canvas.sortingOrder = GameUiSortOrder;' in p
    assert 'RenderMode.ScreenSpaceOverlay' in p and '_canvas.sortingOrder = NormalSortOrder;' in p
    assert 'AIWord.GameAdapter.GameCameraProbe.FindUiCamera(UiKit.Layer, _log)' in p
    assert 'if (uiCam != null)' in p
    assert '_canvas.worldCamera = uiCam;' in p
    # ③ 相机探测只读正交 + 探不到返回 null（防 12-15 坐标崩的降级）
    probe = source("csharp/GameAdapter/GameCameraProbe.cs")
    assert 'internal static Camera FindUiCamera(' in probe
    assert 'cam.orthographic' in probe and 'Sees(cam, uiLayer)' in probe
    assert 'return null' in probe


def test_click_priority_patch_keeps_buttons_clickable_under_dropped_canvas():
    """12-19 两全方案的核心：降层后按钮点不到的根因是射线排序（我们的命中排在 Mask 后面），
    不是几何没命中。ClickPriority patch EventSystem.RaycastAll 把面板命中提到最前，
    只重排射线结果、不碰渲染层级/游戏对象。四条接线缺一不可，缺一条按钮就点不到。"""
    cp = source("csharp/GameAdapter/ClickPriority.cs")
    # ① 补丁目标是 EventSystem.RaycastAll（射线入口），2 参/3 参重载都补（只补 2 参会漏掉游戏实际调用）
    assert 'typeof(EventSystem).GetMethods' in cp and 'mi.Name != "RaycastAll"' in cp
    assert '_harmony.Patch(mi, postfix:' in cp
    assert 'if (ps.Length != 2) continue;' not in cp    # 不能再只挑 2 参
    # ② postfix 用强类型按位置接参（object[] __args 在 IL2CPP 下报 IL Compile Error、静默不执行）
    assert 'private static void Boost(Il2CppSystem.Object __0, Il2CppSystem.Object __1)' in cp
    assert 'private static void Boost(object[] __args)' not in cp   # 签名不能再是 object[]（注释里提它无妨）
    assert 'TryCast<Il2CppSystem.Collections.Generic.List<RaycastResult>>()' in cp
    assert 'if (hits == null) return;' in cp
    assert 'if (hits.Count < 2) return;' in cp
    # ③ 按 Runtime.IsOurUi 判定归属——不能误伤游戏 UI
    assert 'Runtime.IsOurUi(go)' in cp
    assert 'if (ours == 0) return;' in cp        # 指针不在面板上 → 游戏射线原样
    # ④ 稳定重排：我们命中提到最前，其余保持原相对顺序（先 Clear 再按两组顺序 Add）
    assert 'hits.Clear();' in cp
    assert 'if (isOurs[i]) ordered.Add(hits[i]);' in cp
    assert 'if (!isOurs[i]) ordered.Add(hits[i]);' in cp
    # ⑤ 生命周期绑门控开合（面板收起后不留补丁）
    rt = source("csharp/app/Runtime.cs")
    assert 'ClickPriority.SetOpen(true, _log);' in rt
    assert 'ClickPriority.SetOpen(false, _log, true);' in rt
    assert 'ClickPriority.Uninstall();' in rt


def test_click_postfix_is_really_invoked_diagnostic():
    """14:3x 偶发点击失效：补丁挂了但 postfix 从没执行（object[] __args 的 IL2CPP 编译错）。
    钉住两件事：①强类型接参；②头几次打诊断日志，便于下次真机一眼确认 postfix 真跑了。"""
    cp = source("csharp/GameAdapter/ClickPriority.cs")
    assert 'private static void Boost(Il2CppSystem.Object __0, Il2CppSystem.Object __1)' in cp
    assert '_diag' in cp
    assert '[click] postfix 已触发' in cp
    assert 'IL Compile Error' in cp          # 血泪教训写进注释，防回退
    # 每次重开重置诊断额度：首开用完后再点不动时，重开那轮必须还能看到 postfix 日志
    assert '_diag = 3;' in cp and 'Install();' in cp


def test_mask_reopen_clears_stale_account():
    """14:3x 偶发点击失效的第二层 + 15:2x 修漏：快速「收起→再唤出」时上一轮 CloseUI 正在摘 Mask，
    账(_heldName)还挂着。旧 Hold 第一行就 return → 14:3x 加的销旧账逻辑永远走不到（真机日志实证）。
    修：Hold 去掉早退、按 GetUI 登记真值决定复用/重开；Heal 面板开着时也核对登记，掉了当场补开。"""
    wg = source("csharp/GameAdapter/WorldInputGate.cs")
    hold = wg[wg.index('public static void Hold('):wg.index('/// <summary>打字结束')]
    # ① 绝不能再有"账挂着就早退"——那是 14:3x 修复走不到的根因
    assert 'if (_heldName.Length > 0) return;' not in hold
    assert 'object exist = _getUi == null ? null : NpcProbe.Invoke(ui, _getUi.Name, key);' in hold
    assert 'bool held = _heldName.Length > 0;' in hold
    # ② 账挂着+登记还在 → 复用，账保留（销了 Heal 就不管，CloseUI 摘登记后没人补）
    assert 'if (held && exist != null)' in hold
    assert '复用上一轮的窗（登记还在，账保留）' in hold
    reuse = hold[hold.index('if (held && exist != null)'):hold.index('if (!held && exist != null)')]
    assert '_heldName = ""' not in reuse   # 复用分支销账 = Heal 不再管，动画摘登记后没人补
    # ③ 账挂着+登记已摘 → 销旧账重开；账空+登记开着 → 不接管别人的窗
    assert 'if (!held && exist != null)' in hold
    assert '登记已摘但账还挂着' in hold
    assert '销旧账，重新开窗' in hold
    # ④ Heal 面板开着时不能无脑 return：登记被上一轮 CloseUI 动画摘掉要补开
    heal = wg[wg.index('public static void Heal('):wg.index('/// <summary>游戏那边此刻还认')]
    assert 'if (Runtime.IsOpen)' in heal
    assert 'if (!IsLive(_heldName))' in heal
    assert '面板开着但 ' in heal and '补开窗（防世界输入漏回）' in heal
    assert 'Hold(lost, log);' in heal
    assert 'if (now - _nextCheck < 0) return;' in heal   # 补开也走节流，不每帧刷


def test_csharp_gift_detail_carries_icon_and_grade_end_to_end():
    """送礼物品图标：图标键必须从选物明细透传到卡片，否则卡片只有文字没有图标。
    四段接线缺一不可：ToJson 带键 → Block 解析 → 加载器按 icon 查 → 卡片画块。"""
    picker = source("csharp/ui/GiftPickerPanel.cs")
    # ① 选物明细带 icon + grade（大脑只透传，不解释这两个字段）
    assert '"icon", PropsIconLoader.KeyOf(p.PropsItem, p.Name)' in picker
    assert '"grade", p.Grade' in picker

    # ② Block 解析 icon + grade 到 Item
    b = source("csharp/bridge/Block.cs")
    assert 'public string Icon = ""' in b and 'public int Grade' in b
    assert 'it.Icon = Json.Str(m, "icon", "")' in b
    assert 'it.Grade = (int)g' in b

    # ③ 图标加载器暴露按 icon 字符串查内存 Sprite 的入口（卡片没有道具对象）
    il = source("csharp/GameAdapter/PropsIconLoader.cs")
    assert 'internal static Sprite ByIcon(' in il
    assert 'internal static string IconKey(' in il

    # ④ 卡片在文字下方画一排图标，查不到退品质色首字
    p = source("csharp/ui/Painter.cs")
    assert 'DrawGiftIcons(box, b, lines.Length, GiftIconH)' in p
    assert 'PropsIconLoader.ByIcon(it.Icon, _log)' in p
    assert 'GiftGradeColor(it.Grade)' in p
    assert 'string.IsNullOrEmpty(icon)' in il                # 没图标键不瞎查（守卫在，12-18 补了日志）


def test_csharp_gift_icon_persists_to_disk_for_history_replay():
    """12-18 用户要"连历史回放也要图标"：送礼瞬间从原生控件抠真 Sprite 落盘，
    卡片/历史按图标键读盘。ico 藏在 SpriteAtlas，FindObjectsOfTypeAll 索引不到（本轮根因），
    所以必须落盘；三处接线缺一不可：Runtime 设目录 → 选物时 Remember → 卡片 ByIcon 读盘。"""
    il = source("csharp/GameAdapter/PropsIconLoader.cs")
    # ① 目录 + 落盘入口 + 去重 + 失败可见
    assert 'internal static void SetDir(' in il
    assert 'internal static void Remember(' in il
    assert '_saved.Contains(icon)) return' in il           # 每个键只落一次
    assert '图标落盘失败' in il and '图标落盘跳过' in il      # 失败不许静默
    assert 'ImageConversion.EncodeToPNG' in il
    assert 'File.WriteAllBytes(file, png)' in il
    # ② atlas 子图按 rect 裁（不能 blit 整张大图），且用各版本都在的 rect 而非废弃 textureRect
    assert 'private static Texture2D CropTexture(Texture src, Rect r)' in il
    assert 'Graphics.Blit(src, tmp, scale, off)' in il
    assert '.textureRect' not in il                         # 不调用废弃别名（注释里提到无妨），这版 Package 未必导出
    # ③ 卡片读盘：内存 → 磁盘 LoadImage → 内存 Sprite 索引兜底
    assert 'internal static Sprite ByIcon(' in il
    assert 'if (ImageConversion.LoadImage(tex, File.ReadAllBytes(file)))' in il  # 读盘分支直接做条件，不许 false && 短路
    # ④ 文件名 hex 编码（图标键可能含路径分隔符/中文）
    assert 'Encoding.UTF8.GetBytes(icon)' in il
    # ⑤ 三处调用点
    rt = source("csharp/app/Runtime.cs")
    assert 'PropsIconLoader.SetDir(root + "/UserData/AIWord/gift_icons")' in rt
    picker = source("csharp/ui/GiftPickerPanel.cs")
    assert 'PropsIconLoader.Remember(PropsIconLoader.KeyOf(row.PropsItem, row.Name), c.Native, _log)' in picker
    p = source("csharp/ui/Painter.cs")
    assert 'PropsIconLoader.ByIcon(it.Icon, _log)' in p


def test_csharp_reconfirm_carries_icon_grade_through():
    # 追认帧从退回卡反推明细，也必须带 icon/grade，别让二次决策丢掉图标信息
    p = source("csharp/ui/Painter.cs")
    assert 'd["icon"] = it.Icon' in p and 'd["grade"] = it.Grade' in p


def test_icon_key_falls_back_to_item_name_and_guards_are_visible():
    """12-18 降层回归①：propsItem.icon 反射读出来是空串 → Remember/ByIcon 静默 return →
    卡片全降级色块、日志零条。修法：KeyOf 用可读的道具名兜底；三处空键守卫留日志。"""
    il = source("csharp/GameAdapter/PropsIconLoader.cs")
    # 统一键：icon 读不到就用道具名（落盘和读盘用同一个键，才命中同一份 PNG）
    assert 'internal static string KeyOf(object propsItem, string name)' in il
    assert 'return string.IsNullOrEmpty(icon) ? (name ?? "") : icon;' in il
    # 静默守卫全部留可 grep 日志
    assert '图标落盘没做：图标键是空串' in il
    assert '卡片图标没画：明细里图标键是空串' in il
    assert '目录没设' in il and '原生图标控件没建起来' in il
    assert '_emptyKeyLogged' in il
    # 两个调用点都换成 KeyOf
    picker = source("csharp/ui/GiftPickerPanel.cs")
    assert picker.count('PropsIconLoader.KeyOf(') >= 2


def test_gift_icon_reuses_live_sprite_and_ranks_slot_not_color():
    """12-19 两轮真机：①全黑=抠到共用黑底；②按色桶挑又中招——共用装饰 imgIcon1
    rect=78x66/色桶=62 对所有道具恒定、压过真图 44~50，9/12 件抠成同一张。
    用户点明"不能靠颜色分、图标要再次利用"。修法：
    A) 按图标槽 rank 优先（icon2>icon>其它，装饰槽排除），色桶仅同级次级；
    B) 选物时把真 Sprite 注册进 _live（Reset 不清），卡片 ByIcon 优先复用，零裁切；
    C) 落盘照旧作跨会话兜底，去 File.Exists 早退。变异多连红。"""
    il = source("csharp/GameAdapter/PropsIconLoader.cs")
    # ① 不靠颜色定生死：槽位 rank 主导
    assert 'Texture2D PickIcon(GameObject native, Action<string> log, string icon, out Sprite live)' in il
    assert 'Texture2D small = PickIcon(native, log, icon, out live);' in il
    assert 'int rank = low.Contains("icon2") ? 3' in il    # icon2 真图槽最高
    assert ': (low.Contains("icon") ? 2' in il
    assert 'if (rank > bestRank || (rank == bestRank && buckets > bestBuckets))' in il
    # 装饰槽排除
    assert 'low.Contains("focal")' in il and 'low.Contains("frame")' in il
    assert 'low.Contains("mask")' in il and 'low.Contains("border")' in il
    # ② 再次利用：_live 注册 + Reset 不清 + ByIcon 优先
    assert 'private static readonly Dictionary<string, Sprite> _live' in il
    assert 'if (live != null) _live[icon] = live;' in il
    assert 'if (_live.TryGetValue(icon, out hit) && hit != null) return hit;' in il
    reset = il[il.index('internal static void Reset()'):il.index('/// <summary>gift_icons')]
    assert '_live.Clear()' not in reset                    # Reset 绝不清真 Sprite 注册表
    assert '_live 保留选物时注册的真 Sprite' in reset       # Reset 段明说保留 _live
    # ③ 真 Sprite 从 Image.sprite / overrideSprite / RawImage 带出（out 参数链）
    assert 'tryOne(im.sprite, im.sprite.texture, im.sprite.rect' in il
    assert 'bestSprite = sp;' in il and 'live = bestSprite;' in il
    assert 'GetComponentsInChildren<RawImage>(true)' in il
    assert 'Texture t = rw.texture;' in il                # 声明基类，不向下转型（PortraitCache 铁律）
    # ④ 覆盖旧坏图：落盘段不得有 File.Exists 早退（ByIcon 读盘处的合法）
    remember = il[il.index('internal static void Remember('):il.index('private static Texture2D PickIcon(')]
    assert 'File.Exists(' not in remember
    assert 'File.WriteAllBytes(file, png)' in remember
    assert il.count('File.Exists(file)') == 1
    # ⑤ 候选留日志 + 裁切统一 Texture 重载
    assert '图标候选 ' in il and '槽=' in il and '色桶=' in il
    assert 'private static Texture2D CropTexture(Texture src, Rect r)' in il
    assert 'CropTexture(src, r)' in il


def test_enter_and_click_work_after_canvas_drop():
    """12-18 降层回归②：降到 ScreenSpaceCamera 后 RectTransformUtility 的相机参数还传 null →
    点输入框判定永远 False → 焦点没抢到 → 回车发不出。修法：相机参数统一走 UiCamera()，
    并给回车加"输入框有字"兜底，防焦点系统任何抽风。"""
    p = source("csharp/ui/Painter.cs")
    # 统一相机入口：worldCamera（Overlay 下是 null，Camera 下是游戏 UI 相机）
    assert 'private Camera UiCamera()' in p
    assert 'return _canvas == null ? null : _canvas.worldCamera;' in p
    # 三处 RectTransformUtility 都不再写死 null
    assert 'RectangleContainsScreenPoint(_panel, Input.mousePosition, UiCamera())' in p
    assert 'RectangleContainsScreenPoint(rt, Input.mousePosition, UiCamera())' in p
    assert 'WorldToScreenPoint(UiCamera(), _panel.position)' in p
    # 回车兜底：输入框有字就能发，不只看焦点判据
    assert 'bool hasDraft = _field != null && !string.IsNullOrEmpty((_field.text ?? "").Trim());' in p
    assert '|| hasDraft) { SendInput(); return; }' in p


def test_gift_qty_enter_confirms_before_chat_send():
    """12-19 视频反馈：输完数量按回车没反应，玩家不知道还有「设为数量」。
    这版 InputField 无 onSubmit，回车由 Painter 全局按键入口转发；选物面板开着时
    必须先确认数量并吃掉回车，不能掉进聊天发送路径。"""
    picker = source("csharp/ui/GiftPickerPanel.cs")
    assert 'internal bool HandleEnter()' in picker
    assert 'if (!IsOpen || _qty == null) return false;' in picker
    assert 'if (text.Length == 0) return false;' in picker      # 空框不抢聊天回车
    assert '"件数↵"' in picker                                  # 框内提示回车可用
    he = picker[picker.index('internal bool HandleEnter()'):picker.index('private Pick Find(string name)')]
    assert 'ApplyQty();' in he and he.index('ApplyQty();') < he.index('return true;')

    p = source("csharp/ui/Painter.cs")
    start = p.index('private void TrySendOnEnter()')
    body = p[start:p.index('/// <summary>打字时游戏还在收 WASD', start)]
    assert 'if (_giftPicker != null)' in body
    assert 'HandleEnter()) return;' in body
    # 转发必须在聊天早退与聊天发送之前，且不受 _enterWorks 抽风影响
    assert body.index('HandleEnter()) return;') < body.index('if (_field == null || !_enterWorks) return;')
    assert body.index('if (_field == null || !_enterWorks) return;') < body.index('SendInput(); return;')


def test_click_diag_records_real_click_hits():
    """12-19 15:5x 第4轮点击失效：诊断盲点——_diag=3 只在重开头 3 次 postfix 打，
    全落在弹出动画期（鼠标不在面板上），玩家真实点击那一刻的命中详情从来没记录。
    这版按真实鼠标按下无条件打一行命中详情，每次面板开重置额度。"""
    cp = source("csharp/GameAdapter/ClickPriority.cs")
    # ① 有独立额度字段，且每次面板开重置（不再共用 _diag）
    assert '_clickDiagLeft' in cp
    assert 'if (open) { _diag = 3; _clickDiagLeft = 12; Install(); }' in cp
    # ② 按真实鼠标按下打详情，不受 _diag 额度限制
    assert 'UnityEngine.Input.GetMouseButtonDown(0)' in cp
    assert '_clickDiagLeft > 0' in cp
    assert '★点击诊断 hits=' in cp
    # ③ 打原始命中详情：对象名/层/深/ours 判据
    assert 'go.name' in cp and 'go.layer' in cp and 'hits[i].depth' in cp
    assert 'Runtime.IsOurUi(go)' in cp
    assert '★我们' in cp
    # ④ 节流防刷屏
    assert '_lastClickDiagTick' in cp and '>= 150' in cp
    # ⑤ 判据小结：重排判定处打 ours 数与首个命中是否我们，跟原始命中对照
    assert '判据小结：ours=' in cp
    assert 'if (ours > 0 && _clickDiagLeft < 12)' in cp   # 有条件：命中