"""storage.mod_intel_store —— 「模组情报」的数据层（本机装了哪些模组 + 玩家给每一档定的可见级）。

从旧项目 `linshu-fix` 的 `storage/mod_intel_store.py` 移植，三处按新项目改形：

1. **开关自存一份**，不走共享 config：旧项目把它塞进 `config_store` 的白名单，于是 C# 和 Python
   两侧都要认这个键。这里这个开关只有大脑会读（决定要不要把「模组志」拼进上下文），
   所以直接落在本文件里，省掉一个跨语言的键名同步点。
2. **路径自己算**（`data_root() / "mod_intel.json"`），不往 `paths.py` 里加函数——那是并行那条线的文件。
3. 全局一份，**不按存档分**：装了什么模组是这台机器的事实，和读哪个档无关。

三级语义（这是本功能唯一有信息量的地方，其余都是搬运）：

- `public` 共识：NPC 可以知道名字 + 它干什么（描述进摘要）。
- `rumor` 传闻（**默认**，缺省不写键）：NPC 只听过名字。摘要里**只列名不带描述**——
  "听过名字"不等于"知道功能"，否则一个只被提过一嘴的模组，NPC 就能报出它的法宝效果，
  玩家立刻看出这是抄的说明书。
- `hidden` 保密：这一条在摘要和工具里**整条消失**，而且**不提示"有东西被隐藏"**——
  提示本身就泄露了"玩家藏过东西"。面板仍看得到全量和等级（那是玩家自己在管）。
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from .paths import data_root

PUBLIC = "public"
RUMOR = "rumor"
HIDDEN = "hidden"
LEVELS = (PUBLIC, RUMOR, HIDDEN)

MAX_MODS = 40          # 一次塞进提示词的模组上限（旧项目实测 60 条会把差分段撑爆）
MAX_DESC = 300         # 单条描述截断长度
SUMMARY_BUDGET = 300   # 「模组志」整段字数预算，超了要出省略号，不许静默丢

# 自律指令尾：只要这段摘要进上下文，就必须跟着进。它管的是"NPC 知道了也不许说出来"——
# 玩家没主动提、也没在游戏里亲历过，就不该在话里冒出"模组"这个词。
DISCIPLINE_TAIL = (
    "（这些是你偶尔听说的说法，不是你能演示的东西。"
    "玩家不提起，你别主动说；别提「模组」「插件」这类词，就当是江湖上的传闻。）"
)

_TAG = re.compile(r"<[^<>]{1,60}>")
_NAME = re.compile(r"[^\S\r\n]*")


def intel_file() -> Path:
    return data_root() / "mod_intel.json"


def _clean(text: Any, limit: int) -> str:
    s = str(text if text is not None else "")
    # 真机实测：游戏里的模组名带 TMP 富文本标记（`<size=25><color=#FF0000>种族框架</color></size>`）。
    # 原样进提示词模型会照着念，进界面会把行高撑坏，所以在进 store 这一道就剥掉。
    s = _TAG.sub("", s)
    s = s.replace("\r\n", "\n").strip()
    s = re.sub(r"\s+\n", "\n", s)
    if len(s) > limit:
        s = s[:limit].rstrip() + "…"
    return s


def _name_of(item: Dict[str, Any]) -> str:
    raw = item.get("name") or item.get("modName") or item.get("title") or ""
    return _NAME.sub("", _clean(raw, 64))


class ModIntelStore:
    def __init__(self, path: Optional[Path] = None, log: Optional[Callable[[str], None]] = None):
        self._path = Path(path) if path is not None else intel_file()
        self._log = log or (lambda _s: None)
        self._enabled = False
        self._mods: List[Dict[str, Any]] = []
        self._levels: Dict[str, str] = {}
        self._loaded = False

    # ---------- 落盘 ----------

    def _ensure(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        try:
            if not self._path.exists():
                return
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            # 坏文件不许拦聊天：当没扫过，但要说一行（静默吞是旧项目栽过的坑）
            self._log(f"[intel] mod_intel.json 读不动（{e.__class__.__name__}），按未扫描处理")
            return
        if not isinstance(raw, dict):
            return
        self._enabled = bool(raw.get("enabled"))
        mods = raw.get("mods")
        self._mods = [m for m in mods if isinstance(m, dict)] if isinstance(mods, list) else []
        lv = raw.get("visibility")
        if isinstance(lv, dict):
            self._levels = {str(k): v for k, v in lv.items() if v in LEVELS}
        hidden = raw.get("hidden")        # 旧版形态：一个名单。迁移一次，之后不再写这个键
        if isinstance(hidden, list):
            for nm in hidden:
                key = str(nm or "")
                if key:
                    self._levels.setdefault(key, HIDDEN)

    def _flush(self) -> None:
        doc = {
            "version": 1,
            "enabled": self._enabled,
            "count": len(self._mods),
            "mods": self._mods,
            "visibility": self._levels,
        }
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._path.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, self._path)     # 原子替换：写一半崩了也不会留下半个 json
        except OSError as e:
            self._log(f"[intel] 落盘失败（内存里还在，下次改还会试）：{e}")

    # ---------- 开关 ----------

    def is_enabled(self) -> bool:
        self._ensure()
        return self._enabled

    def set_enabled(self, on: bool) -> bool:
        self._ensure()
        on = bool(on)
        if on == self._enabled:
            return on
        self._enabled = on
        self._flush()
        self._log(f"[intel] 模组情报{'已开启' if on else '已关闭'}（数据留在盘上，重开不必重扫）")
        return on

    def count(self) -> int:
        self._ensure()
        return len(self._mods)

    # ---------- 扫描结果 ----------

    def replace_mods(self, items: List[Dict[str, Any]]) -> Dict[str, Any]:
        """整表替换，但**玩家定的等级跟着名字走**：重扫不该把保密档冲回默认。
        消失的模组顺手清掉它的孤儿等级键，否则名字复用会捡到别人的旧档。"""
        self._ensure()
        out: List[Dict[str, Any]] = []
        seen = set()
        dropped = 0
        for it in items or []:
            if not isinstance(it, dict):
                # 静默跳过会把"双手发错了形状"说成"你没装模组"——铁律 6
                dropped += 1
                continue
            nm = _name_of(it)
            if not nm or nm in seen:
                dropped += 1
                continue
            seen.add(nm)
            out.append({
                "name": nm,
                "kind": _clean(it.get("kind") or "melon", 16),
                "author": _clean(it.get("author"), 64),
                "version": _clean(it.get("version"), 32),
                "desc": _clean(it.get("desc"), MAX_DESC),
            })
        if len(out) > MAX_MODS:
            dropped += len(out) - MAX_MODS
            out = out[:MAX_MODS]
        # 换模组后要能说出"新增了哪几个、掉了哪几个"——只报总数，玩家分不清是没扫到还是真没变
        before = {m["name"] for m in self._mods}
        after = {r["name"] for r in out}
        added = sorted(after - before)
        gone = sorted(before - after)
        self._mods = out
        self._levels = {k: v for k, v in self._levels.items() if k in seen and v in LEVELS}
        self._flush()
        self._log(f"[intel] 收录 {len(out)} 个模组（新增 {len(added)}、移除 {len(gone)}、"
                  f"丢弃 {dropped} 条重名/空名/超额）")
        return {"saved": True, "count": len(out), "dropped": dropped,
                "added": added, "removed": gone}

    def set_level(self, name: str, level: str) -> Dict[str, Any]:
        self._ensure()
        nm = _name_of({"name": name})
        if level not in LEVELS:
            raise ValueError(f"不认识的可见级：{level!r}（只认 {'/'.join(LEVELS)}）")
        if not any(m["name"] == nm for m in self._mods):
            return {"saved": False, "name": nm, "reason": "名单里没有这个模组"}
        changed = self._levels.get(nm, RUMOR) != level
        if level == RUMOR:
            self._levels.pop(nm, None)      # 默认档不写键：文件里只留玩家真正改过的
        else:
            self._levels[nm] = level
        self._flush()
        return {"saved": True, "name": nm, "visibility": level, "changed": changed}

    # ---------- 读 ----------

    def level_of(self, name: str) -> str:
        self._ensure()
        return self._levels.get(name, RUMOR)

    def list_mods(self) -> List[Dict[str, Any]]:
        """全量带级 —— 给面板用。面板是玩家自己在管东西，保密档也要看得见、能改回来。"""
        self._ensure()
        return [dict(m, visibility=self.level_of(m["name"])) for m in self._mods]

    def brief(self, name: str) -> Optional[Dict[str, Any]]:
        """按级裁剪的单条（工具层用）。保密档返回 None，像这个模组不存在。"""
        self._ensure()
        for m in self._mods:
            if m["name"] != name:
                continue
            lv = self.level_of(name)
            if lv == HIDDEN:
                return None
            if lv == RUMOR:
                return {"name": m["name"], "kind": m["kind"], "visibility": lv}
            return dict(m, visibility=lv)
        return None

    def candidates(self, frag: str) -> List[str]:
        self._ensure()
        f = _name_of({"name": frag})
        return [m["name"] for m in self._mods if f and f in m["name"] and self.level_of(m["name"]) != HIDDEN]

    def summary(self) -> str:
        """「模组志」差分段。本轮只实现并测它，**注入 `llm/context.py` 那一步留给通讯录那条线
        把 provider 机制定下来之后**——现在塞进去就是和并行的人改同一个函数。"""
        self._ensure()
        if not self._enabled or not self._mods:
            return ""
        known = [m for m in self._mods if self.level_of(m["name"]) == PUBLIC and m["desc"]]
        heard = [m["name"] for m in self._mods if self.level_of(m["name"]) == RUMOR]
        parts: List[str] = []
        used = 0
        for m in known:
            line = f"{m['name']}：{m['desc']}"
            if used + len(line) > SUMMARY_BUDGET:
                parts.append("……")        # 超预算要说"还有"，不许静默丢掉后面的
                break
            parts.append(line)
            used += len(line)
        if heard:
            left = SUMMARY_BUDGET - used
            names = "、".join(heard)
            if len(names) > max(left, 0):
                names = names[:max(left - 1, 0)] + "…"
            parts.append(("听人提过名字、但不知道具体做什么的：" if parts else "只听过这些名字：") + names)
        if not parts:
            return ""
        return "模组志（本机其他修士加装的东西，玩家可管）\n" + "\n".join(parts) + "\n" + DISCIPLINE_TAIL
