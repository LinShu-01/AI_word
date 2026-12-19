# 2026-12-13 清理与卡顿

## 症状

玩家原话：「我现在加载我这个 mod 让游戏太卡了」+「没有用的就删去」。
不是"面板里卡"，是**装了 MOD 之后整个游戏变卡** —— 那说明代价落在常驻路径上，
跟面板开没开没关系。

## 证据（都来自上一轮那次实机的 Player.log）

| 日志出处 | 数字 | 说明 |
|---|---|---|
| `[gate] 诊断` 每 12 秒一跳 | `InputBase.Update` 5,702,992 → 6,885,513 | **每秒约两万次**调用落在我们挂的补丁上 |
| 同上 | `InputSDK.GetKey` 495,837 → 806,415 | **每秒约六万七千次** |
| 同上 | `控制器跳过 110,460 → 231,642` | 打字时那两万次的 `InputBase.Update` 被整段跳过 —— 一帧几百个单位的输入更新都不跑 |
| 同上 | `UnitPlayerInputCtrl.Update=0`、`UnitInputCtrl.Update=0`、`InputMgr.UpdateInput=1` | 我们真正想拦的"玩家收键"方法**整局没跑过** → 这批补丁白挂 |
| `[wheel]` | `滚轮候选已挂计数：14 个`＋一跳 `ScrollRectOnValueChanged+8215` | ScrollProbe 把计数补丁挂在游戏的**每帧回调**上，纯粹为探测 |
| `[wheel]` | `滚轮拦截：补丁 2 个｜跳过 CameraCtrl.Update=63` | 上一轮的滚轮修法在真机上**确实生效了**（问题已答，探针就该撤） |
| `[prompt]` | `编辑框排版：视口宽 420 内容高 40（生成行数 1·字数 14）` | 见下面「顺带查出来的」 |

## 根因

1. **补丁常驻 + 前缀要现造对象**。`InputMutePatch` 在 `Boot` 时就按"名字里含
   Input/Move/Key/Update"在 7 个类型里扫，最多挂 14 条，且每条**同时挂了 postfix `Hit`**
   （签名是 `Hit(MethodBase __originalMethod)`）。Harmony 要满足这个签名，就得**每次调用现造一个
   MethodBase 包装**再往 `Dictionary<MethodBase,long>` 里塞 —— 六万次/秒就是六万个垃圾。
   `SkipBool` 还要 `object[] __args`，同样是每次现造的数组。
2. **拦错了对象**。真机计数证明：能拦到的 `InputBase.Update` 是"每个单位都在跑"的那条
   （打字时把它跳过 = 几百个单位一帧不跑输入），而玩家自己的控制器方法一次都没被调用。
   键盘 WASD 本来就不走 `InputSDK`（那里的键名全是手柄的 A/B/X/Y/Stick…），
   真正挡住世界键位的是 `WorldInputGate` 借的 `Mask` 窗登记。
3. **探测代码留成了常驻代码**。ScrollProbe（14 条计数补丁）和 InputGateProbe 的
   `DumpOnce/Watch`（每 3 秒反射一遍程序集找名字含 Input 的类型）都是"为回答某一个问题"写的，
   问题答完了它们还在跑。
4. **每帧的托管数组**。`AnyFieldFocused()` 每帧 `GetComponentsInChildren<InputField>`，
   面板收着的时候也照跑 —— il2cpp 上每次都要现造一个组件数组。

## 修法

| 改动 | 位置 |
|---|---|
| 删掉 ScrollProbe（问题已由 CameraCtrl 那条答完） | `csharp/GameAdapter/ScrollProbe.cs`（已删） |
| 只补 `InputSDK.GetKey/GetKeyDown/GetKeyUp`（bool + 单参 InputButton），去掉整段扫类型的模糊匹配 | `csharp/GameAdapter/InputMutePatch.cs` |
| 前缀只要 `ref bool __result`：不挂 postfix、不要 `__args`/`__originalMethod` → 每次调用零分配 | 同上 |
| **补丁生命周期绑到面板开合**：开→挂，收→全撤；`Runtime.UpdateGate` 那一次翻转是唯一入口 | `InputMutePatch.SetOpen` / `WorldWheelGate.SetOpen` / `app/Runtime.cs` |
| 滚轮拦截的类型只扫一次并缓存目标（重开面板不再反射） | `GameAdapter/WorldWheelGate.cs` |
| 删掉每 3 秒的全程序集反射采样，只留 `OpenNames`（强清开窗要用） | `GameAdapter/InputGateProbe.cs`（288 → 58 行） |
| 面板收着不做焦点探测；`[gate] 诊断` 与 `[wheel] 心跳` 只在面板开着时报 | `ui/Painter.cs` / `app/Runtime.cs` |
| 收尾用的两个工具从 `tmp/` 挪进仓库：IL 签名扫描器、日志抓取器 | `scripts/dev/ceildump/`、`scripts/dev/watch_log.py` |

`watch_log.py` 里写清了为什么必须看 **Player.log**（我们走 `Debug.Log`）而不是
MelonLoader 的 `Latest.log`（那边只有别的 MOD）—— 这一条曾经让我们误判过"改动没上设备"。

## 顺带查出来的：提示词框"只剩第一行"的真正原因

证据行 `内容高 40（生成行数 1·字数 14）` 里的 **14** 正好是占位文案
「（空 = 这段不拼进提示词）」的字符数，而不是出厂世界观的 7719。
也就是说 `UiKit.FitLongText` 量的是 **InputField 自己那块 label 当时的内容** ——
它还没把我们的正文写进去（或者已经被它自己重置回占位/单行）。
所以"当场算 preferredHeight"这条路在 `InputField` 上是**量错了对象**，不是算错了公式。

**下一步的定稿草案（按规则先画状态机再写码，等玩家点头）**：

```
阅读态（默认）：普通 Text 放进 UiKit.MakeScroll 的 content
                高度 = 自己的 preferredHeight（这条路径聊天气泡已在真机证明能画）
   │  点「改这段」                   ↑ 点「保存」/ 收到 prompts 帧
   ▼                                  │
编辑态：同一块矩形换成 InputField（multiLine，只加 RectMask2D 裁剪，
        不套 ScrollRect、不自己写它的高度 —— 那些都交给 InputField 自己管）
```

要撤掉的东西：`UiKit.MakeInput` 的 `scroll` 分支、`MenuPanel._fit` 那套补排、
`FitLongText(InputField…)`。三条现有测试要一起改成钉新形状。

## 没验的（下次进游戏看这些）

1. **还卡不卡**：`[gate] 诊断 取键出口：补丁 3 条（只在面板开着时挂着）｜被问 N / 抹掉 M`。
   面板**收起**状态下应该再也看不到这行（说明游戏身上没我们的补丁了）。
2. **打字时角色会不会跟着走**：这是撤掉那批 void 补丁唯一可能的副作用。
   真机计数说它们从没拦到键盘（键名全是手柄），所以预期是"没变化"；
   若真会走，就只对**玩家那一个控制器**挂精准补丁（先探出它到底是谁，别再按名字扫一片）。
3. **手柄用户在面板里打字时**，游戏会不会收到 A/B 确认（预期仍被静音）。
4. **开合面板的开销**：Harmony 每次挂/撤各 3 条，理论上毫秒级；如果开面板出现可见的一顿，
   就退回"常驻但零分配"的版本（改动只在 `Runtime.UpdateGate` 那一处）。
5. **滚轮**：面板收着时拦截已撤 → 滚轮缩放地图应当完全跟以前一样；开着面板滚轮只动面板。
6. 上一轮欠的仍然欠着：光标定位、拖选与拖动滚动打架、7700 字进 `Text` 的重建代价、
   设置/提示词浮层的层次与淡入、六个 NPC 事实、模型对 8k system 的服从度。
7. 游戏里另外还装着 3 个 MOD（日志可见 TeamMod 的"大地图滚轮缩放拦截"、八荒因果的
   `GetUnits` 挂载、大比代打的反射）—— 卡顿不会全是我们的，比对时先把它们关掉一次。

## 删了什么 / 没删什么

* 已删（都可再生）：`tmp/`（38M：截图、`braind.log`、被推翻的一次性脚本、404 空文件）、
  `scratch/`、`.pytest_cache`、各处 `__pycache__`、`csharp/GameAdapter/ScrollProbe.cs`。
  仓库从 89M 降到 47M。
* **没删**：`ModProject_DngScv/`（模组编辑器的工程）和 `ModExportData_2026_12_12_17_33_26/`
  —— 它们是 `pack_mod.py` 找 `ModExportData.cache` 的输入 glob，删了就没法出包；
  改成写进 `.gitignore`（44M 的 Unity 工程不该进库）。
* **没删**：`dist/Mod_BCtMGR/`（旧身份的包，gitignored）。游戏 `ModExportData/` 里只有
  `Mod_DngScv`，没有双装；游戏 `Mods/AIWordBridge.dll.bak-1651` 是改名停用的旧直投产物，也没动。
