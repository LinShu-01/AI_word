// 中文字体探测。
//
// 病根：面板文字要用一个**真有汉字字形**的 Font。拿不到就是"面板画得出来、字全空白"，
// 这种"看起来没反应"最难查，所以三级来源都要显式试过并打一行日志，失败还要让界面自己说。
//
// 顺序是本游戏实机定下来的（见 docs/PLATFORM_NOTES.md §七）：发行包把
// `Font..ctor(Il2CppStringArray,int)` 裁了，所以操作系统字体那条在最后，只当别的版本能用时的兜底。
using System;
using UnityEngine;
using UnityEngine.UI;

namespace AIWord
{
    public static class FontProbe
    {
        private const char Probe = '鬼';

        private static readonly string[] OsFonts =
        {
            "Microsoft YaHei", "Microsoft YaHei UI", "SimHei", "SimSun", "NSimSun", "KaiTi"
        };

        public static Font Find(Action<string> log)
        {
            var f = FromSceneText(log) ?? FromLoadedFonts(log) ?? FromOs(log);
            if (f == null) log("[font] 三级来源都没命中 → 面板文字会是空白，界面右上角会写明");
            return f;
        }

        /// <summary>游戏自己的界面在用的字体：玩家能看到中文，它就一定能显示中文。</summary>
        private static Font FromSceneText(Action<string> log)
        {
            try
            {
                var t = UnityEngine.Object.FindObjectOfType<Text>();
                if (t == null) { log("[font] 场景里还没有 UI.Text（可能还在主界面）"); return null; }
                if (!Has(t.font)) { log("[font] UI.Text 用的字体没有汉字：" + Name(t.font)); return null; }
                log("[font] 用游戏界面字体：" + t.font.name);
                return t.font;
            }
            catch (Exception e) { log("[font] 取界面字体失败：" + e.Message); return null; }
        }

        private static Font FromLoadedFonts(Action<string> log)
        {
            try
            {
                var all = Resources.FindObjectsOfTypeAll<Font>();
                if (all == null) return null;
                foreach (var f in all)
                {
                    if (!Has(f)) continue;
                    log("[font] 用已加载的字体资源：" + f.name + "（共 " + all.Length + " 个候选）");
                    return f;
                }
                log("[font] 扫了 " + all.Length + " 个 Font 资源，没有一个带汉字");
            }
            catch (Exception e) { log("[font] 扫描游戏字体失败：" + e.Message); }
            return null;
        }

        private static Font FromOs(Action<string> log)
        {
            try
            {
                var dyn = Font.CreateDynamicFontFromOSFont(OsFonts, 16);
                if (dyn != null) { log("[font] 用操作系统字体：" + dyn.name); return dyn; }
            }
            catch (Exception e) { log("[font] 系统字体这条路在本包体里不通：" + e.Message); }
            return null;
        }

        private static bool Has(Font f)
        {
            if (f == null) return false;
            try { return f.HasCharacter(Probe); } catch { return false; }
        }

        private static string Name(Font f) { return f == null ? "<null>" : f.name; }
    }
}
