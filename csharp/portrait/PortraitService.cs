// portrait/PortraitService —— 用游戏自己的立绘管线把"单位此刻的建模"渲进 RawImage 槽位。
//
// 为什么走游戏原生而不是自己拍建模：神识传音聊天窗的双立绘就是
// `PortraitModel.CreateTextureInModelData(propertyData.modelData, rawImage, (0,-4.5), 1f, false, true, null)`
// 渲的（agent_loop 逐字反编实证，本项目照抄调用形状）。换装/受伤后 modelData 跟着变，
// 重渲一次拿到的就是新脸——"头像动态"的正解是**借游戏的眼**，不是自己架相机。
// 渲染分辨率跟着槽位尺寸走（方法没有尺寸参数），想要大图就把槽位做大。
//
// 与 agent_loop 的关键差别：它编译期直引 Assembly-CSharp；本项目口径是反射探测 + 降级
// （AGENTS.md 第 4 条，csproj 不引游戏程序集）。探不到就整体返回 false，调用方走占位——
// 没有脸不碍事，画错脸才是事故。
//
// 线程：仅 Unity 主线程（触 g.world / RenderTexture）。
using System;
using System.Collections.Generic;
using System.Reflection;
using UnityEngine;
using UnityEngine.UI;

namespace AIWord
{
    internal static class PortraitService
    {
        private const BindingFlags Inst = BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance;
        private const BindingFlags Stat = BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Static | BindingFlags.FlattenHierarchy;

        /// <summary>神识传音同款取景常量；槽位比例不同导致取景偏了只调这里。</summary>
        public static readonly Vector2 ModelOffset = new Vector2(0f, -4.5f);
        public const float ModelScale = 1f;

        private static readonly Dictionary<string, object> _units = new Dictionary<string, object>();
        private static readonly Dictionary<string, float> _failMute = new Dictionary<string, float>();
        private const float FailRetrySeconds = 300f;

        private static Type _portraitModel;
        private static MethodInfo _fillM;
        private static object _dramaNpc;             // g.conf.dramaNpc（探到就缓存，剧情 NPC 走它）
        private static bool _probed;
        private static bool _probeLogged;

        // 原生大立绘窗（UIType.BigPortraitModel）：游戏自己的"放大立绘"，逐像素清晰且实时。
        // 12-13 用户真机反馈自建路"点开是像素"后按 agent_loop 定案补上；探不到回落自建。
        private static object _bigUiType;            // UIType.BigPortraitModel 的值
        private static object _nativeWin;            // 已开的原生窗（UIBase 声明型代理，只回反射）
        private static bool _bigProbed;

        /// <summary>日志由 Runtime.Boot 注入（和全项目一条道）；没注入就沉默，绝不炸。</summary>
        public static Action<string> Log = delegate { };

        /// <summary>NpcProbe 采集时顺手登记（npc_id = unitID 字符串）；玩家用 "player" 键。</summary>
        public static void Register(string id, object unit)
        {
            if (!string.IsNullOrEmpty(id) && unit != null) _units[id] = unit;
        }

        public static void ForgetWorld()
        {
            _units.Clear();
            _failMute.Clear();
            _nativeWin = null;   // 窗随场景死：只清引用，别拿僵尸指针去 CloseUI
        }

        /// <summary>把 id 对应单位的此刻建模渲进 slot。失败/探不到返回 false（调用方保持占位）。</summary>
        public static bool Fill(string id, RawImage slot)
        {
            if (string.IsNullOrEmpty(id) || slot == null) return false;
            object unit;
            if (!_units.TryGetValue(id, out unit) || unit == null) return false;
            float mute;
            if (_failMute.TryGetValue(id, out mute) && Time.unscaledTime - mute < FailRetrySeconds) return false;
            try
            {
                if (!Probe()) { MuteAll("游戏立绘管线没探到"); return false; }
                // 槽位 rect 为 0（未布局/已隐藏）时 RenderTexture 必建失败，引擎会刷屏报错——提前拦
                var rt = slot.rectTransform;
                if (rt == null || rt.rect.width <= 0f || rt.rect.height <= 0f) return false;

                // 特殊剧情 NPC：立绘数据在 conf 表里，不在单位身上（agent_loop 实机结论）
                int dramaId = DramaNpcId(unit);
                if (dramaId != 0 && _dramaNpc != null)
                {
                    NpcProbe.Invoke(_dramaNpc, "CreateTexture", dramaId, slot,
                                    Vec(_dramaNpc, "CreateTexture", 2, ModelOffset), ModelScale, null, null);
                    return true;
                }
                object modelData = NpcProbe.Member(NpcProbe.Member(
                    NpcProbe.Member(NpcProbe.Member(unit, "data"), "unitData"), "propertyData"), "modelData");
                if (modelData == null) { Mute(id, "modelData 探不到"); return false; }
                _fillM.Invoke(null, new object[] { modelData, slot,
                    VecFrom(_fillM, 2, ModelOffset), ModelScale, false, true, null });
                return true;
            }
            catch (Exception e)
            {
                Mute(id, "渲染异常 " + e.Message);
                return false;
            }
        }

        // ---- 原生大立绘窗（agent_loop 实机定案的首选路）----

        /// <summary>开游戏自己的放大立绘（NPC 信息页同款，逐像素清晰且实时）。
        /// 探不到/开不上返回 false，调用方回落自建浮层。</summary>
        public static bool TryOpenNativeBig(string id)
        {
            object unit;
            if (string.IsNullOrEmpty(id) || !_units.TryGetValue(id, out unit) || unit == null) return false;
            try
            {
                if (!ProbeBig()) return false;
                object ui = NpcProbe.Static("ui");
                if (ui == null) { BigProbeFail("g.ui 探不到"); return false; }
                object win = NpcProbe.Invoke(ui, "OpenUI", _bigUiType);
                if (win == null) { BigProbeFail("OpenUI(BigPortraitModel) 返回 null"); return false; }
                if (win.GetType().GetMethod("InitData", Inst) == null)
                {
                    NpcProbe.Invoke(ui, "CloseUI", _bigUiType, true);
                    BigProbeFail("窗上没有 InitData");
                    return false;
                }
                NpcProbe.Invoke(win, "InitData", unit);
                _nativeWin = win;
                Log("[portrait] 原生大立绘已开（游戏自己渲，实时清晰）");
                return true;
            }
            catch (Exception e)
            {
                Log("[portrait] 原生大立绘开失败（" + e.Message + "）→ 回落自建");
                CloseNativeBig();
                return false;
            }
        }

        /// <summary>收原生窗。幂等：没开时是空操作。</summary>
        public static void CloseNativeBig()
        {
            if (_nativeWin == null) return;
            _nativeWin = null;
            try
            {
                object ui = NpcProbe.Static("ui");
                if (ui != null && _bigUiType != null) NpcProbe.Invoke(ui, "CloseUI", _bigUiType, true);
            }
            catch (Exception e) { Log("[portrait] 关原生大立绘失败：" + e.Message); }
        }

        /// <summary>原生窗还挂着吗（游戏右键/其它入口会自己关它）——关了就收尾状态，
        /// 否则 Painter 那层的 ESC 会去关一个已经不存在的窗（agent_loop 同款僵尸态教训）。</summary>
        public static bool NativeBigAlive()
        {
            if (_nativeWin == null) return false;
            try
            {
                var go = NpcProbe.Member(_nativeWin, "gameObject");
                if (go == null) { _nativeWin = null; return false; }
                object v = NpcProbe.Member(go, "activeInHierarchy");
                if (v is bool b && !b) { _nativeWin = null; return false; }
                return true;
            }
            catch { _nativeWin = null; return false; }
        }

        /// <summary>UIType.BigPortraitModel 只探一次，探不到永久走自建（日志一行）。</summary>
        private static bool ProbeBig()
        {
            if (_bigProbed) return _bigUiType != null;
            _bigProbed = true;
            try
            {
                foreach (var asm in AppDomain.CurrentDomain.GetAssemblies())
                {
                    Type t = null;
                    try { t = asm.GetType("UIType"); } catch { }
                    if (t == null) continue;
                    var fi = t.GetField("BigPortraitModel", Stat);
                    if (fi != null) _bigUiType = fi.GetValue(null);
                    if (_bigUiType == null)
                    {
                        var pi = t.GetProperty("BigPortraitModel", Stat);
                        if (pi != null) _bigUiType = pi.GetValue(null, null);
                    }
                    break;
                }
            }
            catch { _bigUiType = null; }
            if (_bigUiType == null) BigProbeFail("UIType.BigPortraitModel 不在");
            return _bigUiType != null;
        }

        private static bool _bigFailLogged;
        private static void BigProbeFail(string why)
        {
            if (_bigFailLogged) return;
            _bigFailLogged = true;
            Log("[portrait] 原生大立绘不可用（" + why + "）→ 大立绘永久走自建实时渲染");
        }

        /// <summary>只探一次；形状对不上就永久降级（日志一行，不静默也不刷屏）。</summary>
        private static bool Probe()
        {
            if (_probed) return _fillM != null;
            _probed = true;
            try
            {
                foreach (var asm in AppDomain.CurrentDomain.GetAssemblies())
                {
                    Type t = null;
                    try { t = asm.GetType("PortraitModel"); } catch { }
                    if (t == null) continue;
                    foreach (var mi in t.GetMethods(Stat))
                    {
                        var ps = mi.GetParameters();
                        if (mi.Name == "CreateTextureInModelData" && ps.Length == 7) { _portraitModel = t; _fillM = mi; break; }
                    }
                    if (_fillM != null) break;
                }
                var conf = NpcProbe.Static("conf");
                if (conf != null) _dramaNpc = NpcProbe.Member(conf, "dramaNpc");
            }
            catch (Exception e) { _fillM = null; Log("[portrait] 探测炸了：" + e.Message); }
            if (_fillM == null && !_probeLogged)
            {
                _probeLogged = true;
                Log("[portrait] 游戏立绘管线没探到（PortraitModel.CreateTextureInModelData 不在）→ 头像全部走占位圆");
            }
            return _fillM != null;
        }

        private static int DramaNpcId(object unit)
        {
            if (_dramaNpc == null) return 0;
            try
            {
                object v = NpcProbe.Invoke(_dramaNpc, "GetFiveFlowerDramaNpcID", unit);
                return v == null ? 0 : Convert.ToInt32(v);
            }
            catch { return 0; }
        }

        /// <summary>il2cpp 的 Vector2 和编译期这个 Vector2 不是同一个 Type——按方法签名的参数类型现造，
        /// 否则反射重载匹配永远差这一格（NpcProbe.Call 的 IsInstanceOfType 同款教训）。</summary>
        private static object VecFrom(MethodInfo mi, int argAt, Vector2 val)
        {
            return Build(mi.GetParameters()[argAt].ParameterType, val);
        }

        private static object Vec(object target, string methodName, int argAt, Vector2 val)
        {
            foreach (var mi in target.GetType().GetMethods(Inst))
            {
                if (mi.Name != methodName) continue;
                var ps = mi.GetParameters();
                if (ps.Length > argAt) return Build(ps[argAt].ParameterType, val);
            }
            return val;
        }

        private static object Build(Type vecType, Vector2 val)
        {
            try
            {
                object v = Activator.CreateInstance(vecType);
                var fx = vecType.GetField("x", Inst); var fy = vecType.GetField("y", Inst);
                if (fx != null) fx.SetValue(v, val.x);
                if (fy != null) fy.SetValue(v, val.y);
                return v;
            }
            catch { return val; }
        }

        private static void Mute(string id, string why)
        {
            _failMute[id] = Time.unscaledTime;
            Log("[portrait] " + id + " 立绘失败：" + why + "（5 分钟内不再试这一位）");
        }

        private static void MuteAll(string why)
        {
            if (_probeLogged) return;
            _probeLogged = true;
            Log("[portrait] " + why + " → 本档头像全部占位");
        }
    }
}
