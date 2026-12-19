# 提示词收成三段

日期：2026-12-12　分支：linshu-fix

## 为什么做

玩家报的口径是「现在我的提示词应该只有三种：基础世界观、扩展世界观、聊天方式。基础世界观是
默认的最高世界观，玩家可以改，但要能回退，所以得有重置按钮」。

对着盘看，这个不满是有来由的：

- 页面上是三个分组（全局设定 / 自我人设 / 人设）加五条，玩家分不清哪条管什么。
- 出厂默认只有一句 `你是《鬼谷八荒》世界里的修士，正通过传音与玩家交谈。`——所谓"世界观"
  等于没内容，真正的设定得玩家自己贴。他贴了，就把这句唯一的默认**覆盖掉**了，
  而且贴的那份被 8000 字的框剪在表格半行（见 `../2026-12-12-NPC资料自动进提示词/README.md`）。
- 「恢复默认」按钮其实早就在（`MenuPanel.cs` 的 `ResetPrompt`），但回到一句话等于没得回退：
  他辛苦贴的设定和出厂的那句话，哪一个都不是他要的。

所以这一轮改的是**内容的层次**，不是按钮的位置。

## 定稿的结构

| 段 | key | 出厂默认 | 位置 |
|---|---|---|---|
| 基础世界观 | `world.basis` | 内置这份八荒设定全文（7719 字） | 第一段 |
| 扩展世界观 | `world.extend` | 空（空 = 不拼） | 紧跟基础设定 |
| 聊天方式 | `chat.style` | 原来 `world.rules` 那五条规矩 | 全局段末尾 |

`world.rules` 这轮**改名** `chat.style`：键名是文件名，改名等于旧键作废。数据根里当时只有
`world.basis.txt` 一个覆盖文件，没有 `world.rules.txt`，所以不需要迁移——这一点要记下来，
下次再动键名就得先看有没有人要迁移。

原来 `player.persona` / `persona.default` / `persona.suffix` / 每位 NPC 的 `persona.<id>`
**都不删**，收进「聊天方式」这一组当子项：它们的本质就是"这个人怎么说话"，
和段的分组口径同一层。`GROUPS` 因此从 `world/player/persona` 变成 `basis/extend/chat`，
界面按这个顺序摆，所以页面看上去正好三栏标题。

## 内置那份基础世界观

`brain/prompts/canon.py`，7719 字，来自玩家给的
`D:\QQfile\南的神识传音提示词6.0…\基础世界观.txt`（同一篇东西的完整版）。

- **写进 .py 而不是读旁边的 txt**：出厂默认一旦依赖运行时 IO，打包漏一个文件就变成
  "世界观整段没了"，而且没了是静默的——模型只会开始凭名字编。
- **单独成模块**：7700 字塞进 `store.py` 会把逻辑淹掉，它是数据不是代码。
- 落盘前逐字比过：`WORLD_BASIS == 源文件（CRLF→LF、去尾空行）`，`test_factory_basis_is_the_bundled_setting_not_a_sentence`
  再钉住开头标题 + 四个必须存在的章节词（练气 → 筑基 / 寿元 / 镇邪峰 / 琅琊阁），
  防止以后有人精简这份时把大妖名录整章删掉却改不到测试。

## 拼装顺序 = 稳定度

`compose()` 现在是：基础世界观 → 扩展世界观 → 聊天方式 → 关于玩家 → 你扮演「X」 → 游戏资料 → `persona.suffix`。

三段全局内容排在所有跟"这一位"有关的东西之前——同一局里换 NPC 说话时，前缀缓存能一路命中到
聊天方式那段。`world.extend` 前面加一行 `【扩展设定 · 与上面的世界观一起成立】`：模型得知道
这和基础设定是同一个世界，不是另起炉灶。**没写"冲突时谁赢"** ——玩家的私设很可能就是冲着
改设定来的，替他定优先级等于猜他心思。

## 界面侧跟着动了一处

`ShowMax` 从 6000 抬到 **12000**。不是为了画更多爽，是因为出厂默认现在 7719 字：
按 6000 走，玩家第一次打开「基础世界观」就落在只读预览，而那段**还没有落地成文件**
（没改过就没有 `prompts/world.basis.txt`），"去改文件"这条路对他不存在——等于新规矩把
「可改可重置」变成了不可改。12000 字 ≈ 48k 顶点，离 UGUI 的 65532 还有余量。

其余照旧：编辑框 `characterLimit = 0`（Unity 非 0 就是静默剪尾巴）、状态行报
`已 N 字 · 本段上限 M（快满自动扩）`、超长只读预览时给出文件路径、预览态保存直接拒。

## 数据怎么处置的

- 截断那份 `prompts/world.basis.txt`（8000 字、断在 `| 月落山 |`）**挪成** `world.basis.stale-8000.bak`
  留在原地，没删。`.bak` 既不是合法键也不匹配 `persona.*.txt` 的扫描，界面上不会出现幽灵行。
  挪之前比过：和附件是同一篇，只是粘贴时每段之间多出一个空行、且被剪掉尾巴——内容没损失。
- braind 已重启，`[prompt]` 那行现在是 `人设来源=空（游戏资料 0 项）｜system 7909 字`
  ——内置这份真的在每一轮发出去了。

## 这一轮的接线副产品

`Json` 少了个整数取值的口子：清单帧现在带 `allowance`，界面得读整数，所以补了
`Json.Int(d, key, fallback)`（原来只有 `Num` 返回 double，`Str` 返回字符串）。
`MenuPanel` 读它时给了兜底：**旧 braind 不发 allowance 就本地按同一规则推算**，
不然状态行会说"本段上限 0"。

测试 +3、改 1（`test_compose_order_and_fallbacks` 原来按 `\n\n` 切段断言，内置那份世界观自己
就带大量空行，切法直接失效——换成位置断言）。全量 **118 passed**。
harness 离线 14 项 0 失败，其中新加两项：清单里 `world.basis` 的 `text` 长度 > 5000（内置全文
确实到得了界面）、每行 `allowance >= 8000`。投放 `MOD_DngScv.dll` md5 `9730f9631f3bc3e314ed28b15971dc32`。

## 没验的

- `ShowMax = 12000` 依旧是算出来的，不是量出来的：真机上打开基础世界观会不会明显卡一下、
  InputField 的滚动区能不能看完 7700 字，实机判断。
- 8000 字 system 每轮都发：当前档位「千问 Flash」窗口 205824，装得下；换到小窗口档位
  （比如 4096）就会被 `_budget_warn` / 每轮 note 说破，但**没实测过**模型在 7700 字设定下的
  听话程度——它会不会把设定当背景板。
- 「恢复默认」在超长段上的手感：按钮在编辑框旁边，重置完列表帧重推、编辑框重新装载 7719 字，
  这一下有没有闪空帧，实机。
- 键名从 `world.rules` 换成 `chat.style`：如果哪位玩家的数据根里真有 `world.rules.txt`，
  这轮之后它就静默失效了。当前没有这种数据，但下次改键名要带迁移。

---

# 再追加（同日实机）：7700 字塞进一个 250 高的框

玩家原话：**「字超了，而且也看不到提示词的具体内容，也往下滑动不了」**

上面「没验的」第一条猜中了。三件事其实是三个独立缺陷叠在同一个框上：

| 症状 | 根因 | 修法 |
|---|---|---|
| 字超了（画到框外） | `MakeInput` 的文字是直接 stretched 在框上，**没有任何裁剪**，7719 字 ≈ 250 行一路画下去，压住「保存」和状态行 | 文字挂进 `Viewport(RectMask2D) → Content(ContentSizeFitter)` 两层 |
| 看不到内容 | 字色写死近黑 `0.10`，而暗色主题的 `Theirs` 底色是 `0.20` —— 对比度约 1.3:1，等于没字 | `UiKit.InkOn(bg)` / `InkDimOn(bg)`：按底色灰度推字色，浅色框配深字、深色框配浅字 |
| 滚不动 | 对着 `UnityEngine.UI.dll` dump 过成员表：这个 `InputField` **不实现 `IScrollHandler`**，它自己不吃滚轮 | 框上挂 `ScrollRect`（`viewport` + `content`），Viewport 放一张全透明但 `raycastTarget` 的 Image 吃射线，事件往上冒才轮得到它 |

顺带：换选一段时 `ToTop()` 把滚动位置复位，否则留着上一段滚到一半的位置，玩家会以为这段就这么长。

## 为什么用 ScrollRect 而不是自己写滚动

IL2CPP 下 MOD **加不了自己的 MonoBehaviour**（Unity 的消息泵不认新类型），所以滚轮、拖拽、
惯性这些只能交给内置组件。内置的 `ScrollRect` 是唯一现成的答案；`ContentSizeFitter` 也在同一份
dll 里，实测可用（顺手确认了 `Outline` / `Shadow` 也在，做描边投影时不必自己算顶点）。

## 没验的（这一轮新增）

- **光标位置**：`InputField` 的 caret 是它自己造的子对象，父节点到底是框还是文字层，没在
  这份成员表里看得出来的。若挂在框上，**滚到中间打字时竖线会画错地方**（字本身不受影响）。
  实机验：滚到第 100 行，点进去打字，看光标跟不跟。
- **拖拽语义打架**：`ScrollRect` 和 `InputField` 在同一个 GO 上都实现 `OnDrag` —— 拖动会
  既选字又滚。滚轮是主路径，暂时接受；真觉得别扭就把 `InputField` 的拖拽让位（做不到就换布局）。
- 7719 字的 `Text` 每次按键重算网格的开销：裁剪之后可见行少了，但 `TextGenerator` 仍要跑全文。
  打字会不会明显延迟，实机。
- 滚轮归谁这事还挂着（见 `2026-12-12-菜单与设置`）：面板上的滚轮要真归 `ScrollRect`，
  得先确认游戏那份地图缩放不抢。

## 又追加（同日第二轮实机）：裁剪做完了却只剩第一行

玩家原话：**「（1）字体依旧溢出」** —— 截图里那个框只剩 `# 八荒世界：基础世界观设定` 一行，
下面整片空白。上一轮"字超了"变成"字没了"，还是同一个框、同一个根因家族：**布局组件挂错层**。

`ContentSizeFitter` 只读**自己所在 GameObject** 上的 `ILayoutElement`（它拿 `GetSelfComponent`
去问 preferredSize，不遍历子物体）。上一轮的结构是

```
InputField(GO) → Viewport → Content(fitter) → Text
```

fitter 在 `Content` 上，`Content` 自己没有 `Text`/`Image`，问出来是 -1，高度就停在初始的
`sizeDelta.y = 40`；`Text` 在这层 40 高的容器里被按行截断 → 框里看到的就是第一行标题。
`RectMask2D` 是好的，滚动条算出来的范围也是对的——**内容自己就没长开**。

改成文字自己当内容：

```
InputField(GO：Image + InputField + ScrollRect)
  └ Viewport（RectMask2D + CanvasRenderer + 全透明吃射线的 Image）
      └ Text（anchorMin(0,1) anchorMax(1,1) pivot(0.5,1) sizeDelta(-12,40) + ContentSizeFitter）
```

`sr.content` 直接指向这个 `Text`，`horizontalFit = Unconstrained`（宽度跟视口，别被文字撑歪）、
`verticalFit = PreferredSize`（高度按 7719 字的行数长）。少一层少一处错，这也是 uGUI 自己
`Scroll View` 模板的摆法。

配套一处：`MenuPanel.ToTop()` 先 `LayoutRebuilder.ForceRebuildLayoutImmediate(sr.content)` 再
`verticalNormalizedPosition = 1f`。fitter 要等到下一帧布局才把内容撑高，在那之前设归位是按
**旧高度**算的——换到一段 7700 字的设定，玩家会停在半路而不是开头。

## 没验的（这一轮新增）

- 上一轮那四条（caret 归属、拖拽选字 vs 滚动打架、7719 字逐键重算网格、滚轮归属）都还没验，
  这轮只是让它们**能被验**——先看得见字才谈得上光标跟不跟。
- `ForceRebuildLayoutImmediate` 在 `Text` 上强制排一次 7700 字：换一段那一下会不会卡顿，实机。
- 内容宽度：`sizeDelta.x = -12` 是给视口左右各留 6，长中文段落换行位置对不对（尤其表格行），
  实机看一眼。

## 又追加（同日第三轮实机）：不再赌布局组件，改成当场算

玩家原话：**「还是没有解决，并且，玩家还看不到提示词的内容」**。截图里框内仍然只有
`# 八荒世界：基础世界观设定` 一行 + 光标，而状态行写着「已 7719 字」。

这两句放一起是**关键证据**：`Count()` 读的是 `_edit.text.Length`，它报 7719 →
**字全在框里，是画不出来**，不是被截断、也不是没送到。上一轮那版"把 fitter 挪到 Text 同物体"
的修法（DLL md5 `37cd0294…`，真机确认加载）没让它变好。

于是这轮不再依赖任何"等布局那一帧跑起来"的东西：

- **删掉 `ContentSizeFitter`**，改成 `UiKit.FitLongText(field, announce, log)`：
  先把 `horizontalOverflow = Wrap` / `verticalOverflow = Overflow` **按回来**（InputField 会按
  自己的口径改文字组件的设置，纵向一旦被改成 Truncate，就正好是"只剩看得进框的那几行"这个形状），
  再取 `Text.preferredHeight` 当场写进 `sizeDelta.y`，最后 `sr.content = rt` + `SetDirty()` +
  `UpdateBounds()` 让滚动范围立刻认账。
- **换段排一次不够**：那一帧视口宽度未必已定，`preferredHeight` 会按错宽度算出行数。
  所以 `MenuPanel` 留了 `_fit` 计数，换段给 4 帧、打字给 1 帧，在 `Tick()` 里补排，
  补完再 `ToTop()` 归位。`ToTop()` 里的 `LayoutRebuilder.ForceRebuildLayoutImmediate` 一并删掉——
  那是给 fitter 打的补丁，现在没有 fitter 了。
- **必须留证据**：`FitLongText` 的 `announce` 那一行会写
  `[prompt] 编辑框排版：视口宽 X 内容高 Y（生成行数 N·字数 M）溢出=纵向…/横向…`。
  前三轮全在猜，这一行把"到底算出了几行、溢出方式是什么"变成日志里能读到的事实。

测试侧把口径钉成"不许再欠一帧"：`AddComponent<ContentSizeFitter>` 出现在 UiKit 里就红，
`Mathf.Max(40f, t.preferredHeight + 6f)`、`sr.SetDirty()`、`verticalOverflow = Overflow` 三句必须在，
`MenuPanel` 里 `UiKit.FitLongText(_edit` 至少两处（换段 + 打字）。

## 没验的（这一轮新增）

- **仍然没排除"InputField 自己就是画不全"**。如果这版真机上还是一行，那答案就是：
  长文别用 `InputField.textComponent` 画。兜底形状已经想好——阅读用普通 `Text`（聊天气泡那套
  在本项目里真机证明画得动 7700 字级别的长文），点「编辑」才切进 InputField。这轮先看日志再决定，
  别提前把两条路都铺上。
- 7719 字每次按键都算一遍 `preferredHeight` 的开销（`_fit = 1` 已经把它压到每帧一次）。
- 光标归属、拖拽选字 vs 滚动打架、滚轮归谁 —— 前两条仍挂着；滚轮那条本轮单独处理，见
  `../2026-12-12-键位隔离/README.md` 的「再追加：门控借到了，滚轮还是双响」。
