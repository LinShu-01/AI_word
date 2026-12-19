/// <summary>DramaCloseWatcher —— 用“剧情窗对象还在不在”决定还原时机。
///
/// 12-14 19:4x：动作逻辑结束 ≠ 玩家看到的对话/动画结束。
///   · 论道：`UnitActionRoleDiscovery.DiscoveryEnd()` 是空壳，逻辑回报永远不来。
///   · 双修：`OnEnd` 1.8s 就到，对话和动画还在播，跟着逻辑还原就抢在剧情前面。
/// 20:3x 真机返修：`EGameType.CloseUIEnd` 的 `uiName` 恒为空串（事件确实来了，
/// 但我按 `IndexOf("Drama")` 过滤后全被丢掉，只剩 25s 保底，玩家以为永远不还原）。
/// 不再信这个字段：直接每 0.2s 看 `UIDramaBase` 是否 `activeInHierarchy`：
/// 先看到窗出现，窗消失（= 对话/关窗动画播完）才允许面板还原。
/// `CloseUIEnd` 继续订阅只作旁证日志；25s/100s 保底兜底，绝不永久卡小窗。
/// </summary>
using System;

namespace AIWord.GameAdapter
{
    internal static class DramaCloseWatcher
    {
        private const float AfterLogicalFallback = 25f;
        private const float AbsoluteFallback = 100f;
        private const float VisualPollSeconds = 0.2f;
        private const float ArmGraceSeconds = 2f;
        // 剧情窗关掉后，结果框可能隔一会儿才弹。这段观察期宁可偏长：晚还原一两秒可接受，
        // 抢在确认框前还原会盖住"确定"按钮 —— 那是用户反复抱怨的病根。
        private const float ResultBoxGrace = 2.5f;

        private static Action<string> _log;
        private static Il2CppSystem.Action<ETypeData> _handler;
        private static Action _onUiClose;
        private static string _label = "";
        private static bool _installed, _armed, _closed, _logicalEnded, _seenVisible;
        // 21:0x：行动是两段 UI —— 剧情对话（UIDramaBase）关掉后才弹带“确定”的结果框。
        // 只盯第一段会在结果框前抢跑。这里记下"行动前的开窗基线"，之后所有新开的窗
        // （结果框/奖励框等）都算流程还在走，全部关掉才允许还原。
        private static string[] _uiBaseline = new string[0];
        private static bool _seenExtraUi, _extraUiLogged;
        private static float _dramaGoneAt = -1f;
        // 12-16：最近一次"还看见剧情窗/结果确认窗"的时刻。两条关闭分支统一按它算稳定期——
        // 结果框关掉后也可能有分段对话/后续确认窗陆续冒出，只有静默够久才真还原。
        private static float _lastBusyAt = -1f;
        private static float _armedAt = -1f, _logicalAt = -1f;
        private static float _lastVisualCheckAt = -1f, _lastUiCloseAt = -1f;
        private static int _lastVisibleCount = -1;
        private static float _firstTry, _lastTry;
        private static bool _warned;

        /// <summary>聊天面板是否还要保持压缩：动作在跑且剧情窗没关完就一直缩着。</summary>
        public static bool CompactNeeded { get { return _armed && !_closed; } }

        /// <summary>剧情对话已关、只剩结果/确认窗（= 结果已定，只等玩家点确认）。
        /// 给 NativeActionExecutor 用：完成标记永不置位时，靠它提前收尾，
        /// 别让玩家干等 90 秒（2026-12-16 真机：NPC 拒绝的论道就这么卡了 90s）。</summary>
        public static bool DialogueClosed { get { return _armed && !_closed && _seenExtraUi; } }

        /// <summary>动作启动即武装。onUiClose = 剧情窗关完但逻辑回报缺席时补发的一次回报（幂等）。</summary>
        public static void Arm(string label, Action<string> log, Action onUiClose)
        {
            _log = log ?? delegate { };
            _label = label ?? "";
            _onUiClose = onUiClose;
            _armed = true;
            _closed = false;
            _logicalEnded = false;
            _seenVisible = false;
            _seenExtraUi = false;
            _extraUiLogged = false;
            _dramaGoneAt = -1f;
            _lastBusyAt = -1f;
            object ui = NpcProbe.Static("ui");
            _uiBaseline = ui == null ? new string[0] : (AIWord.InputGateProbe.OpenNames(ui) ?? new string[0]);
            _armedAt = UnityEngine.Time.realtimeSinceStartup;
            _logicalAt = -1f;
            _lastVisualCheckAt = -1f;
            _lastUiCloseAt = -1f;
            _lastVisibleCount = -1;
            EnsureInstalled();
            _log("[drama] 等剧情窗消失（" + _label + "）才还原面板，保底 "
                 + AfterLogicalFallback.ToString("F0") + "s/" + AbsoluteFallback.ToString("F0") + "s");
        }

        /// <summary>逻辑结束（OnEnd/轮询）只记时间，不许直接还原面板。</summary>
        public static void LogicalEnd(string label)
        {
            if (!_armed || _closed || _logicalEnded) return;
            if (!string.IsNullOrEmpty(label) && label != _label) return;
            _logicalEnded = true;
            _logicalAt = UnityEngine.Time.realtimeSinceStartup;
            _log("[drama] 「" + _label + "」逻辑结束，继续等剧情窗关完（最多 "
                 + AfterLogicalFallback.ToString("F0") + "s）");
        }

        /// <summary>每帧调用：补装事件 + 场景检测 + 两条保底。</summary>
        public static void Tick()
        {
            EnsureInstalled();
            if (!_armed || _closed) return;
            float now = UnityEngine.Time.realtimeSinceStartup;
            if (now - _lastVisualCheckAt >= VisualPollSeconds)
            {
                _lastVisualCheckAt = now;
                int visible = CountVisibleDrama();
                string[] extra = ExtraUiSinceBaseline();
                // 12-16：剧情窗还在 或 还有结果/确认窗开着，都算"流程还在走"。
                // 只要任一成立就刷新 _lastBusyAt；这样分段对话/后续确认窗陆续冒出时，
                // 稳定期从最后一次看到窗重新算，绝不抢在玩家眼前还原。
                bool busy = visible > 0 || extra.Length > 0;
                if (busy)
                {
                    _lastBusyAt = now;
                    // 又冒出新窗 = 流程还在走，静默计时作废重来（分段对话的关键：
                    // 剧情窗关→结果框冒出→结果框关，三段里任何一段都不该提前还原）。
                    _dramaGoneAt = -1f;
                }

                if (visible > 0)
                {
                    _seenVisible = true;
                    if (visible != _lastVisibleCount)
                        _log("[drama] 场景里有 " + visible + " 个可见剧情窗，聊天继续缩着");
                    _lastVisibleCount = visible;
                }
                else if (extra.Length > 0)
                {
                    _seenExtraUi = true;
                    // 只打一次：告诉真机"结果框还开着所以没还原"，以后可据此认窗名。
                    if (!_extraUiLogged)
                    {
                        _extraUiLogged = true;
                        _log("[drama] 剧情对话已关，但结果/确认窗还开着（" + string.Join(",", extra)
                             + "）→ 聊天继续缩着");
                    }
                }

                // 两条分支统一：先看到过剧情窗、过了武装缓冲、且已静默够 ResultBoxGrace 才还原。
                // 旧版结果框一关就立刻 Close（零稳定期），玩家对话还在播面板已抢先长回（12-16 真机）。
                if (!busy && _seenVisible && now - _armedAt >= ArmGraceSeconds)
                {
                    if (_dramaGoneAt < 0f) _dramaGoneAt = now;
                    if (now - _dramaGoneAt >= ResultBoxGrace)
                    {
                        if (_seenExtraUi)
                            Close("剧情窗与结果确认窗都已关（静默 " + ResultBoxGrace.ToString("F1") + "s）");
                        else
                            Close("剧情窗已消失且无结果确认窗（静默 " + ResultBoxGrace.ToString("F1") + "s）");
                        return;
                    }
                }
            }
            if (_logicalEnded && now - _logicalAt >= AfterLogicalFallback) Close("逻辑结束保底");
            else if (now - _armedAt >= AbsoluteFallback) Close("动作启动保底");
        }

        /// <summary>面板还原后复位，防下一次动作读到上一轮状态。事件订阅是全局的，不撤。</summary>
        public static void Release()
        {
            _armed = false;
            _closed = false;
            _logicalEnded = false;
            _seenVisible = false;
            _seenExtraUi = false;
            _extraUiLogged = false;
            _dramaGoneAt = -1f;
            _lastBusyAt = -1f;
            _uiBaseline = new string[0];
            _onUiClose = null;
            _label = "";
            _armedAt = -1f;
            _logicalAt = -1f;
            _lastVisualCheckAt = -1f;
            _lastUiCloseAt = -1f;
            _lastVisibleCount = -1;
        }

        /// <summary>行动开始后新冒出来的窗名（结果框/奖励框等）。g.ui.allUI 的键就是窗名，
        /// 用行动前的基线做差，常驻窗和我们自己的面板窗排除掉，剩下的就是"流程还没走完"的证据。</summary>
        private static string[] ExtraUiSinceBaseline()
        {
            object ui = NpcProbe.Static("ui");
            if (ui == null) return new string[0];
            string[] now = AIWord.InputGateProbe.OpenNames(ui) ?? new string[0];
            var extra = new System.Collections.Generic.List<string>();
            for (int i = 0; i < now.Length; i++)
            {
                string n = now[i];
                if (string.IsNullOrEmpty(n)) continue;
                bool inBase = false;
                for (int j = 0; j < _uiBaseline.Length; j++)
                    if (string.Equals(_uiBaseline[j], n, StringComparison.Ordinal)) { inBase = true; break; }
                if (inBase) continue;
                // 我们自己的聊天/门控窗不算游戏流程
                if (n.IndexOf("AIWord", StringComparison.OrdinalIgnoreCase) >= 0) continue;
                extra.Add(n);
            }
            return extra.ToArray();
        }

        private static int CountVisibleDrama()
        {
            try
            {
                var all = UnityEngine.Object.FindObjectsOfType<UIDramaBase>();
                if (all == null) return 0;
                int n = 0;
                for (int i = 0; i < all.Length; i++)
                {
                    var ui = all[i];
                    if (ui == null || ui.gameObject == null) continue;
                    if (ui.gameObject.activeInHierarchy) n++;
                }
                return n;
            }
            catch (Exception e)
            {
                if (!_warned)
                {
                    _warned = true;
                    _log?.Invoke("[drama] 剧情窗场景检测失败，退回保底：" + e.GetType().Name + ": " + e.Message);
                }
                return 0;
            }
        }

        private static void EnsureInstalled()
        {
            if (_installed) return;
            float now = UnityEngine.Time.time;
            if (_firstTry <= 0f) _firstTry = now;
            if (now - _firstTry > 300f) return;
            if (now - _lastTry < 1f) return;
            _lastTry = now;
            try
            {
                System.Action<ETypeData> act = OnCloseUiEnd;
                _handler = act;
                g.events.On(EGameType.CloseUIEnd, _handler, 0, false);
                _installed = true;
                _log?.Invoke("[drama] 已挂 CloseUIEnd（只作旁证，uiName 真机恒空，不拿它判还原）");
            }
            catch (Exception e)
            {
                if (!_warned)
                {
                    _warned = true;
                    _log?.Invoke("[drama] CloseUIEnd 还没就绪，稍后重试：" + e.Message);
                }
            }
        }

        private static void OnCloseUiEnd(ETypeData e)
        {
            if (!_armed || _closed) return;
            float now = UnityEngine.Time.realtimeSinceStartup;
            if (now - _lastUiCloseAt < 0.3f) return;   // 成对事件，别刷日志
            _lastUiCloseAt = now;
            string name = "";
            try
            {
                object uiType = NpcProbe.Member(e, "uiType");
                name = uiType == null ? "" : (NpcProbe.Member(uiType, "uiName") as string ?? "");
            }
            catch { }
            _log?.Invoke("[drama] CloseUIEnd uiName=\"" + name + "\"（" + _label + "，旁证不判还原）");
        }

        private static void Close(string why)
        {
            if (!_armed || _closed) return;
            bool hadLogical = _logicalEnded;
            _closed = true;
            _logicalEnded = true;
            _log("[drama] 剧情窗已关（" + why + "）→ 聊天面板可还原");
            if (!hadLogical && _onUiClose != null)
            {
                // 论道的 DiscoveryEnd 是空壳，逻辑回报永远不来：UI 关完就是唯一真结束点，补发一次。
                try { _onUiClose(); }
                catch (Exception e) { _log("[drama] 补发结束回报炸了（已吞）：" + e.Message); }
            }
        }
    }
}
