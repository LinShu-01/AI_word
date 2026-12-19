// 面板配色：一份可换的调色板，而不是散在 Painter 里的常量。
//
// 为什么要抽出来：玩家要"能调面板和消息条的颜色"。颜色原来全是 `static readonly`，
// 意味着换色只能重编包。抽成一份 Theme 之后，设置页改的是 config.json 里的一行，
// Painter 整块重造时读它 —— 大脑和协议都不该为审美背锅。
//
// 为什么是预设色板而不是取色器：一组成套的色板保证对比度（深色底配浅色字），
// 而"自己拖 R/G/B"是玩家能造出的最难看且读不清的东西。取色器记在欠账里，不是漏了。
using System;
using System.Collections.Generic;
using UnityEngine;

namespace AIWord
{
    public sealed class Theme
    {
        /// <summary>气泡预设：只定色相、饱和，**明度由当前主题推**（见 <see cref="BubblePair"/>）。</summary>
        public struct Bubble
        {
            public string Key, Name;
            public float Hue, Sat, V;     // V = 浅主题下"对方"那侧的明度
            public Bubble(string k, string n, float h, float s, float v)
            { Key = k; Name = n; Hue = h; Sat = s; V = v; }
        }

        /// <summary>设置页按这个顺序摆；第一个 `Key=""` 是"随主题"（不覆盖）。
        /// 名字走游戏语感而不是"浅绿/灰蓝"：这页本来就在一个仙侠界面里。</summary>
        public static readonly Bubble[] Bubbles =
        {
            new Bubble("", "随主题", 0f, 0f, 1f),
            new Bubble("qingci", "青瓷", 165f, 0.28f, 0.90f),
            new Bubble("yuebai", "月白", 205f, 0.10f, 0.97f),
            new Bubble("dailan", "黛蓝", 225f, 0.32f, 0.78f),
            new Bubble("zhusha", "朱砂", 8f, 0.50f, 0.82f),
            new Bubble("yanzhi", "胭脂", 348f, 0.34f, 0.88f),
            new Bubble("moyu", "墨玉", 160f, 0.24f, 0.34f),
        };

        public static bool TryBubble(string key, out Bubble b)
        {
            for (int i = 0; i < Bubbles.Length; i++)
            {
                if (Bubbles[i].Key.Length > 0 && Bubbles[i].Key == key) { b = Bubbles[i]; return true; }
            }
            b = default(Bubble);
            return false;
        }

        public static string BubbleLabel(string key)
        {
            for (int i = 0; i < Bubbles.Length; i++)
                if (Bubbles[i].Key == key) return Bubbles[i].Name;
            return "随主题";
        }

        /// <summary>某个预设在**当前这套主题**下会长成哪两色。设置页的色块和最终上屏必须调它 ——
        /// 色块画的是别的算法，玩家点下去看到的就不是他选的那个颜色。
        ///
        /// 为什么明度不能存成固定值：夜读的底板灰度只有 0.13，墨玉照浅主题的 0.34 落上去就是
        /// "气泡和背景糊成一片"。所以深主题下把整列明度抬到 0.20~0.86 区间、**保留彼此次序**
        /// （墨玉仍是最深、月白仍是最亮），身份和可读性同时成立。
        /// 我方再往远离底板的方向走一档、饱和度更高，两侧靠明度就分得开。</summary>
        public static void BubblePair(string key, Theme t, out Color mine, out Color theirs)
        {
            mine = t.Mine; theirs = t.Theirs;
            Bubble b;
            if (!TryBubble(key, out b)) return;              // 空 key / 认不出 = 随主题
            bool dark = t.Panel.grayscale < 0.50f;
            float v = dark ? Mathf.Clamp(0.20f + b.V * 0.55f, 0.20f, 0.86f) : b.V;
            theirs = Hsv(b.Hue, b.Sat, v);
            mine = Hsv(b.Hue,
                       Mathf.Clamp01(b.Sat * 1.45f),
                       dark ? Mathf.Clamp01(v + 0.10f) : Mathf.Clamp01(v - 0.16f));
        }

        /// <summary>HSV → RGB，**色相按 0..360 喂**（表里写 165 比写 0.458 好读）。
        /// 不用 `UnityEngine.Color.HSVToRGB`：它要的是 0..1，越界时不同 Unity 版本一个回白、
        /// 一个算出负分量（负数上 GPU 夹成 0 = 纯黑），实机表现就是"整排色块全黑"。
        /// 自己算，行为只有一种，色块和最终上屏必然同色。</summary>
        private static Color Hsv(float hDeg, float s, float v)
        {
            float h = hDeg;
            while (h < 0f) h += 360f;
            while (h >= 360f) h -= 360f;
            h /= 60f;
            int i = (int)h;
            float f = h - i;
            float p = v * (1f - s);
            float q = v * (1f - s * f);
            float t = v * (1f - s * (1f - f));
            float r, g, b;
            switch (i)
            {
                case 0: r = v; g = t; b = p; break;
                case 1: r = q; g = v; b = p; break;
                case 2: r = p; g = v; b = t; break;
                case 3: r = p; g = q; b = v; break;
                case 4: r = t; g = p; b = v; break;
                default: r = v; g = p; b = q; break;
            }
            return new Color(r, g, b, 1f);
        }


        public string Name = "微信灰白";
        public Color Panel, Side, Row, Mine, Theirs, Tool, Ink, InkDim, Badge;
        // Surface = 卡片/输入框/消息流的底；Accent = 选中条和主按钮。
        // 这两样**不随气泡预设变**：它们本来是从"气泡就是白/浅绿"这个前提里借来的，
        // 一旦让调色盘改 Mine/Theirs，选个墨玉就把整个界面刷黑（12-13 实机「全是黑的」）。
        public Color Surface, Accent;

        private static Color C(float r, float g, float b, float a) { return new Color(r, g, b, a); }

        public static Theme WeChat()
        {
            var t = new Theme();
            t.Panel = C(0.93f, 0.93f, 0.93f, 0.98f); t.Side = C(0.89f, 0.89f, 0.89f, 0.98f);
            t.Row = C(0.86f, 0.86f, 0.86f, 1f); t.Mine = C(0.58f, 0.93f, 0.41f, 1f);
            t.Theirs = C(1f, 1f, 1f, 1f); t.Tool = C(0.80f, 0.84f, 0.88f, 1f);
            t.Ink = C(0.10f, 0.10f, 0.10f, 1f); t.InkDim = C(0.45f, 0.45f, 0.45f, 1f);
            t.Badge = C(0.98f, 0.32f, 0.32f, 1f);
            return t;
        }

        public static Theme Paper()
        {
            var t = new Theme();
            t.Name = "宣纸";
            t.Panel = C(0.96f, 0.93f, 0.86f, 0.98f); t.Side = C(0.92f, 0.88f, 0.79f, 0.98f);
            t.Row = C(0.88f, 0.84f, 0.74f, 1f); t.Mine = C(0.78f, 0.87f, 0.70f, 1f);
            t.Theirs = C(0.99f, 0.98f, 0.94f, 1f); t.Tool = C(0.86f, 0.82f, 0.72f, 1f);
            t.Ink = C(0.20f, 0.16f, 0.10f, 1f); t.InkDim = C(0.46f, 0.41f, 0.33f, 1f);
            t.Badge = C(0.86f, 0.30f, 0.24f, 1f);
            return t;
        }

        public static Theme Bamboo()
        {
            var t = new Theme();
            t.Name = "青竹";
            t.Panel = C(0.90f, 0.94f, 0.90f, 0.98f); t.Side = C(0.84f, 0.91f, 0.86f, 0.98f);
            t.Row = C(0.79f, 0.87f, 0.81f, 1f); t.Mine = C(0.60f, 0.86f, 0.62f, 1f);
            t.Theirs = C(0.97f, 0.99f, 0.97f, 1f); t.Tool = C(0.74f, 0.85f, 0.78f, 1f);
            t.Ink = C(0.10f, 0.18f, 0.13f, 1f); t.InkDim = C(0.40f, 0.48f, 0.43f, 1f);
            t.Badge = C(0.94f, 0.36f, 0.30f, 1f);
            return t;
        }

        public static Theme Night()
        {
            var t = new Theme();
            t.Name = "夜读";
            t.Panel = C(0.13f, 0.14f, 0.16f, 0.98f); t.Side = C(0.10f, 0.11f, 0.13f, 0.98f);
            t.Row = C(0.19f, 0.20f, 0.23f, 1f); t.Mine = C(0.24f, 0.44f, 0.30f, 1f);
            t.Theirs = C(0.20f, 0.21f, 0.24f, 1f); t.Tool = C(0.27f, 0.29f, 0.33f, 1f);
            // 深色底必须换墨色，否则"面板变黑了但字还是黑的"—— 这正是只给取色器不给色板的下场。
            t.Ink = C(0.90f, 0.91f, 0.93f, 1f); t.InkDim = C(0.62f, 0.64f, 0.68f, 1f);
            t.Badge = C(0.95f, 0.40f, 0.36f, 1f);
            return t;
        }

        /// <summary>色板清单：设置页按这个顺序摆，`Key` 是写进 config.json 的值。</summary>
        public static readonly string[] Keys = { "wechat", "paper", "bamboo", "night" };

        public static Theme ByKey(string key)
        {
            var t = key == "paper" ? Paper()
                  : key == "bamboo" ? Bamboo()
                  : key == "night" ? Night()
                  : WeChat();
            // 底和强调色在这里就"定稿"：后面调色盘只改 Mine/Theirs，改不动这两份。
            t.Surface = t.Theirs;
            t.Accent = t.Mine;
            return t;
        }

        public static string Label(string key) { return ByKey(key).Name; }

        /// <summary>配置里那份（色板 + 气泡预设 + 两条自定义覆盖）拼成实际用的调色板。
        /// 优先级：自定义 hex &gt; 预设 &gt; 主题自带 —— 手打的东西永远压过选出来的。</summary>
        public static Theme FromConfig(Config cfg)
        {
            var t = ByKey(cfg == null ? "wechat" : cfg.Theme);
            if (cfg == null) return t;
            BubblePair(cfg.BubblePreset, t, out t.Mine, out t.Theirs);
            Color c;
            if (TryHex(cfg.BubbleMine, out c)) t.Mine = c;
            if (TryHex(cfg.BubbleTheirs, out c)) t.Theirs = c;
            return t;
        }

        /// <summary>`#RRGGBB` / `#RRGGBBAA` / 裸 6 位。解析不了返回 false，调用方保留原色并说一句。</summary>
        public static bool TryHex(string text, out Color color)
        {
            color = Color.white;
            if (string.IsNullOrEmpty(text)) return false;
            string h = text.Trim();
            if (h.StartsWith("#")) h = h.Substring(1);
            if (h.Length != 6 && h.Length != 8) return false;
            var parts = new List<float>();
            for (int i = 0; i < h.Length; i += 2)
            {
                int v;
                if (!int.TryParse(h.Substring(i, 2), System.Globalization.NumberStyles.HexNumber,
                                  System.Globalization.CultureInfo.InvariantCulture, out v)) return false;
                parts.Add(v / 255f);
            }
            color = new Color(parts[0], parts[1], parts[2], parts.Count > 3 ? parts[3] : 1f);
            return true;
        }
    }
}
