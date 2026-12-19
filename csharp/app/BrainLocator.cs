// BrainLocator —— 拼候选路径 + 碰文件系统的接线层；判据全在 BrainLocatorCore。
//
// 为什么从游戏根扫 ModExportData 而不只认 Assembly.Location：
//   agent_loop 实测官方加载器下 Assembly.Location 是空串（从字节流载入），靠它定位包根会落空。
//   游戏根是 Runtime 从 Application.dataPath 拿到的、两条通道都可靠的锚点（config 就写在那里）。
//   再从游戏根扫 ModExportData/Mod_*/ModAssets/ —— 工坊包导出时 ModAssets 逐字节原样带走。
using System;
using System.Collections.Generic;
using System.IO;

namespace AIWord
{
    internal static class BrainLocator
    {
        // 随包自包含 exe 与源码脚本的固定文件名（pack_brain / pack_mod 按这两个名字投放）
        internal const string ExeName = "AIWordBrain.exe";
        internal const string ScriptName = "braind.py";

        internal struct Found
        {
            public bool Ok;
            public BrainLocatorCore.Recipe Recipe;
        }

        /// <summary>游戏根下所有 Mod_* 的 ModAssets 里某个相对路径，按目录名排序（结果稳定可测）。</summary>
        internal static string[] UnderMods(string gameRoot, string relDir, string fileName)
        {
            var hits = new List<string>();
            try
            {
                string export = Path.Combine(gameRoot, "ModExportData");
                if (!Directory.Exists(export)) return hits.ToArray();
                var mods = Directory.GetDirectories(export, "Mod_*");
                Array.Sort(mods, StringComparer.OrdinalIgnoreCase);
                foreach (var mod in mods)
                {
                    string p = Path.Combine(mod, relDir, fileName);
                    try { if (File.Exists(p)) hits.Add(Path.GetFullPath(p)); } catch { }
                }
            }
            catch { }
            return hits.ToArray();
        }

        /// <summary>组装全部候选（不判存在，交给 core）。gameRoot = Application.dataPath + "/.."。</summary>
        internal static BrainLocatorCore.Recipe[] Candidates(Config cfg, string gameRoot)
        {
            string cfgPath = cfg.Braind ?? "";
            cfgPath = cfgPath.Trim();

            string dataRoot = Path.Combine(gameRoot, "UserData", "AIWord");
            var bundleExes = UnderMods(gameRoot, "ModAssets", ExeName);
            var bundleScripts = UnderMods(gameRoot, "ModAssets", ScriptName);
            string modsExe = Path.Combine(gameRoot, "Mods", ExeName);
            string userExe = Path.Combine(dataRoot, "brain", ExeName);
            string userScript = Path.Combine(dataRoot, "brain", ScriptName);

            var scripts = new List<string>(bundleScripts);
            scripts.Add(userScript);

            return BrainLocatorCore.Build(
                cfgPath, BrainLocatorCore.KindOf(cfgPath), cfg.BrainPython,
                bundleExes, modsExe, userExe,
                "python", scripts.ToArray());
        }

        /// <summary>
        /// 解析入口。命中哪条、试过哪些都进日志（失败可见）。找不到返回 Ok=false。
        /// </summary>
        internal static Found Resolve(Config cfg, string gameRoot, Action<string> log)
        {
            var recipes = Candidates(cfg, gameRoot);
            int idx = BrainLocatorCore.Pick(recipes, Exists);
            log("[launcher] 大脑入口候选（> = 命中）：\n" + BrainLocatorCore.Describe(recipes, idx));
            if (idx < 0) return new Found { Ok = false };
            return new Found { Ok = true, Recipe = recipes[idx] };
        }

        /// <summary>
        /// 存在性判据。带路径的查文件；PATH 裸名（python/python3/py）逐个目录找 .exe，
        /// 避免拿一个没装 websockets 的解释器去拉、进程秒崩比「什么都没起」更难查。
        /// </summary>
        internal static bool Exists(string path)
        {
            if (string.IsNullOrEmpty(path)) return false;
            if (Path.IsPathRooted(path) || path.IndexOf('\\') >= 0 || path.IndexOf('/') >= 0)
            {
                try { return File.Exists(path); } catch { return false; }
            }
            try
            {
                string env = Environment.GetEnvironmentVariable("PATH") ?? "";
                foreach (var dir in env.Split(Path.PathSeparator))
                {
                    if (string.IsNullOrEmpty(dir)) continue;
                    foreach (string ext in new[] { ".exe", ".cmd", "" })
                    {
                        string full;
                        try { full = Path.Combine(dir, path + ext); } catch { continue; }
                        if (File.Exists(full)) return true;
                    }
                }
            }
            catch { }
            return false;
        }
    }
}
