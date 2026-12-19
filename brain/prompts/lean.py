"""prompts.lean —— 只在"注入 system 给模型"那一刻给设定瘦身。

为什么有这一层：出厂基础世界观是 7719 字，其中 145 行、4626 字是 markdown 表格
（突破材料、年收入、大妖兽名录、秘境产出……）。这些是**查表数据**，NPC 角色扮演
一句话用不上，却每轮全量发给上游重新 prefill —— 实测一轮 20 秒。

**存储层一个字不动**：提示词库 UI、玩家改过的设定、"恢复默认"看到的，仍是全文。
这里只把喂给模型的那段做一次纯文本过滤：连续 markdown 表格**只留表头行**
（模型仍知道"这有张寿元表、维度是什么"），删掉分隔行与逐格数据行；
表格外的叙事段落、章节标题、玩家私设一字不动。

判据故意保守：只有"整块都以 `|` 起止 + 第二行是分隔行"才当表格处理，
避免把正文里偶然带竖线的一行误砍。认不出就原样返回 —— 宁可多烧几个字，不可丢设定。
"""
from __future__ import annotations

from typing import List


def _is_table_row(line: str) -> bool:
    s = line.strip()
    return len(s) >= 2 and s.startswith("|") and s.endswith("|")


def _is_separator(line: str) -> bool:
    """`|:---|:---:|---:|` 这类：只含竖线/冒号/短横/空白，且至少有一个短横。"""
    s = line.strip()
    if not _is_table_row(s) or "-" not in s:
        return False
    return all(c in "|:-: \t" for c in s)


def lean(system_text: str) -> str:
    """表格保留表头、删数据行；其余原样。纯函数，不改入参。"""
    if not system_text:
        return system_text
    lines: List[str] = system_text.split("\n")
    out: List[str] = []
    i = 0
    n = len(lines)
    while i < n:
        if not _is_table_row(lines[i]):
            out.append(lines[i])
            i += 1
            continue
        # 收集这一段连续的表格行
        j = i
        while j < n and _is_table_row(lines[j]):
            j += 1
        block = lines[i:j]
        if len(block) >= 2 and _is_separator(block[1]):
            # 真表格：留表头，其余（分隔行 + 数据行）全砍
            out.append(block[0])
        else:
            # 认不出是表格：整块原样保留，绝不误砍正文
            out.extend(block)
        i = j
    return "\n".join(out)
