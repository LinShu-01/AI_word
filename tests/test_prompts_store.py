"""提示词层：用户覆盖 > 出厂默认、热加载、坏键拒绝、拼装顺序，以及 prompt_* 三帧。

钉的是四类会静默出错的事：改了不生效（缓存不按 mtime 复检）、覆盖写到数据根外面
（键名来自界面，不校验就是目录穿越）、保存后界面少一行（清单帧没回推）、
拼出来的 system 少一段（人设为空时兜底不生效）。
"""
import os

from pathlib import Path

from brain.prompts.library import CHAT_STYLE, PARKED, PARKED_KEYS, WORLD_BASIS, parked_text
from brain.prompts.store import (BASE_ALLOWANCE, GROUPS, HARD_TOP, SEEDS, PromptStore)
from brain.transport import protocol
from brain.transport.hub import BrainHub


def _store(tmp_path):
    return PromptStore(log=lambda *a: None, root=tmp_path / "prompts")


def test_default_text_comes_from_seed_and_override_wins(tmp_path):
    st = _store(tmp_path)
    assert st.text("chat.style") == CHAT_STYLE        # 没覆盖 = 出厂那段规矩
    assert not st.is_edited("chat.style")
    assert st.write("chat.style", "只说一句话。") == ""
    assert st.text("chat.style") == "只说一句话。"
    assert st.is_edited("chat.style")


def test_the_page_is_exactly_three_sections(tmp_path):
    """玩家定的口径：提示词只有基础世界观 / 扩展世界观 / 聊天方式三段。
    界面按 GROUPS 渲染分组标题，SEEDS 的 group 落在别处就会凭空多出一栏。"""
    assert [(k, cn) for k, cn in GROUPS] == [("basis", "基础世界观"),
                                             ("extend", "扩展世界观"),
                                             ("chat", "聊天方式")]
    g = {s["key"]: s["group"] for s in SEEDS}
    assert g["world.basis"] == "basis" and g["world.extend"] == "extend"
    for key in ("chat.style", "player.persona", "persona.default", "persona.suffix"):
        assert g[key] == "chat", f"{key} 得收在聊天方式这一组里"
    hub = _hub(tmp_path)
    f = hub.prompts_frame("9")
    assert [gr[0] for gr in f["groups"]] == ["basis", "extend", "chat"]
    assert {it["group"] for it in f["items"] if str(it["key"]).startswith("persona.")} == {"chat"}


def test_factory_basis_is_the_bundled_setting_not_a_sentence(tmp_path):
    """「基础世界观是默认的最高世界观」——出厂就得自带那份八荒设定，
    而不是让玩家自己贴：他不贴就等于模型不懂这个世界（上一轮就是这样）。"""
    st = _store(tmp_path)
    body = st.text("world.basis")
    assert body.startswith("# 八荒世界：基础世界观设定")
    assert 2000 < len(body) < 3400, f"内置这份约 2300 字（原 7719，名录类已挪出），{len(body)} 不对"
    for must in ("练气 → 筑基", "寿元", "琅琊阁", "吞天·饕餮", "白源区", "每局重新显化"):
        assert must in body, f"内置设定缺了「{must}」这一节"
    for gone in ("| 境界 | 寿元上限 |", "葬沙骨", "通灵秘境"):
        assert gone not in body, f"「{gone}」是查表数据，不该每轮发"
    st.write("world.basis", "我改过的")
    assert st.reset("world.basis") == ""
    assert st.text("world.basis") == body, "恢复默认要回到这份全文，不是回到一句话"


def test_extend_rides_along_and_blank_extend_adds_nothing(tmp_path):
    """扩展世界观：填了就跟着基础设定一起进 system，留空就一个字都不占。"""
    st = _store(tmp_path)
    assert "扩展设定" not in st.compose("李秋水", "9")
    st.write("world.extend", "此界另有剑冢，十年一开。")
    sys = st.compose("李秋水", "9")
    assert "此界另有剑冢，十年一开。" in sys
    assert sys.index("八荒世界：基础世界观设定") < sys.index("剑冢") < sys.index("你扮演「")


def test_hot_reload_picks_up_an_out_of_band_edit(tmp_path):
    """玩家用记事本改文件（不走界面），下一句也要生效 —— 这正是按 mtime 自检的意义。"""
    st = _store(tmp_path)
    st.write("world.basis", "原来的说法")
    p = st.path("world.basis")
    p.write_text("外部改过的说法", encoding="utf-8")
    os.utime(p, (p.stat().st_atime, p.stat().st_mtime + 5))
    assert st.text("world.basis") == "外部改过的说法"


def test_reset_falls_back_to_factory_default(tmp_path):
    st = _store(tmp_path)
    st.write("world.basis", "自定义")
    assert st.reset("world.basis") == ""
    assert st.text("world.basis") == SEEDS[0]["default"]
    assert not st.is_edited("world.basis")
    assert st.reset("world.basis") == ""   # 没覆盖文件也算恢复成功，不是错误


def test_bad_keys_are_rejected_not_written(tmp_path):
    st = _store(tmp_path)
    for bad in ("../../evil", "world.basis/../x", "persona." + "x" * 100, "", "sections.identity"):
        assert st.write(bad, "正文") != ""
        assert st.path(bad) is None
    assert list((tmp_path / "prompts").glob("*")) == []


def test_persona_key_accepts_a_game_npc_id(tmp_path):
    """npc_id 来自游戏，中文 id 也要能存（八荒的 id 是数字，但自定义 MOD 的不一定）。"""
    st = _store(tmp_path)
    assert st.write("persona.1730157", "她说话很短") == ""
    assert st.text("persona.1730157") == "她说话很短"
    assert st.npc_ids() == ["1730157"]


def test_compose_order_and_fallbacks(tmp_path):
    st = _store(tmp_path)
    st.write("player.persona", "我是剑修")
    st.write("persona.9", "话少、冷淡")
    st.write("persona.suffix", "永远别提到现实。")
    sys = st.compose("", "9")
    # 不再按空行切段断言：内置那份世界观自己就有很多空行。用位置断言口径更硬。
    assert sys.startswith(SEEDS[0]["default"].strip()[:24]), "基础世界观排在最前"
    assert "关于玩家：我是剑修" in sys
    assert "你扮演「一位八荒世界的修士」：\n话少、冷淡" in sys
    assert sys.endswith("永远别提到现实。")
    assert CHAT_STYLE.strip()[:10] in sys
    assert sys.index(CHAT_STYLE.strip()[:10]) < sys.index("关于玩家") < sys.index("你扮演「")


def test_persona_default_used_when_this_npc_has_no_file(tmp_path):
    st = _store(tmp_path)
    st.write("persona.default", "所有没档案的人都按这段")
    assert "所有没档案的人都按这段" in st.compose("王二", "77")
    st.write("persona.77", "只有他有档案")
    out = st.compose("王二", "77")
    assert "只有他有档案" in out and "所有没档案的人都按这段" not in out


def test_items_put_current_npc_first(tmp_path):
    st = _store(tmp_path)
    st.write("persona.1", "甲")
    st.write("persona.2", "乙")
    rows = st.items("2")
    keys = [r["key"] for r in rows]
    assert keys[:len(SEEDS)] == [s["key"] for s in SEEDS]
    assert keys[len(SEEDS)] == "persona.2"
    assert "persona.1" in keys


# ---- 提示词库 ----


def test_factory_defaults_have_one_home():
    """默认文本只有库这一处。原先世界观在 canon.py、聊天规矩内联在 store.py，改一句语气要翻
    两个文件，而"这段该不该出厂"根本没有地方记着。"""
    src = (Path(__file__).resolve().parents[1] / "brain" / "prompts" / "store.py").read_text(encoding="utf-8")
    # 不再钉死 import 那一行的字面写法（加一段默认文本就会红）；钉"都来自库、且真的接上了"。
    assert "from .library import" in src
    for name in ("CHAT_STYLE", "WORLD_BASIS", "PERSONA_FALLBACK", "PLAYER_PERSONA"):
        assert f'"default": {name}' in src, f"{name} 没有作为出厂默认接进 store.py"
    assert "WORLD_RULES" not in src, "出厂正文不许再内联回 store.py"
    assert len(WORLD_BASIS) > 2000 and len(CHAT_STYLE) > 300


def test_parked_sections_never_reach_the_system_prompt(tmp_path):
    """没接线就写进默认 = 教模型引用它拿不到的东西，模型便照着编；而玩家看穿的正是这种编。
    所以未接线的段只存在库里：不进 system，也不出现在设置页（不给"改了不生效"的框）。"""
    st = _store(tmp_path)
    sys = st.compose("李秋水", "9")
    rows = {r["key"] for r in st.items("9")}
    for p in PARKED:
        assert p["text"].strip() and p["needs"] and p["journal"], f"{p['key']} 缺正文/前提/指针"
        head = p["text"].strip().splitlines()[0].lstrip("# ").strip()
        assert head and head not in sys, f"「{p['label']}」还没接线就进了 system"
        assert p["key"] not in rows, f"未接线段 {p['key']} 出现在设置页上了"


def test_lore_tables_are_parked_not_deleted(tmp_path):
    """2026-12-13 精简出厂世界观：秘境／突破材料／大妖名录三段（4022 字）**挪走**而不是删掉——
    本仓库还没有一次提交，删了就永久没了。既要"每轮不发"，又要"接线那天还在"。"""
    st = _store(tmp_path)
    body = st.compose("李秋水", "9")
    for gone in ("葬沙骨", "通灵秘境", "镇邪峰", "聚气丸", "六尾狐妖"):
        assert gone not in body, f"「{gone}」是查表数据，不该每轮重发"
    lore = parked_text("lore")
    for kept in ("葬沙骨", "通灵秘境", "镇邪峰", "聚气丸", "六尾狐妖"):
        assert kept in lore, f"名录没留在库里（「{kept}」丢了）——这次是当删处理了"
    assert "lore" in PARKED_KEYS


def test_factory_default_needs_no_lean_but_player_tables_still_get_it(tmp_path):
    """精简之后出厂默认里**一张表都没有** ⇒ 出口层 `lean()` 对它是 no-op（一字不丢）。
    lean 仍然要留着：它管的是玩家自己往 `world.basis`/`world.extend` 贴一大张贴图的情况。"""
    from brain.prompts.lean import lean
    assert lean(WORLD_BASIS) == WORLD_BASIS, "出厂默认里不该再有 markdown 表格"
    st = _store(tmp_path)
    st.write("world.basis", "# 我贴的\n\n| 境界 | 寿元 |\n|:---|:---|\n| 练气 | 80 |\n\n正文留着。\n")
    out = lean(st.compose("李秋水", "9"))
    assert "| 境界 | 寿元 |" in out and "80" not in out and "正文留着。" in out


def test_the_narration_rule_is_allowed_but_capped():
    """玩家 16:2x 定的：传音里也要有神态语气，（）作旁白。
    钉三件事：① 旧的"一律不许旁白"确实撤了；② 范围限于**传音露得出来的**，没见面就不许写眉目指尖；
    ③ 有上限（一轮一处、十字内外、别单独成行）——不设上限时模型会模仿自己早先的旁白越写越长。"""
    for ban in ("不用括号演动作", "不旁白", "不许旁白"):
        assert ban not in CHAT_STYLE, f"旧的全面禁令（「{ban}」）还留着，和第四节自相矛盾"
    # “一轮至多一处”已换成更狠的“大多数时候不写、十句里两三句”（2026-12-14 人味调整）：
    # 原句只限数量、不限频率，模型于是每句都来一处，成了盖在话上的印章。
    # 「露得出来的」改成「听得出来的」，并删掉举例里的「传音纹发亮」（2026-12-14 真机）：
    # 那条举例正是教模型说「传音纹…」的源头——8 条回复 8 条带「传音」、7 条以括号开头。
    for must in ("# 四、括号里那点东西", "这层传音里", "听得出来的", "没见过面",
                 "大多数时候不写", "别总搁在开头", "不许拿旁白代替回答"):
        assert must in CHAT_STYLE, f"旁白的规矩缺了「{must}」"
    # 真机实测的两个模板化症状，各钉一条：
    #  ① 8/8 条都在括号里点「传音」开场 → 明令括号里不提"传音"、不许形容玉简阵纹；
    #  ② 7/8 条以括号开头 → 明令不许连着两句带旁白。
    for must in ("括号里别提", "不许连着两句都带旁白"):
        assert must in CHAT_STYLE, f"反模板化的规矩缺了「{must}」"
    # 上限从 1400 提到 1800（2026-12-14，商汤小浣熊）：这一段现在不只装旁白规矩，
    # 还装了「人格一致性」四段（世道 / 你是个什么人 / 对面这个人 / 话是怎么落下来的）。
    # 上限的用意不变——这段每轮都发，不许无限长；真要再加内容，先想能不能并进现有几条。
    # 1840（2026-12-14 二调）：又补了"名字不许糊弄"与"别重复自己刚说的话"两条——
    # 两条都是真机反馈出来的毛病（NPC 说自己记不住玩家名字 / 原样重复上一句）。
    # 2265（2026-12-14 三调）：用户反馈“没有人味”——每句都以旁白开头、句句反问、话太长。
    # 加的是“旁白大多数时候不写 / 说人话 / 正文两句为宜”。上限用意不变：到这儿为止。
    assert len(CHAT_STYLE) < 2400, "这段每轮都发，写到这里为止；再长就先合并同类项"


def test_default_chat_style_promises_nothing_unwired():
    """出厂那份聊天方式里不许出现这些词：它们各自指向一个当前不存在的机制
    （上色/检索/报时/画像/工具/灵压）。整份旧草稿被贴回来时这条会红。"""
    for bad in ("<color", "先查再答", "当前时间", "对方自述", "灵压", "工具"):
        assert bad not in CHAT_STYLE, f"出厂默认里出现了「{bad}」，可那件事还没接线"


def test_chat_style_words_match_the_probe():
    """出厂默认里报给模型的资料名与态度档，必须和双手探来的字面**一模一样**。
    这两处隔着一道进程：模型写成"亲密"而游戏给的是"亲近"，它就永远不会按档说话，
    而且是静默的没有颜色那种失败——日志里看不出任何不对。"""
    facts = (Path(__file__).resolve().parents[1] / "csharp" / "GameAdapter" / "NpcFacts.cs"
             ).read_text(encoding="utf-8")
    for word in ("性别", "年龄", "境界", "宗门", "性格", "对你的态度",
                 "仇视", "冷淡", "泛泛", "友善", "亲近"):
        assert f'"{word}"' in facts, f"双手侧不再给「{word}」这条了"
    # 整串断言而不是逐个 in：亲近 在别处也出现，只查单词会把"档名写成亲密"这种错漏放过去。
    assert "性别、年龄、境界、宗门、性格、对你的态度" in CHAT_STYLE
    assert "仇视／冷淡／泛泛／友善／亲近" in CHAT_STYLE


def test_default_chat_style_bans_invented_proper_nouns(tmp_path):
    """真机反例（2026-12-13）：只给了 6 项游戏资料、没接近况注入，模型答「老朽如今正驻跸在
    暮仙州外的青岚谷中，悟道初期的关隘已盘桓数载」——青岚谷不在内置世界观里，是编的。
    含糊一句玩家听不出来，编一个专名他会去大地图上寻，寻不到就是铁证。
    这条禁令不许被"精简提示词"顺手删回去。"""
    for must in ("专名最要当心", "只许用给过的字样", "绝不自己造"):
        assert must in CHAT_STYLE, f"出厂默认丢了「{must}」"
    assert "只许用给过的字样" in _store(tmp_path).compose("逍遥散仙", "9")


def test_default_chat_style_bans_unsourced_location(tmp_path):
    """真机第二个反例（09:58）：「近来在暮仙州一处清修洞府里打坐」——暮仙州是内置世界观里的
    **真**地名，可 facts 六项没有「所在」，于是模型按"只许用给过的字样"自认合规。
    含糊一句他会听成客套，点了州名他就会传送过去找人。"""
    for must in ("没给过所在", "名字是真的，不等于你人在那里"):
        assert must in CHAT_STYLE, f"出厂默认丢了「{must}」"
    assert "没给过所在" in _store(tmp_path).compose("逍遥散仙", "9")


def test_usage_bar_hatch_stays_inside_the_bar():
    """真机圈图「线条出圈了」：斜纹原来走 `BoxAt` 摆位，而 BoxAt 把 pivot 钉在**左上角**
    （UiKit.cs:384），绕角转 24° 后 26 高的线整条甩出 18 高的框。
    钉住三件事：pivot 居中、线长收到条内 14、每帧摆位不再过 BoxAt（它会改回 pivot）。"""
    p = (Path(__file__).resolve().parents[1] / "csharp" / "ui" / "Painter.cs").read_text(encoding="utf-8")
    build = p[p.index("BuildUsageBar"):p.index("private void PaintUsage")]
    assert "s.pivot = new Vector2(0.5f, 0.5f);" in build
    assert "s.sizeDelta = new Vector2(2f, 14f);" in build
    paint = p[p.index("private void PaintUsage"):p.index("private void BuildSidebar")]
    assert "UiKit.BoxAt(h," not in paint, "BoxAt 会把 pivot 改回左上角 = 斜线又出圈"
    assert "h.anchoredPosition = new Vector2(12f + w + i * pitch, -9f);" in paint


# ---- 帧与调度 ----


def _hub(tmp_path, logs=None):
    return BrainHub(log=(logs.append if logs is not None else (lambda *a: None)),
                    prompts=_store(tmp_path))


def test_prompt_list_frame_shape(tmp_path):
    hub = _hub(tmp_path)
    f = hub.prompts_frame("9")
    assert f["event"] == protocol.EV_PROMPTS and protocol.is_chrome(f)
    assert [g[0] for g in f["groups"]] == [k for k, _ in GROUPS]
    assert all("text" in it for it in f["items"])
    assert "persona.9" in [it["key"] for it in f["items"]]


def test_prompt_save_roundtrip_pushes_the_list_back(tmp_path):
    logs = []
    hub = _hub(tmp_path, logs)
    out = hub.handle(protocol.prompt_save("persona.9", "只回三个字", npc_id="9"))
    assert [protocol.kind(f) for f in out] == [protocol.EV_SYSTEM_NOTE, protocol.EV_PROMPTS]
    assert "已保存" in out[0]["text"]
    assert hub._store().text("persona.9") == "只回三个字"
    assert any(it["key"] == "persona.9" and it["edited"] for it in out[1]["items"])


def test_saving_a_huge_prompt_says_what_it_costs(tmp_path):
    """不限字数的代价要说破，而且要在**保存那一刻**说 —— 那时玩家还来得及换档位。"""
    class TinyModels:
        def active(self):
            return {"id": "t", "label": "小窗档", "base_url": "https://x/v1", "model": "m",
                    "context_window": 4096}

    hub = BrainHub(log=lambda *a: None, models=TinyModels(), prompts=_store(tmp_path))
    out = hub.handle(protocol.prompt_save("world.basis", "设" * 4000, npc_id=""))
    assert "挤掉" in out[0]["text"] and "小窗档" in out[0]["text"], out[0]["text"]


def test_a_normal_sized_prompt_gets_no_lecture(tmp_path):
    class BigModels:
        def active(self):
            return {"id": "b", "label": "大窗档", "base_url": "https://x/v1", "model": "m",
                    "context_window": 205824}

    hub = BrainHub(log=lambda *a: None, models=BigModels(), prompts=_store(tmp_path))
    out = hub.handle(protocol.prompt_save("world.basis", "你是八荒世界的修士" * 200, npc_id=""))
    assert "已保存" in out[0]["text"] and "挤掉" not in out[0]["text"], out[0]["text"]


def test_prompt_reset_and_rejection_are_visible(tmp_path):
    hub = _hub(tmp_path)
    hub.handle(protocol.prompt_save("world.basis", "自定义"))
    out = hub.handle(protocol.prompt_reset("world.basis", npc_id=""))
    assert "已把" in out[0]["text"] and hub._store().text("world.basis") == SEEDS[0]["default"]
    bad = hub.handle(protocol.prompt_save("../escape", "x"))
    assert "没存进去" in bad[0]["text"]


def test_prompt_overrides_reach_the_system_prompt(tmp_path, monkeypatch):
    """改了提示词 → 下一句拼出来的 system 真的变了（这条断的是整条链，不是单层）。"""
    from brain.prompts.dialogue import system_prompt
    st = _store(tmp_path)
    assert "markdown" in system_prompt("李秋水", "9", store=st)
    st.write("chat.style", "只准回答一个字。")
    out = system_prompt("李秋水", "9", store=st)
    assert "只准回答一个字。" in out and "markdown" not in out


def test_prompt_allowance_grows_instead_of_capping(tmp_path):
    """上限是动态的（玩家定的）：起步一档，写满了自动按倍扩，绝不清零式截断。
    曾经 8000 的硬上限把一整份世界观断在表格半行，而尾巴是**静默**没的 —— 那种"保存成功"是假话。"""
    st = PromptStore(log=lambda *a: None, root=tmp_path)
    assert st.allowance("world.basis") == BASE_ALLOWANCE      # 空段也有一档可看
    long = "八荒" * 40000          # 80000 字，远超起步档
    assert st.write("world.basis", long) == ""
    assert st.text("world.basis") == long, "写进去的和读出来的必须一字不差"
    assert st.allowance("world.basis") == 128000, "该扩到哪一档要能说出口，不是玄学"
    # 删回去就缩回来：档位是存储口径，不是"你曾经写过多少"
    st.write("world.basis", "短")
    assert st.allowance("world.basis") == BASE_ALLOWANCE


def test_past_the_hard_top_fails_out_loud(tmp_path):
    """硬顶挡住的是误粘贴（把整个存档贴进来），不是玩家手写。拒必须给话，不能静默少存。"""
    st = PromptStore(log=lambda *a: None, root=tmp_path)
    body = "字" * (HARD_TOP + 10)
    err = st.write("world.basis", body)
    assert "硬顶" in err
    assert not st.is_edited("world.basis"), "被拒的段不许留个半截文件在数据根里"


def test_frame_and_receipt_state_the_allowance(tmp_path):
    """扩档发生在玩家看不见的地方就等于没发生：清单帧带档位，保存回执报新档。"""
    hub = _hub(tmp_path)
    f = hub.prompts_frame("9")
    assert all(it.get("allowance", 0) >= BASE_ALLOWANCE for it in f["items"])
    out = hub.handle(protocol.prompt_save("world.basis", "设" * 9000, npc_id=""))
    assert "上限自动扩到 16000" in out[0]["text"], out[0]["text"]
    row = [it for it in out[1]["items"] if it["key"] == "world.basis"][0]
    assert row["allowance"] == 16000


def test_hands_do_not_cap_the_prompt_field():
    """双手侧只要给出非 0 的 characterLimit，Unity 就会静默剪尾巴 —— 扩容只能由大脑做，
    所以界面的框必须不封顶（这条断的是：字数上限不能挪回 Unity 侧）。"""
    src = Path(__file__).resolve().parents[1] / "csharp" / "ui" / "MenuPanel.cs"
    body = src.read_text(encoding="utf-8")
    assert "_log, 14f, 0, true);" in body, "提示词编辑框的字数上限要跟着 store 一起放开"


def test_the_prompt_body_reads_as_plain_text():
    """内置基础世界观 7700+ 字，框只有 250 高：正文必须走普通 Text + 当场量高这条路。
    旧版在 InputField 的 label 上量 preferredHeight，读到的是占位那 14/7 个字
    （真机日志「内容高 40·字数 14」）——量错对象，补几帧也没用。"""
    root = Path(__file__).resolve().parents[1]
    kit = (root / "csharp" / "ui" / "UiKit.cs").read_text(encoding="utf-8")
    # 阅读框：普通 Text，按给定宽度喂 TextGenerator，不依赖这一帧还没定下来的 rect.width
    assert "public static float FitReadText(Text t, float width" in kit
    assert "GetGenerationSettings(new Vector2(width, 0f))" in kit
    assert "cachedTextGeneratorForLayout.GetPreferredHeight" in kit
    # 量高那一下必须 Overflow（否则生成器只按当前 rect 高算、量不到全文）；
    # 量完**必须切回 Truncate**（否则文字无视 rect 高度画出框外压按钮 —— 真机返修「文字和框错位」）。
    assert "t.verticalOverflow = VerticalWrapMode.Overflow" in kit, "量高时纵向要溢出才能量到全文"
    assert "rt.sizeDelta = new Vector2(width, h);\n            t.verticalOverflow = VerticalWrapMode.Truncate" in kit, \
        "量完高度后纵向要切回 Truncate，让文字被框高约束、交给 ScrollRect 滚"
    assert "AddComponent<ContentSizeFitter>" not in kit, "fitter 又回来了 = 又开始欠一帧布局"
    # InputField 上面不再有 scroll 分支，也不再有量 label 的 FitLongText
    assert "bool scroll = false" not in kit, "InputField 的 scroll 分支要撤掉"
    assert "FitLongText" not in kit, "量 InputField label 的旧函数不能回来"
    assert "sr.content = rt" not in kit and "sr.SetDirty()" not in kit
    panel = (root / "csharp" / "ui" / "MenuPanel.cs").read_text(encoding="utf-8")
    assert 'UiKit.MakeScroll("Read"' in panel, "阅读态要有一块能滚的普通 Text 框"
    assert "UiKit.FitReadText(_readText" in panel, "正文用阅读框量高"
    assert "sr.verticalNormalizedPosition = 1f" in panel, "换一段要回到开头，别留着上一段的滚动位置"
    assert "FitLongText" not in panel and "_fit" not in panel, "补排那套要连根撤掉"


def test_the_prompt_body_uses_fixed_width_not_stretch():
    """真机返修：正文 Text 若用水平拉伸锚点 (0,1)-(1,1)，sizeDelta.x 就变成"相对父宽的偏移"，
    FitReadText 写进去的 425 会让实际宽度涨到 438+425≈863 —— 量高按 425、渲染按 863，
    折行全乱、文字挤出框外压住按钮。必须用 BoxAt 固定宽度定位，让 sizeDelta.x 就是真宽度。"""
    panel = (Path(__file__).resolve().parents[1] / "csharp" / "ui" / "MenuPanel.cs").read_text(encoding="utf-8")
    # 定位正文那几行里必须有 BoxAt，且不能再把 Body 的 anchorMax 设成水平拉伸
    body_ctor = panel[panel.index('_readText = UiKit.MakeText("Body"'):
                      panel.index('_readText = UiKit.MakeText("Body"') + 500]
    assert "UiKit.BoxAt(_readText.GetComponent<RectTransform>()" in body_ctor, \
        "正文要用 BoxAt 固定宽度定位"
    assert "anchorMax = new Vector2(1f, 1f)" not in body_ctor, \
        "正文不能再用水平拉伸锚点，否则 sizeDelta.x 是偏移不是宽度"
    assert "ReadW" in body_ctor, "正文宽度要用与 FitReadText 量高一致的 ReadW"


def test_the_prompt_body_switches_between_read_and_edit():
    """定稿状态机：默认阅读态显全文；点「改这段」进编辑态；保存/取消/收到 prompts 帧回阅读态。
    两态共用一块矩形，靠 SetActive 互斥；编辑态只裁剪不套 ScrollRect。"""
    root = Path(__file__).resolve().parents[1]
    panel = (root / "csharp" / "ui" / "MenuPanel.cs").read_text(encoding="utf-8")
    assert "private void SetMode(bool editing)" in panel, "两态切换要收在一个入口"
    assert "private void EnterEdit()" in panel and "private void CancelEdit()" in panel
    assert "_readBox.gameObject.SetActive(!editing)" in panel
    assert "_edit.gameObject.SetActive(editing)" in panel
    # 编辑态的 InputField 只裁剪、不套 ScrollRect（高度交给 InputField 自己）
    assert '_edit.gameObject.AddComponent<RectMask2D>()' in panel
    # 三个回阅读态的出口：换段/收到帧在 LoadEditor、点保存、点取消
    assert panel.count("SetMode(false)") >= 3, "换段、保存、取消都得回阅读态"
    assert "UiKit.MakeButton(\"ToEdit\"" in panel, "要有「改这段」入口"


def test_editing_moves_the_caret_with_the_wheel():
    """编辑态的滚轮必须能滚长文：这份桩的 InputField 没有 OnScroll/IScrollHandler，
    方向键能滚靠的是 caretPosition 变化时 Unity 的 caret 跟随。所以滚轮要翻译成
    caret 上下移行（按行首 startCharIdx 定位），不能指望 InputField 自己收滚轮事件。"""
    root = Path(__file__).resolve().parents[1]
    panel = (root / "csharp" / "ui" / "MenuPanel.cs").read_text(encoding="utf-8")
    # 接在每帧 Tick 上，且只在编辑态生效
    assert "EditWheelTick();" in panel, "滚轮要在每帧 Tick 里处理"
    wheel = panel[panel.index("private void EditWheelTick()"):
                  panel.index("/// <summary>每帧由 Painter 调")]
    assert "if (!_editing || _edit == null) return;" in wheel, "只在编辑态滚，别抢阅读态/换键的滚轮"
    assert "Input.mouseScrollDelta.y" in wheel, "用原始滚轮增量判方向（GetAxis 被轴拦截抹成 0）"
    assert "RectangleContainsScreenPoint" in wheel, "指针不在编辑框里就别挪光标"
    # 按行定位 + 写回 caret + 立刻让视图跟随
    assert "cachedTextGeneratorForLayout" in wheel and "gen.Populate(text, settings)" in wheel, \
        "要按给定宽度把全文排一遍才拿得到行首"
    assert "gen.lineCount" in wheel and "lines[i].startCharIdx" in wheel, \
        "Il2Cpp 的 lines 没有 Count，行数用 lineCount、行首用 startCharIdx"
    assert "_edit.caretPosition = next;" in wheel, "最终要写回 caretPosition（方向键跟随的同一条路）"
    assert "_edit.ForceLabelUpdate();" in wheel, "写完立刻让 Unity 把 caret 滚进视野"
    assert "_wheelActive" in wheel, "一格滚轮连报多帧，要做边沿触发只挪一次"
    # 绝不能碰刚真机验过的阅读态排版
    assert "FitReadText(_readText" in panel, "阅读态量高接线不能被滚轮返修动掉"


def test_the_wheel_stays_on_the_panel():
    """滚轮在面板上动一下，地图也跟着缩放 = 游戏在自己的 Update 里直接读轴值（补不了 internal call），
    只能补读它的人，而且只在滚轮真的动了的那一帧跳过 —— 长期跳过是玩家动不了的事故。"""
    root = Path(__file__).resolve().parents[1]
    gate = (root / "csharp" / "GameAdapter" / "WorldWheelGate.cs").read_text(encoding="utf-8")
    assert '{ "CameraCtrl" }' in gate and '"Update", "LateUpdate"' in gate
    assert "if (!Runtime.WheelIsOurs) return true;" in gate, "不满足判据就照常跑，别把相机冻住"
    assert "一个缩放出口都没补上" in gate, "装不上必须说一句，不能静默"
    painter = (root / "csharp" / "ui" / "Painter.cs").read_text(encoding="utf-8")
    # 12-18 降层回归：相机参数从写死 null 改成 UiCamera()——Overlay 下它仍是 null，
    # ScreenSpaceCamera 下是游戏 UI 相机；写死 null 会让降层后点输入框/滚轮判据永远 False。
    assert "RectangleContainsScreenPoint(_panel, Input.mousePosition, UiCamera())" in painter, \
        "判据要问「指针在我们这块面板上」，不是 EventSystem 那句连游戏 UI 也算 True 的"
    assert 'UiKit.MakeImage("B" + y, _streamContent, bg, true)' in painter, "气泡不吃射线 = 滚轮从洞里漏到背后的游戏列表"


def test_field_ink_follows_the_background():
    """暗色主题下写死近黑的字等于没字。字色必须由底色推出来。"""
    kit = (Path(__file__).resolve().parents[1] / "csharp" / "ui" / "UiKit.cs").read_text(encoding="utf-8")
    assert "public static Color InkOn(Color bg)" in kit
    assert "InkOn(bg)" in kit and "InkDimOn(bg)" in kit
    assert "new Color(0.10f, 0.10f, 0.10f, 1f)" in kit
    assert kit.count("new Color(0.10f, 0.10f, 0.10f, 1f)") == 1, \
        "近黑字色只许出现在 InkOn 里一处，别处再写死就是暗色主题的隐形字"


def test_hands_state_the_same_numbers_as_the_store():
    """界面推算档位用的是同一套规则。数字不一致，状态行就会说"再贴 N 字自动扩"而实际不会 ——
    接线字面测试，只防"改漏了"，但这里要防的正是改漏。"""
    src = Path(__file__).resolve().parents[1] / "csharp" / "ui" / "MenuPanel.cs"
    body = src.read_text(encoding="utf-8")
    assert f"private const int BaseCap = {BASE_ALLOWANCE}, HardTop = {HARD_TOP};" in body


def test_prompt_status_line_wraps_instead_of_spilling():
    """实机截图：字数状态行画到提示词浮层边框外。
    一行长文案 + wrap=false + 横向 Overflow 必然外溢；钉住两行文案、开 wrap 和两行的框高。"""
    src = Path(__file__).resolve().parents[1] / "csharp" / "ui" / "MenuPanel.cs"
    body = src.read_text(encoding="utf-8")
    stat_line = next(l for l in body.splitlines() if 'UiKit.MakeText("Stat"' in l)
    assert stat_line.rstrip().endswith("_font, true);"), stat_line
    assert '" 字 · 本段上限 " + a + "\\n再贴 "' in body, "快满时要拆成两行短字"
    assert "UiKit.BoxAt(_statText.GetComponent<RectTransform>(), 462f, 368f, SetW - 462f - 16f, 52f);" in body


def test_hotkey_hint_says_default_f7_but_defers_to_config():
    """换键提示不能假设玩家当前就是 F7 —— 默认才是 F7，实际以 config.json 为准。
    曾经写死"再按 F7 就行"，玩家早改成 Q 后被误导。钉住口径 + 不越框（700 宽框内 ≤ 57 字）。"""
    src = Path(__file__).resolve().parents[1] / "csharp" / "ui" / "MenuPanel.cs"
    body = src.read_text(encoding="utf-8")
    assert "默认 F7，但以当前设置为准" in body, "要说清默认与实际的关系"
    assert "想改回去" not in body and "再按 F7" not in body, "不能再假设玩家当前键是 F7"
    hotkey_note = next(l for l in body.splitlines() if "换键时按下的那个键" in l)
    text = hotkey_note.split('"')[1]
    assert len(text) <= 57, "13f 字、668 宽框、不换行，超过 57 字会越框"


def test_panel_title_is_ai_assistant():
    """面板左上标题与模组身份同步改成「AI辅助」。
    钉住 Painter.cs 标题字面 + 编辑器工程明文 name，防止两处不同步。"""
    root = Path(__file__).resolve().parents[1]
    painter = (root / "csharp" / "ui" / "Painter.cs").read_text(encoding="utf-8")
    title_line = next(l for l in painter.splitlines() if 'UiKit.MakeText("Title"' in l)
    assert '"AI辅助"' in title_line, title_line
    assert "八荒AI系统" not in painter, "面板里不能再出现旧名"
    proj = root / "ModProject_DngScv" / "ModProject" / "ModProject.cache"
    assert '"name":"AI辅助"' in proj.read_text(encoding="utf-8"), "工程明文名要同步"
