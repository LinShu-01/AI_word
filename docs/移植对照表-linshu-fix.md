# linshu-fix → AI_word 移植对照表

> ⚠️ **本表是 2026-12-13 上午快照，已严重过时**（C/D 两组、地基三目录全错）。
> **现行版见 `docs/移植清单-linshu-fix-2026-12-13终版.md`**（17:0x 收官核对）——以那份为准，本表留作沿革不要删。
> 中间的 `…下午.md`（13:1x）、`…傍晚.md`（16:0x，C4/E4 又漏判）也已过时，同样只作沿革。

> **基线**：`agent_loop` 的 `full-source` @ `ef47685`（也是 `linshu-fix` 的 merge-base）
> **来源**：`linshu-fix` @ `1022521`（本地 HEAD，比 `origin/linshu-fix` 多 2 个提交：`9b4143d`、`1022521`）
> **范围**：`ef47685..linshu-fix` 共 **7 个提交**（含 1 个 merge，内含 `c7ad5c7`），**55 个文件，+5491 / -100**
> **AI_word 现状**：截至 2026-12-13 上午；仓库 `master` 尚无提交，以下按工作区文件判断
> **状态图例**：`[已实现]` 等价重写已完成 · `[部分]` 有雏形/旧形态 · `[未移植]` 尚无 · `[需决策]` 架构没定，别照搬 · `[暂不适用]` 新项目形态不同

---

## 一、提交级总览（按时间顺序）

| # | 提交 | 日期 | 主题 | 文件数 | AI_word 现状 | 移植结论 |
|---|---|---|---|---|---|---|
| 1 | `ec26aa6` | 12-10 | 传音簿 C 键从"只开"改为"同键开关" | 10 | `[部分]` 新面板是 F7 同键 Toggle | **不照搬**：新项目没有独立传音簿 |
| 2 | `1ae12ab` | 12-10 | 出厂提示词强制 LF（`.gitattributes`） | 1 | `[暂不适用]` 仓库无随包提示词文本文件 | 以后随包再补 |
| 3 | `c7ad5c7`（经 `26374f9` merge） | 12-10 | 通讯录分类筛选 + 自建名录 + AI 感知 | 24 | `[未移植]` | **工作量最大**，先定入口形态 |
| 4 | `a2ae392` | 12-11 | 通讯录分类实机六项修复 + 立绘预热 | 14 | `[未移植]` | 随 #3 一起移，当作**验收清单** |
| 5 | `60322b6` | 12-11 | 模组情报（共识/传闻/保密） | 20 | `[未移植]` | 依赖工具注册表 + rpc/ 拆分 |
| 6 | `9b4143d` | 12-11 | 未读传音微信式数字角标 | 7 | `[已实现]` 等价重写 | 只补形状细节/HUD 总数 |
| 7 | `1022521` | 12-11 | 聊天功能盒 v1（声明式动作清单） | 8 | `[部分]` 声明清单已等价重写 | 补 fill、插件发现、版式坑记录 |

> 注意：同一文件被多个提交改过（如 `ContactPresenter.cs`、`CHANGELOG.md`），核对时看**合并后的最终效果**，不要按提交逐遍覆盖。

---

## 二、逐项核对表

### A. 聊天功能盒（`1022521`）

| # | 核对项 | 旧位置 | 新位置 | 状态 | 核对要点 |
|---|---|---|---|---|---|
| A1 | 声明式动作清单 | `tools/chat_actions.py` + 用户数据根 `chat_actions.json` + `plugins/<id>/action.json` | `brain/actions/registry.py` + `<数据根>/actions.json` | `[已实现]` | 字段映射：旧 `say` → 新 `text`；旧 `action` → 新 `mode:panel` + `register_panel`；**插件目录自动发现未做** |
| A2 | 「＋」动作格 | `csharp/UI/ChatActionPanel.cs`（298 行弹层） | `hands/UI/ToolBox/panel.py` + `csharp/ui/Painter.cs`（横排按钮，上限 8） | `[部分]` | 新形态是横排不是弹层；`icon` 仍是标识，真图标未接 |
| A3 | 点了没反应 → 可见回执 | 同上 | `ToolBoxPanel.pick()` → `protocol.system_note()` | `[已实现]` | 「界面还没接上」有回执，符合项目铁律 |
| A4 | 点动作复用发言通道 | 发言通道 | `pick()` → `player_message` → `hub._turn()` | `[已实现]` | harness 已跑通 boot → run_action → 中文往返 |
| A5 | `fill` 填半句待补词 | `chat_actions.py` | 无 | `[未移植]` | 若要做：加 `actions.json` 字段 + 输入框回填，不改面板 |
| A6 | 原生执行面 `action` | 骨架未接线 | `REQ_RUN_ACTION` 在 `protocol.py` / `view/session.py` | `[部分]` | C# 侧执行器仍未接，别装成功 |
| A7 | 三轮版式 + 部署事故记录 | `CHANGELOG.md` +8 行 | `docs/CHANGELOG.md` / journal | `[需补文档]` | 旧坑：克隆锚点假设、漏 CanvasRenderer、游标双扣、exe 落后一版静默吞 |

### B. 未读数字角标（`9b4143d`）

| # | 核对项 | 旧位置 | 新位置 | 状态 | 核对要点 |
|---|---|---|---|---|---|
| B1 | 逐人计数取代布尔红点 | `UnreadStore` | `hands/UI/Contacts/{conversation,list}.py` | `[已实现]` | 未读属视图状态，没进 protocol（正确） |
| B2 | 非当前会话 +1、自己发的不计 | `UnreadStore` | `Contacts.ingest()` + `test_phase2_contacts.py` | `[已实现]` | 流式增量不算未读 |
| B3 | 点开谁的门清谁的 | 打开即清该人 | `conversation.open()` + `Painter.OpenChat()` | `[已实现]` | 旧"打开面板全清"已退役，新也没做 |
| B4 | 头像红底白字角标 | 1~9 圆 / 10+ 药丸 / 99+ 封顶 | `csharp/ui/Painter.cs` 的 Badge（99+ 封顶） | `[部分]` | 新只有圆点+数字，**药丸形状未做** |
| B5 | HUD「传」钮显示总数 | `MapMainContactButton.cs` | 无（新入口是 F7 面板） | `[需决策]` | 是否要在 ☰ 菜单或 HUD 加总未读 |
| B6 | 真机端到端 + 契约 | `test_contact_ui_contract.py` | `tests/test_phase2_contacts.py` + `scripts/smoke_phase2.py` | `[部分]` | 有单测和冒烟脚本，**真机端到端未跑** |

### C. 模组情报（`60322b6`）

| # | 核对项 | 旧位置 | 新位置 | 状态 | 核对要点 |
|---|---|---|---|---|---|
| C1 | 设置面板侧栏：开关默认关 → token 确认卡 → 扫描进度条 → 分页列表 → 详情三态按钮 | `csharp/UI/ModIntelPanel.cs`（541 行） | `csharp/ui/MenuPanel.cs` 扩展或新面板文件 | `[未移植]` | 一个新面板一个文件，别塞进 `Painter.cs` |
| C2 | 运行时扫 `g.mod.modDatas`（汉字名+描述），工坊/导出目录兜底 | `csharp/intel/ModIntelScanner.cs`（247 行） | `csharp/GameAdapter/ModIntelProbe.cs`（新建） | `[未移植]` | 探测+降级+留痕；字段猜不到返回 null，不崩 |
| C3 | `mod_intel.json` 全局落盘 | `storage/mod_intel_store.py`（238 行） | `brain/storage/mod_intel_store.py` + `paths.py` | `[未移植]` | 写用户数据根，更新不覆盖 |
| C4 | L1「模组志」差分段（≤300 字，传闻级只列名字不带描述） | `agent/system_prompt.py` +15 | `brain/prompts/` + `brain/llm/context.py` | `[未移植]` | 新项目还没有上下文 provider 分段机制，先补机制 |
| C5 | 只读工具 `query_mod_intel`（按级裁剪） | `tools/mod_intel_tools.py`（116 行） | `brain/tools/`（**目前只有 `.gitkeep`**） | `[未移植]` | 前置：先建工具注册表 |
| C6 | 三级语义：共识 / 传闻 / 保密；"亲身经历"刻意不注入 | 同上 | store + tool 里固化 | `[未移植]` | 验收：传闻级回答不能吐出功能描述 |
| C7 | 通讯录左上角「设置」胶囊入口 | `csharp/UI/ConfigPresenter.cs` | `csharp/ui/MenuPanel.cs` 已有 ☰ 设置入口 | `[部分]` | 入口形态不同，不必照搬 |
| C8 | 协议 / RPC | `transport/ws_channel.py` +43 | `protocol.py` + `brain/transport/rpc/intel.py`（待建） | `[未移植]` | 前置：建 `rpc/` 目录，别再长一个大 switch |
| C9 | 须知 / 公告文案 | `NoticeContentCore.cs` +18、`docs/features/mod-intel.md` | `docs/features/` + `CHANGELOG.md` | `[未移植]` | 文档同步补 |
| C10 | 契约与存储测试 | `tests/test_mod_intel_{contract,store}.py` | `tests/` | `[未移植]` | 补 |

### D. 通讯录分类（`c7ad5c7` + `a2ae392`）—— 最大块

| # | 核对项 | 旧位置 | 新位置 | 状态 | 核对要点 |
|---|---|---|---|---|---|
| D1 | 筛选条放好友页 Tab 下 | `ContactUiBuilder.cs` | `csharp/ui/Painter.cs` | `[未移植]` | 先定蓝图 §6 的未决问题：会话列表与通讯录是否分两个入口 |
| D2 | 内置分类（道侣/亲人/结义/师傅/徒弟/仇人；**删"情人"**，Lover=道侣） | `ContactCategoryCore.cs` | 新 core + 用户数据 `categories.json`（按存档分档） | `[未移植]` | 分类由玩家管理 |
| D3 | 自建名录 | `ContactStore.cs`（170 行） | `brain/storage/contacts_store.py` | `[未移植]` |  |
| D4 | 导入游戏关系 + 墓碑侧边栏逐项确认，绝不静默复活 | `ContactPresenter.cs` | 新 | `[未移植]` | 验收：被删过的人要确认才回来 |
| D5 | L1「玩家名录」差分段让 NPC 感知 | `agent/dialogue_agent.py` +13 | `brain/agent/dialogue.py` + context provider | `[未移植]` | 
| D6 | 修复① 作废后立即恢复 `ResetForWorld` 基准，并钉顺序契约 | `a2ae392` | 新 | `[未移植]` | 症状：导入成功却看不见人、整局静默拒收 |
| D7 | 修复② 关系读**玩家簿**而非对方簿 | `a2ae392` | 新 `npc_list` 的 `relation` 来源需确认方向 | `[需决策]` | 验收：师傅不能被判成徒弟 |
| D8 | 修复③ `ScrollRect+RectMask2D` 在本游戏不渲染 → 手摆位 + 胶囊池 | `a2ae392` | `Painter.cs` 现在用 ScrollRect | `[需决策]` | 真机复现再改，别预防性重写 |
| D9 | 修复④ 确认键换不透明白底（原白字白卡=隐形按钮） | `a2ae392` | `UiKit.MakeButton` 底色 | `[未移植]` | 验收：按钮看得见 |
| D10 | 修复⑤ 好友胶囊 = 正向关系实时合集（对齐游戏人际树） | `a2ae392` | 新 | `[未移植]` | 
| D11 | 修复⑥ 任何选择模式都抬高状态栏给底栏让位 | `a2ae392` | 新 | `[未移植]` | 
| D12 | 立绘预热（缺脸者开面板逐个走原生立绘 API，离屏槽位串行） | `ContactPortraitWarmup.cs`（157 行） | `csharp/GameAdapter/` | `[未移植]` | 探测类/方法是否存在，逐个 try |
| D13 | C# 分类单测 | `ContactCategoryCoreTests/`（25+96 行） | `csharp/tests/harness/Program.cs` | `[未移植]` | 
| D14 | 配置 / 存储 / 契约测试 | `config/*`、`storage/contacts_store.py`、`tests/test_categories_*.py` 等 | `brain/config/`、`brain/storage/`、`tests/` | `[未移植]` | `brain/config/` 目前只有 `.gitkeep` |

### E. 快捷键（`ec26aa6`）

| # | 核对项 | 旧位置 | 新位置 | 状态 | 核对要点 |
|---|---|---|---|---|---|
| E1 | C 键同键开/收；关闭走 `RequestClose` 先 `ClearPending` | `HotkeyCore.cs`、`AbHotkeys.cs`、`ContactPanelOpener.cs` | `csharp/app/Runtime.cs` 的 F7 → `Painter.Toggle()` | `[需决策]` | 新无独立传音簿；F7 本来就是同键开关，不必硬塞 C |
| E2 | 四类拦阻（顶层窗/输入聚焦/战斗/`isEnableMap=False`）对开关**双向**生效 | `HotkeyGate.cs` | `Runtime.UpdateGate` + `Painter.AnyFieldFocused` | `[部分]` | 核对战斗态是否两个方向都拦 |
| E3 | `HotkeyCoreTests` 53 断言 | `csharp/tests/HotkeyCoreTests/Program.cs` | `csharp/tests/harness/Program.cs` | `[未移植]` | 
| E4 | `test_contact_hotkey_contract.py` | `tests/` | 无 | `[未移植]` | 

### F. 工程 / 行尾 / 纪律

| # | 核对项 | 旧位置 | 新位置 | 状态 | 核对要点 |
|---|---|---|---|---|---|
| F1 | `.gitattributes` 加 `prompts/** eol=lf` | `.gitattributes` +5 | 无 | `[暂不适用]` | 新项目提示词写在用户数据根，仓库内无随包 `.txt`；将来随包再补 |
| F2 | 新增 C# 文件要改 csproj | `AgentLoopBridge.csproj` +1 | `AIWord.csproj` 目录 glob（`app/`、`ui/`、`GameAdapter/`） | `[已具备]` | 新文件放对目录即可，不用改 csproj |
| F3 | 每个功能建 journal + CHANGELOG + 真机冒烟 | `docs/journal/` | `docs/DEV_RULES.md` | `[已具备]` | 移植时按新纪律补文档，别只搬代码 |

---

## 三、文件级映射（55 个，按功能分组）

> 同一文件被多个提交改过时只列一次；目标是**最终合并效果**。

**快捷键（10）**

| 旧文件 | 新位置 / 处理 | 状态 |
|---|---|---|
| `csharp/UI/AbHotkeys.cs` | `csharp/app/Runtime.cs` + `GameAdapter/InputGateProbe.cs` | 部分 |
| `csharp/UI/ContactPanelOpener.cs` | `Painter.cs` / 需决策 | 需决策 |
| `csharp/UI/HotkeyCore.cs` | `Runtime.cs` | 部分 |
| `csharp/UI/HotkeyGate.cs` | `Runtime.UpdateGate` | 部分 |
| `csharp/UI/NoticeContentCore.cs` | `csharp/ui/MenuPanel.cs` 须知名 | 未移植 |
| `csharp/UI/OwnUiProbe.cs` | `GameAdapter/UiLayerProbe.cs` | 部分 |
| `csharp/tests/HotkeyCoreTests/Program.cs` | `csharp/tests/harness/Program.cs` | 未移植 |
| `tests/test_contact_hotkey_contract.py` | `tests/` | 未移植 |
| `docs/journal/2026-12-10-传音簿开关/README.md` | `docs/journal/<新日期>-快捷键/README.md` | 需补 |
| `.gitattributes`（行尾组另计） | 见 F1 | 暂不适用 |

**行尾（1）**

| 旧文件 | 新位置 / 处理 | 状态 |
|---|---|---|
| `.gitattributes` | 新增 `prompts/** eol=lf`（仅当以后随包提示词） | 暂不适用 |

**通讯录分类（24 + 14，重叠部分合并计）**

| 旧文件 | 新位置 / 处理 | 状态 |
|---|---|---|
| `agent/dialogue_agent.py` | `brain/agent/dialogue.py` + `llm/context.py` | 未移植 |
| `agent/system_prompt.py` | `brain/prompts/{store,canon}.py` | 未移植 |
| `agent_loop.py` | `scripts/braind.py` + `brain/view/session.py` | 未移植 |
| `csharp/UI/ContactPresenter.cs` | `hands/UI/Contacts/list.py` + `csharp/ui/Painter.cs` | 部分 |
| `csharp/UI/ContactUiBuilder.cs` | `csharp/ui/Painter.cs` | 部分 |
| `csharp/UI/ContactPortraitWarmup.cs` | `csharp/GameAdapter/ContactPortraitWarmup.cs` | 未移植 |
| `csharp/app/ModMain.cs` | `csharp/app/ModMain.cs` | 部分 |
| `csharp/contacts/ContactCategoryCore.cs` | 新 core + `categories.json` | 未移植 |
| `csharp/contacts/ContactDuty.cs` | 新（关系方向/好友合集） | 未移植 |
| `csharp/contacts/ContactStore.cs` | `brain/storage/contacts_store.py` | 未移植 |
| `csharp/game/RelationNetwork.cs` | `GameAdapter/NpcProbe.cs` | 需核对方向 |
| `csharp/tests/ContactCategoryCoreTests/*` | `csharp/tests/harness/` | 未移植 |
| `storage/contacts_store.py` | `brain/storage/contacts_store.py` | 未移植 |
| `transport/ws_channel.py` | `brain/transport/protocol.py` + `rpc/contact.py`（待建） | 部分 |
| `scripts/server.py` | `scripts/braind.py` | 部分 |
| `docs/features/contact-categories.md` | `docs/features/通讯录分类.md` | 未移植 |
| `docs/archive/2026-12-11-通讯录分类定案.md` | `docs/archive/` | 需补 |
| `docs/journal/2026-12-10-通讯录分类/README.md` 等 2 份 | `docs/journal/` | 需补 |
| `docs/CHANGELOG.md` | `docs/CHANGELOG.md` | 需补 |
| `tests/test_categories_{context,rpc,store}.py`、`test_contact_categories_ui_contract.py`、`test_dead_contacts_contract.py`、`test_l1_multi_npc.py`、`test_player_related_log_contract.py` | `tests/` | 未移植 |

**模组情报（20）**

| 旧文件 | 新位置 / 处理 | 状态 |
|---|---|---|
| `agent/dialogue_agent.py` / `agent/system_prompt.py` / `agent_loop.py` | `brain/agent/`、`brain/prompts/`、`brain/llm/context.py` | 未移植 |
| `config/config_loader.py` / `config/config_store.py` | `brain/config/`（空）+ `csharp/app/Config.cs` | 未移植 |
| `csharp/AgentLoopBridge.csproj` | `csharp/AIWord.csproj` | 已具备（目录 glob） |
| `csharp/UI/ConfigPresenter.cs` | `csharp/ui/MenuPanel.cs` | 部分 |
| `csharp/UI/ContactPresenter.cs` | `hands/UI/Contacts/list.py` + `csharp/ui/Painter.cs` | 部分 |
| `csharp/UI/ModIntelPanel.cs` | `csharp/ui/ModIntelPanel.cs`（新建） | 未移植 |
| `csharp/UI/NoticeContentCore.cs` | `csharp/ui/MenuPanel.cs` | 未移植 |
| `csharp/app/About.cs` | `csharp/ui/MenuPanel.cs` 版本行 | 未移植 |
| `csharp/intel/ModIntelScanner.cs` | `csharp/GameAdapter/ModIntelProbe.cs`（新建） | 未移植 |
| `docs/features/mod-intel.md` / `docs/CHANGELOG.md` | 对应文档 | 需补 |
| `scripts/server.py` | `scripts/braind.py` | 部分 |
| `storage/mod_intel_store.py` | `brain/storage/mod_intel_store.py` | 未移植 |
| `tools/mod_intel_tools.py` | `brain/tools/`（空）+ tool 文件 | 未移植 |
| `transport/ws_channel.py` | `protocol.py` + `rpc/intel.py`（待建） | 未移植 |
| `tests/test_mod_intel_{contract,store}.py` | `tests/` | 未移植 |

**未读角标（7）**

| 旧文件 | 新位置 / 处理 | 状态 |
|---|---|---|
| `csharp/UI/ContactPresenter.cs` / `ContactUiBuilder.cs` | `hands/UI/Contacts/` + `csharp/ui/Painter.cs` | 已实现 |
| `csharp/UI/MapMainContactButton.cs` | 无（F7 面板入口） | 需决策 |
| `csharp/app/ModMain.cs` / `contacts/ContactDuty.cs` | `ModMain.cs` / 计数调用点 | 部分 |
| `docs/CHANGELOG.md` | `docs/CHANGELOG.md` | 需补 |
| `tests/test_contact_ui_contract.py` | `tests/test_phase2_contacts.py` | 已实现 |

**功能盒（8）**

| 旧文件 | 新位置 / 处理 | 状态 |
|---|---|---|
| `csharp/UI/ChatActionPanel.cs` | `hands/UI/ToolBox/panel.py` + `csharp/ui/Painter.cs` | 部分 |
| `csharp/UI/ChatPresenter.cs` / `ChatWindow.cs` | `brain/view/session.py` + `Painter.cs` | 部分（形态已重写） |
| `tools/chat_actions.py` | `brain/actions/registry.py` | 已实现（字段映射见 A1） |
| `transport/ws_channel.py` | `protocol.py` + `Painter.cs` | 已实现 |
| `scripts/server.py` | `scripts/braind.py` | 部分 |
| `docs/CHANGELOG.md`、`tests/test_mod_intel_contract.py`（+53 行） | `docs/CHANGELOG.md`、`tests/` | 需补 |

---

## 四、建议移植顺序（按依赖，不按提交顺序）

1. **先补地基**：`brain/tools/` 工具注册表、`brain/transport/rpc/` 分文件、`brain/config/` 白名单；`brain/llm/context.py` 加"差分段 provider"机制。这三处空着，C/D 两组搬过来只能悬空。
2. **补已实现项的差额**（最小风险）：未读药丸形状、HUD/菜单总数（可选）、功能盒 `fill` 与插件目录发现、版式坑记录进 CHANGELOG。
3. **通讯录分类**（D 组）：**先回答蓝图 §6 的"会话 vs 通讯录是否分入口"**，再定 `categories.json` 归 Python 数据层、C# 只读投影；D6~D11 六项修复直接抄成验收清单。
4. **模组情报**（C 组）：按顺序 C2 探测 → C3 存储 → C5 工具 → C4 上下文 → C1 面板 → C8 协议；C4 的"传闻只列名字"必须有测试。
5. **文档与测试**：每个功能按 `DEV_RULES.md` 开 journal，补 `docs/features/`、`docs/archive/`、`CHANGELOG.md`；字面测试之外补真机冒烟（尤其 D8 的 ScrollRect 坑）。
6. **不照搬清单**：3700 行 `ChatWindow` 形态、2600 行 `ws_channel` 大 switch、`PatchAll` 一把挂、旧 `C` 键入口——这些新项目已有更好的形状。

---

## 五、边界说明

- 本表**只对 `linshu-fix` 的 7 个提交**。`docs/journal/2026-12-12-赠送移植蓝图/` 里的"赠送系统 / 礼物卡片 / 双向 give-take-decline"不属于这 7 个提交，别混进这次移植。
- `full-source` 上的"接口层一~三期（工具注册表 + 插件即插即用）"也不在 `linshu-fix` 范围；新项目要不要那套插件发现，单独决策（见 A1 / F3）。
- 核对时如发现本表与代码现状不符，以代码为准并回来改这张表。
