"""一次性脚本：把用户 actions.json 里原生动作的 mode 从 message → action。

registry.reload 不覆盖已存在条目，所以用户文件里旧的 mode 会一直保留。
直接 patch 用户文件最快，比改 reload 逻辑再打 exe 快。
"""
import json, sys
from pathlib import Path

keys = {"lundao", "spar", "invite", "dual", "team"}
paths = [
    Path.home() / "AppData/Local/AI_word/actions.json",
]

for p in paths:
    if not p.exists():
        print(f"[skip] {p} 不存在")
        continue
    d = json.loads(p.read_text(encoding="utf-8"))
    changed = 0
    for a in d.get("actions", []):
        if a.get("key") in keys and a.get("mode") == "message":
            a["mode"] = "action"
            changed += 1
    if changed:
        p.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"[OK] {p}: {changed} 条 message → action")
    else:
        print(f"[skip] {p}: 已经是 action 了")
    for a in d.get("actions", []):
        print(f"  key={a.get('key')} mode={a.get('mode')}")
