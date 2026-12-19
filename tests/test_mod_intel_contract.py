"""契约：模组情报接到大脑分派层的形状（提示词线）。

分三段：协议帧、hub 分派（跑真 hub）、工具按级裁剪。
C# 侧的接线契约等面板落地后补在同文件末尾，别另开一个文件——同一件事的回归应该一起红。

有一条是防"顺手优化"：**mod_intel 不进 boot**。面板打开才要数据；塞进 boot 会让每局开局
多推一屏模组，还会打破另外两条线按帧序列断言的测试（他们刚为 `categories` 各加过一项）。
"""
from __future__ import annotations

import pytest

import re
from pathlib import Path

from brain.llm.base import Reply
from brain.storage.mod_intel_store import DISCIPLINE_TAIL, HIDDEN, PUBLIC, RUMOR, ModIntelStore
from brain.prompts.store import PromptStore
from brain.tools import mod_intel_tools, registry
from brain.transport import protocol
from brain.transport.hub import BrainHub
from brain.transport.rpc import intel

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def wired(tmp_path):
    """把 rpc 模块那份单例换成临时文件，测完还原——它模拟的是进程级装配。"""
    st = ModIntelStore(path=tmp_path / "mod_intel.json")
    saved = intel._store
    saved_tools = mod_intel_tools._store      # 还原它：C4 之后 system 尾部读的就是这个单例
    intel._store = st
    registry.clear()
    mod_intel_tools.install(st)
    hub = BrainHub(log=lambda *a, **k: None,
                   prompts=PromptStore(root=tmp_path / "prompts", log=lambda *a, **k: None))
    yield hub, st
    intel._store = saved
    mod_intel_tools._store = saved_tools
    registry.clear()


def _one(hub, frame):
    out = hub.handle(frame)
    hits = [f for f in out if f.get("event") == protocol.EV_MOD_INTEL]
    assert len(hits) == 1, f"每条 intel 请求必须回恰好一帧面板数据，实到 {len(out)} 帧"
    return hits[0]


# ---- 协议 ----

def test_intel_requests_and_chrome_frame():
    for make, method in [
        (lambda: protocol.mod_intel_toggle(True), protocol.REQ_MOD_INTEL_TOGGLE),
        (lambda: protocol.mod_intel_save([{"name": "甲"}]), protocol.REQ_MOD_INTEL_SAVE),
        (lambda: protocol.mod_intel_list(), protocol.REQ_MOD_INTEL_LIST),
        (lambda: protocol.mod_intel_level("甲", "hidden"), protocol.REQ_MOD_INTEL_LEVEL),
    ]:
        f = make()
        assert f["type"] == "request" and f["method"] == method
    ev = protocol.mod_intel([], False, False)
    assert ev["event"] == protocol.EV_MOD_INTEL and protocol.is_chrome(ev), "面板数据不许进消息流"


def test_intel_frame_distinguishes_unscanned_from_empty():
    """「还没扫」和「扫了没装」是两种下一步，界面不能只靠列表长度区分。"""
    a = protocol.mod_intel([], True, False)
    b = protocol.mod_intel([], True, True)
    assert a["scanned"] is False and b["scanned"] is True and not b["mods"]


# ---- hub 分派 ----

def test_hub_dispatches_toggle_save_list_level(wired):
    hub, st = wired
    assert _one(hub, protocol.mod_intel_toggle(True))["enabled"] is True
    got = _one(hub, protocol.mod_intel_save([
        {"name": "轻功补丁", "desc": "让轻功多一段空中冲刺"},
        {"name": "自动炼丹", "desc": "一键产出九转金丹"},
    ]))
    assert got["scanned"] is True and len(got["mods"]) == 2
    assert _one(hub, protocol.mod_intel_level("自动炼丹", HIDDEN))["mods"]
    assert st.level_of("自动炼丹") == HIDDEN
    back = _one(hub, protocol.mod_intel_list())
    assert {m["name"] for m in back["mods"]} == {"轻功补丁", "自动炼丹"}, "面板要看得见保密档"


def test_every_intel_reply_carries_a_visible_note(wired):
    """改完必须有话说：空回执在真机上等于"点了没反应"。"""
    hub, _ = wired
    assert _one(hub, protocol.mod_intel_toggle(True))["note"]
    bad = _one(hub, protocol.mod_intel_level("轻功补丁", "secret"))
    assert bad["note"], "非法可见级要说一句，且不许改"


def test_bad_shape_items_are_reported_not_swallowed(wired):
    """真机就这么空过一次：双手发来的条目不是字典（JSON 序列化退化成类型名字符串），
    存储层静默跳过后界面显示"扫到 0 个"，玩家只能以为"我没装模组"。"""
    hub, st = wired
    got = _one(hub, protocol.mod_intel_save(["轻功补丁", {"name": "自动炼丹"}]))
    assert len(got["mods"]) == 1 and "丢弃 1 条" in got["note"], got["note"]


def test_unknown_frame_still_falls_through(wired):
    """注册表只认自己那四条；别的帧必须交回 hub 的"未知帧"兜底，不能被吞成空列表。"""
    hub, _ = wired
    out = hub.handle({"type": "request", "method": "no_such_thing"})
    assert out and out[0].get("error"), "未知帧要回一条可见 error"


def test_intel_not_pushed_on_boot(wired):
    from brain.view.session import ViewSession
    hub, _ = wired
    frames = ViewSession(hub, log=lambda *a, **k: None).boot()
    assert protocol.EV_MOD_INTEL not in [f.get("event") for f in frames], \
        "boot 里多一帧会打破按帧序列断言的测试，也会让开局凭空推一屏模组"


# ---- 工具按级裁剪 ----

def test_tool_table_survives_the_switch_being_off(wired):
    """关掉开关只让执行硬拒，**不摘工具表**：摘表会改提示词前缀 → 整段上下文缓存失效。"""
    hub, st = wired
    st.set_enabled(False)
    assert "query_mod_intel" in registry.table()
    got = registry.execute("query_mod_intel", {})
    assert got["success"] is False and "没让我" in got["error"]


def test_tool_clips_by_level(wired):
    hub, st = wired
    st.set_enabled(True)
    st.replace_mods([{"name": "共识款", "desc": "画得更细的网格"},
                     {"name": "传闻款", "desc": "一键产出九转金丹"},
                     {"name": "保密款", "desc": "其实是修改器"}])
    st.set_level("共识款", PUBLIC)
    st.set_level("保密款", HIDDEN)
    rows = registry.execute("query_mod_intel", {})["data"]["mods"]
    names = [r["name"] for r in rows]
    assert "保密款" not in names, "保密档要像不存在，且不提示有东西被藏"
    rumor = [r for r in rows if r["name"] == "传闻款"][0]
    assert "desc" not in rumor and rumor["visibility"] == RUMOR, "听过名字 ≠ 知道功能"
    assert [r for r in rows if r["name"] == "共识款"][0]["desc"]


def test_tool_fuzzy_match_asks_instead_of_guessing(wired):
    hub, st = wired
    st.set_enabled(True)
    st.replace_mods([{"name": "炼丹助手"}, {"name": "炼丹大师"}])
    got = registry.execute("query_mod_intel", {"mod": "炼丹"})
    assert got["success"] and len(got["data"]["candidates"]) == 2, "多个像的要给候选，别自己挑一个编"
    miss = registry.execute("query_mod_intel", {"mod": "没这个东西"})
    assert miss["success"] is False and "没听过" in miss["error"]


# ---- C# 接线（钉机制不钉像素；观感以真机为准，见 tests/README.md 口径）----

def _src(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


PANEL_CS = _src("csharp/ui/ModIntelPanel.cs")
MENU_CS = _src("csharp/ui/MenuPanel.cs")
PAINTER_CS = _src("csharp/ui/Painter.cs")
PROTO_CS = _src("csharp/bridge/Protocol.cs")
PROBE_CS = _src("csharp/GameAdapter/ModIntelProbe.cs")


def test_protocol_cs_has_intel_frames():
    """两侧键名必须一字不差：exe 落后一版时帧会被静默吞（旧项目栽过）。"""
    for c in ("EvModIntel", "ReqModIntelToggle", "ReqModIntelSave",
              "ReqModIntelList", "ReqModIntelLevel", "ReqModIntelImport"):
        assert c in PROTO_CS, c
    for m in ("ModIntelToggle", "ModIntelList", "ModIntelSave", "ModIntelLevel",
              "ModIntelImport"):
        assert "public static string " + m + "(" in PROTO_CS, m


def test_probe_reads_the_probed_shape_not_a_guess():
    """ceildump 实测过 `g.mod.modDatas` 是 `List<ModProject.ProjectData>`，
    字段就叫 name/desc/author/ver。旧版那套"试一堆候选名再缓存"在这里不需要，
    留着只会让人以为形状没定。"""
    assert 'NpcProbe.Static("mod")' in PROBE_CS
    assert '"modDatas"' in PROBE_CS and '"projectData"' in PROBE_CS
    assert '"modName"' not in PROBE_CS, "别再退回猜字段名的写法"
    assert "IsSelf(" in PROBE_CS, "自己不能算进别人的模组清单"


def test_menu_wires_the_page_in_four_places():
    """入口、每帧泵、ESC 层序、关面板链——少一处就是"能打开但退不掉"或"扫描卡在半路"。"""
    assert "public sealed partial class MenuPanel" in MENU_CS
    assert 'Row("模组情报", 2, ToggleIntel);' in MENU_CS
    assert "RowH * 3 + Pad * 2" in MENU_CS, "菜单三行，高度必须跟着行数走"
    assert "_intel != null" in MENU_CS                       # ToggleMenu 的互斥守卫
    assert "IntelTick();      // 模组扫描一段一帧泵" in MENU_CS
    assert "if (_intel != null) { CloseIntel(); return true; }" in MENU_CS
    assert "CloseIntel();" in MENU_CS[MENU_CS.index("public void CloseMenu()"):]


def test_painter_dispatches_the_intel_frame():
    """回帧入口只此一行；面板自己拿不到链路。"""
    assert "if (f.Kind == Protocol.EvModIntel) { _menu.TakeModIntel(f); return; }" in PAINTER_CS

def test_intel_page_fits_the_card():
    """版面预算必须算得出来。今天已经在三条线上各撞过一次"内容挤出卡片"，
    这条把 y 光标从源码里抠出来求和，谁加一行、放大一档就会红。"""
    def body(fn):
        # 按"下一个成员声明"切；按大括号切会被方法体里的 if 块截断
        m = re.search(r"private void " + fn + r"\(", PANEL_CS)
        nxt = re.search("\n        private ", PANEL_CS[m.end():])
        return PANEL_CS[m.end():m.end() + nxt.start()]

    build = body("BuildIntel")
    start = int(re.search(r"int y = (\d+)", build).group(1))
    # 头部按钮行之后分两支：扫描中的进度条 vs 一句提示。取更高的那支。
    head_gap = int(re.findall(r"y \+= (\d+);", build)[0])
    scan_gap = int(re.search(r"Bar\(_intel[^\n]*\n(?:[^\n]*\n){0,3}[^\n]*y \+= (\d+);",
                             build).group(1))
    step = max(int(n) for n in re.findall(r"y \+= (\d+);", body("BuildIntelList")) if int(n) < 40)
    per = int(re.search(r"IntelPerPage = (\d+)", PANEL_CS).group(1))
    page = max(int(n) for n in re.findall(r"y \+= (\d+);", body("BuildIntelPage")))
    levels = max(int(n) for n in re.findall(r"y \+= (\d+);", body("BuildIntelLevels")))
    imp = max(int(n) for n in re.findall(r"y \+= (\d+);", body("BuildIntelImport")))

    left = start + head_gap + scan_gap + step * per + page + levels + imp
    assert left <= 560, f"满页 {per} 行 + 定级要 {left}px，卡片只有 560px（余量 {560 - left}）"

    # 简介是右栏，不是清单下面那一块：高度必须由卡片底算出来，且不占左栏的 y 预算
    assert "private void BuildIntelSide(int top)" in PANEL_CS
    side = body("BuildIntelSide")
    assert "SetH - " in side, "右栏高度要由卡片底算，写死一小块就又溢出去了"
    assert "BuildIntelDetail" not in PANEL_CS, "简介不许搬回清单下面"
    assert "BuildIntelSide(bodyY);" in build and "BuildIntelLevels(ref y);" in build

    # 卡片自己也得装得进主面板，否则右栏那 348px 是被裁掉的那栏
    intel_w = float(re.search(r"IntelW = (\d+)f", PANEL_CS).group(1))
    panel_w = float(re.search(r"PanelW = (\d+)f", PAINTER_CS).group(1))
    assert intel_w + 32 <= panel_w, f"这一页宽 {intel_w} + 边距 > 主面板 {panel_w}"


def test_levels_row_always_makes_room_below_it():
    """真机重叠过：没选中任何一行时，定级那一格提前 return 却没推进 y，
    于是「导入扩展世界观」的按钮正好压在"选一行看它的说明"那行字上。"""
    body = PANEL_CS[PANEL_CS.index("private void BuildIntelLevels("):]
    body = body[:body.index(chr(10) + "        }")]
    first_ret = body.index("return;")
    assert "y += 34;" in body[:first_ret], "提前返回的那一支也要推进 y"


def test_intel_refresh_repaints_instead_of_rebuilding_the_card():
    """真机栽过：扫描每段刷一次，而刷新是"销毁卡片再 Card()"——
    Card() 会再压一层黑背板并把淡入从 alpha 0 重放，五次叠下来整个面板黑在玩家眼前。
    所以钉两件事：Card() 自己先收旧背板；刷新只清内容不重造卡片。"""
    card = MENU_CS[MENU_CS.index("private RectTransform Card("):]
    card = card[:card.index("\n        }")]
    assert "DropCard();" in card, "叠层前必须先释放上一张背板"
    assert card.index("DropCard();") < card.index("_scrim = UiKit.MakeButton"), "顺序反了等于没收"

    refresh = PANEL_CS[PANEL_CS.index("private void RefreshIntel()"):]
    refresh = refresh[:refresh.index("\n        }")]
    assert "Destroy(_intel.gameObject)" not in refresh, "刷新不许重造卡片"
    assert "PaintIntel();" in refresh and "Clear(_intel);" in PANEL_CS, "只重画内容"


def test_opening_the_panel_rescans_by_itself():
    """"动态"的落点：玩家换完模组不该还得想起来点按钮。开屏先画旧清单（不留白），
    紧接着自动扫一遍；回执由大脑说"新增/移除/一致"，所以重复扫不会让人误会。"""
    toggle = MENU_CS if "ToggleIntel" not in PANEL_CS else PANEL_CS
    body = toggle[toggle.index("private void ToggleIntel()"):]
    body = body[:body.index("\n        }")]
    assert "AskIntelList();" in body and "BeginScan();" in body, "开屏既要先画旧清单也要自动扫"
    assert body.index("AskIntelList();") < body.index("BeginScan();"), "先出内容再扫，别让玩家看空白"


def test_rescan_note_says_what_changed(wired):
    hub, _ = wired
    _one(hub, protocol.mod_intel_save([{"name": "轻功补丁"}, {"name": "自动炼丹"}]))
    got = _one(hub, protocol.mod_intel_save([{"name": "自动炼丹"}, {"name": "新装的那个"}]))
    assert "新增 新装的那个" in got["note"] and "移除 轻功补丁" in got["note"], got["note"]
    same = _one(hub, protocol.mod_intel_save([{"name": "自动炼丹"}, {"name": "新装的那个"}]))
    assert "和上次一致" in same["note"], "没变也要说一句，否则分不清"


# ---- 导入扩展世界观（用户 14:5x 点名的那条）----

class _Models:
    """只测"发什么、写哪儿"，不测模型。"""

    def active(self):
        return {"id": "m1", "label": "测试档"}

    def ready(self, entry):
        return True, ""

    def key_for(self, mid):
        return "sk-test"


class _Client:
    def __init__(self, text):
        self.text = text
        self.sent = []
        self._timeout = 200.0      # 够长，免得测试里又去新建一份真客户端

    def chat(self, entry, msgs, key):
        self.sent.append(msgs)
        return Reply(text=self.text)


def _wire(hub, text):
    from types import SimpleNamespace
    c = _Client(text)
    hub._models = _Models()
    hub._engine = SimpleNamespace(_models=None, _client=c)
    return c


GOOD = "- 身法通则：踏空可行，练至深处能于崖壁间连踏三步。\n- 丹房异录：炉火忽作青色，出丹倍增。"


def test_import_appends_and_never_overwrites(wired):
    """用户原话：「写入方式是在文本末尾接着写，不管前面有没有」——
    覆盖掉玩家自己写的私设是这个功能最不能犯的错。"""
    hub, st = wired
    ps = hub._store()
    ps.write("world.extend", "我自己写的私设：本宗以剑入道。")
    st.set_enabled(True)
    st.replace_mods([{"name": "轻功补丁", "desc": "多一段空中冲刺"}])
    _wire(hub, GOOD)
    got = _one(hub, protocol.mod_intel_import(["轻功补丁"]))
    now = ps.text("world.extend")
    assert now.startswith("我自己写的私设：本宗以剑入道。"), now
    assert "本机模组改写" in now and "身法通则" in now, now
    assert "追加" in got["note"] and "一个字没动" in got["note"], got["note"]


def test_import_sends_a_task_system_not_a_persona(wired):
    """真机第一版走 reply()，system 里带人设 + 聊天方式，模型直接接话说
    「传音阵纹已接，阁下唤我何事？」。这条钉住：第一条消息是任务说明，不是角色。"""
    hub, st = wired
    st.set_enabled(True)
    st.replace_mods([{"name": "轻功补丁", "desc": "多一段空中冲刺"}])
    c = _wire(hub, GOOD)
    _one(hub, protocol.mod_intel_import(["轻功补丁"]))
    msgs = c.sent[0]
    assert msgs[0]["role"] == "system"
    assert "不是任何角色" in msgs[0]["content"]
    assert "轻功补丁" in msgs[1]["content"]


def test_import_respects_the_three_levels(wired):
    """保密档连素材都不该出现；传闻档只给名字——把说明也喂进去就等于替玩家吹了。"""
    hub, st = wired
    st.set_enabled(True)
    st.replace_mods([{"name": "共识款", "desc": "画得更细的网格"},
                     {"name": "传闻款", "desc": "一键产出九转金丹"},
                     {"name": "保密款", "desc": "其实是修改器"}])
    st.set_level("共识款", PUBLIC)
    st.set_level("保密款", HIDDEN)
    c = _wire(hub, GOOD)
    _one(hub, protocol.mod_intel_import(["共识款", "传闻款"]))
    task = c.sent[0][1]["content"]
    assert "保密款" not in task, "保密档要连素材都不进"
    assert "画得更细的网格" in task
    assert "只听过名字" in task and "一键产出九转金丹" not in task


def test_a_greeting_never_reaches_the_settings_doc(wired):
    """就是真机坏掉的那次回话：它既没生成内容、又不像正文，必须挡在写盘之前。"""
    hub, st = wired
    ps = hub._store()
    ps.write("world.extend", "我自己写的私设。")
    st.set_enabled(True)
    st.replace_mods([{"name": "甲", "desc": "乙"}])
    _wire(hub, "传音阵纹已接，阁下唤我何事？且缓缓道来，我在听。")
    got = _one(hub, protocol.mod_intel_import(["甲"]))
    assert "不像设定" in got["note"], got["note"]
    assert ps.text("world.extend") == "我自己写的私设。", "被挡下就一个字都不该写"


def test_generation_gets_a_longer_timeout_than_chat(wired):
    """聊天 60s 到点就断是对的；写一段设定不是。真机第一次导入就是 60s TimeoutError。"""
    from types import SimpleNamespace

    from brain.transport.rpc import intel
    hub, _ = wired
    slow = SimpleNamespace(_timeout=intel.GEN_TIMEOUT)
    assert intel._gen_client(hub, SimpleNamespace(_client=slow)) is slow, "够长就别另建"
    got = intel._gen_client(hub, SimpleNamespace(_client=SimpleNamespace(_timeout=60.0)))
    assert got._timeout >= intel.GEN_TIMEOUT, "聊天那份 60s 的客户端不能拿来写文档"


def test_import_says_so_when_there_is_no_model(wired):
    """没档位 / 没清单 / 模型回了空，三种都要回一句人话，不许静默。"""
    hub, st = wired
    got = _one(hub, protocol.mod_intel_import(["甲"]))        # 还没扫过
    assert "重新扫描" in got["note"], got["note"]
    st.set_enabled(True)
    st.replace_mods([{"name": "甲"}])
    hub._models = None
    hub._engine = None
    got = _one(hub, protocol.mod_intel_import(["甲"]))
    assert "模型档位" in got["note"], got["note"]
    _wire(hub, "")                                     # 模型回了空
    got = _one(hub, protocol.mod_intel_import(["甲"]))
    assert "没生成出来" in got["note"], got["note"]


def test_import_never_writes_on_a_single_click():
    """用户点名：「不会立刻导入，而是给玩家一个选择」。所以 BeginImport 只进勾选态，
    真正发帧的是 ConfirmImport，且默认一个都不选。"""
    def fn(name):
        b = PANEL_CS[PANEL_CS.index("private void " + name + "("):]
        return b[:b.index(chr(10) + "        }")]

    begin = fn("BeginImport")
    assert "_intelPicking = true;" in begin and "_intelPicked.Clear();" in begin
    assert "_send(Protocol.ModIntelImport" not in begin, "点一下就该只进勾选态，不许直接发"

    conf = fn("ConfirmImport")
    assert "if (_intelImporting) return;" in conf, "生成中再点要挡住：追加两次就是两段"
    assert "_send(Protocol.ModIntelImport(names))" in conf
    assert "_intelPicked.Count == 0" in conf, "一个都没勾不许发帧"
    assert "_intelPicked.Add(r.Name)" in fn("PickMany"), "「全选」要连其它页一起勾上"
    assert "_intelPicked.Clear();" in fn("PickMany"), "「多选」是清空逐个挑"

    for anchor in ("public void TakeModIntel", "private void CloseIntel"):
        tail = PANEL_CS[PANEL_CS.index(anchor):]
        assert "_intelPicking = false;" in tail[:900], anchor


def test_only_picked_mods_reach_the_model(wired):
    """勾选就是"这几个写进去"：没勾的那条连素材都不该出现。"""
    hub, st = wired
    st.set_enabled(True)
    st.replace_mods([{"name": "甲", "desc": "甲的说明"}, {"name": "乙", "desc": "乙的说明"}])
    st.set_level("甲", PUBLIC)      # 默认是传闻档，传闻本来就不该带说明
    c = _wire(hub, GOOD)
    _one(hub, protocol.mod_intel_import(["甲"]))
    task = c.sent[0][1]["content"]
    assert "甲的说明" in task and "乙" not in task, task


def test_long_descriptions_are_compressed_away(wired):
    """素材得压：立绘类模组的 desc 是几百字公告（真机就有群号、教程说明那一整段），
    全喂进去既慢、又让模型照着抄公告而不是写设定。"""
    hub, st = wired
    st.set_enabled(True)
    st.replace_mods([{"name": "长贴", "desc": "群号" + ("0" * 400)}])
    st.set_level("长贴", PUBLIC)
    c = _wire(hub, GOOD)
    _one(hub, protocol.mod_intel_import(["长贴"]))
    task = c.sent[0][1]["content"]
    assert "群号" in task and "…" in task
    assert len(task) < 400, f"素材没压住，喂了 {len(task)} 字"


def test_source_budget_stops_before_it_gets_slow(wired):
    from brain.transport.rpc import intel
    hub, st = wired
    st.set_enabled(True)
    st.replace_mods([{"name": "款" + str(i).zfill(2), "desc": "说" * 60} for i in range(40)])
    for i in range(40):
        st.set_level("款" + str(i).zfill(2), PUBLIC)
    src, n_pub, n_rumor, cut = intel.import_source(st)
    assert cut > 0, "40 条长说明还全带上，就是让模型慢慢读"
    assert len(src) <= intel.IMPORT_BUDGET + 80, len(src)


def test_the_check_box_reads_at_a_glance():
    """真机反馈「这个√不够明显」：细描边配细字形在浅底上等于没画。
    钉的是对比手段——勾上时整格填强调色、勾用反色，靠底色而不是靠笔画粗细。"""
    assert "picked ? t.Accent : t.Row" in PANEL_CS, "勾选格要有实心/空心两种底色"
    assert "UiKit.InkOn(t.Accent)" in PANEL_CS, "勾的颜色要跟着格子底色取反"
    assert 'MakeText("Tk" + i, _intel, "√", 19f' in PANEL_CS, "字号别缩回看不见的那档"


# ---- C4「模组志」注入 system（傍晚清单里剩的最后一处）----

@pytest.fixture
def bound(tmp_path):
    """只动工具层那份单例：C4 之后"下一句里有没有模组志"取决于它，
    不还原的话，后跑的提示词测试会看见上一位留下的模组志。"""
    st = ModIntelStore(path=tmp_path / "intel.json")
    saved = mod_intel_tools._store
    mod_intel_tools._store = st
    ps = PromptStore(root=tmp_path / "prompts", log=lambda *a, **k: None)
    yield st, ps
    mod_intel_tools._store = saved


def _sys(ps, **kw):
    from brain.prompts.dialogue import system_prompt
    return system_prompt("李秋水", "9", store=ps, **kw)


def test_the_mod_book_sits_at_the_very_end(bound):
    """钉位置不钉字数：模组志是 system 里唯一会被"重扫 / 改某个模组的可见级"打穿的段，
    必须排在 persona.suffix 之后、且整段收尾是自律尾。放前面 = 一次重扫废掉后面所有人设段的缓存。"""
    st, ps = bound
    ps.write("persona.suffix", "所有没档案的人都按这段说话。")
    st.set_enabled(True)
    st.replace_mods([{"name": "身法通则", "desc": "踏空可行，能于崖壁连踏三步。"}])
    out = _sys(ps)
    assert "模组志" in out
    assert out.index("所有没档案的人都按这段说话。") < out.index("模组志")
    assert out.rstrip().endswith(DISCIPLINE_TAIL.strip()), "自律尾不能被挤出末尾"


def test_rumor_description_stays_out_of_the_real_chain(bound):
    """清单点名的判据：**传闻级只列名字**。这条从 system_prompt 走，不是单测 summary()——
    注入链上任何一环换成 list_mods()/brief() 都会让它红。"""
    st, ps = bound
    st.set_enabled(True)
    st.replace_mods([{"name": "身法通则", "desc": "踏空可行。"}])   # 默认档 = 传闻
    out = _sys(ps)
    assert "身法通则" in out and "踏空可行" not in out


def test_hidden_mod_leaves_no_trace_in_the_prompt(bound):
    st, ps = bound
    st.set_enabled(True)
    st.replace_mods([{"name": "甲", "desc": "一号。"}, {"name": "乙", "desc": "二号。"}])
    st.set_level("乙", HIDDEN)
    st.set_level("甲", PUBLIC)
    out = _sys(ps)
    assert "甲" in out
    assert "乙" not in out, "保密档要整条消失，连「它被藏了」都不提示"


def test_the_switch_off_removes_the_whole_segment(bound):
    """玩家关掉开关 = 一个字都不进上下文（不是"进去了但别说了"）。"""
    st, ps = bound
    st.set_enabled(True)
    st.replace_mods([{"name": "甲", "desc": "一号。"}])
    st.set_level("甲", PUBLIC)
    assert "模组志" in _sys(ps)
    st.set_enabled(False)
    assert "模组志" not in _sys(ps)


def test_nothing_to_said_leaves_no_stray_heading(bound):
    """没扫过 / 情报层压根没装配：system 要**和没这个功能时逐字相同**。
    留一个空标题比不留更坏——模型会以为存在一份看不到的设定。"""
    st, ps = bound
    st.set_enabled(True)
    assert _sys(ps) == ps.compose("李秋水", "9")     # 扫过之前
    assert not _sys(ps).endswith("\n") and "\n\n\n" not in _sys(ps), "空段不许留个空行占位"
    st.replace_mods([{"name": "甲", "desc": "一号。"}])
    st.set_level("甲", HIDDEN)                        # 全保密也算没东西可说
    assert _sys(ps) == ps.compose("李秋水", "9")
    mod_intel_tools._store = None                     # 模拟 braind 没调 bind
    try:
        assert _sys(ps) == ps.compose("李秋水", "9")
    finally:
        mod_intel_tools._store = st


def test_the_chat_path_carries_it_not_just_system_prompt(bound):
    """C4 真正的验收点是"发出去的那条 system 带着它"：build_messages 是聊天的唯一入口，
    它拿的是别的拼装函数就等于是注入给一个不存在的调用点。"""
    from brain.llm.context import build_messages
    st, ps = bound
    st.set_enabled(True)
    st.replace_mods([{"name": "身法通则", "desc": "踏空可行。"}])
    msgs, _dropped, _stats = build_messages({"context_window": 200000}, "李秋水",
                                            [{"role": "user", "text": "你可知我装了啥"}],
                                            "9", store=ps)
    assert "模组志" in msgs[0]["content"]
    assert "身法通则" in msgs[0]["content"]
