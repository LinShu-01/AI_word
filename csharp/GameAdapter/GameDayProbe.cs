/// <summary>游戏内日历（月×30 + 当月日）。礼物卡片按**游戏日**过期，不用现实时钟。
/// 读不到返回 -1，Tick 据此跳过；绝不自己造一个"当前日"骗卡片状态。
/// 口径来自 agent_loop 真机：g.world.run.roundMonth / roundDay（roundDay 0 起）。
/// </summary>
using System;

namespace AIWord.GameAdapter
{
    internal static class GameDayProbe
    {
        internal static int Current()
        {
            try
            {
                object run = PropsProbe.Get(NpcProbe.Static("world"), "run");
                if (run == null) return -1;
                int month = Convert.ToInt32(PropsProbe.Get(run, "roundMonth") ?? 0);
                int day = Convert.ToInt32(PropsProbe.Get(run, "roundDay") ?? 0);
                return month * 30 + day;
            }
            catch { return -1; }
        }
    }
}
