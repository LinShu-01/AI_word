/// <summary>
/// DramaOptionCapture —— 捕获玩家在游戏原生剧情面板里点的选项文字（"一同论道"/"没兴趣"…）。
///
/// 挂点（Cecil 实测本游戏程序集）：
///   · `UIDramaBase.ClickOption(ConfDramaOptionsItem)` —— prefix，玩家点选项时调；
///   · 参数 `ConfDramaOptionsItem` 有 `text`（选项原文）/`id`（配表编号）属性。
/// 与来源项目 agent_loop 的 `BattleFlowClickHook` 同一挂点，那里真机验证过。
///
/// 为什么要这个：功能盒要给 NPC "同意/拒绝"的真反馈。读 isComplete 字段猜结论会误判
/// （来源项目踩过 isInviteComplete 把接受判成拒绝）；正解是捕获玩家实际点的选项原文，
/// 原样喂给 AI，AI 自己演绎。本类只负责"如实采集"，不做任何判断。
///
/// 纪律：按名反射挂（IL2CPP 运行时类型，不能编译期写死）；每条单独 try；
/// prefix 恒 return true（拦了玩家就点不动选项）；装不上只日志，不连带崩。
/// 缓冲的 Arm/Take 配对见 ChoiceBuffer（纯逻辑，harness 可测）。
/// </summary>
using System;
using System.Collections.Generic;
using System.Reflection;
using HarmonyLib;

namespace AIWord.GameAdapter
{
    internal static class DramaOptionCapture
    {
        private const BindingFlags All =
            BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance | BindingFlags.Static;

        internal static readonly ChoiceBuffer Buffer = new ChoiceBuffer();
        /// <summary>本地化探测只做一次（反射扫全程序集很贵）。</summary>
        private static bool _localProbed;
        /// <summary>本地化查表入口（`Locale.GetText` / `ConfLocalText.GetText`）。
        /// 探针实测出来的两个候选，只缓存其中一个能用的。null = 还没找或找不到。</summary>
        private static MethodInfo _getText;
        private static bool _getTextTried;

        private static HarmonyLib.Harmony _harmony;
        private static MethodInfo _patched;
        private static bool _installed;
        private static Action<string> _log;
        private static int _seen;
        // 点击探针：prefix 一进来就打一行，答"点没点、读到什么"。
        // 平时玩家翻剧情也会点选项，给前几次额度即可证明钩子活着，之后当金丝雀。
        private const int ProbeQuota = 12;
        private static int _probeLeft = ProbeQuota;

        public static int Seen { get { return _seen; } }
        public static bool Installed { get { return _patched != null; } }

        /// <summary>Boot 时挂一次。找不到方法/挂不上都只日志，不影响功能盒本身。</summary>
        public static void Install(Action<string> log)
        {
            _log = log;
            if (_installed) return;
            _installed = true;
            try
            {
                Type g = NpcProbe.GameType();
                if (g == null) { log("[capture] 探不到游戏程序集 → 选项捕获不装（反馈退回场面话）"); return; }
                Type drama = null;
                try { drama = g.Assembly.GetType("UIDramaBase", false); } catch { }
                if (drama == null)
                    foreach (Type t in Types(g.Assembly)) if (t != null && t.Name == "UIDramaBase") { drama = t; break; }
                if (drama == null) { log("[capture] 没有 UIDramaBase → 选项捕获不装"); return; }

                // 12-16 真机：玩家确实点了「可愿与我双修」，但 ClickOption **一次都没触发**
                // （双修在 1.94s 内就判定完成，日志里连点击探针都没有）。
                // 说明那条 UI 路径不走 ClickOption。所以改成：**把 UIDramaBase 上所有
                // "参数里带选项对象"的方法全挂上**，谁真被调用就记谁的名字——
                // 与其继续猜入口，不如让游戏自己告诉我们。
                var targets = new List<MethodInfo>();
                foreach (var m in drama.GetMethods(All))
                {
                    if (m.DeclaringType != drama) continue;
                    if (m.IsAbstract || m.ContainsGenericParameters) continue;
                    var ps = m.GetParameters();
                    if (ps.Length != 1) continue;
                    if (ps[0].ParameterType.Name != "ConfDramaOptionsItem") continue;
                    targets.Add(m);
                }
                if (targets.Count == 0) { log("[capture] UIDramaBase 上没有“参数为选项对象”的方法 → 选项捕获不装"); return; }

                _harmony = new HarmonyLib.Harmony("AIWord.DramaOptionCapture");
                var pre = new HarmonyMethod(typeof(DramaOptionCapture).GetMethod("OnClick", All));
                var names = new System.Text.StringBuilder();
                foreach (var m in targets)
                {
                    try
                    {
                        _harmony.Patch(m, prefix: pre);
                        names.Append(m.Name).Append(' ');
                    }
                    catch (Exception e)
                    {
                        log("[capture] 挂 " + m.Name + " 失败（跳过）：" + e.GetType().Name);
                    }
                }
                log("[capture] 选项捕获已挂 " + targets.Count + " 个入口：" + names.ToString().Trim()
                    + "（点选项记原文，恒放行）");
            }
            catch (Exception e)
            {
                log("[capture] 选项捕获挂不上（反馈退回场面话）：" + e.GetType().Name + ": " + e.Message);
            }
        }

        /// <summary>Harmony prefix：__0 = ConfDramaOptionsItem。只读 text，恒放行。</summary>
        private static void OnClick(object __0, MethodBase __originalMethod)
        {
            string via = (__originalMethod == null) ? "?" : __originalMethod.Name;
            // 探针必须在任何 return 之前：这两条静默路径正是"点了没反馈"查不到的原因。
            // 无论武装与否都打（armed=False 证明钩子活着、只是没轮到本轮动作）。
            try
            {
                if (_probeLeft > 0)
                {
                    _probeLeft--;
                    string pt = (__0 == null) ? "(null)" : ("\"" + (ReadText(__0) ?? "(读不到)") + "\"");
                    _log?.Invoke("[capture] 点击探针(" + via + ") armed=" + Buffer.Armed + " 参数=" + pt
                                 + "（剩余额度 " + _probeLeft + "）");
                }
            }
            catch { }
            try
            {
                if (__0 == null) return;
                // 把选项对象上的**所有**字符串成员打出来（前 5 次点击）：
                // `text` 里放的是 `drama_option228403` 这种配表编号，真正的文案要么在别的字段，
                // 要么得拿这个编号去查本地化表。先看清对象长什么样，别再猜。
                if (_probeLeft > 5)
                {
                    try { _log?.Invoke("[capture] 选项对象全量：" + DumpStrings(__0)); } catch { }
                }
                string text = ReadText(__0);
                if (string.IsNullOrEmpty(text)) return;
                // `text` 里是 `drama_option81180712` 这种本地化 key（真机探针确认），
                // 拿 Locale.GetText(key) 换成玩家真正看见的那句话。
                if (!LooksLikeHuman(text))
                {
                    string human = TryLocalize(text);
                    if (_probeLeft > 8)
                        _log?.Invoke("[capture] 本地化返回：\""
                                     + (human == null ? "(null)" : human) + "\" ← key=\"" + text + "\"");
                    if (!string.IsNullOrEmpty(human) && LooksLikeHuman(human))
                    {
                        _log?.Invoke("[capture] 选项文字经本地化：\"" + text + "\" → \"" + human + "\"");
                        text = human;
                    }
                }
                // 12-14 真机：有些选项的 text 字段里放的是控件内部名
                // （`drama_option217011 / agentloop_team_opt_182`），不是玩家看到的字。
                // 这种绝不能当"他当面选了 X"传给大脑——模型对着乱码会自由发挥。
                if (!LooksLikeHuman(text))
                {
                    _log?.Invoke("[capture] 选项文字看着是内部标识，不采用：\"" + text + "\"");
                    // 这串是本地化 key（对象字段全量已证实：text/condition/cost/function/clickTip/nextDialogue）。
                    // 要把"一同前往"这种字拿出来，只能拿 key 去查游戏的本地化表——
                    // 但那个入口叫什么，光看对象看不出来，得运行时扫一遍候选类型。
                    if (!_localProbed)
                    {
                        _localProbed = true;
                        try { _log?.Invoke("[capture] 本地化探测：" + ProbeLocalizers(text)); } catch { }
                    }
                    return;
                }
                _seen++;
                Buffer.Note(text);
            }
            catch (Exception e)
            {
                // 捕获失败绝不能顺着游戏点击链炸出去（玩家会点不动选项）。
                try { _log?.Invoke("[capture] 读选项文字炸了（已吞）：" + e.GetType().Name + ": " + e.Message); }
                catch { }
            }
        }

        /// <summary>列出"可能把 key 翻成人话"的静态入口（**只列名字，不调用**）。
        ///
        /// 为什么不直接试：这些是游戏自己的方法，签名对不代表无副作用
        /// （比如某个 SetLanguage(string) 也满足"静态、单参 string、返回 string"），
        /// 随手 invoke 有可能把玩家这一局搞崩。先看清叫什么，再挑一个显式接线。
        /// </summary>
        private static string ProbeLocalizers(string key)
        {
            var sb = new System.Text.StringBuilder();
            int types = 0, methods = 0;
            foreach (var asm in AppDomain.CurrentDomain.GetAssemblies())
            {
                Type[] all;
                try { all = asm.GetTypes(); } catch (ReflectionTypeLoadException e) { all = e.Types; } catch { continue; }
                if (all == null) continue;
                foreach (var t in all)
                {
                    if (t == null) continue;
                    string n = t.Name;
                    if (n.IndexOf("Local", StringComparison.OrdinalIgnoreCase) < 0
                        && n.IndexOf("Language", StringComparison.OrdinalIgnoreCase) < 0
                        && n.IndexOf("I18n", StringComparison.OrdinalIgnoreCase) < 0) continue;
                    types++;
                    MethodInfo[] ms;
                    try { ms = t.GetMethods(All); } catch { continue; }
                    foreach (var m in ms)
                    {
                        try
                        {
                            if (!m.IsStatic || m.ReturnType != typeof(string)) continue;
                            var ps = m.GetParameters();
                            if (ps.Length != 1 || ps[0].ParameterType != typeof(string)) continue;
                            if (methods++ < 12) sb.Append(t.Name).Append('.').Append(m.Name).Append("；");
                        }
                        catch { }
                    }
                }
            }
            string tail = "（名字含 Local/Language/I18n 的类型 " + types + "，静态 string→string 方法 " + methods + " 个）";
            return methods > 0 ? ("候选：" + sb + tail) : ("没找到候选" + tail);
        }

        /// <summary>拿本地化 key 查出玩家看到的那句话；查不到返回空。
        ///
        /// 入口是探针在真机里扫出来的：`Locale.GetText`（另有 `ConfLocalText.GetText`）。
        /// 只调这一个**纯查表**方法，不做任何猜测式 invoke——签名对不代表无副作用。
        /// 找不到方法 / 查回来还是原 key / 查回来不含汉字，一律当"查不到"。
        /// </summary>
        private static string TryLocalize(string key)
        {
            if (_getText == null && !_getTextTried)
            {
                _getTextTried = true;
                foreach (var asm in AppDomain.CurrentDomain.GetAssemblies())
                {
                    Type[] all;
                    try { all = asm.GetTypes(); } catch (ReflectionTypeLoadException e) { all = e.Types; } catch { continue; }
                    if (all == null) continue;
                    foreach (var t in all)
                    {
                        if (t == null) continue;
                        if (t.Name != "Locale" && t.Name != "ConfLocalText") continue;
                        MethodInfo[] ms;
                        try { ms = t.GetMethods(All); } catch { continue; }
                        foreach (var m in ms)
                        {
                            try
                            {
                                if (!m.IsStatic || m.ReturnType != typeof(string)) continue;
                                var ps = m.GetParameters();
                                if (ps.Length != 1 || ps[0].ParameterType != typeof(string)) continue;
                                _getText = m;
                                _log?.Invoke("[capture] 本地化入口锁定：" + t.Name + "." + m.Name);
                                break;
                            }
                            catch { }
                        }
                        if (_getText != null) break;
                    }
                    if (_getText != null) break;
                }
                if (_getText == null) _log?.Invoke("[capture] 没找到可用的本地化查表入口 → 选项文字仍拿不到");
            }
            if (_getText == null) return null;
            try { return _getText.Invoke(null, new object[] { key }) as string; }
            catch (Exception e) { _log?.Invoke("[capture] 本地化查表失败（已吞）：" + e.GetType().Name); return null; }
        }

        /// <summary>把对象上所有 string 成员列成 名="值"（只看不判）。</summary>
        private static string DumpStrings(object item)
        {
            if (item == null) return "(null)";
            Type t = item.GetType();
            var sb = new System.Text.StringBuilder(t.Name).Append("：");
            int n = 0;
            try
            {
                foreach (var pr in t.GetProperties(All))
                {
                    if (pr.PropertyType != typeof(string) || pr.GetIndexParameters().Length > 0) continue;
                    string v = null;
                    try { v = pr.GetValue(item, null) as string; } catch { }
                    if (n++ > 0) sb.Append("，");
                    sb.Append(pr.Name).Append("=\"").Append(v ?? "(null)").Append('"');
                }
                foreach (var fd in t.GetFields(All))
                {
                    if (fd.FieldType != typeof(string)) continue;
                    string v = null;
                    try { v = fd.GetValue(item) as string; } catch { }
                    if (n++ > 0) sb.Append("，");
                    sb.Append(fd.Name).Append("=\"").Append(v ?? "(null)").Append('"');
                }
            }
            catch { }
            return n == 0 ? t.Name + "：(没有 string 成员)" : sb.ToString();
        }

        /// <summary>这串字符像不像玩家真的看到的选项文字（中文游戏：至少一个汉字，且不像内部 id）。</summary>
        private static bool LooksLikeHuman(string s)
        {
            if (string.IsNullOrEmpty(s) || s.Length > 30) return false;
            string low = s.ToLowerInvariant();
            if (low.Contains("drama_option") || low.Contains("agentloop_") ||
                low.Contains("_opt_") || low.Contains("option_") || low.Contains(" / "))
                return false;
            foreach (char ch in s)
                if (ch >= 0x4E00 && ch < 0xA000) return true;
            return false;
        }

        /// <summary>反射读选项原文：属性优先，字段兜底；读不到返回空。</summary>
        private static string ReadText(object item)
        {
            Type t = item.GetType();
            var p = t.GetProperty("text", All);
            if (p != null && p.PropertyType == typeof(string)) return p.GetValue(item) as string;
            var f = t.GetField("text", All);
            if (f != null && f.FieldType == typeof(string)) return f.GetValue(item) as string;
            return null;
        }

        private static IEnumerable<Type> Types(Assembly asm)
        {
            try { return asm.GetTypes(); }
            catch (ReflectionTypeLoadException e) { return e.Types; }
            catch { return new List<Type>(); }
        }
    }
}
