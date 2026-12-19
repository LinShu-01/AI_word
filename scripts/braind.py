"""braind —— 大脑常驻进程（游戏里的 C# 双手连的就是它）。

跑法（AI_word 根目录）：
    python scripts/braind.py                 # 默认 127.0.0.1:8799
    python scripts/braind.py --port 8810
    python scripts/braind.py --no-llm        # 只跑界面闭环，回复用占位句
Ctrl+C 退出。双手断线会自动重连，大脑不用重启。
"""
import argparse
import asyncio
import os
import signal
import sys

# 父进程（游戏）PID 的环境变量名 —— C# Launcher 下发。游戏退了自己退，
# 否则 Steam 把子进程当游戏本体跟踪、「正在停止」卡住，且孤儿占着端口让下次启动 bind 失败。
PARENT_ENV_VAR = "AI_WORD_PPID"
WATCHDOG_INTERVAL = 2.0

# 开发机（跑源码）才需要手动把仓库根塞进 sys.path。
# 自包含 exe（PyInstaller frozen）里包已经全部收进归档、__file__ 指向 %TEMP% 解压目录，
# 此时插入的是错误层级 —— 跳过（agent_loop 在 Nuitka 上踩过同名坑，两个判据都认）。
if not getattr(sys, "frozen", False) and "__compiled__" not in globals():
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from brain.actions import ActionRegistry          # noqa: E402
from brain.actions.runner import ActionRunner, install as runner_install     # noqa: E402
from brain.llm import ModelRegistry               # noqa: E402
from brain.storage import data_root               # noqa: E402
from brain.storage.mod_intel_store import ModIntelStore  # noqa: E402
from brain.tools import mod_intel_tools           # noqa: E402
from brain.transport.hub import BrainHub          # noqa: E402
from brain.transport.rpc.intel import bind_store as bind_intel_store  # noqa: E402
from brain.transport.ws import serve_brain        # noqa: E402
from brain.view import ViewSession                # noqa: E402
from hands.UI.ToolBox import ToolBoxPanel         # noqa: E402


def parent_alive(pid: int) -> bool:
    """父（游戏）进程还活着吗？**查不到一律当活着** —— 这个判据只决定「何时退」，
    判错方向必须保守：多跑一会儿无害，误杀会让 mod 莫名其妙掉线。"""
    if pid <= 0:
        return True                      # 0 = 手动跑（开发机 / 单测），不启用看门狗
    try:
        if os.name == "nt":
            import ctypes
            k32 = ctypes.windll.kernel32
            h = k32.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
            if not h:
                return False             # 句柄打不开 = 进程已不在
            try:
                code = ctypes.c_ulong()
                if not k32.GetExitCodeProcess(h, ctypes.byref(code)):
                    return True          # 查不出来 → 保守当活着
                return code.value == 259  # STILL_ACTIVE
            finally:
                k32.CloseHandle(h)
        os.kill(pid, 0)
        return True
    except Exception:
        return True


async def watch_parent(ppid: int, log):
    """每 2 秒查一次父进程；游戏退出就**硬退**。

    为什么不是 return 收尾（2026-12-14 真机，连犯两次）：return 只走到 `server.close()`
    + `await server.wait_closed()`；只要还有一个半死连接，这条 await 就能一直挂着——
    进程活着、8799 占着、**游戏目录里那个 exe 被锁着**。
    后果不只是投不进新包：下次开局 Launcher 见端口有人听就跳过，直接用旧包。
    所以这里直接 os._exit(0)：已经是"该死"的时刻，不能让收尾流程一票否决。
    """
    while True:
        await asyncio.sleep(WATCHDOG_INTERVAL)
        if not parent_alive(ppid):
            log("[braind] 父进程 " + str(ppid) + " 已退出，大脑自行关闭")
            try:
                sys.stdout.flush()
                sys.stderr.flush()
            except Exception:
                pass
            os._exit(0)


async def run(host: str, port: int, use_llm: bool = True):
    # 游戏拉起我们时 stdout 是**管道**不是控制台，两个后果都会让 braind.log 变成空的：
    # ① 默认块缓冲，攒够 4~8KB 才吐一次 → C# 侧一条都没得写；
    # ② 编码取系统 locale（简中 = GBK），而 C# 按 UTF-8 解码 → 有日志也是乱码。
    # 两者都在这里钉死，别靠环境变量（游戏拉起时没有 PYTHONUNBUFFERED）。
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
        except Exception:
            pass
    log = lambda *a: print("[%s]" % __import__("time").strftime("%H:%M:%S"), *a)
    # 模组情报装配（一次）：面板（rpc.intel）与只读工具（mod_intel_tools）共用同一份 store。
    # 两份实例各自懒加载同一份 json，开关 toggle 写进 A 的内存态后 B 不会再读盘 → 工具那侧永远停在旧开关。
    intel_store = ModIntelStore(log=log)
    mod_intel_tools.install(intel_store)
    bind_intel_store(intel_store)
    reg = ActionRegistry(log=log)
    models = ModelRegistry(log=log) if use_llm else None
    hub = BrainHub(log=log, models=models)
    # 功能盒：`action` 交给执行表（当前空表 —— 原生执行器在 C# 侧，仍未接；
    # 未接线的条目点了会得到可见回执，不静默）。
    # 内置新增动作在启动时写回用户清单一次——只在内存里补的话，玩家打开
    # actions.json 看不到新动作，会以为升级没生效。
    runner = runner_install(log=log)   # 装四个原生动作键：lundao/spar/invite/dual
    toolbox = ToolBoxPanel(reg, log=log, runner=runner)
    toolbox.flush_seeds()
    session = ViewSession(hub, log=log, toolbox=toolbox)
    server = await serve_brain(hub, host=host, port=port, session=session)
    log(f"[braind] 大脑已监听 {host}:{port}，用户数据根 {data_root()}")
    if models is not None:
        active = models.active()
        if not active:
            log("[braind] 模型清单是空的 → 回复会变成可见提示，去「模型管理」加一档")
        else:
            ok, why = models.ready(active)
            log(f"[braind] 当前模型：{active['label']} —— " + ("可用" if ok else why))
    else:
        log("[braind] --no-llm：回复走占位句，不碰上游")
    ppid = 0
    try:
        ppid = int(os.environ.get(PARENT_ENV_VAR) or 0)
    except ValueError:
        pass
    # 常驻：双手断线自己重连，大脑不用重启。父进程退出则主动收摊，
    # 免得留孤儿占着端口（下一次启动 bind 失败），也免得 Steam「正在停止」等我们。
    try:
        waits = [asyncio.ensure_future(asyncio.Event().wait())]
        if ppid > 0:
            log("[braind] 父进程看门狗已挂（PID " + str(ppid) + "）")
            waits.append(asyncio.ensure_future(watch_parent(ppid, log)))
        done, pending = await asyncio.wait(waits, return_when=asyncio.FIRST_COMPLETED)
        for t in pending:
            t.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
    finally:
        server.close()
        await server.wait_closed()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8799)
    ap.add_argument("--no-llm", action="store_true", help="回复走占位句，不碰上游")
    a = ap.parse_args()
    try:
        asyncio.run(run(a.host, a.port, use_llm=not a.no_llm))
    except KeyboardInterrupt:
        signal.default_int_handler and print("[braind] 已退出")
