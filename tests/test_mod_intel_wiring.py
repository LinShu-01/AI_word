"""契约：模组情报工具在**生产启动路径**被装配，且面板与工具共用同一份 store。

和 `test_mod_intel_contract.py` 的区别：那份在 fixture 里手动 `install` 来测工具裁剪逻辑；
这里钉的是"没人手动装时用不用得上"——真机大脑 `braind` 启动时工具表到底有没有这一行。

三条核心：① braind 真调了 install/bind；② 两个入口是同一实例；③ install 幂等。
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

from brain.storage.mod_intel_store import ModIntelStore
from brain.tools import mod_intel_tools, registry
from brain.transport.rpc import intel

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def clean_wiring():
    """装配是模块级全局，测试之间必须还原，否则互相污染（面板/工具都可能被别处 bind 过）。"""
    saved_intel = intel._store
    saved_tools = mod_intel_tools._store
    saved_registry = dict((t.name, t) for t in registry.all_tools())
    registry.clear()
    yield
    intel._store = saved_intel
    mod_intel_tools._store = saved_tools
    registry.clear()
    for t in saved_registry.values():
        registry.register(t)


# ---- ① 生产启动路径真装配（AST，不读字符串子串）----

def test_braind_wires_tool_and_store_at_startup():
    """装配漏了 = 运行时工具表里这一行不存在，工具写了也白写。AST 找调用，
    顺带钉住 install 与 bind 在**同一个** run() 里、且绑定的是同一份 store 变量。"""
    tree = ast.parse((ROOT / "scripts" / "braind.py").read_text(encoding="utf-8"))
    run = next(n for n in ast.walk(tree)
               if isinstance(n, ast.AsyncFunctionDef) and n.name == "run")
    body = ast.dump(run)

    def call_name(node):
        # mod_intel_tools.install 是 Attribute（.attr），bind_intel_store 是 Name（.id），都要认
        f = node.func
        return getattr(f, "id", "") or getattr(f, "attr", "")

    def called(name):
        return any(isinstance(n, ast.Call) and call_name(n) == name
                   for n in ast.walk(run))

    assert called("ModIntelStore"), "braind 启动时没建 ModIntelStore"
    assert called("install"), "braind 启动时没 install 工具 → 运行时工具表缺 query_mod_intel"
    assert called("bind_intel_store"), "braind 启动时没把 store bind 给面板侧"

    # 三者传的是同一个局部变量（同一实例），不是各建一份
    assigns = [n for n in ast.walk(run) if isinstance(n, ast.Assign)
               and any(getattr(t, "id", "") == "intel_store" for t in n.targets)]
    assert assigns, "没有 intel_store 这个唯一实例"
    for name in ("install", "bind_intel_store"):
        hits = [n for n in ast.walk(run) if isinstance(n, ast.Call)
                and call_name(n) == name and n.args]
        assert hits and all(getattr(a.args[0], "id", "") == "intel_store" for a in hits), \
            f"{name} 没用那份唯一实例，又建了第二份 store"


# ---- ② 面板与工具同一实例 ----

def test_bind_makes_both_entries_the_same_store(clean_wiring, tmp_path):
    st = ModIntelStore(path=tmp_path / "mod_intel.json")
    mod_intel_tools.install(st)
    intel.bind_store(st)
    hub = object()   # store(hub) 在已绑定时不再读 hub._log，空对象即可
    assert intel.store(hub) is st, "面板侧 rpc.intel 没拿到被绑定的实例"
    assert mod_intel_tools.bound_store() is st, "工具侧没拿到被绑定的实例"
    assert intel.store(hub) is mod_intel_tools.bound_store(), "两个入口必须指向同一份"


def test_switch_on_panel_is_visible_to_tool(clean_wiring, tmp_path):
    """核心回归：面板 toggle 开 → 工具立刻读到开（同一内存态，不靠重读盘）。"""
    st = ModIntelStore(path=tmp_path / "mod_intel.json")
    st.replace_mods([{"name": "轻功补丁", "desc": "空中冲刺"}])
    mod_intel_tools.install(st)
    intel.bind_store(st)

    intel.store(object()).set_enabled(False)
    assert registry.execute("query_mod_intel", {})["success"] is False, "关着时工具该拒绝"
    # 面板侧开（走 rpc handler 的同一条路径）
    from brain.transport import protocol
    intel.toggle(object(), protocol.mod_intel_toggle(True), "")
    got = registry.execute("query_mod_intel", {})
    assert got["success"] is True, "面板开了开关，工具那侧读到旧值 → 两份实例没并起来"
    assert got["data"]["mods"], "开了之后工具该能列清单"


# ---- ③ 幂等 ----

def test_install_is_idempotent(clean_wiring, tmp_path):
    a = ModIntelStore(path=tmp_path / "a.json")
    b = ModIntelStore(path=tmp_path / "b.json")
    t1 = mod_intel_tools.install(a)
    t2 = mod_intel_tools.install(b)
    assert t1 is t2, "重复 install 克隆了新 Tool"
    assert len([t for t in registry.all_tools() if t.name == "query_mod_intel"]) == 1
    assert mod_intel_tools.bound_store() is b, "重复 install 应只换 store"
