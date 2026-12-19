"""水墨玉佩悬浮球契约（2026-12-14 22:0x）。

玩家要：进游戏先看到可拖动的玉佩小球（常驻），点球展开面板、关闭缩回球；
22:3x 追加：行动占用时面板也朝这个球位缩成小球，结束从球长回来——一个终点，两套入口。
实现约束（历史翻车点）：
  · 不新增 MonoBehaviour/拖拽事件——IL2CPP 注入新类型风险高，自判鼠标坐标（同 ProbeClick）；
  · 不碰 alpha/interactable/blocksRaycasts/锚点/pivot；
  · 球常驻可见，面板由 fold=max(compact, 1-open) 单一折叠度驱动缩到球位；
  · 球态下论道不再强行展开，正常几何只在 Build/Restyle 记，绝不被球位污染。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _read(*parts):
    return (ROOT.joinpath(*parts)).read_text(encoding="utf-8")


def _fn(src, sig):
    return src[src.index(sig):]


def _code_only(block):
    return "\n".join(ln.split("//")[0] for ln in block.splitlines())


def test_orb_fields_and_circle_sprite_exist():
    src = _read("csharp", "ui", "Painter.cs")
    for sym in ("_ballRoot", "_ballRect", "_ballBadge", "_ballPos", "_ballDragging", "_ballPulse",
                "BallSize", "BallEdgePad", "BuildBall("):
        assert sym in src, f"悬浮球字段/构建缺 {sym}"
    assert "private const float BallSize = 42f;" in src, \
        "12-15 真机定稿：正常尺寸=原展开态观感（42 设计px），不是 84 的大球"
    kit = _read("csharp", "ui", "UiKit.cs")
    assert "public static Sprite CircleSprite()" in kit, "圆精灵生成器必须在 UiKit"
    assert "Sprite.Create" in kit and "SetPixels32" in kit, "程序化圆精灵兜底仍要在（内置拿不到时用）"
    assert "catch { CircleSpriteSource = \"none\"; return null; }" in kit, \
        "圆精灵生成失败要能降级并记来源（API 被裁）"
    assert "CircleSpriteSource" in kit, "要有精灵来源字段打进日志，真机一眼看出用的是哪一级"


def test_ball_position_uses_design_coords_never_runtime_canvas_rect():
    """12-15 出屏返修（真根因）：真机日志球位 1220,115（应 740,82）——建球那帧 canvas.rect
    读到屏幕像素 2560×1440 而非设计坐标 1600×900，球落到屏幕 x≈3232 整颗出屏。
    正解（Unity 社区共识）：球位/边界/坐标换算全用固定 referenceResolution + canvas.scaleFactor，
    绝不读运行时 canvas.rect（时序不稳，上局 1600 这局 2560）。"""
    src = _read("csharp", "ui", "Painter.cs")
    # 1) 设计坐标常量必须与 CanvasScaler.referenceResolution 单一真相源一致
    assert "private const float DesignW = 1600f, DesignH = 900f;" in src, "要有固定设计坐标常量"
    assert "scaler.referenceResolution = new Vector2(DesignW, DesignH);" in src, \
        "CanvasScaler 必须用同一组常量，不能另写死 1600×900"
    # 2) 建球默认位、Clamp、吸附、ScreenToCanvas 四处都不许读 canvas.rect
    for sig, end in [
        ("private void BuildBall(Transform canvas)", "/// <summary>标题行那条仿 Qoder"),
        ("private Vector2 ClampBall(Vector2 p)", "private float ClampBallY"),
        ("private Vector2 ScreenToCanvas(Vector3 mouse)", "private Vector2 ClampBall(Vector2 p)"),
    ]:
        block = _fn(src, sig)
        if end in block:
            block = block[:block.index(end)]
        assert "canvas.GetComponent<RectTransform>().rect" not in _code_only(block), \
            f"{sig} 不许读运行时 canvas.rect（时序不稳会算出屏外）"
    # 3) 球位默认公式用 DesignW/DesignH
    build = _fn(src, "private void BuildBall(Transform canvas)")
    assert "DesignW * 0.5f - BallEdgePad - BallSize * 0.5f" in build, "默认球位用设计坐标算右边缘"
    # 4) Clamp 用 referenceResolution 半宽（社区钳制写法）
    clamp = _fn(src, "private Vector2 ClampBall(Vector2 p)")
    clamp = clamp[:clamp.index("private float ClampBallY")]
    assert "-DesignW * 0.5f + BallSize * 0.5f" in clamp and "DesignW * 0.5f - BallSize * 0.5f" in clamp, \
        "边界钳制用固定设计半宽，不用 canvas.rect"
    # 5) 屏幕→画布换算：12-16 拖动崩溃返修——引擎 API 在 IL2CPP 下抛 InvalidCastException，
    #    回到纯数值 mouse/scaleFactor-半宽（出屏返修已证 sf 与 DesignW/H 准确）
    stc = _fn(src, "private Vector2 ScreenToCanvas(Vector3 mouse)")
    stc = stc[:stc.index("// 12-15 出屏返修")]
    code = _code_only(stc)
    assert "RectTransformUtility" not in code, \
        "12-16 拖动崩溃：不许再用引擎几何 API（IL2CPP 下 canvas.transform 强转抛异常）"
    assert "(RectTransform)_canvas.transform" not in code, "canvas.transform 强转是崩溃根因，必须删净"
    assert "mouse.x / sf - DesignW * 0.5f" in code, "换算用已验证的纯数值公式"
    assert "_canvas.scaleFactor" in code, "换算基准是 canvas.scaleFactor（日志证 1.60 准确）"
    # 6) 吸附边缘也用设计坐标
    probe = _fn(src, "private void ProbeBall()")
    probe = probe[:probe.index("private float _ballDragMoved;")]
    assert "DesignW * 0.5f - BallEdgePad" in _code_only(probe), "吸附边界用设计坐标，不读 rect"


def test_circle_sprite_prefers_builtin_then_procedural():
    """12-15 返修：真机'精灵可用'却整块不可见，根因是程序化精灵在 IL2CPP 下渲染空白。
    正解：优先 Unity 内置白圆（引擎资源、不经运行时纹理上传），程序化只作次选。"""
    kit = _read("csharp", "ui", "UiKit.cs")
    fn = _fn(kit, "public static Sprite CircleSprite()")
    code = _code_only(fn)
    builtin = code.index("Resources.GetBuiltinResource") if "Resources.GetBuiltinResource" in code else -1
    proc = code.index("Sprite.Create") if "Sprite.Create" in code else -1
    assert builtin >= 0, "必须先试 Unity 内置白圆精灵（真机可靠）"
    assert proc >= 0, "程序化生成作为次选保留"
    assert builtin < proc, "内置精灵的尝试必须排程序化之前，不能反"
    assert "\"UI/Skin/Knob.psd\"" in code, "用 UGUI 自带 Knob 白圆（不依赖运行时纹理上传）"
    assert "CircleSpriteSource = \"builtin\"" in code and "CircleSpriteSource = \"procedural\"" in code, \
        "两级来源都要打标记，日志可诊断"


def test_build_ball_has_opaque_fallback_and_dark_glyph():
    """12-15 返修 + 12-16 撤销自适应：即使贴图没投/圆精灵渲染空白，也要有不透明实心兜底层 +
    深墨「辅」字，绝不再整块消失。颜色固定（不跟主题），因为玩家自选的贴图盖在上面。"""
    src = _read("csharp", "ui", "Painter.cs")
    build = _fn(src, "private void BuildBall(Transform canvas)")
    build = build[:build.index("/// <summary>标题行那条仿 Qoder")]
    code = _code_only(build)
    # 兜底实心块：不加 sprite，永远画得出来，固定青玉色（不跟主题）
    assert "OrbFallback" in code, "必须有一层不透明兜底块"
    fb = code[code.index("var fallback"):code.index("var rim")]
    assert "overrideSprite" not in fb, "兜底层绝不能叠精灵——它存在的意义就是精灵空白时仍可见"
    assert "BallBody" in fb, "兜底层用球底色常量"
    assert "BallSize * 0.16f" in fb and "Stretch(fallback, inset, inset, inset, inset)" in fb, \
        "12-15 真机'圆下藏方'：兜底方块要按球径 16% 内缩（> 1-1/√2 临界），四角藏进内切圆"
    # 「辅」字兜底 + 深墨色 + 按球径等比缩小
    assert "BallGlyph" in code, "兜底字用深墨色（贴图没投时才露出来）"
    assert '"辅", 22f' in code, "兜底字是「辅」（AI辅助），字号 22f 别撑爆球"
    assert "new Vector2(12f, 12f)" in code, "未读红点随球径缩到 12px"
    # 诊断日志：打出精灵来源与球位
    assert "UiKit.CircleSpriteSource" in code, "建球日志要带精灵来源"
    assert "_ballPos.x" in code and "localScale" in code, "建球日志要带球位与缩放，真机一眼定位"


def test_orb_skin_overlay_and_no_theme_adaptation():
    """12-16 撤销配色自适应 + 四款贴图自选：球色固定；贴图 RawImage 盖在最上层，
    读盘走 OrbSkin（头像同款 LoadImage）；读不到就露纯色兜底球。球逻辑一律不碰。"""
    src = _read("csharp", "ui", "Painter.cs")
    # 四个球色必须是固定常量（static readonly Color），不许再从 _theme 派生
    for prop in ("BallBody", "BallRim", "BallInner", "BallGlyph"):
        assert ("private static readonly Color %s = new Color(" % prop) in src, \
            f"{prop} 必须是固定色常量——玩家不要颜色自适应，改由自选贴图决定外观"
    assert "private Color BallBody { get" not in src, "球色不许再从 Theme 派生"
    # BuildBall 里贴图这一层：RawImage + OrbSkin.TryGet，单独 try，盖在兜底层之上
    build = _fn(src, "private void BuildBall(Transform canvas)")
    build = build[:build.index("/// <summary>标题行那条仿 Qoder")]
    code = _code_only(build)
    for layer in ("OrbFallback", "OrbRim", "OrbJade", "OrbInnerRing", "OrbInnerCore"):
        assert layer in code, f"兜底图层 {layer} 不能丢（贴图读不到时露出来）"
    assert "OrbSkin.TryGet(_cfg.OrbStyle" in code, "贴图按配置里的样式名加载"
    assert "AddComponent<RawImage>" in code and "raw.texture = skin" in code, \
        "贴图用 RawImage 盖在最上层（头像同款，绕开程序化 Sprite 空白坑）"
    assert "raw.raycastTarget = false" in code, "贴图层不许吃点击（球命中走纯数值判定）"
    skin_pos = code.index("OrbSkin.TryGet")
    badge_pos = code.index("_ballBadge = ")
    assert skin_pos < badge_pos, "贴图层必须在未读红点之下，否则红点被盖住"
    # 兜底层仍不加精灵（可见性最后防线）
    fb = code[code.index("var fallback"):code.index("var rim")]
    assert "overrideSprite" not in fb, "实心兜底层仍不许叠精灵"
    # 不碰逻辑：这些符号不能因为换皮被改动
    for logic in ("SnapEdgeZone", "BallHit(", "ClampBall(", "ScreenToCanvas("):
        assert logic in src, f"换皮不许动球逻辑 {logic}"


def test_orb_style_is_configurable_in_settings_and_deployed():
    """四款样式是玩家可自选的设置项：config 有字段、设置页有四选一、部署脚本投贴图。
    少任何一环真机就会出现'选项点了没反应'或'球露兜底'。"""
    cfg = _read("csharp", "app", "Config.cs")
    assert "public string OrbStyle = \"\";" in cfg, "config 要有 orb_style 字段"
    assert 'Json.Str(d, "orb_style", cfg.OrbStyle)' in cfg, "从盘读回 orb_style"
    assert 'key == "orb_style"' in cfg, "Patch 写回 orb_style（设置页点了才落盘）"
    assert '{ "orb_style", OrbStyle }' in cfg, "首次写默认配置带上 orb_style"

    menu = _read("csharp", "ui", "MenuPanel.cs")
    assert 'Label("悬浮球样式", ref y)' in menu, "设置页要有悬浮球样式一栏"
    assert "OrbSkin.Keys.Length" in menu and "OrbSkin.Labels[oi]" in menu, "四款按钮由 OrbSkin 表驱动"
    assert "PickOrb(okey)" in menu and '"orb_style", key' in menu, "点按钮写 orb_style 配置并重建球"

    runtime = _read("csharp", "app", "Runtime.cs")
    assert 'OrbSkin.SetDir(root + "/UserData/AIWord/orbs")' in runtime, \
        "运行时要把贴图目录指到游戏 UserData（和头像缓存同一层）"

    deploy = _read("scripts", "dev", "deploy.py")
    assert 'ORB_DST_DIR = os.path.join(GAME_ROOT, "UserData", "AIWord", "orbs")' in deploy, \
        "部署脚本要把贴图投到 C# 读的同一目录"
    assert 'ORB_FILES = ("jade.png", "taiji.png", "bamboo.png", "fu.png")' in deploy, \
        "四张贴图都要投，漏投就露纯色兜底球"
    for name in ("jade", "taiji", "bamboo", "fu"):
        assert (ROOT / "assets" / "orbs" / (name + ".png")).exists(), \
            f"源码里要有 {name}.png 贴图"


def test_orb_skin_loader_is_disk_based_with_fallback():
    """OrbSkin：四款固定 key + 从磁盘 LoadImage + 读不到返 false（露兜底球），
    不许用程序化 Sprite.Create（12-15 真机空白坑）。"""
    src = _read("csharp", "ui", "OrbSkin.cs")
    assert 'Keys = { "jade", "taiji", "bamboo", "fu" }' in src, "四款样式 key 固定"
    assert "TryGet(" in src and "ImageConversion.LoadImage" in src and "File.ReadAllBytes" in src, \
        "贴图走磁盘读盘（头像同款真机验证路），不是程序化生成"
    code = _code_only(src)
    assert "Sprite.Create" not in code, "不许用程序化贴图——12-15 真机渲染空白，球整块消失"
    assert "Normalize(" in src and "IsValid(" in src, "不认识的 config 样式名回落默认，不许打爆数组"
    assert "return false" in src and "纯色兜底" in src, "读盘失败要显式返回 false 并说明兜底"


def test_build_ball_is_called_and_geometry_recorded_at_build():
    src = _read("csharp", "ui", "Painter.cs")
    build = _fn(src, "private void Build()")
    build = build[:build.index("private void BuildBall(")]
    assert "BuildBall(canvasGo.transform)" in build, "Build 要建球"
    assert "RememberNormalGeometry()" in build, "建好就记几何，否则球态下 ApplyVisual 早退、展开面板不动"
    assert "ApplyVisual()" in build, "建好先落初态（球显/面板隐）"


def test_ball_is_always_visible_and_is_the_single_collapse_target():
    """22:3x 返修 + 12-16 存档显隐：球不随 _openVisual 互斥隐藏（旧 bug：面板常开球永远看不到）。
    12-16 起球只在进存档后显示，但显隐只由存档状态控制，绝不再看面板开合；
    面板朝球位缩成球、一个折叠度驱动两者，删掉旧的显隐互斥与角落终点。"""
    src = _read("csharp", "ui", "Painter.cs")
    build = _fn(src, "private void BuildBall(Transform canvas)")
    build = build[:build.index("/// <summary>标题行那条仿 Qoder")]
    assert "_ballRoot.SetActive(_worldReady)" in _code_only(build), \
        "建球时按是否在存档决定显隐——主界面无球，进存档才显示"
    apply = _fn(src, "private void ApplyVisual()")
    apply = apply[:apply.index("/// <summary>每帧推进压缩/还原")]
    acode = _code_only(apply)
    # 旧的互斥显隐必须删干净：不能再有 ballVisible 短路或按 _openVisual 隐藏球
    assert "ballVisible" not in acode and "SetActive(false)" not in acode, \
        "球必须常驻，不许再按面板状态隐藏（这就是'看不到球'的根因）"
    assert "Mathf.Sin(_ballPulse)" in acode, "球有呼吸光晕"
    assert "float bscale = fold;" in acode, \
        "12-15 真机定稿：呼出面板时球缩到 0 完全消失，不是大圆缩成小圆（旧 0.55f 待命已删）"
    assert "0.55f" not in acode, "不许再留 0.55 倍小圆待命"
    assert "BallSize / PanelW" in acode, "收起态面板缩到球大小（球长成面板的动画起点）"
    assert "Vector2.Lerp(_normalPos, _ballPos, fold)" in acode, \
        "面板朝球位连续插值（行动/F7/点球共用一条路径）"
    assert "Mathf.Max(_compactVisual, 1f - _openVisual)" in acode, \
        "折叠度必须同时看行动占用与玩家收起，谁更收听谁的"
    for banned in ("alpha", "interactable", "blocksRaycasts", "anchorMin", "pivot"):
        assert banned not in acode, f"ApplyVisual 不许碰 {banned}"


def test_orb_drag_is_self_judged_and_snaps_to_edge():
    src = _read("csharp", "ui", "Painter.cs")
    probe = _fn(src, "private void ProbeBall()")
    probe = probe[:probe.index("private float _ballDragMoved;")]
    code = _code_only(probe)
    assert "Input.GetMouseButtonDown(0)" in code and "BallHit(mp)" in code, "按下命中球"
    assert "Input.GetMouseButtonUp(0)" in code, "抬起判定"
    assert "_ballDragMoved < 6f" in code and "Toggle()" in code, "几乎没动=点击→展开面板"
    snap = [ln.strip() for ln in code.splitlines() if "bool right =" in ln]
    assert any("SnapEdgeZone" in s for s in snap), \
        "12-16：吸附必须判定球心是否进贴边带，不能再中线一分整屏都吸"
    assert "_ballPos.x >= 0f" not in code, "不许再用中线一分当吸附判定（整屏都是吸附区）"
    assert "rightEdge" in code and "leftEdge" in code, "左右贴边位用固定设计坐标算，不读 canvas.rect"
    assert "if (right || left)" in code, "只有进贴边带才吸附归位"
    assert "玉佩球停在原地" in code, "没进贴边带就停在松手位置（想停哪停哪），且要有日志"
    assert "ClampBall(" in code, "球要夹在画布内"
    assert "_ballPos = ClampBall(next)" in code and "_ballRect.anchoredPosition = _ballPos" in code, \
        "拖动中每帧即时写回球位，ApplyVisual 下一帧才用新球位做缩放锚点（面板从/朝球缩放）"
    assert "点球未命中" in src and "_ballDiag" in code, \
        "没命中要限次诊断，真机一眼定位拖不动卡在哪"
    assert "GetWorldCorners" not in code, \
        "12-16：诊断不许再打 GetWorldCorners（IL2CPP 返回全 0，误导定位）"
    assert "球心=(" in src and "半径=" in src, \
        "诊断改打纯数值算出的球心/半径，真机能验证命中区算得对不对"
    # 不依赖拖拽事件接口
    for banned in ("IDragHandler", "IBeginDragHandler", "EventTrigger"):
        assert banned not in code, f"不许用 {banned}（IL2CPP 注入新类型风险高）"


def test_ball_hit_is_pure_numeric_and_ignores_when_collapsed():
    """12-16 拖动崩溃返修：真机 IL2CPP 下 RectTransform 世界矩阵 API 全不可靠
    （GetWorldCorners 返回 0,0、RectangleContainsScreenPoint 命中失准）。
    命中改纯圆心距离：球心=屏幕中心+球位×sf，半径=球径/2×sf×fold+宽容。
    展开态球缩到 0，必须拒绝命中，避免点面板中心误触球。"""
    src = _read("csharp", "ui", "Painter.cs")
    center = _fn(src, "private Vector2 BallScreenCenter()")
    center = center[:center.index("/// <summary>鼠标屏幕像素是否落在球内")]
    ccode = _code_only(center)
    assert "Screen.width * 0.5f + _ballPos.x * sf" in ccode, \
        "球心屏幕 X 必须是屏幕中心 + 球位×scaleFactor（日志证 2497 与截图吻合）"
    assert "Screen.height * 0.5f + _ballPos.y * sf" in ccode, "球心屏幕 Y 同理"

    hit = _fn(src, "private bool BallHit(Vector3 mouse)")
    hit = hit[:hit.index("/// <summary>屏幕像素 → canvas 局部坐标")]
    code = _code_only(hit)
    for banned in ("RectTransformUtility", "RectangleContainsScreenPoint", "GetWorldCorners"):
        assert banned not in code, f"命中判定不许用 {banned}（IL2CPP 下返回全 0/抛异常）"
    assert "Vector2.Distance(new Vector2(mouse.x, mouse.y), center) <= radius" in code, \
        "命中用纯圆心距离判定"
    assert "BallSize * 0.5f * sf * fold + 10f" in code, "命中半径随球显示尺寸缩放 + 点击宽容"
    assert "float fold = EaseInOut(Mathf.Max(_compactVisual, 1f - _openVisual))" in code \
        and "if (fold < 0.5f) return false;" in code, \
        "展开态球缩到 0 时要拒绝命中，避免点面板中心误触球"


def test_panel_scale_anchors_to_ball_position():
    """用户强调的缩放方向：面板从球长出来、朝球缩回去；拖到哪，缩放锚点就跟到哪。
    ApplyVisual 必须用 _ballPos 同时做中心插值终点与缩放基准，且拖动会写回 _ballPos。"""
    src = _read("csharp", "ui", "Painter.cs")
    apply = _fn(src, "private void ApplyVisual()")
    apply = apply[:apply.index("/// <summary>每帧推进压缩/还原")]
    code = _code_only(apply)
    assert "Vector2.Lerp(_normalPos, _ballPos, fold)" in code, \
        "面板中心以球位为插值终点（放大来自球、缩小朝向球）"
    assert "Mathf.Lerp(1f, BallSize / PanelW, fold)" in code, \
        "面板缩到球大小，缩放围绕球位而非面板自身中心"
    assert "_ballRect.anchoredPosition = _ballPos" in code, \
        "球位与面板缩放读同一个 _ballPos，拖动后锚点自动跟随"


def test_probe_ball_is_in_tick():
    src = _read("csharp", "ui", "Painter.cs")
    tick = _fn(src, "public void Tick()")
    tick = tick[:tick.index("private void StreamTick()")]
    assert "ProbeBall()" in _code_only(tick), "Tick 每帧要判球的拖动/点击"


def test_orb_badge_syncs_unread():
    src = _read("csharp", "ui", "Painter.cs")
    tick = _fn(src, "public void Tick()")
    tick = tick[:tick.index("private void StreamTick()")]
    assert "SyncBallBadge()" in _code_only(tick), "Tick 要每帧同步球上的未读红点"
    fn = _fn(src, "private void SyncBallBadge()")
    fn = fn[:fn.index("/// <summary>鼠标屏幕像素是否落在球内")]
    code = _code_only(fn)
    assert "(!_open || _inCompact) && total > 0" in code, \
        "玩家收起 或 行动占用缩成球时都要亮红点（球常驻可见，两种球态都得提示）"
    assert "foreach (var kv in _unread)" in code, "红点汇总所有会话未读数"


def test_compact_from_ball_state_does_not_expand():
    """22:3x：球态下行动不再强行展开面板——球本来就是收起终点，强行展开会闪一下全尺寸面板。
    正常几何只在 Build/Restyle 记，EnterCompact 只在全尺寸态才重记。"""
    src = _read("csharp", "ui", "Painter.cs")
    fn = _fn(src, "private void EnterCompact(string label)")
    fn = fn[:fn.index("/// <summary>第三层结束")]
    code = _code_only(fn)
    assert "_openVisual = 1f" not in code, "球态下不许再强行展开（旧补丁会闪面板）"
    assert "_openVisual >= 1f" in code and "RememberNormalGeometry()" in code, \
        "只在全尺寸态才重记几何，球位绝不污染原始几何"
    assert "_inCompact = true" in code, "仍然要登记行动占用以让位输入"


def test_orb_has_no_black_outer_rim():
    """12-16 去黑边：用户反馈四款球最外层黑轮廓太多。双重来源都要堵：
    ① C# OrbRim 原来深墨 BallRim + 外扩 4px，从贴图透明圆缘露出黑圈 →
       改浅玉 BallInner + 不外扩（Stretch 0）。② 贴图边缘不能有暗晕留残。"""
    src = _read("csharp", "ui", "Painter.cs")
    build = _fn(src, "private void BuildBall(Transform canvas)")
    build = build[:build.index("/// <summary>标题行那条仿 Qoder")]
    code = _code_only(build)
    rim = code[code.index("var rim"):code.index("var body")]
    assert "MakeImage(\"OrbRim\", _ballRect, BallInner" in rim, \
        "描边圈改浅玉色，不再用深墨 BallRim（贴图边缘露黑边的 C# 来源）"
    assert "UiKit.Stretch(rim, 0f, 0f, 0f, 0f)" in rim, \
        "描边圈不外扩——原 -4f 会从贴图透明圆缘露出一圈黑"
    assert "Stretch(rim, -4f" not in code, "不许再外扩描边圈"


def test_orb_textures_have_no_dark_halo_at_edge():
    """12-16 去黑边（像素级）：四张贴图收紧半径 + 圆缘羽化，边缘一圈不许留概念图的深色墨晕。
    取每个贴图贴边内环（半径 0.42~0.48×图宽）的平均亮度，必须够亮——
    上一轮把球面外 0.20~0.225 的灰黑晕裁进来，这里会显著偏暗。"""
    from PIL import Image
    import numpy as np
    for name in ("jade", "taiji", "bamboo", "fu"):
        p = ROOT / "assets" / "orbs" / (name + ".png")
        assert p.exists(), f"{name}.png 必须存在"
        a = np.asarray(Image.open(str(p)).convert("RGBA"), dtype=float)
        h, w = a.shape[:2]
        cx, cy = w / 2.0, h / 2.0
        yy, xx = np.mgrid[0:h, 0:w]
        r = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2) / (min(w, h) * 0.5)
        al = a[:, :, 3]
        lum = a[:, :, :3].mean(axis=2)
        # 贴边内环 0.86~0.97（相对贴图半径），只看不透明像素；这是球面最外一圈
        ring = (r >= 0.86) & (r <= 0.97) & (al > 160)
        assert ring.sum() > 40, f"{name} 边缘环采样点太少，检查贴图尺寸/alpha"
        edge = float(lum[ring].mean())
        # 四款里最深的 fu/bamboo 球面边缘也在 55~75；旧版把黑晕裁进来会掉到 30 以下
        assert edge >= 45, f"{name} 边缘平均亮度 {edge:.0f} 偏暗——深色墨晕还没裁干净"


def test_orb_only_shows_inside_a_loaded_save():
    """12-16：球只在进存档后显示——主界面/读档界面没有球。
    复用 NpcProbe.PlayerUnit()（同 ScanNow 口径），节流探测、只在翻转时 SetActive，
    放 Tick 里 ProbeBall 之前；BuildBall 初始显隐也读该状态，不再写死 true。"""
    src = _read("csharp", "ui", "Painter.cs")
    assert "private bool _worldReady;" in src, "要有存档就绪状态位"
    assert "private const float WorldProbeSeconds" in src, "探测要节流，不许每帧反射"
    probe = _fn(src, "private void ProbeWorldReady()")
    probe = probe[:probe.index("/// <summary>通讯录要")]
    code = _code_only(probe)
    assert "NpcProbe.PlayerUnit() != null" in code, \
        "复用现成的世界判定（同 ScanNow 口径），不另造钩子"
    assert "_nextWorldProbe" in code and "WorldProbeSeconds" in code, "1s 节流"
    assert "if (ready == _worldReady) return;" in code, "只在状态翻转时动，避免每帧 SetActive"
    assert "_ballRoot.SetActive(ready)" in code, "翻转时切球显隐"
    # Tick 要在 ProbeBall 之前探（否则主界面那帧球可能先被命中）
    tick = _fn(src, "public void Tick()")
    tick = tick[:tick.index("/// <summary>流式的节流")]
    tcode = _code_only(tick)
    assert tcode.index("ProbeWorldReady()") < tcode.index("ProbeBall()"), \
        "存档探测必须在球命中判定之前"

def test_folded_panel_hides_so_the_ball_does_not_show_a_mini_chat():
    """12-18 22:xx 用户截图（红圈）：点行动后聊天缩成球，球里还能看见"迷你聊天框"。

    球贴图是半透明的圆：面板缩到 42px 停在球位、根节点却还开着 → 小聊天框从球里透出来。
    完全折起（fold ≥ 0.999）时把面板根节点藏掉；展开/还原第一帧 fold 就 <0.999 → 当场恢复。
    """
    src = _read("csharp", "ui", "Painter.cs")
    apply = _fn(src, "private void ApplyVisual()")
    apply = apply[:apply.index("/// <summary>每帧推进压缩/还原")]
    code = _code_only(apply)
    assert "bool wantShow = fold < 0.999f;" in code, "完全折起才藏（别在动画中途闪没）"
    assert "if (_root.activeSelf != wantShow) _root.SetActive(wantShow);" in code,         "藏的是面板根节点（_root），球 _ballRoot 一个字节都不许动"
    assert "_ballRoot.SetActive" not in code
