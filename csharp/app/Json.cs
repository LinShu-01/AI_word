// 极简 JSON（零依赖）。帧的形状完全由 brain/transport/protocol.py 决定，
// 只有对象/数组/字符串/数字/布尔/null 六种，所以敢自己写：
// 引外部 JSON 库要和游戏内的 Newtonsoft 抢程序集绑定，那份风险不值得。
using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.Text;

namespace AIWord
{
    public static class Json
    {
        public static object Parse(string text)
        {
            var cur = new Cursor(text);
            object v = cur.Value();
            cur.Skip();
            if (!cur.AtEnd) throw new FormatException("JSON 尾部有多余内容");
            return v;
        }

        public static string Write(object value)
        {
            var sb = new StringBuilder();
            Emit(sb, value);
            return sb.ToString();
        }

        // ---- 取值助手：拿不到就返回兜底，不抛（一帧坏在某个字段上不该让整个界面哑掉）----
        public static Dictionary<string, object> AsObject(object v)
        {
            return v as Dictionary<string, object>;
        }

        public static List<object> AsArray(object v)
        {
            return v as List<object>;
        }

        public static string Str(Dictionary<string, object> d, string key, string fallback = "")
        {
            object v;
            if (d == null || !d.TryGetValue(key, out v) || v == null) return fallback;
            return v as string ?? Convert.ToString(v, CultureInfo.InvariantCulture);
        }

        public static double Num(Dictionary<string, object> d, string key, double fallback = 0)
        {
            object v;
            if (d == null || !d.TryGetValue(key, out v)) return fallback;
            return v is double ? (double)v : fallback;
        }

        public static int Int(Dictionary<string, object> d, string key, int fallback = 0)
        {
            return (int)Num(d, key, fallback);
        }

        public static bool Flag(Dictionary<string, object> d, string key, bool fallback = false)
        {
            object v;
            if (d == null || !d.TryGetValue(key, out v)) return fallback;
            return v is bool ? (bool)v : fallback;
        }

        // ---- 解析 ----
        private sealed class Cursor
        {
            private readonly string _s;
            private int _i;

            public Cursor(string s) { _s = s ?? ""; }

            public bool AtEnd { get { Skip(); return _i >= _s.Length; } }

            public void Skip() { while (_i < _s.Length && char.IsWhiteSpace(_s[_i])) _i++; }

            public object Value()
            {
                Skip();
                if (_i >= _s.Length) throw new FormatException("JSON 提前结束");
                char c = _s[_i];
                if (c == '{') return Object();
                if (c == '[') return Array();
                if (c == '"') return Text();
                if (c == 't') { Expect("true"); return true; }
                if (c == 'f') { Expect("false"); return false; }
                if (c == 'n') { Expect("null"); return null; }
                return Number();
            }

            private Dictionary<string, object> Object()
            {
                var d = new Dictionary<string, object>();
                _i++;
                Skip();
                if (Peek() == '}') { _i++; return d; }
                while (true)
                {
                    Skip();
                    if (Peek() != '"') throw new FormatException("对象的键必须是字符串");
                    string k = Text();
                    Skip();
                    if (Peek() != ':') throw new FormatException("对象的键后缺冒号");
                    _i++;
                    d[k] = Value();
                    Skip();
                    char c = Peek();
                    if (c == ',') { _i++; continue; }
                    if (c == '}') { _i++; return d; }
                    throw new FormatException("对象里缺逗号或右花括号");
                }
            }

            private List<object> Array()
            {
                var list = new List<object>();
                _i++;
                Skip();
                if (Peek() == ']') { _i++; return list; }
                while (true)
                {
                    list.Add(Value());
                    Skip();
                    char c = Peek();
                    if (c == ',') { _i++; continue; }
                    if (c == ']') { _i++; return list; }
                    throw new FormatException("数组里缺逗号或右方括号");
                }
            }

            private string Text()
            {
                _i++;
                var sb = new StringBuilder();
                while (true)
                {
                    if (_i >= _s.Length) throw new FormatException("字符串没闭合");
                    char c = _s[_i++];
                    if (c == '"') return sb.ToString();
                    if (c != '\\') { sb.Append(c); continue; }
                    if (_i >= _s.Length) throw new FormatException("转义后内容丢失");
                    char e = _s[_i++];
                    switch (e)
                    {
                        case '"': sb.Append('"'); break;
                        case '\\': sb.Append('\\'); break;
                        case '/': sb.Append('/'); break;
                        case 'b': sb.Append('\b'); break;
                        case 'f': sb.Append('\f'); break;
                        case 'n': sb.Append('\n'); break;
                        case 'r': sb.Append('\r'); break;
                        case 't': sb.Append('\t'); break;
                        case 'u':
                            if (_i + 4 > _s.Length) throw new FormatException("\\u 长度不足");
                            sb.Append((char)int.Parse(_s.Substring(_i, 4), NumberStyles.HexNumber));
                            _i += 4;
                            break;
                        default: throw new FormatException("非法转义 \\" + e);
                    }
                }
            }

            private object Number()
            {
                int start = _i;
                while (_i < _s.Length && "-+.eE0123456789".IndexOf(_s[_i]) >= 0) _i++;
                double d;
                if (!double.TryParse(_s.Substring(start, _i - start), NumberStyles.Float,
                        CultureInfo.InvariantCulture, out d))
                    throw new FormatException("数字解析失败：" + _s.Substring(start, _i - start));
                return d;
            }

            private void Expect(string word)
            {
                if (_i + word.Length > _s.Length || _s.Substring(_i, word.Length) != word)
                    throw new FormatException("期望 " + word);
                _i += word.Length;
            }

            private char Peek() { return _i < _s.Length ? _s[_i] : '\0'; }
        }

        // ---- 序列化 ----
        private static void Emit(StringBuilder sb, object v)
        {
            if (v == null) { sb.Append("null"); return; }
            if (v is string s) { Quote(sb, s); return; }
            if (v is bool b) { sb.Append(b ? "true" : "false"); return; }

            // 任意键值字典。原来这里写死 Dictionary<string,object>，于是采集侧那种
            // Dictionary<string,string> 两个分支都不命中，一路掉到最后的 Convert.ToString，
            // 把每个条目发成了 "[System.Collections.Generic.Dictionary...]" 这种字符串。
            var dict = v as IDictionary;
            if (dict != null)
            {
                sb.Append('{');
                bool first = true;
                foreach (DictionaryEntry kv in dict)
                {
                    if (!first) sb.Append(',');
                    first = false;
                    Quote(sb, Convert.ToString(kv.Key, CultureInfo.InvariantCulture) ?? "");
                    sb.Append(':');
                    Emit(sb, kv.Value);
                }
                sb.Append('}');
                return;
            }

            var list = v as IEnumerable<object>;
            if (list != null)
            {
                sb.Append('[');
                bool first2 = true;
                foreach (var item in list)
                {
                    if (!first2) sb.Append(',');
                    first2 = false;
                    Emit(sb, item);
                }
                sb.Append(']');
                return;
            }

            if (v is int || v is long || v is double || v is float)
            {
                sb.Append(Convert.ToDouble(v, CultureInfo.InvariantCulture)
                    .ToString("R", CultureInfo.InvariantCulture));
                return;
            }

            Quote(sb, Convert.ToString(v, CultureInfo.InvariantCulture));
        }

        private static void Quote(StringBuilder sb, string s)
        {
            sb.Append('"');
            foreach (char c in s)
            {
                switch (c)
                {
                    case '"': sb.Append("\\\""); break;
                    case '\\': sb.Append("\\\\"); break;
                    case '\n': sb.Append("\\n"); break;
                    case '\r': sb.Append("\\r"); break;
                    case '\t': sb.Append("\\t"); break;
                    default:
                        if (c < 0x20) sb.Append("\\u").Append(((int)c).ToString("x4"));
                        else sb.Append(c);   // 非 ASCII 原样发出，靠 UTF-8 编码传输
                        break;
                }
            }
            sb.Append('"');
        }
    }
}
