"""test_prompt_lean —— system 注入层瘦身的契约。

钉四件事：① 表格数据行被过滤、表头保留；② 叙事段一字不掉；
③ 存储层与 compose 默认输出不受影响（qoder 测试契约）；④ 出口 trace 记实发字数。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from brain.prompts.dialogue import system_prompt
from brain.prompts.lean import lean
from brain.prompts.library import WORLD_BASIS
from brain.prompts.store import PromptStore


def test_lean_filters_table_data_but_keeps_header():
    text = (
        "# 世界观\n\n"
        "## 寿元\n\n"
        "| 境界 | 寿元上限 |\n"
        "|:---|:---|\n"
        "| 练气期 | 约80年 |\n"
        "| 筑基期 | 约120年 |\n\n"
        "修仙者寿元有限，这是常道。\n"
    )
    out = lean(text)
    assert "| 境界 | 寿元上限 |" in out, "表头要留：模型得知道这有张什么表"
    assert "约80年" not in out and "约120年" not in out, "逐格数据不该烧 token"
    assert "|:---|:---|" not in out, "分隔行不该留"
    assert "# 世界观" in out and "修仙者寿元有限" in out, "叙事一字不能掉"


def test_lean_keeps_all_narrative_backbone():
    """出厂设定里的叙事骨架（不是查表数据）必须全部保留。

    16:3x 更正：提示词线把三段名录**从出厂默认里挪走了**（`lore.py`，共 4022 字），
    默认里已经没有 markdown 表格，所以"过 lean 要瘦 40%"这个判据作废——
    现在它该是 no-op（一字不丢）。真正的瘦身验证挪到下面两条：用**玩家覆盖**的表格来验出口。"""
    out = lean(WORLD_BASIS)
    for must in ("八荒", "此方天地，号曰八荒", "境界之别如天堑", "身死道消",
                 "琅琊阁", "拍卖会", "天象", "修习理念", "妖族", "世界法则", "叙事约束"):
        assert must in out, f"叙事骨架「{must}」被误砍"
    assert out == WORLD_BASIS, f"出厂默认已过 lean 却变了（{len(WORLD_BASIS)} → {len(out)}）"


def test_lean_is_pure_and_safe_on_plain_text():
    plain = "一段纯叙事，没有表格。\n带一个 | 竖线也不该被误砍。\n"
    assert lean(plain) == plain
    assert lean("") == ""


def test_compose_default_unchanged_and_factory_basis_intact(tmp_path):
    """存储层与 compose 默认输出是 qoder 的契约，lean 绝不能碰。
    16:3x 改判据：出厂默认里已无表格（提示词线把名录挪去 `lore.py`），
    所以"compose 仍带表格数据"这句没意义了——换成**玩家贴了表格时 compose 仍旧原样给全文**，
    瘦只发生在出口。这样"存储层不动"这条契约仍然咬得住。"""
    # 注意 `PromptStore(tmp_path)` 是**错的**：第一个位置参数是 `log`，root 仍是真实数据根，
    # 于是 write() 会写进玩家自己的提示词目录。这里显式给 root。
    st = PromptStore(log=lambda *a: None, root=tmp_path / "prompts")
    assert st.text("world.basis") == WORLD_BASIS, "读出来的必须是库里那份，一个字不瘦"
    sys = st.compose("李秋水", "9")
    assert sys.startswith(WORLD_BASIS.strip()[:24])
    st.write("world.basis", WORLD_BASIS + "\n\n| 境界 | 寿元 |\n|:---|:---|\n| 练气期 | 约80年 |\n")
    assert "约80年" in st.compose("李秋水", "9"), "玩家贴的表格在 compose 里必须还在（出口才瘦）"


def test_chat_messages_are_lean_and_trace(tmp_path):
    """出口：build_messages（聊天唯一入口）实发是瘦身版，trace 记实发字数。
    16:3x 起出厂默认没表格了，所以这条**自己造一份玩家覆盖**（玩家真会贴工坊设定进来），
    验的仍是同一件事：数据行不发、表头与叙事照发、trace 记的是实发。"""
    from brain.llm.context import build_messages
    st = PromptStore(log=lambda *a: None, root=tmp_path / "prompts")
    st.write("world.basis", WORLD_BASIS + "\n\n| 境界 | 寿元上限 |\n|:---|:---|\n"
             "| 练气期 | 约80年 |\n| 筑基期 | 约120年 |\n")
    trace = {}
    msgs, _dropped, stats = build_messages(
        {"context_window": 200000}, "逍遥散仙",
        [{"role": "user", "text": "你好"}], "Vsuyvy",
        facts={"性别": "男"}, trace=trace, store=st)
    head = msgs[0]["content"]
    assert "| 练气期 | 约80年 |" not in head, "发给模型的那条该瘦掉表格数据"
    assert "| 境界 | 寿元上限 |" in head, "发给模型的那条仍留表头"
    assert "八荒世界" in head and "性别是男" in head
    assert trace["chars"] == len(head), "日志/预算该看 system 的实发字数"
    assert trace["full_chars"] > trace["chars"], "全文长度留档要大于实发"
    assert stats["chars"] >= trace["chars"], "stats 是 system + 对话总量，不小于 system"


def test_system_prompt_still_returns_full_text(tmp_path):
    """qoder 契约：system_prompt() 仍与 compose 全文逐字相同——lean 只在 build_messages 做。"""
    st = PromptStore(log=lambda *a: None, root=tmp_path / "prompts")
    assert system_prompt("李秋水", "9", store=st) == st.compose("李秋水", "9")
