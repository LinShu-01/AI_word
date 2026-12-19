# 2026-12-12 · 通讯录：左列第一次有"人"

## 为什么做

面板建起来了、模型也真回话了（`tmp/smoke_upstream.py`：18 秒收到「我乃散修冒烟…」），
但游戏里左列只有「(系统)」—— `_order` 只在**大脑推某人的消息**时长出条目，而协议里没有任何
"谁存在"的帧，C# 侧也没有枚举游戏 NPC 的代码。结果 `Painter.SendInput()` 的守卫
「先点左边一位对话对象」永远为真，玩家根本发不出第一句。

## 抄的是形状，不是代码（来源：`E:\agent_loop` 实机结论）

采集链（参考项目 `csharp/game/RelationNetwork.cs`，那边已实机跑通）：
`g.world.playerUnit` → `player.data.unitData.relationData` → 四个来源并集 ——
① 关系容器（parent/children/brother/brotherBack/lover/master/student/married/parentBack/childrenBack，
存的是 unitID **字符串**，要 `g.world.unit.GetUnit(id)` 换真身）② `GetIntimUnitData(false,false).friendUnits`
③ 同上 `.enemyUnits` ④ 兜底 `GetAllGoodRelationUnitID(true,true)`。

带过来的四条硬事实（都是别人用真机换的，弄错就是静默错）：

1. **关系要读玩家那本簿**：`player...relationData.GetRelation(u)`。读对方那本会把师傅标成徒弟
   （本项目 `PLATFORM_NOTES.md` §三.10 同一条）。
2. **`ReferenceEquals(u, player)` 在 IL2CPP 下不成立** → 排除玩家自己要比 unitID。
3. **人一死 `GetUnit(id)` 返回 null**，`GetRelation` 返回 `None`。所以"活着的此刻"是唯一能把
   name↔unitID↔relation 钉住的窗口 → 这份快照要**并集写、绝不删**：一次采集为空（世界没加载、
   反射拿不到）不能把已知的人抹掉。
4. **unitID 换存档即失效**，最坏情况同一个 id 在新档是另一个人 → 进新世界要重置，不能拿旧快照当真。

## 本项目的决定

- **C# 不引 `Assembly-CSharp` 编译期引用，走反射探测**（`csharp/GameAdapter/NpcProbe.cs`）。
  理由：规则 4 要"探测+降级"，且引了类型之后一旦游戏改名是**整个 DLL 加载层**出问题；反射最坏
  只是这一列空着并写一行原因。代价是每次采集有反射开销 → 15 秒节流 + 面板开着才扫。
- **`npc_list` 上行 / `contacts` 下行**（都是协议里的新帧，`contacts` 归进 CHROME 装饰帧）。
  双手只报"游戏里有谁"，**左列的集合与顺序仍由大脑投影** —— 加一类联系人不改 DLL。
- **`contacts` 帧只带身份（id / name / relation），不带未读数**。未读是"你看过没有"的视图状态，
  现在由双手按 `ui_render` 自己算。两处各算一份迟早不一致，所以只允许一处算：留在双手。
- **探测不到 ≠ 没有**：`Collect()` 返回 `null` 表示世界没加载/反射没打通，界面写「还没进到存档里」；
  返回空列表才是"确实一个认识的人都没有"。空结果不许静默（规则 6）。
- **`Lover` 写成「道侣」**（本项目 §三.10 的口径，和参考项目的「情人」不一致）。
  两边说法冲突且都没在本项目实机验过 → 首次见到某个原始枚举值时打一行 `[npc] 关系枚举：X`，
  用真机日志裁决，不靠猜定稿。

## 没做的（有意留下）

- 同格陌生人（参考项目 ⑤）：要扫全量单位，实机 ~100ms/次，且和"通讯录"是两件事 → Phase 6 再说。
- 死者单独一层、分类（好友/仇人/师门）、分页搜索、NPC 主动开口 —— 都不在这一步。
- 进新存档的重置：现在靠 15 秒并集刷新 + 大脑不删旧条目，**没有**"检测到换档就清空"这一步。
  换档后左列可能残留上一个人（点进去对话内容是新档的）。已知风险，未修。

## 验到哪

- `python -m pytest tests -q` → **89 条全过**（新增 `tests/test_contacts_npc.py` 11 条）。
  变异校验三发各自转红后恢复：`sync_known` 改成"整表替换" → 空采集抹掉已知的人那条红；
  把 `contacts` 从 CHROME 里摘掉 → 装饰帧变成消息那条红；`hub.note_npc` 改成空操作 →
  模型自称 unitID 那条红。
- `dotnet build -c Release`（双手 + harness）→ 0 警告 0 错误。
- **真链路（离线 harness 对着跑着的 braind）**：`npc_list` 两位 → 回一帧 `contacts`，
  条目带 `name`（`上官云梦[]、李秋水[师傅]`），随后论道与中文那句都拿到**真模型回话**
  （「既然你再次开口，那便来吧…」）→ 9 项检查 0 失败。
  顺带把 harness 的收帧窗口从 6 秒放宽到 30 秒：hub 一个回合是同步走完才发帧的，
  上游真回话要十几秒，6 秒窗口会把两条 ui_render 判成 0（第一次跑就是这么"失败"的）。

## 没验的

- **C# 那份反射探测一次没在真机跑过** —— `g` / `world` / `playerUnit` / 四个来源的形状全是从
  参考项目的源码抄的，本项目自己的 IL2CPP 进程里能不能反射到，只有进存档才知道。
  所以每条来源都留了 `[npc] 采集 N 人（…）` 这行日志，跑一次就知道断在哪层。
- 死者、换档、`GetRelation` 的实际枚举值（`Lover` 到底显示成什么）—— 都要真机。
- 左列 60 行的滚动、关系副标题会不会被 `RectMask2D` 裁掉 —— 见 §七.39 那条教训。
- harness 会往活 braind 的通讯录里塞假 id（`1730157`/`44`）且大脑**只并集不删** ——
  跑完要重启 braind 再进游戏，否则 boot 会把假人回放进左列。

---

# 再追加（同日实机）：每人中间隔了一空行

玩家原话：**「为什么每个人中间都隔了这么大的空间」**（截图：仇人妻子 / 步思菱 / 逍遥散仙
之间各有一段空白，行与行的间距比行高还大）

`Painter.Rebuild` 排左列那行写的是

```csharp
for (int i = 0; i < shown; i++) sy = SideRow(_order[i], sy) + SideRowH + 4f;
```

而 `SideRow` 自己 `return y + SideRowH` —— 它返回的已经是"这一行的下沿"。循环又把行高加了一遍，
于是步长 = 58 + 58 + 4 = **120 设计像素**，本该 62。`SideRowH` 从 62 改到 58 之后这个洞更明显
（改之前是 62+62+4，视觉上行高和空洞差不多，看着像"松"而不是"错"）。

改成 `sy = SideRow(_order[i], sy) + 4f`，`4f` 就是唯一一处行间距，语义和右边气泡流的
`Bubble(...) + 8f` 对齐——**两个循环都是"排版函数返回下沿，调用方只叠间距"**。
之前只有气泡流守这条，左列没守，所以只有左列出错。

顺带记下 `BoxAt` 的坐标口径：pivot `(0,1)` + `anchoredPosition = (x, -y)`，**y 向下增长**，
所以 `y += 步长` 是往下排；`ScrollRect` 的 `verticalNormalizedPosition = 1` 才是顶部。

## 没验的（这一条）

- 行距 4 在 1080p 与 2K 下的观感（面板按设计像素缩放，实机看要不要挪到 6）。
- 左列现在真的能排到 60 行，`_sideContent` 高度变成 `sy + MenuClearH`（比原来矮一半）——
  滚到底部时最后一行会不会被左下角「☰」压住，`MenuClearH` 这个垫高够不够，实机。

## 反向也成立（同日踩过）

刚重启的 braind 通讯录是**空的**，而游戏侧是每 15 秒扫一次才上报。所以「重启 braind → 立刻跑 harness」
会看到 `FAIL contacts 带回 1 条` + `FAIL 下发条目带 name`，这不是回归 —— 等一轮扫描（或让面板连着）
再跑就是 18 项 0 失败。判据看 braind 日志那行 `[view] 认识的人并上来了：… 左列共 N 条`，N>0 再跑。
