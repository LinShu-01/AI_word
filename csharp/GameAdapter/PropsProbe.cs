/// <summary>背包只读探针：给自建赠送选物面板提供"游戏背包里真实有什么"。
///
/// 为什么不把反射散在 UI：字段名（allProps / propsCount / propsItem.name）是外部游戏 API，
/// 按 AGENTS.md 第 4 条必须关在 GameAdapter，猜不到就降级并留一行可 grep 日志。
/// 这里只**读**；真正动背包的在 PropsTransfer。碰 g.world 必在主线程（调用方 Painter.Tick）。
/// </summary>
using System;
using System.Collections;
using System.Collections.Generic;
using System.Reflection;

namespace AIWord.GameAdapter
{
    internal static class PropsProbe
    {
        internal sealed class Row
        {
            internal string Name = "";
            internal int Count;
            internal int Grade;
            internal int Type;
            internal object PropsItem;
            internal object Props;
        }

        private const BindingFlags Inst =
            BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance | BindingFlags.FlattenHierarchy;

        /// <summary>玩家背包快照，按本地化后的中文名合并同名栈。读不到返回空表 + 日志，不抛。</summary>
        internal static List<Row> Snapshot(Action<string> log)
        {
            return SnapshotOf(NpcProbe.PlayerUnit(), log);
        }

        /// <summary>任一单位的背包快照（NPC 的「随身之物」也走这里）。unit 为空 → 空表 + 一行日志。</summary>
        internal static List<Row> SnapshotOf(object unit, Action<string> log)
        {
            var result = new List<Row>();
            try
            {
                object player = unit;
                if (player == null) { log?.Invoke("[props] 背包快照：还没进存档（unit 为空）"); return result; }
                object dp = Get(Path(player, "data", "unitData"), "propData");
                if (dp == null) { log?.Invoke("[props] 背包快照：propData 读不到"); return result; }
                object list = Get(dp, "allProps");
                if (list == null) list = Call(dp, "CloneAllProps");
                int n = Count(list);
                if (n <= 0) { log?.Invoke("[props] 背包快照：allProps 读到 0 件（读不到还是真空，需真机判）"); return result; }

                var byName = new Dictionary<string, Row>();
                var order = new List<string>();
                for (int i = 0; i < n; i++)
                {
                    object p = At(list, i);
                    if (p == null) continue;
                    object item = Get(p, "propsItem");
                    string raw = Str(Get(item, "name"));
                    if (string.IsNullOrEmpty(raw)) continue;
                    string name = Localize(raw);
                    int cnt = Math.Max(1, Int(Get(p, "propsCount"), 1));
                    Row row;
                    if (!byName.TryGetValue(name, out row))
                    {
                        row = new Row
                        {
                            Name = name, PropsItem = item, Props = p,
                            Type = Int(Get(item, "type"), 0),
                            Grade = Int(Get(item, "grade"), 0),
                        };
                        byName[name] = row;
                        order.Add(name);
                    }
                    row.Count += cnt;
                }
                foreach (string k in order) result.Add(byName[k]);
                log?.Invoke("[props] 背包快照 " + result.Count + " 种 / " + n + " 栈");
            }
            catch (Exception e)
            {
                log?.Invoke("[props] 背包快照失败（选物按已读部分走）：" + e.Message);
            }
            return result;
        }

        internal static string CategoryOf(int type)
        {
            switch (type)
            {
                case 1: return "丹符";
                case 2: return "秘籍";
                case 3: return "战备";
                case 4:
                case 5: return "材料";
                case 0: return "道具";
                default: return "特殊";
            }
        }

        /// <summary>ConfItemPropsItem 的本地化名。GameTool.LS 是游戏自己的方法；找不到就露原名。</summary>
        internal static string Localize(string raw)
        {
            try
            {
                foreach (var asm in AppDomain.CurrentDomain.GetAssemblies())
                {
                    if (!string.Equals(asm.GetName().Name, "Assembly-CSharp", StringComparison.Ordinal)) continue;
                    var t = asm.GetType("GameTool");
                    if (t == null) continue;
                    var m = t.GetMethod("LS", BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Static,
                                        null, new[] { typeof(string) }, null);
                    if (m != null) return Str(m.Invoke(null, new object[] { raw })) ?? raw;
                    break;
                }
            }
            catch { }
            return raw;
        }

        internal static object Get(object obj, string name)
        {
            if (obj == null) return null;
            try
            {
                var t = obj.GetType();
                var f = t.GetField(name, Inst);
                if (f != null) return f.GetValue(obj);
                var p = t.GetProperty(name, Inst);
                return p == null ? null : p.GetValue(obj, null);
            }
            catch { return null; }
        }

        internal static object Call(object obj, string name, params object[] args)
        {
            if (obj == null) return null;
            try
            {
                var t = obj.GetType();
                foreach (var m in t.GetMethods(Inst))
                {
                    if (m.Name != name) continue;
                    var ps = m.GetParameters();
                    if (ps.Length != args.Length) continue;
                    bool ok = true;
                    for (int i = 0; i < ps.Length; i++)
                        if (args[i] != null && !ps[i].ParameterType.IsInstanceOfType(args[i])) { ok = false; break; }
                    if (!ok) continue;
                    return m.Invoke(obj, args);
                }
            }
            catch { }
            return null;
        }

        private static object Path(object obj, params string[] names)
        {
            object cur = obj;
            for (int i = 0; i < names.Length && cur != null; i++) cur = Get(cur, names[i]);
            return cur;
        }

        internal static int Size(object coll) { return Count(coll); }

        private static int Count(object coll)
        {
            if (coll == null) return 0;
            try
            {
                var p = coll.GetType().GetProperty("Count", Inst);
                if (p != null) return Convert.ToInt32(p.GetValue(coll, null));
                var a = coll as ICollection;
                return a == null ? 0 : a.Count;
            }
            catch { return 0; }
        }

        internal static object At(object coll, int i)
        {
            try
            {
                var m = coll.GetType().GetMethod("get_Item", Inst);
                if (m != null) return m.Invoke(coll, new object[] { i });
            }
            catch { }
            return null;
        }

        private static string Str(object v) { return v == null ? "" : Convert.ToString(v); }

        private static int Int(object v, int fallback)
        {
            try { return v == null ? fallback : Convert.ToInt32(v); }
            catch { return fallback; }
        }
    }
}
