// 双手侧的连接参数，放在游戏根目录 UserData/AIWord/config.json。
//
// 为什么不写进 DLL：换端口/换热键要重打包，调试时最烦的就是这种"改一个数字重编一次"。
// 文件缺失 → 写一份默认值（首次运行就告诉用户去哪儿改）；解析失败 → 用默认值但把
// 原文留下、把错误打到日志，覆盖用户文件是绝对不能做的。
using System;
using System.Collections.Generic;
using System.IO;

namespace AIWord
{
    public sealed class Config
    {
        public string Host = "127.0.0.1";
        public int Port = 8799;
        public string Hotkey = "F7";
        // 面板开着时借哪个游戏窗口挡键（真机 allUI 里出现过的名字）。空 = 不借，只走补丁。
        public string BlockUi = "Mask";
        // 面板配色（wechat/paper/bamboo/night，见 ui/Theme.cs）与两条消息气泡的自定义色（十六进制，空 = 用色板的）。
        // 放这儿而不是大脑：这是审美，不是事实 —— 大脑不该为配色背锅，换色也不该重打包。
        public string Theme = "wechat";
        // 气泡预设名（青瓷/月白/…，见 Theme.Bubbles）。空 = 随主题。
        // 存**名字**而不是两组 hex：预设的明度要跟着主题推（墨玉在夜读底上不提亮就是糊成一片），
        // 落两组死数值等于把"随主题"这件事在下次换主题时偷偷废掉。
        public string BubblePreset = "";
        public string BubbleMine = "";
        public string BubbleTheirs = "";
        // 悬浮球样式（jade/taiji/bamboo/fu，见 ui/OrbSkin.cs）。空 = 默认青玉流云。
        // 和配色一样是审美，不进大脑；换样式会重建球但不重建面板数据。
        public string OrbStyle = "";
        // 强清键：默认不绑。登记项泄漏（人物动不了）现在由 WorldInputGate 的看门狗自动补交还，
        // 这把键只是"连看门狗都救不了"时的手动后手；想留就在配置里写个键名。见 docs/journal/2026-12-12-键位隔离。
        public string Recover = "";
        public int MaxBlocks = 200;
        // ---- 自启大脑（见 app/Launcher.cs / app/BrainLocator.cs）----
        // 默认开，**不用填路径**：游戏会自动找随包的 AIWordBrain.exe（工坊发行形态），
        // 找不到再找 python + braind.py（开发机）。braind / brain_python 只是高级用户的手动覆盖。
        // 端口已被占（玩家自己开了大脑）时 Launcher 会跳过，不会拉第二个。
        public bool BrainAutostart = true;
        public string BrainPython = "python";
        public string Braind = "";
        public string Note = "改完重启游戏生效；大脑一般不用配 —— 游戏会自动找随包的 AIWordBrain.exe；"
            + "只在你自己跑源码时才把 braind 填成 braind.py 路径、brain_python 填解释器";

        private string _path = "";

        public static Config Load(string path, Action<string> log)
        {
            var cfg = new Config();
            cfg._path = path;
            try
            {
                if (!File.Exists(path))
                {
                    Directory.CreateDirectory(Path.GetDirectoryName(path));
                    File.WriteAllText(path, Json.Write(cfg.ToDict()), new System.Text.UTF8Encoding(false));
                    log("[config] 首次运行，已写入 " + path);
                    return cfg;
                }
                var d = Json.AsObject(Json.Parse(File.ReadAllText(path)));
                if (d == null) { log("[config] 内容不是对象，用默认值（文件未改动）：" + path); return cfg; }
                cfg.Host = Json.Str(d, "host", cfg.Host);
                cfg.Port = (int)Json.Num(d, "port", cfg.Port);
                cfg.Hotkey = Json.Str(d, "hotkey", cfg.Hotkey);
                cfg.MaxBlocks = (int)Json.Num(d, "max_blocks", cfg.MaxBlocks);
                cfg.BlockUi = Json.Str(d, "block_ui", cfg.BlockUi);
                cfg.Recover = Json.Str(d, "recover", cfg.Recover);
                cfg.Theme = Json.Str(d, "theme", cfg.Theme);
                cfg.BubblePreset = Json.Str(d, "bubble_preset", cfg.BubblePreset);
                cfg.BubbleMine = Json.Str(d, "bubble_mine", cfg.BubbleMine);
                cfg.BubbleTheirs = Json.Str(d, "bubble_theirs", cfg.BubbleTheirs);
                cfg.OrbStyle = Json.Str(d, "orb_style", cfg.OrbStyle);
                cfg.BrainAutostart = Json.Flag(d, "brain_autostart", cfg.BrainAutostart);
                cfg.BrainPython = Json.Str(d, "brain_python", cfg.BrainPython);
                cfg.Braind = Json.Str(d, "braind", cfg.Braind);
            }
            catch (Exception e)
            {
                log("[config] 读取失败，用默认值：" + e.Message);
            }
            return cfg;
        }

        /// <summary>设置页写回配置：**读-改-写**。整份覆盖会把 host/port 抹掉（那份文件里不止我们写的键），
        /// 所以先读回来、只换传进来的几笔，再落盘。内存里同步一份，免得"文件是新的、这局还是旧的"。</summary>
        public bool Patch(Action<string> log, params string[][] kv)
        {
            try
            {
                var d = File.Exists(_path) ? Json.AsObject(Json.Parse(File.ReadAllText(_path))) : null;
                if (d == null) d = ToDict();
                var changed = new List<string>();
                foreach (var pair in kv)
                {
                    d[pair[0]] = pair[1];
                    Apply(pair[0], pair[1]);
                    changed.Add(pair[0] + "=" + pair[1]);
                }
                File.WriteAllText(_path, Json.Write(d), new System.Text.UTF8Encoding(false));
                if (log != null) log("[config] 已写回：" + string.Join(" ", changed.ToArray()));
                return true;
            }
            catch (Exception e)
            {
                if (log != null) log("[config] 写回失败（这局仍用旧值）：" + e.Message);
                return false;
            }
        }

        private void Apply(string key, string val)
        {
            if (key == "hotkey") Hotkey = val;
            else if (key == "theme") Theme = val;
            else if (key == "bubble_preset") BubblePreset = val;
            else if (key == "bubble_mine") BubbleMine = val;
            else if (key == "bubble_theirs") BubbleTheirs = val;
            else if (key == "orb_style") OrbStyle = val;
        }

        private Dictionary<string, object> ToDict()
        {
            return new Dictionary<string, object>
            {
                { "host", Host }, { "port", Port }, { "hotkey", Hotkey },
                { "max_blocks", MaxBlocks }, { "block_ui", BlockUi }, { "recover", Recover },
                { "theme", Theme }, { "bubble_preset", BubblePreset },
                { "bubble_mine", BubbleMine }, { "bubble_theirs", BubbleTheirs },
                { "orb_style", OrbStyle },
                { "brain_autostart", BrainAutostart }, { "brain_python", BrainPython }, { "braind", Braind },
                { "note", Note },
            };
        }
    }
}
