// portrait/PortraitCache —— 立绘渲染产物的像素快照（256² 圆形 PNG + 内存 LRU）。
//
// 为什么要有这层：PortraitModel 渲染要求单位在场且槽位活着，而左列/历史行是反复重建的——
// 每行现渲既慢又会"共用槽位抓错脸"（agent_loop 的静默错脸事故）。把渲染成功那一刻的像素
// 存成快照，其余地方只读图，零渲染调用；换装/受伤靠"开对话重渲一次"自然覆盖。
//
// 铁律（agent_loop 实证，别改回去）：
// · 不得对 il2cpp 返回值做 is/as/(子类) 向下转型 —— slot.texture 的 CLR 类型恒为声明基类
//   UnityEngine.Texture，取像素统一走 Graphics.Blit(src, …)（形参就是 Texture，指针透传）。
// · 判"有没有缓存"必须看**纹理活着**，不是 key 在字典里 —— 僵尸条目会让盘上 PNG 永远读不回。
// · 同一槽位重渲别人之前必须 CancelAllCaptures，否则到期抓到的是下一个人的脸并固化成前一个人的档案。
//
// 按存档隔离：缓存目录带 world 标记文件，存档身份一变整目录作废——unitID 换档会复用，
// 上一档的脸贴到这一档同名 id 身上，和串档记忆是同一类事故。
//
// 线程：仅 Unity 主线程（RenderTexture / 文件 IO 都在帧回调里跑）。
using System;
using System.Collections.Generic;
using System.IO;
using UnityEngine;
using UnityEngine.UI;

namespace AIWord
{
    internal static class PortraitCache
    {
        private const int CaptureSize = 256;       // 显示 40~46px，3 倍超采样余量
        private const int MemCap = 64;             // ≈16MB 顶格；淘汰只丢纹理，盘上 PNG 还在
        private const float CaptureDelay = 0.15f;  // 渲染是 async：等模型渲完当帧再读
        private const int CaptureTries = 3;

        public static Action<string> Log = delegate { };

        private class Entry
        {
            public Texture2D Tex;
            public float LastUse;
        }

        private class CaptureJob
        {
            public string Id;
            public RawImage Slot;
            public float Due;
            public int Tries;
        }

        private static readonly Dictionary<string, Entry> _mem = new Dictionary<string, Entry>();
        private static readonly List<CaptureJob> _captures = new List<CaptureJob>();
        private static readonly List<string> _loadQueue = new List<string>();
        private static string _dir;
        private static string _world = "";

        public static void SetDir(string dir) { _dir = dir; }

        /// <summary>存档身份变了 → 盘+内存一起作废（调用方：NpcProbe 采集到新世界时）。</summary>
        public static void SetWorld(string world)
        {
            world = (world ?? "").Trim();
            if (world.Length == 0 || world == _world) return;
            _world = world;
            ResetMemory();
            try
            {
                string d = Dir();
                var mark = Path.Combine(d, "world");
                string old = File.Exists(mark) ? File.ReadAllText(mark).Trim() : "";
                if (old != world)
                {
                    foreach (var f in Directory.GetFiles(d, "*.png")) File.Delete(f);
                    File.WriteAllText(mark, world);
                    Log("[portrait] 存档身份变为 " + world + " → 快照目录作废重建（防跨档贴错脸）");
                }
            }
            catch (Exception e) { Log("[portrait] 换档清快照失败：" + e.Message); }
        }

        public static bool Has(string id)
        {
            if (string.IsNullOrEmpty(id)) return false;
            if (_mem.TryGetValue(id, out var e) && e.Tex != null) return true;
            try { return File.Exists(FileOf(id)); } catch { return false; }
        }

        /// <summary>有活纹理才返回 true。僵尸条目顺手清掉（判据见文件头铁律）。</summary>
        public static bool TryGet(string id, out Texture2D tex)
        {
            tex = null;
            if (string.IsNullOrEmpty(id)) return false;
            if (_mem.TryGetValue(id, out var e))
            {
                if (e.Tex != null) { e.LastUse = Time.unscaledTime; tex = e.Tex; return true; }
                _mem.Remove(id);
            }
            return false;
        }

        public static void RequestLoad(string id)
        {
            if (string.IsNullOrEmpty(id)) return;
            if (_mem.TryGetValue(id, out var e))
            {
                if (e.Tex != null) return;
                _mem.Remove(id);                       // 僵尸：清掉再入队，否则盘上的图永远回不来
            }
            if (!_loadQueue.Contains(id)) _loadQueue.Add(id);
        }

        /// <summary>每帧泵（Painter.Tick 调）：限流读盘，LoadImage 1~3ms/张，一次最多 2 张。</summary>
        public static void PumpLoad(int budget = 2)
        {
            while (budget-- > 0 && _loadQueue.Count > 0)
            {
                string id = _loadQueue[0];
                _loadQueue.RemoveAt(0);
                if (_mem.TryGetValue(id, out var pe))
                {
                    if (pe.Tex != null) continue;
                    _mem.Remove(id);
                }
                try
                {
                    string file = FileOf(id);
                    if (!File.Exists(file)) continue;
                    var tex = new Texture2D(2, 2, TextureFormat.RGBA32, false);
                    if (ImageConversion.LoadImage(tex, File.ReadAllBytes(file))) PutMem(id, tex);
                    else { UnityEngine.Object.Destroy(tex); File.Delete(file); }   // 坏 PNG 删掉，下次渲染覆盖
                }
                catch (Exception e) { Log("[portrait] 读盘 " + id + " 失败：" + e.Message); }
            }
        }

        /// <summary>渲染成功后排队快照（去重：同一 id 只留最新一份任务）。</summary>
        public static void RequestCapture(string id, RawImage slot)
        {
            if (string.IsNullOrEmpty(id) || slot == null) return;
            for (int i = 0; i < _captures.Count; i++)
            {
                if (_captures[i].Id != id) continue;
                _captures[i].Slot = slot;
                _captures[i].Due = Time.unscaledTime + CaptureDelay;
                return;
            }
            _captures.Add(new CaptureJob { Id = id, Slot = slot, Due = Time.unscaledTime + CaptureDelay });
        }

        public static bool HasPendingCapture(string id)
        {
            for (int i = 0; i < _captures.Count; i++)
                if (_captures[i].Id == id) return true;
            return false;
        }

        /// <summary>共用槽位即将渲别人之前必须调（防抓错脸，见文件头铁律）。</summary>
        public static void CancelAllCaptures()
        {
            if (_captures.Count > 0)
                Log("[portrait] 撤掉在飞快照任务 " + _captures.Count + " 个（共用槽位即将重渲）");
            _captures.Clear();
        }

        public static void PumpCapture()
        {
            for (int i = _captures.Count - 1; i >= 0; i--)
            {
                var j = _captures[i];
                if (Time.unscaledTime < j.Due) continue;
                bool done; string why = null;
                try
                {
                    if (j.Slot == null) { why = "槽位已销毁"; done = true; }
                    else done = SafeCapture(j.Id, j.Slot, out why);
                }
                catch (Exception e) { Log("[portrait] 快照 " + j.Id + " 炸了：" + e.Message); done = true; why = null; }
                if (!done && ++j.Tries < CaptureTries) { j.Due = Time.unscaledTime + 0.2f; continue; }
                if (!done) Log("[portrait] 放弃快照 " + j.Id + "（" + (why ?? "多次未就绪") + "）");
                _captures.RemoveAt(i);
            }
        }

        private static bool SafeCapture(string id, RawImage slot, out string why)
        {
            why = null;
            var tex = slot.texture;                    // 声明类型恒为 Texture —— 不做任何向下转型
            if (tex == null) { why = "槽位无纹理"; return false; }
            if (tex.width <= 0 || tex.height <= 0) { why = "纹理退化 " + tex.width + "x" + tex.height; return false; }
            Texture2D shot;
            try { shot = BlitToSmall(tex); }
            catch (Exception e) { why = "取像素异常 " + e.Message; return false; }
            if (shot == null) { why = "取像素失败"; return false; }
            CircleBake(shot);
            try
            {
                byte[] png = ImageConversion.EncodeToPNG(shot);
                string file = FileOf(id);
                Directory.CreateDirectory(Path.GetDirectoryName(file));
                File.WriteAllBytes(file, png);
            }
            catch (Exception e) { why = "落盘失败 " + e.Message; UnityEngine.Object.Destroy(shot); return false; }
            PutMem(id, shot);
            Log("[portrait] 已快照 " + id + "（" + tex.width + "x" + tex.height + " → 256² 圆形）");
            return true;
        }

        /// <summary>任意 Texture → 256² 可读纹理（居中方裁 + GPU 双线性缩小）。
        /// Blit 只吃声明类型 Texture，一条路覆盖 RT/Texture2D/其它子类。</summary>
        private static Texture2D BlitToSmall(Texture src)
        {
            RenderTexture tmp = null;
            var prev = RenderTexture.active;
            try
            {
                tmp = RenderTexture.GetTemporary(CaptureSize, CaptureSize, 0, RenderTextureFormat.ARGB32);
                float s = Mathf.Min(src.width, src.height);
                Graphics.Blit(src, tmp,
                    new Vector2(s / src.width, s / src.height),
                    new Vector2((1f - s / src.width) * 0.5f, (1f - s / src.height) * 0.5f));
                RenderTexture.active = tmp;
                var shot = new Texture2D(CaptureSize, CaptureSize, TextureFormat.RGBA32, false);
                shot.ReadPixels(new Rect(0, 0, CaptureSize, CaptureSize), 0, 0);
                shot.Apply(false, false);
                return shot;
            }
            finally
            {
                RenderTexture.active = prev;
                if (tmp != null) RenderTexture.ReleaseTemporary(tmp);
            }
        }

        /// <summary>原地圆形 alpha 烘焙（圆外=0、边 1px 抗锯齿）。agent_loop 逐像素实证：
        /// 方向天然正立，别补翻转。</summary>
        private static void CircleBake(Texture2D t)
        {
            int size = t.width;
            Color32[] px = t.GetPixels32();
            float r = size * 0.5f;
            for (int y = 0; y < size; y++)
            {
                float dy = y + 0.5f - r;
                int row = y * size;
                for (int x = 0; x < size; x++)
                {
                    float dx = x + 0.5f - r;
                    float edge = Mathf.Clamp01(r - Mathf.Sqrt(dx * dx + dy * dy) + 0.5f);
                    if (edge >= 1f) continue;
                    var c = px[row + x];
                    c.a = (byte)(c.a * edge);
                    px[row + x] = c;
                }
            }
            t.SetPixels32(px);
            t.Apply(false, false);
        }

        public static void ResetMemory()
        {
            foreach (var kv in _mem)
                if (kv.Value.Tex != null) { try { UnityEngine.Object.Destroy(kv.Value.Tex); } catch { } }
            _mem.Clear();
            _captures.Clear();
            _loadQueue.Clear();
        }

        private static void PutMem(string id, Texture2D tex)
        {
            if (_mem.TryGetValue(id, out var e))
            {
                if (e.Tex != null && !ReferenceEquals(e.Tex, tex)) { try { UnityEngine.Object.Destroy(e.Tex); } catch { } }
                e.Tex = tex; e.LastUse = Time.unscaledTime;
            }
            else _mem[id] = new Entry { Tex = tex, LastUse = Time.unscaledTime };
            Evict();
        }

        private static void Evict()
        {
            if (_mem.Count <= MemCap) return;
            string oldest = null; float t = float.MaxValue;
            foreach (var kv in _mem)
                if (kv.Value.LastUse < t) { t = kv.Value.LastUse; oldest = kv.Key; }
            if (oldest == null) return;
            var e = _mem[oldest];
            if (e.Tex != null) { try { UnityEngine.Object.Destroy(e.Tex); } catch { } }
            _mem.Remove(oldest);
        }

        private static string FileOf(string id)
        {
            var arr = id.ToCharArray();
            for (int i = 0; i < arr.Length; i++)
            {
                char c = arr[i];
                bool ok = (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '-' || c == '_';
                if (!ok) arr[i] = '_';
            }
            return Path.Combine(Dir(), new string(arr) + ".png");
        }

        private static string Dir()
        {
            if (string.IsNullOrEmpty(_dir))
                _dir = Path.Combine(Application.persistentDataPath, "portrait_cache");
            try { Directory.CreateDirectory(_dir); } catch { }
            return _dir;
        }
    }
}
