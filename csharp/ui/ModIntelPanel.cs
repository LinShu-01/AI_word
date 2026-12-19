// 模组情报页（☰ → 模组情报）。写成 MenuPanel 的 partial：
// 浮层机制（Card 的压暗背板 / 影子 / 淡入 / ESC 层序 / 主题取色）只有一份，
// 另开一个类就要把这些复制一遍——那正是旧项目三个 ScrollRect 各写一遍后来各修各的起因。
//
// 三条设计决定（和旧版不同，理由写在这儿）：
//   ① **确认用内联而不是再叠一层卡**：`Card()` 会把背板/影子指向新层，套两层关掉时
//      很容易把底下那层的背板一起摘掉。内联展开既没有层序泄漏，也少一次 ESC。
//   ② **分页而不是滚动列表**：一页十条，一屏看完不用滚，滚轮隔离那条线就管不到这里；
//      旧版分页是为了绕开"本游戏 ScrollRect 不渲染"，那个坑 12-1x 已经证伪，
//      但分页在"几十个模组"这个量级上仍然比滚更省事，所以留下。
//   ③ **保密档在面板里照样看得见**：这页是玩家在管自己的东西；裁剪发生在大脑的工具层，
//      不在界面上藏（藏了玩家就找不到改回来的地方）。
using System;
using System.Collections.Generic;
using UnityEngine;
using UnityEngine.UI;

namespace AIWord
{
    public sealed partial class MenuPanel
    {
        private const int IntelPerPage = 10;

        // 简介放右侧栏，不再压在清单下面：300 字的说明在窄卡里必然顶出卡片（真机就溢到主界面上去了）。
        // 主面板 PanelW=1040，所以这一页比设置页（SetW=700）宽，卡内自己分两栏。
        private const float IntelW = 1000f;       // 卡片宽
        private const float IntelListW = 600f;    // 左栏：清单 + 分页 + 定级
        private const float IntelSideX = 16f + IntelListW + 20f;    // 右栏左边界
        private const float IntelSideW = IntelW - IntelSideX - 16f; // 右栏宽

        private RectTransform _intel;
        private readonly List<ModIntelRow> _intelRows = new List<ModIntelRow>();
        private Text _intelStat;
        private Text _intelDesc;
        private string _intelSel = "";
        private int _intelPage;
        private bool _intelEnabled, _intelScanned;
        private bool _intelConfirm;          // 内联确认态（点「开启」之后）
        private bool _intelScanning;
        private bool _intelImporting;     // 生成要等模型十几秒，按钮得先"按下去"
        private bool _intelPicking;       // 导入前的勾选态
        private readonly HashSet<string> _intelPicked = new HashSet<string>();
        private string _intelNote = "";

        private sealed class ModIntelRow
        {
            public string Name, Desc, Level;
        }

        // ---- 开 / 收 ----

        private void ToggleIntel()
        {
            if (_intel != null) { CloseIntel(); return; }
            CloseMenu();
            CloseSettings();
            ClosePrompts();
            OpenIntel();
            AskIntelList();     // 先把上次存的清单画出来，别让玩家对着空白等扫描
            BeginScan();        // 换过模组不该指望玩家想起来点按钮：开屏就重扫一遍
        }

        private void OpenIntel()
        {
            if (_intel != null) return;
            _intel = Card("Intel", (_panelW - IntelW) * 0.5f, (_panelH - SetH) * 0.5f,
                          IntelW, SetH, 0.34f, CloseIntel);
            PaintIntel();
        }

        /// <summary>重画卡内内容。卡片本身（含背板、淡入）保持不动——
        /// 重建卡片等于重放一次淡入、并重叠一层背板，扫描时每段一次，画面就黑在玩家眼前。</summary>
        private void PaintIntel()
        {
            Clear(_intel);
            Head(_intel, "模组情报",
                 "本机装了哪些模组、NPC 能知道到哪一层。名单存在大脑那边，换存档不重扫",
                 CloseIntel);
            BuildIntel();
        }

        private void CloseIntel()
        {
            if (_intel == null) return;
            if (_intelScanning) { ModIntelProbe.Cancel(); _intelScanning = false; }
            _intelImporting = false;      // 万一模型没回话，关一次面板就能重新点
            _intelPicking = false;
            _intelPicked.Clear();
            UnityEngine.Object.Destroy(_intel.gameObject);
            _intel = null;
            _intelStat = null;
            _intelDesc = null;
            if (_settings == null && _prompts == null && _menu == null) DropCard();
        }

        /// <summary>重画整页（数据或状态变了）。浮层东西不多，整块重造比逐行更新更不容易错位。</summary>
        private void RefreshIntel()
        {
            if (_intel == null) { OpenIntel(); return; }
            PaintIntel();
        }

        // ---- 版面 ----

        private void BuildIntel()
        {
            var t = ThemeOf();
            int y = 78;

            if (_intelConfirm) { BuildIntelConfirm(ref y); return; }

            // 状态行 + 右侧按钮：一屏唯一的实心主按钮。没开时它是「开启」，
            // 开了之后是「重新扫描」——「关闭」永远走次级描边，不和主按钮抢视线。
            _intelStat = UiKit.MakeText("Stat", _intel, IntelHeadLine(), 14f,
                                        _intelEnabled ? t.Ink : t.InkDim,
                                        TextAnchor.MiddleLeft, _font, true);
            UiKit.BoxAt(_intelStat.GetComponent<RectTransform>(), 16f, y, IntelW - 300f, 34f);

            if (!_intelEnabled)
            {
                var on = UiKit.MakeButton("TurnOn", _intel, t.Accent, t.Ink, "开启", _font,
                                          BeginEnable, _log, 2);
                UiKit.BoxAt(on.GetComponent<RectTransform>(), IntelW - 156f, y, 140f, 34f);
            }
            else
            {
                var scan = UiKit.MakeButton("Scan", _intel, _intelPicking ? t.Row : t.Accent, t.Ink,
                                            _intelScanning ? "扫描中…" : "重新扫描", _font,
                                            BeginScan, _log, _intelPicking ? 0 : 2);
                UiKit.BoxAt(scan.GetComponent<RectTransform>(), IntelW - 268f, y, 152f, 34f);
                var off = UiKit.MakeButton("TurnOff", _intel, t.Row, t.Ink, "关闭", _font,
                                           BeginDisable, _log, 0);
                UiKit.BoxAt(off.GetComponent<RectTransform>(), IntelW - 108f, y, 92f, 34f);
            }
            y += 40;

            if (_intelScanning)
            {
                Bar(_intel, 16f, y, IntelW - 32f, ModIntelProbe.Done, ModIntelProbe.Stages,
                    "正在扫描（" + (ModIntelProbe.Done + 1) + "/" + ModIntelProbe.Stages + "）"
                    + ModIntelProbe.Label);
                y += 34;
            }
            else
            {
                float nw = _intelPicking ? IntelW - 260f : IntelW - 32f;
                var note = UiKit.MakeText("Note", _intel, IntelNote(), 13f, t.InkDim,
                                          TextAnchor.MiddleLeft, _font, true);
                UiKit.BoxAt(note.GetComponent<RectTransform>(), 16f, y, nw, 24f);
                if (_intelPicking)
                {
                    var all = UiKit.MakeButton("All", _intel, t.Row, t.Ink, "全选", _font,
                                               delegate { PickMany(true); }, _log, 0);
                    UiKit.BoxAt(all.GetComponent<RectTransform>(), IntelW - 244f, y, 110f, 26f);
                    var many = UiKit.MakeButton("Many", _intel, t.Row, t.Ink, "多选", _font,
                                                delegate { PickMany(false); }, _log, 0);
                    UiKit.BoxAt(many.GetComponent<RectTransform>(), IntelW - 126f, y, 110f, 26f);
                }
                y += 26;
            }

            int bodyY = y;      // 右栏和清单走同一条基线，视觉上才是"并排"，不是"接在下面"
            BuildIntelList(ref y);
            BuildIntelPage(ref y);
            BuildIntelLevels(ref y);
            BuildIntelImport(ref y);
            BuildIntelSide(bodyY);
        }

        private string IntelHeadLine()
        {
            if (!_intelEnabled) return "未开启：NPC 读不到本机模组清单";
            return "已开启：名单里 " + _intelRows.Count + " 个，NPC 按你给的等级知道不同深度";
        }

        private string IntelNote()
        {
            if (_intelNote.Length > 0) return _intelNote;
            if (!_intelScanned) return "还没扫过。点「重新扫描」收本机清单——"
                                      + "清单一条都没数到时会说明是哪个源空了。";
            if (_intelRows.Count == 0) return "没数到任何模组（游戏侧的清单是空的，看日志 [intel）。";
            return "点一行看它干什么、并给它定级。默认都是「传闻」：NPC 只听过名字，不知道能做什么。";
        }

        private void BuildIntelList(ref int y)
        {
            var t = ThemeOf();
            int pages = Mathf.Max(1, (_intelRows.Count + IntelPerPage - 1) / IntelPerPage);
            if (_intelPage >= pages) _intelPage = pages - 1;
            if (_intelPage < 0) _intelPage = 0;
            int from = _intelPage * IntelPerPage;
            int to = Mathf.Min(from + IntelPerPage, _intelRows.Count);

            for (int i = from; i < to; i++)
            {
                ModIntelRow r = _intelRows[i];
                string who = r.Name;
                bool picked = _intelPicking && _intelPicked.Contains(who);
                // 勾选态里"选中看详情"要让位给"勾选"，同一行不能有两个互抢的点击语义
                bool sel = !_intelPicking && who == _intelSel;
                var bg = (sel || picked) ? t.Surface : UiKit.Shade(t.Surface, -0.08f);
                var b = UiKit.MakeButton("R" + i, _intel, bg, t.Ink, "", _font,
                                         _intelPicking ? (Action)delegate { TogglePick(who); }
                                                       : (Action)delegate { PickIntel(who); },
                                         _log, (sel || picked) ? 1 : 0);
                UiKit.BoxAt(b.GetComponent<RectTransform>(), 16f, y, IntelListW, 26f);
                if (sel) UiKit.Accent("Sel", b.GetComponent<RectTransform>(), t.Accent, 3f);
                if (picked) UiKit.Accent("Pk", b.GetComponent<RectTransform>(), t.Accent, 3f);

                var nm = UiKit.MakeText("N" + i, _intel, Cut(r.Name, 30), 14f, t.Ink,
                                        TextAnchor.MiddleLeft, _font, false);
                UiKit.BoxAt(nm.GetComponent<RectTransform>(), 26f, y + 4f, IntelListW - 140f, 19f);

                var chip = UiKit.MakeImage("Chip" + i, b.GetComponent<RectTransform>(),
                                           LevelColor(r.Level, t), false);
                UiKit.BoxAt(chip, IntelListW - 104f, 4f, 78f, 18f);
                var cl = UiKit.MakeText("C" + i, chip, LevelLabel(r.Level), 12f,
                                        UiKit.InkOn(LevelColor(r.Level, t)),
                                        TextAnchor.MiddleCenter, _font, false);
                UiKit.Stretch(cl.GetComponent<RectTransform>(), 2f, 2f, 0f, 0f);
                if (_intelPicking)
                {
                    // 勾在等级标签右边：那截本来空着，且和"这行是什么等级"各占一格，不互相抢。
                    // 真机反馈"√ 不够明显"——细线描边 + 细字形在浅底上几乎看不见，
                    // 所以勾上时整格填强调色、√ 用反色画大一号，靠底色而不是靠笔画粗细。
                    var box = UiKit.MakeImage("Bx" + i, _intel,
                                              picked ? t.Accent : t.Row, false);
                    UiKit.BoxAt(box, 16f + IntelListW - 26f, y + 2f, 26f, 22f);
                    UiKit.Edge("BxE" + i, box, UiKit.Shade(t.Surface, -0.34f), 1f);
                    if (picked)
                    {
                        var tick = UiKit.MakeText("Tk" + i, _intel, "√", 19f,
                                                  UiKit.InkOn(t.Accent),
                                                  TextAnchor.MiddleCenter, _font, false);
                        UiKit.BoxAt(tick.GetComponent<RectTransform>(),
                                    16f + IntelListW - 26f, y + 1f, 26f, 24f);
                    }
                }
                y += 28;
            }
            if (_intelRows.Count == 0)
            {
                var empty = UiKit.MakeText("Empty", _intel, "（空）", 14f, t.InkDim,
                                           TextAnchor.MiddleCenter, _font, false);
                UiKit.BoxAt(empty.GetComponent<RectTransform>(), 16f, y, IntelListW, 60f);
                y += 60;
            }
        }

        private void BuildIntelPage(ref int y)
        {
            var t = ThemeOf();
            int pages = Mathf.Max(1, (_intelRows.Count + IntelPerPage - 1) / IntelPerPage);
            var prev = UiKit.MakeButton("Prev", _intel, t.Row, t.Ink, "上一页", _font,
                                        delegate { MoveIntelPage(-1); }, _log, 0);
            UiKit.BoxAt(prev.GetComponent<RectTransform>(), 16f, y, 92f, 28f);
            var next = UiKit.MakeButton("Next", _intel, t.Row, t.Ink, "下一页", _font,
                                        delegate { MoveIntelPage(1); }, _log, 0);
            UiKit.BoxAt(next.GetComponent<RectTransform>(), 116f, y, 92f, 28f);
            var info = UiKit.MakeText("Page", _intel, (_intelPage + 1) + " / " + pages
                                      + "　共 " + _intelRows.Count + " 个", 13f, t.InkDim,
                                      TextAnchor.MiddleLeft, _font, false);
            UiKit.BoxAt(info.GetComponent<RectTransform>(), 222f, y + 4f, 240f, 20f);
            y += 32;
        }

        /// <summary>左栏底部：给选中那行定级。没选中就一句提示，不留三颗没人认领的按钮。</summary>
        private void BuildIntelLevels(ref int y)
        {
            var t = ThemeOf();
            ModIntelRow r = _intelPicking ? null : Find(_intelSel);
            if (r == null)
            {
                var hint = UiKit.MakeText("L0", _intel,
                    _intelPicking ? "勾选态：确认导入之后才回来定级" : "选一行看它的说明、并给它定级",
                    13f, t.InkDim, TextAnchor.MiddleLeft, _font, false);
                UiKit.BoxAt(hint.GetComponent<RectTransform>(), 16f, y, IntelListW, 24f);
                y += 34;        // 这一支也必须推进：不推的话下面那颗按钮正好压在提示上（真机重叠过）
                return;
            }
            int x = 16;
            foreach (string lv in new[] { "public", "rumor", "hidden" })
            {
                string level = lv;
                bool on = r.Level == lv;
                var b = UiKit.MakeButton("L" + lv, _intel, on ? LevelColor(lv, t) : t.Row,
                                         on ? UiKit.InkOn(LevelColor(lv, t)) : t.Ink,
                                         LevelLabel(lv), _font,
                                         delegate { SetIntelLevel(r.Name, level); }, _log, on ? 1 : 0);
                UiKit.BoxAt(b.GetComponent<RectTransform>(), x, y, 104f, 28f);
                x += 112;
            }
            var tip = UiKit.MakeText("LT", _intel, "← 给它定级（改完立刻生效）", 12f, t.InkDim,
                                     TextAnchor.MiddleLeft, _font, false);
            UiKit.BoxAt(tip.GetComponent<RectTransform>(), x + 6f, y + 5f, 220f, 20f);
            y += 34;
        }

        /// <summary>右栏「该模组简介」：从清单顶部一直铺到卡片底，整段高度都给它。
        /// 之前它是左栏底部的 56px 小块，300 字的说明直接溢出卡片压在主界面上。</summary>
        private void BuildIntelSide(int top)
        {
            var t = ThemeOf();
            ModIntelRow r = Find(_intelSel);

            var cap = UiKit.MakeText("SideCap", _intel, "该模组简介", 13f, t.InkDim,
                                     TextAnchor.MiddleLeft, _font, false);
            UiKit.BoxAt(cap.GetComponent<RectTransform>(), IntelSideX, top, IntelSideW, 22f);

            int by = top + 28;
            var nm = UiKit.MakeText("SideName", _intel, r == null ? "（没选中）" : r.Name, 15f,
                                    r == null ? t.InkDim : t.Ink, TextAnchor.MiddleLeft, _font, true);
            UiKit.BoxAt(nm.GetComponent<RectTransform>(), IntelSideX, by, IntelSideW, 24f);

            by += 30;
            float bh = SetH - 16f - by;
            Well(_intel, IntelSideX, by, IntelSideW, bh);
            _intelDesc = UiKit.MakeText("SideDesc", _intel,
                                        r == null ? "点左边任意一行，这里显示它干什么。"
                                                  : (r.Desc.Length > 0 ? r.Desc : "（这个模组没给出说明）"),
                                        13f, r == null ? t.InkDim : t.Ink,
                                        TextAnchor.UpperLeft, _font, true);
            UiKit.BoxAt(_intelDesc.GetComponent<RectTransform>(), IntelSideX + 4f, by + 4f,
                        IntelSideW - 8f, bh - 8f);
        }

        /// <summary>把这份清单交给玩家接入的 AI，改写成世界设定**追加**进「扩展世界观」。
        /// 用次级样式：这屏唯一的实心主按钮是「重新扫描」，两个主按钮等于没有主按钮。</summary>
        private void BuildIntelImport(ref int y)
        {
            var t = ThemeOf();
            if (_intelRows.Count == 0) return;
            if (_intelPicking)
            {
                // 勾选态里主按钮换成「确认导入」——一屏只能有一个实心，所以表头的「重新扫描」同时降级
                var go = UiKit.MakeButton("ImpGo", _intel, t.Accent, t.Ink,
                                          "确认导入（" + _intelPicked.Count + "）", _font,
                                          ConfirmImport, _log, 2);
                UiKit.BoxAt(go.GetComponent<RectTransform>(), 16f, y, 200f, 30f);
                var back = UiKit.MakeButton("ImpNo", _intel, t.Row, t.Ink, "取消", _font,
                                           CancelPick, _log, 0);
                UiKit.BoxAt(back.GetComponent<RectTransform>(), 224f, y, 96f, 30f);
                var tip2 = UiKit.MakeText("ImpTip2", _intel, "勾了的才会写进设定", 12f, t.InkDim,
                                          TextAnchor.MiddleLeft, _font, false);
                UiKit.BoxAt(tip2.GetComponent<RectTransform>(), 328f, y + 5f, 270f, 20f);
                y += 34;
                return;
            }
            var b = UiKit.MakeButton("Imp", _intel, t.Row, t.Ink,
                                     _intelImporting ? "生成中…" : "导入扩展世界观", _font,
                                     BeginImport, _log, 0);
            UiKit.BoxAt(b.GetComponent<RectTransform>(), 16f, y, 190f, 30f);
            var tip = UiKit.MakeText("ImpTip", _intel,
                _intelImporting ? "模型在写，可能要一两分钟…"
                                : "追加到「扩展世界观」末尾，你自己写的不动",
                12f, t.InkDim, TextAnchor.MiddleLeft, _font, true);
            UiKit.BoxAt(tip.GetComponent<RectTransform>(), 214f, y + 3f, IntelListW - 214f, 24f);
            y += 34;
        }

        // ---- 内联确认（开启要玩家知情：这段每回合都会进上下文）----

        private void BuildIntelConfirm(ref int y)
        {
            var t = ThemeOf();
            var q = UiKit.MakeText("Q", _intel,
                "开启后，每次和道友说话都会带上这段「模组志」：共识级的带说明、传闻级的只带名字。"
                + "这会让每回合的上下文变长一点（大约几个百分点的开销），"
                + "也可能让 NPC 说出本不该出现在这个世界里的东西。",
                14f, t.Ink, TextAnchor.UpperLeft, _font, true);
            UiKit.BoxAt(q.GetComponent<RectTransform>(), 16f, y, IntelW - 32f, 92f);
            y += 100;
            var ok = UiKit.MakeButton("Yes", _intel, t.Accent, t.Ink, "确认开启", _font,
                                      delegate { SendIntelToggle(true); }, _log, 2);
            UiKit.BoxAt(ok.GetComponent<RectTransform>(), 16f, y, 140f, 34f);
            var no = UiKit.MakeButton("No", _intel, t.Row, t.Ink, "算了", _font,
                                      delegate { _intelConfirm = false; RefreshIntel(); }, _log, 0);
            UiKit.BoxAt(no.GetComponent<RectTransform>(), 164f, y, 100f, 34f);
        }

        // ---- 动作 ----

        private void BeginEnable() { _intelConfirm = true; RefreshIntel(); }
        private void BeginDisable() { SendIntelToggle(false); }

        private void SendIntelToggle(bool on)
        {
            _intelConfirm = false;
            if (_send == null) { IntelStat("界面没接上大脑的发送通道"); return; }
            if (!_send(Protocol.ModIntelToggle(on)))
            {
                IntelStat("大脑没连上，没改成（清单还留着）");
                return;
            }
            _intelNote = on ? "已开启，等大脑回清单" : "已关闭（名单留着，NPC 不再读到它）";
            RefreshIntel();
        }

        /// <summary>点「导入扩展世界观」不再直接写设定，而是先进勾选态：
        /// 默认一个都不选，玩家勾完再确认——导入是往长期设定里追加东西，不该一次点击就落笔。</summary>
        private void BeginImport()
        {
            if (_intelImporting) return;
            if (_intelRows.Count == 0) { IntelStat("清单是空的，先点「重新扫描」"); return; }
            _intelPicking = true;
            _intelPicked.Clear();     // 默认全不选（用户点名的口径）
            _intelNote = "勾选要写进设定的模组，再点「确认导入」。一个都没勾不会动你的设定。";
            RefreshIntel();
        }

        private void CancelPick()
        {
            _intelPicking = false;
            _intelPicked.Clear();
            RefreshIntel();
        }

        private void TogglePick(string name)
        {
            if (!_intelPicked.Add(name)) _intelPicked.Remove(name);
            RefreshIntel();
        }

        /// <summary>「全选」把整份清单都打上√（含其它页）；「多选」清空回到逐个挑。</summary>
        private void PickMany(bool all)
        {
            _intelPicked.Clear();
            if (all)
            {
                foreach (ModIntelRow r in _intelRows) _intelPicked.Add(r.Name);
            }
            RefreshIntel();
        }

        private void ConfirmImport()
        {
            if (_intelImporting) return;          // 生成中不重复发：追加两次就是两段
            if (_intelPicked.Count == 0)
            {
                _intelNote = "一个都没勾。勾几个，或点「全选」。";
                RefreshIntel();
                return;
            }
            if (_send == null) { IntelStat("界面没接上大脑的发送通道"); return; }
            var names = new List<string>(_intelPicked);
            if (!_send(Protocol.ModIntelImport(names)))
            {
                IntelStat("大脑没连上，没发出去（勾选还留着）");
                return;
            }
            // 模型回话通常几十秒。先把按钮按下去并说一句"在写"，
            // 否则玩家以为没点上，会连点三次、往设定里追加三段。
            _intelPicking = false;
            _intelImporting = true;
            _intelNote = "在让 AI 改写这 " + names.Count + " 个了，写完会回你一句…";
            RefreshIntel();
        }

        private void BeginScan()
        {
            if (_intelScanning) return;
            if (_send == null) { IntelStat("界面没接上大脑的发送通道"); return; }
            ModIntelProbe.Begin(_log);
            _intelScanning = true;
            RefreshIntel();
        }

        /// <summary>每帧泵一段。四段跑完把结果送给大脑，等它回一帧新清单。</summary>
        private void IntelTick()
        {
            if (!_intelScanning) return;
            if (_intel == null) { ModIntelProbe.Cancel(); _intelScanning = false; return; }
            if (ModIntelProbe.Step()) { RefreshIntel(); return; }
            _intelScanning = false;
            List<Dictionary<string, string>> items = ModIntelProbe.Take();
            _log("[intel] 送出 " + items.Count + " 条");
            if (!_send(Protocol.ModIntelSave(items)))
            {
                _intelNote = "大脑没连上，扫到的 " + items.Count + " 条没送出去";
                RefreshIntel();
                return;
            }
            _intelNote = "扫到 " + items.Count + " 条，已送大脑";
            RefreshIntel();
        }

        private void AskIntelList()
        {
            if (_send == null) { IntelStat("界面没接上大脑的发送通道"); return; }
            if (!_send(Protocol.ModIntelList())) IntelStat("大脑没连上，清单没要到");
        }

        private void PickIntel(string name)
        {
            _intelSel = name;
            RefreshIntel();
        }

        private void MoveIntelPage(int d)
        {
            int pages = Mathf.Max(1, (_intelRows.Count + IntelPerPage - 1) / IntelPerPage);
            int n = Mathf.Clamp(_intelPage + d, 0, pages - 1);
            if (n == _intelPage) return;
            _intelPage = n;
            RefreshIntel();
        }

        private void SetIntelLevel(string name, string level)
        {
            if (!_send(Protocol.ModIntelLevel(name, level)))
            {
                IntelStat("大脑没连上，等级没改成");
                return;
            }
            IntelStat("已把「" + Cut(name, 16) + "」设为" + LevelLabel(level) + "，等大脑回清单");
        }

        private void IntelStat(string s)
        {
            if (_intelStat != null) _intelStat.text = s ?? "";
        }

        // ---- 大脑下发 ----

        /// <summary>吃一帧 `mod_intel`。列表、开关、是否扫过、回执句全在里面，界面不自己记。</summary>
        public void TakeModIntel(Frame f)
        {
            object raw;
            _intelImporting = false;      // 回帧到了（无论成没成）就不该还卡在"生成中"
            _intelPicking = false;      // 确认过了就退出勾选态，别让玩家以为还没提交
            _intelPicked.Clear();
            _intelEnabled = Json.Flag(f.Data, "enabled", false);
            _intelScanned = Json.Flag(f.Data, "scanned", false);
            _intelNote = f.Str("note");
            _intelRows.Clear();
            if (f.Data != null && f.Data.TryGetValue("mods", out raw))
            {
                var list = raw as System.Collections.IList;
                if (list != null)
                {
                    foreach (object o in list)
                    {
                        var d = o as Dictionary<string, object>;
                        if (d == null) continue;
                        _intelRows.Add(new ModIntelRow
                        {
                            Name = Json.Str(d, "name", ""),
                            Desc = Json.Str(d, "desc", ""),
                            Level = Json.Str(d, "visibility", "rumor"),
                        });
                    }
                }
            }
            if (_intel != null) RefreshIntel();
        }

        // ---- 小工具 ----

        private ModIntelRow Find(string name)
        {
            foreach (ModIntelRow r in _intelRows) if (r.Name == name) return r;
            return null;
        }

        private static string LevelLabel(string lv)
        {
            if (lv == "public") return "共识";
            if (lv == "hidden") return "保密";
            return "传闻";
        }

        /// <summary>三档必须一眼分得开：共识=主题强调色、传闻=中性灰蓝、保密=压到比卡片底还深。
        /// 文字色一律由底色推（`InkOn`），否则换到夜读就成了深字压深底。</summary>
        private static Color LevelColor(string lv, Theme t)
        {
            if (lv == "public") return t.Accent;
            if (lv == "hidden") return UiKit.Shade(t.Surface, -0.42f);
            return t.Tool;
        }

        private static string Cut(string s, int n)
        {
            s = s ?? "";
            return s.Length <= n ? s : s.Substring(0, n) + "…";
        }

        /// <summary>一条进度：底槽 + 已完成的分段。不靠 Image.fillAmount，
        /// 因为这里没有精灵，fillAmount 对空精灵无效（旧项目那条"进度条不动"的成因）。</summary>
        private void Bar(RectTransform owner, float x, float y, float w, int done, int total, string text)
        {
            var t = ThemeOf();
            var track = UiKit.MakeImage("Track", owner, UiKit.Shade(t.Surface, -0.16f), false);
            UiKit.BoxAt(track, x, y, w, 10f);
            float fill = total <= 0 ? 0f : Mathf.Clamp01((float)done / total);
            var knob = UiKit.MakeImage("Fill", track, t.Accent, false);
            knob.anchorMin = new Vector2(0f, 0f);
            knob.anchorMax = new Vector2(0f, 1f);
            knob.pivot = new Vector2(0f, 0.5f);
            knob.offsetMin = new Vector2(0f, 0f);
            knob.offsetMax = new Vector2(w * fill, 0f);
            var lb = UiKit.MakeText("BarText", owner, text, 12f, t.InkDim,
                                    TextAnchor.MiddleLeft, _font, false);
            UiKit.BoxAt(lb.GetComponent<RectTransform>(), x, y + 14f, w, 18f);
        }
    }
}
