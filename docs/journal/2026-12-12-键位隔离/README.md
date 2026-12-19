# 2026-12-12 · 键位隔离：打字时游戏还在收键

## 现象

实机第一次连上通讯录后（`[npc] 采集 3 人`、左列有真名），玩家报：
**「按键冲突了，应该是没有隔绝在玩家打字的时候键位的其他功能」** ——
在面板输入框里打字，WASD / 背包 / ESC 这些游戏键位照样生效，字打一半人就跑了。

## 为什么我们拦不住（现在的形状）

面板是**自建 ScreenSpaceOverlay Canvas**，游戏那侧完全不知道有这么个窗。
而 `鬼谷八荒` 收键前是问自己的 UIMgr「有没有窗开着」——参考项目把面板交给 `g.ui.OpenUI` 托管，
于是"打字时不动人物"是白捡的。我们没走那条，所以：

- 我们自己读的键（F7 / 回车）——**在控制之内**，本轮修。
- 游戏直接读 `Input` 的键（移动、背包、技能）——**必须先知道那个判定方法叫什么**才能挂精准补丁。
  瞎猜方法名 = 规则 4 禁止的裸猜字段。

## 本轮做了什么

- `Painter` 记下「此刻有没有焦点在我们自己的输入框上」（`IsTyping`，每帧 `Tick` 刷一次，
  用 `GetComponentsInChildren<InputField>` 扫，覆盖输入行 + 模型面板那四个框）。
  il2cpp 那层只有数组版重载，吃 `List<T>` 的签名不存在——编译期撞过一次。
- **ESC 先退我们的框**（`Blur()`）：焦点留在看不见的框上，键位归属就说不清了。
  收起面板时也一并 Blur。
- 新增 `csharp/GameAdapter/InputGateProbe.cs`：**一次性、只读**，把
  `g.ui` 的类型名 + 「无参返回 bool」的候选方法名 + 集合成员（含当前数量）+
  `EventSystem.current.currentSelectedGameObject` 打进 `[gate]` 日志。
  一个补丁都不挂、一个字段都不写。`g.ui` 探不到时放回一次性标记（最多试 5 次），
  因为主界面"还没到"≠"没有"。
- 顺手把 `[npc] 采集` 那行日志的一个混数拆成三个：**死者取不到真身 / 重复 / 含自己或空**。
  上轮把三者记成同一个数，真机就分不出是链断了还是人死了。

## 真机第一轮 `[gate]`（已部署 efb23d24，进存档实测）

```
[gate] 焦点：EventSystem 里没有选中对象
[gate] g.ui 类型：UIMgr（Assembly-CSharp）
[gate] 无参 bool 候选：（无），另有 0 个没带关键词
[gate] 集合成员：allUI:Dictionary`2=1 allLayer:Il2CppReferenceArray`1=8 curCloseUI:List`1=0
[npc] 采集 3 人（死者取不到真身 6、重复 9、含自己/空 0，好友簿命中）
```

四条结论：

1. **反射能摸到 `UIMgr`**（`Assembly-CSharp`），这条链在。
2. **判定不是无参谓词** —— `UIMgr` 上一个无参 bool 方法都没有。上一版的过滤条件写窄了，
   已改成"返回 bool 的全部方法 + 参数签名"。
3. **`allUI` 就是那张登记表**（此刻 1 项）。参考项目 `AbChatPanel.cs:167-172` 那条事故原话：
   `OpenUI` 登记"打开中"后若绕过关窗契约直接 Destroy，**登记项泄漏 → 世界输入被门控、人物动不了**。
   这句反过来就是我们要的开关：**让 `allUI` 在打字时非空，世界键位自然被挡**。
4. 拆开后的采集数说明链是好的：`含自己/空 0` 表示九容器没有空串，`死者 6 / 重复 9` 才是之前的混数。

## 两条候选路（下一轮按采样选）

- **A 借登记表**：打字时往 `allUI` 塞一项、结束时**保证摘掉**。零 Harmony、零预制体。
  风险 = 参考项目那条泄漏事故：崩溃/断连时残留 → 人物永久动不了。要靠"每帧核对 + 面板收起/
  断开/Destroy 都摘"三处兜，且**键类型必须对**（塞错类型 → 游戏遍历 `allUI` 时长空引用崩）。
- **B 补判据**：找到真在收键前被调用的那个方法，Harmony 前置成「原值为真 或 `Painter.IsTyping`」。
  可回退、不碰登记表，但要先把方法名锁死。

**都不做**：整窗 `OpenUI` 托管自建 Canvas —— 预制体注入 + AB 资源那一套不是这一步的量级。

## 下一轮（要 [gate] 日志才能做）

拿到候选方法名后，用 Harmony 把「游戏判定是否有窗打开」改成「原值为真 **或** `Painter.IsTyping`」。
**不走整窗托管**：`OpenUI` 漏配一次 `CloseUI` 就永久冻死世界输入（参考项目 R1），
而"打字时才屏蔽"这个判据我们每帧都知道，补丁是**可回退**的。
按规则 5，补丁要单独 try，挂不上只留一行日志，不能带走面板。

## 验到哪

- `python -m pytest tests -q` → **89 条全过**。
- `dotnet build -c Release`（双手 + harness）→ 0 警告 0 错误。

## 没验的

- 这一版对"打字时人物乱走"**没有任何实际抑制** —— 只把判据取到，A/B 两条路都还没落。
- ESC 退框、收起面板后焦点是否真清干净 —— 没截图看过。
- 拆开的三个 npc 计数会不会出现"死者 0 但名单只有 3"这种解释不了的组合 —— 等真机。

## 第二轮实测：0 行 `[gate]` —— 是我把探针挂错了地方

部署 `0057d8ec` 后开背包再关掉，日志里 `[gate]` **一行都没有**，而且这轮连 `[npc] 采集` 都没有。
末尾一行 `[ui] 面板收起` 说清了原因：面板默认是开着的，玩家进存档按 F7 是**收起**，
而 `TryScanNpcs()` 第一句就是 `if (!_open || !_link.IsUp) return;` —— 我把键位探测挂在通讯录扫描里，
于是"面板关着"就把诊断一起关掉了。`[ui] 通讯录收到 3 条` 来自大脑 boot 的旧快照回放，不是真采到的人。

两个缺陷，都不是游戏的：

1. **探测的开关选错了**：键位归属和面板开合、大脑连线没有半点关系。改成 `Tick()` 里一条独立的 3 秒节流。
2. **空结果静默**（违反规则 6）：`Collect()` 返回 null 时只改了 `_npcNote`，一行日志都没有，
   所以"世界没就绪"和"扫描根本没跑"在日志里长得一模一样。补一条状态翻转时打一次：
   `[npc] 世界还没就绪（g.world/playerUnit/relationData 有一条不通）→ 通讯录留空`。

顺带把采样改了形状：不再定间隔刷，而是**只在 UIMgr 的 bool 成员翻动时**打一句
`[gate] 变化 N/12：旧 → 新`，另加一行 `[gate] 基线：…`。要看的是"开背包那一下谁翻了"，
定间隔刷反而对不出来。

验证：`dotnet build -c Release`（双手 + harness）0 警告 0 错误、89 测试全过。
下一轮进存档**不用开面板**，只要站着开一下背包再关掉，`[gate]` 的基线与变化就该出现。

## 第三轮实测（`9dabfc51`）：判定不在 UIMgr 上，登记表是 `Dictionary<string, List<…>>`

（先记一笔我自己的错：上一轮我读日志读到的是**没刷完的半截**，因而误报"0 行 `[gate]`"。
文件再读一次有 54 行。日志边写边读要按大小/时间戳判稳，不能读一次就下结论。）

真机数据：

```
[gate] g.ui 类型：UIMgr（Assembly-CSharp）
[gate] UIMgr 返回 bool 的方法：Equals(Object) Equals(Object)
[gate] UIMgr 的 bool 成员：（无）
[gate] allUI：共 2 项；键类型=System.String → List`1
[gate] 基线：allUI=2
[gate] 变化 1/12：allUI=2 → allUI=5      ← 开背包那一下
[gate] 变化 2/12：allUI=5 → allUI=1      ← 关掉
[gate] 变化 3/12：allUI=1 → allUI=2 …（1↔5 之间来回）
```

三条结论，把 A/B 两条路的可行性直接改写了：

1. **B 路（补 UIMgr 的谓词）此路不通** —— `UIMgr` 上**没有任何 bool 字段**，返回 bool 的方法只有
   继承来的 `Equals`。"该不该收世界输入"不是 UIMgr 的一句话，判定在**收键那位自己**的 Update 里。
   已加一段类型扫描：按名字捞 `Assembly-CSharp` 里含 Input/Hotkey/Keyboard 的类型。
2. **A 路要的值不是字符串** —— `allUI` 是 `Dictionary<string, List<…>>`：键=窗名，值=**该窗的实例列表**。
   想自己塞一项，值必须是游戏认得的对象；塞空列表或错类型 → 游戏遍历时长空引用崩。
   所以"塞一项"不安全，"开一个真窗"又要预制体 —— **A 路比原估的贵**。
3. **数量确实是开合窗的镜像**（1↔5 跟着背包翻），说明"有没有窗开着"这件事本身是可信的；
   缺的那一环是**窗名**：上一版只报了数量，`Keys` 属性在 il2cpp 下当 IEnumerable 用没取到名字。
   已改成走 `GetEnumerator + Current.Key`，并把 Watch 的采样从"数量"换成"**窗名集合**"——
   下一轮日志会直接写出"开背包时多出来的是哪个名字"。

拿到窗名之后可选：给 `allUI` 里那个真窗实例列表照葫芦加一项（值类型确认安全才做），
或者拿类型扫描的结果锁定收键者、补丁它的 Update。两个都要真机数据说话，不猜。

验证：`dotnet build -c Release` 0 警告 0 错误（含 A 路死代码清理）。仍未验到实际屏蔽。

## 第四轮实测（`ee07412e`）：判据找到了 —— `InputSDK.GetKey/GetKeyDown/GetKeyUp(InputButton)`

修完自己那两个探针缺陷（`MoveNext` 判反、`GetTypes()` 整批抛）之后，这一轮拿到了决定性的三行：

```
[gate] allUI：共 2 项：[LoadingBigCacheFix] [LoadingBig]；键类型=System.String → List`1（值的元素类型=UIBase）
[gate] 名字含 Input/Hotkey 的类型：PadInput InputMgr InputButton ImmortalSkillInput UnitInputCtrl
       UnitPlayerInputCtrl InputBase InputHandShank InputSDK UIGetInputKey …
[gate] InputSDK 的 bool 方法：GetKey(InputButton) GetKeyDown(InputButton) GetKeyUp(InputButton) …
[gate] 变化：allUI=MapMain,LoadingBig → allUI=MapMain,Mask,PlayerInfo → allUI=SkyTip,MapMain,PlayerInfo
```

三条各自把一条路判死或判活：

- **A 路（往 `allUI` 塞一项）判死**：值是 `List<UIBase>`，要的是**真窗实例**。塞空列表或错类型
  = 拿游戏自己的遍历代码去赌 NRE。开一个真窗又牵扯预制体 + AB 注入，不是这一步的量级。
- **B 路（补 UIMgr 谓词）判死**：`UIMgr` 上没有 bool 字段，返回 bool 的方法只有继承来的 `Equals`。
- **C 路（补取键出口）判活**：`InputSDK` 上正好三个 bool 方法 `GetKey/GetKeyDown/GetKeyUp(InputButton)`
  —— 这就是游戏读键盘的统一出口。在这里「焦点在我们的输入框 → 返回 false」，
  比去改 `UnitInputCtrl` / `MapMain` 各自的 Update 面小得多，且**可撤销**。

## 落地的东西（`csharp/GameAdapter/InputMutePatch.cs`）

- 只吃「单个 `InputButton` 参数、返回 bool」这一形的三个重载，别的重载不动（多改一处多一处风险）。
- **类型仍走反射**：`InputSDK` 从 `g` 所在那个 `Assembly-CSharp` 里按名字找，不引编译期引用 ——
  游戏改名最坏是"补丁不装 + 一行 `[gate]` 日志"，不是整个面板起不来（规则 4）。
- 每个补丁**单独 try**（规则 5），装了几个 / 哪个失败都有日志（规则 6）。
- 判据只有一个来源：`Runtime.IsTyping` ← `Painter.IsTyping`（每帧扫一次焦点）。
- `Runtime.Shutdown()` 里 `Uninstall`：两个入口壳（MelonLoader 的 `ModMain` 与官方桥的 `OfficialShell`）
  都会调到。**补丁留在游戏身上会比 DLL 活得久**，这一条不能省。
- 依赖：`0Harmony.dll` 由 MelonLoader 自带（游戏目录下确认在），`Private=false` 不打进包里。
  0Harmony 里同时有 `Harmony` 命名空间，类型名必须写全 `HarmonyLib.Harmony`（编译期撞过一次）。

## 没验的

- **补丁在 IL2CPP 下能不能真装上** —— `dotnet build` 只代表形状对。判据是游戏日志里那三行
  `[gate] 已补丁 InputSDK.GetXxx(InputButton)`，装不上会有 `[gate] … 补丁失败`。
- 装好之后**打字时人物是否真不动** —— 若游戏还有绕过 `InputSDK` 直接读 `Input` 的地方（比如鼠标点地移动，
  那条根本不走键盘），会残留一部分；届时按 `[gate]` 日志再决定补哪一层。
- 会不会误伤游戏自己的输入：判据只在"我们的框聚焦"时为真，那时游戏本来也不该收键。
- 背包那一次的 `allUI` 里没有明显的背包名（见到的是 `MapMain / Mask / PlayerInfo / SkyTip / TextInfoLong`）
  —— 12 次采样上限可能先耗掉了。不影响 C 路，但说明"看窗名"这条还要再多跑几次才看得全。

## 第五轮实测（`2025dfba`）：补丁装上了，人物照样走

日志确认三条都装上了：

```
[gate] 已补丁 InputSDK.GetKey(InputButton)
[gate] 已补丁 InputSDK.GetKeyDown(InputButton)
[gate] 已补丁 InputSDK.GetKeyUp(InputButton)
```

玩家反馈：**「人物依旧会移动，中文打字不会，英文会」**。

这句里的"中文不会、英文会"是关键线索：**中文走输入法（IME）组词，按键在进 Unity 之前就被系统吃掉了**，
游戏自然读不到；英文字母直接进 `Input` —— 说明游戏读的是**原始按键**，而不是（或不只是）`InputSDK` 那层抽象。
两种可能，现在的日志分不出来：

1. `Runtime.IsTyping` 当时根本不为真（我们的判据没成立 → 前缀直接放行）；
2. 判据为真、前缀也跑了，但**移动那条路不问 `InputSDK`** —— il2cpp 会把这种小方法内联，
   内联掉的调用点补丁拦不住。

## 这一轮的改法：把"装上了"换成"跑没跑"

- `InputMutePatch` 加计数：`_asked`（被问）/ `_muted`（抹掉）/ 按过的键名集合。
  每 12 秒由 `Painter.ProbeGate` 打一行 `[gate] 诊断 …`。**热路径上只有几次自增，日志在 Tick 里打。**
- `Painter` 在打字状态翻动时各打一行（`进入打字（取键将被抹掉）` / `退出打字（键位交还游戏）`）
  —— 这是补丁的唯一判据，它不为真一切都白装。
- 第二条腿：补 `UnitInputCtrl.CheckMoveDisables()`，打字时强制返回 `true`。
  **语义是按名字猜的**，所以同一处挂了观察前缀：不打字时把游戏给的原值记下来一起报。
  下一轮日志能直接证实 `true` 到底是"禁用移动"还是"允许移动"，不用再来一轮部署试。

## 待这一轮日志回答的三件事

1. 打字时 `[ui] 进入打字` 有没有出现？→ 没有就是判据坏了，先修判据。
2. `被问 / 抹掉` 的比值：抹掉>0 而人物照走 → 游戏不问 InputSDK，得往控制器那层找。
3. `移动判据：被调 N / 强制 M，不打字时原值=X` → 决定 `CheckMoveDisables` 这条留不留、方向对不对。

验证：双手 + harness `dotnet build -c Release` 0 警告 0 错误、89 测试全过。
仍未验到实际屏蔽 —— 到现在为止"打字时人物不动"这件事**一次都没成功过**。

## 第六轮实测（`13f98468`）：判据是好的，两条补丁都拦不住键盘

```
[gate] 已补丁 InputSDK.GetKey/GetKeyDown/GetKeyUp(InputButton)
[gate] 已补丁 UnitInputCtrl.CheckMoveDisables()（观察 + 打字时强制）
[ui] 进入打字（取键将被抹掉） / [ui] 退出打字（键位交还游戏）      ← 都出现了
[gate] 诊断 取键：被问 285321 / 抹掉 32888，键名 A,B,Y,X,StickL,StickR,L,R,ZL,ZR,Plus,Minus
       ｜移动判据：被调 0 / 强制 0，不打字时原值=False
```

三条各自定死一件事：

1. **`Runtime.IsTyping` 是对的** —— 进入/退出打字都打了行，且 `抹掉 32888` 证明前缀真在跑。
   所以"人物照走"不是判据坏了。
2. **`InputSDK` 是手柄抽象，不是键盘出口** —— 被问的键名全是 `A,B,Y,X,StickL,StickR,L,R,ZL,ZR,Plus,Minus`，
   一次没出现键盘名。补它能把手柄按键静音，但拦不住 WASD。
3. **`UnitInputCtrl.CheckMoveDisables()` 被调 0 次** —— 名字像，但不是那条路。已删。

推断：键盘移动是各输入控制器**直接读 Unity 的 `Input`**。而 `UnityEngine.Input` 那批方法是
internal call（没有托管方法体可换），补不了 → 只能退一层，补**读它的那个人**。

## 第七轮的形状（`InputMutePatch` 重写）

- 目标集合：`UnitPlayerInputCtrl / DLCUnitPlayerInputCtrl / UnitInputCtrl / InputBase / InputSDK / InputMgr / PadInput`
  上**无参（或单参 InputButton）**、返回 void 或 bool、名字含 `Input|Move|Key|Handle|Process|Update` 的方法，
  上限 14 个，`DeclaringType != t` 的一律不碰（继承来的只补一次）。
- 前缀分两种签名：void 目标用 `SkipVoid()`（返回 false = 整段不跑），bool 目标用 `SkipBool(ref bool __result, …)`。
  **混用会在补丁期就报** —— 一个 `Skip` 顶两样是写不通的。
- 每个目标都挂计数后缀，12 秒一行 `[gate] 诊断 … 计数 Update=1234 …`。
  这一步真正要回答的是"**按 WASD 时到底哪个方法在跳**"——上一轮就是靠计数才没继续猜。

## 风险与兜底

- 打字时跳过控制器 Update 的副作用**没验过**：这些方法里可能兼管镜头/操作态。失去焦点下一帧恢复，
  且 `Runtime.Shutdown()` 一律 `Uninstall`（补丁留在游戏身上会比 DLL 活得久）。
- 若计数显示**没有任何方法在按 WASD 时跳** → 说明读键点在这批类型之外（`MapMain`？），
  下一轮按计数结果扩集合，仍然不猜。

## 第七轮换路：不追键盘了，借游戏自己的门控（`WorldInputGate`）

用户提示「参考项目是不是打开面板就自动隔离」—— 查证**正是**（出处：agent_loop 仓库 `docs/archive/2026-09-10-世界输入冻结.md` §4.1）：

```
g.ui.OpenUI(type)         → 创建实例 + 登记"打开中" + 开动画
g.ui.CloseUI(type, false) → 动画播完 → CloseUIEnd → UIMgr 摘除登记
                            → UIMapMain.OnCloseUIEnd 恢复世界输入
```

面板挂着"打开中"时，游戏自己就不收键盘/ESC/地图点击（HUD 自带按钮仍可点，走的是独立回调）。
**完整照抄**要把我们面板注册成游戏 UI 类型：得往 `g.res` 注入预制体，而他们那次事故里
"读档重建 `g.res.allRes` → 注入丢失 → `OpenUI` 内部 `Instantiate(null)` 从游戏 UI 流程里炸出来"
就是这条路的价。所以只借一刀：

- **打字时 `OpenUI(游戏已注册的窗)`，失焦时 `CloseUI`** —— 不碰预制体，生命周期走游戏自己的代码。
  窗口名走配置 `block_ui`（默认 `Mask`：真机 allUI 采样里出现过，是游戏用来挡操作的那一层）。
- **复用优先**：`GetUI` 查到就**不重复开**，也**不接手关闭**（替别人关窗是另一种事故）。
- **每帧交状态**（`Runtime.UpdateTyping(_typing)` 而不是只在翻动时调）：去重靠"状态一样就返回"，
  于是异常路径（焦点丢了、面板被销毁）也会在这一帧把窗关回去。泄漏的代价是人物动不了，
  不能只靠 happy path。
- **`F8` 强清**：`CloseAllUI(保留 MapMain)`，不经过面板、永远按得动 —— 参考项目当年靠 F7 这一招每次立刻恢复。
  `Shutdown()` 里先 `UpdateTyping(false)` 再撤补丁：欠游戏的 `CloseUI` 要先还上。
- 三条都是反射 + 逐个 try：`Probe` 会把 `OpenUI/CloseUI/GetUI/CloseAllUI` 的**真实签名**打进
  `[gate] 门控探测：…`。形状对不上就"不装 + 一行日志"，不会拖垮面板。

## 这一轮要回答的

1. `[gate] 门控探测：OpenUI=…(...) CloseUI=…` —— 反射能不能凑出可调用的一次开窗。
2. 打字时有没有 `[gate] 已开 Mask 借门控`，以及**人物是否真的不动了**。
3. 失焦后 `[gate] 已交还 Mask 给游戏关闭`，人物恢复走。
4. `Mask` 会不会压暗屏幕/挡掉我们自己面板的点击（它是全屏遮罩的话，打字期间点不动聊天行是可接受的，
   但屏幕变黑就不能用 → 换 `block_ui` 再试）。
5. 兜底有没有效：按 `F8` 之后人物应立刻能动。

**如果 `Mask` 名字不对**：`OpenUI` 会返回 null（日志写明"这条窗名用不了"），届时从 allUI 采样到的
真实窗名里换一个（`TextInfoLong` / `PlayerInfo` 之类），只改配置不重编。

## 第八轮实测（`9271f083`）：门控没开成 —— 是我的可用性判错杀了自己

```
[gate] 门控探测：OpenUI=UIBase(UITypeBase) CloseUI=Void(UITypeBase,Boolean) GetUI=UIBase(UITypeBase)
       CloseAllUI=无 类型=UIType+UITypeBase 构造=(str,layer) 无(str)
[gate] 门控不可用，本次不挡键（…同上…）
```

好消息是**反射把整套契约的形状都探到了**：`OpenUI` 返回 `UIBase`、`CloseUI(UITypeBase, bool)` 返回 void、
`GetUI(UITypeBase)` 返回 `UIBase`、类型是嵌套的 `UIType+UITypeBase`。
坏消息是三处我自己的错：

1. `Usable` 里我硬要求存在 `UITypeBase(string)` 构造（参考项目 `new UITypeBase(名字)` 那种写法），
   这个包上**只有 `(string, UILayer)`** → 判成不可用 → `Mask` 一次都没开。已改成认 `(str,layer)` 优先。
2. `CloseAllUI` 在这个包上**不存在**（`CloseAllUI=无`）→ F8 强清是空枪。
   改成：列 `allUI` 的窗名，逐个 `CloseUI(name, false)`，跳过 `MapMain`。
   这反而更对 —— 强清本来就该走游戏自己的关窗契约（动画 → CloseUIEnd → 摘登记），
   而不是找一把"绕过契约的大锤"（那次事故正是绕过契约造成的）。
3. 计数暴露了一个**更该担心的事**：打字期间 `控制器跳过 431119 次`，而同期
   `InputBase.Update` 与 `InputBase.InputEnable` 各只 +47,690、`InputBase.InputDisable` 却 +478,809 ——
   我们那 43 万次跳过几乎全落在 **`InputEnable` / `InputDisable`** 这对上。
   那是游戏的**输入开关状态机**，不是读键点：按"每帧调 ~10 次"的形状看它多半是引用计数或每单位调用，
   只拦其中一半早晚把计数搞乱（表现就是"退出打字后输入再也不回来"）。
   已在候选筛选里加 `RejectWords = Enable|Disable`，宁可不拦也别拦错。

另一条值得记的：`InputSDK` 被问的键名这轮多出了 **`Left`、`Up`** —— 键盘方向**是**走 `InputSDK` 的
（上一轮我只看到手柄键名，判成"键盘完全不走这层"判早了）。`抹掉 49160` 说明打字时这些询问确实被答成"没按"。
所以取键出口那条腿是有用的，留着。

验证：双手 + harness `dotnet build -c Release` 0 警告 0 错误、89 测试全过。
下一轮看：`[gate] 已开 Mask 借门控` 有没有出现、人物停不停、失焦后 `[gate] 已交还 Mask 给游戏关闭`、
以及 F8 的 `[gate] 已逐个交还 N 个窗`。

---

## 第九轮：出口这条路**证伪**（用户实机：「人物还动」）

`9271f083` 这一版，`Mask` 因为上面第 1 条从没开成，所以打字时唯一在起作用的抑制就是
`InputSDK.GetKey*` 那 49,160 次"答没按"。用户按 WASD 的回报是 **「人物还动」**。

结论要写实：**抹掉 `InputSDK` 的取键出口，拦不住键盘移动。** `Left`/`Up` 确实被问过、也确实被抹了，
但人物的移动不消费这个答案 —— 方向键询问多半只喂给菜单/手柄导航那一层，
WASD 走路是另一条直接读 Unity `Input` 的路（和"中文打字不动、英文打字动"这个不对称对得上：
IME 组合期把键吃掉在 Unity 之前，所以只有英文能触发）。

这一条把"继续找取键出口"这条腿判死。剩下的候选只有：

- **借游戏自己的门控**（`OpenUI("Mask")`）：参考项目的面板天然隔离，靠的就是登记进"打开中"之后
  **游戏自己**不收世界输入。这条覆盖的是键盘、ESC、地图点击整个层面，而不是某个读键函数 ——
  所以它是我们目前唯一有别人真机背书的办法。修复后（认 `(str,layer)` 构造）这轮才真正能验。
- 补**读 Unity `Input` 的那个人**：需要找到它。上一轮的计数表按字典序截断在 12 条，
  `InputMgr` / `PadInput` 到底有没有在跑被藏掉了 → 已把 `Summary()` 改成按调用次数倒序，
  同时排除 `InputEnable/InputDisable`，让表里剩下真读键点。

排障顺序也记一条教训：**别用"名字像"选补丁点**（`CheckMoveDisables` 被调 0 次），
也别用"装了就算拦住了"下结论（`抹掉 49160` 听起来像成功，人物照走）——
判据只能是玩家的拇指。

---

## 补：F8 那把键是我加的，不该占（用户：「我 f8 有其他用」「为什么要部署其他键位」）

它存在的唯一理由是"借来的登记项可能泄漏 = 人物动不了"，需要一个不经过面板、永远按得动的出口
（参考项目那次事故就是这么救回来的）。但**手动键位是有成本的**：MOD 读 F8 这件事本身会跟玩家自己的
F8 用途互相误触 —— 玩家按 F8 干别的事，我们顺手把非 MapMain 的窗全关了。

改成**自动看门狗，一个键都不占**：

- `WorldInputGate.Heal(log)` 由 `Runtime.Tick()` 每帧调、内部 2 秒节流。判据是**游戏那边的登记**
  （`GetUI(name)` 还认不认这个窗），不是我们记没记账。
- 顺带修了一个真 bug：`Release` 原来在调 `CloseUI` **之前**就把 `_heldKey` 清空，
  异常路径等于把债忘了 —— 之后 `UpdateTyping(false)` 又被"状态一样就返回"去重掉，
  于是**没有任何东西会重试**。现在账留着，由 `Heal` 核对到登记真摘了才销，最多补 4 次。
- 还有一条同源风险：`Hold` 在上一轮的窗还没确认摘掉时会直接 return，
  游戏那边其实已经关了 → 这次打字就没隔离。所以 `Hold` 开头改成"账上挂着但 `IsLive()` 为假 → 重开"。
- `Config.Recover` 默认从 `"F8"` 改成 `""`，认不出/留空 = `KeyCode.None` = 完全不读这把键。
  想要手动后手，在 `UserData/AIWord/config.json` 写 `"recover":"F6"` 即可，**不用重新构建**。
- `IsHeld` / `Reason` 两个 public 成员没人用，删；`Usable` / `Probe` 收为 private。

**已装的那版（`d99faafd`）仍然绑着 F8** —— 它没有"不绑"这个分支。这轮实机请别按 F8；
真要脱困就重进存档。看门狗这版等下次构建一起上。

验证：双手 + harness `dotnet build -c Release` 0 警告 0 错误、89 测试全过。

---

## 第十轮：`Mask` 借门控 —— **成立**（`d99faafd` 实机）

```
[ui] 进入打字（取键将被抹掉）
[gate] 门控探测：OpenUI=UIBase(UITypeBase) CloseUI=Void(UITypeBase,Boolean) GetUI=UIBase(UITypeBase)
       CloseAllUI=无 类型=UIType+UITypeBase 构造=(str,layer)无(str)
[gate] 已开 Mask 借门控（此后游戏不收世界键，失焦即关）
[ui] 退出打字（键位交还游戏）
[gate] 已交还 Mask 给游戏关闭（键位回玩家）
```

四开四还、账平。用户回报：**打字时人物不动了** —— 键位隔离这条结了。

顺带验掉两件一直悬着的事：

- **借来的 `Mask` 不吃我们面板的点击**：同一轮里 `[ui] 切到会话 逍遥散仙`（点左列）和
  `[ui] 已发出 3 字给 Vsuyvy` ×2（回车/按钮发送）都出现了。所以不必换成 `MaskNotClick` 那类备选名。
- **端到端第一次整条走通**：大脑侧同一时刻 `[llm] qwen3.7-flash 发 6 段` / `发 8 段`、零报错。
  从 F7 开面板到真模型回话，这条链至此有实机证据，之前只到 harness。

`allUI` 采样还白捡一条事实：主界面基线是 `MapMain`，游戏自己开屏时会临时挂 `Mask`
（登录/加载那几秒出现又消失）—— 说明 `Mask` 就是游戏惯用的那层挡操作的东西，我们借得对。

**没验的**（下一轮上机要看）：看门狗那版还没部署，跑的是仍绑 F8 的旧版。
所以 `Heal` 补交还、`Hold` 的"账挂着但已摘登记 → 重开"两条只有代码级信心；
真泄漏时它救不救得回来，要等下一次关游戏部署后专测（快速连按 F7 开关面板最容易造出竞态）。

---

## 第十一轮：用户两条新报 —— 回车发不出去、面板一进游戏就自己开着

### 「按下回车键，消息发不出去，必须点击发送按钮」

`TrySendOnEnter` 原来先问 `_field.isFocused`。但同一帧 `AnyFieldFocused()` 判出的打字态**是为真的**
（日志有 `进入打字`、Mask 也确实开了），而它俩读的是同一个 `isFocused`，只是遍历方式不同。
所以嫌疑只剩两个：`Selectable.isFocused` 这个 Unhollower 包装属性在 `_field` 上说了假话，
或者 `Input.GetKeyDown(KeyCode.Return)` 我们根本没看见（中文输入法提交候选时吃掉回车是常见成因）。
两种的修法不同，**不能靠猜选一个**，所以这轮做的是：

- 判据放宽成 `_field.isFocused || _typing` —— 真机既然说"在打字"，就按"在打字"发。
- 检测到回车但两个判据都不真时，留一行限三次的日志，把"键没见到"和"焦点不在框上"分开。

（`_typing` 兜底有个已知代价：焦点在「模型管理」那个密钥框上按回车，会去发聊天框的内容。
`SendInput` 对空文本静默返回，所以只有"聊天框里正好有没发的字"才会误发 —— 记在这儿，不装作没这回事。）

### 「希望每次进游戏不要自动打开面板，进存档后玩家主动按 F7 才打开」

根因是个默认值：`private bool _open = true;`。`Build()` 里本来就写着 `_root.SetActive(_open)`，
所以建好那一刻它就跟着显示了 —— 主界面上一块不属于游戏的板子。改成默认收起，
并在建好那句日志里写明「面板已建…收起等 F7」，免得下次又要靠"为什么看不见"来反推。

### 第十二轮：ESC 该归谁 —— 挡键口径从"打字中"改成"面板开着"

用户报：面板开着按 ESC **不收面板，反而把聊天栏里已经打的字清空了**。

拆成两件事：

1. **草稿丢了**是真 bug。`Blur()` 里 `DeactivateInputField()` 之后那个框回到占位文案，
   却没人把 `_field.text` 抄进 `_input`、也没人在重开放回去。两头都补了：失焦前抄、重开时还。
2. **ESC 不收面板**不是漏写一个判断，是**结构问题**：游戏的 ESC 只在"它有窗登记着"时才让位，
   而那时我们只在**打字那几秒**才借 `Mask`。所以面板开着但没打字时按 ESC，
   游戏会去开它自己的系统菜单 —— 我们再监听一次 ESC 只是"两边都响应"，不是"我们赢了"。

   和用户定了：**面板可见期间一直借门控**（和参考项目一致 —— 面板就是一扇真窗）。
   于是 ESC 干净地归我们，代价是面板开着人物就不动、游戏快捷键也进不去，得收面板才走。

   落法：`Runtime.UpdateTyping` → `UpdateGate(bool open)`，由 `Painter.Tick` 交 `_open`。
   **`InputMutePatch` 的判据仍留打字态**，不跟着扩大 —— 它跳过的是游戏输入状态机里的方法，
   少跑一会儿叫静音，一直不跑叫事故。

---

# 再追加（同日实机）：门控借到了，滚轮还是双响

玩家原话：**「当我使用鼠标滑轮的时候，不仅对这个界面的可滑动项目进行了操作，还对原游戏界面进行了操作」**

上一节定的"面板可见期间一直借 `Mask`"确实生效了（日志有 `[gate] 已开 Mask 借门控`，ESC 也归我们了），
但**滚轮不在那套管控里**。这一轮先把"是谁在读滚轮"钉死，别再猜：

| 查的东西 | 手段 | 结果 |
|---|---|---|
| 游戏有没有实现 uGUI 滚轮接口 | ceildump 扫 `Assembly-CSharp` 全类型，`--grep "Wheel\|OnScroll\|MouseScroll\|ScrollScale"` | **0 条** → 缩放不走 EventSystem，我们面板的射线挡不住它 |
| 游戏的输入封装里有没有轴值出口 | 扫 `InputSDK` / `InputMgr` / `InputBase` / `PadInput` 里带 Axis/Scroll/Wheel/Zoom 的成员 | 只有 `InputSDK.isGetMousePos`，**没有取轴的地方** |
| 有没有叫 Zoom 的类 | 类型名扫 `Zoom` | 只有剧情运镜协程 `_CameraMoveAndZoom_d__10` |
| 那缩放本体在哪 | 类型名扫 `Camera` → `dump CameraCtrl` | `CameraCtrl` 有 `orthoSize` / `levelsData`（境界档位表）/ `Update` / `LateUpdate` —— 就是它每帧直接读 `Input.GetAxis("Mouse ScrollWheel")` |
| 上一轮的滚轮探针为什么没指出来 | 看 `[wheel]` 那行的命中表 | 14 个 Scroll/Wheel/Zoom 候选里只有 `UIScrollRectCenterOnChild.ScrollRectOnValueChanged` 在涨，而且一次涨上万 —— 那是**每帧回调的噪声**，不是滚轮处理者。候选名筛错了口径（按"名字像滚轮"筛，真凶按名字根本不像） |

结论：`UnityEngine.Input.GetAxis` 是 internal call（补不了），**只能补读它的那个人**。

## 落法：只在那一帧跳过

`GameAdapter/WorldWheelGate.cs` 给 `CameraCtrl.Update` / `LateUpdate` 挂前缀，判据是
`Painter.WheelIsOurs()`：**面板开着 + 指针在面板矩形内 + 这一帧轴值真的动了**。三个条件缺一不可。

- 为什么不"面板开着就一直跳过"：那等于把游戏的相机跟随、震动、剧情运镜长期挂住。
  同一件事在取键补丁那节已经定过调 —— **少跑一会儿叫静音，一直不跑叫事故**。
  只在滚轮真的动了的那一帧跳过，代价是那一帧相机不动，肉眼看不出来。
- 为什么判据不用 `EventSystem.IsPointerOverGameObject()`：滚轮日志里那句 `=True` 是**误导**——
  它对游戏自己的 UI 也返回 True，证明不了"指针在我们的面板上"。改用
  `RectTransformUtility.RectangleContainsScreenPoint(_panel, Input.mousePosition, null)` 自己量。
- 顺手补的洞：气泡底板原来是 `raycast = false`（`MakeImage("B" + y, …, false)`）。底板能挡，
  气泡却是射线穿过去的洞，鼠标停在字上滚，事件就从洞里漏到背后的游戏列表 —— 玩家看到的
  "游戏界面也跟着动"有它一份。改成吃射线。
- 每 12 秒一行 `[wheel] 滚轮拦截：补丁 N 个｜跳过 CameraCtrl.Update=M`。**没跳过就说明缩放不在这里**，
  这行是下一轮的起点，不是装饰。

## 顺带纠正一条写死的假设

上一节（以及 `2026-12-12-提示词三段式`）写过「IL2CPP 下 MOD 加不了自己的 MonoBehaviour，
所以滚轮只能交给内置 ScrollRect」。**这句是错的**：本项目的 `Runtime.AttachHook()` 就在用
`ClassInjector.RegisterTypeInIl2Cpp<FrameHook>()` + `AddComponent` 自挂 MonoBehaviour，真机一直在跑。
所以"自己写 IScrollHandler 抢滚轮"这条路其实存在。这一轮仍然用内置 `ScrollRect`（够用、零新组件），
但**理由要换成真的**：不是加不了组件，而是加了也拦不住游戏那条轮询轴值的路。

## 没验的（这一条）

- `CameraCtrl.Update/LateUpdate` 到底是不是读滚轮的那个 —— 只有真机滚一下看 `[wheel] … 跳过` 涨不涨。
  如果补丁在跑、地图照样缩放，说明缩放还有第二个出口（比如 `UIMap` 那类），下一轮按同一张表继续排。
- 跳过那一帧会不会让运镜/震动手感抖一下（剧情里同时滚轮的场景）。
- 气泡改成吃射线之后，气泡上的文字选择、以及"点气泡会不会挡住左栏"这类副作用。
