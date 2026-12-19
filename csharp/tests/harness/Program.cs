// 进游戏之前的真链路验证：把 bridge 这几个文件链接进一个控制台程序，
// 对着真大脑进程（python scripts/braind.py）走一遍 boot / 动作 / 说话。
// 能在这里验掉的（握手、掩码帧、UTF-8、JSON、协议键）就不该留到游戏里抓。
using System;
using System.Collections.Generic;
using System.Threading;

namespace AIWord
{
    internal static class Harness
    {
        private static int _checks;
        private static readonly List<string> Fails = new List<string>();

        private static int Main(string[] argv)
        {
            // --selftest 只跑纯判据，不连大脑：改了 LauncherCore/BrainLocatorCore 先跑这个。
            bool selfTest = argv.Length > 0 && argv[0] == "--selftest";
            int port = (!selfTest && argv.Length > 0) ? int.Parse(argv[0]) : 8799;

            LauncherCoreChecks();
            BrainLocatorChecks();
            JsonChecks();
            EndDecisionChecks();
            ChoiceBufferChecks();
            if (selfTest) return Report();

            Console.WriteLine("[harness] 连 127.0.0.1:" + port);

            var link = new BrainLink("127.0.0.1", port, 1000);
            link.Start();

            Frame boot;
            if (!Wait(link, 10000, out boot)) { Fail("没等到 boot 帧（大脑进程没起？端口对不上？）"); return Report(); }
            Check(boot.Kind == Protocol.EvBoot, "首帧是 boot，实际是 " + boot.Kind);
            var actions = boot.Data != null && boot.Data.ContainsKey("actions")
                ? Json.AsArray(boot.Data["actions"]) : null;
            Check(actions != null && actions.Count > 0, "boot 带回了动作清单");
            Console.WriteLine("[harness] 动作 " + (actions == null ? 0 : actions.Count) + " 个：" + Labels(actions));

            Console.WriteLine("[harness] 发 npc_list（两位）→ 期待 contacts 帧带回真名");
            var npcs = new List<NpcRef>
            {
                new NpcRef { Id = "1730157", Name = "李秋水", Relation = "师傅", Facts = Facts(
                    Pair("性别", "女"), Pair("境界", "凝丹期"), Pair("宗门", "天山派"),
                    Pair("对你的态度", "亲近")) },
                new NpcRef { Id = "44", Name = "上官云梦", Relation = "" },
            };
            Check(link.Send(Protocol.NpcList(npcs, "P1")), "npc_list 发出");
            Frame contacts;
            if (!WaitFor(link, 4000, Protocol.EvContacts, out contacts)) Fail("没等到 contacts 帧");
            else
            {
                var rows = contacts.Data != null && contacts.Data.ContainsKey("npcs")
                    ? Json.AsArray(contacts.Data["npcs"]) : null;
                Check(rows != null && rows.Count >= 2, "contacts 带回 " + (rows == null ? 0 : rows.Count) + " 条");
                Console.WriteLine("[harness] 通讯录：" + ContactLabels(rows));
                Check(HasName(rows, "李秋水"), "下发条目带 name（不是只有 unitID）");
            Console.WriteLine("[harness] 带资料的人数看 braind 日志的「带游戏资料 N 位」");
            }

            Console.WriteLine("[harness] 发 prompt_list → 期待 prompts 帧带回分组与现值（只读，不落盘）");
            Check(link.Send(Protocol.PromptList("上官云梦")), "prompt_list 发出");
            Frame prompts;
            if (!WaitFor(link, 4000, Protocol.EvPrompts, out prompts)) Fail("没等到 prompts 帧");
            else
            {
                var items = prompts.Data != null && prompts.Data.ContainsKey("items")
                    ? Json.AsArray(prompts.Data["items"]) : null;
                Check(items != null && items.Count >= 5, "提示词清单 " + (items == null ? 0 : items.Count) + " 条");
                bool hasRules = false, bigBasis = false, allHaveText = items != null && items.Count > 0;
                foreach (var o in items ?? new List<object>())
                {
                    var d = Json.AsObject(o);
                    if (d == null) continue;
                    string key = Json.Str(d, "key");
                    if (key == "chat.style") hasRules = true;
                    // 内置那份八荒设定要真到界面（7700 字）：只在大脑里而清单帧没带出去，界面上就看不到
                    if (key == "world.basis" && Json.Str(d, "text").Length > 5000) bigBasis = true;
                    if (!d.ContainsKey("text")) allHaveText = false;
                    if (Json.Int(d, "allowance", 0) < 8000) allHaveText = false;
                }
                Check(hasRules, "清单里有 chat.style（聊天方式那段）");
                Check(bigBasis, "基础世界观带着内置全文到界面（不是回到旧的一句话默认）");
                Check(allHaveText, "每条都带 text（编辑框要有初值，否则保存会把默认抹空）");
            }

            Console.WriteLine("[harness] 发 run_action(lundao) → 期待上屏块 + 回话");
            Check(link.Send(Protocol.RunAction("上官云梦", "lundao")), "run_action 发出");
            int rendered = Drain(link, 30000);
            Check(rendered >= 2, "两条 ui_render（自己那句 + 回话），实际 " + rendered);

            Console.WriteLine("[harness] 发 player_message（含中文）→ 看一回合的帧到达顺序");
            string ask = "在吗？我在练剑";
            Check(link.Send(Protocol.PlayerMessage("上官云梦", ask)), "player_message 发出");
            var turn = TakeTurn(link, 40000);
            Console.WriteLine("[harness]   到达顺序：" + string.Join(" ", turn.Kinds.ToArray()));
            Check(turn.MineAt >= 0 && turn.Mine == ask, "自己那句第一个到（不等模型），拿到「" + turn.Mine + "」");
            Check(turn.Final.Length > 0, "回话最终上了屏：" + Short(turn.Final));
            Check(turn.Typing, "有「对方正在输入」这一行");
            Check(turn.TurnId.Length > 0, "最终气泡带回合号 msg_id（双手靠它把增量换成这一句，而不是新起一句）");
            Check(turn.Deltas.Length == 0 || turn.Deltas.Trim() == turn.Final.Trim(),
                  turn.Deltas.Length == 0
                    ? "这一路没走流式（上游不支持 stream 或没配模型）—— 整段回话照样上屏"
                    : "增量拼起来 = 最终那句（丢一段玩家就会看到半截话）");

            link.Stop();
            return Report();
        }

        /// <summary>一回合收到的东西：帧型顺序、自己那句、最终那句、拼起来的增量、回合号。</summary>
        private sealed class Turn
        {
            public List<string> Kinds = new List<string>();
            public string Mine = "";
            public string Final = "";
            public string Deltas = "";
            public string TurnId = "";
            public bool Typing;
            public int MineAt = -1;
        }

        /// <summary>发完一句之后一直收到"没帧了"为止（比固定时长稳：模型快慢不定）。</summary>
        private static Turn TakeTurn(BrainLink link, int ms)
        {
            var t = new Turn();
            int spent = 0;
            while (spent < ms)
            {
                Frame f;
                if (!link.Poll(out f)) { Thread.Sleep(80); spent += 80; continue; }
                spent = 0;   // 还在来帧就续期，别把"模型说得慢"当成"回合结束"
                t.Kinds.Add(f.Kind);
                if (f.Kind == Protocol.EvNpcTyping)
                {
                    if (!string.IsNullOrEmpty(f.Str("msg_id"))) t.TurnId = f.Str("msg_id");
                    if (Json.Flag(f.Data, "on", false)) t.Typing = true;
                }
                else if (f.Kind == Protocol.EvNpcAppend) t.Deltas += f.Str("delta");
                else if (f.Kind == Protocol.EvUiRender)
                {
                    string text = FirstBlockText(f);
                    if (f.Str("side") == "player" && t.MineAt < 0) { t.Mine = text; t.MineAt = t.Kinds.Count - 1; }
                    if (f.Str("side") == "npc")
                    {
                        t.Final = text;
                        if (!string.IsNullOrEmpty(f.Str("msg_id"))) t.TurnId = f.Str("msg_id");
                    }
                }
            }
            return t;
        }

        private static string FirstBlockText(Frame f)
        {
            var arr = f.Data != null && f.Data.ContainsKey("blocks")
                ? Json.AsArray(f.Data["blocks"]) : null;
            if (arr == null || arr.Count == 0) return "";
            var d = Json.AsObject(arr[0]);
            return d == null ? "" : Json.Str(d, "text", "");
        }

        private static string Short(string s)
        {
            if (string.IsNullOrEmpty(s)) return "";
            return s.Length <= 40 ? s : s.Substring(0, 40) + "…";
        }

        private static bool Wait(BrainLink link, int ms, out Frame frame)
        {
            int spent = 0;
            while (spent < ms)
            {
                if (link.Poll(out frame)) return true;
                Thread.Sleep(50);
                spent += 50;
            }
            frame = null;
            return false;
        }

        private static bool WaitFor(BrainLink link, int ms, string kind, out Frame hit)
        {
            int spent = 0;
            hit = null;
            while (spent < ms)
            {
                Frame f;
                if (link.Poll(out f))
                {
                    if (f.Kind == kind) { hit = f; return true; }
                    Console.WriteLine("[harness]   顺带收到 " + f.Kind);
                }
                Thread.Sleep(50);
                spent += 50;
            }
            return false;
        }

        private static List<KeyValuePair<string, string>> Facts(params KeyValuePair<string, string>[] rows)
        {
            return new List<KeyValuePair<string, string>>(rows);
        }

        private static KeyValuePair<string, string> Pair(string k, string v)
        {
            return new KeyValuePair<string, string>(k, v);
        }

        private static bool HasName(List<object> rows, string name)
        {
            if (rows == null) return false;
            foreach (var o in rows)
            {
                var d = Json.AsObject(o);
                if (d != null && Json.Str(d, "name", "") == name) return true;
            }
            return false;
        }

        private static string ContactLabels(List<object> rows)
        {
            if (rows == null) return "（无）";
            var sb = new System.Text.StringBuilder();
            foreach (var o in rows)
            {
                var d = Json.AsObject(o);
                if (d == null) continue;
                if (sb.Length > 0) sb.Append("、");
                sb.Append(Json.Str(d, "name", "?") + "[" + Json.Str(d, "relation", "-") + "]");
            }
            return sb.ToString();
        }

        /// <summary>取若干帧并打印块形状；返回 ui_render 条数。
        /// 30 秒不是随手写的：上游真回话要十几秒；帧是边算边推的，所以还在来就续期。</summary>
        private static int Drain(BrainLink link, int ms)
        {
            int renders = 0;
            int spent = 0;
            while (spent < ms)
            {
                Frame f;
                if (!link.Poll(out f)) { Thread.Sleep(80); spent += 80; continue; }
                spent = 0;   // 只要还在来帧就续期
                if (f.Kind != Protocol.EvUiRender)
                {
                    // 界面状态帧（正在输入 / 增量）不该变成气泡，走到这儿是对的；别的才是真不认识
                    string tag = f.Kind == Protocol.EvNpcTyping ? "输入态 on=" + Json.Flag(f.Data, "on", false)
                               : f.Kind == Protocol.EvNpcAppend ? "增量 seq=" + Json.Int(f.Data, "seq", 0)
                               : "非预期帧类型";
                    Console.WriteLine("[harness] " + tag + "：" + f.Kind);
                    continue;
                }
                renders++;
                var blocks = Json.AsArray(f.Data.ContainsKey("blocks") ? f.Data["blocks"] : null) ?? new List<object>();
                Console.WriteLine("    " + f.Str("npc_id") + " [" + f.Str("side") + "] 摘要=" + f.Str("summary")
                                  + " 块×" + blocks.Count);
                foreach (var raw in blocks)
                {
                    var b = Block.From(raw);
                    Console.WriteLine("      role=" + b.Role + " side=" + b.Side + " text=" + b.Text
                                      + Items(b));
                }
            }
            return renders;
        }

        private static string Items(Block b)
        {
            if (b.Items.Count == 0) return "";
            var sb = new System.Text.StringBuilder(" items=[");
            for (int i = 0; i < b.Items.Count; i++)
            {
                if (i > 0) sb.Append(", ");
                sb.Append(b.Items[i].Label);
            }
            return sb.Append(']').ToString();
        }

        private static string Labels(List<object> actions)
        {
            if (actions == null) return "(空)";
            var names = new List<string>();
            foreach (var o in actions)
            {
                var d = Json.AsObject(o);
                if (d != null) names.Add(Json.Str(d, "label") + "/" + Json.Str(d, "key"));
            }
            return string.Join(" ", names.ToArray());
        }

        // LauncherCore 是纯判据（不碰进程），在这里钉死，免得接线层改了判据没人发现。
        // 变异校验：把 LauncherCore.Decide 的任一分支删掉，下面对应断言必须变红。
        /// <summary>帧的 JSON 往返，不连大脑。真机栽过一次：探测收到 80 条、面板却显示 0 个，
        /// 因为 Emit 只认 Dictionary&lt;string,object&gt;，而采集侧给的是 Dictionary&lt;string,string&gt;。</summary>
        private static void JsonChecks()
        {
            Console.WriteLine("[harness] Json 往返（模组情报那种形状）");
            var items = new List<Dictionary<string, string>>
            {
                new Dictionary<string, string> { { "name", "轻功补丁" }, { "desc", "多一段空中冲刺" } },
                new Dictionary<string, string> { { "name", "Auto" }, { "desc", "" } },
            };
            var frame = Json.Parse(Protocol.ModIntelSave(items));
            var d = Json.AsObject(frame);
            Check(d != null && d.ContainsKey("items"), "帧里带得到 items 键");
            var arr = d == null ? null : Json.AsArray(d["items"]);
            Check(arr != null && arr.Count == 2, "items 是长度 2 的数组，实际 " + (arr == null ? -1 : arr.Count));
            if (arr != null && arr.Count == 2)
            {
                var e0 = Json.AsObject(arr[0]);
                Check(e0 != null, "第 1 条是对象而不是字符串（Emit 认不出这形状时会退化成类型名）");
                Check(e0 != null && Json.Str(e0, "name") == "轻功补丁",
                      "name 原样回来，实际「" + (e0 == null ? "(不是对象)" : Json.Str(e0, "name")) + "」");
                Check(e0 != null && Json.Str(e0, "desc") == "多一段空中冲刺", "desc 原样回来");
            }

            // 存档语义帧：两侧键名必须一致，读不到身份时 world 留空串而不是丢键。
            var sv = Json.AsObject(Json.Parse(Protocol.SaveHappened("1001")));
            Check(sv != null && Json.Str(sv, "event") == Protocol.EvSaveHappened, "save_happened 帧 event 对");
            Check(sv != null && Json.Str(sv, "world") == "1001", "save_happened 带 world");
            var ld = Json.AsObject(Json.Parse(Protocol.LoadHappened("")));
            Check(ld != null && Json.Str(ld, "event") == Protocol.EvLoadHappened, "load_happened 帧 event 对");
            Check(ld != null && ld.ContainsKey("world") && Json.Str(ld, "world") == "",
                  "load_happened 空身份仍带 world 空串（大脑据此只丢草稿不换绑）");

            // 原生动作结局帧：outcome 是嵌套对象，客观字段要能原样往返（布尔/整数都对）。
            var oldEnd = Json.AsObject(Json.Parse(Protocol.NativeActionEnd("n1", "论道", true)));
            Check(oldEnd != null && !oldEnd.ContainsKey("outcome"),
                  "native_action_end 不传结局时不带 outcome 键（向后兼容）");
            var outcome = new Dictionary<string, object>
            {
                { "isDiscoveryComplete", true }, { "intim", 30 }, { "ability_exp", 15 },
            };
            var endFrame = Json.AsObject(Json.Parse(Protocol.NativeActionEnd("n1", "论道", true, outcome)));
            Check(endFrame != null && Json.Str(endFrame, "event") == Protocol.EvNativeActionEnd,
                  "native_action_end 帧 event 对");
            Check(endFrame != null && Json.Str(endFrame, "label") == "论道", "native_action_end 带 label");
            var oc = endFrame == null || !endFrame.ContainsKey("outcome")
                ? null : Json.AsObject(endFrame["outcome"]);
            Check(oc != null, "native_action_end 带嵌套 outcome 对象");
            if (oc != null)
            {
                Check(Json.Int(oc, "intim") == 30, "outcome.intim 整数原样回来，实际 " + Json.Int(oc, "intim"));
                Check(Json.Int(oc, "ability_exp") == 15, "outcome.ability_exp 整数原样回来");
                Check(oc.ContainsKey("isDiscoveryComplete") && Json.Flag(oc, "isDiscoveryComplete"),
                      "outcome 布尔字段保留");
            }
        }

        private static void LauncherCoreChecks()
        {
            Console.WriteLine("[harness] LauncherCore 判据");
            var off = LauncherCore.Decide(false, false, true);
            Check(off.Action == LauncherCore.What.Skip, "autostart=false → Skip（实际 " + off.Action + "）");

            var up = LauncherCore.Decide(true, true, true);
            Check(up.Action == LauncherCore.What.AlreadyUp, "端口已通 → AlreadyUp，不拉第二个");

            var nopath = LauncherCore.Decide(true, false, false);
            Check(nopath.Action == LauncherCore.What.NoPath, "没找到入口 → NoPath（不是瞎拉 python）");

            var go = LauncherCore.Decide(true, false, true);
            Check(go.Action == LauncherCore.What.Spawn, "端口空 + 找到入口 → Spawn");

            // 顺序即优先级：关了自启时，即便端口空也不该 Spawn
            Check(LauncherCore.Decide(false, false, true).Action == LauncherCore.What.Skip,
                  "autostart 压过端口/路径判定");
            // 端口探测：本机一个几乎不可能有人听的端口应判"不通"（连接被拒）
            Check(!LauncherCore.PortOpen("127.0.0.1", 1, 200), "PortOpen 对死端口返回 false");
        }

        // BrainLocatorCore 是纯判据：候选顺序 / 形态判定错了全是静默的（玩家对着连接中干等）。
        // 变异校验：把 Build 的顺序或 Pick 的短路改掉，下面对应断言必须变红。
        private static void BrainLocatorChecks()
        {
            Console.WriteLine("[harness] BrainLocatorCore 判据");

            // 形态判定：按文件名，不按扩展名/有没有 .exe
            Check(BrainLocatorCore.IsInterpreter("python"), "裸名 python → 解释器");
            Check(BrainLocatorCore.IsInterpreter(@"C:\x\python.exe"), "带路径 python.exe → 解释器");
            Check(BrainLocatorCore.IsInterpreter("py"), "py launcher → 解释器");
            Check(!BrainLocatorCore.IsInterpreter(@"C:\Mod\ModAssets\AIWordBrain.exe"), "自包含 exe → 不是解释器");
            Check(BrainLocatorCore.KindOf("braind.py") == BrainLocatorCore.Kind.Interpreter, ".py → 脚本形态");
            Check(BrainLocatorCore.KindOf("AIWordBrain.exe") == BrainLocatorCore.Kind.Exe, ".exe → 自包含形态");

            // 顺序即语义：手动 exe > 随包 exe > PATH 解释器兜底
            var recipes = BrainLocatorCore.Build(
                @"C:\cfg\AIWordBrain.exe", BrainLocatorCore.Kind.Exe, "python",
                new[] { @"G:\ModExportData\Mod_A\ModAssets\AIWordBrain.exe" },
                @"G:\Mods\AIWordBrain.exe", @"G:\UserData\AIWord\brain\AIWordBrain.exe",
                "python", new[] { @"G:\ModAssets\braind.py" });
            Check(recipes.Length == 5, "配方数 = 手动1 + 包1 + mods1 + user1 + 脚本兜底1（实际 " + recipes.Length + "）");
            Check(recipes[0].Source == "config.exe", "第一候选是配置手动覆盖");
            Check(recipes[1].Source == "bundle" && !recipes[1].NeedsScript, "第二候选是随包自包含 exe（不补脚本）");
            Check(recipes[4].Source == "bundle.py" && recipes[4].NeedsScript, "最后兜底是 python + 脚本");

            // 全都在 → 取第一个
            int all = BrainLocatorCore.Pick(recipes, delegate (string p) { return true; });
            Check(all == 0, "所有候选都在 → 取手动覆盖（实际 " + all + "）");

            // 手动覆盖缺文件 → 跳到随包 exe
            int skip = BrainLocatorCore.Pick(recipes, delegate (string p) { return !p.Contains("cfg"); });
            Check(skip == 1, "手动覆盖缺文件 → 落到随包 exe（实际 " + skip + "）");

            // 只有裸 python 在、脚本不在 → 不能拉（秒退比不拉更难查）
            int noScript = BrainLocatorCore.Pick(recipes, delegate (string p) { return p == "python"; });
            Check(noScript == -1, "有解释器但没脚本 → 全部不可用（实际 " + noScript + "）");

            // 随包 exe 在 + 脚本也在 → 命中需脚本的兜底配方
            int fallback = BrainLocatorCore.Pick(recipes, delegate (string p)
                { return p.Contains("ModAssets\\braind.py") || p == "python"; });
            Check(fallback == 4, "只剩 python + 包内脚本 → 命中兜底（实际 " + fallback + "）");

            // 配置填 .py → 配方 exe=解释器、script=该路径
            var pyCfg = BrainLocatorCore.Build(@"D:\src\braind.py", BrainLocatorCore.Kind.Interpreter, "python",
                null, null, null, "python", null);
            Check(pyCfg.Length == 1 && pyCfg[0].NeedsScript && pyCfg[0].Script == @"D:\src\braind.py",
                  "配置填 .py → 解释器 + 脚本配方");

            // 手动覆盖为空时不产 config 候选
            var none = BrainLocatorCore.Build("", BrainLocatorCore.Kind.Missing, "python",
                new[] { "bundle.exe" }, null, null, null, null);
            Check(none.Length == 1 && none[0].Exe == "bundle.exe", "没配 braind → 只有随包 exe，不瞎拉");
        }

        /// <summary>动作结束判定的纯判据检查：钉住"标记置位即结束 + 12s 保底 + accepted 不受耗时影响"。
        /// 真机 12-14 的卡死（论道标记一直 0 又无保底）与误判（1.75s 完成被当"被拒"）都靠这里拦回归。</summary>
        private static void EndDecisionChecks()
        {
            const double T = 12.0;
            // 标记置位（1）→ 立刻结束，不等保底
            var done = AIWord.GameAdapter.EndDecision.Decide(1, 0.2, T);
            Check(done.Over && done.Accepted, "完成标记=1 立即结束、算受理（0.2s 也成立）");
            // 标记未置位（0）但到保底 → 强制结束（这就是论道卡死的修复点）
            var timeout = AIWord.GameAdapter.EndDecision.Decide(0, 12.1, T);
            Check(timeout.Over && timeout.Accepted, "标记=0 到 12s 硬保底强制结束（论道卡死修复）");
            // 读不到（-1）到保底 → 也强制结束
            var unreadable = AIWord.GameAdapter.EndDecision.Decide(-1, 12.1, T);
            Check(unreadable.Over, "标记=-1 读不到 到保底也结束");
            // 没到保底且未完成 → 继续等
            var waiting = AIWord.GameAdapter.EndDecision.Decide(0, 5.0, T);
            Check(!waiting.Over, "标记=0 且未到 12s 继续等（不提前收尾）");
            // 快速完成（1.75s）标记置位 → 仍算受理，不再被 elapsed<3s 误判成"被拒"
            var fast = AIWord.GameAdapter.EndDecision.Decide(1, 1.75, T);
            Check(fast.Accepted, "1.75s 快速完成仍算受理（不再误判被拒）");
        }

        /// <summary>玩家选项捕获缓冲的纯逻辑检查：钉住 Arm/Take 配对、未武装丢弃、幂等、相邻去重。
        /// 真机"同意/拒绝都有反馈"的前提就是这两件事——点选项被记下、结束时原样取走且不串台。</summary>
        private static void ChoiceBufferChecks()
        {
            var b = new AIWord.GameAdapter.ChoiceBuffer();
            // 未武装时 Note 全丢弃（玩家平时点游戏剧情选项不污染缓冲）
            b.Note("没兴趣");
            Check(b.Count == 0, "未 Arm 时 Note 根本不进缓冲（Count=0，平时点剧情不污染）");
            Check(b.Take() == "", "未 Arm 时 Take 返回空");
            // Arm 后按序记录，Take 原样取走
            b.Arm();
            b.Note("一同论道");
            Check(b.Take() == "一同论道", "Arm 后 Note 的选项原文原样取走");
            // 幂等：取第二次必空（Tick/Watcher 两条结束路径都调 ReadOutcome，不能重复上报）
            Check(b.Take() == "", "Take 幂等：第二次为空");
            // 相邻重复去重（面板重绘可能重复报同一选项）
            b.Arm();
            b.Note("没兴趣"); b.Note("没兴趣"); b.Note("再想想");
            Check(b.Take() == "没兴趣 / 再想想", "相邻重复选项去重、保留点击顺序");
            // 重新 Arm 清掉上一轮残留（防串台：上一局的选项不能进这一局）
            b.Arm();
            b.Note("旧选项");
            b.Arm();
            Check(b.Take() == "", "重复 Arm 清空上一轮残留，防跨动作串台");
        }

        private static void Check(bool ok, string what)
        {
            _checks++;
            Console.WriteLine((ok ? "  ok   " : "  FAIL ") + what);
            if (!ok) Fails.Add(what);
        }

        private static void Fail(string what) { Check(false, what); }

        private static int Report()
        {
            Console.WriteLine("[harness] " + _checks + " 项检查，" + Fails.Count + " 项失败");
            return Fails.Count == 0 ? 0 : 1;
        }
    }
}
