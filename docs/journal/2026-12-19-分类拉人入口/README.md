# 2026-12-19 · 新建分类后没有「拉人」入口 → 左栏加「＋拉人」

## 用户原话
> 我新建关系之后好像也没有拉人的入口

截图：左栏已经建好「测试」并选中它，但会话列里只有「(系统)」——没人。

## 根因
- 「刷新关系」只按**游戏里的关系**（道侣/亲人/结义/师傅/徒弟/仇人 + 负好感仇人）自动归六类内置分类；
- 自建分类（如「测试」）没有任何自动来源；
- 而 `category_add` / `category_remove` 帧、大脑 `add_members/remove_member` 早就都有，**C# 侧从来没有任何 UI 调它们**
  （`Protocol.CategoryAdd/CategoryRemove` 只有定义、没有调用方）→ 建完类永远是空的，没有"拉人"的地方。

## 改了什么（`csharp/ui/CategoryFilter.cs`）
- 左栏底部由两格变三格（`footH 76 → 112`）：**「＋拉人」**（`PickCat` → `ShowMemberPicker`）插在「刷新关系」与「＋新建」之间；字号同 13。
- `ShowMemberPicker()`：没选具体分类（还在 全部/好友）→ `ShowNotice("先在左栏点一个分类（比如你新建的那个），再点「＋拉人」…")`；
  选了就 `BuildMemberPicker(cat)`。
- `BuildMemberPicker(cat)`：一张居中的「把谁拉进「测试」」卡（`MemberCard`，宽 400、带滚动）：
  - 候选 = 认识的人（`_known` ∪ `_nameOf`），按名字排序；没人 → ShowNotice 提示先刷新关系；
  - 每行一个按钮：`名字（关系）` + 状态；不在类里 = 普通底 `＋ 拉进来`，已在 = 强调底 `✓ 已在（点一下移出）`；
  - 点一下 → `ToggleMember`：不在 → `Protocol.CategoryAdd(cat, [{npc_id}], "manual")`；已在 → `Protocol.CategoryRemove(cat, npcId)`；
  - 日志：`[ui] 拉人：把 <id> 加进「测试」（发 category_add）` / `移出（发 category_remove）`。
- `BindNames(_names)`：把 Painter 的 id→名字表按引用接进来（unitID 玩家不认识，卡上要叫名字）。
  `Painter` 构造 `_cats` 后立刻 `_cats.BindNames(_names)`。
- `SetData`（名录帧回来）：若拉人卡开着就 `BuildMemberPicker(_pickFor)` 就地重画 —— 点完立刻能看到 ✓ 已在；
  其余三个浮层（新建/墓碑确认/提示卡）打开时都会 `CloseMemberPicker()`，互斥。

## 验证
- 新 `tests/test_category_member_add.py`（2 条）：
  · C# 契约：`＋拉人` / `PickCat` / `ShowMemberPicker` / `CategoryAdd(cat, items, "manual")` / `CategoryRemove(cat, npcId)` / `BindNames` / `_cats.BindNames(_names)`；
  · 大脑：`category_add("测试", [{npc_id:甲}], "manual")` → 回执「加了 1 人」+ 名录帧里「测试」members=甲。
- 全量 **672 passed**；`dotnet build` 0 错。
  （改的过程中 `test_category_layout` 的 `"380f" not in body` 被我卡片宽度 `380f` 撞了：宽改 `400f` 后绿。）

## 投放（12-19 10:3x，游戏进程 0）
- 大脑未改（仍 `e5bfbe11…` 四处一致，本轮只改 C#）；
- `deploy.py`：`Mods\AIWordBridge.dll`=`49768213…`、官方包 `MOD_DngScv.dll`=`53c51cb1…`（均 280064 B，同源同批）；
  字节池命中 `＋拉人`/`PickCat`/`ShowMemberPicker`/`BindNames`。

## 没验的
真机：进存档 → 点「测试」→ 点「＋拉人」→ 应弹卡列出认识的人；点一个 → 回执「「测试」加了 1 人（现在 1 人）」→ 左栏「测试」下出现该人；再点一下 → 移出。
