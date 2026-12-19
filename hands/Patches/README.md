# Patches —— Harmony 补丁，逐个隔离

**规则**：一个补丁失败，绝不能连带其它补丁和整个启动崩。

## 反面教材（旧项目真机事故）

给 `UnitActionRoleChat` 打 `OnEnd` 补丁，但该类**只有 `OnEndCall`、没有 `OnEnd`** →
`PatchAll` 抛 `Undefined target method` → `ModMain.Init` 中断 → HUD / 通讯录 / 快捷键全没。
一处坏补丁，拖垮整个 mod。

## 正确做法

```csharp
foreach (var p in patchJobs) {
    try {
        // 打补丁前先确认目标方法存在（不存在就跳过并记日志，别抛）
        if (p.Original == null) { Log($"[Patch] 跳过：目标方法不存在 {p.Owner}.{p.Method}"); continue; }
        harmony.Patch(p.Original, prefix: p.Prefix, postfix: p.Postfix);
    } catch (Exception e) {
        Log($"[Patch] 失败但不致命：{p.Owner}.{p.Method} —— {e.Message}");  // 隔离，继续下一个
    }
}
```

## 要点

- **每个补丁独立 try**；失败只记日志，不影响其它补丁和初始化。
- **patch 前校验方法存在**（反射确认），别按名字硬 patch 一个可能不存在的方法。
- 有些动作类没有 `OnEnd`（Attack / StealItem），落点在别处（战斗结算 / StealEnd）——不确定就先探。
- 一个补丁一个文件，命名清楚（`GiveHook.cs` / `DrillHook.cs`），别堆一个巨型 Patches.cs。
