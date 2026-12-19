"""契约（WorkBuddy 2026-12-13）：导入世界观 / 手动压缩走 defer，不堵读循环。

真机上这两条等模型（导入 ≤150s）原来和聊天挤在同一个读循环同步跑——那段时间连
"玩家那句上屏"都排队，界面像整个卡死。修法和聊天同构：先推可见"正在…"回执，
再把 hub.handle 丢进已有的 defer worker。

钉六件事（tests/README.md 口径：行为测试 + 变异要逼红）：
1. 没传 defer（回环/单测）→ 同步返回，行为逐字不变；
2. 传了 defer → "正在…"回执先于 hub.handle 出来，handle 在 work 里跑；
3. 终态帧经 emit 出去（传了 emit 后返回值没人接，忘了 push 就凭空消失）；
4. work 抛异常 → 可见失败回执，不静默；
5. busy 期间重复帧只回"稍等"、不跑第二次 handle（防写两遍 world.extend）；
6. 完成/异常后 busy 清除，能再次跑（否则永远显示"正在处理"）。
"""
from __future__ import annotations

from brain.transport import protocol
from brain.view import ViewSession


def _visible_text(frames):
    """把推出的帧摊成可见文本：ui_render 的正文在 blocks[].text，原样帧在 text。"""
    texts = []
    for f in frames:
        if f.get("event") == protocol.EV_UI_RENDER:
            texts += [str(b.get("text", "")) for b in (f.get("blocks") or [])]
        else:
            texts.append(str(f.get("text", "")))
    return texts


class _Hub:
    """最小 stub：只记录 handle 调用，产出可配置的帧/异常。"""

    def __init__(self, out=None, raise_exc=None):
        self.chat_store = None
        self.calls = []
        self._out = out if out is not None else [protocol.system_note("处理好了")]
        self._raise = raise_exc

    def handle(self, frame, sink=None):
        self.calls.append(frame)
        if self._raise is not None:
            raise self._raise
        return list(self._out)


def _session(hub):
    return ViewSession(hub, log=lambda *a: None)


def _defer_capture():
    """返回 (defer 函数, works 列表)：defer 只登记不执行，测试自己决定何时跑。"""
    works = []
    return works.append, works


# ---- 1. 回环契约不变 ----

def test_no_defer_runs_synchronously_and_returns_frames():
    note = protocol.system_note("压好了")
    hub = _Hub(out=[note])
    s = _session(hub)
    frame = protocol.compress("甲")
    out = s.on_frame(frame)
    assert hub.calls == [frame], "没 defer 时原地同步跑一次"
    assert any("压好了" in t for t in _visible_text(out)), \
        "同步返回里要有终态帧（老契约：返回值就是结果）"
    assert not s._busy_jobs, "同步路径不该留下在途标记"


# ---- 2/3. 进行中先推 + handle 在 work 里 + 终态经 emit ----

def test_defer_pushes_progress_first_and_runs_handle_in_work():
    hub = _Hub(out=[protocol.system_note("写好了")])
    s = _session(hub)
    pushed = []
    defer, works = _defer_capture()

    frame = protocol.mod_intel_import(["甲模组"], npc_id="甲")
    s.on_frame(frame, emit=pushed.append, defer=defer)

    # 进行中回执已经推出去了，但 handle 还没跑（慢活在 work 里）
    assert hub.calls == [], "handle 必须在 defer 的 work 里，不能在读循环里同步跑"
    assert len(works) == 1, "只 defer 一个慢活"
    assert any("设定" in t for t in _visible_text(pushed)), "先推一条可见回执，说清在做什么"

    # 现在跑 work：handle 才被调用，终态经 emit 出去
    works[0]()
    assert hub.calls == [frame]
    assert any("写好了" in t for t in _visible_text(pushed)), "终态帧必须经 emit 推给双手"


def test_compress_progress_mentions_waiting_is_ok():
    """压缩的进行中回执明说期间可持续说话——玩家不会以为又卡住了。"""
    hub = _Hub()
    s = _session(hub)
    pushed = []
    defer, works = _defer_capture()
    s.on_frame(protocol.compress("乙"), emit=pushed.append, defer=defer)
    t = " ".join(_visible_text(pushed))
    assert "说话" in t and "记忆" in t, "回执明说在压记忆、期间可照常说话"


# ---- 4. 异常可见不静默 + busy 清除 ----

def test_work_exception_pushes_visible_failure_and_clears_busy():
    hub = _Hub(raise_exc=RuntimeError("上游炸了"))
    s = _session(hub)
    pushed = []
    defer, works = _defer_capture()
    s.on_frame(protocol.compress("甲"), emit=pushed.append, defer=defer)
    works[0]()   # 抛异常，但被兜住
    texts = _visible_text(pushed)
    assert any("RuntimeError" in t and "上游炸了" in t for t in texts), \
        "失败要说人话带原因，不能只进日志"
    assert not s._busy_jobs, "异常路径也要清 busy，否则永远显示正在处理"


# ---- 5/6. busy 防重复 + 完成后可再跑 ----

def test_busy_rejects_double_click_without_second_handle():
    hub = _Hub(out=[protocol.system_note("写好了")])
    s = _session(hub)
    pushed = []
    defer, works = _defer_capture()
    frame = protocol.mod_intel_import(["甲模组"])

    s.on_frame(frame, emit=pushed.append, defer=defer)
    n_after_first = len(pushed)
    s.on_frame(protocol.mod_intel_import(["甲模组"]), emit=pushed.append, defer=defer)

    assert len(works) == 1, "在途时不该再 defer 第二个慢活"
    assert len(pushed) == n_after_first + 1, "只多一条『稍等』回执"
    assert any("稍等" in t for t in _visible_text(pushed))
    assert hub.calls == [], "两次都没真正跑 handle（第一次也还只是在 work 里）"

    # 跑完第一次 → busy 清除 → 再点能正常 defer 第二次
    works[0]()
    assert not s._busy_jobs
    s.on_frame(frame, emit=pushed.append, defer=defer)
    assert len(works) == 2, "完成后可以再跑"


def test_busy_key_is_per_npc_for_compress():
    """压缩按 npc_id 分键：压甲不挡压乙（各压各的）。"""
    hub = _Hub()
    s = _session(hub)
    defer, works = _defer_capture()
    s.on_frame(protocol.compress("甲"), emit=lambda f: None, defer=defer)
    s.on_frame(protocol.compress("乙"), emit=lambda f: None, defer=defer)
    assert len(works) == 2, "不同 npc 的压缩互不挡"
