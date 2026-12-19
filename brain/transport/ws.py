"""transport.ws —— 真实 WebSocket 传输（brain 服务端 / hands 客户端）。

证明：业务层（hub/agent）与传输解耦——把 loopback 换成 ws，hub.handle 一字不改。
将来 C# 双手连的就是这个 WS 服务端（同一套 protocol 帧）。
"""
from __future__ import annotations
import asyncio
import json
from typing import Any, Dict

import websockets

from . import protocol


async def serve_brain(hub, host: str = "127.0.0.1", port: int = 8799, session=None,
                      log=print):
    """大脑侧 WS 服务：收到一帧 JSON → hub.handle → 把产出的每帧回发。

    `session` 传入时（真机双手）改走视图投影：连上先推 boot，帧交给 session，
    下发的是画好的 Block。hub 本身两者都不感知——传输与业务解耦就是这么用的。

    真机那条路是**推送式**的：session 拿到 `emit`（线程安全）就边走边发，拿到 `defer`
    就把等模型的活排进队列。全都在读循环里同步跑完的话，玩家按完回车要等模型说完才看得见
    自己那句话 —— 那几秒界面一片安静，跟没发出去长得一模一样。
    """
    async def _conn(ws):
        loop = asyncio.get_running_loop()
        out: asyncio.Queue = asyncio.Queue()
        turns: asyncio.Queue = asyncio.Queue()

        def emit(frame: Dict[str, Any]) -> None:
            # 模型那边的回调来自工作线程；从事件循环里调它也合法。
            loop.call_soon_threadsafe(out.put_nowait, frame)

        def defer(work) -> None:
            turns.put_nowait(work)

        async def writer():
            while True:
                frame = await out.get()
                try:
                    await ws.send(json.dumps(frame, ensure_ascii=False))
                except Exception as e:
                    # 发不出去=断了。说一声并收摊，别把帧堆在没人取的队列里假装还在聊。
                    log(f"[ws] 下发失败，断开这路连接：{type(e).__name__}: {e}")
                    await ws.close()
                    return

        async def worker():
            while True:
                work = await turns.get()
                try:
                    # urllib 是阻塞的：让它占着事件循环，玩家下一条消息连"上屏"都等不到。
                    await asyncio.to_thread(work)
                except Exception as e:
                    log(f"[ws] 这回合没跑完：{type(e).__name__}: {e}（连接继续）")

        pump = asyncio.create_task(writer())
        hand = asyncio.create_task(worker())
        try:
            if session is not None:
                for f in session.boot():
                    out.put_nowait(f)
            async for raw in ws:
                try:
                    frame = json.loads(raw)
                except json.JSONDecodeError:
                    emit(protocol.error("", "非法 JSON"))
                    continue
                if session is not None:
                    session.on_frame(frame, emit, defer)
                else:
                    for one in hub.handle(frame):
                        emit(one)
        finally:
            pump.cancel()
            hand.cancel()
    return await websockets.serve(_conn, host, port)


class WsHands:
    """双手侧 WS 客户端：发一帧、收一帧（Phase 0 一问一答够用）。"""

    def __init__(self, url: str = "ws://127.0.0.1:8799"):
        self.url = url
        self._ws = None

    async def __aenter__(self):
        self._ws = await websockets.connect(self.url)
        return self

    async def __aexit__(self, *exc):
        if self._ws:
            await self._ws.close()

    async def roundtrip(self, frame: Dict[str, Any]) -> Dict[str, Any]:
        await self._ws.send(json.dumps(frame))
        for _ in range(16):
            raw = await self._ws.recv()
            got = json.loads(raw)
            # 装饰帧（顶栏百分比这类）不是"回话"：桩和真双手一样跳过它，别拿它当答案
            if not protocol.is_chrome(got):
                return got
        raise TimeoutError("连收 16 帧都是装饰帧，回话没来")
