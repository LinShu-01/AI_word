/// <summary>
/// ChoiceBuffer —— 玩家在游戏原生剧情面板里点的选项文字缓冲（纯逻辑，无 Unity 依赖，harness 可测）。
///
/// 为什么存在：功能盒要给 NPC "同意/拒绝"的真反馈，正确做法不是读 isComplete 字段猜结论
/// （来源项目踩过 isInviteComplete 把接受误判成拒绝），而是捕获玩家**实际点的选项原文**
/// （"一同论道" / "没兴趣"），原样喂给 AI，由 AI 自己演绎。程序只采集，不下结论。
///
/// 生命周期靠 Arm/Take 严格配对，天然杜绝串台：
///   · 动作启动成功 → Arm()，清空上一轮残留、武装；
///   · 动作结束 → Take() 取走本轮选项并**立即清空+解除武装**（幂等，取一次就没了）。
/// 没 Arm 时的 Note 全部丢弃 ⇒ 玩家平时点游戏剧情选项不会污染缓冲。
/// 没点过任何选项 → Take 返回空串，行为与旧版一致（向后兼容）。
/// </summary>
using System.Collections.Generic;

namespace AIWord.GameAdapter
{
    internal sealed class ChoiceBuffer
    {
        private readonly List<string> _items = new List<string>();
        private bool _armed;
        private string _last = "";

        /// <summary>开始一轮：清掉上一轮残留并武装。重复 Arm 等于重新开一轮。</summary>
        public void Arm()
        {
            _items.Clear();
            _armed = true;
        }

        /// <summary>记一次点击。未武装 → 丢弃（游戏自己的剧情点击与本轮无关）。</summary>
        public void Note(string text)
        {
            if (!_armed) return;
            if (string.IsNullOrEmpty(text)) return;
            _items.Add(text);
        }

        /// <summary>取走本轮所有选项文字（按点击序，去重相邻重复），随后清空并解除武装。
        /// 无选项 → 空串。取两次第二次必空（幂等）。</summary>
        public string Take()
        {
            if (!_armed) return "";
            _armed = false;
            if (_items.Count == 0) { _items.Clear(); return ""; }
            var parts = new List<string>();
            foreach (var s in _items)
            {
                if (parts.Count == 0 || parts[parts.Count - 1] != s) parts.Add(s);
            }
            _items.Clear();
            _last = string.Join(" / ", parts.ToArray());
            return _last;
        }

        /// <summary>诊断用：最近一次 Take 的内容（不清状态）。</summary>
        public string Last { get { return _last; } }
        public bool Armed { get { return _armed; } }
        public int Count { get { return _items.Count; } }
    }
}
