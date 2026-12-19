"""UI.Messages.base —— 渲染层的公共形状（视图模型，不含任何游戏/Unity 类型）。

为什么把形状定得很瘦：渲染器只产出**内容结构**，不碰坐标与左右对齐。
对齐属"窗"的决定（蓝图 §6 里"卡片是否跟随发送方分侧"还是未决问题），
写进渲染器就会把未决问题钉死，改一次要动所有渲染器。
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List


@dataclass
class Message:
    """一帧的渲染视图。frame 原样留着：每种消息读自己认识的字段，不由主窗归一化。"""

    kind: str
    side: str
    frame: Dict[str, Any] = field(default_factory=dict)

    @property
    def text(self) -> str:
        return str(self.frame.get("text", ""))

    def items(self, fname: str = "images") -> List[Dict[str, Any]]:
        """按字段名取附件列表。字段名由**渲染器**决定（image 读 images，Phase 3 的卡片读 gifts），
        所以主窗不需要认识任何具体消息的字段。"""
        raw = self.frame.get(fname)
        if not isinstance(raw, list):
            return []
        return [i for i in raw if isinstance(i, dict)]


@dataclass
class Block:
    """一个可视元素。role = 元素种类（bubble / media / row / unknown），C# 侧据此挑控件。"""

    role: str
    side: str
    text: str = ""
    items: List[Dict[str, Any]] = field(default_factory=list)
    npc_id: str = ""   # transcript 盖章（渲染器不关心是谁发的）；将来头像按它取
    # 礼物卡片专用。默认空 → 其它消息经 asdict 序列化时不受影响（旧库块也没有这两个键）。
    gift_id: str = ""
    gift_status: str = ""

    def to_wire(self) -> dict:
        """空礼物字段不下发：普通气泡的形状必须和加礼物前完全一致。"""
        d = asdict(self)
        if not self.gift_id: d.pop("gift_id", None)
        if not self.gift_status: d.pop("gift_status", None)
        return d
