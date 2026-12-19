"""ToolBox.panel —— 功能盒本体。

它只做三件事：列条目、把一次点击编成帧、**在接口还没接上时给出可见回执**。
"点了没反应"是旧项目被投诉过多次的缺陷（礼物面板、附件条的 ✕），所以这里把它当硬约束。

四种 mode 的落点（与旧项目 `chat_actions.py` 对齐，但**不在 UI 侧做游戏动作**）：
- `message`/`send` → 一句玩家话（走回合）；
- `fill`           → 填半句给 UI 回填，**不发**；补完词再走玩家正常发送那条路；
- `panel`          → 交给注册的界面处理器；
- `action`         → 大脑侧执行表（`brain/actions/runner.py`）。碰游戏世界的东西
                      不在这层，面板只负责把"点了"报上去。
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

from brain.transport import protocol

_SEND_LIKE = ("message", "send")


class ToolBoxPanel:
    def __init__(self, registry, log: Callable[..., None] = print,
                 panels: Optional[Dict[str, Callable[[str, Dict[str, Any]], Optional[Dict[str, Any]]]]] = None,
                 runner: Any = None):
        self._reg = registry
        self._log = log
        self._panels: Dict[str, Callable[[str, Dict[str, Any]], Optional[Dict[str, Any]]]] = dict(panels or {})
        # 大脑侧动作执行表。None = 没接：点了给可见回执，不假装执行过。
        self._runner = runner
        self._persisted = False

    def entries(self) -> List[Dict[str, Any]]:
        """给面板渲染用：key/label/icon 是主体，group/order 决定排列。

        `fill` 与其余模式的形状**刻意不同**：只有它要 UI 把台词填进输入框而不是发出去，
        UI 若不认识这个标记，就会把半句话当完整的话发掉——那是能被玩家直接看见的错误。
        """
        out: List[Dict[str, Any]] = []
        for a in self._reg.entries():
            e = {"key": a["key"], "label": a["label"], "icon": a.get("icon", "box")}
            if a.get("group"):
                e["group"] = a["group"]
            if a.get("mode") == "fill":
                e["fill"] = True
                if a.get("hint"):
                    e["hint"] = a["hint"]
            out.append(e)
        return out

    def flush_seeds(self) -> None:
        """把补齐的内置动作写回用户清单（一次）。启动处与面板首次列条目时都可调，幂等。"""
        if self._persisted:
            return
        self._persisted = True
        fn = getattr(self._reg, "persist_seeds", None)
        err = fn() if callable(fn) else ""
        if err:
            self._log(f"[toolbox] 内置动作没写回清单（不影响使用）：{err}")

    def register_panel(self, key: str, handler: Callable[[str, Dict[str, Any]], Optional[Dict[str, Any]]]) -> None:
        """Phase 3 的接缝：赠送选物面板在这里挂进来。"""
        self._panels[key] = handler

    def pick(self, npc_id: str, key: str) -> Optional[Dict[str, Any]]:
        entry = self._reg.get(key)
        if entry is None:
            self._log(f"[toolbox] 清单里没有动作 {key!r}（可能刚被删/写错）")
            return protocol.system_note(f"没有这个动作：{key}", npc_id)

        mode = entry.get("mode") or "message"

        # 先校验对话对象，再分派：`action` 若在未选人时也往下走，会生成一条
        # npc_id 为空的 player_message——它到大脑那边只会换回「先选一位道友」，
        # 玩家看到的是自己那句话说了一半似的。宁可在本地就说清楚。
        if mode != "panel" and entry.get("target", "npc") == "npc" and not str(npc_id or "").strip():
            self._log(f"[toolbox] 动作 {key} 需要对话对象，但 npc_id 为空 → 出回执")
            return protocol.system_note("这个动作要先选中一位对话对象")

        if mode == "action":
            return self._run(npc_id, entry)

        if mode == "fill":
            # 不发：玩家还要补词。帧里带 fill=True，UI 据此回填输入框而不是送进回合。
            return protocol.fill_text(npc_id, entry.get("text", ""), entry.get("hint", ""), key)

        if mode == "panel" or entry.get("target") == "self":
            handler = self._panels.get(key)
            if handler is None:
                self._log(f"[toolbox] 动作 {key} 需要界面，但未注册处理器 → 出回执而不是静默")
                return protocol.system_note(f"「{entry['label']}」的界面还没接上", npc_id)
            return handler(npc_id, entry)

        if mode in _SEND_LIKE:
            return protocol.player_message(npc_id, entry["text"])

        # 校验层已经只放过已知 mode；走到这里说明内存在别人手里被改过——照样要能看见
        self._log(f"[toolbox] 动作 {key} 的 mode 不认识：{mode!r} → 出回执")
        return protocol.system_note(f"「{entry['label']}」的动作类型不认识：{mode}", npc_id)

    def _run(self, npc_id: str, entry: Dict[str, Any]) -> Dict[str, Any]:
        """`action` 模式：交给大脑侧执行表。没装执行器/键没接线都要说出来。"""
        key = entry["key"]
        if self._runner is None:
            self._log(f"[toolbox] 动作 {key} 是 action 模式，但没装执行表")
            return protocol.system_note(f"「{entry['label']}」还没接到执行器（本轮不装成功）", npc_id)
        try:
            return self._runner.run(npc_id, entry)
        except Exception as e:
            self._log(f"[toolbox] 动作 {key} 执行炸了：{type(e).__name__}: {e}")
            return protocol.system_note(f"「{entry['label']}」没执行成：{type(e).__name__}: {e}", npc_id)
