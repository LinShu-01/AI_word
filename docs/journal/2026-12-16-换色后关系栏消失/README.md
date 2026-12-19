# 换色后左侧关系（分类）栏消失

## 现象（真机 13:20 视频 QQ20261216-132009.mp4）
换面板配色 / 气泡色后，聊天面板最左侧的「关系分类竖栏」（好友/道侣/宗门/…那一条）没了，
只剩会话列表和消息区。换色前后对比：设置打开前左栏在、关掉设置换色后左栏不见。

## 根因（已定位，非猜测）
`Restyle()` 换色 = 销毁整个 canvas 再 `Build()`：
```
Destroy(canvasGo);   // Unity Destroy 延迟到帧末，同帧内旧对象引用仍有效
Build() → BuildSidebar() → _cats.Attach(newPanel, ...)
```
`CategoryFilter.Attach()` 第一行守卫 `if (_rail != null) return;`
——旧 `_rail` 是**同一帧刚 Destroy、延迟到帧末才失效**的对象，此刻 `!= null` 仍为真，
于是 Attach 直接 return，**新画布的分类栏没建**。帧末旧 canvas 真销毁后 `CatRail` 一起没，
左栏就空了。MenuPanel.Attach 没这问题（每次全量重置字段，没有早退），所以只有关系栏中招。

## 修法
- `CategoryFilter.Attach()`：判据从 `_rail != null` 改为"旧 rail 是否还挂在**本次传进来的 panel** 上"。
  同画布重复 Attach 才 return；换画布（旧 rail 的 parent 不是新 panel）必须重挂。
  用 `ReferenceEquals` 比 parent，避开 Unity 延迟销毁的假 null。
- 配套清掉浮层引用（新建/确认/提示卡），否则换色后点浮层会操作已销毁对象。

## 验证 / 投放
- 契约：`tests/test_category_layout.py` 钉住"换画布必重挂"（`ReferenceEquals(_rail.parent, panel)`），
  断言旧的 `if (_rail != null) return;` 字面不许回来；变异验证：改回旧判据即红。
- 全量 623 passed；构建 0 错（4 个既有警告无关）。
- 投放：随本轮「四款球样式」一起双投（同一批 DLL）。详见下方 CHANGELOG 与本轮日志。
