"""brain.actions —— 玩家可主动发起的「动作」清单（功能盒里那些条目）。

与 `brain/tools/` 的区别：tools 是**模型**能调的东西，actions 是**玩家**能点的东西。
清单是用户可编辑的 JSON；面板只按 key/label/icon 渲染，**不认识任何具体动作名**——
加一个动作 = 改 JSON，不改面板（旧项目定下的纪律）。
"""
from .registry import ActionRegistry, FILE_VERSION, SEED_ACTIONS

__all__ = ["ActionRegistry", "FILE_VERSION", "SEED_ACTIONS"]
