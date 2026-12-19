"""契约（WorkBuddy 2026-12-13）：死者导入 + 灰头像 + 单向发送 + 提示卡排版。

用户定案：亲人只剩 1 个，已故者也要导进来，左栏灰头像、聊天只能玩家单向留言
（不产生 NPC 回话）。反编实锤：死者真身 GetUnit(id,true) 拿得到（shenshi 判 isDie），
但 GetRelation 对死者返回 None → 关系标签丢失 → 必须按来源容器反推。

钉五件事（运行时行为 + 读源码钉机制，tests/README.md 口径）：
1. npc_list 的 is_dead 被 sync_known 记住、contacts 帧回传、换档 clear 清掉；
2. 死者 EV_PLAYER_MESSAGE 只落库+回执，不跑模型 turn；
3. 活者照常跑 turn（不能被死者逻辑误伤）；
4. C# 采集：好友簿含死者 (true,true)、按来源容器补关系、读 isDie 写 IsDead、帧带 is_dead；
5. C# UI：灰头像 + 已故标记 + 占位提示 + 提示卡按宽度量高（不再定高 56 + Overflow）。
"""
from __future__ import annotations

import json
from pathlib import Path

from brain.transport import protocol
from brain.view import ViewSession
from hands.UI.Contacts import ConversationList

ROOT = Path(__file__).resolve().parents[1]


def _src(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def _wire(frame):
    return json.loads(json.dumps(frame, ensure_ascii=False))


class _Store:
    def __init__(self):
        self.rows = []

    def append_message(self, npc_id, role, text, items):
        self.rows.append((npc_id, role, text))


class _Agent:
    def __init__(self):
        self.turns = []

    def turn(self, text, attachments=None, on_delta=None):
        self.turns.append(text)

        class R:
            ok = True
            text = "活人的回话"
            model = "stub"
            note = ""
        return R()


class _Hub:
    def __init__(self):
        self.chat_store = _Store()
        self._agents = {}

    def agent(self, nid):
        return self._agents.setdefault(nid, _Agent())

    def dead_message(self, frame, npc_id):
        text = str(frame.get("text", "") or "")
        self.chat_store.append_message(npc_id, "user", text, frame.get("images") or [])
        return [protocol.system_note("对方已故，留言已记下，不会收到回复。", npc_id)]

    def note_npc(self, npc_id, name="", relation="", facts=None, bag=None):
        return False

    def handle(self, frame, sink=None):
        return []


# ---- 1. ConversationList 记住 is_dead ----

def test_sync_known_remembers_is_dead_and_downlinks():
    cl = ConversationList(log=lambda *a: None)
    cl.sync_known([
        {"id": "d1", "name": "亡父", "relation": "父母", "is_dead": 1},
        {"id": "a1", "name": "活妻", "relation": "道侣", "is_dead": 0},
    ])
    assert cl.is_dead("d1") is True
    assert cl.is_dead("a1") is False
    rows = cl.known_rows()
    by_id = {r["id"]: r for r in rows}
    assert by_id["d1"]["is_dead"] == 1
    assert by_id["a1"]["is_dead"] == 0
    assert "is_dead" in protocol.contacts(rows)["npcs"][0]


def test_is_dead_realigned_on_rescan_and_cleared_on_world_change():
    cl = ConversationList(log=lambda *a: None)
    cl.sync_known([{"id": "d1", "name": "亡父", "is_dead": 1}])
    assert cl.is_dead("d1")
    # 复活（游戏里状态变了）→ 重扫对齐
    cl.sync_known([{"id": "d1", "name": "亡父", "is_dead": 0}])
    assert not cl.is_dead("d1")
    # 换档整表作废
    cl.sync_known([{"id": "d2", "name": "亡父", "is_dead": 1}])
    cl.clear()
    assert not cl.is_dead("d2")


# ---- 2/3. session 单向发送判定 ----

def _session(hub, logs):
    return ViewSession(hub, log=lambda *a: logs.append(" ".join(str(x) for x in a)))


def test_dead_message_only_persists_and_notes_no_reply():
    logs = []
    hub = _Hub()
    s = _session(hub, logs)
    s.on_frame(protocol.npc_list([
        {"id": "d1", "name": "亡父", "relation": "父母", "is_dead": 1},
    ]))
    outs = [_wire(f) for f in s.on_frame(protocol.player_message("d1", "爹我来看你了"))]
    kinds = [o.get("event") for o in outs]
    assert "npc_reply" not in kinds, "死者不产生回话"
    assert "npc_typing" not in kinds, "死者不产生打字态"
    assert hub.chat_store.rows == [("d1", "user", "爹我来看你了")], "玩家留言照常落库"
    assert any("已故" in json.dumps(o, ensure_ascii=False) for o in outs), "有可见的单向说明"


def test_living_message_still_runs_turn():
    """活者不能被死者逻辑误伤：player_message 照常交给 hub（这里用 spy hub 验调用）。"""
    class SpyHub(_Hub):
        def __init__(self):
            super().__init__()
            self.turn_frames = []

        def handle(self, frame, sink=None):
            self.turn_frames.append(frame)
            return []

    logs = []
    hub = SpyHub()
    s = _session(hub, logs)
    s.on_frame(protocol.npc_list([
        {"id": "a1", "name": "活妻", "relation": "道侣", "is_dead": 0},
    ]))
    s.on_frame(protocol.player_message("a1", "今晚吃什么"))
    assert any(f.get("npc_id") == "a1" for f in hub.turn_frames), "活者消息仍进 turn"


# ---- 4. C# 采集链：死者保留 + 容器反推关系 + 帧带 is_dead ----

def test_probe_keeps_dead_and_reconstructs_relation_from_container():
    probe = _src("csharp/GameAdapter/NpcProbe.cs")
    # 好友簿第二参 true = 含死者
    assert 'Call(rel, "GetIntimUnitData", true, true)' in probe
    # 按来源容器反推关系（死者 GetRelation=None 的兜底）
    assert "ContainerRel" in probe, "有容器→关系反推表"
    assert '"parentBack", "义父母"' in probe
    # 读 isDie 并写进 NpcRef
    assert 'Bool(Get(u, "isDie"))' in probe
    assert "IsDead = isDead" in probe
    # 死者关系兜底：GetRelation 空时用容器来源
    assert "srcRel.TryGetValue(uid, out fromContainer)" in probe
    # 诊断带死者保留数
    assert "死者保留" in probe


def test_protocol_frame_carries_is_dead():
    proto = _src("csharp/bridge/Protocol.cs")
    assert "public bool IsDead;" in proto, "NpcRef 有 IsDead"
    assert '"is_dead", n.IsDead ? 1 : 0' in proto, "npcs 帧带 is_dead"


# ---- 5. C# UI：灰头像 / 已故标记 / 占位 / 提示卡量高 ----

def test_painter_grays_dead_and_marks_oneway():
    p = _src("csharp/ui/Painter.cs")
    assert "readonly HashSet<string> _dead" in p, "有死者集合"
    assert 'dead ? new Color(0.62f, 0.62f, 0.62f, 1f)' in p, "头像灰阶 tint"
    assert 'npcDead ? " · 已故"' in p, "左栏标已故"
    assert "留一句…（对方已故，不会回复）" in p, "死者占位提示"
    assert "RefreshPlaceholder()" in p, "切换/回帧时刷新占位"


def test_notice_card_measures_height_not_overflow():
    cf = _src("csharp/ui/CategoryFilter.cs")
    assert "UiKit.FitReadText(body" in cf, "提示卡正文按宽度量高"
    assert "bodyH" in cf and "btnTop" in cf, "卡片高度随正文走"
    # 旧的定高 + Overflow 必须消失
    assert "34f, 372f, 56f" not in cf, "不再固定 56px"


def test_brain_hub_has_dead_message_path():
    hub = _src("brain/transport/hub.py")
    assert "def dead_message" in hub
    assert "append_message" in hub
    assert "不跑模型" in hub
    sess = _src("brain/view/session.py")
    assert "self.contacts.is_dead(npc)" in sess, "session 判死者走单向分支"
