// 打字时的焦点守卫：把「抢走输入框选中」的尝试弹回去。
//
// 病（12-14 真机日志实锤）：面板开着、玩家点了输入框之后，游戏里某个组件
// （选中=G:btnOK，游戏自己某确认框的确定钮）**每帧**重新 Select 它自己，
// 我们的 TryHoldFocus 每 15 帧抢回 → 选中态高频震荡 ⇒「进入打字/退出打字」抖 ⇒
// ① 取键静音跟着抖，按键漏给游戏；② 光标/按钮高亮态跟着抖 = 玩家看到的「光标闪烁」。
// 逐帧打架赢不了，打架本身就是病。所以直接给 EventSystem.SetSelectedGameObject 挂前缀：
// 我们持有选中且想打字时，任何把选中改成「面板外对象」的尝试一律弹回；
// 面板内部的选中变化（玩家点我们自己的按钮）放行。
//
// 为什么这一处就能拦全：Selectable.Select()、InputModule 的点选、手工 SetSelectedGameObject，
// 最终全都汇到 EventSystem.SetSelectedGameObject —— 选中变化没有别的路。
//
// 纪律同别处：每个重载单独 try；装不上降级回旧行为（TryHoldFocus 继续抢）+ 一行日志；
// 面板收起即撤（补丁挂在引擎类上，比 DLL 活得久）。
using System;
using System.Collections.Generic;
using System.Reflection;
using HarmonyLib;
using UnityEngine;
using UnityEngine.EventSystems;

namespace AIWord
{
    public static class FocusGuard
    {
        private static readonly BindingFlags All =
            BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Static;

        private static HarmonyLib.Harmony _harmony;
        private static readonly List<MethodBase> _patched = new List<MethodBase>();
        private static Action<string> _log = delegate { };
        private static bool _open;
        private static bool _tried;
        private static int _blocked;
        private static int _named = 3;   // 贼的路径只报前 3 次，别刷屏

        /// <summary>面板开 → 挂上，面板收 → 逻辑立即放行、物理补丁可延迟撤（连按 F7 不再反复 patch/unpatch）。</summary>
        public static void SetOpen(bool open, Action<string> log, bool deferUninstall = false)
        {
            if (log != null) _log = log;
            if (open == _open) return;
            _open = open;
            if (open) Install();
            else if (!deferUninstall) Uninstall();
        }

        private static void Install()
        {
            if (_patched.Count > 0 || _tried) return;
            _tried = true;
            try
            {
                _harmony = new HarmonyLib.Harmony("AIWord.FocusGuard");
                foreach (var mi in typeof(EventSystem).GetMethods(BindingFlags.Public | BindingFlags.Instance))
                {
                    if (mi.Name != "SetSelectedGameObject") continue;
                    try
                    {
                        _harmony.Patch(mi, prefix: new HarmonyMethod(typeof(FocusGuard).GetMethod("Guard", All)));
                        _patched.Add(mi);
                    }
                    catch (Exception e) { _log("[focus] SetSelectedGameObject(" + mi.GetParameters().Length + " 参) 补丁失败：" + e.Message); }
                }
                if (_patched.Count > 0)
                    _log("[focus] 焦点守卫已挂 " + _patched.Count + " 条（打字时弹回面板外的抢选中）");
                else
                    _log("[focus] SetSelectedGameObject 一条都没补上 → 降级回逐帧抢焦点，光标可能闪");
            }
            catch (Exception e) { _log("[focus] 焦点守卫不可用：" + e.Message); }
        }

        /// <summary>前缀：返回 false = 弹回这次选中变更。
        /// 只在四条全满足时才弹：面板开 + 玩家想打字 + 此刻选中就在我们手里 + 目标在面板外。
        /// 其余一律放行 —— 包括我们自己抢回的那次（那时选中还在贼手里，第三条不成立）。</summary>
        private static bool Guard(GameObject selected)
        {
            try
            {
                if (!_open || !Runtime.WantsType) return true;
                GameObject field = Runtime.TypingFieldGo;
                if (field == null) return true;
                var es = EventSystem.current;
                if (es == null) return true;
                if (es.currentSelectedGameObject != field) return true;
                if (selected == field) return true;
                if (selected != null && Runtime.IsOurUi(selected)) return true;
                _blocked++;
                if (_named > 0)
                {
                    _named--;
                    _log("[focus] 弹回抢选中 → " + (selected != null ? PathOf(selected) : "null")
                         + "（累计 " + _blocked + " 次；我们持有 " + field.name + "）");
                }
                return false;
            }
            catch (Exception) { return true; }   // 守卫自己炸了就放行：最坏退回旧的打架状态
        }

        /// <summary>贼的完整路径（最多 8 级）：G:btnOK 到底挂在哪个窗上，这行直接说清。</summary>
        private static string PathOf(GameObject go)
        {
            try
            {
                var parts = new List<string>();
                var t = go.transform;
                while (t != null && parts.Count < 8) { parts.Insert(0, t.name); t = t.parent; }
                return string.Join("/", parts.ToArray());
            }
            catch (Exception) { return "?"; }
        }

        public static void Uninstall()
        {
            _open = false;
            if (_harmony == null) return;
            foreach (var mi in _patched)
            {
                try { _harmony.Unpatch(mi, HarmonyPatchType.All, _harmony.Id); }
                catch (Exception e) { _log("[focus] 撤守卫补丁失败：" + e.Message); }
            }
            _patched.Clear();
            _harmony = null;
        }
    }
}
