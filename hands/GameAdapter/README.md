# GameAdapter —— 外部游戏 API 的唯一入口

**规则**：所有"要猜游戏字段/方法/资源名"的地方都关在这里。业务层和 UI 层**不许**裸调游戏 API。
每个能力都是 **探测 → 降级 → 留痕** 三段，猜错也返回安全默认值，绝不抛穿、绝不崩全局。

## 模板

```csharp
internal static class IconProbe {
    static bool _logged;
    internal static Sprite Get(object propsItem, string itemName) {
        try {
            var sp = Resolve(propsItem);          // ① 探测
            if (!_logged) { _logged = true;
                Log($"[Icon] 首件={itemName} → {(sp!=null?"命中":"降级")}"); } // ③ 留痕
            return sp;
        } catch { return null; }                  // ② 降级：调用方画色块
    }
}
```

## 为什么这样

- 旧项目把"猜图标 API、猜动作类有没有 OnEnd"散在业务/UI 里 → 猜错就是运行期崩、或静默空面板。
- 关进适配层后：猜错只影响这一层，有日志能定位，有兜底不崩。
- 换游戏版本、API 变了，只改这一层。

## 该放这里的东西

- 取物品/角色图标；探配置表字段名；找动作类的方法落点；读游戏世界数据的边界封装。
- 任何"我不确定游戏运行时到底有没有这个成员"的调用。
