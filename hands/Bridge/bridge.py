"""hands.Bridge.bridge —— 双手侧最小桥接（Phase 0 用 Python 桩，将来 C# 说同一套协议替换它）。

只做双手该做的：把玩家操作编成帧发出、把收到的帧交给渲染层（消息流 + 左栏会话列表）。
不做"决定说什么"的决策（那是大脑的事）。
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

from brain.transport import protocol

from hands.UI.Contacts import ConversationList
from hands.UI.ToolBox import ToolBoxPanel
from hands.UI.transcript import Transcript


class HandsBridge:
    def __init__(self, hands_end, transcript: Optional[Transcript] = None, log: Callable[..., None] = print,
                 contacts: Optional[ConversationList] = None, toolbox: Optional[ToolBoxPanel] = None):
        self._end = hands_end
        self.log = log
        self.transcript = transcript if transcript is not None else Transcript(log=log)
        self.contacts = contacts if contacts is not None else ConversationList(log=log)
        self.toolbox = toolbox

    # ---- 发送 ----
    def send_player_message(self, npc_id: str, text: str,
                            images: Optional[List[Dict[str, Any]]] = None) -> Optional[Dict[str, Any]]:
        text = (text or "").strip()
        if not text and not images:
            # 空发送在双手侧就拦掉并留痕：不让它变成聊天流里一条谁也看不见的空气泡
            self.log("[bridge] 空消息（无文字也无附件）→ 不发送")
            return None
        frame = protocol.player_message(npc_id, text, images=images)
        self._present(frame, to_brain=True)
        return frame

    def run_action(self, npc_id: str, key: str) -> Optional[Dict[str, Any]]:
        """功能盒点一下。返回上屏用的帧（可能是给大脑的 player_message，也可能是本地回执）。"""
        if self.toolbox is None:
            self.log("[bridge] 未接动作清单 → 功能盒不可用")
            self._present(protocol.system_note("功能盒还没接上", npc_id))
            return None
        frame = self.toolbox.pick(npc_id, key)
        if frame is None:
            # 处理器自己弹了界面（Phase 3 的选物面板就是这样），不算失败
            self.log(f"[bridge] 动作 {key} 由界面自行处理，无消息上屏")
            return None
        self._present(frame, to_brain=protocol.kind(frame) == protocol.EV_PLAYER_MESSAGE)
        return frame

    # ---- 接收 ----
    def recv(self) -> Optional[Dict[str, Any]]:
        """取此刻到达的任意一帧：一律上屏 + 更新左栏（未读就是这么来的）。"""
        frame = self._end.recv_nowait()
        if frame is None:
            return None
        self._present(frame)
        return frame

    def wait_reply(self, npc_id: str) -> Optional[Dict[str, Any]]:
        """取该 NPC 的 npc_reply（Phase 0 回环里一轮即有；真机是异步到达）。
        装饰帧（typing/增量/顶栏百分比）照常上屏但不算回话——桩和 C# 一样按帧分诊。"""
        for _ in range(16):
            frame = self.recv()
            if frame is None:
                return None
            if protocol.kind(frame) == protocol.EV_NPC_REPLY and frame.get("npc_id") == npc_id:
                return frame
            if protocol.is_chrome(frame):
                continue
            self.log(f"[bridge] 先到的不是 {npc_id} 的回复（{protocol.kind(frame)!r}）→ 已上屏并计未读")
            return None
        self.log("[bridge] 连收 16 帧都不是回话（本轮按没回处理）")
        return None

    def open_chat(self, npc_id: str):
        return self.contacts.open(npc_id)

    def close_chat(self) -> None:
        self.contacts.close()

    # ---- 内部 ----
    def _present(self, frame: Dict[str, Any], to_brain: bool = False) -> None:
        blocks = self.transcript.ingest(frame)
        self.contacts.ingest(frame, blocks)   # 预览取自渲染结果，Contacts 不认识消息类型
        if to_brain:
            self._end.send(frame)
