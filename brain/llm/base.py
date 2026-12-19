"""llm.base —— agent 与 llm 之间的那一个契约：Reply。

为什么要包一层而不是直接返回字符串：**失败必须可见**。字符串没法区分"模型说了这句"和
"模型没回话"，hub 就会把假回复写进历史，玩家以为同伴失忆（AGENTS.md 第 6 条）。
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Reply:
    text: str = ""
    error: str = ""
    note: str = ""      # 附带的界面提示，如"上下文裁掉 5 条"——不是回复内容
    model: str = ""     # 实际用的档位 label，出问题时能说清是谁没回话
    usage_pct: int = -1  # 本轮实发 / 档位预算（顶栏"上下文 xx%"）；-1 = 没算过
    sent_msgs: int = 0
    # 这轮从历史里裁掉几条（条数上限或字符预算触发）。内部信号：hub 据此决定下一句前
    # 要不要自动折摘要。**别用 note 文案判断**——文案是给玩家看的，会改；这个是结构化的。
    truncated: int = 0

    @property
    def ok(self) -> bool:
        return not self.error and bool(self.text)
