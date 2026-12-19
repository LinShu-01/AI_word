// 通讯录数据源：从游戏里把「玩家认识的人」捞出来。
//
// 为什么走反射而不是引 Assembly-CSharp：规则要求外部游戏 API「探测+降级」。引了类型之后，
// 游戏一改名是**整个 DLL 的加载层**出问题（连聊天面板都没了）；反射最坏只是这一列空着，
// 还能把"哪一层没探到"写进行日志。代价是每次采集有反射开销 → 调用方 15 秒节流。
//
// 采集链是参考项目实机跑通的那四条（见 docs/journal/2026-12-12-通讯录/README.md）：
// 关系容器（存 unitID 字符串）→ 好友簿 → 仇人簿 → 关系记录簿兜底。
// 硬约束：碰 g.world 必在主线程（Painter.Tick 就是主线程）。
using System;
using System.Collections;
using System.Collections.Generic;
using System.Reflection;
using AIWord.GameAdapter;

namespace AIWord
{
    public static class NpcProbe
    {
        // 关系容器：装的是 unitID 字符串，不是单位对象（游戏侧字段名，不是我们编的）
        private static readonly string[] Containers =
        {
            "parent", "children", "brother", "brotherBack", "lover",
            "master", "student", "parentBack", "childrenBack"
        };

        private static readonly Dictionary<string, string> RelationCn = new Dictionary<string, string>
        {
            { "None", "" }, { "", "" },
            { "Parent", "父母" }, { "Children", "子女" }, { "ChildrenPrivate", "私生子女" },
            { "Brother", "兄弟姐妹" }, { "ParentBack", "义父母" }, { "ChildrenBack", "义子女" },
            { "BrotherBack", "结义" }, { "Lover", "道侣" }, { "Married", "道侣" },
            { "Master", "师傅" }, { "Student", "徒弟" },
        };

        // 关系容器字段名 → 关系中文。死者 GetRelation 返回 None（agent_loop 实机确认），
        // "他是我的父母/道侣"从真身查不回来——只能靠"他从哪个容器来的"反推。这是死者能
        // 进对分类的唯一依据，键与 Containers 逐字一致。
        private static readonly Dictionary<string, string> ContainerRel = new Dictionary<string, string>
        {
            { "parent", "父母" }, { "children", "子女" }, { "brother", "兄弟姐妹" },
            { "parentBack", "义父母" }, { "childrenBack", "义子女" }, { "brotherBack", "结义" },
            { "lover", "道侣" }, { "married", "道侣" },
            { "master", "师傅" }, { "student", "徒弟" },
        };

        private static readonly HashSet<string> _seenEnums = new HashSet<string>();
        private static readonly BindingFlags Inst =
            BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance | BindingFlags.FlattenHierarchy;
        private static readonly BindingFlags Stat =
            BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Static | BindingFlags.FlattenHierarchy;

        private static Type _gType;
        private static bool _gSearched;

        /// <summary>返回 null = 世界没加载 / 游戏类型没探到（≠「一个认识的人也没有」）。</summary>
        /// <summary>采集认识的人。`worldId` = 玩家 unitID（存档身份，随 npc_list 上报大脑做换档检测）；
        /// 返回 null 时 worldId 为空串（世界没加载 ≠ 换了存档，大脑不许据此清档）。</summary>
        public static List<NpcRef> Collect(Action<string> log, out string worldId)
        {
            worldId = "";
            NpcLogProbe.BeginScan();     // 本轮经历的查询预算（每次扫描最多查几位）
            object world = Static("world");
            if (world == null) return null;
            object player = Get(world, "playerUnit");
            if (player == null) return null;
            object rel = Get(UnitData(player), "relationData");
            if (rel == null) { log("[npc] 探到玩家但没有 relationData → 这一列先空着"); return null; }

            string playerId = Str(Get(UnitData(player), "unitID"));
            worldId = playerId ?? "";
            // 头像管线顺手挂两笔：玩家本人 + 存档身份变化通知（换档清快照与单位登记表）
            PortraitService.Register("player", player);
            PortraitCache.SetWorld(worldId);
            object unitMgr = Get(world, "unit");
            var units = new List<object>();
            var ids = new HashSet<string>();
            // id → 从哪个容器来的（关系中文）。死者 GetRelation=None，靠这张表反推关系。
            var srcRel = new Dictionary<string, string>();
            var tal = new Tally();

            // ① 关系容器：id 换真身。死者真身 GetUnit(id,true) 也拿得到（shenshi 实锤判 isDie），
            // 所以一律收进 units，isDie 在读真身时判；关系标签记来源容器（死者 GetRelation 失效）。
            foreach (string field in Containers)
            {
                string cn;
                ContainerRel.TryGetValue(field, out cn);
                foreach (string id in Ids(Get(rel, field)))
                {
                    tal.ContainerIds++;
                    if (!string.IsNullOrEmpty(cn) && !string.IsNullOrEmpty(id) && !srcRel.ContainsKey(id))
                        srcRel[id] = cn;
                    object u = Resolve(unitMgr, ids, playerId, id, tal);
                    if (u != null) units.Add(u);
                }
            }
            object married = Get(rel, "married");
            foreach (string id in Ids(married is string ? (object)new[] { married } : married))
            {
                tal.ContainerIds++;
                if (!string.IsNullOrEmpty(id) && !srcRel.ContainsKey(id)) srcRel[id] = "道侣";
                object u = Resolve(unitMgr, ids, playerId, id, tal);
                if (u != null) units.Add(u);
            }

            // ②③ 好友簿 + 仇人簿：这两本直接给单位对象。
            // 第一参 true = 含隐藏单位；第二参 true = 含死者（isContainsDieUnit，反编实锤）——
            // 旧版 (true,false) 把已故好友/道侣整个漏掉，正是"亲人只剩活着的义父母"的一种成因。
            object iud = Call(rel, "GetIntimUnitData", true, true);
            if (iud != null)
            {
                AddObjects(Items(Get(iud, "friendUnits")), units, ids, playerId, tal);
                AddObjects(Items(Get(iud, "enemyUnits")), units, ids, playerId, tal);
            }

            // ④ 兜底：所有有关系记录的人（含隐藏与仇人）—— ①②③ 漏的在这儿补
            foreach (string id in Ids(Call(rel, "GetAllGoodRelationUnitID", true, true)))
            {
                object u = Resolve(unitMgr, ids, playerId, id, tal);
                if (u != null) units.Add(u);
            }

            var outp = new List<NpcRef>();
            foreach (object u in units)
            {
                string name = Str(Call(Path(u, "data", "unitData", "propertyData"), "GetName"));
                string uid = Str(Get(UnitData(u), "unitID"));
                if (string.IsNullOrEmpty(name) || string.IsNullOrEmpty(uid)) continue;
                // 经历：只在这一位**有变化**时才带（签名没变返回 null），
                // 且每次扫描有查询预算 —— GetLogDataSync 是同步加载，不能 40 位全查一遍。
                var evs = NpcLogProbe.TakeChanged(u, name, uid, log);
                NpcLogProbe.SampleIdentity(u, name, uid, log);   // 身份候选对照（每会话前 3 位）
                bool isDead = Bool(Get(u, "isDie"));       // 死者本体仍在，只是标了 isDie
                if (isDead) tal.DeadKept++;
                PortraitService.Register(uid, u);          // 死者也有真身 → 登记（UI 再灰化）
                // 关系：活体以 GetRelation 为准；死者返回 None → 用来源容器反推（父母/道侣…）。
                string relCn = Label(Str(Call(rel, "GetRelation", u)), log);
                string fromContainer;
                if (string.IsNullOrEmpty(relCn) && srcRel.TryGetValue(uid, out fromContainer)) relCn = fromContainer;
                // 仇人判据：玩家簿对这位的好感（viewer=玩家）。跟 NpcFacts.Attitude 读的
                // "对方对玩家" 方向相反——那里是"对你的态度"，这里是"你对他"，别合并。
                // 随身之物：同一份背包快照既进 facts 的字（「随身之物」资料行）又进 NpcRef.Bag（明细带图标/品阶）。
                var bagRows = PropsProbe.SnapshotOf(u, null);
                outp.Add(new NpcRef
                {
                    Id = uid, Name = name, Relation = relCn,
                    Intim = IntOf(Call(rel, "GetIntim", u)),
                    IsDead = isDead,
                    Facts = NpcFacts.Collect(u, player, log, bagRows),
                    Events = evs,
                    Bag = NpcFacts.BagItems(bagRows),
                });
            }
            int withFacts = 0;
            foreach (NpcRef r in outp) if (r.Facts != null && r.Facts.Count > 0) withFacts++;
            // 诊断：真机看「死者保留 M」是不是 >0（>0 = 死者真身拿到并留下了）。
            NpcLogProbe.DumpOnce(playerId, log);
            log("[npc] 采集 " + outp.Count + " 人（带游戏资料 " + withFacts + " 位；容器 id " + tal.ContainerIds
                + "、换真身失败 " + tal.Dead + "、死者保留 " + tal.DeadKept + "、重复 " + tal.Dup
                + "、含自己/空 " + tal.Self + "，好友簿" + (iud != null ? "命中" : "未探到") + "）");
            return outp;
        }

        /// <summary>三种"没进名单"的原因得分开数：全塞一个数里，真机日志就说不清是链断了还是人死了。</summary>
        private sealed class Tally
        {
            public int ContainerIds; // 关系容器里读到的 id 数（诊断：换真身失败数拿它做分母）
            public int Dead;   // 有 id、GetUnit 拿不到真身（重载没匹配，或真被清掉）
            public int DeadKept; // 拿到真身但 isDie=true 并保留下来的（本轮死者导入成功的证据）
            public int Dup;    // 同一人出现在多个来源
            public int Self;   // 空 id 或玩家自己
        }

        private static object Resolve(object unitMgr, HashSet<string> ids, string playerId,
                                      string id, Tally tal)
        {
            if (string.IsNullOrEmpty(id)) { tal.Self++; return null; }
            if (id == playerId) { tal.Self++; return null; }
            if (!ids.Add(id)) { tal.Dup++; return null; }
            object u = ResolveUnit(unitMgr, id);
            if (u == null) tal.Dead++;
            return u;
        }

        /// <summary>unitID → 真身。游戏本体（反编 built_types.txt 的 UnitNames）用的是
        /// GetUnit(text, true) 双参：第二参 true = 按 unitID 精确查。旧版只发单参，
        /// IL2CPP 反射在有重载时匹配不到那一个 → 容器里的父母/师父/道侣全换不回真身，
        /// 被当「死者」丢弃，只剩好友/仇人簿（直接给对象）那几位。双参优先、单参兜底。</summary>
        private static object ResolveUnit(object unitMgr, string id)
        {
            if (unitMgr == null || string.IsNullOrEmpty(id)) return null;
            object u = Call(unitMgr, "GetUnit", id, true);
            if (u == null) u = Call(unitMgr, "GetUnit", id);
            return u;
        }

        private static void AddObjects(IEnumerable<object> src, List<object> into,
                                       HashSet<string> ids, string playerId, Tally tal)
        {
            foreach (object u in src)
            {
                string uid = u == null ? null : Str(Get(UnitData(u), "unitID"));
                if (string.IsNullOrEmpty(uid)) { tal.Dead++; continue; }
                if (uid == playerId) { tal.Self++; continue; }
                if (!ids.Add(uid)) { tal.Dup++; continue; }
                into.Add(u);
            }
        }

        /// <summary>枚举名 → 玩家看得懂的关系。没收录的值打一行日志，让真机告诉我们该不该补。</summary>
        private static string Label(string en, Action<string> log)
        {
            string cn;
            en = en ?? "";
            if (!RelationCn.TryGetValue(en, out cn))
            {
                cn = en;
                if (en.Length > 0 && _seenEnums.Add(en)) log("[npc] 没收录的关系枚举：" + en);
            }
            return cn ?? "";
        }

        // ---- 反射：拿不到就返回 null，绝不抛（一列空着比整个面板没了强）----

        private static object UnitData(object unit) { return Path(unit, "data", "unitData"); }

        /// <summary>玩家单位本体。给"玩家自己那行资料"用；世界没加载时返回 null（调用方据此不写）。</summary>
        public static object PlayerUnit()
        {
            try { return Get(Static("world"), "playerUnit"); }
            catch { return null; }
        }

        private static object Path(object from, params string[] names)
        {
            for (int i = 0; i < names.Length && from != null; i++) from = Get(from, names[i]);
            return from;
        }

        // ---- 下面几个是给同目录的探测类复用的（InputGateProbe 要知道 g.ui 长什么样）。
        // 保持"拿不到就 null、绝不抛"这一条，别在调用方再包 try。----

        public static Type GameType() { return GType(); }

        /// <summary>unitID → 真身。赠送转移要用；双参 GetUnit 优先（见 ResolveUnit 的注释）。</summary>
        public static object FindUnit(string id)
        {
            return ResolveUnit(Get(Static("world"), "unit"), id);
        }

        public static object Static(string name)
        {
            var t = GType();
            if (t == null) return null;
            var fi = t.GetField(name, Stat);
            if (fi != null) return Safe(() => fi.GetValue(null));
            var pi = t.GetProperty(name, Stat);
            return pi == null ? null : Safe(() => pi.GetValue(null, null));
        }

        public static object Member(object from, string name) { return Get(from, name); }

        private static object Get(object from, string name)
        {
            if (from == null) return null;
            var t = from.GetType();
            try
            {
                var fi = t.GetField(name, Inst);
                if (fi != null) return fi.GetValue(from);
                var pi = t.GetProperty(name, Inst);
                return pi == null ? null : pi.GetValue(from, null);
            }
            catch { return null; }
        }

        /// <summary>按名字 + 参数可赋值性挑重载。Convert.ChangeType 只吃 IConvertible，
        /// 游戏类型当参数时必须先走 IsAssignableFrom，否则 GetRelation(unit) 永远调不上。</summary>
        public static object Invoke(object target, string name, params object[] args) { return Call(target, name, args); }

        private static object Call(object target, string name, params object[] args)
        {
            if (target == null) return null;
            try
            {
                foreach (var mi in target.GetType().GetMethods(Inst))
                {
                    if (mi.Name != name) continue;
                    var ps = mi.GetParameters();
                    if (ps.Length != args.Length) continue;
                    var pass = new object[args.Length];
                    bool ok = true;
                    for (int i = 0; i < ps.Length; i++)
                    {
                        var pt = Nullable.GetUnderlyingType(ps[i].ParameterType) ?? ps[i].ParameterType;
                        if (args[i] == null) { pass[i] = null; continue; }
                        if (pt.IsInstanceOfType(args[i])) { pass[i] = args[i]; continue; }
                        try { pass[i] = Convert.ChangeType(args[i], pt); }
                        catch { ok = false; break; }
                    }
                    if (ok) return mi.Invoke(target, pass);
                }
            }
            catch { }
            return null;
        }

        private static List<object> Items(object collection)
        {
            var outp = new List<object>();
            if (collection == null) return outp;
            var raw = collection as IEnumerable;
            if (raw != null)
            {
                try { foreach (var o in raw) outp.Add(o); return outp; }
                catch { outp.Clear(); }
            }
            // il2cpp 那套 List 不一定吃 BCL 的 IEnumerable，退到 Count + 索引
            int n = Count(collection);
            for (int i = 0; i < n; i++)
            {
                object item = null;
                try { item = Index(collection, i); } catch { break; }
                outp.Add(item);
            }
            return outp;
        }

        private static IEnumerable<string> Ids(object collection)
        {
            var outp = new List<string>();
            foreach (var o in Items(collection))
            {
                string s = Str(o);
                if (!string.IsNullOrEmpty(s)) outp.Add(s);
            }
            return outp;
        }

        public static int Size(object coll) { return Count(coll); }

        private static int Count(object coll)
        {
            var pi = coll.GetType().GetProperty("Count", Inst);
            if (pi != null) { var v = Safe(() => pi.GetValue(coll, null)); return v == null ? 0 : Convert.ToInt32(v); }
            var mi = coll.GetType().GetMethod("get_Count", Inst);
            if (mi != null) { var v = Safe(() => mi.Invoke(coll, null)); return v == null ? 0 : Convert.ToInt32(v); }
            var len = coll.GetType().GetProperty("Length", Inst);
            if (len != null) { var v = Safe(() => len.GetValue(coll, null)); return v == null ? 0 : Convert.ToInt32(v); }
            return 0;
        }

        private static object Index(object coll, int i)
        {
            var mi = coll.GetType().GetMethod("get_Item", Inst);
            if (mi != null) return mi.Invoke(coll, new object[] { i });
            var pi = coll.GetType().GetProperty("Item", Inst);
            return pi == null ? null : pi.GetValue(coll, new object[] { i });
        }

        private static object Safe(Func<object> f)
        {
            try { return f(); } catch { return null; }
        }

        private static string Str(object v) { return v as string ?? (v == null ? null : Convert.ToString(v)); }

        /// <summary>好感值：拿不到/格式不对就当 0（= 没探到，不据此判仇）。绝不抛。</summary>
        private static int IntOf(object v)
        {
            if (v == null) return 0;
            try { return Convert.ToInt32(v); }
            catch { return 0; }
        }

        /// <summary>布尔（isDie 等）：拿不到当 false（活体），绝不抛。</summary>
        private static bool Bool(object v)
        {
            if (v == null) return false;
            try { return Convert.ToBoolean(v); }
            catch { return false; }
        }

        private static Type GType()
        {
            if (_gType != null || _gSearched) return _gType;
            _gSearched = true;
            try
            {
                _gType = Type.GetType("g, Assembly-CSharp");
                if (_gType != null) return _gType;
                foreach (var asm in AppDomain.CurrentDomain.GetAssemblies())
                {
                    if (!string.Equals(asm.GetName().Name, "Assembly-CSharp", StringComparison.Ordinal)) continue;
                    foreach (var t in asm.GetTypes())
                    {
                        if (t.GetField("world", Stat) == null && t.GetProperty("world", Stat) == null) continue;
                        _gType = t;
                        break;
                    }
                    break;
                }
            }
            catch { _gType = null; }
            return _gType;
        }
    }
}
