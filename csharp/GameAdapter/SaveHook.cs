// 存档语义钩子：把"聊天记录什么时候算数"绑到游戏自己的存档上。
//
// 为什么放在 C#：游戏只在 g.events 上报 SaveData / IntoWorld，大脑进程看不到。
// 为什么手动/自动存档都发 SaveData：铜板口径是"游戏存了就算存了"（agent_loop 同款）。
// 读档/进世界发 IntoWorld：那一刻要把没固化的对话草稿丢掉，回到存档时刻。
//
// 两个事件各自 try、注册失败留日志但不崩启动（PLATFORM_NOTES §二.7）。
// 身份读不到时 world 留空：大脑那边只丢草稿、不换绑，等随后 npc_list 报身份再做换档。
using System;

namespace AIWord
{
    public sealed class SaveHook
    {
        private readonly BrainLink _link;
        private readonly Action<string> _log;
        private Il2CppSystem.Action<ETypeData> _saveHandler;
        private Il2CppSystem.Action<ETypeData> _intoHandler;
        private bool _installed;
        // 分开记：一条装上了、另一条失败过，重试时不能把已装上的再装一遍（会重复回调）。
        private bool _saveOk, _intoOk;
        private float _firstTry, _lastTry;
        private bool _saySaveFail, _sayIntoFail;   // 按时间节流：Tick 每帧都调，不能用帧数当上限

        public SaveHook(BrainLink link, Action<string> log)
        {
            _link = link;
            _log = log ?? delegate { };
        }

        public void Install()
        {
            if (_installed) return;
            _installed = true;
            Ensure();
        }

        /// <summary>
        /// 重试没挂上的那几条。**为什么需要**：本 MOD 在主界面就 Init，那时 `g.events`
        /// 还没就绪，`On(...)` 直接 NullReferenceException（真机 22:29:24 实测）——
        /// 而存档钩子挂在启动时只试一次，就等于"这一局永远不固化草稿"：玩家存了档，
        /// 聊天记录却全丢。所以由 `Runtime.Tick` 每隔一会儿补试，装上了就闭嘴。
        /// </summary>
        public void Ensure()
        {
            if (_saveOk && _intoOk) return;
            float now = UnityEngine.Time.time;
            if (_firstTry <= 0f) _firstTry = now;
            if (now - _firstTry > 300f) return;   // 5 分钟还没就绪就放弃，别无限刷日志
            if (now - _lastTry < 1f) return;      // 每秒最多试一次
            _lastTry = now;
            if (!_saveOk) TrySave();
            if (!_intoOk) TryInto();
            if (_saveOk && _intoOk) _log("[save] 钩子已就绪（存档固化 / 读档丢弃）");
        }

        private void TrySave()
        {
            try
            {
                System.Action<ETypeData> saveAct = OnSave;
                _saveHandler = saveAct;   // 隐式转 Il2CppSystem.Action（同 agent_loop 实证写法）
                g.events.On(EGameType.SaveData, _saveHandler, 0, false);
                _saveOk = true;
                _log("[save] 已挂存档钩子（SaveData → 固化聊天草稿）");
            }
            catch (Exception e)
            {
                _saveHandler = null;
                if (!_saySaveFail) { _saySaveFail = true; _log("[save] 存档钩子还没就绪，稍后重试：" + e.Message); }
            }
        }

        private void TryInto()
        {
            try
            {
                System.Action<ETypeData> intoAct = OnIntoWorld;
                _intoHandler = intoAct;
                g.events.On(EGameType.IntoWorld, _intoHandler, 0, false);
                _intoOk = true;
                _log("[save] 已挂进世界钩子（IntoWorld → 丢弃未固化草稿）");
            }
            catch (Exception e)
            {
                _intoHandler = null;
                if (!_sayIntoFail) { _sayIntoFail = true; _log("[save] 进世界钩子还没就绪，稍后重试：" + e.Message); }
            }
        }

        public void Uninstall()
        {
            if (!_installed) return;
            _installed = false;
            if (_saveHandler != null)
            {
                try { g.events.Off(EGameType.SaveData, _saveHandler); } catch { }
                _saveHandler = null;
            }
            if (_intoHandler != null)
            {
                try { g.events.Off(EGameType.IntoWorld, _intoHandler); } catch { }
                _intoHandler = null;
            }
            _log("[save] 存档/进世界钩子已撤");
        }

        private void OnSave(ETypeData e)
        {
            Send(Protocol.SaveHappened(PlayerId()), "存档");
        }

        private void OnIntoWorld(ETypeData e)
        {
            Send(Protocol.LoadHappened(PlayerId()), "进世界");
        }

        private void Send(string frame, string what)
        {
            if (_link == null || !_link.IsUp)
            {
                // 断连时存档钩子就丢了这一次——可见日志留痕，别假装固化过。
                _log("[save] " + what + "事件到了但大脑没连上 → 本次草稿没固化（下次存档会一起带）");
                return;
            }
            bool ok = _link.Send(frame);
            _log("[save] " + what + "事件 → 大脑 " + (ok ? "已送达" : "发送失败"));
        }

        /// <summary>玩家 unitID = 存档身份，与 NpcProbe.Collect 同口径。读不到留空串。</summary>
        private static string PlayerId()
        {
            try
            {
                object world = NpcProbe.Static("world");
                if (world == null) return "";
                object player = NpcProbe.Member(world, "playerUnit");
                if (player == null) return "";
                object data = NpcProbe.Member(player, "data");
                if (data == null) return "";
                object ud = NpcProbe.Member(data, "unitData");
                if (ud == null) return "";
                return NpcProbe.Member(ud, "unitID") as string ?? "";
            }
            catch
            {
                return "";
            }
        }
    }
}
