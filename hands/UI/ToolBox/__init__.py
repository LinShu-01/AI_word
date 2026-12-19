"""hands.UI.ToolBox —— 「＋」功能盒（微信输入栏右边那个加号）。

面板只吃 `ActionRegistry.entries()`，**不认识任何具体动作名**：加动作改 JSON，不改这里。
"""
from .panel import ToolBoxPanel

__all__ = ["ToolBoxPanel"]
