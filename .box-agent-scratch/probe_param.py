"""探测：各档上游是否接受 enable_thinking:false（未知字段会不会 400）。

只发极短请求（max_tokens=1），不写任何文件。
"""
import json
import sys
import urllib.error
import urllib.request

sys.path.insert(0, r"E:\AI_word")

from brain.llm import ModelRegistry


def probe(entry, key, extra, label):
    body = {"model": entry.get("model", ""),
            "messages": [{"role": "user", "content": "嗯"}],
            "max_tokens": 1, "stream": False}
    body.update(extra)
    req = urllib.request.Request(
        entry["base_url"].rstrip("/") + "/chat/completions",
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + key},
        method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            r.read()
        return f"{label:<28} 接受 (200)"
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = e.read().decode("utf-8", "replace")[:160]
        except Exception:
            pass
        return f"{label:<28} HTTP {e.code}  {detail}"
    except Exception as e:
        return f"{label:<28} {type(e).__name__}: {str(e)[:80]}"


def main():
    models = ModelRegistry(log=lambda *a: None)
    for m in models.entries():
        if not models.ready(m)[0]:
            print(f"{m['label']:<28} 跳过（{models.ready(m)[1]}）")
            continue
        key = models.key_for(m["id"])
        print(probe(m, key, {"enable_thinking": False}, m["label"] + " +enable_thinking"))
        print(probe(m, key, {}, m["label"] + " 基线"))


if __name__ == "__main__":
    main()
