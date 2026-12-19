"""tools.registry —— 只读工具的最小注册表。

旧项目这块是"接口层一~三期"的一部分（带插件即插即用），那套不在本次移植范围。
这里只定**形状**，让 C5 的 `query_mod_intel` 有个落脚处，并且让后面接
`agent/dialogue.py` 的调用点时**不用再改工具本身**——那两处文件正被并行的通讯录那条线占着。

三条刻意保留的性质：

1. **工具表与工具实现分离**：`table()` 只列名字和说明。开关关掉时**不摘表**——
   提示词前缀变了会让整段上下文缓存失效（旧项目为此专门写过一条），
   而且"表里有、执行时明确说不许用"比"表里忽然少一行"更稳。
2. **执行必返回结构化结果**：`{"success": bool, ...}`，失败要带一句人话的 `error`，
   不许抛异常也不许返回空 dict——空结果会被模型读成"没有这个东西"。
3. **一个工具一个文件**，注册在导入侧完成；注册表自己不 import 具体工具，免得成环。
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

READONLY = "readonly"
WRITE = "write"


class Tool:
    def __init__(self, name: str, describe: str, handler: Callable[[Dict[str, Any]], Dict[str, Any]],
                 kind: str = READONLY, order: int = 100, hidden_from_prompt: bool = False):
        self.name = name
        self.describe = describe
        self.handler = handler
        self.kind = kind
        self.order = order
        self.hidden_from_prompt = hidden_from_prompt


_TOOLS: Dict[str, Tool] = {}


def register(tool: Tool) -> Tool:
    _TOOLS[tool.name] = tool
    return tool


def clear() -> None:
    _TOOLS.clear()


def get(name: str) -> Optional[Tool]:
    return _TOOLS.get(name)


def all_tools() -> List[Tool]:
    return sorted(_TOOLS.values(), key=lambda t: (t.order, t.name))


def table() -> str:
    """给提示词用的工具清单（只读工具才进表；写类工具得走确认，形态不同）。"""
    rows = [t for t in all_tools() if t.kind == READONLY and not t.hidden_from_prompt]
    return "\n".join(f"- {t.name}：{t.describe}" for t in rows)


def execute(name: str, args: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    t = _TOOLS.get(str(name or ""))
    if t is None:
        return {"success": False, "error": f"没有这个工具：{name}"}
    try:
        return t.handler(dict(args or {}))
    except Exception as e:          # 失败不许静默：结构化回执 + 一行日志由 handler 自己留
        return {"success": False, "error": f"{t.name} 没跑成：{e.__class__.__name__} {e}"}
