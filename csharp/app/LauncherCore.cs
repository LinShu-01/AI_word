// LauncherCore —— 「这一下该不该拉大脑」的判定核（零 Unity，harness 直接测）。
//
// 拆出来的理由和旧项目 HotkeyCore 同源：拉进程 + 泵日志是有副作用的接线，测不动；
// 而"该不该拉"的三条判据（关了自启 / 端口已有人 / 没配路径）错了全是**静默**的——
// 要么游戏里默默多开一个大脑抢端口，要么该拉的没拉、玩家对着"连接中…"干等。
using System;

namespace AIWord
{
    public static class LauncherCore
    {
        public enum What { Skip, AlreadyUp, NoPath, Spawn }

        public struct Decision
        {
            public What Action;
            public string Why;
        }

        /// <summary>判据顺序即日志顺序，别重排：先尊重玩家开关，再看端口，最后才怪入口。</summary>
        public static Decision Decide(bool autostart, bool portOpen, bool entryFound)
        {
            if (!autostart)
                return new Decision { Action = What.Skip, Why = "配置里 brain_autostart=false，不自启" };
            if (portOpen)
                return new Decision { Action = What.AlreadyUp, Why = "端口已有大脑在听，不拉第二个（谁起的都不动它）" };
            if (!entryFound)
                return new Decision { Action = What.NoPath, Why = "包里没找到 AIWordBrain.exe，也没可用的 python + braind.py → 查工坊包是否完整（候选清单见上一行日志）" };
            return new Decision { Action = What.Spawn, Why = "端口空着且找到了大脑入口，拉起" };
        }

        /// <summary>端口探测。超时/异常都算"不通"——这里不通是**要拉**的信号，
        /// 判错方向的代价对称（多拉一个会被 AlreadyUp 那层拦住第二次），所以宁可短超时。</summary>
        public static bool PortOpen(string host, int port, int timeoutMs)
        {
            var cli = new System.Net.Sockets.TcpClient();
            try
            {
                var ar = cli.BeginConnect(host, port, null, null);
                if (!ar.AsyncWaitHandle.WaitOne(timeoutMs)) return false;
                cli.EndConnect(ar);
                return cli.Connected;
            }
            catch
            {
                return false;
            }
            finally
            {
                try { cli.Close(); } catch { }
            }
        }
    }
}
