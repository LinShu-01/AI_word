// 读游戏「此刻开着哪些窗」的那一层。
//
// 只留这一件事：WorldInputGate.ForceClear 要把登记着的窗逐个交还，而这个包里
// 没有"列出开着的窗"的现成方法，只能读 g.ui.allUI 的键名（见 docs/journal/2026-12-12-键位隔离/）。
//
// 原来这里还有一套「把 UIMgr 的形状打进日志」的探测（Dump / Watch，每 3 秒反射一次
// 整个程序集找 Input/Hotkey 类型）。那个问题已经答完了，而它的代价落在主线程上，
// 所以 2026-12-13 随卡顿一并删掉；要重看形状，翻那份 journal 或临时加回来。
using System;
using System.Collections.Generic;
using System.Reflection;

namespace AIWord
{
    public static class InputGateProbe
    {
        private const BindingFlags Inst =
            BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance | BindingFlags.FlattenHierarchy;

        /// <summary>此刻"打开中"的窗名。拿不到就当没有，绝不猜。</summary>
        public static string[] OpenNames(object ui)
        {
            try
            {
                string[] ks = KeysOf(NpcProbe.Member(ui, "allUI"), 24);
                return ks ?? new string[0];
            }
            catch { return new string[0]; }
        }

        /// <summary>il2cpp 字典的 Keys 属性不好当 IEnumerable 用，走 GetEnumerator + Current.Key。
        /// 键名（窗名）是这一层最有信息量的东西 —— 它直接告诉我们"游戏认为此刻开着哪些窗"。</summary>
        private static string[] KeysOf(object dict, int cap)
        {
            try
            {
                var en = dict.GetType().GetMethod("GetEnumerator", Inst);
                if (en == null) return null;
                object e = Safe(() => en.Invoke(dict, null));
                if (e == null) return null;
                var move = e.GetType().GetMethod("MoveNext", Inst);
                var cur = e.GetType().GetProperty("Current", Inst);
                if (move == null || cur == null) return null;
                var outp = new List<string>();
                for (int i = 0; i < cap; i++)
                {
                    object more = Safe(() => move.Invoke(e, null));
                    if (!(more is bool) || !(bool)more) break;
                    object kv = cur.GetValue(e, null);
                    object k = kv == null ? null : NpcProbe.Member(kv, "Key");
                    outp.Add(k == null ? "?" : Convert.ToString(k));
                }
                return outp.ToArray();
            }
            catch { return null; }
        }

        private static object Safe(Func<object> f)
        {
            try { return f(); } catch { return null; }
        }
    }
}
