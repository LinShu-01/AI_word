"""Phase 2 · 声明式动作清单（用户可编辑 + 坏了不崩 + 升级不冲手改）。"""
import json

from brain.actions.registry import FILE_VERSION, SEED_ACTIONS, ActionRegistry


def _reg(tmp_path, text=None, logs=None):
    path = tmp_path / "actions.json"
    if text is not None:
        path.write_text(text, encoding="utf-8")
    logs = logs if logs is not None else []
    return ActionRegistry(path=path, log=lambda *a: logs.append(" ".join(str(x) for x in a))), logs, path


def test_first_run_writes_an_editable_file(tmp_path):
    reg, logs, path = _reg(tmp_path)
    assert path.exists(), "首次运行没写出可编辑清单"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["version"] == FILE_VERSION
    assert [a["key"] for a in data["actions"]] == [a["key"] for a in SEED_ACTIONS]
    assert any("首次运行" in l for l in logs)


def test_user_added_action_shows_up(tmp_path):
    mine = {"version": FILE_VERSION, "actions": [
        {"key": "gift_pick", "label": "赠送", "icon": "gift", "mode": "panel"},
        {"key": "tao", "label": "论道", "icon": "book", "mode": "message", "target": "npc",
         "text": "今日想论道。", "mine": True},
    ]}
    reg, _, path = _reg(tmp_path, json.dumps(mine, ensure_ascii=False))
    assert reg.get("tao") and reg.get("tao")["label"] == "论道"
    assert reg.keys()[:2] == ["gift_pick", "tao"], reg.keys()


def test_user_edit_is_not_overwritten_by_seed(tmp_path):
    """用户改过内置项 → 保留用户的；其余内置项补齐（升级要有新动作，但不能冲掉手改）。"""
    mine = {"version": FILE_VERSION, "actions": [
        {"key": "spar", "label": "比划两下", "icon": "sword", "mode": "message", "text": "来比划两下。"},
    ]}
    reg, logs, path = _reg(tmp_path, json.dumps(mine, ensure_ascii=False))
    assert reg.get("spar")["label"] == "比划两下"
    assert "lundao" in reg.keys() and "team" in reg.keys(), reg.keys()
    assert any("内置动作补齐" in l for l in logs)
    assert json.loads(path.read_text(encoding="utf-8"))["actions"][0]["label"] == "比划两下", "文件被回写覆盖"


def test_bad_entry_drops_only_that_row(tmp_path):
    mine = {"version": FILE_VERSION, "actions": [
        {"key": "ok1", "label": "能用", "mode": "message", "text": "行"},
        {"key": "no_mode", "label": "没模式"},
        {"key": "bad_mode", "label": "怪模式", "mode": "teleport", "text": "x"},
        {"key": "no_text", "label": "光说不动", "mode": "message"},
        {"key": "", "label": "没 key", "mode": "message", "text": "x"},
        {"mode": "message", "text": "整条不是对象"},
    ]}
    reg, logs, _ = _reg(tmp_path, json.dumps(mine, ensure_ascii=False))
    assert "ok1" in reg.keys()
    assert not any(k in reg.keys() for k in ("no_mode", "bad_mode", "no_text"))
    # 未知 mode 必须丢：留着就是在盒里摆一个点了没反应的死按钮（第 6 条整行没 key，也算丢弃）
    assert len([l for l in logs if "丢弃" in l]) == 5, logs


def test_broken_json_falls_back_but_keeps_the_file(tmp_path):
    reg, logs, path = _reg(tmp_path, "{ 这不是 JSON ")
    assert reg.get("lundao"), "坏清单应退回内置种子"
    assert any("清单读失败" in l for l in logs), logs
    assert path.read_text(encoding="utf-8") == "{ 这不是 JSON ", "坏文件被覆写 = 用户手改丢了"


def test_unknown_version_loads_what_it_recognizes(tmp_path):
    future = {"version": FILE_VERSION + 5, "actions": [
        {"key": "still_ok", "label": "照样能用", "mode": "message", "text": "行"},
        {"key": "weird", "label": "新玩法", "mode": "hologram"},
    ]}
    reg, logs, _ = _reg(tmp_path, json.dumps(future, ensure_ascii=False))
    assert any("清单版本" in l for l in logs), logs
    assert reg.get("still_ok") and reg.get("weird") is None


def test_enabled_false_hides_without_erroring(tmp_path):
    mine = {"version": FILE_VERSION, "actions": [
        {"key": "dual", "label": "双修", "mode": "message", "text": "双修", "enabled": False},
        {"key": "team", "label": "组队", "mode": "message", "text": "组队"},
    ]}
    reg, logs, _ = _reg(tmp_path, json.dumps(mine, ensure_ascii=False))
    assert "dual" not in reg.keys()
    assert reg.get("dual") is not None, "只是不显示，动作本身还在（可被别处调用）"
    assert logs == [], logs


def test_enabled_false_hides_without_erroring(tmp_path):
    mine = {"version": FILE_VERSION, "actions": [
        {"key": "dual", "label": "双修", "mode": "message", "text": "双修", "enabled": False},
        {"key": "team", "label": "组队", "mode": "message", "text": "组队"},
    ]}
    reg, logs, _ = _reg(tmp_path, json.dumps(mine, ensure_ascii=False))
    assert "dual" not in reg.keys()
    assert reg.get("dual") is not None, "只是不显示，动作本身还在（可被别处调用）"
    assert not any("丢弃" in l or "读失败" in l for l in logs), logs


def test_unreadable_path_falls_back_without_crashing(tmp_path):
    """路径指向一个目录 → read_text 抛 OSError。清单坏成这样也不能让整个 MOD 起不来。"""
    a_dir = tmp_path / "actions.json"
    a_dir.mkdir()
    reg, logs, _ = _reg(tmp_path)
    reg2 = ActionRegistry(path=a_dir, log=lambda *a: logs.append(" ".join(str(x) for x in a)))
    assert reg2.get("lundao"), "读不出清单时该退回内置种子"
    assert any("清单读失败" in l for l in logs), logs


def test_unwritable_seed_still_runs_in_memory(tmp_path):
    """写种子文件失败（父路径是个文件）→ 只留日志，功能照跑。"""
    blocker = tmp_path / "ro"
    blocker.write_text("占位", encoding="utf-8")
    logs = []
    reg = ActionRegistry(path=blocker / "sub" / "actions.json",
                        log=lambda *a: logs.append(" ".join(str(x) for x in a)))
    assert reg.get("lundao")
    assert any("清单写不出" in l for l in logs), logs
