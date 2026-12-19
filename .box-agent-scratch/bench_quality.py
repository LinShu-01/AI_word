import os, sys, sqlite3, time
sys.path.insert(0, r"E:/AI_word")
from brain.llm import ModelRegistry
from brain.llm.context import build_messages
from brain.llm.client import OpenAICompatClient
from brain.prompts.store import default_store

reg = ModelRegistry(log=lambda *a: None)
entry = dict(reg.active())
key = reg.key_for(entry["id"])
client = OpenAICompatClient(log=lambda *a: None)
store = default_store(lambda *a: None)

facts = {"名字": "李秋水", "性别": "女", "境界": "筑基中期", "性格": "温婉",
         "对你的态度": "亲近", "种族": "人族"}
db = os.path.join(os.environ['LOCALAPPDATA'], 'AI_word', 'chats', 'TruSly.db')
conn = sqlite3.connect(f'file:{db}?mode=ro', uri=True)
rows = list(conn.execute("select role,text from messages where npc_id='xlAnX5' order by seq"))
hist = [{"role": r, "text": t} for r, t in rows][-24:]

PROMPTS = ["今日无事，只想与你闲话几句。", "你今日气色不太好，可是修炼出了岔子？", "我想与你论道一番。"]
for budget in (128, 64):
    e = dict(entry); e["thinking"] = True; e["thinking_budget"] = budget
    print(f"\n===== budget={budget} =====")
    for p in PROMPTS:
        msgs, _, _ = build_messages(e, "", hist, npc_id="xlAnX5", facts=facts, store=store,
                                    summary="", player_facts={"名字": "檩树", "境界": "炼气中期"})
        r = client.chat(e, msgs + [{"role": "user", "content": p}], key)
        t = r.text.strip().replace("\n", " / ")
        print(f"  「{p}」→ {len(t)}字: {t[:110]}")
