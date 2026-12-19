// 官方桥（Mods/GGBH_MOD.dll）那条通道的外壳。
//
// 游戏侧 ModMgr 的做法：枚举 ModExportData/ 下每个 Mod_*，读 ModExportData.cache 拿到
// modNamespace，再反射 {modNamespace}.ModMain 调 Init/Destroy。所以这个命名空间**必须**
// 等于清单里写的那个串，改它要用 pack_mod.py --shell-ns 一起改，两边不一致的症状是
// "模组列表里有、勾上也毫无反应"。
//
// 模组编辑器给「AI辅助」建的工程 E:\AI_word\ModProject_DngScv 分配了 MOD_DngScv：
// ModData.cache 的 modNamespace、ModMain.csproj 的 AssemblyName/RootNamespace 都是它。
// 编辑器自己的注释也写了：手动改命名空间而不同步改程序集 → DLL 加载失败。
// 换模组要在编辑器里新建项目，然后把这三处一起换掉：这里的 namespace、
// pack_mod.py 的 --shell-ns、以及导出的那份 ModExportData.cache。
namespace MOD_DngScv
{
    public class ModMain
    {
        /// <summary>进游戏时由官方桥调用。</summary>
        public void Init()
        {
            AIWord.Runtime.Boot("官方桥", delegate (string m)
            {
                UnityEngine.Debug.Log(m);
                System.Console.WriteLine(m);
            });
        }

        /// <summary>回主界面时官方桥会 Destroy 再重新 Init，所以这里必须能清干净。</summary>
        public void Destroy()
        {
            AIWord.Runtime.Shutdown();
        }
    }
}
