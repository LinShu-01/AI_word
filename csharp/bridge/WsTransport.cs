// 极简 RFC6455 WebSocket 客户端（TcpClient + NetworkStream，纯托管，零 Unity 依赖）。
//
// 为什么不用 System.Net.WebSockets.ClientWebSocket：它在 Windows 上委托原生
// websocket.dll（SRWebSocket/platformnet），IL2CPP 游戏进程里那个原生组件通常不存在，
// 表现是"连不上但异常信息很难读"。纯托管路径是 MelonLoader mod 的成熟做法。
// 这个文件刻意不引用 UnityEngine —— 这样它能被 csharp/tests/harness 直接链接，
// 在进游戏之前就用真大脑进程验一遍。血泪记录见 docs/PLATFORM_NOTES.md。
using System;
using System.IO;
using System.Net.Sockets;
using System.Text;

namespace AIWord
{
    public sealed class WsTransport : IDisposable
    {
        private TcpClient _tcp;
        private NetworkStream _ns;
        private bool _open;
        private static readonly Random Rng = new Random();

        public bool IsOpen { get { return _open && _tcp != null && _tcp.Connected; } }

        /// <summary>有数据可读吗（不阻塞的判据，供单线程轮询用）。</summary>
        public bool HasData
        {
            get { return _open && _ns != null && _tcp.Available > 0; }
        }

        public void Connect(string host, int port, string path = "/")
        {
            _tcp = new TcpClient();
            _tcp.NoDelay = true;
            _tcp.Connect(host, port);
            _ns = _tcp.GetStream();

            var keyBytes = new byte[16];
            Rng.NextBytes(keyBytes);
            string req = "GET " + path + " HTTP/1.1\r\n"
                       + "Host: " + host + ":" + port + "\r\n"
                       + "Upgrade: websocket\r\n"
                       + "Connection: Upgrade\r\n"
                       + "Sec-WebSocket-Key: " + Convert.ToBase64String(keyBytes) + "\r\n"
                       + "Sec-WebSocket-Version: 13\r\n\r\n";
            byte[] raw = Encoding.UTF8.GetBytes(req);
            _ns.Write(raw, 0, raw.Length);

            string head = ReadHead();
            string status = FirstLine(head);
            if (status.IndexOf("101") < 0)
                throw new IOException("握手被拒（期望 101）：" + status);
            _open = true;
        }

        public void SendText(string text)
        {
            byte[] payload = Encoding.UTF8.GetBytes(text ?? "");
            WriteFrame(0x1, payload);
        }

        /// <summary>读一条文本消息（阻塞）。自动处理分片、ping、close。</summary>
        public string ReceiveText()
        {
            var body = new MemoryStream();
            while (true)
            {
                bool fin;
                int opcode;
                byte[] payload = ReadFrame(out fin, out opcode);

                if (opcode == 0x8)   // close
                {
                    _open = false;
                    throw new IOException("对端关闭了连接");
                }
                if (opcode == 0x9)   // ping → pong
                {
                    WriteFrame(0xA, payload);
                    continue;
                }
                if (opcode == 0xA) continue;          // pong，忽略
                if (opcode == 0x0) { body.Write(payload, 0, payload.Length); }   // 续帧
                else if (opcode == 0x1 || opcode == 0x2) { body.Write(payload, 0, payload.Length); }
                else continue;                        // 其它类型先不接

                if (!fin) continue;
                string s = Encoding.UTF8.GetString(body.ToArray());
                body.SetLength(0);
                if (opcode == 0x2)
                {
                    // 大脑只发文本；真收到二进制说明两侧版本对不上，得让人看见而不是当空消息
                    throw new IOException("收到意外的二进制帧（协议不同版本？）");
                }
                return s;
            }
        }

        public void Close()
        {
            if (!_open) return;
            try { WriteFrame(0x8, new byte[0]); }
            catch { /* 关闭时对端可能已经断了，不是错误 */ }
            _open = false;
            try { if (_ns != null) _ns.Close(); } catch { }
            try { if (_tcp != null) _tcp.Close(); } catch { }
            _ns = null;
            _tcp = null;
        }

        public void Dispose() { Close(); }

        /// <summary>
        /// 等一小段时间看有没有数据可读（微秒）。游戏侧只有主线程能画，
        /// 所以链路必须能被"顺带看一眼"地轮询，而不是把线程挂死在 Read 上。
        /// </summary>
        public bool WaitReadable(int micros)
        {
            if (!IsOpen) return false;
            try
            {
                var s = _tcp.Client;
                return s.Poll(micros, SelectMode.SelectRead) && s.Available > 0;
            }
            catch { _open = false; return false; }
        }

        // ---- 内部 ----
        private void WriteFrame(int opcode, byte[] payload)
        {
            if (_ns == null) throw new IOException("未连接");
            var head = new MemoryStream();
            head.WriteByte((byte)(0x80 | opcode));
            int len = payload.Length;
            // 掩码位（bit7）和长度在同一条字节里，不能分两笔写 —— 分开了对端读到的
            // 长度永远是 0，然后拿后面那字节当帧头解析，报 invalid opcode。
            if (len < 126) head.WriteByte((byte)(0x80 | len));
            else if (len <= 0xFFFF)
            {
                head.WriteByte((byte)(0x80 | 126));
                head.WriteByte((byte)((len >> 8) & 0xFF));
                head.WriteByte((byte)(len & 0xFF));
            }
            else
            {
                head.WriteByte((byte)(0x80 | 127));
                for (int i = 7; i >= 0; i--) head.WriteByte((byte)(((long)len >> (8 * i)) & 0xFF));
            }

            var mask = new byte[4];
            Rng.NextBytes(mask);
            head.Write(mask, 0, 4);
            var masked = new byte[len];
            for (int i = 0; i < len; i++) masked[i] = (byte)(payload[i] ^ mask[i % 4]);
            head.Write(masked, 0, masked.Length);

            byte[] all = head.ToArray();
            _ns.Write(all, 0, all.Length);
            _ns.Flush();
        }

        private byte[] ReadFrame(out bool fin, out int opcode)
        {
            int b0 = ReadByte();
            if (b0 < 0) { _open = false; throw new IOException("读取时连接断开"); }
            int b1 = ReadByte();
            fin = (b0 & 0x80) != 0;
            opcode = b0 & 0x0F;
            bool masked = (b1 & 0x80) != 0;
            long len = b1 & 0x7F;
            if (len == 126) len = (ReadByte() << 8 | ReadByte()) & 0xFFFF;
            else if (len == 127)
            {
                len = 0;
                for (int i = 0; i < 8; i++) len = (len << 8) | (uint)(ReadByte() & 0xFF);
            }
            if (len > 4 * 1024 * 1024) throw new IOException("单帧过大：" + len);

            byte[] mask = null;
            if (masked) { mask = new byte[4]; ReadFully(mask, 4); }
            var payload = new byte[len];
            ReadFully(payload, (int)len);
            if (mask != null)
                for (int i = 0; i < payload.Length; i++) payload[i] ^= mask[i % 4];
            return payload;
        }

        private string ReadHead()
        {
            var sb = new StringBuilder();
            int matched = 0;
            while (matched < 4)
            {
                int b = ReadByte();
                if (b < 0) throw new IOException("握手响应不完整");
                sb.Append((char)b);
                char want = (matched == 1 || matched == 3) ? '\n' : '\r';
                matched = (b == want) ? matched + 1 : 0;
            }
            return sb.ToString();
        }

        private static string FirstLine(string head)
        {
            int i = head.IndexOf("\r\n");
            return i < 0 ? head : head.Substring(0, i);
        }

        private void ReadFully(byte[] buf, int count)
        {
            int got = 0;
            while (got < count)
            {
                int n = _ns.Read(buf, got, count - got);
                if (n <= 0) { _open = false; throw new IOException("读取被截断"); }
                got += n;
            }
        }

        private int ReadByte()
        {
            byte[] one = new byte[1];
            int n = _ns.Read(one, 0, 1);
            return n <= 0 ? -1 : one[0];
        }
    }
}
