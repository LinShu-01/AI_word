import os, re, sys, sqlite3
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

db = os.path.join(os.environ['LOCALAPPDATA'], 'AI_word', 'chats', 'TruSly.db')
conn = sqlite3.connect(f'file:{db}?mode=ro', uri=True)

ATTR = re.compile(r"[^。！？\n]*(你执意|你既已决意|你既已决|你既已|你无意|你无心|你既不愿|你神色|你心境|你心神|你既如此)[^。！？\n]*[。！？]?")


def scrub(hist):
    out = []
    for m in hist:
        if m["role"] == "npc":
            t = ATTR.sub("", m["text"]).strip()
            out.append({"role": "npc", "text": t or "（略）"})
        else:
            out.append(m)
    return out


facts = {"名字": "李秋水", "性别": "女", "境界": "筑基中期", "性格": "温婉",
         "对你的态度": "亲近", "种族": "人族"}
oc = Outcome.parse({"label": "论道", "ok": True,
                    "outcome": {"isComplete": False, "isDiscoveryComplete": False,
                                "intim": 0, "ability_exp": 0, "isAward": True}})
BAD = ("你执意", "你既已", "你无意", "你无心", "你神色", "你心境", "你心神", "你既不愿")

rows = list(conn.execute("select role,text from messages where npc_id='xlAnX5' order by seq"))
hist = [{"role": r, "text": t} for r, t in rows]
print("历史里带归因句的条数:", sum(1 for h in hist if h["role"] == "npc" and ATTR.search(h["text"])))

for name, h in (("原始历史", hist), ("剔掉替我定性的句子", scrub(hist))):
    print(f"\n### {name}")
    bad = 0
    for i in range(4):
        msgs, _, _ = build_messages(entry, "", h, npc_id="xlAnX5", facts=facts, store=store,
                                    summary="", player_facts={"名字": "檩树", "境界": "炼气中期"})
        r = client.chat(entry, msgs + [{"role": "user", "content": oc.note()}], key)
        t = r.text.strip().replace("\n", "⏎")
        hit = any(w in t for w in BAD)
        bad += hit
        print(f"  #{i+1} {'X' if hit else 'OK'} {len(t)}字 {t[:95]}")
    print("  归因次数:", bad, "/4")
