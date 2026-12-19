"""对比测量：同一套 system/对话下，几种思考配置的真实首字延迟。

只发短请求、不写配置。用法：python .box-agent-scratch/measure_thinking.py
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

# (名字, 附加到请求体的字段)
VARIANTS = [
    ("现状 thinking=medium", {"reasoning_effort": "medium"}),
    ("thinking=low", {"reasoning_effort": "low"}),
    ("不传 reasoning_effort", {}),
    ("enable_thinking=false", {"enable_thinking": False}),
    ("chat_template 关思考", {"chat_template_kwargs": {"enable_thinking": False}}),
]


def measure(entry, msgs, key, extra):
    body = {"model": entry.get("model", ""), "messages": msgs,
            "stream": True, "max_tokens": 800}
    body.update(extra)
    req = urllib.request.Request(
        entry["base_url"].rstrip("/") + "/chat/completions",
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + key},
        method="POST")
    t0 = time.monotonic()
    t_content = None
    reason = content = 0
    err = ""
    try:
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
                if isinstance(data.get("error"), dict):
                    err = str(data["error"].get("message"))[:80]
                    continue
                for ch in data.get("choices") or []:
                    d = ch.get("delta") or {}
                    rc = d.get("reasoning_content") or ""
                    cc = d.get("content") or ""
                    reason += len(rc)
                    if cc and t_content is None:
                        t_content = time.monotonic() - t0
                    content += len(cc)
    except Exception as e:
        err = f"{type(e).__name__}: {e}"[:100]
    total = time.monotonic() - t0
    return t_content, total, reason, content, err


def main() -> None:
    models = ModelRegistry(log=lambda *a: None)
    entry = models.active()
    key = models.key_for(entry["id"])
    msgs, _, _ = build_messages(entry, "李秋水", HISTORY, "李秋水",
                                {"性别": "女", "境界": "元婴"}, {})
    print(f"档位 {entry.get('label')} / {entry.get('model')} / system {len(msgs[0]['content'])} 字\n")
    print(f"{'配置':<26}{'首字':>9}{'总时':>9}{'思考':>8}{'正文':>7}  备注")
    print("-" * 78)
    for name, extra in VARIANTS:
        tc, total, reason, content, err = measure(entry, msgs, key, extra)
        first = f"{tc:.2f}s" if tc is not None else "—"
        print(f"{name:<26}{first:>9}{total:>8.2f}s{reason:>8}{content:>7}  {err}")
        time.sleep(1)


if __name__ == "__main__":
    main()
