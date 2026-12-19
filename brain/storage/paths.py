"""storage.paths —— 用户数据根的唯一来源。

为什么不用仓库目录：游戏 MOD 会随版本重打包，写在仓库里的用户清单会被更新冲掉；
写在用户数据根则"更新不覆盖"。测试靠 `AI_WORD_HOME` 指到临时目录。
"""
from __future__ import annotations

import os
from pathlib import Path

ENV_VAR = "AI_WORD_HOME"


def data_root() -> Path:
    override = os.environ.get(ENV_VAR)
    if override:
        return Path(override)
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "AI_word"
    return Path.home() / ".ai_word"


def actions_file() -> Path:
    return data_root() / "actions.json"


def plugins_dir() -> Path:
    """插件供功能盒动作的目录：`plugins/<插件id>/action.json`。
    一个插件一个子目录，目录里放一个 action.json（单条或列表均可）。
    坏文件只跳该插件，不拖垮整盒功能。"""
    return data_root() / "plugins"


def models_file() -> Path:
    return data_root() / "models.json"


def prompts_dir() -> Path:
    """提示词的用户覆盖目录（一个键一个 .txt）。和密钥一样放在数据根：重打包不该冲掉玩家写的东西。"""
    return data_root() / "prompts"


def keys_file() -> Path:
    """模型密钥单放一个文件：`models.json` 是玩家可以随手发给别人看的清单，
    里面出现真密钥就等于把密钥发出去了。

    注意别在本文件里写出密钥的字面前缀：打包护栏拿那个前缀做子串扫描，
    而文档串会被一起打进 exe，写出来就会把每次打包都拦下（2026-12-14 真踩）。"""
    return data_root() / "model_keys.json"
