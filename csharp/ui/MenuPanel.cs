// 左下角「☰」菜单 + 设置页（配色 / 唤出按键）。
//
// 为什么要有它：`hotkey` 和配色原来只能手改游戏目录里的 config.json，而键名要写成 Unity 的
// 枚举名（数字 6 叫 `Alpha6`）—— 那不叫可配置。设置页把"按一个键"翻译成"改一个键"。
//
// 三条纪律（都写在 docs/journal/2026-12-12-菜单与设置/README.md）：
//   ① 浮层是面板的孩子、关掉就 Destroy，不塞进游戏的 UIMgr —— 我们只借它一扇 Mask 挡世界输入；
//   ② 写配置走 Config.Patch 的读-改-写，整份覆盖会把 host/port 抹掉；
//   ③ 捕获态拒绝 ESC（那是收面板的键），也不给"和当前挡键窗口打架"的机会。
using System;
using System.Collections.Generic;
using UnityEngine;
using UnityEngine.UI;

namespace AIWord
{
    public sealed partial class MenuPanel
    {
        private const float MenuW = 168f, RowH = 34f, Pad = 8f;
        // 12-16 加了一行「悬浮球样式」（四选一），卡片从 560 抬到 600——展开态 600+52=652
        // 仍小于 PanelH=660，整张卡片留在面板内。
        private const float SetW = 700f, SetH = 600f;
        // 界面一次画得动的字数。UGUI 的 Text 一个字符约 4 个顶点，超过约 16000 字就撞上
        // 65532 顶点的网格上限 —— 那时整段**一个字都不显示**，玩家却以为还在。
        // 这只限制"画多少"，不限制"存多少"：存多少由大脑按档扩容，超出的部分让他改文件。
        // 这个数必须**大于内置的基础世界观（7719 字）**：一旦出厂默认就落到只读预览，
        // 「可改可重置」就变成"只能去改文件"，而玩家第一次打开这段时文件还不存在。
        private const int ShowMax = 12000;   // ≈48k 顶点，离 65532 还有余量
        // 提示词框必须传 limit=0：Unity 的 characterLimit 一旦是非 0，超出的尾巴是**静默剪掉**的
        // —— 不报错、不提示，回执还显示"保存成功"。真机上 8000 的上限就把一整份世界观设定
        // 断在表格半行。字数档位改由大脑管（store.allowance_for：8000 起步、按倍扩、硬顶 262144），
        // 下面这两个常数只是把同一套规则在界面上复述出来，让状态行能说"还剩多少"。
        private const int BaseCap = 8000, HardTop = 262144;

        private static int Allowance(int n)
        {
            int a = BaseCap;
            while (a < n && a < HardTop) a *= 2;
            return a;
        }

        private readonly Config _cfg;
        private readonly Action<string> _log;
        private readonly Action _restyle;
        private readonly Action<KeyCode> _applyHotkey;
        private readonly Func<string, bool> _send;
        private readonly Func<string> _npc;

        private Font _font;
        private RectTransform _panel;
        private float _panelW, _panelH;

        private RectTransform _menu;
        private RectTransform _settings;
        private RectTransform _prompts;
        private Button _scrim;
        private RectTransform _shadow;

        /// <summary>开一层浮层：压暗背板 → 一层影子 → 卡片。
        ///
        /// 为什么三件都要：卡片底是 `t.Surface`（浅主题下接近白），背后那条流也是同一个底 ——
        /// 不给对比，玩家看到的是"设置和聊天连成一片"（原话「没有层次感」）。
        /// 卡片**不能**用 `t.Theirs`：那是气泡色，调色盘一改，选个深色预设就等于把整个界面刷黑。
        /// 背板同时是"点别处退这一层"的命中区，正是状态机里那条 `点别处/ESC ──► 菜单收起`。
        /// </summary>
        private RectTransform Card(string name, float x, float y, float w, float h, float dim, Action onClose)
        {
            var t = ThemeOf();
            // 一层浮层配一层背板。这里不先收旧的就再叠一张，_scrim 字段被覆盖后
            // 旧那张再也拿不到引用（真机栽过：扫描刷新 5 次 → 5 层 0.34 黑叠成近乎全黑）。
            DropCard();
            _scrim = UiKit.MakeButton("Scrim", _panel, new Color(0f, 0f, 0f, dim), t.Ink, "", _font,
                                      onClose, _log, -1);   // 背板不是控件，别给它描边
            UiKit.BoxAt(_scrim.GetComponent<RectTransform>(), 0f, 0f, _panelW, _panelH);
            _shadow = UiKit.MakeImage("Shadow", _panel, new Color(0f, 0f, 0f, 0.22f), false);
            UiKit.BoxAt(_shadow, x + 5f, y + 7f, w, h);
            var card = UiKit.MakeImage(name, _panel, t.Surface, true);
            UiKit.BoxAt(card, x, y, w, h);
            UiKit.Edge(name, card, UiKit.Shade(t.Surface, -0.34f), 2f);
            // 淡入而不是瞬间贴上：新开的一层要"落下来"，眼睛才知道刚才是谁盖上了谁。
            // CanvasGroup 挂不上（这个包没导出就算了）只影响手感，不影响能用。
            _cardCg = null;
            try { _cardCg = card.gameObject.AddComponent<CanvasGroup>(); _cardCg.alpha = 0f; }
            catch (Exception e) { _log("[ui] 浮层淡入挂不上：" + e.Message); }
            _cardT = 0f;
            return card;
        }

        private CanvasGroup _cardCg;
        private float _cardT;

        /// <summary>每帧推进浮层淡入（约 90ms）。做成"到 1 就撒手"，不做淡出 ——
        /// 关闭是销毁节点，留一帧淡出只会让玩家觉得点了没反应。</summary>
        private void FadeStep()
        {
            if (_cardCg == null || _cardT >= 1f) return;
            _cardT = Mathf.Min(1f, _cardT + Time.deltaTime / 0.09f);
            _cardCg.alpha = _cardT;
        }

        /// <summary>控件底下的 2px 描边：深色主题里"浅灰框配白底"根本分不出来，描边才是唯一稳的分界。</summary>
        private void Well(RectTransform owner, float x, float y, float w, float h)
        {
            var f = UiKit.MakeImage("Well", owner, ThemeOf().InkDim, false);
            UiKit.BoxAt(f, x - 2f, y - 2f, w + 4f, h + 4f);
        }

        private void DropCard()
        {
            if (_scrim != null) UnityEngine.Object.Destroy(_scrim.gameObject);
            if (_shadow != null) UnityEngine.Object.Destroy(_shadow.gameObject);
            _scrim = null;
            _shadow = null;
            _cardCg = null;       // 淡入进度跟着卡片一起作废，不然下一张卡会从半透明开始
            _cardT = 1f;
        }

        // 换键捕获态：点「更换按键」之后，下一次按下的任意键就是新键。
        private bool _capturing;
        private Button _capBtn;
        private Text _capText;
        private int _capFrames;

        // 提示词页：清单由大脑下发（boot 一次、每次打开再刷一次），这里只是编辑器。
        private readonly List<PromptRow> _rows = new List<PromptRow>();
        private readonly Dictionary<string, string> _groups = new Dictionary<string, string>();
        private string _sel = "";
        // 两态（定稿见 docs/journal/2026-12-13-提示词正文两态）：
        // 阅读态是普通 Text（能当场量准全文高度），编辑态才是 InputField（只管打字）。
        private Text _readText;
        private RectTransform _readContent;
        private RectTransform _readBox;
        private InputField _edit;
        private Button _editBtn, _saveBtn, _resetBtn, _editCancelBtn;
        private bool _editing;
        // 编辑态滚轮：InputField 在这份桩里没有 OnScroll，方向键能滚靠的是 caret 跟随。
        // 把滚轮翻译成 caret 上下移行；_wheelActive 做边沿触发，免得滚一格连移几十行。
        private bool _wheelActive;
        private const int WheelLines = 3;
        private bool _trimmed;
        private int _allow;   // 这段当前占着的字数档（来自大脑，缺了本地推算）
        private Text _hintText;
        private Text _statText;
        private RectTransform _listContent;
        // 阅读框的可用文字宽：内容框 444 - MakeScroll 内缩 6 - 两侧各 3 - 滚动条 7 ≈ 425。
        private const float ReadW = 425f;

        /// <summary>一行提示词。形状对齐 `protocol.prompts()` 的 items。</summary>
        private sealed class PromptRow
        {
            public string key = "", group = "", label = "", hint = "", text = "", def = "";
            public string file = "";   // 段太大时让玩家去文件里改
            public int allowance;      // 大脑给这段定的字数档（快满会自动扩）
            public bool edited;
        }

        public bool HasOverlay
        {
            get { return _menu != null || _settings != null || _prompts != null; }
        }

        public MenuPanel(Config cfg, Action<string> log, Action restyle, Action<KeyCode> applyHotkey,
                         Func<string, bool> send = null, Func<string> npc = null)
        {
            _cfg = cfg;
            _log = log;
            _restyle = restyle;
            _applyHotkey = applyHotkey;
            _send = send;
            _npc = npc;
        }

        /// <summary>面板每次整块重造都要重新挂一遍（颜色是建节点时刷进去的）。</summary>
        public void Attach(RectTransform panel, Font font, float panelW, float panelH)
        {
            _panel = panel;
            _font = font;
            _panelW = panelW;
            _panelH = panelH;
            _menu = null;
            _settings = null;
            // 旧画布整块没了，这些引用跟着作废 —— 不调 Destroy（对已销毁对象再交一次是空操作，
            // 但把"节点归画布管"这件事写明白，免得以后有人以为这里漏了清理）。
            _prompts = null;
            _scrim = null;
            _shadow = null;
            _cardCg = null;
            _cardT = 1f;
            _readText = null;
            _readContent = null;
            _readBox = null;
            _edit = null;
            _editBtn = null;
            _saveBtn = null;
            _resetBtn = null;
            _editCancelBtn = null;
            _editing = false;
            _hintText = null;
            _statText = null;
            _listContent = null;
            _capturing = false;

            var btn = UiKit.MakeButton("Menu", panel, ThemeOf().Tool, ThemeOf().Ink, Icon(),
                                       font, ToggleMenu, _log);
            UiKit.BoxAt(btn.GetComponent<RectTransform>(), 14f, panelH - 42f, 52f, 32f);
            // 会话列现在铺满整列，「☰」是浮在它上面的 —— 排到最后才压得住，
            // 否则后面建的聊天区会盖住它，玩家点半天点不开菜单。
            btn.transform.SetAsLastSibling();
        }

        /// <summary>微信那个「☰」字形游戏字体不一定有，缺字比写"菜单"两个字难看得多。</summary>
        private string Icon()
        {
            try
            {
                if (_font != null && _font.HasCharacter('☰')) return "☰";
            }
            catch (Exception) { }
            return "菜单";
        }

        // ---- 一级菜单 ----

        public void ToggleMenu()
        {
            if (_menu != null) { CloseMenu(); return; }
            if (_settings != null || _prompts != null || _intel != null) return;
            // 三行：菜单高度必须跟着行数走，否则第三行会被裁在卡片外（旧项目踩过同一条）。
            _menu = Card("PopMenu", 14f, _panelH - 42f - (RowH * 3 + Pad * 2) - 6f,
                         MenuW, RowH * 3 + Pad * 2, 0.16f, CloseMenu);
            Row("设置", 0, OpenSettings);
            Row("提示词", 1, OpenPrompts);
            Row("模组情报", 2, ToggleIntel);
        }

        private void Row(string label, int i, Action onClick)
        {
            var t = ThemeOf();
            var b = UiKit.MakeButton("Item" + i, _menu, t.Row, t.Ink, label, _font, onClick, _log);
            UiKit.BoxAt(b.GetComponent<RectTransform>(), Pad, Pad + i * (RowH + 6f), MenuW - Pad * 2, RowH);
        }

        public void CloseMenu()
        {
            // 收菜单顺带收模组情报页：Painter 关面板那条链只调 CloseSettings/ClosePrompts/CloseMenu，
            // 挂在这里就不会漏一层（浮层泄漏 = 下次打开面板看见一张盖着的空卡）。
            CloseIntel();
            if (_menu == null) return;
            UnityEngine.Object.Destroy(_menu.gameObject);
            _menu = null;
            if (_settings == null && _prompts == null) DropCard();
        }

        private void OpenPrompts()
        {
            CloseMenu();
            if (_prompts != null) return;
            var t = ThemeOf();
            _prompts = Card("Prompts", (_panelW - SetW) * 0.5f, (_panelH - SetH) * 0.5f,
                            SetW, SetH, 0.34f, ClosePrompts);
            Head(_prompts, "提示词", "分组与出厂默认都在大脑那边；改完点保存，下一句就生效", ClosePrompts);

            RectTransform content;
            Well(_prompts, 14f, 74f, 214f, SetH - 74f - 16f);
            UiKit.MakeScroll("List", _prompts, t.Row, 14f, 74f, 214f, SetH - 74f - 16f, out content);
            _listContent = content;

            _hintText = UiKit.MakeText("Hint", _prompts, "", 13f, t.InkDim, TextAnchor.UpperLeft, _font, true);
            UiKit.BoxAt(_hintText.GetComponent<RectTransform>(), 240f, 74f, SetW - 240f - 16f, 38f);

            // 阅读态（默认）：普通 Text 放进 MakeScroll 的 content。全文一次画出来，高度按给定宽
            // 当场量准（聊天气泡已在真机证明这条路能画长文）。正文由 InputField 的 label 来量是死路。
            Well(_prompts, 240f, 116f, SetW - 240f - 16f, 250f);
            _readBox = UiKit.MakeScroll("Read", _prompts, t.Surface, 240f, 116f,
                                        SetW - 240f - 16f, 250f, out _readContent);
            _readText = UiKit.MakeText("Body", _readContent, "", 14f, t.Ink, TextAnchor.UpperLeft, _font, true);
            // 必须固定宽度定位：拉伸锚点下 sizeDelta.x 是"相对父宽的偏移"，FitReadText 写进去的
            // 425 会变成 438+425≈863 —— 量高按 425、渲染按 863，折行对不上，文字就被挤出框外。
            // BoxAt 的锚点是 (0,1)-(0,1)，sizeDelta.x 才是货真价实的 425。
            UiKit.BoxAt(_readText.GetComponent<RectTransform>(), 4f, 4f, ReadW, 40f);

            // 编辑态：同一块矩形下的 InputField。只挂 RectMask2D 防止画到框外压住按钮；
            // 高度与滚动全交给 InputField 自己，不再套 ScrollRect、不自己写它的高度。
            _edit = UiKit.MakeInput("Edit", _prompts, "（空 = 这段不拼进提示词）", t.Surface, _font,
                                    delegate(string s) { Count(); }, _log, 14f, 0, true);
            UiKit.BoxAt(_edit.GetComponent<RectTransform>(), 240f, 116f, SetW - 240f - 16f, 250f);
            _edit.gameObject.AddComponent<RectMask2D>();

            // 两个按钮槽位，两态复用、靠 SetActive 互斥（见 SetMode）：
            // 槽位一 240×96：阅读态「改这段」/ 编辑态「保存」；槽位二 344×110：「恢复默认」/「取消」。
            _editBtn = UiKit.MakeButton("ToEdit", _prompts, t.Tool, t.Ink, "改这段", _font, EnterEdit, _log, 0);
            UiKit.BoxAt(_editBtn.GetComponent<RectTransform>(), 240f, 376f, 96f, 34f);
            _saveBtn = UiKit.MakeButton("Save", _prompts, t.Accent, t.Ink, "保存", _font, SavePrompt, _log, 2);
            UiKit.BoxAt(_saveBtn.GetComponent<RectTransform>(), 240f, 376f, 96f, 34f);
            _resetBtn = UiKit.MakeButton("Reset", _prompts, t.Tool, t.Ink, "恢复默认", _font, ResetPrompt, _log, 0);
            UiKit.BoxAt(_resetBtn.GetComponent<RectTransform>(), 344f, 376f, 110f, 34f);
            _editCancelBtn = UiKit.MakeButton("Cancel", _prompts, t.Tool, t.Ink, "取消", _font, CancelEdit, _log, 0);
            UiKit.BoxAt(_editCancelBtn.GetComponent<RectTransform>(), 344f, 376f, 110f, 34f);
            _statText = UiKit.MakeText("Stat", _prompts, "", 13f, t.InkDim, TextAnchor.MiddleLeft, _font, true);
            UiKit.BoxAt(_statText.GetComponent<RectTransform>(), 462f, 368f, SetW - 462f - 16f, 52f);

            SetMode(false);   // 默认进阅读态：两框同矩形，先定死显隐，别在 prompts 帧到来前叠着
            if (_rows.Count == 0) Stat("正在向大脑要提示词清单…");
            BuildPromptRows();
            RequestPrompts();
        }

        private void RequestPrompts()
        {
            if (_send == null) { Stat("界面没接上大脑的发送通道"); return; }
            string who = _npc != null ? (_npc() ?? "") : "";
            if (!_send(Protocol.PromptList(who)))
            {
                Stat("大脑没连上，清单没要到（提示词仍按出厂默认生效）");
                _log("[ui] prompt_list 没发出去：大脑未连接");
            }
        }

        /// <summary>大脑下发的提示词清单帧。boot 先来一次，之后每次打开/保存/恢复都刷。</summary>
        public void TakePrompts(Frame f)
        {
            var arr = f.Data != null && f.Data.ContainsKey("items") ? Json.AsArray(f.Data["items"]) : null;
            if (arr == null) { _log("[ui] prompts 帧没带 items 数组"); return; }
            var gs = f.Data != null && f.Data.ContainsKey("groups") ? Json.AsArray(f.Data["groups"]) : null;
            _groups.Clear();
            if (gs != null)
                foreach (var o in gs)
                {
                    var g = Json.AsArray(o);
                    if (g == null || g.Count < 2) continue;
                    _groups[(g[0] as string) ?? ""] = (g[1] as string) ?? "";
                }
            _rows.Clear();
            foreach (var o in arr)
            {
                var d = Json.AsObject(o);
                if (d == null) continue;
                var r = new PromptRow();
                r.key = Json.Str(d, "key", "");
                r.group = Json.Str(d, "group", "");
                r.label = Json.Str(d, "label", "");
                r.hint = Json.Str(d, "hint", "");
                r.text = Json.Str(d, "text", "");
                r.def = Json.Str(d, "default", "");
                r.file = Json.Str(d, "file", "");
                // 大脑没给档位（旧 braind）就按同一规则本地推算，别拿 0 当上限。
                int a = Json.Int(d, "allowance", 0);
                r.allowance = a > 0 ? a : Allowance(r.text.Length);
                r.edited = Json.Flag(d, "edited", false);
                if (r.key.Length > 0) _rows.Add(r);
            }
            if (_rows.Count == 0) { _log("[ui] prompts 帧的清单是空的"); return; }

            bool keep = false;
            foreach (var r in _rows) if (r.key == _sel) { keep = true; break; }
            if (!keep) _sel = _rows[0].key;
            _log("[ui] 提示词清单收到：" + _rows.Count + " 条");
            if (_prompts == null) return;   // 关着页面时只存数据，别去碰已销毁的节点
            BuildPromptRows();
            LoadEditor();
        }

        private void BuildPromptRows()
        {
            if (_listContent == null) return;
            Clear(_listContent);
            var t = ThemeOf();
            float y = 6f, w = 202f;
            string lastGroup = null;
            foreach (var r in _rows)
            {
                if (r.group != lastGroup)
                {
                    lastGroup = r.group;
                    string gl;
                    var gt = UiKit.MakeText("G" + r.group, _listContent,
                                           _groups.TryGetValue(r.group, out gl) ? gl : r.group,
                                           13f, t.InkDim, TextAnchor.MiddleLeft, _font, false);
                    UiKit.BoxAt(gt.GetComponent<RectTransform>(), 6f, y, w, 22f);
                    y += 26f;
                }
                string label = r.label + (r.edited ? " ●" : "");
                var pick = r.key;
                bool sel = r.key == _sel;
                // 选中靠"左边一条绿竖条 + 抬到卡片白"来表达，而不是整块刷绿：
                // 整块绿会和右下角那个真正的「保存」主按钮抢主次。
                var b = UiKit.MakeButton("P" + r.key, _listContent, sel ? t.Surface : UiKit.Shade(t.Surface, -0.10f),
                                         t.Ink, label, _font, delegate { SelectPrompt(pick); }, _log, sel ? 1 : 0);
                UiKit.BoxAt(b.GetComponent<RectTransform>(), 4f, y, w, 30f);
                if (sel) UiKit.Accent("Sel", b.GetComponent<RectTransform>(), t.Accent, 3f);
                y += 34f;
            }
            _listContent.sizeDelta = new Vector2(0f, y + 6f);
        }

        private void SelectPrompt(string key)
        {
            if (key == _sel) return;
            _sel = key;
            BuildPromptRows();
            LoadEditor();
        }

        private void LoadEditor()
        {
            var r = Row();
            string body = r != null ? (r.text ?? "") : "";
            _allow = r != null ? r.allowance : Allowance(body.Length);
            _trimmed = body.Length > ShowMax;
            string shown = _trimmed ? body.Substring(0, ShowMax) : body;

            // 阅读态：普通 Text 一次写入全文，按给定宽当场量高度。量的是我们自己的 Text，
            // 不再是 InputField 那块随时被组件重置回占位的 label —— 这是本轮修掉的根因。
            if (_readText != null)
            {
                _readText.text = shown;
                float h = UiKit.FitReadText(_readText, ReadW, true, _log);
                _readContent.sizeDelta = new Vector2(0f, h);
                ToTop();
            }
            // 编辑态的 InputField 也同步填好；进编辑态时直接接着改，不用再取一次。
            // 只读而不是截断可编辑：截断后的框里保存 = 把尾巴真删掉，那是数据丢失。
            if (_edit != null)
            {
                _edit.interactable = !_trimmed;
                _edit.text = shown;
            }
            SetMode(false);   // 换段 / 收到 prompts 帧 → 回阅读态

            if (_hintText != null && r != null)
                _hintText.text = r.hint + (r.edited ? "（已改过）" : "（出厂默认）");
            if (_trimmed)
                Stat("共 " + body.Length + " 字，界面只画前 " + ShowMax + " 字。要改全文就编辑这个文件，"
                     + "存盘后下一句就生效：" + (r != null ? r.file : ""));
            else Count();
        }

        /// <summary>两态切换：只切正文区与两个按钮槽位的显隐，卡片和左列都不动。</summary>
        private void SetMode(bool editing)
        {
            _editing = editing;
            if (_readBox != null) _readBox.gameObject.SetActive(!editing);
            if (_edit != null) _edit.gameObject.SetActive(editing);
            if (_editBtn != null) _editBtn.gameObject.SetActive(!editing);
            if (_resetBtn != null) _resetBtn.gameObject.SetActive(!editing);
            if (_saveBtn != null) _saveBtn.gameObject.SetActive(editing);
            if (_editCancelBtn != null) _editCancelBtn.gameObject.SetActive(editing);
        }

        private void EnterEdit()
        {
            if (_trimmed)
            {
                // 超长段是只读预览（保存会丢尾巴），进编辑态也救不了：明确指去改文件。
                Stat("这段 " + Row().text.Length + " 字超出界面上限，请改文件：" + Row().file);
                return;
            }
            _wheelActive = false;   // 不带入阅读态残留的滚轮边沿状态
            SetMode(true);
            _log("[ui] 提示词进编辑态：" + _sel);
        }

        private void CancelEdit()
        {
            SetMode(false);
            LoadEditor();   // 丢弃没存的改动，从行里重新填回原文
            Stat("已取消，未改这段");
            _log("[ui] 提示词退出编辑态（取消）：" + _sel);
        }

        private PromptRow Row()
        {
            foreach (var r in _rows) if (r.key == _sel) return r;
            return null;
        }

        /// <summary>换一段就回到开头：留着上一段滚到一半的位置，玩家会以为这段就这么长。
        /// 阅读框的内容高度由 UiKit.FitReadText 当场算好，这里只归位，不等任何布局帧。</summary>
        private void ToTop()
        {
            if (_readBox == null) return;
            var sr = _readBox.GetComponentInChildren<ScrollRect>();
            if (sr == null) return;
            sr.verticalNormalizedPosition = 1f;
        }

        private void SavePrompt()
        {
            var r = Row();
            if (r == null) { Stat("先选左边一条"); return; }
            if (_send == null) { Stat("界面没接上大脑的发送通道"); return; }
            if (_trimmed)
            {
                // 这时候 _edit.text 是预览，存回去等于把后半段删了 —— 宁可拒。
                Stat("界面里只有前 " + ShowMax + " 字，这里保存会丢尾巴。改文件：" + r.file);
                _log("[ui] 提示词 " + r.key + " 超出界面绘制长度，本次不提交（改文件 " + r.file + "）");
                return;
            }
            string body = _edit != null ? (_edit.text ?? "") : "";
            if (!_send(Protocol.PromptSave(NpcOf(), r.key, body)))
            {
                Stat("大脑没连上，没存进去");
                _log("[ui] prompt_save 没发出去：" + r.key);
                return;
            }
            SetMode(false);   // 点保存 → 回阅读态；回执帧随后会带新正文刷新
            Stat("已送出，等大脑回执…");
            _log("[ui] 已送出提示词 " + r.key + "（" + body.Length + " 字）");
        }

        private void ResetPrompt()
        {
            var r = Row();
            if (r == null) { Stat("先选左边一条"); return; }
            if (!r.edited) { Stat("这条本来就是出厂默认"); return; }
            if (_send == null) { Stat("界面没接上大脑的发送通道"); return; }
            if (!_send(Protocol.PromptReset(NpcOf(), r.key)))
            {
                Stat("大脑没连上，没恢复成");
                return;
            }
            Stat("已送出恢复请求…");
        }

        private string NpcOf() { return _npc != null ? (_npc() ?? "") : ""; }

        private void Stat(string s)
        {
            if (_statText != null) _statText.text = s ?? "";
        }

        // 状态行的字数由这里说破。上限是**动态**的（8000 起步、快满按倍扩），所以界面上
        // 没有"贴不进去"这堵墙；但这段每轮都完整发给模型，快到档时告诉他下一步会扩到哪，
        // 撞到硬顶（多半是误粘贴）就提前说明保存会被拒。
        private void Count()
        {
            if (_edit == null) return;
            int n = (_edit.text ?? "").Length;
            int a = Allowance(Math.Max(n, _allow));
            string cost = n >= 20000 ? " · 这段每轮都发给模型，太大挤的是对话预算" : "";
            if (a >= HardTop && n >= a)
                Stat("已 " + n + " 字 · 到硬顶 " + a + " 了，再存会被拒" + cost);
            else if (n * 10 >= a * 8)
                // 一行长文案会冲出浮层边框（State 行 wrap 关着时是 Overflow）：
                // 拆成两行短字，第一行报现状，第二行报下一步会扩到哪。
                Stat("已 " + n + " 字 · 本段上限 " + a + "\n再贴 " + (a - n) + " 字自动扩到 "
                     + (a * 2) + cost);
            else Stat("已 " + n + " 字 · 本段上限 " + a + "（快满自动扩）" + cost);
        }

        private static void Clear(RectTransform rt)
        {
            if (rt == null) return;
            for (int i = rt.childCount - 1; i >= 0; i--)
            {
                var child = rt.GetChild(i).gameObject;
                if (child != null) UnityEngine.Object.Destroy(child);
            }
        }

        public void ClosePrompts()
        {
            if (_prompts == null) return;
            UnityEngine.Object.Destroy(_prompts.gameObject);
            _prompts = null;
            _readText = null;
            _readContent = null;
            _readBox = null;
            _edit = null;
            _editBtn = null;
            _saveBtn = null;
            _resetBtn = null;
            _editCancelBtn = null;
            _editing = false;
            _hintText = null;
            _statText = null;
            _listContent = null;
            if (_settings == null && _menu == null) DropCard();
        }

        // ---- 设置页 ----

        private void OpenSettings()
        {
            CloseMenu();
            if (_settings != null) return;
            var t = ThemeOf();
            // 折叠态在造卡片**之前**定：展开要多占 52 高，卡片得跟着长。
            // 顶边仍按默认高度定住（只往下长），否则每次展开整张卡片会往上跳一格。
            _custom = _customWanted ?? ((_cfg.BubbleMine ?? "").Trim().Length > 0
                                        || (_cfg.BubbleTheirs ?? "").Trim().Length > 0);
            _settings = Card("Settings", (_panelW - SetW) * 0.5f, (_panelH - SetH) * 0.5f,
                             SetW, _custom ? SetH + 52f : SetH, 0.34f, CloseSettings);

            Head(_settings, "设置", "配色、唤出按键与聊天存储，改完立刻生效", CloseSettings);

            var ink = t.Ink;
            int y = 74;
            Label("面板配色", ref y);
            int x = 16;
            foreach (string key in Theme.Keys)
            {
                bool on = string.Equals(_cfg.Theme, key, StringComparison.OrdinalIgnoreCase);
                var sw = Theme.ByKey(key);
                var b = UiKit.MakeButton("Sw" + key, _settings, sw.Panel, sw.Ink,
                                         sw.Name + (on ? " ✓" : ""), _font, delegate { PickTheme(key); }, _log);
                UiKit.BoxAt(b.GetComponent<RectTransform>(), x, y, 150f, 40f);
                // 色块本身就是信息（这点颜色就是你会得到的颜色），所以不压成半透明；
                // "当前用的是哪套"交给左边一条绿竖条 + 勾，而不是把整块刷绿。
                if (on) UiKit.Accent("Sel", b.GetComponent<RectTransform>(), t.Accent, 3f);
                x += 158;
            }
            y += 54;

            // 上面那段色板循环把 x 推到 648 了 —— 不重置，气泡色那一整行会跑到卡片外面去（实机错位就是这个）
            x = 16;
            int bubbleRow = y;
            Label("消息气泡颜色", ref y);
            // 折叠开关压在标题同一行：单独占一行会把「唤出按键」整节往下顶，
            // 卡片已经为展开态留了 52，不该再为开关本身花一行。
            var cust = UiKit.MakeButton("CustomToggle", _settings, t.Row, t.Ink,
                                        _custom ? "收起自定义" : "自定义…", _font,
                                        ToggleCustom, _log, 0);
            UiKit.BoxAt(cust.GetComponent<RectTransform>(), SetW - 156f, bubbleRow - 2f, 140f, 28f);

            string cur = BubbleKey();
            foreach (Theme.Bubble b in Theme.Bubbles)
            {
                Color bm, bt;
                Theme.BubblePair(b.Key, t, out bm, out bt);
                bool on = cur == b.Key;
                string key = b.Key;
                var sw = UiKit.MakeButton("Bub" + key, _settings, bt, t.Ink, "", _font,
                                          delegate { PickBubble(key); }, _log);
                UiKit.BoxAt(sw.GetComponent<RectTransform>(), x, y, 76f, 40f);
                // 色块左半盖"我方"色：只画单色的色块是骗人的，玩家要点下去才知道那一会长成什么样
                var half = UiKit.MakeImage("Half", sw.GetComponent<RectTransform>(), bm, false);
                UiKit.BoxAt(half, 0f, 0f, 38f, 40f);
                // 选中条走 Ink 而不是 t.Accent —— 色块的底色由玩家挑，绿条可能被吃掉；
                // Ink 是"和这块底永远反差"的那个色。
                if (on) UiKit.Accent("Sel", sw.GetComponent<RectTransform>(), t.Ink, 3f);
                var nm = UiKit.MakeText("N" + key, _settings, b.Name + (on ? " ✓" : ""),
                                        11f, on ? t.Ink : t.InkDim, TextAnchor.MiddleCenter, _font, false);
                UiKit.BoxAt(nm.GetComponent<RectTransform>(), x - 6f, y + 42f, 88f, 16f);
                x += 88;
            }
            y += 62;

            if (_custom)
            {
                x = 16;
                _mine = Field("BubbleMine", _cfg.BubbleMine, ref x, y);
                var tip = UiKit.MakeText("TipMine", _settings, "我方", 13f, t.InkDim,
                                         TextAnchor.MiddleLeft, _font, false);
                UiKit.BoxAt(tip.GetComponent<RectTransform>(), x, y + 4, 44f, 26f);
                x += 48;
                _theirs = Field("BubbleTheirs", _cfg.BubbleTheirs, ref x, y);
                var tip2 = UiKit.MakeText("TipTheirs", _settings, "对方", 13f, t.InkDim,
                                          TextAnchor.MiddleLeft, _font, false);
                UiKit.BoxAt(tip2.GetComponent<RectTransform>(), x, y + 4, 44f, 26f);
                x += 48;
                var apply = UiKit.MakeButton("ApplyColor", _settings, t.Accent, t.Ink, "应用", _font,
                                            ApplyColors, _log, 2);
                UiKit.BoxAt(apply.GetComponent<RectTransform>(), x, y, 92f, 34f);
                y += 52;
            }
            else { _mine = null; _theirs = null; }

            // 12-16 悬浮球样式四选一：青玉流云 / 太极阴阳 / 鎏金竹韵 / 玄墨侠辅。
            // 不跟主题走、不跟气泡走——玩家自己定。点完重建球（配置落盘由 Patch 做）。
            Label("悬浮球样式", ref y);
            x = 16;
            string curOrb = OrbSkin.Normalize(_cfg.OrbStyle);
            for (int oi = 0; oi < OrbSkin.Keys.Length; oi++)
            {
                string okey = OrbSkin.Keys[oi];
                bool on = okey == curOrb;
                var ob = UiKit.MakeButton("Orb" + okey, _settings, t.Tool, t.Ink,
                                          OrbSkin.Labels[oi] + (on ? " ✓" : ""), _font,
                                          delegate { PickOrb(okey); }, _log);
                UiKit.BoxAt(ob.GetComponent<RectTransform>(), x, y, 158f, 40f);
                if (on) UiKit.Accent("Sel", ob.GetComponent<RectTransform>(), t.Accent, 3f);
                x += 168;
            }
            y += 54;

            Label("唤出按键", ref y);
            _capText = UiKit.MakeText("Hotkey", _settings, KeyNames.Describe(_cfg.Hotkey), 16f, ink,
                                      TextAnchor.MiddleLeft, _font, false);
            UiKit.BoxAt(_capText.GetComponent<RectTransform>(), 16f, y, 220f, 34f);
            _capBtn = UiKit.MakeButton("Rebind", _settings, t.Tool, ink, "更换按键…", _font, BeginCapture, _log);
            UiKit.BoxAt(_capBtn.GetComponent<RectTransform>(), 244f, y, 150f, 34f);
            var cancel = UiKit.MakeButton("CancelCap", _settings, t.Row, ink, "取消", _font, EndCapture, _log, 0);
            UiKit.BoxAt(cancel.GetComponent<RectTransform>(), 402f, y, 84f, 34f);
            cancel.gameObject.SetActive(false);
            _cancelBtn = cancel;
            y += 46;

            var note = UiKit.MakeText("Note", _settings,
                "换键时按下的那个键会立刻生效；默认 F7，但以当前设置为准（点「更换按键」可重设）。",
                13f, t.InkDim, TextAnchor.UpperLeft, _font, false);
            UiKit.BoxAt(note.GetComponent<RectTransform>(), 16f, y, SetW - 32f, 40f);
            y += 44;

            // 聊天记录目录：存储归大脑（写库的是它），这里只是入口——改完下一句就落新目录，旧库留在原地。
            Label("聊天记录存放目录（NPC 记忆按存档分库落盘）", ref y);
            // Well 必须先建：UGUI 后建的兄弟画在上层，反过来就是拿一块 InkDim 板盖死输入框
            //（12-13 实机：目录"看不到也改不了"，那块深灰就是后建的 Well）。
            Well(_settings, 16f, y, 470f, 34f);
            _dirField = UiKit.MakeInput("ChatDir", _settings,
                _chatDir.Length > 0 ? _chatDir : "（连上大脑后显示）", t.Surface, _font,
                delegate(string s) { }, _log, 14f, 300);
            UiKit.BoxAt(_dirField.GetComponent<RectTransform>(), 16f, y, 470f, 34f);
            // 字色显式压深：MakeInput 的"浅底深字"判据按 grayscale>0.55，青竹的白底算出来 0.547
            // 会掉进深底分支配近白字（字隐形）。路径这种关键信息不许赌色板数学。
            try { if (_dirField.textComponent != null) _dirField.textComponent.color = t.Ink; }
            catch (Exception e) { _log("[ui] 目录框字色压深失败（不影响打字）：" + e.Message); }
            var saveDir = UiKit.MakeButton("SaveDir", _settings, t.Accent, t.Ink, "保存", _font,
                                           SaveChatDir, _log, 2);
            UiKit.BoxAt(saveDir.GetComponent<RectTransform>(), 494f, y, 92f, 34f);
            y += 42;
            var dirNote = UiKit.MakeText("DirNote", _settings,
                _chatDirFrom ?? "默认在 C 盘用户目录（%LOCALAPPDATA%\\AI_word\\chats）；换目录只影响新记录。",
                13f, t.InkDim, TextAnchor.UpperLeft, _font, false);
            UiKit.BoxAt(dirNote.GetComponent<RectTransform>(), 16f, y, SetW - 32f, 40f);
        }

        private string _chatDir = "";
        private string _chatDirFrom = "";
        private InputField _dirField;

        /// <summary>大脑推来的目录现值（boot 一份、改完再一份）。设置页开着就地回填。</summary>
        public void TakeChatDir(Frame f)
        {
            _chatDir = f.Str("path", "");
            _chatDirFrom = Json.Flag(f.Data, "is_default", false)
                ? "当前用的是默认目录。" : "当前用的是自定义目录。";
            if (_dirField != null) { try { _dirField.text = _chatDir; } catch (Exception) { } }
            _log("[ui] 聊天目录现值：" + _chatDir);
        }

        private void SaveChatDir()
        {
            string p = (_dirField != null ? _dirField.text : "").Trim();
            if (p.Length == 0) { _log("[ui] 目录框是空的，没发保存"); return; }
            if (!_send(Protocol.ChatDirSet(p))) { _log("[ui] 大脑没连上，目录没改"); return; }
            _log("[ui] 已请求把聊天目录改到 " + p + "（校验与结果看聊天流里的回执）");
        }

        private Button _cancelBtn;
        private InputField _mine, _theirs;
        // 「自定义 #RRGGBB」是折叠项：默认收起，玩家看到的是上面那排预设。
        // 记 GameObject 而不是组件，收起时要连 Well 背板一起藏。
        private bool _custom;
        // null = 本次打开还没表过态，按配置里有没有手打 hex 决定展开与否；
        // 玩家点「自定义…」后置成 true/false —— 不存这一笔，重开卡片会被配置读回去，
        // 表现就是"点了没反应"。关卡片时清掉，下次打开回到配置态。
        private bool? _customWanted;

        private void Head(RectTransform owner, string title, string sub, Action onClose)
        {
            var t = ThemeOf();
            var h = UiKit.MakeText("Title", owner, title, 19f, t.Ink, TextAnchor.MiddleLeft, _font, false);
            UiKit.BoxAt(h.GetComponent<RectTransform>(), 16f, 12f, 260f, 30f);
            var s = UiKit.MakeText("Sub", owner, sub, 13f, t.InkDim, TextAnchor.MiddleLeft, _font, false);
            UiKit.BoxAt(s.GetComponent<RectTransform>(), 16f, 44f, SetW - 120f, 22f);
            // 标题和正文之间压一条分隔线：浮层里东西多，没有这条线视线找不到起点
            var rule = UiKit.MakeImage("Rule", owner, new Color(t.InkDim.r, t.InkDim.g, t.InkDim.b, 0.30f), false);
            UiKit.BoxAt(rule, 14f, 70f, SetW - 28f, 1f);
            var close = UiKit.MakeButton("X", owner, t.Row, t.Ink, "关闭", _font, onClose, _log, 0);
            UiKit.BoxAt(close.GetComponent<RectTransform>(), SetW - 84f, 14f, 68f, 30f);
        }

        private void Label(string text, ref int y)
        {
            var t = ThemeOf();
            // 小节标题左边一条绿色小方块的记号：正文是灰字、按钮是白块，
            // 光靠字号分不出"这是分组名还是说明"，给个形状记号最稳。
            var tick = UiKit.MakeImage("Tick", _settings, t.Accent, false);
            UiKit.BoxAt(tick, 16f, y + 6f, 6f, 12f);
            var l = UiKit.MakeText("L" + y, _settings, text, 15f, t.Ink,
                                   TextAnchor.MiddleLeft, _font, false);
            UiKit.BoxAt(l.GetComponent<RectTransform>(), 28f, y, SetW - 44f, 24f);
            y += 30;
        }

        private InputField Field(string name, string val, ref int x, int y)
        {
            Well(_settings, x, y, 116f, 34f);
            var f = UiKit.MakeInput(name, _settings, "#RRGGBB", ThemeOf().Surface, _font,
                                    delegate(string s) { }, _log, 15f);
            UiKit.BoxAt(f.GetComponent<RectTransform>(), x, y, 116f, 34f);
            f.text = val ?? "";
            x += 124;
            return f;
        }

        private Theme ThemeOf() { return Theme.FromConfig(_cfg); }

        private void PickTheme(string key)
        {
            _cfg.Patch(_log, new[] { "theme", key });
            CloseSettings();
            _restyle();
            OpenSettings();   // 重开一次让"✓"落在新选的那块上
            _log("[ui] 配色已换成「" + Theme.Label(key) + "」");
        }

        private void ApplyColors()
        {
            string m = (_mine != null ? _mine.text : "").Trim();
            string th = (_theirs != null ? _theirs.text : "").Trim();
            Color c;
            if (m.Length > 0 && !Theme.TryHex(m, out c)) { _log("[ui] 我方气泡色认不出：" + m + "（要 #RRGGBB）"); return; }
            if (th.Length > 0 && !Theme.TryHex(th, out c)) { _log("[ui] 对方气泡色认不出：" + th + "（要 #RRGGBB）"); return; }
            _cfg.Patch(_log, new[] { "bubble_mine", m }, new[] { "bubble_theirs", th });
            _restyle();
            _log("[ui] 气泡色已应用（" + (m.Length > 0 ? m : "色板") + " / " + (th.Length > 0 ? th : "色板") + "）");
        }

        /// <summary>当前配置落在哪一格：有手打 hex 就算"自定义"，否则是预设名（空串 = 随主题）。</summary>
        private string BubbleKey()
        {
            if ((_cfg.BubbleMine ?? "").Trim().Length > 0 || (_cfg.BubbleTheirs ?? "").Trim().Length > 0)
                return "custom";
            return (_cfg.BubblePreset ?? "").Trim();
        }

        private void PickBubble(string key)
        {
            // 选预设必须同时清掉两条自定义 hex：FromConfig 里 hex 的优先级更高，
            // 不清的话玩家点了色块却什么都没变 —— 那就是"点了没反应"。
            _cfg.Patch(_log, new[] { "bubble_preset", key },
                              new[] { "bubble_mine", "" }, new[] { "bubble_theirs", "" });
            _customWanted = false;
            CloseSettings();
            _restyle();
            OpenSettings();   // 重开一次让"✓"落到新选的那块上（和换主题同一条路）
            _log("[ui] 气泡色已设为「" + Theme.BubbleLabel(key) + "」");
        }

        /// <summary>悬浮球样式四选一：写配置 → 只重建 canvas（球跟着重画）。
        /// 走和换主题同一条 Close→Patch→Restyle→Open 路，让"✓"落到新选的那块上。</summary>
        private void PickOrb(string key)
        {
            if (!OrbSkin.IsValid(key)) return;
            _cfg.Patch(_log, new[] { "orb_style", key });
            CloseSettings();
            _restyle();
            OpenSettings();
            _log("[ui] 悬浮球样式已设为「" + OrbSkin.Labels[Array.IndexOf(OrbSkin.Keys, key)] + "」");
        }

        private void ToggleCustom()
        {
            // 展开/收起要重造整张卡片才能重排下面几节，但 CloseSettings 会把 _customWanted
            // 清回 null（那是"这次打开"的临时态）。所以意图必须写在清之后 ——
            // 写在前面等于没写，玩家点「自定义…」看不到任何反应（12-13 实机）。
            bool want = !_custom;
            CloseSettings();
            _customWanted = want;
            OpenSettings();
        }

        /// <summary>ESC 用：退掉最上面那层浮层。返回 false = 没有浮层可退，调用方去收面板。</summary>
        public bool CloseTop()
        {
            if (_intel != null) { CloseIntel(); return true; }
            if (_settings != null) { CloseSettings(); return true; }
            if (_prompts != null) { ClosePrompts(); return true; }
            if (_menu != null) { CloseMenu(); return true; }
            return false;
        }

        public void CloseSettings()
        {
            EndCapture();
            if (_settings == null) return;
            UnityEngine.Object.Destroy(_settings.gameObject);
            _settings = null;
            _mine = null;
            _theirs = null;
            _customWanted = null;   // 折叠态属于"这次打开"，下次开卡片回到配置读出来的样子
            if (_prompts == null && _menu == null) DropCard();
        }

        // ---- 换键捕获 ----

        private void BeginCapture()
        {
            if (_capturing) return;
            _capturing = true;
            _capFrames = 0;
            if (_capBtn != null) UiKit.Click(_capBtn, delegate { }, _log);
            SetCapLabel("请按下新按键…", ThemeOf().Accent);
            if (_cancelBtn != null) _cancelBtn.gameObject.SetActive(true);
            _log("[ui] 进入换键捕获（按下的下一个键就是新热键；ESC 不可用作热键）");
        }

        private void EndCapture()
        {
            if (!_capturing) return;
            _capturing = false;
            if (_capBtn != null) UiKit.Click(_capBtn, BeginCapture, _log);
            SetCapLabel(KeyNames.Describe(_cfg.Hotkey), ThemeOf().Tool);
            if (_cancelBtn != null) _cancelBtn.gameObject.SetActive(false);
        }

        private void SetCapLabel(string text, Color bg)
        {
            try
            {
                if (_capText != null) _capText.text = text;
                if (_capBtn != null)
                {
                    var img = _capBtn.GetComponent<Image>();
                    if (img != null) img.color = bg;
                }
            }
            catch (Exception e) { _log("[ui] 换键提示刷不上：" + e.Message); }
        }

        /// <summary>编辑态的滚轮。这份 IL2CPP 桩里的 InputField 没有 OnScroll / IScrollHandler，
        /// 游戏程序集里也没有（WorldWheelGate 注释实测全程序集 0 条），所以滚轮事件到不了它 ——
        /// 这就是"编辑时只能靠方向键移动光标"的根因。方向键之所以能滚，是 Unity 在 caretPosition
        /// 变化时把 caret 滚进可视区。这里把滚轮翻译成同样的 caret 上下移一行，复用那条内置跟随：
        /// 不套 ScrollRect、不自己写高度，绝不碰刚真机验过的阅读态 FitReadText/MakeScroll。</summary>
        private void EditWheelTick()
        {
            if (!_editing || _edit == null) return;
            float d;
            try { d = Input.mouseScrollDelta.y; } catch (Exception) { return; }
            if (Mathf.Abs(d) < 0.01f) { _wheelActive = false; return; }
            if (_wheelActive) return;   // 一格滚轮会连报好几帧，边沿触发只挪一次
            // 指针必须落在编辑框里：面板别处的滚轮归左栏/消息流/阅读框，别抢。
            var rt = _edit.GetComponent<RectTransform>();
            if (!RectTransformUtility.RectangleContainsScreenPoint(rt, Input.mousePosition, null)) return;
            var t = _edit.textComponent;
            if (t == null) return;
            string text = _edit.text ?? "";
            int caret = _edit.caretPosition;
            int next = caret;
            try
            {
                // 按给定宽度把全文排一遍，拿每行的起始字符下标，找 caret 所在行再上/下一行。
                // 显式喂宽度 + Overflow，绕开"新建那帧 rect.width 还是 0"的老坑（同 FitReadText）。
                var settings = t.GetGenerationSettings(new Vector2(ReadW, 0f));
                settings.verticalOverflow = VerticalWrapMode.Overflow;
                var gen = t.cachedTextGeneratorForLayout;
                gen.Populate(text, settings);
                int n = gen.lineCount;   // Il2Cpp 的 lines 没有 .Count，行数只能问 lineCount
                if (n > 0)
                {
                    var lines = gen.lines;
                    int cur = 0;
                    for (int i = 0; i < n; i++)
                    {
                        if (lines[i].startCharIdx <= caret) cur = i; else break;
                    }
                    int to = cur + (d > 0f ? -WheelLines : WheelLines);  // 上滚→光标上移
                    if (to < 0) to = 0;
                    if (to > n - 1) to = n - 1;
                    next = lines[to].startCharIdx;
                }
            }
            catch (Exception e)
            {
                _log("[prompt] 编辑框滚轮排版失败：" + e.Message);
            }
            _wheelActive = true;
            if (next == caret) return;
            _edit.caretPosition = next;
            _edit.ForceLabelUpdate();   // 让 Unity 立刻把 caret（连同视图）滚到新位置
            _log("[prompt] 编辑框滚轮：" + (d > 0f ? "上" : "下") + " caret " + caret + "→" + next
                 + "（" + (text.Length) + " 字）");
        }

        /// <summary>每帧由 Painter 调。等 3 帧再认键：点「更换按键」那一下的抬起/连帧不该算成新键。</summary>
        public void Tick()
        {
            FadeStep();
            EditWheelTick();
            IntelTick();      // 模组扫描一段一帧泵，慢盘上也不卡主线程
            if (!_capturing) return;
            try
            {
                if (++_capFrames < 3) return;
                KeyCode hit = KeyCode.None;
                foreach (KeyCode k in KeyNames.Candidates)
                {
                    if (Input.GetKeyDown(k)) { hit = k; break; }
                }
                if (hit == KeyCode.None) return;
                if (hit == KeyCode.Escape)
                {
                    _log("[ui] ESC 是收面板的键，不能当热键 → 换一个");
                    return;
                }
                _capturing = false;
                _cfg.Patch(_log, new[] { "hotkey", hit.ToString() });
                if (_applyHotkey != null) _applyHotkey(hit);
                EndCapture();
                _log("[ui] 唤出按键已换成 " + KeyNames.Describe(hit.ToString()) + "（已写回配置，重启也认）");
            }
            catch (Exception e)
            {
                _capturing = false;
                EndCapture();
                _log("[ui] 换键不可用：" + e.Message);
            }
        }
    }

    /// <summary>KeyCode → 玩家看得懂的名字。表不全只会导致"显示成枚举名"，不会锁死功能。</summary>
    public static class KeyNames
    {
        public static readonly KeyCode[] Candidates = Build();

        private static KeyCode[] Build()
        {
            var list = new List<KeyCode>();
            for (int i = 0; i < 12; i++) list.Add(KeyCode.F1 + i);
            for (int i = 0; i < 26; i++) list.Add(KeyCode.A + i);
            for (int i = 0; i < 10; i++) list.Add(KeyCode.Alpha0 + i);
            for (int i = 0; i < 10; i++) list.Add(KeyCode.Keypad0 + i);
            list.AddRange(new[] {
                KeyCode.Space, KeyCode.Tab, KeyCode.Return, KeyCode.KeypadEnter, KeyCode.Backspace,
                KeyCode.Delete, KeyCode.Insert, KeyCode.Home, KeyCode.End, KeyCode.PageUp, KeyCode.PageDown,
                KeyCode.UpArrow, KeyCode.DownArrow, KeyCode.LeftArrow, KeyCode.RightArrow,
                KeyCode.Comma, KeyCode.Period, KeyCode.Slash, KeyCode.Semicolon, KeyCode.Quote,
                KeyCode.LeftBracket, KeyCode.RightBracket, KeyCode.Minus, KeyCode.Equals, KeyCode.Backslash,
                KeyCode.LeftShift, KeyCode.RightShift, KeyCode.LeftControl, KeyCode.RightControl,
                KeyCode.LeftAlt, KeyCode.RightAlt, KeyCode.CapsLock
            });
            return list.ToArray();
        }

        /// <summary>吃枚举名字符串（config 里存的就是它）。认不出就原样返回，至少不撒谎。</summary>
        public static string Describe(string raw)
        {
            KeyCode k;
            if (string.IsNullOrEmpty(raw) || !Enum.TryParse(raw.Trim(), true, out k)) return raw ?? "";
            return Describe(k);
        }

        public static string Describe(KeyCode k)
        {
            if (k >= KeyCode.A && k <= KeyCode.Z) return "字母 " + (char)('A' + (k - KeyCode.A));
            if (k >= KeyCode.F1 && k <= KeyCode.F12) return "F" + (1 + k - KeyCode.F1);
            if (k >= KeyCode.Alpha0 && k <= KeyCode.Alpha9) return "数字 " + (k - KeyCode.Alpha0);
            if (k >= KeyCode.Keypad0 && k <= KeyCode.Keypad9) return "小键盘 " + (k - KeyCode.Keypad0);
            switch (k)
            {
                case KeyCode.Space: return "空格";
                case KeyCode.Tab: return "Tab";
                case KeyCode.Return: return "回车";
                case KeyCode.KeypadEnter: return "小键盘回车";
                case KeyCode.Escape: return "ESC";
                case KeyCode.Backspace: return "退格";
                case KeyCode.Delete: return "Delete";
                case KeyCode.Insert: return "Insert";
                case KeyCode.Home: return "Home";
                case KeyCode.End: return "End";
                case KeyCode.PageUp: return "PageUp";
                case KeyCode.PageDown: return "PageDown";
                case KeyCode.UpArrow: return "↑";
                case KeyCode.DownArrow: return "↓";
                case KeyCode.LeftArrow: return "←";
                case KeyCode.RightArrow: return "→";
                case KeyCode.LeftShift: return "左 Shift";
                case KeyCode.RightShift: return "右 Shift";
                case KeyCode.LeftControl: return "左 Ctrl";
                case KeyCode.RightControl: return "右 Ctrl";
                case KeyCode.LeftAlt: return "左 Alt";
                case KeyCode.RightAlt: return "右 Alt";
                case KeyCode.CapsLock: return "大写锁定";
                default: return k.ToString();
            }
        }
    }
}
