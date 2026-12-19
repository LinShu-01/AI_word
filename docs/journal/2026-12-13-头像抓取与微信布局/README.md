# 头像（NPC 建模实时抓取 + 微信式布局）

## 需求原话（2026-12-13）

> 左边人物框的每个人加上头像，头像内容就是角色内 npc 自己的样子（动态）；
> 右边聊天框也加上 npc 和玩家的头像，参考微信 ui 布局；
> 头像可实时抓取（游戏里 npc 的建模会被更改）；无从下手可参考 agent_loop，只能借鉴优点。

用户圈图（微信参考）：左列每行头像在名字左侧；气泡行头像在气泡外侧（NPC 左、玩家右）。

## agent_loop 调研结论（借鉴 vs 不照搬）

**借鉴（它用真机事故换来的）**：
- 游戏原生管线 `PortraitModel.CreateTextureInModelData(unit.data.unitData.propertyData.modelData,
  rawImage, (0,-4.5), 1f, false, true, null)` —— 神识传音窗同款，建模变了产物自动变（"动态"的正解）；
  特殊剧情 NPC 走 `g.conf.dramaNpc.CreateTexture`。渲染分辨率跟 RawImage 槽位尺寸走，无尺寸参数。
- 像素快照：渲完延迟 ~0.15s 读 RT → 256² 居中裁 + 圆形 alpha 烘焙 → PNG 落盘 + 内存 LRU；
  通讯录/历史行只读快照，零渲染调用。
- IL2CPP 铁律：**不得对 il2cpp 方法返回值做 `is/as/(子类)` 向下转型**——`slot.texture` 声明类型恒为
  `Texture`，取像素统一 `Graphics.Blit(src, tmp, scale, offset)` 一条路（Blit 形参就是 Texture，指针透传）。
- 僵尸条目：判据必须是"有活纹理"而不是"key 在字典里"，否则盘上 PNG 永远读不回。
- 共用槽位重渲前必须撤在飞捕获任务（否则会"把 B 的脸存成 A 的"，静默错脸）。
- 换存档清名字→unitID 映射（同名不同人，贴错脸不报错）。
- 取不到脸时**隐藏/占位要诚实**：不画别人的脸（撒谎比缺失更糟）。

**不照搬**：
- 它编译时直引 Assembly-CSharp 强类型；本项目 AGENTS.md 口径是 hands/GameAdapter 反射+降级
  （csproj 没引 Assembly-CSharp，也不该加）→ 全部走反射，探不到就整体降级为占位圆。
- 它的群聊逐行取脸、预热双队列、大立绘原生窗复用（UIBigPortraitModel）——本项目单聊为主，砍掉；
  放大立绘做极简自建浮层（高瘦槽位现渲，点背景/ESC 关）。
- 名字↔unitID 翻译层不需要：本项目 npc_id 本来就是 unitID 字符串。

## 设计

### 数据流（全在双手侧；大脑零改动）

```
NpcProbe.Collect（15s 一次，主线程）
  ├─ 顺手登记 unit 对象引用 → PortraitService.Units[npcId]（含玩家）
  └─ world 变了 → 清快照目录（按存档隔离，与聊天库同口径）
Painter.Tick 的头像泵（面板开着才跑，一次一个）
  ├─ 槽位要脸：PortraitCache 内存/盘命中 → 贴
  ├─ 未命中：有 unit 对象 → 渲进专用离屏槽(96²) → 0.15s 后捕获 → 圆形烘焙 → PNG+LRU → 贴
  └─ 无 unit（死者/探不到）→ 首字占位圆（名字第一个字，不画别人）
```

### UI 布局（微信口径）

- 左列行（58 高）：46×46 头像在左，名字/预览右移 54；选中行头像描边不变。
- 气泡行：NPC 行头像贴流左缘 40×40、气泡从 x=48 起；玩家行镜像（头像右缘、气泡右对齐到 avail-48）。
  系统行不变。历史回放的气泡同样带脸（Painter 统一画）。
- 点头像 → 大立绘浮层（300×400 高瘦槽位现渲，取景常量照抄神识传音）；点背景/ESC 关，
  ESC 层序：大立绘 > 设置/提示词浮层 > 面板（与既有 TryEscapeOut 同一栈）。

### 缓存

- 目录：游戏根 `UserData/AIWord/portrait_cache/`（与 config 同层，重打包不冲）；
  文件 `<safe(unitID)>.png`；目录内 `world` 标记文件存当前存档身份，不符即整目录作废重建。
- 内存 LRU 64 张（256² RGBA ≈16MB 顶格）；淘汰只丢纹理，盘上 PNG 懒读回。
- 换装/受伤刷新：开对话时强制重渲该位 + 每 60s 对当前对话对象重渲一次；
  左列其余人靠 15s 扫描轮补（一次一个，串行防错脸）。

### 降级与失败可见

- 反射探不到 `PortraitModel`/方法签名不符 → 日志一行 `[portrait] 游戏立绘管线没探到…`，
  全部槽位走首字占位圆（功能不坏，只是没脸）。
- 渲染/捕获异常 → 该 id 本档内不再重试（记失败原因），日志一行；不刷屏。
- 读盘解码失败 → 删该 PNG 重来（下次渲染会覆盖）。

### 交互状态机（单槽位）

```
[无脸] --有unit对象--> [渲染中] --0.15s--> [捕获中] --成功--> [有脸]
   |                      |                  |
   |--无unit--> [首字占位圆]  '--异常--> [失败静默占位+日志一行]'
```

## 冒烟清单（真机）

- [ ] 左列出现头像，点开的 NPC 脸与游戏里建模一致（不是别人的）
- [ ] 气泡两侧头像方向正确（NPC 左 / 玩家右），系统行无头像
- [ ] 换装/受伤后重开对话 → 头像跟着变
- [ ] 退出重进同存档 → 头像从盘秒回（不重渲）；换存档 → 不复用上一档的脸
- [ ] 点头像出大立绘，ESC/点背景能退，且不会连聊天面板一起关
- [ ] 没验的：dramaNpc 分支（五朵金花剧情）、大立绘在夜读主题的对比度、64 张 LRU 淘汰压力

## 验证（离线）

- 接线契约测试：csproj 含 portrait 目录、Painter 接了泵/头像槽/大立绘、Blit 取像素路径存在
  （变异：删一行接线 → 红）。
- `dotnet build -c Release` 0 警 0 错 + harness 编译（portrait 不进 harness 依赖链）。

## 完工记录（13:0x · 记忆线）

- 落地与设计的差异：Bubble 需要 npc 身份——**没给 Block 线格式加字段**（C# Block 只有
  role/side/text/items，加字段等于改协议），改由 Rebuild 把 `_active` 传参进去。
- 编译期踩到的三处（都修了）：csproj 显式文件清单漏 `portrait\*.cs`（EnableDefaultCompileItems=false
  目录不是自动进的）；`Mathf.Min` 没有三参重载（Unity 只有二元，嵌一层）；net472 里裸 `Object`
  在 System/Object 之间歧义，`UnityEngine.Object` 全限定。ImageConversionModule 需显式引用
  （LoadImage/EncodeToPNG 是静态 interop，agent_loop 实机同款）。
- 契约测试被自己的调色板守卫拦了一次：大立绘卡片当初借了 BgTheirs，`test_bubble_palette`
  判"气泡色只许上气泡"→ 换 BgSurface。守卫起作用了，这是它该拦的形状。
- 验证数字：主工程 0 警 0 错；harness 绿；pytest 213/213；变异三轮（去泵/去 Cancel/去 SetWorld）红→复原绿。
- 未投放：游戏开着，等用户关游戏后 `pack_mod.py`；上面「真机冒烟」清单整列未勾。

## 投放记录（13:2x）

- 用户确认关游戏后 `python scripts/dev/pack_mod.py` 成功：DLL `3c149b91…`、清单 `4c8b2867…`（沿用）、
  exe `8070a9b3…`（沿用）。按 DEV_RULES §四，部署判据到退出码+md5 为止，生效以实机为准。
- 下一步是整列真机冒烟（见上文清单），重点先勾前三条：左列有脸且是本人的脸、气泡左右分布、换装重渲。

## 真机第一轮反馈与返修（13:4x · "点开是像素"）

- 用户现象：左列/气泡头像有了，但点开的大立绘是马赛克；期望像游戏 HUD 头像那样实时、清晰、动态。
- 根因两条（都在"分辨率从哪来"）：
  ① 离屏渲染槽只有 96² → 游戏按槽位尺寸渲（agent_loop 实证 RT≈槽位×缩放），快照名义 256²
    实际 ~140px 放大，糊是必然；
  ② OpenBig 优先贴 256² 快照（旧设计判断"原生窗反射面太大不照搬"被真机推翻）。
- 返修（借鉴 agent_loop BigPortrait.cs 的定案，实现仍全反射）：
  · 离屏槽 96²→256²（快照源带真像素）；
  · 大立绘首选游戏原生窗 `UIType.BigPortraitModel`：`g.ui.OpenUI(uiType)` → 实例反射查
    `InitData` 存在再调 → `g.ui.CloseUI(uiType, true)`；探不到/开不上永久回落自建浮层，
    且自建也改成**实时渲进 300×400 大槽**，快照只在单位不在场时兜底；
  · 状态收尾三处：Toggle 收起连关原生窗；ESC 判据含 `_bigNative`；AvatarTick 看门狗
    发现游戏自己关了窗（右键）就收我方状态，防僵尸 CloseUI（agent_loop 同款教训）。
- 验证：主工程 0 警 0 错；pytest **217 passed**（头像契约 +4：原生优先顺序/收起连关/槽位尺寸/全反射口径）；
  变异两轮（快照优先改回去、Toggle 去掉 CloseBig）全部变红，复原全绿。
- 没验的（待真机）：原生窗是否在这版游戏注册、InitData 反射是否调得上、原生窗开着时点我们面板
  会不会穿透（agent_loop 实测游戏蒙版不吃射线——若碍事再补拦截层）、256² 快照下左列清晰度。
