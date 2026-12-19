# 赠送功能 · 完整移植（2026-12-17）

## 需求原话
- 「开始完成下一个功能，赠送功能，视频是我在 agent_loop 完成的功能，代码和视觉效果可供参考」
- 用户随后在范围询问中选「完整复刻」：自建选物面板 + 附件随话发出 + 卡片 + NPC 收/拒 + 真实转移（无视距离）+ 撤回/过期 + 原生赠礼旁路。
- 参考：`E:/agent_loop/docs/journal/2026-12-11-赠送选物面板/README.md`、`csharp/UI/{GiftPickerPanel,GiftAttachPreview,GiftCards,PropsIconLoader}.cs`、`csharp/tools/{PropsService,EconomyTool,NativeGiftWatcher,UnitActionHooks}.cs`，录像 `QQ20261216-223951.mp4`。

## 录像取证
- 16.22s / 30fps / 1920×1078。1.6–2.4s 玩家在聊天框底栏点「赠送」；2.8s 会话行出现礼物角标、消息流出现带图标的卡片行；4.4s 游戏内赠礼动作剧情；6.0s 屏幕浮字给赠礼结果；后续聊天里 NPC 针对结果回应。
- 录像没有拍到选物面板本身；面板布局按 agent_loop 参考实现复刻，视觉改用本项目 Theme/UiKit（可读、分层、与主题一致）。

## 交互状态机（先定稿，后写码）

```
[聊天面板开着，选中某位]
    │ 点底栏「赠送」
    ▼
[选物面板]  分类（全部/丹符/秘籍/战备/材料/道具/特殊） + 搜索 + 4×3 宫格翻页
    │ 点格子 +1（不超持有） / 减号 -1 / 数量框「设为数量」 / 清空
    │ 「完成」→ 关闭面板、把草稿挂到输入框上方（附件胶囊，点 × 移除）
    │ 「取消」→ 丢弃草稿、什么也不发
    ▼
[附件待发]  玩家可继续打字配话（允许不打字）
    │ 回车 → 生成 gift_id → player_message{npc_id,text,gifts,gift_id}
    │ 本地立刻落一张「待领取」卡片（意向单：物品仍在背包）
    ▼
[大脑回合]  gifts 拼成只给模型看的舞台指示，要求末尾写 [收下] 或 [婉拒]
    │ 解析标记 → 去掉标记再上屏/落库
    │ 发 gift_resolve{gift_id,accepted} 给双手
    ▼
[C# 收口]  accepted → 按名拆栈真实转给 NPC（无视距离），卡片「已收下」
           declined → 不动背包，卡片「已退回」
           玩家在待领取期点「撤回」→  tombstone 硬拦后续 take，卡片「已撤回」
           游戏日 +3 → 卡片「已过期退回」，同样不转移
```

旁路：玩家自己在游戏原生面板赠送 → Harmony 钩 `UnitActionRoleGive.OnEnd` → `native_gift_done` 帧 → 大脑按引擎结局让 NPC 回应（不重复转移）。

## 关键口径
- **意向单**：待领取期间物品不离开背包；只有 `accepted` 才真转移。撤回/拒收/过期零风险。
- **转移按中文名 + 数量**：`DataProps.DelProps(soleID, count)` 拆栈 → `AddProps` 给对方；失败全量回滚，日志一行 + 玩家可见回执。
- **协议字段单源**：`gifts`/`gift_id`/`gift_resolve`/`native_gift_done` 在 `brain/transport/protocol.py` 与 `csharp/bridge/Protocol.cs` 同名；两侧字面测试钉住。
- **失败可见**：背包空/找不到道具/拆栈失败/未发 gift_id/大脑没回标记 → 都要有系统行 + 可 grep 日志；不许静默。
- **取图探测+降级**：先试 `UIIconTool.CreatePropsIcon`，再查内存 Sprite；都没有就用品质色首字块，绝不用猜测前缀调 `g.res.Load` 毒键。
- **改游戏必主线程**；取图/背包补丁只在 GameAdapter；Harmony 补丁逐个 try 且可 Unpatch。
- **不碰**：球位/吸附/拖动/弹回/四款样式/头像槽/开关补丁宽限/大脑提示词库（另一条线在改）。

## 本轮文件清单（动手前声明见协作交接）
- 新增 `csharp/GameAdapter/{PropsProbe,PropsTransfer,PropsIconLoader,GameDayProbe,NativeGiftWatcher}.cs`
- 新增 `csharp/ui/{GiftPickerPanel,GiftAttachPreview,GiftCards}.cs`
- 改 `csharp/ui/Painter.cs`（功能盒接线 / 附件 / 发帧 / 卡片渲染 / resolve 收口）
- 改 `csharp/bridge/Protocol.cs`、`csharp/app/Runtime.cs`（旁路补丁安装/卸载）
- 改 `brain/transport/protocol.py`、`brain/transport/hub.py`、`brain/view/session.py`
- 新增 `hands/UI/Messages/gift.py`、改注册表
- 新增 `tests/test_gift_flow.py`；改 `docs/features/功能盒与会话列表.md`、`docs/CHANGELOG.md`

## 没验证的（收工时如实写）
- 真机尚未跑：图标取图是否命中、原生赠礼 OnEnd 是否触发、转移 API 参数是否和当前游戏版本一致，都要真机日志裁决。

## 收尾（2026-12-17 09:1x）

### 实现落地
- C#：背包快照/分类/图标探测（`PropsProbe`、`PropsIconLoader`）、选物面板与附件条（`GiftPickerPanel`、`GiftAttachPreview`）、卡片状态机（`GiftCards`）、真实转移（`PropsTransfer`）、游戏日（`GameDayProbe`）、原生赠礼观察（`NativeGiftWatcher`）；`Painter` 接线、`Protocol`/`Block`/`Runtime` 跟上。
- Python：`protocol` 新增 `gift`/`gift_resolve`/`native_gift_done`；`hub` 要求模型在正文末尾写 `[收下]`/`[婉拒]`，解析后从**落库和 history 之前**剥掉；`session` 把原生赠礼的客观结果喂模型；`hands/UI/Messages/gift.py` 画卡片。

### 过程中修正的四个实质问题
1. `model_text` 原来只进函数参数，没进真正喂模型的 history → 赠礼舞台指示和原生结果等于白送。现在 agent 用**临时 history 副本**给模型看，记忆/落库仍只留玩家可见正文。
2. 收/拒标记原来在 `agent.turn` 返回后才剥 → 玩家屏幕干净了，但 history 和库里仍留 `[收下]`。现在归一化放在落库前。
3. 模型失败时 `gift_frames` 被 `return [system_note]` 丢掉 → 卡片永远“待领取”。现在失败也回 `gift_resolve(accepted=false)`。
4. 灵石扣款原写在 `propData`（参考项目确认应在 `unit.data`）；且边遍历 `allProps` 边 `DelProps` 会索引错位。现在改成**先只读规划、再落刀**，并补过期/重复 resolve 墓碑，避免晚到的 accept 二次转移。

### 验证
- `dotnet build -c Release`：**0 error / 4 个既有 warning**。
- `tests/test_gift_flow.py`：**12 passed**；相关记忆/渲染/回合 73 passed；全量 **643 passed**。
- 变异四连红并逐条还原：①去掉落库前剥离标记 → 1 failed；②不给模型 `model_text` → 2 failed；③去掉 C# 过期墓碑 → 1 failed；④灵石扣款打回 `propData` → 1 failed。
- 说明：C# 侧仍是**字面接线测试**；真机路径见下面清单，不能把全绿当真机通过。

### 真机冒烟清单
```
功能：赠送（完整复刻）
验到哪：
  - [ ] 点底栏「赠送」→ 选物面板打开，背包有物品、分类/搜索/翻页/数量可用
  - [ ] 选 2 件点「完成」→ 输入栏上方出现 [礼] 附件条；不打字直接回车也能发
  - [ ] 消息流出现「待领取」卡片 + 左列礼物角标；此时背包数量未变
  - [ ] NPC 回话末尾写 [收下] 且上屏看不到标记 → 背包少 2 件、NPC 多 2 件，卡片「已收下」
  - [ ] 另送一次让 NPC 婉拒（或模型漏写标记）→ 背包不变，卡片「已退回」
  - [ ] 待领取期点「撤回」→ 卡片「已撤回」；之后即使 resolve 到达也不转移
  - [ ] 游戏日 +3 → 卡片「已过期退回」；晚到 accept 不转移
  - [ ] 游戏原生赠礼面板走完 → 出现 `native_gift_done` 日志，NPC 按客观结果回应，不发生第二次转移
  - [ ] 断连时点赠送 → 可见回执“东西还在你包里”，草稿不被清空
没验什么（诚实列出）：
  - 图标是否命中 `UIIconTool.CreatePropsIcon` / 内存 Sprite；最坏只见品质色首字块
  - `UnitActionRoleGive.OnEnd` 在当前游戏版本是否真触发
  - `DelProps/AddProps/CostPropItem/RewardPropMoney` 参数与行为是否和本项目游戏版本一致
  - 混合赠送（灵石 + 道具）部分失败时的回滚是否完整
日志锚点：`[gift] 背包快照`、`[gift] 发出礼物`、`[gift] 决定=`、`[gift] 真实转移完成`、
          `[gift] 原生赠礼收口`、`[gift] 卡片 … →`、`[props] 背包快照失败`
```
