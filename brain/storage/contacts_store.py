"""storage.contacts_store —— 玩家分类名录的唯一写侧（categories.json）。

移植自 linshu-fix `storage/contacts_store.py` 的**分类部分**（`c7ad5c7` + `a2ae392`）。
换壳到 AI_word：旧项目是 ws_channel 大 switch + 全局 ContactsService；这里是纯服务类，
由 `BrainHub` 注入，经帧式协议（`protocol.REQ_*_CATEGORY`）调度，不认识传输层。

## 数据模型（与旧项目逐字对齐，改一处必须改 C# 判据核 + 两边测试）
- `categories.json`：一个存档一份，落 `data_root()/categories/<safe_world>.json`。
  · 内置六类：道侣/亲人/结义/师傅/徒弟/仇人（**没有"情人"**：Lover 归道侣，游戏语义）；
  · 玩家自建：≤12 字、不撞内置与保留名「全部/好友」；
  · 一条分类 = `{name, builtin, members:[{npc_id, unit_id?, source, added_at}],
                 removed:[{npc_id, removed_at}]}`；一个 NPC 可属多类。
- `removed[]` 是**墓碑**：玩家删过的人下次"导入游戏关系"不静默复活，列 need_confirm 逐个确认。

## 判据（旧六项修复的功能坑，必须带）
- 内置分类名 / 关系→分类映射：见 `relation_category` / `categories_of_game_relation`；
  与 C# `ContactCategoryCore` 是镜像，两边用同批用例钉住，漂移的症状是"点完闪一下又变回去"。
- 导入三分 `import_members`：已是成员→Skip；有墓碑→NeedConfirm（confirm 点名才 Add 并销墓碑）；
  从未操作→静默 Add。**只在真拉入人时写盘**（纯 Skip 一个字节都不动）。
- fail-closed 读侧：坏 JSON / 缺文件 / 异形 → 空表兜底，不抛。
- 原子写：tmp + os.replace。写失败抛给调用方转成可见回执（失败不许静默）。

## 存档隔离
`world` = 玩家 unitID。换档时调用方给新 world → 换一份文件；空 world 退回扁平 `unknown`（测试/未定档）。
**绝不跨档读名单**——上一档自建的分类不是这一档的。
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from .paths import data_root

# 内置分类：名字**就是键**（中文，与 C# ContactCategoryCore.BuiltinNames 逐字一致）。
# 没有"情人"——游戏自己的关系匹配把 Lover/Married 一并算"道侣"，单列会造游戏 UI 里不存在的分类。
BUILTIN_CATEGORIES = ("道侣", "亲人", "结义", "师傅", "徒弟", "仇人")
RESERVED_NAMES = BUILTIN_CATEGORIES + ("全部", "好友")
CATEGORY_NAME_MAX = 12

# 正式关系中文 → 内置分类。情人归道侣；亲族各类归亲人；陌生/仇敌/None → 不属任何正式分类。
_RELATION_TO_CATEGORY = {
    "道侣": "道侣", "情人": "道侣",
    "父母": "亲人", "子女": "亲人", "私生子女": "亲人",
    "义父母": "亲人", "义子女": "亲人", "兄弟姐妹": "亲人",
    "结义": "结义", "师傅": "师傅", "徒弟": "徒弟",
}


def safe_world(world: str) -> str:
    """存档身份 → 文件名。与 chat_store.safe_world 同口径（两处独立，避免 storage 互相 import）。"""
    s = re.sub(r"[^0-9A-Za-z._-]", "_", (world or "").strip())
    return (s or "unknown")[:64]


def clean_name(name: object) -> str:
    return str(name or "").strip()


def validate_name(name: object, existing: Optional[List[str]] = None) -> str:
    """自建分类名校验：返回 None = 通过；否则给玩家看的原句。镜像 C# ValidateName。"""
    nm = clean_name(name)
    if not nm:
        return "分类名不能为空"
    if len(nm) > CATEGORY_NAME_MAX:
        return f"分类名过长（≤{CATEGORY_NAME_MAX} 字）"
    if nm in BUILTIN_CATEGORIES:
        return f"「{nm}」是内置分类名，换一个吧"
    if nm in ("全部", "好友"):
        return f"「{nm}」是保留名，换一个吧"
    if existing and nm in existing:
        return f"分类「{nm}」已存在"
    return None


def relation_category(rel_cn: str) -> Optional[str]:
    """正式关系中文 → 内置分类；无对应返回 None。镜像 C# RelationCategory。"""
    return _RELATION_TO_CATEGORY.get(str(rel_cn or "").strip())


def categories_of_game_relation(rel_cn: str, intimacy: int = 0) -> List[str]:
    """一个人按游戏事实可归入的内置分类（0~2 条：正式关系 + 仇人可并存）。
    `intimacy < 0` 即仇——与 C# SubOf 的"仇敌"判据同源。镜像 C# CategoriesOf。"""
    out: List[str] = []
    c = relation_category(rel_cn)
    if c:
        out.append(c)
    if intimacy < 0 and c != "仇人":
        out.append("仇人")
    return out


class ContactsStore:
    """分类名录服务。`root` / `world` 可注入（测试）：root 指定目录，world 指定存档。

    生产形态：`ContactsStore()` 后由 hub 在绑档时 `set_world(world)`；不绑档就用 unknown 分档
    （与 chat_store 不同，这里不设"未定档拒绝读写"闸门——名录是玩家自己的组织，不是好友事实，
    空档读写不会串掉别人的档，反而卡住会让玩家在进存档前整理的分类全部丢失）。
    """

    def __init__(self, root: Optional[Path] = None, world: str = "", log=None):
        self._base = Path(root) if root is not None else (data_root() / "categories")
        self._log = log or (lambda *_: None)
        self.world = ""
        self.set_world(world)

    def set_world(self, world: str) -> bool:
        """切存档（返回是否变化）。换档 = 换一份 categories.json，绝不跨档读。"""
        w = safe_world(world)
        changed = w != self.world
        self.world = w
        return changed

    def _path(self) -> Path:
        return self._base / f"{self.world}.json"

    # ---- 读侧（fail-closed） ----

    def _load(self) -> Dict[str, Any]:
        try:
            data = json.loads(self._path().read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("categories"), list):
                return data
        except (FileNotFoundError, OSError, ValueError):
            pass
        return {"categories": []}

    def _save(self, data: Dict[str, Any]) -> None:
        self._base.mkdir(parents=True, exist_ok=True)
        tmp = self._path().with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self._path())

    @staticmethod
    def _norm(rec: Dict[str, Any]) -> Dict[str, Any]:
        """把盘上一条分类规整成回包形状（异形字段丢弃，不抛）。"""
        members: List[Dict[str, Any]] = []
        for m in rec.get("members") or []:
            if not isinstance(m, dict):
                continue
            nid = clean_name(m.get("npc_id"))
            if not nid:
                continue
            item: Dict[str, Any] = {"npc_id": nid,
                                    "source": str(m.get("source") or "manual"),
                                    "added_at": int(m.get("added_at") or 0)}
            uid = clean_name(m.get("unit_id"))
            if uid:
                item["unit_id"] = uid
            members.append(item)
        removed: List[Dict[str, Any]] = []
        for r in rec.get("removed") or []:
            if not isinstance(r, dict):
                continue
            nid = clean_name(r.get("npc_id"))
            if nid:
                removed.append({"npc_id": nid, "removed_at": int(r.get("removed_at") or 0)})
        return {"name": clean_name(rec.get("name")), "builtin": bool(rec.get("builtin")),
                "members": members, "removed": removed, "count": len(members)}

    def list_categories(self) -> List[Dict[str, Any]]:
        """全部分类（内置在前固定序、自建按创建序）。"""
        data = self._load()
        by_name: Dict[str, Dict[str, Any]] = {}
        order: List[str] = []
        for rec in data["categories"]:
            if not isinstance(rec, dict):
                continue
            norm = self._norm(rec)
            if not norm["name"]:
                continue
            by_name[norm["name"]] = norm
            order.append(norm["name"])
        out: List[Dict[str, Any]] = []
        for b in BUILTIN_CATEGORIES:
            out.append(by_name.get(b) or {"name": b, "builtin": True,
                                          "members": [], "removed": [], "count": 0})
        for n in order:
            if n not in BUILTIN_CATEGORIES:
                out.append(by_name[n])
        return out

    def categories_of(self, npc_id: str) -> List[str]:
        """这个人被玩家列进了哪些分类（AI 名录感知用）。"""
        nid = clean_name(npc_id)
        if not nid:
            return []
        return [c["name"] for c in self.list_categories()
                if any(m["npc_id"] == nid for m in c["members"])]

    # ---- 写侧 ----

    def _ensure(self, data: Dict[str, Any], name: str) -> Dict[str, Any]:
        cats = data.setdefault("categories", [])
        for rec in cats:
            if isinstance(rec, dict) and clean_name(rec.get("name")) == name:
                return rec
        if name not in BUILTIN_CATEGORIES:
            raise ValueError(f"分类「{name}」不存在")
        rec = {"name": name, "builtin": True, "created_at": int(time.time()),
               "members": [], "removed": []}
        cats.append(rec)
        return rec

    def create_category(self, name: str) -> Dict[str, Any]:
        nm = clean_name(name)
        existing = [c["name"] for c in self.list_categories() if not c["builtin"]]
        err = validate_name(nm, existing)
        if err:
            raise ValueError(err)
        data = self._load()
        data.setdefault("categories", []).append(
            {"name": nm, "builtin": False, "created_at": int(time.time()),
             "members": [], "removed": []})
        self._save(data)
        return {"created": True, "name": nm}

    def delete_category(self, name: str) -> Dict[str, Any]:
        nm = clean_name(name)
        if not nm:
            raise ValueError("分类名不能为空")
        if nm in BUILTIN_CATEGORIES:
            raise ValueError(f"「{nm}」是内置分类，不能删除（可清空成员）")
        data = self._load()
        cats = data.get("categories", [])
        kept = [c for c in cats if not (isinstance(c, dict) and clean_name(c.get("name")) == nm)]
        if len(kept) == len(cats):
            return {"deleted": False, "name": nm}
        data["categories"] = kept
        self._save(data)
        return {"deleted": True, "name": nm}

    def add_members(self, name: str, items: Any, source: str = "manual") -> Dict[str, Any]:
        """批量加成员（幂等 upsert）；重新加入 = 销墓碑。source ∈ manual/import。"""
        nm = clean_name(name)
        if not nm:
            raise ValueError("分类名不能为空")
        if not isinstance(items, list):
            raise ValueError("items 必须是数组")
        src = source if source in ("manual", "import") else "manual"
        data = self._load()
        cat = self._ensure(data, nm)
        members = cat.setdefault("members", [])
        by_id = {clean_name(m.get("npc_id")): m for m in members if isinstance(m, dict)}
        now = int(time.time())
        added = 0
        for it in items:
            if isinstance(it, str):
                it = {"npc_id": it}
            if not isinstance(it, dict):
                raise ValueError("items 元素必须是对象或名字")
            nid = clean_name(it.get("npc_id"))
            uid = clean_name(it.get("unit_id"))
            m = by_id.get(nid)
            if m is not None:
                if uid and clean_name(m.get("unit_id")) != uid:
                    m["unit_id"] = uid
                continue
            rec: Dict[str, Any] = {"npc_id": nid, "source": src, "added_at": now}
            if uid:
                rec["unit_id"] = uid
            members.append(rec)
            by_id[nid] = rec
            added += 1
        member_ids = {clean_name(x.get("npc_id")) for x in members if isinstance(x, dict)}
        cat["removed"] = [r for r in cat.get("removed", [])
                          if not (isinstance(r, dict) and clean_name(r.get("npc_id")) in member_ids)]
        if added:
            self._save(data)
        return {"added": added, "count": len(members)}

    def remove_member(self, name: str, npc_id: str) -> Dict[str, Any]:
        """移除一个成员（幂等）并**写墓碑**——导入三分判定的依据。"""
        nm = clean_name(name)
        nid = clean_name(npc_id)
        if not nm:
            raise ValueError("分类名不能为空")
        data = self._load()
        cat = self._ensure(data, nm)
        members = cat.get("members", [])
        kept = [m for m in members if isinstance(m, dict) and clean_name(m.get("npc_id")) != nid]
        removed = cat.setdefault("removed", [])
        had = len(kept) != len(members)
        already = any(isinstance(r, dict) and clean_name(r.get("npc_id")) == nid for r in removed)
        if not had and already:
            return {"removed": False, "count": len(members)}
        if had:
            cat["members"] = kept
        if not already:
            removed.append({"npc_id": nid, "removed_at": int(time.time())})
        self._save(data)
        return {"removed": had, "count": len(kept)}

    def import_members(self, name: str, candidates: Any,
                       confirm: Any = None) -> Dict[str, Any]:
        """把"此刻游戏关系里属于该分类的人"并进分类（C# 现取关系层后上行）。
        三分：已是成员→Skip；有墓碑→NeedConfirm（confirm 点名才拉入并销墓碑）；从未操作→静默 Add。
        """
        nm = clean_name(name)
        if not nm:
            raise ValueError("分类名不能为空")
        if not isinstance(candidates, list):
            raise ValueError("candidates 必须是数组")
        confirm_set = {clean_name(x) for x in (confirm or []) if clean_name(x)}
        data = self._load()
        cat = self._ensure(data, nm)
        members = cat.setdefault("members", [])
        by_id = {clean_name(m.get("npc_id")): m for m in members if isinstance(m, dict)}
        tomb = {clean_name(r.get("npc_id")): r for r in cat.get("removed", [])
                if isinstance(r, dict)}
        now = int(time.time())
        added: List[str] = []
        need_confirm: List[Dict[str, Any]] = []
        skipped = 0
        for it in candidates:
            if isinstance(it, str):
                it = {"npc_id": it}
            if not isinstance(it, dict):
                continue
            nid = clean_name(it.get("npc_id"))
            if not nid or len(nid) > 64:
                continue
            uid = clean_name(it.get("unit_id"))
            if nid in by_id:
                if uid and clean_name(by_id[nid].get("unit_id")) != uid:
                    by_id[nid]["unit_id"] = uid
                skipped += 1
                continue
            if nid in tomb:
                if nid in confirm_set:
                    tomb.pop(nid)
                    rec: Dict[str, Any] = {"npc_id": nid, "source": "import", "added_at": now}
                    if uid:
                        rec["unit_id"] = uid
                    members.append(rec)
                    by_id[nid] = rec
                    added.append(nid)
                else:
                    entry: Dict[str, Any] = {"npc_id": nid}
                    if uid:
                        entry["unit_id"] = uid
                    need_confirm.append(entry)
                continue
            rec = {"npc_id": nid, "source": "import", "added_at": now}
            if uid:
                rec["unit_id"] = uid
            members.append(rec)
            by_id[nid] = rec
            added.append(nid)
        cat["removed"] = list(tomb.values())
        if added:
            self._save(data)
        return {"added": added, "need_confirm": need_confirm, "skipped": skipped,
                "count": len(members), "changed": bool(added)}
