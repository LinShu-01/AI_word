# 2026-12-19 · 「拉不进去」：拉人卡里 ✓ 已在，左栏选「测试」却没人

## 用户原话
> 拉不进去

录屏（QQ20261219-105847.mp4）：选「测试」→ 点「＋拉人」弹卡 → 里面写着 上官云梦（道侣）✓ 已在、
上官惜雪（道侣）✓ 已在、仇人妻子 ✓ 已在，其余是 ＋ 拉进来。点了加/移出，回执也有
（「已把 Qcqv1B 从「测试」移出…」）——**但左栏「测试」下面的会话列一直是空的**（只有「(系统)」）。

## 根因
`CategoryFilter.Keep(npcId)` 判「这个人在不在当前选中的分类」用的是：

```csharp
return _memberOf.ContainsKey(npcId) && _memberOf[npcId] == _selected;
```

而 `_memberOf` 是 `SetData` 时「多归取第一个」填的：一个人同时在「道侣」和「测试」里，
它记的是**先遍历到的那个**（道侣在内置序里靠前）→ `_memberOf[他] == "道侣"`，
选「测试」时 `Keep` 全判 false → 左栏一个人都不显示。所以看着像"拉不进去"（其实加进去了，
拉人卡上的 ✓ 已在 也是对的，只是列表把它滤掉了）。

## 修（`csharp/ui/CategoryFilter.cs`）
`Keep()` 改成查**这个分类自己的成员表**（`InCategory(_selected, npcId)`——上一轮拉人卡就用它）；
`_memberOf` 只留给「好友」= 任一分类成员 的判据用（注释改口径）。
测试：`tests/test_category_member_add.py::test_filter_uses_real_membership_not_first_category_map`。

## 验证 / 投放（12-19 11:1x，游戏进程 0）
- `dotnet build` 0 错；全量 **674 passed**；
- `deploy.py` → `Mods\AIWordBridge.dll`=`a241ee4e…`、官方包 `MOD_DngScv.dll`=`fd3b5dec…`（280064 B 左右，同源）；
- 大脑未改（`099e4edf…` 四处一致）。
- （修的时候我第一版把旧式 `_memberOf[npcId] == _selected` 写进了注释，被自己的契约测试抓住 → 注释改措辞后绿。）

## 没验的
真机：进存档 → 选「测试」→ 左栏应出现刚拉进来的那几位（不再是空的）；点「＋拉人」里他们的行是 ✓ 已在。
