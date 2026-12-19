# 2026-12-13 · 移植通讯录分类 + 导入游戏关系（linshu-fix → AI_word）

> 方向：旧 `linshu-fix`（`c7ad5c7` 分类 + `a2ae392` 六项修复）→ 新 `AI_word`。
> 用户口径：**重功能、轻 UI**——逻辑内核照搬，界面按 AI_word 现有微信布局随机应变，
> 不照搬旧项目 2946 行 `ContactPresenter` 与已被证伪的 UI 坑。
> 动手声明见 `协作交接.md` 13:1x 那条。本文件随实现推进回填。

## 一、为什么要重写而不是照拷

旧项目是 `ws_channel.py` 的大 switch + `ContactsService` + C# `ContactDuty/ContactStore/ContactPresenter` 镜像三件套；
AI_word 是**帧式协议**（`protocol.kind` 路由 + `hub.handle` 分派）+ 内存 `ConversationList`（`sync_known` 只增不删），
而且 `NpcProbe.Collect` 已经现成采集全部关系人。所以真正要移植的是**数据模型与判据**，传输与 UI 全部换壳。

## 二、四块功能内核（移植清单）

1. **categories.json 名录**：内置六类（道侣/亲人/结义/师傅/徒弟/仇人，**无情人**——Lover 归道侣）
   + 玩家自建（≤12 字、不撞内置与保留名「全部/好友」）；一个 NPC 可属多类。
   每条成员 `{npc_id, unit_id?, source, added_at}`；每类带 `removed[]` 墓碑。按存档分档。
2. **导入三分**（`import_category_members`）：候选来自 C# 现取的游戏关系；
   · 已是成员 → Skip · 有墓碑 → 不静默复活，列 `need_confirm`（confirm 点名才拉入并销墓碑）· 从未操作 → 静默 Add。
   C# 侧镜像同判据做乐观更新（`ContactCategoryCore.SplitImport` 等价物）。
3. **关系方向 + 死者快照**（旧六项修复里的功能坑）：
   · 关系读**玩家簿**（`player.relationData.GetRelation(u)`）——师傅不能被判成徒弟；AI_word `NpcProbe.cs:107` 已对，只加契约钉住。
   · known 快照只增不删、未定档闸门——AI_word `ConversationList.sync_known` 已是此语义。
4. **玩家名录 AI 感知**：分类成员作为一条 fact（`玩家名录=道侣、师傅`）经 `hub.note_npc` 注入 agent.facts →
   `PromptStore.compose(facts)` → system 尾部。**不改提示词库文件**（避开提示词线名下 `prompts/library/`）。

## 三、UI（随机应变，参考微信）

左栏顶部一行筛选胶囊（全部/好友/六内置/自建），点选过滤；「导入游戏关系」按钮 → 墓碑确认浮层。
独立文件 `csharp/ui/CategoryFilter.cs`，不改 2946 行 presenter，不搬 ScrollRect 手摆位胶囊池（D8 已关闭）。

## 四、不照搬清单

旧 `ScrollRect+RectMask2D` 手摆位（D8 已证伪）、立绘预热（D12 已被 portrait 线反超）、
确认键不透明底/状态栏让位（纯旧 UI 坑）、2946 行 `ContactPresenter`、2600 行大 switch、旧 C 键入口。

## 五、验证（已回填）

- **编译**：主工程 `dotnet build AIWord.csproj -c Release` 0 警 0 错；harness 0 警 0 错（只链 bridge/app，不含 ui，
  故 CategoryFilter 不进 harness，Protocol.cs 新帧进去了）。
- **测试**：全量 pytest **262 passed / 1 warning**（基线 231 含提示词线并行落地的 C 组 + 本轮 22 条：
  `test_categories_store.py` 10 条判据/落盘、`test_categories_wiring.py` 12 条接线）。
  同步了 4 条"boot 帧序列"断言（协议加法：末尾多一帧 `categories`）——已在交接单 13:2x 回话里逐条列出。
- **变异七轮全红**：删名录注入 / hub 分派 / 墓碑需确认 / Painter 接帧 / 左栏过滤 / 切档隔离 / 名录来源，
  每次 rc=1，还原后本组 22 passed。不是假绿。
- **一处比声明少碰的文件**：`AIWord.csproj` 没改——CategoryFilter 放 `ui/` 目录，已被显式五目录覆盖（F2 纪律）。

## 六、部署 / 真机

- **已投放**（用户 13:3x 关游戏）：因为有 .py 晚于旧 exe 10:22，先重打大脑 exe
  `a9aa1c9823f550a9aa527dc387799666`（11,046,862 字节，84 归档条目含 base_library.zip），
  再 `pack_mod.py` 投放 → DLL `f6218d04ff1818e4cb86f95651b4f16a`、exe `a9aa1c98…`、清单 `4c8b2867…` 沿用；
  三处暂存/游戏目录 md5 全一致，包内核到 `CategoryFilter/TakeCategories/EvCategories/ReqCategoryImport`
  与字面「导入游戏关系/确认拉回/全部/好友」。
- **exe 离线冒烟 PASS**（`AI_WORD_HOME` 指临时目录，不污染真实用户）：起 exe → WS 握手 →
  boot 帧 `[boot, prompts, chat_dir, categories]` → 内置六类逐字对 → 发 `category_create` 得回执 +
  categories 帧更新出新分类。冒烟残留（真实数据根 unknown 档的"酒肉朋友"）已清。
- 真机冒烟清单（连线后）：
  ① boot 后左栏顶部出现「全部/好友/道侣/…」胶囊 + 「导入游戏关系」按钮；
  ② 点某分类只显示该类的人，点「全部」恢复；
  ③ 点「导入游戏关系」把道侣/师傅等拉进对应类（看日志 `[ui] 分类导入：发了 N 类候选`）；
  ④ 从某类删一人 → 再导入 → 弹「你曾删过，要点确认才回来」浮层，确认才回来；
  ⑤ 换四套配色后胶囊行还在（Restyle 重建后重挂）；
  ⑥ 对某 NPC 说话，system 里带一条「玩家名录=…」（真机靠行为观察，日志可加 player_tags 核对）。

