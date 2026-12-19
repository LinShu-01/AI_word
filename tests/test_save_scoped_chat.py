"""聊天记录随游戏存档固化：两阶段提交契约（journal 2026-12-13）。

钉的是用户那句话：「只有保存之后，聊天记录才会下次以及以后看到，没保存就退出应该没有」。
1. 草稿同一进程读得到（微信体验：聊完就能翻），但换个连接/进程读不到（没存档等于没发生）。
2. save_happened → commit → 重开连接能读回。
3. load_happened → rollback → 库回到存档时刻，内存 agent 清掉。
4. 自动存档也算存档（SaveData 事件不分手动/自动，大脑侧一视同仁）。
5. 没绑库/写失败不许静默。
"""
import sqlite3

from brain.agent.dialogue import DialogueAgent
from brain.llm.base import Reply
from brain.storage.chat_store import ChatStore
from brain.transport import protocol
from brain.transport.hub import BrainHub
from brain.view import ViewSession


class _Echo:
    def reply(self, persona, history, npc_id="", facts=None, on_delta=None):
        return Reply(text="嗯。")


def _hub(tmp_path, world="1001"):
    logs = []
    hub = BrainHub(log=lambda *a: logs.append(" ".join(str(x) for x in a)),
                   engine=_Echo(), chat_store=ChatStore(world, log=lambda *a: None, root=tmp_path))
    hub.world = world
    return hub, logs


def _disk_rows(path, npc="a"):
    """绕过草稿连接，直接另开一条连接看磁盘上到底落了什么。"""
    c = sqlite3.connect(str(path))
    try:
        return [r[0] for r in c.execute(
            "SELECT text FROM messages WHERE npc_id=? ORDER BY seq", (npc,))]
    finally:
        c.close()


def test_draft_visible_to_same_connection_invisible_to_disk(tmp_path):
    st = ChatStore("1001", log=lambda *a: None, root=tmp_path)
    st.append_message("a", "user", "没存档的话")
    assert [r["text"] for r in st.messages("a")[0]] == ["没存档的话"], "同一局要能翻到自己刚说的"
    assert _disk_rows(st.path) == [], "没存档就落盘 = 用户抱怨的病根"
    assert st._pending == 1
    st.close()
    assert _disk_rows(st.path) == [], "关进程 = rollback，没保存就退出应当没有"


def test_checkpoint_makes_draft_durable(tmp_path):
    st = ChatStore("1001", log=lambda *a: None, root=tmp_path)
    st.append_message("a", "user", "存档前")
    assert st.checkpoint() == 1
    assert st._pending == 0
    assert _disk_rows(st.path) == ["存档前"]
    st.append_message("a", "npc", "存档后")
    assert _disk_rows(st.path) == ["存档前"], "存档后新话不该偷偷混进已固化历史"
    st.close()
    assert _disk_rows(st.path) == ["存档前", "存档后"][:1]  # 没再存档 → 后一句丢弃


def test_discard_returns_to_last_save(tmp_path):
    st = ChatStore("1001", log=lambda *a: None, root=tmp_path)
    st.append_message("a", "user", "已存")
    st.checkpoint()
    st.append_message("a", "user", "没存")
    assert st.discard() == 1
    assert _disk_rows(st.path) == ["已存"]
    st.close()


def test_save_event_commits_chat_turn(tmp_path):
    hub, logs = _hub(tmp_path)
    hub.handle(protocol.player_message("a", "聊一句"))
    assert _disk_rows(hub.chat_store.path) == []
    assert hub.handle(protocol.save_happened("1001")) == []
    assert _disk_rows(hub.chat_store.path) == ["聊一句", "嗯。"]
    assert any("已随游戏存档保存" in line for line in logs), logs


def test_load_event_rolls_back_draft_and_clears_memory(tmp_path):
    hub, _ = _hub(tmp_path)
    hub.handle(protocol.player_message("a", "存档时刻"))
    hub.handle(protocol.save_happened("1001"))
    hub.handle(protocol.player_message("a", "读档后没存的"))
    assert len(hub._agents["a"].history) == 4

    hub.handle(protocol.load_happened("1001"))
    assert hub._agents == {}, "读档必须清内存 agent，否则 NPC 还记得没存的话"
    a = hub._agent("a")   # 首次触达从库恢复
    assert [h["text"] for h in a.history] == ["存档时刻", "嗯。"], a.history
    assert _disk_rows(hub.chat_store.path) == ["存档时刻", "嗯。"]


def test_load_through_view_clears_screen_bubbles(tmp_path):
    hub, _ = _hub(tmp_path)
    vs = ViewSession(hub, log=lambda *a: None)
    vs.on_frame(protocol.player_message("a", "第一句"))
    assert len(vs.transcript._blocks) >= 1
    hub.handle(protocol.save_happened("1001"))
    vs.on_frame(protocol.player_message("a", "第二句没存"))
    assert len(vs.transcript._blocks) >= 2
    vs.on_frame(protocol.load_happened("1001"))
    assert vs.transcript._blocks == [], "读档后屏幕还挂着没存的对话 = 不合理"
    assert vs._world == "1001"


def test_no_store_is_silent_but_logged(tmp_path):
    logs = []
    hub = BrainHub(log=lambda *a: logs.append(" ".join(str(x) for x in a)), engine=_Echo())
    assert hub.handle(protocol.save_happened("1001")) == []
    assert hub.handle(protocol.load_happened("1001")) == []
    assert any("没接上聊天库" in line for line in logs), logs


def test_events_are_save_scoped_too(tmp_path):
    """游戏经历和聊天同寿命：没存档的经历读档后也该消失。"""
    hub, _ = _hub(tmp_path)
    hub.note_events("a", [{"month": 14, "text": "双修"}])
    hub.handle(protocol.save_happened("1001"))
    assert hub.chat_store.recent_events("a", 3)[0]["text"] == "双修"
    hub.note_events("a", [{"month": 15, "text": "打架"}])
    hub.handle(protocol.load_happened("1001"))
    assert [e["text"] for e in hub.chat_store.recent_events("a", 3)] == ["双修"]
