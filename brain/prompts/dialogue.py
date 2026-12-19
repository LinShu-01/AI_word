"""prompts.dialogue —— 把可编辑的提示词拼成一次 system。

**内容不在这里**：出厂默认与用户覆盖都在 `prompts/store.py`（分组、落盘、热加载、拼装）。
这里只留一个调用点，让 `llm/context.py` 不必知道"提示词从哪来"——
上下文组装是**预算与顺序**（机制），提示词是**说什么**（品味），混在一起时改语气要碰裁剪逻辑。
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from ..tools.mod_intel_tools import system_note
from .store import PromptStore, default_store


def system_prompt(persona: str, npc_id: str = "", facts: Optional[Dict[str, str]] = None,
                  store: Optional[PromptStore] = None,
                  trace: Optional[Dict[str, Any]] = None,
                  player_facts: Optional[Dict[str, str]] = None) -> str:
    # 模组志在这儿拿、不在 compose 里拿：拼装层只认"给什么拼什么"，
    # 让它去 import 情报层，等于让一个纯函数依赖一个全局单例，测试里换不掉。
    return (store or default_store()).compose(persona, npc_id, facts, trace,
                                              mod_note=system_note(),
                                              player_facts=player_facts)
