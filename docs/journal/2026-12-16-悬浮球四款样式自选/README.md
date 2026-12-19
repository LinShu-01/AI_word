# 悬浮球改四款写实贴图 + 玩家设置自选，撤销颜色自适应

## 需求（12-16 真机）
用户看了上一轮"配色自适应"后明确：①不要颜色自适应（球跟主题变色）；
②换悬浮球样式，四张概念图（青玉流云/太极阴阳/鎏金竹韵/玄墨侠辅）都要；
③玩家在设置里自选样式。

## 现实约束与定案
四款是写实概念图（浮雕云纹 / 阴阳鱼 / 金箔竹叶 / 行草「辅」字），纯色块画不出来，必须贴图。
真机有两条路，一条死一条活：
- 死路：`Sprite.Create` 程序化贴图 —— 12-15 真机渲染成空白，球整块消失（已栽过）。
- 活路：`ImageConversion.LoadImage(File.ReadAllBytes)` 从磁盘读 PNG —— 头像快照 PortraitCache
  真机天天在跑，验证过。四款图走这条。

## 改动
- `assets/orbs/{jade,taiji,bamboo,fu}.png`：四张概念图用 PIL 按球面裁圆 + 透明边，128×128。
- `csharp/ui/OrbSkin.cs`（新）：四款 key/Label 表、`TryGet` 从 `UserData/AIWord/orbs/` 读盘缓存，
  读不到返回 false 让 Painter 露兜底球；`Normalize/IsValid` 防越界 key。
- `csharp/ui/Painter.cs`：撤销球色自适应（Ball* 改回固定色常量，只做兜底）；
  `BuildBall` 在兜底层之上盖一张 RawImage 贴当前样式贴图（单独 try，读不到不崩），
  贴图层在红点之下、raycastTarget=false（球命中仍走纯数值判定）。
- `csharp/app/Config.cs`：加 `orb_style` 字段（读写 + Patch + 默认落盘）。
- `csharp/ui/MenuPanel.cs`：设置页加"悬浮球样式"四选一（表驱动），`PickOrb` 写配置 + 重建球；
  卡片 SetH 560→600（展开态 652 < PanelH 660）。
- `csharp/app/Runtime.cs`：启动时把贴图目录指到游戏 UserData。
- `scripts/dev/deploy.py`：把四张 PNG 和 DLL 一起投到 `UserData/AIWord/orbs/`（漏投显式警告）。

## 为什么不跟主题走
球是常驻在游戏画面上的东西，主题是聊天框的审美。上一轮跟主题走后用户真机反馈"不搭"，
这次按用户明确要求改回固定贴图、由玩家自己选——配色/气泡色怎么换，球都不变。

## 验证 / 投放
- 契约：`tests/test_orb_ball.py` 撤销旧自适应断言、新增贴图层/兜底/配置链路/部署四款契约；
  全量 623 passed；构建 0 错。
- 变异三连红：球色改回主题派生 / 贴图改程序化 Sprite.Create / 关系栏改回假 null —— 各 1 failed，
  还原后全绿。
- 投放（已关游戏后执行）：`Mods\AIWordBridge.dll`=`db3f9dead2395b740b16784ba515b9bb`、
  官方包=`c2388bc4983f09b75427d9bc238e6370`，与源码产物逐字节一致；产物含 `OrbSkin`/`OrbStyle`/
  `orb_style`/`悬浮球样式已设为`/`RawImage`。
  四张贴图投到 `UserData\AIWord\orbs\`：jade=`1f1eb779…`、taiji=`6f796d6d…`、bamboo=`43aab125…`、fu=`d151ea9b…`。
- 真机验收点：设置页"悬浮球样式"四选一，点哪款球立刻变哪款；换面板/气泡色球不变（撤销自适应）；
  换配色后左侧关系栏还在；球拖动/吸附/点开/行动缩回全部不回退。贴图读不到时露纯色青玉球+辅字兜底。