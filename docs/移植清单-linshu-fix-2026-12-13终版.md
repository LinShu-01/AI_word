# linshu-fix → AI_word 移植清单（2026-12-13 终版·收官核对）

> **基线**：`agent_loop` 的 `full-source` @ `ef47685`（也是 `linshu-fix` 的 merge-base）
> **来源**：`linshu-fix` @ `1022521`（本地 HEAD，比 `origin/linshu-fix` 多 `9b4143d`、`1022521`）
> **范围**：`ef47685..linshu-fix` 共 **7 提交 / 55 文件 / +5491−100**
> **本次刷新**：2026-12-13 17:0x，WorkBuddy。**逐项打开代码 + 实跑测试核对**，不是照抄旧表。
> **沿革链**（四版，全部保留作沿革，以本表为准）：
> `移植对照表-linshu-fix.md`（上午快照）→ `移植清单-…-2026-12-13下午.md` →
> `移植清单-…-2026-12-13傍晚.md` → **本表 `…2026-12-13终版.md`**。
> 前两版状态大面积过时（把 C/D 两组标"未移植"）；傍晚版又漏判 C4/E4 已完成、漏记并行线新动向。
> **方向**：旧项目 `linshu-fix` → 新项目 `AI_word`。反向参考见 §四「反超项」。
> **状态图例**：`[已实现]` 等价重写完成 · `[部分]` 有雏形/旧形态 · `[未移植]` 尚无 ·
> `[已关闭]` 完成度提升后不必再搬 · `[已反超]` 新项目能力更强 · `[需决策]` 架构没定 ·
> `[暂不适用]` 新形态不同。

---

## 〇、一句话结论

**移植实质收官。** `linshu-fix` 七个提交里值得搬的东西**全部到位**——C 组（模组情报）、
D 组（通讯录分类/死者导入）、地基三目录、提速与反超项都在代码里且测试覆盖。傍晚版标
"未接"的 C4、E4 **都已由 qoder 完成**（C4 走 `mod_note` 参数注入、E4 是 82 行 6 项测试）。

真正还挂着的只剩两类：
1. **低价值边角**（A5/A6/B4/B5/D13/E3）——玩家几乎无感，做了也不影响主链路；
2. **异步推帧通道**——不是移植项，是架构；已从"无人接"进展到"两方给出方案，等你+qoder 定归属"。

**当前产物（17:0x 实测快照，md5 会随并行线打包变化）**：
清单 `4c8b2867…`（未变）/ 大脑 **`807a8a90accc918d5362ede91d4a9689`** /
DLL **`8d06a96b66588c5c0e1a54a53c2c450b`**（16:53:52 qoder 打包）。
全量 pytest **334 passed / 1 warning**，主工程 `dotnet build -c Release` 0 警 0 错，
harness 47 处 `Check(`（注：傍晚版记的 53 是口径差异，实际 `Check(` 计数 47）。

> ⚠️ **md5 是快照不是常量**：本日大脑 exe 被反复覆盖（我 16:17 的 `a80d4df4…` →
> qoder 16:28 的 `807a8a90…`），DLL 同理（`6ba49968…`→`6caa3e42…`→`8d06a96b…`）。
> 核对产物时以**实跑 `md5sum`** 为准，别抄本表数字。三处大脑/两处 DLL 落地一致性已核验。

---

## 一、状态变化总表（本次相对傍晚版改了什么）

| 项 | 傍晚版状态 | 终版状态 | 改判依据（代码/测试） |
|---|---|---|---|
| C4 L1 模组志注入 | `[他人线在做]`（未接） | **`[已实现]`** | qoder 16:3x 已接：`dialogue.py:21` `mod_note=system_note()` → `store.compose()` 拼到 system 末段，`system_note()` 走 `summary()`（带 300 字预算、传闻只列名字、关/没扫过返回空不拼） |
| E4 热键契约测试 | `[未移植]` | **`[已实现]`** | qoder 16:5x 补：`tests/test_hotkey_contract.py`（82 行/6 项），钉住 Config 读写热键、F7 兜底、ESC 落盘前拒绝、先 Patch 后 Apply、Toggle 武装/交还 |
| 全量 pytest 基线 | 312 passed | **334 passed / 1 warning** | 实跑（16:5x qoder 334、17:0x WorkBuddy 复核 334 一致） |
| 大脑 exe md5 | `d21d98d1…` | **`807a8a90…`** | 本日多次覆盖，见 §〇 md5 快照说明 |
| DLL md5 | `6ba49968…` | **`8d06a96b…`** | qoder 16:53:52 C# 勾选态等改动打包 |
| 异步推帧通道 | `[需决策]`（无人接、需三方定） | **`[需决策·两方已给方案]`** | qoder 16:5x 提案 + 商汤小浣熊核对更正（详见 §三.2），待 WorkBuddy 答"hub 出口队列归谁" |
| system 瘦身提速 | 未记（本轮新做） | **`[已反超]`** | WorkBuddy 16:2x：新增 `lean.py` 过滤查表数据行，system 8931→4854 字（-46%），用户真机验收"变快够用" |
| C4 + 瘦身集成 | 无（两线并行未验） | **`[已排除风险]`** | 实测：模组志是纯文本行、不含 markdown 表格，`lean()` 不会误伤；两线叠加安全 |

其余各项状态未变；下表逐项给出当前判定。

---

## 二、逐项核对表（A–F，按当前代码）

### A. 聊天功能盒（`1022521`）

| # | 核对项 | 新位置 | 状态 | 当前结论 |
|---|---|---|---|---|
| A1 | 声明式动作清单 | `brain/actions/registry.py` + `<数据根>/actions.json` + `plugins/<id>/action.json` | `[已实现]` | 用户清单 + 插件目录自动发现（18:0x Trae 移植 agent_loop 的 `_load_plugins()`，见 registry.py）；坏文件只跳该插件不拖垮整盒；用户条目优先于插件同 key |
| A2 | 「＋」动作格 | `hands/UI/ToolBox/panel.py` + `Painter.cs` 横排（上限 8） | `[部分]` | 形态是横排不是弹层；`icon` 仅标识 |
| A3 | 点了没反应 → 可见回执 | `ToolBoxPanel.pick()` → `system_note()` | `[已实现]` | 符合"失败不许静默"铁律 |
| A4 | 点动作复用发言通道 | `pick()` → `player_message` → `hub._turn()` | `[已实现]` | harness 走通 boot→run_action→中文往返 |
| A5 | `fill` 填半句待补词 | `protocol.fill_text()` 帧 + `ToolBoxPanel.pick()` fill 分派 + `Painter.TakeFillText()` | **`[已实现]`** | Python 侧 12-13 已接（`test_actions_modes.py` fill 相关 6 条全绿）；C# 侧 EvFillText 常量 + Apply() case + TakeFillText() 已接（18:0x Trae 移植）。终版清单原记 `[未移植]` 是因为之前只核了 Python 侧没核 C# |
| A6 | 原生执行面 `action` | `Protocol.ReqRunAction` 在（`Protocol.cs:46,90`） | `[部分]` | C# 侧 native 执行器仍未接（Handler 分发到 GameAdapter 层），**别在 UI 上装成功**；Python runner.py 执行表已接 visit 键 |
| A7 | 三轮版式 + 部署事故记录 | `PLATFORM_NOTES.md` + journal + CHANGELOG | **`[已具备]`** | 旧坑纪律已覆盖 |

### B. 未读数字角标（`9b4143d`）

| # | 核对项 | 新位置 | 状态 | 当前结论 |
|---|---|---|---|---|
| B1 | 逐人计数取代布尔红点 | `hands/UI/Contacts/{conversation,list}.py` | `[已实现]` | 未读属视图状态，没进协议（正确） |
| B2 | 非当前 +1、自己发的不计 | `Contacts.ingest()` | `[已实现]` | 流式增量不算未读 |
| B3 | 点开谁的门清谁的 | `conversation.open()` + `Painter.OpenChat()` | `[已实现]` | 旧"打开全清"已退役 |
| B4 | 头像红底白字角标 | `Painter.cs:1503-1505` Badge（99+ 封顶） | `[部分]` | **仍是圆点+数字 MakeImage/MakeText，药丸形状未做** |
| B5 | HUD/菜单总未读 | 无（新入口是面板） | `[需决策]` | 是否在 ☰ 菜单加总未读，待定 |
| B6 | 真机端到端 + 契约 | `test_phase2_contacts.py` + smoke | **`[部分→主链路真机通过]`** | 连脑/进档/气泡真机通；角标专项未单独验 |

### C. 模组情报（`60322b6`）—— 全部搬完

| # | 核对项 | 新位置 | 状态 | 当前结论 |
|---|---|---|---|---|
| C1 | 设置侧栏：开关→token 确认→扫描条→分页→详情三态 | `csharp/ui/ModIntelPanel.cs` | **`[已实现]`** | 含勾选态（全选/清空/确认导入）+ 导入勾选压缩，qoder 16:0x 真机过 |
| C2 | 扫 `g.mod.modDatas` + 工坊/导出兜底 | `csharp/GameAdapter/ModIntelProbe.cs` | **`[已实现]`** | 探测+降级+留痕，猜不到返回 null |
| C3 | `mod_intel.json` 全局落盘 | `brain/storage/mod_intel_store.py` | **`[已实现]`** | 写用户数据根，更新不覆盖 |
| C4 | L1「模组志」差分段注入 system | `dialogue.py:21` `mod_note=system_note()` → `store.compose()` | **`[已实现]`** | qoder 16:3x 接完：`system_note()` 走 `summary()`（≤300 字、传闻只列名字、关/没扫过返回空不拼空标题）。**注意接法是 `mod_note` 参数，不是旧设想的 `context.py` provider 差分段** |
| C5 | 只读工具 `query_mod_intel` | `brain/tools/registry.py` + `mod_intel_tools.py` | **`[已实现]`** | 15:47 接通启动装配：braind 建唯一 store → `install()` → `bind_intel_store()`，面板与工具共用；**消费者（function calling）仍未接** |
| C6 | 三级语义 共识/传闻/保密 | `mod_intel_store.py` + `mod_intel_tools.py` | **`[已实现]`** | 传闻级不吐功能描述有契约测试 |
| C7 | 通讯录左上「设置」胶囊 | `MenuPanel.cs` ☰ 设置入口 | `[部分]` | 入口形态不同，不必照搬 |
| C8 | 协议 / RPC | `protocol.py` + `brain/transport/rpc/intel.py` | **`[已实现]`** | 含扫描/定级/导入（勾选 names）/绑定 store；导入侧归 qoder |
| C9 | 须知/公告文案 | `docs/features/模组情报.md` + CHANGELOG | **`[已实现]`** | 文档已在 |
| C10 | 契约与存储测试 | `test_mod_intel_{contract,store,wiring}.py` | **`[已实现]`** | 三份覆盖 |

### D. 通讯录分类（`c7ad5c7` + `a2ae392`）—— 最大块，已搬完

| # | 核对项 | 新位置 | 状态 | 当前结论 |
|---|---|---|---|---|
| D1 | 筛选条放好友页 Tab 下 | `csharp/ui/CategoryFilter.cs`（最左竖排三栏） | **`[已实现]`** | 微信式三栏：竖排分类/人物/聊天 |
| D2 | 内置分类（删"情人"，Lover=道侣） | `contacts_store.py` + `categories.json` | **`[已实现]`** | 六内置 + 自建，按存档分档 |
| D3 | 自建名录 | `brain/storage/contacts_store.py` | **`[已实现]`** | upsert 分类/成员 |
| D4 | 导入游戏关系 + 墓碑逐项确认 | `CategoryFilter.ImportFromGame()` + 墓碑浮层 | **`[已实现]`** | 点导入=实时重扫（`_rescan`），不吃旧缓存 |
| D5 | L1「玩家名录」差分段 | `brain/transport/hub.py:111-119` | **`[已实现]`** | note_npc 时把 categories_of(npc) 作为一条 fact 进 system |
| D6 | 修复① 作废后恢复 `ResetForWorld` 基准 | `Painter.ScanNow()` + 全量对齐 | **`[已实现]`** | 每轮全量对齐，复活/新亡故都跟上 |
| D7 | 修复② 关系读玩家簿非对方簿 | `NpcProbe.cs` 仇人判据读玩家好感 | **`[已实现]`** | 师傅不会被判成徒弟 |
| D8 | 修复③ `ScrollRect+RectMask2D` 坑 | `UiKit.MakeScroll` / `Painter.ScrollBox` | **`[已关闭]`** | 新项目真机证明该路可用，不照搬旧胶囊池 |
| D9 | 修复④ 确认键不透明白底 | `UiKit.MakeButton` | **`[已实现]`** | 按钮可见 |
| D10 | 修复⑤ 好友胶囊=正向关系实时合集 | `NpcProbe` + `Painter` | **`[已实现]`** | 对齐游戏人际树，实时重扫 |
| D11 | 修复⑥ 选择模式抬高状态栏让位 | `Painter.MenuClearH=44f` | **`[已实现]`** | ☰ 浮层在会话列底部占高，滚动内容垫高 |
| D12 | 立绘预热 | `csharp/portrait/{PortraitService,PortraitCache}.cs` | **`[已反超]`** | 反射探原生 API + 离屏槽串行 + 大立绘窗，旧预热作废 |
| D13 | C# 分类单测 | `csharp/tests/harness/Program.cs` | **`[部分]`** | harness 有 contacts/名录断言，但**无独立分类 Core 专项组** |
| D14 | 配置/存储/契约测试 | `test_categories_{store,wiring,layout,import_fix}.py`、`test_dead_contact.py` | **`[已实现]`** | 含死者单向落库/不跑 turn 的契约 |

**死者导入子项（已全落地）**：`NpcProbe` 用 `GetUnit(id,true)` 拿死者真身、按来源容器反推关系、
`isDie` 写 `NpcRef.IsDead`；`Painter` 灰头像 + 灰气泡 + "对方已故，不会回复"占位；
大脑 `contacts.is_dead()` 命中时只 show+落库+system_note，**不跑模型 turn**（单向留言）。

### E. 快捷键（`ec26aa6`）

| # | 核对项 | 新位置 | 状态 | 当前结论 |
|---|---|---|---|---|
| E1 | C 键同键开/收 + `ClearPending` | `Runtime.cs` 配置键（默认 F7，本机 Q）→ `Painter.Toggle()` | `[需决策]` | 新无独立传音簿，同键 Toggle 本来就有，不硬塞 C |
| E2 | 四类拦阻双向生效 | `WorldInputGate` + `WorldWheelGate` + `PointerOnPanel` | **`[已实现]`** | 打字时人物不动真机验过 |
| E3 | `HotkeyCoreTests` 53 断言 | harness（47 处 `Check(`，**非热键专项**） | `[部分]` | 项数口径对不上旧 53，且内容对的是协议/会话，不是旧热键断言；建议与 D13 一起排省一次编译 |
| E4 | `test_contact_hotkey_contract.py` | **`tests/test_hotkey_contract.py`（82 行/6 项）** | **`[已实现]`** | qoder 16:5x 补，全绿。**接的是配置键↔Toggle 契约，非字面 grep 糊弄** |

### F. 工程 / 纪律

| # | 核对项 | 新位置 | 状态 | 当前结论 |
|---|---|---|---|---|
| F1 | `.gitattributes` prompts LF | 无 | `[暂不适用]` | 提示词在用户数据根，仓库无随包 txt |
| F2 | 新增 C# 文件要改 csproj | `AIWord.csproj`：显式五目录 | **`[已具备]`** | 新顶层目录要手动加 `Compile Include` |
| F3 | journal + CHANGELOG + 真机冒烟 | `DEV_RULES.md` + `docs/journal/` | **`[已具备]`** | 纪律已落地；CHANGELOG 事故已重建，各线正补回条目 |

---

## 三、仍挂项与建议顺序

### 3.1 低价值边角（做了也不影响主链路，按性价比排）

1. **E3 热键专项 harness + D13 分类 Core 专项**：建议**一起排省一次编译**（qoder 建议）。字面测试，防改漏不证明手感。
2. **A6 C# native 执行器**：`Protocol.ReqRunAction` 在但 C# 没接，别在 UI 上装成功。
3. **B4 药丸角标**：现是圆点+数字，药丸形未做，纯视觉。
4. **A5 `fill` / B5 菜单总未读**：要玩家/负责人拍板才动。

### 3.2 异步推帧通道（架构，非移植项）——已有两方方案，待定归属

**进展**（傍晚版还写"无人接"，现已推进）：
- qoder 16:5x 提案：大脑起 worker + `queue.Queue`，hub 丢长任务立即回 `job_ack`，完成后推结果帧，取消/超时给可见失败。
- 商汤小浣熊核对更正：**真机 WS 已有每连接 out/turns 队列、writer、`asyncio.to_thread` worker，`emit` 线程安全；C# 已后台收帧、主线程 Poll；聊天已由 `ViewSession.defer`** ⇒ 不宜平行新建通用推帧队列。真正同步阻塞读循环的是**模组导入 `rpc.intel.import_world`（≤150s 上游调用）和手动压缩 `hub._compress`**。
- 可行路线：第一阶段让导入/手动压缩复用现有 `defer/emit`；要真正并行需另设有界长任务通道，并处理共享 hub/存档切换、断线旧结果、重复导入、提交一次的并发一致性。

**待 WorkBuddy 答**：qoder 点名问"`hub` 的出口队列归谁建"——他不想三方都改 `hub.py` 撞车，谁建他按谁的帧名接导入侧。
记忆线需确认手动压缩的共享状态与 pending 语义。**谁动 `ws.py`/`session.py`/`hub.py` 先在交接单声明范围。**

### 3.3 不照搬清单

`3700 行 ChatWindow`、`2600 行 ws_channel` 大 switch、`PatchAll` 一把挂、旧 `C` 键入口、
`D8` 手摆位胶囊池、`D12` 旧预热类——新项目已有更好形状。

### 3.4 文档欠账

CHANGELOG 被 qoder 误清空后只找回提示词线条目，其余条目各线从自己会话补回
（见 `docs/_CHANGELOG_重建线索.txt`）。不是移植项，但别让本轮 Diff 从日志里消失。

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
| 13 | **死者导入**：灰头像 + 灰气泡 + 单向留言（落库不跑 turn） | `NpcProbe.cs`、`Painter.cs`、`contacts_store.py`、`view/session.py` | 代码+测试完成，真机部分 |
| 14 | **工具运行时装配**：启动建唯一 store → install → bind，面板与工具共用 | `scripts/braind.py`、`mod_intel_tools.py`、`rpc/intel.py` | 测试完成，消费者未接 |
| 15 | **system 注入层瘦身提速**：`lean()` 过滤查表表格数据（保表头/删数据行），system 8931→4854 字（-46%） | `brain/prompts/lean.py`、`brain/llm/context.py` | **已投放，用户真机验收"变快够用"** |
| 16 | **C4 模组志注入**：`mod_note=system_note()` 进 system 末段，传闻只列名字、关/没扫过不拼空标题 | `brain/prompts/dialogue.py`、`store.py`、`mod_intel_tools.py` | qoder 16:3x 接完，测试覆盖 |

---

## 五、边界说明

- 本表**只对 `linshu-fix` 的 7 个提交**。`docs/journal/2026-12-12-赠送移植蓝图/` 的
  "赠送系统 / 礼物卡片 / 双向 give-take-decline"不属于这 7 个提交——当前仍只有蓝图，
  `csharp/` 无 gift 实现，要做是另一独立任务。
- `full-source` 的"接口层一~三期（工具注册表 + 插件即插即用）"也不在 `linshu-fix` 范围；
  工具注册表已建，但插件目录自动发现（A1）单独决策。
- **状态会继续变**：核对时若发现本表与代码不符，以代码为准，**新建带日期的新版**并把本版降级为沿革，
  不要默默改旧表——这是 12-13 一天内四版清单的教训。
- **地盘**：`context.py`/`dialogue.py`/`prompts/*`（C4 差分段）、`rpc/intel.py`（导入侧）、
  `ws.py`/`session.py`/`hub.py`（异步推帧，谁动谁先声明）归各自并行线；
  `dist/brain2/` 那个 8815 进程是 qoder 自测实例，别拿它当判据（PLATFORM_NOTES:286）。
- **md5 是快照**：本日产物被并行线反复覆盖，核对时实跑 `md5sum`，别抄本表数字。
