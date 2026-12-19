# 工具装配接入（模組情報 C5 的最後一公里）

日期：2026-12-13 15:4x　范围：`query_mod_intel` 工具的**运行时装配**，不含 NPC 感知差分段。

## 需求与分工（用户 15:4x 定）

模组情报还剩两行欠账（见 `docs/features/模组情报.md`「还没通的部分」）：

| 欠账 | 归谁 |
|---|---|
| `store.summary()` 差分段注入 → NPC 知道模组（C4，`brain/llm/context.py`） | **qoder-提示词线** |
| `mod_intel_tools.install()` 生产路径没人调 → 工具运行时不存在（C5 装配点） | **本轮（WorkBuddy）** |

**我不碰** `brain/llm/context.py`、`brain/agent/dialogue.py`、`brain/prompts/*`——那是 qoder 的 C4 / D5 地盘，
避免两人在同一个 provider 机制上互相覆盖。

## 现状诊断（读代码确认，不是猜）

| 事实 | 证据 |
|---|---|
| 工具代码写好了：`query_mod_intel` + 三级裁剪 + `install(store)` | `brain/tools/{registry,mod_intel_tools}.py` |
| 但 `install()` **只在测试 fixture 里调过** | `tests/test_mod_intel_contract.py:34` |
| 生产启动 `braind.run()` 从没调 → 运行时 `_TOOLS` 是空的 | `scripts/braind.py:69-85` 无 tools 装配 |
| **两份独立 store**：面板走 `rpc.intel._store`，工具走 `mod_intel_tools._store` | 两个模块各一个模块级单例 |
| 后果：面板扫到的清单，工具那份读不到（两个 `ModIntelStore` 各自 `_ensure` 同一份 json，虽能读盘，但开关/内存态不同步，且测试里靠 fixture 手动对齐才通） | 见下「为什么必须并成一份」 |

## 定稿：三处改动，一条数据流

```
braind.run() 启动（一次）
    │
    ├─ intel_store = ModIntelStore(log)          ← 唯一实例
    ├─ mod_intel_tools.install(intel_store)      ← 工具层注册 + 绑定 store
    └─ rpc.intel.bind_store(intel_store)         ← 面板层共用同一实例
                    │
      ┌─────────────┴──────────────┐
      ▼                            ▼
  面板 save/toggle/level        query_mod_intel
  （rpc.intel.store()）         （tools 执行）
      └──────────── 同一份 mod_intel.json + 同一内存态 ────────────┘
```

**为什么必须并成一份**：现在两个模块各持一个 `ModIntelStore`。它们都懒加载同一个 json，
盘上数据最终一致，但在**进程生命周期内**：面板 `toggle(True)` 改的是 A 实例的 `_enabled`，
工具读的是 B 实例的 `_enabled`——若 B 在 toggle 之前就 `_ensure` 过（面板开屏 `AskIntelList` 会触发），
B 永远停在旧值。真机表现就是"我开了开关，NPC 那侧还是读不到"。并成一份后从根上消除。

### 改动清单

1. `brain/transport/rpc/intel.py`：新增 `bind_store(store)`；`store(hub)` 改为**只认被绑定的实例**，
   没人绑定时按现在的懒建兜底（测试无 fixtures 时不炸）。不动四个 handler 逻辑。
2. `brain/tools/mod_intel_tools.py`：`install()` 幂等——重复调不重复注册、返回同一个 Tool；
   并接受"已经从别处 bind 过"的 store。
3. `scripts/braind.py`：`run()` 里建 `ModIntelStore` → `install` → `bind_store`，各一行，可读。
4. `tests/test_mod_intel_wiring.py`（新）：钉住 ① 启动路径真的装了 ② 两个入口拿到的是同一实例
   ③ 幂等 ④ 开关跨面板/工具同步（本轮的核心回归）。

### 明确不做

- 不改协议帧名、不改 mod_intel.json 结构、不改三级语义。
- 不碰 function calling 客户端（`brain/llm/client.py` 是记忆线地盘）——工具**注册并可用**，
  但"模型主动发起 tool_call"要等 qoder 的 C4 把工具表接进提示词之后才有消费者。
  本轮交付到"运行时可执行 + 面板与工具同源"，不冒充"NPC 已经会主动查"。

## 验证口径

- 接线字面测试：braind 源码里 install/bind 调用都在，且顺序正确。
- **行为测试（不靠源码字符串）**：`bind_store` 后的实例，面板 toggle 与工具执行看到同一个 `_enabled`；
  用变异验证——去掉 bind → 该测试变红。
- 全量 pytest 必须全绿；改了 `.py` ⇒ 投放必须 `pack_brain.py` → `pack_mod.py` 两步（PLATFORM_NOTES 54）。

## 收工回填（15:4x）

- **改了哪些文件**：`brain/tools/mod_intel_tools.py`（`install()` 幂等 + `bound_store()`）、
  `brain/transport/rpc/intel.py`（新增 `bind_store()` / `bound_store()`，`store()` 懒建兜底不变）、
  `scripts/braind.py`（`run()` 里建唯一 `ModIntelStore` → install → bind，两行装配）；
  新增 `tests/test_mod_intel_wiring.py`（4 条）。**没碰** qoder 的 `context.py`/`dialogue.py`/`prompts/*`，
  没改协议帧、没改 json 结构、没改 handler 逻辑。
- **怎么验的**：新测试 4 项全绿；全量 pytest **311 passed**；主工程 `dotnet build -c Release`
  0 警 0 错。变异三轮全红并还原 md5 一致：① 删 braind 的 install → 启动装配断言红；
  ② 删 braind 的 bind → 同断言红；③ `bind_store` 改成忽略传入实例 → "同一实例"+"开关跨入口同步"两条红。
- **没验的**：零真机。装配正确性靠 AST 钉接线 + 行为测试钉同源，玩家侧此刻看不出差别
  （工具表尚未接进提示词，消费者要等 qoder C4）。
- **投放**：本轮改了 `.py`，按 PLATFORM_NOTES 54 投放必须 `pack_brain.py` → `pack_mod.py` 两步。
  **未投放**——收工时 `AIWordBrain.exe`（pid 43664）还在跑，按纪律不换运行中的 exe/DLL；等关游戏再两步投放。

## 真机待验（投放后）

本轮零真机。工具在运行时注册只能靠大脑日志/测试证明；玩家侧看不出差别（工具表还没接进提示词）。
真正端到端（NPC 主动提模组）要等 qoder C4 + 客户端 function calling，不是本轮验收项。
