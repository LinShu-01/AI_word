/// <summary>输入栏上方的礼物附件胶囊：像聊天软件附文件那样，选完先挂着，配话后一起发。
/// 只有一个 × 按钮：点了清掉整份草稿，不会“点了没反应”。
/// </summary>
using System;
using UnityEngine;
using UnityEngine.UI;

namespace AIWord
{
    internal sealed class GiftAttachPreview
    {
        private readonly Action<string> _log;
        private readonly Action _onRemove;
        private RectTransform _root;
        private Text _text;

        internal bool HasDraft { get { return _root != null && _root.gameObject.activeSelf; } }

        internal GiftAttachPreview(RectTransform parent, float x, float y, float w,
                                   Font font, Theme theme, Action<string> log, Action onRemove)
        {
            _log = log;
            _onRemove = onRemove;
            var bg = theme.Surface;
            _root = UiKit.MakeImage("GiftAttach", parent, bg, true);
            UiKit.BoxAt(_root, x, y, w, 28f);
            UiKit.Edge("GiftAttach", _root, theme.InkDim, 1f);
            _text = UiKit.MakeText("Label", _root, "", 13f, theme.Ink,
                                   TextAnchor.MiddleLeft, font, false);
            UiKit.BoxAt(_text.GetComponent<RectTransform>(), 8f, 2f, w - 46f, 24f);
            var xbtn = UiKit.MakeButton("Remove", _root, bg, theme.Ink, "×", font,
                delegate { _onRemove?.Invoke(); }, log, 0);
            UiKit.BoxAt(xbtn.GetComponent<RectTransform>(), w - 34f, 2f, 26f, 24f);
            _root.gameObject.SetActive(false);
        }

        internal void Refresh(GiftPickerPanel picker)
        {
            if (_root == null || picker == null) return;
            bool has = picker.Draft.Count > 0;
            _root.gameObject.SetActive(has);
            if (has) _text.text = "[礼] " + picker.Summary() + "（回车随话一起发）";
        }

        internal void Hide() { if (_root != null) _root.gameObject.SetActive(false); }
    }
}
