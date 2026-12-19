# 2026-12-18 · 赠礼答错话题 + 论道结算串台

## 用户原话
> 1.我赠送了物品，但拒绝的话有点不对，联系不上。2.论道之后还是还是回复

截图/录屏（QQ20261218-213838.mp4）：李秋水那两轮赠礼（双桂草，被婉拒）话完全不沾礼物
（「护阵的事，待我出关后顺手补上」/「既是要去寻那所谓的"痛快"…」）；
上官惜雪 论道界面开了、人也在论道，回过来却是系统行「（论道没能开始——游戏没让现在做）」
+「眼下不宜，改日再议吧」。

## 根因（三条，全在真机日志 / 代码里对上）

### ① `hub.py` 漏 `import time` → 预生成每次都炸
`braind.log` 21:37:44 / 21:38:43 / 21:38:54 等：
`[pregen] t4i3yB/论道 accept 失败：NameError`（两种 kind 全失败，假"延迟优化"=0）。
`pregenerate` 后台线程里 `got[kind] = (r.text.strip(), time.time())`，`time` 没导入；
异常被 `except Exception` 吞成一行 `失败：{type(e).__name__}`，既没生效也没人看见。
上一轮的测试断言写的是 `calls["n"] <= before + 1`——把"退回现场生成"也算过，所以没抓到。

### ② `llm/service.py`：covered 切片在条数上限**之后** → 整段历史切空
`braind.log` 21:35:29 行 `[hub] xlAnX5 已自动回顾 69 句 → 摘要 814 字`
紧接着 `[llm] 千问 Flash 发 1 段，裁掉 58 条旧对话` —— **只发了 system 那 1 段**。

```
len(history)=82, covered=69
旧代码：history = history[-24:]            # 先截成最近 24（≤24）
        history = history[min(69,24):]     # 再按 69 切 → []   ← 空
```
`covered` 是"压缩那一刻从头数到哪条"（= len−KEEP_RECENT=len−12），必然 > len−24，
所以**每次自动压缩后的下一轮调查都是空历史**：模型没收到玩家这一句、也没收到赠礼舞台指示
（`gift_note` 就挂在最后那条 user 文本上），只看见摘要 → 顺着摘要里的旧话题接着演。
赠礼卡片因此永远拿不到 `[收下]/[婉拒]` 标记，被 `gift_decision` 判成"没明说，按婉拒"
→ 系统行「对方婉拒了这份礼，东西还在你包里」，NPC 的话却和礼物无关。

修：先 `history = history[cut:]`（cut = min(covered, len−1)，至少留下本轮这句），**再**套 24 条上限。

### ③ `NativeActionExecutor.SettlePending` 读错实例、还清掉了新动作
`Latest.log` 21:38:41：「论道」未等到结束就被新动作顶掉 → 先结算一次（结局字段 5 项）
紧接着 21:38:42.549「读结局时动作实例已没了（lundao）→ 这次判定不可信」
「「论道」判定结束（动作从未创建，1.50s，被拒）」。

调用点在 `switch`（`StartRoleAction` → `_currentRole = 新 role`）**之后**：
- 旧动作（上官云梦）的结算读了**新动作（上官惜雪）**的实例 → 拿新实例的字段判旧动作；
- 旧动作结算把 `_currentRole = null` 清掉 → 新动作的实例没人了，Tick 1.5s 后走
  "从未创建"分支 → `accepted=False` → 系统行「论道没能开始——游戏没让现在做」
  → `_NOTE_REJECTED` 口径 → NPC 回「眼下不宜，改日再议吧」。

修：登记时存 `_pendRole = _currentRole`（那次动作自己的实例），`SettlePending` / Watcher / 剧情窗回调
一律读 `_pendRole`；结算只在 `ReferenceEquals(_currentRole, role)` 时才清 `_currentRole`。

## 顺带补的
- `pregenerate`：`self._agents.get(npc_id)` 改为 `self._agent(npc_id)`（没聊过的人点动作也要能备稿）；
  加 `_pregen_gen` 序号 + `_drop_pregen(npc_id)`：玩家在起手之后又开口（或新动作起手）→ 旧备稿作废，
  后台线程写完时对不上号直接丢（旧历史的稿不能拿来答新话）。
- `take_pregen`：取走即整槽 pop（备稿只属于这一次动作；120 秒内再来一次不会复读上次的稿）。
- `DialogueAgent.preview`：在 `list(self.history)` 副本上拼，不再 append 到共享列表再 `del`
  （备稿在后台线程，玩家可能同时发话，往共享列表 append/del 会把那一轮的记录删掉）。

## 怎么验的
- 新增 `test_covered_slice_happens_before_the_length_cap`（n=40, covered=n−12 → body 非空、旧句不在、新句在）。
- 改硬 `test_pregenerated_reply_is_used_without_calling_the_model`：`before == 2`（备好两版）+ 落库为备稿 +
  `calls["n"] == before`（命中后**不再**调模型）+ 日志有「命中」。旧写法 `<= before+1` 曾掩盖 NameError。
- 全量 **655 passed**；`dotnet build -c Release` 0 错误 / 4 既有 warning。
- 部署：`deploy.py`（`Mods\AIWordBridge.dll`=`e3860a46…`、官方包 `MOD_DngScv.dll`=`ea455a65…`）；
  `pack_brain.py` + 四处拷贝，大脑 `de5f4a29…`（11114820 B），冒烟 UTF-8 正常。

## 没验的 / 遗留
- 真机未验：下一局再送一次礼（拒/收）看 `[gift] … 决定=` 是不是按模型写的标记走、话是否接得上礼物；
  论道看 `[outcome]` 的 `accepted=True` 不再出现「没能开始」，`[pregen] … 备好/命中` 出现。
- 「论道之后结算要等 90s」是另一条线（DramaCloseWatcher 的 `CloseUIEnd uiName=""` 判定），本轮没动。
- 同一 NPC 同一动作 120s 内连点两次：新一轮起手会 pop 旧槽并 +gen，旧稿不会复用。
