"""actions.registry —— 声明式动作清单的读取/校验/合并。

三条来自旧项目血泪的规矩：
1. 用户文件坏了**不许崩**，也不许顺手覆盖它——退回内置种子 + 一行可 grep 的日志。
2. 非法条目**只丢那一条**（否则一个手滑的逗号让整盒功能消失）。
3. 内置新动作按 key **补齐但不覆盖**用户已改的同名项——升级既要有新东西，又不能冲掉用户的手改。
"""
from __future__ import annotations

import json
from collections import OrderedDict
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from brain.storage.paths import actions_file, plugins_dir

FILE_VERSION = 1

# `message` 是 v1 的名字，语义就是「直接当玩家那句话发出去」；`send` 是旧项目
# `chat_actions.py` 的叫法。两个都收，但只认一种行为——不留两条分叉的实现。
MODES = ("message", "send", "fill", "panel", "action")
_SEND_LIKE = ("message", "send")
TARGETS = ("npc", "self")

# 旧项目 `chat_actions.py` 用 SAY_MAX 截台词。这里不截断而是**拒绝**：截半句话
# 会变成一句语义残缺的台词发出去，而玩家改清单时看得见自己的字，改就好了。
TEXT_MAX = 500

# 内置种子：赠送是 panel（Phase 3 接选物面板），其余先走对话层的 message
# `group`/`order` 只影响面板上的排列（同组相邻），不影响派发。
#
# **刻意不放「讨要」「我去寻你」这类条目**（用户 2026-12-13 定）：它们的全部内容
# 就是一句玩家话，玩家自己打字就能说，摆在面板上只是多一个要维护的入口。
# 功能盒只留给"打字说不出来"的动作——需要开界面（panel）或改游戏原生状态（action）。
SEED_ACTIONS: List[Dict[str, Any]] = [
    {"key": "gift_pick", "label": "赠送", "icon": "gift", "mode": "panel", "target": "npc",
     "group": "财物", "order": 10},
    {"key": "lundao", "label": "论道", "icon": "book", "mode": "action", "target": "npc",
     "text": "我想与你论道一番。", "group": "互动", "order": 10},
    {"key": "spar", "label": "切磋", "icon": "sword", "mode": "action", "target": "npc",
     "text": "请赐教，陪我切磋一场。", "group": "互动", "order": 20},
    {"key": "invite", "label": "邀约", "icon": "scroll", "mode": "action", "target": "npc",
     "text": "我想邀你同行一段。", "group": "互动", "order": 30},
    {"key": "dual", "label": "双修", "icon": "yinyang", "mode": "action", "target": "npc",
     "text": "可愿与我双修？", "group": "互动", "order": 40},
    {"key": "team", "label": "组队", "icon": "group", "mode": "action", "target": "npc",
     "text": "一起组个队吧。", "group": "同行", "order": 10},
]


class ActionRegistry:
    """功能盒的数据源：`entries()` 给面板，`get(key)` 给派发处。"""

    def __init__(self, path: Optional[Path] = None, log: Callable[..., None] = print,
                 seed: Optional[List[Dict[str, Any]]] = None,
                 plugins_root: Optional[Path] = None):
        self.path = Path(path) if path is not None else actions_file()
        self._plugins = Path(plugins_root) if plugins_root is not None else plugins_dir()
        self._log = log
        self._seed = [dict(a) for a in (seed if seed is not None else SEED_ACTIONS)]
        self._items: "OrderedDict[str, Dict[str, Any]]" = OrderedDict()
        self.reload()

    # ---- 对外 ----
    def entries(self) -> List[Dict[str, Any]]:
        """面板要的清单：只出启用的，按 (组, 组内序) 排好。"""
        rows = [dict(a) for a in self._items.values() if a.get("enabled", True)]
        rows.sort(key=self.sort_key)
        return rows

    def seeds_added(self) -> List[str]:
        """上次 reload 时补进清单、但**还没写回用户文件**的内置动作 key。

        为什么要有这一步：`reload()` 只补内存，不碰用户文件（坏了也不许覆写）。
        但文件存在时，用户下次打开那份 JSON 看不到新动作，会以为"升级没生效"。
        所以由调用方（启动处）在文件可写时调 `persist_seeds()` 落盘一次。
        """
        return list(getattr(self, "_seeds_pending", []))

    def persist_seeds(self) -> str:
        """把补进来的内置动作写回用户文件（追加，不动用户原有条目）。返回错误文案，空串=成功。"""
        keys = getattr(self, "_seeds_pending", [])
        if not keys or not self.path.exists():
            return ""
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            # 文件坏了：绝不覆写，留给玩家自己修（reload 已经退回种子在跑）
            return f"{type(e).__name__}: {e}"
        if not isinstance(data, dict) or not isinstance(data.get("actions"), list):
            return "清单形状不对，没写回"
        have = {str(a.get("key")) for a in data["actions"] if isinstance(a, dict)}
        add = [dict(a) for a in self._seed if a["key"] in keys and a["key"] not in have]
        if not add:
            return ""
        data["actions"].extend(add)
        data.setdefault("version", FILE_VERSION)
        try:
            tmp = self.path.with_suffix(self.path.suffix + ".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            tmp.replace(self.path)
        except OSError as e:
            return f"{e}"
        self._seeds_pending = []
        self._log(f"[actions] 内置动作已写回清单：{'、'.join(a['key'] for a in add)}")
        return ""

    def get(self, key: str) -> Optional[Dict[str, Any]]:
        a = self._items.get(key)
        return dict(a) if a else None

    def keys(self) -> List[str]:
        return [a["key"] for a in self.entries()]

    def reload(self) -> None:
        status, user = self._read_user()
        merged: "OrderedDict[str, Dict[str, Any]]" = OrderedDict()
        for a in user:
            if a["key"] in merged:
                self._log(f"[actions] 清单里 {a['key']!r} 重复，后者覆盖前者")
            merged[a["key"]] = a
        # 插件目录：用户条目优先（坏文件/坏条目只跳该插件，不拖垮整盒）
        plugin_rows, n_dirs = self._load_plugins()
        for a in plugin_rows:
            if a["key"] not in merged:
                merged[a["key"]] = a
            else:
                self._log(f"[actions] 插件条目 {a['key']!r} 被用户清单覆盖")
        if plugin_rows:
            self._log(f"[actions] 插件目录加载 {len(plugin_rows)} 条（来自 {n_dirs} 个插件）")
        self._seeds_pending: List[str] = []
        if status == "missing":
            merged = OrderedDict((a["key"], a) for a in self._validate(self._seed, "内置种子"))
            self._write_seed()
        else:
            # broken 时 merged 为空 → 下面等于整套补回种子，但**绝不覆写用户文件**
            fresh = [a for a in self._seed if a["key"] not in merged]
            if fresh:
                self._log(f"[actions] 内置动作补齐：{'、'.join(a['key'] for a in fresh)}")
                for a in fresh:
                    merged[a["key"]] = a
                if status == "ok":
                    # 只有文件本身健康才记"待写回"：坏文件要保持原样等玩家修
                    self._seeds_pending = [a["key"] for a in fresh]
        self._items = merged

    # ---- 内部 ----

    def _load_plugins(self) -> Tuple[List[Dict[str, Any]], int]:
        """插件目录：`plugins/<插件id>/action.json`（单条或列表均可）。

        坏文件只跳该插件，不拖垮整盒；用户清单与插件同 key → 用户优先（agent_loop
        是插件覆盖用户，这里改了：玩家自己的清单改的东西不该被插件冲掉）。
        返回 (校验后的条目, 扫描到的子目录数)。"""
        rows: List[Dict[str, Any]] = []
        dirs_scanned = 0
        try:
            if not self._plugins.is_dir():
                return rows, 0
            for d in sorted(self._plugins.iterdir()):
                if not d.is_dir():
                    continue
                dirs_scanned += 1
                f = d / "action.json"
                if not f.is_file():
                    continue
                try:
                    data = json.loads(f.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError) as e:
                    self._log(f"[actions] 插件 {d.name!r} 的 action.json 坏了 → 跳过：{type(e).__name__}")
                    continue
                # 允许两种形状：{"actions": [...]} 或直接单条 dict / 直接 list
                if isinstance(data, dict) and isinstance(data.get("actions"), list):
                    raw = data["actions"]
                elif isinstance(data, dict):
                    raw = [data]
                elif isinstance(data, list):
                    raw = data
                else:
                    self._log(f"[actions] 插件 {d.name!r} 的 action.json 形状不对 → 跳过")
                    continue
                rows.extend(self._validate(raw, f"插件 {d.name!r}"))
        except OSError as e:
            self._log(f"[actions] 插件目录扫描失败（忽略）：{type(e).__name__}: {e}")
        return rows, dirs_scanned

    def _read_user(self) -> Tuple[str, List[Dict[str, Any]]]:
        """(状态, 校验后的条目)。状态 ∈ missing/broken/ok —— broken 与 missing 的区别在于
        前者必须保留用户文件原样，好让人自己修。"""
        if not self.path.exists():
            return "missing", []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            self._log(f"[actions] 清单读失败：{type(e).__name__}: {e} → 本次用内置种子，你的文件未改动")
            return "broken", []
        if not isinstance(data, dict) or not isinstance(data.get("actions"), list):
            self._log("[actions] 清单形状不对（要 {version, actions:[...]}）→ 本次用内置种子，文件未改动")
            return "broken", []
        ver = data.get("version")
        if ver != FILE_VERSION:
            # 版本不符不拦路：能认的字段照认，认不出的丢，比"整盒功能消失"好
            self._log(f"[actions] 清单版本 {ver!r} ≠ 程序 {FILE_VERSION}，按能认的条目加载")
        return "ok", self._validate(data["actions"], "你的清单")

    def _validate(self, raw: Any, origin: str) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for i, a in enumerate(raw if isinstance(raw, list) else []):
            err = self._check(a)
            if err:
                self._log(f"[actions] {origin}第 {i + 1} 条丢弃：{err}")
                continue
            out.append(self._norm(a))
        return out

    @staticmethod
    def _check(a: Any) -> str:
        if not isinstance(a, dict):
            return f"不是对象（{type(a).__name__}）"
        key = str(a.get("key", "")).strip()
        if not key:
            return "缺 key"
        if not str(a.get("label", "")).strip():
            return f"{key} 缺 label"
        mode = a.get("mode")
        if mode not in MODES:
            # 未知 mode 必须丢：留着它就是在面板上摆一个点了没反应的死按钮
            return f"{key} 的 mode={mode!r} 不认识（只支持 {'/'.join(MODES)}）"
        if mode in _SEND_LIKE or mode == "fill":
            text = str(a.get("text") or "").strip()
            if not text:
                return f"{key} 是 {mode} 模式但没有 text"
            if len(text) > TEXT_MAX:
                return f"{key} 的 text 有 {len(text)} 字（上限 {TEXT_MAX}）"
        # action 模式不额外校验执行键：省了就用 `key` 本身（`ActionRunner.run` 就是这么退的）。
        # 早先这里要求必须写 `action` 字段，结果并行线把内置动作改成 action 模式却没写该字段，
        # 五条全被丢掉、面板上凭空少五格，日志只有一行——太容易踩。
        # 真正"没接线"的情况由执行表在点击时给可见回执，不需要在这里拦。
        if str(a.get("target", "npc")) not in TARGETS:
            return f"{key} 的 target={a.get('target')!r} 不认识（只支持 {'/'.join(TARGETS)}）"
        return ""

    @staticmethod
    def _norm(a: Dict[str, Any]) -> Dict[str, Any]:
        e = dict(a)
        e["key"] = str(e["key"]).strip()
        e["label"] = str(e["label"]).strip()
        e.setdefault("icon", "box")
        e.setdefault("target", "npc")
        e.setdefault("group", "")
        try:
            e["order"] = int(e.get("order", 99))
        except (TypeError, ValueError):
            # order 写错不该丢整条：动作本身没坏，排序退回默认
            e["order"] = 99
        e["enabled"] = bool(e.get("enabled", True))
        return e

    @staticmethod
    def sort_key(a: Dict[str, Any]) -> Tuple[str, int]:
        """面板排列：(组, 组内序)。

        **不带 key 兜底**：Python 的 sort 是稳定排序，同一 (组, 序) 内保留清单里的
        先后。玩家没写 group/order 时，看到的顺序就是他编辑文件时的顺序——
        拿 key 当第三键会把「赠送、论道、切磋…」排成字母序，等于替他改了一次顺序。
        """
        return (str(a.get("group") or ""), int(a.get("order", 99)))


    def _write_seed(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(
                json.dumps({"version": FILE_VERSION, "actions": self._seed},
                           ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8")
            self._log(f"[actions] 首次运行，已写入可编辑清单：{self.path}")
        except OSError as e:
            self._log(f"[actions] 清单写不出（{e}）→ 本次仅用内存种子，不影响运行")
