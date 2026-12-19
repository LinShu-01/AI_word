"""llm.registry —— 玩家可编辑的模型档位清单（选择器与模型管理的数据源）。

和 `actions.json` 同一套三条血泪规矩：
1. 用户文件坏了**不许崩**，也不顺手覆盖——退回内置种子 + 一行可 grep 的日志。
2. 非法条目**只丢那一条**（一个手滑的逗号不能让整套档位消失）。
3. 内置种子按 id **补齐但不覆盖**用户改过的同名项；用户真删掉的记进 `removed`，
   否则下次启动又被补回来，"删除"就成了假动作。

密钥为什么单放一个文件：`models.json` 是玩家会随手发给别人问"我这配置对不对"的东西。
"""
from __future__ import annotations

import json
import re
from collections import OrderedDict
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from brain.storage.paths import keys_file, models_file

FILE_VERSION = 1

# 上下文窗口按 **token** 记（和 Qoder 那条滑条同义），滑条范围/步进给界面用
CONTEXT_MIN = 4096
CONTEXT_MAX = 1048576
CONTEXT_STEP = 1024
DEFAULT_CONTEXT = 65536
CONTEXT_RANGE = [CONTEXT_MIN, CONTEXT_MAX, CONTEXT_STEP]

EFFORTS = ("low", "medium", "high", "xhigh")
DEFAULT_EFFORT = "medium"

# 内置种子：都是 OpenAI 兼容端点，玩家只需粘密钥。ollama 那条本机跑，不需要密钥。
SEED_MODELS: List[Dict[str, Any]] = [
    {"id": "deepseek-chat", "label": "DeepSeek Chat", "base_url": "https://api.deepseek.com/v1",
     "model": "deepseek-chat", "context_window": 65536, "thinking": False, "custom": False},
    {"id": "deepseek-reasoner", "label": "DeepSeek Reasoner",
     "base_url": "https://api.deepseek.com/v1", "model": "deepseek-reasoner",
     "context_window": 65536, "thinking": True, "thinking_effort": "high", "custom": False},
    {"id": "qwen-plus", "label": "通义千问 Plus",
     "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1", "model": "qwen-plus",
     "context_window": 131072, "thinking": False, "custom": False},
    {"id": "ollama-local", "label": "本地 Ollama", "base_url": "http://127.0.0.1:11434/v1",
     "model": "qwen2.5:7b-instruct", "context_window": 32768, "needs_key": False, "custom": False},
]

_FIELDS = ("id", "label", "base_url", "model", "thinking", "thinking_effort", "thinking_budget",
           "context_window", "visible", "custom", "needs_key")

# 思考预算（0 = 不设，走 reasoning_effort）。白名单里必须有它，否则 _norm 会把它丢掉——
# 真机踩过：models.json 写了 128，加载后变 None，思考照样想 4400 字、首字 25 秒。
_URL = re.compile(r"^https?://[^\s]+$", re.I)


class ModelRegistry:
    """档位的数据源：`snapshot()` 下发给界面，`active()` 给调用方，增删改在这里落盘。"""

    def __init__(self, path: Optional[Path] = None, keys_path: Optional[Path] = None,
                 log: Callable[..., None] = print, seed: Optional[List[Dict[str, Any]]] = None):
        self.path = Path(path) if path is not None else models_file()
        self.keys_path = Path(keys_path) if keys_path is not None else keys_file()
        self._log = log
        self._seed = [dict(m) for m in (seed if seed is not None else SEED_MODELS)]
        self._items: "OrderedDict[str, Dict[str, Any]]" = OrderedDict()
        self._removed: List[str] = []
        self._keys: Dict[str, str] = {}
        self._active = ""
        self.reload()

    # ---- 对外：读 ----
    def entries(self) -> List[Dict[str, Any]]:
        return [dict(m) for m in self._items.values()]

    def visible(self) -> List[Dict[str, Any]]:
        """选择器画的那些（`visible` 关掉的不出现，但记录保留）。"""
        return [dict(m) for m in self._items.values() if m.get("visible", True)]

    def get(self, model_id: str) -> Optional[Dict[str, Any]]:
        m = self._items.get(str(model_id or ""))
        return dict(m) if m else None

    def active_id(self) -> str:
        return self._active

    def active(self) -> Optional[Dict[str, Any]]:
        m = self._items.get(self._active)
        return dict(m) if m else None

    def key_for(self, model_id: str) -> str:
        return self._keys.get(str(model_id or ""), "")

    def ready(self, entry: Dict[str, Any]) -> Tuple[bool, str]:
        """这一档现在能用吗。不能用要给出**玩家能自己修**的原因，别只说"失败"。

        原因里不带档位名：界面上名字就在旁边，hub 拼回执时也会带上——重复出现反而读不顺。
        """
        if not entry:
            return False, "没有这个档位"
        if not str(entry.get("base_url", "")).strip():
            return False, "没填上游地址"
        if not str(entry.get("model", "")).strip():
            return False, "没填模型名"
        if entry.get("needs_key", True) and not self.key_for(entry.get("id", "")):
            return False, "还没填密钥"
        return True, ""

    def snapshot(self) -> Dict[str, Any]:
        """下发给界面的那份。**密钥不下发**，只说有没有；ready/why 让界面能标灰而不是让玩家猜。"""
        out = []
        for m in self._items.values():
            p = {k: m.get(k) for k in _FIELDS if k != "id"}
            p["id"] = m["id"]
            p["has_key"] = bool(self.key_for(m["id"]))
            p["visible"] = bool(m.get("visible", True))
            ok, why = self.ready(m)
            p["ready"] = ok
            p["why"] = why if not ok else ""
            out.append(p)
        return {"models": out, "active": self._active, "default_context": DEFAULT_CONTEXT,
                "context_range": list(CONTEXT_RANGE)}

    # ---- 对外：写 ----
    def set_active(self, model_id: str) -> str:
        """切档位。返回 ""（成功）或一句能直接上屏的原因。"""
        m = self._items.get(str(model_id or ""))
        if m is None:
            return f"没有这个档位：{model_id!r}"
        if not m.get("visible", True):
            return f"{m.get('label', model_id)} 已被隐藏，先在模型管理里打开显示"
        self._active = m["id"]
        self._write()
        return ""

    def save(self, raw: Dict[str, Any]) -> Tuple[str, Dict[str, Any]]:
        """新增或修改一档（按 id 认，id 空则从 label/model 推导）。返回 (原因, 存下来的条目)。"""
        if not isinstance(raw, dict):
            return f"条目不是对象（{type(raw).__name__}）", {}
        err = self._check(raw)
        if err:
            return err, {}
        entry = self._norm(raw)
        entry["id"] = self._ensure_id(entry, set())
        rid = entry["id"]
        if rid not in self._items and rid in self._removed:
            self._removed.remove(rid)     # 玩家又建了同名的：种子不该再冒出来，但他这条要留下
        if rid in self._items:
            entry["custom"] = self._items[rid].get("custom", entry["custom"])
            # 界面不一定回传新字段：没带就继承旧值，别把玩家设的预算冲成 0
            if "thinking_budget" not in raw:
                entry["thinking_budget"] = self._items[rid].get("thinking_budget", 0)
        self._items[rid] = entry

        key = str(raw.get("api_key", "") or "").strip()
        if raw.get("clear_key"):
            self._keys.pop(rid, None)
        elif key:
            self._keys[rid] = key
        if not self._active:
            self._active = rid
        self._write()
        self._write_keys()
        return "", entry

    def delete(self, model_id: str) -> str:
        rid = str(model_id or "")
        if rid not in self._items:
            return f"没有这个档位：{rid!r}"
        label = self._items[rid].get("label", rid)
        del self._items[rid]
        self._keys.pop(rid, None)
        if any(s.get("id") == rid for s in self._seed):
            self._removed.append(rid)      # 不记的话下次启动种子又回来了
        if self._active == rid:
            nxt = self.visible()
            self._active = nxt[0]["id"] if nxt else ""
        self._write()
        self._write_keys()
        return ""

    # ---- 装载 ----
    def reload(self) -> None:
        status, user, active, removed = self._read_user()
        self._keys = self._read_keys()
        merged: "OrderedDict[str, Dict[str, Any]]" = OrderedDict()
        for m in user:
            if m["id"] in merged:
                self._log(f"[models] 清单里 {m['id']!r} 重复，后者覆盖前者")
            merged[m["id"]] = m
        self._removed = list(removed)
        if status == "missing":
            merged = OrderedDict((m["id"], m)
                                 for m in self._validate(self._seed, "内置种子")
                                 if m["id"] not in self._removed)
            self._active = active if active in merged else (next(iter(merged), ""))
            self._items = merged
            self._log(f"[models] 首次运行，已写入可编辑档位清单：{self.path}")
            self._write()
            return
        # broken 时 merged 为空 → 等于整套退回种子，但**绝不覆写用户文件**
        fresh = [m for m in self._seed
                 if m["id"] not in merged and m["id"] not in self._removed]
        if fresh:
            self._log(f"[models] 内置档位补齐：{'、'.join(m['id'] for m in fresh)}")
            for m in self._validate(fresh, "内置种子"):
                merged.setdefault(m["id"], m)
        self._items = merged
        self._active = active if active in merged else (next(iter(merged), ""))

    def _read_user(self) -> Tuple[str, List[Dict[str, Any]], str, List[str]]:
        if not self.path.exists():
            return "missing", [], "", []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            self._log(f"[models] 清单读失败：{type(e).__name__}: {e} → 本次用内置种子，你的文件未改动")
            return "broken", [], "", []
        if not isinstance(data, dict) or not isinstance(data.get("models"), list):
            self._log("[models] 清单形状不对（要 {version, models:[...]}）→ 本次用内置种子，文件未改动")
            return "broken", [], "", []
        if data.get("version") != FILE_VERSION:
            self._log(f"[models] 清单版本 {data.get('version')!r} ≠ 程序 {FILE_VERSION}，按能认的条目加载")
        removed = [str(r) for r in (data.get("removed") or []) if isinstance(r, (str, int))]
        return "ok", self._validate(data["models"], "你的清单"), str(data.get("active_id", "")), removed

    def _read_keys(self) -> Dict[str, str]:
        if not self.keys_path.exists():
            return {}
        try:
            data = json.loads(self.keys_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            self._log(f"[models] 密钥文件读失败：{type(e).__name__}: {e} → 本次当作没配密钥")
            return {}
        if not isinstance(data, dict):
            self._log("[models] 密钥文件形状不对（要 {id: key}）→ 本次当作没配密钥")
            return {}
        return {str(k): str(v) for k, v in data.items() if isinstance(v, str) and v.strip()}

    def _validate(self, raw: Any, origin: str) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        seen: set = set()
        for i, m in enumerate(raw if isinstance(raw, list) else []):
            err = self._check(m)
            if err:
                self._log(f"[models] {origin}第 {i + 1} 条丢弃：{err}")
                continue
            e = self._norm(m)
            e["id"] = self._ensure_id(e, seen)
            seen.add(e["id"])
            out.append(e)
        return out

    def _ensure_id(self, e: Dict[str, Any], taken: set) -> str:
        # 带 id 进来就是"改这一档"，id 必须原样保留；只有撞了本次已占用的 id 才另起一个
        want = str(e.get("id", "")).strip()
        if want and want not in taken:
            return want
        # id 只是内部键，玩家看到的是 label —— 别把它拼成"模型名-显示名"：
        # 真机档位表里长出过 `qwen3.7-flash-qwen3.7-flash`（模型名和显示名同名），
        # 删档、密钥、日志都跟着这串难看的东西走。撞名交给 _free_id 加序号。
        stem = str(e.get("model", "")).strip() or str(e.get("label", "")).strip()
        return self._free_id(stem, taken)

    # ---- 校验/规范化 ----
    @staticmethod
    def _check(m: Any) -> str:
        if not isinstance(m, dict):
            return f"不是对象（{type(m).__name__}）"
        label = str(m.get("label", "")).strip()
        if not label:
            return "缺 label（界面上显示的名字）"
        url = str(m.get("base_url", "")).strip()
        if not url:
            return f"{label} 缺 base_url（填到 /v1 为止）"
        if not _URL.match(url):
            return f"{label} 的 base_url={url!r} 不像地址（要 http(s):// 开头）"
        if not str(m.get("model", "")).strip():
            return f"{label} 缺 model（发给上游的模型名）"
        cw = m.get("context_window", DEFAULT_CONTEXT)
        if isinstance(cw, bool) or not isinstance(cw, (int, float)) or cw < 1:
            return f"{label} 的 context_window={cw!r} 不是正整数"
        effort = m.get("thinking_effort", DEFAULT_EFFORT)
        if effort not in EFFORTS:
            return f"{label} 的 thinking_effort={effort!r} 不认识（只支持 {'/'.join(EFFORTS)}）"
        return ""

    @staticmethod
    def _norm(m: Dict[str, Any]) -> Dict[str, Any]:
        e: Dict[str, Any] = {
            "id": str(m.get("id", "")).strip(),
            "label": str(m.get("label", "")).strip(),
            "base_url": str(m.get("base_url", "")).strip().rstrip("/"),
            "model": str(m.get("model", "")).strip(),
            "context_window": int(m.get("context_window", DEFAULT_CONTEXT)),
            "thinking": bool(m.get("thinking", False)),
            "thinking_effort": str(m.get("thinking_effort", DEFAULT_EFFORT)),
            "visible": bool(m.get("visible", True)),
            "custom": bool(m.get("custom", False)),
            "needs_key": bool(m.get("needs_key", True)),
        }
        try:
            e["thinking_budget"] = max(0, int(m.get("thinking_budget") or 0))
        except (TypeError, ValueError):
            e["thinking_budget"] = 0
        e["context_window"] = max(CONTEXT_MIN, min(CONTEXT_MAX, e["context_window"]))
        return e

    def _free_id(self, base: str, taken: Optional[set] = None) -> str:
        stem = re.sub(r"[^a-z0-9_.-]+", "-", (base or "model").lower()).strip("-") or "model"
        used = set(taken or ()) | set(self._items) | {m.get("id") for m in self._seed}
        cand, n = stem, 2
        while cand in used:
            cand = f"{stem}-{n}"
            n += 1
        return cand

    # ---- 落盘 ----
    def _write(self) -> None:
        body = {"version": FILE_VERSION, "active_id": self._active,
                "models": [dict(m) for m in self._items.values()]}
        if self._removed:
            body["removed"] = list(self._removed)
        self._dump(self.path, body, "清单")

    def _write_keys(self) -> None:
        self._dump(self.keys_path, dict(self._keys), "密钥")

    def _dump(self, path: Path, body: Any, what: str) -> None:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(body, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        except OSError as e:
            self._log(f"[models] {what}写不出（{e}）→ 本次仅内存生效，重启会回到文件里的样子")
