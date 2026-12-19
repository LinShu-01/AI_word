"""包内 exe 启动冒烟：起 exe → 连 WS → 读 boot/prompts/chat_dir → 退出。

只验证"打出来的包能跑、帧齐全"，不验真机 UI。
"""
import asyncio
import json
import subprocess
import sys

EXE = r"E:\AI_word\dist\brain\AIWordBrain.exe"
PORT = 8831


async def main() -> int:
    import websockets

    # 输出必须落文件：接 PIPE 而不读，日志写满 64KB 缓冲后子进程会阻塞到死
    logf = open(r"E:\AI_word\.box-agent-scratch\smoke_exe.log", "w",
                encoding="utf-8", errors="replace")
    proc = subprocess.Popen([EXE, "--port", str(PORT)],
                            stdout=logf, stderr=subprocess.STDOUT, text=True)
    try:
        # 等端口起来（onefile 解压要几秒）
        deadline = asyncio.get_running_loop().time() + 60
        ws = None
        while asyncio.get_running_loop().time() < deadline:
            try:
                ws = await websockets.connect(f"ws://127.0.0.1:{PORT}")
                break
            except Exception:
                await asyncio.sleep(1)
        if ws is None:
            print("连不上：exe 没起来")
            return 1

        seen = []
        try:
            while len(seen) < 3:
                raw = await asyncio.wait_for(ws.recv(), timeout=20)
                f = json.loads(raw)
                seen.append(f.get("event"))
                if f.get("event") == "boot":
                    print("boot 动作数:", len(f.get("actions") or []),
                          "| 模型档:", len(f.get("models") or []),
                          "| 当前:", f.get("active"))
            print("帧序列:", seen)
        finally:
            await ws.close()

        # 发一句，验证新 client 真能出话（关思考后应该 1~2 秒）
        import time
        t0 = time.monotonic()
        async with websockets.connect(f"ws://127.0.0.1:{PORT}") as ws2:
            await ws2.recv()      # boot
            await ws2.send(json.dumps({
                "type": "event", "event": "player_message",
                "npc_id": "李秋水", "text": "近来可好？"}))
            first = None
            while True:
                raw = await asyncio.wait_for(ws2.recv(), timeout=90)
                f = json.loads(raw)
                if f.get("event") == "npc_append" and first is None:
                    first = time.monotonic() - t0
                if f.get("event") == "npc_reply":
                    print(f"首字 {first:.2f}s | 回复 {len(f.get('text') or '')} 字")
                    print("内容:", (f.get("text") or "")[:60])
                    break
        return 0
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
        # onefile 会留子进程，按 PID 树清
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                       capture_output=True)
        logf.close()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
