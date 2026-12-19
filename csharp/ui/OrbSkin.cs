// OrbSkin —— 悬浮球四款自选贴图的读盘与缓存（12-16）。
//
// 为什么走磁盘 PNG 而不是程序化 Sprite.Create：
//   12-15 真机血泪教训——程序化贴图在 IL2CPP 下渲染成空白，把球整块吃掉；
//   而头像快照 PortraidCache 用 ImageConversion.LoadImage(File.ReadAllBytes) 读盘已被真机验证可行。
//   四款写实图（云纹玉/太极/竹叶/辅字）只有贴图才画得出浮雕/金箔，故复用头像那条读盘路。
//
// 图层职责：本类只负责"把当前样式的 Texture2D 交出去"，怎么贴、怎么缩放、兜底，全在 Painter.BuildBall。
// 贴图读不到（没投资源/坏文件/IL2CPP 裁了 API）→ TryGet 返回 false，Painter 露纯色球兜底，功能不丢。
//
// 线程：仅 Unity 主线程（LoadImage 与 Texture2D 构造必须在主线程）。四张 128² 小图同步读，<2ms。
using System;
using System.Collections.Generic;
using System.IO;
using UnityEngine;

namespace AIWord
{
    internal static class OrbSkin
    {
        /// <summary>四款样式的稳定 key（写进 config 的 orb_style）。顺序即设置页按钮顺序。</summary>
        internal static readonly string[] Keys = { "jade", "taiji", "bamboo", "fu" };
        internal static readonly string[] Labels = { "青玉流云", "太极阴阳", "鎏金竹韵", "玄墨侠辅" };
        internal const string DefaultKey = "jade";

        private static string _dir;
        private static readonly Dictionary<string, Texture2D> _cache = new Dictionary<string, Texture2D>();
        internal static Action<string> Log = delegate { };

        /// <summary>游戏根 UserData/AIWord/orbs/，由 Runtime.Boot 设置。</summary>
        internal static void SetDir(string dir) { _dir = dir; }

        /// <summary>样式 key 是否合法；不认识的 config 值回落默认，绝不让越界 key 打爆数组。</summary>
        internal static bool IsValid(string key)
        {
            if (string.IsNullOrEmpty(key)) return false;
            for (int i = 0; i < Keys.Length; i++) if (Keys[i] == key) return true;
            return false;
        }

        internal static string Normalize(string key) { return IsValid(key) ? key : DefaultKey; }

        /// <summary>取当前样式的贴图：命中缓存直接回，否则从磁盘 LoadImage 读一次并缓存。
        /// 失败返回 false 且 tex=null——Painter 据此露纯色兜底球。</summary>
        internal static bool TryGet(string key, out Texture2D tex)
        {
            tex = null;
            key = Normalize(key);
            Texture2D cached;
            if (_cache.TryGetValue(key, out cached)) { if (cached != null) { tex = cached; return true; } _cache.Remove(key); }
            if (string.IsNullOrEmpty(_dir)) return false;
            string file = Path.Combine(_dir, key + ".png");
            try
            {
                if (!File.Exists(file)) { Log("[orb] 样式「" + key + "」贴图不存在：" + file + " → 用纯色兜底球"); return false; }
                var t = new Texture2D(2, 2, TextureFormat.RGBA32, false);
                if (!ImageConversion.LoadImage(t, File.ReadAllBytes(file)))
                {
                    Log("[orb] 样式「" + key + "」贴图读不出来（坏 PNG）→ 用纯色兜底球");
                    UnityEngine.Object.Destroy(t);
                    return false;
                }
                t.wrapMode = TextureWrapMode.Clamp;
                t.filterMode = FilterMode.Bilinear;
                _cache[key] = t;
                Log("[orb] 样式「" + key + "」贴图已载 " + t.width + "x" + t.height);
                tex = t;
                return true;
            }
            catch (Exception e) { Log("[orb] 样式「" + key + "」贴图读盘失败：" + e.Message + " → 用纯色兜底球"); return false; }
        }

        /// <summary>换样式/换主题重建画布时调：不清缓存（图没变），只留接口给将来热替换贴图用。</summary>
        internal static void ResetMemory()
        {
            foreach (var kv in _cache)
                if (kv.Value != null) { try { UnityEngine.Object.Destroy(kv.Value); } catch { } }
            _cache.Clear();
        }
    }
}
