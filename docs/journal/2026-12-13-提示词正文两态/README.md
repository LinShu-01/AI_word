# 2026-12-13 提示词正文可见：阅读态 / 编辑态两态

日期：2026-12-13　定稿草案来源：`../2026-12-13-清理与卡顿/README.md` 第 54–74 行
动手前声明：`协作交接.md` 11:19 条（三处他人名下文件已留言）

## 症状

玩家截图：提示词库列表有了、标题/状态行正常，但**正文框全黑/看不见内容**。
真机日志两行铁证：

```
[prompt] 编辑框排版：视口宽 420 内容高 40（生成行数 1·字数 14）
[prompt] 编辑框排版：视口宽 420 内容高 40（生成行数 1·字数 7）
```

14 = 占位文案「（空 = 这段不拼进提示词）」的字符数；7 = 另一段的短占位。
大脑那边 `world.basis` 7719 字、`chat.style` 931 字都正常下发，状态行读 `field.text` 也报对字数。

## 根因（不是公式错，是量错对象）

`UiKit.FitLongText(InputField…)` 读 `field.textComponent.preferredHeight` 当场算高度。
但 `InputField` 的 label 由它自己管：赋值 `field.text` 之后 label 未必同步、或已被重置回占位/单行，
量到的就是那 14/7 个字 → 高度恒 40 → 7700 字全在裁剪区外。补排 `_fit` 几帧也无济于事，
因为它永远量的是同一块没被写进去的 label。**这条路在 InputField 上走不通。**

## 定稿的状态机（玩家可见交互，先定稿再写码）

```
阅读态（默认）：普通 Text 放进 UiKit.MakeScroll 的 content
                高度 = 自己的 preferredHeight（聊天气泡真机已证明能画）
   │  点「改这段」                   ↑ 点「保存」/ 收到 prompts 帧
   ▼                                  │
编辑态：同一块矩形换成 InputField（multiLine，只加 RectMask2D 裁剪，
        不套 ScrollRect、不自己写它的高度 —— 那些都交给 InputField 自己管）
```

撤掉：`UiKit.MakeInput` 的 `scroll` 分支、`MenuPanel._fit` 补排、`FitLongText(InputField…)`。
普通 Text 走 `MakeScroll` 阅读框，高度仍当场按 `preferredHeight` 算（这条是聊天气泡验证过的路）。

## 为什么阅读态用普通 Text 就能看见

同一套 UGUI：聊天气泡的正文就是普通 `Text` 放进 `Painter.ScrollBox` 的 content，
高度靠手工换行算出来，真机 7700 字以内正常出画。InputField 的 label 没有这条保证
（它被 `InputField` 组件接管，`text` ↔ label 的同步时机不由我们控制）。

## 没验的（下次进游戏看这些）

1. 长段（`world.basis` 7719 字）阅读态**是否真的整段出画、能滚到底**——这是本轮要解的题本身。
2. 点「改这段」切到编辑态后，光标/打字是否正常、`InputField` 自身滚动是否够用（不套 ScrollRect）。
3. 保存与收到 `prompts` 帧是否都回到阅读态、且显示的是**新**文本不是旧快照。
4. 超 ShowMax（12000 字）段仍应是只读预览 + 提示改文件，不能被两态切换绕过去。
5. 本轮只改 C#、未重打 exe，DLL 需 `pack_mod.py` 投放才生效；游戏运行中会被正确拦下。

## 实施记录（11:19–11:3x）

改动落在三处（动手前已在 `协作交接.md` 11:19 留言声明地盘）：

- `UiKit.cs`：`MakeInput` 去掉 `scroll` 参数与其内的 ScrollRect/viewport/content 分支；
  删 `FitLongText(InputField…)`，新增 `FitReadText(Text, width, …)`。
- `MenuPanel.cs`：新增 `_readText/_readContent/_readBox` 与两态按钮；`SetMode/EnterEdit/CancelEdit`；
  `LoadEditor` 走阅读框量高、`SavePrompt` 回阅读态、`Tick` 去补排、`ToTop` 改从阅读框取 ScrollRect。
  编辑态的取消按钮命名 `_editCancelBtn`，避开换键捕获已有的 `_cancelBtn`（编译期 CS0102 撞过一次）。
- `tests/test_prompts_store.py`：钉旧形状的 `test_hands_do_not_cap_the_prompt_field`、
  `test_the_prompt_box_clips_and_scrolls` 改为钉新形状（后者改名 `test_the_prompt_body_reads_as_plain_text`），
  新增 `test_the_prompt_body_switches_between_read_and_edit`。

**探测（不猜 API）**：先用 ceildump 对着 `UnityEngine.UI.dll` / `UnityEngine.TextRenderingModule.dll`
确认 `Text.GetGenerationSettings(Vector2)`、`TextGenerator.GetPreferredHeight(string, TextGenerationSettings)`、
`lineCount` 都在桩里——这些是编译期成员，缺了 try/catch 救不了。

**验证数字**：全量 `192 passed`（基线 191 + 新增 1 条）；`test_prompts_store.py` 36 passed。
三轮变异（量回 0 宽 / 删 RectMask2D / 删两态显隐）**全部 rc=1 变红**，还原后 36 passed。
`dotnet build AIWord.csproj -c Release` → 0 警 0 错。

## 部署结果（11:44，游戏已关）

- 用户确认游戏完全退出后跑 `python scripts/dev/pack_mod.py`：自动 `dotnet build` 0 警 0 错，
  护栏通过、四名对齐。**新 DLL md5 `a3660cda4ea330c9562513889b10932d`**（11:44:27）。
- 三处产物 md5 暂存/游戏目录全对齐：DLL `a3660cda…`、exe `8070a9b3…`（未重打）、
  清单 `4c8b2867…`（未动）。新 DLL 里 UTF-16 字面量「改这段/恢复默认/保存」、
  UTF-8 成员名 `FitReadText`/`SetMode`/`_readBox`/`_editCancelBtn` 全部核到——两态代码确实进包。
- **这一份 DLL 同时带上了提示词线 11:1x 的斜纹出圈修复 + 11:3x 的气泡调色板返修**
  （同一工作树一次 build），那两条"未投放"欠账一并清掉。
- 待真机验（用户重开游戏后）：① 7719 字 `world.basis` 阅读态整段滚到底；② 点「改这段」切编辑态，
  打字正常、InputField 自身可滚；③ 保存 + 收到 prompts 帧都回阅读态并显示新文本；
  ④ 超 12000 字段仍只读；顺带看斜纹在框内、预设气泡不再刷黑界面。

## 真机返修（11:50，文字和框错位）

11:47 从 Steam 重开、11:50 反馈：正文文字画到框外、压住「改这段/恢复默认」按钮；
但状态行显示 7719 字、正文也画出来了 → **取数与两态切换都对，纯粹排版错**。

**两个确定的 bug**：
1. `_readText` 构造用了水平拉伸锚点 `(0,1)-(1,1)`，`FitReadText` 却把 `ReadW=425` 写进
   `sizeDelta.x`。拉伸态下 `sizeDelta.x` 是"相对父宽的偏移"，实际宽度 ≈ 438+425 = 863；
   量高按 425、渲染按 863，折行对不上 → 文字挤出框。
2. `FitReadText` 量完高度后仍留着 `verticalOverflow=Overflow`，文字无视 rect 高度继续往外画，
   直接压住下面的按钮。

**修法**：
- `MenuPanel.cs` 正文改 `UiKit.BoxAt(..., ReadW, ...)` 固定宽度定位（`anchorMin=anchorMax=(0,1)`），
  `sizeDelta.x` 才是真 425，和量高一致。
- `UiKit.cs` 量高那一下保持 `Overflow`（否则生成器只按当前 rect 高算、量不到全文），
  写完高度立刻切回 `Truncate`，让文字被框高约束、滚动交给 ScrollRect。

**验证**：编译 0 警 0 错；全量 195 passed（基线 194 + 新增宽度契约 1 条）；
三轮变异（宽度改回拉伸 / 量完不切 Truncate / 量高不设 Overflow）全部 rc=1 变红，还原后全绿。

**投放（12:07）**：用户关游戏后跑 `pack_mod.py`，自动 build 0 警 0 错，三处 md5 暂存/游戏目录全对齐——
新 DLL **`a19210fd95f747f711c5e080727b9725`**（取代 `a3660cda…`）、exe `8070a9b3…`、清单 `4c8b2867…`。
真机待验：错位是否消失、7719 字能否在框内整段滚到底不压按钮。

## 追加（12:1x）：编辑态滚轮滚不动 → caret 跟随

**真机结果**：排版返修（`a19210fd…`）**已通过**——用户 12:17 原话「成功了，成功显示出来了」。
但同条报新问题：「改动的时候不能用滚轮滑内容，只能靠方向键移动光标」。

**根因**（向用户讲人话）：编辑态是 `InputField`，只挂了 `RectMask2D` 裁剪（草案撤掉了 ScrollRect）。
这份游戏程序的 `InputField` **没有 OnScroll / IScrollHandler**，整个游戏程序集里也没有任何
IScrollHandler（见 `WorldWheelGate.cs` 注释实测），所以滚轮事件根本没人接。方向键之所以有用，
是 Unity 在 `caretPosition` 变化时自动把光标（连同视图）滚进可视区——那是 InputField 自带的跟随。

**修法**：把滚轮翻译成"caret 上下移一行"，走 Unity 那条现成的跟随路，不新造滚动系统、不碰刚验过的阅读态：
- `MenuPanel.EditWheelTick()`：每帧读 `Input.mouseScrollDelta.y`（`GetAxis` 被轴拦截抹成 0，不能用），
  边沿触发（一格滚轮连报多帧，只挪一次）；指针必须落在编辑框矩形内；
  按 `ReadW` 宽度 `TextGenerator.Populate` 全文、取每行 `startCharIdx` 定位 caret 所在行，上下移 `WheelLines=3` 行；
  写回 `caretPosition` + `ForceLabelUpdate()` 让 Unity 立刻跟随。

**编译期坑（ceildump + 编译探针实证，别猜）**：Il2Cpp 的 `lines` 集合**没有 `.Count`**，
行数只能问 `TextGenerator.lineCount`；`lines[i].startCharIdx` 索引器可用。
探针验证过的写法已进 `EditWheelTick()`。

**验证**：编译 0 警 0 错；全量 **205 passed**（本文件 38 条，新增滚轮契约 1 条）；
四轮变异（不写回 caret / 去掉 Tick 接线 / 去掉边沿触发 / 去掉矩内判定）全部 rc=1 变红，还原后全绿。

**投放（12:40）**：用户关游戏后跑 `pack_mod.py`，自动 build 0 警 0 错，三处 md5 暂存/游戏目录全对齐——
DLL **`3c149b914f921a35e1cd6e6940bc1e88`**（取代 `a19210fd…`）、exe `8070a9b3…`、清单 `4c8b2867…`。
包内核到 `EditWheelTick`/`_wheelActive`/`WheelLines` 成员名，滚轮接线确实进包。
真机待验：编辑态滚轮能否滚长文、方向对不对、一格挪 3 行手感、停滚后是否停住。

## 收尾

详文留本 README；交互定稿草图在「清理与卡顿」那篇，两边互相引用。
