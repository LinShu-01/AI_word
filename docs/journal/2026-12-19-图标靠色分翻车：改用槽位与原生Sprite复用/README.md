# 图标靠颜色分翻车 → 改用图标槽位 + 原生 Sprite 复用（2026-12-19 11:0x）

## 前情
上一轮（10:1x）把"全黑图标"改成"按颜色桶评分挑候选"，投放后用户真机反馈：**发出去的图标还是对不上**——卡片里灵石是红色火焰图，选物面板里灵石是蓝色水晶球。

## 用户两句关键质疑（直接改变了方向）
1. 「你究竟是靠什么分的？」→ 靠色桶。承认这是错判据（下面有铁证）。
2. 「不能靠颜色分啊，会混乱，而且图标这东西不能再次利用吗？」→ 点破正解：**图标应复用游戏现成的，不该自己裁图猜颜色**。

## 真机日志铁证（GBK 编码，用 gbk 解码 Latest.log）
每个道具的原生控件都有 6 个候选，跨 12 个道具对比：

| 候选 | rect | 色桶 | 跨道具 | 真身 |
|---|---|---|---|---|
| `G:imgBG1` | 63x62 | 1 | 恒定 | 黑底 |
| `G:imgIcon1` | **78x66** | **62** | **恒定** | 共用装饰（选中态/品质底），不是任何道具的图标 |
| `G:imgIcon2` | 各道具不同(64x76/65x65/60x60/62x47…) | 44~117 | 变化 | **各道具真图标** |
| `G:imgBG` | 62x61 | 1 | 恒定 | 黑底 |
| `Image:Focal` ×2 | 64x64 | 39 | 恒定 | 选中光晕 |

**为什么色桶翻车**：共用装饰 `imgIcon1` 色桶=62，比多数真图（44~50）还高 → 按色桶挑，12 件里 **9 件选中它**、落盘成同一张红色火焰图（md5 `935ee613`）；只有华夏仙果(113桶)/异界卷轴(117桶)/灵石(63桶)因色桶碰巧超过 62 才选中真图 `imgIcon2`（华夏仙果那张桃子 PNG `cc2c12b5` 是对的）。这是"用众数当标准"的经典错误——颜色和道具没有一一对应关系，颜色只碰巧能区分黑底(1桶)。

## 修法（本次）
判据从"颜色定生死"换成**槽位优先 + 原生 Sprite 复用**：

### A. 不靠颜色，靠图标槽 rank（`PickIcon`）
- rank 3 = 名字含 `icon2`（真图槽，实测就是 `G:imgIcon2`）
- rank 2 = 含 `icon`（其它图标槽）
- rank 1 = 含 `item`/`props`
- rank 0 = 未知兜底
- `bg`/`focal`/`frame`/`mask`/`border` 装饰槽**直接排除**
- 比较：先比 rank，同级才比色桶。恒定 62 的共用图 rank=2，真图 imgIcon2 rank=3，无论颜色都胜出。
- 色桶函数 `ColorBuckets` 保留，但降级为"同级内的次级裁决 + 日志诊断"，不再主导。

### B. 再次利用：原生 Sprite 注册 `_live`，卡片直接复用
- 新增 `private static readonly Dictionary<string,Sprite> _live`，按图标键索引。
- 选物面板渲染时（`Remember`）把挑中的真 Sprite 通过 `PickIcon(..., out Sprite live)` 带出，`_live[icon] = live`。
- `Reset()` **不清 `_live`**（以前 `_cache.Clear()` 每次开选物面板都清，正是"复用不了"的障碍）；只清 `_cache`/`_byName`。
- 卡片 `ByIcon` 优先查 `_live` → 同进程直接返回游戏原生 Sprite，**零裁切、零色偏、零磁盘往返**。
- 磁盘 PNG 仍是跨会话/重启兜底；`_saved` 也不被 Reset 清。

### C. 保留上一轮正确的部分
- 落盘段无 `File.Exists` 早退（坏图被覆盖）；`ByIcon` 读盘的 `File.Exists` 合法。
- 裁切统一 `CropTexture(Texture,Rect)`，Image.sprite.texture / RawImage.texture 共用，不向下转型。

## 验证
- 编译 0 错（4 既有 warning）。
- 图标相关 4 条契约单跑全绿。
- 契约改写：`test_gift_icon_reuses_live_sprite_and_ranks_slot_not_color` 钉住 rank 优先/`_live` 注册/`Reset` 不清/ByIcon 优先/装饰排除/无早退。
- **变异两连红并还原**：①去掉 `_live` 复用 → 红；②判据改回纯色桶 → 红。
- 全量 `674 tests / 1 failed`：唯一红是并行线的 `test_category_member_add`（见交接单 P-10），与图标无关；其后两文件 mtime 11:05~11:06 证明是并行线在途编辑，已登记待认领，不顺手改。

## 状态与遗留
- 状态：**代码完成待投放**（或投放后补记）。游戏 11:01 已 `GAME_CLOSED`。
- 真机验收：①重开选物面板→送礼，卡片图标=选物面板同款真图（灵石应是蓝色水晶球，不是红色火焰）；
  ②日志 `[gift] 图标候选 … 槽=3 色桶=N`（真图槽）+ `[gift] 图标落盘 … +真Sprite已注册`；
  ③历史回放同图标也正确（`_live` 同进程命中）；④重启游戏后走磁盘 PNG，仍是正确图（md5 不再 `935ee613`）。
- 若新控件结构变了（imgIcon2 不存在），rank 兜底会退到含 icon 的槽；按 `槽=` 日志继续校准。

## 地盘
`csharp/GameAdapter/PropsIconLoader.cs`、`tests/test_gift_flow.py`、本 journal、CHANGELOG、协作交接单（含 P-10 转交）。未碰大脑/商汤/CategoryFilter。
