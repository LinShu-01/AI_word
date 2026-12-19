// BrainLocatorCore —— 「该拉哪个大脑入口」的纯判据（零 Unity、零文件 IO，harness 直接链接）。
//
// 为什么要拆：候选顺序错了是**静默**的 —— 玩家对着「连接中…」干等，
// 而日志里只缺一行「试过哪几个、为什么跳过」。顺序本身值得钉死，文件系统的脏活留给接线层。
// 借鉴 agent_loop 的 ModPaths/Launcher：顺序即语义；exe 靠文件名判形态，不是靠「有没有 .exe」。
using System;

namespace AIWord
{
    public static class BrainLocatorCore
    {
        public enum Kind { Missing, Exe, Interpreter }

        /// <summary>一条启动配方。Script 为空 = 自包含 exe（不补脚本参数）；非空 = 解释器 + 脚本。</summary>
        public struct Recipe
        {
            public string Exe;
            public string Script;
            public string Source;
            public bool NeedsScript { get { return !string.IsNullOrEmpty(Script); } }
        }

        /// <summary>
        /// 这个可执行是不是 Python 解释器（要不要在后面补脚本路径）。
        /// 用文件名而不是扩展名：自包含 exe 也带 .exe，但它是程序本身，补脚本等于白传。
        /// </summary>
        public static bool IsInterpreter(string path)
        {
            if (string.IsNullOrEmpty(path)) return false;
            string n;
            try { n = System.IO.Path.GetFileNameWithoutExtension(path); } catch { return false; }
            if (string.IsNullOrEmpty(n)) return false;
            switch (n.ToLowerInvariant())
            {
                case "python":
                case "pythonw":
                case "python3":
                case "python3w":
                case "py":
                case "pyw":
                    return true;
                default:
                    return false;
            }
        }

        /// <summary>config.braind 填的是脚本还是自包含 exe：.py 要走解释器形态。</summary>
        public static Kind KindOf(string path)
        {
            if (string.IsNullOrEmpty(path)) return Kind.Missing;
            string ext;
            try { ext = System.IO.Path.GetExtension(path); } catch { return Kind.Exe; }
            return string.Equals(ext, ".py", StringComparison.OrdinalIgnoreCase)
                ? Kind.Interpreter : Kind.Exe;
        }

        /// <summary>
        /// 按优先级构造候选。参数都是接线层**已解析好的绝对路径**（可为空），本函数不碰磁盘。
        /// 顺序即语义，别重排：手动覆盖 → 随包 exe → MelonLoader 目录 → 用户根 → PATH 解释器兜底。
        /// </summary>
        public static Recipe[] Build(
            string cfgPath, Kind cfgKind, string cfgPython,
            string[] bundleExes, string modsExe, string userExe,
            string pathPython, string[] bundleScripts)
        {
            var list = new System.Collections.Generic.List<Recipe>();
            if (!string.IsNullOrEmpty(cfgPath))
            {
                if (cfgKind == Kind.Interpreter)
                    list.Add(new Recipe { Exe = string.IsNullOrEmpty(cfgPython) ? "python" : cfgPython,
                                          Script = cfgPath, Source = "config.py" });
                else
                    list.Add(new Recipe { Exe = cfgPath, Script = "", Source = "config.exe" });
            }
            if (bundleExes != null)
                foreach (var p in bundleExes)
                    if (!string.IsNullOrEmpty(p)) list.Add(new Recipe { Exe = p, Script = "", Source = "bundle" });
            if (!string.IsNullOrEmpty(modsExe))
                list.Add(new Recipe { Exe = modsExe, Script = "", Source = "mods" });
            if (!string.IsNullOrEmpty(userExe))
                list.Add(new Recipe { Exe = userExe, Script = "", Source = "user" });
            // PATH 解释器兜底放最后，且必须配上真实存在的脚本；缺脚本的裸 python 拉起来只会秒退。
            if (!string.IsNullOrEmpty(pathPython) && bundleScripts != null)
                foreach (var s in bundleScripts)
                    if (!string.IsNullOrEmpty(s))
                        list.Add(new Recipe { Exe = pathPython, Script = s, Source = "bundle.py" });
            return list.ToArray();
        }

        /// <summary>返回第一个 exe 存在（且脚本存在）的配方下标；都不行返回 -1。</summary>
        public static int Pick(Recipe[] recipes, Func<string, bool> exists)
        {
            if (recipes == null || exists == null) return -1;
            for (int i = 0; i < recipes.Length; i++)
            {
                var r = recipes[i];
                if (string.IsNullOrEmpty(r.Exe)) continue;
                if (!exists(r.Exe)) continue;
                if (r.NeedsScript && !exists(r.Script)) continue;
                return i;
            }
            return -1;
        }

        /// <summary>全候选清单带命中标记，进日志。失败可见靠这一行。</summary>
        public static string Describe(Recipe[] recipes, int picked)
        {
            if (recipes == null) return "(无候选)";
            var sb = new System.Text.StringBuilder();
            for (int i = 0; i < recipes.Length; i++)
            {
                var r = recipes[i];
                sb.Append(i == picked ? ">" : " ").Append(" [").Append(r.Source).Append("] ")
                  .Append(r.Exe);
                if (r.NeedsScript) sb.Append(" + ").Append(r.Script);
                if (i + 1 < recipes.Length) sb.Append("\n");
            }
            return sb.ToString();
        }
    }
}
