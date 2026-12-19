"""历史聊天记录「能看的太少」（12-19）：面板只画最近 14 条 + 「加载更早」插进来的旧记录也画不出来。

根因：`Rebuild` 里 `skip = stream.Count - StreamRows(14)` —— 不管流里装了多少（打开会话就取了
最近 100 条、翻页还能再插 100 条进 `_streams`），画的时候永远只画最后 14 个 Block，
上面挂一行「↑ 上 186 条没显示（面板只留最近 14 条）」。翻页只是往流头里 Insert 了、
`skip` 又照旧把它截掉 → 点了没变化。

改法：
  · 删掉 StreamRows 窗口 —— 流里的 Block 全画（内存总量仍旧被配置的 max_blocks 兜着）；
  · 「加载更早的消息」按钮的条件从 `skip > 0 && more` 改成 `more`（还有更早的就给入口）；
  · 翻页条数：`HistoryPage` 60 → 100；大脑 `REQ_HISTORY` 把帧里的 limit 传进 `history_rows`
    （以前 C# 发 60、大脑一律按默认 100 取，两边各说各的）。
"""
from pathlib import Path

from brain.transport import protocol
from brain.view import ViewSession

ROOT = Path(__file__).resolve().parents[1]


def source(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def test_rebuild_draws_the_whole_stream_instead_of_last_14():
    p = source("csharp/ui/Painter.cs")
    assert "StreamRows" not in p, "14 条窗口已删：流里 Load 的都该画出来"
    assert "for (int i = 0; i < stream.Count; i++) y = Bubble(stream[i], y, streamNpc) + 8f;" in p
    assert "if (more)" in p, "还有更早的消息就给「加载更早」入口（不再要求先被截掉 14 条）"
    assert "if (skip > 0 && more)" not in p
    assert "没显示（面板只留最近" not in p
    assert "private const int HistoryPage = 100;" in p


class _HistorySpy:
    def __init__(self):
        self.calls = []

    def history_rows(self, npc_id, before_seq=0, limit=100):
        self.calls.append((npc_id, before_seq, limit))
        return None       # 让 _history_frames 走"没接上库"分支，不碰渲染


def test_req_history_passes_the_page_limit_through_to_the_store():
    hub = _HistorySpy()
    ses = ViewSession(hub, log=lambda *x: None)
    ses.on_frame(protocol.req_history("npc1", 0, 100))
    assert hub.calls[-1] == ("npc1", 0, 100)
    ses.on_frame(protocol.req_history("npc1", 55, 60))
    assert hub.calls[-1] == ("npc1", 55, 60)
    # 老帧没带 limit → 仍按 100（向后兼容）
    ses.on_frame({"type": "request", "method": "history", "npc_id": "npc1", "before_seq": 0})
    assert hub.calls[-1] == ("npc1", 0, 100)
