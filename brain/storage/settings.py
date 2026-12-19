"""storage.settings —— 用户偏好（目前就一项：聊天记录目录）。

为什么路径归大脑而不是 C# 的 config.json：写库的是大脑。双手存一份会出现
"设置页改了、大脑还在往旧目录写"的双源分裂（旧项目两侧各存一份未读数的同类病）。
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, Optional

from .paths import data_root

DRIVE_HINT = "（默认在 C 盘用户目录）"
_BAD = re.compile(r'[<>:"|?*]')


def settings_file() -> Path:
    return data_root() / "settings.json"


def _load() -> Dict[str, Any]:
    p = settings_file()
    try:
        if not p.exists():
            return {}
        raw = json.loads(p.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except (OSError, json.JSONDecodeError):
        # 坏文件不拦聊天：当没配过，用默认目录
        return {}


def default_chat_dir() -> Path:
    return data_root() / "chats"


def chat_dir() -> Path:
    """生效的聊天存储目录。配置值必须绝对路径且探得过可写，否则回落默认——
    落盘是增强不是依赖，路径配坏不许把聊天带走。"""
    raw = str(_load().get("chat_dir") or "").strip()
    if raw:
        try:
            p = Path(raw)
            if p.is_absolute():
                p.mkdir(parents=True, exist_ok=True)
                probe = p / ".ai_word_probe"
                probe.write_text("1", encoding="utf-8")
                probe.unlink()
                return p
        except OSError:
            pass
    return default_chat_dir()


def chat_dir_info(log=print) -> Dict[str, Any]:
    p = chat_dir()
    custom = _load().get("chat_dir")
    return {"path": str(p),
            "default": str(default_chat_dir()),
            "is_default": not custom,
            "hint": DRIVE_HINT if custom is None and p == default_chat_dir() else ""}


def set_chat_dir(raw: str, log=print) -> Optional[str]:
    """返回错误文案（None = 成功）。只接受绝对路径、无非法字符、当场能建能写——
    校验放在保存这一刻，比写进一个建不出来的目录、聊了两周才发现全丢要便宜得多。"""
    s = (raw or "").strip().strip('"')
    if not s:
        return "路径是空的，没改（清空请去设置文件里删 chat_dir 键）"
    if _BAD.search(s) and not re.match(r"^[A-Za-z]:[\\/]", s):
        return f"路径含非法字符：{s}"
    try:
        p = Path(s)
        if not p.is_absolute():
            return f"要绝对路径（如 D:\\AI_word_chats），「{s}」是相对路径，没改"
        p.mkdir(parents=True, exist_ok=True)
        probe = p / ".ai_word_probe"
        probe.write_text("1", encoding="utf-8")
        probe.unlink()
    except OSError as e:
        return f"这个目录建不开/写不进：{e}"
    body = _load()
    body["chat_dir"] = str(p)
    try:
        f = settings_file()
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(body, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except OSError as e:
        return f"目录能写但设置没存下：{e}"
    log(f"[settings] 聊天目录 → {p}（新记录从这里起生效，旧库留在原目录）")
    return None
