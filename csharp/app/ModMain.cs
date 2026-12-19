// MelonLoader 通道的外壳：只做"被谁叫起来"这一件事，逻辑都在 Runtime。
//
// 生命周期方法名是对着游戏里那份 MelonLoader.dll 元数据确认的（0.5.4 Open-Beta：
// MelonBase 上是 OnApplicationStart / OnUpdate / OnGUI / OnApplicationQuit，没有 OnInitialize）。
// 猜错一个名字 = 覆不到 = 面板永远不出来，这种坑不值得用实机去试。
using MelonLoader;
using UnityEngine;

[assembly: MelonInfo(typeof(AIWord.ModMain), "AIWordBridge", "0.1.0", "linshu")]

namespace AIWord
{
    public sealed class ModMain : MelonMod
    {
        public override void OnApplicationStart()
        {
            Runtime.Boot("MelonLoader", MelonLogger.Msg);
        }

        // Mono 钩子挂上时由钩子自己出帧；挂不上才退回这条路，两条都跑会重复收帧。
        public override void OnUpdate()
        {
            if (!Runtime.HasHook) Runtime.Tick();
        }

        public override void OnApplicationQuit()
        {
            Runtime.Shutdown();
        }
    }
}
