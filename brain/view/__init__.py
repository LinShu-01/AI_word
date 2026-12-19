"""brain.view —— 面向"游戏里的双手"的视图投影。

分界（本项目最重要的一条）：**Block 走线上，C# 只画 Block**。
于是加一种消息类型只改 Python 渲染器，C# 不用改、包不用重发。
"""
from .session import ViewSession

__all__ = ["ViewSession"]
