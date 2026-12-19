# NPC 回复慢：思考阶段占 20 秒里的 16.7 秒

> 用户反馈「等 NPC 的回答时间有点长了」。本文是定位过程、实测数据与改动记录。

## 一、先量化，不靠感觉

旧日志（`tmp/braind.out.log`，GBK）里找到一次真实回合：

```
[10:02:15] [prompt] system 8723 字
[10:02:15] [llm] 千问 Flash 发 2 段
[10:02:35] [hub] 流式 8 段，共 71 字
```

**71 字花了 20 秒**（≈3.5 字/秒）。这个速度说明慢的不是"写字"——
正常生成应该上百字/秒。所以怀疑落在**首个正文 token 之前**。

## 二、实测分解（当前代码 + 当前档位）

一次性脚本直接打上游，量首字/思考/正文三段：

| 配置 | 首个正文 token | 总耗时 | 思考字数 | 正文字数 |
|---|---|---|---|---|
| 现状 `thinking=medium` | 16.7s（另一次 19.8s） | 16.9s | 4451 | 31 |
| `thinking_effort=low` | 13.5s | 13.7s | 3377 | 33 |
| 不传 `reasoning_effort` | 10.1s | 10.7s | 2824 | 61 |
| **`enable_thinking: false`** | **0.47s** | **1.45s** | **0** | 71 |

**结论：16.7 / 16.9 秒里，约 16.4 秒在"想"。** 正文生成速度 188 字/秒，
system 预填充（3722 字）只占零点几秒——**提示词长短不是瓶颈**。

## 三、顺手发现一个真 bug

`client.py` 原来只写了 `if thinking: 发 reasoning_effort`。
于是 `thinking=false` 时**什么都不发**，模型按默认继续思考（上表第 3 行：
仍有 2824 字思考、10 秒）。配置里五个 `thinking: false` 的档位，
**一个都没真正关掉思考**。

关思考在千问侧要显式发 `enable_thinking: false`（或
`chat_template_kwargs.enable_thinking`），不发参数 ≠ 关闭。

## 四、为什么可以关

- 那 4451 字思考被 `client.py` 的 `_stream` 直接跳过（只取 `delta.content`，
  忽略 `reasoning_content`）——**玩家一个字都看不到**，纯等待。
- NPC 对话是角色扮演，要的是"像这个人说话"，不是解数学题。
- 完全可逆：改回 `thinking: true` 即恢复（配置备份见下）。

## 五、改了什么

| 文件 | 改动 |
|---|---|
| `brain/llm/client.py` | `thinking` 为假时显式发 `enable_thinking: false`；新增 `_UNKNOWN_PARAM` + 400 降级重试（上游不认该字段就摘掉重试一次，别让整档变 400 不可用）；`_open`/`_http_error`/`_net_error` 三个小 helper 拆出来 |
| `tests/test_llm.py` | 新增 4 条：关思考必须发 `false`；开思考不能同时发两个矛盾开关；上游拒绝该字段时降级成功且日志留痕；非"参数不认识"的 400 不重试、错误可见 |
| 用户配置 `%LOCALAPPDATA%\AI_word\models.json` | 千问 Flash 的 `thinking: true → false`（备份 `models.json.bak-before-thinking-off`） |

## 六、验证

- 全量 `pytest tests -q` → **365 passed / 1 warning**（原 361 + 本轮 4）。
- 变异四轮全部变红（改完即还原，还原后 365 再绿）：
  1. 回到"不发 `enable_thinking`"的旧 bug → 红
  2. 开思考时也发 `enable_thinking`（自相矛盾）→ 红
  3. 任何 400 都降级重试 → 红
  4. 重试前不摘参数 → 红
- **真实链路复测**（走 `LLMService` → `build_messages` → `client`，不是绕过它）：

```
[prompt] 「李秋水」人设来源=游戏资料（游戏资料 2 项）｜system 3722 字
成功: True | 首字 0.64s | 总时 1.19s | 正文 63 字
回复：（传音纹微微一颤，随即传来一声清冷的轻哼）
      还能如何？不过是守着这洞府，看些云卷云舒罢了。怎么，你这等闲人，忽然想起问我了？
```

  首字 17s → **0.64s**，总时 20s → **1.19s**，回复仍在角色内（旁白 + 语气都对）。

## 七、没验的 / 遗留

- **零真机**：以上是进程内直连上游的实测，游戏内还要走 `pack_brain.py → pack_mod.py`
  重打 exe 才生效（`.py` 改动不会自己进包）。
- 关思考后 NPC 的"深思熟虑"程度可能下降（复杂推理、长链条约定）。若发现回答变浅，
  可单独给某个档位留 `thinking: true`，或按动作区分（本轮未做）。
- 未测 `chat_template_kwargs` 那条路（千问也认，但 `enable_thinking` 已够用）。
- 未评估不同档位（DeepSeek/Qwen Plus）关思考后的实际耗时——它们没配密钥，当前不可用。
