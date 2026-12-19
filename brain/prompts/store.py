"""prompts.store —— 提示词的「玩家可编辑层」：分组、用户覆盖文件、热加载。

为什么要有这一层：`dialogue.SYSTEM_TEMPLATE` 是**代码里的常量**，玩家想改一句语气就得重打包。
抄参考项目（agent_loop）的三层结构 —— 出厂默认（代码内置）→ 用户覆盖（数据根下的文本文件）→
拼装时取覆盖；**不抄**它的五分组：`traits` 要 `{变量}` 插值系统、`compaction` 要历史压缩模板，
这两个机制我们都还没有，给一个"编辑了不生效"的框比不给这个框更坏。玩家后来把口径收成三段
（基础世界观 / 扩展世界观 / 聊天方式，见 `docs/journal/2026-12-12-提示词三段式/`），
身份与人设那些行收进「聊天方式」当子项，不另起分组。

热加载（每次取都按 mtime 自检）而不是启动时读一次：改完下一句就该变 —— 玩家不会为了改一句话重启游戏。
坏文件不崩、覆盖写要校验键名（键名直接进文件路径，不校验就是目录穿越）。
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

_STORE: Optional["PromptStore"] = None


def default_store(log=print) -> "PromptStore":
    """进程内一份：system 拼装和设置页读写必须看到同一份缓存，否则改完下一句还是旧的。"""
    global _STORE
    if _STORE is None:
        _STORE = PromptStore(log=log)
    return _STORE

from brain.storage.paths import prompts_dir

from .library import CHAT_STYLE, PERSONA_FALLBACK, PLAYER_PERSONA, WORLD_BASIS

# 分组的显示顺序与中文名（界面按这个顺序摆）。玩家定的口径：提示词**就三段** ——
# 基础世界观（出厂内置的最高设定，可改可重置）/ 扩展世界观（玩家自己的私设）/ 聊天方式。
# 原来那些身份、人设的行不删，收进「聊天方式」这一组当子项：它们本质都是"怎么说话"。
GROUPS: Tuple[Tuple[str, str], ...] = (("basis", "基础世界观"), ("extend", "扩展世界观"),
                                       ("chat", "聊天方式"))

# 出厂默认（代码内置，是"恢复默认"的唯一来源）。空 default = 这段默认不拼。
# 有正文的默认全在 `library/`，这里只留分组与口径 —— 改语气不必碰落盘与拼装逻辑。
SEEDS: Tuple[Dict[str, Any], ...] = (
    {"key": "world.basis", "group": "basis", "label": "基础世界观", "default": WORLD_BASIS,
     "hint": "内置这份八荒设定（区域/境界/寿元/秘境/突破/大妖）——改了就以此为准，「恢复默认」回到这份"},
    {"key": "world.extend", "group": "extend", "label": "扩展世界观", "default": "",
     "hint": "你自己的私设、MOD 改动、隐藏剧情；留空 = 不拼进提示词"},
    {"key": "chat.style", "group": "chat", "label": "聊天方式", "default": CHAT_STYLE,
     "hint": "NPC 怎么说话、知道什么、能拒什么 —— 每一条都影响所有 NPC"},
    {"key": "player.persona", "group": "chat", "label": "我是谁（玩家人设）", "default": PLAYER_PERSONA,
     "hint": "留空 = 不写进提示词；填了 NPC 就知道你在游戏里是谁"},
    {"key": "persona.default", "group": "chat", "label": "人设兜底", "default": PERSONA_FALLBACK,
     "hint": "某个 NPC 没有自己的文件时用这段"},
    {"key": "persona.suffix", "group": "chat", "label": "所有人设后面追加", "default": "",
     "hint": "给所有 NPC 统一加一条规矩，不用一个个改"},
)

_SEED = {s["key"]: s for s in SEEDS}

# 提示词的字数上限是**动态**的（玩家定的规矩）：每段从 BASE_ALLOWANCE 起步，写到接近上限就按倍
# 扩容，所以玩家碰不到墙；但增长是分步发生的，不会一句话就把 100 MB 写进数据根。
# 为什么不是一次性放开：Unity 的 characterLimit 是**静默剪尾巴**（真机上 8000 的上限把一张
# 表格断在半行，回执却显示保存成功），所以界面侧一律 limit=0，扩与不扩由这里说了算，
# 每扩一次留一行日志。硬顶 HARD_TOP 不是"限制玩家写多少"，是挡住误粘贴（把整个存档贴进来）——
# 撞它是明确的失败回执，不是悄悄少存。至于"这段每轮都要重发"的真正代价，在
# `hub._budget_warn`（保存那一刻）和 `LLMService.reply`（每轮）里说破。
BASE_ALLOWANCE = 8000
HARD_TOP = 262144


def allowance_for(size: int) -> int:
    """容纳 size 字所需的那一档上限（从 BASE 起按倍往上找，封顶 HARD_TOP）。"""
    a = BASE_ALLOWANCE
    while a < size and a < HARD_TOP:
        a *= 2
    return a

# 键名白名单形状：种子键，或 `persona.<npc_id>`。npc_id 来自游戏，必须当成不可信输入。
_NPC_KEY = re.compile(r"^persona\.[A-Za-z0-9_.\-\u4e00-\u9fff]{1,64}$")
_BAD = ("..", "/", "\\", "\x00")


def _safe_npc_key(key: str) -> bool:
    if key in _SEED:
        return True
    if not _NPC_KEY.match(key or ""):
        return False
    return not any(b in key for b in _BAD)


class PromptStore:
    """提示词的读写与拼装。`root` 只为测试注入，默认走数据根。"""

    def __init__(self, log=print, root: Optional[Path] = None) -> None:
        self._log = log
        self._root = Path(root) if root is not None else None
        # 缓存按**绝对路径**记 mtime，不按 key：数据根是每次现取的（测试会把 AI_WORD_HOME
        # 指到临时目录），按 key 记会让上一个临时目录的内容串到下一个里。
        self._cache: Dict[str, Tuple[float, str]] = {}

    # ---- 落盘 ----

    def _dir(self) -> Path:
        return self._root if self._root is not None else prompts_dir()

    def path(self, key: str) -> Optional[Path]:
        """键 → 文件路径。认不出形状返回 None（调用方给可见回执，别默默写进奇怪的地方）。"""
        if not _safe_npc_key(key):
            return None
        return self._dir() / f"{key}.txt"

    def text(self, key: str) -> str:
        """用户覆盖 > 出厂默认。按 mtime 自检，所以改完下一句就生效。"""
        p = self.path(key)
        if p is None or not p.exists():
            return str(_SEED.get(key, {}).get("default", ""))
        try:
            name = str(p)
            mtime = p.stat().st_mtime
            hit = self._cache.get(name)
            if hit and hit[0] == mtime:
                return hit[1]
            raw = p.read_text(encoding="utf-8")
            self._cache[name] = (mtime, raw)
            return raw
        except OSError as e:
            # 坏了不崩也不覆盖：退回出厂默认，让这一句照样能拼出提示词
            self._log(f"[prompts] 读 {key} 失败，用出厂默认：{e}")
            return str(_SEED.get(key, {}).get("default", ""))

    def is_edited(self, key: str) -> bool:
        p = self.path(key)
        return bool(p and p.exists())

    def allowance(self, key: str) -> int:
        """这段现在占着哪一档上限（界面据此告诉玩家"还剩多少、快满会自动扩"）。"""
        return allowance_for(len(self.text(key)))

    def write(self, key: str, body: str) -> str:
        """返回错误文案（空串 = 成功）。字数按档自动扩，只有撞硬顶才拒（见文件里的说明）。"""
        if self.path(key) is None:
            return f"提示词编号认不出：{key!r}"
        p = self.path(key)
        assert p is not None
        need = len(body or "")
        if need > HARD_TOP:
            self._log(f"[prompts] {key} 被拒：{need} 字 > 硬顶 {HARD_TOP}")
            return (f"这段 {need} 字，超过单段提示词硬顶 {HARD_TOP} 字 —— "
                    f"多半是误粘贴，要放这么大就拆成几段")
        was = self.allowance(key) if self.is_edited(key) else allowance_for(0)
        now = allowance_for(need)
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(body or "", encoding="utf-8")
            self._cache.pop(str(p), None)
            grow = f"，本段上限 {was} → {now}" if now > was else ""
            self._log(f"[prompts] 已保存 {key}（{need} 字{grow}）")
            return ""
        except OSError as e:
            self._log(f"[prompts] 写 {key} 失败：{e}")
            return f"没存进去：{e}"

    def reset(self, key: str) -> str:
        p = self.path(key)
        if p is None:
            return f"提示词编号认不出：{key!r}"
        try:
            if p.exists():
                p.unlink()
            self._cache.pop(str(p), None)
            self._log(f"[prompts] 已恢复出厂 {key}")
            return ""
        except OSError as e:
            self._log(f"[prompts] 恢复 {key} 失败：{e}")
            return f"没恢复成：{e}"

    # ---- 给界面 ----

    def npc_ids(self) -> List[str]:
        """目录里已存在的个人设（文件名反出来）。扫不到就返回空，界面只少几行。"""
        out: List[str] = []
        try:
            for f in sorted(self._dir().glob("persona.*.txt")):
                stem = f.name[:-4]
                key = stem[len("persona."):]
                if key not in ("default", "suffix") and _safe_npc_key(f"persona.{key}"):
                    out.append(key)
        except OSError as e:
            self._log(f"[prompts] 扫人设目录失败：{e}")
        return out

    def items(self, npc_id: str = "") -> List[Dict[str, Any]]:
        """设置页那份清单。当前对话对象的人设排在最前 —— 玩家多半是想改他。"""
        rows = [dict(s) for s in SEEDS]
        for r in rows:
            r["edited"] = self.is_edited(r["key"])
        extra: List[Dict[str, Any]] = []
        if npc_id and _safe_npc_key(f"persona.{npc_id}"):
            extra.append({"key": f"persona.{npc_id}", "group": "chat",
                          "label": f"这一位（{npc_id}）", "default": "",
                          "hint": "只影响这一位；没有文件时用「人设兜底」",
                          "edited": self.is_edited(f"persona.{npc_id}")})
        for nid in self.npc_ids():
            if nid == npc_id:
                continue
            extra.append({"key": f"persona.{nid}", "group": "persona", "label": f"人设 · {nid}",
                          "default": "", "hint": "只影响这一位", "edited": True})
        return rows + extra

    # ---- 拼装 ----

    def compose(self, persona: str, npc_id: str = "",
                facts: Optional[Dict[str, str]] = None,
                trace: Optional[Dict[str, Any]] = None,
                mod_note: str = "",
                player_facts: Optional[Dict[str, str]] = None) -> str:
        """system 全文。顺序即稳定度：全局段在前（吃上游前缀缓存），跟这位 NPC 有关的在后。

        易变的东西（时间、近况）不放这儿 —— 那是 context.py 的事，插进 system 会把缓存打穿。
        `facts` 是双手从游戏里探到的客观资料（性别/境界/宗门…），排在玩家自己写的人设**之后**：
        人写的话优先，游戏给的兜底。传 `trace`（一个空 dict）就被填上人设来源，供调用方打日志。

        `mod_note`（C4「模组志」）放在**整段最后**，连 `persona.suffix` 都在它前面：它是唯一
        会因"玩家重扫/改了某个模组的可见级"而变的段。放前面会把后面所有 NPC 的人设段一起
        打穿缓存，放最后则它自己变只影响尾巴这一截。空串 = 不拼，不留空标题。
        """
        who = (persona or "").strip() or "一位八荒世界的修士"
        parts: List[str] = []
        basis = self.text("world.basis").strip()
        extend = self.text("world.extend").strip()
        rules = self.text("chat.style").strip()
        if basis:
            parts.append(basis)
        if extend:
            # 标题句是必要的：模型得知道这段和上面那份设定一起成立，而不是另起一个世界。
            # 谁压过谁不写死 —— 玩家的私设可能就是冲着改设定来的。
            parts.append("【扩展设定 · 与上面的世界观一起成立】\n" + extend)
        if rules:
            parts.append(rules)
        player = self.text("player.persona").strip()
        if player:
            parts.append("关于玩家：" + player)
        # 玩家资料不放这儿：它要排在 system 最末（模型对末尾最敏感，且不像人设那么稳定），
        # 由 `llm/context.build_messages` 统一附加。放在中间实测会被"没写明的就说不清"盖过去。
        body = ""
        src = "空"
        if npc_id:
            body = self.text(f"persona.{npc_id}").strip()
            if body:
                src = "自建"
        if not body:
            body = self.text("persona.default").strip()
            if body:
                src = "兜底"
        if body:
            parts.append(f"你扮演「{who}」：\n{body}")
        else:
            parts.append(f"你扮演「{who}」。")
        given = [(str(k).strip(), str(v).strip()) for k, v in (facts or {}).items()
                 if str(v or "").strip()]
        if given:
            if src == "空":
                src = "游戏资料"
            parts.append("你在游戏里的样子：" + "，".join(f"{k}是{v}" for k, v in given) + "。")
        suffix = self.text("persona.suffix").strip()
        if suffix:
            parts.append(suffix)
        note = (mod_note or "").strip()
        if note:
            parts.append(note)
        if trace is not None:
            trace["persona_src"] = src
            trace["facts"] = len(given)
            trace["mod_note"] = len(note)
        out = "\n\n".join(parts)
        if trace is not None:
            trace["chars"] = len(out)
        return out
