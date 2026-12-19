import os
import sys

import pytest

# 让测试能 import brain.* / hands.*（以 AI_word 根为顶层包）
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@pytest.fixture(autouse=True)
def _isolate_data_root(tmp_path, monkeypatch):
    """聊天库/设置不许写进玩家真实的 %LOCALAPPDATA%\\AI_word：整轮测试指到临时目录。"""
    monkeypatch.setenv("AI_WORD_HOME", str(tmp_path / "aiword-home"))
