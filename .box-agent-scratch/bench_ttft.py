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
hist_all = [{"role": r, "text": t} for r, t in rows]

for budget in (128, 96, 64, 0):
    e = dict(entry)
    if budget:
        e["thinking"] = True
        e["thinking_budget"] = budget
    else:
        e["thinking"] = False
    for cap in (60, 24):
        hist = hist_all[-cap:]
        msgs, dropped, _ = build_messages(e, "", hist, npc_id="xlAnX5", facts=facts,
                                           store=store, summary="",
                                           player_facts={"名字": "檩树", "境界": "炼气中期"})
        msgs = msgs + [{"role": "user", "content": "今日无事，只想与你闲话几句。"}]
        t0 = time.time()
        box = {"first": None}
        chunks = []
        def on_delta(p):
            if box["first"] is None:
                box["first"] = time.time() - t0
            chunks.append(p)
        r = client.chat(e, msgs, key, on_delta=on_delta)
        total = time.time() - t0
        n = len("".join(chunks))
        print(f"budget={budget or 'off':>3} 历史={len(hist):>2}段 首字={('%.2f' % box['first']) if box['first'] else '—':>5}s "
              f"全文={total:.2f}s 字数={n}")
