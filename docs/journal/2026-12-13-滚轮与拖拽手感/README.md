# 左栏与消息流的滚轮 / 拖拽手感

日期：2026-12-13 12:1x　动的是 `csharp/ui/UiKit.cs` + `csharp/ui/Painter.cs`（**都是记忆线名下**，已在交接单登记）

## 需求原话

用户圈了左人物栏和右记录框：**「既然这样，我希望左边的人物框和右边的记录框都可以用鼠标滚轮滑动，
当然，肯定要避免其他区域对滚轮的反应，其次，我用鼠标拖动滑动的时候也不是很流畅，优化一下」**

## 三条根因（没有一条是"忘了接滚轮"）

**一、命中区缺一块板。** `ScrollRect` 挂在 `Scroll` 那块节点上，而它是 `UiKit.Rect` 造的
**空 RectTransform，没有 Graphic**。UGUI 的事件只往**上**冒泡：指针压在气泡/行上时命中的是
content 里的子图形，冒泡 `content → viewport → Scroll` 能找到 ScrollRect；
指针落在**行缝、列表下方那片空白**时命中的是父节点 `box`（那块才有 Image），
`box` 是 ScrollRect 的**祖先**，冒泡方向反了 —— 于是"在字上能滚，在缝里没反应"。
拖拽同理：按下点不在 ScrollRect 子孙上就根本不进入拖拽。

**二、`scroll.viewport` 从来没赋值。** ScrollRect 在 viewport 为 null 时退化成拿自己当视口，
**看着一切正常**——所以这条不会以报错的形式暴露。真正咬人的是 `PinStreamScroll()`：

```csharp
bool fits = _streamScroll.viewport == null || 内容高 <= viewport 高;
if (!fits && 玩家不在底部) return;      // 第一句就命中 null → 永远不 return
```

那句"玩家翻上去看历史时别把他拽回来"的注释写得完全正确，**代码一次都没走到过**。

**三、整屏重建无条件贴底 + `StopMovement()`。**
```csharp
if (_streamScroll != null) { verticalNormalizedPosition = 0f; StopMovement(); }
```
`_dirty` 的触发点极密：每来一段流式字、每 15 秒一次名单重报、`_npcThinking` 翻转、
输入框字数变化都会置真（`Rebuild` 在 `Update` 里按 `_dirty` 跑）。
所以玩家往上拖 → 下一帧就被拽回底部 → 正在滑的惯性还被 `StopMovement()` 掐断。
这就是"不流畅"的全部来源，不是帧率问题。

## 改法

- **补透明命中板**（`UiKit.MakeScroll` 与 `Painter.ScrollBox` 两份实现都补）：
  `scrollGo` 自己加 `CanvasRenderer + Image`，`sprite=null`、`color=(0,0,0,0)`、`raycastTarget=true`。
  空精灵在本项目就是纯色方块（`MakeImage` 的既有做法），alpha 0 不影响命中
  —— `GraphicRaycaster` 只看 `raycastTarget`，除非设了 `alphaHitTestMinimumThreshold`（没设）。
- **`scroll.viewport = viewport;`** 两处都补上，让 `PinStreamScroll` 的保护真正生效。
- **贴底改成"只在本来贴底时跟"**：`Rebuild` 开头先记 `stick`（`_stickBottom || 归一化位置 <= 0.02`），
  结尾 `if (stick)` 才贴底 + StopMovement；不贴底时**完全不碰**滚动位置，惯性也不掐。
- **两个该贴底的时机显式化**：`OpenChat`（换人要从最新一条看起）、`SendInput` 成功分支
  （自己刚那句要在眼前）。用一次性开关 `_stickBottom`，`Rebuild` 用完置回 false ——
  否则它又变成一个"永远贴底"的开关，和第三条白改。

## 关于"避免其他区域对滚轮的反应"

这条**早就有**且没被我改动：`WorldWheelGate` 补读游戏相机的那两个 Update，
判据是 `面板开着 + 指针在整块面板矩形内 + 这一帧确实滚了`（`WheelIsOurs()`）。
按整块面板判而不是按单个滚动框判，所以标题行、动作条、输入框上滚一下也不会缩放地图；
面板外照常归游戏。本轮只是让面板内那两块**真的接住**滚轮，隔离那半不用动。

## 验证

- `dotnet build AIWord.csproj -c Release` → 0 警 0 错。
- 新契约 `tests/test_scroll_feel.py` 六条（命中板两份、viewport 两处、贴底条件、
  意图一次性消费、增量贴底保护未被拆、没滚不接管）。
  变异六条**全部确实红**：删 UiKit 命中板 / 去掉 viewport 赋值 / 改回无条件贴底 /
  不消费 `_stickBottom` / 拆掉 `!fits` 早退 / 去掉 `Mathf.Abs(d) < 0.01f`。
- 全量 `python -m pytest tests -q` → **201 passed**（WorkBuddy 11:5x 基线 195 + 本轮 6）。
- **互查了 WorkBuddy 11:5x 的排版修复**：`ReadW` 固定宽锚点与 `FitReadText` 的
  Overflow→Truncate 切换都还在，`test_prompts_store.py` 37 条全绿 —— 我这两处编辑没盖掉他们的。

## 没验的

- **未投放**（游戏开着，pid 38812 是 11:47 那局）。投放后要真机看：
  ① 左栏在**行缝和列表下方空白**处滚轮是否生效（这是本轮的主命题）；
  ② 消息流往上翻历史时，来新字/15 秒名单重报**不再把你拽回去**；
  ③ 拖拽松手后的惯性滑行是否还在（`Clamped` 模式下本来就没有回弹，别把它当成 bug）；
  ④ 换人、发一句仍然要贴底。
- **alpha 0 的 Image 在本项目 Unity 版本上到底吃不吃射线**，是推断不是实测。
  这是本轮最可能翻车的一环：若真机发现"缝里还是滚不动"，先怀疑这里，
  改法是把 `catcher.color` 的 a 提到 0.01（肉眼看不出，但保证有几何体）。
- 滚轮一格滚多远没调（`scrollSensitivity` 流里 30、别处 24，本来就不一致）。
  手感问题等真机看完再说，别在没有眼睛的情况下改数值。
- 三份 ScrollRect 实现（`UiKit.MakeScroll` / `Painter.ScrollBox` / `ModelPicker` 内联那份）
  **本轮没合并**。合并会顺带改掉内缩 3↔4 和滚动条取色，那是记忆线的视觉决定，
  不该由我这次顺手做掉。已把 ModelPicker 那份的同类缺口记在下面，等谁接。
- `ModelPicker` 那个下拉列表（`csharp/ui/ModelPicker.cs:599`）**同样缺命中板、同样没赋 viewport**，
  本轮没动它：它的内容通常一屏装得下，且不在用户圈的这两块里。要一起修请留言。


---

# 追加（12:2x）：滚轮生效了，但地图还是跟着缩放

用户回执：**「好消息：成功了；坏消息：我滚动的时候，游戏界面也会跟着放大或缩小」**

## 日志先说话（这次没猜）

`scripts/dev/watch_log.py -p "\[wheel\]"` 捞到的是：

```
[wheel] 滚轮拦截：补丁 2 个（面板开着）｜跳过 CameraCtrl.Update=468 CameraCtrl.LateUpdate=468
```

**跳了 468 帧，地图照样缩** —— 于是结论很干脆：缩放不在 `CameraCtrl.Update/LateUpdate` 里。
（顺带发现日志根本不在 `MelonLoader/Latest.log`，而在游戏的 **Player.log**，
`watch_log.py` 的开头注释就写着这件事——找错文件会把"跑得好"读成"没生效"。）

## 探测结果（ceildump，不是推理）

- `CameraCtrl` 成员表里 **`orthoSize` 只有 getter，没有 setter** → "拦 setter"这条路不存在；
  缩放本体走 `levelsData`（境界档位表）。
- `CameraCtrl` 有**三个**更新口：`Update` / `LateUpdate` / **`FixedUpdate`** —— 旧目标只列了前两个。
- 游戏的输入出口 `InputSDK` / `InputMgr` / `InputBase` 里**确实没有** Axis/Wheel/Scroll 类成员
  （`InputSDK` 只有 `GetKey/GetKeyDown/GetKeyUp(InputButton)`，是手柄那套）
  → 印证了"某个 Update 直接读 `UnityEngine.Input`"。
- `UnityEngine.Input` 在 **UnityEngine.InputLegacyModule.dll** 里，`GetAxis(String)` /
  `GetAxisRaw(String)` / `get_mouseScrollDelta()` 都是**托管方法**。
  旧注释写的"`Input` 那批是 internal call，补不了"是**没验过的假设**——
  本局日志里别的 MOD 正在用 DMD 补 `TMPro.TextMeshProUGUI::SetArraySizes`，
  说明这个环境里引擎方法是能被 Harmony 补的。

## 改法（两层，且各自带计数，好分辨哪层起了作用）

1. **目标补全**：`ZoomMethods` 加 `FixedUpdate`。
2. **直接拦轴**：给 `UnityEngine.Input.GetAxis` / `GetAxisRaw` 挂**后缀**，
   在"指针在开着的面板上"时把滚轮轴答成 `0`。
   - 为什么后缀而不是前缀：真值就在 `__result` 里。前缀拿不到返回值，
     要判"这帧到底滚没滚"就得**自己再读一次同一个 API** —— 而那个 API 正被我们拦着。
   - 于是判据拆成互不污染的两半：`Painter.PointerOnPanel()`（只看位置，绝不碰滚轮）
     和 `Painter.WheelIsOurs()`（`mouseScrollDelta`，没被拦的那个）。
     旧版 `WheelIsOurs()` 读的是 `GetAxis("Mouse ScrollWheel")` —— 拦上它之后自己会读到 0，
     **开关把自己关掉**。这条有契约钉着。
3. **留线索**：面板上被问过的**非滚轮轴名**记进日志（上限 6 个）。
   万一游戏用的是自定义轴名（不含 Scroll/Wheel），下一轮直接看名字，不用再猜。

## 验证

`dotnet build` 0 警 0 错；全量 **204 passed**（本轮 +3 条契约）；
变异六条全红：判据回读被拦的轴 / 位置判据掺滚轮 / 拦轴改前缀 / 不留轴名线索 /
漏回 FixedUpdate / 轴补丁不撤。

## 这一轮仍然没验的

- **引擎方法在 IL2CPP 下到底补不补得上** —— 装不上会有 `[wheel] ... 轴拦截装不上：` 一行，
  不会静默。真机先看这行有没有出现。
- 若轴拦截装上了、也抹过次数，地图**还是缩** → 说明它读的是 `Input.mouseScrollDelta`
  （那条我们故意没拦，因为面板自己的判据要用它）。下一步就得换成
  "拦 `mouseScrollDelta`、判据改读别的"，届时看日志里"其他轴"那栏给了什么。
- `FixedUpdate` 那层单独有没有用，靠"跳过 CameraCtrl.FixedUpdate=N"的计数分辨；
  本轮把两层一起投，是为了少让你重启一次，代价是要看计数才知道是谁起的作用。
