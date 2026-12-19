"""rpc.intel —— 模组情报的四条请求帧。

每一条都回**同一形状**的 `mod_intel` 帧（列表 + 开关 + 是否扫过 + 一句回执）。
理由和设置页那条一样：界面不需要为每种回执写一套分支，改完直接重画一屏；
而"改完什么都没回来"在真机上就是"点了没反应"，那是 bug 不是已知限制。
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from ...storage.mod_intel_store import HIDDEN, LEVELS, PUBLIC, ModIntelStore
from .. import protocol
from . import handler

_store: Optional[ModIntelStore] = None


def bind_store(st: ModIntelStore) -> ModIntelStore:
    """装配点：让面板（本模块）和只读工具（mod_intel_tools）共用**同一份** store。

    为什么必须共用：两份实例各自 `_ensure` 同一份 json，开关 toggle 写进 A 的内存态后
    B 若不重读盘就永远停在旧值——面板开了开关、工具那侧还当它关着。braind 启动时调一次，
    把唯一实例给工具 install、再 bind 到这里；没调（单测直接建 hub）时下面仍懒建兜底。
    """
    global _store
    _store = st
    return st


def bound_store() -> Optional[ModIntelStore]:
    """当前被绑定的实例（装配自检用）；没装配过时是 None。"""
    return _store


def store(hub: Any) -> ModIntelStore:
    global _store
    if _store is None:
        _store = ModIntelStore(log=getattr(hub, "_log", None))
    return _store


def _frame(hub: Any, note: str = "", npc_id: str = "") -> List[Dict[str, Any]]:
    st = store(hub)
    return [protocol.mod_intel(st.list_mods(), st.is_enabled(), st.count() > 0, note, npc_id)]


@handler(protocol.REQ_MOD_INTEL_TOGGLE)
def toggle(hub: Any, frame: Dict[str, Any], npc_id: str) -> List[Dict[str, Any]]:
    st = store(hub)
    on = st.set_enabled(bool(frame.get("on")))
    if on and st.count() == 0:
        return _frame(hub, "已开启，但还没扫过——点「重新扫描」收本机清单", npc_id)
    return _frame(hub, "已开启" if on else "已关闭（清单留着，NPC 不再读到它）", npc_id)


@handler(protocol.REQ_MOD_INTEL_SAVE)
def save(hub: Any, frame: Dict[str, Any], npc_id: str) -> List[Dict[str, Any]]:
    items = frame.get("items")
    if not isinstance(items, list):
        return _frame(hub, "扫描结果形状不对，没收（双手侧看一下日志）", npc_id)
    st = store(hub)
    had = st.count() > 0
    got = st.replace_mods(items)
    note = f"扫到 {got['count']} 个"
    if had:
        # 面板现在每次打开都自动扫一遍，所以"和上次一样"也要说出来——
        # 否则玩家换完模组分不清是"扫过了确实没变"还是"根本没扫到"。
        seg = []
        for key, word in (("added", "新增"), ("removed", "移除")):
            names = got[key]
            if not names:
                continue
            shown = "、".join(names[:3]) + (f"…共 {len(names)} 个" if len(names) > 3 else "")
            seg.append(f"{word} {shown}")
        note = (("已同步：" + "，".join(seg)) if seg else "已同步，和上次一致")
        note += f"（共 {got['count']} 个）"
    if got["dropped"]:
        note += f"，另丢弃 {got['dropped']} 条（重名/空名/形状不对/超出上限）"
    return _frame(hub, note, npc_id)


@handler(protocol.REQ_MOD_INTEL_LIST)
def listing(hub: Any, frame: Dict[str, Any], npc_id: str) -> List[Dict[str, Any]]:
    return _frame(hub, "", npc_id)


@handler(protocol.REQ_MOD_INTEL_LEVEL)
def level(hub: Any, frame: Dict[str, Any], npc_id: str) -> List[Dict[str, Any]]:
    st = store(hub)
    lv = str(frame.get("level") or "")
    if lv not in LEVELS:
        return _frame(hub, f"不认识的可见级「{lv}」，没改", npc_id)
    got = st.set_level(str(frame.get("name") or ""), lv)
    if not got.get("saved"):
        return _frame(hub, got.get("reason") or "没改", npc_id)
    return _frame(hub, f"已把「{got['name']}」设为{ {'public':'共识','rumor':'传闻','hidden':'保密'}[lv] }", npc_id)


# ---- 导入扩展世界观 ----
# 玩家要的是"扫完模组顺手让它们进设定"，而不是自己去抄。三条纪律：
#   ① 保密档不进素材（它得对全世界不存在，包括进文档这一步）；
#   ② 传闻档只给名字 → 让模型写成"传闻"口吻，不许编功能（这本来就是三档语义的落点）；
#   ③ **追加，不覆盖**：world.extend 是玩家自己写的私设，导入不能把它抹了。

IMPORT_KEY = "world.extend"
IMPORT_HEAD = "【本机模组改写 · 由 AI 整理】"

# system 里**不能带人设和聊天方式**。真机第一版走的是现成 reply()，模型以修士口吻回了句
# 「传音阵纹已接，阁下唤我何事？」——就这么被写进了玩家的设定文档。它一旦被当成"某个人"，
# 就先顾着接话。所以这里自己拼两条消息（和压缩器同一套路：直接拿 client 发）。
IMPORT_SYSTEM = (
    "你在替一份修仙世界的设定文档写正文，不是任何角色，也没有对话对象。"
    "不要寒暄、不要自称在下或称对方阁下、不要问对方有什么事、不要写「以下是…」这类前言后话，"
    "只输出正文本身。"
)

IMPORT_TASK = (
    "把下面这份「本机装过的游戏模组」清单改写成游戏内的世界设定，并入八荒世界的扩展设定。要求：\n"
    "1) 用 markdown 列表：每条一行、不超过 20 字，整段控制在 500 字以内"
    "（清单长就写短些，别逐条铺陈——输出越长等得越久）；\n"
    "2) 不要出现「模组 / MOD / 插件 / 安装 / 玩家」这类出戏的词，把它们翻译成这个世界里说得通的事物"
    "（功法、异宝、宗门规矩、天地异变……），名字可雅化但要认得出来；\n"
    "3) 只给了名字、没给说明的条目，写成传闻/秘闻这种不确定语气，**不许编出它能做什么**；\n"
    "4) 只输出列表本身，不要标题、不要解释、不要收尾语。\n\n清单：\n"
)


def looks_like_setting(text: str) -> bool:
    """回的是"设定"还是"一句寒暄"，写进玩家文档之前必须挡住。
    判据故意宽松：够长 + 有列表项就算过，宁可放过也别把玩家真正拿到的内容判死。"""
    t = (text or "").strip()
    if len(t) < 40:
        return False
    for line in t.split(chr(10)):
        s = line.strip()
        if s.startswith(("-", "*", "·")):
            return True
        if s[:1].isdigit() and s[1:2] in (".", "、", ")"):
            return True
    return False


IMPORT_DESC_CAP = 60      # 素材里每条说明只留这么多字：模型要的是"这模组大概干什么"，不是全文
IMPORT_BUDGET = 1600      # 整份素材的字数预算。输入越长，首字越慢，超了就带上前面的就停


def import_source(st: ModIntelStore, names: Optional[List[str]] = None) -> tuple:
    """喂给模型的素材 + 三个计数。

    保密档整条不出现；`names` 给了就只取勾选的那些（勾选本身就是"这几个写进去"）。
    返回 (素材文本, 共识数, 传闻数, 因预算没带上的条数)。
    """
    want = {str(n) for n in (names or []) if n} or None
    lines, n_pub, n_rumor, cut, used = [], 0, 0, 0, 0
    for m in st.list_mods():
        name = m.get("name") or ""
        if want is not None and name not in want:
            continue
        lv = st.level_of(name)
        if lv == HIDDEN:
            continue
        if lv == PUBLIC:
            # 折行与连续空白压成一格，再把说明截短——立绘类模组的 desc 常是几百字公告
            desc = " ".join((m.get("desc") or "").split())
            if len(desc) > IMPORT_DESC_CAP:
                desc = desc[:IMPORT_DESC_CAP] + "…"
            line = f"- {name}：{desc}" if desc else f"- {name}"
        else:
            line = f"- {name}（只听过名字，没人说得出它干什么）"
        if lines and used + len(line) > IMPORT_BUDGET:
            cut += 1
            continue
        used += len(line)
        lines.append(line)
        if lv == PUBLIC:
            n_pub += 1
        else:
            n_rumor += 1
    return chr(10).join(lines), n_pub, n_rumor, cut


GEN_TIMEOUT = 150.0


def _gen_client(hub: Any, engine: Any) -> Any:
    """一次要写几百字正文，比接话慢得多，而客户端的超时是**实例级**的 60s（真机就是
    60s 到点报了 TimeoutError）。这里单独拿一份长超时的，不动聊天那份——接话本来就该快，
    慢了直接断才对。"""
    c = getattr(engine, "_client", None)
    if c is not None and float(getattr(c, "_timeout", 0) or 0) >= GEN_TIMEOUT:
        return c
    from ...llm.client import OpenAICompatClient
    log = getattr(hub, "_log", None) or (lambda *a, **k: None)
    return OpenAICompatClient(log=log, timeout=GEN_TIMEOUT)


@handler(protocol.REQ_MOD_INTEL_IMPORT)
def import_world(hub: Any, frame: Dict[str, Any], npc_id: str) -> List[Dict[str, Any]]:
    st = store(hub)
    if st.count() == 0:
        return _frame(hub, "清单是空的，没东西可导入——先点「重新扫描」", npc_id)
    picked = frame.get("names")
    if not isinstance(picked, list) or not picked:
        # 空勾选不等于"全选"——那是玩家自己点的，别替他决定写哪些
        return _frame(hub, "还没勾选要写进去的模组（默认全不选，可点「全选」）", npc_id)
    src, n_pub, n_rumor, cut = import_source(st, [str(x) for x in picked])
    if not src:
        return _frame(hub, "勾到的不是保密档、就是对不上这份清单，没东西可写", npc_id)
    engine = getattr(hub, "_engine", None)
    models = getattr(hub, "_models", None) or getattr(engine, "_models", None)
    if models is None:
        return _frame(hub, "大脑还没接上模型档位，生成不了（去「模型管理」加一个）", npc_id)
    entry = models.active()
    if entry is None:
        return _frame(hub, "还没有可用的模型档位（去「模型管理」加一个）", npc_id)
    ready, why = models.ready(entry)
    if not ready:
        return _frame(hub, f"档位没就绪，没生成：{why}", npc_id)

    msgs = [{"role": "system", "content": IMPORT_SYSTEM},
            {"role": "user", "content": IMPORT_TASK + src}]
    try:
        got = _gen_client(hub, engine).chat(entry, msgs, models.key_for(entry["id"]))
    except Exception as e:
        return _frame(hub, f"生成请求出错了：{type(e).__name__}: {e}", npc_id)
    if not got.ok:
        return _frame(hub, f"没生成出来：{got.error or '模型回了空'}", npc_id)
    body = str(got.text).strip()
    if not looks_like_setting(body):
        return _frame(hub, "模型回的不像设定（多半又在接话），这次没往「扩展世界观」里写", npc_id)

    ps = hub._store()
    old = ps.text(IMPORT_KEY)
    block = IMPORT_HEAD + chr(10) + body
    merged = (old.rstrip() + chr(10) * 2 + block) if old.strip() else block
    err = ps.write(IMPORT_KEY, merged)
    if err:
        return _frame(hub, err, npc_id)
    tail = f"；素材超预算还有 {cut} 条没带上" if cut else ""
    return _frame(hub, f"已把 {n_pub + n_rumor} 个模组改写成设定，追加到「扩展世界观」末尾"
                       f"（共识 {n_pub}、传闻 {n_rumor}{tail}；原有 {len(old)} 字一个字没动，"
                       f"现在 {len(merged)} 字）", npc_id)
