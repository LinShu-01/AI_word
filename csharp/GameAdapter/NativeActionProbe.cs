/// <summary>NativeActionProbe —— 探测游戏动作相关类型的存在性（反射）。
/// 目的：运行期确认 WorldUnitBase / WorldUnitAIBase / WorldUnitAIAction* 这些类型在
/// Unhollower 生成的 Assembly-CSharp.dll 里是否存在、能否构造、方法签名是什么。
/// 只在首次启动跑一次，结果缓存到静态字段。
/// （不持任何游戏引用，可在后台线程跑）。</summary>
using System;
using System.Reflection;

namespace AIWord.GameAdapter
{
    internal static class NativeActionProbe
    {
        public struct ProbeResult
        {
            public bool WorldUnitBaseFound;
            public bool WorldUnitAIBaseFound;
            public bool WorldFound;
            public string Error;
            public string WorldUnitAIBaseInitSig;
            public string WorldUnitAIActionInitSig;
            public string WorldUnitAIActionStartSig;
        }

        private static ProbeResult? _cached;

        public static ProbeResult Run()
        {
            if (_cached.HasValue) return _cached.Value;
            var r = new ProbeResult();
            try
            {
                var asm = typeof(Il2CppSystem.Object).Assembly; // 或用任何一个游戏类型所在的 asm
                // 更直接：Assembly-CSharp
                foreach (var a in AppDomain.CurrentDomain.GetAssemblies())
                {
                    if (a.GetName().Name == "Assembly-CSharp")
                    {
                        asm = a;
                        break;
                    }
                }
                // WorldUnitBase
                var tWorldUnitBase = asm.GetType("WorldUnitBase") ?? asm.GetType("WorldUnit");
                r.WorldUnitBaseFound = tWorldUnitBase != null;
                // WorldUnitAIBase
                var tAIBase = asm.GetType("WorldUnitAIBase");
                r.WorldUnitAIBaseFound = tAIBase != null;
                // World (当前世界，用来反查 npc)
                var tWorld = asm.GetType("World");
                r.WorldFound = tWorld != null;
                if (tAIBase != null)
                {
                    foreach (var m in tAIBase.GetMethods(BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic))
                    {
                        if (m.Name == "Init")
                        {
                            r.WorldUnitAIBaseInitSig = $"{m.ReturnType.Name} {m.Name}({string.Join(", ", Array.ConvertAll(m.GetParameters(), p => $"{p.ParameterType.Name} {p.Name}"))})";
                            break;
                        }
                    }
                }
            }
            catch (Exception e)
            {
                r.Error = $"{e.GetType().Name}: {e.Message}";
            }
            _cached = r;
            return r;
        }
    }
}
