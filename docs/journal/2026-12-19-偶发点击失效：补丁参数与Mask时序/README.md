# 偶发唤出面板点击失效：补丁参数 + Mask 时序（2026-12-19 14:3x）

> 承接 11:5x 预加载那条。用户反馈：不只刚进存档，**游戏过程中也会偶发**唤出面板后点不动，
> 收回再唤出就好。本文记录从真机日志定位到两层根因、修复、验证与投放的全过程。

## 一、现象与判据

用户原话：「哪怕在游戏过程中，也会出现唤出面板后，点击不了聊天界面的现象，
但是收回再唤出就可以正常使用了」。

关键特征：**偶发** + **收回再唤出就好**。这不是稳定复现的几何/坐标问题（那种每次都一样），
指向门控/补丁的**状态机竞态**。

## 二、根因（真机日志实证，非猜）

GBK 解码 `MelonLoader\Latest.log` 14:30–14:34 段：

- 14:30:18 `[click] 点击优先补丁已挂 1 条`
- 14:33:57 `[click] 点击优先补丁已挂 1 条`
- **全会话零条 `[click] 面板命中提到射线最前`**

补丁"已挂"但重排分支从未执行——这是决定性证据。顺藤摸瓜有两层：

### 根因 ①：postfix 参数写法踩了项目已知坑

`ClickPriority.Boost(object[] __args)` —— 项目自己的 `LogWriteProbe.cs:94` 血泪笔记明确记载：

> `object[] __args` 这种写法在 IL2CPP 下会让 Harmony 报 "IL Compile Error"
> （真机 21:56 实测，两条最关键的补丁就是这么挂不上的）。用基类 `Il2CppSystem.Object` 接游戏类型。

即补丁对象创建了、`_patched.Count>0` 所以打了"已挂"，但 Harmony 生成 postfix 包装时 IL 编译失败，
postfix 实际从未被调用。雪上加霜：`Install()` 里 `if (ps.Length != 2) continue;` 只补 2 参重载，
若游戏这版 UGUI 走的是带 predicate 的 3 参 `RaycastAll`，补丁挂的也不是实际调用的那个。

### 根因 ②：Mask 收放时序的账目脱节

面板一打开就借游戏 Mask（`order=10400`）挡世界键，它盖住降层后的聊天面板（`order=1`），
正常情况下靠根因①的重排把我们的射线命中提到最前解点击。

收起时 `WorldInputGate.Release` 发 CloseUI 摘 Mask，但账 `_heldName` 留着等看门狗 `Heal` 核对
游戏登记是否真摘掉（CloseUI 有动画，不是瞬时）。若玩家在动画窗口内又按 F7 唤出（14:34:15.128 收起
→ 14:34:15.562 再开，仅 0.43s），`Hold` 见 `_heldName.Length > 0` 就 `return` 不重开，
而此时游戏那边 CloseUI 正在/已经把 Mask 摘掉 → 这一轮面板开着却**没有任何 Mask 登记**。
看门狗 `Heal` 又因 `Runtime.IsOpen=true` 认为 Mask 是合法持有不去补。于是"半开半关"，
表现为唤出后点不动；再收一次，Mask 彻底摘净、账也销了，重开就正常——正是用户描述。

## 三、修复

### `csharp/GameAdapter/ClickPriority.cs`

- `Boost` 签名：`object[] __args` → `Il2CppSystem.Object __0, Il2CppSystem.Object __1`
  （强类型按位置接，基类接派生实参，绕开 IL Compile Error）。
- 内部 `__1.TryCast<Il2CppSystem.Collections.Generic.List<RaycastResult>>()` 拿命中列表。
- `Install` 去掉 `if (ps.Length != 2) continue;`，2 参/3 参重载都补（两个重载第二个参数都是命中列表，`__1` 都接得到）。
- 头 3 次打 `[click] postfix 已触发 arg1=… hits=N` 诊断日志——下次真机一眼确认 postfix 真跑了。

### `csharp/GameAdapter/WorldInputGate.cs`

`Hold` 复用分支加核对：

- 游戏登记还在（`GetUI` 非空）但账还挂着 → 说明上一轮 CloseUI 已完成，销旧账（`_heldName=""`、`_tries=0`）再走复用；
- 游戏登记已摘但账还挂着 → 销旧账、重新 `OpenUI` 开窗。

这样快速收放时账目始终与游戏实际登记一致。

## 四、验证

- 编译：`dotnet build -c Release` 0 错（4 个既有 warning）。
- 契约：`test_gift_flow.py` 34 passed。改 1 条旧契约（钉强类型接参 + 不许 2 参限制 + TryCast），
  新增 2 条（`test_click_postfix_is_really_invoked_diagnostic`、`test_mask_reopen_clears_stale_account`）。
- 变异三连红并还原：
  1. Boost 签名改回 `object[] __args` → 2 条红；
  2. 恢复 `if (ps.Length != 2) continue;` → 1 条红；
  3. 删掉 Mask 销旧账 → 1 条红。
  还原后 `diff` 与备份一致。
- 全量：694 tests / 13 failed。13 条红**全在并行线** `test_npc_gift.py`(11) + `test_dead_contact.py`(2)，
  证据是 `protocol.py` 14:38 / `npc_gift.py` 14:39 / `session.py` 14:42 仍在编辑（`note_npc(bag=…)`
  新签名 + `EV_NPC_GIFT` 落库中），已登记交接单 §二 P-11，未改别人文件。

## 五、投放

用户「关了」→ 复核进程=0 → `py -3 scripts/dev/deploy.py` 双投：

- `Mods\AIWordBridge.dll`：`4b7f9cb8…` → `6d21f3cc…`
- 官方包 `MOD_DngScv.dll`：`edbe4601…` → `93d3f08f…`（同源）

字节池按 **UTF-16LE** 核对（C# 字符串常量在 DLL 里是 UTF-16LE，`grep -a` 单字节搜不到中文，
别再误判"没命中"）：`postfix 已触发` / `登记已摘但账还挂着` / `销旧账` / `TryCast` 命中，
旧 `Boost(object[] __args)` 签名消失。大脑未改仍 12:27 版 `3ef93028…`。清单未动免重导。

## 六、零真机验收清单（待 Steam 重启）

- [ ] 唤出面板后按钮/会话/功能盒都能点；新日志 `[click] postfix 已触发 arg1=… hits=N` 出现
      （这是重排真跑的判据——本次修复的核心）。
- [ ] 快速连按 F7「收起→唤出」多次，不再出现点不动。
- [ ] 详情浮层仍盖住聊天、打字/回车、悬浮球拖动、送礼图标均不回退。
- 若仍点不动：`[click] postfix 已触发` 里的 `arg1=` 类型与 `hits=` 数是下一轮定位依据
  （确认 `__1` 接到的到底是不是 Il2Cpp List、命中几条）。
