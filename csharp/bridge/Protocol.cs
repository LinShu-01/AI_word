// 帧的唯一形状来源，逐键对齐 brain/transport/protocol.py。
// 两侧键名分叉是旧项目最贵的一类 bug（exe 落后一版 → 静默吞），所以这里把
// 造帧/认帧集中在一个文件，Painter 只吃 Block，不碰传输键。
using System.Collections.Generic;

namespace AIWord
{
    /// <summary>一条大脑发来的帧。Kind 是路由键（event 名 / request 的 method）。</summary>
    public sealed class Frame
    {
        public string Kind = "";
        public Dictionary<string, object> Data;

        public string Str(string key, string fallback = "") { return Json.Str(Data, key, fallback); }
    }

    /// <summary>通讯录一条。DTO 放在 bridge：harness 只链 bridge 那几个文件，
    /// 让它去依赖 GameAdapter（反射探测）等于把游戏类型带进离线测试。</summary>
    /// <summary>通讯录一条里「随身之物」的一行：和玩家送礼明细同形（图标键/品阶都要），
    /// NPC 送来的礼卡拿它画图标（和玩家送的卡同一套渲染）。</summary>
    public sealed class BagItem
    {
        public string ItemName = "";
        public int Count = 1;
        public int Grade;
        public string Icon = "";
    }

    public sealed class NpcRef
    {
        public string Id;
        public string Name;
        public string Relation;
        /// <summary>玩家对这位的好感（玩家.relationData.GetIntim(对方)，负=仇）。
        /// 仇人簿成员 GetRelation 多为 None，只能靠这个判仇；0 = 没探到/不存在，不据此判。</summary>
        public int Intim;
        /// <summary>游戏里这位已故（unit.isDie=true）。死者照常导入，但左栏灰头像、
        /// 聊天只能玩家单向留言（大脑不产生 NPC 回话）。</summary>
        public bool IsDead;
        /// <summary>游戏里探到的客观资料（中文，已按呈现顺序）。空 = 这位什么都没探到。</summary>
        public List<KeyValuePair<string, string>> Facts;
        /// <summary>这位**新发生**的经历（游戏「经历」簿里的话）。null = 本轮没有变化，
        /// 不带这个字段；空表 = 报"他确实没有经历"（与 null 不同，大脑侧据此区分）。</summary>
        public List<KeyValuePair<int, string>> Events;
        /// <summary>「随身之物」结构化版（item_name/count/grade/icon）：NPC 赠礼的明细和图标走它。
        /// null = 这轮没带（大脑不动旧值）；空表 = 确实没东西可送。</summary>
        public List<BagItem> Bag;
    }

    public static class Protocol
    {
        public const string EvPlayerMessage = "player_message";
        public const string EvSystemNote = "system_note";
        // 存档语义：游戏存档=固化聊天草稿，进世界/读档=丢弃未固化草稿。
        public const string EvSaveHappened = "save_happened";
        public const string EvLoadHappened = "load_happened";
        public const string EvUiRender = "ui_render";
        public const string EvBoot = "boot";
        public const string EvModelList = "model_list";
        public const string EvContacts = "contacts";
        public const string EvPrompts = "prompts";
        // 流式那两帧是**界面状态**，不是一条消息（大脑那边同名的键在 CHROME_KINDS 里）
        public const string EvNpcTyping = "npc_typing";   // 对面在输入（on 开关）
        public const string EvNpcAppend = "npc_append";   // 回话的一段增量，接进同一个气泡
        // 功能盒 fill：半句台词填进输入框让玩家补词，**不是消息流**（见 protocol.fill_text）
        public const string EvFillText = "fill_text";
        // 原生动作启动：Brain → C#，让 C# 真启动游戏内置面板（论道/双修/切磋/邀约）
        // 同时 Brain hub 自动把 say 字段转成 player_message 进回合 → NPC 回应
        public const string EvExecNativeAction = "exec_native_action";
        public const string EvNativeActionEnd = "native_action_end";
        public const string EvGiftResolve = "gift_resolve";
        public const string EvNpcGiftAnswer = "npc_gift_answer";   // 双手→大脑：玩家对 NPC 送来的礼表了态（收下/谢绝）
        public const string EvNativeGiftDone = "native_gift_done";
        public const string EvGiftRecall = "gift_recall";
        public const string ReqRunAction = "run_action";
        public const string ReqSetModel = "set_model";
        public const string ReqModelSave = "model_save";
        public const string ReqModelDelete = "model_delete";
        public const string ReqNpcList = "npc_list";
        public const string ReqOpenNpc = "open_npc";
        public const string ReqPromptList = "prompt_list";
        public const string ReqPromptSave = "prompt_save";
        public const string ReqPromptReset = "prompt_reset";
        // 记忆三件套（journal 2026-12-13）：顶栏百分比 / 翻旧记录 / 聊天目录。键名逐一对齐 protocol.py。
        public const string ReqCompress = "compress";
        public const string ReqHistory = "history";
        public const string ReqChatDirGet = "chat_dir_get";
        public const string ReqChatDirSet = "chat_dir_set";
        public const string EvContextUsage = "context_usage";
        public const string EvHistory = "history";
        public const string EvChatDir = "chat_dir";
        // 模组情报（linshu-fix 60322b6 移植）：真相在 mod_intel.json，双手只扫与显示。
        public const string EvModIntel = "mod_intel";
        public const string ReqModIntelToggle = "mod_intel_toggle";
        public const string ReqModIntelSave = "mod_intel_save";
        public const string ReqModIntelList = "mod_intel_list";
        public const string ReqModIntelLevel = "mod_intel_level";
        public const string ReqModIntelImport = "mod_intel_import";
        // 通讯录分类（linshu-fix 移植）：名录真相在 categories.json。
        public const string EvCategories = "categories";
        public const string ReqCategoryList = "category_list";
        public const string ReqCategoryCreate = "category_create";
        public const string ReqCategoryDelete = "category_delete";
        public const string ReqCategoryAdd = "category_add";
        public const string ReqCategoryRemove = "category_remove";
        public const string ReqCategoryImport = "category_import";

        // ---- 双手 → 大脑 ----
        public static string PlayerMessage(string npcId, string text)
        {
            return Json.Write(new Dictionary<string, object>
            {
                { "type", "event" }, { "event", EvPlayerMessage },
                { "npc_id", npcId ?? "" }, { "text", text ?? "" },
                { "side", "player" }, { "msg_kind", "text" },
            });
        }

        /// <summary>带礼物的玩家消息。gifts=[{item_name,count}]，gift_id 把消息和卡片钉在一起。</summary>
        public static string PlayerMessage(string npcId, string text,
            List<Dictionary<string, object>> gifts, string giftId)
        {
            var f = new Dictionary<string, object>
            {
                { "type", "event" }, { "event", EvPlayerMessage },
                { "npc_id", npcId ?? "" }, { "text", text ?? "" },
                { "side", "player" }, { "msg_kind", "gift" },
            };
            if (gifts != null && gifts.Count > 0)
                f["gifts"] = new List<object>(gifts.ConvertAll(g => (object)g));
            if (!string.IsNullOrEmpty(giftId)) f["gift_id"] = giftId;
            return Json.Write(f);
        }

        /// <summary>话语追认：玩家对一张已退回的卡重新表态。msg_kind 仍是 text（普通气泡，
        /// 不画新卡），但带上原卡的 gifts/gift_id + reconfirm 标志，让大脑问一句要不要改口收下。</summary>
        public static string PlayerMessageReconfirm(string npcId, string text,
            List<Dictionary<string, object>> gifts, string giftId)
        {
            var f = new Dictionary<string, object>
            {
                { "type", "event" }, { "event", EvPlayerMessage },
                { "npc_id", npcId ?? "" }, { "text", text ?? "" },
                { "side", "player" }, { "msg_kind", "text" },
                { "reconfirm", true },
            };
            if (gifts != null && gifts.Count > 0)
                f["gifts"] = new List<object>(gifts.ConvertAll(g => (object)g));
            if (!string.IsNullOrEmpty(giftId)) f["gift_id"] = giftId;
            return Json.Write(f);
        }

        /// <summary>玩家在原生赠送面板里送完的东西结果（客观事实），交给大脑让 NPC 回应。</summary>
        public static string NativeGiftDone(string npcId, string summary, string unitId)
        {
            var f = new Dictionary<string, object>
            {
                { "type", "event" }, { "event", EvNativeGiftDone },
                { "npc_id", npcId ?? "" }, { "summary", summary ?? "" },
                { "side", "system" }, { "msg_kind", "system" },
            };
            if (!string.IsNullOrEmpty(unitId)) f["unit_id"] = unitId;
            return Json.Write(f);
        }

        /// <summary>玩家把一张"待领取"的礼撤回了：同步给大脑，别让 NPC 嘴上说"收下"。
        /// 撤回可能落在 NPC 那轮还没说完的 1~2 秒里——大脑收到后把那一轮按"撤回"重说。</summary>
        public static string GiftRecall(string npcId, string giftId)
        {
            return Json.Write(new Dictionary<string, object>
            {
                { "type", "event" }, { "event", EvGiftRecall },
                { "npc_id", npcId ?? "" }, { "gift_id", giftId ?? "" },
                { "side", "system" }, { "msg_kind", "system" },
            });
        }

        /// <summary>玩家对 NPC 送来的礼表了态（收下/谢绝）。大脑收到后回 gift_resolve
        /// （和玩家送礼同一个结算帧）→ 这侧按卡片挂在哪一侧判方向、做反向转移。</summary>
        public static string NpcGiftAnswer(string npcId, string giftId, bool accepted)
        {
            return Json.Write(new Dictionary<string, object>
            {
                { "type", "event" }, { "event", EvNpcGiftAnswer },
                { "npc_id", npcId ?? "" }, { "gift_id", giftId ?? "" },
                { "accepted", accepted },
                { "side", "system" }, { "msg_kind", "system" },
            });
        }

        /// <summary>游戏内置动作结束了（玩家在面板里选完 / 游戏判定完）。
        /// 这是 NPC 唯一该开口的时机：面板已关、结果已定，不会和界面打脸。</summary>
        public static string NativeActionEnd(string npcId, string label, bool ok,
                                             Dictionary<string, object> outcome = null)
        {
            var f = new Dictionary<string, object>
            {
                { "type", "event" }, { "event", EvNativeActionEnd },
                { "npc_id", npcId ?? "" }, { "label", label ?? "动作" }, { "ok", ok },
            };
            if (outcome != null && outcome.Count > 0) f["outcome"] = outcome;
            return Json.Write(f);
        }

        /// <summary>游戏存档了（手动/自动都算）。world = 玩家 unitID，读不到留空。</summary>
        public static string SaveHappened(string world)
        {
            return Json.Write(new Dictionary<string, object>
            {
                { "type", "event" }, { "event", EvSaveHappened }, { "world", world ?? "" },
            });
        }

        /// <summary>读档/进世界了。大脑据此丢弃没随存档固化的对话草稿。</summary>
        public static string LoadHappened(string world)
        {
            return Json.Write(new Dictionary<string, object>
            {
                { "type", "event" }, { "event", EvLoadHappened }, { "world", world ?? "" },
            });
        }

        public static string RunAction(string npcId, string key)
        {
            return Json.Write(new Dictionary<string, object>
            {
                { "type", "request" }, { "method", ReqRunAction },
                { "npc_id", npcId ?? "" }, { "key", key ?? "" },
            });
        }

        public static string SetModel(string npcId, string modelId)
        {
            return Json.Write(new Dictionary<string, object>
            {
                { "type", "request" }, { "method", ReqSetModel },
                { "npc_id", npcId ?? "" }, { "id", modelId ?? "" },
            });
        }

        public static string ModelSave(string npcId, Dictionary<string, object> entry)
        {
            return Json.Write(new Dictionary<string, object>
            {
                { "type", "request" }, { "method", ReqModelSave },
                { "npc_id", npcId ?? "" }, { "entry", entry },
            });
        }

        public static string ModelDelete(string npcId, string modelId)
        {
            return Json.Write(new Dictionary<string, object>
            {
                { "type", "request" }, { "method", ReqModelDelete },
                { "npc_id", npcId ?? "" }, { "id", modelId ?? "" },
            });
        }

        /// <summary>把游戏里认识的人报给大脑。空列表也发（大脑只做并集，不会当"清空"）。</summary>
        public static string NpcList(List<NpcRef> npcs, string world,
                                     List<KeyValuePair<string, string>> playerFacts = null)
        {
            var rows = new List<object>();
            if (npcs != null)
                foreach (var n in npcs)
                {
                    if (n == null || string.IsNullOrEmpty(n.Id)) continue;
                    var d = new Dictionary<string, object>
                    {
                        { "id", n.Id }, { "name", n.Name ?? "" }, { "relation", n.Relation ?? "" },
                        { "intim", n.Intim }, { "is_dead", n.IsDead ? 1 : 0 },
                    };
                    if (n.Events != null)
                    {
                        var es = new List<object>();
                        foreach (var ev in n.Events)
                            es.Add(new Dictionary<string, object> { { "month", ev.Key }, { "text", ev.Value } });
                        d["events"] = es;
                    }
                    if (n.Facts != null && n.Facts.Count > 0)
                    {
                        var fs = new List<object>();
                        foreach (var kv in n.Facts)
                            fs.Add(new Dictionary<string, object> { { "k", kv.Key }, { "v", kv.Value } });
                        d["facts"] = fs;
                    }
                    if (n.Bag != null)
                    {
                        var bs = new List<object>();
                        foreach (var b in n.Bag)
                            bs.Add(new Dictionary<string, object>
                            {
                                { "item_name", b.ItemName ?? "" }, { "count", b.Count },
                                { "grade", b.Grade }, { "icon", b.Icon ?? "" },
                            });
                        d["bag"] = bs;
                    }
                    rows.Add(d);
                }
            var body = new Dictionary<string, object>
            {
                { "type", "request" }, { "method", ReqNpcList }, { "npcs", rows },
                { "world", world ?? "" },
            };
            // 玩家自己那行：和名单同一条帧，省一次往返。null = 这次没探到（大脑据此清旧身份）。
            if (playerFacts != null)
            {
                var pf = new List<object>();
                foreach (var kv in playerFacts)
                    pf.Add(new Dictionary<string, object> { { "k", kv.Key }, { "v", kv.Value } });
                body["player"] = pf;
            }
            return Json.Write(body);
        }

        public static string OpenNpc(string npcId)
        {
            return Json.Write(new Dictionary<string, object>
            {
                { "type", "request" }, { "method", ReqOpenNpc }, { "npc_id", npcId ?? "" },
            });
        }

        // ---- 提示词页（内容归大脑，这里只发"要清单 / 存这段 / 恢复出厂"）----
        public static string PromptList(string npcId)
        {
            return Json.Write(new Dictionary<string, object>
            {
                { "type", "request" }, { "method", ReqPromptList }, { "npc_id", npcId ?? "" },
            });
        }

        public static string PromptSave(string npcId, string key, string text)
        {
            return Json.Write(new Dictionary<string, object>
            {
                { "type", "request" }, { "method", ReqPromptSave }, { "npc_id", npcId ?? "" },
                { "key", key ?? "" }, { "text", text ?? "" },
            });
        }

        public static string PromptReset(string npcId, string key)
        {
            return Json.Write(new Dictionary<string, object>
            {
                { "type", "request" }, { "method", ReqPromptReset }, { "npc_id", npcId ?? "" },
                { "key", key ?? "" },
            });
        }

        /// <summary>点顶栏"上下文 xx%"→ 大脑把旧对话折进摘要。</summary>
        public static string Compress(string npcId)
        {
            return Json.Write(new Dictionary<string, object>
            {
                { "type", "request" }, { "method", ReqCompress }, { "npc_id", npcId ?? "" },
            });
        }

        /// <summary>翻更早：beforeSeq<=0 = 要最近一页。</summary>
        public static string History(string npcId, long beforeSeq, int limit)
        {
            return Json.Write(new Dictionary<string, object>
            {
                { "type", "request" }, { "method", ReqHistory }, { "npc_id", npcId ?? "" },
                { "before_seq", beforeSeq }, { "limit", limit },
            });
        }

        public static string ChatDirGet()
        {
            return Json.Write(new Dictionary<string, object>
            {
                { "type", "request" }, { "method", ReqChatDirGet },
            });
        }

        public static string ChatDirSet(string path)
        {
            return Json.Write(new Dictionary<string, object>
            {
                { "type", "request" }, { "method", ReqChatDirSet }, { "path", path ?? "" },
            });
        }

        // ---- 模组情报（hands → brain）----
        public static string ModIntelToggle(bool on)
        {
            return Json.Write(new Dictionary<string, object>
            {
                { "type", "request" }, { "method", ReqModIntelToggle }, { "on", on },
            });
        }

        public static string ModIntelList()
        {
            return Json.Write(new Dictionary<string, object>
            {
                { "type", "request" }, { "method", ReqModIntelList },
            });
        }

        public static string ModIntelImport(List<string> names)
        {
            return Json.Write(new Dictionary<string, object>
            {
                { "type", "request" }, { "method", ReqModIntelImport },
                { "names", new List<object>(names ?? new List<string>()) },
            });
        }

        public static string ModIntelSave(List<Dictionary<string, string>> items)
        {
            return Json.Write(new Dictionary<string, object>
            {
                { "type", "request" }, { "method", ReqModIntelSave },
                { "items", items ?? new List<Dictionary<string, string>>() },
            });
        }

        public static string ModIntelLevel(string name, string level)
        {
            return Json.Write(new Dictionary<string, object>
            {
                { "type", "request" }, { "method", ReqModIntelLevel },
                { "name", name ?? "" }, { "level", level ?? "" },
            });
        }

        // ---- 通讯录分类（hands → brain）----
        public static string CategoryList()
        {
            return Json.Write(new Dictionary<string, object>
            {
                { "type", "request" }, { "method", ReqCategoryList },
            });
        }

        public static string CategoryCreate(string name)
        {
            return Json.Write(new Dictionary<string, object>
            {
                { "type", "request" }, { "method", ReqCategoryCreate }, { "name", name ?? "" },
            });
        }

        public static string CategoryDelete(string name)
        {
            return Json.Write(new Dictionary<string, object>
            {
                { "type", "request" }, { "method", ReqCategoryDelete }, { "name", name ?? "" },
            });
        }

        /// <summary>items = [{npc_id, unit_id?}]；source = manual/import。</summary>
        public static string CategoryAdd(string name, List<Dictionary<string, object>> items,
                                         string source)
        {
            return Json.Write(new Dictionary<string, object>
            {
                { "type", "request" }, { "method", ReqCategoryAdd }, { "name", name ?? "" },
                { "items", new List<object>(items ?? new List<Dictionary<string, object>>()) },
                { "source", source ?? "manual" },
            });
        }

        public static string CategoryRemove(string name, string npcId)
        {
            return Json.Write(new Dictionary<string, object>
            {
                { "type", "request" }, { "method", ReqCategoryRemove }, { "name", name ?? "" },
                { "npc_id", npcId ?? "" },
            });
        }

        /// <summary>导入游戏关系。confirm 非空 = 第二次调用，点名批准墓碑成员回归。</summary>
        public static string CategoryImport(string name, List<Dictionary<string, object>> candidates,
                                            List<string> confirm)
        {
            return Json.Write(new Dictionary<string, object>
            {
                { "type", "request" }, { "method", ReqCategoryImport }, { "name", name ?? "" },
                { "candidates", new List<object>(candidates ?? new List<Dictionary<string, object>>()) },
                { "confirm", new List<object>(confirm ?? new List<string>()) },
            });
        }

        // ---- 大脑 → 双手 ----
        public static Frame Parse(string text)
        {
            var f = new Frame();
            object root;
            try { root = Json.Parse(text); } catch { return f; }
            f.Data = Json.AsObject(root);
            if (f.Data == null) return f;

            string type = Json.Str(f.Data, "type", "");
            if (type == "event") f.Kind = Json.Str(f.Data, "event", "");
            else if (type == "request") f.Kind = Json.Str(f.Data, "method", "");
            return f;
        }
    }
}
