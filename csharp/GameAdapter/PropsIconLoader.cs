/// <summary>取物品图标：①送礼那一刻从游戏原生图标控件抠真 Sprite 按图标键落盘 PNG；
/// ②聊天卡片/历史回放按同一图标键读盘；③再退游戏原生 CreatePropsIcon 与内存 Sprite 索引兜底。
///
/// 为什么落盘：游戏图标装在 SpriteAtlas 里，Resources.FindObjectsOfTypeAll<Sprite>() 索引不到（12-18 实证：
/// 卡片又降级成"六"字色块）。而大脑不持游戏对象、只透传图标字符串，历史回放时道具对象早已不在——
/// 只有"图标键 → 磁盘 PNG"能跨会话稳定复现真图。落盘走 PortraitCache 已验证的 EncodeToPNG/LoadImage。
///
/// 不去猜 g.res.Load 的键：12-12 平台笔记第 13 条实证失败会把那个键永久毒成 null。
/// 三条都拿不到就返回 null，调用方画品质色首字块 —— 图标缺失不许让选物面板/卡片变空。
/// </summary>
using System;
using System.IO;
using System.Text;
using System.Collections.Generic;
using System.Reflection;
using UnityEngine;
using UnityEngine.UI;

namespace AIWord.GameAdapter
{
    internal static class PropsIconLoader
    {
        private static MethodInfo _native;
        private static bool _nativeSearched;
        private static Dictionary<string, Sprite> _byName;
        private static readonly Dictionary<string, Sprite> _cache = new Dictionary<string, Sprite>();
        /// <summary>12-19：选物面板渲染时注册的真 Sprite，按图标键索引。Reset() 不清——
        /// 同进程内卡片/回放直接复用游戏原生图标，零裁切零损失（用户"图标要再次利用"）。
        /// 重启后此表空，退磁盘 PNG 兜底。</summary>
        private static readonly Dictionary<string, Sprite> _live = new Dictionary<string, Sprite>();
        private static readonly HashSet<string> _saved = new HashSet<string>();
        private static string _dir = "";
        private static bool _logged;
        private static bool _emptyKeyLogged;

        internal static void Reset()
        {
            _cache.Clear();
            _byName = null;
            _logged = false;
            _emptyKeyLogged = false;
            // _saved / _dir / _live 是跨 UI 重建的事实，不清：
            //   _saved 避免重复落盘；_live 保留选物时注册的真 Sprite 供卡片复用。
        }

        /// <summary>gift_icons 目录，由 Runtime.Boot 设置（游戏根 UserData/AIWord/gift_icons）。</summary>
        internal static void SetDir(string dir)
        {
            _dir = dir ?? "";
            try { if (_dir.Length > 0) Directory.CreateDirectory(_dir); } catch { }
        }

        /// <summary>成功返回游戏原生图标控件，失败返回 null（调用方自己降级）。</summary>
        internal static GameObject TryNativeIcon(object props, Transform parent, Action<string> log)
        {
            if (props == null || parent == null) return null;
            try
            {
                EnsureNative(log);
                if (_native == null) return null;
                object player = NpcProbe.PlayerUnit();
                var ps = _native.GetParameters();
                var args = new object[ps.Length];
                for (int i = 0; i < ps.Length; i++)
                {
                    Type t = ps[i].ParameterType;
                    if (t == typeof(Transform)) args[i] = parent;
                    else if (t == typeof(float)) args[i] = 1f;
                    else if (t == typeof(bool)) args[i] = true;
                    else if (t == typeof(string)) args[i] = "";
                    else if (t.IsInstanceOfType(props)) args[i] = props;
                    else if (player != null && t.IsInstanceOfType(player)) args[i] = player;
                    else args[i] = null;
                }
                object made = _native.Invoke(null, args);
                // 返回的是游戏自己的 UIIconItemBase，不是 GameObject —— 按成员读，别强转。
                var go = PropsProbe.Get(made, "gameObject") as GameObject;
                if (go != null && go.activeSelf) return go;
            }
            catch (Exception e) { log?.Invoke("[gift] 原生图标没出来（退色块）：" + e.Message); }
            return null;
        }

        /// <summary>道具数据对象上的 icon 键（给送礼明细透传用；大脑不持游戏对象，只能传字符串）。</summary>
        internal static string IconKey(object propsItem)
        {
            if (propsItem == null) return "";
            try
            {
                var f = propsItem.GetType().GetField("icon",
                    BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance);
                if (f != null) return Convert.ToString(f.GetValue(propsItem)) ?? "";
            }
            catch { }
            return "";
        }

        /// <summary>送礼明细/落盘共用的图标键。12-18 实证：这版游戏的 propsItem.icon 反射读出来是空串，
        /// 只靠它整条链静默降级（选物面板能显示真图是走原生控件，和这个字段无关）。
        /// 道具名是已确证可读的字段（左侧列表就靠它），拿它当键能让落盘和卡片读盘都命中同一份 PNG。</summary>
        internal static string KeyOf(object propsItem, string name)
        {
            string icon = IconKey(propsItem);
            return string.IsNullOrEmpty(icon) ? (name ?? "") : icon;
        }

        /// <summary>送礼那一刻：从原生图标控件抠出真 Sprite，按图标键落盘 PNG。
        /// 每个图标键只落一次；失败留日志，不静默。</summary>
        internal static void Remember(string icon, GameObject native, Action<string> log)
        {
            if (string.IsNullOrEmpty(icon))
            {
                if (!_emptyKeyLogged)
                {
                    _emptyKeyLogged = true;
                    log?.Invoke("[gift] 图标落盘没做：图标键是空串（道具名兜底也没读到）");
                }
                return;
            }
            if (native == null) { log?.Invoke("[gift] 图标落盘没做 " + icon + "：原生图标控件没建起来"); return; }
            if (_dir.Length == 0) { log?.Invoke("[gift] 图标落盘没做 " + icon + "：目录没设（Runtime.Boot 没跑到？）"); return; }
            if (_saved.Contains(icon)) return;
            _saved.Add(icon);
            string file = FileOf(icon);
            try
            {
                Sprite live = null;
                Texture2D small = PickIcon(native, log, icon, out live);
                // 首选：把原生控件里的真 Sprite 注册进 _live——同进程卡片/回放直接复用这张，
                // 零裁切零色偏（12-19 用户："图标应该再次利用"）。Reset 不清 _live。
                if (live != null) _live[icon] = live;
                if (small == null) return;
                try
                {
                    byte[] png = ImageConversion.EncodeToPNG(small);
                    Directory.CreateDirectory(Path.GetDirectoryName(file));
                    // 12-19 真机：旧版抠到共用黑底，磁盘上 12 张坏 PNG 全同。必须覆盖，
                    // 不能因 File.Exists 早退让坏图永远留着（_saved 已保证每键每进程只落一次）。
                    File.WriteAllBytes(file, png);
                    log?.Invoke("[gift] 图标落盘 " + icon + " → " + small.width + "²（" + png.Length + " B）"
                                + (live != null ? " +真Sprite已注册" : ""));
                }
                finally { UnityEngine.Object.Destroy(small); }
            }
            catch (Exception e) { log?.Invoke("[gift] 图标落盘失败 " + icon + "：" + e.Message); }
        }

        /// <summary>12-19 真机根因：原生控件里第一个有 sprite 的 Image 是共用的黑色品质底
        /// （12 个道具落盘 md5 全同、颜色桶=1 全黑），不是各自的真图标。改为遍历所有 Image 的
        /// sprite/overrideSprite，逐个裁 96² 后按"颜色桶数"评分，取最像道具图的那个落盘；
        /// 输掉的临时纹理立即销毁。全程打候选日志，颜色桶=1 的纯色块一眼可辨。</summary>
        private static Texture2D PickIcon(GameObject native, Action<string> log, string icon, out Sprite live)
        {
            Texture2D best = null;
            Sprite bestSprite = null;
            int bestRank = -1;
            int bestBuckets = -1;
            int tried = 0;
            live = null;

            // 12-19 两轮真机结论：**不靠颜色定生死**。原生控件里共用装饰 G:imgIcon1
            // rect=78x66/色桶=62 对所有道具恒定，比多数真图(44~50桶)还高——按色桶挑会 9/12 件
            // 抠到同一张共用图。真图在图标槽 G:imgIcon2（rect 各道具不同）。
            // 新判据（按优先级，颜色只在同级内做次级裁决）：
            //   rank 3 = 名字含 icon2（真图槽，实测就是它）
            //   rank 2 = 名字含 icon（其它图标槽）
            //   rank 1 = 名字不含装饰词但含 item/props（疑似）
            //   装饰槽 bg/focal/frame/mask/border 直接排除；rank 0 未知兜底。
            Action<Sprite, Texture, Rect, string> tryOne = delegate(Sprite sp, Texture src, Rect r, string label)
            {
                if (src == null || src.width <= 0 || src.height <= 0) return;
                string low = (label ?? "").ToLowerInvariant();
                if (low.Contains("bg") || low.Contains("focal") || low.Contains("frame")
                    || low.Contains("mask") || low.Contains("border")) return;  // 装饰槽，绝不可能是道具图
                int rank = low.Contains("icon2") ? 3 : (low.Contains("icon") ? 2
                         : ((low.Contains("item") || low.Contains("props")) ? 1 : 0));
                tried++;
                Texture2D small = null;
                try
                {
                    small = CropTexture(src, r);
                    if (small == null) return;
                    int buckets = ColorBuckets(small) / 1000;
                    log?.Invoke("[gift] 图标候选 " + icon + " #" + tried + " " + label + " rect="
                                + r.width + "x" + r.height + " 槽=" + rank + " 色桶=" + buckets);
                    // 先比槽位 rank，同级才比色桶——恒定 62 的共用图 rank=2，
                    // 真图 imgIcon2 rank=3，无论色桶多少都胜出。
                    if (rank > bestRank || (rank == bestRank && buckets > bestBuckets))
                    {
                        if (best != null) UnityEngine.Object.Destroy(best);
                        best = small;
                        bestSprite = sp;              // 记下真 Sprite 供 _live 复用
                        bestRank = rank;
                        bestBuckets = buckets;
                    }
                    else UnityEngine.Object.Destroy(small);
                }
                catch { if (small != null) UnityEngine.Object.Destroy(small); }
            };
            try
            {
                // 真图挂在 Image.sprite / Image.overrideSprite，也可能在 RawImage.texture —— 全扫。
                var imgs = native.GetComponentsInChildren<Image>(true);
                for (int i = 0; i < imgs.Length; i++)
                {
                    var im = imgs[i];
                    if (im.sprite != null && im.sprite.texture != null)
                        tryOne(im.sprite, im.sprite.texture, im.sprite.rect, "Image:" + im.name);
                    if (im.overrideSprite != null && im.overrideSprite.texture != null && im.overrideSprite != im.sprite)
                        tryOne(im.overrideSprite, im.overrideSprite.texture, im.overrideSprite.rect, "Override:" + im.name);
                }
                var raws = native.GetComponentsInChildren<RawImage>(true);
                for (int i = 0; i < raws.Length; i++)
                {
                    var rw = raws[i];
                    Texture t = rw.texture;   // 声明基类 Texture，不向下转型（PortraitCache 铁律）
                    if (t != null) tryOne(null, t, new Rect(0, 0, t.width, t.height), "Raw:" + rw.name);
                }
            }
            catch (Exception e) { log?.Invoke("[gift] 图标候选遍历失败 " + icon + "：" + e.Message); }
            if (best == null) log?.Invoke("[gift] 图标落盘跳过 " + icon + "（" + tried + " 个候选都裁不出图）");
            live = bestSprite;
            return best;
        }

        /// <summary>评分=不透明像素的颜色桶数(各通道高3位,0~511)×1000 + 不透明覆盖率×1000。
        /// 纯色黑底(实测 1 桶/47%)=1473；彩色道具图几十桶→远超。覆盖率作次级权重，
        /// 防"零星几个彩点"胜过整块真图。</summary>
        private static int ColorBuckets(Texture2D tex)
        {
            try
            {
                Color32[] px = tex.GetPixels32();
                bool[] seen = new bool[512];
                int buckets = 0, opaque = 0;
                for (int i = 0; i < px.Length; i++)
                {
                    Color32 c = px[i];
                    if (c.a < 32) continue;
                    opaque++;
                    int b = ((c.r >> 5) << 6) | ((c.g >> 5) << 3) | (c.b >> 5);
                    if (!seen[b]) { seen[b] = true; buckets++; }
                }
                return buckets * 1000 + (opaque * 1000 / Mathf.Max(1, px.Length));
            }
            catch { return 0; }
        }

        /// <summary>聊天卡片/历史回放按图标键取图：内存 → 磁盘 PNG → 内存 Sprite 索引兜底 → null。</summary>
        internal static Sprite ByIcon(string icon, Action<string> log)
        {
            if (string.IsNullOrEmpty(icon))
            {
                if (!_emptyKeyLogged)
                {
                    _emptyKeyLogged = true;
                    log?.Invoke("[gift] 卡片图标没画：明细里图标键是空串（老消息或落盘那步失败）");
                }
                return null;
            }
            Sprite hit;
            // 首选：选物面板渲染时注册的真 Sprite——同进程零裁切复用（用户"再次利用"）。
            if (_live.TryGetValue(icon, out hit) && hit != null) return hit;
            if (_cache.TryGetValue(icon, out hit) && hit != null) return hit;
            try
            {
                string file = FileOf(icon);
                if (_dir.Length > 0 && File.Exists(file))
                {
                    var tex = new Texture2D(2, 2, TextureFormat.RGBA32, false);
                    if (ImageConversion.LoadImage(tex, File.ReadAllBytes(file)))
                    {
                        hit = Sprite.Create(tex, new Rect(0, 0, tex.width, tex.height), new Vector2(0.5f, 0.5f));
                        _cache[icon] = hit;
                        return hit;
                    }
                    UnityEngine.Object.Destroy(tex);
                }
            }
            catch { }
            // 兜底：老路子（内存 Sprite 索引）——历史库里没有 PNG 时的降级，命中算赚到。
            try
            {
                EnsureIndex();
                hit = Lookup(icon);
                if (hit != null) { _cache[icon] = hit; return hit; }
            }
            catch { }
            if (!_logged)
            {
                _logged = true;
                log?.Invoke("[gift] 图标未命中（退品质色块）：" + icon + "（磁盘 " + (_dir.Length > 0 ? "有" : "未设") + "）");
            }
            return null;
        }

        internal static Sprite Get(object propsItem, string name, Action<string> log)
        {
            if (propsItem == null || string.IsNullOrEmpty(name)) return null;
            string icon = IconKey(propsItem);
            Sprite sp = ByIcon(icon, log);
            if (sp != null) return sp;
            Sprite cached;
            if (_cache.TryGetValue(name, out cached)) return cached;
            _cache[name] = null;
            return null;
        }

        /// <summary>任意 Texture 的 rect 子区域裁成 96² 可读纹理（GPU blit，绕开 atlas 不可读的 GetPixels 限制）。
        /// Blit 形参是声明基类 Texture，native 指针原样透传，Image.sprite.texture 与 RawImage.texture 都适用。</summary>
        private static Texture2D CropTexture(Texture src, Rect r)
        {
            const int Size = 96;
            RenderTexture tmp = null;
            var prev = RenderTexture.active;
            try
            {
                tmp = RenderTexture.GetTemporary(Size, Size, 0, RenderTextureFormat.ARGB32);
                Vector2 scale = new Vector2(r.width / Mathf.Max(1f, src.width), r.height / Mathf.Max(1f, src.height));
                Vector2 off = new Vector2(r.x / Mathf.Max(1f, src.width), r.y / Mathf.Max(1f, src.height));
                Graphics.Blit(src, tmp, scale, off);
                RenderTexture.active = tmp;
                var shot = new Texture2D(Size, Size, TextureFormat.RGBA32, false);
                shot.ReadPixels(new Rect(0, 0, Size, Size), 0, 0);
                shot.Apply(false, false);
                return shot;
            }
            finally
            {
                RenderTexture.active = prev;
                if (tmp != null) RenderTexture.ReleaseTemporary(tmp);
            }
        }

        /// <summary>图标键 → 安全文件名（hex 编码，超长截哈希，避免路径分隔符/中文非法字符）。</summary>
        private static string FileOf(string icon)
        {
            byte[] bs = Encoding.UTF8.GetBytes(icon);
            string hex;
            if (bs.Length <= 80)
            {
                var sb = new StringBuilder(bs.Length * 2);
                for (int i = 0; i < bs.Length; i++) sb.Append(bs[i].ToString("x2"));
                hex = sb.ToString();
            }
            else
            {
                uint h = 2166136261;
                for (int i = 0; i < bs.Length; i++) { h ^= bs[i]; h *= 16777619; }
                hex = h.ToString("x8");
            }
            return Path.Combine(_dir, hex + ".png");
        }

        private static void EnsureNative(Action<string> log)
        {
            if (_nativeSearched) return;
            _nativeSearched = true;
            try
            {
                foreach (var asm in AppDomain.CurrentDomain.GetAssemblies())
                {
                    if (!string.Equals(asm.GetName().Name, "Assembly-CSharp", StringComparison.Ordinal)) continue;
                    var t = asm.GetType("UIIconTool");
                    if (t == null) break;
                    foreach (var m in t.GetMethods(BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Static))
                        if (m.Name == "CreatePropsIcon" && m.GetParameters().Length >= 4) { _native = m; break; }
                    break;
                }
                if (_native == null) log?.Invoke("[gift] 没找到 UIIconTool.CreatePropsIcon → 走磁盘/内存 Sprite/色块");
            }
            catch (Exception e) { log?.Invoke("[gift] 图标类型探测失败：" + e.Message); }
        }

        private static void EnsureIndex()
        {
            if (_byName != null) return;
            _byName = new Dictionary<string, Sprite>();
            try
            {
                var all = Resources.FindObjectsOfTypeAll<Sprite>();
                if (all == null) return;
                for (int i = 0; i < all.Length; i++)
                {
                    var s = all[i];
                    if (s == null || string.IsNullOrEmpty(s.name)) continue;
                    string low = s.name.ToLowerInvariant();
                    if (!_byName.ContainsKey(low)) _byName[low] = s;
                }
            }
            catch { }
        }

        private static Sprite Lookup(string icon)
        {
            if (string.IsNullOrEmpty(icon) || _byName == null || _byName.Count == 0) return null;
            Sprite sp;
            string low = icon.ToLowerInvariant();
            if (_byName.TryGetValue(low, out sp)) return sp;
            foreach (var kv in _byName)
                if (kv.Key.Length >= low.Length && kv.Key.Contains(low)) return kv.Value;
            return null;
        }
    }
}
