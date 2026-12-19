# 异步推帧通道：导入/压缩不再卡死读循环（2026-12-13 18:0x）

## 问题（有证据，不是猜）

`mod_intel_import` 把模组清单写成设定，走 150s 超时的上游调用（`intel.py:GEN_TIMEOUT=150`）；
手动压缩 `hub._compress` 也要等模型。这两条在真机上和聊天**同一个读循环**里同步跑
（`session.on_frame` 最后的 `else` 分支 `hub.handle(frame)`），于是这 150s 内连"玩家那句话上屏"
都排队——界面看起来是"整个模组卡住了"，不是"导入慢"。

聊天回合早就修好了：`session.on_frame` 的 `EV_PLAYER_MESSAGE` 分支先 `_show` 让玩家那句立刻上屏，
再把等模型的 `run_turn` 丢进 `defer`。导入/压缩没享受这套。

## 现状（商汤核对，19:5x 交接单）

- `ws.py` 的 `_conn` 已有：`out` 队列 + `writer`（发帧）、`turns` 队列 + 单 `worker`（`asyncio.to_thread`）、
  `emit`（`loop.call_soon_threadsafe`，线程安全）、`defer`（丢 turns）。
- C# 侧已后台收帧、主线程 `Poll` ⇒ **推帧方向不需要新协议**。
- 所以不该再平行建一套通用推帧队列；真正要做的只是让导入/压缩也走已有的 `defer/emit`。

## 方案（本轮实现）

**只改 `brain/view/session.py::on_frame`**，在最后那个 `else` 分支之前加一个长任务分支：

```
长任务帧（mod_intel_import / compress）进来
   ├─ 没传 defer（回环/单测）→ 原地同步 hub.handle，返回帧列表   ← 老契约一字不变
   └─ 传了 defer（真机 WS）→
        ① 立刻 push 一条 system_note「正在…」（可见，不静默）
        ② defer(run)：在工作线程 hub.handle(frame) → 逐帧 push(_emit(...))
                      异常 → push 一条可见失败回执，不静默
                      完成 → 清 busy 标记
```

**busy 防重复**：`ViewSession` 加 `_busy_jobs: set`。导入会追加写 `world.extend`，同一份勾选
连点两次会写两遍 ⇒ 第一次进来置标记、未完成前再进来只 push「正在处理，稍等」不重复排队；
`run` 的 finally 清标记（含异常路径）。压缩也同理防连点。

**不改的东西**：`ws.py`（队列/emit/worker 全复用）、`hub.py`（handle 同步签名与返回值不变）、
`rpc/intel.py`（导入逻辑）、协议帧（复用 system_note，不新增）、功能盒 A 组那段 session 代码
（`REQ_RUN_ACTION`/`_pick`/toolbox——另一 AI 在做，一行不碰）。

## 状态机（每个长任务）

```
idle ──帧进来(带 defer)──> running[busy] ──push 进行中──> (worker 跑 hub.handle)
                              │                              │
                              │ 再点(未完)                    ├ 成功 → push 终态帧 → idle
                              └> push「稍等」不排队            └ 异常 → push 可见失败 → idle
```

## 明确不解决（避免吹牛）

1. **导入期间聊天不并行**：worker 单线程，导入占着 worker 时 chat 的 `run_turn` 排在后面。
   玩家那句能立刻上屏（同步 `_show`）、能看到进行中，但 NPC 回话要等导入完。
   真正并行要另设有界长任务通道 + 处理共享 hub/存档切换/断线旧结果/重复提交一致性——第二阶段。
2. **不中断已发出的生成**：urllib 阻塞调用无法靠 cancel 立即停。改为忙时再点给回执不排队。
3. **断线旧结果**：连接没了之后 worker 可能还在跑，emit 到已关的连接会由 writer 的异常处理收摊
   （现有机制），不崩；本轮不额外做 job_id 取消/重连恢复。
4. **共享 hub / 存档切换**：用户新纪律"无地盘禁区"，但导入期间换档属于极端边缘，第一阶段不处理
   `bind_world` 与在途写入的竞态。

## 验收口径

- 单测/回环：不传 defer 时 `session.on_frame(mod_intel_import(...))` 的表现与今天逐字一致（同步返回终态帧）。
- 真机语义测试：传了 defer 的假实现 —— ① 进行中帧先于 hub.handle 出来；② hub.handle 在 defer 的 work 里跑；
  ③ 终态帧经 emit 出来；④ 异常出可见回执不静默；⑤ busy 期间重复帧只回「稍等」不跑第二次 hub.handle；
  ⑥ 完成后 busy 清除、可再次跑。
- 变异验证：把 defer 改回同步直调必须红；把 busy 检查删掉必须红；把异常回执删掉必须红。
- 全量 pytest + dotnet build（本轮没碰 C#，仅确认主工程健康）。
- 真机待验（投放后）：导入模组时界面立刻显示「正在整理」、期间发话能上屏、导入完显示终态且
  world.extend 只追加一次；压缩同理。

## 真机待验

本轮零真机。日志与界面行为要玩家从 Steam 开游戏验证。
