# 2026-12-19 快速收放后点不动：Mask 账目早退 + Heal 漏补

## 用户原话

> 「有些时候还是点不动，然后需要重新唤出才行」（视频 `QQ20261219-152653.mp4`，13.1s）

视频抽帧：面板开着，鼠标反复点左侧 NPC 列表「仇人妻子」一行，无响应；15:27:03 收起再唤出。

## 真机日志铁证（Latest.log，GBK 解码）

```
15:26:34.135 [ui] 面板打开
15:26:34.236 [gate] 取键静音已挂 3 条
15:26:34.315 [click] 点击优先补丁已挂 1 条
15:26:34.326 [gate] 已开 Mask 借门控          ← 首开正常
15:26:34.494 [click] postfix 已触发 arg1=Il2CppSystem.Collections.Generic.List<RaycastResult> hits=6
15:26:34.514 [click] postfix 已触发 ... hits=1
15:26:34.524 [click] postfix 已触发 ... hits=1  ← 补丁真跑了、类型对（上一轮修复生效）
15:27:03.564 [ui] 面板收起
15:27:03.564 [gate] 看门狗：Mask 还挂着 → 补一次 CloseUI（第 1 次）
15:27:03.981 [ui] 面板打开                    ← 0.4s 后重开
（此后没有任何 [gate] 已开/复用 Mask、也没有 [click] postfix 日志）
```

## 根因：上一轮（14:3x）修复的漏洞

`WorldInputGate.Hold()` 首行是 `if (_heldName.Length > 0) return;`——14:3x 我加在后面的"核对登记、销旧账重开"逻辑**根本走不到**。

完整链条：

1. 收起时 `Release` 发 CloseUI，但按设计**不销账**（等 Heal 核对登记真摘了才销）。
2. 0.4 秒后重开 → `Hold` 见账还挂着 → 首行直接 return → **没开 Mask**。
3. `Heal` 每帧跑，但旧版见 `Runtime.IsOpen` 就 return → CloseUI 动画把登记摘掉也无人补开。
4. 面板开着却没有 Mask → 游戏世界输入漏回 → 玩家点面板被游戏抢先处理 → "点不动"。
5. 玩家再收起（此时账终于被 Heal 销掉）→ 再唤出 → Hold 正常开户 → 恢复正常。

这正是用户描述的"有时点不动、重新唤出就好"。

附带诊断盲点：`ClickPriority._diag=3` 是全局额度，首开三次就耗尽，重开后即使 postfix 在跑也零日志——无法从日志判断，故本轮一并修。

## 改了什么

1. `csharp/GameAdapter/WorldInputGate.cs`
   - `Hold()`：删掉首行早退；先取 `GetUI` 登记真值，再分三种情况：
     - 账挂着 + 登记还在 → **复用，账保留**（不能销：销了 Heal 就不管，动画摘登记后没人补）；
     - 账空 + 登记还在 → 游戏自己的窗，不重复开也不接管；
     - 账挂着 + 登记已摘 → 销旧账、重新 OpenUI。
   - `Heal()`：面板开着时不再无脑 return，改为核对 `IsLive(_heldName)`；掉了就带 1.2s 节流补开窗，形成闭环。收起时仍按原逻辑补 CloseUI。
2. `csharp/GameAdapter/ClickPriority.cs`
   - `SetOpen(true)` 每次重开重置 `_diag = 3`，真机重开那轮也能看到 `[click] postfix 已触发 arg1=… hits=N`。

## 怎么验

- `dotnet build csharp/AIWord.csproj -c Release`：0 错（4 既有 warning）。
- 重写 `test_mask_reopen_clears_stale_account`：钉住 ① Hold 无早退 ② 按登记真值三分支 ③ 复用分支不销账 ④ Heal 开着时补开且走节流 ⑤ 诊断额度每次重置。另钉住复用分支的代码片段不含 `_heldName = ""`（变异2 第一次没红，补了这条才红）。
- `tests/test_gift_flow.py`：35 passed；全量 **699 passed / 0 failed**。
- 变异四连红并还原：① 恢复早退 ② 复用分支销账 ③ Heal 不补开 ④ 诊断不重置。源码与备份 diff 退出码 0。

## 待真机验

- 快速连按 F7 收放多次（含 0.4s 内快速重开），面板按钮/会话/功能盒都能点。
- 日志出现 `[gate] … 复用上一轮的窗（登记还在，账保留）` 或 `登记已摘但账还挂着 → 销旧账，重新开窗`。
- 若开着时 Mask 被摘：`[gate] 面板开着但 Mask 登记已摘 → 补开窗（防世界输入漏回）`。
- **每次重开**都能看到 `[click] postfix 已触发 arg1=… hits=N`（诊断重置生效）；若还点不动，看 `hits` 数与是否出现「面板命中提到射线最前」——那是下一轮定位依据。
- 详情盖聊天 / 聊天回车 / 数量框回车 / 送礼图标 / 悬浮球都不回退。

## 地盘变化

只改 `csharp/GameAdapter/WorldInputGate.cs`、`csharp/GameAdapter/ClickPriority.cs`、`tests/test_gift_flow.py`、本 journal、协作交接单 §〇/§五。未碰大脑 / npc_gift / session / Painter / GiftPickerPanel。游戏开着（PID 5436），**未投放**——待用户关游戏后 `deploy.py` 双投。

## 投放回执

15:3x 用户「关了」→ 复核进程=0、我改的 C# 文件 mtime 停 15:30（无新并行覆盖；大脑 `hub.py`/`chat_store.py` 15:36-15:37 是商汤线在途）。投放前复验：编译 0 错（4 既有 warning）、全量 699 passed。`py -3 scripts/dev/deploy.py` 双投：`Mods\AIWordBridge.dll` `f1825c1a…`→`2a7a7c4b…`、官方包 `MOD_DngScv.dll` `1e79787f…`→`9d8b0f9c…`（同源）。字节池按 UTF-16LE 核对 `复用上一轮的窗` / `账保留` / `面板开着但` / `补开窗` / `登记已摘但账还挂着` + ASCII `IsLive` / `Hold` 全命中。大脑产物 `b7aa83f9…` 是商汤线 15:36-15:37 自己投的，本轮只跑 C# 的 deploy.py 没碰。零真机，待 Steam 重启按上面清单验收。
