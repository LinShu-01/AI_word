# linshu-fix → AI_word 移植清单（2026-12-13 傍晚·逐项核实版）

> ⚠️ **本表已过时，以 `docs/移植清单-linshu-fix-2026-12-13终版.md` 为准**：
> 傍晚版把 C4、E4 标成"未接/未移植"，但 qoder 16:3x/16:5x 已完成；全量基线 312→334 passed；
> 异步推帧两方给了方案；md5 又变（大脑 `807a8a90…`、DLL `8d06a96b…`）。
> 本表留作沿革不要删。

> **基线**：`agent_loop` 的 `full-source` @ `ef47685`（也是 `linshu-fix` 的 merge-base）
> **来源**：`linshu-fix` @ `1022521`（本地 HEAD，比 `origin/linshu-fix` 多 `9b4143d`、`1022521`）
> **范围**：`ef47685..linshu-fix` 共 **7 提交 / 55 文件 / +5491−100**
> **本次刷新**：2026-12-13 16:0x，WorkBuddy。**逐项打开代码核对**，不是照抄上午版。
> 上午版 `移植对照表-linshu-fix.md`、13:1x 版 `移植清单-linshu-fix-2026-12-13下午.md`
> 均已过时（C/D 两组、地基三目录的状态全错），**留作沿革不要删，以本表为准**。
> **方向**：旧项目 `linshu-fix` → 新项目 `AI_word`。反向参考见 §四「反超项」。
> **状态图例**：`[已实现]` 等价重写完成 · `[部分]` 有雏形/旧形态 · `[未移植]` 尚无 ·
> `[已关闭]` 完成度提升后不必再搬 · `[已反超]` 新项目能力更强 · `[需决策]` 架构没定 ·
> `[暂不适用]` 新形态不同 · `[他人线在做]` qoder 正在接，别撞车。

---

## 〇、一句话结论（本次核对的三件事）

1. **C 组（模组情报）和 D 组（通讯录分类）已基本搬完**——13:1x 版把两组标成"整块未移植、
   地基空着"全部过时。现在面板、探测、存储、三级语义、协议、RPC、分类栏、导入关系、墓碑确认、
   死者灰头像/单向留言、玩家名录注入**都在代码里且测试覆盖**。
2. **真正没接的只剩一处**：C4「模组志」差分段**注入 system**——`summary()` 写好了、测试过了，
   但没接进 `llm/context.py`，归 **qoder-提示词线**在做，我不碰（见 §三.1）。
3. **小差额仍挂着**：A5 `fill`、A6 C# native 执行器、B4 药丸形、B5 总未读、E3/E4 热键契约——
   都是低价值边角，适合收尾顺手做。

当前产物（16:0x 实测，含 qoder 15:50:55 那次覆盖打包）：
清单 `4c8b2867…` / DLL `6ba49968…` / 大脑 exe **`d21d98d1…`**；
全量 pytest **312 passed / 1 warning**，主工程 `dotnet build -c Release` 0 警 0 错，harness 53 项。

> ⚠️ **md5 更正**：上一版清单记的大脑 `8070a9b3…`、以及我 15:50:41 那次打包的 `69bd15b5…`
> 都已被 qoder 15:50:55 的打包覆盖。`dist/brain`、`dist/Mod_DngScv/ModAssets`、
> 游戏目录 `ModAssets` **三处实测均为 `d21d98d1…`**（那份含本轮工具装配改动），以这个为准。

---

## 一、状态变化总表（本次相对 13:1x 版改了什么）

| 项 | 13:1x 版状态 | 现在状态 | 改判依据（代码/测试） |
|---|---|---|---|
| 地基 `brain/tools/` | `[未移植]`（空） | **`[已具备]`** | `registry.py`（工具注册表）+ `mod_intel_tools.py`（`query_mod_intel` + 启动装配） |
| 地基 `brain/transport/rpc/` | `[未移植]`（空） | **`[已具备]`** | `rpc/intel.py`（扫描/定级/导入/勾选/绑定 store） |
| 地基 `brain/config/` | `[未移植]`（空） | **`[部分]`** | 仍只有 `.gitkeep`；配置走 `storage/settings.py` + C# `Config.cs`，白名单未单列——**非阻塞** |
| C1 模组情报面板 | `[未移植]` | **`[已实现]`** | `csharp/ui/ModIntelPanel.cs`：开关/扫描/分页/详情三态/勾选导入/确认 |
| C2 模组探测 | `[未移植]` | **`[已实现]`** | `csharp/GameAdapter/ModIntelProbe.cs` |
| C3 mod_intel 存储 | `[未移植]` | **`[已实现]`** | `brain/storage/mod_intel_store.py` + `test_mod_intel_store.py` |
| C4 L1 模组志注入 | `[未移植]` | **`[他人线在做]`** | `summary()` 已写（`mod_intel_store.py:233`），但注入 `llm/context.py` 未接，注释明写"留给通讯录那条线"；qoder 负责 |
| C5 只读工具 | `[未移植]` | **`[已实现]`** | `query_mod_intel` + `install()`；15:47 接通启动装配（braind）与面板共用 store，`test_mod_intel_wiring.py` |
| C6/C8/C9/C10 | `[未移植]` | **`[已实现]`** | 三级语义、`rpc/intel.py`、`docs/features/模组情报.md`、三份 mod_intel 测试 |
| D1–D4 分类/名录/导入 | `[未移植]` | **`[已实现]`** | `CategoryFilter.cs` 竖排三栏 + 墓碑确认 + `contacts_store.py` + 实时重扫 |
| D5 L1 玩家名录注入 | `[未移植]` | **`[已实现]`** | `hub.py:111-119` note_npc 时把分类作为一条 fact 进 system（真相在 categories.json，不经 C# 回环） |
| D6/D7 关系修复 | `[未移植]`/`[需决策]` | **`[已实现]`** | `NpcProbe.cs`：`GetUnit(id,true)` 精确查 + `GetIntimUnitData(true,true)` 含死者 + 仇人读玩家簿 |
| D9/D10/D11 修复 | `[未移植]` | **`[已实现]`** | 三栏重排（`MenuClearH=44` 给 ☰ 让位）、好友=正向关系实时合集、按钮可见 |
| D13 C# 分类单测 | `[未移植]` | **`[部分]`** | harness 涨到 53 项（`Check` 计数），其中有 contacts/名录相关断言，但**无独立"分类 Core"专项组** |
| D14 存储/契约测试 | `[未移植]` | **`[已实现]`** | `test_categories_store/wiring/layout/import_fix.py`、`test_dead_contact.py`、`test_relation_rescan_fix.py` |
| B6 真机端到端 | `[部分]` | **`[部分→勾选态真机通过]`** | qoder 16:0x：勾选态整条流程真机过（默认全不选/全选 40/√ 画得出），角标本身仍未单独验 |
| F2 csproj 写法 | `[已具备]` | **`[已具备]`** | 仍是显式五目录，**新增顶层目录要手动加 `Compile Include`** |

其余各项状态未变；下表逐项给出当前判定。

---

## 二、逐项核对表（A–F，按当前代码）

### A. 聊天功能盒（`1022521`）

| # | 核对项 | 新位置 | 状态 | 当前结论 |
|---|---|---|---|---|
| A1 | 声明式动作清单 | `brain/actions/registry.py` + `<数据根>/actions.json` | `[已实现]` | 插件目录自动发现仍未做 |
| A2 | 「＋」动作格 | `hands/UI/ToolBox/panel.py` + `Painter.cs` 横排（上限 8） | `[部分]` | 形态是横排不是弹层；`icon` 仅标识 |
| A3 | 点了没反应 → 可见回执 | `ToolBoxPanel.pick()` → `system_note()` | `[已实现]` | 符合"失败不许静默"铁律 |
| A4 | 点动作复用发言通道 | `pick()` → `player_message` → `hub._turn()` | `[已实现]` | harness 走通 boot→run_action→中文往返 |
| A5 | `fill` 填半句待补词 | 无 | `[未移植]` | 真要就加 `actions.json` 字段 + 输入框回填，不动面板 |
| A6 | 原生执行面 `action` | `Protocol.ReqRunAction` 在（`Protocol.cs:40`） | `[部分]` | C# 侧 native 执行器仍未接，别装成功 |
| A7 | 三轮版式 + 部署事故记录 | `PLATFORM_NOTES.md` + journal + CHANGELOG | **`[已具备]`** | 旧坑纪律已覆盖；CHANGELOG 15:5x 被 qoder 误清空后已重建（102 行），待各线补回各自条目 |

### B. 未读数字角标（`9b4143d`）

| # | 核对项 | 新位置 | 状态 | 当前结论 |
|---|---|---|---|---|
| B1 | 逐人计数取代布尔红点 | `hands/UI/Contacts/{conversation,list}.py` | `[已实现]` | 未读属视图状态，没进协议（正确） |
| B2 | 非当前 +1、自己发的不计 | `Contacts.ingest()` | `[已实现]` | 流式增量不算未读 |
| B3 | 点开谁的门清谁的 | `conversation.open()` + `Painter.OpenChat()` | `[已实现]` | 旧"打开全清"已退役 |
| B4 | 头像红底白字角标 | `Painter.cs` Badge（99+ 封顶） | `[部分]` | **仍是圆点+数字，药丸形状未做** |
| B5 | HUD/菜单总未读 | 无（新入口是面板） | `[需决策]` | 是否在 ☰ 菜单加总未读，待定 |
| B6 | 真机端到端 + 契约 | `test_phase2_contacts.py` + smoke | **`[部分→主链路真机通过]`** | 连脑/进档/气泡真机通；角标专项未单独验 |

### C. 模组情报（`60322b6`）—— 基本搬完，只剩注入

| # | 核对项 | 新位置 | 状态 | 当前结论 |
|---|---|---|---|---|
| C1 | 设置侧栏：开关→token 确认→扫描条→分页→详情三态 | `csharp/ui/ModIntelPanel.cs` | **`[已实现]`** | 按 AI_word 卡片形态重排；含勾选态（全选/清空/确认导入）+ 导入勾选压缩，qoder 16:0x 真机过 |
| C2 | 扫 `g.mod.modDatas` + 工坊/导出兜底 | `csharp/GameAdapter/ModIntelProbe.cs` | **`[已实现]`** | 探测+降级+留痕，猜不到返回 null |
| C3 | `mod_intel.json` 全局落盘 | `brain/storage/mod_intel_store.py` | **`[已实现]`** | 写用户数据根，更新不覆盖；`test_mod_intel_store.py` |
| C4 | L1「模组志」差分段注入 system | `brain/storage/mod_intel_store.py:233` `summary()` → `llm/context.py` | **`[他人线在做]`** | `summary()`（≤300 字、传闻只列名字）已写已测，**注入那一步没接**——qoder-提示词线负责，WorkBuddy 不碰 |
| C5 | 只读工具 `query_mod_intel` | `brain/tools/registry.py` + `mod_intel_tools.py` | **`[已实现]`** | 15:47 接通启动装配：braind 建唯一 store → `install()` → `bind_intel_store()`，面板与工具共用，`test_mod_intel_wiring.py`；**消费者（function calling）仍未接，不算端到端** |
| C6 | 三级语义 共识/传闻/保密 | `mod_intel_store.py` + `mod_intel_tools.py` | **`[已实现]`** | 传闻级不吐功能描述有契约测试 |
| C7 | 通讯录左上「设置」胶囊 | `MenuPanel.cs` ☰ 设置入口 | `[部分]` | 入口形态不同，不必照搬 |
| C8 | 协议 / RPC | `protocol.py` + `brain/transport/rpc/intel.py` | **`[已实现]`** | 含扫描/定级/导入（勾选 names）/绑定 store |
| C9 | 须知/公告文案 | `docs/features/模组情报.md` + CHANGELOG | **`[已实现]`** | 文档已在，CHANGELOG 条目待 qoder 补回 |
| C10 | 契约与存储测试 | `test_mod_intel_{contract,store,wiring}.py` | **`[已实现]`** | 三份覆盖 |

### D. 通讯录分类（`c7ad5c7` + `a2ae392`）—— 最大块，已搬完

| # | 核对项 | 新位置 | 状态 | 当前结论 |
|---|---|---|---|---|
| D1 | 筛选条放好友页 Tab 下 | `csharp/ui/CategoryFilter.cs`（最左竖排三栏） | **`[已实现]`** | 微信式三栏：竖排分类 / 人物 / 聊天；入口问题已由布局定案 |
| D2 | 内置分类（删"情人"，Lover=道侣） | `brain/storage/contacts_store.py` + `categories.json` | **`[已实现]`** | 六内置 + 自建，按存档分档 |
| D3 | 自建名录 | `brain/storage/contacts_store.py` | **`[已实现]`** | upsert 分类/成员 |
| D4 | 导入游戏关系 + 墓碑逐项确认 | `CategoryFilter.ImportFromGame()` + 墓碑浮层 | **`[已实现]`** | 点导入=实时重扫（`_rescan`），不吃旧缓存；被删过的人走确认浮层才拉回 |
| D5 | L1「玩家名录」差分段 | `brain/transport/hub.py:111-119` | **`[已实现]`** | note_npc 时把 categories_of(npc) 作为一条 fact 进 system；真相在 categories.json，不经 C# 回环 |
| D6 | 修复① 作废后恢复 `ResetForWorld` 基准 | `Painter.ScanNow()` + 全量对齐 | **`[已实现]`** | 每轮全量对齐，复活/新亡故都跟上 |
| D7 | 修复② 关系读玩家簿非对方簿 | `NpcProbe.cs` 仇人判据读玩家好感 | **`[已实现]`** | 师傅不会被判成徒弟；`test_relation_rescan_fix.py` |
| D8 | 修复③ `ScrollRect+RectMask2D` 坑 | `UiKit.MakeScroll` / `Painter.ScrollBox` | **`[已关闭]`** | 新项目真机证明该路可用，**不照搬旧手摆位胶囊池** |
| D9 | 修复④ 确认键不透明白底 | `UiKit.MakeButton` | **`[已实现]`** | 按钮可见（三栏重排后重做） |
| D10 | 修复⑤ 好友胶囊=正向关系实时合集 | `NpcProbe` + `Painter` | **`[已实现]`** | 对齐游戏人际树，实时重扫 |
| D11 | 修复⑥ 选择模式抬高状态栏让位 | `Painter.MenuClearH=44f` | **`[已实现]`** | ☰ 浮层在会话列底部占高，滚动内容垫高；竖栏底部两格避开 ☰ |
| D12 | 立绘预热 | `csharp/portrait/{PortraitService,PortraitCache}.cs` | **`[已反超]`** | 反射探原生 API + 离屏槽串行 + 大立绘窗，旧预热作废 |
| D13 | C# 分类单测 | `csharp/tests/harness/Program.cs`（53 项） | **`[部分]`** | harness 有 contacts/名录断言，但**无独立分类 Core 专项组**；如需可补 |
| D14 | 配置/存储/契约测试 | `test_categories_{store,wiring,layout,import_fix}.py`、`test_dead_contact.py` | **`[已实现]`** | 含死者单向落库/不跑 turn 的契约 |

**死者导入子项（用户 12-13 定案，已全落地）**：`NpcProbe` 用 `GetUnit(id,true)` 拿死者真身、
按来源容器反推关系、`isDie` 写 `NpcRef.IsDead`；`Painter` 灰头像 + 灰气泡 + "对方已故，不会回复"
占位；大脑 `contacts.is_dead()` 命中时只 show+落库+system_note，**不跑模型 turn**（单向留言）。

### E. 快捷键（`ec26aa6`）

| # | 核对项 | 新位置 | 状态 | 当前结论 |
|---|---|---|---|---|
| E1 | C 键同键开/收 + `ClearPending` | `Runtime.cs` 配置键（默认 F7，本机 Q）→ `Painter.Toggle()` | `[需决策]` | 新无独立传音簿，同键 Toggle 本来就有，不硬塞 C |
| E2 | 四类拦阻双向生效 | `WorldInputGate` + `WorldWheelGate` + `PointerOnPanel` | **`[已实现]`** | 打字时人物不动真机验过 |
| E3 | `HotkeyCoreTests` 53 断言 | harness（现 53 项，但**非热键专项**） | `[部分]` | harness 项数够了，内容对的是协议/会话，不是旧热键 53 断言 |
| E4 | `test_contact_hotkey_contract.py` | 无 | `[未移植]` | 便宜，收尾可补 |

### F. 工程 / 纪律

| # | 核对项 | 新位置 | 状态 | 当前结论 |
|---|---|---|---|---|
| F1 | `.gitattributes` prompts LF | 无 | `[暂不适用]` | 提示词在用户数据根，仓库无随包 txt |
| F2 | 新增 C# 文件要改 csproj | `AIWord.csproj`：显式五目录 `app/ bridge/ ui/ GameAdapter/ portrait/` | **`[已具备]`** | **新顶层目录要手动加 `Compile Include`**，见 `portrait/` |
| F3 | journal + CHANGELOG + 真机冒烟 | `DEV_RULES.md` + `docs/journal/` | **`[已具备]`** | 纪律已落地；CHANGELOG 事故（qoder 15:5x 误清空）已重建，各线正补回条目 |

---

## 三、仍欠项与建议顺序（按价值，不按提交顺序）

真正还需要动的，只剩这些：

1. **C4 模组志注入（他人在做，别撞车）**：`mod_intel_store.summary()` → `llm/context.py` 差分段，
   传闻级只列名字必须有测试。归 qoder-提示词线；工具侧已就绪（`mod_intel_tools.bound_store()`），
   他接时直接拿实例读 `summary()`，不用自建 store。
2. **异步推帧通道（架构，需三方定）**：大脑 `ws/hub` 没有 push，
   `import 世界观` 那 150s 会阻塞整条消息循环（连聊天一起卡）。不是 linshu-fix 移植项，
   动 `ws.py`/`hub.py`，谁觉得聊天被卡过就是仨人一起定的时候。交接单上挂着，无人接。
3. **小差额（低风险，收尾顺手）**：A5 `fill`、A6 C# native 执行器、B4 药丸形、
   B5 菜单总未读（可选）、D13 分类 Core 专项 harness、E3 热键专项断言、E4 热键契约测试。
   其中 **E4 最便宜**（加一个 py 测试钉住配置键↔Toggle 契约）。
4. **不照搬清单**：3700 行 `ChatWindow`、2600 行 `ws_channel` 大 switch、`PatchAll` 一把挂、
   旧 `C` 键入口、**D8 手摆位胶囊池**、**D12 旧预热类**——新项目已有更好形状。
5. **文档欠账**：CHANGELOG 被 qoder 误清空后只找回提示词线条目，其余条目各线从自己会话补回
   （见 `docs/_CHANGELOG_重建线索.txt`）；这不是移植项，但别让本轮 Diff 从日志里消失。

---

## 四、AI_word 已反超项（linshu-fix 没有；反向移植可参考）

| # | 功能 | 关键文件 | 状态 |
|---|---|---|---|
| 1 | 工坊自包含大脑（PyInstaller onefile + BrainLocator 三级探测 + 父进程看门狗 + 密钥不进包） | `scripts/dev/pack_{brain,mod}.py`、`csharp/app/{BrainLocator,Launcher}*.cs` | 真机自启确认 |
| 2 | NPC 聊天记录持久化 + 记忆压缩（按存档 SQLite + 时间衰减摘要 + 分页回放） | `brain/storage/chat_store.py`、`llm/compressor.py` | 代码完成，真机部分 |
| 3 | 换存档清记忆（unitID 隔离，空 world 绝不清） | `brain/view/session.py`、`NpcProbe` | 代码完成 |
| 4 | 模型档位选择器 + OpenAI 兼容接入（密钥单放 `model_keys.json`） | `csharp/ui/ModelPicker.cs`、`brain/llm/` | 真机通过 |
| 5 | ☰ 菜单：四套主题配色 + 换键 + 提示词页 + 气泡调色板 | `ui/{Theme,MenuPanel}.cs` | 真机通过 |
| 6 | 提示词库单一来源 + 阅读/编辑两态 + 排版返修 + 编辑态滚轮 | `brain/prompts/library/`、`UiKit.FitReadText`、`MenuPanel.EditWheelTick` | 真机通过 |
| 7 | 头像抓取 + 微信三栏布局 + 大立绘原生窗 | `csharp/portrait/`、`Painter.cs` | 已投放，真机部分 |
| 8 | 滚轮/拖拽手感 + 世界缩放轴拦截 | `UiKit.MakeScroll`、`WorldWheelGate.cs` | 已投放，真机待验 |
| 9 | 换配色丢模型清单返修（缓存最近模型帧，重建后重放） | `Painter._lastModelFrame/ApplyModels` | 已投放，真机待验 |
| 10 | 官方桥 ModExportData 打包 + 单一 DLL + 四名对齐 + md5 护栏 | `pack_mod.py`、`app/OfficialShell.cs` | 真机通过 |
| 11 | Phase 0–2 骨架：协议/消息渲染器注册表/功能盒/会话列表 | `brain/transport/`、`hands/UI/` | 测试+harness 通过 |
| 12 | 改名「AI辅助」+ 密钥护栏 + 版本戳自校验 | `ModProject.cache`、`pack_mod.py` | 已在包 |
| 13 | **死者导入**：灰头像 + 灰气泡 + 单向留言（落库不跑 turn） | `NpcProbe.cs`、`Painter.cs`、`contacts_store.py`、`view/session.py` | 代码+测试完成，真机待验 |
| 14 | **工具运行时装配**：启动建唯一 store → install → bind，面板与工具共用 | `scripts/braind.py`、`mod_intel_tools.py`、`rpc/intel.py` | 测试完成，消费者未接 |

---

## 五、边界说明

- 本表**只对 `linshu-fix` 的 7 个提交**。`docs/journal/2026-12-12-赠送移植蓝图/` 的
  "赠送系统 / 礼物卡片 / 双向 give-take-decline"不属于这 7 个提交——当前仍只有蓝图，
  `csharp/` 无 gift 实现，要做是另一独立任务。
- `full-source` 的"接口层一~三期（工具注册表 + 插件即插即用）"也不在 `linshu-fix` 范围；
  工具注册表已建，但插件目录自动发现（A1）单独决策。
- **状态会继续变**：核对时若发现本表与代码不符，以代码为准，**新建带日期的新版**并把本版降级为沿革，
  不要默默改旧表——这是 12-13 一天内三版清单的教训。
- **地盘**：`context.py`/`dialogue.py`/`prompts/*`（C4 差分段）归 qoder-提示词线；
  `dist/brain2/` 那个 8815 进程是 qoder 自测实例，别拿它当判据（PLATFORM_NOTES:286）。
