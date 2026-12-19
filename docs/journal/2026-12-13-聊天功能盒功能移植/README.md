# 聊天功能盒 · 功能移植（`1022521` → AI_word）

> 用户指派：「负责移植聊天功能盒」，并补充「**主要是功能，UI 我已经有了**」。
> 所以本轮只补大脑侧链路，不碰 `csharp/**` 的面板与排版。

## 需求原话与边界

- 移植对象：旧项目 `agent_loop` @ `1022521`「聊天功能盒 v1——「＋」弹层动作清单全声明式」。
- **不做**：C# 弹层、宫格布局、「＋」按钮——用户自己实现。
- 所以"移植"的落点是：**一个动作点击之后，大脑侧该发生什么**。

## 先核对：已经有什么

| 能力 | 状态 | 依据 |
|---|---|---|
| 声明式动作清单（用户数据根 JSON，坏文件不覆写、非法条目只丢一条） | 已有 | `brain/actions/registry.py` |
| `message` 模式：点一下 → 一句玩家话 → 正常回合 | 已有 | `ToolBoxPanel.pick()` → `player_message` |
| `panel` 模式未接线 → 可见回执 | 已有 | 「」的界面还没接上 |
| `fill` 模式（半句台词只回填、不发送） | **缺** | 旧项目有，新项目无 |
| `action` 模式（玩家原生发起，执行表分发） | **缺** | 新项目 `run_action` 只承载"清单条目→玩家消息" |
| `group`/`order` 分组排序 | **缺** | 旧项目 9 条带三组，新项目 6 条无分组 |

## 决策

1. **`fill` 必须是一种独立的下发帧**（`fill_text`），不能复用 `player_message`。
   理由：送进消息流就成了"玩家已经说出口的半句话"；旧项目面板点下去的语义是"填进输入框等你补词"。
   `fill` 帧不进消息流、不带 `msg_kind`——它和 `npc_typing` 一样是**界面动作**。
2. **`send` 作为 `message` 的别名**收下，但只保留一种实现，不做双分支。
   旧清单改用 `send` 时无需迁移文件。
3. **`action` 不碰游戏世界**。执行表 `brain/actions/runner.py` 只注册"产出一个下发帧"的函数；
   真正改世界的在双手侧。这样本层能脱离游戏单测，也守住"大脑不持游戏对象"。
4. **未接线的 `action` 明说**「还没接到执行器」，不返回成功。这轮**一个键都没注册**——
   所以内置清单里也**不新增 action 条目**，免得面板上出现死按钮（`enabled=false` 之外的第二道保险）。
5. **超长台词拒绝而不是截断**（`TEXT_MAX=500`）。旧项目 `SAY_MAX=200` 直接截断，
   会把一句话拦腰砍断再发出去；玩家改自己的清单就好，但改漏了不该由程序替他决定截哪儿。
6. **内置新增动作要写回用户文件**。原实现只在内存里补种子，用户打开 `actions.json` 看不到新动作，
   会以为"升级没生效"。写回用"追加 + 临时文件原子替换"，**坏文件一律不碰**。
7. **分组只影响排列**：`entries()` 按 `(group, order, key)` 排；`key` 兜底是为了同组同序时顺序稳定，
   否则面板格子会随加载顺序自己换位置。

## 改了哪些文件

| 文件 | 改动 |
|---|---|
| `brain/actions/registry.py` | `MODES` 增加 `send/fill/action`；`text` 校验与 `TEXT_MAX`；`action` 必须有执行键；`group`/`order` 归一化；`entries()` 排序；新增 `seeds_added()` / `persist_seeds()`；`reload()` 记录待写回 |
| `hands/UI/ToolBox/panel.py` | 按 mode 分派：`fill` → `fill_text` 帧；`action` → `runner.run()`；`entries()` 透传 `group`，`fill` 项带 `fill:true` 与可选 `hint`；新增 `runner` 参数与 `flush_seeds()` |
| `brain/actions/runner.py` | **新增**：执行表 `register/has/keys/run`，未接线/异常/返回非帧都有可见回执 |
| `brain/transport/protocol.py` | 新增 `EV_FILL_TEXT` 与 `fill_text()` |
| `scripts/braind.py` | 启动时建 `ActionRunner` + 带 runner 的 `ToolBoxPanel`，并 `flush_seeds()` 一次 |
| `tests/test_actions_modes.py` | **新增** 15 条 |
| `tests/test_phase2_toolbox.py`、`tests/test_view_session.py` | 两处旧契约按新事实更新（见下） |

## 两处旧契约为什么改

原断言是 `set(a) == {"key","label","icon"}`，本意是「`mode`/`text` 这类动作知识不许漏进 UI」。
现在面板多了 `group`（排列用）和 `fill`（只说"要补词"、不揭示台词）。

**没有放宽成"包含即可"**，而是改得更精确：白名单只加这两个字段，并**另加一条反向断言**
——任何条目的键集合都不许与 `{mode,text,action,target}` 有交集。原意（知识不外泄）强度不降。

## 验证

- 全量 `pytest tests -q`：**355 passed / 1 warning**（基线 334 + 并行线新加 6 + 本轮 15）。
- 新测试逐条覆盖：`fill` 不变成消息、`fill` 缺字/缺对象、`send` 别名、超长拒绝、
  `action` 无执行器/无接线/执行炸/返回非帧、缺执行键被丢、分组排序、坏 order 保留、
  补种写回不动用户条目、坏文件绝不重写、`flush_seeds` 幂等。
- **变异五轮全部变红**（改完立刻还原，还原后 15 条再绿）：
  1. `fill` 改成直接发玩家消息 → 红
  2. 未接线返回空文案 → 红
  3. 去掉排序 → 红
  4. 坏文件也记待写回 → 红
  5. 去掉超长拒绝 → 红
- 启动冒烟：`python -u scripts/braind.py --port 8823 --no-llm` →
  `[actions] 内置动作补齐：ask_gift` / `[actions] 内置动作已写回清单：ask_gift` / 监听正常。

## 没验的（诚实列出）

- **零真机**。`fill` 帧要 UI 把台词填进输入框——这条**依赖 C# 侧实现**（用户自己那份）。
  若 UI 只认 `player_message`，`fill` 动作会什么都不发生。帧格式见下。
- `action` 执行表**一个键都没注册**，所以"原生执行面"仍未接线（与移植清单 A6 同一状态）。
- 分组排序只在 Python 侧生效；C# 是否按 `group` 分组画格，由 UI 决定。
- 没有重打 exe、没有 `pack_mod.py` 投放。

## 给 UI 的接口（C# 需要什么）

```
boot 帧的 actions[] 每项：
  { key, label, icon, group?, fill?: true, hint? }
  —— 不含 mode/text/action/target（有反向断言钉住）

点击 fill 动作后，大脑不会收到"已发送"，双手本地会拿到一帧：
  { type:"event", event:"fill_text", npc_id, text:"你那件", fill:true,
    hint:"在输入框里补上想要的东西，再发出去", key:"ask_gift" }
  —— 它不进消息流；UI 收到后把 text 写进输入框并聚焦，玩家补完词自己点发送。

点击 action 动作：仍然发 run_action 帧（现有协议没变），
  大脑侧未接线时回一条 system_note「「行礼」还没接到执行器（这个动作要逐个接线）」。

日志锚点：`[actions]` / `[toolbox]`
```

---

## 2026-12-13 19:4x · 回退：删掉「讨要」「我去寻你」

**用户原话**：「我不需要「我去寻你」和「讨要」，这些本质我输入文字就可以触发的，多余了。」

这是产品面的判断，不是 bug——**凡是"一句玩家话就能表达"的动作，玩家自己打字就够**，
摆进面板只是多一个要维护的入口。功能盒只该留给"打字说不出来"的东西：
开界面（`panel`）或改游戏原生状态（`action`）。

### 改了什么

| 文件 | 改动 |
|---|---|
| `brain/actions/registry.py` | 出厂种子删掉 `ask_gift`（讨要，fill）与 `visit`（我去寻你，action），回到 6 条 |
| `brain/actions/runner.py` | 删掉 `_visit` / `VISIT_KEY` / `VISIT_TEXT` / `install()`；只留 `ActionRunner` 类（`action` 机制仍在，当前空表） |
| `scripts/braind.py` | 启动处直接用 `ActionRunner(log=log)`，不再走 `install()` |
| `tests/test_actions_modes.py` | 删 6 条 visit 用例，新增 3 条：**种子里不许再出现 action/fill 条目**、手写 action 仍给可见回执、未分组时保留文件顺序 |
| 用户 `actions.json` | 删掉这两条（备份 `actions.json.bak-before-trim`） |

### 顺手修的两个问题

1. **排序退化成字母序**：`sort_key` 原来带 `key` 兜底，而用户清单里没有 `group`/`order`
   字段 → 面板变成「双修、赠送、邀约、论道、切磋、组队」字母序，把玩家写的顺序打乱。
   改成只按 `(group, order)` 稳定排序 ⇒ 未分组时保留文件先后，恢复成
   「赠送 → 论道 → 切磋 → 邀约 → 双修 → 组队」。
2. **并行改动撞掉了 `fill_text` 的函数头**：另一条线在 `protocol.py` 同一位置插入
   `exec_native_action`，把 `def fill_text(...)` 挤成了死代码（模块能 import，但属性不存在）。
   已把函数头补回，两段并存。

### 验证

- 全量 `pytest tests -q` → **363 passed / 1 warning**（365 − 6 visit + 3 新守卫 + 1 顺序守卫 = 363）。
- 变异三轮全红并还原：把 `visit` 塞回种子 / 把 `ask_gift` 塞回种子 / 排序退回带 `key` 兜底。
- 包内 exe 冒烟（端口 8833）：boot 的 `actions` **6 条**，顺序
  「赠送 → 论道 → 切磋 → 邀约 → 双修 → 组队」，`visit` / `ask_gift` 均确认不存在，
  且不带任何多余字段。进程与端口已清。
- 投放：`pack_brain.py` → `pack_mod.py` 完成；大脑 `5e6cfc47…`（三处一致）、
  DLL `0c773434…`（两处一致）、清单 `4c8b2867…` 未变。

### 没验的

- 真机未验（需完全重启游戏，看面板是否只剩 6 格）。
- `fill` 与 `action` 两种**机制**保留着（当前无内置条目）：前者等 UI 实现 `fill_text` 帧，
  后者等 C# 原生执行器（并行线正在接 `exec_native_action`）。若确认永远不要，可再删。
