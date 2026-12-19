// 点击优先：解「降层后聊天面板按钮点不到」的两难（2026-12-19）。
//
// 病：用户要游戏详情浮层盖住聊天面板 → 必须把自建 Canvas 从 Overlay 降到 ScreenSpaceCamera(低 order)。
// 但游戏自己的全屏门控窗 Mask(order=10400，借来挡键盘的，同一台相机)会同屏盖住我们，
// EventSystem 射线先命中 Mask → 点击落到 Mask 上，我们面板的按钮全失效。
// 真机探针实证：我们的 Image 明明在命中列表里，只是排在 Mask 后面（不是几何没命中、不是坐标崩）。
//
// 做法：patch EventSystem.RaycastAll 的 postfix —— 面板开着、且指针确实命中我们面板时，
// 把属于我们的命中按原顺序提到列表最前；指针不在面板上就一个字节都不动（游戏照常点）。
// 只重排 EventSystem 交给 InputModule 的射线结果，不改渲染层级、不碰任何游戏对象 ——
// 于是「详情盖住聊天」与「面板按钮能点」两全，不再二选一。
//
// 纪律同其它输入补丁：生命周期绑面板开合（开面板装、收面板延迟撤），正常玩游戏的帧里不留补丁；
// 每个重载单独 try，装不上只打一行日志降级（不会把启动搞崩）。
using System;
using System.Collections.Generic;
using System.Reflection;
using HarmonyLib;
using UnityEngine.EventSystems;

namespace AIWord
{
    public static class ClickPriority
    {
        private static HarmonyLib.Harmony _harmony;
        private static readonly List<MethodBase> _patched = new List<MethodBase>();
        private static Action<string> _log = delegate { };
        private static bool _open;
        private static int _boosted;
        private static int _named = 3;   // 只在头几次重排时打日志，别刷屏
        private static int _diag = 3;    // 头几次 postfix 被调用时打诊断：确认 IL2CPP 下真跑起来了
        // 12-19 15:5x 诊断盲点：_diag 只在重开头 3 次 postfix 打，全落在弹出动画期
        // （那时鼠标不在面板上、hits=1），玩家真正点 NPC 行那一刻的命中详情从来没记录过 ——
        // 四轮"点不动"都修在门控/参数上，正因为没有这条证据。改为按真实鼠标按下打详情。
        private static int _clickDiagLeft = 12;
        private static long _lastClickDiagTick;

        public static int Count { get { return _patched.Count; } }

        /// <summary>面板开 → 挂上，面板收 → 逻辑立即放行、物理补丁可延迟撤（连按 F7 不反复装卸）。</summary>
        public static void SetOpen(bool open, Action<string> log, bool deferUninstall = false)
        {
            if (log != null) _log = log;
            if (open == _open) return;
            _open = open;
            // 每次重开都重置诊断额度：12-19 15:2x 真机首开用完后，重开后零日志无法判断
            // postfix 到底跑没跑（"点不动"恰恰发生在重开那轮）。三条足够看类型与 hits 数。
            if (open) { _diag = 3; _clickDiagLeft = 12; Install(); }
            else if (!deferUninstall) Uninstall();
        }

        private static void Install()
        {
            if (_patched.Count > 0) return;
            try
            {
                _harmony = new HarmonyLib.Harmony("AIWord.ClickPriority");
                foreach (var mi in typeof(EventSystem).GetMethods(BindingFlags.Public | BindingFlags.Instance))
                {
                    if (mi.Name != "RaycastAll") continue;
                    var ps = mi.GetParameters();
                    // 不再只补 2 参：UGUI 这个包 RaycastAll 有 2 参和 3 参（带 predicate）两个重载，
                    // 游戏走哪个不定；只补 2 参时若游戏实际调 3 参 → 补丁挂了却永远不被调用。
                    // 两个都补，postfix 按位置取参（见 Boost），不依赖参数个数。
                    try
                    {
                        _harmony.Patch(mi, postfix: new HarmonyMethod(typeof(ClickPriority).GetMethod("Boost",
                            BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Static)));
                        _patched.Add(mi);
                    }
                    catch (Exception e) { _log("[click] RaycastAll(" + ps.Length + " 参) 补丁失败：" + e.Message); }
                }
                if (_patched.Count > 0)
                    _log("[click] 点击优先补丁已挂 " + _patched.Count + " 条（面板内命中提到射线最前）");
                else
                    _log("[click] RaycastAll 一条都没补上 → 降层下面板按钮可能点不到（降级）");
            }
            catch (Exception e) { _log("[click] 点击优先补丁不可用：" + e.Message); }
        }

        /// <summary>postfix：按位置接 RaycastAll 的两个参数，第二个（__1）是射线命中结果 List。
        /// 只在"面板开着 + 指针命中我们面板 + 我们不在最前"时重排；其余情况零改动。
        ///
        /// 12-19 14:3x 修偶发点击失效：原用 `object[] __args` —— LogWriteProbe.cs:94 的血泪笔记实测
        /// IL2CPP 下 object[] 参数会让 Harmony 报 "IL Compile Error"、postfix 静默不执行；真机日志也印证
        /// （补丁"已挂 1 条"但全会话零条"提到最前"）。改成 `Il2CppSystem.Object __0, __1` 强类型按位置接
        /// （基类接派生实参，Harmony 不再 IL 编译失败），内部 TryCast 成 List。2 参/3 参重载都挂，
        /// 第二个参数都是命中列表，__1 都接得到。头几次打诊断日志确认 postfix 真跑了、类型对。</summary>
        private static void Boost(Il2CppSystem.Object __0, Il2CppSystem.Object __1)
        {
            if (!_open || __1 == null) return;
            Il2CppSystem.Collections.Generic.List<RaycastResult> hits;
            try { hits = __1.TryCast<Il2CppSystem.Collections.Generic.List<RaycastResult>>(); }
            catch (Exception e)
            {
                hits = null;
                if (_diag > 0) { _diag--; _log("[click] 命中列表转型失败：" + e.Message); }
            }
            if (_diag > 0)
            {
                _diag--;
                string t = "null";
                try { t = __1.GetType().FullName; } catch { }
                _log("[click] postfix 已触发 arg1=" + t + " hits=" + (hits == null ? "null" : hits.Count.ToString()));
            }
            if (hits == null) return;

            // 12-19 15:5x：真实鼠标按下的那一帧，无条件打一行原始命中详情（不受 _diag 额度限制）。
            // 这是定位"点不动"的关键证据：看清楚点击时射线到底打到了谁、有没有认出我们的面板、
            // 我们是不是已经在最前。每次面板开重置 _clickDiagLeft=12、两次至少隔 150ms，防刷屏。
            if (_clickDiagLeft > 0)
            {
                try
                {
                    if (UnityEngine.Input.GetMouseButtonDown(0))
                    {
                        long now = Environment.TickCount;
                        if (now - _lastClickDiagTick >= 150)
                        {
                            _lastClickDiagTick = now;
                            _clickDiagLeft--;
                            string detail = "";
                            int n0 = hits.Count;
                            for (int i = 0; i < n0 && i < 8; i++)
                            {
                                var go = hits[i].gameObject;
                                bool our = go != null && Runtime.IsOurUi(go);
                                detail += "\n      [" + i + "] " + (go == null ? "null" : go.name)
                                       + "/层" + (go == null ? -1 : go.layer)
                                       + "/深" + hits[i].depth + (our ? " ★我们" : " 游戏");
                            }
                            _log("[click] ★点击诊断 hits=" + n0 + "（原始顺序）："
                                 + (detail.Length > 0 ? detail : "（空，射线没打到任何图形）"));
                        }
                    }
                }
                catch (Exception e) { if (_diag > 0) { _diag--; _log("[click] 点击诊断失败：" + e.Message); } }
            }

            if (hits.Count < 2) return;
            try
            {
                int n = hits.Count;
                var isOurs = new bool[n];
                int ours = 0;
                for (int i = 0; i < n; i++)
                {
                    var go = hits[i].gameObject;
                    if (go != null && Runtime.IsOurUi(go)) { isOurs[i] = true; ours++; }
                }
                // 命中里有我们对象时打一行判据小结（同样不受额度限制，跟上面的原始命中对照）。
                if (ours > 0 && _clickDiagLeft < 12)
                    _log("[click]   判据小结：ours=" + ours + " 首个命中=" + (isOurs[0] ? "我们(已在最前)" : "游戏(需重排)"));
                if (ours == 0) return;                       // 指针不在面板上 → 游戏射线原样，绝不干预
                bool alreadyTop = false;
                for (int i = 0; i < n && !alreadyTop; i++) alreadyTop = isOurs[i];
                if (alreadyTop) return;                      // 我们本来就在最前 → 不用动

                // 我们命中按原相对顺序提到最前，其余保持原相对顺序（稳定重排）
                var ordered = new System.Collections.Generic.List<RaycastResult>(n);
                for (int i = 0; i < n; i++) if (isOurs[i]) ordered.Add(hits[i]);
                for (int i = 0; i < n; i++) if (!isOurs[i]) ordered.Add(hits[i]);

                hits.Clear();
                for (int i = 0; i < ordered.Count; i++) hits.Add(ordered[i]);

                _boosted++;
                if (_named > 0)
                {
                    _named--;
                    _log("[click] 面板命中提到射线最前（第 " + _boosted + " 次，共 " + ours + " 条命中）");
                }
            }
            catch (Exception e)
            {
                if (_named > 0) { _named--; _log("[click] 重排射线失败：" + e.Message); }
            }
        }

        public static void Uninstall()
        {
            _open = false;
            if (_harmony == null) return;
            foreach (var mi in _patched)
            {
                try { _harmony.Unpatch(mi, HarmonyPatchType.All, _harmony.Id); }
                catch (Exception e) { _log("[click] 撤点击补丁失败：" + e.Message); }
            }
            _patched.Clear();
            _harmony = null;
        }
    }
}
