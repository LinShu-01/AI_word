"""双手协议：大脑下发的是画好的 Block，C# 只照 role 画。

这里钉的是**线上传输形状**——将来 C# 解析器就按这些键写，改一个键名两边会分叉。
"""
import json

from brain.actions.registry import FILE_VERSION, ActionRegistry
from brain.llm.base import Reply
from brain.transport import protocol
from brain.transport.hub import BrainHub
from brain.view import ViewSession
from hands.UI.ToolBox import ToolBoxPanel


def _session(tmp_path, logs):
    path = tmp_path / "actions.json"
    path.write_text(json.dumps({"version": FILE_VERSION, "actions": [
        {"key": "lundao", "label": "论道", "icon": "book", "mode": "message", "text": "论道。"},
        {"key": "gift_pick", "label": "赠送", "icon": "gift", "mode": "panel"},
    ]}, ensure_ascii=False), encoding="utf-8")
    reg = ActionRegistry(path=path, log=lambda *a: logs.append(" ".join(str(x) for x in a)))
    log = lambda *a: logs.append(" ".join(str(x) for x in a))
    hub = BrainHub(log=log)
    return ViewSession(hub, log=log, toolbox=ToolBoxPanel(reg, log=log))


def _wire(frame):
    """任何下发帧都必须能直接 JSON 化——C# 那边吃的是字符串。"""
    return json.loads(json.dumps(frame, ensure_ascii=False))


def test_boot_carries_actions_only_visible_fields(tmp_path):
    logs = []
    s = _session(tmp_path, logs)
    boot = _wire(s.boot()[0])
    assert boot["event"] == "boot"
    assert {"key": "lundao", "label": "论道", "icon": "book"} in boot["actions"]
    # 动作知识不外泄：面板只许拿到展示字段（group 排列用，fill/hint 只说明"要补词"）
    visible = {"key", "label", "icon", "group", "fill", "hint"}
    assert all(set(a) <= visible for a in boot["actions"])
    assert not any(set(a) & {"mode", "text", "action", "target"} for a in boot["actions"])


def test_player_message_returns_blocks_plus_reply(tmp_path):
    logs = []
    s = _session(tmp_path, logs)
    outs = [_wire(f) for f in s.on_frame(protocol.player_message("上官云梦", "在吗"))]
    assert [o["event"] for o in outs] == ["ui_render", "npc_typing", "npc_typing", "ui_render",
                                 "context_usage"], outs
    assert outs[0]["side"] == "player" and outs[3]["side"] == "npc"
    assert outs[0]["blocks"][0]["role"] == "bubble"
    assert outs[0]["summary"] == "在吗"
    assert set(outs[0]["blocks"][0]) == {"role", "side", "text", "items", "npc_id"}
    # 「正在输入」是界面状态，不该变成一条消息：它没有 blocks，只带一个 on 开关
    assert outs[1]["on"] is True and outs[2]["on"] is False
    assert "blocks" not in outs[1]
    # 收尾那行必须在正式气泡之前，否则玩家看见「正在输入」压在说完的话下面
    assert outs[1]["msg_id"] == outs[3]["msg_id"], "增量、开关、最终气泡得是同一个回合号"


def test_the_reply_is_rendered_not_forwarded_raw(tmp_path):
    """hub 出来的 npc_reply 必须变成 ui_render —— 双手只认画好的块，不认裸事件。"""
    logs = []
    s = _session(tmp_path, logs)
    outs = [_wire(f) for f in s.on_frame(protocol.player_message("上官云梦", "在吗"))]
    assert all(o["event"] != "npc_reply" for o in outs), outs
    final = outs[-2]
    assert final["event"] == "ui_render" and final["blocks"][0]["role"] == "bubble"
    assert "占位回复" in final["blocks"][0]["text"]


def test_player_frame_is_pushed_before_the_model_runs(tmp_path):
    """回车那一下就得看见自己那句 —— 这条钉的是**推送顺序**，不是返回列表。

    列表模式看不出区别（攒完一起给），所以传真 emit/defer：defer 里那件等模型的活
    还没跑，玩家那句必须已经出得去了。真机少了这一步，界面就要安静到模型说完。
    """
    logs = []
    s = _session(tmp_path, logs)
    sent, deferred = [], []
    outs = s.on_frame(protocol.player_message("上官云梦", "在吗"),
                      emit=sent.append, defer=deferred.append)
    assert outs == [] and len(deferred) == 1, "等模型的活该排到队列里，读循环要立刻回来"
    assert [f["event"] for f in sent] == ["ui_render"] and sent[0]["side"] == "player"
    deferred[0]()                       # 这条活将来在工作线程里跑
    assert [f["event"] for f in sent] == ["ui_render", "npc_typing", "npc_typing", "ui_render",
                                    "context_usage"], sent


def test_deltas_reach_the_screen_before_the_final_bubble(tmp_path):
    logs = []
    log = lambda *a: logs.append(" ".join(str(x) for x in a))
    hub = BrainHub(log=log, engine=_ChunkEngine(["我听见", "你了。"]))
    s = ViewSession(hub, log=log)
    sent = []
    s.on_frame(protocol.player_message("李秋水", "在吗"), emit=sent.append)
    assert [f["event"] for f in sent] == ["ui_render", "npc_typing", "npc_append",
                                          "npc_append", "npc_typing", "ui_render",
                                          "context_usage"], sent
    assert [f["delta"] for f in sent if f["event"] == "npc_append"] == ["我听见", "你了。"]
    assert [f["seq"] for f in sent if f["event"] == "npc_append"] == [1, 2]
    turn_id = sent[-2]["msg_id"]
    assert turn_id and all(f.get("msg_id") == turn_id for f in sent[1:]
                           if f["event"] != "context_usage"), sent
    assert sent[-2]["blocks"][0]["text"] == "我听见你了。", "最终帧是全文，增量丢一段也不该看到半句"


class _ChunkEngine:
    def __init__(self, chunks):
        self.chunks = chunks

    def reply(self, persona, history, npc_id="", facts=None, on_delta=None):
        for c in self.chunks:
            on_delta(c)
        return Reply(text="".join(self.chunks))


def test_run_action_becomes_a_message_and_a_reply(tmp_path):
    logs = []
    s = _session(tmp_path, logs)
    outs = [_wire(f) for f in s.on_frame({"type": "request", "method": "run_action",
                                         "npc_id": "上官云梦", "key": "lundao"})]
    assert [o["event"] for o in outs] == ["ui_render", "npc_typing", "npc_typing", "ui_render",
                                 "context_usage"], outs
    assert "论道。" in outs[0]["summary"]
    assert "论道。" in outs[3]["blocks"][0]["text"]


def test_unwired_action_still_returns_something_visible(tmp_path):
    logs = []
    s = _session(tmp_path, logs)
    outs = [_wire(f) for f in s.on_frame({"type": "request", "method": "run_action",
                                         "npc_id": "李秋水", "key": "gift_pick"})]
    assert len(outs) == 1 and outs[0]["side"] == "system"
    assert "还没接上" in outs[0]["blocks"][0]["text"]


def test_image_message_downloads_a_media_block(tmp_path):
    logs = []
    s = _session(tmp_path, logs)
    outs = [_wire(f) for f in s.on_frame(protocol.player_message(
        "李秋水", "看看这两样", images=[{"name": "灵石", "count": 2}, {"name": "九转丹"}]))]
    roles = [b["role"] for b in outs[0]["blocks"]]
    assert roles == ["bubble", "media"]
    assert outs[0]["summary"] == "[图片×2]"
    assert outs[0]["blocks"][1]["items"][0]["name"] == "灵石"


def test_unknown_frame_still_reaches_the_screen(tmp_path):
    logs = []
    s = _session(tmp_path, logs)
    outs = [_wire(f) for f in s.on_frame({"type": "event", "event": "no_such", "npc_id": "x"})]
    assert outs and "未知帧类型" in outs[0]["blocks"][0]["text"]
    assert any("未知帧类型" in l for l in logs), logs


def test_hands_are_told_the_same_two_frame_names():
    """两侧帧名一字不差是旧项目最贵的一课。这里只防"改漏了一边"；
    真机画得对不对，看 harness 那一回合的到达顺序。"""
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    proto = (root / "csharp" / "bridge" / "Protocol.cs").read_text(encoding="utf-8")
    assert f'EvNpcTyping = "{protocol.EV_NPC_TYPING}"' in proto
    assert f'EvNpcAppend = "{protocol.EV_NPC_APPEND}"' in proto
    # 记忆三件套（journal 2026-12-13）：两侧帧名一字不差，改漏一边真机就是"点了没反应"
    assert f'EvContextUsage = "{protocol.EV_CONTEXT_USAGE}"' in proto
    assert f'EvHistory = "{protocol.EV_HISTORY}"' in proto
    assert f'EvChatDir = "{protocol.EV_CHAT_DIR}"' in proto
    assert f'ReqCompress = "{protocol.REQ_COMPRESS}"' in proto
    assert f'ReqHistory = "{protocol.REQ_HISTORY}"' in proto
    assert f'ReqChatDirSet = "{protocol.REQ_CHAT_DIR_SET}"' in proto
    assert protocol.CHROME_KINDS >= {protocol.EV_NPC_TYPING, protocol.EV_NPC_APPEND}
    painter = (root / "csharp" / "ui" / "Painter.cs").read_text(encoding="utf-8")
    assert "TakeThinking(f)" in painter and "TakeAppend(f)" in painter
    assert "TakeUsage(f)" in painter and "TakeHistory(f)" in painter, "记忆帧在双手侧没人接=凭空消失"
    assert "BuildUsageBar(panel)" in painter and "CompressClick()" in painter
    assert "加载更早的消息" in painter
    assert "GrowStream()" in painter, "增量要就地长那个气泡，不能整屏重建"
    assert painter.count("_unread[npc] = n + 1") == 1, "未读只由正式气泡计数，增量不算"
    assert "verticalNormalizedPosition > 0.02f" in painter, "玩家翻上去看历史时别被拽回底部"


# ---------------------------------------------------------------------------
# 换存档重置（12-12 欠账修复）：npc_list 带 world=玩家 unitID，换档清记忆
# ---------------------------------------------------------------------------


def _npc(nid, name):
    return {"id": nid, "name": name, "relation": ""}


def test_world_change_clears_memory_and_contacts(tmp_path):
    """★核心★ 新旧 world 都非空且不同 → 清会话记忆 + transcript + 通讯录。

    这条钉的是"换存档后旧人残留/串档记忆"——unitID 在不同存档会复用，
    不清的话新档某人会继承旧档同名 id 那位的对话历史和好感。
    """
    logs = []
    s = _session(tmp_path, logs)
    s.on_frame(protocol.npc_list([_npc("1", "李秋水")], world="A"))
    s.on_frame(protocol.player_message("1", "在吗"))          # 建会话 + 出块
    assert s.contacts.conversations() and s.transcript.blocks

    outs = s.on_frame(protocol.npc_list([_npc("2", "上官云梦")], world="B"))
    assert "1" not in s._hub._agents, "换档后旧档那位 agent 必须清掉"
    assert not s.transcript.blocks, "换档后消息流必须清空"
    # 清完这一帧再并新人：左列只剩 B 档那位
    rows = [c for f in outs if f.get("event") == "contacts" for c in (f.get("rows") or [])]
    names = {r["name"] for r in rows} if rows else {c.name for c in s.contacts.conversations()}
    assert "上官云梦" in names and "李秋水" not in names, names
    assert any("换存档 A→B" in l for l in logs), logs


def test_empty_world_never_resets(tmp_path):
    """双手没探到身份（world 空）时**绝不清档**——宁漏一次重置，不可误删记忆。"""
    logs = []
    s = _session(tmp_path, logs)
    s.on_frame(protocol.npc_list([_npc("1", "李秋水")], world="A"))
    s.on_frame(protocol.player_message("1", "在吗"))
    s.on_frame(protocol.npc_list([], world=""))               # 世界没加载，探不到身份
    assert s.contacts.conversations(), "空 world 不该触发清档"
    assert s.transcript.blocks, "空 world 不该清空消息流"
    assert not any("换存档" in l for l in logs), logs


def test_first_world_only_records_no_reset(tmp_path):
    """首个非空 world 只记不清（刚连上，本就该是空的），日志说"首次上报"。"""
    logs = []
    s = _session(tmp_path, logs)
    s.on_frame(protocol.npc_list([_npc("1", "李秋水")], world="A"))
    assert any("首次上报，接库不清洗" in l for l in logs), logs


def test_same_world_repeated_scan_does_not_reset(tmp_path):
    """同一存档每 15 秒重报一次 npc_list，world 不变 → 不许清（否则聊一半记忆没了）。"""
    logs = []
    s = _session(tmp_path, logs)
    s.on_frame(protocol.npc_list([_npc("1", "李秋水")], world="A"))
    s.on_frame(protocol.player_message("1", "在吗"))
    s.on_frame(protocol.npc_list([_npc("1", "李秋水")], world="A"))   # 同档重扫
    assert s.transcript.blocks, "同 world 重扫不该清消息流"
    assert not any("换存档" in l for l in logs), logs


def test_npc_list_frame_carries_world_field():
    """协议形状：npc_list 必须带 world 键（双手据此上报，大脑据此判换档）。"""
    f = protocol.npc_list([_npc("1", "x")], world="P1")
    assert f["method"] == protocol.REQ_NPC_LIST and f["world"] == "P1"


def test_the_reply_text_lands_in_the_log(tmp_path):
    """日志只有段数和字数时，"他到底说了什么"就随屏幕滚走了。
    判断模型有没有编专名（真机那次编了个不存在的谷）必须能取证，不能靠玩家念给我听。"""
    logs = []
    s = _session(tmp_path, logs)
    s.on_frame(protocol.player_message("上官云梦", "在吗"))
    said = [l for l in logs if l.startswith("[reply]")]
    assert len(said) == 1, logs
    assert "上官云梦" in said[0] and "占位回复" in said[0], said


def test_an_unchanged_npc_list_says_nothing(tmp_path):
    """双手每 15 秒重报同一份名单，照原样打日志就是拿日志当心跳刷：
    真那条「谁上来了」会被埋进十几屏重复里。首次必说，重复就闭嘴。"""
    logs = []
    s = _session(tmp_path, logs)
    s.on_frame(protocol.npc_list([_npc("7", "步思菱")]))
    first = [l for l in logs if "认识的人并上来了" in l]
    assert len(first) == 1 and "新增 1" in first[0], logs
    s.on_frame(protocol.npc_list([_npc("7", "步思菱")]))
    s.on_frame(protocol.npc_list([_npc("7", "步思菱")]))
    assert [l for l in logs if "认识的人并上来了" in l] == first, "没变化就该一句不说"
