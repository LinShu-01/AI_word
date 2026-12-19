/// <summary>NativeActionExecutor —— 原生动作启动执行器。
///
/// 路线 B：只打通「启动游戏内置功能」，不接「结局挂起」。
/// 点功能盒里的论道/双修/切磋/邀约 → 真启动游戏面板。
///
/// 实现来自 agent_loop 的 `csharp/tools/ActionTool.cs` + `NativeActionService.cs`
/// （同游戏同版本、真机常跑，MOD_Jgmg5L）。两条路，别混：
///   · 论道/双修 → AI 动作族：`new WorldUnitAIAction1037/1031 { toUnit = 目标 }`
///                  → `ai.Init(发起者)` → `action.Init(ai, 1, null)` → `action.ActionStart(cb)`
///   · 切磋/邀约 → 动作角色族：`new UnitActionRoleDrill/Invite(目标)`
///                  → `发起者.CreateAction(action, true)`
///
/// 两个硬约束（agent_loop 真机实锤，踩过）：
///   ① **绝不**在 `ActionStart` 之前调 `CreateActionInit()` —— ActionStart 内部自己创建
///      动作，先创建一次会让实例被创建两遍，撞 NRE（论道 100% 炸）。
///   ② `ActionStart` 的回调**不能传 null** —— 邀约系动作内部会直接调它，null 即 NRE。
///      论道/双修曾"容忍 null"，但既然 DelegateSupport 能转换，统一传真回调最安全。
///
/// 线程纪律：碰游戏对象（new / Init / ActionStart / CreateAction）必在主线程。
/// 见 PLATFORM_NOTES §三.9。</summary>
using System;
using UnhollowerRuntimeLib;

namespace AIWord.GameAdapter
{
    internal static class NativeActionExecutor
    {
        /// <summary>同一 (动作, NPC) 的重入冷却（秒）。防玩家连点叠加出多个动作实例。</summary>
        private const double StartCooldownSeconds = 8;

        /// <summary>结束判定兜底超时（秒）——**只在真实结束钩子没触发时才用**。
        ///
        /// 正常路径：论道挂 UnitActionRoleDiscovery.DiscoveryEnd（12-14 Cecil 实证这才是真结束点，
        /// 旧的 OnEndCall 是基类委托、真机从不走），双修/切磋/邀约挂自己的 OnEnd。
        /// 游戏真结束时钩子回报，玩家按自己节奏走剧情，程序绝不催。
        ///
        /// 保底存在的意义：万一钩子挂不上/游戏版本变了，不能让结局读不到、面板永远回不来。
        /// 12-14 真机教训：12s 太短，玩家还在论道剧情里读选项就被强行收尾，
        /// Take() 提前解除武装 → 玩家之后真点的选项全丢 → NPC 没拿到 player_choice
        /// 只能说场面话（"罢了，你心意未决"=替玩家判了拒绝），而游戏界面还没结束。
        /// 现在钩子是主路径，保底退到 90s 且只兜底（对齐 agent_loop DramaGate 超时口径）。</summary>
        private const double EndFallbackSeconds = 90.0;
        private static readonly System.Collections.Generic.Dictionary<string, double> _lastStart
            = new System.Collections.Generic.Dictionary<string, double>();

        /// <summary>等待结束的动作（论道的 OnEnd/OnEndCall 都不触发，只能靠轮询兜底）。</summary>
        private static string _pendLabel;
        private static string _pendNpc;
        private static double _pendStart;
        private static Action<string, string, bool, System.Collections.Generic.Dictionary<string, object>> _pendCb;
        /// <summary>本轮动作的键（lundao/dual/spar/invite），结束时按它挑结局字段读。</summary>
        private static string _pendActionKey;
        /// <summary>登记这次等待时的那个动作实例（= 当时的 _currentRole）。
        /// 被新动作顶掉时 _currentRole 已经换成新实例了：必须按**这一份**去读旧动作的结局，
        /// 否则旧动作拿到的是新动作的字段，而新实例又被清掉（12-18 21:38 真机：
        /// 上官惜雪的论道判成"动作从未创建、被拒"，回的是"论道没能开始——游戏没让现在做"）。</summary>
        private static object _pendRole;

        /// <summary>「玩家身上当前动作」的成员，运行时自动发现（不写死名字）。</summary>
        private static System.Reflection.MemberInfo _actionMember;
        private static double _lastSearchAt = -99;
        private static bool _actionProbed;
        private static bool _dumped;
        /// <summary>我们自己创建、交给游戏的那个动作实例。读它的 isComplete 判断第三层是否结束。
        /// 为什么不用玩家身上的对象：WorldUnitBase 上根本没有 action 字段（反编译实证）。</summary>
        private static object _currentRole;
        private static bool _probed2;
        /// <summary>这一轮是否**见到过**完成标记为真。完成标记只会 False→True，
        /// 不会反过来；所以我们读的那一刻可能是"还没置位"，用后一次的 False 覆盖前一次的真
        /// 会把成的事报成没成（12-14 真机：她应下了，窗口关闭时才读，读到 False）。</summary>
        private static bool _sawComplete;

        /// <summary>这一轮动作里，是否真的见过「玩家身上挂着动作」。
        /// 从没见过 = 游戏压根没开界面（NPC 秒拒）⇒ 必须报 ok=false，
        /// 否则会像真机那样：明明被拒，NPC 却说「结束了」（像答应了一样）。</summary>
        private static bool _sawAction;

        /// <summary>自动找出 WorldUnitBase 上「返回 UnitAction* 类型」的属性/字段。
        /// 为什么不在代码里写死名字：真机试过 `player.action` —— 找不到，轮询只能干等 60 秒硬兜底
        /// （日志：09:39:30 启动 → 09:40:30 才判定）。Unhollower 生成的包装类成员名无法靠猜，
        /// 只能按「类型名含 UnitAction、且此刻值非 null」去认。</summary>
        private static object CurrentAction(object player, Action<string> log)
        {
            try
            {
                var t = player.GetType();
                // 每秒最多重试一次：动作可能比首次调用晚挂到玩家身上，
                // 只搜一次会因为"那一刻刚好是 null"而永久放弃。
                if (_actionMember == null
                    && UnityEngine.Time.realtimeSinceStartup - _lastSearchAt > 1.0)
                {
                    _lastSearchAt = UnityEngine.Time.realtimeSinceStartup;
                    const System.Reflection.BindingFlags F =
                        System.Reflection.BindingFlags.Public | System.Reflection.BindingFlags.NonPublic
                        | System.Reflection.BindingFlags.Instance;
                    foreach (var p in t.GetProperties(F))
                    {
                        if (p.PropertyType.Name.IndexOf("UnitAction", StringComparison.Ordinal) < 0) continue;
                        try { if (p.GetValue(player) != null) { _actionMember = p; break; } } catch { }
                    }
                    if (_actionMember == null)
                    {
                        foreach (var fl in t.GetFields(F))
                        {
                            if (fl.FieldType.Name.IndexOf("UnitAction", StringComparison.Ordinal) < 0) continue;
                            try { if (fl.GetValue(player) != null) { _actionMember = fl; break; } } catch { }
                        }
                    }
                    log?.Invoke("[NativeAction] 搜索当前动作成员 → "
                                + (_actionMember == null ? "暂未找到（继续每秒试）" : _actionMember.Name));
                    // 一次性探针：把玩家身上所有 Action/Role 类型的成员打出来，
                    // 万一自动发现认错了（比如认到历史动作列表），这行日志能立刻看出来。
                    if (_actionMember == null && !_dumped)
                    {
                        _dumped = true;
                        log?.Invoke("[NativeAction] === 玩家身上 Action/Role 类型成员 ===");
                        foreach (var m in t.GetMembers(F))
                        {
                            string tn;
                            if (m is System.Reflection.PropertyInfo pi) tn = pi.PropertyType.Name;
                            else if (m is System.Reflection.FieldInfo fi) tn = fi.FieldType.Name;
                            else continue;
                            if (tn.IndexOf("Action", StringComparison.OrdinalIgnoreCase) < 0
                                && tn.IndexOf("Role", StringComparison.OrdinalIgnoreCase) < 0) continue;
                            log?.Invoke("[NativeAction]   " + m.MemberType + " " + m.Name + " : " + tn);
                        }
                    }
                }
                if (_actionMember is System.Reflection.PropertyInfo)
                    return ((System.Reflection.PropertyInfo)_actionMember).GetValue(player);
                if (_actionMember is System.Reflection.FieldInfo)
                    return ((System.Reflection.FieldInfo)_actionMember).GetValue(player);
            }
            catch (Exception ex)
            {
                log?.Invoke("[NativeAction] 读当前动作失败：" + ex.Message);
            }
            return null;
        }

        /// <summary>上一个启动的动作是否有「界面之外的收尾动画」。
        /// 有动画（如双修）必须 alpha=0 全隐形，否则我们的 Overlay canvas 会盖住动画；
        /// 只有界面的功能可以半透明共存，玩家还能看见聊天内容。</summary>
        public static bool LastHasAnimation { get; private set; }

        /// <summary>这一轮动作登记是否还在（= 游戏功能界面还占着第三层）。
        /// 12-14 真机教训：这里曾用“启动后 20 秒硬算不忙”，玩家在论道剧情里没操作就被 Painter
        /// 看门狗强制弹回聊天窗，正好撞上用户说的“等了一会刷的一下变回来”。
        /// 现在只看登记状态：真结束时钩子/本类 Tick 会清 _pendCb；钩子全丢也有 EndDecision 的
        /// 90 秒保底清，不会永久卡住。掐时间只许在 EndDecision 那一处做。</summary>
        public static bool IsBusy
        {
            get { return _pendCb != null; }
        }

        /// <summary>读动作实例的游戏完成标记。返回 -1 = 读不到（没有这个成员），0 = 未完成，1 = 已完成。
        /// 用三态而不是 bool：读不到和"未完成"必须区分开，否则会永远等下去。
        ///
        /// ★ 关键（真机 12-14 血泪）：只读基类 `isComplete` 会卡死 —— 论道那类的 isComplete 探针
        /// 实测一直是 0（游戏从不置 1），真正被游戏置位的是**专有标记** `isDiscoveryComplete`
        /// （双修 isTrainsComplete / 切磋 isDrillComplete / 邀约 isInviteComplete，Cecil 实证都是 bool 属性）。
        /// 所以按动作键优先读专有标记，基类 isComplete 只作兜底补充，任一为真即判完成。</summary>
        private static int ReadCompleteState(object act, string actionKey)
        {
            try
            {
                var t = act.GetType();
                const System.Reflection.BindingFlags F =
                    System.Reflection.BindingFlags.Public | System.Reflection.BindingFlags.NonPublic
                    | System.Reflection.BindingFlags.Instance;
                // 专有标记优先（游戏真正会置位的那个）：漏了它，论道就会一直卡在"未完成"。
                string own = null;
                switch (actionKey)
                {
                    case "lundao": own = "isDiscoveryComplete"; break;
                    case "dual":   own = "isTrainsComplete"; break;
                    case "spar":   own = "isDrillComplete"; break;
                    case "invite": own = "isInviteComplete"; break;
                }
                if (own != null)
                {
                    int v = ReadBoolMember(t, act, own, F);
                    if (v == 1) return 1;          // 专有标记已置位 → 完成
                    if (v == 0) return 0;          // 专有标记在但还没置位 → 未完成（别被基类误导）
                }
                // 专有标记读不到时，退回基类 isComplete / IsComplete。
                int baseV = ReadBoolMember(t, act, "isComplete", F);
                if (baseV == -1) baseV = ReadBoolMember(t, act, "IsComplete", F);
                return baseV;
            }
            catch { }
            return -1;
        }

        /// <summary>读一个 bool 成员（属性优先、字段兜底）。返回 -1 = 成员不存在/类型不符，0/1 = 值。</summary>
        private static int ReadBoolMember(System.Type t, object act, string name,
                                          System.Reflection.BindingFlags F)
        {
            try
            {
                var p = t.GetProperty(name, F);
                if (p != null && p.PropertyType == typeof(bool)) return (bool)p.GetValue(act) ? 1 : 0;
                var f = t.GetField(name, F);
                if (f != null && f.FieldType == typeof(bool)) return (bool)f.GetValue(act) ? 1 : 0;
            }
            catch { }
            return -1;
        }

        /// <summary>读动作实例的「客观结局字段」，原样透传，**不解读胜负/答应**。
        ///
        /// 为什么只读这些：agent_loop 真机实证 `isInviteComplete` 曾把"接受"误判成"拒绝"、
        /// `isDrillComplete` 语义没有真机样本——主观结论必须等真机校准，程序先不替模型下。
        /// 这里只把游戏自己落定的数值/布尔抓出来，附在 native_action_end 帧的 outcome 里，
        /// 让大脑（和真机日志）看得见"游戏判定到底怎样"，措辞仍交给模型。
        ///
        /// 每个字段单独 try：缺一个不影响其它；读不到就不写该键（字段缺失 ≠ 否定）。</summary>
        private static System.Collections.Generic.Dictionary<string, object> ReadOutcome(
            object act, string actionKey, Action<string> log)
        {
            var outc = new System.Collections.Generic.Dictionary<string, object>();
            if (act == null)
            {
                // 实例没了 = 读不到任何结局字段。必须说出来：否则"全是 False"和"根本没读到"
                // 在日志里长得一模一样（12-14 真机：她明明应下，我们却报了 isTrainsComplete=False）。
                log?.Invoke("[NativeAction] 读结局时动作实例已没了（" + (actionKey ?? "?")
                            + "）→ 这次判定不可信");
                return outc;
            }
            const System.Reflection.BindingFlags F =
                System.Reflection.BindingFlags.Public | System.Reflection.BindingFlags.NonPublic
                | System.Reflection.BindingFlags.Instance;
            var t = act.GetType();

            // 通用：isComplete（基类布尔）——只作"游戏标记完成"的客观事实，不作胜负。
            TryReadBool(t, act, F, "isComplete", outc);

            // 按动作键挑该类特有的客观字段：完成标记 / 好感变化 / 经验 / 奖励。
            switch (actionKey)
            {
                case "lundao":
                    TryReadBool(t, act, F, "isDiscoveryComplete", outc);
                    TryReadInt(t, act, F, "addIntim", outc, "intim");
                    TryReadInt(t, act, F, "addAbilityExp", outc, "ability_exp");
                    TryReadBool(t, act, F, "isAward", outc);
                    break;
                case "dual":
                    TryReadBool(t, act, F, "isTrainsComplete", outc);
                    TryReadInt(t, act, F, "customAddIntim", outc, "intim");
                    break;
                case "spar":
                    TryReadBool(t, act, F, "isDrillComplete", outc);
                    TryReadInt(t, act, F, "costEnergy", outc, "cost_energy");
                    break;
                case "invite":
                    TryReadBool(t, act, F, "isInviteComplete", outc);
                    TryReadBool(t, act, F, "forceAgree", outc);
                    TryReadBool(t, act, F, "isNPCReduceIntim", outc);
                    // 12-14 真机：邀约被拒后玩家看到亲密度涨了。大脑不改任何数值，
                    // 但它必须能取证——先按已知名字尝试读，读不到就不写键（字段缺失 ≠ 0）。
                    TryReadInt(t, act, F, "customAddIntim", outc, "intim");
                    TryReadInt(t, act, F, "addIntim", outc, "intim_raw");
                    break;
            }
            // 一次性把实例上的布尔/整数成员全打出来（每轮动作一次）：
            // 我们按名字猜的字段只有几个，真机出现"她应下了但 isTrainsComplete=False"时，
            // 光看那三个键分不清是"游戏真判否"还是"我们读错了字段/读晚了"。
            // 全量 dump 后，下一局日志能直接对着看。
            if (!_dumped)
            {
                _dumped = true;
                try
                {
                    log?.Invoke("[NativeAction] 结局字段全量 dump（" + t.Name + "）：" + DumpMembers(t, act, F));
                }
                catch { }
            }
            // 玩家在游戏面板里实际点的选项原文（"一同论道"/"没兴趣"…）——这是"同意/拒绝"的
            // 最可靠事实，原样带给 AI 自己演绎，程序不替它判断。Buffer.Take 幂等：
            // Tick 路径与 Watcher 路径都会调本函数，谁先到谁取走，另一个拿到空，不会重复上报。
            string choice = DramaOptionCapture.Buffer.Take();
            if (!string.IsNullOrEmpty(choice))
            {
                outc["player_choice"] = choice;
                log?.Invoke("[NativeAction] 玩家点的选项原文 = \"" + choice + "\"（原样喂 AI，不替它判断）");
            }
            else
            {
                // 没抓到也要出声（§失败不静默）：真机"同意/拒绝没反馈"时这行是分水岭。
                log?.Invoke("[NativeAction] 本轮没抓到任何选项原文（player_choice 缺席，NPC 只能场面话）");
            }
            log?.Invoke("[NativeAction] 结局客观字段（" + (actionKey ?? "?") + "）= "
                        + (outc.Count == 0 ? "{}（一个都没读到）" : DumpOutcome(outc)));
            return outc;
        }

        /// <summary>结算前补正：见过完成就把 outcome 里的完成标记拉回真。
        /// 理由：读取时刻可能早于游戏置位（窗口关闭时才读就会读到 False）。</summary>
        private static void ApplySawComplete(
            System.Collections.Generic.Dictionary<string, object> outc, string key, Action<string> log)
        {
            if (!_sawComplete || outc == null) return;
            object cur;
            if (outc.TryGetValue("isComplete", out cur) && cur is bool && !(bool)cur)
            {
                outc["isComplete"] = true;
                string own = key == "lundao" ? "isDiscoveryComplete"
                    : key == "dual" ? "isTrainsComplete"
                    : key == "spar" ? "isDrillComplete"
                    : key == "invite" ? "isInviteComplete" : null;
                if (own != null) outc[own] = true;
                log?.Invoke("[NativeAction] 结算补正：本轮见过完成标记，把 outcome 里的 False 拉回真（"
                            + (key ?? "?") + "）");
            }
        }

        /// <summary>把实例上的 bool / int 成员列成 "名=值" 串（只看不判，给真机校准用）。</summary>
        private static string DumpMembers(Type t, object act,
            System.Reflection.BindingFlags F)
        {
            var sb = new System.Text.StringBuilder();
            try
            {
                foreach (var pr in t.GetProperties(F))
                {
                    var ty = pr.PropertyType;
                    if (ty != typeof(bool) && ty != typeof(int)) continue;
                    if (pr.GetIndexParameters().Length > 0) continue;
                    try
                    {
                        var v = pr.GetValue(act, null);
                        if (sb.Length > 0) sb.Append("，");
                        sb.Append(pr.Name).Append('=').Append(v);
                    }
                    catch { }
                }
                foreach (var fd in t.GetFields(F))
                {
                    var ty = fd.FieldType;
                    if (ty != typeof(bool) && ty != typeof(int)) continue;
                    try
                    {
                        var v = fd.GetValue(act);
                        if (sb.Length > 0) sb.Append("，");
                        sb.Append(fd.Name).Append('=').Append(v);
                    }
                    catch { }
                }
            }
            catch { }
            return sb.Length == 0 ? "(没有 bool/int 成员)" : sb.ToString();
        }

        private static void TryReadBool(System.Type t, object act, System.Reflection.BindingFlags F,
                                        string name, System.Collections.Generic.Dictionary<string, object> outc)
        {
            try
            {
                var p = t.GetProperty(name, F);
                if (p != null && p.PropertyType == typeof(bool)) { outc[name] = (bool)p.GetValue(act); return; }
                var f = t.GetField(name, F);
                if (f != null && f.FieldType == typeof(bool)) outc[name] = (bool)f.GetValue(act);
            }
            catch { }
        }

        private static void TryReadInt(System.Type t, object act, System.Reflection.BindingFlags F,
                                       string name, System.Collections.Generic.Dictionary<string, object> outc,
                                       string asName)
        {
            try
            {
                var p = t.GetProperty(name, F);
                if (p != null && p.PropertyType == typeof(int)) { outc[asName] = (int)p.GetValue(act); return; }
                var f = t.GetField(name, F);
                if (f != null && f.FieldType == typeof(int)) outc[asName] = (int)f.GetValue(act);
            }
            catch { }
        }

        private static string DumpOutcome(System.Collections.Generic.Dictionary<string, object> outc)
        {
            var parts = new System.Collections.Generic.List<string>();
            foreach (var kv in outc) parts.Add(kv.Key + "=" + kv.Value);
            return string.Join(", ", parts);
        }

        /// <summary>每帧调用（主线程，Painter.Poll 里）：钩子没触发时用「玩家身上还有没有动作」判定结束。
        /// 论道真机实证：CreateAction 返回 0、OnEndCall 也挂上了，却从未回调 —— 那个类没有可用的结束点。</summary>
        /// <summary>把"还在等结束"的那个动作立刻结算掉（幂等）。
        /// 用途：玩家又发起新动作时，上一个被拒的动作不会因为登记被覆盖而永远没有回执。
        /// 读结局用登记时那份实例（_pendRole），不是 _currentRole——调用点在新动作创建**之后**，
        /// _currentRole 那时已指向新动作；读错实例既会把旧动作报错，也会把新实例清掉。
        /// </summary>
        private static void SettlePending(Action<string> log, string why)
        {
            var cb = _pendCb;
            if (cb == null) return;
            string lbl = _pendLabel, npc = _pendNpc, key = _pendActionKey;
            object role = _pendRole;
            var outcome = ReadOutcome(role, key, log);
            ApplySawComplete(outcome, key, log);
            _pendCb = null; _pendLabel = null; _pendNpc = null; _pendActionKey = null; _pendRole = null;
            // 只在还指着旧实例时才清：此刻 _currentRole 已是新动作的实例，清掉就把新动作废了
            if (ReferenceEquals(_currentRole, role)) _currentRole = null;
            log?.Invoke("[NativeAction] 「" + lbl + "」未等到结束就" + why + " → 先结算一次"
                        + "（结局字段 " + outcome.Count + " 项）");
            try { cb(npc, lbl, true, outcome); } catch { }
        }

        public static void Tick(Action<string> log)
        {
            if (_pendCb == null) return;
            double elapsed = UnityEngine.Time.realtimeSinceStartup - _pendStart;
            if (elapsed < 0.5) return;   // 只给"动作挂到玩家身上"留半秒，不是用来衡量结束

            bool over, accepted;
            object role = _currentRole;
            string key = _pendActionKey;
            if (role != null)
            {
                _sawAction = true;
                // 读我们自己创建、交给游戏的那个实例的完成标记：专有标记优先、基类兜底。
                int st = ReadCompleteState(role, key);
                if (st > 0) _sawComplete = true;   // 见过真就永不回头
                // 一次性探测：把专有标记 + 基类的值都打出来，真机据此校准语义。
                if (!_probed2)
                {
                    _probed2 = true;
                    log?.Invoke("[NativeAction] 完成标记探测（" + role.GetType().Name + "/" + (key ?? "?")
                                + "）= " + st + "（-1读不到 / 0未完成 / 1已完成）"
                                + "；到了 " + EndFallbackSeconds.ToString("F0") + "s 会硬保底收尾");
                }
                // ★ 判定交给纯函数 EndDecision：标记置位即结束，否则 12 秒硬保底。
                // 没有保底，论道的标记一直 0 就永远卡住 —— 结局读不到、面板也回不来。
                // accepted 恒 true（动作实例在手 = CreateAction 已返回 0），不搞 elapsed>=3s 武断阈值。
                var decision = EndDecision.Decide(st, elapsed, EndFallbackSeconds);
                over = decision.Over;
                accepted = decision.Accepted;
                // 真机 04:15：NPC 拒绝的论道，完成标记永远不置位，而"剧情对话已关、只剩结果窗"
                // 的状态一早就出现了 —— 结果已经定了，再等 90 秒只是让玩家干等。
                // 给 10 秒余量防误伤（玩家可能在读选项），仍以"标记没置位 + 对话已关"为双条件。
                if (!over && elapsed > 10.0 && DramaCloseWatcher.DialogueClosed)
                {
                    over = true;
                    accepted = true;
                    log?.Invoke("[NativeAction] 「" + _pendLabel + "」对话已关且标记未置位 → "
                                + "按结果已定提前收尾（" + elapsed.ToString("F1") + "s）");
                }
                if (!over) return;
            }
            else
            {
                // 从未创建成功（CreateAction 非 0）
                over = elapsed > 1.5; accepted = false;
            }
            if (!over) return;
            string lbl = _pendLabel, npc = _pendNpc;   // key 已在上面取出
            var cb = _pendCb;
            // 结局字段必须在清 _currentRole 之前抓——清了就没实例可读了。
            var outcome = ReadOutcome(role, key, log);
            ApplySawComplete(outcome, key, log);
            _pendCb = null; _pendLabel = null; _pendNpc = null; _pendActionKey = null; _pendRole = null;
            _currentRole = null;   // 必须清：否则下一个动作会拿旧实例读 isComplete
            // 措辞要分清"标记真的置位了"和"等满保底才收尾"：
            // 以前只看"见过实例没有"，于是 90s 超时也写成"游戏标记已完成"（真机 22:28 就这么误导读的）。
            log?.Invoke("[NativeAction] 「" + lbl + "」判定结束（"
                        + (_sawComplete ? "游戏标记已完成"
                           : (_sawAction ? "等满保底，标记一直没置位" : "动作从未创建")) + "，"
                        + elapsed.ToString("F2") + "s，" + (accepted ? "受理" : "被拒") + "）");
            try { cb(npc, lbl, accepted, outcome); } catch { }
        }
        /// <summary>启动一个原生动作（必须在主线程调用）。</summary>
        /// <param name="actionKey">动作键：lundao / dual / spar / invite</param>
        /// <param name="npcUnitId">目标 NPC 的 unitID（Brain 侧传来的，形如 xlAnX5）</param>
        /// <param name="log">日志回调</param>
        public static bool TryStart(string actionKey, string npcUnitId, Action<string> log,
                                    Action<string, string, bool, System.Collections.Generic.Dictionary<string, object>> onEnded = null)
        {
            if (string.IsNullOrEmpty(actionKey) || string.IsNullOrEmpty(npcUnitId))
            {
                log?.Invoke("[NativeAction] 参数不全：action=" + (actionKey ?? "null")
                            + " npcUnitId=" + (npcUnitId ?? "null"));
                return false;
            }

            // 防连点：同一 (动作, NPC) 在冷却期内不重复启动。
            // 玩家连点三次「论道」就会 CreateAction 三次、开三个动作实例，
            // 游戏侧表现为对白流疯狂刷屏、界面关不掉（真机踩过）。
            string guardKey = actionKey + "|" + npcUnitId;
            if (_lastStart.TryGetValue(guardKey, out double last)
                && UnityEngine.Time.realtimeSinceStartup - last < StartCooldownSeconds)
            {
                log?.Invoke("[NativeAction] " + actionKey + " 对 " + npcUnitId
                            + " 刚启动过，冷却中 → 忽略这次点击（防连点叠加）");
                return true;   // 当成已受理：别再弹第二条失败提示
            }

            try
            {
                var npc = FindNpcByUnitId(npcUnitId, log);
                if (npc == null)
                {
                    log?.Invoke("[NativeAction] 没找到 unit_id=" + npcUnitId + " 的 NPC（已不在世界里？）");
                    return false;
                }

                var player = g.world.playerUnit;
                if (player == null)
                {
                    log?.Invoke("[NativeAction] g.world.playerUnit 是 null（还在读档？）");
                    return false;
                }

                // 同名/同格读数：MovePoint 失败时 ActionStart 会静默回调 false，
                // 提前打出来，看日志就知道是不是"不同格"。
                try
                {
                    log?.Invoke("[NativeAction] 发起者=" + SafeName(player) + "(" + SafeUnitId(player) + ")"
                                + " 目标=" + SafeName(npc) + "(" + npcUnitId + ")"
                                + " 玩家坐标=" + SafePoint(player) + " NPC坐标=" + SafePoint(npc));
                }
                catch { }

                // NPC 主动来找玩家。
                // AI 助手场景里，玩家在聊天窗里约人论道，不该被迫在地图上走 60 格去找对方
                // （真机：玩家(12,20)、李秋水(76,167)）。用引擎自己的瞬移动作
                // `UnitActionSetPoint` —— agent_loop MovementTool.cs 反汇编实证：
                //   它没有覆盖 Init，`day` 保持默认 0，`UnitActionBase::Create` 的 `jle` 就跳过
                //   ⇒ **不扣 residueDay**；OnCreate 内走 UnitInfoData::SetPoint，坐标 + 格子索引一起搬家。
                // 比裸改 pointX/pointY 安全：它有 IsCreate 的 12 条业务门槛，非法落点会被引擎挡掉并给码。
                try
                {
                    var pp = player.data.unitData.GetPoint();
                    var np = npc.data.unitData.GetPoint();
                    if (pp.x != np.x || pp.y != np.y)
                    {
                        int mvRet = npc.CreateAction(new UnitActionSetPoint(pp), true);
                        var after = npc.data.unitData.GetPoint();
                        bool arrived = after.x == pp.x && after.y == pp.y;
                        log?.Invoke("[NativeAction] 召 NPC 过来：code=" + mvRet
                                    + " " + np.x + "," + np.y + " → " + after.x + "," + after.y
                                    + (arrived ? "（已到身边）" : "（⚠ 瞬移没生效）"));
                        if (!arrived)
                        {
                            log?.Invoke("[NativeAction] NPC 没过来，这个动作大概率开不了（游戏要求同格）");
                            return false;
                        }
                    }
                }
                catch (Exception ex)
                {
                    log?.Invoke("[NativeAction] 瞬移 NPC 炸了：" + ex.GetType().Name + ": " + ex.Message);
                }

                bool started;
                string label;
                LastHasAnimation = false;   // 默认只有界面；有收尾动画的动作在 case 里单独开
                switch (actionKey)
                {
                    // ★ 四个动作都走「动作角色族 + 玩家发起」这一条路 ★
                    //
                    // 曾经误用 AI 动作族（`WorldUnitAIAction1037/1031` + `ai.Init(玩家)`），
                    // 真机现象是：点论道会先把玩家**传送**到对方位置（MovePoint 生效），
                    // 然后完成回调 `ok=False`、面板永不出现。
                    // 机理：AI 动作族是「NPC 用 AI 载体对别人动手」，发起者必须是 NPC ——
                    // 把玩家塞进 `WorldUnitAIBase` 当载体，动作能走几步但开窗那步必然拿不到上下文。
                    // agent_loop 用它是因为那边发起者确实是 NPC（`ai.Init(npc)`）。
                    // 玩家主动发起要用 `player.CreateAction(UnitActionRole*, true)` ——
                    // 和已跑通的切磋同一条路（真机返回 0=已受理）。
                    case "lundao":
                        label = "论道";
                        // 反编译实证：UnitActionRoleDiscovery 有 discoveryEffect 字段（和双修同类特效）
                        LastHasAnimation = true;
                        started = StartRoleAction(new UnitActionRoleDiscovery(npc), player, label, log);
                        break;
                    case "dual":
                        label = "双修";
                        // 反编译实证：trainsEffect / nextTrainsEffect（真机：动画会跑到聊天框下面）
                        LastHasAnimation = true;
                        started = StartRoleAction(new UnitActionRoleTrains(npc), player, label, log);
                        break;
                    case "spar":
                        label = "切磋";
                        started = StartRoleAction(new UnitActionRoleDrill(npc), player, label, log);
                        break;
                    case "invite":
                        label = "邀约";
                        started = StartRoleAction(new UnitActionRoleInvite(npc), player, label, log);
                        break;
                    default:
                        log?.Invoke("[NativeAction] 动作键 '" + actionKey + "' 没接原生执行器"
                                    + "（只接了 lundao/dual/spar/invite）");
                        label = actionKey;
                        started = false;
                        break;
                }
                // 只有真启动了才记冷却，避免"引擎拒绝"也把玩家锁 8 秒
                if (started && !string.IsNullOrEmpty(label))
                {
                    _lastStart[guardKey] = UnityEngine.Time.realtimeSinceStartup;
                    // ★ 12-14 真机：玩家连着发起论道（20:27:10 → 20:27:47），第一次既没置完成标记
                    //   也没触 OnEnd（NPC 拒了），只能等 90s 保底；第二次直接 _pendCb = once 把第一次
                    //   覆盖掉 → 那次论道永远没有回执，NPC 一句话都不说。
                    //   所以新动作开始前，先把上一个没结算的按当前结局结算掉（结局字段此刻还读得到）。
                    SettlePending(log, "被新动作顶掉");
                    // 登记 OnEnd：动作真正结束后才回调，NPC 到那时才该说话。
                    // 不登记的话聊天窗会一直停在"他等着你"，玩家以为卡死。
                    if (onEnded != null)
                    {
                        // 包一层：两条结束路径（Watcher 的 OnEnd 钩子 / Tick 的轮询保底）互斥。
                        // 谁先到就同时清掉对方的登记，只回报一次——
                        // 真机 12:41 曾因只清 Tick 不清 Watcher，OnEnd 晚到 5s 又报一次，聊天出现两条"双修结束了"。
                        // outcome 由回调方带出来（Tick 读得到实例、Watcher 从缓存读），这里原样转发。
                        Action<string, string, bool, System.Collections.Generic.Dictionary<string, object>> once =
                            (n, l, ok, outcome) =>
                            {
                                // 逻辑结束只记账，面板还原交给 CloseUIEnd（真机：双修 OnEnd 比对话/动画早 1.8s）。
                                DramaCloseWatcher.LogicalEnd(l);
                                _pendCb = null; _pendLabel = null; _pendNpc = null; _pendActionKey = null; _pendRole = null;
                                NativeActionWatcher.Cancel(l);   // 撤掉 Watcher 登记，防 OnEnd 晚到重复回报
                                onEnded(n, l, ok, outcome ?? new System.Collections.Generic.Dictionary<string, object>());
                            };
                        NativeActionWatcher.Install(log);
                        // 迟到的 Watcher / 剧情窗回调都必须读**这一次动作自己的**实例（_pendRole），
                        // 不能读 _currentRole：那时它可能已经换成下一个动作的了。
                        NativeActionWatcher.Arm(label, npcUnitId, once, () => ReadOutcome(_pendRole, actionKey, log));
                        // 论道的 DiscoveryEnd 是空壳；剧情窗关完若还没逻辑回报，就由 CloseUIEnd 补发一次。
                        Action onDramaClosed = () => once(npcUnitId, label, true,
                                                          ReadOutcome(_pendRole, actionKey, log));
                        DramaCloseWatcher.Arm(label, log, onDramaClosed);
                        _pendCb = once;
                        _pendLabel = label;
                        _pendNpc = npcUnitId;
                        _pendActionKey = actionKey;
                        _pendRole = _currentRole;
                        _pendStart = UnityEngine.Time.realtimeSinceStartup;
                        _sawAction = false;   // 新一轮动作，重新观测
                        _sawComplete = false;
                        _probed2 = false;
                        // 武装选项捕获：从这一刻起玩家在游戏面板点的选项原文会被记下来，
                        // 结束时原样喂给 AI 演绎"同意/拒绝"。清零上一轮残留，防串台。
                        DramaOptionCapture.Buffer.Arm();
                    }
                }
                return started;
            }
            catch (Exception ex)
            {
                log?.Invoke("[NativeAction] " + actionKey + " 启动炸了：" + ex.GetType().Name + ": " + ex.Message);
                return false;
            }
        }

        /// <summary>玩家发起的动作角色族启动（切磋已真机验证：返回 0 = 已受理）。</summary>
        private static bool StartRoleAction(UnitActionRoleToUnitBase role, WorldUnitBase player,
                                            string label, Action<string> log)
        {
            try
            {
                // 和 agent_loop 对 drill 的处理一致：让游戏自己写一条经历记录，
                // 否则动作完成后 NPC 的一生经历里看不到这次互动。
                try { role.isAutoAddLog = true; } catch { }
                _currentRole = role;   // 留着读 isComplete：WorldUnitBase 上没有 action 字段，只能靠它
                int ret = player.CreateAction(role, true);
                log?.Invoke("[NativeAction] " + label + " CreateAction 返回 " + ret
                            + (ret == 0 ? "（0=已受理，面板应已弹出）" : "（非 0=引擎拒绝，动作没创建）"));
                return ret == 0;
            }
            catch (Exception ex)
            {
                log?.Invoke("[NativeAction] " + label + " CreateAction 炸了："
                            + ex.GetType().Name + ": " + ex.Message);
                return false;
            }
        }

        /// <summary>论道/双修走的 AI 动作族启动链。</summary>
        /// <remarks>
        /// 保留但当前不再调用：AI 动作族要求发起者是 NPC（`ai.Init(npc)`），
        /// 玩家发起走 <see cref="StartRoleAction"/>。留在这里是给「NPC 主动对玩家发起」
        /// 那条路（路线 A）复用，注释见 ActionTool.cs。
        /// </remarks>
        private static bool StartAiAction(WorldUnitAIActionBase action, WorldUnitBase actor,
                                          string label, Action<string> log)
        {
            try
            {
                var ai = new WorldUnitAIBase();
                ai.Init(actor);
                action.Init(ai, 1, null);
                // 绝不在这里插 CreateActionInit()。
                action.ActionStart(BuildCallback(label, log));
                log?.Invoke("[NativeAction] " + label + " ActionStart 已调用（面板应已弹出）");
                return true;
            }
            catch (Exception ex)
            {
                log?.Invoke("[NativeAction] " + label + " ActionStart 炸了："
                            + ex.GetType().Name + ": " + ex.Message);
                return false;
            }
        }

        /// <summary>ActionStart 的完成回调。此回调可能**同步**执行（引擎当场拒绝时）。</summary>
        private static Il2CppSystem.Action<bool> BuildCallback(string label, Action<string> log)
        {
            System.Action<bool> managed = ok =>
            {
                try { log?.Invoke("[NativeAction] " + label + " 完成回调 ok=" + ok); } catch { }
            };
            return DelegateSupport.ConvertDelegate<Il2CppSystem.Action<bool>>(managed);
        }

        private static WorldUnitBase FindNpcByUnitId(string unitId, Action<string> log)
        {
            // 正规入口（agent_loop NpcDuel.UnitOf 同款）：g.world.unit.GetUnit(uid, true)。
            // 反射那条路在这里没出路：Unhollower 的 FindObjectsOfTypeAll 签名是 Il2CppSystem.Type，
            // System.RuntimeType 传不进去（真机报 "cannot be converted to type 'Il2CppSystem.Type'"）。
            try
            {
                var unit = g.world.unit.GetUnit(unitId, true);
                if (unit == null)
                {
                    log?.Invoke("[NativeAction] g.world.unit.GetUnit(" + unitId + ", true) 返回 null");
                    return null;
                }
                return unit;
            }
            catch (Exception ex)
            {
                log?.Invoke("[NativeAction] FindNpcByUnitId 炸了：" + ex.GetType().Name + ": " + ex.Message);
                return null;
            }
        }

        // ---- 日志辅助：任何一项读不到都不许把整条链带崩 ----

        private static string SafeName(WorldUnitBase u)
        {
            // 名字在 propertyData.GetName()，不在 unitData.name（UnitInfoData 没这个字段）。
            try { return (string)u.data.unitData.propertyData.GetName() ?? ""; } catch { return "?"; }
        }

        private static string SafeUnitId(WorldUnitBase u)
        {
            try { return u.data.unitData.unitID; } catch { return "?"; }
        }

        private static string SafePoint(WorldUnitBase u)
        {
            try { return "(" + u.data.unitData.pointX + "," + u.data.unitData.pointY + ")"; }
            catch { return "(?)"; }
        }
    }
}
