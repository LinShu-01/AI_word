// 与大脑进程的连线：后台一条线程只收，游戏主线程 dequeue + 当场发。
//
// 为什么不让主线程直接读 socket：ReceiveText 是阻塞的，主线程挂住 = 游戏卡死。
// 为什么不干脆全放后台线程：Unity 的 UI 只能在主线程画（见 AGENTS.md 分工）。
// 所以这里是"后台读、主线程看图"一个队列的形状；发走反过来，主线程当场写。
using System;
using System.Collections.Concurrent;
using System.Threading;

namespace AIWord
{
    public sealed class BrainLink : IDisposable
    {
        private readonly string _host;
        private readonly int _port;
        private readonly int _reconnectMs;
        private readonly ConcurrentQueue<string> _inbox = new ConcurrentQueue<string>();
        private readonly object _gate = new object();

        private Thread _worker;
        private volatile bool _alive;
        private WsTransport _ws;
        private volatile string _status = "未连接";

        /// <summary>给界面画的一行状态：连接这件事不许静默。</summary>
        public string Status { get { return _status; } }
        public bool IsUp { get { return _ws != null && _ws.IsOpen; } }

        public BrainLink(string host = "127.0.0.1", int port = 8799, int reconnectMs = 3000)
        {
            _host = host;
            _port = port;
            _reconnectMs = reconnectMs;
        }

        public void Start()
        {
            if (_alive) return;
            _alive = true;
            _worker = new Thread(Loop) { IsBackground = true, Name = "AIWordBrainLink" };
            _worker.Start();
        }

        public void Stop()
        {
            _alive = false;
            lock (_gate) { if (_ws != null) _ws.Close(); }
            if (_worker != null && _worker.IsAlive && !_worker.Join(1000)) { /* 后台线程，随进程退出 */ }
            _worker = null;
            _status = "已断开";
        }

        /// <summary>发一帧。**当场写 socket**，不排队等后台线程 —— 读循环最长会阻塞 30 秒，
        /// 排队等于"玩家点了保存，半分钟后大脑才收到"（12-12 实机：管理面板点了 6 次没落盘）。
        /// 写失败返回 false，让调用方出可见回执。</summary>
        public bool Send(string frameText)
        {
            if (!IsUp) return false;
            lock (_gate)
            {
                if (_ws == null || !_ws.IsOpen) return false;
                try
                {
                    _ws.SendText(frameText);
                    return true;
                }
                catch (Exception e)
                {
                    try { _ws.Close(); } catch { }
                    _ws = null;
                    _status = "发送失败：" + ShortMessage(e);
                    return false;
                }
            }
        }

        /// <summary>主线程每帧调用：取一条大脑帧（没有就 false，不阻塞）。</summary>
        public bool Poll(out Frame frame)
        {
            frame = null;
            string text;
            return _inbox.TryDequeue(out text) && TryParse(text, out frame);
        }

        private static bool TryParse(string text, out Frame frame)
        {
            frame = Protocol.Parse(text);
            return frame.Data != null;
        }

        private void Loop()
        {
            while (_alive)
            {
                try
                {
                    if (!IsUp)
                    {
                        _status = "连接中…";
                        var ws = new WsTransport();
                        ws.Connect(_host, _port);
                        lock (_gate) { _ws = ws; }
                        _status = "已连接";
                    }

                    WsTransport ws2;
                    lock (_gate) { ws2 = _ws; }
                    if (ws2 != null && ws2.WaitReadable(30 * 1000))
                    {
                        string text = ws2.ReceiveText();
                        if (text != null) _inbox.Enqueue(text);
                    }
                }
                catch (Exception e)
                {
                    lock (_gate) { if (_ws != null) { try { _ws.Close(); } catch { } _ws = null; } }
                    _status = "断开：" + ShortMessage(e);
                    if (_alive) Thread.Sleep(_reconnectMs);
                }
            }
        }

        private static string ShortMessage(Exception e)
        {
            string m = e == null ? "" : e.Message;
            if (string.IsNullOrEmpty(m)) return e == null ? "未知" : e.GetType().Name;
            int cut = m.IndexOf('\n');
            return cut > 0 ? m.Substring(0, cut) : m;
        }

        public void Dispose() { Stop(); }
    }
}
