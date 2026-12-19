// 指针在面板上时滚轮只归面板：把读滚轮的那个人在**那一帧**跳过。
//
// 为什么补 CameraCtrl：滚轮缩放地图不是 uGUI 事件 —— 全程序集里没有任何 IScrollHandler
// （`--grep "Wheel|OnScroll|MouseScroll"` 扫 Assembly-CSharp 是 0 条），也没有带 Axis/Scroll 的
// 输入出口（InputSDK/InputMgr/InputBase 上都没有），所以它是某个 Update 直接读
// `Input.GetAxis("Mouse ScrollWheel")`。而 `Input` 那批方法是 internal call，补不了 →
// 只能补读它的人。相机上的 `orthoSize` / `levelsData`（境界档位表）就是缩放本体。
//
// 为什么不是"面板开着就一直跳过"：那样游戏的相机跟随、震动、剧情运镜会长期不跑，
// 是事故不是隔离。只在滚轮真的动了的那一帧跳过，代价是那一帧相机不动 —— 肉眼看不出来。
//
// 12-13 真机把这条判据推翻了一半：日志显示 CameraCtrl.Update/LateUpdate **确实跳了 468 帧**，
// 地图照样缩放 —— 说明读滚轮的不是这两个出口。所以补了两件事：
//   ① 目标加上 FixedUpdate（CameraCtrl 三个更新口都在，之前只补了两个）；
//   ② 直接拦**轴本身**：UnityEngine.Input.GetAxis / GetAxisRaw 是托管方法（在
//      UnityEngine.InputLegacyModule 里，ceildump 实测有），用**后缀**把滚轮轴在
//      "指针在面板上"时答成 0。后缀而不是前缀：真值就在 __result 里，
//      判"这帧到底滚没滚"不必再读一次被我们自己拦掉的 API。
// 面板开着时游戏问过的**其他轴名**也记下来进日志 —— 万一它用的是自定义轴名，
// 这一行直接告诉我们叫什么，不用再猜一轮。
//
// 纪律同别处：每个补丁单独 try（规则 5），装了几个、跳了几次都要有日志（规则 6）。
using System;
using System.Collections.Generic;
using System.Reflection;
using HarmonyLib;
using UnityEngine;

namespace AIWord
{
    public static class WorldWheelGate
    {
        private static readonly string[] ZoomTypes = { "CameraCtrl" };
        private static readonly string[] ZoomMethods = { "Update", "LateUpdate", "FixedUpdate" };

        private static readonly BindingFlags All =
            BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance | BindingFlags.Static;

        private static HarmonyLib.Harmony _harmony;
        private static readonly List<MethodBase> _patched = new List<MethodBase>();
        private static readonly List<MethodBase> _targets = new List<MethodBase>();
        private static readonly Dictionary<string, long> _skips = new Dictionary<string, long>();
        private static readonly List<MethodBase> _axisPatched = new List<MethodBase>();
        private static readonly List<string> _otherAxes = new List<string>();
        private static int _axisMuted;
        private static bool _scanned;
        private static bool _open;

        /// <summary>面板开 → 挂上，面板收 → 逻辑立即放行、物理补丁可延迟撤（连按 F7 不再反复 patch/unpatch）。
        /// 类型只在第一次开面板时扫一遍并缓存；宽限期过后必须真撤，正常走路不该替我们的空判断付钱。</summary>
        public static void SetOpen(bool open, Action<string> log, bool deferUninstall = false)
        {
            if (open == _open) return;
            _open = open;
            if (open) Install(log);
            else if (!deferUninstall) Uninstall(log);
        }

        private static void Install(Action<string> log)
        {
            if (_patched.Count > 0 || _axisPatched.Count > 0) return;
            try
            {
                if (_harmony == null) _harmony = new HarmonyLib.Harmony("AIWord.WorldWheelGate");
                ScreenAxis(log);
                if (!_scanned)
                {
                    _scanned = true;
                    Type g = NpcProbe.GameType();
                    if (g == null) { log("[wheel] 探不到游戏程序集 → 滚轮拦截不装"); return; }
                    foreach (string tn in ZoomTypes)
                    {
                        Type t = FindType(g.Assembly, tn);
                        if (t == null) { log("[wheel] 探不到类型 " + tn + "（这条跳过）"); continue; }
                        foreach (var mi in t.GetMethods(All))
                        {
                            if (mi.DeclaringType != t || mi.IsSpecialName) continue;
                            if (mi.ReturnType != typeof(void) || mi.GetParameters().Length != 0) continue;
                            foreach (string w in ZoomMethods)
                                if (mi.Name == w) { _targets.Add(mi); break; }
                        }
                    }
                    if (_targets.Count == 0) log("[wheel] 一个缩放出口都没补上 → 滚轮还会同时动游戏");
                }
                if (_targets.Count == 0) return;
                var pre = new HarmonyMethod(typeof(WorldWheelGate).GetMethod("Skip", All));
                foreach (var mi in _targets)
                {
                    try
                    {
                        _harmony.Patch(mi, prefix: pre);
                        _patched.Add(mi);
                        log("[wheel] 已补（指针在面板上滚轮时跳过）" + mi.DeclaringType.Name + "." + mi.Name);
                    }
                    catch (Exception e) { log("[wheel] " + mi.DeclaringType.Name + "." + mi.Name + " 补丁失败：" + e.Message); }
                }
            }
            catch (Exception e) { log("[wheel] 拦截装不上：" + e.Message); }
        }

        /// <summary>拦 UnityEngine.Input 的取轴出口。逐个 try：引擎方法在 IL2CPP 下能不能补
        /// 是实测问题不是推理问题，装不上要有话说。</summary>
        private static void ScreenAxis(Action<string> log)
        {
            TryScreen(log, "GetAxis", "PostGetAxis");
            TryScreen(log, "GetAxisRaw", "PostGetAxisRaw");
        }

        private static void TryScreen(Action<string> log, string method, string postfix)
        {
            try
            {
                var mi = typeof(UnityEngine.Input).GetMethod(method,
                    BindingFlags.Public | BindingFlags.Static, null, new[] { typeof(string) }, null);
                if (mi == null) { log("[wheel] UnityEngine.Input." + method + " 探不到 → 这条轴拦截不装"); return; }
                _harmony.Patch(mi, postfix: new HarmonyMethod(typeof(WorldWheelGate).GetMethod(postfix, All)));
                _axisPatched.Add(mi);
                log("[wheel] 已补轴拦截 " + method + "（指针在面板上时滚轮轴答 0）");
            }
            catch (Exception e) { log("[wheel] " + method + " 轴拦截装不上：" + e.Message); }
        }

        public static void PostGetAxis(string axisName, ref float __result) { Screen(axisName, ref __result); }
        public static void PostGetAxisRaw(string axisName, ref float __result) { Screen(axisName, ref __result); }

        private static void Screen(string axisName, ref float value)
        {
            if (!Runtime.PointerOnPanel) return;
            if (!IsWheelAxis(axisName))
            {
                // 记住面板上问过的非滚轮轴名：真机若"还是双响"，这行直接给出游戏用的轴名
                if (!string.IsNullOrEmpty(axisName) && _otherAxes.Count < 6 && !_otherAxes.Contains(axisName))
                    _otherAxes.Add(axisName);
                return;
            }
            if (Mathf.Abs(value) < 0.01f) return;
            value = 0f;
            _axisMuted++;
        }

        private static bool IsWheelAxis(string name)
        {
            if (string.IsNullOrEmpty(name)) return false;
            return name.IndexOf("Scroll", StringComparison.OrdinalIgnoreCase) >= 0
                || name.IndexOf("Wheel", StringComparison.OrdinalIgnoreCase) >= 0;
        }

        /// <summary>void 目标的前缀：返回 false = 这一帧整段不跑。</summary>
        public static bool Skip(MethodBase __originalMethod)
        {
            if (!Runtime.WheelIsOurs) return true;
            string who = (__originalMethod != null && __originalMethod.DeclaringType != null)
                ? __originalMethod.DeclaringType.Name + "." + __originalMethod.Name : "?";
            long was;
            _skips.TryGetValue(who, out was);
            _skips[who] = was + 1;
            return false;
        }

        public static string Summary()
        {
            var parts = new List<string>();
            foreach (var kv in _skips)
                if (parts.Count < 6) parts.Add(kv.Key + "=" + kv.Value);
            return "滚轮拦截：出口补丁 " + _patched.Count + " 个｜轴拦截 " + _axisPatched.Count
                + " 条、抹掉 " + _axisMuted + " 次（面板" + (_open ? "开着" : "收起，已撤")
                + "）｜跳过 "
                + (parts.Count > 0 ? string.Join(" ", parts.ToArray()) : "0 次（说明缩放不在这些出口上）")
                + "｜面板上问过的其他轴 " + (_otherAxes.Count > 0 ? string.Join(",", _otherAxes.ToArray()) : "无");
        }

        public static void Uninstall(Action<string> log)
        {
            _open = false;
            if (_harmony == null) return;
            int n = 0;
            foreach (var mi in _patched)
            {
                try { _harmony.Unpatch(mi, HarmonyPatchType.All, _harmony.Id); n++; }
                catch (Exception e) { if (log != null) log("[wheel] 撤销拦截失败：" + e.Message); }
            }
            foreach (var mi in _axisPatched)
            {
                // 引擎方法上留补丁比留自己的还危险：别的 MOD 也读这两个出口
                try { _harmony.Unpatch(mi, HarmonyPatchType.All, _harmony.Id); n++; }
                catch (Exception e) { if (log != null) log("[wheel] 撤销轴拦截失败：" + e.Message); }
            }
            if (log != null && n > 0) log("[wheel] 已撤销 " + n + " 个滚轮拦截补丁");
            _patched.Clear();
            _axisPatched.Clear();
        }

        private static Type FindType(Assembly asm, string name)
        {
            try
            {
                var direct = asm.GetType(name);
                if (direct != null) return direct;
            }
            catch { }
            try
            {
                foreach (Type t in asm.GetTypes()) if (t != null && t.Name == name) return t;
            }
            catch (ReflectionTypeLoadException e)
            {
                foreach (Type t in e.Types) if (t != null && t.Name == name) return t;
            }
            catch { }
            return null;
        }
    }
}
