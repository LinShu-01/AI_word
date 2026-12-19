// Launcher —— 拉起大脑进程。路径解析已移交 app/BrainLocator.cs，本类只管进程与日志。
//
// 两种启动形态（判据是 Recipe.Script，不是「有没有 .exe」）：
//   ① 自包含 exe（工坊发行版，ModAssets/AIWordBrain.exe）→ 一个参数都不传脚本路径
//   ② 解释器 + braind.py（开发机 / 高级用户）→ python -X utf8 <脚本> --port N
// 进程所有权：本类拉起成功才存句柄；玩家自己开的 braind 不归我们管，也不该被杀。
using System;
using System.Diagnostics;
using System.IO;
using System.Text;

namespace AIWord
{
    public static class Launcher
    {
        private static Process _proc;
        private static readonly object _fileGate = new object();

        /// <summary>Boot 时调一次。全程不抛：拉不起来只留日志（面板照常起，状态行会说话）。</summary>
        public static void TryStart(Config cfg, string gameRoot, Action<string> log)
        {
            try
            {
                bool open = LauncherCore.PortOpen(cfg.Host, cfg.Port, 400);
                var found = BrainLocator.Resolve(cfg, gameRoot, log);
                var d = LauncherCore.Decide(cfg.BrainAutostart, open, found.Ok);
                if (d.Action != LauncherCore.What.Spawn)
                {
                    log("[launcher] " + d.Why);
                    return;
                }

                var r = found.Recipe;
                bool interpreter = BrainLocatorCore.IsInterpreter(r.Exe);
                // 自包含 exe 的形态由 Recipe.Script 为空决定；但保险起见，解释器名又没脚本就不拉。
                if (interpreter && !r.NeedsScript)
                {
                    log("[launcher] 解析到裸解释器却没脚本，跳过（避免拉起来秒退）：" + r.Exe);
                    return;
                }

                string args = (interpreter ? "-X utf8 \"" + r.Script + "\" " : "") + "--port " + cfg.Port;
                string logDir = Path.Combine(gameRoot, "UserData", "AIWord");
                try { Directory.CreateDirectory(logDir); } catch { }

                var psi = new ProcessStartInfo
                {
                    FileName = r.Exe,
                    Arguments = args,
                    UseShellExecute = false,          // 必须 false：只有它能下发环境变量
                    CreateNoWindow = true,            // 黑框由父进程管；打包器那边不能 --noconsole
                    RedirectStandardOutput = true,
                    RedirectStandardError = true,
                    StandardOutputEncoding = new UTF8Encoding(false),
                    StandardErrorEncoding = new UTF8Encoding(false),
                    WorkingDirectory = logDir,
                };
                // 中文版 Windows + 中文游戏路径：编码三件套 + 清掉外部 PYTHON 路径污染。
                psi.EnvironmentVariables["PYTHONUTF8"] = "1";
                psi.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
                psi.EnvironmentVariables["PYTHONDONTWRITEBYTECODE"] = "1";
                psi.EnvironmentVariables["PYTHONNOUSERSITE"] = "1";
                psi.EnvironmentVariables.Remove("PYTHONPATH");
                psi.EnvironmentVariables.Remove("PYTHONHOME");
                // 游戏 PID → 大脑侧看门狗：游戏退了自己退，不留孤儿占端口。
                try { psi.EnvironmentVariables["AI_WORD_PPID"] = Process.GetCurrentProcess().Id.ToString(); }
                catch { }

                var p = Process.Start(psi);
                if (p == null) { log("[launcher] Process.Start 返回空，没拉起来"); return; }
                _proc = p;
                string logFile = Path.Combine(logDir, "braind.log");
                p.OutputDataReceived += delegate (object s, DataReceivedEventArgs e) { Pump(logFile, "out", e.Data); };
                p.ErrorDataReceived += delegate (object s, DataReceivedEventArgs e) { Pump(logFile, "err", e.Data); };
                try { p.BeginOutputReadLine(); p.BeginErrorReadLine(); } catch { }
                log("[launcher] 已拉起大脑 pid=" + p.Id + "（" + r.Source + "：" + r.Exe
                    + (r.NeedsScript ? " + " + r.Script : "（自包含，无脚本参数）")
                    + " --port " + cfg.Port + "），日志 → " + logFile);
            }
            catch (Exception e)
            {
                _proc = null;
                log("[launcher] 拉起失败：" + e.Message);
            }
        }

        /// <summary>Shutdown 时调。只收自己生的；外部起的 braind / 玩家手动跑的服务不动。</summary>
        public static void Stop(Action<string> log)
        {
            var p = _proc;
            _proc = null;
            if (p == null) return;
            try
            {
                if (!p.HasExited)
                {
                    KillTree(p, log);
                    log("[launcher] 已收掉自己拉起的大脑 pid=" + p.Id + "（含子进程）");
                }
            }
            catch (Exception e) { log("[launcher] 收进程失败（随系统退出即可）：" + e.Message); }
        }

        /// <summary>
        /// 连同子进程一起结束。PyInstaller onefile 运行时是两个进程（bootloader 解压 → 起副本跑 Python），
        /// p.Kill() 只杀引导器、子进程继续占端口 → 下次启动 bind 失败。
        /// Process.Kill(entireProcessTree) 是 .NET Core 3.0+，本项目目标 net472 用不了 → 借 taskkill /T /F。
        /// </summary>
        private static void KillTree(Process p, Action<string> log)
        {
            try
            {
                var psi = new ProcessStartInfo("taskkill", "/PID " + p.Id + " /T /F")
                {
                    UseShellExecute = false,
                    CreateNoWindow = true,
                    RedirectStandardOutput = true,
                    RedirectStandardError = true,
                };
                using (var k = Process.Start(psi))
                {
                    if (k != null) k.WaitForExit(5000);
                }
            }
            catch (Exception e)
            {
                log("[launcher] taskkill 失败，退回单进程 Kill：" + e.Message);
                try { if (!p.HasExited) p.Kill(); } catch { }
            }
        }

        private static void Pump(string file, string tag, string line)
        {
            if (line == null) return;
            try
            {
                lock (_fileGate) File.AppendAllText(file,
                    DateTime.Now.ToString("HH:mm:ss ") + tag + " " + line + "\n", new UTF8Encoding(false));
            }
            catch { }
        }
    }
}
