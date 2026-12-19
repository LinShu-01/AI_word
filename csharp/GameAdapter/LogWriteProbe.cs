// 经历写入点探针：在游戏"往经历簿里写一条"的那一刻抓下来。
//
// 为什么换到写入点（2026-12-13 真机实测后）：
//   · `GetLogDataSync(unitID)` 对玩家和 NPC 都返回**非空对象 + 空列表**；
//   · `UnitLog.allLog` 键数 0、`logEvent.events` 0 条 —— 说明那份数据是**懒加载**的，
//     只有打开过「经历」页才进内存（`UINPCInfoLog` 是拿回调 `_UpdateUI_b(...)` 取数的）。
//   · 所以"读"这条路依赖玩家手点每一页，做不成功能。
// 写入点则天然满足"事件发生即拿到"，而且 `AddLogEvent(id, unitB, unitC)` 直接给出
// 谁和谁，NPC↔NPC 不用事后猜。
//
// 纪律：
//  ① 每条单独 try，装不上只说一次，绝不影响其它功能（PLATFORM_NOTES 六）；
//  ② 后置补丁**只读不写**，不改变游戏行为；
//  ③ 限流：前几条全打，之后每 N 条打一条 —— 经历写入可能很频繁，刷屏会盖掉真信号。
using System;
using System.Collections.Generic;
using System.Reflection;
using HarmonyLib;

namespace AIWord
{
    public static class LogWriteProbe
    {
        private static readonly BindingFlags All =
            BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance | BindingFlags.Static;

        private static HarmonyLib.Harmony _harmony;
        private static bool _tried;
        private static int _hits, _unitLogHits, _eventHits;

        /// <summary>装一次即可；重复调用无副作用。</summary>
        public static void Ensure(Action<string> log)
        {
            if (_tried) return;
            _tried = true;
            try
            {
                Assembly asm = NpcProbe.GameType() == null ? null : NpcProbe.GameType().Assembly;
                if (asm == null) { log("[hook] 拿不到游戏程序集 → 经历写入点不挂"); return; }
                _harmony = new HarmonyLib.Harmony("aiword.logprobe");

                int ok = 0;
                ok += PatchOne(asm, "WorldUnitLogMgr", "AddLogData", 2, "UnitLog2", log);
                ok += PatchOne(asm, "WorldUnitLogMgr", "AddVitalLogData", 2, "VitalLog2", log);
                ok += PatchOne(asm, "WorldUnitLogMgr", "AddLogData", 4, "UnitLog4", log);
                ok += PatchOne(asm, "DataUnitLog/LogEvent", "AddLogEvent", 3, "AddLogEvent", log);
                log("[hook] 经历写入点已挂 " + ok + " 条（只读，不改游戏行为）");
            }
            catch (Exception e)
            {
                log("[hook] 挂经历写入点失败（其余功能照常）：" + e.GetType().Name + ": " + e.Message);
            }
        }

        private static int PatchOne(Assembly asm, string typeName, string method, int argc,
                                    string postName, Action<string> log)
        {
            try
            {
                Type t = asm.GetType(typeName);
                if (t == null) { log("[hook] 没找到类型 " + typeName + "（" + method + " 不挂）"); return 0; }
                MethodInfo target = null;
                foreach (MethodInfo m in t.GetMethods(All))
                {
                    if (m.Name != method) continue;
                    if (m.GetParameters().Length != argc) continue;
                    target = m; break;
                }
                if (target == null)
                {
                    var have = new List<string>();
                    foreach (MethodInfo m2 in t.GetMethods(All))
                        if (m2.Name == method) have.Add(m2.GetParameters().Length.ToString());
                    log("[hook] " + typeName + "." + method + "/" + argc + " 没找到（同类现有重载参数量："
                        + string.Join(",", have.ToArray()) + "）");
                    return 0;
                }
                MethodInfo post = typeof(LogWriteProbe).GetMethod(postName,
                    BindingFlags.Static | BindingFlags.NonPublic);
                _harmony.Patch(target, postfix: new HarmonyMethod(post));
                log("[hook] 已挂 " + typeName + "." + method + "(" + argc + " 参)"
                    + " → " + post.Name);
                return 1;
            }
            catch (Exception e)
            {
                log("[hook] " + typeName + "." + method + " 挂载失败：" + e.GetType().Name + ": " + e.Message);
                return 0;
            }
        }

        // ---- 后置补丁：只取参数、只打日志 ----

        // **强类型参数**：`object[] __args` 这种写法在 IL2CPP 下会让 Harmony 报
        // "IL Compile Error"（真机 21:56 实测，两条最关键的补丁就是这么挂不上的）。
        // 用基类 Il2CppSystem.Object 接游戏类型：Harmony 按位置匹配，基类可接收派生实参。
        private static void UnitLog2(Il2CppSystem.Object __0, Il2CppSystem.Object __1)
        {
            UnitLogArgs(__0, __1, "近期");
        }

        private static void VitalLog2(Il2CppSystem.Object __0, Il2CppSystem.Object __1)
        {
            UnitLogArgs(__0, __1, "大事");
        }

        private static void UnitLogArgs(Il2CppSystem.Object unit, Il2CppSystem.Object logItem, string kind)
        {
            try
            {
                _hits++;
                if (!ShouldLog(_hits)) return;
                Log("[hook] 写入" + kind + "经历 unit=" + UnitId(unit) + "：" + Render(logItem));
            }
            catch { /* 探针不许影响游戏 */ }
        }

        private static void UnitLog4(Il2CppSystem.Object __0, string __1,
                                     UnhollowerBaseLib.Il2CppStringArray __2, Il2CppSystem.Object __3)
        {
            try
            {
                _unitLogHits++;
                if (!ShouldLog(_unitLogHits)) return;
                Log("[hook] 写入经历(键版) unit=" + UnitId(__0) + " key=" + (__1 ?? "?")
                    + " values=" + Join(__2));
            }
            catch { }
        }

        private static void AddLogEvent(int __0, Il2CppSystem.Object __1, Il2CppSystem.Object __2)
        {
            try
            {
                _eventHits++;
                if (!ShouldLog(_eventHits, 5)) return;
                Log("[hook] 跨单位事件 id=" + __0 + " unitB=" + UnitId(__1) + " unitC=" + UnitId(__2));
            }
            catch { }
        }

        // ---- 小件 ----

        private static bool ShouldLog(int n, int every = 10)
        {
            return n <= 5 || n % every == 0;      // 头几条全给，之后每 N 条一条
        }

        private static void Log(string msg)
        {
            // 探针用游戏自己的日志通道：它会进 Player.log / MelonLoader 日志，便于我这边抓。
            try { UnityEngine.Debug.Log("[AIWordBridge] " + msg); } catch { }
        }

        private static string UnitId(object unit)
        {
            try
            {
                object ud = NpcProbe.Member(NpcProbe.Member(unit, "data"), "unitData");
                string id = NpcProbe.Member(ud, "unitID") as string;
                return string.IsNullOrEmpty(id) ? "?" : id;
            }
            catch { return "?"; }
        }

        /// <summary>LogItemData → 文本。优先逐条 GetLogString()，拿不到再退回 DataToString()。</summary>
        private static string Render(object logItem)
        {
            try
            {
                object logs = NpcProbe.Member(logItem, "logs");
                var parts = new List<string>();
                var en = logs as System.Collections.IEnumerable;
                if (en != null)
                    foreach (object d in en)
                    {
                        string s = NpcProbe.Invoke(d, "GetLogString") as string;
                        if (!string.IsNullOrEmpty(s)) parts.Add(s.Trim());
                        if (parts.Count >= 3) break;
                    }
                if (parts.Count > 0) return string.Join(" / ", parts.ToArray());
                return (NpcProbe.Invoke(logItem, "DataToString") as string) ?? "?";
            }
            catch { return "?"; }
        }

        private static string Join(object arr)
        {
            try
            {
                var en = arr as System.Collections.IEnumerable;
                if (en == null) return arr == null ? "" : arr.ToString();
                var parts = new List<string>();
                foreach (object o in en) if (o != null) parts.Add(o.ToString());
                return string.Join(",", parts.ToArray());
            }
            catch { return ""; }
        }
    }
}
