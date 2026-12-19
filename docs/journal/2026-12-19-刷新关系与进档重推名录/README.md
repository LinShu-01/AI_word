# 2026-12-19 · 「导入关系」→「刷新关系」+ 进存档后分类里没人（要再点一次才回来）

## 用户原话
> 现在完善关系分类功能，请你把导入关系更改为刷新关系，功能顾名思义，就是捕获实时关系然后刷新，
> 而且我发现了了一个bug每次玩家进入存档之后，上次游玩的关系（已经分好了的），这次需要重新导入关系，每个分类才有npc

截图（左栏红圈）：好友/道侣/亲人/结义/师傅/徒弟/仇人 都在，但"好友"筛选下只有一位——上次分好的
道侣/师傅等分类里没有人，要点一次「导入关系」才回来。

## 一、改名：导入关系 → 刷新关系

`csharp/ui/CategoryFilter.cs`
- 按钮文案 `"导入关系"` → `"刷新关系"`（仍是 4 字，`impLabel.fontSize = 13` 不变，竖栏 88px 放得下）；
- 文案/日志跟着改：`[ui] 刷新关系：已实时重扫，采到 N 位…`、`[ui] 分类刷新：候选为 0…`、
  `[ui] 分类刷新：重扫 N 位，发了 …`、提示卡「…刷新 N 位到 M 个分类」、
  「还没进到存档里——进存档后再点刷新」；
- 注释里的「导入关系」一并改口径（方法名 `ImportFromGame` / 帧名 `category_import` 不动，内部名）。

`brain/transport/hub.py`：`category_import` 的系统回执 `「{name}」导入：新拉 N 人` → `「{name}」刷新：新拉 N 人`。

功能本体不变——它本来就是「点一下 = 先 `_rescan()` 强制实时重扫世界关系（不吃 15 秒缓存），
再按最新关系算每类候选 → 逐类发 import」；改名只是让它叫得像它做的事。

## 二、进存档后分类里没人（要再点一次刷新）

### 根因
- `ViewSession.boot()` 在**连上那一瞬**就推了一份 `categories_frame` —— 那时 hub 还没绑档，
  `categories.world = "unknown"`，读的是 `categories/unknown.json` → 各分类全是空成员。
- 进存档那一下：`npc_list`（带 world）→ `_maybe_reset_world` → `hub.bind_world(world)` →
  `categories.set_world(world)`（换到这一档的 categories.json）→ **但没有任何人把新名录再推给界面**。
- 读档（`EV_LOAD_HAPPENED`）那条路同样：`hub.bind_world` 已 `set_world`，但也不发名录帧。

→ C# `CategoryFilter` 栈里一直是 boot 时那份空名录。直到玩家点一次「刷新关系」，
   `category_import` 的回执里带着 `categories_frame`（此刻已是正确档的名录）才回来。
   这就是「每次进存档后要重新导入一次，每个分类才有 NPC」。

### 修（`brain/view/session.py`）
- `_maybe_reset_world()` 改为**返回要补发的帧**：三处绑完档（首次上报 / 大脑重连 / 换档）都
  `extra.append(self._hub.categories_frame())`；
- `_sync_known()`：`extra = self._maybe_reset_world(frame)`，两个 return 都改成 `extra + self._emit_contacts()`；
- `EV_LOAD_HAPPENED` 分支末尾（`hub.handle` 之后）补 `send([self._hub.categories_frame()])`
  —— 读档可能换了档/回到旧存档，名录要跟着回去。

## 验证
- 新增 3 条（`tests/test_categories_wiring.py`）：
  · `test_entering_a_save_pushes_that_worlds_category_roster` —— world 文件里已有「道侣: xlAnX5」，
    重开（world 空）后 `npc_list(world)` 回来的帧里必须有一份 EV_CATEGORIES，且道侣成员是 xlAnX5；
  · `test_switching_world_pushes_the_new_worlds_roster` —— w1→w2 换档要推 w2 的名录（上一档的自建类不残）；
  · `test_load_happened_repushes_category_roster` —— EV_LOAD_HAPPENED 也重推。
- 改文案契约：`test_category_import_fix.py` 的 `'"导入关系"' in body` → `'"刷新关系"'`（且旧的「导入」字样不许再出现在按钮上）。
- 全量 **670 passed**；`dotnet build` 0 错。

## 投放（12-19 10:1x，游戏进程 0）
- 大脑 `e5bfbe11…`（11127525 B）四处一致（dist / dist包 / 官方包 / `Mods`）；
- `deploy.py`：`Mods\AIWordBridge.dll`=`69db0cb4…`、官方包 `MOD_DngScv.dll`=`558a418e…`（均 276480 B，
  同源同批，含 WorkBuddy 10:1x 前已投的图标/两全/ClickPriority 改动 + 本轮的「刷新关系」）；
- DLL 字节池命中 `刷新关系`；冒烟 OK。

## 没验的
真机：进存档后面板左栏点「道侣」等分类应直接有人（不必再点刷新）；按钮写「刷新关系」；点它仍是
实时重扫并给「已重扫世界关系（采到 N 位），刷新 M 位到 K 个分类」回执。
