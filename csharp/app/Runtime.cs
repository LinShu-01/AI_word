// 双手运行时的唯一启动路径。
//
// 为什么要把它从入口壳里拆出来：同一个 DLL 有两个被拉起的方式 ——
// MelonLoader 直接加载 Mods/ 下的它，官方桥（GGBH_MOD）反射 ModExportData 里的 {命名空间}.ModMain.Init()。
// 两条壳都调这里，行为就不会分叉（分叉过的项目最典型的病是"自测好的，别人装上没反应"）。
using System;
using UnhollowerRuntimeLib;   // AddComponent<T> 是 Unhollower 的扩展方法，少了它编译不过
using UnityEngine;

namespace AIWord
{
    public static class Runtime
    {
        private static Config _cfg;
        private static BrainLink _link;
        private static Painter _painter;
        private static FrameHook _hook;
        private static SaveHook _saveHook;
        private static GameObject _host;
        private static KeyCode _hotkey = KeyCode.F7;
        private static KeyCode _recover = KeyCode.None;
        private static string _blockUi = "Mask";
        private static bool _gateHeld;
        // 12-16：反复 F7 时每次装卸 3+5+1 个 Harmony 补丁是可见卡顿（真机日志 0.6s 一轮）。
        // 收起后先只关判据，宽限到期还没再开才真撤；正常玩游戏的帧里仍旧一个补丁都不留。
        private const float GatePatchGraceSeconds = 3f;
        private static float _gateUnpatchAt;
        private static bool _gatePatchesHeld;
        private static bool _hotkeyWorks = true;
        private static bool _booted;
        private static Action<string> _log = delegate { };

        /// <summary>Mono 钩子挂上了吗。挂了由它出帧；否则退回调用方自己的回调。</summary>
        public static bool HasHook { get { return _hook != null; } }
        public static bool IsBooted { get { return _booted; } }

        public static void Boot(string channel, Action<string> log)
        {
            if (_booted)
            {
                log("[mod] 已在运行（" + channel + " 再次触发 Init）→ 忽略，不重复起线程");
                return;
            }
            _booted = true;
            _log = log;
                PortraitService.Log = log;
                PortraitCache.Log = log;
                OrbSkin.Log = log;
                try
                {
                    string root = Application.dataPath + "/..";
                    _cfg = Config.Load(root + "/UserData/AIWord/config.json", log);
                    PortraitCache.SetDir(root + "/UserData/AIWord/portrait_cache");
                    // 四款悬浮球贴图目录（deploy 把 assets/orbs/*.png 投到这里；读不到就露纯色兜底球）
                    OrbSkin.SetDir(root + "/UserData/AIWord/orbs");
                    // 12-18 送礼图标落盘目录：送礼时抠游戏原生真图标存这里，卡片/历史回放按图标键读回。
                    AIWord.GameAdapter.PropsIconLoader.SetDir(root + "/UserData/AIWord/gift_icons");
                log("[mod] " + channel + " 通道启动，大脑 " + _cfg.Host + ":" + _cfg.Port + "，热键 " + _cfg.Hotkey);

                _link = new BrainLink(_cfg.Host, _cfg.Port);
                // 先探/拉大脑再起连线线程：端口空着且找到随包 exe 或 python+脚本就自己拉一个，
                // 拉不起来也只是多一行日志 —— BrainLink 自己会 3 秒一次重试连线。
                Launcher.TryStart(_cfg, root, log);
                _link.Start();
                _painter = new Painter(_link, _cfg, log, FontProbe.Find(log));
                if (!Enum.TryParse(_cfg.Hotkey, true, out _hotkey))
                {
                    _hotkey = KeyCode.F7;
                    log("[mod] 热键名认不出：" + _cfg.Hotkey + " → 用 F7");
                }
                _blockUi = string.IsNullOrEmpty(_cfg.BlockUi) ? "" : _cfg.BlockUi.Trim();
                // 认不出或留空 = 不绑键：MOD 只占热键那一个键位，泄漏交给 WorldInputGate 的看门狗自愈。
                _recover = KeyCode.None;
                if (!string.IsNullOrEmpty(_cfg.Recover) && !Enum.TryParse(_cfg.Recover.Trim(), true, out _recover))
                {
                    _recover = KeyCode.None;
                    log("[mod] 强清键名认不出：" + _cfg.Recover + " → 不绑（靠看门狗自动交还）");
                }
                log("[mod] 挡键窗口「" + (_blockUi.Length > 0 ? _blockUi : "（配置里留空 → 只走补丁）") + "」（面板开着就借，ESC 归我们），强清键 "
                    + (_recover == KeyCode.None ? "未绑定（自动交还）" : _recover.ToString()));
                // 存档语义钩子独立于面板：玩家不开面板也会存档/读档，聊天记录得跟着走。
                _saveHook = new SaveHook(_link, log);
                _saveHook.Install();
                // 功能盒"同意/拒绝真反馈"：挂游戏剧情选项点击，记玩家点的原文喂 AI。
                // 逐个 try——装不上只退回场面话，不影响启动（同 SaveHook 纪律）。
                try { AIWord.GameAdapter.DramaOptionCapture.Install(log); }
                catch (Exception e) { log("[mod] 选项捕获安装失败（不影响其它功能）：" + e.Message); }
                // 原生赠礼旁路：只观察玩家自己用游戏面板送完的结果，装不上不影响自建选物。
                try { AIWord.GameAdapter.NativeGiftWatcher.Install(log); }
                catch (Exception e) { log("[gift] 原生赠礼旁路没挂上（不影响赠送功能）：" + e.Message); }
                AttachHook();
                // 取键静音和滚轮拦截都绑在面板开合上（见 UpdateGate）：正常玩游戏的帧里不留补丁。
            }
            catch (Exception e)
            {
                log("[mod] 初始化失败：" + e.Message);
            }
        }

        /// <summary>
        /// 官方通道没有 OnGUI 回调，只能自己挂一个 MonoBehaviour。
        /// IL2CPP 下不先 ClassInjector 注册就 AddComponent 会失败 —— 教程里明确写了这条。
        /// </summary>
        private static void AttachHook()
        {
            try
            {
                UnhollowerRuntimeLib.ClassInjector.RegisterTypeInIl2Cpp<FrameHook>();
                _host = new GameObject("AIWordBridge");
                GameObject.DontDestroyOnLoad(_host);
                _host.hideFlags = HideFlags.HideAndDontSave;
                _hook = _host.AddComponent<FrameHook>();
                _log("[mod] 已挂 MonoBehaviour 钩子（Update）");
            }
            catch (Exception e)
            {
                _hook = null;
                _log("[mod] MonoBehaviour 钩子挂不上（" + e.Message + "）→ 退回 MelonLoader 的 OnGUI");
            }
        }

        /// <summary>设置页换键：只换内存里这一把，落盘由 Config.Patch 负责（重启也认）。</summary>
        public static void SetHotkey(KeyCode key, Action<string> log)
        {
            _hotkey = key;
            if (log != null) log("[mod] 热键已换 → " + key);
        }

        /// <summary>取键补丁的唯一判据（补丁方法在游戏的取键出口上，拿不到 Painter 实例）。</summary>
        public static bool IsTyping { get { return _painter != null && _painter.IsTyping; } }

        /// <summary>面板是否开着。给 WorldInputGate 看门狗当判据：面板开着时 Mask 是合法持有，
        /// 不是泄漏，绝不能当泄漏关掉（否则借来的门控 1.2 秒就被看门狗关了，键位漏回游戏）。</summary>
        public static bool IsOpen { get { return _painter != null && _painter.IsOpen; } }

        /// <summary>玩家是否表达了打字意图（点过输入框即武装）。焦点守卫的判据。</summary>
        public static bool WantsType { get { return _painter != null && _painter.WantsType; } }

        /// <summary>聊天输入框的 GameObject；守卫持有选中时持有的就是它。</summary>
        public static GameObject TypingFieldGo { get { return _painter != null ? _painter.TypingFieldGo : null; } }

        /// <summary>该对象是否属于我们面板（面板内部的选中变化要放行）。</summary>
        public static bool IsOurUi(GameObject go) { return _painter != null && _painter.IsOurUi(go); }

        /// <summary>滚轮拦截的唯一判据，理由同上：补丁跑在 CameraCtrl 上，拿不到 Painter 实例。</summary>
        public static bool WheelIsOurs { get { return _painter != null && _painter.WheelIsOurs(); } }

        /// <summary>轴拦截的判据：只看"指针在不在面板上"。它**不能**读滚轮值 ——
        /// 这条补丁正是拦在滚轮值的出口上，读了就等于自己把自己的开关关掉。</summary>
        public static bool PointerOnPanel { get { return _painter != null && _painter.PointerOnPanel(); } }

        private static long _wheelNext;
        /// <summary>面板开着时每 12 秒一行：装了没有、跳了几次。玩家报"滚轮还是双响"时，
        /// 这行就是第一手证据。面板收着不报：那时补丁本来就全撤了，报出来只会淹掉日志。</summary>
        public static void WheelBeat()
        {
            if (_painter == null || !_painter.IsOpen) return;
            long now = Environment.TickCount;
            if (now - _wheelNext < 0) return;
            _wheelNext = now + 12000;
            _log("[wheel] " + WorldWheelGate.Summary());
        }

        /// <summary>借门控的唯一入口，**每帧都调**：靠"状态一样就返回"来去重，所以异常路径
        /// （面板被销毁、存档切换）也会在这一帧把窗还回去 —— 泄漏的代价是玩家动不了。
        ///
        /// 口径是"面板开着"，不是"正在打字"：游戏只在**有窗登记着**的时候才不理 ESC，
        /// 而玩家要的是 ESC 归我们（收面板）。取键补丁那条仍按打字态走，别扩大 ——
        /// 它跳过的是游戏输入状态机里的方法，少跑一会儿是静音，一直不跑是事故。
        ///
        /// 补丁的挂载也走这里：面板开才挂、收就撤。真机计数说明游戏每秒要问六万多次取键出口，
        /// 关着面板还挂着补丁 = 玩家正常玩游戏的每一帧都在替我们的空判断付钱。
        /// </summary>
        public static void UpdateGate(bool open)
        {
            if (open == _gateHeld)
            {
                // 收起后每帧对齐宽限期：玩家连按 F7 时补丁不来回装卸，停手 3s 后统一撤净。
                if (!open && _gatePatchesHeld && Time.realtimeSinceStartup >= _gateUnpatchAt)
                    ReleaseGatePatches();
                return;
            }
            _gateHeld = open;
            if (open)
            {
                _gatePatchesHeld = true;
                InputMutePatch.SetOpen(true, _log);
                WorldWheelGate.SetOpen(true, _log);
                FocusGuard.SetOpen(true, _log);
                // 12-19 两全：降层后把面板的射线命中提到最前，解「详情盖聊天 vs 按钮能点」二选一。
                ClickPriority.SetOpen(true, _log);
                if (_blockUi.Length > 0) WorldInputGate.Hold(_blockUi, _log);
                return;
            }
            // 世界输入立刻还给玩家（判据全看各补丁自己的 _open），补丁本体留到宽限期末。
            InputMutePatch.SetOpen(false, _log, true);
            WorldWheelGate.SetOpen(false, _log, true);
            FocusGuard.SetOpen(false, _log, true);
            ClickPriority.SetOpen(false, _log, true);
            WorldInputGate.Release(_log);
            _gateUnpatchAt = Time.realtimeSinceStartup + GatePatchGraceSeconds;
            _log("[mod] 面板收起：输入判据已放行，补丁 " + GatePatchGraceSeconds.ToString("0")
                 + "s 后撤（连按 F7 不反复装卸）");
        }

        private static void ReleaseGatePatches()
        {
            _gatePatchesHeld = false;
            InputMutePatch.Uninstall(_log);
            WorldWheelGate.Uninstall(_log);
            FocusGuard.Uninstall();
            ClickPriority.Uninstall();
            _log("[mod] 面板收起已满 " + GatePatchGraceSeconds.ToString("0")
                 + "s，取键/滚轮/焦点/点击优先补丁已撤净");
        }

        public static void Tick()
        {
            if (_painter == null) return;
            if (_hotkeyWorks)
            {
                try
                {
                    if (Input.GetKeyDown(_hotkey)) _painter.Toggle();
                    // 想要一把手动后手就在配置里写 recover；默认不占键位。
                    if (_recover != KeyCode.None && Input.GetKeyDown(_recover)) WorldInputGate.ForceClear(_log);
                }
                catch (Exception e)
                {
                    if (_hotkeyWorks) _log("[mod] 旧版输入模块不可用，热键失效（面板保持显示）：" + e.Message);
                    _hotkeyWorks = false;
                }
            }
            _painter.Tick();
            // 存档钩子在主界面常挂不上（g.events 未就绪），这里补试；装上后每帧只是一次早退。
            if (_saveHook != null) _saveHook.Ensure();
            WheelBeat();
            // 看门狗独立于热键那条 try：旧版输入模块崩了也要能把借来的窗还回去。
            WorldInputGate.Heal(_log);
        }

        public static void Shutdown()
        {
            if (_link == null) return;
            _log("[mod] 断开大脑");
            if (_saveHook != null) { _saveHook.Uninstall(); _saveHook = null; }
            AIWord.GameAdapter.NativeGiftWatcher.Uninstall();
            AIWord.GiftCards.Clear();
            _link.Dispose();
            _link = null;
            Launcher.Stop(_log);           // 只收自己拉起的；玩家手动开的 braind 不动
            UpdateGate(false);               // 欠游戏的 CloseUI 要先还上，否则登记项跟着我们死
            ReleaseGatePatches();             // 宽限期作废：退出时一个补丁都不留在游戏身上
            if (_host != null) { try { GameObject.Destroy(_host); } catch { } _host = null; }
            _hook = null;
            _painter = null;
            _booted = false;
        }
    }
}
