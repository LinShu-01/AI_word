"""actions.runner —— 玩家主动发起动作的执行表（`mode=action`）。

与 `brain/tools/` 的分工：那边是**给模型用**的工具（NPC 侧能力），这里是
**玩家在功能盒里亲手点**的动作。旧项目把这类动作接在 C# 原生执行面上，逐键
逆向、逐个真机验证——所以本层的纪律是：

1. **没接线就明说**：键不在表里 → 可见回执 + 一行日志，绝不回一句"已执行"；
2. **注册即声明**：`register(key, fn)` 是唯一入口，`fn(npc_id, entry) -> 帧`；
3. **不碰游戏对象**：真正改世界的那一半在双手侧（C# / GameAdapter），
   这里只产出下发帧。所以本层可以脱离游戏单测。

2026-12-13 移植 A6 路线 B：原生动作键（lundao/shuangxiu/jiucuo/yaoqing）
发 exec_native_action 帧 → hub 透传给 C# → NativeActionExecutor 启动游戏内置面板。
同时 hub 自动把 say 转成 player_message 进回合 → NPC 回应。
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Tuple

from brain.transport import protocol

Runner = Callable[[str, Dict[str, Any]], Dict[str, Any]]


class ActionRunner:
    def __init__(self, log: Callable[..., None] = print):
        self._log = log
        self._fns: Dict[str, Runner] = {}

    def register(self, key: str, fn: Runner) -> None:
        k = str(key or "").strip()
        if not k:
            raise ValueError("动作执行键不能为空")
        if k in self._fns:
            self._log(f"[actions] 执行键 {k!r} 被重新注册")
        self._fns[k] = fn

    def has(self, key: str) -> bool:
        return str(key or "").strip() in self._fns

    def keys(self) -> List[str]:
        return sorted(self._fns)

    def run(self, npc_id: str, entry: Dict[str, Any]) -> Dict[str, Any]:
        key = str(entry.get("action") or entry.get("key") or "").strip()
        fn = self._fns.get(key)
        if fn is None:
            self._log(f"[actions] 动作 {key!r} 没有接线（清单里有、执行表里没有）")
            return protocol.system_note(
                f"「{entry.get('label', key)}」还没接到执行器（这个动作要逐个接线）", npc_id)
        try:
            out = fn(npc_id, entry)
        except Exception as e:
            self._log(f"[actions] 动作 {key!r} 执行炸了：{type(e).__name__}: {e}")
            return protocol.system_note(f"「{entry.get('label', key)}」没执行成：{type(e).__name__}: {e}", npc_id)
        if not isinstance(out, dict):
            self._log(f"[actions] 动作 {key!r} 的处理器返回了 {type(out).__name__}，不是帧")
            return protocol.system_note(f"「{entry.get('label', key)}」执行了但没给回执（看日志）", npc_id)
        return out


# ---- 原生动作表（真启动游戏内置面板）----
# key 必须和清单 SEED_ACTIONS 完全一致！runner.py 不认识清单里没有的 key。
# C# NativeActionExecutor.cs 也有一份同 key 表（action_key → WorldUnitAIAction 后缀）
_NATIVE_ACTIONS: Dict[str, Tuple[str, str]] = {
    "lundao": ("论道", ""),       # lundao = 1037 （agent_loop 真机）
    "dual": ("双修", ""),         # dual = shuangxiu = 1031
    "spar": ("切磋", ""),         # spar = jiucuo = 1061
    "invite": ("邀约", ""),       # invite = yaoqing = 1045
    "team": ("组队", ""),         # 暂未接原生执行器（agent_loop 也没接），走 send 回退
}
NATIVE_KEYS = set(_NATIVE_ACTIONS.keys())


def _native(npc_id: str, entry: Dict[str, Any]) -> Dict[str, Any]:
    """原生动作键 → 发 exec_native_action 帧。hub 会同时把 say 转成 player_message 进回合。

    清单里动作的台词字段叫 `text`（不是 `say`）——商汤小浣熊的口径。runner 优先读 text，
    没有再 fallback say。两边都空则报错。
    """
    key = str(entry.get("action") or entry.get("key") or "").strip()
    label, _ = _NATIVE_ACTIONS.get(key, (entry.get("label") or key, ""))
    # 组队暂未接原生执行器 → 回退成 player_message（和商汤口径一致：发一句玩家话让 NPC 回应）
    if key == "team":
        text = str(entry.get("text") or "").strip()
        if not text:
            return protocol.system_note("「组队」没配置台词", npc_id)
        return protocol.player_message(npc_id, text)
    say = str(entry.get("text") or "").strip() or str(entry.get("say") or "").strip()
    if not say:
        return protocol.system_note(f"「{label}」没配置台词，先在清单里填一句", npc_id)
    return protocol.exec_native_action(npc_id, key, say=say, label=label)


def install(log: Callable[..., None] = print) -> "ActionRunner":
    """装配点：建一张执行表并接上已落地的动作。启动处调一次即可。

    幂等（重复调用得到新表但仍然只有这几条）；不接任何需要游戏进程的东西，
    所以单测与 `--no-llm` 启动都能跑。
    """
    r = ActionRunner(log=log)
    for k in _NATIVE_ACTIONS:
        r.register(k, _native)
    return r
