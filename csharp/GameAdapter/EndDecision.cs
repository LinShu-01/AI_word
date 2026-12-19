/// <summary>EndDecision —— 原生动作「何时判定结束」的纯判据。
///
/// 为什么单独抽出来：这段逻辑此前埋在 NativeActionExecutor.Tick 里，依赖 Unity 的
/// Time.realtimeSinceStartup 和 Il2Cpp 对象，harness 离线测不到、改错了也没测试拦。
/// 真机 12-14 就栽在这：论道的完成标记一直是 0，而 Tick 里 `if (st==0) return` 没有
/// 超时保底 ⇒ 永远判不了结束 ⇒ 结局读不到、聊天面板回不来。
///
/// 这里只吃三个标量（完成标记三态 / 已用时 / 保底秒数），吐出 (over, accepted)，
/// 无 Unity / Il2Cpp 依赖，harness 能直接喂值验证 + 变异测试能钉住行为。
/// NativeActionExecutor.Tick 是唯一调用方。</summary>
using System;

namespace AIWord.GameAdapter
{
    internal static class EndDecision
    {
        /// <summary>完成标记三态：-1 读不到 / 0 未完成 / 1 已完成。</summary>
        public struct Result
        {
            public bool Over;       // 是否判定结束
            public bool Accepted;   // 是否算"引擎受理"（不是"对方答应"）
        }

        /// <summary>纯判据：标记已置位(1) → 立即结束；否则等到 timeoutSec 硬保底。
        /// accepted 恒 true（能走到判定 = 动作实例在手 = CreateAction 已返回 0），
        /// 不再用 elapsed&lt;3s 那种会把快速完成误判成"被拒"的阈值。</summary>
        public static Result Decide(int state, double elapsed, double timeoutSec)
        {
            bool timeout = elapsed >= timeoutSec;
            if (state > 0 || timeout)
                return new Result { Over = true, Accepted = true };
            // state == 0（未完成）或 -1（读不到），且还没到保底 → 继续等
            return new Result { Over = false, Accepted = false };
        }
    }
}
