# 模组情报移植（linshu-fix C 组 → AI_word）

日期：2026-12-13 14:1x　来源：`agent_loop` @ `1022521` 的提交 `60322b6`（模组情报：共识/传闻/保密，20 文件）

## 需求

用户：「现在 workbuddy 在移植通讯录功能，你现在可以移植哪个？保证你俩可以同时干，
主要是功能移植，界面 ui 布局你来决定。」

选定 C 组「模组情报」。三条理由写在交接单声明里，这里只记执行边界。

## 与并行工作的边界（这条决定我能做成什么样）

| 我不碰 | 谁在碰 | 后果 |
|---|---|---|
| `csharp/ui/Painter.cs` | WorkBuddy D1 筛选条 / 记忆线头像段 | 面板入口只能挂在 `MenuPanel` 的 ☰ 菜单，不能改主界面布局 |
| `brain/agent/dialogue.py` | WorkBuddy D5「玩家名录让 NPC 感知」 | **工具在回合里的调用点我不接**，只把挂载点留好 |
| `brain/llm/context.py` | 同上（D5 也要差分段 provider） | **C4「模组志」差分段推到最后**，等 D5 落地 |
| `protocol.py` 的通讯录分派 | WorkBuddy | 我的 intel 消息走新建的 `rpc/` 注册表，不进那个 switch |

所以本轮交付到：**探测 + 存储 + 分级 + 工具注册表与只读工具 + 面板 + 协议 + 契约测试**；
"NPC 真能在话里提到某个模组"那一步要等 `dialogue.py`/`context.py` 空出来。
这不是偷懒，是避免两个人在同一个 provider 机制上互相覆盖。

## 顺带补的地基（清单 §三.1 点名的瓶颈）

`brain/tools/`、`brain/config/`、`brain/transport/rpc/` 三个目录到今天仍是空的。
C 组必须用它们，所以我一边移植一边把形状定下来，**并且做成注册表式**，
让 WorkBuddy 的 `rpc/contact.py`、以后的插件发现都能直接插进来，不用再改分派入口。

## 旧实现的落点（读代码前先登记，避免凭印象搬）

| 旧 | 新 | 说明 |
|---|---|---|
| `storage/mod_intel_store.py` 238 行 | `brain/storage/mod_intel_store.py` | 数据层 |
| `csharp/intel/ModIntelScanner.cs` 247 行 | `csharp/GameAdapter/ModIntelProbe.cs` | 放 `GameAdapter/` → csproj 已覆盖，不用改工程文件 |
| `tools/mod_intel_tools.py` 116 行 | `brain/tools/mod_intel_tools.py` | 前置 `brain/tools/registry.py` |
| `csharp/UI/ModIntelPanel.cs` 541 行 | `csharp/ui/ModIntelPanel.cs` | **UI 按新项目形态重排，不照搬侧栏** |
| `transport/ws_channel.py` +43 | `brain/transport/rpc/intel.py` | 注册式，不进大 switch |
| `agent/system_prompt.py` +15 | 待 `context.py` 空出来 | C4 |
| `tests/test_mod_intel_{store,contract}.py` | `tests/` 同名 | 断言逐条搬，别只搬形状 |

## 面板形态（我定的布局，草稿——等旧实现的 token/三态语义核实后定稿）

旧版是"设置面板左侧多一栏"，新项目没有那个结构。改成**又一层卡片浮层**，从 ☰ 菜单进，
和设置页、提示词页同一套层序（ESC 与关闭按同一层序回退）。

版面（沿用 `SetW=700` 的卡片栅格，`x=16` 起、列间距 8）：

1. **状态区**（顶部，一屏唯一实心主按钮在这）：未开启 → 一句"开了之后 NPC 会知道你装了哪些模组"
   + 实心「开启」；已开启 → 已收录 N 个 + 次级「重新扫描」+ 次级「关闭」。
2. **确认层**：开启要过一层确认卡（叠在设置卡之上），确认的是"要让玩家名册/AI 读到本机模组清单"
   这件事本身——旧实现用一个 token 卡这一步，具体语义待规格核实后照搬其**意图**而不是照搬控件。
3. **扫描进度**：一条进度条 +「正在扫描 i/N」。进度条**不带旋转**，所以可以走 `UiKit.BoxAt`
   （见 PLATFORM_NOTES §40：带旋转的元素才不能用 BoxAt）。
4. **列表**：分页，行 = 模组名 + 分级胶囊（共识/传闻/保密三色）+ 左侧选中条；
   底部「上一页 / 2·7 / 下一页」。分级胶囊三色必须和卡片底各差两档，不许出现"灰字压灰底"。
5. **详情**：选中行下方展开（不另开一层，免得玩家要关两层才能继续）：描述全文 + 三个分级按钮。
   谁是主按钮随状态走：**未确认时是「开启」，确认后是「重新扫描」**，同一屏不出现两个实心。

## 没验的（开工前就写在这儿）

- 旧实现的 token 到底防什么、"三态按钮"是哪三态、分页每页几条 —— 等规格回来核实，**不许凭对照表的措辞写**。
- `g.mod.modDatas` 在本项目这版游戏里到底存不存在、字段叫什么 —— 必须先 ceildump 探，
  探不到就整体降级并打一行日志（项目铁律 4），不许裸猜字段名。
- 面板要真机看层序：☰ → 模组情报 → 确认卡，ESC 该一次退一层还是退到底。


---

# 进度（14:3x）：Python 侧收口，C# 未动

## 规格核实（派子代理读旧代码，不是照对照表的措辞写）

几条**推翻了我草稿里的判断**：

- **token 确认卡确认的是 token 开销**，不是安全凭据。旧文案是"每回合可能多耗约 3~8%"，
  防的是玩家不知情烧钱，取消要回滚开关。我草稿里写的"确认清单被读到"是错的。
- **传闻级是默认档且不写键**：`visibility` 字典里只留玩家真正改过的。文件因此小且可读，
  也意味着"改回传闻"= 删键，不是写一个 `rumor`。
- **保密级整条消失且不提示"有东西被隐藏"** —— 提示本身就泄露了"玩家藏过东西"。
- **关闭开关时不摘工具表**，只在执行时硬拒。理由和提示词前缀缓存有关：摘表会让整段上下文缓存失效。
- **按级裁剪在工具层**，`store.list_mods()` 是全量带级（面板要能看见保密档并改回来）。
- 旧面板用"上一页/下一页"**替代 ScrollRect**，因为旧项目认定本游戏 `ScrollRect+RectMask2D` 不渲染。
  **这条旧坑已被我们 12:1x 真机证伪**（移植清单 §二 D8 已改判为 `[已关闭]`）——所以新面板可以真滚动。
- 扫描器三源：`g.mod.modDatas`（字段名运行时探测候选并缓存）→ `loadModNames` →
  兜底数目录（`steamapps/workshop/content/1468810/*` 与 `ModExportData/*`，须含 `ModCode/dll/MOD_*.dll` 且非自身），
  另有 `MelonLoader/Mods/*.dll`。每源独立 try，失败只一行日志继续下一源。

## 已落（全在新文件，除标注的三处共享文件）

| 文件 | 内容 |
|---|---|
| `brain/storage/mod_intel_store.py` | 数据层 + 三级语义 + 摘要生成（含纪律尾、预算省略号、孤儿键清理、旧 `hidden` 名单迁移） |
| `brain/tools/registry.py` | 只读工具注册表（地基，`table()` 与 `execute()` 分离） |
| `brain/tools/mod_intel_tools.py` | `query_mod_intel`：留空列全部、先精确后子串、多命中给候选、按级裁剪 |
| `brain/transport/rpc/__init__.py` | 注册式分派（地基，替掉往 `hub.handle` 堆分支的做法） |
| `brain/transport/rpc/intel.py` | 四条请求 → 统一回一帧 `mod_intel` |
| `tests/test_mod_intel_store.py` | 11 条 |
| `tests/test_mod_intel_contract.py` | 9 条 |

改的共享文件（三处，都按 WorkBuddy 13:2x 的避让要求）：
`protocol.py` 加 4 个 REQ + 1 个 EV + 构造器、`CHROME_KINDS` 加一项；
`hub.py` 在**未知帧兜底之前**插 3 行问注册表。`session.py`/`boot()` **没动**。

## 三处按新项目改形（没照搬）

1. **开关自存 `mod_intel.json`**，不进共享 config 白名单 → 省掉一个跨语言键名同步点，
   也不用碰记忆线的 `settings.py`。原计划的 `brain/config/whitelist.py` 因此**不建**：
   这个开关只有一个读者，为它建白名单是给假想需求做设计。
2. **路径自己算**（`data_root() / "mod_intel.json"`），不往 `paths.py` 加函数——那是并行那条线的文件。
3. **`mod_intel` 不进 boot**。面板打开才要数据；进 boot 既多推一屏模组，
   又会打破另外两条线按帧序列断言的测试（他们刚为 `categories` 各加过一项）。有契约钉住。

## 验证

全量 `python -m pytest tests -q` → **262 passed**。
变异九条**全部确实红**：传闻级漏描述 / 不清孤儿键 / 超预算静默丢 / 丢纪律尾 /
不迁移旧 hidden / 关了仍注入 / 注册表不被问 / chrome 名单漏项 / 未知帧被吞 / 关闭时摘表。

## 还没做（下一轮）

- **C2 `GameAdapter/ModIntelProbe.cs`**：先 ceildump 探 `g.mod.modDatas` 在不在、字段叫什么，
  不许裸猜（铁律 4）。探不到就整体降级并打一行日志。
- **C1 `ui/ModIntelPanel.cs`**：按上面那张版面做，**不碰 `Painter.cs`**（WorkBuddy 刚在 14:2x 落了
  D1 筛选条，那文件现在归他们动）。入口走 `MenuPanel.cs` 的 ☰ 菜单一行。
- **C4 差分段注入 `llm/context.py`**：WorkBuddy 13:2x 说这文件他们不碰（归我），
  但 D5 也要同一个 provider 机制——**先在他们动手前把机制定下来**，否则两边各写一套。
- `docs/features/模组情报.md` + CHANGELOG 一条。 → **本轮已补**（见下面那条进度）。


---

# 进度（本轮）：C2 探测 + C1 面板落地，C# 侧接线有契约

## 探测结果（先 ceildump 再写码，铁律 4）

`g.mod` → `ModMgr` 确实存在，`modDatas` 是 `List<ModProject.ProjectData>`，
成员就叫 `name / desc / author / ver`（另有 `soleID / tags`）；`ModMgr.loadModNamespace` 是 `List<string>`。
**所以这版采集侧没有旧项目那套"试一堆候选名再缓存命中"**——形状是实测的，读不到就是真没有。
`FileVersionInfo` 在 IL2CPP 桩上不是 `System.Diagnostics.FileVersionInfo` 的裸名（CS0103），
必须全限定 `System.Diagnostics.FileVersionInfo.GetVersionInfo`，因为游戏侧引的是拆分后的 `System.dll`。

## 落了什么

| 文件 | 内容 |
|---|---|
| `csharp/GameAdapter/ModIntelProbe.cs`（新） | 四段、一段一帧泵（`Begin/Step/Take/Cancel`），每段单独 try |
| `csharp/ui/ModIntelPanel.cs`（新） | `partial class MenuPanel`：状态行 + 主按钮、清单翻页 10 行、详情 + 三个等级标签、行内确认 |
| `csharp/bridge/Protocol.cs` | 4 个 `Req*` + `EvModIntel` + 4 个构造器（键名与 Python 侧一字不差） |
| `csharp/ui/MenuPanel.cs` | 改 5 处：`partial`、☰ 三行 + `Row("模组情报", 2, ToggleIntel)`、`Tick()` 里 `IntelTick()`、`CloseMenu()` 里 `CloseIntel()`、`CloseTop()` 首条 `_intel` 分支 |
| `csharp/ui/Painter.cs` | **只加一行**：`EvModIntel` → `_menu.TakeModIntel(f)`（WorkBuddy 的地盘，加在 `Apply` 开头） |
| `tests/test_mod_intel_contract.py` | 从 9 条加到 **14 条**：补 C# 接线 4 条 + 版面预算 1 条 |

声明里说好的第三个文件 `tests/test_mod_intel_panel.py` **没建**：C# 侧接线和版面预算与协议契约
是同一件事的回归，拆两个文件会让"面板改了但忘了接帧"只红一半。口径记在这儿，免得别人找。

## 两个当场算出来才对的问题

1. **版面会溢出 38px**。今天已经在两条线上各撞过一次"内容挤出卡片"，所以这次投放前先求和：
   `78 + 40 + 34(进度条支) + 28×10 + 32 + 34 + 56 = 554 ≤ 560`。
   原来是 `84 + 44 + 30 + 30×10 + 36 + 38 + 66 = 598`。**并且把这条算术做成测试**
   （`test_intel_page_fits_the_card`，从源码里抠 `y` 光标），不是我手抄一个数——
   手抄的那个版本改一行源码它照样绿，等于没钉。
2. **`CloseIntel()` 与 ESC 层序**：`CloseTop()` 里 `_intel` 分支必须排在 `_settings`/`_menu` 之前，
   否则开着模组情报按 ESC 会先退到菜单，玩家以为卡住。这条由 `test_menu_wires_the_page_in_four_places` 钉。

## 验证

- 主工程 `dotnet build -c Release`：**0 警告 0 错误**。
- 全量 `python -m pytest tests -q`：**267 passed**（本轮 +5 条 C# 契约）。
- 变异三轮，还原后全绿：`IntelPerPage` 10→12 → 版面测试红；详情 `Well` 高 56→96 → 红；
  抹掉 `Tick()` 里那行注释 → 接线测试红。

## 真机冒烟清单（投放后才能勾）

- [ ] ☰ 第三行「模组情报」进得去，ESC 一次退这层、再按退菜单（层序）
- [ ] 没开时主按钮是「开启」；开了之后主按钮变「重新扫描」，「关闭」是描边次级
- [ ] 「重新扫描」进度条 1/4→4/4 逐段跳，慢盘上不卡帧（一段一帧）
- [ ] 扫到的条数与 `ModExportData`/`MelonLoader/Mods` 实际相符；**自己（AI辅助）不在清单里**
- [ ] 一条都没扫到时提示说明是哪个源空了，而不是显示空列表
- [ ] 点一行出详情，三个等级标签点了有回执、重开面板还在（写盘生效）
- [ ] 「关闭」走行内确认，取消后状态没变
- [ ] 每页 10 行、翻页不越界；满页 + 选中详情时底部不溢出卡片

C4 之后补三条（16:1x，投放后才有意义）：

- [ ] 开着「模组情报」跟 NPC 说一句，braind 日志 `[prompt] … system N 字` 比关掉时**多约 300 字**——
      这是"模组志真的进了上下文"最省事的判据（比问 NPC"你知道我装了啥"更硬）
- [ ] 把某个模组定成「保密」再聊一句：它的名字不该出现在 system 长度里，NPC 也不该提"有东西被藏"
- [ ] 关掉开关聊一句：模组志整段消失，而世界观/人设那几段**一个字没变**（前缀缓存没被打穿）

## 投放状态（13:5x 已投）

13:4x 收工时游戏在跑（pid 35172）→ 当时未投放。用户关游戏后跑 `python scripts/dev/pack_mod.py`：
构建 0 警 0 错，**DLL `f6218d04…`（13:51:36）/ 清单 `4c8b2867…` / 大脑 exe `a9aa1c98…` 三者均沿用**——
说明 WorkBuddy 13:51 那次是从同一工作树构建的，我这批 C# 已在那份包里。清单没变 ⇒ 不需重导，重启游戏生效。
好消息：`find dist -name AIWordBrain.exe -newer brain/transport/hub.py` 有结果，
说明 WorkBuddy 13:4x 重打的 exe（`a9aa1c98…`）**已经含我这批 C 组 .py**，
下次游戏关掉只需 `pack_mod.py` 换 DLL，**不用重打 exe**。


---

# 真机第一轮（13:5x）：面板能开、扫描跑完，但"扫到 0 个"

## 现象与证据链

用户实机：☰ → 模组情报 进得去、布局没溢出、点「重新扫描」后回执是**「扫到 0 个」**。
但 `Player.log`（`%LOCALAPPDATA%\LocalLow\guigugame\guigubahuang\Player.log`）里同一时刻是：

```
[intel] modDatas 收到 80 条
[intel] loadModNamespace 补了 42 个名字
```

三条排除法把根因钉死，没有靠猜：

1. **没有「第 4 段失败」** → `Directory.GetParent(root)` 没抛 → `Root()` 算出来的是真路径；
2. **没有「导出目录兜底数到 3 个」**（磁盘上 `ModExportData/` 确实有 `Mod_6IQP2l`/`Mod_Jgmg5L`/`Mod_TgS7k2`
   三个带 `ModCode/dll/MOD_*.dll` 的目录）→ 第 4 段是在 `if (_items.Count > 0) return;` 早退的
   → **探测侧收到了条目**；
3. 回执是「扫到 0 个」且**没有「另丢弃 N 条」** → 存储层 `count=0, dropped=0`。

结论：丢在**发送的序列化**和**接收的静默跳过**这两处，采集本身是好的。

## 根因

`csharp/app/Json.cs` 的 `Emit` 只认 `Dictionary<string,object>`。我的条目是 `Dictionary<string,string>`：
列表那层靠协变命中 `IEnumerable<object>`，元素两层都不命中 → 掉到兜底 `Convert.ToString` →
每个条目变成 `"[System.Collections.Generic.Dictionary…]"` 这样的字符串。
大脑侧 `replace_mods` 的 `if not isinstance(it, dict): continue` **不计 dropped** → 全丢且无声。

顺带一条环境事实：这台机器**没有 `MelonLoader/Mods` 目录**（官方模组器布局，模组在顶层 `Mods/`
和 `ModExportData/`），所以第 3 段恒空是正常现象，不是 bug。

## 修了什么

| 处 | 改法 |
|---|---|
| `csharp/app/Json.cs` | `Dictionary<string,object>` 专用分支换成通用 `IDictionary`/`DictionaryEntry` 分支 |
| `csharp/tests/harness/Program.cs` | 新增 `JsonChecks()`（`--selftest` 内，离线不连大脑）：`ModIntelSave` 写出后 `Parse` 回来，断言每条是**对象**且 `name/desc` 原样 |
| `brain/storage/mod_intel_store.py` | 非字典条目计入 `dropped`，不再静默跳 |
| `brain/transport/rpc/intel.py` | 回执文案补上"形状不对"这一类 |
| `csharp/GameAdapter/ModIntelProbe.cs` | 每段改报**实收**（原来只报 `list.Count`，80 条全读不出 name 时照样打"收到 80 条"）；四段全空时打 `root` 与 `ModExportData 存在=` |
| `csharp/ui/ModIntelPanel.cs` | `IntelTick` 加一行 `[intel] 送出 N 条` |
| `tests/test_mod_intel_contract.py` | 新增 `test_bad_shape_items_are_reported_not_swallowed` |

## 验证

- harness `--selftest`：修复前 **27 项 3 失败**（正是那三条往返断言），修复后 **0 失败**。
- 主工程 `dotnet build -c Release` 0 警 0 错。
- 全量 pytest **272 passed**；变异一轮（把 `dropped += 1` 改回 `continue`）→ 新契约红，还原 md5 一致后复绿。
- 投放（用户 14:0x 关游戏后）：`pack_mod.py` 构建 0 警 0 错，**DLL `4287c46e6bdf908207fb348a52579443`**
  （已变，说明 `Json.cs` 进包）；清单 `4c8b2867…` / 大脑 exe `a9aa1c98…` 沿用 ⇒ 不需重导，重启游戏生效。
  **重启后待复验**：清单里应出现 `Mod_6IQP2l`/`Mod_Jgmg5L`/`Mod_TgS7k2` 与游戏内条目，随后走那八条。

## 我给自己记的一条

「面板显示 0 个」和「日志说收到 80 条」同时成立时，**别在中间环节猜**：把这条链上每一环都变成可观测的
（每段报实收、发送报条数、接收报丢弃原因），下次一个日志就能定位。这轮之所以要靠排除法反推，
就是因为我在探测侧只打了 `list.Count` 而不是实收数。


---

# 真机第二轮（14:1x）：数据通了，但「点扫描后界面变黑」

## 先说好消息：上一轮的根因修对了

`Player.log` 现在是 `[intel] modDatas 80 条，实收 79 条` → `loadModNamespace 42 个，实收 41 个`
→ `[intel] 送出 120 条`，`mod_intel.json` 落盘 **40 条真名 / 真作者 / 真版本**（`MAX_MODS=40` 截到 40）。
`Json.cs` 那条判据（harness 的 `JsonChecks()` 往返）修复前红 3 条、修复后 0 失败——链路是通的。

## 黑屏不是扫描失败，是我把"刷新"写成了"重建浮层"

日志里扫描之后**没有任何异常**，所以不是崩，是画错。两条叠在一起：

1. **背板叠加**：`MenuPanel.Card()` 每次都 `_scrim = MakeButton("Scrim", 黑色 0.34)` 并**覆盖字段**，
   旧的那张再也没人销毁。而我的 `RefreshIntel()` 是 `Destroy(_intel.gameObject)` + `OpenIntel()` →
   又调一次 `Card()`。扫描四段 + 收尾共刷 5 次 → **5 层黑背板**，合成不透明度
   `1-(1-0.34)^5 ≈ 0.87` → 面板在玩家眼里就是黑的。
2. **淡入被重放**：`Card()` 把 `CanvasGroup.alpha` 归零、`_cardT=0`，逐段重建让卡片一直停在近乎透明。

第 2 条也解释了为什么"看起来只剩一块黑"——卡片自己也没画实。

## 修法（钉在机制层，不是只补这一页）

| 处 | 改法 |
|---|---|
| `MenuPanel.Card()` | 开头先 `DropCard()`：一层浮层配一层背板，谁建谁负责收上一张 |
| `ModIntelPanel` | 拆出 `PaintIntel()` = `Clear(_intel)` + `Head` + `BuildIntel`；`RefreshIntel()` 只在卡片不存在时才 `OpenIntel()`，存在就 `PaintIntel()` |
| 契约测试 | `test_intel_refresh_repaints_instead_of_rebuilding_the_card`：断言 `Card()` 里 `DropCard();` 在 `_scrim =` **之前**，且 `RefreshIntel` 里没有 `Destroy(_intel.gameObject)` |
| `mod_intel_store._clean` | 剥掉 TMP 富文本标记（真机：`<size=25><color=#FF0000>种族框架</color></size>`），剥在入口 → 面板/摘要/工具三条出口都干净 |

## 验证

全量 pytest **274 passed**（+2 条）；变异两轮都逼红（去掉 `DropCard()`、把 `RefreshIntel` 改回销毁重建）；
还原后 md5 与备份一致；主工程 0 警 0 错。

## 另一件要确认的事（不是 bug，是玩家操作）

落盘的 `enabled` 现在是 `false`——清单里 40 条但开关关着，NPC 读不到。
截图第一张还是「已开启」，说明中途点过「关闭」。内联确认那条交互得在真机再看一眼：
是不是**取消按钮的命中区压到了别的控件**。

## 投放状态

改完游戏又开着（pid 10032）→ 当时未投放。用户 14:1x 关游戏后 `pack_mod.py`：构建 0 警 0 错，
**DLL `d993659186f030ecef03551ee016cbdb`**（`f6218d04…` → `4287c46e…` → 本值，三轮都如预期变化，
没投过"没变的包"）。清单 `4c8b2867…` / 大脑 exe `a9aa1c98…` 沿用 ⇒ 不需重导，重启游戏生效。
**重启后接着验八条里的 2~8**，并专门看内联确认的取消按钮有没有被别的控件抢命中区。


---

# 真机第三轮（14:2x）：黑屏修对，但暴露"大脑 exe 是旧的" + 简介改右栏

## 黑屏的修复生效了

用户实机截图：面板正常、清单 10 行、分页 `1/4 共 40 个`、三档定级按钮、回执
「扫到 40 个，另丢弃 80 条」都在。背板叠加那条判据（`Card()` 先 `DropCard()`）起作用。

## 但名字还是带标记 —— 不是剥离没写，是**跑的大脑不是新代码**

截图里行名仍是 `<size=25><color=#FF0000>种族框架</…`，回执文案也还是旧措辞。
`_clean` 的剥离在 `brain/storage/mod_intel_store.py`（14:0x 改的 .py），
而我 14:1x 只跑了 `pack_mod.py`——它只把 **13:3x 那份 exe** 原样拷进包。
判据：`find dist/brain -name AIWordBrain.exe -newer brain/storage/mod_intel_store.py` 为空。
⇒ 顺序必须是 `pack_brain.py` → `pack_mod.py`，已记 **PLATFORM_NOTES 54**。

顺带一条数据侧后果：旧名（带标记）当过等级键，重扫后名字变干净 ⇒ 那些等级键成了孤儿被清掉。
`replace_mods` 本来就是"按名字保等级"，所以玩家若已经定过级，这次会回到默认「传闻」。

## 简介从"清单下面一块"改成右栏（用户示意图）

原布局把说明塞在左栏底部 `Well(..., 56f)`，而描述最长 300 字 → **必然溢出卡片**，
截图里那段直接压到主界面的输入框上。按用户的示意图改成右侧栏：

| 项 | 值 | 说明 |
|---|---|---|
| 卡片宽 `IntelW` | 1000 | 主面板 `PanelW=1040`，居中后 x=20；测试钉 `IntelW + 32 <= PanelW` |
| 左栏 `IntelListW` | 600 | 清单 + 分页 + 定级（`BuildIntelLevels`） |
| 右栏 | x=636 宽 348 | 标题「该模组简介」+ 选中名 + 描述框，**高度 = `SetH - 16 - by`** 顶到卡片底 |
| 表头 | 跨整张卡 | 状态行 + 三颗按钮贴右边缘，不再挤在左栏里 |

左栏纵向预算从 554 降到 498（简介不再占那 56+34）。

## 验证

- 主工程 0 警 0 错；全量 pytest **279 passed**。
- 版面判据同步改写并变异验证：`IntelW` 1000→1100 → 红（超出主面板）；右栏高度写成死值 120 → 红。
- 投放（用户关游戏后）：`pack_brain.py` → `pack_mod.py`，
  **DLL `1ce490a3e1c0245f919dcf37a17144ff`、大脑 exe `6fea5be38f9221d25e0dd6502475f9b3`**（两个都变了），
  清单 `4c8b2867…` 沿用 ⇒ 不重导，重启游戏生效。

## 下一轮真机要看

1. 行名是否已剥成 `种族框架`（验大脑 exe 真的换了）
2. 右栏简介：选中长描述的模组，看 300 字会不会溢出边框
3. 满页 + 定级 + 右栏同时存在时左栏不溢出
4. 内联确认「算了」按钮的命中区（`enabled=false` 那次是不是误点）


---

# 动态化（14:4x）：开屏自动重扫 + 回执报差异

用户：「我这种模组扫描功能应该是动态的，玩家更换了模组应该也可以扫描出来。」

## 先探清楚"换模组"在游戏里到底是什么形状

`ceildump MelonLoader/Managed/Assembly-CSharp.dll`（这台机器有托管桩，静态 dump 不用开游戏）：

- `ModProject/ProjectData` 全字段：`name desc author ver soleID tags addPreviewPaths
  accountID publishedFileID createTicks exportVer curUpdateDesc autoSave excelEncrypt
  isCreateNPC openCode visibleState` —— **没有启用位**。
- `ModMgr` 上相关的是 `modDatas` / `loadModNamespace` / `allModPaths` / `modAB` / `loadedModCount`。
  `ModMgr/ModABData` 只有 `allABPath` 和 `abMgr`，也**没有**。

结论：这份清单语义是**本机装过的模组**，玩家在游戏管理器里"关掉"一个模组不会让它消失。
`loadedModCount` 只是总数，对不上单个条目，不能拿来凑"启用中"。这条限制写进 features 文档，
免得以后有人以为"关掉的模组没从列表里掉"是 bug。

## 落了三件事

| 处 | 改动 |
|---|---|
| `ModIntelPanel.ToggleIntel` | 开屏**先 `AskIntelList()` 画旧清单**（不留白），紧接着 `BeginScan()` 自动重扫 |
| `mod_intel_store.replace_mods` | 返回值加 `added` / `removed`（按名字比前后集合），日志同步报"新增 X、移除 Y" |
| `rpc/intel.py` 的 save 回执 | 非首扫时说「已同步：新增 丙、丁…共 N 个，移除 甲（共 M 个）」；**没变也说「已同步，和上次一致」** |
| 测试 | +3 条：`test_rescan_reports_what_changed`、`test_opening_the_panel_rescans_by_itself`（含"先画后扫"的顺序）、`test_rescan_note_says_what_changed` |

"没变也要说一句"是刻意的：自动扫之后，**沉默等于让玩家怀疑根本没扫**。

## 验证

主工程 0 警 0 错；全量 pytest **282 passed**；变异三轮都红（删掉 `BeginScan();`、
把回执退回"扫到 N 个"、`IntelW` 改 1100 / 右栏高度写死），还原后 md5 与备份一致。

## 投放状态

**未投放**：游戏在跑（pid 264）。本轮**改了 `brain/*.py`**，按 PLATFORM_NOTES 54，
下次要 **`pack_brain.py` → `pack_mod.py` 两步**，只换 DLL 不会生效。


---

# 导入扩展世界观（14:5x）

用户：「提示词库里的扩展世界观不是一直空着吗？扫描出模组后加个按钮，让我接入的 AI 把这些模组
生成提示词写进扩展世界观。**写入方式是在文本末尾接着写，不管前面有没有**，避免覆盖我自己写的。」

## 决定形状的三件事

1. **追加而不是覆盖**——这是玩家点名要的，也是这个功能最容易做错的地方。
   实现上就是 `merged = old.rstrip() + 空行 + block`，回执把前后字数都说出来。
   有测试直接钉 `now.startswith(原文)`。
2. **走现成的 `LLMService.reply()`，不给 `llm/service.py` 加方法**——那两个文件是记忆线名下，
   而且 `reply()` 带的 system 正好含基础世界观 + 现有扩展设定，改写出来的东西才和同一个世界对得上。
   代价是 `chat.style` 也会进 system（模型可能想"聊天"而不是"写文档"），
   所以任务文案里把输出格式钉死：只输出正文、不要标题、markdown 列表、600 字内。
3. **三档语义必须在这一步继续成立**：保密档**连素材都不进**（否则"藏起来"就只是藏进文档而已）；
   传闻档只给名字 + 任务里明令"写成传闻口吻、不许编功能"。这条最容易顺手做错成"全都写进去"。

## 顺手补的守卫

- 按钮发出后 `_intelImporting = true` → 标签变「生成中…」并拒绝再点。
  没有这道守卫，模型回话那十几秒里玩家连点三次，就往设定里追加三段——
  而"追加不管前面有没有"意味着**没人会替他清**。回帧或关面板都把它清掉。
- 三种失败各有话：没扫过 → 提示先重扫；没档位 → 指路「模型管理」；模型回空 → 「没生成出来」。

## 版面

左栏加一行（按钮 190 + 说明文字），预算从 498 涨到 532，仍在 560 内；
版面判据同步把 `BuildIntelImport` 的 `y += 34` 计入求和，下次谁再加一行会红。

## 验证

主工程 0 警 0 错；全量 pytest **286 passed**（+4 条）。变异四轮全红：
`merged` 改成覆盖 / 删掉 `if (_intelImporting) return;` / 回执退回「扫到 N 个」/ `IntelW` 1000→1100。

## 没验的

- **模型真回话这条路没跑过**：测试里是 stub。真机要验"玩家配的档位能不能在十几秒内回一段、
  回的东西是不是出戏"。
- 导入后打开提示词页，`world.extend` 是否立刻显示新内容（按 mtime 自检，理论上会）。


---

# 导入返修（15:0x）：模型接了话，还把它写进了设定文档

## 真机现象

用户截图：提示词页里「扩展世界观」只有两行——

```
【本机模组改写 · 由 AI 整理】
传音阵纹已接，阁下唤我何事？且缓缓道来，我在听。
```

「看不见提示词的生成内容」= 生成根本没发生。模型没写设定，它**接了一句对话**，
而我把那句话原样追加进了 `world.extend`。

## 为什么

第一版复用现成的 `LLMService.reply(persona="设定整理助手", ...)`，图的是它的 system 带着基础世界观。
但 `compose()` 同样会把 **`chat.style`（聊天方式）+ 人设兜底 + 所有人设后面追加** 拼进去——
system 一旦把模型定义成"某个正在与人对话的修士"，它就先接话，任务说明排在后面没用。
（压缩器那条线之所以没事：它自己拼消息、且指令是"输出压缩后的前情提要"这种文档体。）

## 改法

| 处 | 改动 |
|---|---|
| `rpc/intel.py` | 不再走 `reply()`。自己拼 `[{system: IMPORT_SYSTEM}, {user: IMPORT_TASK + 清单}]`，直接 `client.chat(entry, msgs, models.key_for(id))`——和 `compressor._ask` 同一套路 |
| 同上 | `IMPORT_SYSTEM` 明说"你在替设定文档写正文，不是任何角色，也没有对话对象；不要寒暄、不要自称在下或称对方阁下" |
| 同上 | 新增 `looks_like_setting()`：**够长（≥40 字）且含列表项**才算过；不过就回「模型回的不像设定（多半又在接话），这次没往「扩展世界观」里写」，**一个字都不写盘** |
| 数据 | 那份坏产物整份都是我这次写进去的（玩家原本没内容），已挪成 `world.extend.txt.bak-1445-greeting`，`world.extend` 回到出厂空值 |

## 验证

全量 pytest **293 passed**。新增/改写的判据：
`test_import_sends_a_task_system_not_a_persona`（钉第一条消息是任务说明、含"不是任何角色"）、
`test_a_greeting_never_reaches_the_settings_doc`（**就用真机那句原话**，断言被挡下且文件一字未变）。
变异两轮红：把 `merged` 改回覆盖、去掉 `looks_like_setting` 这道闸。

## 投放

`pack_brain.py` → `pack_mod.py`：大脑 exe **`9bcbbc1272b3b03a2e2c55ec210f5e10`**（本轮只改 .py，
DLL 仍是 `668de69f…` 没变，这是对的），清单沿用 ⇒ 重启游戏生效。


---

# 真机第四轮（15:1x）：按钮压字 + 生成超时

用户：「字体重叠了，导入世界观的按钮可以下移，但不能超出边框；而且世界观生成失败。」

## 重叠是结构性的，不是像素没调好

`BuildIntelLevels` 在"没选中任何一行"那一支画完提示文字就 `return`，**没推进 `y`**。
于是 `BuildIntelImport` 拿到的还是同一个 y，按钮正好压在「选一行看它的说明、并给它定级」上。
选中一行时走的是另一支（有 `y += 34`）→ 不重叠，所以这 bug 只在首屏出现，很容易漏。

修法：那一支也 `y += 34` 再 return。按钮因此下移一格，落在 `y=498..528`，卡片底 560 ⇒
**下移了但没出框**，正是用户要的形状。判据 `test_levels_row_always_makes_room_below_it`
扫的是"第一个 `return;` 之前有没有 `y += 34;`"，不是截图对比。

顺带把按钮右侧那句说明改短到一行（原来 30 多字在 386px 的框里折成两行，看着像溢出来）。

## 生成失败：`没生成出来：上游没响应（TimeoutError）`

这条**错误路径本身是对的**——有可见回执、且一个字都没写进 `world.extend`。
坏在超时值：`OpenAICompatClient` 的 timeout 是**实例级 60s**，而聊天用 60s 是合理的
（接话本来就该快），写 500 字设定不是。

- 新增 `_gen_client()`：这份任务单独拿一份 `timeout=150s` 的客户端，**不动聊天那份**。
- 任务文案把输出钉短：每条一行、不超过 20 字、整段 500 字以内（输出越长等得越久）。
- 按钮旁说明改成「模型在写，可能要一两分钟…」，让玩家知道这段是要等的。

**没做**的一件事，记下来免得以后当已知：大脑现在**没有异步推帧通道**
（`hub`/`ws` 里既无 thread 也无 push，帧只能从 `handle()` 的返回值出来），
所以这 150s 里消息循环是阻塞的——和聊天一回合同一个性质，只是更长。
要做成"发完就返回、写完再推一帧"，得动 `ws.py`/`hub.py`（记忆线与 WorkBuddy 名下），
那是一次跨线改动，得先在交接单留言。

## 验证

主工程 0 警 0 错；全量 pytest **304 passed**（+2 条：重叠判据、长超时判据）。
变异一轮红（把那一支的 `y += 34` 去掉），还原 md5 一致。

## 投放状态

改完游戏又开着（pid 42988）→ **未投放**。本轮 C# 与 .py 都改了 ⇒ 仍需两步
（`pack_brain.py` → `pack_mod.py`）。


---

# 勾选导入 + 素材压缩（15:2x）

用户：「ai 生成提示词那块可以压缩，提升生成速度；还有，玩家点导入世界观时不要立刻导入，
而是给玩家一个选择（如图）——全选还是多选，被选中的模组打上√，**默认全不选**。」

## 交互形状（先在纸上定，再写码）

```
非勾选态：  [重新扫描](实心) [关闭]        底部 [导入扩展世界观](描边)
点一下 ↓
勾选态：    [重新扫描](降级描边) [关闭]     提示行右侧 [全选] [多选]
            每行右侧一个 √ 框，点行=切换（不再切详情）
            定级格换成一句说明（位置占着，别上下跳）
            底部 [确认导入（N）](实心) [取消]
发帧 → 生成中：按钮「生成中…」置灰，回帧后退出勾选态
```

三个刻意的取舍：

1. **一行不能有两个点击语义**：勾选态里点行是"打勾"，所以"选中看详情"让位；
   定级按钮也跟着停（否则玩家点的是上一次选中的那一行，看不见它在动谁）。
2. **主按钮跟着走**：勾选态的实心是「确认导入」，表头那颗降级成描边 —— 一屏只有一个主按钮。
3. **空勾选不发帧**：`names` 为空时大脑回「还没勾选要写进去的模组（默认全不选，可点「全选」）」，
   **不把空列表解释成"全选"**——那是玩家自己的选择，不能替他决定。

## 压缩在哪几层

| 层 | 值 | 为什么 |
|---|---|---|
| 单条说明 | `IMPORT_DESC_CAP = 60` 字 | 立绘类 desc 是几百字公告（真机那条带群号、教程说明），模型照着抄公告就不写设定了 |
| 整份素材 | `IMPORT_BUDGET = 1600` 字 | 超了就不带，回执说「另有 N 条没带上」，不静默丢 |
| 输出 | 每条 ≤20 字、整段 ≤500 字 | **输出长度才是延迟主因**，输入再小也救不了慢的上游 |
| 超时 | 这份任务 150s，聊天仍 60s | 60s 到点就是那条 `TimeoutError` |

## 一处自己造的脏（已清）

给 `_gen_client` 做 Edit 时锚点选在了函数中段，结果 `intel.py` 里留下**半截重复的
`import_world` 定义**——模块照样能 import（后一份覆盖前一份的注册），测试也全绿，
只有读源码才发现。删掉后重跑 307 全绿。
**教训**：往一个函数中间插"模块级"内容（常量、辅助函数）时，锚点必须是函数边界，
改完要 `grep -c "def 函数名"` 数一遍，别只信 import 成功。

## 验证

主工程 0 警 0 错；全量 pytest **307 passed**（+4 条：只发勾选的、说明截短、素材预算、
"一次点击不写任何东西"的整条流程判据）。变异三轮全红：
去掉 `want` 过滤 / 去掉 desc 截断 / 让 `BeginImport` 直接发帧；还原 md5 一致。

## 没验的

- **√ 这个字形在游戏的中文字体里有没有**（用的是 U+221A）。真机若显示成方块，换成"选"或画两条线。
- 勾选态下点「全选」再点「多选」的往返、以及跨页勾选（`_intelPicked` 存名字，天然跨页）。
- 压缩之后生成还超不超时（真机看）。


---

# 事故（15:5x）：我把 `docs/CHANGELOG.md` 清空了

写 CHANGELOG 时用了：

```python
io.open(p,'w',encoding='utf-8').write(io.open(p,encoding='utf-8').read().replace(...))
```

外层 `open(p,'w')` 在**表达式求值前**就把文件截断了，内层 `read()` 读到的是空串，
于是写回去的也是空。原文件 28 条约 260 行，未纳入 git、无打包副本 ⇒ **整体还原不可能**。

**为什么这次会写出这种形状**：前面两次插入都用
"先 `s=io.open(p).read()` 到变量，再 `io.open(p,'w').write(s...)`" 的两步写法，跑得好好的；
这次为了少写一行把它压成一个表达式，正好踩进"打开即截断"。
**规矩**：改文件永远分两步（读进变量 → 再开写），或者用 Edit/Write 工具；写完 `wc -l` 数一遍。

**已做的补救**：① 逐字找回提示词线自己的 5 条；② 从两份 Qoder 会话记录正则扫出其余 22 条标题，
连 journal 指路做成"待补回"表；③ 文件顶部写清事故，没装作没事；
④ 在交接单**点名请 WorkBuddy 与记忆线从各自会话把原文贴回来**——他们手里有，我猜不出来。

**这条比今天任何一次 UI bug 都贵**：UI 坏了玩家看得见、我当轮能修；共享文档被我清空，
损失的是别人写的、且**没有任何机制会提醒我**。


---

# 勾选态真机第一轮（16:0x）：功能都对，√ 太淡

用户：「这个√不够明显，其他没有问题。」

真机确认到位的：勾选态进得去、默认全不选、`[全选]` 一次勾满 40（按钮跟着变「确认导入（40）」）、
主按钮从「重新扫描」降级成描边、提示行右侧两颗按钮不挤、定级格换成说明且没上下跳、
**没有文字重叠**、右栏简介区正常、√ 的字形（U+221A）在游戏字体里**画得出来**（不是方块）。

不明显的原样是：空心格 + 1px 描边 + 细字形，三样都是低对比。改成**实心勾选**：
勾上时整格填 `t.Accent`、√ 用 `UiKit.InkOn(t.Accent)` 反色、字号 17→19、格子 22×20→26×22。
判据 `test_the_check_box_reads_at_a_glance` 钉的是"对比手段"而不是像素值。

投放（16:0x，用户关游戏后）：本轮只改 C# —— 先用
`find brain scripts -name "*.py" -newer dist/brain/AIWordBrain.exe` 确认为空，所以只跑
`pack_mod.py`：**DLL `6caa3e423f0a1704420749a47f346fc6`**，大脑 exe 沿用 `d21d98d1…`，
清单 `4c8b2867…` 沿用 ⇒ 重启生效。

---

# C4「模组志」注入 system（16:2x）：移植清单上剩的最后一处

用户：「我更新了移植清单」。傍晚那版（`docs/移植清单-linshu-fix-2026-12-13傍晚.md`）逐项核实后写明
C 组只剩一处：**`summary()` 写好了、测过了，但没有调用方**，NPC 其实一个字都读不到本机模组清单。
§三.1 点名归 qoder-提示词线，且提示「工具侧已就绪（`mod_intel_tools.bound_store()`），
他接时直接拿实例读 `summary()`，不用自建 store」。

## 先定形状：三个问题

1. **接在哪个函数？** 草稿写的是「注入 `llm/context.py` 差分段」。读完代码后否掉了：
   `context.py:69` 的 system 只有一个来源——`system_prompt(persona, npc_id, facts, store, trace)`。
   在 `context.py` 里再拼一次，等于让聊天带上、`compressor._ask`（另一处 `system_prompt` 调用方）不带；
   接在 `system_prompt` 里则是**一处接线、两条路径都有**。而且 `context.py` 里那段
   「前情提要 = 半稳段，排 system 之后逐字对话之前」已经写死了秩序，别处再插一段只会打架。
2. **段内位置？** 按变动频率，不按语义。模组志是唯一会被"重扫 / 改可见级"改动的段，
   所以拼在 `persona.suffix` **之后**、整段最末。放全局段区（世界观那一带）看着更"合理"，
   代价是玩家每重扫一次，后面所有人设段的上游前缀缓存一起废掉。
3. **`compose` 自己去拿 store，还是调用方传进来？** 后者。拼装层只认字符串，
   不然一个纯函数开始依赖 `mod_intel_tools._store` 这个进程级单例，测试换不掉、也读不出"给什么拼什么"。

## 改动

- `brain/tools/mod_intel_tools.py`：新增第二出口 `system_note()`——走 `summary()`
  （≤300 字预算 + 自律尾），而不是 `list_mods()` 裸拼。工具是"问了才给"可以长，
  这段每句都在，宁可爱少。没绑定 / 开关关掉都返回空串。
- `brain/prompts/store.py`：`compose(..., mod_note="")`，非空才 append，位置在 suffix 之后；
  `trace["mod_note"] = len(note)` 留一个可 grep 的数（日志那行没打印它，`llm/service.py` 不属我地盘）。
- `brain/prompts/dialogue.py`：`system_prompt` 里取 `system_note()` 传进去。
- 没动 `context.py` / `compressor.py` / `service.py` / 任何 C#。

## 一处自己埋的脏（顺手清了）

`tests/test_mod_intel_contract.py` 的 `wired` 夹具只还原了 `intel._store`，**没还原
`mod_intel_tools._store`**：临时 store 会一直挂在模块上。以前无害（没人读它），C4 之后它会直接
改掉后跑的提示词测试的 system 全文——属于"上一轮留的雷在下一轮炸"。加了 save/restore。
（`test_mod_intel_wiring.py` 本来就还原了，可见当时只有一半人想到。）

## 验证

- 全量 pytest **318 passed**（312 → +6 条 C4 判据）。新增的 6 条分别钉：
  末尾位置（含自律尾必须在最末）、传闻描述进不去、保密整条消失、开关关掉整段消失、
  空则逐字等于没这个功能（且不留空行）、`build_messages` 发出去那条真的带着它。
- 变异四轮，各红在它那一格：
  ① 去掉 `mod_note=system_note()` → 5 红（第 6 条"空则无痕"仍绿是对的，它防的是另一种错）；
  ② 把 append 挪到 `persona.suffix` 之前 → 只有位置那条红；
  ③ 空串也照样 append → 只有"无痕"那条红；
  ④ `system_note` 换成 `list_mods()` 裸拼（绕过裁剪与预算）→ 位置 / 传闻 / 保密 / 无痕 4 红。
  还原 `cp` + `md5sum -c` 三处一致。

## 没验的

- **真机**：本轮只改 `.py` ⇒ 必须 `pack_brain.py` 重打大脑再 `pack_mod.py`；只换 DLL 完全看不出来（54）。
  已投（16:1x，复核 `NO_GAME_PROCESS`）：大脑 exe `d21d98d1…` → **`33d763d681bc3f353adadfda93af9a42`**，
  DLL `6caa3e42…` 未变、清单 `4c8b2867…` 沿用 ⇒ 完全重启游戏生效。**生效与否还没看**——
  判据是开/关「模组情报」时 braind 日志 `[prompt] … system N 字` 差约 300 字。
- 「运行时 `query_mod_intel` 进没进工具表」这条旧账仍未验；C4 之后多了一个更省事的验法——
  看 `[prompt] ... system N 字` 在开/关「模组情报」时是不是差 ~300 字。
- 段序推导依赖一个假设：**重扫比压缩稀罕**。真机上若玩家养成"每次聊天前都点重扫"的习惯，
  这段就该往前提，并把它做成"变了才换"的稳定串。目前没这个证据。
