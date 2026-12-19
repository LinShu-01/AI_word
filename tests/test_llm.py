"""模型接入：档位清单（用户可编辑 + 密钥不外泄）+ 上下文裁剪 + 失败可见。

假客户端钉住的是**契约**（谁该被调用、失败时上屏什么），不是上游行为。
真联网那一条留给实机冒烟，见 docs/journal/2026-12-12-模型接入与选择器/。
"""
import io
import json
import urllib.error

from brain.agent.dialogue import DialogueAgent
from brain.llm.base import Reply
from brain.llm.client import FLUSH_CHARS, OpenAICompatClient, StubClient
from brain.llm.context import build_messages, to_chat
from brain.llm.registry import (CONTEXT_MAX, DEFAULT_CONTEXT, FILE_VERSION, SEED_MODELS,
                                ModelRegistry)
from brain.llm.service import LLMService
from brain.prompts.store import PromptStore
from brain.transport import protocol
from brain.transport.hub import BrainHub
from brain.view.session import ViewSession


def _logs():
    box = []
    return box, (lambda *a: box.append(" ".join(str(x) for x in a)))


def _reg(tmp_path, text=None, keys=None):
    path = tmp_path / "models.json"
    kpath = tmp_path / "model_keys.json"
    if text is not None:
        path.write_text(text, encoding="utf-8")
    if keys is not None:
        kpath.write_text(json.dumps(keys, ensure_ascii=False), encoding="utf-8")
    logs, log = _logs()
    return ModelRegistry(path=path, keys_path=kpath, log=log), logs, path, kpath


def _body(entry):
    return {"label": entry["label"], "base_url": entry["base_url"], "model": entry["model"],
            "context_window": entry["context_window"], "thinking_effort": "medium"}


# ---- registry ----
def test_first_run_writes_an_editable_file(tmp_path):
    reg, logs, path, _ = _reg(tmp_path)
    assert path.exists(), "首次运行没写出档位清单"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["version"] == FILE_VERSION
    assert [m["id"] for m in data["models"]] == [m["id"] for m in SEED_MODELS]
    assert reg.active_id() == SEED_MODELS[0]["id"], "总得有一档是被选中的"
    assert any("首次运行" in l for l in logs), logs


def test_api_key_never_touches_the_shareable_list(tmp_path):
    reg, _, path, kpath = _reg(tmp_path)
    err, entry = reg.save(dict(_body({"label": "我的模型", "base_url": "https://x.dev/v1",
                                      "model": "m1", "context_window": 32768}),
                               api_key="sk-secret-abcdef"))
    assert err == ""
    assert reg.key_for(entry["id"]) == "sk-secret-abcdef"
    raw = path.read_text(encoding="utf-8")
    assert "sk-secret" not in raw, "密钥漏进了 models.json（玩家会把这个文件发给别人看）"
    assert "api_key" not in raw
    assert "sk-secret" in kpath.read_text(encoding="utf-8")
    snap = reg.snapshot()["models"][-1]
    assert snap["has_key"] is True and "api_key" not in snap


def test_empty_key_on_save_keeps_the_stored_one(tmp_path):
    """界面上密钥不回显，留空 = 不改；要清空得显式 clear_key。"""
    reg, _, _, _ = _reg(tmp_path)
    entry = reg.visible()[0]
    reg.save(dict(entry, api_key="sk-keep"))
    reg.save(dict(_body(entry), id=entry["id"]))
    assert reg.key_for(entry["id"]) == "sk-keep"
    reg.save(dict(_body(entry), id=entry["id"], clear_key=True))
    assert reg.key_for(entry["id"]) == ""


def test_not_ready_reason_is_actionable(tmp_path):
    reg, _, _, _ = _reg(tmp_path)
    seed = reg.visible()[0]                       # 有地址没密钥
    ok, why = reg.ready(seed)
    assert not ok and "密钥" in why, why
    reg.save(dict(_body(seed), id=seed["id"], api_key="sk-x"))
    assert reg.ready(reg.get(seed["id"]))[0]


def test_local_seed_needs_no_key(tmp_path):
    reg, _, _, _ = _reg(tmp_path)
    local = [m for m in reg.visible() if m["id"] == "ollama-local"][0]
    assert local["needs_key"] is False
    assert reg.ready(local)[0], reg.ready(local)[1]


def test_new_entry_gets_an_ascii_id(tmp_path):
    """切换/删除都按 id 走，中文显示名不能变成 id（线上和文件名都只吃 ASCII）。"""
    reg, _, _, _ = _reg(tmp_path)
    err, entry = reg.save({"label": "冒烟档", "base_url": "https://example.invalid/v1",
                           "model": "smoke", "context_window": 8192, "thinking_effort": "medium"})
    assert err == ""
    assert entry["id"] == "smoke", entry["id"]
    assert reg.set_active("smoke") == ""


def test_bad_entry_drops_only_that_row(tmp_path):
    mine = {"version": FILE_VERSION, "models": [
        {"id": "ok1", "label": "能用", "base_url": "https://x.dev/v1", "model": "m"},
        {"id": "nourl", "label": "没地址", "model": "m"},
        {"id": "weburl", "label": "地址是网页", "base_url": "x.dev", "model": "m"},
        {"id": "nomodel", "label": "没模型名", "base_url": "https://x.dev/v1"},
        {"id": "nolabel", "label": " ", "base_url": "https://x.dev/v1", "model": "m"},
        {"id": "weffort", "label": "怪强度", "base_url": "https://x.dev/v1", "model": "m",
         "thinking_effort": "ultra"},
        "整条不是对象",
    ]}
    reg, logs, _, _ = _reg(tmp_path, json.dumps(mine, ensure_ascii=False))
    assert reg.get("ok1")
    assert not any(reg.get(k) for k in ("nourl", "weburl", "nomodel", "nolabel", "weffort"))
    assert len([l for l in logs if "丢弃" in l]) == 6, logs


def test_context_window_clamped_not_rejected(tmp_path):
    """窗口填大了只是裁剪预算宽松，不该整条丢掉（上游自己会拒）。"""
    mine = {"version": FILE_VERSION, "models": [
        {"id": "huge", "label": "超长窗", "base_url": "https://x.dev/v1", "model": "m",
         "context_window": CONTEXT_MAX * 4}]}
    reg, logs, _, _ = _reg(tmp_path, json.dumps(mine, ensure_ascii=False))
    assert reg.get("huge")["context_window"] == CONTEXT_MAX
    assert not any("丢弃" in l for l in logs), logs


def test_broken_json_falls_back_but_keeps_the_file(tmp_path):
    reg, logs, path, _ = _reg(tmp_path, "{ 这不是 JSON ")
    assert reg.get("deepseek-chat"), "坏清单应退回内置种子"
    assert any("清单读失败" in l for l in logs), logs
    assert path.read_text(encoding="utf-8") == "{ 这不是 JSON ", "坏文件被覆写 = 用户手改丢了"


def test_user_edit_survives_seed_backfill(tmp_path):
    mine = {"version": FILE_VERSION, "models": [
        {"id": "qwen-plus", "label": "千问（我改的名）", "base_url": "https://x.dev/v1",
         "model": "qwen-max", "context_window": 8192, "thinking_effort": "medium"}]}
    reg, logs, path, _ = _reg(tmp_path, json.dumps(mine, ensure_ascii=False))
    assert reg.get("qwen-plus")["label"] == "千问（我改的名）"
    assert reg.get("deepseek-chat"), "内置档位要补齐"
    assert any("内置档位补齐" in l for l in logs), logs
    again = ModelRegistry(path=path, keys_path=tmp_path / "keys.json", log=lambda *a: None)
    assert again.get("qwen-plus")["label"] == "千问（我改的名）", "重启后手改被种子冲掉"


def test_delete_wins_over_seed_backfill(tmp_path):
    reg, _, path, _ = _reg(tmp_path)
    assert reg.delete("qwen-plus") == ""
    again = ModelRegistry(path=path, keys_path=tmp_path / "model_keys.json", log=lambda *a: None)
    assert again.get("qwen-plus") is None, "删掉的内置档位又被种子补回来了 = 删除是假动作"


def test_new_entry_id_is_the_model_name_not_a_concat(tmp_path):
    """没填 id 的新档：内部键用模型名。上一版拼「模型名-显示名」，同名就长出
    `qwen3.7-flash-qwen3.7-flash`（真机档位表里就有），删档和密钥都跟着这串走。"""
    reg, _, _, _ = _reg(tmp_path)
    _err, a = reg.save({"label": "qwen3.7-flash", "base_url": "https://cn-beijing.maas.example.com/v1",
                       "model": "qwen3.7-flash", "context_window": 205824})
    _err, b = reg.save({"label": "qwen3.7-flash", "base_url": "https://maas.example.com/v1",
                       "model": "qwen3.7-flash", "context_window": 67584})
    assert a["id"] == "qwen3.7-flash", a
    assert b["id"] == "qwen3.7-flash-2", b


def test_chinese_label_falls_back_to_model_name(tmp_path):
    """显示名是中文时 slug 会被剥光 —— 兜底得是模型名，不是 "model" 这种没信息的东西。"""
    reg, _, _, _ = _reg(tmp_path)
    _err, e = reg.save({"label": "冒烟档", "base_url": "http://127.0.0.1:11434/v1",
                       "model": "smoke", "context_window": 32768})
    assert e["id"] == "smoke", e


def test_switching_to_hidden_or_unknown_says_so(tmp_path):
    reg, _, _, _ = _reg(tmp_path)
    first = reg.visible()[0]["id"]
    assert reg.set_active(first) == ""
    assert "没有这个档位" in reg.set_active("nope")
    reg.save(dict(_body(reg.get(first)), id=first, visible=False))
    assert "已被隐藏" in reg.set_active(first)


def test_deleting_active_falls_back(tmp_path):
    reg, _, _, _ = _reg(tmp_path)
    ids = [m["id"] for m in reg.visible()]
    reg.set_active(ids[1])
    reg.delete(ids[1])
    assert reg.active_id() in ids and reg.active_id() != ids[1]


# ---- context ----
def test_consecutive_user_turns_merge(tmp_path):
    """上一轮模型没回话时玩家那句留在历史里，得并成一条，别发两条连续 user。"""
    history = [{"role": "user", "text": "在吗"}, {"role": "user", "text": "怎么不回"},
               {"role": "npc", "text": "在的"}]
    assert to_chat(history) == [{"role": "user", "content": "在吗\n怎么不回"},
                                {"role": "assistant", "content": "在的"}]


def test_attachment_note_reaches_the_model():
    msgs = to_chat([{"role": "user", "text": "看这个", "items": [{"url": "a"}]}])
    assert "1 张图片" in msgs[0]["content"]


def test_system_prompt_leads_for_prefix_cache():
    entry = {"context_window": DEFAULT_CONTEXT}
    msgs, dropped, _stats = build_messages(entry, "李秋水", [{"role": "user", "text": "你好"}])
    assert msgs[0]["role"] == "system" and "李秋水" in msgs[0]["content"]
    assert dropped == 0
    assert msgs[-1] == {"role": "user", "content": "你好"}


def test_over_budget_drops_oldest_and_reports():
    history = []
    for i in range(40):
        history.append({"role": "user", "text": f"第{i}句" + "字" * 200})
        history.append({"role": "npc", "text": f"回{i}" + "字" * 200})
    entry = {"context_window": 8192}
    msgs, dropped, _stats = build_messages(entry, "上官云梦", history)
    assert dropped > 0, "窗口这么小还全塞进去 = 上游 400"
    assert msgs[-1]["content"].startswith("回39"), "最近的必须在"
    assert not msgs[1]["content"].startswith("第0"), "丢的必须是最老的"
    from brain.llm.context import MAX_TURNS_KEPT
    assert len(msgs) - 2 <= MAX_TURNS_KEPT, "超过 MAX_TURNS_KEPT 的历史还留着"
    body = msgs[1:]
    full = to_chat(history)
    assert body == full[len(full) - len(body):], "留下的必须是最近的连续段，不是东缺一块西缺一块"
    assert dropped == len(full) - len(body)


def test_wide_budget_keeps_everything():
    msgs, dropped, _stats = build_messages({"context_window": CONTEXT_MAX}, "x",
                                   [{"role": "user", "text": "就一句" * 50}])
    assert msgs[-1]["content"] == "就一句" * 50
    assert dropped == 0


# ---- service + hub ----
class Boom(Exception):
    pass


def test_service_reports_unconfigured_without_calling_upstream():
    class NeverCalled:
        def chat(self, *a, **k):
            raise Boom("不该发请求")

    logs, log = _logs()

    class NoKeys:
        def active(self):
            return {"id": "d", "label": "DeepSeek", "base_url": "https://x/v1", "model": "m"}

        def ready(self, entry):
            return False, "DeepSeek 还没填密钥（模型管理里补）"

        def key_for(self, mid):
            return ""

    svc = LLMService(NoKeys(), log=log, client=NeverCalled())
    r = svc.reply("某人", [{"role": "user", "text": "你好"}])
    assert not r.ok and "密钥" in r.error
    assert any("未就绪" in l for l in logs), logs


def test_service_reports_where_the_persona_came_from(tmp_path):
    """玩家改完提示词最想知道的是"这次带没带上"。来源和字数必须落到日志，不能静默拼装。"""
    logs, log = _logs()

    class R:
        def active(self):
            return {"id": "x", "label": "X", "base_url": "https://x/v1", "model": "m",
                    "context_window": 65536}

        def ready(self, entry):
            return True, ""

        def key_for(self, mid):
            return "k"

    LLMService(R(), log=log, client=StubClient(text="嗯")).reply(
        "李秋水", [{"role": "user", "text": "在吗"}], npc_id="李秋水",
        facts={"性别": "女", "境界": "凝丹期"})
    line = [l for l in logs if "[prompt]" in l]
    assert len(line) == 1, logs
    assert "游戏资料" in line[0] and "2 项" in line[0], line[0]
    assert "字" in line[0], line[0]


def test_tight_prompt_budget_is_said_out_loud(tmp_path):
    """system 把这一档的窗口吃光时，对话每句都会被裁 —— 玩家会觉得"模型失忆"，得说破。"""
    logs, log = _logs()

    class R:
        def active(self):
            return {"id": "tiny", "label": "小窗档", "base_url": "https://x/v1", "model": "m",
                    "context_window": 4096}

        def ready(self, entry):
            return True, ""

        def key_for(self, mid):
            return "k"

    st = PromptStore(log=log, root=tmp_path)
    st.write("world.basis", "设定" * 4000)          # 8000 字，比这档的全部预算还大
    out = LLMService(R(), log=log, prompts=st,
                     client=StubClient(text="嗯")).reply("李秋水", [{"role": "user", "text": "在吗"}],
                                                        npc_id="李秋水")
    assert out.ok
    assert any("挤光" in l for l in logs), logs


def test_service_marks_dropped_context():
    stub = StubClient(text="好的")
    logs, log = _logs()

    class R:
        def active(self):
            return {"id": "x", "label": "X", "base_url": "https://x/v1", "model": "m",
                    "context_window": 4096}

        def ready(self, entry):
            return True, ""

        def key_for(self, mid):
            return "k"

    history = [{"role": "user" if i % 2 else "npc", "text": f"{i}话" + "很长" * 300}
               for i in range(10)]
    r = LLMService(R(), log=log, client=stub).reply("某人", history)
    assert r.ok and r.truncated > 0, "截断要用结构化字段报，不再靠文案"
    assert "上下文满了" not in r.note and "记忆" in r.note, r.note
    assert any("裁掉" in l for l in logs), logs
    assert len(stub.calls) == 1 and len(stub.calls[0]) < len(history) + 1


def _hub(tmp_path, client=None, engine=None):
    reg = ModelRegistry(path=tmp_path / "models.json", keys_path=tmp_path / "keys.json",
                        log=lambda *a: None)
    logs, log = _logs()
    hub = BrainHub(log=log, models=reg,
                   engine=engine or LLMService(reg, log=log, client=client or StubClient(text="听见了")))
    return hub, reg, logs


def test_agent_failure_writes_no_fake_memory(tmp_path):
    hub, reg, _ = _hub(tmp_path, client=StubClient(error="上游 HTTP 401"))
    active = reg.active()
    reg.save(dict(_body(active), id=active["id"], api_key="sk-x"))   # 先让这一档可用，才轮到发请求
    out = hub.handle(protocol.player_message("李秋水", "在吗"))
    assert [f["event"] for f in out] == ["system_note"], out
    assert "401" in out[0]["text"] and "DeepSeek" in out[0]["text"]
    assert out[0]["npc_id"] == "李秋水", "回执要落在对话对象那条流里，别丢给系统"
    agent = hub._agent("李秋水")
    assert [h["role"] for h in agent.history] == ["user"], "模型没回话却记了一条假回复"


def test_agent_note_shows_as_its_own_line(tmp_path):
    hub, _, _ = _hub(tmp_path, client=StubClient(text="好的"))
    hub._agents["李秋水"] = DialogueAgent("李秋水", engine=_FailingNoteEngine())
    out = hub.handle(protocol.player_message("李秋水", "在吗"))
    assert [f["event"] for f in out] == ["npc_reply", "system_note", "context_usage"], out


class _FailingNoteEngine:
    def reply(self, persona, history, npc_id="", facts=None, on_delta=None):
        return Reply(text="好的", note="较早的话已收进记忆，最近的都带上了", truncated=3)


def test_set_model_roundtrip(tmp_path):
    hub, reg, _ = _hub(tmp_path)
    target = [m for m in reg.visible() if m["id"] != reg.active_id()][0]["id"]
    out = hub.handle(protocol.set_model(target, npc_id="李秋水"))
    assert reg.active_id() == target
    assert [f["event"] for f in out] == ["system_note", "model_list"], out
    assert "已切到" in out[0]["text"]


def test_model_save_rejects_and_reports(tmp_path):
    hub, reg, _ = _hub(tmp_path)
    out = hub.handle(protocol.model_save({"label": "残缺档", "base_url": "", "model": ""}))
    kinds = [f["event"] for f in out]
    assert kinds == ["system_note", "model_list"]
    assert "没存进去" in out[0]["text"]
    assert not any(m["label"] == "残缺档" for m in reg.entries())


def test_model_delete_frame_removes_and_resyncs(tmp_path):
    hub, reg, _ = _hub(tmp_path)
    victim = reg.visible()[-1]["id"]
    out = hub.handle(protocol.model_delete(victim))
    assert reg.get(victim) is None
    assert out[-1]["event"] == "model_list"
    assert not any(m["id"] == victim for m in out[-1]["models"])


# ---- view session ----
def _session(tmp_path, client=None):
    from hands.UI.ToolBox import ToolBoxPanel
    from brain.actions import ActionRegistry

    reg = ModelRegistry(path=tmp_path / "models.json", keys_path=tmp_path / "keys.json",
                        log=lambda *a: None)
    logs, log = _logs()
    hub = BrainHub(log=log, models=reg, prompts=PromptStore(log=log, root=tmp_path / "prompts"),
                   engine=LLMService(reg, log=log,
                                     client=client or StubClient(text="在的")))
    acts = ActionRegistry(path=tmp_path / "actions.json", log=log)
    return ViewSession(hub, log=log, toolbox=ToolBoxPanel(acts, log=log)), hub, logs


def test_boot_carries_model_list_once(tmp_path):
    session, _, logs = _session(tmp_path)
    frames = session.boot()
    # boot 之后紧跟一份提示词清单：界面开着设置页也不至于空白
    assert [f["event"] for f in frames] == ["boot", "prompts", "chat_dir", "categories"]
    assert len(frames[0]["models"]) == len(SEED_MODELS)
    assert frames[0]["active"] == SEED_MODELS[0]["id"]
    assert all("api_key" not in m for m in frames[0]["models"])
    assert any("档模型" in l for l in logs), logs


def test_model_list_is_chrome_not_a_bubble(tmp_path):
    """模型清单不能变成消息流里的一条——它是画在输入行上的档位。"""
    session, hub, _ = _session(tmp_path)
    target = [m for m in hub._models.visible() if m["id"] != "deepseek-chat"][0]["id"]
    out = session.on_frame(protocol.set_model(target, npc_id="李秋水"))
    lst = [f for f in out if protocol.kind(f) == protocol.EV_MODEL_LIST]
    assert len(lst) == 1 and lst[0]["msg_kind"] == protocol.MODEL_LIST, out
    rendered = [f for f in out if protocol.kind(f) == protocol.EV_UI_RENDER]
    assert rendered, "切档的回执（系统行）该上屏"
    painted = [b["text"] for f in rendered for b in f["blocks"]]
    assert not any("model_list" in (t or "") for t in painted), f"清单被当成消息画进气泡流了：{painted}"


# ---- 流式回话 ----
# 钉的是"边到边画"这件事本身：玩家先看见自己在输入、再看见对面在输入、再看见字一段段出来。
# 上游行为（SSE 具体形状）只能算契约的另一半，实机还要再验一次。
def _sse(*payloads):
    """把几段 SSE 载荷拼成上游会吐的那些行。"""
    return [f"data: {json.dumps(p, ensure_ascii=False)}\n\n".encode("utf-8") for p in payloads]


def _delta(piece):
    return {"choices": [{"delta": {"content": piece}}]}


def test_stream_coalesces_instead_of_one_frame_per_token():
    logs, log = _logs()
    got = []
    lines = _sse(*[_delta(c) for c in "一二三四五六七八九十甲乙丙丁"]) + [b"data: [DONE]\n\n"]
    r = OpenAICompatClient(log=log)._stream(lines, got.append)
    assert r.ok and r.text == "一二三四五六七八九十甲乙丙丁"
    assert "".join(got) == r.text
    # 一个 token 一帧会让 UGUI 每帧重建网格，比不流式还卡
    assert len(got) <= len("一二三四五六七八九十甲乙丙丁") // FLUSH_CHARS + 2, got


def test_stream_skips_thinking_and_junk_but_keeps_the_words():
    logs, log = _logs()
    got = []
    lines = [b": ping\n",                                    # 心跳注释行：正常，静默跳过
             b'data: {"choices":[\n',                        # 半截 JSON：跳过但要留痕
             b'data: {"choices":[{"delta":{"reasoning_content":'
             b'"let me think"}}]}\n\n'] + _sse(_delta("你想"), _delta("听什么")) + [b"data: [DONE]\n\n"]
    r = OpenAICompatClient(log=log)._stream(lines, got.append)
    assert r.ok and r.text == "你想听什么", r
    assert "".join(got) == "你想听什么"
    assert not any("think" in d for d in got), got
    assert any("不是 JSON" in l for l in logs), logs
    assert not any("ping" in l for l in logs), "心跳行不该占用报错的字数"


def test_stream_keeps_what_already_reached_the_screen():
    """上游断在半路：已经看见的字不许吞回去，但要说明这话没说完。"""
    logs, log = _logs()
    got = []

    def broken():
        yield _sse(_delta("山有木兮"))[0]
        raise OSError("connection reset")

    r = OpenAICompatClient(log=log)._stream(broken(), got.append)
    assert r.ok and r.text == "山有木兮" and "没说完" in r.note, r
    assert got == ["山有木兮"], got


def test_stream_refuses_to_look_like_a_normal_reply_when_empty():
    logs, log = _logs()
    r = OpenAICompatClient(log=log)._stream(_sse({"choices": [{"delta": {}}]}) + [b"data: [DONE]\n\n"],
                                            lambda s: None)
    assert not r.ok and "流式" in r.error, r


def test_hub_pushes_typing_and_deltas_before_the_final_bubble(tmp_path):
    hub, reg, logs = _hub(tmp_path, client=StubClient(text="我听见你了。",
                                                     chunks=["我听见", "你了。"]))
    active = reg.active()
    reg.save(dict(_body(active), id=active["id"], api_key="sk-x"))
    sent = []
    out = hub.handle(protocol.player_message("李秋水", "在吗"), sink=sent.append)
    assert [f["event"] for f in sent] == ["npc_typing", "npc_append", "npc_append",
                                          "npc_typing"], sent
    assert sent[0]["on"] is True and sent[-1]["on"] is False
    assert [f["delta"] for f in sent if f["event"] == "npc_append"] == ["我听见", "你了。"]
    assert [f["seq"] for f in sent if f["event"] == "npc_append"] == [1, 2]
    turn_id = sent[0]["msg_id"]
    assert turn_id and all(f.get("msg_id") == turn_id for f in sent), sent
    assert out == [protocol.npc_reply("李秋水", "我听见你了。", msg_id=turn_id)] or \
        [f["event"] for f in out] == ["npc_reply", "context_usage"], out
    assert out[0]["msg_id"] == turn_id, "最终气泡要顶掉那个半成品气泡，而不是新起一句"


def test_half_sentences_never_become_memory(tmp_path):
    hub, reg, _ = _hub(tmp_path, client=StubClient(text="完整的一句。", chunks=["完整", "的一句", "。"]))
    active = reg.active()
    reg.save(dict(_body(active), id=active["id"], api_key="sk-x"))
    hub.handle(protocol.player_message("李秋水", "在吗"), sink=lambda s: None)
    history = hub._agents["李秋水"].history
    assert [h["role"] for h in history] == ["user", "npc"]
    assert history[-1]["text"] == "完整的一句。", "增量一段段进历史，下一轮模型会以为自己说过半句"


def test_placeholder_reply_still_streams_when_asked():
    """没配模型时（占位回复）也该有"正在输入"，只是没有增量 —— 界面不必为两种情况写两套。"""
    logs, log = _logs()
    hub = BrainHub(log=log)
    sent = []
    hub.handle(protocol.player_message("李秋水", "在吗"), sink=sent.append)
    assert [f["event"] for f in sent] == ["npc_typing", "npc_typing"], sent


# ---- 思考开关：真机 20 秒里 16.7 秒花在思考上，且那段思考玩家一个字都看不到 ----

class _Captured:
    """假响应：记录请求体，回一段整包 JSON。"""

    def __init__(self, text="好"):
        self._raw = json.dumps({"choices": [{"message": {"content": text}}]}).encode()

    def read(self, *a):
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _entry(**kw):
    e = {"id": "m", "label": "M", "base_url": "http://x/v1", "model": "m",
         "context_window": 65536, "thinking": False, "thinking_effort": "medium"}
    e.update(kw)
    return e


def test_thinking_off_sends_enable_thinking_false(monkeypatch):
    """只不发 reasoning_effort 是关不掉思考的（实测仍有 2824 字思考）——必须显式发 false。"""
    seen = {}
    c = OpenAICompatClient(log=lambda *a: None)
    monkeypatch.setattr(c, "_open", lambda entry, body, headers: (seen.update(body), _Captured())[1])
    r = c.chat(_entry(thinking=False), [{"role": "user", "content": "在吗"}])
    assert r.ok
    assert seen["enable_thinking"] is False
    assert "reasoning_effort" not in seen


def test_thinking_on_sends_effort_and_not_the_off_switch(monkeypatch):
    seen = {}
    c = OpenAICompatClient(log=lambda *a: None)
    monkeypatch.setattr(c, "_open", lambda entry, body, headers: (seen.update(body), _Captured())[1])
    assert c.chat(_entry(thinking=True, thinking_effort="low"), [{"role": "user", "content": "x"}]).ok
    assert seen["reasoning_effort"] == "low"
    assert "enable_thinking" not in seen          # 两个开关同时发是自相矛盾


def test_upstream_rejecting_the_switch_degrades_instead_of_dying(monkeypatch):
    """有些上游不认 enable_thinking：摘掉重试一次，思考关不掉但整档不能变 400。"""
    logs = []
    bodies = []
    c = OpenAICompatClient(log=lambda *a: logs.append(" ".join(str(x) for x in a)))

    def fake_open(entry, body, headers):
        bodies.append(dict(body))
        if len(bodies) == 1:
            raise urllib.error.HTTPError(
                "http://x", 400, "Bad Request", {},
                io.BytesIO(b'{"error":{"message":"Unrecognized request argument: enable_thinking"}}'))
        return _Captured("降级也能回")

    monkeypatch.setattr(c, "_open", fake_open)
    r = c.chat(_entry(thinking=False), [{"role": "user", "content": "在吗"}])
    assert r.ok and r.text == "降级也能回"
    assert len(bodies) == 2 and "enable_thinking" in bodies[0] and "enable_thinking" not in bodies[1]
    assert any("去掉重试" in l for l in logs), logs


def test_other_400_stays_visible_and_does_not_retry(monkeypatch):
    calls = []
    c = OpenAICompatClient(log=lambda *a: None)

    def fake_open(entry, body, headers):
        calls.append(body)
        raise urllib.error.HTTPError("http://x", 400, "Bad Request", {},
                                      io.BytesIO(b'{"error":{"message":"rate limit exceeded"}}'))

    monkeypatch.setattr(c, "_open", fake_open)
    r = c.chat(_entry(thinking=False), [{"role": "user", "content": "在吗"}])
    assert not r.ok and "rate limit" in r.error
    assert len(calls) == 1        # 不是"参数不认识"，重试只会再撞一次同样的墙


# ---- 玩家资料：NPC 得知道对面是谁 ----

def test_player_facts_reach_the_prompt(tmp_path):
    """玩家名字/境界进 system，**且必须在最末**。

    位置不是审美：实测同一段提示词，玩家资料夹在中间时模型会说"没听你提过名号"，
    挪到末尾才稳定叫得出名字。所以这条同时钉"有没有"和"在不在末尾"。
    """
    entry = _entry()
    msgs, _dropped, _stats = build_messages(
        entry, "李秋水", [{"role": "user", "text": "在吗"}], "李秋水", {"性别": "女"}, {},
        player_facts={"名字": "檩树", "境界": "元婴"})
    sys_text = msgs[0]["content"]
    assert "名字是檩树" in sys_text and "境界是元婴" in sys_text
    # 末尾 = 后面再没有别的段落（模组志为空时）
    # 末尾那句已经改了口径：称呼随关系、事实不糊弄（2026-12-14 用户指出“不是所有人都会叫名字”）
    assert sys_text.rstrip().endswith("但他追问「我叫什么」时不能否认知道。")


def test_no_player_line_when_facts_are_empty(tmp_path):
    """没探到就不写这一段——空标题会教模型去编一个身份。"""
    entry = _entry()
    msgs, _d, _s = build_messages(entry, "李秋水", [{"role": "user", "text": "在吗"}],
                                  "李秋水", {}, {}, player_facts={})
    assert "对面这位 · 就是此刻与你说话的人" not in msgs[0]["content"]


def test_service_actually_forwards_player_facts(tmp_path):
    """**走 service.reply 这条真路径**再断言一次。

    为什么需要重复一条：`build_messages` 单测是绿的，但 `LLMService.reply` 里曾经
    漏传 `player_facts`——于是游戏里那一行从没进过提示词，NPC 答不出玩家名字，
    而所有单测都绿。这种"接线断在中间层"的洞，只有从入口调一次才看得见。
    """
    stub = StubClient(text="在。")
    reg = ModelRegistry(path=tmp_path / "models.json", keys_path=tmp_path / "keys.json",
                        log=lambda *a: None, seed=[{"id": "m", "label": "M",
                                                    "base_url": "http://x/v1", "model": "m",
                                                    "context_window": 32768, "needs_key": False}])
    svc = LLMService(reg, log=lambda *a: None, client=stub)
    svc.reply("李秋水", [{"role": "user", "text": "我叫什么？"}], "李秋水", {"性别": "男"},
              player_facts={"名字": "檩树"})
    sent = stub.calls[-1]
    assert "名字是檩树" in sent[0]["content"], "玩家资料没到模型那边"


def test_presence_penalty_is_sent_by_default(monkeypatch):
    """反“问第二遍、答一模一样”：光靠提示词压不住，参数层面也要压。

    0.5 是试出来的中间值；档位里写 presence_penalty=0 可以关掉（老上游不认这个字段）。
    """
    seen = {}
    c = OpenAICompatClient(log=lambda *a: None)
    monkeypatch.setattr(c, "_open", lambda entry, body, headers: (seen.update(body), _Captured())[1])
    c.chat(_entry(), [{"role": "user", "content": "在吗"}])
    assert seen.get("presence_penalty") == 0.5


def test_presence_penalty_can_be_switched_off_per_model(monkeypatch):
    seen = {}
    c = OpenAICompatClient(log=lambda *a: None)
    monkeypatch.setattr(c, "_open", lambda entry, body, headers: (seen.update(body), _Captured())[1])
    c.chat(_entry(presence_penalty=0), [{"role": "user", "content": "在吗"}])
    assert "presence_penalty" not in seen


def test_upstream_rejecting_penalty_degrades_too(monkeypatch):
    """上游不认 presence_penalty 时，和 enable_thinking 一样摘掉重试，不能整档变 400。"""
    bodies = []
    c = OpenAICompatClient(log=lambda *a: None)

    def fake_open(entry, body, headers):
        bodies.append(dict(body))
        if len(bodies) == 1:
            raise urllib.error.HTTPError("http://x", 400, "Bad Request", {},
                io.BytesIO(b'{"error":{"message":"Unrecognized request argument: presence_penalty"}}'))
        return _Captured("照常回")

    monkeypatch.setattr(c, "_open", fake_open)
    r = c.chat(_entry(), [{"role": "user", "content": "在吗"}])
    assert r.ok and r.text == "照常回"
    assert "presence_penalty" in bodies[0] and "presence_penalty" not in bodies[1]


def test_thinking_budget_is_sent_when_configured(monkeypatch):
    """思考预算：开了思考但不给预算 = 19~29 秒（system 只剩 9 字也一样）。

    真机上就是靠这个参数把“想 4400 字”压到“想 900 字”，延迟回到 2 秒级。
    """
    seen = {}
    c = OpenAICompatClient(log=lambda *a: None)
    monkeypatch.setattr(c, "_open", lambda entry, body, headers: (seen.update(body), _Captured())[1])
    c.chat(_entry(thinking=True, thinking_budget=128), [{"role": "user", "content": "在吗"}])
    assert seen.get("thinking_budget") == 128
    assert "reasoning_effort" not in seen, "有预算时不要再发 effort，两者同时发会打架"


def test_no_budget_means_effort_as_before(monkeypatch):
    seen = {}
    c = OpenAICompatClient(log=lambda *a: None)
    monkeypatch.setattr(c, "_open", lambda entry, body, headers: (seen.update(body), _Captured())[1])
    c.chat(_entry(thinking=True, thinking_effort="low"), [{"role": "user", "content": "在吗"}])
    assert seen.get("reasoning_effort") == "low" and "thinking_budget" not in seen
