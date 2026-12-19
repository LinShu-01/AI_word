# 死者导入 + 灰头像 + 单向发送 + 提示卡排版（2026-12-13 15:0x）

## 用户诉求（原话）

- 「导入不完全，亲人只有一个，哪怕对方死去，也需要导入出来，只不过头像变灰，不能交流，
  玩家只能单向发送消息」
- 「不确定，还是那句话，实时动态获取信息」——**不要静态快照**，点导入/定时都实时重扫世界关系。
- 截图：图1 点导入后「知道了」提示卡文字溢出画到框外；图2 亲人分类只有 1 人（义父母），
  游戏原生亲属界面却一大片（父母/师父/妻子/道侣/结义）。

## 反编查证结论（不是猜）

1. **死者真身拿得到**：shenshi 补丁 `_ss_modmain.cs:1207/2181` 实锤
   `g.world.unit.GetUnit(id, true)` 返回 `WorldUnitBase` 后才判 `unit.isDie`——死者本体仍在世界单位表里，
   `GetName()` 可读。上一版误以为"换不到真身=死者"，其实 **`GetUnit(id,true)` 对死者返回非 null**。
2. **关系标签会丢（真正病根）**：agent_loop `RelationNetwork.cs:35-38` 注释实锤——人一死
   `GetRelation(玩家)` 返回 **None**，"他是我的道侣"查不回来。所以死者即使采到真身，`relation=""`
   → `CategoriesOf` 判不出亲人/道侣 → 导入候选为 0。**必须在采集时按来源容器补关系标签**
   （parent→父母、lover→道侣、master→师傅…），这才是"亲人只剩义父母1个"的直接原因。
3. **好友簿含死者开关**：`GetIntimUnitData(isGetHideUnit, isContainsDieUnit)` 第二参就是含死者，
   现版 `(true,false)` 没开；改 `(true,true)`。
4. **提示卡溢出**：正文 `MakeText(...,wrap=true)` + 固定 56px 高 + `verticalOverflow=Overflow`，
   长句换行后画到框外——和提示词正文同一个坑，量高后切 `Truncate`。

## 数据口径（实时动态，不落快照）

- 死者 = `GetUnit(id,true)` 拿到真身且 `unit.isDie==true`。随 `npc_list` 上报 `is_dead:1`。
- 关系标签：优先 `GetRelation`（活体权威）；为 None 时用**来源容器**反推（见下表），二者取先到者。
- 大脑 `sync_known` 记住 `is_dead`（Conversation 新字段），`contacts` 帧回传；换档 clear 一并清。
- 聊天：死者只上屏玩家留言 + 落库，**不触发模型 turn**（不产生 NPC 回话、不打字态）；
  发一条可见 system_note「对方已故，留言已记下，不会收到回复」。

### 关系容器 → 关系中文（死者兜底映射）

| 容器字段 | 关系中文 | 分类 |
|---|---|---|
| parent | 父母 | 亲人 |
| children | 子女 | 亲人 |
| brother | 兄弟姐妹 | 亲人 |
| parentBack | 义父母 | 亲人 |
| childrenBack | 义子女 | 亲人 |
| brotherBack | 结义 | 结义 |
| lover / married | 道侣 | 道侣 |
| master | 师傅 | 师傅 |
| student | 徒弟 | 徒弟 |

## 交互状态机

- **左栏死者行**：头像灰化（`RawImage.color` 压成灰阶）、关系副标题后加「· 已故」；仍可点开翻留言。
- **聊天区选中死者**：输入提示改「留一句…（对方已故，不会回复）」；发送按钮文案不变，行为=单向留言。
- **新建/墓碑/提示卡浮层**：与上一版一致，三卡互斥；提示卡正文改为按宽度量高、切 Truncate。

## 改动文件（预告）

- `csharp/GameAdapter/NpcProbe.cs`：容器采集按来源打关系标签、好友簿 `(true,true)`、读 isDie、诊断加死者数。
- `csharp/bridge/Protocol.cs`：`NpcRef.IsDead` + npc_list 带 `is_dead`。
- `brain/transport/protocol.py`：contacts 帧带 is_dead（CHROME_KINDS 不变）。
- `hands/UI/Contacts/{conversation,list}.py`：`Conversation.is_dead` + sync_known/known_rows/rows 带上。
- `brain/view/session.py`：EV_PLAYER_MESSAGE 对死者只 show+落库、不 run_turn，回一条 system_note。
- `csharp/ui/Painter.cs`：`_dead` 集合、TakeContacts 读 is_dead、SideRow/Avatar 灰化、发送提示。
- `csharp/ui/CategoryFilter.cs`：ShowNotice 正文量高不再固定 56px。

**brain/*.py 有改 ⇒ 投放必须 pack_brain → pack_mod 两步。**

## 验证结果（15:0x）

- 主工程 + harness 编译 **0 警 0 错**；harness 自检 27 项 0 失败；全量 pytest **302 passed**。
- 变异三轮全红（关死者单向分支 / 好友簿退 false / 提示卡退定高），复原后 9 条新契约全绿。
- 新增 `tests/test_dead_contact.py`(9)；改 2 条旧测试（contacts 帧多 is_dead、好友簿第二参 true）。
- **零真机**（待投放）。投放两步 pack_brain → pack_mod（本轮改了 brain/*.py，大脑 exe 会变）。

## 真机待验（投放后）

- 点导入后采到人数上升、亲人/道侣/师傅出现已故者（关系按来源容器正确落类）。
- 死者左栏灰头像 +「· 已故」、气泡里死者头像也灰；点开占位写「留一句…（对方已故，不会回复）」。
- 给死者发消息：只有玩家那一句 + 一条系统回执，**不会**有 NPC 回话/打字态；翻记录能翻到留言。
- 给活人发消息照常有回复（不能被死者逻辑误伤）；换存档后死者标记不残留。
- 提示卡文字不再溢出框。
- 诊断日志：`[npc] 采集 N 人（容器 id X、换真身失败 Y、死者保留 M）`——M>0 = 死者真身拿到并留下；
  若 M=0 但容器 id X 很大，说明 `isDie` 字段名/GetUnit 还要调，按这行精准修，不再猜。
