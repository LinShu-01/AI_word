# 送礼卡片图标全黑 —— 抠到了共用黑底而非真图标（2026-12-19 10:0x）

## 现象
真机截图：选物面板里图标是彩色真图（丹药、灵石、卷轴…），但**送出后聊天卡片里的图标是一团黑影**。
用户原话：「这个图标不对，这些图标才是对的」（图1=卡片黑块，图2=选物面板真图）。

## 证据（先量后改，不猜）
1. `UserData/AIWord/gift_icons/` 里 12 张 PNG —— **md5 完全相同**（`59626d30…`），尺寸全 96×96、全 4823 B。
2. 逐像素量化：不透明像素 47.4%，**颜色桶数 = 1（纯黑）**。即落盘的压根不是各道具图标，是同一张黑色块。
3. hex 文件名解出来正是「六品蓄力丹/灵石/…」这些道具名——键是对的，**错在抠图那一步**，不是落盘/读盘的键链路。
4. 选物面板图标正确，因为它直接用 `UIIconTool.CreatePropsIcon` 的原生控件渲染（`c.Native`），没走落盘；
   卡片走的是「选物瞬间抠图落盘 → 卡片按 icon 键读盘」，只有这条链坏。

## 根因
`PropsIconLoader.Remember()` 抠图时：
```csharp
var imgs = native.GetComponentsInChildren<Image>(true);
for (...) if (im.sprite != null) { sp = im.sprite; break; }  // ← 取第一个
```
原生控件里第一个有 sprite 的 `Image` 是**共用的品质底/背景**（纯黑），不是各自的真图标。
12 个道具共用这张黑底 → 12 张 PNG 一模一样、全黑。

两个加重因素：
- **File.Exists 早退**：`if (File.Exists(file) && Length>0) return;` —— 就算修好抠图，磁盘上的坏 PNG 也不会被覆盖，重启后照样黑。
- Blit 方向曾被怀疑（`ImageInput.cs` 注释提到 `_MainTex_TexelSize.y`），但 `PortraitCache` 的 `BlitToSmall` 用同一 `Graphics.Blit(src,tmp,scale,off)` 重载已逐像素实证可用，故裁法本身无罪，问题在「取的图」。

## 修法（本次）
`csharp/GameAdapter/PropsIconLoader.cs`：
1. `Remember()` 不再取第一个 Image，改调 `PickIcon()`：遍历原生控件下
   **Image.sprite / Image.overrideSprite / RawImage.texture** 三类候选（真图可能挂任一 Graphic），
   逐个 `CropTexture` 裁成 96²，按 `ColorBuckets` 评分取最像真图的：
   - 评分 = 不透明像素的颜色桶数(各通道高3位→512桶)×1000 + 覆盖率×1000
   - 纯黑底 = 1桶×1000 + 47% ≈ 1473；彩色真图几十桶 → 远超
   - 输掉的临时纹理立即 `Destroy`，不留内存垃圾
2. 每个候选打 `[gift] 图标候选 … 色桶=N` 日志——纯色块肉眼可辨，下次真机一眼定位。
3. **去掉 File.Exists 早退**：坏 PNG 被覆盖写（`_saved` 已保证每键每进程只落一次）。
   `ByIcon` 读盘路径的 `File.Exists` 保留（合法）。
4. `CropSprite(Sprite)` → `CropTexture(Texture, Rect)`：Blit 形参是声明基类 `Texture`，
   `Image.sprite.texture` 与 `RawImage.texture` 共用一条裁切路；不向下转型（PortraitCache 铁律）。

## 验证
- 编译 0 错 / 4 既有 warning。
- 全量 `py -3 -m pytest tests -q` 全绿（进度 100% 无 F/E；exit=1 是 safe-delete 钩子非测试失败）。
- 契约：改 1 条（`Rect r = sp.rect` → `CropTexture(Texture src, Rect r)`）、新增 1 条
  `test_gift_icon_picks_colorful_sprite_not_shared_black_plate`（钉住多候选遍历/色桶评分/RawImage 覆盖/去早退/统一裁切）。
- **变异两连红并还原**：①去掉 `score > bestScore` 择优 → F；②恢复 `File.Exists` 早退 → F；还原后绿。

## 状态与遗留
- 状态：**代码完成待投放**。真机游戏仍开着（PID 21804），按纪律没换 DLL；产物还是 09:5x 两全版 `7e650601…`。
- 投放后**需用户重新送一次礼**触发重落盘（每键每进程只落一次，旧坏图会被新图覆盖）。
- 真机验收：①新送礼卡片图标=彩色真图；②`gift_icons/` 里该键 PNG 的 md5 不再是 `59626d30…`；
  ③日志 `[gift] 图标候选 … 色桶=N`（真图 N≥几）+ `[gift] 图标落盘 …`；
  ④历史回放里旧消息图标也跟着变彩色（读同一份被覆盖的 PNG）。
- 若新图仍是纯色：看 `[gift] 图标候选` 各候选色桶，若全=1 说明真图不在 Image/RawImage 的 sprite/texture 上，
  需再探原生控件结构（可能走 CanvasRenderer 纹理或子物体材质），届时按日志继续。

## 地盘
`csharp/GameAdapter/PropsIconLoader.cs`、`tests/test_gift_flow.py`、本 journal、CHANGELOG、协作交接单。
未碰大脑/商汤/其他 UI 文件。
