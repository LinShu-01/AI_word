# linshu-fix → AI_word 移植清单（2026-12-13 下午·完成度重做版）

> ⚠️ **本表（13:1x）已过时**：C/D 两组、地基三目录状态全错。
> **现行版见 `docs/移植清单-linshu-fix-2026-12-13终版.md`**（17:0x 收官核对）——以那份为准，本表留作沿革。
> 中间的 `…傍晚.md`（16:0x，C4/E4 又漏判）也已过时，同样只作沿革。

> **基线**：`agent_loop` 的 `full-source` @ `ef47685`（也是 `linshu-fix` 的 merge-base）
> **来源**：`linshu-fix` @ `1022521`（本地 HEAD，比 `origin/linshu-fix` 多 `9b4143d`、`1022521`）
> **范围**：`ef47685..linshu-fix` 共 **7 提交 / 55 文件 / +5491−100**（与上午版相同）
> **本次刷新**：2026-12-13 13:1x，WorkBuddy。上午那版 `docs/移植对照表-linshu-fix.md` 是
> 「仓库尚无提交时的静态快照」；这天下午 AI_word 完成度大幅推进，多处状态已变，**以本表为准**。
> **方向**：旧项目 `linshu-fix` → 新项目 `AI_word`（沿用原方向）。反向参考见 §四「反超项」。
> **状态图例**：`[已实现]` 等价重写完成 · `[部分]` 有雏形/旧形态 · `[未移植]` 尚无 ·
> `[已关闭]` 完成度提升后**不必再搬** · `[已反超]` 新项目能力更强，旧实现作废 ·
> `[需决策]` 架构没定 · `[暂不适用]` 新形态不同。

---

## 〇、为什么要重做（完成度速览）

三句话结论：

1. **地基没变**：`brain/tools/`、`brain/config/`、`brain/transport/rpc/` 三个目录今天**仍是空的**
   （只有 `.gitkeep`）——模组情报（C 组）与通讯录分类（D 组）搬过来仍然悬空。这是当前最大的移植瓶颈。
2. **四项状态因完成度提升而改判**：D8 旧坑被真机证伪（新 ScrollRect 路可用）、D12 立绘预热被头像线反超、
   E2 输入拦阻真机验过、A7 版式坑已进 PLATFORM_NOTES——**这些不必再照搬旧项目**。
3. **AI_word 已反超 linshu-fix**：自包含大脑、聊天记忆、模型选择器、提示词两态、头像立绘、
   换配色修复等 12 项是新项目独有，linshu-fix 里没有。原方向清单仍成立，但"移植"的外延已缩小。

现行产物（13:0x 实测）：清单 `4c8b2867…` / DLL `170a9ef6…` / 大脑 exe `8070a9b3…`；
全量 pytest **220 passed**，主工程 `dotnet build -c Release` 0 警 0 错。

---

## 一、状态变化总表（本次相对上午版改了什么）

| 项 | 上午状态 | 现在状态 | 改判依据 |
|---|---|---|---|
| A7 版式坑记录 | `[需补文档]` | **`[已具备]`** | `PLATFORM_NOTES.md` 已 64 条 + 每功能 journal + CHANGELOG |
| B6 真机端到端 | `[部分]` | **`[部分→主链路真机通过]`** | 用户 10:37「连上了」、进档通讯录有人、气泡上屏；角标本身未单独真机验 |
| D8 `ScrollRect+RectMask2D` 坑 | `[需决策]` | **`[已关闭]`** | 新项目真机证明该路可用（命中板+viewport 修复，12:17 用户「成功了」）；不必照搬旧"手摆位+胶囊池" |
| D12 立绘预热 | `[未移植]` | **`[已反超]`** | `PortraitService` 反射探原生立绘 API + 离屏槽串行 + 大立绘，能力等价更强 |
| E2 输入四类拦阻双向 | `[部分]` | **`[已实现]`** | `WorldInputGate`+`WorldWheelGate`+`PointerOnPanel`，打字人物不动真机验过 |
| F2 新增 C# 文件 | `[已具备]`（目录 glob） | **`[已具备]`（显式五目录）** | csproj 改为显式 `Compile Include` 五目录，`portrait/` 是新增例子——**新顶层目录要手动加一行** |

其余各项状态未变；下表逐项给出当前判定。

---

## 二、逐项核对表（A–F，按当前完成度）

### A. 聊天功能盒（`1022521`）

| # | 核对项 | 新位置 | 状态 | 当前结论 |
|---|---|---|---|---|
| A1 | 声明式动作清单 | `brain/actions/registry.py` + `<数据根>/actions.json` | `[已实现]` | 插件目录自动发现仍未做（有就是加分） |
| A2 | 「＋」动作格 | `hands/UI/ToolBox/panel.py` + `Painter.cs` 横排（上限 8） | `[部分]` | 形态是横排不是弹层；`icon` 仅标识 |
| A3 | 点了没反应 → 可见回执 | `ToolBoxPanel.pick()` → `system_note()` | `[已实现]` | 符合"失败不许静默"铁律 |
| A4 | 点动作复用发言通道 | `pick()` → `player_message` → `hub._turn()` | `[已实现]` | harness 走通 boot→run_action→中文往返 |
| A5 | `fill` 填半句待补词 | 无 | `[未移植]` | 真要就加 `actions.json` 字段 + 输入框回填，不动面板 |
| A6 | 原生执行面 `action` | `Protocol.ReqRunAction` 在（`Protocol.cs:40`） | `[部分]` | C# 侧 native 执行器仍未接，别装成功 |
| A7 | 三轮版式 + 部署事故记录 | `PLATFORM_NOTES.md`（64 条）+ journal + CHANGELOG | **`[已具备]`** | 旧坑（克隆锚点假设/漏 CanvasRenderer/游标双扣/exe 静默吞）纪律已覆盖 |

### B. 未读数字角标（`9b4143d`）

| # | 核对项 | 新位置 | 状态 | 当前结论 |
|---|---|---|---|---|
| B1 | 逐人计数取代布尔红点 | `hands/UI/Contacts/{conversation,list}.py` | `[已实现]` | 未读属视图状态，没进协议（正确） |
| B2 | 非当前 +1、自己发的不计 | `Contacts.ingest()` | `[已实现]` | 流式增量不算未读 |
| B3 | 点开谁的门清谁的 | `conversation.open()` + `Painter.OpenChat()` | `[已实现]` | 旧"打开全清"已退役 |
| B4 | 头像红底白字角标 | `Painter.cs:1419-1421` Badge（99+ 封顶） | `[部分]` | **仍是圆点+数字，药丸形状未做** |
| B5 | HUD「传」钮总数 | 无（新入口是面板） | `[需决策]` | 是否在 ☰ 菜单加总未读，待定 |
| B6 | 真机端到端 + 契约 | `tests/test_phase2_contacts.py` + smoke | **`[部分→主链路真机通过]`** | 连脑/进档/气泡真机通；角标专项未单独验 |

### C. 模组情报（`60322b6`）—— 仍整块未动

| # | 核对项 | 新位置 | 状态 | 当前结论 |
|---|---|---|---|---|
| C1 | 设置侧栏：开关→token 确认→扫描条→分页→详情三态 | `csharp/ui/` 新建独立面板 | `[未移植]` | 一个新面板一个文件，别塞进 `Painter.cs` |
| C2 | 扫 `g.mod.modDatas` + 工坊/导出兜底 | `GameAdapter/ModIntelProbe.cs`（待建） | `[未移植]` | 探测+降级+留痕，猜不到返回 null |
| C3 | `mod_intel.json` 全局落盘 | `brain/storage/mod_intel_store.py`（待建） | `[未移植]` | 写用户数据根，更新不覆盖 |
| C4 | L1「模组志」差分段 | `brain/prompts/` + `llm/context.py` | `[未移植]` | 前置：`context.py` 加"差分段 provider"机制 |
| C5 | 只读工具 `query_mod_intel` | `brain/tools/`（**仍只有 `.gitkeep`**） | `[未移植]` | 前置：先建工具注册表 |
| C6 | 三级语义 共识/传闻/保密 | store + tool 里固化 | `[未移植]` | 验收：传闻级不能吐功能描述 |
| C7 | 通讯录左上「设置」胶囊 | `MenuPanel.cs` 已有 ☰ 设置入口 | `[部分]` | 入口形态不同，不必照搬 |
| C8 | 协议 / RPC | `protocol.py` + `rpc/intel.py`（待建） | `[未移植]` | 前置：建 `rpc/` 目录，别再长一个 switch |
| C9 | 须知/公告文案 | `docs/features/` + CHANGELOG | `[未移植]` | 文档同步补 |
| C10 | 契约与存储测试 | `tests/` | `[未移植]` | 补 |

### D. 通讯录分类（`c7ad5c7` + `a2ae392`）—— 最大块

| # | 核对项 | 新位置 | 状态 | 当前结论 |
|---|---|---|---|---|
| D1 | 筛选条放好友页 Tab 下 | `Painter.cs` | `[未移植]` | 先定"会话列表 vs 通讯录是否分两入口" |
| D2 | 内置分类（删"情人"，Lover=道侣） | 新 core + 用户数据 `categories.json` | `[未移植]` | 分类由玩家管理 |
| D3 | 自建名录 | `brain/storage/contacts_store.py`（待建） | `[未移植]` | `storage/` 现只有 chat_store/paths/settings |
| D4 | 导入游戏关系 + 墓碑逐项确认 | 新 | `[未移植]` | 被删过的人要确认才回来 |
| D5 | L1「玩家名录」差分段 | `brain/agent/dialogue.py` + context | `[未移植]` | 同 C4，缺 provider 机制 |
| D6 | 修复① 作废后恢复 `ResetForWorld` 基准 | 新 | `[未移植]` | 症状：导入成功却看不见人 |
| D7 | 修复② 关系读玩家簿非对方簿 | `npc_list` 的 `relation` 来源 | `[需决策]` | 验收：师傅不能被判成徒弟 |
| D8 | 修复③ `ScrollRect+RectMask2D` 不渲染 | `UiKit.MakeScroll` / `Painter.ScrollBox` | **`[已关闭]`** | 新项目真机证明该路可用（12:1x 命中板+viewport 修复），**不照搬旧手摆位胶囊池** |
| D9 | 修复④ 确认键不透明白底 | `UiKit.MakeButton` | `[未移植]` | 验收：按钮看得见 |
| D10 | 修复⑤ 好友胶囊=正向关系实时合集 | 新 | `[未移植]` | 对齐游戏人际树 |
| D11 | 修复⑥ 选择模式都抬高状态栏让位 | 新 | `[未移植]` | |
| D12 | 立绘预热（缺脸者逐个走原生 API） | `csharp/portrait/{PortraitService,PortraitCache}.cs` | **`[已反超]`** | 反射探 `CreateTextureInModelData` + 离屏槽串行 + 大立绘原生窗；旧预热实现作废 |
| D13 | C# 分类单测 | `csharp/tests/harness/` | `[未移植]` | harness 现 22 项（BrainLocator 判据等），无分类项 |
| D14 | 配置/存储/契约测试 | `brain/config/`（**仍只有 `.gitkeep`**） | `[未移植]` | |

### E. 快捷键（`ec26aa6`）

| # | 核对项 | 新位置 | 状态 | 当前结论 |
|---|---|---|---|---|
| E1 | C 键同键开/收 + `ClearPending` | `Runtime.cs` 的配置键（默认 F7，本机 Q）→ `Painter.Toggle()` | `[需决策]` | 新无独立传音簿，同键 Toggle 本来就有，不硬塞 C |
| E2 | 四类拦阻双向生效 | `WorldInputGate` + `WorldWheelGate` + `PointerOnPanel` | **`[已实现]`** | 打字时人物不动真机验过；世界缩放轴拦截已投 DLL 待真机 |
| E3 | `HotkeyCoreTests` 53 断言 | harness（现 22 项） | `[未移植]` | |
| E4 | `test_contact_hotkey_contract.py` | 无 | `[未移植]` | |

### F. 工程 / 纪律

| # | 核对项 | 新位置 | 状态 | 当前结论 |
|---|---|---|---|---|
| F1 | `.gitattributes` prompts LF | 无 | `[暂不适用]` | 提示词在用户数据根，仓库无随包 txt |
| F2 | 新增 C# 文件要改 csproj | `AIWord.csproj`：**显式五目录** `app/ bridge/ ui/ GameAdapter/ portrait/` | **`[已具备]`（写法变了）** | 不再是纯 glob；**新增顶层目录要手动加一行 `Compile Include`**，见 `portrait/` 与 `ImageConversionModule` 引用 |
| F3 | journal + CHANGELOG + 真机冒烟 | `DEV_RULES.md` + `docs/journal/`（22 篇） | `[已具备]` | 纪律已落地，移植时照此补文档 |

---

## 三、仍欠项与建议移植顺序（按依赖，不按提交顺序）

真正还需要从 `linshu-fix` 搬的，只剩这些：

1. **先补地基（未变，最优先）**：`brain/tools/` 工具注册表、`brain/transport/rpc/` 分文件、
   `brain/config/` 白名单、`brain/llm/context.py` 的"差分段 provider"机制。这四处空着，C/D 两组搬来只能悬空。
2. **通讯录分类（D 组，除 D8/D12 已关）**：先回答 blueprint §6 的"会话 vs 通讯录是否分两入口"，
   再定 `categories.json` 归 Python 数据层、C# 只读投影；D6/D7/D9/D10/D11 五条修复直接抄成验收清单。
3. **模组情报（C 组）**：C2 探测 → C3 存储 → C5 工具 → C4 上下文 → C1 面板 → C8 协议；
   C4「传闻只列名字」必须有测试。
4. **小差额（低风险）**：A5 `fill`、A6 C# native 执行器、B4 药丸形状、B5 HUD/菜单总数（可选）、
   E3/E4 热键契约测试。
5. **不照搬清单（完成度提升后更确定）**：3700 行 `ChatWindow`、2600 行 `ws_channel` 大 switch、
   `PatchAll` 一把挂、旧 `C` 键入口、**D8 手摆位胶囊池**、**D12 旧预热类**——新项目已有更好形状。

---

## 四、AI_word 已反超项（linshu-fix 没有；反向移植可参考）

这些是 12-12～12-13 新做的，原方向清单里没有对应项，列出以免误判为"待移植"：

| # | 功能 | 关键文件 | 状态 |
|---|---|---|---|
| 1 | 工坊自包含大脑（PyInstaller onefile + BrainLocator 三级探测 + 父进程看门狗 + 密钥不进包） | `scripts/dev/pack_{brain,mod}.py`、`csharp/app/{BrainLocator,Launcher}*.cs` | 真机自启确认 |
| 2 | NPC 聊天记录持久化 + 记忆压缩（按存档 SQLite + 时间衰减摘要 + 上下文条 + 分页回放） | `brain/storage/chat_store.py`、`llm/compressor.py` | 代码完成，真机部分 |
| 3 | 换存档清记忆（unitID 隔离，空 world 绝不清） | `brain/view/session.py`、`NpcProbe` | 代码完成 |
| 4 | 模型档位选择器 + OpenAI 兼容接入（密钥单放 `model_keys.json`，界面只拿 `has_key`） | `csharp/ui/ModelPicker.cs`、`brain/llm/` | 真机通过 |
| 5 | ☰ 菜单：四套主题配色 + 换键 + 提示词页 + 气泡调色板 | `ui/{Theme,MenuPanel}.cs` | 真机通过 |
| 6 | 提示词库单一来源 + 阅读/编辑两态 + 排版返修 + 编辑态滚轮 | `brain/prompts/library/`、`UiKit.FitReadText`、`MenuPanel.EditWheelTick` | 真机通过 |
| 7 | 头像抓取 + 微信布局 + 大立绘原生窗（反射，不引游戏类型） | `csharp/portrait/` | 已投放，真机待验 |
| 8 | 滚轮/拖拽手感 + 世界缩放轴拦截（GetAxis 后缀补丁） | `UiKit.MakeScroll`、`WorldWheelGate.cs` | 已投放，真机待验 |
| 9 | 换配色丢模型清单返修（缓存最近模型帧，重建后重放） | `Painter._lastModelFrame/ApplyModels` | 已投放，真机待验 |
| 10 | 官方桥 ModExportData 打包 + 单一 DLL + 四名对齐 + md5 护栏 | `pack_mod.py`、`app/OfficialShell.cs` | 真机通过 |
| 11 | Phase 0–2 骨架：协议/消息渲染器注册表/功能盒/会话列表 | `brain/transport/`、`hands/UI/` | 测试+harness 通过 |
| 12 | 改名「AI辅助」+ 密钥护栏 + 版本戳自校验 | `ModProject.cache`、`pack_mod.py` | 已在包 |

---

## 五、边界说明

- 本表**只对 `linshu-fix` 的 7 个提交**。`docs/journal/2026-12-12-赠送移植蓝图/` 里的
  "赠送系统 / 礼物卡片 / 双向 give-take-decline"不属于这 7 个提交，别混进这次移植。
  **当前状态：赠送系统仍只有蓝图，`csharp/` 无任何 gift 实现**——要做是另一独立任务。
- `full-source` 上的"接口层一~三期（工具注册表 + 插件即插即用）"也不在 `linshu-fix` 范围；
  新项目要不要那套插件发现，单独决策（见 A1/F3）。
- **状态会继续变**：核对时若发现本表与代码不符，以代码为准，并在本表 §一 追加改判行（写明依据），
  不要默默改旧表。协作单「地盘划分」中"移植对照表"一项指向本表。
