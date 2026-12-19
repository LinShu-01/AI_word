# 2026-12-18 · 送礼卡片的物品图标

## 用户原话
> 我送出去的物品也没有图标，加一个

指聊天流里那张**礼物卡片**：只有「赠送：双桂草×1」文字 + 状态字，没有物品图标。
选物面板本身是有图标的（原生 UIIconTool / 内存 Sprite / 品质色首字三级降级），但送出去后卡片上没有。

## 根因（链路实证）
图标信息在整条链上被丢光：

1. `GiftPickerPanel.ToJson()` 每条只输出 `{item_name, count}` —— **没带 icon 键/品质**。
2. 大脑 `gift.py` 渲染器把 gifts 原样塞进 card 的 `items`，字段只有 item_name/count/name。
3. C# `Block.From` 解析 items 成 `Item{Name,Count}` —— 没有 Icon/Grade 字段。
4. `Painter.Bubble()` 的 `Role=="card"` 分支只画文字行（`Line()` 拼 Label）+ 状态字 + 撤回按钮 —— 完全没画图标。

图标是游戏运行时资源（Sprite / UIIconTool），大脑（Python）不持游戏对象，所以**只能传字符串键**，到 C# 侧再查资源。

## 方案（选这条的理由）
**明细带图标键 + 品质，C# 侧按现有三级降级取图**（复用 `PropsIconLoader`，不新造图标系统）：

1. `GiftPickerPanel.ToJson()`：每条加 `icon`（从 `PropsItem.icon` 反射读的原始字符串）+ `grade`。
   - `Pick` 已持有 `PropsItem`、`Grade`，取得到。
2. 大脑不用改：`gift.py` 把 gifts 原样透传，`Block.to_wire()` 的 items 是 dict 原样带过去，icon/grade 自动到达 C#。
3. C# `Block.Item` 加 `Icon`、`Grade` 字段，`Block.From` 解析 `icon`/`grade`。
4. `PropsIconLoader` 暴露 `IconOf(propsItem)`（读 icon 字符串，供 ToJson 用）—— 或从已有的私有逻辑提一个公开薄封装。
5. `Painter.Bubble()` 的 card 分支：在气泡里画一个 56×56 图标槽，先按 icon 键查内存 Sprite（已有 `Get` 是按 name 缓存 + `Lookup(icon)` 私有），失败退品质色首字块。
   - 卡片是静态展示，原生 UIIconTool 那套运行时控件不适合（会在重建/回放时丢），这里走「内存 Sprite → 品质色首字」两级即可。

## 为什么不用原生 UIIconTool
游戏 `UIIconTool.CreatePropsIcon` 造的是运行时 UI 控件，绑定到道具对象；卡片会随聊天流反复重建、还要从历史回放，控件留不住。选物面板能用是因为它持有 `Props` 引用且即时渲染。卡片只存字符串键，取内存里的 Sprite 最稳。

## 交互
无状态机变化。纯视觉：卡片多一个图标槽，不影响收/拒/撤回/追认/过期逻辑，不影响背包转移。

## 实现记录（21:1x 完成）
按方案落地，四处改动 + 一处追认补齐：
1. `GiftPickerPanel.ToJson()`：每条加 `icon`（`PropsIconLoader.IconKey(p.PropsItem)` 反射读道具 icon 字符串）+ `grade`。
2. 大脑未改：`gift.py` 把 gifts 原样塞进 card.items，`Block.to_wire()` 用 asdict 保留 dict 全字段，icon/grade 自动透传。
3. `Block.Item` 加 `Icon`/`Grade`，`Block.From` 解析 `icon`/`grade`。
4. `PropsIconLoader` 加 `IconKey(propsItem)`（对外读键）+ `ByIcon(icon)`（按字符串查内存 Sprite，复用已有 `EnsureIndex/Lookup`）；`Get()` 内部改用 IconKey，逻辑不变。
5. `Painter.Bubble()` card 分支：气泡高度提前加图标行（`GiftIconH=40` + 6），`DrawGiftIcons()` 在文字下方画一排方块（品质色底 + 首字，Sprite 命中则盖图），最多 `GiftIconMax=6` 个。追认帧 `RememberReturned` 反推明细也带 icon/grade。

## 验证
- C# `dotnet build -c Release`：0 error / 4 个既有 warning。
- 新增契约测试 2 条（图标全链路四段 + 追认带图标）；`test_gift_flow.py` **21 passed**；全量 **652 passed**。
- 变异三连红并还原：① ToJson 去 icon；② Block 去 Icon 解析；③ 删掉卡片图标绘制调用——对应测试均变红。
- 注：字面接线测试只能防"改漏了"，图标真机能不能命中内存 Sprite 仍须真机日志裁决。

## 没验证的（真机冒烟清单）
- 送出去的礼物卡片确实显示物品图标（不是色块首字兜底）——看 `[gift] 图标探测` 日志命中 Sprite 还是降级。
- 历史回放（重开游戏读库）的礼物卡片也有图标 —— 图标键存在消息明细里，不依赖内存道具对象。
- 同名多次赠送图标一致；换主题后图标不被主题色覆盖（品质色底用 Surface→Accent 派生，会随主题变，图标本身不变）。
- 一行最多 6 个图标，超过 6 种的礼物只画前 6 个（文字仍列全）——确认可接受。
