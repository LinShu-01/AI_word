"""pack_brain —— 把 Python 大脑打成自包含 exe，供工坊包随包分发。

跑法（AI_word 根目录）：
    python scripts/dev/pack_brain.py                 # 打包 → dist/brain/AIWordBrain.exe
    python scripts/dev/pack_brain.py --dry-run      # 只看会跑什么
    python scripts/dev/pack_brain.py --check        # 只查工具/参数，不打包

产物形状：
    dist/brain/AIWordBrain.exe     一个文件，内含解释器 + brain/ + hands/ + websockets

为什么用 PyInstaller（参见 docs/journal/2026-12-13-工坊自包含大脑）：
  · --onefile：工坊包里只多一个文件，玩家零安装；
  · --console（**不是** --noconsole）：后者会把 sys.stdout/stderr 设成 None，
    本项目日志一写就崩在启动期；黑框由 C# Launcher 的 CreateNoWindow 管；
  · --collect-submodules websockets：它是懒加载子模块的，静态分析扫不到，
    本机可能侥幸能跑，换台机器就 ModuleNotFoundError；
  · --paths ROOT：让分析器找到 brain/ 与 hands/ 两个顶层包。

大脑读文件全走 data_root()（用户数据根），没有 __file__ 相对路径的数据文件，
所以不需要 --add-data 把 prompts/ 之类塞进包 —— 密钥也不该进包。
"""
from __future__ import annotations
import argparse
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ENTRY = os.path.join(ROOT, "scripts", "braind.py")
NAME = "AIWordBrain"
DIST = os.path.join(ROOT, "dist", "brain")


def pyinstaller_path(explicit: str = "") -> str | None:
    """先找显式路径，再找 PATH 上的 PyInstaller；找不到返回 None。"""
    if explicit:
        return explicit if os.path.isfile(explicit) else None
    found = shutil.which("pyinstaller")
    if found:
        return found
    # Windows 上 pip 装完常在 Scripts/ 下，不一定在 PATH
    try:
        import PyInstaller  # noqa: F401
        return sys.executable + " -m PyInstaller"
    except ImportError:
        return None


def args_of(exe: str, clean: bool) -> list[str]:
    """可测：打包参数拆成列表，避免 shell 拼串把中文路径弄坏。"""
    argv = exe.split() if " -m " in exe else [exe]
    return argv + [
        "--onefile",
        "--console",
        "--name", NAME,
        "--collect-submodules", "websockets",
        "--paths", ROOT,
        "--distpath", DIST,
        "--workpath", os.path.join(DIST, "_build"),
        "--specpath", os.path.join(DIST, "_spec"),
        "--noconfirm",
        ENTRY,
    ] + (["--clean"] if clean else [])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="只打印命令，不执行")
    ap.add_argument("--check", action="store_true", help="只检查工具与入口是否齐全")
    ap.add_argument("--pyinstaller", default="", help="显式指定 PyInstaller 可执行文件")
    ap.add_argument("--no-clean", action="store_true", help="保留构建缓存（默认清理）")
    a = ap.parse_args()

    problems = []
    if not os.path.isfile(ENTRY):
        problems.append("找不到入口 " + ENTRY)
    pi = pyinstaller_path(a.pyinstaller)
    if pi is None:
        problems.append("没找到 PyInstaller。先装：python -m pip install pyinstaller")

    print("[brain] 根目录  " + ROOT)
    print("[brain] 入口    " + ENTRY)
    print("[brain] 产物    " + os.path.join(DIST, NAME + ".exe"))
    print("[brain] 打包器  " + (pi or "(未找到)"))
    if problems:
        for p in problems:
            print("[brain] 问题：" + p)
        return 1
    if a.check:
        print("[brain] 检查通过")
        return 0

    argv = args_of(pi, clean=not a.no_clean)
    print("[brain] 命令    " + " ".join('"' + x + '"' if " " in x else x for x in argv))
    if a.dry_run:
        print("[brain] --dry-run，未写任何文件")
        return 0

    os.makedirs(DIST, exist_ok=True)
    # 打包器在仓库内的 dist/brain 下工作，产物单一；--clean 会清掉旧缓存避免陈旧依赖混入。
    r = subprocess.run(argv, cwd=ROOT)
    if r.returncode != 0:
        print("[brain] 打包失败（退出码 " + str(r.returncode) + "）")
        return r.returncode
    exe = os.path.join(DIST, NAME + ".exe")
    if not os.path.isfile(exe):
        print("[brain] 打包器返回 0，但找不到产物 " + exe)
        return 1
    print("[brain] 完成：" + exe + "（" + str(os.path.getsize(exe)) + " 字节）")
    print("[brain] 下一步：python scripts/dev/pack_mod.py（把 exe 放进 ModAssets）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
