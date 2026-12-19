"""头像接线的契约测试（记忆线）。

钉四类会静默出错的事：
· 快照泵没挂在每帧路径上 → 头像永远占位，日志却一切正常；
· 共用离屏槽没先撤旧捕获 → 抓到下一个人的脸并固化（agent_loop 实证过的静默事故）；
· il2cpp 返回值向下转型 → slot.texture 的 CLR 类型恒为 Texture，`as Texture2D` 永远 null，
  全盘变占位还查不出原因；
· 换档没清快照目录 → 上一档的脸贴到这一档同名 unitID 身上，和串档记忆同类事故。

只 grep 接线形状，证明"链没断"；画面对不对仍以真机冒烟为准（tests/README.md 的口径）。
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CS = ROOT / "csharp"
PAINTER = (CS / "ui" / "Painter.cs").read_text(encoding="utf-8")
CACHE = (CS / "portrait" / "PortraitCache.cs").read_text(encoding="utf-8")
SERVICE = (CS / "portrait" / "PortraitService.cs").read_text(encoding="utf-8")
PROBE = (CS / "GameAdapter" / "NpcProbe.cs").read_text(encoding="utf-8")
RUNTIME = (CS / "app" / "Runtime.cs").read_text(encoding="utf-8")
CSPROJ = (CS / "AIWord.csproj").read_text(encoding="utf-8")


def _fn(src, signature):
    head = src[src.index(signature):]
    return head[:head.index("\n        }")]


def test_avatar_pump_is_on_the_frame_path():
    # Tick 每帧跑；泵没挂上 = 队列永远不消费
    assert "AvatarTick();" in _fn(PAINTER, "public void Tick()")
    tick = _fn(PAINTER, "private void AvatarTick()")
    assert "PortraitCache.PumpLoad();" in tick
    assert "PortraitCache.PumpCapture();" in tick
    # 一次只渲一位：在飞未落账就 return，不许并发抢共用槽
    assert '_avInflight.Length > 0' in tick


def test_shared_slot_cancels_stale_captures_before_fill():
    # 铁律：给共用槽渲别人之前必须 CancelAllCaptures，否则到期抓错脸
    fill_at = [m.start() for m in re.finditer(r"PortraitService\.Fill\(", PAINTER)]
    assert len(fill_at) >= 2, "排队路径 + 大立绘都要走 Fill"
    tick = _fn(PAINTER, "private void AvatarTick()")
    # AvatarTick 里每一次 Fill 的前一个动作必须是 Cancel
    seq = re.findall(r"CancelAllCaptures\(\)|PortraitService\.Fill\(", tick)
    fills = seq.count("PortraitService.Fill(")
    ok = sum(1 for i, s in enumerate(seq) if s.endswith("Fill(") and "Cancel" in seq[i - 1])
    assert fills > 0 and ok == fills, f"共用槽重渲前必须撤旧捕获（{ok}/{fills} 处对齐）"


def test_no_il2cpp_downcast_on_slot_texture():
    # slot.texture 声明类型恒为 UnityEngine.Texture，取像素只许走 Graphics.Blit
    assert not re.search(r"slot\.texture\s+as\s+Texture2D", CACHE)
    assert not re.search(r"slot\.texture\s+is\s+Texture2D", CACHE)
    assert "as Texture2D" not in CACHE and "is Texture2D" not in CACHE
    assert "Graphics.Blit(src, tmp" in CACHE


def test_save_identity_wipes_snapshot_dir():
    sw = _fn(CACHE, "public static void SetWorld(string world)")
    assert 'Directory.GetFiles(d, "*.png")' in sw and "File.Delete" in sw
    assert 'Path.Combine(d, "world")' in sw, "盘上要有 world 标记文件，跨进程重启也认档"
    # 采集到玩家身份就立刻报给快照层（换档清缓存的唯一触发点）
    assert 'PortraitCache.SetWorld(worldId);' in PROBE
    assert 'PortraitService.Register("player", player);' in PROBE
    assert "PortraitService.Register(uid, u);" in PROBE


def test_bubble_avatar_takes_npc_id_from_caller_not_block():
    # Block 线格式（role/side/text/items）不许为头像加字段；npc 身份由 Rebuild 传入
    assert "npc_id" not in (CS / "bridge" / "Block.cs").read_text(encoding="utf-8")
    bubble = _fn(PAINTER, "private float Bubble(Block b, float y, string npcId)")
    assert 'Avatar(mine ? "player" : npcId' in bubble
    assert re.search(r"Bubble\(stream\[i\], y, streamNpc\)", PAINTER)


def test_placeholder_never_borrows_another_face():
    av = _fn(PAINTER, "private void Avatar(string npcId,")
    assert "AvatarTex(npcId)" in av, "只认自己 id 的纹理"
    assert "Substring(0, 1)" in av, "没脸 → 首字占位方块，不许拿别人的凑"


def test_esc_closes_big_portrait_first():
    # 层序对称：大立绘是最高一层，ESC 先退它，再退设置/菜单，最后才收面板
    esc = _fn(PAINTER, "private void TryEscapeOut()")
    i_big = esc.index("if (_big != null || _bigNative) { CloseBig(); return; }")
    assert i_big < esc.index("_menu.CloseTop()"), "ESC 得先关大立绘，不然退层序就乱了"


def test_toggle_close_dismisses_big_portrait():
    # 原生窗不随面板 SetActive(false) 死：收起面板必须连它一起关
    tog = _fn(PAINTER, "public void Toggle()")
    assert "CloseBig();" in tog and tog.index("CloseBig();") < tog.index("_picker.CloseAll()")


def test_big_portrait_prefers_native_window():
    # 12-13 用户"点开是像素"定案：原生窗（游戏自己渲，实时清晰）优先，自建也必须实时渲，
    # 快照只在单位不在场时兜底 —— 顺序错了就又是马赛克
    ob = _fn(PAINTER, "private void OpenBig(string npcId, string name)")
    assert "PortraitService.TryOpenNativeBig(npcId)" in ob
    i_native = ob.index("TryOpenNativeBig")
    i_fill = ob.index("PortraitService.Fill(npcId, slot)")
    i_snap = ob.index("PortraitCache.TryGet")
    assert i_native < i_fill < i_snap, "顺序必须：原生 → 实时渲 → 快照兜底"
    cb = _fn(PAINTER, "private void CloseBig()")
    assert "PortraitService.CloseNativeBig();" in cb


def test_render_slot_carries_real_resolution():
    # 渲染分辨率跟槽位走（agent_loop 实机定案）：96² 槽出的快照放大必糊
    slot = _fn(PAINTER, "private void EnsureAvatarSlot()")
    assert "256f, 256f" in slot
    # 原生窗开着时被游戏自己关掉（右键）→ 我方状态要跟收，别留僵尸判据
    tick = _fn(PAINTER, "private void AvatarTick()")
    assert "NativeBigAlive()" in tick


def test_render_slot_never_follows_panel_animation():
    """12-16 视频：槽挂 _panel(-520,-520) 时，面板朝球缩放会把"离屏"槽扫进左上角，
    呼出瞬间露出玩家半身像。槽必须挂静态画布、用固定屏外坐标。"""
    slot = _fn(PAINTER, "private void EnsureAvatarSlot()")
    code = "\n".join(line.split("//")[0] for line in slot.splitlines())  # 注释里提旧做法不算接线
    assert 'UiKit.Rect("AvatarRender", _canvas.transform)' in code
    assert "UiKit.BoxAt" not in code and "_panel" not in code
    assert "DesignW * 0.5f + AvatarRenderOffscreen" in code


def test_restyle_drops_stale_slot_reference():
    """旧画布帧末才销毁，_avatarSlot 留着旧引用会让新画布的槽早退（头像全空）。"""
    restyle = _fn(PAINTER, "private void Restyle()")
    assert "_avatarSlot = null;" in restyle
    assert "PortraitCache.CancelAllCaptures();" in restyle
    assert "_avInflight = \"\";" in restyle


def test_native_big_path_is_reflection_only():
    # 本项目口径：不编译期直引游戏类型（agent_loop 直引 Assembly-CSharp 不照搬）。
    # 只看代码行：注释里提类型名是"为什么不这么写"的说明，不算引用。
    code = "\n".join(l.split("//")[0] for l in SERVICE.splitlines())
    assert "new UIBigPortraitModel" not in code
    assert "WorldUnitBase" not in code and "UIBase" not in code
    assert 'GetMethod("InitData", Inst)' in SERVICE, "InitData 存在性要探，不能裸调当成功"
    assert 'asm.GetType("UIType")' in SERVICE and "_bigProbed" in SERVICE, "只探一次永久降级"


def test_build_wires_the_portrait_layer():
    assert r'<Compile Include="portrait\*.cs" />' in CSPROJ
    assert "UnityEngine.ImageConversionModule" in CSPROJ
    assert '<Private>false</Private>' in CSPROJ
    assert 'PortraitCache.SetDir(root + "/UserData/AIWord/portrait_cache");' in RUNTIME
    assert "PortraitService.Log = log;" in RUNTIME and "PortraitCache.Log = log;" in RUNTIME
