"""改后复测：走项目真实链路（LLMService → context.build_messages → client），
只量首字延迟与思考字数，确认"关思考"真的生效。
"""
import sys
import time

sys.path.insert(0, r"E:\AI_word")

from brain.llm import ModelRegistry
from brain.llm.service import LLMService

PERSONA = "李秋水"
HISTORY = [{"role": "user", "text": "近来可好？"}]


def main() -> None:
    models = ModelRegistry(log=lambda *a: None)
    logs = []
    svc = LLMService(models, log=lambda *a: logs.append(" ".join(str(x) for x in a)))

    t0 = time.monotonic()
    first = [None]
    reason = [0]

    def on_delta(piece: str) -> None:
        if first[0] is None:
            first[0] = time.monotonic() - t0

    out = svc.reply(PERSONA, HISTORY, PERSONA, {"性别": "女", "境界": "元婴"},
                    on_delta=on_delta)
    total = time.monotonic() - t0

    print("\n".join(logs))
    print("\n--- 结果 ---")
    print(f"成功: {out.ok} | 首字 {first[0]:.2f}s | 总时 {total:.2f}s | 正文 {len(out.text or '')} 字")
    print(f"用量: {getattr(out, 'usage_pct', '?')}% | 模型 {getattr(out, 'model', '?')}")
    print(f"回复: {(out.text or '')[:80]}")
    if not out.ok:
        print("错误:", out.error)


if __name__ == "__main__":
    main()
