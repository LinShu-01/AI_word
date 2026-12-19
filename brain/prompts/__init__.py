"""brain.prompts —— 可编辑提示词（不散在代码里）。"""
from .dialogue import system_prompt
from .store import GROUPS, SEEDS, PromptStore, default_store

__all__ = ["system_prompt", "PromptStore", "default_store", "SEEDS", "GROUPS"]
