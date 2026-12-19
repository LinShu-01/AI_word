"""tools.mod_intel_tools —— 情报层通向模型的**两个出口**，都在这一层裁剪。

`query_mod_intel`：NPC 主动问才给（长，可以带说明）；
`system_note`（C4）：每句都拼在 system 末尾的「模组志」（短，带预算和自律尾）。

按级裁剪**在这一层**做（`store.list_mods()` 是全量带级、给面板用的）。
理由：面板是玩家在管自己的东西，必须看得见保密档；而这个工具的输出会流进模型的嘴，
所以传闻级只给名字、保密级整条消失——两件事的读者不同，不能共用一个裁剪点。

一条容易写错的纪律：**开关关掉时不摘工具表**，只在执行时明确拒绝。
摘表会让提示词前缀变化 → 整段上下文缓存失效；而且"表里有这条、问了说不许用"
比"表里忽然少一行"更容易被模型正确理解成"玩家没开"。
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from ..storage.mod_intel_store import HIDDEN, ModIntelStore
from .registry import READONLY, Tool, get, register

MAX_LIST = 20

_store: Optional[ModIntelStore] = None


def query_mod_intel(args: Dict[str, Any]) -> Dict[str, Any]:
    st = _store
    if st is None:
        return {"success": False, "error": "这台机器还没接上模组情报"}
    if not st.is_enabled():
        return {"success": False, "error": "玩家没让我看本机其他模组的资料"}
    if st.count() == 0:
        return {"success": False, "error": "还没扫过本机的模组清单"}

    frag = str(args.get("mod") or "").strip()
    if not frag:
        rows = [b for b in (st.brief(m["name"]) for m in st.list_mods()) if b]
        return {"success": True, "data": {"mods": rows[:MAX_LIST],
                                          "more": max(0, len(rows) - MAX_LIST)}}

    exact = st.brief(frag)
    if exact:
        return {"success": True, "data": {"mod": exact}}

    hits = st.candidates(frag)
    if len(hits) == 1:
        got = st.brief(hits[0])
        if got:
            return {"success": True, "data": {"mod": got}}
    if len(hits) > 1:
        # 多个像的：把候选给出去，让模型去问玩家是哪一个，而不是自己挑一个编下去
        return {"success": True, "data": {"candidates": hits[:MAX_LIST],
                                          "note": "名字像的有好几个，先问清是哪个再说话"}}
    return {"success": False, "error": f"没听过叫「{frag}」的模组"}


def install(store: ModIntelStore) -> Tool:
    """把工具接到一个具体的 store 上并注册。装配层在启动时调一次。

    幂等：注册表里已经有同名工具时**只换 store、不重复注册**——-braind 只装一次，
    但测试里反复 install 不同临时 store 是常态，重复克隆 Tool 会让"表里有几行"变成看调用次数。
    """
    global _store
    _store = store
    existing = get("query_mod_intel")
    if existing is not None:
        return existing
    return register(Tool(
        "query_mod_intel",
        "查本机装了哪些其他模组（只读）。留空列全部；给名字可模糊匹配。"
        "注意：只听过名字的不代表知道它能干什么。",
        query_mod_intel, kind=READONLY, order=980,
    ))


def bound_store() -> Optional[ModIntelStore]:
    """工具当前绑到哪一份 store——装配自检与"面板/工具同一实例"契约用。"""
    return _store


def system_note() -> str:
    """C4：给 system 末尾那段「模组志」。

    和 `query_mod_intel` 同一套裁剪口径（传闻只给名字、保密整条消失），但形态不同是有原因的：
    工具是"NPC 问了才给"，可以长；这段**每一句都在**，所以走 `summary()` 那份带 300 字预算
    和自律尾的紧凑形态——宁可爱少，不能每轮多烧几百字。
    没绑定 / 开关关掉 / 还没扫过都返回空串：调用方按空串**不拼这段**，
    而不是留一个「模组志」空标题让模型以为有东西。
    """
    st = _store
    if st is None or not st.is_enabled():
        return ""
    return st.summary().strip()
