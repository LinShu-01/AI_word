// UGUI 面板：微信桌面味的双栏 —— 左会话列表（带未读角标），右消息流 + 功能盒 + 输入框。
//
// 铁律没变：**只画 Block，不解释消息类型**。"这条是图片还是礼物卡片"是大脑的判断，
// 通过 ui_render 帧送过来，所以以后加一种消息不用改这个文件、不用重新发包。
//
// 为什么从 IMGUI 换到 UGUI（12-12 实机）：这个发行包把 IMGUIModule 的方法裁了，
// OnGUI 里任何一次 GUI.* 调用都抛 `Method unstripping failed`，一帧都画不出来；
// 而且 IMGUI 只能吃 Font，系统字体那条也被裁 → 中文本来就无从显示。
// UGUI 用游戏自己的 Font，且游戏本身就是 UGUI，这条链是活的。
using System;
using System.Collections.Generic;
using UnityEngine;
using UnityEngine.EventSystems;
using UnityEngine.UI;
using AIWord.GameAdapter;

namespace AIWord
{
    public sealed class Painter
    {
        // ---- 设计尺寸（CanvasScaler 按 1600x900 缩放，下面的数都是这套坐标里的像素）----
        private const float PanelW = 1040f, PanelH = 660f;
        // 微信式三栏：RailW 是最左竖排分类导航宽；人物列表 SideW 收窄让位，聊天区起点右移。
        private const float SideW = 210f, RailW = 88f, RailGap = 6f;
        private const float TitleH = 56f, ToolH = 44f, InputH = 46f, Gap = 14f;
        private const float RowH = 24f, BubblePad = 12f, BubbleMaxW = 560f, SideRowH = 58f;
        // 礼物卡片的物品图标行：单个方块边长 / 一行最多几个（超出不画，避免溢出气泡）。
        private const float GiftIconH = 40f;
        private const int GiftIconMax = 6;
        private const float MenuClearH = 44f;   // 「☰」浮层在会话列底部占掉的高度（滚动内容垫这么多）
        private const int SideRows = 60, ToolBtns = 8;
        private const float NpcScanSeconds = 15f;

        // 颜色从 Theme 读，不再是写死的常量：设置页换色 = 换一份 Theme + 整块重造。
        // 保留原来那批名字（而不是把 12 处调用点都改掉）是因为它们已经是这套界面的通用语。
        private Theme _theme;
        private Color BgPanel { get { return _theme.Panel; } }
        private Color BgSide { get { return _theme.Side; } }
        private Color BgRow { get { return _theme.Row; } }
        private Color BgMine { get { return _theme.Mine; } }
        private Color BgTheirs { get { return _theme.Theirs; } }
        // 界面底 / 强调色：和气泡色分家。BgTheirs、BgMine 现在**只**该出现在消息气泡上，
        // 拿它们当面板底或主按钮，等于让玩家挑气泡色时顺手把整个界面刷掉色。
        private Color BgSurface { get { return _theme.Surface; } }
        private Color BgAccent { get { return _theme.Accent; } }
        private Color BgTool { get { return _theme.Tool; } }
        private Color InkSystem { get { return _theme.InkDim; } }
        private Color InkDark { get { return _theme.Ink; } }
        private Color Badge { get { return _theme.Badge; } }
        // 12-16 撤销配色自适应：用户在真机看了反馈"颜色和聊天框不搭/不要自适应"，改为四款固定贴图自选（见 OrbSkin）。
        // 这一组固定色只做**兜底底层**——贴图那一层 RawImage 正常盖住整个球；只有贴图没投/读盘失败时
        // 才露出这颗纯色球，所以永远保住"看得见的球"，不会退回"什么都没有"。
        // 固定青玉色系与主题无关：它不该再随气泡/面板换色而变（用户明确要求）。
        private static readonly Color BallBody = new Color(0.42f, 0.58f, 0.52f, 1f);   // 润青玉兜底
        private static readonly Color BallRim = new Color(0.06f, 0.11f, 0.09f, 1f);    // 深墨描边兜底
        private static readonly Color BallInner = new Color(0.84f, 0.89f, 0.85f, 1f);  // 浅玉内环兜底
        private static readonly Color BallGlyph = new Color(0.10f, 0.17f, 0.14f, 1f);  // 深墨字兜底
        private MenuPanel _menu;
        private CategoryFilter _cats;   // 通讯录分类筛选 + 导入游戏关系（linshu-fix 移植）

        private readonly BrainLink _link;
        private readonly Config _cfg;
        private readonly Action<string> _log;
        private Font _font;

        private readonly Dictionary<string, List<Block>> _streams = new Dictionary<string, List<Block>>();
        private readonly Dictionary<string, string> _previews = new Dictionary<string, string>();
        private readonly Dictionary<string, int> _unread = new Dictionary<string, int>();
        private readonly Dictionary<string, string> _names = new Dictionary<string, string>();
        private readonly Dictionary<string, string> _relations = new Dictionary<string, string>();
        private readonly HashSet<string> _dead = new HashSet<string>();   // 已故者：灰头像 + 单向留言
        private readonly List<string> _order = new List<string>();
        private readonly List<string> _actionKeys = new List<string>();
        private readonly List<string> _actionLabels = new List<string>();

        // 建好不收 = 玩家一进游戏就看见一块不属于游戏的板子。开面板是 F7 的事，
        // 而且要先进存档（通讯录、会话都要 g.world 在）。
        private bool _open;
        // 12-14 22:3x 定稿"缩成小球"：行动占用时面板不再缩到左上小窗，而是朝玉佩球位缩成球；
        // 结束从球长回原位。玩家收起面板也走同一条路径——一个视觉终点，不再有两套互斥形态。
        // 历史翻车（半透明糊、交互开关切来切去光标闪）的根因都是面板和游戏窗抢中央那块，
        // 正解是空间错开：收起时整块面板藏到球后面，球留在屏幕边缘。
        private bool _inCompact;       // 逻辑目标：true=第三层占用中，输入让位给游戏
        // 等比缩放而不是改 sizeDelta：子控件按 PanelW/PanelH 固定坐标建，压尺寸会溢出压住游戏窗；
        // 整块 localScale 带走，根除重叠。smoothstep + 0.45s：20fps 下每帧进度 <0.2，不折叠成瞬移。
        private const float CompactAnimSeconds = 0.45f;
        // 呼出/收起同样 smoothstep + 0.36s；入场终点就是球的位置与大小，不做抽象的 0.82× 下滑。
        private const float OpenAnimSeconds = 0.36f;
        private float _compactVisual;  // 行动收起进度：0=不影响，1=强制缩成球
        /// <summary>动作结束后“保持小球、等玩家自己点开”（2026-12-16 用户拍板）。
        /// 它只管**外观**：输入门控仍随 _inCompact 释放，玩家按键不受影响；
        /// 与 _inCompact 分开是因为“缩着”和“让位”不是一回事，混在一起会把取键也留住。</summary>
        private bool _stayCompact;
        private float _openVisual = 0f; // 玩家意愿：0=收起（球显），1=展开（全尺寸）；Toggle 翻目标，Tick 推进
        private Vector2 _normalSize, _normalPos;
        private Vector2 _normalAnchorMin, _normalAnchorMax, _normalPivot;
        private Vector3 _normalScale;
        // 19:09 回归：全新面板从未压缩过时，上面这些“原始几何”全是默认值 0。
        // 静止态每帧写回会把 localScale 写成 Vector3.zero，面板直接缩没（玩家以为 F7 坏了）。
        private bool _geometryKnown;

        // 22:3x 水墨玉佩悬浮球：球是面板收起态的唯一终点——玩家 F7 / 点球收起、行动占用都缩到它。
        // 球与面板互斥显隐由 _openVisual 与 _compactVisual 合成的折叠度驱动（见 ApplyVisual）。
        // 12-15 出屏返修：球位/边界一律用固定设计坐标，绝不读运行时 canvas.rect——
        // 建球那一帧 CanvasScaler 可能还没把 rect 从屏幕像素(2560×1440)缩到参考分辨率(1600×900)，
        // 上局读到 1600 球位对(740)、这局读到 2560 球位 1220 整颗出屏。对齐 Unity 社区共识：
        // 锚在中心 + 边界用 referenceResolution/2 钳制（见 journal 二次定位）。
        private const float DesignW = 1600f, DesignH = 900f;  // 必须与 CanvasScaler.referenceResolution 一致
        // 立绘离屏渲染槽距画布右缘的距离：只用来藏槽位，任何面板动画都动不到它。
        private const float AvatarRenderOffscreen = 400f;
        private const float BallSize = 42f;      // 球直径（设计坐标）；12-15 真机定稿=原展开态 0.55×84≈46 的观感
        private const float BallEdgePad = 18f;   // 吸附到屏幕边缘的留白
        // 12-16：只有松手时球心已经贴到这个带内才吸附归位，别处松手就停在原地（想停哪停哪）。
        // 旧版中线一分整屏都是吸附区，玩家没法把球留在画面中间。
        private const float SnapEdgeZone = 120f; // 距贴边位 ≤120 设计坐标（≈屏幕宽 7.5%）才算贴边
        private GameObject _ballRoot;
        private RectTransform _ballRect;
        private RectTransform _ballBadge;        // 未读红点
        private Vector2 _ballPos;                // 球当前停靠位置（画布中心坐标）
        private bool _ballPosKnown;
        private bool _ballDragging;
        private Vector2 _ballDragOffset;         // 按下时鼠标与球心的差，拖动保持相对位置
        private float _ballPulse;                // 呼吸光晕相位

        // 12-14 17:3x 曾试"半透明常驻 + 输入让位"，真机 17:30 用户否定：
        // 聊天框糊在论道立绘上根本看不清，而且论道结束照样恢复，半透明毫无意义。
        // 之前 IsBusy 门控导致"想开打不开"已单独修（见 Toggle：不再硬挡）。
        private string _active;      // null = 还没选中对话对象；空串是「系统」这条流
        private string _input = "";
        // 「看得见点不着」真机证过一次，而这一版的现场更糟：点聊天框根本没进打字态。
        // 游戏里同时挂着别家 MOD 的界面和射线器，谁在抢 EventSystem 的选中都可能，
        // 而 InputField 一没选中就打不进字。所以不赌 uGUI 的点击分发：我们自己按屏幕坐标
        // 判"玩家点的是聊天框"，然后把焦点按上去。抢不到也不停手，只降频（见 TryHoldFocus）。
        private bool _wantType;
        private int _focusTry;
        private int _focusProbe = 3;
        private string _npcNote = "还没进到存档里，通讯录要进存档之后才有";
        private float _nextNpcScan;
        private bool _worldWasMissing = true;

        // 12-16：悬浮球只在"进存档后"显示——主界面/读档界面没有球。
        // 复用 NpcProbe.PlayerUnit()（同 ScanNow 口径：null=世界没加载），节流探测，
        // 只在状态翻转时切 SetActive，避免每帧刷显隐。
        private bool _worldReady;
        private float _nextWorldProbe;
        private const float WorldProbeSeconds = 1f;

        private GameObject _root;
        private Canvas _canvas;
        private RectTransform _panel;
        private RectTransform _sideContent;
        private RectTransform _streamContent;
        private RectTransform _toolContent;
        private ScrollRect _streamScroll;
        private Text _status;
        private Text _hint;
        private InputField _field;
        private ModelPicker _picker;
        // 赠送：选物面板 + 附件条。它们是面板里的子物体，Restyle 时随画布一起重建。
        private GiftPickerPanel _giftPicker;
        private GiftAttachPreview _giftAttach;
        private float _nextGiftTick;
        // 话语追认：每个会话最近一张被退回的卡（gid → 明细/发送日）。下一句普通文本带上它，
        // 让大脑问一句"要不要改口收下"。撤回/过期/已收下时立即清掉，换会话各记各的。
        private sealed class ReturnedGift
        {
            internal string Gid = "";
            internal int SentDay;
            internal List<Dictionary<string, object>> Gifts = new List<Dictionary<string, object>>();
        }
        private readonly Dictionary<string, ReturnedGift> _returnedGifts =
            new Dictionary<string, ReturnedGift>();
        private bool _built;
        private bool _dirty = true;
        // 12-19 用户："翻消息有时候会卡" —— 流正在滚的时候，后台的整屏重建先让路（见 Tick）。
        private float _scrollSeenPos = -1f;   // 上一帧流的滚动位置（判"正在滚"）
        private float _scrollMovedAt = -1f;   // 上次看到滚动变化的时间（unscaledTime）
        private int _fontTries;
        private bool _geomLogged;
        private bool _enterWorks = true;
        private string _lastStatus = "";
        private bool _typing;

        // ---- 流式回话 ----
        // 叫 _npcThinking 不叫 typing：`_typing` 已经是"玩家在输入框里打字"，两者混过一次就再也分不清。
        private bool _npcThinking;
        private float _thinkingUntil;              // 断线不该留下一行永远不散的「正在输入」
        private Block _streamBlock;                // 挂在 _streams 里的那个半成品气泡（整屏重建也从它读）
        private string _streamId = "";             // 大脑的回合号：认它才知道增量接进哪一句、正式帧换掉哪一个
        private string _streamNpc = "";
        // 换人时必须贴底一次（看新会话要从最新那条看起），之后由"玩家是不是停在底部"接管。
        private bool _stickBottom = true;
        private int _streamSeq;                    // 收到的最后一段序号
        private int _streamDrops;                  // 乱序/丢了几段（收尾打一行日志，不静默）
        private bool _streamDirty;                 // 有字进来但还没重画那个气泡
        private float _nextStreamFlush;
        private RectTransform _streamBox;          // 快路径只动这一个气泡，不整屏重建
        private float _streamBoxY;
        private float _streamAvail;
        private bool _streamMine;
        private const float ThinkingSeconds = 45f;
        private const float StreamFlushSeconds = 0.08f;   // 一个 token 一帧会把 UGUI 打进布局地狱
        private bool _typingWas;

        // ---- 记忆条 + 历史回放（journal 2026-12-13）----
        private int _usagePct = -1;          // 当前会话的上下文占用；-1 = 这一位还没聊过
        private bool _usagePending;          // 大脑正在整理记忆（条变"记忆整理中…"并禁点）
        private Button _usageBtn;
        private Text _usageText;
        private RectTransform _usageFill;
        private List<RectTransform> _usageHatch;
        private readonly Dictionary<string, long> _histOldest = new Dictionary<string, long>();
        private readonly Dictionary<string, bool> _histMore = new Dictionary<string, bool>();
        private const int HistoryPage = 100;

        // ---- 头像（journal 2026-12-13-头像抓取与微信布局）----
        private RawImage _avatarSlot;              // 常驻离屏渲染槽：所有人渲进这一张，串行抓快照
        private readonly List<string> _avQueue = new List<string>();
        private string _avInflight = "";           // 正在渲/待抓的那位
        private float _avDue;                      // 到点抓快照（渲染是 async）
        private int _avTries;
        private float _nextActiveRefresh;
        private GameObject _big;                   // 大立绘浮层（null = 没开）
        private bool _bigNative;                   // 大立绘走的是游戏原生窗（关闭走 CloseUI）
        private const int AvatarQueueCap = 32;
        private const float ActiveRefreshSeconds = 60f;


        public Painter(BrainLink link, Config cfg, Action<string> log, Font font)
        {
            _link = link;
            _cfg = cfg;
            _log = log;
            _font = font;
            _theme = Theme.FromConfig(cfg);
            _menu = new MenuPanel(cfg, log, Restyle, ApplyHotkey, link.Send, () => _active ?? "");
            // 名录变了要重画左栏（Keep 判据可能变了）；Painter 的 dirty 标记正合用。
            _cats = new CategoryFilter(link.Send, log, delegate { _dirty = true; }, ScanNow);
            _cats.BindNames(_names);   // 「＋拉人」浮层要叫名字（unitID 玩家不认识）
            // 原生赠礼旁路只发帧，不持游戏对象。link.Send 返回 bool，Action<string> 要丢掉返回值；
            // 调用仍在主线程，旁路不改游戏动作。
            AIWord.GameAdapter.NativeGiftWatcher.SetSender(delegate(string frame) { link.Send(frame); });
        }

        public bool IsOpen { get { return _open; } }
        /// <summary>此刻玩家是不是正在往我们的某个输入框里打字（每帧 Tick 刷一次，别在别处现算）。</summary>
        public bool IsTyping { get { return _typing; } }
        /// <summary>玩家是否表达了打字意图（点过输入框即武装）。焦点守卫的判据。</summary>
        public bool WantsType { get { return _wantType; } }
        /// <summary>聊天输入框的 GameObject（null = 还没建）。</summary>
        public GameObject TypingFieldGo { get { return _field != null ? _field.gameObject : null; } }
        /// <summary>该对象是否挂在我们面板的 canvas 下：面板内部的选中变化放行，外面的弹回。</summary>
        public bool IsOurUi(GameObject go)
        {
            if (go == null || _root == null) return false;
            try
            {
                var canvas = _root.transform.parent;
                return canvas != null && go.transform.IsChildOf(canvas);
            }
            catch (Exception) { return false; }
        }
        public string ActiveNpc { get { return _active ?? ""; } }

        /// <summary>这一帧的滚轮该不该只归面板：面板开着 + 指针在面板上 + 这一帧确实滚了。
        /// 三个条件缺一不可 —— 只在"滚的那一帧"让游戏跳过收轮更新，平时照常跑，
        /// 免得把游戏的相机更新长期挂住（那是玩家动不了的事故，不是隔离）。
        /// 注意这跟 EventSystem.IsPointerOverGameObject 不是一回事：那个连游戏自己的 UI 也算 True。</summary>
        public bool WheelIsOurs()
        {
            if (!PointerOnPanel()) return false;
            float d = 0f;
            // 读 mouseScrollDelta 而不是 GetAxis：GetAxis/GetAxisRaw 现在被我们自己的轴拦截补了，
            // 再拿它判"这帧滚没滚"会读到被抹成 0 的值 —— 等于自己把自己的开关关掉。
            try { d = Input.mouseScrollDelta.y; } catch (Exception) { return false; }
            return Mathf.Abs(d) >= 0.01f;
        }

        /// <summary>当前画布的命中/换算相机：Overlay 下 worldCamera 是 null，ScreenSpaceCamera 下是游戏 UI 相机。
        /// 12-18 降层后所有 RectTransformUtility 的相机参数都走这里，别再写死 null。</summary>
        private Camera UiCamera()
        {
            return _canvas == null ? null : _canvas.worldCamera;
        }

        /// <summary>指针是否在开着的面板矩形里，**不看滚轮**。
        /// 轴拦截的判据必须和"滚轮值"无关：它自己就站在读滚轮的那条路上。</summary>
        public bool PointerOnPanel()
        {
            if (!_open || _panel == null) return false;
            try
            {
                return RectTransformUtility.RectangleContainsScreenPoint(_panel, Input.mousePosition, UiCamera());
            }
            catch (Exception) { return true; }   // 判据本身炸了：宁可当"归面板"，面板开着时误伤一帧相机不动
        }

        /// <summary>面板层级（Overlay 兜底用，恒定盖住相机 UI）。探不到正交 UI 相机时用这个。</summary>
        private const int NormalSortOrder = 900;

        /// <summary>12-19 两全方案：降到游戏相机层的低 order，让游戏详情浮层能盖住聊天面板。
        /// 降层后按钮点不到的老问题改由 ClickPriority 补丁解（重排射线命中，不碰渲染层），
        /// 不再像 12-18 23:1x 那样二选一。只在探到正交 UI 相机时才生效；探不到维持 Overlay 防坐标崩。</summary>
        private const int GameUiSortOrder = 1;

        /// <summary>记下面板建好时的原始几何，供压缩后原样还原（Restyle 重建也会重记）。</summary>
        private void RememberNormalGeometry()
        {
            if (_panel == null) return;
            _normalSize = _panel.sizeDelta;
            _normalPos = _panel.anchoredPosition;
            _normalAnchorMin = _panel.anchorMin;
            _normalAnchorMax = _panel.anchorMax;
            _normalPivot = _panel.pivot;
            _normalScale = _panel.localScale;
            _geometryKnown = true;
        }

        /// <summary>论道等第三层占用：面板不隐藏，只等比缩到左上角，把中间让给游戏窗。
        /// 只改 RectTransform 的 localScale/anchoredPosition —— **绝不碰 CanvasGroup.alpha /
        /// interactable / blocksRaycasts**，更不切锚点与 pivot：历史翻车（打不了字、光标闪、
        /// 子控件溢出重叠）都栽在这些快捷开关上。缩放由 AnimateVisual 每帧推进，不在此处瞬移。</summary>
        private void EnterCompact(string label)
        {
            if (_root == null || _panel == null) return;
            bool wasCompact = _inCompact;
            // 22:3x：球态下论道不再强行展开——球本来就是收起终点，直接缩到球即可。
            // 正常几何只在 Build/Restyle 时记，压缩/球态绝不会污染它（ApplyVisual 只写 localScale/anchoredPosition）。
            // 只有从全尺寸起步才记“原始几何”；还原动画中途被再次占用时，原几何还在，别覆盖成中间态。
            if (!wasCompact && _compactVisual <= 0f && _openVisual >= 1f) RememberNormalGeometry();
            _inCompact = true;
            _root.SetActive(true);                 // 面板藏到球后面，不销毁、不隐藏根节点
            Blur();
            _wantType = false;
            _focusTry = 0;
            _dirty = true;                          // 缩成球前重排一次，保证消息不越框
            _log("[ui] 第三层「" + label + "」占用：聊天以 " + CompactAnimSeconds.ToString("0.00")
                 + "s smoothstep 朝玉佩球缩成小球（输入让位）");
        }

        /// <summary>第三层结束：翻目标位，实际放大由 Tick 里的 AnimateVisual 缓动完成。
        /// 不自动抢焦点（同 F7 打开的教训：会和游戏 G:btnOK 互抢光标）。</summary>
        private void ExitCompact(string why)
        {
            // 还原动画途中再按 F7 也要能强制回到全尺寸，不能因为目标位已是 0 就早退。
            if (!_inCompact && _compactVisual <= 0f) return;
            bool byPlayer = why != null && (why.Contains("手动还原") || why.Contains("F7"));
            _inCompact = false;
            // 用户 2026-12-16 拍板：动作结束后**不自动长回**，保持小球，等他自己点。
            // 只有他按 F7 / 点球（byPlayer）才真的展开；程序自己收尾只把“让位”撤掉。
            if (!byPlayer)
            {
                _stayCompact = true;
                _wantType = false;
                _focusTry = 0;
                _log("[ui] 第三层结束（" + why + "）：聊天保持小球，按 F7 或点球再展开");
                return;
            }
            _stayCompact = false;
            _open = true;                  // 玩家主动展开：连“面板开着”一起翻回来，否则会展开成看不见
            DramaCloseWatcher.Release();   // 面板回到全尺寸了，这轮的 CloseUIEnd 观察到此为止
            if (_panel != null)
            {
                // 这几个值本来就没动过；写回去是保险，防以后别处改了锚点把动画起点带歪。
                _panel.anchorMin = _normalAnchorMin;
                _panel.anchorMax = _normalAnchorMax;
                _panel.pivot = _normalPivot;
                _panel.sizeDelta = _normalSize;
            }
            if (_root != null) _root.SetActive(_open);
            _wantType = false;
            _focusTry = 0;
            _dirty = true;
            _log("[ui] 第三层结束（" + why + "）：聊天开始以 " + CompactAnimSeconds.ToString("0.00")
                 + "s smoothstep 还原全尺寸，可点输入框接着聊");
        }

        /// <summary>smoothstep（t²(3-2t)）：两头缓、中段导数只有 1.5（cubic ease-in-out 中段约 2）。
        /// 22:0x 真机逐帧证明 cubic 中段两帧冲 22%→80%，掉帧时折叠成瞬移；smoothstep 中段更平，
        /// 配 0.45s 时长，20fps 下每帧进度 <0.2，肉眼能看到连续过渡。</summary>
        private static float EaseInOut(float t)
        {
            t = Mathf.Clamp01(t);
            return t * t * (3f - 2f * t);
        }

        /// <summary>当前折叠度：0=全尺寸展开，1=完全收成球（与 ApplyVisual 同一个式子）。
        /// 门控只认这把尺子，不再拿 _open / _inCompact 这些逻辑位去拼：12-16 起动作结束
        /// "保持小球"时 _inCompact 撤了、_open 却还是 true，于是 `_open && !_inCompact`
        /// 一直挂着门控（真机 22:12:27「保持小球」紧接「取键静音已挂 3 条」）。</summary>
        private float FoldNow()
        {
            return EaseInOut(Mathf.Max(_compactVisual, 1f - _openVisual));
        }

        /// <summary>把视觉插值写回面板：一个"折叠度"统一驱动——玩家收起 或 行动占用，
        /// 都让面板朝球位缩成球；展开则从球就地长回全尺寸。缩放整块等比 + 中心点插值，
        /// 子控件留在原坐标系随父级走，不重排、不重叠；不碰锚点/pivot/alpha/交互开关。</summary>
        private void ApplyVisual()
        {
            // fold=0 全尺寸面板 / fold=1 缩成小球。两个目标取较大者：
            // 行动占用(compact) 与 玩家收起(open=0) 任一成立都该缩成球，谁也不覆盖谁。
            float fold = EaseInOut(Mathf.Max(_compactVisual, 1f - _openVisual));
            // 折到球位就把面板藏了：玉球贴图是半透明的圆，缩成 42px 的“迷你聊天框”
            // 会从球里透出来（12-18 22:xx 用户截图红圈：悬浮球里明显藏着聊天框）。
            // 只在**完全折起**时藏；展开/还原第一帧 fold 就 <0.999 → 当场恢复，观感不变。
            if (_root != null)
            {
                bool wantShow = fold < 0.999f;
                if (_root.activeSelf != wantShow) _root.SetActive(wantShow);
            }
            if (_ballRoot != null && _ballPosKnown)
            {
                // 球对象常驻，但视觉随 fold 在"正常大小↔完全消失"之间走：
                // 12-15 真机定稿——呼出面板时球要缩到**看不见**（scale=0），不是大圆缩成小圆；
                // 收起/行动占用时回到正常大小。用 localScale 而非 SetActive，避免显隐切换闪烁。
                float bscale = fold;
                float pulse = 1f + 0.03f * Mathf.Sin(_ballPulse);
                _ballRect.localScale = new Vector3(bscale * pulse, bscale * pulse, 1f);
                _ballRect.anchoredPosition = _ballPos;
            }
            // 没记过原始几何就别动面板：默认值 0 会把全新面板缩成看不见（19:09 真机回归）。
            if (_panel == null || !_geometryKnown) return;
            // 面板缩到球大小（相对面板 = BallSize/PanelW），中心插值到球位，藏到球后。
            float scale = Mathf.Lerp(1f, BallSize / PanelW, fold);
            Vector3 to = new Vector3(_normalScale.x * scale, _normalScale.y * scale, 1f);
            _panel.localScale = to;
            _panel.anchoredPosition = Vector2.Lerp(_normalPos, _ballPos, fold);
        }

        /// <summary>每帧推进压缩/还原 + 呼出/收起动画。Time.unscaledDeltaTime：游戏暂停时 UI 仍要顺滑收放。</summary>
        private void AnimateVisual()
        {
            if (_panel == null) return;
            if (_ballRoot != null && _ballRoot.activeSelf)
                _ballPulse += Time.unscaledDeltaTime * 2.4f;   // 球呼吸光晕相位
            float ct = (_inCompact || _stayCompact) ? 1f : 0f;
            float ot = _open ? 1f : 0f;
            bool moved = false;
            if (_compactVisual != ct)
            {
                _compactVisual = Mathf.MoveTowards(_compactVisual, ct, Time.unscaledDeltaTime / CompactAnimSeconds);
                moved = true;
                if (_compactVisual == ct)
                    _log("[ui] 聊天窗" + (_inCompact ? "已朝玉佩球缩成小球" : "已从玉佩球长回全尺寸") + "（缓动结束）");
            }
            if (_openVisual != ot)
            {
                _openVisual = Mathf.MoveTowards(_openVisual, ot, Time.unscaledDeltaTime / OpenAnimSeconds);
                moved = true;
                if (_openVisual == ot)
                    _log("[ui] 面板" + (_open ? "弹出" : "收拢") + "动画结束");
            }
            if (moved) ApplyVisual();
            // 静止态也重算一次，分辨率变了球锚点才跟得上；但只在原几何有效时做。
            else if (_geometryKnown) ApplyVisual();
            // 收起动画播到终点才真正隐藏根节点（0.2s 收拢可见；此前门控 _open 已放开，不影响按键）。
            if (!_open && _openVisual <= 0f && _root != null && _root.activeSelf)
                _root.SetActive(false);
        }

        public void Toggle()
        {
            _stayCompact = false;   // 玩家手动操作永远以“展开”为准
            // 压缩常驻期间（论道还开着），F7 = 手动还原全尺寸的逃生口（万一结束钩子丢了）。
            // 面板本来就 active，不隐藏，所以这里不是"重新唤出"，只是把小窗放大。
            // 游戏面板还开着时不抢焦点（避免和 G:btnOK 互抢），只还原外观。
            if (_inCompact || _compactVisual > 0f)
            {
                ExitCompact("玩家 F7 手动还原");
                return;
            }
            _open = !_open;
            if (!_open) { _menu.CloseSettings(); _menu.ClosePrompts(); _menu.CloseMenu(); }
            if (_open && _field != null && _field.text.Length == 0 && _input.Length > 0)
                _field.text = _input;   // 上次收起时留的草稿放回去
            if (_open)
            {
                // 没挑过人就先选最近一位（否则第一句撞上"先点左边一位对话对象"）。
                // 但**不自动抢输入框焦点**：面板开着时游戏自己的按钮（真机日志里的 G:btnOK）
                // 会一直把选中抢回去，自动抢 = 和游戏互抢焦点，表现为「进入打字/退出打字」
                // 每帧抖、鼠标光标闪。玩家点一下输入框才开始抢（见 TryHoldFocus 的点击判定）。
                if (_active == null && _order.Count > 0) OpenChat(_order[0]);
                _wantType = false;
                _focusTry = 0;
            }
            // 21:4x：展开立刻可见（动画从当前 _openVisual 推进到 1）；收起**不立刻**隐藏——
            // 先播 0.2s 收拢动画，T==0 那帧由 AnimateVisual 统一 SetActive(false)。
            // 但焦点/浮层立刻让位（见下），不等动画——门控 _open 已经翻了，不会抢键。
            if (_open && _root != null) _root.SetActive(true);
            if (!_open)
            {
                CloseBig();                              // 原生大立绘不随面板SetActive死，收起时必须一起关
                if (_picker != null) _picker.CloseAll();   // 收起时别把浮层留在原地
                Blur();                                    // 焦点留在看不见的框上，键位就说不清归谁了
            }
            _log("[ui] 面板" + (_open ? "打开（0.2s 弹出动画）" : "收起（0.2s 收拢动画）"));
        }

        // ---- 数据进面板 ----
        /// <summary>主线程每帧调用（Update），收帧 + 需要时重排。</summary>
        public void Tick()
        {
            Frame f;
            int guard = 0;
            while (guard++ < 64 && _link.Poll(out f)) Apply(f);

            if (!_built) { TryBuild(); return; }
            _menu.Tick();   // 换键捕获态要每帧问，且它只在设置页开着时才有意义
            _typing = AnyFieldFocused();
            ReportTyping(_typing);
            NativeActionExecutor.Tick(msg => _log(msg));   // 逻辑结束钩子的轮询兜底
            DramaCloseWatcher.Tick();                     // 视觉结束：剧情窗 CloseUIEnd + 两条保底
            // 礼物按游戏日过期：1s 一次足够，空表时 Tick 立刻返回。
            if (UnityEngine.Time.realtimeSinceStartup >= _nextGiftTick)
            {
                _nextGiftTick = UnityEngine.Time.realtimeSinceStartup + 1f;
                GiftCards.Tick(GameDayProbe.Current());
                // 过期/撤回的退回卡不再可追认，从待追认表里清掉（SendInput 也会再核一次墓碑）。
                var stale = new List<string>();
                foreach (var kv in _returnedGifts)
                    if (GiftCards.IsExpired(kv.Value.Gid) || GiftCards.IsRecalled(kv.Value.Gid))
                        stale.Add(kv.Key);
                foreach (string k in stale) _returnedGifts.Remove(k);
            }
            // 19:4x 定稿：逻辑结束**不再**直接还原面板（双修 OnEnd 比对话/动画早 1.8s）。
            // 只有剧情窗真的关完（CompactNeeded=false）且动作登记已清，才把小窗放大。
            // 论道的 DiscoveryEnd 是空壳，但 CloseUIEnd 照样能把它放回来，不必等 90s 保底。
            if (_inCompact && !DramaCloseWatcher.CompactNeeded && !NativeActionExecutor.IsBusy)
                ExitCompact("剧情窗已关闭");
            AnimateVisual();
            // 压缩态把输入让给游戏（键盘/滚轮/焦点/世界掩码全撤）；不是长期跳游戏 Update，
            // 补丁是撤销而非 prefix 跳帧，符合门控纪律。
            // 门控 = 面板真的展开着（fold<1），不是 _open 这个逻辑位：收成球（玩家收起 / 行动占用 /
            // 动作结束"保持小球"）就交还键位。原来判 `_open && !_inCompact`，而 _stayCompact 时
            // _inCompact 撤了、_open 还是 true → 动作结束门控没还（真机 22:12:27 那一对日志）。
            Runtime.UpdateGate(FoldNow() < 1f);
            ProbeGate();
            TryEscapeOut();
            TryHoldFocus();
            TrySendOnEnter();
            TryScanNpcs();
            ProbeWorldReady();   // 球只在进存档后显示（主界面无球）
            ProbeBall();
            SyncBallBadge();
            ProbeClick();
            StreamTick();
            AvatarTick();
            // 12-19 用户："翻消息有时候会卡"。整屏重建 = 清空 + 重造几百个气泡对象；以前只有 14 条时很便宜，
            // 现在历史全画（上百条）后，滚动途中的每一次 _dirty 重建都会卡一下。滚动中先不重建（_dirty 留着），
            // 滚停了 / 根本没在滚 → 立刻重建（上限：需要粘住滚动时那 0.25s 后才补）。
            if (_streamScroll != null)
            {
                float sp = _streamScroll.verticalNormalizedPosition;
                if (_scrollSeenPos >= 0f && Mathf.Abs(sp - _scrollSeenPos) > 0.0005f)
                    _scrollMovedAt = Time.unscaledTime;
                _scrollSeenPos = sp;
            }
            bool scrolling = _scrollMovedAt > 0f && Time.unscaledTime - _scrollMovedAt < 0.25f;
            if (_dirty && _open && !scrolling) { Rebuild(); _dirty = false; }
            RefreshStatus();
        }

        /// <summary>流式的节流和超时都在这儿：收帧只管攒字，什么时候画由这里定。</summary>
        private void StreamTick()
        {
            if (_npcThinking && _thinkingUntil > 0f && Time.unscaledTime > _thinkingUntil)
            {
                // 大脑断了/那一回合整个抛了：那行字不能一直挂着，玩家会以为还在算
                _npcThinking = false;
                _thinkingUntil = 0f;
                _log("[ui] 对面 " + (int)ThinkingSeconds + " 秒没回话，收回「正在输入」（大脑还连着吗）");
                _dirty = true;
                return;
            }
            if (!_streamDirty || _dirty || !_open) return;   // _dirty 时整排在后面跑，这里别白画
            if (Time.unscaledTime < _nextStreamFlush) return;
            _nextStreamFlush = Time.unscaledTime + StreamFlushSeconds;
            GrowStream();
        }

        // "看得见但点不动"靠界面是查不出来的，只能自己把射线打一遍看命中了谁。
        // 只报三次：这是给开发看的，不是给玩家刷日志的。
        private int _clickProbe = 3;

        /// <summary>悬浮球自判鼠标（不依赖 Unity 拖拽事件，IL2CPP 注入新类型风险高）：
        /// 按下命中球→记录偏移；拖动→实时改球位；抬起→若几乎没动当点击（展开面板），
        /// 否则吸附到最近的左/右边缘。球只在收起态显示，展开时这里早退。</summary>
        private void ProbeBall()
        {
            if (_ballRoot == null || !_ballRoot.activeSelf || !_ballPosKnown || _canvas == null) return;
            try
            {
                Vector3 mp = Input.mousePosition;
                if (!_ballDragging)
                {
                    if (!Input.GetMouseButtonDown(0)) return;
                    if (!BallHit(mp))
                    {
                        // 限次诊断：真机"拖不动"要分清是没按下还是没命中。只报前几次，不刷屏。
                        if (_ballDiag < 4)
                        {
                            _ballDiag++;
                            // 12-16：GetWorldCorners 在 IL2CPP 下返回全 0（误导），改打纯数值算出的球心/半径
                            Vector2 bc = BallScreenCenter();
                            float sf = _canvas != null && _canvas.scaleFactor > 0f ? _canvas.scaleFactor : 1f;
                            float br = BallSize * 0.5f * sf + 10f;
                            _log("[ui] 点球未命中 鼠标=(" + (int)mp.x + "," + (int)mp.y
                                 + ") 球心=(" + (int)bc.x + "," + (int)bc.y + ") 半径=" + (int)br
                                 + " 第" + _ballDiag + "次");
                        }
                        return;
                    }
                    _ballDragging = true;
                    Vector2 cursor = ScreenToCanvas(mp);
                    _ballDragOffset = _ballPos - cursor;
                    _ballDragMoved = 0f;
                    _log("[ui] 抓住玉佩球 鼠标=(" + (int)mp.x + "," + (int)mp.y + ")");
                    return;
                }
                // 拖动中：位置每帧即时写回 _ballPos，ApplyVisual 下一帧就用新球位做缩放锚点
                //（面板从球长出来/朝球缩回去，拖到哪锚点就跟到哪）。
                Vector2 cur = ScreenToCanvas(mp);
                Vector2 next = cur + _ballDragOffset;
                _ballDragMoved += Mathf.Abs(next.x - _ballPos.x) + Mathf.Abs(next.y - _ballPos.y);
                _ballPos = ClampBall(next);
                _ballRect.anchoredPosition = _ballPos;
                if (Input.GetMouseButtonUp(0))
                {
                    _ballDragging = false;
                    if (_ballDragMoved < 6f)      // 几乎没动 = 点击 → 展开面板
                    {
                        Toggle();
                        _log("[ui] 点玉佩球 → 展开面板");
                    }
                    else                          // 拖动过 → 只有贴近边缘才吸附，否则停原地
                    {
                        // 12-16 返修：旧版 _ballPos.x>=0 中线一分，整屏都是吸附区，球停不到中间。
                        // 现在只有球心已落进贴边带（距贴边位 ≤ SnapEdgeZone）才归位，其余原地停住。
                        // 吸附边界用固定设计坐标，不读运行时 canvas.rect（12-15 出屏返修的坑）。
                        float rightEdge = DesignW * 0.5f - BallEdgePad - BallSize * 0.5f;
                        float leftEdge = -DesignW * 0.5f + BallEdgePad + BallSize * 0.5f;
                        bool right = Mathf.Abs(_ballPos.x - rightEdge) <= SnapEdgeZone;
                        bool left = Mathf.Abs(_ballPos.x - leftEdge) <= SnapEdgeZone;
                        if (right || left)
                        {
                            _ballPos = new Vector2(right ? rightEdge : leftEdge, ClampBallY(_ballPos.y));
                            _ballRect.anchoredPosition = _ballPos;
                            _log("[ui] 玉佩球贴边吸附" + (right ? "右" : "左") + "缘 位移="
                                 + Mathf.RoundToInt(_ballDragMoved) + " 缩放锚点已跟随");
                        }
                        else
                        {
                            // 停在玩家松手的位置：_ballPos 已是拖动最后一帧的值，无需再写。
                            _log("[ui] 玉佩球停在原地 位移=" + Mathf.RoundToInt(_ballDragMoved)
                                 + " 画布坐标=" + Mathf.RoundToInt(_ballPos.x) + ","
                                 + Mathf.RoundToInt(_ballPos.y) + "（未进贴边带）");
                        }
                    }
                }
            }
            catch (Exception e) { _ballDragging = false; _log("[ui] 悬浮球拖动异常：" + e.Message); }
        }

        private float _ballDragMoved;
        private int _ballDiag;   // "没命中"诊断限次计数（真机定位拖不动）

        /// <summary>球态（玩家收起 或 行动占用缩成球）下有未读就亮红点；面板展开时消息渲染会清 _unread。</summary>
        private void SyncBallBadge()
        {
            if (_ballBadge == null) return;
            int total = 0;
            foreach (var kv in _unread) total += kv.Value;
            bool show = (!_open || _inCompact) && total > 0;
            if (_ballBadge.gameObject.activeSelf != show) _ballBadge.gameObject.SetActive(show);
        }

        /// <summary>球的屏幕中心（Overlay canvas：屏幕中心 + 球局部坐标×scaleFactor）。
        /// 12-16 拖动崩溃返修：真机 IL2CPP 下 canvas.transform 强转 RectTransform 抛 InvalidCastException，
        /// GetWorldCorners 也返回全 0——一切依赖 RectTransform 世界矩阵的几何 API 都不可用。
        /// 改用已验证的纯数值：日志证球位 761,72 + scale=1.60 → 屏幕 (2497,835)，与截图球心吻合。</summary>
        private Vector2 BallScreenCenter()
        {
            float sf = _canvas != null && _canvas.scaleFactor > 0f ? _canvas.scaleFactor : 1f;
            return new Vector2(Screen.width * 0.5f + _ballPos.x * sf,
                               Screen.height * 0.5f + _ballPos.y * sf);
        }

        /// <summary>鼠标屏幕像素是否落在球内——纯圆心距离判定，不碰任何 RectTransform 世界矩阵 API。
        /// 展开态球缩到 scale≈0，用 fold<0.5 挡掉，避免点面板中心误命中球。</summary>
        private bool BallHit(Vector3 mouse)
        {
            if (_ballRect == null || !_ballPosKnown || _canvas == null) return false;
            float fold = EaseInOut(Mathf.Max(_compactVisual, 1f - _openVisual));
            if (fold < 0.5f) return false;
            float sf = _canvas.scaleFactor > 0f ? _canvas.scaleFactor : 1f;
            Vector2 center = BallScreenCenter();
            float radius = BallSize * 0.5f * sf * fold + 10f;   // 球显示半径 + 点击宽容 10px
            return Vector2.Distance(new Vector2(mouse.x, mouse.y), center) <= radius;
        }

        /// <summary>屏幕像素 → canvas 局部坐标（= 球 anchoredPosition 所在坐标系）。
        /// 12-16 拖动崩溃返修：删掉 (RectTransform)_canvas.transform 强转 + ScreenPointToLocalPointInRectangle
        /// ——真机 IL2CPP 连续抛 InvalidCastException 使拖动崩溃。回到纯数值 mouse/sf - 设计半宽：
        /// 出屏返修已证 sf 与 DesignW/H 准确（之前的坑是读 canvas.rect，不是这条公式）。</summary>
        private Vector2 ScreenToCanvas(Vector3 mouse)
        {
            float sf = _canvas != null && _canvas.scaleFactor > 0f ? _canvas.scaleFactor : 1f;
            return new Vector2(mouse.x / sf - DesignW * 0.5f, mouse.y / sf - DesignH * 0.5f);
        }

        // 12-15 出屏返修：边界一律用固定设计坐标（HalfW/HalfH = referenceResolution/2），
        // 对齐 Unity 社区钳制可拖拽 UI 的共识写法，不用运行时 canvas.rect。
        private Vector2 ClampBall(Vector2 p)
        {
            return new Vector2(Mathf.Clamp(p.x, -DesignW * 0.5f + BallSize * 0.5f, DesignW * 0.5f - BallSize * 0.5f),
                               ClampBallY(p.y));
        }

        private float ClampBallY(float y)
        {
            return Mathf.Clamp(y, -DesignH * 0.5f + BallSize * 0.5f, DesignH * 0.5f - BallSize * 0.5f);
        }

        private void ProbeClick()
        {
            if (_clickProbe <= 0) return;
            try
            {
                if (!Input.GetMouseButtonDown(0)) return;
                _clickProbe--;
                var es = EventSystem.current;
                Vector3 mp = Input.mousePosition;
                if (es == null)
                {
                    _log("[ui] 点击探针：没有 EventSystem（我们那份没建上？）");
                    return;
                }
                var ped = new PointerEventData(es);
                ped.position = new Vector2(mp.x, mp.y);
                // Unhollower 的签名吃的是 il2cpp 那份 List，不是 BCL 的 —— 编译期就会拦，别改成 C# 的。
                var hits = new Il2CppSystem.Collections.Generic.List<RaycastResult>();
                es.RaycastAll(ped, hits);
                string top = "";
                for (int i = 0; i < hits.Count && i < 4; i++)
                {
                    var go = hits[i].gameObject;
                    top += " " + go.name + "/层" + go.layer + "/深" + hits[i].depth;
                }
                _log("[ui] 点击探针 @(" + (int)mp.x + "," + (int)mp.y + ") 命中 " + hits.Count + " 个："
                     + (top.Length > 0 ? top : "（一个都没有 → 射线打不到任何图形）")
                     + "，还能报 " + _clickProbe + " 次");
            }
            catch (Exception e)
            {
                _clickProbe = 0;
                _log("[ui] 点击探针不可用：" + e.Message);
            }
        }

        /// <summary>InputField 这版没有 onSubmit，回车自己盯（失焦触发的 onEndEdit 会把已发的句子重复发出去）。
        ///
        /// 判据用 `_typing` 兜一层，不只看 `_field.isFocused`：真机是"按钮发得出、回车没反应"，
        /// 而打字态（`AnyFieldFocused` 走的就是同一个 `isFocused`）明明为真 —— 那要么是这个
        /// Unhollower 包装在 `Selectable` 基类属性上说了假话，要么是回车压根没被我们看见。
        /// 两种情况的修法不同，所以检测到键但发不出去时要留一行，别静默。
        /// </summary>
        private int _enterProbe = 3;

        private void TrySendOnEnter()
        {
            bool down = false;
            try
            {
                down = Input.GetKeyDown(KeyCode.Return) || Input.GetKeyDown(KeyCode.KeypadEnter);
            }
            catch (Exception e)
            {
                _enterWorks = false;
                _log("[ui] 回车监听不可用，改用「发送」按钮：" + e.Message);
                return;
            }
            if (!down) return;

            // 选物面板开着时回车 = 确认数量，不是发聊天（12-19 用户视频：输 100 回车没反应）。
            // 放在 `_field`/`_enterWorks` 早退之前：聊天回车曾抽风（12-18），不能连累数量框；
            // 单独 try：这里出错也不把聊天回车一起禁掉。
            if (_giftPicker != null)
            {
                try { if (_giftPicker.HandleEnter()) return; }
                catch (Exception e) { _log("[gift] 数量框回车转发失败：" + e.Message); }
            }

            if (_field == null || !_enterWorks) return;
            try
            {
                // 12-18 降层回归兜底：即使焦点系统抽风（三个判据全 False），只要聊天框里确有内容，
                // 玩家按回车就是想发这句 —— 输入框内容是最不会说谎的"我在打字"证据。
                bool hasDraft = _field != null && !string.IsNullOrEmpty((_field.text ?? "").Trim());
                if (_field.isFocused || _typing || _wantType || hasDraft) { SendInput(); return; }
                if (_open && _enterProbe-- > 0)
                    _log("[ui] 看到回车但没发：焦点不在聊天框（打字态=" + _typing + "）→ 用「发送」按钮，还能报 " + (_enterProbe + 1) + " 次");
            }
            catch (Exception e)
            {
                _enterWorks = false;
                _log("[ui] 回车监听不可用，改用「发送」按钮：" + e.Message);
            }
        }

        /// <summary>打字时游戏还在收 WASD / 背包 / ESC —— 我们这层拦不了，得先知道游戏凭什么判定
        /// "有窗开着就别读世界输入"。探测一次即可，形状进了日志才谈得上挂精准补丁。</summary>
        private float _nextGateProbe;

        /// <summary>面板开着时每 12 秒报一行取键补丁的计数 —— "装了"不等于"在跑"，
        /// 这条用来分清"判据没为真"和"游戏没走这条路"。UIMgr 形状那套探测已在 12-13 随卡顿删掉
        /// （每 3 秒反射一遍程序集），结论在 docs/journal/2026-12-12-键位隔离/。</summary>
        private int _gateBeats;

        private void ProbeGate()
        {
            if (!_open) return;
            float now = Time.realtimeSinceStartup;
            if (now < _nextGateProbe) return;
            _nextGateProbe = now + 3f;
            if (++_gateBeats % 4 == 0) _log("[gate] 诊断 " + InputMutePatch.Summary());
        }

        /// <summary>打字状态翻动时各打一行：这是补丁的唯一判据，它不为真一切都白装。</summary>
        private void ReportTyping(bool now)
        {
            if (now == _typingWas) return;
            _typingWas = now;
            _log("[ui] " + (now ? "进入打字（取键将被抹掉）" : "退出打字（键位交还游戏）"));
        }

        private bool AnyFieldFocused()
        {
            // 面板收着 = 根节点 SetActive(false)，此刻不可能有我们的框拿着焦点。
            // 先在这里挡掉：GetComponentsInChildren 在 il2cpp 上要现造一个组件数组，
            // 每帧一次就是每帧一份垃圾，玩家什么都没干也在掉帧。
            if (!_open || _root == null) return false;
            try
            {
                // il2cpp 那层只有数组版重载（吃 BCL List 的那个签名不存在），别改成 List 版。
                foreach (var f in _root.GetComponentsInChildren<InputField>(false))
                {
                    if (f != null && f.isFocused) return true;
                }
            }
            catch (Exception e)
            {
                _typing = false;
                if (_enterWorks) _log("[ui] 焦点探测不可用：" + e.Message);
            }
            return false;
        }

        /// <summary>ESC 先退一层浮层（设置页 / ☰ 菜单），没有浮层才收整个面板 ——
        /// 否则"改到一半按个 ESC，面板没了"，和刚修掉的"ESC 清空草稿"是同一类错。
        /// 面板开着时 `Mask` 一直登记着，游戏自己就不读 ESC 了，所以这一把键不会顺手拉开游戏的系统菜单。</summary>
        private void TryEscapeOut()
        {
            if (!_open) return;
            try
            {
                if (!Input.GetKeyDown(KeyCode.Escape)) return;
                // 大立绘是最高一层：ESC 先退它，再退设置/菜单，最后才收面板（层序对称）
                if (_big != null || _bigNative) { CloseBig(); return; }
                if (_giftPicker != null && _giftPicker.IsOpen)
                {
                    _giftPicker.Reset();       // ESC = 取消这次选物，不把草稿挂到输入栏
                    _giftAttach?.Hide();
                    return;
                }
                if (!_menu.CloseTop()) Toggle();
            }
            catch (Exception) { }
        }

        /// <summary>玩家点聊天框 → 我们自己把焦点按上去。判据用屏幕坐标，不信 uGUI 的点击分发：
        /// 别家 MOD 的射线器压在上面的时候，点击根本到不了这个 InputField，而坐标永远算得出来。
        ///
        /// **不停手，但降频**。原来抓 60 帧就撒手，理由是"别和游戏互抢焦点"——真机否掉了：
        /// 游戏的确认框（`G:btnOK`）会把选中按回去，60 帧正好抢不过，于是玩家点了输入框却
        /// 一个字都打不进，而且**没有任何提示**（"点了没反应"按铁律算 bug，不是已知限制）。
        /// 撒手的另一个代价是 `_wantType` 被清掉——玩家必须再点一次才会重新武装，
        /// 而他不知道，看起来就是"面板坏了"。
        /// 现在只要他还想要焦点（点过框、没发出去、面板开着）就一直抢，每 30 帧一次 ≈ 每秒两次，
        /// 每 15 帧补一次 `ActivateInputField()`：光 `Select()` 只改 EventSystem 的选中，
        /// 键盘仍归那个按钮——真机"能选中不能打字"就是差这一步。
        /// 每 300 帧报一行日志（含此刻选中者），否则"抢不到"在日志里是沉默的。</summary>
        private void TryHoldFocus()
        {
            if (_field == null) return;
            // 压缩态让位期间绝不能抢焦点：门控已撤（游戏按键没静音），
            // 这时抢到输入框 = 打字漏给游戏 + 和 G:btnOK 互抢光标闪（历史两次翻车都栽这里）。
            if (_inCompact) return;
            try
            {
                if (Input.GetMouseButtonDown(0))
                {
                    var rt = _field.GetComponent<RectTransform>();
                    // 12-18 降层回归：降到 ScreenSpaceCamera 后第三参还传 null（=Overlay 的相机），
                    // 命中判定永远 False → 焦点没抢到 → 回车三个判据全 False。Overlay 下 worldCamera
                    // 本就是 null，所以传它对两种渲染模式都正确。
                    bool on = _open && rt != null
                              && RectTransformUtility.RectangleContainsScreenPoint(rt, Input.mousePosition, UiCamera());
                    if (on != _wantType && _focusProbe > 0)
                    {
                        _focusProbe--;
                        _log("[ui] 点在聊天框=" + on + "（此刻选中=" + SelectedName() + "）→ 这个探针还能报 " + _focusProbe + " 次");
                    }
                    _wantType = on;
                    _focusTry = 0;
                }
                if (!_wantType || _field.isFocused) return;
                if (++_focusTry == 60)
                    _log("[ui] 焦点 60 帧没抢到手（此刻选中=" + SelectedName() + "）→ 不停手，降频继续抢");
                else if (_focusTry > 60 && _focusTry % 300 == 0)
                    _log("[ui] 仍在抢焦点，已 " + _focusTry + " 帧（此刻选中=" + SelectedName() + "）");
                if (_focusTry == 1 || _focusTry % 15 == 0) { _field.Select(); _field.ActivateInputField(); }
                else if (_focusTry % 30 == 0) _field.Select();   // 被别家抢走时，这一下就是"把光标拿回来"
            }
            catch (Exception e)
            {
                _wantType = false;
                _log("[ui] 自抓焦点不可用（界面照常，只是可能打不进字）：" + e.Message);
            }
        }

        /// <summary>当前被选中的对象叫什么 —— 打不进字时，这一串就是嫌疑人名单。</summary>
        private string SelectedName()
        {
            try
            {
                var es = EventSystem.current;
                if (es == null) return "没有 EventSystem";
                var go = es.currentSelectedGameObject;
                return go == null ? "没有" : go.name;
            }
            catch (Exception) { return "读不到"; }
        }

        public void Blur()
        {
            if (_root == null) return;
            try
            {
                int n = 0;
                foreach (var f in _root.GetComponentsInChildren<InputField>(true))
                {
                    if (f == null || !f.isFocused) continue;
                    // 失焦前先把手打的字抄进 _input：DeactivateInputField 之后那个框会回到占位文案，
                    // 没人抄这一笔，"按个 ESC 草稿没了"就成了玩家口中的 bug。
                    if (f == _field) { _input = (f.text ?? "").Trim(); _dirty = true; }
                    f.DeactivateInputField();
                    n++;
                }
                _typing = false;
                _wantType = false;          // 交还焦点时别攥着，否则下一帧又被我们自己抢回来
                _focusTry = 0;
                if (n > 0) _log("[ui] 退出 " + n + " 个输入框（此后键位归游戏）");
            }
            catch (Exception) { }
        }

        /// <summary>12-16：悬浮球只在进存档后显示。复用 PlayerUnit()（同 ScanNow 口径），
        /// 1s 节流；只在翻转时切球显隐，避免每帧 SetActive。退存档/换档间隙球消失，
        /// 再进存档自动回来——F7 呼出面板不依赖球，照常可用。</summary>
        private void ProbeWorldReady()
        {
            float now = Time.realtimeSinceStartup;
            if (now < _nextWorldProbe) return;
            _nextWorldProbe = now + WorldProbeSeconds;
            bool ready;
            try { ready = NpcProbe.PlayerUnit() != null; }
            catch { ready = false; }   // 探测炸了当"不在存档"，最保守：不显示球
            if (ready == _worldReady) return;
            _worldReady = ready;
            if (_ballRoot != null) _ballRoot.SetActive(ready);
            _log("[ui] 悬浮球" + (ready ? "显示（已进存档）" : "隐藏（不在存档/主界面）"));
        }

        /// <summary>通讯录要"进存档之后"才有，而面板在主界面就建好了 —— 所以按秒数节流地探。</summary>
        private void TryScanNpcs()
        {
            // 12-19 预加载：旧版 !_open 直接 return，玩家按 Q 才第一次上报名单 →
            // 大脑同秒为 9 位恢复记忆、头像排队渲、每次渲好都整屏重建 → 首次唤出卡数秒。
            // 改成进存档就扫（面板没开也扫），把名册/记忆/头像都备在按 Q 之前。
            if (!_worldReady || !_link.IsUp) return;
            float now = Time.realtimeSinceStartup;
            if (now < _nextNpcScan) return;
            _nextNpcScan = now + NpcScanSeconds;
            ScanNow();
        }

        /// <summary>实时采集一次世界关系并喂给左栏/分类。返回本轮采到的人数（-1 = 世界没就绪）。
        /// TryScanNpcs（节流）和 CategoryFilter 的「导入关系」（强制、不受节流）共用这一份。</summary>
        private int ScanNow()
        {
            List<NpcRef> npcs = null;
            string worldId = "";
            try { npcs = NpcProbe.Collect(_log, out worldId); }
            catch (Exception e) { _log("[npc] 采集炸了（通讯录留空，聊天不受影响）：" + e.Message); }
            if (npcs == null)
            {
                _npcNote = "还没进到存档里，通讯录要进存档之后才有";
                if (!_worldWasMissing)
                {
                    _worldWasMissing = true;
                    _dirty = true;
                    _log("[npc] 世界还没就绪（g.world/playerUnit/relationData 有一条不通）→ 通讯录留空");
                }
                return -1;
            }
            _worldWasMissing = false;
            // 建模会被换装/剧情改掉：每轮扫描把在场的人排进头像刷新队列（一次渲一个，串行防抓错脸）
            for (int i = 0; i < npcs.Count && i < 24; i++) EnqueueAvatar(npcs[i].Id);
            EnqueueAvatar("player");
            _npcNote = npcs.Count == 0 ? "这位主角还没有认识的人（关系簿是空的）" : "";
            // 分类导入的候选来源：直接喂这一份采集（关系名 + 玩家对各位的好感）。
            // 好感不绕大脑 contacts 帧——那帧只回 id/name/relation，会把 intim 丢掉。
            if (_cats != null)
            {
                var knownRows = new List<KeyValuePair<string, string>>();
                var intimRows = new List<KeyValuePair<string, int>>();
                foreach (var n in npcs)
                {
                    if (n == null || string.IsNullOrEmpty(n.Id)) continue;
                    knownRows.Add(new KeyValuePair<string, string>(n.Id, n.Relation ?? ""));
                    intimRows.Add(new KeyValuePair<string, int>(n.Id, n.Intim));
                    // 死者本地先标记（灰头像不等大脑回帧）；每轮全量对齐，复活/新亡故都能跟上。
                    if (n.IsDead) _dead.Add(n.Id); else _dead.Remove(n.Id);
                }
                _cats.SetKnown(knownRows);
                _cats.SetIntim(intimRows);
            }
            RefreshPlaceholder();
            // 玩家自己那行（名字/境界/宗门）：NPC 不知道对面是谁，就只会喊"你"。
            // 探不到就传 null —— 大脑据此清掉旧身份，别拿上一局的资料冒充这一局。
            var pfacts = NpcFacts.CollectPlayer(
                NpcProbe.PlayerUnit(), _log);
            if (_link.Send(Protocol.NpcList(npcs, worldId, pfacts)))
                _log("[ui] 已上报 " + npcs.Count + " 位认识的人（玩家资料 " + pfacts.Count + " 项）");
            else _npcNote = "大脑没连上，通讯录没上报（" + _link.Status + "）";
            _dirty = true;
            return npcs.Count;
        }

        private void TakeContacts(Frame f)
        {
            var arr = f.Data != null && f.Data.ContainsKey("npcs") ? Json.AsArray(f.Data["npcs"]) : null;
            if (arr == null) { _log("[ui] contacts 帧没带 npcs 数组"); return; }
            bool changed = false;
            foreach (var o in arr)
            {
                var d = Json.AsObject(o);
                if (d == null) continue;
                string id = Json.Str(d, "id", "");
                if (id.Length == 0) continue;
                string name = Json.Str(d, "name", "");
                string rel = Json.Str(d, "relation", "");
                string oldName, oldRel;
                // 12-19：大脑每 15 秒重报同一份名单。旧版无脑置 _dirty = 整屏重建，
                // 玩家正往上翻历史会被拽回、点击也跟着顿一下。内容没变就别重建。
                if (name.Length > 0 && (!_names.TryGetValue(id, out oldName) || oldName != name))
                { _names[id] = name; changed = true; }
                if (!_relations.TryGetValue(id, out oldRel) || oldRel != rel)
                { _relations[id] = rel; changed = true; }
                // is_dead：死者灰头像 + 单向留言。每次通讯录帧对齐（可能复活/新亡故）。
                object dv;
                bool dead = d.TryGetValue("is_dead", out dv) && Convert.ToInt32(dv) != 0;
                if (dead != _dead.Contains(id)) { if (dead) _dead.Add(id); else _dead.Remove(id); changed = true; }
                int before = _order.Count;
                EnsureRow(id);
                if (_order.Count != before) changed = true;
            }
            _log("[ui] 通讯录收到 " + arr.Count + " 条");
            // 同步已知人物的关系给分类筛选条：它据此算"导入游戏关系"的候选（道侣/师傅…）
            var known = new List<KeyValuePair<string, string>>();
            foreach (var kv in _relations) known.Add(new KeyValuePair<string, string>(kv.Key, kv.Value));
            if (_cats != null) _cats.SetKnown(known);
            RefreshPlaceholder();
            if (changed) _dirty = true;   // 名单没变就不重建（12-19 预加载后每 15 秒都来一帧）
        }

        /// <summary>分类名录帧 → 筛选条。数据真相在 Python，这里只做显示与候选。</summary>
        private void TakeCategories(Frame f)
        {
            if (_cats == null) return;
            _cats.SetData(f.Data);
            _log("[ui] 分类名录已更新（左栏筛选条）");
        }

        /// <summary>功能盒 fill 帧：半句台词写进输入框、聚焦让玩家补词。
        /// 这条不走消息流——大脑只负责"把半句交到玩家手里"，补完词玩家自己按发送。
        /// （与 agent_loop 的 ChatPresenter.cs 动作分发对齐，但 C# 端直接改输入框）</summary>
        private void TakeFillText(Frame f)
        {
            string text = f.Str("text", "");
            string hint = f.Str("hint", "");
            string key = f.Str("key", "");
            if (string.IsNullOrEmpty(text)) { _log("[ui] fill_text 帧没带 text → 忽略"); return; }
            if (_field != null)
            {
                _field.text = text;
                _field.ActivateInputField();
                _field.Select();
                _wantType = true;   // 武装"打开=放输入框"（见 Open 里同一变量的用法）
            }
            _log("[ui] 功能盒 fill：" + (string.IsNullOrEmpty(key) ? "" : key + " → ") + text
                 + (string.IsNullOrEmpty(hint) ? "" : "（提示：" + hint + "）"));
            if (!string.IsNullOrEmpty(hint))
                Note(_active ?? "", hint);
        }

        /// <summary>原生动作启动帧：调 GameAdapter 层的 NativeActionExecutor 启动游戏内置功能面板。
        /// 必须在主线程调（PLATFORM_NOTES §三.9）——Poll/Update 都是主线程，安全。
        /// 反射链：new WorldUnitAIBase → Init(npc) → new WorldUnitAIAction* → Init(ai,1,null) → ActionStart(null)
        /// （绝不先调 CreateActionInit！agent_loop 真机实锤会 NRE）。</summary>
        private void TakeExecNativeAction(Frame f)
        {
            string actionKey = f.Str("action_key", "");
            string npcId = f.Str("npc_id", "");
            string label = f.Str("label", actionKey);
            string say = f.Str("say", "");
            if (string.IsNullOrEmpty(actionKey)) { _log("[ui] exec_native_action 帧没带 action_key → 忽略"); return; }
            if (string.IsNullOrEmpty(npcId)) { _log("[ui] exec_native_action 帧没带 npc_id → 忽略"); return; }
            _log("[ui] 功能盒 exec_native_action：key=" + actionKey + " npc_id=" + npcId
                 + (string.IsNullOrEmpty(say) ? "" : " say=\"" + say + "\""));
            bool ok = NativeActionExecutor.TryStart(actionKey, npcId, msg => _log(msg),
                (nid, lbl, engOk, outcome) =>
                {
                    // 逻辑结束（OnEnd/轮询）只负责让 NPC 开口：结果已定，不会和界面打脸。
                    // 面板还原**不在这里做** —— 19:4x 真机证明双修 OnEnd 比对话/动画早 1.8s，
                    // 这里弹回 = 抢在剧情前面。还原统一交给 DramaCloseWatcher 的 CloseUIEnd。
                    // 不自动抢输入框焦点（同 Toggle 打开的教训：自动抢会和游戏 G:btnOK 互抢，
                    // 光标闪）；玩家想回话再点一下输入框即可。
                    _open = true;
                    if (_link.Send(Protocol.NativeActionEnd(nid, lbl, engOk, outcome)))
                        _log("[ui] 已回报「" + lbl + "」逻辑结束（带结局字段 " + (outcome == null ? 0 : outcome.Count) + " 项），等剧情窗关完再还原面板");
                    else
                        _log("[ui] native_action_end 没发出去（大脑没连上）");
                });
            if (ok)
            {
                // 12-14 18:3x 压缩常驻：不隐藏面板，只缩小挪到角落，把中央让给论道窗。
                // 面板全程 active ⇒ 玩家不用在结束后重新按 F7 唤出，也不依赖结束钩子。
                _open = true;
                EnterCompact(label);
                Note("", label + " 已在游戏界面里打开（聊天缩到角落，可随时看）");
            }
            else
            {
                // 拒绝路径（CreateAction 返回非 0 = 引擎拒了，动作根本没创建）。
                // 必须也回报给大脑：真机上"答应有反馈、拒绝没反馈"就是因为这里没发帧，
                // NPC 一直不吭声，玩家以为卡死。
                _open = true;
                DramaCloseWatcher.Release();    // 动作没起来，别再等什么 CloseUIEnd
                ExitCompact(label + " 被拒");   // 保险：清掉上一次可能的压缩残留
                if (_root != null) _root.SetActive(true);
                Note("", "「" + label + "」没能开起来");
                if (_link.Send(Protocol.NativeActionEnd(npcId, label, false)))
                    _log("[ui] 已回报「" + label + "」被拒，等大脑让 NPC 收尾");
                else
                    _log("[ui] native_action_end(拒绝) 没发出去（大脑没连上）");
            }
        }

        private void Apply(Frame f)
        {
            if (f.Kind == Protocol.EvBoot) { TakeBoot(f); TakeModels(f); return; }
            if (f.Kind == Protocol.EvUiRender) { TakeRender(f); return; }
            if (f.Kind == Protocol.EvModelList) { TakeModels(f); return; }
            if (f.Kind == Protocol.EvContacts) { TakeContacts(f); return; }
            if (f.Kind == Protocol.EvCategories) { TakeCategories(f); return; }
            if (f.Kind == Protocol.EvPrompts) { _menu.TakePrompts(f); return; }
            if (f.Kind == Protocol.EvNpcTyping) { TakeThinking(f); return; }
            if (f.Kind == Protocol.EvNpcAppend) { TakeAppend(f); return; }
            if (f.Kind == Protocol.EvContextUsage) { TakeUsage(f); return; }
            if (f.Kind == Protocol.EvHistory) { TakeHistory(f); return; }
            if (f.Kind == Protocol.EvChatDir) { _menu.TakeChatDir(f); return; }
            if (f.Kind == Protocol.EvModIntel) { _menu.TakeModIntel(f); return; }
            if (f.Kind == Protocol.EvFillText) { TakeFillText(f); return; }
            if (f.Kind == Protocol.EvExecNativeAction) { TakeExecNativeAction(f); return; }
            if (f.Kind == Protocol.EvGiftResolve) { TakeGiftResolve(f); return; }
            _log("[ui] 收到不认识的帧：" + f.Kind + " → 上屏一行提示，不静默");
            Note("", "收到不认识的帧：" + f.Kind);
        }

        /// <summary>大脑回传 NPC 的收/拒。只有在"收下"时才动背包，撤回过的礼物硬拦。
        /// reconfirm=玩家用话语追认一张已退回的卡：先解封一次性锁，再按同样的规则走一遍。</summary>
        private void TakeGiftResolve(Frame f)
        {
            string gid = f.Str("gift_id", "");
            bool accepted = Json.Flag(f.Data, "accepted", false);
            bool reconfirm = Json.Flag(f.Data, "reconfirm", false);
            string npcKey = kvKeyForGift(gid);
            if (string.IsNullOrEmpty(gid)) { _log("[gift] resolve 没带 gift_id → 忽略并留痕"); return; }
            // 一个结算帧两个方向：卡片挂在哪一侧决定方向。
            //   player 侧 = 玩家送出的礼（大脑判的收/拒，这里 Claim 一次）；
            //   npc 侧 = NPC 送来的礼（玩家点 收下/谢绝——点击那刻已在 AnswerNpcGift 里 Claim 锁过）。
            bool fromNpc = false;
            foreach (var kv in _streams)
                foreach (var b in kv.Value)
                    if (b != null && b.GiftId == gid && b.Side == "npc") fromNpc = true;
            if (!fromNpc)
            {
                if (GiftCards.IsRecalled(gid))
                {
                    _log("[gift] " + gid + " 已被玩家撤回 → 拒绝晚到的转移");
                    ClearReturned(npcKey, gid);
                    Note(_active, "这份礼你已经撤回了，物品没有转移。");
                    return;
                }
                if (GiftCards.IsExpired(gid))
                {
                    _log("[gift] " + gid + " 已过期 → 拒绝晚到的转移");
                    ClearReturned(npcKey, gid);
                    Note(_active, "这份礼已过期退回，物品没有转移。");
                    return;
                }
                if (reconfirm)
                {
                    // 追认只允许针对"这张卡确实在本会话被退回过"，杜绝凭空造一个 gid 把东西转走。
                    ReturnedGift rec;
                    if (!_returnedGifts.TryGetValue(npcKey, out rec) || rec.Gid != gid)
                    {
                        _log("[gift] " + gid + " 追认但本会话没有对应退回卡 → 忽略（防伪造 transfer）");
                        return;
                    }
                    // 解封：Claim 对原卡已返回过 true，这里重置让这次追认只动一次背包。
                    GiftCards.Reopen(gid, delegate(string state) { SetGiftStatus(gid, state); });
                    _log("[gift] " + gid + " 话语追认 → 解封一次性锁，重走收口");
                }
                if (!GiftCards.Claim(gid))
                {
                    _log("[gift] " + gid + " 重复 resolve → 只收口一次，不再动背包");
                    return;
                }
            }
            if (accepted)
            {
                var items = new List<PropsTransfer.Qty>();
                foreach (var kv in _streams)
                    foreach (var b in kv.Value)
                        if (b != null && b.GiftId == gid)
                            foreach (var it in b.Items)
                                items.Add(new PropsTransfer.Qty { Name = it.Name, Count = it.Count });
                if (items.Count == 0)
                {
                    Note(_active, fromNpc ? "这张卡的物品明细丢了 → 没敢动背包"
                                          : "对方愿意收，但这张卡的物品明细丢了 → 没敢动你的背包");
                    _log("[gift] " + gid + " 收下但明细为空 → 不转移（防误吞）");
                    GiftCards.Resolve(gid, false);
                    if (!fromNpc) RememberReturned(npcKey, gid);
                    return;
                }
                string err;
                bool ok = fromNpc
                    ? PropsTransfer.GiveFromNpc(npcKey, items, _log, out err)
                    : PropsTransfer.Give(npcKey, items, _log, out err);
                if (!ok)
                {
                    Note(_active, fromNpc ? ("对方的礼没送到：" + err)
                                          : ("礼物没送成：" + err + "（东西还在你包里）"));
                    GiftCards.Resolve(gid, false);
                    if (!fromNpc) RememberReturned(npcKey, gid);
                    return;
                }
                Note(_active, fromNpc ? "你收下了对方的礼，已放进背包。"
                                      : "对方收下了礼物，物品已转移。");
                if (!fromNpc) ClearReturned(npcKey, gid);   // 真收下了：不再留追认机会
            }
            else
            {
                if (fromNpc)
                {
                    Note(_active, "你谢绝了对方的礼，东西还在对方手里。");
                }
                else
                {
                    Note(_active, "对方婉拒了这份礼，东西还在你包里。");
                    RememberReturned(npcKey, gid);   // 退回：留一次话语追认机会
                }
            }
            GiftCards.Resolve(gid, accepted);
        }

        /// <summary>记录一张被退回、可被下一句普通文本追认的卡（明细从流里的 card 现取）。</summary>
        private void RememberReturned(string npcKey, string gid)
        {
            if (string.IsNullOrEmpty(npcKey) || string.IsNullOrEmpty(gid)) return;
            var rec = new ReturnedGift { Gid = gid, SentDay = GameDayProbe.Current() };
            foreach (var kv in _streams)
                foreach (var b in kv.Value)
                    if (b != null && b.GiftId == gid)
                        foreach (var it in b.Items)
                        {
                            var d = new Dictionary<string, object>();
                            d["item_name"] = it.Name;
                            d["count"] = it.Count;
                            d["icon"] = it.Icon;
                            d["grade"] = it.Grade;
                            rec.Gifts.Add(d);
                        }
            _returnedGifts[npcKey] = rec;
            _log("[gift] " + npcKey + " 留下可追认的退回卡 " + gid + "（" + rec.Gifts.Count + " 种）");
        }

        private void ClearReturned(string npcKey, string gid)
        {
            if (string.IsNullOrEmpty(npcKey)) return;
            ReturnedGift rec;
            if (_returnedGifts.TryGetValue(npcKey, out rec) && rec.Gid == gid)
                _returnedGifts.Remove(npcKey);
        }

        /// <summary>玩家在 NPC 送来的礼卡上点了「收下 / 谢绝」：先用一次性锁钉住（防连点重复表态），
        /// 再发给大脑 → 大脑回 gift_resolve（和玩家送礼同一个结算帧）→ TakeGiftResolve 按卡片方向做反向转移。</summary>
        private void AnswerNpcGift(string npcId, string gid, bool accepted)
        {
            if (string.IsNullOrEmpty(gid)) return;
            if (!_link.IsUp)
            {
                Note(npcId, "大脑没连上（" + _link.Status + "），这次表态没发出去");
                return;
            }
            if (!GiftCards.Claim(gid))
            {
                _log("[gift] " + gid + " 已经表过态了 → 只算一次");
                return;
            }
            // 注册回写：大脑回 gift_resolve 后 GiftCards.Resolve 要凭这张表把卡状态改掉（同玩家卡）。
            GiftCards.Register(gid, GameDayProbe.Current(), delegate(string state) { SetGiftStatus(gid, state); });
            _log("[gift] 玩家对 " + gid + " 表态：" + (accepted ? "收下" : "谢绝"));
            bool told = _link.Send(Protocol.NpcGiftAnswer(npcId, gid, accepted));
            if (!told) _log("[gift] npc_gift_answer 没发出去（大脑没连上）");
        }

        /// <summary>卡片挂在哪个会话下，转移就找谁 —— 切换会话后也不会送错人。</summary>
        private string kvKeyForGift(string gid)
        {
            foreach (var kv in _streams)
                foreach (var b in kv.Value)
                    if (b != null && b.GiftId == gid) return kv.Key;
            return _active ?? "";
        }

        private void TakeBoot(Frame f)
        {
            _actionKeys.Clear();
            _actionLabels.Clear();
            var arr = f.Data != null && f.Data.ContainsKey("actions") ? Json.AsArray(f.Data["actions"]) : null;
            if (arr == null) { _log("[ui] boot 没带 actions 数组"); return; }
            foreach (var o in arr)
            {
                var d = Json.AsObject(o);
                if (d == null) continue;
                _actionKeys.Add(Json.Str(d, "key"));
                _actionLabels.Add(Json.Str(d, "label"));
            }
            _log("[ui] 功能盒收到 " + _actionKeys.Count + " 个动作");
            _dirty = true;
        }

        /// <summary>boot 与 model_list 是同一形状 → 只这一个入口。</summary>
        private Frame _pendingModels;

        /// <summary>最近一次模型帧：换配色重建 picker 后重放用。配色是 C# 侧 config 改动，
        /// brain 不会因此重发 model_list，只能自己留一份。boot 帧也含清单，同样能喂这里。</summary>
        private Frame _lastModelFrame;

        private void TakeModels(Frame f)
        {
            // 不管 picker 在不在都留一份：换配色会把 picker 整个 new 掉，而配色改动
            // 不过 brain、它不会重发 model_list，重建后只能靠这帧把清单灌回新实例。
            _lastModelFrame = f;
            // 连上就推 boot，可那时字体可能还没探到、面板还没建。存下来等建好再补，
            // 不然档位这块要等到下次重连才有数据。
            if (_picker == null) { _pendingModels = f; return; }
            _pendingModels = null;
            ApplyModels(f);
        }

        /// <summary>把一帧清单解析后灌进当前 picker。首次建面板与换配色重建共用这一个入口，
        /// 别在 Restyle 里另写一份解析 —— 两处分叉迟早一个改了另一个没改。</summary>
        private void ApplyModels(Frame f)
        {
            if (_picker == null) return;
            var range = f.Data != null && f.Data.ContainsKey("context_range")
                ? Json.AsArray(f.Data["context_range"]) : null;
            var nums = new List<int>();
            if (range != null)
                foreach (var o in range) if (o is double) nums.Add((int)(double)o);
            _picker.SetData(ModelEntry.FromFrame(f), f.Str("active"), nums);
        }

        private void TakeRender(Frame f)
        {
            string npc = f.Str("npc_id") ?? "";
            var blocks = f.Data != null && f.Data.ContainsKey("blocks")
                ? Json.AsArray(f.Data["blocks"]) : null;
            List<Block> stream = Stream(npc);
            if (blocks != null)
            {
                // 流式那一句的正式帧带着同一个 msg_id：把正在拼的那个气泡**换成**全文，
                // 不是在它下面再加一句 —— 否则玩家看见"半截 + 完整"两遍。
                string id = f.Str("msg_id", "");
                int at = (id.Length > 0 && id == _streamId && _streamBlock != null)
                    ? stream.IndexOf(_streamBlock) : -1;
                for (int i = 0; i < blocks.Count; i++)
                {
                    var b = Block.From(blocks[i]);
                    if (at >= 0 && i == 0) stream[at] = b;
                    else stream.Add(b);
                }
                while (stream.Count > _cfg.MaxBlocks) stream.RemoveAt(0);
                if (at >= 0)
                {
                    if (_streamDrops > 0) _log("[ui] 这一句的增量有 " + _streamDrops + " 段没接上（正式帧已补齐）");
                    _streamBlock = null; _streamId = ""; _streamDirty = false; _streamBox = null;
                }
            }
            if (f.Str("side") == "npc") _npcThinking = false;   // 话说出来了，那行就该没
            Touch(npc);

            string summary = f.Str("summary", "");
            if (summary.Length > 0) _previews[npc] = summary;
            if (f.Str("side") == "npc" && npc != _active)
            {
                int n; _unread.TryGetValue(npc, out n);
                _unread[npc] = n + 1;
            }
            _dirty = true;
        }

        /// <summary>「对方正在输入」那一行的开/关。它是界面状态，不进消息流、不算未读。</summary>
        private void TakeThinking(Frame f)
        {
            bool on = Json.Flag(f.Data, "on", false);
            _npcThinking = on;
            if (on)
            {
                _streamNpc = f.Str("npc_id") ?? "";
                _streamId = f.Str("msg_id", "");
                _thinkingUntil = Time.unscaledTime + ThinkingSeconds;
            }
            else _thinkingUntil = 0f;
            _dirty = true;      // 多一行就占一份高度，只能重排
        }

        private void TakeAppend(Frame f)
        {
            string delta = f.Str("delta", "");
            if (delta.Length == 0) return;
            string id = f.Str("msg_id", "");
            int seq = Json.Int(f.Data, "seq", 0);
            string npc = f.Str("npc_id") ?? "";
            if (id != _streamId || _streamBlock == null)
            {
                // 第一段：新建那个"半成品"气泡，并且**挂进 _streams**。
                // 不另画浮层是因为整屏重建（换人、换主题、来新消息）会从 Block 列表重画，
                // 浮着的字会凭空消失；挂在列表里，玩家中途点开别人再回来，话还在往下长。
                var s = Stream(npc);
                var b = new Block { Role = "bubble", Side = "npc", Text = delta };
                s.Add(b);
                while (s.Count > _cfg.MaxBlocks) s.RemoveAt(0);
                _streamBlock = b; _streamId = id; _streamNpc = npc;
                _streamSeq = seq; _streamDrops = 0;
                _npcThinking = false;      // 那行让位给真正的字
                Touch(npc);
                _dirty = true;             // 新气泡要占位，这一次整排
                return;
            }
            if (seq > 0 && seq != _streamSeq + 1) _streamDrops++;
            _streamSeq = seq;
            _streamBlock.Text += delta;    // 只往那个气泡上接字
            _streamDirty = true;
        }

        /// <summary>顶栏"上下文 xx%"的现值。pending 帧只改状态不改数（整理中别把旧数刷没）。</summary>
        private void TakeUsage(Frame f)
        {
            string npc = f.Str("npc_id") ?? "";
            if (npc != (_active ?? "")) return;   // 别的会话的用量不串台
            bool pending = Json.Flag(f.Data, "pending", false);
            int pct = Json.Int(f.Data, "used_pct", -1);
            if (!pending && pct >= 0) _usagePct = pct;
            _usagePending = pending;
            // 12-19：顶栏百分比 / 待整理态只需要重画那一小条（PaintUsage），不必整屏重建（历史全画后重建很贵）。
            PaintUsage();
        }

        /// <summary>回放的历史块**前插**到该会话流头部（微信翻旧账的方向）。
        /// 不叫 TakeHistory 之外不多做事：渲染判断全在大脑，这里只接 Block。</summary>
        private void TakeHistory(Frame f)
        {
            string npc = f.Str("npc_id") ?? "";
            var arr = f.Data != null && f.Data.ContainsKey("blocks") ? Json.AsArray(f.Data["blocks"]) : null;
            bool more = Json.Flag(f.Data, "has_more", false);
            long oldest = (long)Json.Num(f.Data, "oldest_seq", 0);
            _histMore[npc] = more;
            if (oldest > 0) _histOldest[npc] = oldest;
            if (arr == null || arr.Count == 0) { _dirty = true; return; }
            var stream = Stream(npc);
            var fresh = new List<Block>();
            foreach (var o in arr) fresh.Add(Block.From(o));
            stream.InsertRange(0, fresh);
            // 不在这里裁 MaxBlocks：裁头部会刚翻出来的旧记录整页没掉，裁尾部留旧丢新更糟。
            // 内存里多留几页历史是便宜的（新消息到来时 TakeRender 的 max_blocks 才会从头部裁）。
            _dirty = true;
        }

        /// <summary>点记忆条 = 请大脑把旧对话折进摘要（Qoder 那条"点击即可压缩"的游戏版）。</summary>
        private void CompressClick()
        {
            if (_usagePending) return;
            if (_active == null || _active.Length == 0) { Note("", "先点左边一位对话对象"); return; }
            if (!_link.Send(Protocol.Compress(_active))) { Note(_active, "大脑没连上（" + _link.Status + "），没去压"); return; }
            _usagePending = true;
            _dirty = true;
            _log("[ui] 已请求整理 " + Label(_active) + " 的记忆");
        }

        private void LoadEarlier()
        {
            if (_active == null || _active.Length == 0) return;
            long before; _histOldest.TryGetValue(_active, out before);
            if (!_link.Send(Protocol.History(_active, before, HistoryPage)))
                Note(_active, "大脑没连上（" + _link.Status + "），更早的翻不出来");
            else _log("[ui] 翻 " + Label(_active) + " 的更早记录（早于 " + before + "）");
        }

        // ---- 头像：排队 → 渲进离屏槽 → 抓快照 → 各处只读像素 ----

        private void EnqueueAvatar(string id)
        {
            if (string.IsNullOrEmpty(id) || _avQueue.Contains(id) || id == _avInflight) return;
            if (_avQueue.Count >= AvatarQueueCap) return;
            _avQueue.Add(id);
        }

        /// <summary>每帧头像泵（进存档后就跑，不等面板打开——12-19 预加载）。
        /// 一次只渲一位：共用槽位并发重渲会抓错脸（静默事故）。
        /// 离屏槽挂在画布上、与面板平级，面板收起也能渲，不会打断游戏。</summary>
        private void AvatarTick()
        {
            if (!_built || !_worldReady) return;
            // 原生窗可能被游戏自己关掉（右键等）→ 跟着收尾，否则 ESC 去关僵尸窗、层序判据也失真
            if (_bigNative && !PortraitService.NativeBigAlive()) _bigNative = false;
            PortraitCache.PumpLoad();
            PortraitCache.PumpCapture();
            // 当前对话对象每分钟重渲一次：换装/受伤后不用等下一次 15 秒扫描
            if (_active != null && _active.Length > 0 && Time.realtimeSinceStartup >= _nextActiveRefresh)
            {
                _nextActiveRefresh = Time.realtimeSinceStartup + ActiveRefreshSeconds;
                EnqueueAvatar(_active);
            }
            if (_avInflight.Length > 0)
            {
                if (Time.unscaledTime < _avDue) return;
                if (PortraitCache.HasPendingCapture(_avInflight)) return;   // 捕获还在飞，别催
                if (PortraitCache.Has(_avInflight)) { _avInflight = ""; _dirty = true; return; }
                if (++_avTries <= 2)   // 上一帧的渲染可能没出纹理：重渲一次再说
                {
                    EnsureAvatarSlot();
                    PortraitCache.CancelAllCaptures();   // 共用槽位即将换人，先撤旧账
                    if (PortraitService.Fill(_avInflight, _avatarSlot))
                    {
                        PortraitCache.RequestCapture(_avInflight, _avatarSlot);
                        _avDue = Time.unscaledTime + 0.3f;
                        return;
                    }
                    _avInflight = "";                    // 渲不上（没探到/单位不在场）→ 放弃这位
                }
                else _avInflight = "";
                return;
            }
            if (_avQueue.Count == 0) return;
            string id = _avQueue[0];
            _avQueue.RemoveAt(0);
            if (PortraitCache.TryGet(id, out var live)) { _dirty = true; return; }   // 内存已有，白排
            PortraitCache.RequestLoad(id);                                             // 盘上可能有，先读
            EnsureAvatarSlot();
            PortraitCache.CancelAllCaptures();
            if (PortraitService.Fill(id, _avatarSlot))
            {
                PortraitCache.RequestCapture(id, _avatarSlot);
                _avInflight = id; _avTries = 0;
                _avDue = Time.unscaledTime + 0.3f;
            }
        }

        private void EnsureAvatarSlot()
        {
            if (_avatarSlot != null || _canvas == null) return;
            // 12-16 真机：旧槽挂在 _panel 下 (-520,-520)，面板朝球缩放/位移时这个"离屏"点
            // 会扫进屏幕左上角（视频 3.60/4.20/4.80s 露出的玩家半身像）。改挂静态画布，
            // 屏外点不跟随面板动画，再也不会在呼出时露脸。
            var go = UiKit.Rect("AvatarRender", _canvas.transform);
            // 槽位尺寸=渲染分辨率（CreateTextureInModelData 没有尺寸参数，agent_loop 实机定案）。
            // 96² 时快照源只有 ~140px，放大到 256 就是马赛克 —— 12-13 用户"点开是像素"的根因之一。
            go.anchorMin = go.anchorMax = new Vector2(0.5f, 0.5f);
            go.pivot = new Vector2(0.5f, 0.5f);
            go.sizeDelta = new Vector2(256f, 256f);
            go.anchoredPosition = new Vector2(DesignW * 0.5f + AvatarRenderOffscreen, 0f);
            go.gameObject.AddComponent<CanvasRenderer>();
            _avatarSlot = go.gameObject.AddComponent<RawImage>();
            _avatarSlot.color = Color.white;
            _avatarSlot.raycastTarget = false;
        }

        /// <summary>取一位现成的脸；没有就排队读盘（本帧先占位）。返回 null = 还没脸。</summary>
        private Texture AvatarTex(string id)
        {
            if (string.IsNullOrEmpty(id)) return null;
            Texture2D t;
            if (PortraitCache.TryGet(id, out t)) return t;
            PortraitCache.RequestLoad(id);
            return null;
        }

        /// <summary>画一个微信式头像槽：有脸贴图，没脸画首字占位圆 —— 绝不拿别人的脸凑数。
        /// dead=true（已故）把头像压成灰阶、占位字也转灰——玩家一眼看出"这位不在了"。</summary>
        private void Avatar(string npcId, string name, float x, float y, float size, Transform parent,
                            bool dead = false)
        {
            // 灰度不是改贴图（贴图全服共用，改了会污染别人）：只把这一格的色压成中性灰。
            Color tint = dead ? new Color(0.62f, 0.62f, 0.62f, 1f) : Color.white;
            Texture tex = npcId == "player" ? AvatarTex("player") : AvatarTex(npcId);
            GameObject avGo;
            if (tex != null)
            {
                var go = UiKit.Rect("Av", parent);
                go.gameObject.AddComponent<CanvasRenderer>();
                var img = go.gameObject.AddComponent<RawImage>();
                img.texture = tex;
                img.color = tint;
                img.raycastTarget = true;
                UiKit.BoxAt(go, x, y, size, size);
                avGo = go.gameObject;
            }
            else
            {
                var bg = UiKit.MakeImage("Av", parent, UiKit.Shade(BgSide, dead ? -0.02f : -0.10f), true);
                UiKit.BoxAt(bg, x, y, size, size);
                UiKit.Edge("Av", bg, UiKit.Shade(BgSide, -0.30f), 1f);
                string ch = (name ?? "").Length > 0 ? name.Substring(0, 1) : "?";
                var t = UiKit.MakeText("A", bg, ch, size * 0.52f, InkSystem,
                                       TextAnchor.MiddleCenter, _font, false);
                UiKit.Stretch(t.GetComponent<RectTransform>(), 0f, 0f, 0f, 0f);
                avGo = bg.gameObject;
            }
            // 点开大立绘：有名字才挂（空名的占位不该骗人去点）
            string id = npcId ?? "", nm = string.IsNullOrEmpty(name) ? Label(npcId) : name;
            if (nm.Length > 0 && nm != "?")
                UiKit.Click(avGo.AddComponent<Button>(), delegate { OpenBig(id, nm); }, _log);
        }

        /// <summary>大立绘首选游戏原生窗（UIType.BigPortraitModel，实时清晰、和游戏逐像素一致）；
        /// 原生开不上回落自建浮层——**自建也必须实时渲**（分辨率跟槽位走），快照只在单位不在场时兜底。
        /// 12-13 用户真机反馈"点开是像素"定案：旧版优先贴 256² 快照是错的。</summary>
        private void OpenBig(string npcId, string name)
        {
            CloseBig();
            if (PortraitService.TryOpenNativeBig(npcId))
            {
                _bigNative = true;
                _log("[ui] 打开大立绘（原生窗）：" + name);
                return;
            }
            try
            {
                var scrim = UiKit.MakeButton("BigScrim", _panel, new Color(0f, 0f, 0f, 0.55f),
                                             InkDark, "", _font, CloseBig, _log, -1);
                UiKit.Stretch(scrim.GetComponent<RectTransform>(), 0f, 0f, 0f, 0f);
                var card = UiKit.MakeImage("BigCard", scrim.transform, BgSurface, true);
                UiKit.BoxAt(card, (PanelW - 360f) * 0.5f, (PanelH - 480f) * 0.5f, 360f, 480f);
                UiKit.Edge("Big", card, UiKit.Shade(BgSurface, -0.34f), 2f);
                var slotGo = UiKit.Rect("BigSlot", card.transform);
                UiKit.BoxAt(slotGo, 30f, 24f, 300f, 400f);
                slotGo.gameObject.AddComponent<CanvasRenderer>();
                var slot = slotGo.gameObject.AddComponent<RawImage>();
                slot.raycastTarget = false;
                var lbl = UiKit.MakeText("BigName", card, name, 16f, InkDark,
                                         TextAnchor.UpperCenter, _font, false);
                UiKit.BoxAt(lbl.GetComponent<RectTransform>(), 0f, 432f, 360f, 26f);
                Texture2D t;
                if (!string.IsNullOrEmpty(npcId) && PortraitService.Fill(npcId, slot)) { }
                else if (PortraitCache.TryGet(npcId, out t)) slot.texture = t;   // 人不在场 → 快照兜底（会糊，但有过无）
                else lbl.text = name + "（这一档没抓到建模，只有名字）";
                _big = scrim.gameObject;
                _log("[ui] 打开大立绘（自建实时渲）：" + name);
            }
            catch (Exception e) { _log("[ui] 大立绘开不上（不影响聊天）：" + e.Message); CloseBig(); }
        }

        private void CloseBig()
        {
            if (_bigNative) { _bigNative = false; PortraitService.CloseNativeBig(); }
            if (_big == null) return;
            try { UnityEngine.Object.Destroy(_big); } catch (Exception) { }
            _big = null;
        }

        /// <summary>只长最后那个气泡：重排行、改高度、必要时贴底。
        /// 走整屏重建的话，左栏 60 行会话项要跟着重造，一秒十次这么干界面就只剩重建了。</summary>
        private void GrowStream()
        {
            if (_streamBox == null || _streamBlock == null) return;
            int per = Mathf.Max(8, Mathf.FloorToInt((BubbleMaxW - 2 * BubblePad) / 17f));
            string[] lines = Wrap(Line(_streamBlock), per);
            float h = lines.Length * RowH + 2 * BubblePad;
            // 宽度上限和 Bubble 主路径一致（含头像让位），否则流式那一句会比别的泡宽出一截
            float w = Mathf.Min(Mathf.Min(BubbleMaxW, _streamAvail - 48f), MaxLine(lines) * 17f + 2 * BubblePad);
            UiKit.BoxAt(_streamBox, _streamMine ? Mathf.Max(0f, _streamAvail - 48f - w) : 48f, _streamBoxY, w, h);

            for (int i = 0; i < lines.Length; i++)
            {
                Text t = null;
                if (i < _streamBox.childCount) t = _streamBox.GetChild(i).GetComponent<Text>();
                if (t == null) t = UiKit.MakeText("T" + i, _streamBox, "", 16f, InkDark,
                                                 TextAnchor.UpperLeft, _font, true);
                t.text = lines[i];
                t.color = UiKit.InkOn(_streamMine ? BgMine : BgTheirs);
                UiKit.BoxAt(t.GetComponent<RectTransform>(), BubblePad, BubblePad - 3f + i * RowH,
                            w - 2 * BubblePad, RowH);
            }
            for (int i = _streamBox.childCount - 1; i >= lines.Length; i--)
            {
                var gone = _streamBox.GetChild(i).gameObject;
                if (gone != null) UnityEngine.Object.Destroy(gone);
            }
            // 这句总是最下面一条，所以整列高度 = 它占到哪儿 + 原来那点余量
            _streamContent.sizeDelta = new Vector2(0f, Mathf.Max(_streamBoxY + h + 24f, 1f));
            PinStreamScroll();
        }

        /// <summary>本来就在底部才跟着往下走；玩家翻上去看历史时别把他拽回来。</summary>
        private void PinStreamScroll()
        {
            if (_streamScroll == null) return;
            bool fits = _streamScroll.viewport == null
                || _streamContent.rect.height <= _streamScroll.viewport.rect.height + 1f;
            if (!fits && _streamScroll.verticalNormalizedPosition > 0.02f) return;
            _streamScroll.verticalNormalizedPosition = 0f;
            _streamScroll.StopMovement();
        }

        /// <summary>选中者是死者时把输入框占位说清"不会回复"，免得玩家等一句永远不来的回话。</summary>
        private void RefreshPlaceholder()
        {
            if (_field == null || _field.placeholder == null) return;
            var ph = _field.placeholder as Text;
            if (ph != null) ph.text = (_active != null && _dead.Contains(_active))
                ? "留一句…（对方已故，不会回复）" : "说点什么…（回车发送）";
        }

        /// <summary>本地回执：连不上、没选对象这种话，双手自己说，不经大脑。</summary>
        public void Note(string npcId, string text)
        {
            string npc = npcId ?? "";
            Stream(npc).Add(new Block { Role = "row", Side = "system", Text = text });
            Touch(npc);
            _dirty = true;
            _log("[ui] " + text);
        }

        /// <summary>左栏显示名。空 id 是大脑没给对象的系统行，只在界面上写成「(系统)」，
        /// 发回大脑时仍然是空串 —— 别让界面的哨兵值漏进线上去。
        /// 有真名时用真名：unitID 是一串数字，摆在界面上玩家不知道那是谁。</summary>
        private string Label(string npcId)
        {
            if (string.IsNullOrEmpty(npcId)) return "(系统)";
            string name;
            return _names.TryGetValue(npcId, out name) && name.Length > 0 ? name : npcId;
        }

        private List<Block> Stream(string npc)
        {
            List<Block> s;
            if (!_streams.TryGetValue(npc, out s)) { s = new List<Block>(); _streams[npc] = s; }
            return s;
        }

        /// <summary>收/拒/撤回/过期都只改那一行卡片的状态，不伪造一条新消息。</summary>
        private void SetGiftStatus(string gid, string state)
        {
            if (string.IsNullOrEmpty(gid)) return;
            foreach (var kv in _streams)
                foreach (var b in kv.Value)
                    if (b != null && b.GiftId == gid) b.GiftStatus = state;
            _dirty = true;
            _log("[gift] 卡片 " + gid + " → " + state);
        }

        private void Touch(string npc)
        {
            _order.Remove(npc);
            _order.Insert(0, npc);
            if (_active == null) _active = npc;
        }

        /// <summary>通讯录里的人排在"聊过的"后面，且不许抢当前会话 —— 选谁是对话框的事。</summary>
        private void EnsureRow(string npc)
        {
            if (_order.Contains(npc)) return;
            _order.Add(npc);
        }

        // ---- 发送 ----
        private void SendInput()
        {
            // 文本以输入框自身为准：onValueChanged 只是镜像，靠它同步会出现"框里有字却发不出去"。
            string text = ((_field != null ? _field.text : _input) ?? "").Trim();
            _input = text;
            bool hasGift = _giftPicker != null && _giftPicker.Draft.Count > 0;
            if (text.Length == 0 && !hasGift) { Note("", "输入框是空的，没发出去"); return; }
            if (_active == null) { Note("", "先点左边一位对话对象"); return; }
            if (hasGift && !_link.IsUp)
            {
                Note(_active, "大脑没连上（" + _link.Status + "），礼物没发出去，东西还在你包里");
                return;
            }
            string gid = hasGift ? Guid.NewGuid().ToString("N") : "";
            var gifts = hasGift ? _giftPicker.ToJson() : null;
            // 话语追认：这句没带新礼物、当前会话又有可追认的退回卡时，把那张卡的明细附上，
            // 让大脑把这句当作"要不要改口收下"来问。仍在待领取的卡不追认（那是首次 resolve 的路）。
            string reconfirmGid = "";
            List<Dictionary<string, object>> reconfirmGifts = null;
            if (!hasGift && !string.IsNullOrEmpty(_active))
            {
                ReturnedGift rec;
                if (_returnedGifts.TryGetValue(_active, out rec) && rec != null
                    && !GiftCards.IsRecalled(rec.Gid) && !GiftCards.IsExpired(rec.Gid))
                {
                    reconfirmGid = rec.Gid;
                    reconfirmGifts = rec.Gifts;
                }
            }
            bool sent;
            if (hasGift)
                sent = _link.Send(Protocol.PlayerMessage(_active, text, gifts, gid));
            else if (!string.IsNullOrEmpty(reconfirmGid))
            {
                sent = _link.Send(Protocol.PlayerMessageReconfirm(_active, text, reconfirmGifts, reconfirmGid));
                _log("[gift] 这句附上追认上下文 " + reconfirmGid + "（" + text.Length + " 字）");
            }
            else
                sent = _link.Send(Protocol.PlayerMessage(_active, text));
            if (sent)
            {
                if (hasGift)
                {
                    // 卡片由大脑的消息渲染器画（和回放/历史同一形状），这里只登记"这张卡怎么收口"。
                    // 意向单：物品此刻还没离手，resolve 到了才真转移。
                    GiftCards.Register(gid, GameDayProbe.Current(), delegate(string state)
                    {
                        SetGiftStatus(gid, state);
                    });
                    _giftPicker.ClearDraft();
                    _giftAttach?.Hide();
                    _log("[gift] 发出礼物 " + gid + "（" + (gifts == null ? 0 : gifts.Count) + " 种，待对方表态）");
                }
                if (_field != null) _field.text = "";
                _input = "";
                _stickBottom = true;   // 自己刚那句要在眼前，从历史里翻上来发也一样
                // 发完接着写下一句：焦点留在框里，别让玩家每句都要重新点一下输入框。
                _wantType = _open && _field != null;
                _focusTry = 0;
                _dirty = true;
                _log("[ui] 已发出 " + text.Length + " 字给 " + _active);
            }
            else Note(_active, "大脑没连上（" + _link.Status + "），这句没发出去");
        }

        private void RunAction(string key)
        {
            if (_active == null) { Note("", "这个动作要先选中一位对话对象"); return; }
            // 赠送是界面型动作：面板就在本地，不必绕大脑一跳（旧项目这里会回"界面还没接上"）。
            if (key == "gift_pick")
            {
                if (_giftPicker == null) { Note(_active, "选物面板没建起来，这次没打开"); return; }
                _giftPicker.Show();
                _log("[gift] 打开选物面板 → " + _active);
                return;
            }
            if (!_link.Send(Protocol.RunAction(_active, key)))
                Note(_active, "大脑没连上，动作没发出去");
        }

        private void OpenChat(string npc)
        {
            // 面板收起时（原生动作让位给游戏界面），游戏的点击会穿透到我们已隐藏的按钮上。
            // 不挡的话每次点击都在切会话：OpenChat → OpenNpc → 大脑回 contacts → 再切，
            // 真机表现为日志每秒 3~4 条「切到会话」、游戏掉帧像卡死（双修时踩到）。
            if (!_open) return;
            _active = npc;
            _stickBottom = true;
            _unread.Remove(npc);
            // 每位会话的用量与翻页游标各归各的：不重置会把上一个人的百分比挂到这个人头上
            _usagePct = -1;
            _usagePending = false;
            if (_picker != null) _picker.Npc = npc;
            RefreshPlaceholder();
            // 大脑也要知道现在对着谁：未读清零之外，它据此决定这句该进谁的记忆
            if (npc.Length > 0 && !_link.Send(Protocol.OpenNpc(npc)))
                Note(npc, "大脑没连上，这位没被记成当前对话对象");
            _dirty = true;
            _log("[ui] 切到会话 " + Label(npc));
        }

        // ---- 建 ----
        private void TryBuild()
        {
            // 启动那一刻场景里可能还没有任何 UI.Text 可借字体，所以建面板前再探一次；
            // 没探到就每 ~60 帧重试，别每帧扫一遍资源。字体为 null 时 Text 会刷警告，宁可不建。
            if (_font == null)
            {
                if (++_fontTries % 60 != 1) return;
                _font = FontProbe.Find(_log);
                if (_font == null) return;
            }
            try
            {
                Build();
                _built = true;
                if (_root != null) _root.SetActive(_open);   // 建好先收着，等 F7
                _log("[ui] UGUI 面板已建（字体：" + (_font != null ? _font.name : "无") + "），收起等 F7");
                if (_pendingModels != null) TakeModels(_pendingModels);
            }
            catch (Exception e)
            {
                _built = true;   // 建一次失败就别每帧重试，界面会显示原因
                _log("[ui] 建面板失败：" + e.Message);
            }
        }

        /// <summary>换配色 = 整块重造：颜色是建节点那一刻刷进 Image 的，
        /// 只改 children 会漏掉按钮文字色和滚动条底板，出现"底变黑了字还是黑的"。</summary>
        private void Restyle()
        {
            _theme = Theme.FromConfig(_cfg);
            if (!_built || _root == null) return;
            try
            {
                var canvasGo = _root.transform.parent.gameObject;
                _root = null;
                _panel = null;
                var savedGift = _giftPicker != null ? _giftPicker.ToJson() : null;
                if (_giftPicker != null) _giftPicker.Reset();
                _giftPicker = null;
                _giftAttach = null;
                // 旧画布帧末才销毁：槽引用留在旧对象上会让新画布的 EnsureAvatarSlot 早退，头像全空。
                PortraitCache.CancelAllCaptures();
                _avatarSlot = null;
                _avInflight = "";
                _field = null;
                _picker = null;
                _sideContent = null;
                _streamContent = null;
                _toolContent = null;
                UnityEngine.Object.Destroy(canvasGo);
                Build();
                if (savedGift != null && savedGift.Count > 0 && _giftPicker != null)
                {
                    _giftPicker.RestoreDraft(savedGift);
                    _giftAttach?.Refresh(_giftPicker);
                }
                if (_field != null && _input.Length > 0) _field.text = _input;
                // Build() 把 picker new 成空的了：把最近一次模型帧灌回新实例。
                // 配色改动不过 brain，它不会重发 model_list —— 不补这一步，chip 和
                // 模型管理就一直停在「未选模型 / 空清单」，直到下次重连（用户实录）。
                if (_lastModelFrame != null) ApplyModels(_lastModelFrame);
                if (_picker != null) _picker.Npc = _active ?? "";
                // 行动占用期间若重建了面板：新面板是全尺寸，得让它直接落到球位，别闪一下全尺寸。
                if (_inCompact)
                {
                    _inCompact = false;
                    RememberNormalGeometry();        // 新面板的原始几何先记牢，别拿中间态当原位
                    _compactVisual = 0f;
                    EnterCompact("换配色重建");
                    // 配色重建是瞬时的：新面板直接缩到球位，别再播一次"全尺寸闪一下"。
                    _compactVisual = 1f;
                    ApplyVisual();
                }
                Rebuild();
                _dirty = false;
            }
            catch (Exception e) { _built = false; _log("[ui] 换配色失败（下一帧重建）：" + e.Message); }
        }

        /// <summary>设置页换键的唯一出口：改内存里的热键 + 落盘由 Config.Patch 做。</summary>
        private void ApplyHotkey(KeyCode key) { Runtime.SetHotkey(key, _log); }

        private void Build()
        {
            UiKit.Layer = UiLayerProbe.Find(_log);
            var canvasGo = new GameObject("AIWordUI");
            canvasGo.layer = UiKit.Layer;
            GameObject.DontDestroyOnLoad(canvasGo);
            _canvas = canvasGo.AddComponent<Canvas>();
            // 12-19 两全方案：恢复降层让游戏详情浮层能盖住聊天面板（用户 12-18 明确要的效果）。
            // 降层后按钮点不到的老问题已改由 ClickPriority 补丁解（把面板射线命中提到最前，
            // 不碰渲染层级、不碰游戏对象），不再二选一。探不到正交相机就维持 Overlay 兜底，
            // 免得 12-15 拖动崩溃旧坑（ScreenSpaceCamera 坐标换算只在正交相机成立）复发。
            var rc = canvasGo.AddComponent<GraphicRaycaster>();
            Camera uiCam = AIWord.GameAdapter.GameCameraProbe.FindUiCamera(UiKit.Layer, _log);
            if (uiCam != null)
            {
                _canvas.renderMode = RenderMode.ScreenSpaceCamera;
                _canvas.worldCamera = uiCam;
                _canvas.planeDistance = 100f;
                _canvas.sortingOrder = GameUiSortOrder;
                _log("[ui] 聊天 Canvas 降到游戏相机层：cam=" + uiCam.name + " order=" + GameUiSortOrder
                     + "（详情浮层可盖住本面板；点击由 ClickPriority 补丁保）");
            }
            else
            {
                _canvas.renderMode = RenderMode.ScreenSpaceOverlay;
                _canvas.sortingOrder = NormalSortOrder;
                _log("[ui] 聊天 Canvas 维持 Overlay order=" + NormalSortOrder + "（没探到正交 UI 相机）");
            }

            var scaler = canvasGo.AddComponent<CanvasScaler>();
            scaler.uiScaleMode = CanvasScaler.ScaleMode.ScaleWithScreenSize;
            scaler.referenceResolution = new Vector2(DesignW, DesignH);
            scaler.matchWidthOrHeight = 0.5f;

            EnsureEventSystem();

            var panel = UiKit.MakeImage("Panel", canvasGo.transform, BgPanel, true);
            panel.anchorMin = new Vector2(0.5f, 0.5f);
            panel.anchorMax = new Vector2(0.5f, 0.5f);
            panel.pivot = new Vector2(0.5f, 0.5f);
            panel.sizeDelta = new Vector2(PanelW, PanelH);
            // 12-18 用户拍板方案 D：面板回到屏幕正中（上轮左移 240 让位真机看下来发歪，已撤）。
            // 游戏详情浮层的遮挡改由 Canvas 层级解决，不再靠挪面板腾地方。
            panel.anchoredPosition = Vector2.zero;
            _root = panel.gameObject;
            _panel = panel;

            var title = UiKit.MakeText("Title", panel, "AI辅助", 20f, InkDark,
                                       TextAnchor.MiddleLeft, _font, false);
            UiKit.BoxAt(title.GetComponent<RectTransform>(), Gap, 10f, 240f, 30f);
            BuildUsageBar(panel);

            _status = UiKit.MakeText("Status", panel, _link.Status, 14f, InkSystem,
                                     TextAnchor.UpperRight, _font, false);
            UiKit.BoxAt(_status.GetComponent<RectTransform>(), PanelW - 384f, 14f, 360f, 24f);

            _hint = UiKit.MakeText("Hint", panel, "", 13f, InkSystem, TextAnchor.UpperLeft, _font, false);
            UiKit.BoxAt(_hint.GetComponent<RectTransform>(), Gap, 34f, PanelW - 2 * Gap, 20f);

            float bodyY = TitleH + Gap;
            float bodyH = PanelH - bodyY - Gap;
            BuildSidebar(panel, bodyY, bodyH);
            BuildBody(panel, bodyY, bodyH);

            RememberNormalGeometry();   // 22:0x：建好就记几何（面板此时在 (0,0) 正常位），
                                        // 否则球态下 ApplyVisual 早退、展开后面板不动。
            _root.SetActive(_open);
            BuildBall(canvasGo.transform);
            ApplyVisual();              // 初始 oe=0：面板缩到球位待命、球显示
        }

        /// <summary>悬浮球「玄玉印」造型 + 配色自适应（12-16）：底/描边/内环/字全部从当前 Theme 派生，
        /// 换主题时 Restyle() 会重建球，颜色跟着聊天框变。「辅」字用主题墨色（深浅主题自动配）。
        /// 圆优先 builtin 精灵，失败降级成方块，功能不丢。球默认贴右边缘中部。</summary>
        private void BuildBall(Transform canvas)
        {
            try
            {
                var sprite = UiKit.CircleSprite();
                _ballRoot = new GameObject("AIWordOrb");
                _ballRoot.layer = UiKit.Layer;
                // 12-16：只在已进存档时显示；主界面建的球先藏，ProbeWorldReady 探到存档再显示。
                _ballRoot.SetActive(_worldReady);
                _ballRect = _ballRoot.AddComponent<RectTransform>();
                _ballRect.SetParent(canvas, false);
                _ballRect.anchorMin = _ballRect.anchorMax = new Vector2(0.5f, 0.5f);
                _ballRect.pivot = new Vector2(0.5f, 0.5f);
                _ballRect.sizeDelta = new Vector2(BallSize, BallSize);
                // 默认右边缘中部（画布中心坐标：右半宽 - 留白 - 半径）。
                // 12-15 出屏返修：用固定 DesignW/DesignH，绝不读 canvas.rect——
                // 建球那一帧 rect 可能是屏幕像素 2560×1440，算出球位 1220 整颗出屏（真机日志实证）。
                // 配色重建时沿用玩家拖过的位置（_ballPosKnown 已为 true），不重置。
                if (!_ballPosKnown)
                {
                    _ballPos = new Vector2(DesignW * 0.5f - BallEdgePad - BallSize * 0.5f, DesignH * 0.08f);
                    _ballPosKnown = true;
                }
                _ballPos = ClampBall(_ballPos);   // 分辨率变了重新夹进边界
                _ballRect.anchoredPosition = _ballPos;
                _ballDragging = false;

                // 三层保险，从下往上（12-15 精灵渲染空白的返修，配色自适应后保留）：
                //   ① 不透明兜底块：**永不加精灵**，纯色实心（跟随球底主题色），任何情况下都有看得见的球；
                //   ② 描边圈 + ③ 球底：叠圆精灵做造型，若精灵空白也让兜底块透出来而不是整块消失；
                //   ④「辅」字用主题墨色（深浅主题自动配，不会像固定米白那样隐形）。
                // 兜底块略小、描边略大，即使圆精灵全丢，也是一个带描边的主题色方块，绝不再"什么都没有"。
                var fallback = UiKit.MakeImage("OrbFallback", _ballRect, BallBody, false);
                // 12-15 真机"圆下藏方"：方块对角线 = 边长×1.414，只内缩 4px 时四角必然露出内切圆。
                // 按球径 16% 内缩（临界值 (1−1/√2)/2≈14.6%），方块整块藏进玉底圆里，不再露角。
                float inset = BallSize * 0.16f;
                UiKit.Stretch(fallback, inset, inset, inset, inset);   // 纯色实心，无 sprite —— 可见性最后防线
                // 12-16 去黑边：描边圈改浅玉色、不外扩。原深墨 BallRim 外扩 4px 会从
                // 贴图透明圆缘露出一圈黑边（用户反馈"黑色轮廓太多"）——贴图本身已是成品球，
                // 这层只做贴图读不到时的兜底浅边，绝不能再露黑。
                var rim = UiKit.MakeImage("OrbRim", _ballRect, BallInner, false);
                UiKit.Stretch(rim, 0f, 0f, 0f, 0f);
                if (sprite != null) rim.GetComponent<Image>().overrideSprite = sprite;
                // 球底（主题消息流底色，展开后面板同色）
                var body = UiKit.MakeImage("OrbJade", _ballRect, BallBody, true);
                UiKit.Stretch(body, 0f, 0f, 0f, 0f);
                if (sprite != null) body.GetComponent<Image>().overrideSprite = sprite;
                // 「玄玉印」内环：两层同心圆叠出细环——次要墨在外、球底色盖住中心，
                // 只留边缘一圈做"打磨边"。两层都是圆精灵 + 内缩方块兜底；
                // 精灵若失效也只是同心方块，不出"圆下藏方"，下面的实心兜底保住可见性。
                float ringIn = BallSize * 0.09f, coreIn = BallSize * 0.13f;
                var innerRing = UiKit.MakeImage("OrbInnerRing", _ballRect, BallInner, false);
                UiKit.Stretch(innerRing, ringIn, ringIn, ringIn, ringIn);
                if (sprite != null) innerRing.GetComponent<Image>().overrideSprite = sprite;
                var innerCore = UiKit.MakeImage("OrbInnerCore", _ballRect, BallBody, false);
                UiKit.Stretch(innerCore, coreIn, coreIn, coreIn, coreIn);
                if (sprite != null) innerCore.GetComponent<Image>().overrideSprite = sprite;
                // 「辅」字兜底：只在贴图没投/读不到时露出来（纯色兜底球上的深墨字）。
                // 贴图正常时下面这一层被 OrbSkin RawImage 完全盖住。
                var glyph = UiKit.MakeText("OrbGlyph", _ballRect, "辅", 22f, BallGlyph,
                                           TextAnchor.MiddleCenter, _font, false);
                UiKit.Stretch(glyph.rectTransform, 4f, 4f, 4f, 4f);
                // 12-16 四款自选贴图：最上层盖一张 RawImage，读盘走头像同款 LoadImage（真机验证）。
                // 贴图带透明圆边，铺满整个球矩形；读不到就跳过这层，露出上面的纯色兜底球+辅字。
                // 贴图 Texture2D 由 OrbSkin 缓存统一持有，RawImage 只借引用不负责销毁。
                // 单独 try：贴图出任何问题都不能把球整块带走（§七.37 每块单独 try）。
                try
                {
                    Texture2D skin;
                    if (OrbSkin.TryGet(_cfg.OrbStyle, out skin) && skin != null)
                    {
                        var skinGo = UiKit.Rect("OrbSkin", _ballRect);
                        skinGo.gameObject.AddComponent<CanvasRenderer>();
                        var raw = skinGo.gameObject.AddComponent<RawImage>();
                        raw.texture = skin;
                        raw.color = Color.white;
                        raw.raycastTarget = false;
                        UiKit.Stretch(skinGo, 0f, 0f, 0f, 0f);
                    }
                }
                catch (Exception e) { _log("[ui] 悬浮球贴图没贴上（露纯色兜底球）：" + e.Message); }
                // 未读红点（右上角，默认隐藏）
                _ballBadge = UiKit.MakeImage("OrbBadge", _ballRect, Badge, false);
                _ballBadge.anchorMin = _ballBadge.anchorMax = new Vector2(1f, 1f);
                _ballBadge.pivot = new Vector2(0.5f, 0.5f);
                _ballBadge.sizeDelta = new Vector2(12f, 12f);
                _ballBadge.anchoredPosition = new Vector2(-1f, -1f);
                if (sprite != null) _ballBadge.GetComponent<Image>().overrideSprite = sprite;
                _ballBadge.gameObject.SetActive(false);
                _log("[ui] 悬浮球已建（样式=" + OrbSkin.Normalize(_cfg.OrbStyle)
                     + "，精灵=" + UiKit.CircleSpriteSource
                     + "，兜底=纯色球），球位画布坐标=" + Mathf.RoundToInt(_ballPos.x) + ","
                     + Mathf.RoundToInt(_ballPos.y) + " scale=" + _ballRect.localScale.x.ToString("0.00")
                     + "，贴右边缘");
            }
            catch (Exception e) { _log("[ui] 悬浮球建失败（不影响面板）：" + e.Message); _ballRoot = null; }
        }

        /// <summary>标题行那条仿 Qoder 的上下文用量条：实心填充 = 已用，斜纹段 = 余量，
        /// 右侧文字「压缩上下文」，整条（含文字）可点。
        /// 分层照旧：条底比面板暗一档 + 描边，填充用墨色 —— 和 Qoder 一样一眼看出吃了多少。
        /// 建不上只是少了压缩入口，聊天不许被它带走（§七.37 每块单独 try）。</summary>
        private void BuildUsageBar(RectTransform panel)
        {
            try
            {
                var btn = UiKit.MakeButton("Usage", panel, UiKit.Shade(BgPanel, -0.14f), InkDark, "",
                                           _font, CompressClick, _log, 0);
                var rt = btn.GetComponent<RectTransform>();
                UiKit.BoxAt(rt, 262f, 20f, 128f, 18f);
                UiKit.Edge("Usage", rt, UiKit.Shade(BgPanel, -0.34f), 1.5f);
                _usageBtn = btn;
                var fill = UiKit.MakeImage("Fill", rt, InkDark, false);
                UiKit.BoxAt(fill, 2f, 2f, 0f, 14f);
                _usageFill = fill;
                // 斜纹余量：五条细斜线摆在填充段右侧，随水位挪窝。
                // 用"挪"不用"建/销"：Destroy 帧末生效，来回切会留幽灵叠影（§一.2）。
                // pivot 必须是中心：BoxAt 把 pivot 钉在左上角，绕角转 24° 会让整条斜线甩出框外
                //（真机「线条出圈」就是这个）。锚点也一并压到左上，让 anchoredPosition 就是中心坐标。
                var hatch = new List<RectTransform>();
                for (int i = 0; i < 5; i++)
                {
                    var s = UiKit.MakeImage("Hatch" + i, rt, InkSystem, false);
                    s.anchorMin = new Vector2(0f, 1f);
                    s.anchorMax = new Vector2(0f, 1f);
                    s.pivot = new Vector2(0.5f, 0.5f);
                    s.sizeDelta = new Vector2(2f, 14f);   // 14 = 条内高；转 24° 后占位 13.6，仍在框内
                    s.localEulerAngles = new Vector3(0f, 0f, 24f);
                    hatch.Add(s);
                }
                _usageHatch = hatch;
                _usageText = UiKit.MakeText("Lbl", rt, "压缩上下文", 14f, InkSystem,
                                            TextAnchor.MiddleLeft, _font, false);
                UiKit.BoxAt(_usageText.GetComponent<RectTransform>(), 136f, -3f, 130f, 24f);
                PaintUsage();
            }
            catch (Exception e) { _log("[ui] 记忆条建不上（聊天不受影响）：" + e.Message); }
        }

        private void PaintUsage()
        {
            if (_usageText == null) return;
            float pct = _usagePct < 0 ? 0f : Mathf.Clamp01(_usagePct / 100f);
            float w = 124f * pct;
            if (_usageFill != null) _usageFill.sizeDelta = new Vector2(w, 14f);
            if (_usageHatch != null)
            {
                // 间距按剩余段实算，挤不下五条就整组收起（挤成一团不如没有）。
                // 这里**不能**再走 BoxAt —— 它会把 pivot 改回左上角，斜线立刻又出圈。
                float room = 124f - w;
                float pitch = (room - 16f) / (_usageHatch.Count - 1f);
                bool show = _usagePct >= 0 && !_usagePending && pitch >= 8f;
                for (int i = 0; i < _usageHatch.Count; i++)
                {
                    var h = _usageHatch[i];
                    h.gameObject.SetActive(show);
                    if (show) h.anchoredPosition = new Vector2(12f + w + i * pitch, -9f);
                }
            }
            if (_usagePending) _usageText.text = "记忆整理中…";
            else _usageText.text = _usagePct < 0 ? "压缩上下文（—）" : "压缩上下文 " + _usagePct + "%";
            _usageText.color = _usagePending ? InkSystem : InkDark;
        }

        private void BuildSidebar(RectTransform panel, float bodyY, float bodyH)
        {
            RectTransform content;
            // 微信式三栏（journal 2026-12-13-分类栏微信式重排）：最左竖排分类导航 + 中间会话列。
            // 竖栏底部那两格（导入/新建）要避开钉在面板左下角的「☰」，所以只给到 bodyH - MenuClearH。
            // 会话列铺满整列、从竖栏右侧起步；「☰」仍浮在它上面，滚动内容底下垫了 MenuClearH（见 Rebuild）。
            if (_cats != null)
                _cats.Attach(panel, Gap, bodyY, RailW, bodyH - MenuClearH, _font, _theme);
            float listX = Gap + RailW + RailGap;
            ScrollBox("Sidebar", panel, BgSide, listX, bodyY, SideW, bodyH, out content);
            _menu.Attach(panel, _font, PanelW, PanelH);
            _sideContent = content;
        }

        private void BuildBody(RectTransform panel, float bodyY, float bodyH)
        {
            float x = Gap + RailW + RailGap + SideW + Gap;
            float w = PanelW - x - Gap;
            float inputBlock = InputH + ToolH + 8f;
            RectTransform view;
            ScrollBox("Stream", panel, BgSurface, x, bodyY, w, bodyH - inputBlock, out view);
            _streamContent = view;

            var toolRt = UiKit.Rect("Toolbox", panel);
            UiKit.BoxAt(toolRt, x, bodyY + bodyH - inputBlock + 4f, w, ToolH);
            _toolContent = toolRt;

            var inputRt = UiKit.Rect("InputRow", panel);
            float inputTop = bodyY + bodyH - InputH;
            UiKit.BoxAt(inputRt, x, inputTop, w, InputH);
            float chipX = w - 92f - 8f - ModelPicker.ChipW;
            _field = MakeField(inputRt, chipX - 8f);
            // 一屏只留一个实心主按钮 = 「发送」：绿色 + 厚一档的下沿。
            // 其它按钮（动作、档位、☰）全走次级描边，谁都不该和它抢"这一步该点什么"。
            var send = UiKit.MakeButton("Send", inputRt, BgAccent, InkDark, "发送", _font, SendInput, _log, 2);
            var sendRt = send.GetComponent<RectTransform>();
            sendRt.anchorMin = new Vector2(1f, 0f);
            sendRt.anchorMax = new Vector2(1f, 1f);
            sendRt.pivot = new Vector2(1f, 0.5f);
            sendRt.anchoredPosition = new Vector2(0f, 0f);
            sendRt.sizeDelta = new Vector2(92f, -8f);

            // 档位这块单独 try：它用到的控件（Slider 等）在这个 IL2CPP 包里能不能现造，
            // 我只有实机知道。建不上只是没得换模型，不能把整个聊天面板带走。
            try
            {
                _picker = new ModelPicker(_link.Send, Note, _log, _font);
                _picker.Attach(panel, inputRt, chipX, inputTop, x + w);
                _picker.Npc = _active ?? "";
            }
            catch (Exception e)
            {
                _picker = null;
                _log("[ui] 模型档位建不上（聊天不受影响）：" + e.Message);
            }

            // 赠送：选物面板浮在聊天区上，附件胶囊贴在输入栏上方。单独 try，建不上只是没得送。
            try
            {
                _giftPicker = new GiftPickerPanel(panel, _font, _theme, _log,
                    delegate { _giftAttach?.Refresh(_giftPicker); _dirty = true; },
                    delegate { _giftAttach?.Hide(); });
                _giftAttach = new GiftAttachPreview(panel, x, inputTop - 30f, w, _font, _theme, _log,
                    delegate
                    {
                        if (_giftPicker != null) _giftPicker.ClearDraft();
                        _giftAttach?.Hide();
                    });
            }
            catch (Exception e)
            {
                _giftPicker = null;
                _giftAttach = null;
                _log("[gift] 选物面板建不上（其它聊天功能不受影响）：" + e.Message);
            }
        }

        /// <summary>能滚的一块：底板 + ScrollRect + viewport（必须显式带 CanvasRenderer 才画得出来）。</summary>
        private RectTransform ScrollBox(string name, Transform parent, Color bg,
                                        float x, float y, float w, float h, out RectTransform content)
        {
            var box = UiKit.MakeImage(name, parent, bg, true);
            UiKit.BoxAt(box, x, y, w, h);

            var scrollGo = UiKit.Rect("Scroll", box);
            UiKit.Stretch(scrollGo, 4f, 4f, 4f, 4f);
            // 透明命中板：ScrollRect 自己那块没有图形，指针落在气泡之间/列表下方的空处时
            // 事件冒泡不到它 —— 滚轮和拖拽只在"正好压在字上"才有效。左栏和消息流同一条路修。
            scrollGo.gameObject.AddComponent<CanvasRenderer>();
            var catcher = scrollGo.gameObject.AddComponent<Image>();
            catcher.sprite = null;
            catcher.color = new Color(0f, 0f, 0f, 0f);
            catcher.raycastTarget = true;
            var scroll = scrollGo.gameObject.AddComponent<ScrollRect>();
            scroll.horizontal = false;
            scroll.vertical = true;
            scroll.movementType = ScrollRect.MovementType.Clamped;
            scroll.scrollSensitivity = 30f;

            var viewport = UiKit.Rect("Viewport", scrollGo);
            UiKit.Stretch(viewport, 0f, 0f, 0f, 0f);
            viewport.gameObject.AddComponent<CanvasRenderer>();
            viewport.gameObject.AddComponent<RectMask2D>();

            var c = UiKit.Rect("Content", viewport);
            c.anchorMin = new Vector2(0f, 1f);
            c.anchorMax = new Vector2(1f, 1f);
            c.pivot = new Vector2(0.5f, 1f);
            c.sizeDelta = new Vector2(0f, 0f);
            c.anchoredPosition = Vector2.zero;
            // 见 UiKit.MakeScroll 同一条：viewport 留 null，PinStreamScroll 的"别拽回去"永远走空分支
            scroll.viewport = viewport;
            scroll.content = c;
            content = c;

            if (name == "Stream") _streamScroll = scroll;
            // 一圈比底板深两档的边 + 细滚动条：前者回答"这块区域到哪为止"，
            // 后者回答"下面还有没有"。少了这两样，玩家会以为会话只有屏上这几条。
            UiKit.Edge(name, box, UiKit.Shade(bg, -0.24f), 1.5f);
            UiKit.Bar(name, viewport, scroll, new Color(0f, 0f, 0f, 0.05f), InkSystem);
            return scrollGo;
        }

        private InputField MakeField(Transform parent, float w)
        {
            var field = UiKit.MakeInput("Input", parent, "说点什么…（回车发送）",
                                        Color.white, _font, delegate(string s) { _input = s; }, _log, 16f);
            UiKit.BoxAt(field.GetComponent<RectTransform>(), 0f, 0f, w, InputH);
            return field;
        }

        private void EnsureEventSystem()
        {
            try
            {
                if (EventSystem.current != null) return;   // 游戏自己那份能用，就别抢
                var es = new GameObject("AIWordEventSystem");
                es.AddComponent<EventSystem>();
                es.AddComponent<StandaloneInputModule>();
                _log("[ui] 游戏没有 EventSystem，自建一个（按钮才吃点击）");
            }
            catch (Exception e) { _log("[ui] EventSystem 建不上，按钮点了没反应：" + e.Message); }
        }

        // ---- 排 ----
        private void Rebuild()
        {
            if (_sideContent == null) return;
            float rebuildT0 = Time.realtimeSinceStartup;
            // 重建前停在哪儿，决定重建后要不要贴底。_dirty 每来一段字、每 15 秒一次名单重报都会置真，
            // 无条件贴底 = 玩家正往上翻历史就被拽回去，还顺手 StopMovement 掐掉正在滑的惯性。
            bool stick = _stickBottom || _streamScroll == null
                         || _streamScroll.verticalNormalizedPosition <= 0.02f;
            _stickBottom = false;
            Clear(_sideContent);
            Clear(_streamContent);
            Clear(_toolContent);
            _streamBox = null;   // 子对象全毁了，之前记的那个气泡位置不作数（重画时重新认领）

            float sy = 0f;
            int shown = Math.Min(_order.Count, SideRows);
            // SideRow 返回的是"这一行占到的下沿"，别再叠一次行高：叠了每位之间就多出一个
            // 空心，实机看到的就是「为什么每个人中间都隔了这么大的空间」。4 = 行间距。
            for (int i = 0; i < shown; i++)
            {
                string who = _order[i];
                // 分类筛选：当前选中分类下不在册的人不画（"全部"恒真，名单没到也不藏人）
                if (_cats != null && !_cats.Keep(who)) continue;
                sy = SideRow(who, sy) + 4f;
            }
            if (_npcNote.Length > 0)
            {
                var note = UiKit.MakeText("NpcNote", _sideContent, _npcNote, 13f, InkSystem,
                                         TextAnchor.UpperLeft, _font, false);
                UiKit.BoxAt(note.GetComponent<RectTransform>(), 10f, sy + 6f, SideW - 32f, 40f);
                sy += 46f;
            }
            // 垫 44：浮在左下角的「☰」要能滚开最后一位，否则滚到底也点不到那个人。
            _sideContent.sizeDelta = new Vector2(0f, Mathf.Max(sy + MenuClearH, 1f));

            List<Block> stream = _active == null ? new List<Block>() : Stream(_active);
            float y = 0f;
            bool more; _histMore.TryGetValue(_active ?? "", out more);
            if (more)
            {
                // 库里还有更早的：给个口子，点了往流头部前插一页（微信"查看更早的消息"）。
                // 12-19 用户："能看的历史太少了" —— 不再只画最近 14 条（旧窗口删了），
                // 流里的全画；更早的靠这个按钮一页页往头里插（插进来的也立刻看得见）。
                var earlier = UiKit.MakeButton("Earlier", _streamContent, BgTool, InkDark,
                                               "加载更早的消息", _font, delegate { LoadEarlier(); }, _log, 0);
                UiKit.BoxAt(earlier.GetComponent<RectTransform>(), 0f, 0f, 180f, 30f);
                y += 38f;
            }
            string streamNpc = _active ?? "";
            for (int i = 0; i < stream.Count; i++) y = Bubble(stream[i], y, streamNpc) + 8f;
            // 刚重建完整屏，增量已经画在里面了，快路径等下一段字再启动
            _streamDirty = false;
            _hint.text = _font == null ? "没找到中文字体，界面显示不出来 —— 详见游戏日志 [font]" : "";
            float aw = _streamContent.rect.width > 10f ? _streamContent.rect.width : 700f;
            if (_npcThinking && _active == _streamNpc)
            {
                // 小一号、淡一档：它是"正在发生"的旁注，不许和刚说完的话抢视线
                var th = UiKit.MakeText("Thinking", _streamContent, "对方正在输入…", 13f, InkSystem,
                                       TextAnchor.UpperLeft, _font, false);
                UiKit.BoxAt(th.GetComponent<RectTransform>(), 2f, y, aw - 4f, 20f);
                y += 26f;
            }
            _streamContent.sizeDelta = new Vector2(0f, Mathf.Max(y + 10f, 1f));   // 最后一条别贴着框线
            if (stick && _streamScroll != null)
            {
                _streamScroll.verticalNormalizedPosition = 0f;
                _streamScroll.StopMovement();
            }
            PaintUsage();

            float tx = 0f;
            for (int i = 0; i < _actionLabels.Count && i < ToolBtns; i++)
            {
                string key = _actionKeys[i];
                var b = UiKit.MakeButton("Act" + i, _toolContent, BgTool, InkDark, _actionLabels[i], _font,
                                         delegate { RunAction(key); }, _log, 0);   // 动作是次要按钮：别和「发送」抢视线
                UiKit.BoxAt(b.GetComponent<RectTransform>(), tx, 4f, 96f, ToolH - 8f);
                tx += 102f;
            }
            LogGeom();
            // 重建后滚动位置常被我们改过（贴底/保持）——别把这下当成"玩家在滚"（Tick 的滚动让路）
            _scrollSeenPos = -1f;
            // 12-19 诊断：历史全画之后一次重建多贵，打出来才知道还卡不卡（只报 >40ms 的）。
            float rebuildCost = Time.realtimeSinceStartup - rebuildT0;
            if (rebuildCost > 0.04f)
                _log("[ui] Rebuild " + _active + " 流 " + stream.Count + " 块耗时 "
                     + Mathf.RoundToInt(rebuildCost * 1000f) + "ms");
        }

        /// <summary>首排把几何量出来打进日志：真机要点按钮验证时坐标得有出处，不能靠肉眼估。
        /// 面板左上角的屏幕像素（原点左上角）+ 缩放，之后任何设计坐标 (dx,dy) 就是 (left+dx*s, top+dy*s)。</summary>
        private void LogGeom()
        {
            if (_geomLogged || _panel == null || _canvas == null) return;
            _geomLogged = true;
            try
            {
                Canvas.ForceUpdateCanvases();
                Vector2 c = RectTransformUtility.WorldToScreenPoint(UiCamera(), _panel.position);
                float s = _canvas.scaleFactor;
                _log("[ui] 几何 屏幕=" + Screen.width + "x" + Screen.height + " scale=" + s.ToString("0.00")
                     + " 面板=" + Mathf.RoundToInt(PanelW * s) + "x" + Mathf.RoundToInt(PanelH * s)
                     + " 面板左上角(原点左上角)="
                     + Mathf.RoundToInt(c.x - PanelW * s * 0.5f) + ","
                     + Mathf.RoundToInt(Screen.height - (c.y + PanelH * s * 0.5f)));
            }
            catch (Exception e) { _log("[ui] 几何日志失败：" + e.Message); }
        }

        private float SideRow(string npc, float y)
        {
            // 分层口径（玩家原话「按钮不能和背景混合」）：会话列底板 0.89，未选中的行**比底板亮一档**，
            // 选中的行直接抬到界面白 + 左边一条 3 像素的强调色竖条。
            // 上一版未选中行的底色只比底板高 0.03，肉眼等于没有 —— 列表看起来就是一整片灰板。
            bool on = npc == _active;
            var row = UiKit.MakeImage("Row" + y, _sideContent,
                                      on ? BgSurface : UiKit.Shade(BgSide, 0.07f), true);
            UiKit.BoxAt(row, 0f, y, SideW - 12f, SideRowH);
            var btn = row.gameObject.AddComponent<Button>();
            btn.targetGraphic = row.GetComponent<Image>();
            UiKit.Hover(btn, _log);
            UiKit.Edge("Row", row, on ? UiKit.Shade(BgSurface, -0.26f) : new Color(0f, 0f, 0f, 0.07f), 1.5f);
            if (on) UiKit.Accent("Sel", row, BgAccent, 3f);
            string captured = npc;
            UiKit.Click(btn, delegate { OpenChat(captured); }, _log);

            // 微信口径：头像在行首。有脸贴图，没脸首字占位（不画别人的脸）。已故者头像灰化。
            string nm; _names.TryGetValue(npc, out nm);
            bool npcDead = _dead.Contains(npc);
            Avatar(npc, nm, 6f, 6f, 46f, row, npcDead);

            var nameRt = UiKit.MakeText("Name", row, Label(npc) + (npcDead ? " · 已故" : ""),
                                        15f, InkDark, TextAnchor.UpperLeft, _font, false);
            UiKit.BoxAt(nameRt.GetComponent<RectTransform>(), 58f, 6f, row.sizeDelta.x - 108f, 22f);

            string preview; _previews.TryGetValue(npc, out preview);
            if (string.IsNullOrEmpty(preview))
            {
                string rel;
                _relations.TryGetValue(npc, out rel);
                preview = string.IsNullOrEmpty(rel) ? "" : rel;   // 没聊过的人，副标题写关系
            }
            var prevRt = UiKit.MakeText("Preview", row, preview ?? "", 13f, InkSystem,
                                       TextAnchor.UpperLeft, _font, false);
            UiKit.BoxAt(prevRt.GetComponent<RectTransform>(), 58f, 30f, row.sizeDelta.x - 72f, 22f);

            int unread; _unread.TryGetValue(npc, out unread);
            if (unread > 0)
            {
                var badge = UiKit.MakeImage("Badge", row, Badge, false);
                UiKit.BoxAt(badge, row.sizeDelta.x - 44f, 8f, 34f, 22f);
                var num = UiKit.MakeText("N", badge, unread > 99 ? "99+" : unread.ToString(), 13f,
                                        Color.white, TextAnchor.MiddleCenter, _font, false);
                UiKit.Stretch(num.GetComponent<RectTransform>(), 0f, 0f, 0f, 0f);
            }
            return y + SideRowH;
        }

        /// <summary>画一个块，返回它占到的下一个 y。npcId = 当前对话对象（stream 整体就是这一个人的），
        /// Block 线格式里没有这个字段，别加。</summary>
        private float Bubble(Block b, float y, string npcId)
        {
            string text = Line(b);
            bool mine = b.Side == "player";
            bool system = b.Role == "row" || b.Side == "system";
            float avail = _streamContent.rect.width > 10f ? _streamContent.rect.width : 700f;

            if (system)
            {
                var t = UiKit.MakeText("Sys" + y, _streamContent, text, 14f, InkSystem,
                                       TextAnchor.UpperCenter, _font, true);
                UiKit.BoxAt(t.GetComponent<RectTransform>(), 0f, y, avail, RowH);
                return y + RowH + 4f;
            }

            // 微信口径：头像贴流边缘（NPC 左、玩家右），气泡让出 48px。系统行不占。
            const float avGap = 48f, avSize = 40f;
            float lane = avail - avGap;
            int per = Mathf.Max(8, Mathf.FloorToInt((BubbleMaxW - 2 * BubblePad) / 17f));
            string[] lines = Wrap(text, per);
            float h = lines.Length * RowH + 2 * BubblePad;
            // 礼物卡片要画一行物品图标：高度在气泡建好之前就要算进去，否则图标会压在状态字上。
            int giftIcons = (b.Role == "card" && b.Items.Count > 0) ? Mathf.Min(b.Items.Count, GiftIconMax) : 0;
            float iconRowH = giftIcons > 0 ? GiftIconH + 6f : 0f;
            h += iconRowH;
            float w = Mathf.Min(Mathf.Min(BubbleMaxW, lane), MaxLine(lines) * 17f + 2 * BubblePad);
            // NPC 送来的礼（非玩家侧、待定夺）卡上有「收下 / 谢绝」两个按钮，短名字的卡也要放得下
            if (b.Role == "card" && !mine && b.GiftStatus == "pending" && !string.IsNullOrEmpty(b.GiftId))
                w = Mathf.Max(w, 176f);
            float x = mine ? avail - avGap - w : avGap;
            string nm; _names.TryGetValue(npcId ?? "", out nm);
            Avatar(mine ? "player" : npcId, mine ? "我" : nm, mine ? avail - avSize : 0f, y, avSize,
                   _streamContent, !mine && _dead.Contains(npcId ?? ""));

            // 气泡要吃射线：底板挡住了它下面的游戏界面，但气泡之间/气泡本身若是不命中的洞，
            // 滚轮和点击就会从这些洞里漏到背后的游戏列表上（玩家说的"面板也在动、游戏也在动"）。
            var bg = mine ? BgMine : BgTheirs;
            var box = UiKit.MakeImage("B" + y, _streamContent, bg, true);
            UiKit.BoxAt(box, x, y, w, h);
            if (ReferenceEquals(b, _streamBlock))
            {
                // 认下这个气泡：后面的增量只就地长它，不必每来一段字重建整屏
                _streamBox = box; _streamBoxY = y; _streamAvail = avail; _streamMine = mine;
            }
            for (int i = 0; i < lines.Length; i++)
            {
                var line = UiKit.MakeText("T" + i, box, lines[i], 16f, UiKit.InkOn(bg),
                                          TextAnchor.UpperLeft, _font, true);
                UiKit.BoxAt(line.GetComponent<RectTransform>(), BubblePad, BubblePad - 3f + i * RowH,
                            w - 2 * BubblePad, RowH);
            }
            if (b.Role == "card")
            {
                // 图标行：文字下方一排物品小图。图标键随明细透传过来，这里按 icon 查内存
                // Sprite，查不到退品质色首字 —— 和选物面板同一套视觉语言。
                if (giftIcons > 0)
                    DrawGiftIcons(box, b, lines.Length, GiftIconH);
                var st = UiKit.MakeText("GiftState", box, GiftStatusText(b.GiftStatus), 12f,
                                       InkSystem, TextAnchor.MiddleLeft, _font, false);
                UiKit.BoxAt(st.GetComponent<RectTransform>(), BubblePad, h - 24f, w - 2 * BubblePad, 18f);
                if (mine && b.GiftStatus == "pending" && !string.IsNullOrEmpty(b.GiftId))
                {
                    string gid = b.GiftId;   // 闭包钉住这一张卡，别让重建后所有按钮都指向最后一张
                    var recall = UiKit.MakeButton("Recall", box, BgTool, InkDark, "撤回", _font,
                        delegate
                        {
                            GiftCards.Recall(gid);
                            Note(npcId, "这份礼已撤回，物品没有转移。");
                            _log("[gift] 玩家撤回 " + gid);
                            // 同步给大脑：撤回可能落在 NPC 那轮还没说完的 1~2 秒里，
                            // 大脑收到后会把那句"收下"撤掉、按撤回重说（否则嘴上收下、东西却没动）。
                            bool told = _link.Send(Protocol.GiftRecall(npcId, gid));
                            _log("[gift] 撤回已同步给大脑 " + gid + (told ? "" : "（没连上，没发出去）"));
                        }, _log, 0);
                    UiKit.BoxAt(recall.GetComponent<RectTransform>(), w - 60f, h - 24f, 48f, 18f);
                }
                else if (!mine && b.GiftStatus == "pending" && !string.IsNullOrEmpty(b.GiftId))
                {
                    // NPC 送来的礼：玩家自己定夺（和玩家送礼那张卡同一套卡、同一套结算帧）。
                    string gid = b.GiftId;
                    var take = UiKit.MakeButton("GiftTake", box, BgAccent, InkDark, "收下", _font,
                        delegate { AnswerNpcGift(npcId, gid, true); }, _log, 0);
                    UiKit.BoxAt(take.GetComponent<RectTransform>(), w - 116f, h - 24f, 48f, 18f);
                    var pass = UiKit.MakeButton("GiftPass", box, BgTool, InkDark, "谢绝", _font,
                        delegate { AnswerNpcGift(npcId, gid, false); }, _log, 0);
                    UiKit.BoxAt(pass.GetComponent<RectTransform>(), w - 62f, h - 24f, 48f, 18f);
                }
            }
            return y + h + 6f;
        }

        /// <summary>礼物卡片的一排物品图标。图标键走 PropsIconLoader.ByIcon（内存 Sprite），
        /// 失败退品质色首字块，绝不留空 —— 和选物面板同一套降级口径。</summary>
        private void DrawGiftIcons(RectTransform box, Block b, int textLines, float size)
        {
            float y = BubblePad - 3f + textLines * RowH;
            for (int k = 0; k < b.Items.Count && k < GiftIconMax; k++)
            {
                Item it = b.Items[k];
                float x = BubblePad + k * (size + 6f);
                var host = UiKit.Rect("GIcon" + k, box);
                UiKit.BoxAt(host, x, y, size, size);

                // 降级底层：品质色块 + 首字（Sprite 命中后被上层盖住，不影响）。
                Color gradeColor = GiftGradeColor(it.Grade);
                var fb = UiKit.MakeImage("GBg", host, gradeColor, false);
                UiKit.Stretch(fb, 0f, 0f, 0f, 0f);
                var ch = UiKit.MakeText("GCh", fb,
                    it.Name.Length > 0 ? it.Name.Substring(0, 1) : "?", 18f,
                    UiKit.InkOn(gradeColor), TextAnchor.MiddleCenter, _font, false);
                UiKit.Stretch(ch.GetComponent<RectTransform>(), 0f, 0f, 0f, 0f);

                Sprite sp = PropsIconLoader.ByIcon(it.Icon, _log);
                if (sp != null)
                {
                    var img = UiKit.MakeImage("GSprite", host, Color.white, false);
                    UiKit.Stretch(img, 0f, 0f, 0f, 0f);
                    img.GetComponent<Image>().sprite = sp;
                }
            }
        }

        private Color GiftGradeColor(int grade)
        {
            return Color.Lerp(BgSurface, BgAccent, Mathf.Clamp01(grade / 6f));
        }

        private static string GiftStatusText(string state)
        {
            switch (state)
            {
                case "accepted": return "已收下";
                case "returned": return "已退回";
                case "recalled": return "已撤回";
                case "expired": return "已过期退回";
                default: return "待领取";
            }
        }

        private string Line(Block b)
        {
            var sb = new System.Text.StringBuilder();
            foreach (var it in b.Items)
            {
                if (sb.Length > 0) sb.Append(' ');
                sb.Append(it.Label);
            }
            string head = b.Text ?? "";
            // 礼物卡片的正文已经带了物品名（大脑的 gift 渲染器写好的「赠送：…」），
            // 再把 items 并一遍就成了「赠送：灵石×300｜灵石×300」——卡片不并。
            if (sb.Length > 0 && b.Role != "card") head = head.Length == 0 ? sb.ToString() : head + "｜" + sb;
            if (b.Role == "media") head = "[图片] " + head;
            if (b.Role == "card") head = "[礼物] " + head;
            if (b.Role == "unknown") head = "! " + head;
            return head;
        }

        private static int MaxLine(string[] lines)
        {
            int m = 0;
            foreach (var s in lines) m = Mathf.Max(m, s.Length);
            return m;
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

        private void RefreshStatus()
        {
            if (_status == null) return;
            string s = (_link.IsUp ? "" : "⚠ ") + _link.Status;
            if (s == _lastStatus) return;
            _lastStatus = s;
            _status.text = s;
            _status.color = _link.IsUp ? InkSystem : Badge;
        }

        private static string[] Wrap(string text, int perLine)
        {
            if (string.IsNullOrEmpty(text)) return new[] { "" };
            var parts = text.Split('\n');
            var outLines = new List<string>();
            foreach (var p in parts)
            {
                if (p.Length <= perLine) { outLines.Add(p); continue; }
                for (int i = 0; i < p.Length; i += perLine)
                    outLines.Add(p.Substring(i, Math.Min(perLine, p.Length - i)));
            }
            return outLines.ToArray();
        }
    }
}
