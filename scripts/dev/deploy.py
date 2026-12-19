"""deploy —— 构建双手 DLL 并放进游戏 Mods/。

跑法（AI_word 根目录）：
    python scripts/dev/deploy.py                # 构建 + 拷贝
    python scripts/dev/deploy.py --no-build     # 只拷已有产物

游戏在跑时**拒绝部署**：文件被占用时拷贝会半路失败，留下的现场比不部署更糟。
判据就两条：退出码 + md5。生效与否要靠进游戏看一眼（见 AGENTS.md 的部署纪律）。
"""
from __future__ import annotations
import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PROJ = os.path.join(ROOT, "csharp", "AIWord.csproj")
# 两个变体各建到**各自的输出目录**：曾共用 bin/Release，第二次 -p:AssemblyName 构建
# 会把第一次的产物清掉（实测 18:4x deploy 报 FileNotFoundError、两份 DLL 都没投出去）。
GAME_ROOT = os.environ.get("GGBH_GAME_ROOT", r"E:\SteamLibrary\steamapps\common\鬼谷八荒")
TARGET = os.path.join(GAME_ROOT, "Mods", "AIWordBridge.dll")

# ---- 双通道同源（P-03，12-14）----
# 真机反复证明：本机游戏只加载 Mods/ 那份（MelonLoader 通道），官方包那份被 Duplicate 拒载。
# 但"改了 C# 只更新一处"会让两份漂移：下次有人从官方包那条上线，就跑的是旧逻辑
# （12-14 已踩两次：「测试没变」= 游戏加载的是 12:16 旧 DLL）。
# 所以这里一次构建两个 AssemblyName 变体、投到各自位置，保证两份永远来自同一次源码。
# 官方包的 shell-ns/目录名与 pack_mod.py 的 --shell-ns 默认值一致；改那边要同步这里。
OFFICIAL_ASM = "MOD_DngScv"
PRODUCT = os.path.join(ROOT, "csharp", "bin", "Release", "AIWordBridge.dll")
OFFICIAL_PRODUCT = os.path.join(ROOT, "csharp", "bin", "DeployOfficial", OFFICIAL_ASM + ".dll")
OFFICIAL_TARGET = os.path.join(GAME_ROOT, "ModExportData", OFFICIAL_ASM,
                               "ModCode", "dll", OFFICIAL_ASM + ".dll")

# ---- 悬浮球四款贴图（12-16）----
# C# 侧 OrbSkin 从游戏根 UserData/AIWord/orbs/ 读盘（仿头像缓存，真机验证过的 LoadImage 路）。
# 源码图在 assets/orbs/，这里同 DLL 一起投——漏投的话球会露纯色兜底，功能不丢但看不到新样式。
ORB_SRC_DIR = os.path.join(ROOT, "assets", "orbs")
ORB_DST_DIR = os.path.join(GAME_ROOT, "UserData", "AIWord", "orbs")
ORB_FILES = ("jade.png", "taiji.png", "bamboo.png", "fu.png")


def md5(path: str) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def game_running() -> bool:
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq guigubahuang.exe"],
                             capture_output=True, text=True, errors="ignore").stdout
    except OSError:
        return False
    return "guigubahuang.exe" in out.lower()


def build(asm=None, out_dir=None) -> bool:
    """构建 DLL。asm 为空=默认 AIWordBridge（Mods 通道）；给了就用指定 AssemblyName。
    out_dir 给定时放到独立目录——两个变体**必须分目录**，共用 bin/Release 会互相清产物。"""
    label = asm or "AIWordBridge"
    print(f"[deploy] dotnet build（Release, AssemblyName={label}）…")
    cmd = ["dotnet", "build", PROJ, "-c", "Release", "--nologo", "-v", "q"]
    if asm:
        cmd.append(f"-p:AssemblyName={asm}")
    if out_dir:
        cmd.append(f"-p:OutputPath={out_dir}")
    return subprocess.run(cmd, cwd=ROOT).returncode == 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-build", action="store_true", help="跳过构建，只拷贝现有产物")
    a = ap.parse_args()

    if not a.no_build and not build():
        print("[deploy] 构建失败，未改动游戏目录")
        return 1
    if not os.path.exists(PRODUCT):
        print(f"[deploy] 找不到产物 {PRODUCT}（先构建）")
        return 1
    # 官方包那份同源构建：失败就停下，绝不让两处版本不一致（漂移正是"改了没生效"的根因）。
    official_out = os.path.dirname(OFFICIAL_PRODUCT)
    if not a.no_build and not build(OFFICIAL_ASM, official_out):
        print("[deploy] 官方包变体构建失败，未改动游戏目录（避免两处 DLL 漂移）")
        return 1
    if not os.path.exists(OFFICIAL_PRODUCT):
        print(f"[deploy] 找不到官方包产物 {OFFICIAL_PRODUCT}（先构建）")
        return 1

    if game_running():
        print("[deploy] 游戏正在运行，DLL 会被占用 —— 先关游戏再部署")
        return 1

    mods = os.path.dirname(TARGET)
    if not os.path.isdir(mods):
        print(f"[deploy] 游戏里没有 {mods}，这台机器的 MelonLoader 装法不对")
        return 1

    # 两份 DLL 都从同一次源码构建：Mods/ 是本机真正在跑的，官方包那份供发布通道用。
    old = md5(TARGET) if os.path.exists(TARGET) else "(无旧版)"
    shutil.copy2(PRODUCT, TARGET)
    os.utime(TARGET, (time.time(), time.time()))
    print(f"[deploy] {PRODUCT}\n      -> {TARGET}")
    print(f"[deploy] md5 旧 {old}\n           新 {md5(TARGET)}")

    old_off = md5(OFFICIAL_TARGET) if os.path.exists(OFFICIAL_TARGET) else "(无旧版)"
    os.makedirs(os.path.dirname(OFFICIAL_TARGET), exist_ok=True)
    shutil.copy2(OFFICIAL_PRODUCT, OFFICIAL_TARGET)
    print(f"[deploy] 官方包同源副本 {OFFICIAL_PRODUCT}\n             -> {OFFICIAL_TARGET}")
    print(f"[deploy] 官方包 md5 旧 {old_off}\n              新 {md5(OFFICIAL_TARGET)}")
    print("[deploy] 注意：本机游戏只加载 Mods/ 那份；官方包那份供「本地模组」通道/发布用，")
    print("           两份现来自同一次源码，不会再各改各的（P-03）。")

    # 悬浮球四款贴图：漏投就露纯色兜底球，所以缺文件要显式报错，不静默略过。
    if not os.path.isdir(ORB_SRC_DIR):
        print(f"[deploy] ⚠ 找不到贴图源目录 {ORB_SRC_DIR}（球会露纯色兜底）")
    else:
        os.makedirs(ORB_DST_DIR, exist_ok=True)
        for fn in ORB_FILES:
            src = os.path.join(ORB_SRC_DIR, fn)
            if not os.path.exists(src):
                print(f"[deploy] ⚠ 缺贴图 {src}（对应样式会露纯色兜底）")
                continue
            shutil.copy2(src, os.path.join(ORB_DST_DIR, fn))
            print(f"[deploy] 贴图 {fn} -> {ORB_DST_DIR}  md5={md5(src)}")

    print("[deploy] 完成。进游戏前记得先把大脑跑起来：python scripts/braind.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
