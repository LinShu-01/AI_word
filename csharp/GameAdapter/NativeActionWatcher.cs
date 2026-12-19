/// <summary>NativeActionWatcher —— 原生动作结束钩子（Harmony patch `UnitActionRole*.OnEnd`）。
///
/// 为什么需要它：NPC 不能在动作面板弹出那一刻就表态（会和面板结果打脸，
/// 真机现象是"聊天里答应、论道界面拒绝"），但也不能一直不说话（玩家觉得卡死）。
/// 唯一正确的开口时机是**动作真正结束**之后 —— 那就是 OnEnd。
///
/// 实现依据（agent_loop `tools/UnitActionHooks.cs`，同游戏同版本、真机常跑）：
///   · UnitActionRoleDiscovery/Trains/Drill/Invite 都有 OnEnd()；
///   · OnEnd 在玩家选完/游戏判定完之后才触发，此时结局字段已落定；
///   · **Postfix 里必须吞异常** —— 抛出去会顺着游戏自己的动作结束链往上炸，
///     导致动作"结束不掉"，游戏停在"等待行动"，世界输入被门控（agent_loop 12-12 实机踩过）；
///   · **挂之前必须判 AccessTools.Method 是否为 null** —— 给没有 OnEnd 的类挂补丁
///     会让 Harmony 抛 Undefined target method，直接打断 ModMain.Init
///     （真机：HUD/通讯录/快捷键全没）。
///
/// 本模块只做"通知"，不读结局字段：`ok` 只代表引擎受理，不代表对方答应。</summary>
using System;
using System.Collections.Generic;
using System.Reflection;
using HarmonyLib;

namespace AIWord.GameAdapter
{
    internal static class NativeActionWatcher
    {
        private sealed class Pending
        {
            public string NpcId;
            public Action<string, string, bool, Dictionary<string, object>> OnEnded;
            /// <summary>结局字段读取器：钩子触发时从动作实例抓客观字段（不解读胜负）。</summary>
            public Func<Dictionary<string, object>> ReadOutcome;
        }

        /// <summary>按动作显示名登记（"论道"…）。同一动作同时只挂一个（NativeActionExecutor 有 8 秒防连点）。</summary>
        private static readonly Dictionary<string, Pending> _pending
            = new Dictionary<string, Pending>();

        private static bool _installed;

        /// <summary>登记一个待结束的动作；OnEnd 触发时回调 onEnded(npcId, label, ok, outcome)。</summary>
        public static void Arm(string label, string npcId,
                               Action<string, string, bool, Dictionary<string, object>> onEnded,
                               Func<Dictionary<string, object>> readOutcome = null)
        {
            if (string.IsNullOrEmpty(label)) return;
            _pending[label] = new Pending { NpcId = npcId ?? "", OnEnded = onEnded, ReadOutcome = readOutcome };
        }

        /// <summary>撤销一个待结束登记。轮询兜底先判结束时调用它，避免游戏真 OnEnd 晚到时再回报一次
        /// （真机 12:41： Tick 12:41:34 报一次、OnEnd 12:41:39 又报一次，聊天出现两条"双修结束了"）。</summary>
        public static void Cancel(string label)
        {
            if (!string.IsNullOrEmpty(label)) _pending.Remove(label);
        }

        /// <summary>挂四个动作的 OnEnd。重复调用安全（只挂一次）。</summary>
        public static void Install(Action<string> log)
        {
            if (_installed) return;
            _installed = true;
            try
            {
                var harmony = new HarmonyLib.Harmony("aiword.nativeaction");
                var postfix = new HarmonyMethod(typeof(NativeActionWatcher)
                    .GetMethod(nameof(OnEndPostfix), BindingFlags.Static | BindingFlags.NonPublic));
                // ★ 论道（12-14 Cecil 实证）：这个类**没有 OnEnd**，
                //   OnEndCall 是基类委托式的，真机从不走 —— 所以旧版只能靠 12s 定时器催玩家收尾。
                //   真正的结束点是它自己的 DiscoveryEnd()（伴随 set_isDiscoveryComplete）。
                //   挂它 = 玩家按自己节奏走完剧情，游戏自己收尾时才回报，不催、不替玩家做决定。
                HookOne(harmony, typeof(UnitActionRoleDiscovery), "论道", postfix, log, "DiscoveryEnd");
                HookOne(harmony, typeof(UnitActionRoleTrains), "双修", postfix, log);
                HookOne(harmony, typeof(UnitActionRoleDrill), "切磋", postfix, log);
                HookOne(harmony, typeof(UnitActionRoleInvite), "邀约", postfix, log);
            }
            catch (Exception ex)
            {
                log?.Invoke("[NativeAction] 挂 OnEnd 钩子失败（动作仍可启动，只是没有结束回执）："
                            + ex.GetType().Name + ": " + ex.Message);
            }
        }

        private static void HookOne(HarmonyLib.Harmony harmony, Type type, string label,
                                    HarmonyMethod postfix, Action<string> log, string customMethod = null)
        {
            try
            {
                // 判空是硬要求：对没有目标方法的类挂补丁会让 Harmony 抛异常并打断整个 Init。
                // customMethod 用于那种结束点不叫 OnEnd 的动作 —— 论道就是 DiscoveryEnd
                // （Cecil 实证：它没有 OnEnd，OnEndCall 是基类委托、真机从不走）。
                var target = customMethod != null ? AccessTools.Method(type, customMethod) : null;
                if (target == null) target = AccessTools.Method(type, "OnEnd");
                if (target == null) target = AccessTools.Method(type, "OnEndCall");
                if (target == null)
                {
                    log?.Invoke("[NativeAction] " + type.Name + " 找不到结束方法 → 跳过"
                                + "（硬挂会让启动崩；该动作只能靠保底收尾）");
                    return;
                }
                harmony.Patch(target, postfix: postfix);
                log?.Invoke("[NativeAction] 已挂 " + type.Name + "." + target.Name + "（" + label + "）");
            }
            catch (Exception ex)
            {
                // 逐个 try：一个失败不能连带其它动作/整个启动。
                log?.Invoke("[NativeAction] 挂 " + type.Name + ".OnEnd 失败：" + ex.Message);
            }
        }

        private static void OnEndPostfix(object __instance)
        {
            // 必须吞异常：Postfix 抛出去会顺着游戏自己的动作结束链往上炸。
            try
            {
                string label = LabelOf(__instance);
                Pending p;
                if (label == null || !_pending.TryGetValue(label, out p)) return;
                _pending.Remove(label);
                Dictionary<string, object> outcome = null;
                try { outcome = p.ReadOutcome?.Invoke(); } catch { }
                try { p.OnEnded?.Invoke(p.NpcId, label, true, outcome); } catch { }
            }
            catch { }
        }

        private static string LabelOf(object inst)
        {
            if (inst == null) return null;
            switch (inst.GetType().Name)
            {
                case "UnitActionRoleDiscovery": return "论道";
                case "UnitActionRoleTrains": return "双修";
                case "UnitActionRoleDrill": return "切磋";
                case "UnitActionRoleInvite": return "邀约";
                default: return null;
            }
        }
    }
}
