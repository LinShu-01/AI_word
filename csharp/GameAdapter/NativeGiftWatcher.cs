/// <summary>原生赠礼旁路：玩家自己在游戏人物面板里点「赠送」并办完后，让 NPC 的 AI 回应这笔礼。
///
/// 我们不启动也不改这个动作，只挂 OnEnd 读客观结果（receiveProps/refuseProps）。
/// 我方自建选物面板走的是 DelProps/AddProps，不经过 UnitActionRoleGive，所以两条不会双触发。
/// 补丁逐个 try：方法不存在/装不上只留日志，不影响游戏动作和聊天面板。
/// </summary>
using System;
using System.Reflection;
using HarmonyLib;

namespace AIWord.GameAdapter
{
    internal static class NativeGiftWatcher
    {
        private const string HarmonyId = "AIWord.NativeGiftWatcher";
        private static global::HarmonyLib.Harmony _harmony;
        private static bool _installed;
        private static Action<string> _send;
        private static Action<string> _log;

        internal static void SetSender(Action<string> send) { _send = send; }

        internal static void Install(Action<string> log)
        {
            _log = log;
            if (_installed) return;
            try
            {
                MethodInfo target = typeof(UnitActionRoleGive).GetMethod(
                    "OnEnd", BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance);
                if (target == null)
                {
                    log?.Invoke("[gift] 原生赠礼钩子没装上：这个版本没有 UnitActionRoleGive.OnEnd（旁路跳过）");
                    return;
                }
                var post = typeof(NativeGiftWatcher).GetMethod("OnEnd",
                    BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Static);
                _harmony = new global::HarmonyLib.Harmony(HarmonyId);
                _harmony.Patch(target, null, new HarmonyMethod(post));
                _installed = true;
                log?.Invoke("[gift] 原生赠礼旁路已挂（只观察，不改动作）");
            }
            catch (Exception e)
            {
                log?.Invoke("[gift] 原生赠礼旁路安装失败（不影响赠送功能）：" + e.Message);
            }
        }

        internal static void Uninstall()
        {
            if (!_installed || _harmony == null) return;
            try
            {
                MethodInfo target = typeof(UnitActionRoleGive).GetMethod(
                    "OnEnd", BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance);
                if (target != null) _harmony.Unpatch(target, HarmonyPatchType.Postfix, HarmonyId);
            }
            catch (Exception e) { _log?.Invoke("[gift] 原生赠礼旁路撤销失败：" + e.Message); }
            _harmony = null;
            _installed = false;
        }

        private static void OnEnd(object __instance)
        {
            try { Observe(__instance as UnitActionRoleGive); }
            catch (Exception e) { _log?.Invoke("[gift] 原生赠礼观察失败（忽略）：" + e.Message); }
        }

        private static void Observe(UnitActionRoleGive act)
        {
            if (act == null || _send == null) return;
            object to = PropsProbe.Get(act, "toUnit");
            object player = NpcProbe.PlayerUnit();
            if (to == null || player == null) return;
            string toId = Convert.ToString(PropsProbe.Get(PropsProbe.Get(to, "data"), "unitID") ?? "");
            string playerId = Convert.ToString(PropsProbe.Get(PropsProbe.Get(player, "data"), "unitID") ?? "");
            // 收礼方是玩家 = NPC→玩家：不是玩家手动赠送，不归这条旁路管
            if (toId.Length > 0 && toId == playerId) return;
            string name = Convert.ToString(PropsProbe.Call(
                PropsProbe.Get(PropsProbe.Get(PropsProbe.Get(to, "data"), "unitData"), "propertyData"),
                "GetName") ?? "");
            if (string.IsNullOrEmpty(name)) return;

            int got = Append(PropsProbe.Get(act, "receiveProps"), true);
            int refused = Append(PropsProbe.Get(act, "refuseProps"), false);
            string summary = got == 0 && refused == 0
                ? "玩家当面赠了你物品（游戏已办结，明细读不到）"
                : "玩家当面赠你物品：已收下 " + got + " 件、婉拒 " + refused + " 件";
            _send(Protocol.NativeGiftDone(name, summary, toId));
            _log?.Invoke("[gift] 原生赠礼收口 → " + name + " ｜ " + summary);
        }

        private static int Append(object list, bool accepted)
        {
            int n = 0;
            try
            {
                int size = PropsProbe.Size(list);
                for (int i = 0; i < size; i++)
                {
                    object p = PropsProbe.Call(list, "get_Item", i);
                    if (p == null) continue;
                    n += Math.Max(1, Convert.ToInt32(PropsProbe.Get(p, "propsCount") ?? 1));
                }
            }
            catch { }
            return n;
        }
    }
}
