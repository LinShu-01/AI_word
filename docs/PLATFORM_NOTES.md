# 平台避坑清单（鬼谷八荒 + MelonLoader / IL2CPP）

> 每一条都是真机踩出来的，动手前先扫。这些是"知识"，不是"代码"——换项目也用得上。

## 一、运行期 UI（IL2CPP 下和编辑器里不一样，务必真机验）

1. **`ScrollRect + RectMask2D` 的子节点运行期不渲染**。要做可滚动列表，改用手动摆位 + 分页，别指望遮罩裁剪。
2. **`Object.Destroy` 是"帧末生效"**。同一帧里 Destroy 再重建同位置对象 → 会留"幽灵叠影"。
   → 池化复用：建一次，重贴文字/颜色/回调，不建不销。
3. **`Image.color` 会乘上 sprite 的 alpha**。用全透明 sprite 想靠 color 染色 = 什么都看不见。
   → 按钮/底板用**不透明白 sprite** 再染色。
4. **`MakeRect + AddComponent<Image>` 漏挂 CanvasRenderer** → 渲染出未定义像素（屏幕上是个大白块/白十字）。
   → 建 Image 节点统一走一个 helper，里面把 CanvasRenderer 一起挂上。
5. **取 RectTransform 一律 `GetComponent<RectTransform>()` 或封装的 `UiRects.Of(transform)`**；
   **绝不能 `(RectTransform)x.transform` 显式下转型**——本环境直接抛 `InvalidCastException`，
   能把整个 `Init` 打断（旧项目实机：一处下转型 → 聊天宿主全建不起来）。

## 二、Harmony 补丁

6. **给一个类打补丁前，先确认那个方法真的存在**。按方法名 patch 一个不存在的方法 →
   `Undefined target method` 抛异常 → 若在一个 `PatchAll` 里，**整个启动崩**（旧项目：给
   `UnitActionRoleChat` 挂 `OnEnd`，但它只有 `OnEndCall` → HUD/快捷键全没）。
7. **每个补丁独立 try、分阶段应用**。一个坏补丁绝不能连带其它补丁和初始化。
8. 有些动作类**没有 OnEnd**（如 Attack / StealItem），它们的落点在别处（战斗结算 / StealEnd），
   别硬套统一钩子。

## 三、游戏世界访问

9. **碰游戏数据/对象必在主线程**。后台线程调 IL2CPP interop 会原生崩溃。用主线程调度队列。
10. **关系/数据要读对视角**：读玩家的关系簿（`player...relationData.GetRelation(unit)`），
    别读 NPC 视角的（会标反师傅/父母方向）。Lover 语义 = 道侣（不是"情人"）。
11. **存档是加密的**（Steam CacheData），别想直接改字节；改名之类走游戏内工具。

## 四、外部 API / 图标（不确定性来源）

12. **物品图标**：`ConfItemPropsItem.icon` 是精灵名字符串（如 `lingshi`）。取图优先用游戏自己的
    `UIIconTool.CreatePropsIcon(unit, propsData, parent, scale, …)`（本体+模组物品通吃、自带品质框）。
13. **`g.res.Load(key)` 失败会往 `g.res.allRes` 写永久 null 缓存**（同键整局命中 null）。
    → 不要拿一堆前缀猜着调 Load 试错，会把键毒死。要取图先只读扫已加载对象。
14. **游戏资源在加密 bundle 里**，磁盘读不到；只能靠运行时已加载的对象 / 游戏自己的取图 API。
15. **离线反射不可靠**：混淆类（`g`、`UIIconItemBase` 等）`GetTypes/GetFields` 常拿不全。
    结论要靠**真机日志留痕**确认，别只信离线 dump。

## 五、协议 / 前后端联动

16. **改了 Python 路由/字段，C# 打包要跟上**：旧项目遇过"exe 落后一版 → unknown method 被静默吞成空结果"。
    → 构建产物单一 + 版本戳自校验；成对部署后**跑完就结束**，别再解包 exe 反复验证（无信息量）。
17. **占位/文案的唯一来源**：消息里的 `[图片：…]`/`[赠送：…]` 这类占位，只由一侧生成一次，
    气泡/落账/回放三处用同一个串，别两边各拼一遍导致不一致。
18. **回合"忙"态要按登记表重算**，别只存在 UI 字段里（换绑/重建会把它冲掉）。

## 六、其它

19. **中文/GBK 控制台**：脚本跑 Python 记得 `PYTHONUTF8=1`；路径含中文时 shell 里易乱码，用 glob/变量取。
20. **bash heredoc 里的 `\n` 会变成真换行**写进源码——改代码用编辑工具，别用 heredoc 拼。

## 七、双手侧（C# ↔ 大脑）

21. **`System.Net.WebSockets.ClientWebSocket` 在这个运行期当它不存在**：它转调原生
    `websocket.dll`，IL2CPP 游戏进程里没有那个原生件，症状是"连不上但异常很难读"。
    → 走纯托管 `TcpClient` 自己拼 RFC6455（`csharp/bridge/WsTransport.cs`）。
22. **掩码位和长度是同一个字节**。把 `0x80` 单独写一笔、再写长度，Python 侧报
    `1002 invalid opcode`，而 C# 侧一切"成功"——发出去的帧对端根本解不出来。
    → 客户端帧头：`(0x80 | len)` / `(0x80 | 126)` / `(0x80 | 127)`。**这类 bug 在进游戏前就该撞**，
    所以 bridge 那几个文件必须能被 `csharp/tests/harness` 直接链接着跑。
23. **MelonLoader 0.5.4 Open-Beta 的生命周期在 `MelonBase` 上叫
    `OnApplicationStart / OnUpdate / OnGUI / OnApplicationQuit`，没有 `OnInitialize`**
    （用 MelonLoader 自带的 Mono.Cecil 读元数据确认）。写错名字 = 覆不到 = 面板永远不出来。
24. **Unhollower 生成的绑定把 il2cpp 的 `ref` 参数改成了返回值**：
    `GUI.BeginScrollView(pos, scroll, view)` 不收 `ref`，要 `_scroll = GUI.BeginScrollView(...)`。
25. **发包用 `DebugType=none`**：`full/pdbonly` 都会把开发机 PDB 绝对路径写进 PE 的 RSDS 记录，
    那串路径会跟着 DLL 一起给别人。
26. **中文字体不能假设存在**：IMGUI 默认皮肤是内置 Arial，玩家版常被裁掉字体资源 →
    字全空白。→ `GameAdapter/FontProbe.cs` 先要操作系统动态字体、再扫游戏内 `Font`，
    全失败就让界面自己写"没找到中文字体"。**2026-12-12 实机部分确认**：IMGUI 那条根本走不通（见 §七.32），
    面板改 UGUI 后字体取游戏自己的 `Font`；命中哪个字体文件仍未逐个记录。

### 官方模组包（ModExportData）—— 2026-12-12 补，来源：游戏自带模板例子 + 旧工程实测

27. **游戏认不认一个 MOD，只看 `ModExportData/Mod_*/ModExportData.cache`**。
    `ModMgr.LoadAllMod()` 是枚举目录 → 用固定文件名读清单去 `LoadMod`；没有它，目录再完整也不进「本地模组」列表。
    它由官方模组编辑器加密导出（`1b8bg-` 头、绑 MID），**手写/伪造会让导入炸甚至阻断启动**。
    → ~~本机自测可借模板例子那份~~ **别借**：MID 撞车会让另一个包彻底不被扫描，见 §七.40。
      每个包自己在模组编辑器建工程导出，导出落在工作根目录 `ModExportData_<时间戳>/Mod_<ID>/`。
28. **官方桥反射的是清单里的 `{modNamespace}.ModMain`，不是 DLL 文件名**。
    所以 DLL 里必须有一层同名命名空间的壳，且只需 `public void Init()` / `public void Destroy()`
    （`Destroy` 会被回主界面时调用并重新 `Init` —— 启动路径必须可重入、可清干净）。
    命名空间和清单不一致的症状：**列表里有、勾上也毫无反应**。
29. **IL2CPP 下不能动态塞 MonoBehaviour**：要 `ClassInjector.RegisterTypeInIl2Cpp<T>()` 之后才 `AddComponent<T>()`，
    且类型必须有 `public T(IntPtr ptr) : base(ptr) { }` 构造。
    → 想要 `OnGUI`（官方桥那条通道没有 GUI 回调），就自己挂一个空壳 Mono（`csharp/app/GuiHook.cs`）。
30. **产物目录里只能有一个 DLL**：官方教程明确要求，多出来的 DLL 会让整个 MOD 失效；
    所有游戏引用一律 `<Private>false</Private>`（`pack_mod.py` 会检查并拦）。
31. **`g.timer.Frame(...)` 能拿每帧回调，但会带上对 `g` 这个混淆类的依赖**。
    本项目选 Mono 钩子：同一条启动路径在 MelonLoader 通道和官方桥通道都能跑，不提前绑游戏内部类型。


### uGUI 现造控件 —— 2026-12-12 补，来源：实机 IMGUI 画不出 + Cecil 读 UnityEngine.UI.dll

32. **这个发行包里 IMGUI 是被裁的**：`OnGUI` 里任何一次 `GUI.*` 都抛 `Method unstripping failed`，
    一帧都画不出来；系统动态字体那条同样被裁，中文本来就无从显示。
    → 面板全部改用 UGUI（Image/Text/Button/InputField/Slider + EventSystems）。游戏自己就是 UGUI，这条链是活的。
33. **每个带图形的节点要显式 `AddComponent<CanvasRenderer>()`，再挂 Image/Text**。
    IL2CPP 下漏了它不是"什么都不画"，是**未定义像素**（实机：屏幕上盖一个巨大白十字）——比崩更难查。
    → 统一走 `UiKit.MakeImage` / `MakeText`，别在业务代码里手搓。
34. **Unhollower 生成的 `UnityAction` / `UnityAction<T>` 不是 C# 意义上的 delegate**，只给了 `op_Implicit`。
    直接 `onClick.AddListener(() => …)` 编译期就 CS1660。
    → 三步走：lambda → `System.Action` → `UnityAction ua = wrapped` → `AddListener(ua)`。
    带参数的（`UnityEvent<string>` / `<float>`）同理，封装成 `UiKit.Bind` / `BindF`。
35. **控件成员表要对着 DLL 读，别照网上抄**：这个版本的 `InputField` 没有 `font`/`fontSize`/`onSubmit`
    （字体归 `textComponent`，提交只能自己轮询 `isFocused` + Enter）；`Slider` 没有 `targetImage`，
    且 `fillRect`/`handleRect` 是 **RectTransform**，不是 Image。写错的症状是编译期红，还算客气。
36. **文本控件关掉富文本**：`Text.supportRichText = false`。大脑给的文案里可能有 `<` `>`，
    默认会当标签吞掉半句话（玩家看到的是"话说到一半没了"）。
37. **建 UI 的每块单独 try**。档位选择器用到 Slider 这类没在实机验证过的控件，
    建不上只是没得换模型 —— 一把梭的话整个聊天面板跟着消失，排查方向立刻错。

### UGUI 兄弟顺序与字色判据 —— 2026-12-13 补，来源：设置页目录框"看不到也改不了"（用户圈图）

38. **摆位重叠的兄弟节点，创建顺序 = 渲染顺序**。背板/描边座（Well）这类"垫在下面的"必须**先建**，
    真正的控件后建；反过来就是拿一块不透明板盖死输入框——字、光标、点击全在板底下，
    症状是"看不到也改不了"而不是"错位"，极易误判成文本没塞进去。
39. **靠 `Color.grayscale` 阈值判浅底/深底有盲区**：青竹主题的气泡白 (0.97,0.99,0.97)
    按 ITU-R 算出 0.547，0.55 的阈值让它掉进"深底"分支配了近白字（字隐形）。
    阈值取 0.50，且**关键信息的框（路径、正文）显式指定字色**，别赌色板数学。
40. **带旋转的元素不能用 `BoxAt` 摆位**。`UiKit.BoxAt` 每次都把 `pivot` 钉成左上角 (0,1)，
    而 `localEulerAngles` 是**绕 pivot 转**的：记忆条那五条 24° 斜纹于是整条甩出 18 高的框，
    用户圈图报的是"线条出圈了"——不是偏一点，是甩出去，极易误判成"尺寸算错了"。
    自己写 `anchorMin/Max + pivot(0.5,0.5) + anchoredPosition`。
    ⚠️ 最容易漏的一半：**每帧刷位置的那次调用也不能再走 `BoxAt`**，它会把 pivot 改回去，
    于是"创建时改对了、一动就打回原形"。
    算旋转占位用 `L·cosθ + W·sinθ` 而不是 `L`：14 长、2 宽的线转 24° 垂直占位 13.6，才压得进 14 的内框。
41. **`UnityEngine.Color.HSVToRGB` 的色相是 0..1，不是 0..360**，而且**越界不报错**：
    喂 165 会得到 `h*6=990` 落进 switch 之外、或 `v*(1-s*985)` 这种**负分量**，负数上 GPU 夹成 0
    —— 表现是"整排色块纯黑"，看不出和单位有关。加上桩程序集只有签名没有方法体，
    **编译 0 错对这个 bug 零信息量**。要么自己写那 12 行 HSV→RGB（行为唯一、可离线推演），
    要么在调用点显式 `/360f`；别赌引擎版本的越界行为。
42. **给用户开可调项之前，先 grep 那个字段的所有读点**。气泡色 `t.Theirs` 原本同时是
    卡片底、消息流底、输入框底、左栏选中行 —— 因为界面写的时候"气泡就是白"是个隐含前提。
    调色盘一上线，"选个气泡色"就变成了"一键把整个界面刷黑"（12-13 实机「分不清层次感」）。
    修法是**拆语义**而不是加约束：`Surface`（界面底）/`Accent`（主按钮与选中条）在主题定稿时就固化，
    可调的那份只留 `Mine`/`Theirs` 给气泡。


43. **"关掉再重开"这条路会穿过重置逻辑**。折叠/临时 UI 态（`bool? _customWanted` 这类）
    通常在 `CloseXxx()` 里清回 null，这本身是对的；但展开/收起要靠 `Close(); Open();` 重排版面，
    于是**写在 Close 之前的意图被顺手清掉**，表现就是"按钮点了没反应"，而按钮监听完全正常。
    规矩：临时态在重开后要**先记意图 → Close → 写回 → Open**；并且这种"注释里预言过的失败形状"
    必须有契约钉住顺序，别靠记得。同一条路还带出第二个坑：展开多占 52 高，卡片高度必须跟着长，
    且**顶边按默认高度定住**只往下长（重新居中会让卡片每次跳一格）。
44. **`ScrollRect` 挂在没有图形的节点上 = 滚轮和拖拽只在"正好压在内容上"才有效**。
    UGUI 的事件只往**上**冒泡：指针命中父节点那块底板时，冒泡方向是背离 ScrollRect 的，
    于是行与行的空缝、列表下方那片空白全都"滚不动"，看着像滚轮偶尔失灵。
    给 ScrollRect 那个节点自己补 `CanvasRenderer + Image(sprite=null, a=0, raycastTarget=true)`。
    **同一条路上第二个坑：`scroll.viewport` 不赋值不会报错** —— ScrollRect 退化成拿自己当视口，
    但任何读 `scroll.viewport` 的判据都会走 null 分支。本项目 `PinStreamScroll()` 的
    "玩家翻上去就别拽回底部"因此**一次都没生效过**，配合"每次 `_dirty` 都无条件贴底 + StopMovement"，
    表现就是"拖动不流畅"。凡是"注释写对了、代码从没走到"的 bug，都长这个样子。
45. **拦输入要拦在"值"上，不是拦在"读它的人"上 —— 而且判据不许读自己被拦的那个 API。**
    真机证据：`CameraCtrl.Update/LateUpdate` 被跳了 468 帧，地图照样缩放（补错了人）；
    而 `UnityEngine.Input.GetAxis/GetAxisRaw` 在 `UnityEngine.InputLegacyModule` 里是**托管方法**，
    补得上 —— 旧注释"internal call 补不了"是没验过的假设（同局里别的 MOD 正在 DMD 补 TMPro 的方法）。
    两条硬规矩：① 用**后缀**（真值在 `__result` 里，前缀拿不到，逼你再去读一次同一个 API）；
    ② 判据只用**没被拦的那条**（本项目：拦 `GetAxis*`，判据读 `mouseScrollDelta`；位置判据
    `PointerOnPanel` 里绝不掺滚轮）—— 否则拦上之后自己读到 0，开关把自己关掉，且**看起来一切正常**。
    ③ 顺手把"面板上被问过的其他轴名"记进日志：猜错名字时下一轮有出处，不用再猜一轮。

### 通讯录：游戏里「谁存在」—— 2026-12-12 三轮补

来源分两档，别混着当同一件事：**[实]** = 参考项目 `E:\agent_loop` 真机结论（我们照抄形状，尚未在本项目复验）；
**[本]** = 本项目自己撞出来的。

47. **[实]** 采集链：`g.world.playerUnit` → `player.data.unitData.relationData` →
    关系九容器（`parent/children/brother/brotherBack/lover/master/student/parentBack/childrenBack`，
    **装的是 unitID 字符串**，要 `g.world.unit.GetUnit(id)` 换真身）+ `married`（单个字符串）
    + `GetIntimUnitData(false,false).friendUnits/enemyUnits`（这两本直接给单位）
    + 兜底 `GetAllGoodRelationUnitID(true,true)`。真名 `data.unitData.propertyData.GetName()`。
48. **[实]** 三条会静默出错的：关系要读**玩家那本簿**（读对方那本把师傅标成徒弟）；
    `ReferenceEquals(u, player)` 在 IL2CPP 下不成立 → 排除玩家要比 unitID；
    人一死 `GetUnit` 返回 null、`GetRelation` 返回 `None` → **活着的此刻是唯一能把
    name↔unitID↔relation 钉住的窗口**，所以这份快照只并集、绝不删，采集为空 ≠ 通讯录为空。
    unitID 换存档即失效（最坏同一个 id 在新档是另一个人）。
49. **[本]** 反射调游戏方法时 `Convert.ChangeType` 只吃 `IConvertible`：`GetRelation(unit)` 这种
    参数是游戏类型的调用**永远配不上重载**，症状是"关系列一直是空的"且不报错。
    → 先 `paramType.IsInstanceOfType(arg)` 直通，再退 `ChangeType`（`csharp/GameAdapter/NpcProbe.cs` 的 `Call`）。
50. **[本]** 一个回合是 hub 同步走完才发帧的，上游真回话十几秒 → 离线 harness 的收帧窗口
    6 秒会把「自己那句 + 回话」两条 `ui_render` 判成 0 条。**看着像功能坏了，其实是超时太短。**
51. **[本]** harness 直连活 braind 时，它发的 `npc_list` 会进同一份通讯录（大脑只并集不删）→
    跑完**重启 braind 再进游戏**，否则 boot 回放会把假 id 摆进玩家的左列。

### 协议演进

38. **大脑加字段是向后兼容的，要求新键不是**。旧 DLL 只读自己认识的 boot 键，
    所以"先更新大脑、游戏里还是旧包"能正常跑（实机确认过：多出的 `models` 被忽略，无 unknown-frame 刷屏）。
    → 反过来的顺序（双手先要求新键）会静默退化成空白，所以**先发大脑、后发双手**。

### 待真机裁决

39. **本项目在 uGUI 里又用了 `ScrollRect + RectMask2D`**（消息流、档位列表各一处），
    和 §一.1"运行期不渲染"直接对着干。差别在于这次是**自己现造**而不是 prefab 里拷来的，
    且 viewport 显式挂了 `CanvasRenderer`（§七.33）—— 那是当时"不渲染"的一个可能成因，不是结论。
    → 部署后第一件要看的就是滚动能不能用；不行就退回手动摆位 + 分页，改动只在 `MakeScroll` 一处。
    **12-12 二轮实机裁决：能滚、能裁**（消息流、档位列表、管理面板左列都在 `RectMask2D` 下正常出画），
    这条不再是悬案。但同一个掩码会把**越界的孩子**直接切掉——档位行右侧「还没填密钥（模型管理里补）」
    少半个括号、「32K」只剩「32」就是它干的，不是字体算错。摆位要按父矩形算，别按屏幕算。

### 官方模组包：身份与加载时机 —— 2026-12-12 二轮补，来源：Mod_DngScv 从"零日志"到跑通的实测

40. **借来的清单不能用**（推翻 §七.27 后半段）：`ModExportData.cache` 里带着 `excelMID`，它是模组的唯一身份。
    两个包共用同一份 cache = 同一个 MID，游戏**只认其中一个**，另一个连被扫描的资格都没有。
    症状是"列表里勾上了、日志零行"，改 DLL 名、改命名空间、重编译都不动它——因为压根没读到那一层。
    → 每个包必须自己在模组编辑器里建工程导出。判据见 42。
41. **四个名字要同名**：目录 `Mod_<ID>` = 文件 `ModCode\dll\MOD_<ID>.dll` = 命名空间 `MOD_<ID>` =
    `AssemblyName MOD_<ID>`。任一处不一致，官方桥反射不到 `ModMain`，同样是**静默零日志**。
    `pack_mod.py --shell-ns` 一次定死后三处，目录名取它后缀；改它要同步改 `csharp/app/OfficialShell.cs`。
42. **看日志分两层，别只看一层**：
    - `MelonLoader/Latest.log` 的 `[WARNING] No Compatibility Layer for …\Mod_X\ModCode\dll\MOD_X.dll`
      只证明"这个 DLL 被当成候选枚举过"（GBK 编码，按 gbk 读）。
    - 更早也更全的是 Unity 侧 `Player.log`（`%AppData%\LocalLow\guigugame\guigubahuang\`）里的
      `加载模组：…\Mod_X\ModExportData.cache` —— 它由 `ModMgr.LoadAllMod` 打，**没有这行就是清单没被读**，
      任何代码侧改动都不可能生效。我们那份卡住时，这行恰好是唯一的分界线。
43. **官方桥在 `LoadAllMod` 时就反射建面板，不必先进存档**（推翻 pack_mod 旧注释里的"进存档才 Init"）：
    12-12 实机在主界面就打出 `[mod] 官方桥 通道启动` + `[ui] UGUI 面板已建`。
    回主界面会 `Destroy` 再 `Init`，所以启动路径仍要可重入（§七.28 那条不变）。
44. **"点了没反应"有两类成因，先分清是谁的问题**：
    - 双手侧：节点在 Default(0) 层，游戏的 `GraphicRaycaster` 掩码不含它 → 看得见点不动（已修，抄游戏 UI 的层）。
    - 测试脚本侧：PowerShell 不声明 DPI 感知时看到 1707x960 的虚拟桌面，2560 空间的坐标被夹到角落；
      这游戏读 raw input，`SetCursorPos` 无效，要 `SendInput` + `MOUSEEVENTF_ABSOLUTE`。
      两种"没反应"长得一模一样。判据只有一个：面板里的 `EventSystem.RaycastAll` 探针命中了谁
      （`Painter.ProbeClick`，只报三次），别拿截图反推坐标。
45. **截图量出来的坐标不能直接当点击坐标用**：返回给我的图是按显示尺寸缩过的（1664 宽的裁剪会显示成 ~2000），
    肉眼读出的 (x,y) 要按 `显示尺寸/真实尺寸` 换算。可靠做法是让脚本去**认颜色块**：
    按钮底色是固定常量（`BgOn=(148,237,105)`、`BgChip=(219,230,214)`），扫像素拿 bbox 中心，一次就中。
46. **画布有 1.6 倍缩放**：`[ui] 几何 … scale=1.60` 打的是像素，`BoxAt` 吃的是画布单位。
    由代码反推屏幕坐标要 `屏幕 = 面板原点 + 1.6 × 局部`；实测两个锚点（密钥输入框、保存键）解出的原点一致。

### 键位隔离：只能借游戏自己的门控 —— 2026-12-12 三轮补，来源：八轮实机日志（docs/journal/2026-12-12-键位隔离）

47. **自建 Canvas 的游戏不认识它，所以打字时键位照旧** —— 这是"面板里打字人物乱走"的根因，
    不是某个键没屏蔽。要挡世界输入，就得让**游戏自己**认为"有窗开着"：`g.ui.OpenUI(new UITypeBase(名, 层))`
    → 游戏不收键盘/ESC/地图点击；`g.ui.CloseUI(名, false)` → 动画 → `CloseUIEnd` → 摘登记 → 键位回玩家。
48. **借来的登记项绝不许泄漏**：关闭只能走管理器的 `CloseUI`，**不能** `SetActive(false)` / `Destroy`。
    漏一次 = 世界输入永久冻死（参考项目 09-10 事故就是这么来的）。所以销账的判据是
    **游戏那边 `GetUI(名)` 还认不认这个窗**，不是"我们调过一次 CloseUI"。
49. **打字期间别拦游戏的输入状态机**：`InputBase.InputEnable` / `InputDisable` 名字带 Input 但不是读键点
    （真机一次打字跳过 43 万次，几乎全落在这对上）。它像引用计数，只拦一半早晚把开关搞乱。
    按名字筛补丁点时必须带拒绝词表。
50. **取键出口补丁拦不住键盘移动**：`InputSDK.GetKey*(InputButton)` 确实被打字期间抹掉 4.9 万次
    （键名含 `Left`/`Up`），人物照样走。加上"中文打字不动、英文打字动"这个不对称 ——
    键盘移动直接读 Unity `Input`，而 `UnityEngine.Input.*` 是 internal call（无托管方法体）**补不了**。
    这条路到此为止，别再找"下一个读键函数"。

51. **立绘渲染分辨率跟 RawImage 槽位走，方法本身没有尺寸参数**：
    `PortraitModel.CreateTextureInModelData(data, rimg, offset, size, …)` 的第 4 参 `size` 是**模型缩放**，
    不是渲染尺寸（agent_loop 实机：80×80 槽 → RT 120×120）。想要清晰头像，**渲染槽位就要 ≥ 显示尺寸**：
    本项目第一版离屏槽 96²，快照"256²"其实是 ~140px 放大出来的马赛克，点开大立绘更糊。
    同理大立绘别贴缓存快照——首选游戏原生窗 `UIType.BigPortraitModel`（`g.ui.OpenUI` +
    `InitData(unit)` + `CloseUI`，游戏自己渲，实时且逐像素清晰），自建浮层也要实时渲进大槽位，
    快照只当"单位不在场"的兜底。

52. **自写极简 JSON 序列化器只认一种字典形状，会把别的字典发成"类型名字符串"**：
    `csharp/app/Json.cs` 的 `Emit` 原来写死 `v as Dictionary<string, object>`，
    而采集侧给的是 `List<Dictionary<string, string>>`。列表靠协变命中了 `IEnumerable<object>`，
    但每个元素两个分支都不命中，一路掉到兜底的 `Convert.ToString` →
    大脑收到 `["[System.Collections.Generic.Dictionary`2[…]]", …]`。
    真机表现是「扫到 0 个」而**双手日志明明写了"收到 80 条"**。
    现在改成 `IDictionary`/`DictionaryEntry` 通用分支。
    **两个可复用的判据**：① 加序列化分支不算修完，要跑**往返**（`Write` → `Parse` → `AsObject` 取回原值），
    harness 的 `JsonChecks()` 就在干这件事，它修复前 3 条红、修复后全绿；
    ② 接收端的 `if not isinstance(x, dict): continue` 是**静默失败**——形状不对必须计入 `dropped`
    并回进回执文案，否则"对方发错了"会被显示成"你没有装模组"。

53. **`Card()` 会新建一层黑背板但只记最新那张的引用——刷新时重建卡片 = 背板叠加**：
    `_scrim`/`_shadow` 是单字段，`Card()` 直接覆盖，旧背板成了拿不到引用的孤儿（`DropCard()` 只收最新那层）。
    真机表现：点「重新扫描」后**整个面板变黑**——扫描每段刷一次，5 层 `0.34` 的黑叠成约 `0.87` 不透明度。
    同时 `Card()` 把 `CanvasGroup.alpha` 归零重放淡入，逐段重建会让卡片一直停在近乎透明。
    **口径**：① `Card()` 开头先 `DropCard()`；② 页面刷新走"清内容重画"（`Clear(owner)` + `Head` + `Build`），
    **不要**销毁卡片再 `Card()`。设置页/提示词页目前都是"先 Close 再 Open"，所以没踩到，
    但任何"每帧/每段刷新"的新页都会踩。

54. **改了 `brain/*.py` 只跑 `pack_mod.py` 不生效**：`pack_mod` 只是把 `dist/brain/AIWordBrain.exe`
    原样拷进包，那份 exe 是上次 `pack_brain.py` 的产物。真机踩过：修完 `_clean` 剥富文本、
    只换 DLL 重启，界面上模组名**照样带 `<size=25>`**，回执文案也还是旧的。
    **判据**：`find dist/brain -name AIWordBrain.exe -newer <最晚改的那个 .py>` 空 ⇒ 必须重打。
    顺序固定 `pack_brain.py` → `pack_mod.py`；投放回执里**大脑 md5 和 DLL md5 要分别记**，
    只记一个就会掩盖另一个没更新。另外 `dist/brain2/` 是别人自测用的另一份，别拿它的进程状态当自己的判据。

55. **让模型"写文档"时 system 里不能带人设和聊天方式**：导入扩展世界观第一版复用了聊天那条
    `LLMService.reply(persona=...)`，system 自动拼上 `chat.style` + 人设，结果模型以修士口吻回了
    「传音阵纹已接，阁下唤我何事？且缓缓道来，我在听。」——**而且就这么被写进了 `world.extend`**。
    两条口径：① 非对话类的一次性生成，自己拼 `[{system: 任务说明}, {user: 素材}]`
    直接走 `client.chat(entry, msgs, key_for(id))`（压缩器 `brain/llm/compressor.py:_ask` 就是这个形状）；
    ② **写盘前校验回的东西像不像正文**（够长 + 有列表项），不像就一句回执挡下、一个字都不写。
    玩家看到的"生成内容看不见"，本质是"生成根本没发生却被当成成功了"。

56. **手写 y 光标的版面里，提前 `return` 的分支也必须推进 y**：模组情报页"没选中任何一行"时，
   定级那一格画完提示文字就 `return`，忘了 `y += 34`——下面那颗按钮于是**正好压在提示行上**（真机重叠）。
   这类版面每个分支都得自己收尾，编译器不会提醒。判据已做成测试：
   扫源码看"第一个 `return;` 之前有没有 `y += 34;`"，比截图早一轮就能抓住。

57. **往 system 里加新段落，位置按"它多久变一次"定，不按语义好不好看定**：C4「模组志」内容上是世界观，
   却拼在 `persona.suffix` **之后**（整段最末）——因为它是唯一会被"重扫 / 改某个模组的可见级"改动的段。
   放进全局段区等于每重扫一次，把后面所有人设段的上游前缀缓存一起打穿；放最末则它自己变只废掉尾巴。
   另外两口径：① **取数据放在 `system_prompt` 这个调用方，不放进 `PromptStore.compose`**——
   拼装层只接字符串，否则一个纯函数开始依赖全局单例，测试换不掉，且迟早出"预览里有、发出去没有"；
   ② **没有内容就整段不出现**，别留空标题（模型会以为存在一份看不到的设定）。
   这条改动只碰 `.py` ⇒ 判据仍是重打大脑 exe（见 54），换 DLL 是看不出来的。

58. **精简提示词先分清"哪一层在瘦"，两条线会撞**：本轮同一目标出现了两种机制——
   WorkBuddy 在**出口层**（`prompts/lean.py`，`build_messages` 组装完 head 后过滤 markdown 表格数据行），
   我在**内容层**（出厂 `WORLD_BASIS` 7719 → 2269 字，三份名录挪去 `library/lore.py` 等按需注入）。
   共存的前提是把关系钉成测试：**默认已无表格 ⇒ `lean(WORLD_BASIS) == WORLD_BASIS`（no-op）**，
   而 lean 必须留着，因为它管的是玩家自己往 `world.basis`/`world.extend` 贴一整张贴图的情况——
   内容层砍不到（数据根里那个 18485 字的 `world.basis.stale-8000.bak` 就是证据）。
   另一条判断：**该砍的不是"字数多的段"，是"每局会变的表"**——秘境位置原文就写着"每局随机刷新"，
   写死进 system 属于"看着精确、每局都错"，模型引用它正好编出玩家找不到的地名。
   还有：改出厂默认要写进更新日志——手改过这段的玩家不受影响（覆盖文件优先），
   不说清就会被读成"我的设定被偷换"。顺带一个真雷：`PromptStore(log, root)` 的第一个位置参数是 `log`，
   写 `PromptStore(tmp_path)` 的测试一旦调 `write()` 就**直接写进玩家真实数据根**。

59. **抢 uGUI 焦点：`Select()` 不等于拿到键盘，抢不到也不许撒手**：真机「点了聊天框打不了字」，
   日志 `连抓 60 帧都没握住焦点（此刻选中=G:btnOK）→ 撒手`——游戏自己的确认框（丹修/技艺那类）
   会把 `EventSystem.currentSelectedGameObject` 按回它的 `btnOK`，1 秒正好抢不过。三处口径：
   ① TMP 输入框要 **`ActivateInputField()`** 才吃键盘，光 `Select()` 只改选中，
   于是"看着光标在那儿、字就是进不去"；② 失败分支里别顺手清掉意图位（`_wantType`）——
   清了之后玩家必须再点一次才重试，而他不知道，"点了没反应"就成了面板坏了（铁律 6）；
   ③ 不停手但降频（每 15 帧 Select+Activate、每 30 帧 Select），并**持续**留日志（60 帧一次、
   之后每 300 帧一次），否则这类问题在日志里是沉默的、只能靠玩家描述。
   判据 `test_focus_grab_never_gives_up` 钉机制不钉措辞。若某窗口是模态的，硬抢也抢不动，
   那时该改的是"我们的面板让一层"，这条要真机才分得清。
