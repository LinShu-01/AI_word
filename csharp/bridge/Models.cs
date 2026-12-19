// 模型档位：大脑下发的清单（boot 与 model_list 同一形状），双手只照画，不判断能不能用。
// 密钥不在这里 —— 界面上只有 HasKey，输入的那串只回传给大脑落盘。
using System.Collections.Generic;

namespace AIWord
{
    public sealed class ModelEntry
    {
        public string Id = "";
        public string Label = "";
        public string BaseUrl = "";
        public string Model = "";
        public string Effort = "medium";
        public string Why = "";
        public int Context;
        public bool Thinking;
        public bool Visible = true;
        public bool Custom;
        public bool NeedsKey = true;
        public bool HasKey;
        public bool Ready = true;

        public static List<ModelEntry> FromFrame(Frame f)
        {
            var outList = new List<ModelEntry>();
            var arr = f != null && f.Data != null && f.Data.ContainsKey("models")
                ? Json.AsArray(f.Data["models"]) : null;
            if (arr == null) return outList;
            foreach (var raw in arr)
            {
                var d = Json.AsObject(raw);
                if (d == null) continue;
                var m = new ModelEntry
                {
                    Id = Json.Str(d, "id"),
                    Label = Json.Str(d, "label", Json.Str(d, "id", "未命名")),
                    BaseUrl = Json.Str(d, "base_url"),
                    Model = Json.Str(d, "model"),
                    Effort = Json.Str(d, "thinking_effort", "medium"),
                    Why = Json.Str(d, "why"),
                    Context = (int)Json.Num(d, "context_window", 0),
                    Thinking = Json.Flag(d, "thinking"),
                    Visible = Json.Flag(d, "visible", true),
                    Custom = Json.Flag(d, "custom"),
                    NeedsKey = Json.Flag(d, "needs_key", true),
                    HasKey = Json.Flag(d, "has_key"),
                    Ready = Json.Flag(d, "ready", true)
                };
                if (m.Id.Length > 0) outList.Add(m);
            }
            return outList;
        }

        /// <summary>管理面板里那一行的后缀：思考徽标 + 窗口大小 + 没就绪的原因。</summary>
        public string Meta
        {
            get
            {
                var s = (Thinking ? "思考·" + EffortLabel(Effort) + "  " : "") + KSize(Context);
                return Ready ? s : s + "（" + (Why.Length > 0 ? Why : "未就绪") + "）";
            }
        }

        public static string EffortLabel(string effort)
        {
            if (effort == "low") return "低";
            if (effort == "high") return "高";
            if (effort == "xhigh") return "极高";
            return "中";
        }

        /// <summary>token 数写成 4K/128K，和玩家在上游账单上看到的样子一致。</summary>
        public static string KSize(int tokens)
        {
            if (tokens >= 1024)
            {
                int k = tokens / 1024;
                return (tokens % 1024 == 0 ? k.ToString() : (tokens / 10240.0).ToString("0.#")) + "K";
            }
            return tokens.ToString();
        }
    }
}
