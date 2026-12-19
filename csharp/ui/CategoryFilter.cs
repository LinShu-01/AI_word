// CategoryFilter —— 通讯录分类的最左竖排导航（linshu-fix 功能移植 + 2026-12-13 微信式重排）。
//
// 为什么从横排胶囊改成竖栏：旧版把分类挤在 SideW=224 的栏顶 40px 里，`x>380` 才 break，
// 分类一多就横向溢出压叠，「导入」按钮甚至画到栏外压住聊天区。现在竖排吃纵向 ~576px，
// 分类再多也能滚；底部固定「刷新关系」+「＋新建」。版面定稿见
// docs/journal/2026-12-13-分类栏微信式重排/README.md。
//
// 这里自成一体：持有名录数据、当前选中项、两个浮层（新建 / 墓碑确认），Painter 只做两件事：
//   ① 构造时 new 一个（传 link.Send / log / 请求重画回调）；
//   ② BuildSidebar 时 Attach 一个固定竖栏，Rebuild 画行前问一句 Keep(id)。
//
// 判据与 Python `brain/storage/contacts_store.py` 是镜像（内置六类、无情人、关系→分类）。
// 真相永远在 categories.json：这里只做乐观显示与候选筛选，写操作一律发帧给大脑落盘。
using System;
using System.Collections.Generic;
using UnityEngine;
using UnityEngine.UI;

namespace AIWord
{
    internal sealed class CategoryFilter
    {
        internal sealed class Entry
        {
            public string Name = "";
            public bool Builtin;
            public readonly List<string> Members = new List<string>();
            public readonly List<string> Removed = new List<string>();
        }

        private readonly Func<string, bool> _send;
        private readonly Action<string> _log;
        private readonly Action _invalidate;   // 名录变了 → 请 Painter 重画左栏
        private readonly Func<int> _rescan;    // 刷新关系前强制实时重扫世界关系（返回采到的人数，-1=世界没就绪）

        private readonly List<Entry> _entries = new List<Entry>();
        private readonly Dictionary<string, string> _memberOf = new Dictionary<string, string>(); // npcId → 所在分类（多归取第一个；只用于"好友"= 任一分类成员）
        private readonly Dictionary<string, int> _intim = new Dictionary<string, int>(); // npcId → 玩家对他的好感（负=仇），采集时直接喂，不经大脑
        private string _selected = "全部";      // 当前筛选：全部/好友/某分类名
        private List<string> _needConfirm = new List<string>();
        private string _confirmFor = "";

        private RectTransform _rail;            // 固定竖栏（不进 _railContent，Rebuild 不清）
        private RectTransform _railContent;     // 分类格容器（ScrollRect 的 content）
        private float _railW;                   // 竖栏宽：content 拉伸锚点下 rect.width 不可靠，存下来
        private float _panelW, _panelH;         // 浮层居中用（panel.sizeDelta，换配色重建会重读）
        private GameObject _newCard;            // 新建分类浮层
        private InputField _newField;
        private string _newName = "";
        private GameObject _confirmCard;        // 墓碑确认浮层
        private GameObject _noticeCard;         // 导入无候选时的可见提示卡
        private GameObject _pickCard;           // 「＋拉人」浮层：把认识的人拉进当前分类（手动）
        private string _pickFor = "";
        private Dictionary<string, string> _nameOf;   // npcId → 显示名（Painter 的 _names，按引用共享）
        private Font _font;
        private Theme _theme;

        // 关系中文 → 内置分类。与 Python _RELATION_TO_CATEGORY 逐字一致；
        // "情人"归道侣（游戏语义）。{道侣,亲人,结义,师傅,徒弟,仇人} 六类。
        private static readonly Dictionary<string, string> RelToCat = new Dictionary<string, string>
        {
            { "道侣", "道侣" }, { "情人", "道侣" },
            { "父母", "亲人" }, { "子女", "亲人" }, { "私生子女", "亲人" },
            { "义父母", "亲人" }, { "义子女", "亲人" }, { "兄弟姐妹", "亲人" },
            { "结义", "结义" }, { "师傅", "师傅" }, { "徒弟", "徒弟" },
        };
        private static readonly string[] Builtin = { "道侣", "亲人", "结义", "师傅", "徒弟", "仇人" };

        public CategoryFilter(Func<string, bool> send, Action<string> log, Action invalidate, Func<int> rescan)
        {
            _send = send;
            _log = log ?? delegate { };
            _invalidate = invalidate ?? delegate { };
            _rescan = rescan ?? delegate { return -1; };
        }

        /// <summary>「＋拉人」浮层要把人叫出名字（unitID 玩家不认识）：直接拿 Painter 的 id→名字表（按引用共享）。</summary>
        public void BindNames(Dictionary<string, string> names) { _nameOf = names; }

        /// <summary>这个 NPC 在当前筛选下要不要显示在左栏。"全部"恒真；"好友"= 有任一分类成员；
        /// 具体分类 = 在其中。名单未到（名录帧还没来）时恒真——不能因为界面没数据就藏人。</summary>
        public bool Keep(string npcId)
        {
            if (_selected == "全部" || _entries.Count == 0 || string.IsNullOrEmpty(npcId)) return true;
            if (_selected == "好友") return _memberOf.ContainsKey(npcId);
            // 不能拿 _memberOf 的「第一个分类」去比 _selected：_memberOf 只记第一个（道侣在前），
            // 一个人同时在道侣和「测试」时它记的是"道侣"→ 选「测试」就全被滤掉。
            // 12-19 真机：拉人卡里明明写着 ✓ 已在，左栏「测试」下面却一个人都没有（"拉不进去"）。
            return InCategory(_selected, npcId);
        }

        public string Selected { get { return _selected; } }

        /// <summary>接管 categories 帧（含导入回执带的 need_confirm/category）。</summary>
        public void SetData(Dictionary<string, object> data)
        {
            if (data == null) return;
            _entries.Clear();
            _memberOf.Clear();
            object raw;
            if (!data.TryGetValue("categories", out raw)) raw = null;
            var arr = Json.AsArray(raw);
            if (arr != null)
                foreach (var o in arr)
                {
                    var d = Json.AsObject(o);
                    if (d == null) continue;
                    var e = new Entry
                    {
                        Name = Json.Str(d, "name", ""),
                        Builtin = false,
                    };
                    if (string.IsNullOrEmpty(e.Name)) continue;
                    object bv;
                    e.Builtin = d.TryGetValue("builtin", out bv) && bv is bool && (bool)bv;
                    var mem = Json.AsArray(d.ContainsKey("members") ? d["members"] : null);
                    if (mem != null)
                        foreach (var m in mem)
                        {
                            var md = Json.AsObject(m);
                            if (md == null) continue;
                            string id = Json.Str(md, "npc_id", "");
                            if (string.IsNullOrEmpty(id)) continue;
                            e.Members.Add(id);
                            if (!_memberOf.ContainsKey(id)) _memberOf[id] = e.Name; // 多归取第一个
                        }
                    var rm = Json.AsArray(d.ContainsKey("removed") ? d["removed"] : null);
                    if (rm != null)
                        foreach (var r in rm)
                        {
                            var rd = Json.AsObject(r);
                            if (rd == null) continue;
                            string id = Json.Str(rd, "npc_id", "");
                            if (!string.IsNullOrEmpty(id)) e.Removed.Add(id);
                        }
                    _entries.Add(e);
                }
            _needConfirm.Clear();
            _confirmFor = "";
            var nc = Json.AsArray(data.ContainsKey("need_confirm") ? data["need_confirm"] : null);
            if (nc != null)
                foreach (var c in nc)
                {
                    var cd = Json.AsObject(c);
                    if (cd == null) continue;
                    string id = Json.Str(cd, "npc_id", "");
                    if (!string.IsNullOrEmpty(id)) _needConfirm.Add(id);
                }
            _confirmFor = Json.Str(data, "category", "");
            if (_needConfirm.Count > 0) ShowConfirm(_confirmFor);
            RebuildRail();
            _invalidate();
            if (_pickCard != null)
            {
                // 拉人卡开着：名录一变（刚加进/移出一位）就地重画——点完立刻能看到 ✓ 已在
                if (_needConfirm.Count > 0) CloseMemberPicker();
                else BuildMemberPicker(_pickFor);
            }
        }

        /// <summary>在面板左侧挂固定竖栏：分类格进 ScrollRect（可滚），底部两格固定。
        /// 换配色会整块重建 panel：旧 _rail 随旧 canvas 被 Destroy，但 Destroy 延迟到帧末，
        /// 同一个 Build() 里旧 rail 此刻还 `!= null`（假 null）——只判 `_rail != null` 会早退、
        /// 新画布不挂栏，帧末旧 rail 真销毁 → 左栏整个没了（12-16 真机）。
        /// 正确判据：旧 rail 的 parent 是否就是**本次传进来的 panel**。同画布重复 Attach 才早退；
        /// 换画布（parent 是旧的、或旧对象已失效）必须重挂。用 ReferenceEquals 避开 Unity 重载 == 的假 null。</summary>
        public void Attach(RectTransform panel, float x, float y, float w, float h, Font font, Theme theme)
        {
            _font = font;
            _theme = theme;
            _panelW = panel.sizeDelta.x;
            _panelH = panel.sizeDelta.y;
            if (_rail != null && ReferenceEquals(_rail.parent, panel)) return;
            // 换画布：旧 rail/浮层随旧 canvas 一起作废，重建前显式清掉引用（别靠延迟销毁的假 null）。
            _newCard = null; _newField = null; _newName = "";
            _confirmCard = null; _noticeCard = null;
            _pickCard = null; _pickFor = "";
            _railW = w;
            _rail = UiKit.Rect("CatRail", panel);
            UiKit.BoxAt(_rail, x, y, w, h);
            // 底部三格固定 112px：新建在最下（视线落点），拉人、刷新关系在它上面。
            const float footH = 112f;
            UiKit.MakeScroll("CatScroll", _rail, UiKit.Shade(theme.Side, -0.06f),
                             0f, 0f, w, h - footH, out _railContent);
            // 竖栏只有 88px：文案保持 4 字（「刷新关系」）并把字号压到 13；
            // 再兜一层 Truncate，长字体再大也画不出框。
            var imp = UiKit.MakeButton("ImportCat", _rail, theme.Tool, UiKit.InkOn(theme.Tool),
                                       "刷新关系", font, ImportFromGame, _log, 0);
            UiKit.BoxAt(imp.GetComponent<RectTransform>(), 6f, h - 108f, w - 12f, 30f);
            var impLabel = imp.GetComponentInChildren<Text>();
            if (impLabel != null) impLabel.fontSize = 13;
            // 拉人：刷新关系只按「游戏里的关系」自动归内置六类；自建分类（如「测试」）只能手动拉人。
            var pick = UiKit.MakeButton("PickCat", _rail, theme.Tool, UiKit.InkOn(theme.Tool),
                                        "＋拉人", font, ShowMemberPicker, _log, 0);
            UiKit.BoxAt(pick.GetComponent<RectTransform>(), 6f, h - 72f, w - 12f, 30f);
            var pickLabel = pick.GetComponentInChildren<Text>();
            if (pickLabel != null) pickLabel.fontSize = 13;
            var add = UiKit.MakeButton("NewCat", _rail, theme.Tool, UiKit.InkOn(theme.Tool),
                                       "＋新建", font, ShowNewDialog, _log, 0);
            UiKit.BoxAt(add.GetComponent<RectTransform>(), 6f, h - 36f, w - 12f, 30f);
            RebuildRail();
        }

        private void RebuildRail()
        {
            if (_railContent == null || _font == null || _theme == null) return;
            Clear(_railContent);
            var names = new List<string> { "全部", "好友" };
            foreach (var e in _entries) names.Add(e.Name);
            float y = 0f;
            for (int i = 0; i < names.Count; i++)
            {
                string nm = names[i];
                bool on = nm == _selected;
                // 14px 字在 RailW 里一行约 4 个中文字；长名换行，格高按行数算。
                int lines = Mathf.Max(1, (nm.Length + 3) / 4);
                float ch = 40f + (lines - 1) * 17f;
                Color bg = on ? _theme.Accent : _theme.Tool;
                var cell = UiKit.MakeImage("Cat" + i, _railContent, bg, true);
                UiKit.BoxAt(cell, 6f, y, _railW - 12f, ch);
                var btn = cell.gameObject.AddComponent<Button>();
                btn.targetGraphic = cell.GetComponent<Image>();
                UiKit.Click(btn, delegate { Select(nm); }, _log);
                UiKit.Edge("Cat" + i, cell, UiKit.Shade(bg, on ? -0.20f : -0.32f), on ? 2f : 1f);
                // 选中态左侧一条竖条 = 微信高亮左图标的那道强调，不只靠颜色区分。
                if (on)
                {
                    var mark = UiKit.MakeImage("Mark", cell, UiKit.InkOn(bg), false);
                    UiKit.BoxAt(mark, 0f, 0f, 3f, ch);
                }
                var t = UiKit.MakeText("L", cell, nm, 14f, UiKit.InkOn(bg),
                                       TextAnchor.MiddleLeft, _font, true);
                UiKit.BoxAt(t.GetComponent<RectTransform>(), 10f, 3f, _railW - 32f, ch - 6f);
                y += ch + 4f;
            }
            // content 的锚点是 (0,1)-(1,1)：x 拉伸，sizeDelta.x=0；y 就是实际内容高。
            _railContent.sizeDelta = new Vector2(0f, Mathf.Max(y + 4f, 1f));
        }

        private void Select(string name)
        {
            if (_selected == name) return;
            _selected = name;
            RebuildRail();
            _invalidate();
        }

        // ---- 新建分类浮层 ----

        private void ShowNewDialog()
        {
            if (_font == null || _theme == null || _rail == null) return;
            CloseConfirm();
            CloseMemberPicker();
            CloseNotice();
            CloseNewDialog();
            var card = UiKit.MakeImage("NewCatCard", _rail.parent, _theme.Surface, true);
            UiKit.BoxAt(card, (_panelW - 400f) * 0.5f, (_panelH - 154f) * 0.5f, 400f, 154f);
            UiKit.Edge("NewCatCard", card, UiKit.Shade(_theme.Surface, -0.34f), 2f);
            var title = UiKit.MakeText("T", card, "新建分类（≤12 字，不撞内置）", 15f, _theme.Ink,
                                       TextAnchor.UpperLeft, _font, false);
            UiKit.BoxAt(title.GetComponent<RectTransform>(), 14f, 12f, 372f, 26f);
            _newField = UiKit.MakeInput("Name", card, "例如：酒肉朋友", _theme.Tool, _font,
                                        delegate(string s) { _newName = s ?? ""; }, _log, 15f, 12);
            UiKit.BoxAt(_newField.GetComponent<RectTransform>(), 14f, 46f, 372f, 36f);
            var ok = UiKit.MakeButton("Ok", card, _theme.Accent, Color.white, "建这个类", _font, DoCreate, _log, 2);
            UiKit.BoxAt(ok.GetComponent<RectTransform>(), 14f, 96f, 130f, 34f);
            var no = UiKit.MakeButton("No", card, _theme.Tool, UiKit.InkOn(_theme.Tool),
                                      "取消", _font, CloseNewDialog, _log, 0);
            UiKit.BoxAt(no.GetComponent<RectTransform>(), 156f, 96f, 100f, 34f);
            _newCard = card.gameObject;
        }

        private void DoCreate()
        {
            string name = (_newName ?? "").Trim();
            CloseNewDialog();
            if (name.Length == 0) { Note("分类名空着，没建"); return; }
            // 同名/超长/保留名由大脑拒绝并发可见回执；这里只管把玩家输入送过去。
            if (_send(Protocol.CategoryCreate(name))) _log("[ui] 新建分类：发了「" + name + "」给大脑");
        }

        private void CloseNewDialog()
        {
            if (_newCard != null) { UnityEngine.Object.Destroy(_newCard); _newCard = null; _newField = null; }
            _newName = "";
        }

        // ---- 拉人：把认识的人拉进当前选中的分类 ----
        // 刷新关系只按「游戏里的关系」自动归内置六类；自建分类（比如新建的「测试」）没人可归，
        // 之前也没有任何入口能手动加人 → 玩家建完类里永远是空的（12-19 用户：新建之后没有拉人入口）。

        /// <summary>「＋拉人」：先在左栏点一个具体分类；弹一张卡列认识的人，点名字加入／再点移出。</summary>
        private void ShowMemberPicker()
        {
            if (_rail == null || _font == null || _theme == null) return;
            if (string.IsNullOrEmpty(_selected) || _selected == "全部" || _selected == "好友")
            {
                ShowNotice("先在左栏点一个分类（比如你新建的那个），再点「＋拉人」——点名字就把人拉进去");
                return;
            }
            BuildMemberPicker(_selected);
        }

        private void BuildMemberPicker(string cat)
        {
            CloseNewDialog();
            CloseConfirm();
            CloseNotice();
            CloseMemberPicker();
            if (_rail == null || _font == null || _theme == null) return;

            // 候选 = 认识的人（采集/通讯录喂进来的 _known）∪ 有名字的人；按名字排。
            var ids = new List<string>();
            var seen = new HashSet<string>();
            foreach (var kv in _known) if (!string.IsNullOrEmpty(kv.Key) && seen.Add(kv.Key)) ids.Add(kv.Key);
            if (_nameOf != null)
                foreach (var kv in _nameOf) if (!string.IsNullOrEmpty(kv.Key) && seen.Add(kv.Key)) ids.Add(kv.Key);
            if (ids.Count == 0)
            {
                ShowNotice("还没采到认识的人——先进存档、点一下「刷新关系」，再回来拉人");
                return;
            }
            ids.Sort(delegate(string a, string b) { return string.CompareOrdinal(NameOf(a), NameOf(b)); });

            const float cw = 400f, rowH = 30f, rowGap = 4f, top = 44f, bottom = 12f, maxListH = 360f;
            float listH = Mathf.Min(ids.Count * (rowH + rowGap) + 6f, maxListH);
            float cardH = top + listH + bottom;
            var card = UiKit.MakeImage("MemberCard", _rail.parent, _theme.Surface, true);
            UiKit.BoxAt(card, (_panelW - cw) * 0.5f, (_panelH - cardH) * 0.5f, cw, cardH);
            UiKit.Edge("MemberCard", card, UiKit.Shade(_theme.Surface, -0.34f), 2f);
            var title = UiKit.MakeText("PickTitle", card,
                                       "把谁拉进「" + cat + "」：点名字加入，再点一下移出",
                                       14f, _theme.Ink, TextAnchor.MiddleLeft, _font, true);
            UiKit.BoxAt(title.GetComponent<RectTransform>(), 12f, 8f, cw - 90f, 30f);
            var close = UiKit.MakeButton("PickClose", card, _theme.Tool, UiKit.InkOn(_theme.Tool),
                                         "关闭", _font, CloseMemberPicker, _log, 0);
            UiKit.BoxAt(close.GetComponent<RectTransform>(), cw - 72f, 9f, 60f, 26f);

            RectTransform content;
            UiKit.MakeScroll("PickScroll", card, UiKit.Shade(_theme.Surface, -0.08f),
                             12f, top, cw - 24f, listH, out content);
            float y = 0f;
            for (int i = 0; i < ids.Count; i++)
            {
                string id = ids[i];
                bool inCat = InCategory(cat, id);
                Color bg = inCat ? _theme.Accent : _theme.Tool;
                string label = NameOf(id) + RelSuffix(id) + (inCat ? "  ✓ 已在（点一下移出）" : "  ＋ 拉进来");
                var row = UiKit.MakeButton("Pick" + i, content, bg, UiKit.InkOn(bg), label, _font,
                                           delegate { ToggleMember(cat, id); }, _log, 0);
                UiKit.BoxAt(row.GetComponent<RectTransform>(), 2f, y, cw - 32f, rowH);
                y += rowH + rowGap;
            }
            content.sizeDelta = new Vector2(0f, Mathf.Max(y + 2f, 1f));
            _pickCard = card.gameObject;
            _pickFor = cat;
        }

        private void CloseMemberPicker()
        {
            if (_pickCard != null) { UnityEngine.Object.Destroy(_pickCard); _pickCard = null; }
            _pickFor = "";
        }

        /// <summary>点一下：不在类里就发 category_add（source=manual）；已在就发 category_remove。</summary>
        private void ToggleMember(string cat, string npcId)
        {
            if (string.IsNullOrEmpty(npcId)) return;
            if (InCategory(cat, npcId))
            {
                _send(Protocol.CategoryRemove(cat, npcId));
                _log("[ui] 拉人：把 " + npcId + " 从「" + cat + "」移出（发 category_remove）");
            }
            else
            {
                var items = new List<Dictionary<string, object>>();
                items.Add(new Dictionary<string, object> { { "npc_id", npcId } });
                _send(Protocol.CategoryAdd(cat, items, "manual"));
                _log("[ui] 拉人：把 " + npcId + " 加进「" + cat + "」（发 category_add）");
            }
        }

        private bool InCategory(string cat, string npcId)
        {
            foreach (var e in _entries) if (e.Name == cat) return e.Members.Contains(npcId);
            return false;
        }

        private string NameOf(string id)
        {
            string nm;
            if (_nameOf != null && _nameOf.TryGetValue(id, out nm) && !string.IsNullOrEmpty(nm)) return nm;
            return id;
        }

        private string RelSuffix(string id)
        {
            string rel;
            if (_known.TryGetValue(id, out rel) && !string.IsNullOrEmpty(rel)) return "（" + rel + "）";
            return "";
        }

        // ---- 刷新关系：按实时关系重新核对各分类 ----

        /// <summary>从当前已知的人物（Painter 喂进来）按游戏关系算出各内置分类的候选，
        /// 逐类发导入请求。真相由 Python import_members 三分；这里只提供候选名单。</summary>
        private readonly Dictionary<string, string> _known = new Dictionary<string, string>(); // id → relation

        /// <summary>喂关系中文名。增量 upsert、不清表：采集(TryScanNpcs)与大脑回帧(TakeContacts)
        /// 两处都喂同一份人，后者关系更权威（已并表），互不清空才不会把对方的好感/关系冲掉。</summary>
        public void SetKnown(List<KeyValuePair<string, string>> rows)
        {
            if (rows == null) return;
            foreach (var kv in rows)
                if (!string.IsNullOrEmpty(kv.Key)) _known[kv.Key] = kv.Value ?? "";
        }

        /// <summary>玩家对各位的好感（负=仇）。每轮采集全量喂一次：顺带清掉不在本轮名单里的
        /// 关系/好感键——换存档后上一档的人不能残留在导入候选里（两表一起对齐当前存档）。</summary>
        public void SetIntim(List<KeyValuePair<string, int>> rows)
        {
            _intim.Clear();
            var live = new HashSet<string>();
            if (rows != null)
                foreach (var kv in rows)
                    if (!string.IsNullOrEmpty(kv.Key)) { _intim[kv.Key] = kv.Value; live.Add(kv.Key); }
            var stale = new List<string>();
            foreach (var k in _known.Keys) if (!live.Contains(k)) stale.Add(k);
            foreach (var k in stale) _known.Remove(k);
        }

        /// <summary>一个人归哪些内置分类：正式关系中文名 + 负好感仇人，二者可并存（镜像 linshu-fix
        /// `ContactCategoryCore.CategoriesOf` / Python `categories_of_game_relation`）。
        /// 仇人簿成员 GetRelation 多为 None，**只能**靠 intim&lt;0 判——这是上一版漏掉的判据。</summary>
        private static List<string> CategoriesOf(string relCn, int intim)
        {
            var outp = new List<string>();
            string c;
            if (RelToCat.TryGetValue(relCn ?? "", out c)) outp.Add(c);
            if (intim < 0 && (c == null || c != "仇人")) outp.Add("仇人");
            return outp;
        }

        private void ImportFromGame()
        {
            // 用户定案：点「刷新关系」= 实时重扫一遍世界人物关系，不吃 15 秒前的旧缓存。
            // 重扫会把最新采集喂回 SetKnown/SetIntim，下面用新数据算候选。
            int scanned = _rescan();
            _log("[ui] 刷新关系：已实时重扫，采到 " + scanned + " 位认识的人");
            var byCat = new Dictionary<string, List<Dictionary<string, object>>>();
            foreach (var kv in _known)
            {
                int intim;
                if (!_intim.TryGetValue(kv.Key, out intim)) intim = 0;
                foreach (string cat in CategoriesOf(kv.Value, intim))
                {
                    List<Dictionary<string, object>> list;
                    if (!byCat.TryGetValue(cat, out list)) { list = new List<Dictionary<string, object>>(); byCat[cat] = list; }
                    list.Add(new Dictionary<string, object> { { "npc_id", kv.Key }, { "relation", kv.Value } });
                }
            }
            if (byCat.Count == 0)
            {
                // 上一版只写日志、面板零提示 = 玩家看到"点了没反应"。改成面板上弹一张提示卡。
                // 不借大脑 system_note（那是大脑→双手方向，C# 不能自造），也不发假导入帧污染名录。
                string hint;
                if (scanned < 0) hint = "还没进到存档里——进存档后再点刷新（世界关系要进存档才读得到）";
                else if (_known.Count == 0) hint = "刚重扫了世界关系，没探到认识的人（采到 0 位）";
                else hint = "刚重扫了世界关系，采到 " + _known.Count + " 位；其中没有正式关系"
                          + "（道侣/亲人/结义/师傅/徒弟），也没探到仇意；好友请用分类手动加";
                ShowNotice(hint);
                _log("[ui] 分类刷新：候选为 0，已弹可见提示（" + hint + "）");
                return;
            }
            int n = 0;
            int people = 0;
            foreach (var kv in byCat)
            {
                if (_send(Protocol.CategoryImport(kv.Key, kv.Value, new List<string>()))) { n++; people += kv.Value.Count; }
            }
            // 可见回执：重扫人数 + 实际发了几类几人，让玩家知道"点了确实在动态检测"。
            ShowNotice("已重扫世界关系（采到 " + (scanned < 0 ? 0 : scanned) + " 位），刷新 "
                       + people + " 位到 " + n + " 个分类；结果以左栏名录为准");
            _log("[ui] 分类刷新：重扫 " + scanned + " 位，发了 " + n + " 类 / " + people + " 人候选给大脑（墓碑成员走确认浮层）");
        }

        // ---- 墓碑确认浮层 ----

        private void ShowConfirm(string category)
        {
            CloseNewDialog();
            CloseNotice();
            CloseMemberPicker();
            CloseConfirm();
            if (_rail == null || _font == null || _theme == null) return;
            // 浮层挂在竖栏的父节点（panel）上、面板中部——不进任何滚动 content。
            var card = UiKit.MakeImage("ConfirmCard", _rail.parent, _theme.Surface, true);
            UiKit.BoxAt(card, (_panelW - 420f) * 0.5f, (_panelH - 150f) * 0.5f, 420f, 150f);
            UiKit.Edge("ConfirmCard", card, UiKit.Shade(_theme.Surface, -0.34f), 2f);
            var title = UiKit.MakeText("ConfirmTitle", card,
                                       "「" + category + "」里这些人你曾删过，要点确认才回来：",
                                       14f, _theme.Ink, TextAnchor.UpperLeft, _font, true);
            UiKit.BoxAt(title.GetComponent<RectTransform>(), 10f, 106f, 400f, 30f);
            string who = string.Join("、", _needConfirm.ToArray());
            var body = UiKit.MakeText("ConfirmBody", card, who,
                                      13f, _theme.InkDim, TextAnchor.UpperLeft, _font, true);
            UiKit.BoxAt(body.GetComponent<RectTransform>(), 10f, 48f, 400f, 54f);
            var ok = UiKit.MakeButton("ConfirmOk", card, _theme.Accent, Color.white,
                                      "确认拉回", _font, delegate { Confirm(true); }, _log, 2);
            UiKit.BoxAt(ok.GetComponent<RectTransform>(), 10f, 8f, 120f, 32f);
            var no = UiKit.MakeButton("ConfirmNo", card, _theme.Tool, UiKit.InkOn(_theme.Tool),
                                      "先不要", _font, delegate { Confirm(false); }, _log, 0);
            UiKit.BoxAt(no.GetComponent<RectTransform>(), 140f, 8f, 100f, 32f);
            _confirmCard = card.gameObject;
        }

        private void CloseConfirm()
        {
            if (_confirmCard != null) { UnityEngine.Object.Destroy(_confirmCard); _confirmCard = null; }
        }

        // ---- 可见提示（导入无候选 / 空通讯录）----

        /// <summary>面板中部弹一张只读提示卡，一个「知道了」关掉。挂在竖栏父节点（panel），
        /// 不进任何滚动 content；与新建/墓碑浮层互斥，打开先关掉另外两个。
        /// 正文按宽度量高（复用 UiKit.FitReadText，量完切 Truncate）——旧版固定 56px + Overflow，
        /// 长句换行后画到框外，就是真机截图「文字和框错位」那个坑，别再退回定高。</summary>
        private void ShowNotice(string text)
        {
            CloseNewDialog();
            CloseConfirm();
            CloseMemberPicker();
            CloseNotice();
            if (_rail == null || _font == null || _theme == null) return;
            const float cardW = 400f, bodyX = 14f, bodyW = 372f, bodyTop = 34f;
            var card = UiKit.MakeImage("NoticeCard", _rail.parent, _theme.Surface, true);
            var body = UiKit.MakeText("NoticeText", card, text,
                                      14f, _theme.Ink, TextAnchor.UpperLeft, _font, true);
            UiKit.BoxAt(body.GetComponent<RectTransform>(), bodyX, bodyTop, bodyW, 40f);
            float bodyH = UiKit.FitReadText(body, bodyW, false, _log);
            UiKit.BoxAt(body.GetComponent<RectTransform>(), bodyX, bodyTop, bodyW, bodyH);
            // 按钮跟着正文下沿走；卡片高度 = 正文顶 + 正文高 + 间隙 + 按钮高 + 下留白。
            float btnTop = bodyTop + bodyH + 8f;
            float cardH = btnTop + 28f + 12f;
            UiKit.BoxAt(card, (_panelW - cardW) * 0.5f, (_panelH - cardH) * 0.5f, cardW, cardH);
            UiKit.Edge("NoticeCard", card, UiKit.Shade(_theme.Surface, -0.34f), 2f);
            var ok = UiKit.MakeButton("NoticeOk", card, _theme.Tool, UiKit.InkOn(_theme.Tool),
                                      "知道了", _font, CloseNotice, _log, 0);
            UiKit.BoxAt(ok.GetComponent<RectTransform>(), bodyX, btnTop, 100f, 28f);
            _noticeCard = card.gameObject;
        }

        private void CloseNotice()
        {
            if (_noticeCard != null) { UnityEngine.Object.Destroy(_noticeCard); _noticeCard = null; }
        }

        private void Confirm(bool yes)
        {
            CloseConfirm();
            if (yes && !string.IsNullOrEmpty(_confirmFor) && _needConfirm.Count > 0)
            {
                // 重新发一次导入，带 confirm 名单——Python import_members 据此销墓碑拉回。
                var cands = new List<Dictionary<string, object>>();
                foreach (var id in _needConfirm) cands.Add(new Dictionary<string, object> { { "npc_id", id } });
                _send(Protocol.CategoryImport(_confirmFor, cands, new List<string>(_needConfirm)));
                _log("[ui] 分类墓碑确认：拉回 " + _needConfirm.Count + " 人（" + _confirmFor + "）");
            }
            _needConfirm.Clear();
            _confirmFor = "";
        }

        private void Note(string text)
        {
            _log("[ui] " + text);
        }

        private static void Clear(RectTransform rt)
        {
            if (rt == null) return;
            for (int i = rt.childCount - 1; i >= 0; i--)
            {
                var child = rt.GetChild(i).gameObject;
                if (child != null) UnityEngine.Object.Destroy(child);
            }
        }
    }
}
