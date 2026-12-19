/// <summary>赠送转移原语（双向）：玩家 → NPC（Give）与 NPC → 玩家（GiveFromNpc）。
///
/// 为什么不用游戏原生赠送：原生硬规则要求同格，玩家离 NPC 远时按钮直接发灰；
/// 用户明确要"不受距离影响"。这里按中文名拆栈 + 加给对方，天然无视距离。
///
/// 两条硬口径（agent_loop 真机踩过）：
/// ① 绝不能写 propsCount = take —— 那不是取 N 个，是把整栈改成 N，剩下的道具凭空消失。
///    正解 DelProps(soleID, take) 让引擎拆栈，返回独立实例。
/// ② 拆出来但最终没送成（AddProps 失败）必须原样加回原主背包，绝不吞道具。
///
/// 两个方向只在 from/to 上互换，拆栈、回滚、灵石那条链是同一套（Move）。
/// </summary>
using System;
using System.Collections.Generic;

namespace AIWord.GameAdapter
{
    internal static class PropsTransfer
    {
        internal sealed class Qty
        {
            internal string Name = "";
            internal int Count;
        }

        private sealed class Plan
        {
            internal string Name = "";
            internal string Sole = "";
            internal int Take;
            internal bool Money;
            internal object Piece;
            internal bool Added;
        }

        internal static bool Give(string npcId, List<Qty> items, Action<string> log, out string error)
        {
            return Move(false, npcId, items, log, out error);
        }

        /// <summary>反向：NPC 送玩家。从 NPC 的背包拆栈 → 加给玩家；失败原样还给 NPC。</summary>
        internal static bool GiveFromNpc(string npcId, List<Qty> items, Action<string> log, out string error)
        {
            return Move(true, npcId, items, log, out error);
        }

        private static bool Move(bool fromNpc, string npcId, List<Qty> items,
                                 Action<string> log, out string error)
        {
            error = "";
            if (items == null || items.Count == 0) { error = "没有要送的物品"; return false; }
            object player = NpcProbe.PlayerUnit();
            object npc = NpcProbe.FindUnit(npcId);
            if (player == null || npc == null)
            {
                error = fromNpc ? "找不到赠礼的人（可能不在场/换档了）" : "找不到收礼的人（可能不在场/换档了）";
                return false;
            }
            // CostPropItem / RewardPropMoney 在 WorldUnitData（unit.data）上，不在 propData 上。
            object playerData = PropsProbe.Get(player, "data");
            object npcData = PropsProbe.Get(npc, "data");
            object playerDp = PropsProbe.Get(PropsProbe.Get(playerData, "unitData"), "propData");
            object npcDp = PropsProbe.Get(PropsProbe.Get(npcData, "unitData"), "propData");
            if (playerData == null || npcData == null || playerDp == null || npcDp == null)
            { error = "背包数据读不到，已中止转移"; return false; }

            object fromData = fromNpc ? npcData : playerData;
            object toData = fromNpc ? playerData : npcData;
            object fromDp = fromNpc ? npcDp : playerDp;
            object toDp = fromNpc ? playerDp : npcDp;

            // 先只读规划再落刀：边遍历 allProps 边 DelProps 会让索引错位，可能拆错栈或漏栈。
            var plans = new List<Plan>();
            try
            {
                foreach (Qty q in items)
                {
                    if (q == null || string.IsNullOrEmpty(q.Name) || q.Count <= 0) continue;
                    if (q.Name == "灵石")
                    {
                        int have = Money(fromDp);
                        if (have < 0) throw new Exception("读不到随身灵石持有数（GetPropsNum 失败）");
                        int pay = Math.Min(have, q.Count);
                        if (pay <= 0) throw new Exception("随身灵石不足");
                        plans.Add(new Plan { Name = q.Name, Take = pay, Money = true });
                        continue;
                    }

                    object list = PropsProbe.Call(fromDp, "CloneAllProps");
                    if (list == null) list = PropsProbe.Get(fromDp, "allProps");
                    int nstacks = PropsProbe.Size(list);
                    int left = q.Count;
                    for (int i = 0; i < nstacks && left > 0; i++)
                    {
                        object p = PropsProbe.At(list, i);
                        if (p == null) continue;
                        object item = PropsProbe.Get(p, "propsItem");
                        string raw = Convert.ToString(PropsProbe.Get(item, "name") ?? "");
                        string name = PropsProbe.Localize(raw);
                        if (name != q.Name && raw != q.Name) continue;
                        string sole = Convert.ToString(PropsProbe.Get(p, "soleID") ?? "");
                        if (sole.Length == 0) continue;   // 无 soleID 无法安全拆栈，跳过而不改字段
                        int have = Convert.ToInt32(PropsProbe.Get(p, "propsCount") ?? 1);
                        int take = Math.Min(left, Math.Max(1, have));
                        plans.Add(new Plan { Name = q.Name, Sole = sole, Take = take });
                        left -= take;
                    }
                    if (left > 0) throw new Exception("可送数量不足：" + q.Name + " 还差 " + left);
                }
            }
            catch (Exception e)
            {
                error = "转移规划失败（背包没动）：" + e.Message;
                log?.Invoke("[gift] " + error);
                return false;
            }

            int moved = 0;
            int moneyPaid = 0;
            try
            {
                foreach (Plan p in plans)
                {
                    if (p.Money)
                    {
                        // 灵石是货币实例之外的一条链：出方 unit.data 扣，收方 unit.data 加。
                        PropsProbe.Call(fromData, "CostPropItem", 10001, p.Take, false);
                        try { PropsProbe.Call(toData, "RewardPropMoney", p.Take); }
                        catch
                        {
                            PropsProbe.Call(fromData, "RewardPropMoney", p.Take);
                            throw;
                        }
                        moneyPaid += p.Take;
                        moved += p.Take;
                        continue;
                    }
                    object piece = PropsProbe.Call(fromDp, "DelProps", p.Sole, p.Take);
                    if (piece == null) throw new Exception("拆栈失败：" + p.Name);
                    p.Piece = piece;
                    moved += p.Take;
                }
                foreach (Plan p in plans)
                {
                    if (p.Piece == null) continue;
                    object added = PropsProbe.Call(toDp, "AddProps", p.Piece);
                    if (added == null && !HasVoidAdd(toDp, p.Piece))
                        throw new Exception("对方背包收不下（AddProps 失败）");
                    p.Added = true;
                }
            }
            catch (Exception e)
            {
                int rolled = 0;
                foreach (Plan p in plans)
                {
                    if (!p.Added || p.Piece == null) continue;
                    try
                    {
                        object sole = PropsProbe.Get(p.Piece, "soleID");
                        PropsProbe.Call(toDp, "DelProps", sole ?? "", p.Take);
                    }
                    catch { }
                    p.Added = false;
                }
                foreach (Plan p in plans)
                {
                    if (p.Piece == null) continue;
                    try { PropsProbe.Call(fromDp, "AddProps", p.Piece); rolled++; } catch { }
                }
                if (moneyPaid > 0)
                {
                    try { PropsProbe.Call(toData, "CostPropItem", 10001, moneyPaid, false); } catch { }
                    try { PropsProbe.Call(fromData, "RewardPropMoney", moneyPaid); } catch { }
                }
                error = "转移失败，已回滚 " + rolled + " 件：" + e.Message;
                log?.Invoke("[gift] " + error);
                return false;
            }
            if (fromNpc)
                log?.Invoke("[gift] 反向转移完成：" + npcId + " 给的 " + moved + " 件已入玩家背包");
            else
                log?.Invoke("[gift] 真实转移完成：" + moved + " 件给 " + npcId + "（无视距离）");
            return true;
        }

        private static int Money(object dp)
        {
            try { return Convert.ToInt32(PropsProbe.Call(dp, "GetPropsNum", 10001) ?? -1); }
            catch { return -1; }
        }

        /// <summary>AddProps 是 void 时 Call 返回 null，不等于失败；按返回类型分辨一次。</summary>
        private static bool HasVoidAdd(object dp, object piece)
        {
            try
            {
                foreach (var m in dp.GetType().GetMethods(
                    System.Reflection.BindingFlags.Public | System.Reflection.BindingFlags.NonPublic
                    | System.Reflection.BindingFlags.Instance))
                {
                    if (m.Name != "AddProps") continue;
                    var ps = m.GetParameters();
                    if (ps.Length == 1 && ps[0].ParameterType.IsInstanceOfType(piece)) return true;
                }
            }
            catch { }
            return false;
        }
    }
}
