# 导入游戏关系修复 + 竖栏字体溢出（2026-12-13）

## 一、真机两问题

用户截图（14:09）反馈：
1. 竖栏「导入游戏关系」文字冲出边框；
2. 点「导入游戏关系」无反应。

## 二、查链结论（不是缺爬取能力）

用户怀疑"项目原本没做实时爬取人物关系"。**否**——截图左栏那三人（逍遥散仙/仇人妻子/步思菱）
就是 `NpcProbe.Collect()` 从游戏关系簿实时爬出来的，每 15s 扫一次。链路：

```
NpcProbe 采集(关系中文名+好感) → npc_list 帧 → 大脑并表 → contacts 帧回显 → Painter.TakeContacts → SetKnown
                                                                                          ↓
                                                         点导入 → ImportFromGame 按关系中文名映射 → category_import 帧 → 落盘
```

断点在 `ImportFromGame`：只认 6 种正式关系中文名，**好友/仇人/未收录枚举全跳过** →
`byCat.Count==0` → 只写日志、**面板零提示** → 玩家看到"点了没反应"。
`%LOCALAPPDATA%\AI_word\categories` 目录为空，印证从没成功落盘。

对照 linshu-fix 原始 `ContactCategoryCore.CategoriesOf(relCn, intim)`：
仇人靠 `intim<0`（仇人簿成员 `GetRelation` 多为 None），AI_word 移植时丢了这条判据。

## 三、改法

1. **字体**：文案「导入游戏关系」→「导入关系」（4 字），字号 15→13，竖栏 88px 装得下。
2. **仇人判据**：`NpcRef` 加 `Intim` 字段；`NpcProbe` 采集时读 `玩家.relationData.GetIntim(对方)`——
   方向铁律：viewer=玩家（与 `NpcFacts.Attitude` 读"对方对玩家"相反，两者不可合并）。
   拿不到当 0、绝不抛。随 `npc_list` 上报。
3. **纯 C# 喂数**：好感不绕大脑 `contacts` 帧（那帧只回 id/name/relation，会丢 intim），
   `Painter.TryScanNpcs` 采集后直接 `SetKnown` + `SetIntim` 喂 CategoryFilter。
   `SetIntim` 每轮全量对齐、清掉不在名单里的陈旧键（换档不残留）。
4. **多分类**：`CategoriesOf(rel, intim)` 镜像原始实现——正式关系 1 类 + 负好感仇人 1 类，可并存。
5. **可见回执**：候选 0 时弹 `ShowNotice` 提示卡（"这几位都不是正式关系…"），三浮层互斥。
   不借大脑 `system_note`（那是大脑→双手方向，C# 不能自造），不发假导入帧污染名录。

## 四、验证

- 主工程 + harness `dotnet build -c Release` **0 警 0 错**；harness `--selftest` 27 项 0 失败；
- 全量 pytest **279 passed**（274 基线 + 本轮 5 条契约）；
- 变异三轮全红：删仇人判据 / 删可见提示 / 删好感上报 → 每次 rc=1，复原后全绿；
- **未投放、零真机**——改完游戏仍开着（用户截图在存档里），按纪律等关游戏再 `pack_mod.py`；
  **本轮无 brain/*.py 改动、不用重打大脑 exe、不用重新导入**（`intim` 字段大脑天然忽略）。

## 五、真机待验（投放后）

1. 竖栏「导入关系」4 字不溢出边框；
2. 点「导入游戏关系」（真机按钮文案已是「导入关系」）能真落盘到 categories.json；
3. 仇人簿成员（负好感）被导进「仇人」类；
4. 正式关系（道侣/亲人/结义/师傅/徒弟）仍正确归类；
5. 候选为 0 时弹提示卡、点「知道了」能关；
6. 换存档后上一档的人不残留在导入候选里。
