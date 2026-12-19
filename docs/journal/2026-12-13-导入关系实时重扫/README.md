# 导入关系改「点击即实时重扫」+ 修换真身根因（2026-12-13）

## 现象
玩家第二张图是游戏原生「亲属关系」树——一大片人（父亲、母亲、师父、妻子、结义…），
但 AI_word 通讯录只有 3 人（逍遥散仙/仇人妻子/步思菱），点「导入关系」只进 1 位
（`categories/TruSly.json` 的「仇人」仅 Qcqv1B），聊天区刷「新拉 0 人 / 跳过 1 位（已在册）」。
用户诉求原话：「关系需要动态检测，点导入关系的时候其实就是重新检测世界人物关系」。

## 根因（反编实锤，非猜测）
查 `reference/decomp_tmp/built_types.txt`（游戏本体反编），官方自己怎么枚举关系人：
- `UnitNames()`（2168 行）：把关系容器 `parent/lover/master…` 里的 unitID 换成真身/真名，
  用的是 **`g.world.unit.GetUnit(text, true)` 双参**（同文件 78/767/1055/1231/1493/2205/2584/2899
  行全是双参）。第二参 `true` = 按 unitID 精确查。
- `FriendNames()`（2223 行）：好友簿用 **`GetIntimUnitData(true, false)`**（第一参 true=含隐藏单位）。

而 `NpcProbe` 旧版：
- 换真身用单参 `Call(unitMgr, "GetUnit", id)`——IL2CPP 反射在有重载时匹配不到双参那一个，
  → 容器里的父母/师父/道侣全换不回真身，被计进 `tal.Dead` 当「死者」丢弃。
  只剩好友/仇人簿（直接给单位对象、不需换真身）那 3 位进得来——正好对上真机现象。
- 好友簿用 `(false, false)`，隐藏单位漏掉。

排除项（都核对过、不是根因）：
- 数据源与 agent_loop **完全一致**（①②关系十容器、②好友簿、③仇人簿、④关系记录簿，字段名/bool/方向逐行对过）；
- `RelationNetwork.cs:2878` 注释实锤「游戏亲族树用的就是玩家簿」，所以原生界面那批人确实在
  `relationData` 里，和 AI_word 读的是同一份；
- agent_loop 用单参 `GetUnit(id)` 也能采到，是因为它**编译期直连**（`g.world.unit` 强类型），
  不走反射重载匹配——差异在「反射 vs 直连」，不在数据源、不在缓存。

## 改了什么
1. `csharp/GameAdapter/NpcProbe.cs`
   - 新增 `ResolveUnit`：双参 `GetUnit(id, true)` 优先、单参兜底。容器与关系记录簿两路统一走 `Resolve`。
   - 好友簿 `GetIntimUnitData(true, false)`（含隐藏单位，与游戏本体同款）。
   - 诊断日志加「容器 id N / 换真身失败 M」分母：真机一次就能看出重载是否还匹配不上。
2. `csharp/ui/Painter.cs`
   - 把 `TryScanNpcs` 的采集体抽成 `ScanNow()`（返回采到的人数，喂左栏+分类+上报大脑）。
   - 构造时把 `ScanNow` 注入给 `CategoryFilter` 作为重扫回调。定时扫描仍走 15 秒节流。
3. `csharp/ui/CategoryFilter.cs`
   - 构造新增 `Func<int> _rescan`。`ImportFromGame` 开头先强制 `_rescan()`（不受节流），
     再用最新采集算候选——**点导入 = 实时重扫世界关系**，不吃旧缓存。
   - 可见回执带「重扫采到 N 位 / 导入几类几人」；世界没就绪时明说，不假装扫到 0 人。

## 验证
- 主工程 + harness 编译 0 警 0 错；harness `--selftest` 27 项 0 失败
- 全量 pytest **291 passed**（原 282 + 提示线 3 + 本轮 5 等）
- 变异三轮全红：双参退回单参 / 删强制重扫 / 好友簿退回 false → 每次测试都失败，复原后全绿
- 新增 `tests/test_relation_rescan_fix.py`（5 条）

## 真机待验（投放后）
1. 点「导入关系」后聊天区/提示卡出现「已重扫世界关系…」回执（证明走了实时重扫）
2. 左栏人数明显变多——游戏亲属树里的人（父母/师父/妻子…）能进来
3. 真机日志 `[npc] 采集 N 人（容器 id X、换真身失败 Y…）`：Y 应远小于修复前、采集数上升
4. 若 Y 仍≈X（换真身仍失败）→ 说明双参也匹配不上，下一轮按诊断号继续调重载，别再猜
5. 换存档不残留、候选 0 提示卡、竖栏配色重建仍在（回归上一轮）

## 投放注意
提示线 14:4x 改了 `brain/*.py`（模组情报动态重扫）尚未投放；本轮必须
**`pack_brain.py` → `pack_mod.py` 两步**，否则它的改动进不了运行的大脑。
