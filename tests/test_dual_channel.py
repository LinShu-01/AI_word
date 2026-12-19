"""双通道同源契约（P-03，12-14）—— 防"改了 C# 只更新一处，真机加载旧 DLL"。

真机铁证：本机游戏只加载 Mods/AIWordBridge.dll（MelonLoader 通道），
官方包那份在启动日志里被 Duplicate 拒载、根本没在跑。
所以"只更新官方包、Mods 留旧版"= 玩家/test 以为改了其实没生效（12-14 踩过两次）。

两条部署脚本都必须把两份 DLL 更新成同一次源码的产物（同源）：
  - deploy.py（本机自测入口）：构建两个 AssemblyName 变体，投 Mods/ + 官方包两处；
  - pack_mod.py（出包入口）：投官方包后，也用 AIWordBridge 名重建同源副本投 Mods/
    （--remove-melon-copy 是发布场景的显式例外，主动只留官方包）。

这些是字面断言，只能防"改漏了"，不证明真机 md5 到位（那要靠投放回执实跑）。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEPLOY = (ROOT / "scripts" / "dev" / "deploy.py").read_text(encoding="utf-8")
PACK = (ROOT / "scripts" / "dev" / "pack_mod.py").read_text(encoding="utf-8")


def test_deploy_builds_both_variants():
    """deploy 必须构建两个 AssemblyName 变体，不能只投 Mods 那份。"""
    assert "def build(asm=None, out_dir=None)" in DEPLOY, "build 要能指定 AssemblyName 和独立输出目录"
    assert 'cmd.append(f"-p:AssemblyName={asm}")' in DEPLOY, "官方包变体靠 -p:AssemblyName 构建"
    assert "build(OFFICIAL_ASM, official_out)" in DEPLOY, "主流程必须真的调官方包变体构建"
    assert 'OFFICIAL_ASM = "MOD_DngScv"' in DEPLOY, "官方包名要和 pack_mod 的 --shell-ns 默认值一致"


def test_deploy_uses_separate_output_dirs():
    """两变体必须建到不同目录：共用 bin/Release 会被 -p:AssemblyName 互相清掉产物。"""
    assert 'OFFICIAL_PRODUCT = os.path.join(ROOT, "csharp", "bin", "DeployOfficial"' in DEPLOY, \
        "官方包变体要建到独立 DeployOfficial 目录"
    assert 'cmd.append(f"-p:OutputPath={out_dir}")' in DEPLOY, "build 要把产物导到独立目录"


def test_deploy_writes_both_targets():
    """两份产物都要 copy 到各自位置，缺一处就漂移。"""
    assert "shutil.copy2(PRODUCT, TARGET)" in DEPLOY, "Mods/ 那份要投"
    assert "shutil.copy2(OFFICIAL_PRODUCT, OFFICIAL_TARGET)" in DEPLOY, "官方包那份也要投"
    assert '"ModExportData", OFFICIAL_ASM' in DEPLOY, "官方包目标路径要对准 ModExportData/Mod_<ID>"


def test_deploy_aborts_on_variant_build_failure():
    """任一变体构建失败就停手，绝不让两处版本不一致。"""
    assert "官方包变体构建失败" in DEPLOY, "构建失败要有可见报错"
    pos_msg = DEPLOY.index("官方包变体构建失败")
    pos_copy = DEPLOY.index("shutil.copy2(OFFICIAL_PRODUCT, OFFICIAL_TARGET)")
    assert pos_msg < pos_copy, "必须先确认构建成功，再投放官方包副本"


def test_pack_mod_syncs_melon_copy_by_default():
    """pack_mod 投官方包后也要把 Mods/ 那份更新为同源，除非显式 --remove-melon-copy。"""
    assert "sync_melon = True" in PACK, "默认要开启同源同步"
    assert 'build("AIWordBridge")' in PACK, "同源副本用 AIWordBridge 名重建"
    assert "shutil.copy2(melon_product, melon_copy)" in PACK, "同源副本要真的投到 Mods/"
    assert "--remove-melon-copy" in PACK, "发布场景要保留显式只留官方包的例外"


def test_pack_mod_sync_uses_same_source():
    """两次构建必须读同一份工程，否侧只是"名字不同"而非"同源"。"""
    # 两处 build 都指向同一个 PROJ，没有第二套工程路径。
    assert PACK.count("build(") >= 2, "官方包 + Melon 副本各构建一次"
    assert 'ap.add_argument("--no-build"' in PACK
    assert "未重建 Melon 副本" in PACK, "--no-build 不同步时要说清，别静默留旧版"


def test_no_build_paths_are_loud():
    """跳过构建的分支都不许静默——漂移都是静默造成的。"""
    # deploy 的 --no-build 不重建，但对两个产物都做存在性检查：缺任一变体就报错，不会只投一半。
    assert "找不到官方包产物" in DEPLOY, "deploy --no-build 要检查官方包变体存在，别静默只投 Mods"
    assert "别让两处漂移" in PACK, "pack_mod 构建失败要提示漂移风险"
    assert "可能落后" in PACK, "pack_mod --no-build 不同步 Melon 副本时要说清可能落后"
