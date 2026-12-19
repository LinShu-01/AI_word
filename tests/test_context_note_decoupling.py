"""上下文假满修复：玩家文案与内部压缩信号必须解耦。

背景（见 journal/2026-12-13-上下文假满文案修复）：
- 旧行为：service 造出 note「上下文满了，早先 N 条没带给模型」，hub 靠 note 里
  "上下文满了"四个字置 needs_compress → 下一句前自动折摘要。
- 矛盾：那句话在撒谎（实测顶栏才 1%），玩家被吓到；但直接改文案会把自动压缩一起改断。
- 修复：Reply.truncated 结构化字段当内部信号，note 只管说人话。本文件钉住这个契约。
"""
from brain.llm.base import Reply
from brain.llm.context import MAX_TURNS_KEPT
from brain.llm.service import LLMService
from brain.prompts.store import PromptStore
from brain.transport import protocol
from brain.transport.hub import BrainHub
from brain.agent.dialogue import DialogueAgent


class _Reg:
    def active(self):
        return {"id": "x", "label": "X", "base_url": "https://x/v1", "model": "m",
                "context_window": 4096}

    def ready(self, entry):
        return True, ""

    def key_for(self, mid):
        return "k"


class _Client:
    def __init__(self):
        self.messages = None

    def chat(self, entry, messages, key, on_delta=None):
        self.messages = messages
        return Reply(text="听见了")


def test_service_note_is_honest_and_truncated_is_structured(tmp_path):
    """service 造出的玩家文案不含"上下文满了"，但 truncated 如实记录裁了几条。

    造 90 条历史（> 80 条上限）逼出 dropped。char 预算给足（4096），
    确保 dropped 来自条数上限那条路径。
    """
    client = _Client()
    svc = LLMService(registry=_Reg(), client=client, prompts=PromptStore(tmp_path),
                     log=lambda *a: None)
    history = [{"role": "user" if i % 2 == 0 else "npc", "text": f"话{i}"} for i in range(90)]
    out = svc.reply("逍遥散仙", history, npc_id="李秋水")

    assert out.ok
    assert out.truncated > 0, "超上限该有截断"
    assert "上下文满了" not in (out.note or ""), "别再吓唬玩家说上下文满了（顶栏可能才 1%）"
    assert "记忆" in (out.note or ""), "文案要说清旧话去哪了（进摘要）"
    assert "最近" in (out.note or ""), "文案要说清最近的都还在"


class _NoteEngine:
    """note 里写着旧的吓人文案，但 truncated=0——模拟文案与信号不一致。"""
    def reply(self, persona, history, npc_id="", facts=None, on_delta=None):
        return Reply(text="好的", note="上下文满了，早先 3 条没带给模型", truncated=0)


class _TruncEngine:
    """note 说人话，但 truncated=3——信号是真的。"""
    def reply(self, persona, history, npc_id="", facts=None, on_delta=None):
        return Reply(text="好的", note="较早的话已收进记忆，最近的都带上了", truncated=3)


def _hub(tmp_path, engine):
    return BrainHub(log=lambda *a: None, models=_Reg(), engine=engine,
                    chat_store=None, compressor=None)


def test_hub_ignores_note_text_and_reads_truncated(tmp_path):
    """hub 只认 truncated：文案写"上下文满了"但 truncated=0 不该触发压缩信号。"""
    hub = _hub(tmp_path, _NoteEngine())
    hub.handle(protocol.player_message("李秋水", "在吗"))
    assert hub._agent("李秋水").needs_compress is False, \
        "note 里有'上下文满了'不算数——信号不再是文案"


def test_hub_triggers_on_truncated_even_with_honest_note(tmp_path):
    """反过来：文案说人话但 truncated=3 必须触发压缩信号——自动压缩没被改断。"""
    hub = _hub(tmp_path, _TruncEngine())
    hub.handle(protocol.player_message("李秋水", "在吗"))
    assert hub._agent("李秋水").needs_compress is True, \
        "truncated>0 必须置 needs_compress，否则自动压缩悄悄废了"


def test_turn_cap_is_80_and_still_bounded():
    """条数上限从 40 放宽到 80，但仍有上限（不是无限带）。"""
    assert MAX_TURNS_KEPT == 80
    hist = [{"role": "user" if i % 2 == 0 else "npc", "text": f"话{i}"} for i in range(100)]
    _, dropped, _ = __import__("brain.llm.context", fromlist=["build_messages"]).build_messages(
        _Reg().active(), "逍遥散仙", hist, npc_id="李秋水")
    assert dropped > 0, "100 条超过 80 上限，仍要裁（不能无限带）"


def test_device_narration_is_stripped_from_history_only():
    """喂给模型的历史里不留器物旁白，但别的话一个字不动（2026-12-14 真机）。

    真机：同一 NPC 8/8 条回复都以「（传音微顿）」开头，提示词明令禁止也没用。
    离线对照证明是历史在教它：删掉这类旁白后"传音"立刻消失。
    """
    from brain.llm.context import build_messages
    hist = [
        {"role": "user", "text": "你在做什么？"},
        {"role": "npc", "text": "（传音微顿）在炼一炉丹。你来得正好。"},
        {"role": "user", "text": "嗯。"},
        {"role": "npc", "text": "（轻笑）你这人倒是有趣。"},
    ]
    msgs, _, _ = build_messages({"context_window": 65536}, "李秋水", hist)
    # 只看历史那几条：system 本身要讲"你在传音里说话"，那是人设不是旁白
    joined = chr(10).join(m["content"] for m in msgs if m["role"] != "system")
    assert "传音" not in joined, "器物旁白没去掉"
    assert "在炼一炉丹。你来得正好。" in joined, "旁白以外的正文被误删"
    assert "（轻笑）" in joined, "普通神态旁白不该被删——只删器物那类"
