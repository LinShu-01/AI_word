"""pack_mod —— 一条命令产出官方模组包（放进游戏 ModExportData 就能被认）。

跑法（AI_word 根目录）：
    python scripts/dev/pack_mod.py                     # 构建 + 打包 + 投放
    python scripts/dev/pack_mod.py --no-build          # 只投放已有产物
    python scripts/dev/pack_mod.py --dry-run           # 只看会做什么

包形状（照游戏自带模板例子与旧工程实测）：
    ModExportData/Mod_<ID>/
        ModExportData.cache      ← 游戏认 MOD 的唯一依据，只能由官方模组编辑器导出
        ModCode/dll/<DLL>        ← 代码模组
        ModAssets/说明.txt       ← 随包导出的说明

⚠ 三件不能忘的：
  1. 没有 ModExportData.cache，目录再完整也不会出现在「本地模组」里。
     本机自测时脚本会借官方模板例子那份（406 字节）——列表里显示名会是「修改游戏UI」，
     且**不能上传创意工坊**；正式发布要走模组编辑器重新导出。
  2. 官方桥反射的入口是「{文件夹后缀} = {DLL 名} = {命名空间} = {程序集名}」四者同名。
     实测：ModExportData 下能加载的包（Mod_Jgmg5L/MOD_Jgmg5L.dll、Mod_TgS7k2/MOD_TgS7k2.dll）
     四个名字全一致；任何一处不一致的症状都是「列表里有、勾上也毫无反应」，且**日志零行**
     ——连异常都没有，反射找不到入口就是静默。所以脚本按 --shell-ns 同时定 DLL 名和
     AssemblyName，文件夹名取它的后缀。改 --shell-ns 要同步改 csharp/app/OfficialShell.cs。
  3. 官方桥在 `ModMgr.LoadAllMod()`（主界面）就反射 `{modNamespace}.ModMain.Init()`，
     回主界面调 `Destroy` 再重新 `Init` —— 不用先进存档（12-12 实机：主界面就有 `[mod] 通道启动`）。
     所以启动路径必须可重入。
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
BIN = os.path.join(ROOT, "csharp", "bin", "Release")
# Mods/ 那条通道（deploy.py）的产物名，和包产物同名目录共存，不算"多余 DLL"
MELON_PRODUCT = "AIWordBridge.dll"
DIST = os.path.join(ROOT, "dist")
# 随包大脑（pack_brain.py 的产物）。ModAssets 是官方编辑器逐字节带走的槽位，
# exe 放这里 = 玩家订阅工坊包后零安装；绝不放进 ModCode/dll（那里只能有一个 DLL）。
BRAIN_EXE = os.path.join(DIST, "brain", "AIWordBrain.exe")
GAME_ROOT = os.environ.get("GGBH_GAME_ROOT", r"E:\SteamLibrary\steamapps\common\鬼谷八荒")
# 清单只能来自模组编辑器的导出：ModProject_<ID>/debug/Mod_<ID>/ModExportData.cache。
# 别再借官方模板例子那份 —— 里面的 excelMID 是模组的唯一身份，两个包共用一个 MID
# 时游戏只认其中一个，另一个连被扫描的资格都没有（12-12 实机：Mod_BCtMGR 全程零日志）。
def find_exported_cache(asm):
    r"""取最新一次编辑器导出的清单；没导出过就返回 None，让调用方说人话。

    导出落在「模组编辑器」设的工作根目录下，形状是 `ModExportData_<时间戳>/Mod_<ID>/`，
    不是工程目录里的 debug —— 12-12 实测（工作根目录 E:\AI_word）。
    """
    import glob
    hits = []
    for pat in (f"ModExportData_*/{asm}/ModExportData.cache",
                "ModExportData_*/Mod_*/ModExportData.cache",
                f"ModProject_*/debug/{asm}/ModExportData.cache",
                "ModProject_*/debug/Mod_*/ModExportData.cache"):
        for p in glob.glob(os.path.join(ROOT, pat)):
            hits.append(p)
    if not hits:
        return None
    return max(hits, key=os.path.getmtime)


def md5(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


# 用户的模型清单和密钥只属于开发机（%LOCALAPPDATA%\AI_word），绝不进工坊包。
# 大脑运行时从玩家自己机器的用户数据根读配置——包里带一份等于把作者的配置发给所有人。
SECRET_NAMES = {"models.json", "model_keys.json"}


def audit_no_user_config(stage):
    """投放前最后一道护栏：包里出现用户配置/密钥就拒绝（失败可见，不静默放过）。

    判据两条：① 文件名黑名单（models.json / model_keys.json / 任何 .json / .bak）；
    ② 随包的可读文件里出现 `sk-` 明文密钥特征。正常包只有 dll / exe / 说明.txt / cache，
    全都不该命中——真密钥只在玩家自己的 %LOCALAPPDATA%\\AI_word 里。
    """
    problems = []
    for root, _dirs, files in os.walk(stage):
        for fn in files:
            low = fn.lower()
            if low in SECRET_NAMES or low.endswith((".json", ".bak")):
                problems.append("用户配置文件 " + os.path.join(root, fn))
    for fn in ("AIWordBrain.exe", "说明.txt"):
        p = os.path.join(stage, "ModAssets", fn)
        if os.path.isfile(p):
            with open(p, "rb") as f:
                if b"sk-" in f.read():
                    problems.append("明文密钥特征 sk- 出现在 " + p)
    if problems:
        raise RuntimeError("包里出现用户配置/密钥，拒绝投放：\n  " + "\n  ".join(problems))


def game_running():
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq guigubahuang.exe"],
                             capture_output=True, text=True, errors="ignore").stdout
    except OSError:
        return False
    return "guigubahuang.exe" in out.lower()


def build(asm):
    # AssemblyName 必须等于壳命名空间，否则官方桥反射不到 ModMain（静默，零日志）
    print(f"[pack] dotnet build（Release，AssemblyName={asm}）…")
    return subprocess.run(["dotnet", "build", PROJ, "-c", "Release", "--nologo", "-v", "q",
                           f"-p:AssemblyName={asm}"], cwd=ROOT).returncode == 0


def readme(mod_id, shell_ns, dst):
    return f"""AI_word 双手（Mod_{mod_id}）
=================================

这颗 DLL 只做两件事：把玩家输入编成帧发给大脑、把大脑下发的可视块画出来。
"这条消息是什么类型"的判断全在 Python 侧，所以加一种消息不用换 DLL。

装好之后（玩家零安装）
1. 主界面「模组」→「本地模组」→「导入模组数据」→ 选中本包那一层目录 → 等「已导入」。
2. 完全退出游戏重开，主界面就能按你设的热键（默认 F7、实际以 config.json 为准；官方桥在加载模组时就建面板，不必先进存档）。
   回主界面会 Destroy 再 Init，面板会重建一次，这是正常的。
3. 游戏会自动从本包 ModAssets/AIWordBrain.exe 拉起大脑，不用装 Python、不用配路径。
   若杀软拦截，请把 AIWordBrain.exe 加白名单；连不上时面板会写明原因，日志在
   游戏根 UserData/AIWord/braind.log。

配置：游戏根目录 UserData/AIWord/config.json（首次启动自动写出）
      host/port 一般不用改；hotkey 是 Unity KeyCode 名。
      braind / brain_python 只在自己跑源码时才填，正常留空。

自测清单说明
- 本包的 ModExportData.cache 借自游戏自带模板例子，modNamespace = {shell_ns}，
  所以 DLL 里带了 {shell_ns}.ModMain 一层转发壳。列表里显示的名字会是「修改游戏UI」。
- 正式发布请用模组编辑器重新导出清单（会把显示名/ID 换成你自己的），
  并把 --shell-ns 改成新清单里的命名空间，同时改 csharp/app/OfficialShell.cs。
- 产物目录：{dst}
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mod-id", default=None,
                    help="包目录名 Mod_<ID>；默认取 --shell-ns 去掉 MOD_ 前缀（四个名字必须同名）")
    ap.add_argument("--shell-ns", default="MOD_DngScv",
                    help="转发壳命名空间，同时用作 DLL 名与 AssemblyName（编辑器分配的那串）")
    ap.add_argument("--cache", default=None, help="指定 ModExportData.cache（默认取编辑器最新一次导出）")
    ap.add_argument("--no-build", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--remove-melon-copy", action="store_true",
                    help="顺手删掉 Mods/AIWordBridge.dll（两条通道同时加载会画出两个面板）")
    a = ap.parse_args()

    asm = a.shell_ns
    mod_id = a.mod_id or (asm[4:] if asm.upper().startswith("MOD_") else asm)
    product = os.path.join(BIN, asm + ".dll")

    if not a.no_build and not build(asm):
        print("[pack] 构建失败，未改动游戏目录")
        return 1
    if not os.path.exists(product):
        print(f"[pack] 找不到产物 {product}")
        return 1

    extra = [f for f in os.listdir(BIN)
             if f.lower().endswith(".dll") and f != os.path.basename(product)
             and f != MELON_PRODUCT]
    if extra:
        print(f"[pack] ⚠ 产物目录里还有别的 DLL：{extra} —— 官方桥要求 Release 只有一个 DLL，多余 DLL 会让 MOD 失效")
        return 1

    stage = os.path.join(DIST, f"Mod_{mod_id}")
    target = os.path.join(GAME_ROOT, "ModExportData", f"Mod_{mod_id}")
    print(f"[pack] 暂存 {stage}\n[pack] 投放 {target}")
    if a.dry_run:
        print("[pack] --dry-run，未写任何文件")
        return 0

    if game_running():
        print("[pack] 游戏正在运行 —— 先完全退出游戏再打包投放")
        return 1

    # P-03 双通道同源（12-14）：本机游戏实际只加载 Mods/ 那份（MelonLoader），
    # 官方包那份在启动日志里被 Duplicate 拒载、根本没在跑。
    # "只更新官方包、Mods 留旧版"正是真机"改了没生效"的根因（12-14 踩过两次）。
    # 解法：不管走哪条脚本，都把两份 DLL 更新成同一次源码的产物（同源），漂移从机制上消除。
    melon_copy = os.path.join(GAME_ROOT, "Mods", "AIWordBridge.dll")
    if a.remove_melon_copy:
        # 显式选了"只走官方包"：清掉 Melon 副本，这属于发布场景的主动选择，不同步。
        if os.path.exists(melon_copy):
            os.remove(melon_copy)
            print(f"[pack] 已移除 {melon_copy}（显式选择：只走官方包这一条）")
        sync_melon = False
    else:
        # 默认同源同步：跑完 pack_mod，Mods 那份也更新到本次源码，两条脚本行为一致。
        sync_melon = True

    os.makedirs(os.path.join(stage, "ModCode", "dll"), exist_ok=True)
    os.makedirs(os.path.join(stage, "ModAssets"), exist_ok=True)
    staged_dll = os.path.join(stage, "ModCode", "dll", asm + ".dll")
    shutil.copy2(product, staged_dll)
    with open(os.path.join(stage, "ModAssets", "说明.txt"), "w", encoding="utf-8-sig") as f:
        f.write(readme(mod_id, a.shell_ns, target))

    # 随包大脑：先打 pack_brain.py 才有。缺它不算构建失败——保留"只发 DLL"的老用法，
    # 但说明里要点名，别让玩家拿到一个永远连不上的包。
    staged_exe = os.path.join(stage, "ModAssets", "AIWordBrain.exe")
    if os.path.isfile(BRAIN_EXE):
        shutil.copy2(BRAIN_EXE, staged_exe)
        print(f"[pack] 随包大脑 {BRAIN_EXE} → {staged_exe}")
    else:
        print("[pack] ⚠ 没找到 " + BRAIN_EXE + " —— 这个包不带大脑，装上会一直连不上")
        print("       先跑 python scripts/dev/pack_brain.py")

    # 最后一道护栏：包里混进用户配置/密钥就停下，绝不投到游戏目录、更不进工坊包
    audit_no_user_config(stage)

    cache = os.path.join(stage, "ModExportData.cache")
    if not os.path.exists(cache):
        src = a.cache or find_exported_cache(asm)
        if not src or not os.path.exists(src):
            print("[pack] 没有可用清单。这份包还没有属于自己身份的 ModExportData.cache。")
            print("       去游戏「模组编辑器」→ 选中本项目 →「导出模组」，产物在")
            print(f"       {os.path.join(ROOT, 'ModProject_<ID>', 'debug', asm, 'ModExportData.cache')}")
            print("       或者用 --cache 指给我。借来的模板清单不能用了：MID 会和别的包撞车。")
            return 1
        shutil.copy2(src, cache)
        print(f"[pack] 清单来自 {src}")
    else:
        print("[pack] 沿用已有清单（不覆盖）")

    # 投放：清单只在目标缺它时才补，绝不覆盖编辑器导出的那份
    os.makedirs(os.path.join(target, "ModCode", "dll"), exist_ok=True)
    os.makedirs(os.path.join(target, "ModAssets"), exist_ok=True)
    live_dll = os.path.join(target, "ModCode", "dll", asm + ".dll")
    shutil.copy2(staged_dll, live_dll)
    # 旧命名留下的那份会让官方桥挑错 DLL，删干净
    for stale in os.listdir(os.path.join(target, "ModCode", "dll")):
        if stale.endswith(".dll") and stale != asm + ".dll":
            os.remove(os.path.join(target, "ModCode", "dll", stale))
            print(f"[pack] 清掉旧名 DLL：{stale}")
    for name in ("ModAssets",):
        for fn in os.listdir(os.path.join(stage, name)):
            shutil.copy2(os.path.join(stage, name, fn), os.path.join(target, name, fn))
    live_exe = os.path.join(target, "ModAssets", "AIWordBrain.exe")
    if os.path.isfile(live_exe):
        print("[pack] 游戏目录的大脑 md5 " + md5(live_exe))
    live = os.path.join(target, "ModExportData.cache")
    if os.path.exists(live):
        print("[pack] 目标已有清单，保留不动")
    else:
        shutil.copy2(cache, live)

    stamp = time.strftime("%H:%M:%S")
    print(f"[pack] DLL md5 {md5(live_dll)}（{stamp}）")
    print(f"[pack] 清单 md5 {md5(live)}")
    print(f"[pack] 四个名字已对齐：目录 Mod_{mod_id} / 文件 {asm}.dll / 命名空间 {asm} / AssemblyName {asm}")

    # 同源副本：用 AIWordBridge 名再构建一次，投到 Mods/（本机真正在跑的那条通道）。
    # 两次构建读的是同一份源码 ⇒ 两份 DLL 逻辑恒等，不会再各改各的（P-03）。
    if sync_melon and not a.no_build:
        melon_product = os.path.join(BIN, MELON_PRODUCT)
        if build("AIWordBridge") and os.path.isfile(melon_product):
            if os.path.isdir(os.path.dirname(melon_copy)):
                old_melon = md5(melon_copy) if os.path.exists(melon_copy) else "(无旧版)"
                shutil.copy2(melon_product, melon_copy)
                os.utime(melon_copy, (time.time(), time.time()))
                print(f"[pack] 同源副本（Mods/，本机加载的）：{melon_product}\n"
                      f"             -> {melon_copy}")
                print(f"[pack] Melon 副本 md5 旧 {old_melon}\n                  新 {md5(melon_copy)}")
            else:
                print(f"[pack] ⚠ 没有 {os.path.dirname(melon_copy)}，跳过同源副本（这台机器不是 MelonLoader 装法）")
        else:
            print("[pack] ⚠ AIWordBridge 变体构建失败，Mods/ 那份没更新 —— 请跑 deploy.py 补齐，别让两处漂移")
    elif sync_melon and a.no_build:
        print("[pack] --no-build：未重建 Melon 副本，Mods/ 那份可能落后（要同源就别加 --no-build）")

    print("[pack] 完成。「模组」→「本地模组」→「导入模组数据」→ 选 " + stage + " → 看到「已导入」")
    print("[pack]       → 完全重启游戏 → 主界面按你设的热键（默认 F7、实际以 config 为准；官方桥在 LoadAllMod 就建面板，不必进存档）")
    print("[pack] 两条通道现已同源；本机游戏实际加载 Mods/ 那份，官方包那份供发布/导入用。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
