// 读取游戏内置「经历」日志：给"NPC 知道自己经历过什么"提供数据源。
//
// 结构（ceildump 对本机 Assembly-CSharp.dll 实测，2026-12-13）：
//   g.world.unitLog : WorldUnitLogMgr
//     · GetLogDataSync(unitID) -> LogData            ← 同步读取入口
//     · AddLogData / AddVitalLogData                 ← 写入点（将来要精确捕获可补这里）
//   LogData.allLogData     : List<LogItemData>       ← 近期经历
//   LogData.allVitalLogData: List<LogItemData>       ← 生涯大事
//   LogItemData.month      : int                     ← 游戏月序
//   LogItemData.logs       : List<Data>
//   Data.GetLogString()    -> string                 ← 这一条最终显示的那句话
//   UnitLog.logEvent.events: List<EventData>{id, month, unitB, unitC, awareUnits}
//                                                    ← 跨单位事件（谁和谁）
//
// 三条纪律：
//  ① 全走反射，探不到就返回空并**只报一次**，绝不抛；
//  ② **有预算地查**：`GetLogDataSync` 是同步加载，40 位 × 每 15 秒会把主线程拖住。
//     所以每次扫描最多查 PerScan 位、同一位 60 秒内不重查（轮转推进，不会饿死谁）；
//  ③ 只上报**变过**的：内容签名没变就返回 null，不吃帧、不写库。
using System;
using System.Collections.Generic;
using System.Text;

namespace AIWord
{
    public static class NpcLogProbe
    {
        private const int PerScan = 4;            // 每次通讯录扫描最多查几位
        private const double RecheckSeconds = 60; // 同一位多久内不重查
        private const int MaxRows = 6;            // 一位最多带几条（与大脑侧 recent_events 对齐）

        private static int _budget;
        private static readonly Dictionary<string, double> _lastCheck = new Dictionary<string, double>();
        private static readonly Dictionary<string, string> _lastSig = new Dictionary<string, string>();
        private static readonly HashSet<string> _reported = new HashSet<string>();
        private static readonly HashSet<string> _emptyDone = new HashSet<string>();   // "空"每位只报一次

        /// <summary>一轮采集开始：重置本次预算。由 NpcProbe.Collect 开头调一次。</summary>
        public static void BeginScan()
        {
            _budget = PerScan;
        }

        /// <summary>
        /// 这一位**变过的**近期经历（时间升序）。没变 / 没轮到 / 读不到 → 返回 null。
        /// 返回 null 与返回空表含义不同：null = "这次不用报"，空表 = "报：他确实没有"。
        /// </summary>
        public static List<KeyValuePair<int, string>> TakeChanged(object unit, string name, string unitId,
                                                                  Action<string> log)
        {
            if (unit == null || string.IsNullOrEmpty(unitId)) return null;
            double now = Now();
            double last;
            if (_lastCheck.TryGetValue(unitId, out last) && now - last < RecheckSeconds) return null;
            if (_budget <= 0) return null;          // 本轮额度用完：下次扫描继续，轮转不遗忘
            _budget--;
            _lastCheck[unitId] = now;

            List<KeyValuePair<int, string>> rows;
            try
            {
                rows = ReadRecent(unitId, log);
            }
            catch (Exception e)
            {
                Once("read", log, "[log] 读经历炸了：" + e.GetType().Name + ": " + e.Message);
                return null;
            }
            if (rows == null) return null;

            string sig = Signature(rows);
            string oldSig;
            if (_lastSig.TryGetValue(unitId, out oldSig) && oldSig == sig) return null;
            _lastSig[unitId] = sig;

            if (log != null)
            {
                if (rows.Count > 0)
                    log("[log] " + name + "(" + unitId + ") 经历 " + rows.Count + " 条，最近："
                        + rows[rows.Count - 1].Value);
                else if (_emptyDone.Add(unitId))
                    log("[log] " + name + "(" + unitId + ") 读到了，但 allLogData 是空的");
            }
            return rows;
        }

        // ---- 身份取样：unitID 与 createUnitSoleID 谁更稳，得真机看 ----
        private static readonly HashSet<string> _idDone = new HashSet<string>();

        /// <summary>
        /// 打印这一位的两个身份候选，判断哪个是"生成时赋予、改名换貌都不变"的那个。
        ///
        /// · `unitID`：现在用的。游戏自己的日志系统也拿它当键（`GetLogDataSync(unitID)`），
        ///   所以它在游戏内部就是身份——改名不可能重排这份映射。
        /// · `createUnitSoleID`：`UnitDataBase` 上与 `createTime`/`createFrame` 同批的
        ///   "唯一 ID"。名字最像用户要的那个，但**是否真的被填值、是否随存档持久化，未知**。
        ///
        /// 只打前几位，且只打一次——通讯录每 15 秒重扫，刷屏会把真信号盖掉。
        /// </summary>
        public static void SampleIdentity(object unit, string name, string unitId, Action<string> log)
        {
            if (log == null || string.IsNullOrEmpty(unitId) || _idDone.Contains(unitId)) return;
            _idDone.Add(unitId);      // 每位一次就够：通讯录每 15 秒重扫，重报只会刷屏
            try
            {
                object ud = NpcProbe.Member(NpcProbe.Member(unit, "data"), "unitData");
                string sole = As(NpcProbe.Member(ud, "createUnitSoleID"));
                string created = As(NpcProbe.Member(ud, "createTime"));
                log("[id] " + name + " unitID=" + unitId
                    + " createUnitSoleID=" + (string.IsNullOrEmpty(sole) ? "（空）" : sole)
                    + " createTime=" + (string.IsNullOrEmpty(created) ? "（空）" : created)
                    + " 同值=" + (sole == unitId ? "是" : "否"));
            }
            catch (Exception e)
            {
                Once("idsample", log, "[id] 身份取样失败：" + e.GetType().Name + ": " + e.Message);
            }
        }

        /// <summary>读一位的经历（最多 MaxRows 条，按 month 升序）。读不到返回 null。</summary>
        private static List<KeyValuePair<int, string>> ReadRecent(string unitId, Action<string> log)
        {
            object mgr = NpcProbe.Member(NpcProbe.Static("world"), "unitLog");
            if (mgr == null) { Once("mgr", log, "[log] g.world.unitLog 没探到 → 经历不采"); return null; }

            object data = NpcProbe.Invoke(mgr, "GetLogDataSync", unitId);
            if (data == null) { Once("sync", log, "[log] GetLogDataSync 返回空 → 经历不采"); return null; }

            var rows = new List<KeyValuePair<int, string>>();
            foreach (object item in Items(NpcProbe.Member(data, "allLogData")))
            {
                int month = Int(NpcProbe.Member(item, "month"));
                foreach (object d in Items(NpcProbe.Member(item, "logs")))
                {
                    string s = As(NpcProbe.Invoke(d, "GetLogString"));
                    if (!string.IsNullOrEmpty(s)) rows.Add(new KeyValuePair<int, string>(month, s));
                }
            }
            if (rows.Count > MaxRows) rows = rows.GetRange(rows.Count - MaxRows, MaxRows);
            return rows;      // 空表也要返回：它表示"这位确实没有经历"，与"没查"不同
        }

        // ---- 一次性诊断：这套 API 对玩家自己有没有效？跨单位事件里有没有东西？ ----
        private static readonly Dictionary<string, int> _lastCount = new Dictionary<string, int>();

        /// <summary>
        /// **每次采集都跑**（不是一次性）：这份数据是懒加载的，只有打开过那一页才进内存。
        /// 所以这里持续观察、只在"数量变了"时打一行 —— 这样用户打开一次面板就能看到跳变。
        /// 打印三件事：
        ///  ① 玩家自己的日志（同一个 API + 玩家 unitID）——有内容就说明读法没错；
        ///  ② `UnitLog.allLog` 的键数——只有 1 个键就说明游戏只给一个人记；
        ///  ③ `UnitLog.logEvent.events` 的条数与样例——NPC↔NPC 事件是否走这里。
        /// </summary>
        public static void DumpOnce(string playerUnitId, Action<string> log)
        {
            if (log == null || string.IsNullOrEmpty(playerUnitId)) return;
            LogWriteProbe.Ensure(log);      // 读不到就改从写入点拿（只挂一次）
            try
            {
                object world = NpcProbe.Static("world");
                object mgr = NpcProbe.Member(world, "unitLog");
                if (mgr != null)
                {
                    object pdata = NpcProbe.Invoke(mgr, "GetLogDataSync", playerUnitId);
                    int n = 0;
                    string first = "";
                    foreach (object item in Items(NpcProbe.Member(pdata, "allLogData")))
                        foreach (object d in Items(NpcProbe.Member(item, "logs")))
                        {
                            n++;
                            if (first.Length == 0) first = As(NpcProbe.Invoke(d, "GetLogString"));
                        }
                    int last;
                    bool changed = !_lastCount.TryGetValue(playerUnitId, out last) || last != n;
                    if (changed)
                    {
                        _lastCount[playerUnitId] = n;
                        log("[diag] 玩家 " + playerUnitId + " 自己的经历 " + n + " 条"
                            + (n > 0 ? "，首条：" + first : "（仍是 0：这份数据还没进内存）"));
                    }
                }
                else log("[diag] g.world.unitLog 没探到");

                // 关键补充：日志可能还在"本月未合并"的缓冲里（MerageAddLog 按月做）。
                // GetCacheWriteLog = 该单位待写入的那几条；allAddLogData = 全体缓冲。
                try
                {
                    object cache = NpcProbe.Invoke(mgr, "GetCacheWriteLog", playerUnitId);
                    var crows = Items(cache);
                    string cfirst = "";
                    foreach (object c in crows)
                        foreach (object d in Items(NpcProbe.Member(c, "logs")))
                        {
                            if (cfirst.Length == 0) cfirst = As(NpcProbe.Invoke(d, "GetLogString"));
                        }
                    log("[diag] GetCacheWriteLog(玩家) " + crows.Count + " 条"
                        + (cfirst.Length > 0 ? "，首条：" + cfirst : ""));
                }
                catch (Exception e) { log("[diag] GetCacheWriteLog 炸了：" + e.GetType().Name); }

                try
                {
                    object buf = NpcProbe.Member(mgr, "allAddLogData");
                    int bufKeys = (buf as System.Collections.IDictionary) != null
                        ? ((System.Collections.IDictionary)buf).Count : -1;
                    log("[diag] allAddLogData 缓冲单位数 " + bufKeys
                        + "｜isLoading=" + As(NpcProbe.Member(mgr, "isLoading")));
                }
                catch (Exception e) { log("[diag] allAddLogData 读失败：" + e.GetType().Name); }

                object dataMgr = NpcProbe.Static("data");
                object unitLog = NpcProbe.Member(dataMgr, "unitLog");
                if (unitLog == null) { log("[diag] g.data.unitLog 没探到"); return; }

                object allLog = NpcProbe.Member(unitLog, "allLog");
                int keys = 0;
                var en = allLog as System.Collections.IDictionary;
                if (en != null) keys = en.Count;
                log("[diag] UnitLog.allLog 键数 " + keys + "（= 游戏给几个人记了经历）");

                object ev = NpcProbe.Member(NpcProbe.Member(unitLog, "logEvent"), "events");
                var evs = Items(ev);
                string sample = "";
                if (evs.Count > 0)
                {
                    object e0 = evs[evs.Count - 1];
                    sample = " id=" + As(NpcProbe.Member(e0, "id"))
                             + " month=" + As(NpcProbe.Member(e0, "month"))
                             + " unitB=" + As(NpcProbe.Member(e0, "unitB"))
                             + " unitC=" + As(NpcProbe.Member(e0, "unitC"));
                }
                log("[diag] logEvent.events " + evs.Count + " 条" + (sample.Length > 0 ? "，末条：" + sample : "（NPC↔NPC 也没走这里）"));
            }
            catch (Exception e)
            {
                log("[diag] 诊断炸了：" + e.GetType().Name + ": " + e.Message);
            }
        }

        // ---- 小件 ----

        private static string Signature(List<KeyValuePair<int, string>> rows)
        {
            var sb = new StringBuilder();
            foreach (var r in rows) sb.Append(r.Key).Append(':').Append(r.Value).Append('\n');
            return sb.ToString();
        }

        private static double Now()
        {
            return (DateTime.UtcNow - new DateTime(1970, 1, 1)).TotalSeconds;
        }

        private static List<object> Items(object collection)
        {
            var rows = new List<object>();
            if (collection == null) return rows;
            var en = collection as System.Collections.IEnumerable;
            if (en == null) return rows;
            foreach (object o in en) if (o != null) rows.Add(o);
            return rows;
        }

        private static string As(object v)
        {
            var s = v as string;
            if (s != null) return s.Trim();
            return v == null ? "" : Convert.ToString(v).Trim();
        }

        private static int Int(object v)
        {
            if (v == null) return 0;
            try { return Convert.ToInt32(v); } catch { return 0; }
        }

        private static void Once(string key, Action<string> log, string msg)
        {
            if (log == null || _reported.Contains(key)) return;
            _reported.Add(key);
            log(msg);
        }
    }
}
