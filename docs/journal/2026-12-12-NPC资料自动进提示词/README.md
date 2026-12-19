# NPC 资料自动进提示词

日期：2026-12-12　分支：linshu-fix

## 为什么做

玩家问「我的大模型会调用提示词的内容吗？这影响到我的聊天体验」。答案是"会，但你现在没写"：
数据根 `prompts/` 目录不存在，一次都没存过，于是每次聊天发出去的 system 只有出厂两段规矩
+ `你扮演「李秋水」。`——模型对这个人是谁一无所知，只能凭名字编。

让玩家一个个手写人设是可行的，但游戏里**本来就写着**这个人的性别、境界、宗门、性格、
对你的态度。把这些自动采过来当人设的底，玩家只需在此基础上补语气和私设，才是这个 MOD
该有的体验。C# 侧现成的链路只有 `id / name / relation`（`Protocol.NpcList`），这一轮把它扩到
`facts`。

## 采集面（成员名全部对着本机 DLL 核过）

探测方式：`tmp/ceildump`（Mono.Cecil 读 `MelonLoader/Managed/Assembly-CSharp.dll`）。
参考项目 `E:\agent_loop` 的实测文档给了方向，字段名自己再核了一遍，版本不同不照抄。

| 标签 | 链 | 探不到时 |
|---|---|---|
| 性别 | `unit.data.unitData.propertyData.sex` → `UnitSexType{Man,Woman,None}` | 不写这条 |
| 种族 | 同上 `.race` → `UnitRaceType{Human,Demon,None}` | 不写这条 |
| 年龄 | 同上 `.age`（int，**账面底值不含加成**） | 不写这条 |
| 境界 | `.gradeID` → `g.conf.roleGrade.GetItem(gradeID)` → `LS(gradeName)+LS(phaseName)`；退 `GetGradeName(dynUnitData.curGrade)` | 不写这条 |
| 宗门 | `unit.data.school` → `GetName(true)` / `.name` → `LS` | 空则「散修」 |
| 性格 | `.inTrait` + `.outTrait1/2` → `g.conf.roleCreateCharacter.GetItem(id).sc5asd_sd34` → `LS` | 不写这条 |
| 态度 | `relationData.GetIntim(playerUnit)` → **量化成档**（不是原始数） | 不写这条 |

`GameTool.LS(string)` 是本机版的游戏本地化入口（`LS(String keys)` / `LS(keys, bgType)`）。
**LS 失败就不写这条**：把 `grade_name_3` 这种键发给模型比不发更糟，它会照着键名说话。

## 分层纪律（进 system 的资格）

`llm/context.py` 的模块注释定了规矩：稳定段在前吃前缀缓存，易变段在后。所以：

- 性别/种族/宗门/性格/境界 → 稳定，进 system。
- **好感度是每句都在变的数**，原样进 system 会让前缀缓存每轮打穿。折中：**在 C# 侧量化成档**
  （仇视/冷淡/泛泛/友善/亲密）。档位跨越是偶发的，缓存只在跨越那一轮失效，
  而且玩家真正要的是"他对我什么态度"这个可执行的语气指令，不是 37 还是 41。
- 战力/心境/位置/月度日志——参考项目把它们做成"变化的段单独发一条 user 消息"（差分）。
  我们没有那套机制，**这一轮不做**，不塞 system。

facts 在 system 里的位置：紧跟"这位是谁"那段之后、`persona.suffix` 之前——同属 NPC 专属段，
不打穿前面的全局稳定段。玩家自己写的人设**排在自动资料之前**（人写的话优先）。

## 可观测（失败不许静默）

每轮发请求前打一行：

```
[prompt] 「李秋水」人设来源=游戏资料（自动 6 项）｜system 412 字
```

四种来源要分得清：`自建`（玩家写了 `persona.<npc>`）、`兜底`（`persona.default`）、
`游戏资料`（只有自动项）、`空`（玩家什么都没写，只有出厂规矩）。玩家照着这行就知道
自己改的那段有没有生效——这是上一轮那个提问真正缺的东西。

`compose()` 加一个可选 `trace` 出参（调用方传空 dict 就被填），不为这个再复制一遍取键逻辑。

## 没验的

- `GetItem(gradeID)` 与 `allConfList[gradeID-1]` 哪个才是行号口径 —— 参考项目踩过的坑
  （`GetGradeName(gradeID)` 会把行号当大境界号钳成"登仙境"）。这一轮两条都走，
  第一条不通退第二条，**真机日志会告我哪条命中**。
- `propertyData.age` 的单位到底是年还是月（参考项目说 dyn 那套是月）。日志打原值，
  超过 200 才按月亮处理，等真机确认。
- `MapBuildSchool.GetName(true)` 会不会带出"（分派）"这类后缀、`LS` 是不是静态方法 —— 都要实机。
- 好感度分档的阈值（-800/-100/100/600）是拍的，没有对齐游戏的显示口径。
- 六项全探到时 system 会长约 200 字——档位窗口最小的那条（4096）会不会因此裁掉太多对话。

## 再追加：玩家定的规矩 —— 提示词不限字数

上一轮我把两侧上限从 8000 抬到 24000，玩家的回复是「提示词不限字数」。所以：

- `PromptStore.write` 去掉长度校验（`MAX_CHARS` 不再是门槛，注释留在原地说明代价在哪说破）。
- 双手侧 `MakeInput(..., limit: 0)` —— Unity 里 0 = 无限。**只要是非 0 就是静默剪贴**，
  这条由 `test_hands_do_not_cap_the_prompt_field` 钉住。

放开之后真正会崩的是**界面**而不是存储：UGUI 的 `Text` 一个字符约 4 个顶点，
超 65532 顶点（约 16000 字）网格建不出来，整段**一个字都不显示**，而玩家以为还在。
所以把两件事拆开：

| | 限制 | 表现 |
|---|---|---|
| 存多少字 | 按档扩（下一条改成动态） | 文件里完整一段 |
| 画多少字 | `ShowMax = 6000` | 只读预览 + 状态行给出文件路径 |

只读而不是"截断可编辑"：截断后的框一旦保存，等于把后半段真删了 —— 那是数据丢失，
比看不到更糟。所以 `SavePrompt` 在预览态直接拒提交并给路径。文件路径来自
`prompts_frame` 新增的 `file` 字段（`PromptStore.path(key)`），玩家改完存盘下一句就生效，不用重启。

代价改为**说破**而不是**禁止**，两处：保存回执 `_budget_warn`（这段占当前档位预算的百分比，
超一半就提醒，此时玩家还来得及换档）+ 每轮 `LLMService.reply` 的 note（占到九成时）。
测试 `test_saving_a_huge_prompt_says_what_it_costs` / `test_a_normal_sized_prompt_gets_no_lecture`
钉住"该说的说、不该说的别啰嗦"。

顺带修了一条真会咬人的老问题：`PromptStore` 从没真正注入聊天路径（hub 自建 `LLMService(models, log)`，
`build_messages` 又走 `default_store()`）。生产上是同一个单例所以看不出来，一旦注入自定义 store
就会变成"设置页改了、聊天还是旧的"。现在 hub → service → context → `system_prompt` 一路传下来。

投放 md5 走到 `e952c175bbf0fa9b26d0e61fdb152b06`；全量 112 passed。

## 再追加（同日）：上限改成**动态**，不是干脆没有

上一条落地后玩家的补充是「提示词字数成动态，先固定一个字数上限，当字数快到上限的时候主动扩充，
这样避免存储空间大小问题」。所以"完全放开"改成"按档扩容"——玩家照样碰不到墙，
但增长是分步的、每一步都说出口，而不是给一个无限大的口子。

`brain/prompts/store.py`：

- `BASE_ALLOWANCE = 8000` 起步，`allowance_for(size)` 按 ×2 往上找容纳这一段的档位，
  `HARD_TOP = 262144` 封顶。
- `write()` 只在**超过硬顶**时返回错误（"这段 N 字，超过单段硬顶……多半是误粘贴"），
  其余一律整段落盘；扩档时日志多一句 `本段上限 8000 → 16000`。
- `allowance(key)` 从**已存文本长度**推导，不落地成第二个文件：删回去档位就缩回来。
  多存一份 JSON 只会带来"文件和真实长度不一致"这种新问题，换不到任何东西。

界面侧（`MenuPanel.cs`）仍然是 `characterLimit = 0`——**这条不能回退**：Unity 的裁剪是静默的，
扩容必须由大脑决定，界面上写 `BaseCap/HardTop` 只是为了让状态行能说"还剩多少、下一步扩到哪"。
状态行三态：常规 `已 N 字 · 本段上限 8000（快满自动扩）`；到八成 `再贴 X 字自动扩到 16000`；
撞硬顶 `到硬顶 262144 了，再存会被拒`。清单帧每行带 `allowance`（旧 braind 没给就本地推算）。

保存回执也报扩档：`已保存「world.basis」（9000 字），下一句就生效；本段上限自动扩到 16000 字`，
和原来那条 `_budget_warn`（占当前档位预算多少）**同时**出现，一条都不省——一个说存储，一个说 token。

测试 +3、改 1（`test_prompt_length_is_not_capped` → `test_prompt_allowance_grows_instead_of_capping`），
全量 **115 passed**。新增的两条接线字面测试分别钉住"界面框不封顶"和"两侧数字一致"
（`test_hands_state_the_same_numbers_as_the_store` 直接断言 `BaseCap = 8000, HardTop = 262144` 那行）——
后者只防改漏，但这里要防的正是改漏：状态行说了"再贴 X 字自动扩"而实际不扩，比不报更坏。

投放 `63f5a81aaa188cc7f4c74a664b95d5eb`（清单 md5 未变）。真机上现存的 `world.basis.txt` 正好
8000 字，也就是**下一个字就会触发扩容**——那份被截断的世界观还得重贴一次尾巴。

## 这一轮新增的没验的

- 动态上限在真机的观感：状态行是打字时刷新的，扩档发生在保存那一刻，
  玩家会先看到"再贴 X 字自动扩到 16000"、再在回执里看到"已扩到 16000"——两步是否够直白，实机判断。
- `HARD_TOP = 262144` 是拍的（≈131k token，任何档位都塞不下），没有对齐游戏的显示口径。
- 26 万字一段过 WS 帧 + 落盘 + 每轮拼 system 的实际卡顿，没测过（真要贴这么大的人多半是误粘贴）。

- `ShowMax = 6000` 是按"4 顶点/字 + 65532 上限"倒推的保守值，**没在真机量过**
  UGUI 到底多少字开始不画、是整段消失还是只截一半。
- 8 万字提示词过 WS 帧：大脑侧 `websockets` 默认上限 8 MiB，双手侧按帧长分配内存 ——
  都够，但没实测过真贴这么大的卡顿。
- 只读 `InputField` 在 Unhollower/IL2CPP 下 `interactable=false` 是否真的还能滚动看预览 —— 实机。


玩家报「基础世界观我已经加上了」。看盘：`prompts/world.basis.txt` **正好 8000 字**，
结尾停在 `| 月落山 |` —— 一张表格断在半行。原因不是他贴少了：

- `UiKit.MakeInput` 的 `characterLimit` 在 `MenuPanel` 里给提示词编辑框填的是 8000；
- Unity 的 characterLimit 是**静默剪贴**（不报错、不提示，尾巴直接没了）；
- `PromptStore.write` 的上限也正好 8000，于是"合法"通过，回执一切正常。

两处撞在同一个数字上，玩家完全没有线索。改法（不选"只抬 store 上限"，那只把截断点挪个位置）：

1. 两侧一起抬到 **24000 字**（≈12k token）：一份带区域表、境界体系、神魂清单的设定实测就上万字，
   压到 8000 等于逼玩家拆段，而拆开后段落在 system 里的顺序他控制不了。
2. 编辑框字数进状态行：`Count()` 挂在 `onValueChanged` 上，选中也刷一次。
   距上限 800 字内改成「再贴会被剪掉尾巴」。Unity 那边拦不住的事，至少让人看见。
3. 上限一致性用测试钉住：`test_hands_limit_matches_the_store_cap` 直接读 `MenuPanel.cs`
   断言 `PromptMax = {MAX_CHARS}`。这是接线字面测试，只防"改漏了"，但这里要防的正是改漏。

## 顺带说破的第二个静默

小窗口档位 + 大段设定 = system 把预算吃光，对话每句都被裁，模型等于在跟陌生人说话，
而玩家只会觉得"模型笨"。`LLMService.reply` 现在在 system 占到该档预算九成时给一条可见回执
（`提示词占了 N 字，这一档只够留给对话 M 字`）+ 一行日志。

## 这一轮的接线副产品

`PromptStore` 之前**没有**真正注入到聊天路径：`BrainHub` 自建 `LLMService(models, log)`，
`build_messages` 又走 `default_store()`。生产上两者恰好是同一个单例所以看不出来，
但 hub 一旦接自定义 store 就会变成"设置页改了、聊天还是旧的"。这轮把 `prompts` 从
hub → service → context → `system_prompt` 打通，测试也因此能注入临时 store 而不碰真数据根。


改动：`csharp/GameAdapter/NpcFacts.cs`（新）、`NpcProbe.Collect` 填 `Facts`、
`NpcRef.Facts` + `Protocol.NpcList` 序列化 `facts:[{k,v}]`、`harness` 带一条假资料；
大脑侧 `store.compose(persona, npc_id, facts, trace)` → `system_prompt` →
`build_messages` → `LLMService.reply`（打 `[prompt]` 那行）→ `DialogueAgent.facts`
→ `hub.note_npc` → `ViewSession` 的 `protocol.as_facts`。测试 +5（顺序、人设优先、空资料不写行、
来源日志），全量 107 passed。投放 `MOD_DngScv.dll`（两轮：`bcb5d873…` → 抬上限后 `cbe205d332b6015f33f94b4559dcc1a5`）。

离线能验的都验了：harness 发一条带 facts 的 `npc_list`，braind 回
`[view] 认识的人并上来了：…带游戏资料 1 位…` —— C# 序列化形状和大脑解析对上了。
`compose` 的单测钉住了"资料进 system + 顺序 + 玩家人设优先"。

**顺手挖到的坑（值得单独记）**：braind 在跑的时候手改数据根的 `models.json`，
它下一次 `_write()`（切档、存模型都会触发）会把**自己内存里的旧内容整个盖回去**。
上一轮那个 `qwen3.7-flash-qwen3.7-flash` 的难看 id 就是这么复活的。
迁移数据根文件必须**先停 braind，改完再启**——这次照做，`active_id` 已回到
`qwen3.7-flash` / 「千问 Flash · 北京」，密钥同步跟着改键。

