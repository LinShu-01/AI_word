"""一次性测量：当前档位下的真实延迟分解（TTFT / 思考占比 / 生成速度）。

不改任何配置、不写任何文件；只发 1 次短请求，打印三段耗时。
用法：python .box-agent-scratch/measure_latency.py
"""
import json
import sys
import time
import urllib.request

sys.path.insert(0, r"E:\AI_word")

from brain.llm import ModelRegistry
from brain.llm.context import build_messages

USER_MSG = "近来可好？"
HISTORY = [{"role": "user", "text": USER_MSG}]


def main() -> None:
    models = ModelRegistry(log=lambda *a: None)
    entry = models.active()
    if entry is None:
        print("没有可用档位")
        return
    print(f"档位: {entry.get('label')} | model={entry.get('model')} | "
          f"thinking={entry.get('thinking')} effort={entry.get('thinking_effort')}")

    trace = {}
    msgs, dropped, stats = build_messages(entry, "李秋水", HISTORY, "李秋水",
                                          {"性别": "女", "境界": "元婴"}, trace)
    sys_chars = len(msgs[0]["content"])
    print(f"system 实发 {sys_chars} 字（{sys_chars // 2} 估 token），"
          f"预算 {stats['budget']} 字，对话 {stats['msgs']} 段")

    body = {"model": entry.get("model", ""), "messages": msgs,
            "stream": True, "max_tokens": 800}
    if entry.get("thinking"):
        body["reasoning_effort"] = entry.get("thinking_effort") or "medium"

    key = models.key_for(entry["id"])
    req = urllib.request.Request(
        entry["base_url"].rstrip("/") + "/chat/completions",
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + key},
        method="POST")

    t0 = time.monotonic()
    t_first_reason = t_first_content = None
    reason_chars = content_chars = 0
    with urllib.request.urlopen(req, timeout=180) as resp:
        for raw in resp:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            payload = line[5:].strip()
            if payload == "[DONE]":
                break
            try:
                data = json.loads(payload)
            except json.JSONDecodeError:
                continue
            for ch in data.get("choices") or []:
                delta = ch.get("delta") or {}
                rc = delta.get("reasoning_content") or ""
                cc = delta.get("content") or ""
                if rc:
                    reason_chars += len(rc)
                    t_first_reason = t_first_reason or time.monotonic() - t0
                if cc:
                    content_chars += len(cc)
                    t_first_content = t_first_content or time.monotonic() - t0
    total = time.monotonic() - t0

    tr = f"{t_first_reason:.2f}s" if t_first_reason else "（无思考输出）"
    tc = f"{t_first_content:.2f}s" if t_first_content else "未出正文"
    print("\n--- 实测 ---")
    print(f"首个思考 token : {tr}")
    print(f"首个正文 token : {tc}   ← 玩家从按回车到看见字")
    print(f"全部结束       : {total:.2f}s")
    print(f"思考 {reason_chars} 字 / 正文 {content_chars} 字")
    if t_first_content:
        gen = total - t_first_content
        if content_chars and gen > 0:
            print(f"正文生成速度   : {content_chars / gen:.1f} 字/秒")


if __name__ == "__main__":
    main()
