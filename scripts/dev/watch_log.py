"""watch_log —— 把双手 MOD 的真机日志捞出来看。

**为什么需要它**：我们用自己的 Debug.Log，那些行进的是**游戏的 Player.log**，
不是 MelonLoader 的 Latest.log（那边只有别的 MOD）。看错文件会把"跑得好"读成"没生效"。

跑法（AI_word 根目录）：
    python scripts/dev/watch_log.py                 # 打现有的匹配行（带来源文件）
    python scripts/dev/watch_log.py -p "\\[wheel\\]|\\[gate\\]"   # 换个过滤
    python scripts/dev/watch_log.py --follow 90     # 跟 90 秒，只打新出现的行
"""
from __future__ import annotations

import argparse
import os
import re
import sys
import time

GAME_ROOT = os.environ.get("GGBH_GAME_ROOT", r"E:\SteamLibrary\steamapps\common\鬼谷八荒")
PAT = re.compile(r"\[mod\]|\[ui\]|\[gate\]|\[wheel\]|\[npc\]|\[config\]|\[brain\]|\[prompt\]"
                 r"|DngScv|八荒AI|传音")


def sources() -> list:
    out = []
    low = os.path.join(os.environ.get("USERPROFILE", ""), "AppData", "LocalLow",
                       "guigugame", "guigubahuang")
    for p in (os.path.join(low, "Player.log"), os.path.join(low, "output_log.txt"),
              os.path.join(GAME_ROOT, "MelonLoader", "Latest.log")):
        if p and os.path.exists(p):
            out.append(p)
    return out


def matched(path: str, pat) -> list:
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            return [(i + 1, ln.rstrip()) for i, ln in enumerate(f) if pat.search(ln)]
    except OSError as e:
        return [(0, f"读不到：{e.strerror}")]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("-p", "--pattern", default="", help="自定义过滤（默认认我们的标签）")
    ap.add_argument("--follow", type=int, default=0, metavar="秒", help="跟这段时间，只打新行")
    a = ap.parse_args()
    pat = re.compile(a.pattern) if a.pattern else PAT

    files = sources()
    if not files:
        print("[watch] 一个日志文件都没找到。Player.log 在 "
              "%USERPROFILE%/AppData/LocalLow/<厂商>/<游戏>/，Latest.log 在游戏根 MelonLoader/。")
        return 1
    marks = {}
    for p in files:
        print(f"[watch] {p}")
        rows = matched(p, pat)
        marks[p] = sum(1 for _ in open(p, "r", encoding="utf-8", errors="ignore"))
        for n, ln in rows[-120:]:
            print(f"  {n}: {ln}")
        if len(rows) > 120:
            print(f"  （共 {len(rows)} 行，只打了最后 120 行）")
    if not a.follow:
        return 0

    end = time.time() + a.follow
    while time.time() < end:
        for p in files:
            try:
                with open(p, "r", encoding="utf-8", errors="ignore") as f:
                    lines = f.readlines()
            except OSError:
                continue
            for ln in lines[marks[p]:]:
                if pat.search(ln):
                    print(f"  + {ln.rstrip()}")
            marks[p] = len(lines)
        time.sleep(1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
