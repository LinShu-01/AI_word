# 2026-12-16 呼出时左上角露玩家立绘 + 开关卡顿

## 需求原话
> @QQ20261216-220325.mp4 1，注意看左上角，唤出界面的时候居然出现我的形象；2，优化流程度，有点卡顿。

## 证据（录像逐帧 + 真机日志）

- 视频 7.49s / 30fps。抽帧对照：
  - 3.60s / 4.20s / 4.80s（面板呼出/收拢动画帧）：屏幕左上角扫过一位蓝紫衣半身人像；
  - 2.80 / 3.20 / 4.00 / 5.10s（收起帧）：同一位置**没有**人像。
  → 不是游戏里走过的 NPC，是跟着面板动画一起进视口的 UI。
- 代码：`Painter.EnsureAvatarSlot()` 把 256² 的 `AvatarRender` RawImage 挂在 `_panel` 下，
  用 `UiKit.BoxAt(go, -520, -520, 256, 256)` 藏在"面板外"。面板缩放/位移时这个局部点会跟着走，
  折叠到球位的中途正好扫过左上角。
- `MelonLoader/Latest.log` 22:03:26→29：每 0.6s 一次 F7 开关，每轮
  `取键静音已挂 3 条` + `已补轴拦截 GetAxis/GetAxisRaw` + `已补 CameraCtrl.Update/LateUpdate/FixedUpdate`
  + 收起时 `已撤销 3 个取键补丁` / `已撤销 5 个滚轮拦截补丁`。Harmony patch/unpatch 抖动是可见卡顿源。

## 改法

1. **渲染槽脱面板**：`EnsureAvatarSlot()` 改挂 `_canvas.transform`，anchor/pivot 居中，
   `anchoredPosition = (DesignW*0.5 + 400, 0)`（画布右缘外 400 设计坐标）。画布不参与折叠动画，
   再也不会扫进屏幕。槽位尺寸仍 256²（渲染分辨率口径不变），`raycastTarget=false`。
2. **换色重建清旧引用**：`Restyle()` 里 `PortraitCache.CancelAllCaptures(); _avatarSlot = null; _avInflight = "";`。
   Unity `Destroy` 帧末才生效，旧槽引用留着会让新画布的 `EnsureAvatarSlot()` 早退（头像全空）。
3. **开关补丁宽限 3s**：`InputMutePatch` / `WorldWheelGate` / `FocusGuard` 的 `SetOpen` 加可选
   `deferUninstall`；`Runtime.UpdateGate(false)` 只把逻辑判据关掉、立刻 `WorldInputGate.Release()`，
   补丁本体留 3s，停手后才 `ReleaseGatePatches()` 真撤。再次呼出则取消宽限、不重装。
   退 MOD 时 `Shutdown()` 直接 `ReleaseGatePatches()`，不留补丁在游戏进程里。

**没碰**：球位/吸附/拖动/命中/缩放/弹回、四款样式、主题、行动结束判定、大脑/协议。

## 验证

- 相关契约 43 passed（头像/双手代价/滚轮手感/面板常驻）；全量 **629 passed**。
- 变异三连红：槽挂回 `_panel` / 收起立刻撤补丁 / 换色不清旧槽，各 1 failed；还原全绿。
- 构建 0 错（4 个既有警告无关）；双投后 `Mods\AIWordBridge.dll`=`728b345471ce34f67cf33d875487f764`、
  官方包 `MOD_DngScv.dll`=`b5f6048a30c60d0df8b82d0fd4d5f8ad`；四贴图与源码逐字节一致。
- 产物字符串池确认新逻辑已进去（`面板收起：输入判据已放行` / `补丁已撤净` / `AvatarRender`）。

## 真机冒烟清单

- [ ] 连按 F7 呼出/收起 5 次：左上角**不再**扫过玩家半身像，世界地图无残影。
- [ ] 换四套主题 + 换色后，左侧关系栏仍在，聊天头像仍正常（旧槽引用已清）。
- [ ] 连按 F7 5 次：日志每轮仍有 `面板打开/收起`，但 `已补/已撤销` 补丁行明显变少；停手 3s 后才出现
      `面板收起已满 3s，取键/滚轮/焦点补丁已撤净`。
- [ ] 收起后马上走动/滚轮：人物照常移动、地图照常缩放（判据已当场放行，不能等 3s）。
- [ ] 打字时游戏键仍被静音；收起后立刻恢复。
- [ ] 球位/吸附/点球展开/行动缩回/换样式无回退。

## 没验的

- 真机流畅度只做了"减少 patch/unpatch 次数"的因果推断，没有帧级 profiler 数字；
  若仍卡，请录一段连按 F7 的视频 + `MelonLoader/Latest.log`，再定位下一段热点。
- 头像槽改挂画布后，离屏 RenderTexture 抓取是否仍逐帧成功，需真机看左栏/气泡头像是否正常出现。
