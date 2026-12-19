/// <summary>赠送选物面板：像游戏背包那样选物品（图标 + 品质 + 持有数），带搜索/分类/数量/翻页。
///
/// 为什么自建：游戏原生赠送要求同格，离 NPC 远时按钮发灰；用户要"无视距离"。
/// 为什么不用 ScrollRect：12-12 平台笔记第 1 条，运行时不渲染；这里固定 4×3 宫格 + 翻页。
/// 格子/页签池化复用（Destroy 同帧重建会留幽灵）；RectTransform 一律走组件，不做显式下转型。
/// </summary>
using System;
using System.Collections.Generic;
using UnityEngine;
using UnityEngine.UI;

using AIWord.GameAdapter;

namespace AIWord
{
    internal sealed class GiftPickerPanel
    {
        private const int Cols = 4, Rows = 3, PageSize = Cols * Rows;
        private const float W = 720f, H = 560f;
        private static readonly string[] Cats = { "全部", "丹符", "秘籍", "战备", "材料", "道具", "特殊" };

        internal sealed class Pick
        {
            internal string Name = "";
            internal int Grade;
            internal int Count;
            internal int Have;
            internal object PropsItem;
            internal object Props;
        }

        private sealed class Cell
        {
            internal RectTransform Root;
            internal Image Bg;
            internal RectTransform IconHost;
            internal GameObject Native;
            internal string NativeKey;
            internal Image Icon;
            internal Image Fallback;
            internal Text FallbackChar;
            internal Text Name, Have, Sel;
            internal Button Minus;
        }

        private readonly Action<string> _log;
        private readonly Font _font;
        private readonly Theme _theme;
        private readonly Action _onDone, _onCancel;
        private RectTransform _root;
        private readonly Cell[] _cells = new Cell[PageSize];
        private readonly PropsProbe.Row[] _slots = new PropsProbe.Row[PageSize];
        private readonly List<Button> _catBtns = new List<Button>();
        private readonly List<PropsProbe.Row> _rows = new List<PropsProbe.Row>();
        private readonly List<PropsProbe.Row> _view = new List<PropsProbe.Row>();
        private Text _head, _pager;
        private InputField _search, _qty;
        private Button _prev, _next;
        private int _page;
        private string _cat = "全部", _query = "", _activeName = "";

        internal readonly List<Pick> Draft = new List<Pick>();

        internal bool IsOpen { get { return _root != null && _root.gameObject.activeSelf; } }

        internal GiftPickerPanel(RectTransform parent, Font font, Theme theme,
                                 Action<string> log, Action onDone, Action onCancel)
        {
            _font = font;
            _theme = theme;
            _log = log;
            _onDone = onDone;
            _onCancel = onCancel;
            Build(parent);
        }

        internal string Summary()
        {
            int kinds = Draft.Count, pieces = 0;
            foreach (var p in Draft) pieces += p.Count;
            return "已选 " + kinds + " 种 " + pieces + " 件";
        }

        internal void ClearDraft() { Draft.Clear(); _activeName = ""; }

        /// <summary>换配色重建面板时把已选草稿接回来 —— 不能让玩家的选择悄悄消失。</summary>
        internal void RestoreDraft(List<Dictionary<string, object>> rows)
        {
            if (rows == null || rows.Count == 0) return;
            if (_rows.Count == 0) _rows.AddRange(PropsProbe.Snapshot(_log));
            foreach (var r in rows)
            {
                string name = "";
                int count = 1;
                object v;
                if (r.TryGetValue("item_name", out v)) name = Convert.ToString(v);
                if (r.TryGetValue("count", out v)) count = Convert.ToInt32(v);
                if (string.IsNullOrEmpty(name)) continue;
                var bag = _rows.Find(x => x.Name == name);
                if (bag == null || count < 1) continue;
                Draft.Add(new Pick
                {
                    Name = bag.Name, Grade = bag.Grade, Have = bag.Count,
                    Count = Math.Min(count, bag.Count), PropsItem = bag.PropsItem, Props = bag.Props
                });
            }
            RebuildView();
            Render();
        }

        internal List<Dictionary<string, object>> ToJson()
        {
            var outp = new List<Dictionary<string, object>>();
            foreach (var p in Draft)
            {
                // 图标键 + 品质随明细一起送：卡片回放时没有道具对象，只能靠这两个字符串
                // 到 C# 侧查内存 Sprite / 画品质色首字。大脑只透传，不解释这两个字段。
                var row = new Dictionary<string, object>
                {
                    { "item_name", p.Name }, { "count", p.Count },
                    { "icon", PropsIconLoader.KeyOf(p.PropsItem, p.Name) }, { "grade", p.Grade }
                };
                outp.Add(row);
            }
            return outp;
        }

        private Color CellBg { get { return _theme.Surface; } }
        private Color Ink { get { return _theme.Ink; } }
        private Color Dim { get { return _theme.InkDim; } }
        private Color Accent { get { return _theme.Accent; } }

        private Color GradeColor(int grade)
        {
            return Color.Lerp(Dim, Accent, Mathf.Clamp01(grade / 6f));
        }

        private void Build(RectTransform parent)
        {
            var root = UiKit.MakeImage("GiftPicker", parent, _theme.Panel, true);
            root.anchorMin = root.anchorMax = new Vector2(0.5f, 0.5f);
            root.pivot = new Vector2(0.5f, 0.5f);
            root.sizeDelta = new Vector2(W, H);
            // 位置方案 D：弹窗略靠下，让出聊天面板顶部，配合主面板左移后右侧详情完整露出。
            root.anchoredPosition = new Vector2(0f, -14f);
            _root = root;
            UiKit.Edge("GiftPicker", root, Dim, 2f);

            _head = UiKit.MakeText("Head", root, "选择要赠送的物品", 18f, Ink,
                                   TextAnchor.MiddleLeft, _font, false);
            UiKit.BoxAt(_head.GetComponent<RectTransform>(), 18f, 12f, 420f, 30f);
            var close = UiKit.MakeButton("Cancel", root, CellBg, Ink, "取消", _font,
                                         HideAndCancel, _log, 0);
            UiKit.BoxAt(close.GetComponent<RectTransform>(), W - 96f, 12f, 78f, 30f);

            _search = UiKit.MakeInput("Search", root, "搜物品名…", CellBg, _font,
                                      OnSearch, _log, 14f, 64, false);
            UiKit.BoxAt(_search.GetComponent<RectTransform>(), 18f, 50f, W - 190f, 32f);
            var clearQ = UiKit.MakeButton("ClearQ", root, CellBg, Ink, "清除", _font,
                delegate { if (_search != null) _search.text = ""; }, _log, 0);
            UiKit.BoxAt(clearQ.GetComponent<RectTransform>(), W - 160f, 50f, 66f, 32f);

            float catW = (W - 36f - 6f * (Cats.Length - 1)) / Cats.Length;
            for (int i = 0; i < Cats.Length; i++)
            {
                string cat = Cats[i];
                float x = 18f + i * (catW + 6f);
                var b = UiKit.MakeButton("Cat" + i, root, CellBg, Ink, cat, _font,
                    delegate { _cat = cat; _page = 0; RebuildView(); Render(); }, _log, 0);
                UiKit.BoxAt(b.GetComponent<RectTransform>(), x, 90f, catW, 30f);
                _catBtns.Add(b);
            }

            const float pad = 18f, gap = 10f, cellH = 98f;
            float cellW = (W - pad * 2f - gap * (Cols - 1)) / Cols;
            for (int i = 0; i < PageSize; i++)
            {
                int r = i / Cols, c = i % Cols;
                var box = UiKit.MakeImage("Slot" + i, root, CellBg, true);
                UiKit.BoxAt(box, pad + c * (cellW + gap), 130f + r * (cellH + gap), cellW, cellH);
                var btn = box.gameObject.AddComponent<Button>();
                btn.targetGraphic = box.GetComponent<Image>();
                int slot = i;   // for 的 i 是共享变量：不拷一份，十二格全会点中最后一格
                UiKit.Click(btn, delegate { PickSlot(slot); }, _log);

                var host = UiKit.Rect("IconHost", box);
                UiKit.BoxAt(host, cellW * 0.5f - 24f, 6f, 48f, 48f);
                var fb = UiKit.MakeImage("Fallback", host, Accent, false);
                UiKit.Stretch(fb, 2f, 2f, 2f, 2f);
                var fc = UiKit.MakeText("Ch", fb, "?", 20f, UiKit.InkOn(Accent),
                                        TextAnchor.MiddleCenter, _font, false);
                UiKit.Stretch(fc.GetComponent<RectTransform>(), 0f, 0f, 0f, 0f);
                var ico = UiKit.MakeImage("Icon", host, Color.white, false);
                UiKit.Stretch(ico, 2f, 2f, 2f, 2f);
                // MakeImage 返回的是 RectTransform，能开关的是它挂的 Image。
                ico.GetComponent<Image>().enabled = false;

                var nm = UiKit.MakeText("Name", box, "", 13f, Ink, TextAnchor.MiddleCenter, _font, false);
                UiKit.BoxAt(nm.GetComponent<RectTransform>(), 4f, 56f, cellW - 8f, 20f);
                var hv = UiKit.MakeText("Have", box, "", 11f, Dim, TextAnchor.MiddleCenter, _font, false);
                UiKit.BoxAt(hv.GetComponent<RectTransform>(), 4f, 74f, cellW - 8f, 16f);
                var sel = UiKit.MakeText("Sel", box, "", 12f, Accent, TextAnchor.MiddleCenter, _font, false);
                UiKit.BoxAt(sel.GetComponent<RectTransform>(), 4f, 78f, cellW - 32f, 16f);
                var minus = UiKit.MakeButton("Minus", box, CellBg, Ink, "−", _font,
                    delegate { DecSlot(slot); }, _log, 0);
                UiKit.BoxAt(minus.GetComponent<RectTransform>(), cellW - 28f, 76f, 24f, 20f);

                _cells[i] = new Cell
                {
                    Root = box, Bg = box.GetComponent<Image>(), IconHost = host,
                    Icon = ico.GetComponent<Image>(), Fallback = fb.GetComponent<Image>(),
                    FallbackChar = fc, Name = nm, Have = hv, Sel = sel, Minus = minus
                };
                minus.gameObject.SetActive(false);
                box.gameObject.SetActive(false);
            }

            float gridBottom = 130f + Rows * (cellH + gap) + 4f;
            _prev = UiKit.MakeButton("Prev", root, CellBg, Ink, "◀", _font,
                delegate { if (_page > 0) { _page--; Render(); } }, _log, 0);
            UiKit.BoxAt(_prev.GetComponent<RectTransform>(), 18f, gridBottom, 44f, 28f);
            _pager = UiKit.MakeText("Pager", root, "1/1", 13f, Dim, TextAnchor.MiddleCenter, _font, false);
            UiKit.BoxAt(_pager.GetComponent<RectTransform>(), 70f, gridBottom, 70f, 28f);
            _next = UiKit.MakeButton("Next", root, CellBg, Ink, "▶", _font,
                delegate { if ((_page + 1) * PageSize < _view.Count) { _page++; Render(); } }, _log, 0);
            UiKit.BoxAt(_next.GetComponent<RectTransform>(), 146f, gridBottom, 44f, 28f);

            _qty = UiKit.MakeInput("Qty", root, "件数↵", CellBg, _font, null, _log, 14f, 32, false);
            UiKit.BoxAt(_qty.GetComponent<RectTransform>(), 220f, gridBottom, 86f, 28f);
            var setQty = UiKit.MakeButton("SetQty", root, CellBg, Ink, "设为数量", _font, ApplyQty, _log, 0);
            UiKit.BoxAt(setQty.GetComponent<RectTransform>(), 312f, gridBottom, 100f, 28f);
            var clearAll = UiKit.MakeButton("ClearAll", root, CellBg, Ink, "清空", _font,
                delegate { ClearDraft(); if (_qty != null) _qty.text = ""; Render(); }, _log, 0);
            UiKit.BoxAt(clearAll.GetComponent<RectTransform>(), 420f, gridBottom, 72f, 28f);

            var done = UiKit.MakeButton("Done", root, Accent, UiKit.InkOn(Accent), "完成", _font,
                HideAndDone, _log, 2);
            UiKit.BoxAt(done.GetComponent<RectTransform>(), W - 132f, gridBottom, 114f, 28f);

            root.gameObject.SetActive(false);
        }

        internal void Show()
        {
            if (_root == null) { _log?.Invoke("[gift] 选物面板没建起来"); return; }
            PropsIconLoader.Reset();
            _rows.Clear();
            _rows.AddRange(PropsProbe.Snapshot(_log));
            _cat = "全部"; _query = ""; _page = 0; _activeName = "";
            if (_search != null) _search.text = "";
            if (_qty != null) _qty.text = "";
            RebuildView();
            _root.gameObject.SetActive(true);
            _root.SetAsLastSibling();
            Render();
            _log("[gift] 选物面板打开：" + _rows.Count + " 种物品");
        }

        internal void Hide()
        {
            if (_root != null) _root.gameObject.SetActive(false);
            // 面板失活后 EventSystem 仍指向里面的 InputField → 聊天框点不进字（agent_loop 实机坑）
            try
            {
                var es = UnityEngine.EventSystems.EventSystem.current;
                if (es != null) es.SetSelectedGameObject(null);
            }
            catch { }
        }

        internal void Reset()
        {
            for (int i = 0; i < _cells.Length; i++)
            {
                var c = _cells[i];
                if (c == null || c.Native == null) continue;
                try { UnityEngine.Object.Destroy(c.Native); } catch { }
                c.Native = null; c.NativeKey = "";
            }
            Hide();
        }

        private void HideAndDone() { Hide(); _onDone?.Invoke(); }
        private void HideAndCancel() { ClearDraft(); Hide(); _onCancel?.Invoke(); }

        private void OnSearch(string v)
        {
            _query = v ?? "";
            _page = 0;
            RebuildView();
            Render();
        }

        private void RebuildView()
        {
            _view.Clear();
            foreach (var r in _rows)
            {
                if (_cat != "全部" && PropsProbe.CategoryOf(r.Type) != _cat) continue;
                if (_query.Length > 0 && r.Name.IndexOf(_query, StringComparison.Ordinal) < 0) continue;
                _view.Add(r);
            }
        }

        private void PickSlot(int i)
        {
            var row = _slots[i];
            if (row == null) return;
            _activeName = row.Name;
            var pick = Find(row.Name);
            if (pick == null) Draft.Add(new Pick
            {
                Name = row.Name, Grade = row.Grade, Count = 1, Have = row.Count,
                PropsItem = row.PropsItem, Props = row.Props
            });
            else if (pick.Count < pick.Have) pick.Count++;
            if (_qty != null) _qty.text = (pick == null ? "1" : pick.Count.ToString());
            Render();
        }

        private void DecSlot(int i)
        {
            var row = _slots[i];
            if (row == null) return;
            var pick = Find(row.Name);
            if (pick == null) return;
            pick.Count--;
            if (pick.Count <= 0) Draft.Remove(pick);
            _activeName = row.Name;
            if (_qty != null) _qty.text = pick.Count > 0 ? pick.Count.ToString() : "";
            Render();
        }

        private void ApplyQty()
        {
            if (string.IsNullOrEmpty(_activeName)) { _log("[gift] 数量：先点一个物品"); return; }
            int v;
            if (_qty == null || !int.TryParse((_qty.text ?? "").Trim(), out v)) return;
            if (v <= 0) { Draft.Remove(Find(_activeName)); Render(); return; }
            var row = _rows.Find(r => r.Name == _activeName);
            if (row == null) return;
            var pick = Find(_activeName);
            if (pick == null) Draft.Add(new Pick
            {
                Name = row.Name, Grade = row.Grade, Count = Math.Min(v, row.Count), Have = row.Count,
                PropsItem = row.PropsItem, Props = row.Props
            });
            else pick.Count = Math.Min(v, pick.Have);
            Render();
        }

        /// <summary>回车确认数量：这版 InputField 没有 onSubmit，回车由 Painter 的全局按键入口转发过来。
        /// 选物面板是模态的——开着且数量框有内容，回车就该解释成"确认数量"，不能当聊天发送。
        /// 返回 true = 这次回车已被吃掉。焦点只写日志：真机上 isFocused 说过假话，不拿它当开关。
        /// 12-19 用户视频：输 100 按回车标题还是 2 件，只能去点「设为数量」。
        /// </summary>
        internal bool HandleEnter()
        {
            if (!IsOpen || _qty == null) return false;
            string text = (_qty.text ?? "").Trim();
            if (text.Length == 0) return false;   // 空框不抢聊天的回车
            bool focused = false;
            try { focused = _qty.isFocused; } catch { }
            _log("[gift] 回车确认数量：" + text + "（框焦点=" + focused + "，当前=" + _activeName + "）");
            ApplyQty();
            return true;
        }

        private Pick Find(string name)
        {
            foreach (var p in Draft) if (p.Name == name) return p;
            return null;
        }

        private void Render()
        {
            if (_root == null) return;
            int total = _view.Count;
            int pages = Mathf.Max(1, (total + PageSize - 1) / PageSize);
            if (_page >= pages) _page = pages - 1;
            if (_pager != null) _pager.text = (_page + 1) + "/" + pages;
            if (_prev != null) _prev.interactable = _page > 0;
            if (_next != null) _next.interactable = _page < pages - 1;
            if (_head != null) _head.text = "选择要赠送的物品（" + Summary() + "）";
            for (int i = 0; i < _catBtns.Count; i++)
                if (_catBtns[i] != null)
                    _catBtns[i].targetGraphic.color = Cats[i] == _cat
                        ? Color.Lerp(CellBg, Accent, 0.45f) : CellBg;

            for (int i = 0; i < PageSize; i++)
            {
                var c = _cells[i];
                int idx = _page * PageSize + i;
                var row = idx < total ? _view[idx] : null;
                _slots[i] = row;
                c.Root.gameObject.SetActive(row != null);
                if (row == null) continue;

                if (c.NativeKey != row.Name)
                {
                    if (c.Native != null) { try { UnityEngine.Object.Destroy(c.Native); } catch { } c.Native = null; }
                    c.Native = PropsIconLoader.TryNativeIcon(row.Props, c.IconHost, _log);
                    c.NativeKey = c.Native == null ? "" : row.Name;
                    if (c.Native != null)
                    {
                        var rt = c.Native.GetComponent<RectTransform>();
                        if (rt != null) { rt.anchorMin = Vector2.zero; rt.anchorMax = Vector2.one; rt.offsetMin = rt.offsetMax = Vector2.zero; }
                        // 12-18：送礼刚渲染出原生真图标的这一刻抠图落盘，卡片/历史回放按图标键读同一份。
                        PropsIconLoader.Remember(PropsIconLoader.KeyOf(row.PropsItem, row.Name), c.Native, _log);
                    }
                }
                bool native = c.Native != null;
                c.Icon.enabled = false;
                c.Fallback.enabled = !native;
                c.FallbackChar.enabled = !native;
                if (!native)
                {
                    var sp = PropsIconLoader.Get(row.PropsItem, row.Name, _log);
                    c.Icon.enabled = sp != null;
                    if (sp != null) c.Icon.overrideSprite = sp;
                    c.Fallback.enabled = sp == null;
                    c.FallbackChar.enabled = sp == null;
                    if (sp == null)
                    {
                        c.Fallback.color = GradeColor(row.Grade);
                        c.FallbackChar.text = row.Name.Length > 0 ? row.Name.Substring(0, 1) : "?";
                        c.FallbackChar.color = UiKit.InkOn(c.Fallback.color);
                    }
                }
                c.Name.text = row.Name.Length > 8 ? row.Name.Substring(0, 8) + "…" : row.Name;
                c.Name.color = GradeColor(row.Grade);
                c.Have.text = "持有 " + row.Count;
                var pick = Find(row.Name);
                int sel = pick == null ? 0 : pick.Count;
                c.Sel.text = sel > 0 ? "已选 ×" + sel : "";
                c.Sel.gameObject.SetActive(sel > 0);
                c.Minus.gameObject.SetActive(sel > 0);
                c.Bg.color = row.Name == _activeName ? Color.Lerp(CellBg, Accent, 0.30f) : CellBg;
            }
        }
    }
}
