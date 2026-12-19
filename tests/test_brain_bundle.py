"""工坊自包含大脑的接线契约（字面测试：防"改漏了"，不能证明真机功能对）。

要防的是这类静默回归：打包参数里去掉 --collect-submodules（换台机器 ModuleNotFoundError）、
把 --console 换成 --noconsole（日志一写就崩）、pack_mod 忘了投放大脑（玩家一直连接中）、
或者 exe 被塞进 ModCode/dll（游戏把里面所有 dll 当 mod 程序集加载 → 整个包失效）。
"""
from pathlib import Path
import ast
import importlib.util
import sys

ROOT = Path(__file__).resolve().parents[1]


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_pack_brain_contract():
    src = ROOT / "scripts" / "dev" / "pack_brain.py"
    body = src.read_text(encoding="utf-8")
    ast.parse(body)
    mod = _load("pack_brain", src)
    argv = mod.args_of("pyinstaller", clean=True)

    assert "--onefile" in argv, "必须是单文件，玩家零安装"
    assert "--console" in argv, "--noconsole 会把 stdio 设 None，日志一写就崩"
    assert "--noconsole" not in argv
    assert "--collect-submodules" in argv and "websockets" in argv, \
        "websockets 懒加载子模块，静态分析扫不到 → 换机器 ModuleNotFoundError"
    assert "--paths" in argv and mod.ROOT in argv, "让分析器找到 brain/ 与 hands/ 顶层包"
    assert "AIWordBrain" in argv, "exe 名与 C# BrainLocator.ExeName 必须一致"
    assert str(mod.DIST) in argv
    assert str(mod.ENTRY) in argv, "入口必须是 braind.py"
    assert "--clean" in argv, "默认清旧缓存，避免陈旧依赖混进包"


def test_pack_mod_stages_exe_in_modassets_only():
    src = ROOT / "scripts" / "dev" / "pack_mod.py"
    body = src.read_text(encoding="utf-8")
    ast.parse(body)
    assert 'BRAIN_EXE = os.path.join(DIST, "brain", "AIWordBrain.exe")' in body
    # 必须投放到 ModAssets（编辑器逐字节带走），不是 ModCode/dll（那里只能有一个 DLL）
    assert 'os.path.join(stage, "ModAssets", "AIWordBrain.exe")' in body
    assert 'os.path.join(target, "ModAssets", "AIWordBrain.exe")' in body or \
           '"AIWordBrain.exe"' in body
    assert "python scripts/dev/pack_brain.py" in body, "缺大脑时要在输出里点名怎么补"


def test_csharp_exe_name_matches_pack_scripts():
    """三处文件名必须一致：C# 找它、打包器产出它、pack_mod 投放它。"""
    locator = ROOT / "csharp" / "app" / "BrainLocator.cs"
    brain = ROOT / "scripts" / "dev" / "pack_brain.py"
    pack = ROOT / "scripts" / "dev" / "pack_mod.py"
    assert 'ExeName = "AIWordBrain.exe"' in locator.read_text(encoding="utf-8")
    assert 'NAME = "AIWordBrain"' in brain.read_text(encoding="utf-8")
    assert '"AIWordBrain.exe"' in pack.read_text(encoding="utf-8")


def test_no_user_config_can_leak_into_bundle():
    """作者的模型清单/密钥绝不能进工坊包 —— 玩家机器上读的是自己的用户数据根。

    三道闸门缺一不可：
      ① pack_mod 投放前审计包内容，发现配置/密钥直接拒绝；
      ② pack_brain 不带 --add-data，PyInstaller 不会把磁盘上的 json 收进 exe；
      ③ paths.py 数据根只认环境变量/LOCALAPPDATA，不含任何开发机绝对路径。
    """
    pack = (ROOT / "scripts" / "dev" / "pack_mod.py").read_text(encoding="utf-8")
    assert "def audit_no_user_config" in pack, "缺投放前审计，配置可能混进包"
    assert "audit_no_user_config(stage)" in pack, "审计函数必须真的被调用，不能只是定义"
    assert 'SECRET_NAMES = {"models.json", "model_keys.json"}' in pack
    assert 'b"sk-" in f.read()' in pack, "要扫明文密钥特征"

    brain_src = ROOT / "scripts" / "dev" / "pack_brain.py"
    mod = _load("pack_brain_leakcheck", brain_src)
    argv = mod.args_of("pyinstaller", clean=True)
    assert "--add-data" not in argv and "--add-binary" not in argv, \
        "不能把磁盘上的用户配置打进 exe"
    assert "--collect-all" not in argv, "--collect-all 会把整个包的数据文件都收进去"

    paths = (ROOT / "brain" / "storage" / "paths.py").read_text(encoding="utf-8")
    assert '"LOCALAPPDATA"' in paths and '"AI_WORD_HOME"' in paths
    assert "C:\\\\Users" not in paths and "C:/Users" not in paths, "数据根不能写死开发机路径"
    assert 'return data_root() / "model_keys.json"' in paths or \
           'data_root() / "model_keys.json"' in paths, "密钥文件必须落在用户数据根"


def test_harness_links_brain_locator_core():
    """纯判据文件必须链进 harness，否则改坏了没人发现。"""
    csproj = (ROOT / "csharp" / "tests" / "harness" / "aiword-harness.csproj").read_text(encoding="utf-8")
    assert "BrainLocatorCore.cs" in csproj
    program = (ROOT / "csharp" / "tests" / "harness" / "Program.cs").read_text(encoding="utf-8")
    assert "BrainLocatorChecks();" in program
    assert '"--selftest"' in program, "要有纯判据自检入口，不必连大脑"


def test_braind_has_frozen_guard_and_parent_watchdog():
    body = (ROOT / "scripts" / "braind.py").read_text(encoding="utf-8")
    ast.parse(body)
    assert 'getattr(sys, "frozen", False)' in body, \
        "frozen 下 __file__ 指向临时解压目录，必须跳过 sys.path 插入"
    assert '__compiled__' in body, "两个判据都认（agent_loop 的 Nuitka 坑）"
    assert 'PARENT_ENV_VAR = "AI_WORD_PPID"' in body
    assert "async def watch_parent" in body
    assert "FIRST_COMPLETED" in body, "父进程退出必须能终止常驻等待，否则看门狗形同虚设"
    assert "AI_WORD_PPID" in (ROOT / "csharp" / "app" / "Launcher.cs").read_text(encoding="utf-8"), \
        "C# 侧要下发同一个环境变量名"
