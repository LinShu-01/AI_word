// NPC 的客观资料采集：把游戏里的"这个人是谁"读成中文键值行，交给大脑拼进 system。
//
// 为什么要这一份：模型只有名字时，"李秋水"和玩家之间任何一句对话都是凭想象编的。
// 性别/境界/宗门/性格/态度本来就读得到，不该要玩家一个个手写。
//
// 三条硬规矩（和 NpcProbe 同一套）：
//  ① 全走反射探测，探不到**就不写这一条**。把 `grade_name_3` 这类没翻成的本地化键发给模型
//     比不发更糟 —— 它会照着键名说话。
//  ② 中文在这一侧出齐：大脑不碰游戏对象，也不该养一份枚举表（它只决定怎么说，不决定是什么）。
//  ③ 只收**稳定**的。态度是每句都在变的数，这里给的是**量化档位**：原始值进 system 会
//     每轮打穿上游前缀缓存，而玩家真正要的是"他对我什么态度"这个能影响语气的结论。
//
// 成员名对着本机 MelonLoader/Managed/Assembly-CSharp.dll 用 Mono.Cecil 核过（见
// docs/journal/2026-12-12-NPC资料自动进提示词/README.md），不是照抄参考项目的版本。
using System;
using System.Collections.Generic;
using System.Reflection;
using AIWord.GameAdapter;

namespace AIWord
{
    public static class NpcFacts
    {
        private static readonly Dictionary<string, string> SexCn = new Dictionary<string, string>
        { { "Man", "男" }, { "Woman", "女" } };
        private static readonly Dictionary<string, string> RaceCn = new Dictionary<string, string>
        { { "Human", "人族" }, { "Demon", "妖族" } };

        private static readonly Dictionary<string, string> _ls = new Dictionary<string, string>();
        private static readonly HashSet<string> _reported = new HashSet<string>();
        private static MethodInfo _lsMethod;
        private static bool _lsSearched;
        private static int _ageLogged;

        /// <summary>顺序即 system 里的呈现次序，别乱排。</summary>
        public static List<KeyValuePair<string, string>> Collect(object unit, object player,
                                                                 Action<string> log)
        {
            return Collect(unit, player, log, null);
        }

        /// <summary>bagRows = 调用方已采好的背包快照（NpcProbe 同一份还要给 NpcRef.Bag 用，别采两遍）。</summary>
        internal static List<KeyValuePair<string, string>> Collect(object unit, object player,
                                                                   Action<string> log,
                                                                   List<PropsProbe.Row> bagRows)
        {
            var rows = new List<KeyValuePair<string, string>>();
            object pd = Path(unit, "data", "unitData", "propertyData");
            if (pd == null) { Once("pd", log, "[facts] 没有 propertyData → 这位的资料整条不采"); return rows; }

            Add(rows, "性别", SexCn, EnumName(pd, "sex"));
            Add(rows, "种族", RaceCn, EnumName(pd, "race"));

            int age = Int(Member(pd, "age"));
            if (age > 0) rows.Add(Pair("年龄", AgeText(age, log)));

            string grade = Grade(unit, pd, log);
            // 境界后面直接跟一句"谁高谁低"的结论：模型未必知道十个境界的先后，
            // 给它两个名词让它自己比，等于让它猜（而且它一猜错就是敬错了人）。
            // 结论在这一侧算好，大脑只照着说。
            string gap = GradeGap(pd, player, log);
            if (!string.IsNullOrEmpty(grade))
                rows.Add(Pair("境界", gap.Length > 0 ? grade + "（" + gap + "）" : grade));

            string sect = Sect(unit, log);
            if (!string.IsNullOrEmpty(sect)) rows.Add(Pair("宗门", sect));

            string traits = Traits(pd, log);
            if (!string.IsNullOrEmpty(traits)) rows.Add(Pair("性格", traits));

            string mood = Attitude(unit, player, log);
            if (!string.IsNullOrEmpty(mood)) rows.Add(Pair("对你的态度", mood));

            // 随身之物：NPC 赠礼只能送他自己包里有的 —— 模型得先"知道"（12-19 NPC 反向赠礼）。
            // bagRows 由 NpcProbe 采一次传进来（同一份快照还要给 NpcRef.Bag 用，别采两遍）。
            var brows = bagRows ?? PropsProbe.SnapshotOf(unit, null);
            string bag = BagText(brows);
            if (!string.IsNullOrEmpty(bag)) rows.Add(Pair("随身之物", bag));
            else Once("bag0", log, "[facts] 随身之物读不到/是空的 → 这位不会主动赠礼");
            return rows;
        }

        private const int BagMax = 8;

        /// <summary>背包快照前 BagMax 行（多的不进去，文字那边写"等"）。</summary>
        internal static List<PropsProbe.Row> BagTop(List<PropsProbe.Row> rows)
        {
            var outp = new List<PropsProbe.Row>();
            if (rows != null)
                foreach (var r in rows)
                {
                    if (outp.Count >= BagMax) break;
                    outp.Add(r);
                }
            return outp;
        }

        /// <summary>随身之物（给人看的字）：背包里按中文名合并后的「名×数量」，最多 BagMax 种（多的写"等"）。
        /// 只读、不打日志（通讯录 15 秒重采 40 位，不能每位刷一行）。读不到返回空串 = 不写这条。</summary>
        internal static string BagText(List<PropsProbe.Row> rows)
        {
            var top = BagTop(rows);
            if (top.Count == 0) return "";
            var sb = new System.Text.StringBuilder();
            foreach (var r in top)
            {
                if (sb.Length > 0) sb.Append("、");
                sb.Append(r.Name).Append("×").Append(r.Count);
            }
            if (rows != null && rows.Count > top.Count) sb.Append("等");
            return sb.ToString();
        }

        /// <summary>随身之物（结构化，给 NpcRef.Bag）：和玩家送礼明细同形（item_name/count/grade/icon），
        /// 图标键走 PropsIconLoader.KeyOf —— 和选物面板/玩家送礼卡片同一个键，卡片读同一份 PNG。</summary>
        internal static List<BagItem> BagItems(List<PropsProbe.Row> rows)
        {
            var outp = new List<BagItem>();
            foreach (var r in BagTop(rows))
                outp.Add(new BagItem
                {
                    ItemName = r.Name, Count = r.Count, Grade = r.Grade,
                    Icon = PropsIconLoader.KeyOf(r.PropsItem, r.Name),
                });
            return outp;
        }

        /// <summary>
        /// 采集**玩家自己**那行资料，跟 npc_list 一起带给大脑。
        /// 为什么需要：NPC 只知道自己是谁，不知道传音对面是谁，于是永远只会喊"你"，
        /// 也不会因为对面是元婴修士/某宗门弟子而换态度。
        /// 与 NPC 那份同一套规矩：探不到就不写这一条，绝不把键名发给模型。
        /// </summary>
        public static List<KeyValuePair<string, string>> CollectPlayer(object player, Action<string> log)
        {
            var rows = new List<KeyValuePair<string, string>>();
            if (player == null) return rows;
            object pd = Path(player, "data", "unitData", "propertyData");
            if (pd == null) { Once("ppd", log, "[facts] 玩家没有 propertyData → 玩家资料整条不采"); return rows; }

            string name = Ls(NpcProbe.Invoke(pd, "GetName"), log);
            if (string.IsNullOrEmpty(name)) name = As(NpcProbe.Invoke(pd, "GetName"));
            if (!string.IsNullOrEmpty(name)) rows.Add(Pair("名字", name));

            string grade = Grade(player, pd, log);
            if (!string.IsNullOrEmpty(grade)) rows.Add(Pair("境界", grade));

            string sect = Sect(player, log);
            if (!string.IsNullOrEmpty(sect)) rows.Add(Pair("宗门", sect));
            return rows;
        }

        // ---- 各条 ----

        /// <summary>账面值可能按月亮记（参考项目那套面板口径是月），也可能按年。
        /// 只做一次判断并打原值，真机日志会告我单位到底是什么。</summary>
        private static string AgeText(int raw, Action<string> log)
        {
            if (_ageLogged < 3)
            {
                _ageLogged++;
                if (raw > 2400) log("[facts] 年龄原值 " + raw + " → 按月当 " + (raw / 12) + " 岁处理");
            }
            int years = raw > 2400 ? raw / 12 : raw;
            return years + "岁";
        }

        /// <summary>gradeID 是境界配置表的**行号**，不是大境界序号 —— 拿它喂 GetGradeName 会被
        /// 钳成"登仙境"（参考项目踩过）。正解读表项的 gradeName+phaseName，读不到才退 curGrade。</summary>
        private static string Grade(object unit, object pd, Action<string> log)
        {
            object conf = Path(NpcProbe.Static("conf"), "roleGrade");
            int id = Int(Member(pd, "gradeID"));
            if (conf != null && id > 0)
            {
                object item = NpcProbe.Invoke(conf, "GetItem", id);
                string s = Join(Ls(Member(item, "gradeName"), log), Ls(Member(item, "phaseName"), log), "");
                if (s.Length > 0) return s;
            }
            object cur = Path(unit, "data", "dynUnitData", "curGrade");
            if (conf != null && Int(cur) > 0)
            {
                object s = NpcProbe.Invoke(conf, "GetGradeName", Int(cur));
                string t = Ls(s as string, log);
                if (t.Length > 0) return t;
            }
            Once("grade", log, "[facts] 境界两条路都没探到（gradeID/dynUnitData 或 GetItem 变了名）");
            return "";
        }

        /// <summary>境界之差：拿两边的 `gradeID` 比。它只是配置表行号，但**同一张表里是单调的**
        /// （每大境界三小阶），所以差值 3 就当一个大境界，别去猜名字。
        /// 探不到任意一边就返回空串 —— 不写这一条，比写个错的强。</summary>
        private static string GradeGap(object npcPd, object player, Action<string> log)
        {
            int mine = Int(Member(npcPd, "gradeID"));
            object ppd = Path(player, "data", "unitData", "propertyData");
            int his = Int(Member(ppd, "gradeID"));
            if (mine <= 0 || his <= 0)
            {
                Once("gap", log, "[facts] 有一边读不到 gradeID → 不写境界高低");
                return "";
            }
            int d = mine - his;      // 正 = 这位比玩家高
            if (d == 0) return "与你相仿";
            if (d >= 3) return "比你高出不止一境";
            if (d > 0) return "略高于你";
            if (d <= -3) return "比你低不止一境";
            return "略低于你";
        }

        private static string Sect(object unit, Action<string> log)
        {
            object school = Path(unit, "data", "school");
            if (school == null)
            {
                string sid = As(NpcProbe.Member(Path(unit, "data", "unitData"), "schoolID"));
                return string.IsNullOrEmpty(sid) ? "散修" : "";
            }
            object named = NpcProbe.Invoke(school, "GetName", true);
            string s = Ls(named as string, log);
            if (s.Length == 0) s = Ls(As(NpcProbe.Member(school, "name")), log);
            if (s.Length == 0) Once("sect", log, "[facts] 有宗门对象但名字是空/没翻出来 → 不写这条");
            return s;
        }

        /// <summary>性格 = 1 内 + 2 外三个特质号；表里的字段名是混淆过的（sc5asd_sd34 = 名）。</summary>
        private static string Traits(object pd, Action<string> log)
        {
            object conf = Path(NpcProbe.Static("conf"), "roleCreateCharacter");
            if (conf == null) { Once("trait", log, "[facts] 没探到 g.conf.roleCreateCharacter → 性格不写"); return ""; }
            var names = new List<string>();
            foreach (string f in new[] { "inTrait", "outTrait1", "outTrait2" })
            {
                int id = Int(Member(pd, f));
                if (id <= 0) continue;
                object item = NpcProbe.Invoke(conf, "GetItem", id);
                string n = Ls(As(NpcProbe.Member(item, "sc5asd_sd34")), log);
                if (n.Length > 0 && !names.Contains(n)) names.Add(n);
            }
            if (names.Count == 0) Once("trait0", log, "[facts] 三个特质号都读不到 → 性格不写");
            return string.Join("、", names.ToArray());
        }

        /// <summary>方向：要"他看我"，所以读**他**的关系簿、传**玩家**单位。反过来调静默错（Iron law）。</summary>
        private static string Attitude(object unit, object player, Action<string> log)
        {
            if (player == null) return "";
            object rel = Path(unit, "data", "unitData", "relationData");
            if (rel == null) { Once("att", log, "[facts] 这位没有 relationData → 态度不写"); return ""; }
            object v = NpcProbe.Invoke(rel, "GetIntim", player);
            if (v == null) { Once("att", log, "[facts] GetIntim(单位) 调不上 → 态度不写"); return ""; }
            int n = Int(v);
            string cn;
            if (n <= -800) cn = "仇视";
            else if (n < -100) cn = "冷淡";
            else if (n < 100) cn = "泛泛";
            else if (n < 600) cn = "友善";
            else cn = "亲近";
            return cn;
        }

        // ---- 本地化 ----

        /// <summary>游戏的 `GameTool.LS(key)`。翻不出、或原样吐回键名 → 返回空串，让调用方**丢掉这条**：
        /// 把 `grade_name_3` 发给模型比不发更糟，它会照着键名说话。</summary>
        private static string Ls(object raw, Action<string> log)
        {
            string key = As(raw);
            if (string.IsNullOrEmpty(key)) return "";
            string hit;
            if (_ls.TryGetValue(key, out hit)) return hit;
            MethodInfo mi = LsMethod(log);
            string val = (mi == null) ? "" : Str2(Safe(() => mi.Invoke(null, new object[] { key })));
            val = (val ?? "").Trim();
            if (val.Length == 0 || val == key)
            {
                if (val == key) Once("lskey", log, "[facts] LS 原样吐回了键名 → 这些段按没翻出来处理");
                _ls[key] = "";
                return "";
            }
            _ls[key] = val;
            return val;
        }

        private static MethodInfo LsMethod(Action<string> log)
        {
            if (_lsMethod != null || _lsSearched) return _lsMethod;
            _lsSearched = true;
            try
            {
                var asm = NpcProbe.GameType() == null ? null : NpcProbe.GameType().Assembly;
                Type t = asm == null ? null : asm.GetType("GameTool");
                if (t == null) { Once("ls", log, "[facts] 没找到 GameTool → 境界/宗门/性格都不会进提示词"); return null; }
                foreach (var mi in t.GetMethods(BindingFlags.Public | BindingFlags.Static | BindingFlags.FlattenHierarchy))
                {
                    if (mi.Name != "LS") continue;
                    var ps = mi.GetParameters();
                    if (ps.Length == 1 && ps[0].ParameterType == typeof(string) && mi.ReturnType == typeof(string))
                        return _lsMethod = mi;
                }
                Once("ls", log, "[facts] GameTool 上没有静态 LS(string) → 中文段全部不写");
            }
            catch (Exception e) { Once("ls", log, "[facts] 找 LS 失败：" + e.Message); }
            return null;
        }

        // ---- 反射小件（沿用 NpcProbe 的"拿不到就 null，绝不抛"）----

        private static object Path(object from, params string[] names)
        {
            for (int i = 0; i < names.Length && from != null; i++) from = NpcProbe.Member(from, names[i]);
            return from;
        }

        private static object Member(object from, string name)
        {
            return from == null ? null : NpcProbe.Member(from, name);
        }

        private static object Safe(Func<object> f)
        {
            try { return f(); } catch { return null; }
        }

        private static KeyValuePair<string, string> Pair(string k, string v)
        {
            return new KeyValuePair<string, string>(k, v);
        }

        private static void Add(List<KeyValuePair<string, string>> rows, string label,
                                Dictionary<string, string> table, string en)
        {
            string cn;
            if (!string.IsNullOrEmpty(en) && table.TryGetValue(en, out cn) && cn.Length > 0)
                rows.Add(Pair(label, cn));
        }

        private static string EnumName(object holder, string field)
        {
            object v = Member(holder, field);
            return v == null ? "" : (v as string ?? Convert.ToString(v, System.Globalization.CultureInfo.InvariantCulture));
        }

        private static string As(object v)
        {
            string s = v as string;
            if (s != null) return s.Trim();
            return v == null ? "" : Convert.ToString(v, System.Globalization.CultureInfo.InvariantCulture).Trim();
        }

        private static string Str2(object v) { return v as string ?? ""; }

        private static int Int(object v)
        {
            if (v == null) return 0;
            try { return Convert.ToInt32(v, System.Globalization.CultureInfo.InvariantCulture); }
            catch { return 0; }
        }

        private static string Join(string a, string b, string sep)
        {
            if (a.Length == 0) return b;
            if (b.Length == 0) return a;
            return a + sep + b;
        }

        /// <summary>同一个原因只报一次：通讯录每 15 秒重采，刷日志会把真信号盖掉。</summary>
        private static void Once(string key, Action<string> log, string msg)
        {
            if (log == null || _reported.Contains(key)) return;
            _reported.Add(key);
            log(msg);
        }
    }
}
