import os, sys, sqlite3, time
sys.path.insert(0, r"E:/AI_word")
from brain.llm import ModelRegistry
from brain.llm.service import LLMService
from brain.prompts.store import default_store

logs = []
reg = ModelRegistry(log=lambda *a: None)
svc = LLMService(reg, log=lambda *a: logs.append(" ".join(str(x) for x in a)))
store = default_store(lambda *a: None)

facts = {"名字": "李秋水", "性别": "女", "境界": "筑基中期", "性格": "温婉",
         "对你的态度": "亲近", "种族": "人族"}
db = os.path.join(os.environ['LOCALAPPDATA'], 'AI_word', 'chats', 'TruSly.db')
conn = sqlite3.connect(f'file:{db}?mode=ro', uri=True)
rows = list(conn.execute("select role,text from messages where npc_id='xlAnX5' order by seq"))
hist = [{"role": r, "text": t} for r, t in rows]

for i in range(3):
    t0 = time.time()
    r = svc.reply("李秋水", hist, npc_id="xlAnX5", facts=facts, summary="",
                  player_facts={"名字": "檩树", "境界": "炼气中期"})
    total = time.time() - t0
    first = [l for l in logs if "首字" in l]
    sent = [l for l in logs if "发 " in l]
    print(f"[{i+1}] 全文 {total:.2f}s | {first[-1].split(']')[-1].strip() if first else '无首字行'}"
          f" | {sent[-1].split(']')[-1].strip() if sent else ''}")
    print("   ", r.text.strip().replace("\n", " / ")[:90])
