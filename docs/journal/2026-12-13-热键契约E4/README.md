# 2026-12-13 · E4 热键契约（小差额里"最便宜"那条）

来源：`docs/移植清单-linshu-fix-2026-12-13傍晚.md` §三.3 —— 剩余小差额 A5/A6/B4/B5/D13/E3/E4，
其中点名 **E4 最便宜**（加一个 py 测试钉住 配置键 ↔ Toggle 契约）。旧项目那份叫
`test_contact_hotkey_contract.py`，本项目热键不是通讯录专用，所以落地成
**`tests/test_hotkey_contract.py`**（6 条）。

## 这条链长什么样

```
config.json 的 "hotkey"
   ├─ Config.Load 读（Json.Str(d,"hotkey",…)）
   ├─ Config.Apply 改内存、Config.ToDict 落盘
   ├─ MenuPanel.Tick 捕获新键 → _cfg.Patch("hotkey") → _applyHotkey(hit)
   │                                          └─ Painter.ApplyHotkey → Runtime.SetHotkey
   └─ Runtime.Update 每帧 Input.GetKeyDown(_hotkey) → Painter.Toggle()
                          └─ Toggle：开 = 武装打字（_wantType），收 = Blur() 交还键位
```

五个事实散在四个文件的**字面**里，改错了没有编译错误，只有玩家会说的那两句：
「按了没反应」和「重启之后按键又变回 F7 了」。

## 钉了什么

| 测试 | 防的是 |
|---|---|
| `test_the_config_key_is_spelled_the_same_everywhere` | 键名在 Config 三处 + 界面写回处拼写不一致 |
| `test_the_default_key_agrees_in_three_places` | 默认 F7 在代码、兜底、投放说明三处口径不同；兜底还静默 |
| `test_escape_cannot_be_bound_as_a_hotkey` | ESC 被绑成唤出键（进出对称就废了），或**拒绝发生在落盘之后** |
| `test_rebinding_both_persists_and_applies_immediately` | 只落盘（玩家以为没换上）/ 只生效（重启打回 F7）/ 顺序颠倒 |
| `test_the_press_actually_opens_the_panel` | 按下之后调用的对象漂走 |
| `test_opening_arms_typing_and_closing_returns_the_keys` | 开面板不能直接打字、收起不交还焦点（键位说不清归谁） |

## 一条口径要记着

这些是**字面断言**，只能防"改漏了"，不证明手感对（见 AGENTS.md「测试观」）。
所以每条都只钉拼写/顺序/存在性，不钉"按下去爽不爽"；手感部分仍归真机冒烟清单。
热键的真机手感问题（键被游戏别处吃掉、旧版输入模块不可用）另有 `[mod]` 日志与 `test_hands_cost.py` 管。

## 验证

- 新增 6 条全绿；全量 **334 passed**（328 → 334）。
- 变异三轮各红在各格：把界面写回的键名改成 `hot_key` → 3 条红（正是三处引用它的地方）；
  把"先生效后落盘"顺序颠倒 → 只有顺序那条红；删掉 `Toggle()` 里的 `Blur()` → 只有对称那条红。
  `cp` 还原后全量再绿。

## 没做的

- **E3**（harness 里的热键专项断言）没动：那是 `csharp/tests/harness/Program.cs`，
  现在 53 项对的是协议/会话，不是热键。要做就在下一轮，且和 WorkBuddy 的 D13 一起排更省一次编译。
- B5（菜单总未读）与 A5（`fill` 半句待补词）**需要玩家拍板**，不属于"顺手补"。
- 本测试是静态读源码，不启动游戏 ⇒ 真机上"按 F7 开面板"仍要人点一次。
