# AI_word

> 本项目前期设计参考项目：https://github.com/iuu-zyh/agent_loop.git 。且已获得作者允许。
> 一个"让鬼谷八荒里的 NPC 拥有 AI 人格"的 mod 骨架。Python 是大脑（决定说什么、做什么、记得什么），
> C# 是双手（真正碰游戏世界）。

## 一分钟看懂

| 层 | 位置 | 职责 | 铁律 |
|---|---|---|---|
| 大脑 | `brain/` (Python) | 对话回合、记忆、上下文投影、工具编排、持久化 | 决策全在这里；可脱离游戏单测 |
| 双手 | `hands/` (C#) | 读写游戏世界、渲染 UI、打 Harmony 补丁 | 碰游戏 API 必在主线程；不做大脑的决策 |
| 协议 | `brain/transport/` ↔ `hands/Bridge/` | 消息帧、回合调度、功能 RPC | 边界清晰，两侧各自成模块 |

## 五条设计原则（从旧项目提炼，务必守住）

1. **分层**：大脑不碰游戏对象，双手不做语言决策。换模型、改 prompt 不动 C#；改游戏交互不动 Python 逻辑。
2. **声明式扩展**：加功能 = 加一条数据（工具注册表 / 可编辑的用户配置 / 上下文 provider 段），不改核心分支。
3. **失败可见**：任何"点了没反应 / 空结果 / 连接断"都要留一行可 grep 的日志与用户可见回执，绝不静默吞掉。
4. **不确定性关进适配层**：游戏外部 API（取图、动作类、字段名）一律经 `hands/GameAdapter/` 的"探测 + 降级 + 留痕"，猜错也不崩全局。
5. **补丁隔离**：每个 Harmony 补丁独立 try、分阶段应用；一个坏补丁绝不能拖垮整个启动（旧项目栽过：一处 OnEnd 不存在 → Init 全崩）。

## 目录

```
brain/    agent · tools · transport · storage · config · prompts   ← Python 大脑
hands/    GameAdapter · Patches · UI · Bridge                       ← C# 双手
docs/     ARCHITECTURE · DEV_RULES · PLATFORM_NOTES · CHANGELOG · journal/features/archive
tests/    见 tests/README（字面测试 ≠ 集成测试）
scripts/  构建 / 部署（单一产物 + 版本戳自校验）
```

## 先读这三份

- `docs/ARCHITECTURE.md` —— 数据流、模块边界、扩展点怎么加。
- `docs/DEV_RULES.md` —— 边做边记、CHANGELOG、收尾清单（接手/协作的可交接性靠这个）。
- `docs/PLATFORM_NOTES.md` —— 鬼谷八荒 + MelonLoader 的血泪避坑表，动手前先扫一眼。
