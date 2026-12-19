// 模组情报的采集侧：这台机器上装了哪些模组。
//
// 和旧项目那版最大的差别是**不用猜字段名**。旧版拿 dynamic 去试 `modName/name/title…` 一堆候选
// 并缓存命中结果，是因为它不确定形状；这里 ceildump 实测过：
//   g.mod → ModMgr，`modDatas` 是 `List<ModProject.ProjectData>`，
//   ProjectData 上直接有 `name / desc / author / ver / soleID / tags`。
// 所以按真名读，读不到就是真没有（铁律 4：先探测再动手，不裸猜）。
//
// 分四段、每段单独 try：拿不到就一行日志 + 继续下一段。整体失败返回空表并说明原因，
// 界面据此显示"没扫到"，而不是显示一个空列表让玩家以为"你没装模组"。
//
// 一段一帧地泵（`Step`）：文件 IO 在慢盘上能卡住主线程，而这一段跑在游戏对象上、必须在主线程。
// 和头像那条线的"离屏槽串行"是同一个理由。
using System;
using System.Collections.Generic;
using System.IO;
using System.Reflection;

namespace AIWord
{
    public static class ModIntelProbe
    {
        public const int Stages = 4;
        // 官方创意工坊那款游戏的 ID（旧项目实测值，兜底数目录时才用得到）
        private const string WorkshopId = "1468810";

        private static int _stage;          // 0=没开始，1..Stages=跑到第几段，Stages+1=完了
        private static string _label = "";
        private static readonly List<Dictionary<string, string>> _items =
            new List<Dictionary<string, string>>();
        private static readonly HashSet<string> _seen = new HashSet<string>();
        private static Action<string> _log = delegate { };

        public static bool Running { get { return _stage > 0 && _stage <= Stages; } }
        public static int Done { get { return _stage > Stages ? Stages : _stage - 1; } }
        public static string Label { get { return _label; } }

        public static void Begin(Action<string> log)
        {
            _log = log ?? delegate { };
            _items.Clear();
            _seen.Clear();
            _stage = 1;
        }

        public static void Cancel() { _stage = 0; _label = ""; }

        /// <summary>跑一段，返回"还有下一段"。任何一段抛异常都只留一行日志，不连带整次扫描。</summary>
        public static bool Step()
        {
            if (!Running) return false;
            int n = _stage;
            try
            {
                if (n == 1) { _label = "读游戏内的模组清单"; FromModMgr(); }
                else if (n == 2) { _label = "读已加载的模组命名空间"; FromNamespaces(); }
                else if (n == 3) { _label = "数 MelonLoader/Mods 里的 DLL"; FromMelonMods(); }
                else { _label = "兜底数工坊与导出目录"; FromDirectories(); }
            }
            catch (Exception e)
            {
                _log("[intel] 第 " + n + " 段失败（跳过该源）：" + e.Message);
            }
            _stage = n + 1;
            return _stage <= Stages;
        }

        /// <summary>取走结果并复位。同一个结果只许取一次，免得重复上报。</summary>
        public static List<Dictionary<string, string>> Take()
        {
            var copy = new List<Dictionary<string, string>>(_items);
            _items.Clear();
            _seen.Clear();
            _stage = 0;
            _label = "";
            return copy;
        }

        private static void Add(string name, string desc, string author, string ver, string kind)
        {
            name = (name ?? "").Trim();
            if (name.Length == 0 || IsSelf(name)) return;
            if (!_seen.Add(name)) return;          // 重名只留第一条（大脑那层还会再兜一次）
            if (desc != null && desc.Length > 300) desc = desc.Substring(0, 300);
            var d = new Dictionary<string, string>
            {
                { "name", name },
                { "desc", desc ?? "" },
                { "author", Cut(author, 64) },
                { "version", Cut(ver, 32) },
                { "kind", kind },
            };
            _items.Add(d);
        }

        private static string Cut(string s, int n)
        {
            s = (s ?? "").Trim();
            return s.Length > n ? s.Substring(0, n) : s;
        }

        /// <summary>自己不算"别人的模组"——否则 NPC 会知道玩家在用一个 AI 助手，
        /// 而那句话本来是要留给**别的** mod 的。</summary>
        private static bool IsSelf(string name)
        {
            return name.IndexOf("DngScv", StringComparison.OrdinalIgnoreCase) >= 0
                || name.IndexOf("AI辅助", StringComparison.Ordinal) >= 0;
        }

        private static void FromModMgr()
        {
            object mgr = NpcProbe.Static("mod");
            if (mgr == null) { _log("[intel] 探不到 g.mod（这条源跳过）"); return; }
            object list = NpcProbe.Member(mgr, "modDatas");
            var cnt = Prop(list, "Count");
            if (list == null || cnt == null) { _log("[intel] g.mod.modDatas 拿不到（这条源跳过）"); return; }
            int total = Convert.ToInt32(cnt);
            int before = _items.Count;
            for (int i = 0; i < total; i++)
            {
                object it = Call(list, "get_Item", i);
                if (it == null) continue;
                object pd = NpcProbe.Member(it, "projectData") ?? it;
                Add(S(pd, "name"), S(pd, "desc"), S(pd, "author"), S(pd, "ver"), "game");
            }
            // 只报 list.Count 会骗人：80 条全读不出 name 时它照样打"收到 80 条"
            _log("[intel] modDatas " + total + " 条，实收 " + (_items.Count - before) + " 条");
        }

        private static void FromNamespaces()
        {
            object mgr = NpcProbe.Static("mod");
            object list = mgr == null ? null : NpcProbe.Member(mgr, "loadModNamespace");
            var cnt = Prop(list, "Count");
            if (cnt == null) return;
            int total = Convert.ToInt32(cnt);
            int before = _items.Count;
            for (int i = 0; i < total; i++)
            {
                object nm = Call(list, "get_Item", i);
                if (nm is string) Add((string)nm, "", "", "", "game");
            }
            if (total > 0) _log("[intel] loadModNamespace " + total + " 个，实收 "
                                 + (_items.Count - before) + " 个");
        }

        private static void FromMelonMods()
        {
            string dir = Root() + "/MelonLoader/Mods";
            if (!Directory.Exists(dir)) return;
            int n = 0;
            foreach (string f in Directory.GetFiles(dir, "*.dll"))
            {
                string name = Path.GetFileNameWithoutExtension(f);
                string ver = "";
                try { ver = System.Diagnostics.FileVersionInfo.GetVersionInfo(f).FileVersion ?? ""; }
                catch (Exception) { }
                Add(name, "", "", ver, "melon");
                n++;
            }
            if (n > 0) _log("[intel] MelonLoader/Mods 数到 " + n + " 个");
        }

        /// <summary>兜底：游戏内的清单一条都没拿到时才数目录（旧项目同样只在空的时候走）。</summary>
        private static void FromDirectories()
        {
            if (_items.Count > 0) return;
            string root = Root();
            foreach (string baseDir in new[] { root + "/steamapps/workshop/content/" + WorkshopId,
                                               Directory.GetParent(root) == null ? ""
                                                   : Directory.GetParent(root).FullName
                                                     + "/workshop/content/" + WorkshopId })
            {
                if (baseDir.Length == 0 || !Directory.Exists(baseDir)) continue;
                int n = 0;
                foreach (string d in Directory.GetDirectories(baseDir))
                {
                    if (!HasModDll(d)) continue;
                    Add(Path.GetFileName(d), "", "", "", "workshop");
                    n++;
                }
                if (n > 0) { _log("[intel] 工坊目录兜底数到 " + n + " 个"); return; }
            }
            string exp = root + "/ModExportData";
            int m = 0;
            if (Directory.Exists(exp))
            {
                foreach (string d in Directory.GetDirectories(exp))
                {
                    if (!HasModDll(d)) continue;
                    Add(Path.GetFileName(d), "", "", "", "export");
                    m++;
                }
            }
            if (m > 0) { _log("[intel] 导出目录兜底数到 " + m + " 个"); return; }
            // 四段全空时把 root 打出来：路径算错和"真没装模组"在界面上长得一样
            _log("[intel] 四段都没数到。root=「" + root + "」，"
                 + "ModExportData 存在=" + Directory.Exists(exp));
        }

        /// <summary>只认"真会加载 DLL 的那个目录形状"，免得把只放了美术资源的文件夹也算成模组。</summary>
        private static bool HasModDll(string dir)
        {
            try
            {
                string code = dir + "/ModCode/dll";
                if (!Directory.Exists(code)) return false;
                foreach (string f in Directory.GetFiles(code, "MOD_*.dll"))
                {
                    if (!IsSelf(Path.GetFileNameWithoutExtension(f))) return true;
                }
            }
            catch (Exception) { }
            return false;
        }

        private static string Root()
        {
            try { return Path.GetFullPath(UnityEngine.Application.dataPath + "/.."); }
            catch (Exception) { return ""; }
        }

        // ---- 全程反射 + 拿不到就 null（这些方法在游戏的 IL2CPP 桩上是属性，
        //      而 Unhollower 生成的成员名在不同版本会漂移，所以 field/property/getter 三样都试）----

        private static object Prop(object o, string name)
        {
            if (o == null) return null;
            var t = o.GetType();
            try
            {
                var fi = t.GetField(name, BindingFlags.Public | BindingFlags.Instance);
                if (fi != null) return fi.GetValue(o);
                var pi = t.GetProperty(name, BindingFlags.Public | BindingFlags.Instance);
                if (pi != null) return pi.GetValue(o, null);
            }
            catch (Exception) { }
            return null;
        }

        private static object Call(object o, string name, params object[] args)
        {
            if (o == null) return null;
            try
            {
                var mi = o.GetType().GetMethod(name, BindingFlags.Public | BindingFlags.Instance);
                return mi == null ? null : mi.Invoke(o, args);
            }
            catch (Exception) { return null; }
        }

        private static string S(object o, string name)
        {
            object v = NpcProbe.Member(o, name);
            return v == null ? "" : Convert.ToString(v);
        }
    }
}
