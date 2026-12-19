// 打字时让游戏的取键出口答"没按"。**只在面板开着时挂，收起就全部撤掉。**
//
// 为什么范围缩到 InputSDK.GetKey/GetKeyDown/GetKeyUp 这三条（2026-12-13 依真机计数改）：
//   ① 旧版按"名字里含 Input/Move/Key/Update"在 7 个类型里扫，最多挂 14 个补丁，
//      其中真正被调到的只有 InputBase.Update 和 InputSDK.GetKey*；
//   ② 实机 12 秒一跳的计数：InputBase.Update ≈ 23 万次、InputSDK.GetKey ≈ 67 万次 ——
//      也就是每秒两万/六万七千次补丁调用。面板关着的时候玩家也在为它付钱，
//      这就是"装了 MOD 大地图发卡"的主要来源；
//   ③ 那批 void 目标（UnitPlayerInputCtrl.Update / .Move、DLC 同名、UnitInputCtrl.Update、
//      InputMgr.UpdateInput）**整局几乎不跑**（计数 0 和 1）—— 拦不到键盘，
//      而 InputBase.Update 是每个单位都在跑的那条：打字时把它整段跳过 = 一帧里几百个单位的
//      输入更新都不跑。少跑一会儿叫静音，一直不跑叫事故，而且它根本不是玩家那条键位；
//   ④ 键盘 WASD 从来不走 InputSDK（旧日志里键名只有 A,B,Y,X,Stick…= 手柄），
//      挡键盘的是 WorldInputGate 借的 Mask 窗登记，不是这里。
// 所以：只留证明有效、且不改游戏行为的那三条（答"没按"，不跳过任何 Update），
// 并且把它们的生命周期绑到面板开合上 —— 玩家正常玩游戏的帧里一个补丁都不留。
//
// 纪律不变：每条单独 try；装不上要有日志（只报一次，不刷屏）；面板关了必须撤干净
// （补丁留在游戏身上会比 DLL 活得久）。
using System;
using System.Collections.Generic;
using System.Reflection;
using HarmonyLib;

namespace AIWord
{
    public static class InputMutePatch
    {
        private static readonly string[] Names = { "GetKey", "GetKeyDown", "GetKeyUp" };

        private static readonly BindingFlags All =
            BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance | BindingFlags.Static;

        private static HarmonyLib.Harmony _harmony;
        private static readonly List<MethodBase> _patched = new List<MethodBase>();
        private static bool _open;
        private static bool _missing;        // 这套出口不存在 → 只说一次，别每次开面板都刷
        private static int _asked, _muted;

        public static int Count { get { return _patched.Count; } }

        /// <summary>面板开 → 挂上，面板收 → 逻辑立即放行、物理补丁可延迟撤（连按 F7 不再反复 patch/unpatch）。</summary>
        public static void SetOpen(bool open, Action<string> log, bool deferUninstall = false)
        {
            if (open == _open) return;
            _open = open;
            if (open) Install(log);
            else if (!deferUninstall) Uninstall(log);
        }

        private static void Install(Action<string> log)
        {
            if (_patched.Count > 0 || _missing) return;
            try
            {
                Type g = NpcProbe.GameType();
                if (g == null) { _missing = true; log("[gate] 探不到游戏程序集 → 取键静音不装"); return; }
                Type sdk = null;
                try { sdk = g.Assembly.GetType("InputSDK", false); } catch { }
                if (sdk == null)
                    foreach (Type t in Types(g.Assembly)) if (t != null && t.Name == "InputSDK") { sdk = t; break; }
                if (sdk == null) { _missing = true; log("[gate] 这个包里没有 InputSDK → 取键静音不装（键位隔离只剩 Mask 登记那条）"); return; }

                _harmony = new HarmonyLib.Harmony("AIWord.InputMute");
                foreach (string n in Names)
                {
                    MethodInfo mi = null;
                    foreach (var c in sdk.GetMethods(All))
                    {
                        if (c.Name != n || c.DeclaringType != sdk) continue;
                        var ps = c.GetParameters();
                        if (c.ReturnType != typeof(bool) || ps.Length != 1) continue;
                        if (ps[0].ParameterType.Name != "InputButton") continue;
                        mi = c; break;
                    }
                    if (mi == null) { log("[gate] InputSDK." + n + " 形状不对（bool + 单参 InputButton）→ 这条不补"); continue; }
                    try
                    {
                        // 前缀**不要** __args / __originalMethod：那两个参数会逼 Harmony 每次调用
                        // 现造一个 object[] 和一个 MethodBase 包装 —— 六万次/秒就是六万个垃圾。
                        var pre = new HarmonyMethod(typeof(InputMutePatch).GetMethod("Skip" + n, All));
                        _harmony.Patch(mi, prefix: pre);
                        _patched.Add(mi);
                    }
                    catch (Exception e) { log("[gate] InputSDK." + n + " 补丁失败（跳过这条）：" + e.Message); }
                }
                log("[gate] 取键静音已挂 " + _patched.Count + " 条（面板开着期间生效，收起即撤）");
            }
            catch (Exception e) { log("[gate] Harmony 不可用（打字时游戏仍会收键）：" + e.Message); }
        }

        public static bool SkipGetKey(ref bool __result) { return Skip(ref __result); }
        public static bool SkipGetKeyDown(ref bool __result) { return Skip(ref __result); }
        public static bool SkipGetKeyUp(ref bool __result) { return Skip(ref __result); }

        /// <summary>不打字 → 原样放行；打字 → 答"没按"并跳过原方法体（它只是回答一个 bool，不跳过任何更新）。</summary>
        private static bool Skip(ref bool __result)
        {
            _asked++;
            if (!Runtime.IsTyping) return true;
            __result = false;
            _muted++;
            return false;
        }

        public static string Summary()
        {
            return "取键出口：补丁 " + _patched.Count + " 条（只在面板开着时挂着）｜被问 "
                + _asked + " / 抹掉 " + _muted;
        }

        public static void Uninstall(Action<string> log)
        {
            _open = false;
            if (_harmony == null) return;
            foreach (var mi in _patched)
            {
                try { _harmony.Unpatch(mi, HarmonyPatchType.All, _harmony.Id); }
                catch (Exception e) { if (log != null) log("[gate] 撤销补丁失败：" + e.Message); }
            }
            if (log != null) log("[gate] 已撤销 " + _patched.Count + " 个取键补丁");
            _patched.Clear();
            _harmony = null;
        }

        private static IEnumerable<Type> Types(Assembly asm)
        {
            try { return asm.GetTypes(); }
            catch (ReflectionTypeLoadException e) { return e.Types; }
            catch { return new List<Type>(); }
        }
    }
}
