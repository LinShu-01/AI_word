// 输入行右下角的模型档位（照 Qoder 那枚 chip 的做法）：
//   点 chip → 清单（默认 / 自定义 两栏）→ 底下「模型管理」→ 加/改/删 + 上下文窗口。
//
// 三条界面上的硬规矩：
// 1. 密钥只写不读：大脑从不下发密钥，输入框留空 = 保持原值，要清空必须点「清除」。
//    理由见 brain/llm/registry.py 的模块注释（玩家会把 models.json 发给别人看）。
// 2. 未就绪的档位照样能选（玩家可能先切过去再去补密钥），但 chip 和清单行都写明白。
// 3. 删除要连点两次：游戏里没有右键菜单，一次误点就丢掉别人配半天的档位不可接受。
using System;
using System.Collections.Generic;
using UnityEngine;
using UnityEngine.UI;

namespace AIWord
{
    public sealed class ModelPicker
    {
        // 172 装不下「DeepSeek Chat（未配）▾」，实机截成了「DeepSeek Chat（未…」。
        // 输入行让出来的那点宽度换 chip 说清楚，值。
        public const float ChipW = 210f;

        private const float DropW = 344f, DropH = 330f;
        private const float ManW = 812f, ManH = 486f;
        private const float ListW = 250f, RowH = 34f, LineH = 34f;

        private static readonly Color BgPop = new Color(0.97f, 0.97f, 0.97f, 0.99f);
        private static readonly Color BgChip = new Color(0.86f, 0.90f, 0.84f, 1f);
        private static readonly Color BgRow = new Color(0.90f, 0.90f, 0.90f, 1f);
        private static readonly Color BgOn = new Color(0.58f, 0.93f, 0.41f, 1f);
        private static readonly Color BgWarn = new Color(0.99f, 0.84f, 0.66f, 1f);
        private static readonly Color BgTrack = new Color(0.78f, 0.78f, 0.78f, 1f);
        private static readonly Color Ink = new Color(0.10f, 0.10f, 0.10f, 1f);
        private static readonly Color InkDim = new Color(0.45f, 0.45f, 0.45f, 1f);
        private static readonly Color InkBad = new Color(0.78f, 0.26f, 0.26f, 1f);

        private readonly Func<string, bool> _send;
        private readonly Action<string, string> _note;
        private readonly Action<string> _log;
        private Font _font;

        private readonly List<ModelEntry> _models = new List<ModelEntry>();
        private string _active = "";
        private string _npc = "";
        private int _ctxMin = 4096, _ctxMax = 131072, _ctxStep = 1024;

        private RectTransform _panel;
        private Text _chipText;
        private RectTransform _drop;
        private RectTransform _manage;
        private Button _delBtn;
        private bool _tabCustom;
        private int _sel = -1;
        private bool _adding;
        private bool _clearKeyWanted;
        private string _armed = "";
        private float _anchorTop, _anchorRight;

        // 表单：文本以 InputField 自身为准（回调镜像出现过"框里有字却读不到"）
        private InputField _iLabel, _iUrl, _iModel, _iKey;
        private Slider _slider;
        private Text _vCtx, _vThinking, _vEffort, _vVisible, _vNeedsKey;
        private bool _fThinking, _fVisible = true, _fNeedsKey = true;
        private string _fEffort = "medium";
        private bool _loading;

        public ModelPicker(Func<string, bool> send, Action<string, string> note,
                           Action<string> log, Font font)
        {
            _send = send;
            _note = note;
            _log = log;
            _font = font;
        }

        /// <summary>当前会话：切换/保存的回执要落在这条流里。</summary>
        public string Npc { set { _npc = value ?? ""; } }

        // ---- 数据 ----
        public void SetData(List<ModelEntry> models, string active, List<int> range)
        {
            _models.Clear();
            if (models != null) _models.AddRange(models);
            _active = active ?? "";
            if (range != null && range.Count >= 3)
            {
                _ctxMin = range[0]; _ctxMax = range[1]; _ctxStep = Math.Max(1, range[2]);
            }
            _adding = false;
            if (_sel >= _models.Count) _sel = _models.Count - 1;
            if (_chipText != null) _chipText.text = ChipLabel();
            if (_drop != null) RebuildDrop();
            if (_manage != null) RebuildManager();
            _log("[ui] 档位清单收到 " + _models.Count + " 条，当前 " + (_active.Length > 0 ? _active : "未选"));
        }

        private ModelEntry Find(string id)
        {
            if (string.IsNullOrEmpty(id)) return null;
            for (int i = 0; i < _models.Count; i++) if (_models[i].Id == id) return _models[i];
            return null;
        }

        private ModelEntry Editing
        {
            get { return (!_adding && _sel >= 0 && _sel < _models.Count) ? _models[_sel] : null; }
        }

        /// <summary>显示名撞车时的区分：名字后面带上主机名里最能说明"是哪家/哪个区"的那一段。
        /// 不改玩家自己起的名字（那是他的数据），但两张一模一样的卡片摆在一起，
        /// 点哪个纯靠猜 —— 真机档位表里就有两档都叫 qwen3.7-flash。</summary>
        private string Shown(ModelEntry m)
        {
            if (m == null) return "";
            int n = 0;
            foreach (var x in _models) if (x.Label == m.Label) n++;
            if (n < 2) return m.Label;
            string host = Host(m.BaseUrl);
            return host.Length > 0 ? m.Label + "·" + host : m.Label;
        }

        /// <summary>`https://cn-beijing.maas.example.com/v1` → `cn-beijing`；
        /// IP 或单段主机就整个留着（`127.0.0.1:11434` 截成 `127` 等于没说）。</summary>
        private static string Host(string url)
        {
            if (string.IsNullOrEmpty(url)) return "";
            int i = url.IndexOf("://", StringComparison.Ordinal);
            string s = i >= 0 ? url.Substring(i + 3) : url;
            int slash = s.IndexOf('/');
            if (slash >= 0) s = s.Substring(0, slash);
            int colon = s.IndexOf(':');
            if (colon >= 0) s = s.Substring(0, colon);
            string[] parts = s.Split('.');
            if (parts.Length < 3 || parts[0].Length == 0 || char.IsDigit(parts[0][0])) return s;
            return parts[0];
        }

        private string ChipLabel()
        {
            var m = Find(_active);
            if (m == null) return "未选模型 ▾";
            string s = Shown(m);
            if (m.Thinking) s += "·" + ModelEntry.EffortLabel(m.Effort);
            // chip 上只放"缺不缺"，不放缺什么：整句 why 撑破 172px，还会压到发送键（12-12 实机）。
            // 完整原因在清单那一行里，玩家点开设档就能看到。
            string tail = m.Ready ? "" : "（未配）";
            return Fit(s, ChipW - 26f - WidthOf(tail)) + tail + " ▾";
        }

        /// <summary>按估算宽度截断。UGUI 没有现成的"量一下这串字多宽"，只能按字形类别估。</summary>
        private static float WidthOf(string s)
        {
            float acc = 0f;
            for (int i = 0; i < s.Length; i++) acc += s[i] > '\u2E80' ? 15f : 8.5f;
            return acc;
        }

        private static string Fit(string s, float max)
        {
            return Fit(s, max, 15f);
        }

        /// <summary>宽度按字号估：中日韩和全角标点算整宽，其余算半宽。字号不是 15 时要传进来，
        /// 否则 12 号那行说明会被提前截成「32」（12-12 实机）。</summary>
        private static string Fit(string s, float max, float px)
        {
            float acc = 0f;
            for (int i = 0; i < s.Length; i++)
            {
                acc += s[i] > '\u2E80' ? px : px * 0.57f;   // 中日韩和全角标点按整宽算
                if (acc > max) return s.Substring(0, Math.Max(1, i)) + "…";
            }
            return s;
        }

        // ---- 挂到输入行 ----
        /// <summary>chip 是输入行的孩子；浮层是面板的孩子（要盖住消息流）。
        /// chipX 是它在输入行里的横向位置，anchorTop/anchorRight 是输入行上沿与右边缘在**面板坐标**里的位置。</summary>
        public void Attach(RectTransform panel, RectTransform inputRow, float chipX,
                           float anchorTop, float anchorRight)
        {
            _panel = panel;
            _anchorTop = anchorTop;
            _anchorRight = anchorRight;
            var go = UiKit.MakeImage("ModelChip", inputRow, BgChip, true);
            UiKit.BoxAt(go, chipX, 3f, ChipW, 40f);
            _chipText = UiKit.MakeText("L", go, ChipLabel(), 14f, Ink, TextAnchor.MiddleCenter, _font, false);
            UiKit.Stretch(_chipText.GetComponent<RectTransform>(), 6f, 6f, 0f, 0f);
            var btn = go.gameObject.AddComponent<Button>();
            btn.targetGraphic = go.GetComponent<Image>();
            UiKit.Click(btn, ToggleDrop, _log);
        }

        public void CloseAll()
        {
            CloseDrop();
            CloseManager();
        }

        // ---- 下拉清单 ----
        private void ToggleDrop()
        {
            if (_drop != null) { CloseDrop(); return; }
            CloseManager();
            _drop = UiKit.MakeImage("ModelDrop", _panel, BgPop, true);
            UiKit.BoxAt(_drop, Mathf.Max(8f, _anchorRight - DropW), _anchorTop - DropH - 6f, DropW, DropH);
            RebuildDrop();
        }

        private void CloseDrop()
        {
            if (_drop == null) return;
            UnityEngine.Object.Destroy(_drop.gameObject);
            _drop = null;
        }

        private void RebuildDrop()
        {
            if (_drop == null) return;
            Clear(_drop);
            var head = UiKit.MakeText("Head", _drop, "选择模型", 15f, InkDim,
                                     TextAnchor.MiddleLeft, _font, false);
            UiKit.BoxAt(head.GetComponent<RectTransform>(), 12f, 10f, 180f, 22f);
            var close = UiKit.MakeButton("Close", _drop, BgRow, Ink, "收起", _font, CloseDrop, _log);
            UiKit.BoxAt(close.GetComponent<RectTransform>(), DropW - 74f, 8f, 62f, 26f);

            Tab("默认", 12f, 40f, !_tabCustom);
            Tab("自定义", 102f, 40f, _tabCustom);

            float y = 74f;
            RectTransform content;
            ScrollInto(_drop, 8f, y, DropW - 16f, DropH - y - 46f, out content);
            float ry = 0f;
            int shown = 0;
            for (int i = 0; i < _models.Count; i++)
            {
                var m = _models[i];
                if (!m.Visible || m.Custom != _tabCustom) continue;
                DropRow(content, m, ry);
                ry += RowH + 4f;
                shown++;
            }
            if (shown == 0)
            {
                var empty = UiKit.MakeText("Empty", content,
                    _tabCustom ? "还没有自定义模型，去下面「模型管理」加一个" : "默认档位全被隐藏了",
                    13f, InkDim, TextAnchor.UpperLeft, _font, true);
                UiKit.BoxAt(empty.GetComponent<RectTransform>(), 8f, 6f, DropW - 48f, 60f);
                ry += 60f;
            }
            content.sizeDelta = new Vector2(0f, Mathf.Max(ry, 1f));

            var mgr = UiKit.MakeButton("Manage", _drop, BgChip, Ink, "模型管理…", _font, OpenManager, _log);
            UiKit.BoxAt(mgr.GetComponent<RectTransform>(), 8f, DropH - 38f, DropW - 16f, 30f);
        }

        private void Tab(string label, float x, float y, bool on)
        {
            var b = UiKit.MakeButton("Tab" + label, _drop, on ? BgOn : BgRow, on ? Ink : InkDim,
                                     label, _font, delegate { _tabCustom = label == "自定义"; RebuildDrop(); }, _log);
            UiKit.BoxAt(b.GetComponent<RectTransform>(), x, y, 84f, 26f);
        }

        private void DropRow(RectTransform parent, ModelEntry m, float y)
        {
            bool activeRow = m.Id == _active;
            var row = UiKit.MakeImage("R" + y, parent, activeRow ? BgOn : (m.Ready ? BgRow : BgWarn), true);
            UiKit.BoxAt(row, 0f, y, DropW - 34f, RowH);
            var captured = m;
            UiKit.Click(row.gameObject.AddComponent<Button>(), delegate { Pick(captured.Id); }, _log);

            var name = UiKit.MakeText("N", row, "", 14f,
                                      m.Ready || activeRow ? Ink : InkBad,
                                      TextAnchor.MiddleLeft, _font, false);
            UiKit.BoxAt(name.GetComponent<RectTransform>(), 10f, 2f, 186f, RowH - 4f);
            name.text = Fit((activeRow ? "使用中 · " : "") + Shown(m), 186f, 14f);

            string meta = m.Ready ? (m.Thinking ? "思考·" + ModelEntry.EffortLabel(m.Effort)
                                                : ModelEntry.KSize(m.Context))
                                  : (m.Why.Length > 0 ? m.Why : "未就绪");
            var t = UiKit.MakeText("M", row, Fit(meta, 96f, 12f), 12f, InkDim,
                                   TextAnchor.MiddleRight, _font, false);
            UiKit.BoxAt(t.GetComponent<RectTransform>(), DropW - 34f - 8f - 96f, 2f, 96f, RowH - 4f);
        }

        private void Pick(string id)
        {
            CloseDrop();
            if (!_send(Protocol.SetModel(_npc, id))) _note(_npc, "大脑没连上，切档没发出去");
            else _log("[ui] 请求切到档位 " + id);
        }

        // ---- 管理面板 ----
        private void OpenManager()
        {
            CloseDrop();
            _manage = UiKit.MakeImage("ModelManage", _panel, BgPop, true);
            float pw = _panel.rect.width > 10f ? _panel.rect.width : 1040f;
            float ph = _panel.rect.height > 10f ? _panel.rect.height : 660f;
            UiKit.BoxAt(_manage, (pw - ManW) * 0.5f, (ph - ManH) * 0.5f, ManW, ManH);
            int i = IndexOf(_active);
            _sel = i >= 0 ? i : (_models.Count > 0 ? 0 : -1);
            _adding = false;
            RebuildManager();
        }

        private void CloseManager()
        {
            if (_manage == null) return;
            UnityEngine.Object.Destroy(_manage.gameObject);
            _manage = null;
            _iLabel = _iUrl = _iModel = _iKey = null;
            _slider = null;
            _delBtn = null;
        }

        private int IndexOf(string id)
        {
            for (int i = 0; i < _models.Count; i++) if (_models[i].Id == id) return i;
            return -1;
        }

        private void RebuildManager()
        {
            if (_manage == null) return;
            Clear(_manage);
            var title = UiKit.MakeText("Title", _manage, "模型管理", 17f, Ink,
                                       TextAnchor.MiddleLeft, _font, false);
            UiKit.BoxAt(title.GetComponent<RectTransform>(), 14f, 10f, 260f, 26f);
            var tip = UiKit.MakeText("Tip", _manage,
                "OpenAI 兼容端点：地址填到 /v1 为止；密钥只写不读（留空＝不改），存在大脑侧的密钥文件里",
                12f, InkDim, TextAnchor.MiddleLeft, _font, false);
            UiKit.BoxAt(tip.GetComponent<RectTransform>(), 14f, 36f, ManW - 110f, 20f);
            var close = UiKit.MakeButton("X", _manage, BgRow, Ink, "关闭", _font, CloseManager, _log);
            UiKit.BoxAt(close.GetComponent<RectTransform>(), ManW - 84f, 10f, 70f, 28f);

            BuildList();
            BuildForm();
        }

        private void BuildList()
        {
            RectTransform content;
            ScrollInto(_manage, 12f, 62f, ListW, ManH - 62f - 56f, out content);
            float y = 0f;
            for (int i = 0; i < _models.Count; i++)
            {
                var m = _models[i];
                var row = UiKit.MakeImage("M" + i, content, i == _sel && !_adding ? BgOn : BgRow, true);
                UiKit.BoxAt(row, 0f, y, ListW - 12f, RowH);
                int captured = i;
                UiKit.Click(row.gameObject.AddComponent<Button>(), delegate { Select(captured); }, _log);
                string tag = m.Id == _active ? "使用中" : (m.Visible ? "" : "已隐藏");
                var t = UiKit.MakeText("N", row, Shown(m) + (tag.Length > 0 ? "（" + tag + "）" : ""), 14f,
                                       m.Ready ? Ink : InkBad, TextAnchor.MiddleLeft, _font, false);
                UiKit.BoxAt(t.GetComponent<RectTransform>(), 8f, 0f, ListW - 28f, RowH);
                y += RowH + 4f;
            }
            if (_adding)
            {
                var row = UiKit.MakeImage("Mnew", content, BgOn, true);
                UiKit.BoxAt(row, 0f, y, ListW - 12f, RowH);
                var t = UiKit.MakeText("N", row, "（新建，未保存）", 14f, Ink,
                                       TextAnchor.MiddleLeft, _font, false);
                UiKit.BoxAt(t.GetComponent<RectTransform>(), 8f, 0f, ListW - 28f, RowH);
                y += RowH + 4f;
            }
            content.sizeDelta = new Vector2(0f, Mathf.Max(y, 1f));

            var add = UiKit.MakeButton("Add", _manage, BgChip, Ink, "＋ 添加模型", _font, AddModel, _log);
            UiKit.BoxAt(add.GetComponent<RectTransform>(), 12f, ManH - 48f, ListW - 12f, 34f);
        }

        private void BuildForm()
        {
            float x = ListW + 22f, w = ManW - x - 14f;
            float y = 62f;
            _iLabel = Field("模型名称", x, ref y, w, "界面上显示的名字");
            _iUrl = Field("上游地址", x, ref y, w, "https://…/v1");
            _iModel = Field("模型标识", x, ref y, w, "发给上游的模型名");
            float keyY = y;
            _iKey = Field("密钥", x, ref y, w - 108f, "留空 = 保持原值");
            var clr = UiKit.MakeButton("Clr", _manage, BgRow, InkDim, "清除密钥", _font, ClearKey, _log);
            UiKit.BoxAt(clr.GetComponent<RectTransform>(), x + w - 100f, keyY - 2f, 96f, 30f);

            float ty = y + 4f, bx = x;
            ToggleBtn("思考", bx, ty, out _vThinking, delegate { _fThinking = !_fThinking; }); bx += 118f;
            ToggleBtn("强度", bx, ty, out _vEffort, NextEffort); bx += 118f;
            ToggleBtn("显示", bx, ty, out _vVisible, delegate { _fVisible = !_fVisible; }); bx += 118f;
            ToggleBtn("密钥", bx, ty, out _vNeedsKey, delegate { _fNeedsKey = !_fNeedsKey; });
            y = ty + 38f;

            var cap = UiKit.MakeText("CtxCap", _manage, "上下文窗口", 13f, InkDim,
                                     TextAnchor.MiddleLeft, _font, false);
            UiKit.BoxAt(cap.GetComponent<RectTransform>(), x, y, 110f, 24f);
            _vCtx = UiKit.MakeText("CtxVal", _manage, "", 13f, Ink, TextAnchor.MiddleRight, _font, false);
            UiKit.BoxAt(_vCtx.GetComponent<RectTransform>(), x + w - 90f, y, 90f, 24f);
            _slider = BuildSlider(x + 116f, y + 3f, w - 216f);
            y += 42f;

            var save = UiKit.MakeButton("Save", _manage, BgOn, Ink, "保存", _font, Save, _log);
            UiKit.BoxAt(save.GetComponent<RectTransform>(), x, y, 110f, 34f);
            _delBtn = UiKit.MakeButton("Del", _manage, BgWarn, Ink, DeleteLabel(), _font, Delete, _log);
            UiKit.BoxAt(_delBtn.GetComponent<RectTransform>(), x + 122f, y, 178f, 34f);

            LoadForm();
        }

        private InputField Field(string caption, float x, ref float y, float w, string placeholder)
        {
            var cap = UiKit.MakeText("C" + caption, _manage, caption, 13f, InkDim,
                                     TextAnchor.MiddleLeft, _font, false);
            UiKit.BoxAt(cap.GetComponent<RectTransform>(), x, y + 2f, 92f, 26f);
            var f = UiKit.MakeInput("F" + caption, _manage, placeholder, Color.white, _font, null, _log);
            UiKit.BoxAt(f.GetComponent<RectTransform>(), x + 96f, y, w - 96f, 30f);
            y += LineH;
            return f;
        }

        private void ToggleBtn(string label, float x, float y, out Text holder, Action flip)
        {
            // flip 之后必须立刻刷标签：12-12 实机只翻状态不刷字，玩家连点两次
            // 「显示」看着像没反应，实际状态已经来回改了两次。
            System.Action both = delegate { flip(); RefreshButtons(); };
            var b = UiKit.MakeButton("T" + label, _manage, BgRow, Ink, label, _font, both, _log);
            UiKit.BoxAt(b.GetComponent<RectTransform>(), x, y, 110f, 30f);
            holder = b.GetComponentInChildren<Text>();
        }

        private void NextEffort()
        {
            if (_fEffort == "low") _fEffort = "medium";
            else if (_fEffort == "medium") _fEffort = "high";
            else if (_fEffort == "high") _fEffort = "xhigh";
            else _fEffort = "low";
        }

        private void RefreshButtons()
        {
            if (_vThinking != null) _vThinking.text = "思考 " + (_fThinking ? "开" : "关");
            if (_vEffort != null) _vEffort.text = "强度 " + ModelEntry.EffortLabel(_fEffort);
            if (_vVisible != null) _vVisible.text = "显示 " + (_fVisible ? "开" : "关");
            if (_vNeedsKey != null) _vNeedsKey.text = "要密钥 " + (_fNeedsKey ? "是" : "否");
            if (_vCtx != null && _slider != null) _vCtx.text = ModelEntry.KSize((int)_slider.value);
        }

        private Slider BuildSlider(float x, float y, float w)
        {
            var area = UiKit.Rect("CtxSlider", _manage);
            UiKit.BoxAt(area, x, y, w, 22f);
            var bg = UiKit.MakeImage("Bg", area, BgTrack, true);
            UiKit.Stretch(bg, 0f, 0f, 6f, 6f);
            var fillArea = UiKit.Rect("FillArea", area);
            UiKit.Stretch(fillArea, 0f, 0f, 6f, 6f);
            var fill = UiKit.MakeImage("Fill", fillArea, BgOn, false);
            fill.anchorMin = new Vector2(0f, 0f);
            fill.anchorMax = new Vector2(0f, 1f);
            fill.pivot = new Vector2(0f, 0.5f);
            fill.sizeDelta = new Vector2(0f, 0f);
            var handle = UiKit.MakeImage("Handle", area, new Color(0.30f, 0.30f, 0.30f, 1f), true);
            handle.anchorMin = new Vector2(0f, 0f);
            handle.anchorMax = new Vector2(0f, 1f);
            handle.pivot = new Vector2(0.5f, 0.5f);
            handle.sizeDelta = new Vector2(18f, 0f);

            var s = area.gameObject.AddComponent<Slider>();
            s.direction = Slider.Direction.LeftToRight;
            s.minValue = _ctxMin;
            s.maxValue = _ctxMax;
            s.wholeNumbers = true;
            s.fillRect = fill;
            s.handleRect = handle;
            UiKit.BindF(s.onValueChanged, OnSlide, _log);
            return s;
        }

        private void OnSlide(float v)
        {
            if (_loading || _slider == null) return;
            int snapped = _ctxMin + ((int)v - _ctxMin) / _ctxStep * _ctxStep;
            if (snapped != (int)v) _slider.value = snapped;
            if (_vCtx != null) _vCtx.text = ModelEntry.KSize(snapped);
        }

        private void Select(int i)
        {
            if (i < 0 || i >= _models.Count) return;
            _sel = i;
            _adding = false;
            _armed = "";
            _clearKeyWanted = false;
            RebuildManager();
        }

        private void AddModel()
        {
            _adding = true;
            _armed = "";
            _clearKeyWanted = false;
            RebuildManager();
            _log("[ui] 新建一档：填好点「保存」才会落到大脑的清单里");
        }

        private void LoadForm()
        {
            _loading = true;
            var m = Editing;
            if (_iLabel != null) _iLabel.text = m != null ? m.Label : "";
            if (_iUrl != null) _iUrl.text = m != null ? m.BaseUrl : "";
            if (_iModel != null) _iModel.text = m != null ? m.Model : "";
            if (_iKey != null) _iKey.text = "";
            _fThinking = m != null && m.Thinking;
            _fEffort = m != null && m.Effort.Length > 0 ? m.Effort : "medium";
            _fVisible = m == null || m.Visible;
            _fNeedsKey = m == null || m.NeedsKey;
            if (_slider != null)
            {
                int cw = m != null && m.Context > 0 ? m.Context : (_ctxMin + _ctxMax) / 2;
                _slider.value = Mathf.Clamp(cw, _ctxMin, _ctxMax);
            }
            RefreshButtons();
            _loading = false;
        }

        private void ClearKey()
        {
            if (_iKey != null) _iKey.text = "";
            _clearKeyWanted = true;
            _note(_npc, "点「保存」后这一档的密钥会被清掉");
        }

        private static string Txt(InputField f)
        {
            return f == null || f.text == null ? "" : f.text.Trim();
        }

        private void Save()
        {
            var m = Editing;
            var entry = new Dictionary<string, object>
            {
                { "label", Txt(_iLabel) },
                { "base_url", Txt(_iUrl) },
                { "model", Txt(_iModel) },
                { "context_window", _slider != null ? (int)_slider.value : _ctxMin },
                { "thinking", _fThinking },
                { "thinking_effort", _fEffort },
                { "visible", _fVisible },
                { "needs_key", _fNeedsKey },
                { "custom", m == null ? true : m.Custom },
            };
            if (m != null && m.Id.Length > 0) entry["id"] = m.Id;
            string key = Txt(_iKey);
            if (key.Length > 0) entry["api_key"] = key;
            if (_clearKeyWanted) entry["clear_key"] = true;

            if (!_send(Protocol.ModelSave(_npc, entry)))
            {
                _note(_npc, "大脑没连上，这档没保存");
                return;
            }
            _clearKeyWanted = false;
            _log("[ui] 提交档位：" + entry["label"] + (m == null ? "（新建）" : "（改 " + m.Id + "）"));
        }

        private string DeleteLabel()
        {
            var m = Editing;
            if (m == null) return "删除";
            return _armed == m.Id ? "再点一次确认删除" : "删除「" + m.Label + "」";
        }

        private void Delete()
        {
            var m = Editing;
            if (m == null) { _note(_npc, "先选中左边一档再删"); return; }
            if (_armed != m.Id)
            {
                _armed = m.Id;
                if (_delBtn != null)
                {
                    var t = _delBtn.GetComponentInChildren<Text>();
                    if (t != null) t.text = DeleteLabel();
                }
                _log("[ui] 删除待确认：" + m.Label);
                return;
            }
            if (!_send(Protocol.ModelDelete(_npc, m.Id)))
            {
                _note(_npc, "大脑没连上，删除没发出去");
                return;
            }
            _armed = "";
        }

        // ---- 公共件 ----
        private void ScrollInto(RectTransform parent, float x, float y, float w, float h,
                                out RectTransform content)
        {
            var box = UiKit.MakeImage("ScrollBox", parent, new Color(0.93f, 0.93f, 0.93f, 1f), true);
            UiKit.BoxAt(box, x, y, w, h);
            var scrollGo = UiKit.Rect("Scroll", box);
            UiKit.Stretch(scrollGo, 3f, 3f, 3f, 3f);
            var scroll = scrollGo.gameObject.AddComponent<ScrollRect>();
            scroll.horizontal = false;
            scroll.vertical = true;
            scroll.movementType = ScrollRect.MovementType.Clamped;
            scroll.scrollSensitivity = 24f;

            var viewport = UiKit.Rect("Viewport", scrollGo);
            UiKit.Stretch(viewport, 0f, 0f, 0f, 0f);
            viewport.gameObject.AddComponent<CanvasRenderer>();
            viewport.gameObject.AddComponent<RectMask2D>();

            var c = UiKit.Rect("Content", viewport);
            c.anchorMin = new Vector2(0f, 1f);
            c.anchorMax = new Vector2(1f, 1f);
            c.pivot = new Vector2(0.5f, 1f);
            c.anchoredPosition = Vector2.zero;
            scroll.content = c;
            content = c;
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
    }
}
