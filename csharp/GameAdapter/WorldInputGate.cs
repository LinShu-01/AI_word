// 打字时借游戏自己的门控：开一个游戏已注册的窗口 → 键盘/ESC/地图点击由游戏自己屏蔽 → 关掉恢复。
//
// 为什么走这条：真机已经证明补丁那条拦不住键盘（docs/journal/2026-12-12-键位隔离/README.md 第六轮 ——
// `InputSDK` 只管手柄键名，`CheckMoveDisables` 一次没被调）。而参考项目的面板之所以天然隔离，
// 靠的是 `g.ui.OpenUI` 登记"打开中"之后**游戏自己**不收世界输入（他们的 09-10 事故复盘 §4.1）。
// 我们没把面板托管进 UIMgr（那要往 g.res 注入预制体），只借一个**游戏本来就注册好的窗**：
// 真机采样到 allUI 里出现过 `Mask`，它就是游戏用来挡操作的那一层。
//
// 三条硬约束，都来自别人用真机换的：
//   ① 关闭只能走 `g.ui.CloseUI`，**绝不 SetActive/Destroy** —— 登记项泄漏 = 世界输入永久冻死；
//   ② 复用优先：`GetUI` 查到就别再 `OpenUI`（重复创建会在游戏 UI 流程里炸）；
//   ③ 留一把强清：`CloseAllUI(保留 MapMain)` —— 真泄漏了玩家还能一键活过来（参考项目的 F7 就是这么救的）。
// 全程反射、逐个 try：探不到就退回"补丁那条路"，不装、不崩、但一定有一行日志说明为什么。
using System;
using System.Collections.Generic;
using System.Reflection;

namespace AIWord
{
    public static class WorldInputGate
    {
        private static readonly BindingFlags Inst =
            BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance;

        private static bool _probed;
        private static Type _typeBase;
        private static ConstructorInfo _ctor2;   // (string, UILayer)
        private static ConstructorInfo _ctor1;   // (string)
        private static MethodInfo _openUi;
        private static MethodInfo _closeUi;
        private static MethodInfo _getUi;
        private static MethodInfo _closeAll;

        // 账只记"这个窗是我们开的、游戏那边登记可能还挂着"。**销账的判据是游戏自己摘了登记**，
        // 不是我们调过一次 CloseUI —— 上一版在调用前就把账清了，CloseUI 抛异常等于把债忘了，
        // 于是"人物动不了"没有任何东西能重试（那把强清键本来就是为了补这个洞）。
        private static string _heldName = "";
        private static long _nextCheck;             // Environment.TickCount，看门狗下次核对的时刻
        private static int _tries;                  // 已补交还的次数（有上限，免得刷 CloseUI）
        private static string _why = "还没探测";

        // 这个包（真机实测）只有 UITypeBase(string, UILayer)，没有 (string) 那个 —— 上一版把可用性判成
// "必须有 (string) 构造"，结果自己把自己判死了，Mask 一次没开过。
private static bool Usable { get { return _probed && _openUi != null && _closeUi != null && (_ctor2 ?? _ctor1) != null; } }

        /// <summary>探测一次（要进存档、g.ui 在才行）。返回是否可用。</summary>
        private static bool Probe(Action<string> log)
        {
            if (_probed) return Usable;
            object ui = NpcProbe.Static("ui");
            if (ui == null) { _why = "g.ui 现在探不到"; return false; }
            _probed = true;

            var t = ui.GetType();
            _openUi = Match(t, "OpenUI", 1);
            _closeUi = Match(t, "CloseUI", 2) ?? Match(t, "CloseUI", 1);
            _getUi = Match(t, "GetUI", 1);
            _closeAll = Match(t, "CloseAllUI", 1) ?? Match(t, "CloseAllUI", 0);

            _typeBase = FindType(t.Assembly, "UITypeBase");
            if (_typeBase != null)
            {
                foreach (var ci in _typeBase.GetConstructors(Inst))
                {
                    var ps = ci.GetParameters();
                    if (ps.Length == 2 && ps[0].ParameterType == typeof(string)) _ctor2 = ci;
                    else if (ps.Length == 1 && ps[0].ParameterType == typeof(string)) _ctor1 = ci;
                }
            }

            _why = "OpenUI=" + Shape(_openUi) + " CloseUI=" + Shape(_closeUi) + " GetUI=" + Shape(_getUi)
                + " CloseAllUI=" + Shape(_closeAll) + " 类型=" + (_typeBase == null ? "探不到 UITypeBase" : _typeBase.FullName)
                + " 构造=" + (_ctor2 != null ? "(str,layer)" : "") + (_ctor1 != null ? "(str)" : "无(str)");
            log("[gate] 门控探测：" + _why);
            return Usable;
        }

        /// <summary>打字开始：借游戏的一个已注册窗口把世界输入挡住。开不上只记一句，聊天照常。</summary>
        public static void Hold(string uiName, Action<string> log)
        {
            // 12-19 15:2x 修真机"快速收放后点不动"：旧版第一行见账挂着就直接返回，
            // 让下面 14:3x 加的"销旧账重开"永远走不到 —— 日志实证收起 0.4s 后重开没有再开 Mask。
            // 账挂着不等于窗还活着：CloseUI 动画会把登记摘掉。必须问游戏登记真值再决定复用/重开。
            if (!Probe(log)) { log("[gate] 门控不可用，本次不挡键（" + _why + "）"); return; }
            object ui = NpcProbe.Static("ui");
            if (ui == null) { log("[gate] g.ui 又没了，本次不挡键"); return; }
            try
            {
                object key = MakeKey(uiName);
                if (key == null) { log("[gate] 造不出 UITypeBase（" + uiName + "）"); return; }

                bool held = _heldName.Length > 0;
                object exist = _getUi == null ? null : NpcProbe.Invoke(ui, _getUi.Name, key);
                if (held && exist != null)
                {
                    // 上一轮的窗登记还活着：复用这一轮，账继续留着（收起时还得还），重置补交次数。
                    // 不能销账 —— 销了 Heal 就不再管，CloseUI 动画摘掉登记后没人补，又回到点不动。
                    _tries = 0;
                    _nextCheck = Environment.TickCount + 1200;
                    log("[gate] " + uiName + " 复用上一轮的窗（登记还在，账保留）");
                    return;
                }
                if (!held && exist != null)
                {
                    // 游戏本来就开着（不是我们借的）：不重复开，也不接手关闭。
                    log("[gate] " + uiName + " 本来就在开着 → 不重复开，也不接手关闭");
                    return;
                }
                // 走到这里：要么账空且登记没开（正常首开），要么账挂着但登记已摘（上一轮 CloseUI 已生效）。
                // 后者必须先销旧账，否则 OpenUI 后 Heal 会把新窗误认成旧债、IsOpen 时又不敢关，永远卡着。
                if (held)
                {
                    log("[gate] " + uiName + " 登记已摘但账还挂着 → 销旧账，重新开窗");
                    _heldName = ""; _tries = 0;
                }

                object inst = NpcProbe.Invoke(ui, _openUi.Name, key);
                if (inst == null) { log("[gate] OpenUI(" + uiName + ") 返回 null → 这条窗名用不了"); return; }
                _heldName = uiName;
                _tries = 0;
                _nextCheck = Environment.TickCount + 1200;
                log("[gate] 已开 " + uiName + " 借门控（此后游戏不收世界键，失焦即关）");
            }
            catch (Exception e) { log("[gate] 开门控窗失败：" + e.Message); }
        }

        /// <summary>打字结束：走管理器的 CloseUI，让游戏自己跑完动画 → CloseUIEnd → 摘登记。
        /// 账先不销 —— 有 GetUI 时由 Heal 核对到登记真没了才算还完。</summary>
        public static void Release(Action<string> log)
        {
            if (_heldName.Length == 0) return;
            string name = _heldName;
            bool sent = CloseNow(name, log);
            if (_getUi == null)
            {
                _heldName = "";
                log("[gate] 已交还 " + name + "（这个包上没有 GetUI，只能信这一次" + (sent ? "" : "，且它失败了") + "）");
                return;
            }
            _nextCheck = Environment.TickCount + 1200;   // 给游戏留出跑动画的时间
            if (!sent) log("[gate] 交还 " + name + " 这次没送出去 → 看门狗稍后重试");
        }

        /// <summary>真机证明这个包上没有 CloseAllUI，所以交还只能按窗名逐个走。</summary>
        private static bool CloseNow(string name, Action<string> log)
        {
            object ui = NpcProbe.Static("ui");
            if (ui == null) { log("[gate] 关 " + name + " 时 g.ui 探不到（多半出了存档）"); return false; }
            try
            {
                object[] args = _closeUi.GetParameters().Length == 2
                    ? new object[] { MakeKey(name), false }
                    : new object[] { MakeKey(name) };
                NpcProbe.Invoke(ui, _closeUi.Name, args);
                return true;
            }
            catch (Exception e) { log("[gate] 关 " + name + " 失败：" + e.Message); return false; }
        }

        /// <summary>看门狗，每帧调（内部节流）：**不在打字了、游戏那边登记还挂着**就补一次 CloseUI。
        /// 有了它就不必占玩家一个键位做手动强清 —— 而且判据是游戏的登记，不是我们记没记账。</summary>
        public static void Heal(Action<string> log)
        {
            if (_heldName.Length == 0) return;
            long now = Environment.TickCount;
            if (now - _nextCheck < 0) return;
            _nextCheck = now + 2000;

            // 12-19 15:2x：面板开着 = Mask 是这一轮合法借的，不能关它（旧版在这里直接 return）。
            // 但"快速收起→再唤出"时上一轮 CloseUI 的动画可能在本轮跑完、把登记摘掉，
            // 那时面板开着却没有 Mask → 游戏世界输入漏回，点面板被游戏抢先处理 = "点不动"。
            // 所以开着时也要核对登记：掉了就当场补开，形成闭环。
            if (Runtime.IsOpen)
            {
                if (!IsLive(_heldName))
                {
                    string lost = _heldName;
                    log("[gate] 面板开着但 " + lost + " 登记已摘 → 补开窗（防世界输入漏回）");
                    _heldName = ""; _tries = 0;
                    Hold(lost, log);
                }
                return;
            }
            // 面板收着 = 真泄漏才补 CloseUI。判据是游戏登记，不是我们记没记账。
            string name = _heldName;
            if (!IsLive(name))
            {
                _heldName = ""; _tries = 0;
                log("[gate] 看门狗确认 " + name + " 已摘登记（键位回玩家）");
                return;
            }
            if (++_tries > 4)
            {
                _heldName = ""; _tries = 0;
                log("[gate] " + name + " 补交还 4 次仍挂着 → 不再刷 CloseUI，人物若动不了就重进存档");
                return;
            }
            log("[gate] 看门狗：" + name + " 还挂着 → 补一次 CloseUI（第 " + _tries + " 次）");
            CloseNow(name, log);
        }

        /// <summary>游戏那边此刻还认这个窗"开着"吗。探不到登记项本身（没有 GetUI、g.ui 没了）就答 false ——
        /// 那时我们既拦不住世界键，也没有可还的东西，继续记账只会让下次 Hold 不开窗。</summary>
        private static bool IsLive(string name)
        {
            if (_getUi == null || name.Length == 0) return false;
            object ui = NpcProbe.Static("ui");
            if (ui == null) return false;
            object key = MakeKey(name);
            if (key == null) return false;
            try { return NpcProbe.Invoke(ui, _getUi.Name, key) != null; }
            catch { return false; }
        }

        /// <summary>强清整个"打开中"集合（保留 MapMain，游戏 HUD 的基座）。泄漏时的唯一解药。</summary>
        public static void ForceClear(Action<string> log)
        {
            if (!_probed) Probe(log);
            object ui = NpcProbe.Static("ui");
            if (ui == null) { log("[gate] g.ui 没了 → 只能重新读档恢复"); return; }
            if (_closeAll != null)
            {
                try
                {
                    var ps = _closeAll.GetParameters();
                    object arg = ps.Length == 1 ? (object)MakeKey("MapMain") : null;
                    _closeAll.Invoke(ui, ps.Length == 1 ? new[] { arg } : null);
                    _heldName = ""; _tries = 0;
                    log("[gate] 已 CloseAllUI 强清（保留 MapMain）");
                    return;
                }
                catch (Exception e) { log("[gate] CloseAllUI 失败，改用逐个关：" + e.Message); }
            }
            // 真机这个包上没有 CloseAllUI。逐个走 CloseUI 反而是**更对**的做法：
            // 它让游戏自己跑完动画 → CloseUIEnd → 摘登记，不绕过契约。
            string[] names = InputGateProbe.OpenNames(ui);
            if (names.Length == 0) { log("[gate] 开着的窗一个都没列出来 → 没法强清（" + _why + "）"); return; }
            int closed = 0;
            foreach (string n in names)
            {
                if (n == "MapMain") continue;
                try
                {
                    object k = MakeKey(n);
                    if (k == null) continue;
                    object[] a = _closeUi.GetParameters().Length == 2 ? new object[] { k, false } : new object[] { k };
                    NpcProbe.Invoke(ui, _closeUi.Name, a);
                    closed++;
                }
                catch (Exception e) { log("[gate] 关 " + n + " 失败：" + e.Message); }
            }
            _heldName = ""; _tries = 0;
            log("[gate] 已逐个交还 " + closed + " 个窗（保留 MapMain）—— 人物应立刻能动");
        }

        private static object MakeKey(string name)
        {
            if (_typeBase == null) return null;
            try
            {
                if (_ctor2 != null)
                {
                    var pt = _ctor2.GetParameters()[1].ParameterType;      // UILayer 枚举
                    object layer = pt.IsEnum ? Enum.ToObject(pt, 0) : Activator.CreateInstance(pt);
                    return _ctor2.Invoke(new object[] { name, layer });
                }
                return _ctor1 == null ? null : _ctor1.Invoke(new object[] { name });
            }
            catch { return _ctor1 == null ? null : Safe(() => _ctor1.Invoke(new object[] { name })); }
        }

        private static object Safe(Func<object> f) { try { return f(); } catch { return null; } }

        private static MethodInfo Match(Type t, string name, int argc)
        {
            foreach (var mi in t.GetMethods(Inst))
            {
                if (mi.Name != name || mi.IsSpecialName) continue;
                if (mi.GetParameters().Length != argc) continue;
                return mi;
            }
            return null;
        }

        private static string Shape(MethodInfo mi)
        {
            if (mi == null) return "无";
            var ps = mi.GetParameters();
            var parts = new List<string>();
            foreach (var p in ps) parts.Add(p.ParameterType.Name);
            return mi.ReturnType.Name + "(" + string.Join(",", parts.ToArray()) + ")";
        }

        private static Type FindType(Assembly asm, string name)
        {
            try { foreach (Type t in asm.GetTypes()) if (t != null && t.Name == name) return t; }
            catch (ReflectionTypeLoadException e)
            {
                foreach (Type t in e.Types) if (t != null && t.Name == name) return t;
            }
            catch { }
            return null;
        }
    }
}
