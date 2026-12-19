# 移植清单重做（按完成度刷新 linshu-fix → AI_word）

> 2026-12-13 13:1x · WorkBuddy · 用户指令「根据我项目的完成度，再次制作移植清单」

## 为什么重做
上午的 `docs/移植对照表-linshu-fix.md` 是"仓库无提交时的静态快照"。这天下午 AI_word 完成度大幅推进，
多处 `[未移植]`/`[需决策]` 已过时，甚至 AI_word 已在若干方向反超 linshu-fix。用户确认**沿用原方向**
（linshu-fix → AI_word）后重做。

## 交付
- 新建 `docs/移植清单-linshu-fix-2026-12-13下午.md`（现行版，以它为准）。
- 上午版顶部加指针指向现行版，留作沿革不删。
- `协作交接.md` 追加交付日志（五字段）。

## 核对方式（读代码与文档，不猜）
- 交接单、CHANGELOG、22 篇 journal、features 文档、18 个测试文件全读/扫。
- 地基三目录实测仍空：`brain/tools/` `brain/config/` 只有 `.gitkeep`，`brain/transport/` 无 `rpc/`。
- C# 源码全列：无 `ModIntelPanel.cs`/`ContactCategoryCore.cs`/`ContactPortraitWarmup.cs` → C/D 组确未移植。
- `brain/actions/registry.py` 无 `fill` → A5 仍未移植；`Protocol.ReqRunAction` 在 → A6 仍 `[部分]`。
- `Painter.cs:1419-1421` Badge 圆点+99 封顶无药丸 → B4 仍 `[部分]`。
- `AIWord.csproj` 显式五目录（含 `portrait/`）→ F2 写法从 glob 变显式，已在清单标注。

## 五项状态改判（相对上午版）
| 项 | 旧 → 新 | 依据 |
|---|---|---|
| A7 | `[需补文档]` → `[已具备]` | PLATFORM_NOTES 64 条 + journal + CHANGELOG |
| B6 | `[部分]` → `[部分→主链路真机通过]` | 用户 10:37「连上了」、进档通讯录有人、气泡上屏 |
| D8 | `[需决策]` → `[已关闭]` | 新 ScrollRect+命中板真机可用（12:17「成功了」），不照搬手摆位胶囊池 |
| D12 | `[未移植]` → `[已反超]` | PortraitService 反射原生立绘 + 大立绘，旧预热作废 |
| E2 | `[部分]` → `[已实现]` | WorldInputGate+WorldWheelGate+PointerOnPanel，打字人物不动真机验过 |
| F2 | glob → 显式五目录 | csproj 已改，`portrait/` 是新增例子 |

## 核心结论
- 移植瓶颈仍是三处空地基（tools/rpc/config），C/D 两组搬来悬空。
- 真正还欠：C 组全块、D 组除 D8/D12、A5 fill、A6 执行器、B4 药丸、B5 总数、E3/E4 测试。
- 清单 §四列了 AI_word 反超 linshu-fix 的 12 项（自包含大脑/记忆/模型选择器/两态/头像立绘等），
  避免后来者误判为"待移植"。
- 赠送系统仍只有蓝图，无 gift 实现，不属于 7 提交，单列边界。

## 没做的
- 未移植任何代码、未改任何功能；本次纯文档。游戏态与 DLL 未动。
