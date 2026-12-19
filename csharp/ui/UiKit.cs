// UGUI 造节点的公共件。两个"不写就会白屏"的坑固化在这里，别在业务代码里各踩一遍：
//  ① 每个带图形的节点要**显式** AddComponent<CanvasRenderer>，再挂 Image/Text。
//     IL2CPP 下漏了它，渲染出来是未定义像素（实测：屏幕上盖一个巨大白十字）。
//  ② 委托要三步走：lambda → System.Action → UnityAction（隐式转换）→ AddListener。
//     直接 `onClick.AddListener(() => ...)` 在这套绑定里编译期就过不去。
using System;
using UnityEngine;
using UnityEngine.Events;
using UnityEngine.UI;

namespace AIWord
{
    internal static class UiKit
    {
        /// <summary>我们所有节点都建在这一层。默认 0 会被游戏的 EventSystem 当空气（见 GameAdapter/UiLayerProbe.cs）。</summary>
        public static int Layer = 0;

        public static RectTransform Rect(string name, Transform parent)
        {
            var go = new GameObject(name);
            go.layer = Layer;
            var rt = go.AddComponent<RectTransform>();
            rt.SetParent(parent, false);
            return rt;
        }

        public static RectTransform MakeImage(string name, Transform parent, Color color, bool raycast)
        {
            var go = Rect(name, parent);
            go.gameObject.AddComponent<CanvasRenderer>();
            var img = go.gameObject.AddComponent<Image>();
            img.sprite = null;              // 空精灵 = 纯色方块，v0.1 不要圆角
            img.color = color;
            img.raycastTarget = raycast;
            return go;
        }

        public static Text MakeText(string name, Transform parent, string text, float size,
                                    Color color, TextAnchor align, Font font, bool wrap = true)
        {
            var go = Rect(name, parent);
            go.gameObject.AddComponent<CanvasRenderer>();
            var t = go.gameObject.AddComponent<Text>();
            t.text = text ?? "";
            t.fontSize = Mathf.RoundToInt(size);
            t.font = font;
            t.color = color;
            t.alignment = align;
            t.raycastTarget = false;
            t.horizontalOverflow = wrap ? HorizontalWrapMode.Wrap : HorizontalWrapMode.Overflow;
            t.verticalOverflow = VerticalWrapMode.Overflow;
            t.supportRichText = false;      // 大脑给的文案里可能有 < >，别当标签吞掉
            return t;
        }

        /// <summary>造一个按钮。`emphasis` 是主次档：
        /// -1 纯平（背板、遮罩这类"不是给人按的东西"用，别给它描边）；
        /// 0 次要动作（底压成半透明，只留描边和字）；1 常规；2 一屏唯一的主按钮（字大一档、下沿厚一档）。
        /// 层次感不是加分项：这个包没有圆角精灵，靠"底色差一档 + 描边 + 下沿厚度"三件事
        /// 才能把可点的方块从同色底板里拎出来。</summary>
        public static Button MakeButton(string name, Transform parent, Color bg, Color fg,
                                        string label, Font font, Action onClick, Action<string> log,
                                        int emphasis = 1)
        {
            var fill = emphasis == 0 ? new Color(bg.r, bg.g, bg.b, 0.34f) : bg;
            var go = MakeImage(name, parent, fill, true);
            var btn = go.gameObject.AddComponent<Button>();
            btn.targetGraphic = go.GetComponent<Image>();
            var t = MakeText("L", go, label, emphasis >= 2 ? 16f : 15f, fg, TextAnchor.MiddleCenter, font, false);
            Stretch(t.GetComponent<RectTransform>(), 7f, 7f, 0f, 0f);
            if (emphasis >= 0)
            {
                Edge(name, go, Shade(bg, emphasis == 0 ? -0.34f : -0.18f), 1.5f);
                if (emphasis > 0) Hem(name, go, Shade(bg, -0.28f), emphasis >= 2 ? 3f : 2f, 1.5f);
                Hover(btn, log);
            }
            Click(btn, onClick, log);
            return btn;
        }

        public static void Click(Button btn, Action onClick, Action<string> log)
        {
            if (btn == null || onClick == null) return;
            btn.onClick.RemoveAllListeners();
            System.Action wrapped = delegate
            {
                try { onClick(); }
                catch (Exception e) { if (log != null) log("[ui] 按钮出错：" + e.Message); }
            };
            // Unhollower 生成的 UnityAction 不是 C# 意义上的 delegate，只给了 op_Implicit：
            // 直接写 lambda 会 CS1660，必须 Action → 隐式转换 → AddListener 三步。
            UnityAction ua = wrapped;
            btn.onClick.AddListener(ua);
        }

        /// <summary>带一个字符串参数的监听（InputField 的 onEndEdit / onValueChanged）。</summary>
        public static void Bind(UnityEvent<string> evt, Action<string> handler, Action<string> log)
        {
            if (evt == null || handler == null) return;
            evt.RemoveAllListeners();
            System.Action<string> wrapped = delegate(string s)
            {
                try { handler(s); }
                catch (Exception e) { if (log != null) log("[ui] 回调出错：" + e.Message); }
            };
            UnityAction<string> ua = wrapped;
            evt.AddListener(ua);
        }

        /// <summary>带一个浮点参数的监听（Slider 的 onValueChanged）。</summary>
        public static void BindF(UnityEvent<float> evt, Action<float> handler, Action<string> log)
        {
            if (evt == null || handler == null) return;
            evt.RemoveAllListeners();
            System.Action<float> wrapped = delegate(float v)
            {
                try { handler(v); }
                catch (Exception e) { if (log != null) log("[ui] 滑条出错：" + e.Message); }
            };
            UnityAction<float> ua = wrapped;
            evt.AddListener(ua);
        }

        /// <summary>底色决定字色：浅色框配深字、深色框配浅字。
        /// 写死近黑在白色输入框里是对的，换到暗色主题就成了实机那句「看不到提示词的具体内容」。
        /// 阈值取 0.50 不是 0.55：青竹的气泡白 (0.97,0.99,0.97) 算出 grayscale=0.547，
        /// 12-13 实机那版掉进"深底"分支配了近白字——目录框"看不到字"的成因之一。</summary>
        public static Color InkOn(Color bg)
        {
            return bg.grayscale > 0.50f ? new Color(0.10f, 0.10f, 0.10f, 1f)
                                        : new Color(0.93f, 0.94f, 0.96f, 1f);
        }

        /// <summary>占位文字：比正文字淡一档，但和底色至少还差一档 —— 淡到看不见等于没提示。阈值同 InkOn（见上）。</summary>
        public static Color InkDimOn(Color bg)
        {
            return bg.grayscale > 0.50f ? new Color(0.42f, 0.42f, 0.42f, 1f)
                                        : new Color(0.66f, 0.68f, 0.70f, 1f);
        }

        /// <summary>一个能打字的地方。文本以 InputField 自身为准（回调只是镜像），
        /// 否则会出现"框里有字却读不到"。位置由调用方 BoxAt 定。
        ///
        /// 长文（提示词正文）绝不走"给 InputField 套 ScrollRect 再量 label 高度"那条路：
        /// label 由组件自己接管，赋值 field.text 后量到的还是占位那几个字——真机留下的铁证是
        ///「内容高 40·字数 14」，而正文有 7719 字。阅读态改用普通 Text + MakeScroll + FitReadText，
        /// 编辑器只管打字；要裁剪由调用方在 field 所在节点上按需加 RectMask2D。</summary>
        public static InputField MakeInput(string name, Transform parent, string placeholder,
                                           Color bg, Font font, Action<string> onChange, Action<string> log,
                                           float size = 15f, int limit = 400, bool multiline = false)
        {
            var go = MakeImage(name, parent, bg, true);
            var field = go.gameObject.AddComponent<InputField>();
            // 这个版本的 InputField 没有 font/fontSize/onSubmit（字体归 textComponent，
            // 提交归 onEndEdit）—— 成员表是用 Mono.Cecil 对着 UnityEngine.UI.dll 读的。
            field.characterLimit = limit;
            field.lineType = multiline ? InputField.LineType.MultiLineNewline : InputField.LineType.SingleLine;
            field.textComponent = MakeText("Text", go, "", size, InkOn(bg),
                                          multiline ? TextAnchor.UpperLeft : TextAnchor.MiddleLeft, font, multiline);
            Stretch(field.textComponent.GetComponent<RectTransform>(), 8f, 8f, multiline ? 6f : 0f, 0f);
            field.placeholder = MakeText("Placeholder", go, placeholder ?? "", size,
                                         InkDimOn(bg), multiline ? TextAnchor.UpperLeft : TextAnchor.MiddleLeft,
                                         font, false);
            Stretch(field.placeholder.GetComponent<RectTransform>(), 8f, 8f, multiline ? 6f : 0f, 0f);
            if (onChange != null) Bind(field.onValueChanged, onChange, log);
            // 白框放在白面板上是"看不见边界"的那类错：描一圈比底色差两档的边，
            // 玩家才知道这里能打字（实机原话「和背景混合，分辨不出来」）。
            Edge(name, go, Shade(bg, -0.26f), 1.5f);
            return field;
        }

        /// <summary>阅读框（普通 Text，放进 MakeScroll 的 content）排一次版：按**给定宽度**量出全文
        /// 该占的高度，当场写死，写完立刻能滚、能归位，不欠布局帧。
        ///
        /// 为什么不读 text.preferredHeight：它内部用的是 rect.width，而新建那一帧 rect.width 还是 0，
        /// 量出来只有一行——旧版 InputField 那轮"内容高 40·字数 14"就是这么来的。这里显式把目标
        /// 宽度喂给 TextGenerator（聊天气泡那条已在真机证明能画长文的路），不依赖任何组件先跑起来。
        /// 为什么不返回去改 InputField：它的 label 由组件管，我们写进去的内容随时会被它按占位重置。
        /// `announce` 那行日志是给真机看的：宽度、行数、高度、字数一次说清，能一眼判出"量错对象"回归。</summary>
        public static float FitReadText(Text t, float width, bool announce, Action<string> log)
        {
            if (t == null) return 0f;
            var rt = t.rectTransform;
            t.horizontalOverflow = HorizontalWrapMode.Wrap;
            // 量高那一下要 Overflow：Truncate 会让生成器只按当前 rect 高算，量不到全文。
            // 量完**必须切回 Truncate**：Overflow 的文字无视 rect 高度往外画，会压住下面的按钮
            // （真机返修原话「文字和框错位」）。切回来后高度恰好装下全文，滚动交给 ScrollRect。
            t.verticalOverflow = VerticalWrapMode.Overflow;
            float h;
            int lines = 0;
            try
            {
                // 显式给宽度（0 高度 = 让生成器按宽度自己折行），绕开这一帧还没定下来的 rect.width。
                var settings = t.GetGenerationSettings(new Vector2(width, 0f));
                h = t.cachedTextGeneratorForLayout.GetPreferredHeight(t.text ?? "", settings);
                lines = t.cachedTextGeneratorForLayout.lineCount;
            }
            catch (Exception e)
            {
                // 桩里万一没导出 GetGenerationSettings：退回 preferredHeight，但先给 rect 一个确定宽度。
                if (log != null) log("[prompt] 阅读框排版：生成器不可用，退回 preferredHeight（" + e.Message + "）");
                rt.sizeDelta = new Vector2(width, rt.sizeDelta.y);
                h = t.preferredHeight;
            }
            h = Mathf.Max(40f, h + 6f);
            rt.sizeDelta = new Vector2(width, h);
            t.verticalOverflow = VerticalWrapMode.Truncate;
            if (announce && log != null)
                log("[prompt] 阅读框排版：宽 " + width.ToString("0") + " 内容高 " + h.ToString("0")
                    + "（生成行数 " + lines + "·字数 " + (t.text ?? "").Length + "）");
            return h;
        }

        /// <summary>一块能滚的区域，返回视口容器（往里 BoxAt 摆行，超出就能拖）。
        /// 三处各写一遍 ScrollRect 的四件套是白屏级坑，固化在这儿。</summary>
        public static RectTransform MakeScroll(string name, Transform parent, Color bg,
                                               float x, float y, float w, float h,
                                               out RectTransform content)
        {
            var box = MakeImage(name, parent, bg, true);
            BoxAt(box, x, y, w, h);
            var scrollGo = Rect("Scroll", box);
            Stretch(scrollGo, 3f, 3f, 3f, 3f);
            // ScrollRect 挂在这块空 RectTransform 上，而它没有可命中的图形：指针落在行与行的空缝里时
            // 命中的是父节点 box，滚轮/拖拽事件只往上冒泡、不会下到 ScrollRect ——
            // 表现就是"在字上滚能动，在缝里滚没反应，拖也拖不动"。补一块全透明的命中板。
            scrollGo.gameObject.AddComponent<CanvasRenderer>();
            var catcher = scrollGo.gameObject.AddComponent<Image>();
            catcher.sprite = null;
            catcher.color = new Color(0f, 0f, 0f, 0f);
            catcher.raycastTarget = true;
            var scroll = scrollGo.gameObject.AddComponent<ScrollRect>();
            scroll.horizontal = false;
            scroll.vertical = true;
            scroll.movementType = ScrollRect.MovementType.Clamped;
            scroll.scrollSensitivity = 24f;

            var viewport = Rect("Viewport", scrollGo);
            Stretch(viewport, 0f, 0f, 0f, 0f);
            viewport.gameObject.AddComponent<CanvasRenderer>();
            viewport.gameObject.AddComponent<RectMask2D>();

            var c = Rect("Content", viewport);
            c.anchorMin = new Vector2(0f, 1f);
            c.anchorMax = new Vector2(1f, 1f);
            c.pivot = new Vector2(0.5f, 1f);
            c.anchoredPosition = Vector2.zero;
            // viewport 必须显式赋值。留 null 时 ScrollRect 只是退化成拿自己当视口（看着没事），
            // 但凡是读 `scroll.viewport` 的判据都会走进 null 分支 —— 12-13 那次"往上翻被拽回底部"
            // 就是这么来的：贴底保护逻辑第一句就是 viewport == null。
            scroll.viewport = viewport;
            scroll.content = c;
            content = c;
            Edge(name, box, Shade(bg, -0.24f), 1.5f);      // 和它所在的底板差两档，否则"一整片分不清边界"
            Bar(name, viewport, scroll, new Color(0f, 0f, 0f, 0.05f), new Color(Shade(bg, -0.45f).r,
                  Shade(bg, -0.45f).g, Shade(bg, -0.45f).b, 0.62f));
            return box;
        }

        /// <summary>同色系里提亮/压暗一档。层次感的最小单位：前景和背景至少差一档，
        /// 用混色而不是乘系数 —— 浅色底乘 1.05 会直接烧成白。</summary>
        public static Color Shade(Color c, float delta)
        {
            Color to = delta >= 0f ? Color.white : Color.black;
            return Color.Lerp(c, to, Mathf.Clamp(Mathf.Abs(delta), 0f, 1f));
        }

        /// <summary>沿节点四边描一圈线（四条贴边的子节点，不是 Outline 组件 ——
        /// 那个包里的 Outline 是布局组件，会把框里的文字一起推歪）。
        /// 子节点画在父节点之上，所以线只占边上一圈，本体颜色照样露着。</summary>
        public static void Edge(string name, RectTransform target, Color color, float line)
        {
            if (target == null || line <= 0f) return;
            var top = MakeImage(name + "EdgeT", target, color, false);
            top.anchorMin = new Vector2(0f, 1f); top.anchorMax = new Vector2(1f, 1f);
            top.pivot = new Vector2(0.5f, 1f);
            top.offsetMin = new Vector2(0f, -line); top.offsetMax = Vector2.zero;

            var bot = MakeImage(name + "EdgeB", target, color, false);
            bot.anchorMin = new Vector2(0f, 0f); bot.anchorMax = new Vector2(1f, 0f);
            bot.pivot = new Vector2(0.5f, 0f);
            bot.offsetMin = Vector2.zero; bot.offsetMax = new Vector2(0f, line);

            var lft = MakeImage(name + "EdgeL", target, color, false);
            lft.anchorMin = new Vector2(0f, 0f); lft.anchorMax = new Vector2(0f, 1f);
            lft.pivot = new Vector2(0f, 0.5f);
            lft.offsetMin = Vector2.zero; lft.offsetMax = new Vector2(line, 0f);

            var rgt = MakeImage(name + "EdgeR", target, color, false);
            rgt.anchorMin = new Vector2(1f, 0f); rgt.anchorMax = new Vector2(1f, 1f);
            rgt.pivot = new Vector2(1f, 0.5f);
            rgt.offsetMin = new Vector2(-line, 0f); rgt.offsetMax = Vector2.zero;
        }

        /// <summary>下沿挂一条深色"厚度"（凸在框外两三个像素）—— 没有圆角精灵，
        /// 靠这条边加描边才能让人一眼看出这是个能按的东西，而不是一块同色底板。</summary>
        public static void Hem(string name, RectTransform target, Color color, float drop, float inset)
        {
            if (target == null || drop <= 0f) return;
            var hem = MakeImage(name + "Hem", target, color, false);
            hem.anchorMin = new Vector2(0f, 0f); hem.anchorMax = new Vector2(1f, 0f);
            hem.pivot = new Vector2(0.5f, 0f);
            hem.offsetMin = new Vector2(inset, -drop);
            hem.offsetMax = new Vector2(-inset, 0f);
        }

        /// <summary>左侧一条重音色竖条 = 列表里"当前这一位"的记号。
        /// 为什么不用整行变色：整行变色要对比到刺眼才看得出来，那样就没法再腾出悬停这一档；
        /// 3 像素的竖条在 58 高的行上最省事也最准。</summary>
        public static void Accent(string name, RectTransform target, Color color, float w)
        {
            if (target == null) return;
            var bar = MakeImage(name + "Accent", target, color, false);
            bar.anchorMin = new Vector2(0f, 0f); bar.anchorMax = new Vector2(0f, 1f);
            bar.pivot = new Vector2(0f, 0.5f);
            bar.offsetMin = new Vector2(0f, 3f); bar.offsetMax = new Vector2(w, -3f);
        }

        /// <summary>悬停/按下是"这个能不能点"的第二语言。ColorBlock 是结构体，
        /// IL2CPP 包装下能不能整体写回只有实机知道 —— 整段 try：挂不上只是少了反馈，
        /// 不能把按钮本身带走。色调的是 targetGraphic 的乘数，所以一律围绕白色做。</summary>
        public static void Hover(Button btn, Action<string> log)
        {
            if (btn == null) return;
            try
            {
                var cb = btn.colors;
                cb.normalColor = Color.white;
                cb.highlightedColor = Shade(Color.white, 0.06f);
                cb.pressedColor = Shade(Color.white, -0.20f);
                cb.selectedColor = Color.white;
                cb.disabledColor = new Color(1f, 1f, 1f, 0.4f);
                cb.fadeDuration = 0.08f;
                btn.colors = cb;
            }
            catch (Exception e) { if (log != null) log("[ui] 按钮悬停态挂不上（不影响点击）：" + e.Message); }
        }

        /// <summary>细滚动条，贴视口右边 6 像素。为什么要：会话流和提示词左列都可能超出一屏，
        /// 而"看不看得到能滚"决定玩家会不会以为内容只有这些。</summary>
        public static void Bar(string name, RectTransform viewport, ScrollRect scroll, Color track, Color knob)
        {
            if (scroll == null || viewport == null) return;
            var rail = MakeImage(name + "Bar", viewport, track, false);
            rail.anchorMin = new Vector2(1f, 0f); rail.anchorMax = new Vector2(1f, 1f);
            rail.pivot = new Vector2(1f, 0.5f);
            rail.offsetMin = new Vector2(-7f, 2f); rail.offsetMax = new Vector2(-1f, -2f);

            var knobGo = MakeImage(name + "Knob", rail, knob, false);
            knobGo.anchorMin = Vector2.zero; knobGo.anchorMax = Vector2.one;
            knobGo.offsetMin = Vector2.zero; knobGo.offsetMax = Vector2.zero;

            var sb = rail.gameObject.AddComponent<Scrollbar>();
            sb.targetGraphic = knobGo.GetComponent<Image>();
            sb.direction = Scrollbar.Direction.BottomToTop;
            sb.size = 0.28f;
            scroll.verticalScrollbar = sb;
            scroll.verticalScrollbarVisibility = ScrollRect.ScrollbarVisibility.AutoHide;
        }

        /// <summary>四边贴住父节点（left/right/top/bottom 为内缩像素）。</summary>
        public static void Stretch(RectTransform rt, float left, float right, float top, float bottom)
        {
            rt.anchorMin = Vector2.zero;
            rt.anchorMax = Vector2.one;
            rt.offsetMin = new Vector2(left, bottom);
            rt.offsetMax = new Vector2(-right, -top);
        }

        /// <summary>左上角定位的绝对盒子（UI 里 y 向下为正，这里传进来的是"距顶"）。</summary>
        public static void BoxAt(RectTransform rt, float x, float y, float w, float h)
        {
            rt.anchorMin = new Vector2(0f, 1f);
            rt.anchorMax = new Vector2(0f, 1f);
            rt.pivot = new Vector2(0f, 1f);
            rt.anchoredPosition = new Vector2(x, -y);
            rt.sizeDelta = new Vector2(w, h);
        }

        // 圆精灵缓存：悬浮球/未读红点共用一张，只生成一次。
        // 12-15 返修：真机"球已建、精灵可用、位置对"却整块不可见 —— 根因是程序化 Sprite.Create
        // 生成的纹理在 IL2CPP 下渲染成空白，却把能显示的纯色 Image 覆盖掉了。改三级来源：
        //   ① Unity 内置白圆（引擎资源，不经运行时纹理上传，真机最稳）；
        //   ② 程序化圆（仅作次选）；③ null（调用方有纯色兜底层，功能不丢）。
        // CircleSpriteSource 打进日志，下次真机一眼看出用的是哪一级，不再靠猜。
        private static Sprite _circleSprite;
        public static string CircleSpriteSource = "none";
        /// <summary>优先 Unity 内置白圆，其次程序化生成；返回 null 由调用方降级成方块。</summary>
        public static Sprite CircleSprite()
        {
            if (_circleSprite != null) return _circleSprite;
            // ① Unity 内置圆形精灵（UGUI 的 Toggle Knob，实心白圆）——不依赖运行时纹理，IL2CPP 可靠。
            try
            {
                var builtin = Resources.GetBuiltinResource<Sprite>("UI/Skin/Knob.psd");
                if (builtin != null)
                {
                    _circleSprite = builtin;
                    CircleSpriteSource = "builtin";
                    return _circleSprite;
                }
            }
            catch { }
            // ② 程序化圆：真机可能渲染空白，只作次选；调用方 BuildBall 有不透明兜底层兜着。
            try
            {
                const int S = 64;
                var tex = new Texture2D(S, S, TextureFormat.RGBA32, false);
                var px = new Color32[S * S];
                float r = S * 0.5f;
                for (int y = 0; y < S; y++)
                {
                    float dy = y + 0.5f - r;
                    for (int x = 0; x < S; x++)
                    {
                        float dx = x + 0.5f - r;
                        float edge = Mathf.Clamp01(r - Mathf.Sqrt(dx * dx + dy * dy) + 0.5f);
                        px[y * S + x] = new Color32(255, 255, 255, (byte)(edge * 255f));
                    }
                }
                tex.SetPixels32(px);
                tex.Apply(false, false);
                _circleSprite = Sprite.Create(tex, new Rect(0f, 0f, S, S),
                                              new Vector2(0.5f, 0.5f), 100f);
                CircleSpriteSource = "procedural";
                return _circleSprite;
            }
            catch { CircleSpriteSource = "none"; return null; }
        }
    }
}
