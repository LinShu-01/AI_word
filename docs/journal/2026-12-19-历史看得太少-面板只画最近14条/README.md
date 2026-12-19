# 2026-12-19 · 「玩家看的历史聊天记录太少」：面板只画最近 14 条 + 「加载更早」插进来也看不见

## 用户原话
> 应该问题不大了，现在优化另一个问题：这玩家看的历史聊天记录太少了

录屏 `QQ20261219-150202.mp4`：顶栏「↑ 上 186 条没显示（面板只留最近 14 条）」，来回翻也只有十几条。

## 根因（两处叠在一起）

1. `csharp/ui/Painter.cs` `Rebuild`：
   ```
   int skip = Math.Max(0, stream.Count - StreamRows);   // StreamRows = 14
   for (int i = skip; i < stream.Count; i++) y = Bubble(stream[i], y, streamNpc) + 8f;
   ```
   —— **不管流里装了多少，永远只画最后 14 个 Block**。而打开会话其实早就取了最近 100 条
   （`_history_frames(nid, 0)` → `hub.history_rows` 默认 limit=100），全被这个窗口截掉。
2. 「加载更早的消息」按钮条件写成 `skip > 0 && more`；点 `LoadEarlier()` 确实往流头 `InsertRange`
   了一页、也 `_dirty` 重建了 —— 可重建时 `skip` 又把刚插进来的整页截掉 → **点了看不出变化**
   （只是头顶「上 N 条没显示」的数字变大）。

## 改法

`csharp/ui/Painter.cs`
- 删 `StreamRows` 常量与 `skip` 窗口 → `for (int i = 0; i < stream.Count; i++) Bubble(...)`：
  流里的全画（内存总量仍由 config `max_blocks`（现 200）在 TakeRender / TakeAppend 收新消息时从头部兜底）；
- 「加载更早的消息」按钮条件 `skip > 0 && more` → **`more`**（库里还有更早的就给入口）；
- `HistoryPage` 60 → **100**；
- 去掉「↑ 上 N 条没显示（面板只留最近 14 条）」这句（没有藏起来的了；`_hint` 只留字体兜底）。

`brain/view/session.py`
- `REQ_HISTORY` 把帧里的 `limit` 传进 `_history_frames(nid, before_seq, limit)` → `hub.history_rows(nid, before, limit)`
  （以前 C# 发 60、大脑一律按默认 100 取，两边各说各的）。

`tests/test_history_window.py`（新 2 条）
- Painter 里不再有 `StreamRows` / 全画循环存在 / `if (more)` 存在 / `HistoryPage = 100`；
- `REQ_HISTORY` 的 limit 透传；老帧缺 limit 仍按 100。

## 验证

- 全量 pytest **699 passed**；`dotnet build -c Release` 0 错（4 个既有 warning）。
- 投放（15:13–15:14，游戏已关）：`Mods\AIWordBridge.dll` `f1825c1a…`（285184 B，与 WorkBuddy 15:1x
  的「选物数量回车」同一份同源构建）、官方包 `1e79787f…`；大脑 `b7aa83f9…`（11136066 B）四处一致。
  字节池：DLL 已无「面板只留最近」、仍有「加载更早的消息」。

## 真机待验

1. 开一位聊得多的 NPC → 直接能往上翻很多条（不再只有 14 条、顶上没「上 N 条没显示」）；
2. 顶上「加载更早的消息」→ 点一页 100 条立刻出现在上面；还有更早的按钮还在，翻完消失；
3. 新收到消息后旧的从顶被 max_blocks 裁（正常滚动窗口）；
4. 切会话 / 头像就绪 / 换主题重建正常。
