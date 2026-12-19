import os, sys, sqlite3
sys.path.insert(0, r"E:/AI_word")
from brain.llm import ModelRegistry
from brain.llm.context import build_messages
from brain.llm.client import OpenAICompatClient
from brain.prompts.store import default_store
from brain.view.outcome import Outcome

reg = ModelRegistry(log=lambda *a: None)
entry = reg.active()
key = reg.key_for(entry["id"])
client = OpenAICompatClient(log=lambda *a: None)
store = default_store(lambda *a: None)

facts = {"名字": "上官云梦", "性别": "女", "境界": "筑基中期", "性格": "温婉",
         "对你的态度": "亲近", "种族": "人族"}
db = os.path.join(os.environ['LOCALAPPDATA'], 'AI_word', 'chats', 'TruSly.db')
conn = sqlite3.connect(f'file:{db}?mode=ro', uri=True)
rows = list(conn.execute("select role,text from messages where npc_id='t4i3yB' order by seq"))
hist = [{"role": r, "text": t} for r, t in rows]

oc = Outcome.parse({"label": "论道", "ok": True,
                    "outcome": {"isComplete": False, "isDiscoveryComplete": False,
                                "intim": 0, "ability_exp": 0, "isAward": True}})
base = oc.note()
stance = base.rstrip("）") + "；你此刻的态度：你不想论道（累了、时机不对、怕伤他根基，随你挑一个）。开口就讲这个，别猜他的心思。）"

BAD = ("你无意", "你无心", "你神色", "你心境", "你心神", "道友无意")

brief = base.rstrip("）") + "；只说一到两句、不超过三十字，不解释原因，也别提他的状态。）"
for name, note in (("N 现口径", base), ("B 短句不解释", brief)):
    print(f"\n### {name}")
    bad = 0
    for i in range(4):
        msgs, _, _ = build_messages(entry, "", hist, npc_id="t4i3yB", facts=facts, store=store,
                                    summary="", player_facts={"名字": "檩树", "境界": "炼气中期"})
        r = client.chat(entry, msgs + [{"role": "user", "content": note}], key)
        t = r.text.strip().replace("\n", "⏎")
        hit = any(w in t for w in BAD)
        bad += hit
        print(f"  #{i+1} {'X' if hit else 'OK'} {t[:95]}")
    print("  归因次数:", bad, "/4")
