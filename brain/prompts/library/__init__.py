"""prompts.library —— 出厂默认文本的唯一来源。

为什么单独一层：原先默认文本散在两个地方（`canon.py` 的世界观 + `store.py` 里内联的
`WORLD_RULES`），改一句语气要翻两个文件，而"这段该不该出厂"这件事根本没人记着。
收成一库之后：**库管说什么，store 管分组·落盘·热加载·拼装顺序**，两件事不再互相挡路。

这里的文本**不是**玩家能看到的全部：设置页只列已接线、改了真会生效的那几段
（理由写在 `store.py` 开头——给一个"编辑了不生效"的框比不给这个框更坏）。
`PARKED` 里那些要先接线才成立的段只存在于此，等接线那轮再挪进 `CHAT_STYLE`；
从默认里砍下的旧文（三份名录）在 `lore.py`，经 `parked_text("lore")` 取。
"""
from .basis import WORLD_BASIS
from .chat import CHAT_STYLE, PERSONA_FALLBACK, PLAYER_PERSONA
from .parked import PARKED

__all__ = ["WORLD_BASIS", "CHAT_STYLE", "PERSONA_FALLBACK", "PLAYER_PERSONA",
           "PARKED", "PARKED_KEYS", "parked_text"]

PARKED_KEYS = tuple(p["key"] for p in PARKED)


def parked_text(key: str) -> str:
    """按名取未接线段正文；没有这个名返回空串（调用方是测试与接线现场，不是玩家输入）。"""
    for p in PARKED:
        if p["key"] == key:
            return str(p["text"])
    return ""
