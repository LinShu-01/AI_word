"""protocol —— 消息帧的唯一事实源（brain ↔ hands 两侧共用同一形状）。

Phase 0 只定最小闭环用到的帧；字段名两侧必须一致（旧项目栽过 exe 落后一版 → 静默吞）。
帧就是 dict（JSON 可序列化）。加新帧类型先改这里。
"""
from __future__ import annotations
from typing import Any, Dict, List, Optional

# ---- 渲染键（msg_kind）：hands 侧注册表按它选渲染器 ----
# 与 event 分开是刻意的：event 管**路由**（hub 处理谁），msg_kind 管**长什么样**（UI 画什么）。
# 旧项目两者混在一个大 switch 里，加一种消息要同时改传输和 UI。
TEXT = "text"
IMAGE = "image"
GIFT = "gift"             # 带礼物的玩家消息：单独一种渲染键，别让卡片混进图片气泡
SYSTEM = "system"
MODEL_LIST = "model_list"     # 界面装饰（档位 chip 的数据），不进消息流
CONTACTS = "contacts"         # 界面装饰（左列有谁），同样不进消息流
PROMPTS = "prompts"           # 界面装饰（提示词清单 + 现值），编辑结果另走 request
TYPING = "typing"             # 「正在输入」那一行，同样不进消息流

# ---- 发信方（side）：渲染器据此产出内容，具体左右对齐由窗决定 ----
SIDE_PLAYER = "player"
SIDE_NPC = "npc"
SIDE_SYSTEM = "system"

# ---- 事件名（路由键）----
EV_PLAYER_MESSAGE = "player_message"
EV_NPC_REPLY = "npc_reply"
EV_SYSTEM_NOTE = "system_note"
EV_SAVE_HAPPENED = "save_happened"   # 双手→大脑：游戏存档（手动/自动都算）→ 固化未落定草稿
EV_LOAD_HAPPENED = "load_happened"   # 双手→大脑：读档/进世界 → 丢弃未固化草稿，回到存档时刻
EV_UI_RENDER = "ui_render"
EV_BOOT = "boot"
EV_MODEL_LIST = "model_list"
EV_CONTACTS = "contacts"
EV_PROMPTS = "prompts"
EV_NPC_TYPING = "npc_typing"   # 「对面正在输入」那一行（开/关），不进消息流
EV_NPC_APPEND = "npc_append"   # 流式回话的增量，界面把它接在最后那个气泡上
EV_FILL_TEXT = "fill_text"     # 功能盒 fill：把半句台词交给界面填进输入框，**不是消息**
EV_EXEC_NATIVE_ACTION = "exec_native_action"  # 原生动作启动：Brain → C#，让 C# 真启动游戏内置面板
EV_NATIVE_ACTION_END = "native_action_end"    # 原生动作结束：C# → Brain，NPC 据此说一句真实的收尾
EV_GIFT_RESOLVE = "gift_resolve"     # 大脑→双手：NPC 按人设决定收下/婉拒，双手据此真转移 + 回写卡片
EV_NPC_GIFT_ANSWER = "npc_gift_answer"   # 双手→大脑：玩家对 NPC 送来的礼表了态（收下/谢绝）——双手这侧已办完转移，大脑让 NPC 接话
EV_NATIVE_GIFT_DONE = "native_gift_done"   # 双手→大脑：玩家走游戏原生赠礼动作的结果
EV_GIFT_RECALL = "gift_recall"       # 双手→大脑：玩家把一张"待领取"的礼撤回了（撤回可能落在 NPC 那轮还没说完的 1~2 秒里，大脑要把那轮按撤回重说）
REQ_RUN_ACTION = "run_action"
REQ_SET_MODEL = "set_model"
REQ_MODEL_SAVE = "model_save"
REQ_MODEL_DELETE = "model_delete"
REQ_PROMPT_SAVE = "prompt_save"     # 写一段提示词（键 + 全文）
REQ_PROMPT_RESET = "prompt_reset"   # 删掉用户覆盖，回到出厂默认
REQ_PROMPT_LIST = "prompt_list"     # 打开提示词页时现要一份（带当前对话对象 → 人设行才全）
REQ_NPC_LIST = "npc_list"       # 双手报「游戏里有谁」，大脑据此投影左列
REQ_OPEN_NPC = "open_npc"       # 点开某人（视图状态归双手，这条只让大脑知道在跟谁说话）
REQ_COMPRESS = "compress"       # 点顶栏"上下文 xx%"→ 把旧对话折进摘要
REQ_HISTORY = "history"         # 翻更早的聊天记录（分页：before_seq 往回取）
REQ_CHAT_DIR_GET = "chat_dir_get"
REQ_CHAT_DIR_SET = "chat_dir_set"
EV_CONTEXT_USAGE = "context_usage"  # 顶栏那条"上下文 xx%"（chrome，不进消息流）
EV_HISTORY = "history"              # 回放的历史气泡块（chrome：双手前插，不进气泡语义）
EV_CHAT_DIR = "chat_dir"            # 聊天存储目录现值（设置页用）
# 通讯录分类（linshu-fix c7ad5c7 移植）：名录真相在 categories.json，这些帧只做读写与下发。
REQ_CATEGORY_LIST = "category_list"
REQ_CATEGORY_CREATE = "category_create"
REQ_CATEGORY_DELETE = "category_delete"
REQ_CATEGORY_ADD = "category_add"
REQ_CATEGORY_REMOVE = "category_remove"
REQ_CATEGORY_IMPORT = "category_import"
EV_CATEGORIES = "categories"        # 名录下发的装饰帧（chome：左栏筛选条用）

# 模组情报（linshu-fix 60322b6 移植）：真相在 mod_intel.json，双手只负责扫与显示。
# 成对的请求/回执，**不挂 boot**——面板打开才要数据，免得每局开局多推一屏模组。
REQ_MOD_INTEL_TOGGLE = "mod_intel_toggle"   # 开/关（关只停注入，数据留盘）
REQ_MOD_INTEL_SAVE = "mod_intel_save"       # 双手扫完把清单灌进来
REQ_MOD_INTEL_LIST = "mod_intel_list"       # 面板要列表（全量带级）
REQ_MOD_INTEL_LEVEL = "mod_intel_level"     # 给某个模组定级
REQ_MOD_INTEL_IMPORT = "mod_intel_import"  # 让玩家的 AI 把清单改写成设定，追加进 world.extend
EV_MOD_INTEL = "mod_intel"                  # chrome：面板的数据帧

# 不进气泡流的装饰帧：视图层原样下发，别交给渲染器（否则模型清单会变成一条"未知消息"）
# 流式那两帧也在里面：它们是"正在画哪一句"的状态，不是新的一条消息。
CHROME_KINDS = frozenset({EV_MODEL_LIST, EV_CONTACTS, EV_PROMPTS, EV_NPC_TYPING, EV_NPC_APPEND,
                          EV_CONTEXT_USAGE, EV_HISTORY, EV_CHAT_DIR, EV_CATEGORIES, EV_MOD_INTEL,
                          EV_GIFT_RESOLVE})   # 收/拒回执只给双手收口，不是一条气泡

# ---- 入向（hands → brain）----
def player_message(npc_id: str, text: str, images: List[Dict[str, Any]] | None = None,
                   gifts: List[Dict[str, Any]] | None = None, gift_id: str = "",
                   synthetic: bool = False, reconfirm: bool = False) -> Dict[str, Any]:
    # 渲染键在**造帧处**定，不留给 UI 猜：带附件的帧就是一条媒体消息，文字退成它的配文。
    # （Phase 3 的赠送同理：带 gifts 的帧换成 GIFT，由那个渲染器自己读字段。）
    # synthetic=True：这句是**程序**为游戏事件造的（论道结束/被拒），不是玩家打的字。
    # 它必须作为"这一轮的输入"喂给模型（NPC 要回应结果），但上屏要画成系统行、
    # 落库要记 sys —— 否则玩家在自己的气泡里看见"自己"说了一句从没说过的话
    # （2026-12-14 用户点名：分清哪些是我发的、哪些是 NPC 发的）。
    f: Dict[str, Any] = {"type": "event", "event": EV_PLAYER_MESSAGE, "npc_id": npc_id,
                         "text": text,
                         "side": SIDE_SYSTEM if synthetic else SIDE_PLAYER,
                         "msg_kind": SYSTEM if synthetic else (GIFT if gifts else (IMAGE if images else TEXT))}
    if synthetic:
        f["synthetic"] = True
    if images: f["images"] = images
    if gifts: f["gifts"] = gifts
    if gift_id: f["gift_id"] = gift_id
    # 话语追认：玩家对一张已退回的卡重新表态。仍是普通文本气泡（不是 GIFT 渲染键），
    # 但带 gifts/gift_id + reconfirm 标志，让 hub 追加"要不要改口"的舞台指示并再收口一次。
    if reconfirm: f["reconfirm"] = True
    return f


def _request(method: str, **fields: Any) -> Dict[str, Any]:
    f: Dict[str, Any] = {"type": "request", "method": method}
    f.update(fields)
    return f


def set_model(model_id: str, npc_id: str = "") -> Dict[str, Any]:
    return _request(REQ_SET_MODEL, id=str(model_id or ""), npc_id=npc_id)


def model_save(entry: Dict[str, Any], npc_id: str = "") -> Dict[str, Any]:
    """新增/修改一档。密钥留空 = 保持原值，`clear_key: true` 才是删除密钥。"""
    return _request(REQ_MODEL_SAVE, entry=entry, npc_id=npc_id)


def model_delete(model_id: str, npc_id: str = "") -> Dict[str, Any]:
    return _request(REQ_MODEL_DELETE, id=str(model_id or ""), npc_id=npc_id)


def prompt_save(key: str, text: str, npc_id: str = "") -> Dict[str, Any]:
    return _request(REQ_PROMPT_SAVE, key=str(key or ""), text=text or "", npc_id=npc_id)


def prompt_reset(key: str, npc_id: str = "") -> Dict[str, Any]:
    return _request(REQ_PROMPT_RESET, key=str(key or ""), npc_id=npc_id)


def prompt_list(npc_id: str = "") -> Dict[str, Any]:
    return _request(REQ_PROMPT_LIST, npc_id=npc_id)


def compress(npc_id: str) -> Dict[str, Any]:
    return _request(REQ_COMPRESS, npc_id=npc_id)


def req_history(npc_id: str, before_seq: int = 0, limit: int = 100) -> Dict[str, Any]:
    return _request(REQ_HISTORY, npc_id=npc_id, before_seq=int(before_seq or 0),
                    limit=int(limit or 100))


def chat_dir_get() -> Dict[str, Any]:
    return _request(REQ_CHAT_DIR_GET)


def chat_dir_set(path: str) -> Dict[str, Any]:
    return _request(REQ_CHAT_DIR_SET, path=str(path or ""))

def mod_intel_toggle(on: bool, npc_id: str = "") -> Dict[str, Any]:
    return _request(REQ_MOD_INTEL_TOGGLE, on=bool(on), npc_id=npc_id)


def mod_intel_save(items: List[Dict[str, Any]], npc_id: str = "") -> Dict[str, Any]:
    return _request(REQ_MOD_INTEL_SAVE, items=list(items or []), npc_id=npc_id)


def mod_intel_list(npc_id: str = "") -> Dict[str, Any]:
    return _request(REQ_MOD_INTEL_LIST, npc_id=npc_id)


def mod_intel_level(name: str, level: str, npc_id: str = "") -> Dict[str, Any]:
    return _request(REQ_MOD_INTEL_LEVEL, name=str(name or ""), level=str(level or ""), npc_id=npc_id)

def mod_intel_import(names: Optional[List[str]] = None, npc_id: str = "") -> Dict[str, Any]:
    """勾选后才导入：`names` 就是玩家打了√的那些，空列表表示"还没选"，不是"全选"。"""
    return _request(REQ_MOD_INTEL_IMPORT, names=list(names or []), npc_id=npc_id)



# ---- 通讯录分类请求（hands → brain）----
def category_list() -> Dict[str, Any]:
    return _request(REQ_CATEGORY_LIST)


def category_create(name: str) -> Dict[str, Any]:
    return _request(REQ_CATEGORY_CREATE, name=str(name or ""))


def category_delete(name: str) -> Dict[str, Any]:
    return _request(REQ_CATEGORY_DELETE, name=str(name or ""))


def category_add(name: str, items: List[Dict[str, Any]], source: str = "manual") -> Dict[str, Any]:
    return _request(REQ_CATEGORY_ADD, name=str(name or ""), items=list(items or []),
                    source=str(source or "manual"))


def category_remove(name: str, npc_id: str) -> Dict[str, Any]:
    return _request(REQ_CATEGORY_REMOVE, name=str(name or ""), npc_id=str(npc_id or ""))


def category_import(name: str, candidates: List[Dict[str, Any]],
                    confirm: List[str] | None = None) -> Dict[str, Any]:
    """刷新关系（按实时关系刷新分类成员）。`confirm` 非空 = 第二次调用，点名批准墓碑成员回归。"""
    return _request(REQ_CATEGORY_IMPORT, name=str(name or ""),
                    candidates=list(candidates or []), confirm=list(confirm or []))


def context_usage(npc_id: str, used_pct: int, msgs: int = 0, chars: int = 0,
                  pending: bool = False) -> Dict[str, Any]:
    """顶栏"上下文 xx%"。used_pct<0 = 还没聊过（界面显示"上下文 —"，仍可点开问一句）。
    pending=True 时界面把条变成"记忆整理中…"并禁点——点了没反馈会被当成按钮坏了。"""
    return {"type": "event", "event": EV_CONTEXT_USAGE, "side": SIDE_SYSTEM,
            "msg_kind": SYSTEM, "npc_id": npc_id, "used_pct": int(used_pct),
            "msgs": int(msgs), "chars": int(chars), "pending": bool(pending)}


def history(npc_id: str, blocks: List[Dict[str, Any]], has_more: bool,
            oldest_seq: int) -> Dict[str, Any]:
    """回放的历史气泡块（渲染好的 Block，和 ui_render 同一形状）。
    双手把它**前插**到该会话流头部；has_more 决定"加载更早"按钮留不留。"""
    return {"type": "event", "event": EV_HISTORY, "side": SIDE_SYSTEM,
            "msg_kind": SYSTEM, "npc_id": npc_id, "blocks": list(blocks or []),
            "has_more": bool(has_more), "oldest_seq": int(oldest_seq or 0)}


def chat_dir(path: str, default: str, is_default: bool = True, hint: str = "") -> Dict[str, Any]:
    return {"type": "event", "event": EV_CHAT_DIR, "side": SIDE_SYSTEM,
            "msg_kind": SYSTEM, "path": path, "default": default,
            "is_default": bool(is_default), "hint": hint}

def mod_intel(mods: List[Dict[str, Any]], enabled: bool, scanned: bool,
              note: str = "", npc_id: str = "") -> Dict[str, Any]:
    """面板那一屏的数据。`scanned=False` 时列表是空的，界面要显示"还没扫过"而不是"没装模组"
    —— 这两件事对玩家是不同的下一步。"""
    return {"type": "event", "event": EV_MOD_INTEL, "npc_id": npc_id,
            "mods": list(mods or []), "enabled": bool(enabled),
            "scanned": bool(scanned), "note": note,
            "side": SIDE_SYSTEM, "msg_kind": SYSTEM}



def as_facts(raw: Any) -> Dict[str, str]:
    """`facts` 的两种形状都认：双手发来的是有序行 `[{k,v}]`，测试手写的可以是 dict。

    顺序有意义：它决定这些资料在 system 里的呈现次序（性别→境界→宗门…）。
    """
    out: Dict[str, str] = {}
    if isinstance(raw, dict):
        rows = [{"k": k, "v": v} for k, v in raw.items()]
    elif isinstance(raw, list):
        rows = raw
    else:
        return out
    for r in rows:
        if not isinstance(r, dict):
            continue
        k = str(r.get("k", "") or "").strip()
        v = str(r.get("v", "") or "").strip()
        if k and v:
            out[k] = v
    return out


def npc_list(npcs: List[Dict[str, Any]], world: str = "",
             player: Optional[List[Dict[str, str]]] = None) -> Dict[str, Any]:
    """双手 → 大脑：游戏里认识的人。条目形状 `{id, name, relation, facts:[{k,v}]}`。

    空列表**不等于**"没有认识的人"——世界没加载时双手该发 null 而不是发这条，
    所以这里收到什么就并集什么，绝不拿它当"清空"的指令（死者快照会永久丢）。

    `world` = 玩家 unitID（存档身份）。换存档时它会变，大脑据此判断是否清档重置
    （见 `view.session._sync_known`）。空串 = 双手没探到身份，**不许**当成"换了档"。
    """
    frame = _request(REQ_NPC_LIST, npcs=list(npcs or []), world=str(world or ""))
    # 玩家自己那行资料：和名单一起走，省一条帧。空 = 这次没探到，大脑据此清掉旧身份。
    if player is not None:
        frame["player"] = [dict(r) for r in player if isinstance(r, dict)]
    return frame


def open_npc(npc_id: str) -> Dict[str, Any]:
    return _request(REQ_OPEN_NPC, npc_id=str(npc_id or ""))

# ---- 出向（brain → hands）----
def npc_reply(npc_id: str, text: str, **extra: Any) -> Dict[str, Any]:
    f: Dict[str, Any] = {"type": "event", "event": EV_NPC_REPLY, "npc_id": npc_id, "text": text,
                         "side": SIDE_NPC, "msg_kind": TEXT}
    f.update(extra)
    return f

def error(npc_id: str, message: str) -> Dict[str, Any]:
    return npc_reply(npc_id, message, error=True)


def save_happened(world: str = "") -> Dict[str, Any]:
    """双手→大脑：游戏存档了（手动/自动都算）。大脑据此固化本局未落定的聊天草稿。"""
    return {"type": "event", "event": EV_SAVE_HAPPENED, "world": str(world or "")}


def load_happened(world: str = "") -> Dict[str, Any]:
    """双手→大脑：读档/进世界了。大脑丢弃未固化草稿、内存回到存档时刻。

    world 是进世界那一刻读到的玩家 unitID；读不到就留空——空的只丢草稿、不换绑。
    """
    return {"type": "event", "event": EV_LOAD_HAPPENED, "world": str(world or "")}


def system_note(text: str, npc_id: str = "") -> Dict[str, Any]:
    """双手侧自产的系统行（点了没接线的动作、状态提示）。

    只在本地上屏，**不发给大脑**——它不是玩家说的话。旧项目的病是"点了叉叉没反应"，
    回执先有，接口后接。
    """
    return {"type": "event", "event": EV_SYSTEM_NOTE, "npc_id": npc_id, "text": text,
            "side": SIDE_SYSTEM, "msg_kind": SYSTEM}


def native_action_end(npc_id: str, label: str, ok: bool = True,
                      outcome: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """双手→大脑：游戏内置动作结束了（玩家在面板里选完 / 游戏判定完 / 被拒）。

    为什么要这一帧：NPC 不能在面板弹出那一刻就表态（会和面板结果打脸），
    但也不能一直不说话（玩家会觉得卡死）。正确时机只有一个 —— 动作真正结束。
    `ok` 目前是"引擎受理"，不是"对方答应"；对方的真实态度由游戏数值决定，
    所以不要让模型把 ok 当成"他同意了"来演。

    `outcome` = C# 从动作实例读到的**客观结局字段**（好感变化 addIntim / 经验 addAbilityExp /
    完成标记 isDiscoveryComplete 等），原样透传。语义未经真机校准——接收方只可当事实陈述，
    不许替模型下"你赢了/他答应了"的结论。缺这个字段时行为与旧版完全一致（向后兼容）。
    """
    f: Dict[str, Any] = {"type": "event", "event": EV_NATIVE_ACTION_END,
                         "npc_id": npc_id or "", "label": label or "动作", "ok": bool(ok)}
    if outcome:
        f["outcome"] = dict(outcome)
    return f


def gift_resolve(gift_id: str, accepted: bool, reason: str = "",
                 reconfirm: bool = False) -> Dict[str, Any]:
    """NPC 的收/拒决定 → 双手。物品此刻才开始转移，卡片状态就地回写。

    只有 `gift_id` 能把"这一张卡"和"这一批物品"钉在一起：按物品名查不到同名多次赠送的差别。
    `reconfirm=True` 表示这是对一张已退回卡的追认：双手要重置一次性锁、允许再转移一次。
    """
    f = {"type": "event", "event": EV_GIFT_RESOLVE, "gift_id": str(gift_id or ""),
         "accepted": bool(accepted), "reason": str(reason or ""),
         "side": SIDE_SYSTEM, "msg_kind": SYSTEM}
    if reconfirm: f["reconfirm"] = True
    return f


def native_gift_done(npc_id: str, summary: str, unit_id: str = "") -> Dict[str, Any]:
    """双手→大脑：玩家在游戏原生赠送面板里送完了，结果由引擎判定。

    `summary` 只写客观事实（收下几件/婉拒几件），别把"他很喜欢"这类演绎塞进来——那是 NPC 该说的话。
    """
    f = {"type": "event", "event": EV_NATIVE_GIFT_DONE, "npc_id": npc_id or "",
         "summary": str(summary or ""), "side": SIDE_SYSTEM, "msg_kind": SYSTEM}
    if unit_id:
        f["unit_id"] = str(unit_id)
    return f


def npc_gift(npc_id: str, gift_id: str, items: List[Dict[str, Any]]) -> Dict[str, Any]:
    """NPC 送玩家：双手据此做**反向**转移（从 NPC 背包扣、加给玩家），卡片就地回写状态。

    卡片本身由同一轮的 npc_reply（msg_kind=gift）渲染出来（bubble + card）；
    这一帧必须排在它**之后**到——先有卡，才改得了卡上的状态。
    """
    return {"type": "event", "event": EV_NPC_GIFT, "npc_id": npc_id or "",
            "gift_id": str(gift_id or ""), "items": list(items or []),
            "side": SIDE_SYSTEM, "msg_kind": SYSTEM}


def gift_recall(npc_id: str, gift_id: str) -> Dict[str, Any]:
    """双手→大脑：玩家在"待领取"卡上点了撤回。

    为什么单独一帧：撤回可能发生在 NPC 那轮还没说完的 1~2 秒里——
    大脑不知道的话，模型那句"好，我收下"照样说出来，可东西其实已经回到玩家手上。
    大脑收到后：把那一轮刚写下的回复撤掉（历史 + 库），改按"对方把礼收了回去"重说一句，
    且不再发 gift_resolve。
    """
    return {"type": "event", "event": EV_GIFT_RECALL, "npc_id": npc_id or "",
            "gift_id": str(gift_id or ""), "side": SIDE_SYSTEM, "msg_kind": SYSTEM}


def exec_native_action(npc_id: str, action_key: str, say: str = "",
                       label: str = "") -> Dict[str, Any]:
    """原生动作启动帧（Brain → C#）。让 C# 真启动游戏内置功能面板（论道/双修/切磋/邀约）。

    say = 玩家发起这个动作时说的话（hub 收到后会自动转成 player_message 进回合 → NPC 回应）。
    action_key = 动作键（lundao/shuangxiu/jiucuo/yaoqing）。
    label = 显示名（失败时回执用）。
    """
    return {"type": "event", "event": EV_EXEC_NATIVE_ACTION,
            "npc_id": npc_id, "action_key": str(action_key or ""),
            "say": str(say or ""), "label": str(label or ""), "side": SIDE_SYSTEM}


def fill_text(npc_id: str, text: str, hint: str = "", key: str = "") -> Dict[str, Any]:
    """功能盒 `fill`：把半句台词交给界面**填进输入框**，玩家补完词自己再发。

    为什么不是消息：送进消息流就成了"玩家已经说出口"的半句话，而这条动作的全部意义
    是让玩家补上物品名。旧项目在这里栽过——面板点下去直接当发言发了。
    """
    f: Dict[str, Any] = {"type": "event", "event": EV_FILL_TEXT, "npc_id": npc_id,
                         "text": text, "side": SIDE_PLAYER, "fill": True}
    if hint:
        f["hint"] = hint
    if key:
        f["key"] = key
    return f


def npc_typing(npc_id: str, on: bool = True, msg_id: str = "") -> Dict[str, Any]:
    """「对面正在输入」那一行。它是**界面状态**，不是一条消息：
    进渲染链就会变成一个空气泡 + 一条左列预览，玩家看到的是"对方发了个空"。"""
    f: Dict[str, Any] = {"type": "event", "event": EV_NPC_TYPING, "npc_id": npc_id,
                         "on": bool(on), "side": SIDE_NPC, "msg_kind": TYPING}
    if msg_id:
        f["msg_id"] = msg_id
    return f


def npc_append(npc_id: str, delta: str, seq: int, msg_id: str = "") -> Dict[str, Any]:
    """流式回话的一段增量。`msg_id` 把它和这一回合最终的正式气泡对上号 ——
    双手据此知道"这几段字要接进哪个气泡"，而不是再开一个。`seq` 从 1 递增，供日志点数。

    最后仍会来一条正式的 `npc_reply`（全文）：增量途中丢一帧不该让玩家永远看到半句话。
    """
    f: Dict[str, Any] = {"type": "event", "event": EV_NPC_APPEND, "npc_id": npc_id,
                         "delta": delta, "seq": int(seq), "side": SIDE_NPC, "msg_kind": TEXT}
    if msg_id:
        f["msg_id"] = msg_id
    return f


# ---- 视图下发（brain → hands 的"画什么"）----
def ui_render(npc_id: str, side: str, summary: str, blocks: List[Dict[str, Any]],
              msg_id: str = "") -> Dict[str, Any]:
    """一帧渲染好的可视块。C# 侧只按 role 挑控件，不参与"这是什么消息"的判断。

    `msg_id` 带着时，双手若正把同一 id 的增量拼成气泡，就**替换那一个**而不是新起一句
    （否则流式回话会变成"半截气泡 + 完整气泡"两句）。
    """
    f: Dict[str, Any] = {"type": "event", "event": EV_UI_RENDER, "npc_id": npc_id,
                         "side": side, "summary": summary, "blocks": blocks}
    if msg_id:
        f["msg_id"] = msg_id
    return f


def model_list(models: List[Dict[str, Any]], active: str = "", default_context: int = 0,
               context_range: List[int] | None = None) -> Dict[str, Any]:
    """档位清单。首次（boot）和之后（切换/增删）是同一帧形状 → 双手只需一个渲染入口。

    **绝不含 api_key**：密钥留在大脑侧，界面只拿 `has_key`。游戏进程里那份 DLL 拿到
    密钥没用处，却多一条泄漏路径（日志、抓包、别人读游戏目录）。
    """
    return {"type": "event", "event": EV_MODEL_LIST, "side": SIDE_SYSTEM,
            "msg_kind": MODEL_LIST, "models": models, "active": active,
            "default_context": default_context, "context_range": context_range or []}


def contacts(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """左列有谁。只带身份（id / name / relation），未读与预览由双手按 ui_render 自己算。

    两处各算一份未读迟早不一致（参考项目为此专门写过一条），所以这里刻意**不**带 unread。
    """
    return {"type": "event", "event": EV_CONTACTS, "side": SIDE_SYSTEM,
            "msg_kind": CONTACTS, "npcs": list(rows or [])}


def categories(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """分类名录（内置 + 自建 + 成员 + 墓碑）。左栏筛选条据此摆胶囊；不进消息流。"""
    return {"type": "event", "event": EV_CATEGORIES, "side": SIDE_SYSTEM,
            "msg_kind": SYSTEM, "categories": list(rows or [])}


def boot(actions: List[Dict[str, Any]], models: List[Dict[str, Any]] | None = None,
         active: str = "", default_context: int = 0,
         context_range: List[int] | None = None) -> Dict[str, Any]:
    """双手连上时先推一帧：功能盒条目与模型档位都由大脑给，面板不写死。"""
    f: Dict[str, Any] = {"type": "event", "event": EV_BOOT, "side": SIDE_SYSTEM,
                         "msg_kind": SYSTEM, "actions": actions}
    if models is not None:
        f.update({"models": models, "active": active, "default_context": default_context,
                  "context_range": context_range or []})
    return f


def prompts(items: List[Dict[str, Any]], groups: List[List[str]] | None = None,
            npc_id: str = "") -> Dict[str, Any]:
    """提示词清单（分组 + 每条的现值 + 是否被改过）。

    带 `text` 是刻意的：编辑框要有初值，否则"恢复默认"之后框是空的，
    玩家一保存就把默认抹成空串。内容归大脑，双手只显示与回填。
    """
    return {"type": "event", "event": EV_PROMPTS, "side": SIDE_SYSTEM,
            "msg_kind": PROMPTS, "npc_id": npc_id, "groups": [list(g) for g in (groups or [])],
            "items": list(items or [])}

# ---- 解析 ----
def kind(frame: Dict[str, Any]) -> str:
    """帧的判据键：event 名，或 request 的 method。未知返回空串（调用方须可见地拒绝，不静默）。"""
    if not isinstance(frame, dict):
        return ""
    t = frame.get("type")
    if t == "event":
        return str(frame.get("event", ""))
    if t == "request":
        return str(frame.get("method", ""))
    return ""


def is_chrome(frame: Dict[str, Any]) -> bool:
    """这帧是界面装饰（画在框上，不进消息流）吗。"""
    return kind(frame) in CHROME_KINDS


def render_key(frame: Dict[str, Any]) -> str:
    """渲染键（msg_kind）。字段名只在 protocol 出现一次，UI 侧通过它取。"""
    return str(frame.get("msg_kind", "")) if isinstance(frame, dict) else ""


def sender_side(frame: Dict[str, Any]) -> str:
    return str(frame.get("side", "")) if isinstance(frame, dict) else ""
