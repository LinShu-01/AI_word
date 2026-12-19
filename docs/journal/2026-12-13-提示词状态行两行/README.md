# 提示词状态行改两行短字

## 症状（玩家原话级）
截图：打开「提示词」浮层，字数状态行 `已 7719 字 · 本段上限 8000，再贴 281 字自动扩到 16000`
从保存/恢复按钮右侧一路画到浮层外，越过边框。

## 证据
- 截图：`C:\Users\boy\.workbuddy\clipboard-images\clipboard-2026-12-13T01-01-06-933Z-0f9f65a7.png`
- 文案出处：`csharp/ui/MenuPanel.cs` 的 `Count()` 第 446-448 行
- 控件出处：`csharp/ui/MenuPanel.cs` 第 247-248 行
  - `MakeText("Stat", ..., TextAnchor.MiddleLeft, _font, false)` → 最后一个参数是 `wrap=false`
  - `UiKit.MakeText` 在 `wrap=false` 时设 `horizontalOverflow = Overflow`，文字不会被框宽裁剪
  - 框宽只有 `SetW - 462 - 16 = 222f`，装不下这一整句

**根因**：一行长文案 + 关闭 wrap + 横向 Overflow → 直接冲出浮层。不是字体大小问题。

## 定稿（先定稿再写码）

### 文案分支（`Count()`）
```
n < 0.8·a        单行：已 N 字 · 本段上限 A（快满自动扩）
0.8·a ≤ n < a    两行：已 N 字 · 本段上限 A
                       再贴 X 字自动扩到 2A
n ≥ a 且触硬顶    单行（靠 wrap 兜底）：已 N 字 · 到硬顶 A 了，再存会被拒
```
`cost`（"这段每轮都发给模型…"）仍接在末尾；n 很大时会自然折成第三行。

### 布局（提示词浮层底部，SetW=700 / SetH=452）
```
[保存 96×34][恢复默认 110×34]   x=240..454, y=376..410
[状态行 x=462 w=222 y=368 h=52]  wrap=on, MiddleLeft
```
- 顶部 368 > 编辑框底 366，不重叠；底部 420 < 浮层底 452。
- 两行 13 号字约 30px，52px 高足够；极端三行约 45px 仍放得下。
- 开 wrap 后，其他长状态消息（如"共 N 字，界面只画前 …"）也一起不再外溢，不需要逐个改文案。

## 验收清单
- [ ] 截图场景（7719/8000）显示两行，且都在浮层边框内
- [ ] 两行各自不超过约 17 个汉字（222px ÷ 13px）
- [ ] 保存/恢复默认按钮不被状态行压住
- [ ] 字数很远时仍是单行，不出现空行
- [ ] 触硬顶、超长 cost 时折行但不越界
- [ ] 字面测试钉住 wrap=true 与 `\n` 两行文案
- [ ] 真机看一眼（没跑就在回执里明说）

## 验证结果（2026-12-13）
- 改了什么：`csharp/ui/MenuPanel.cs` 两处——状态行 `MakeText` 的 wrap 由 false 改 true、
  框由 `(462, 376, w, 34)` 改 `(462, 368, w, 52)`；`Count()` 快满分支持改成显式两行（`\n`）。
- 加了字面契约：`tests/test_prompts_store.py::test_prompt_status_line_wraps_instead_of_spilling`。
- `python -m pytest tests/test_prompts_store.py -q` → **26 passed**（含新增那条）。
- 变异验证：把 wrap 改回 false、把 `\n再贴` 改回 `，再贴`，两条断言都变红 → 不是假绿。
- `dotnet build csharp/AIWord.csproj -c Release` → **4 个与本轮无关的历史错误**（改文件前就存在）：
  `Runtime.cs` 仍调 `InputMutePatch.TryInstall` / `WorldWheelGate.TryInstall`，这两个类现在是 `SetOpen`；
  `Painter.cs` 仍调 `InputGateProbe.DumpOnce` / `.Watch`，这两个方法 2026-12-13 随卡顿已删。
  本轮没碰这四个文件，也没顺手修（按"只做被要求的事"）。本轮改的 `MenuPanel.cs` 自身无报错行。

## 没验的
- 真机渲染未跑：打包/部署被上面 4 个历史编译错误挡住，需先修那处接线才能进游戏看。
- 截图场景（7719/8000）的两行实际断行位置、三行 cost 的观感，尚未真机确认。

## 收尾
- 详文留在本 README；不进 archive（本轮未完结）。
