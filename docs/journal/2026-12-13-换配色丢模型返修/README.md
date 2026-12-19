# 换配色后模型清单丢失：诊断与返修

> 2026-12-13。用户截图报「切换面板颜色后，配置的模型显示未定义，模型管理也没有模型，但还可以继续用」。

## 现象

- 设置页点「青竹」换配色 → 底部模型 chip 显示「未选模型 ▾」（用户口语"未定义"），
  点开「模型管理」列表也空。
- 但右上角「已连接」、对话照常继续。
- 核对游戏包 DLL `3c149b914f921a35e1cd6e6940bc1e88`：只有「未选模型」字面量，没有「未定义模型」——
  确认是空态 chip，不是别处写死的文案。

## 根因（逐行确认）

链条：

```
MenuPanel.PickTheme(key)
  → _cfg.Patch(theme) → CloseSettings() → _restyle() → OpenSettings()
      → Painter.Restyle()
          _picker = null; Destroy(canvasGo); Build();
            → Build(): _picker = new ModelPicker(...)   // 新实例，_models 空、_active 空
                       _picker.Npc = _active            // 只恢复了 NPC，没恢复模型清单
          // _pendingModels 在首次 TryBuild 后已清空，这里没人再喂模型帧
```

- `ModelPicker.SetData()` 是唯一灌模型数据的入口；它只在 `Painter.TakeModels()` 里被调用。
- `TakeModels()` 在 `_picker == null` 时把帧存进 `_pendingModels`；但那条只在**首次建面板**
  （`TryBuild`）后消费一次。换配色的 `Restyle()` 重建 picker 后**不读** `_pendingModels`，
  大脑也不会因为配色变化重发 `model_list`（配色是 C# 侧 config 改动，不过 brain）。
  ⇒ 新 picker 永远停在空态。
- 与用户"新面板覆盖旧面板"的直觉一致：不是配置被覆盖，是**重建的新面板没把数据带过去**。

## 为什么其他东西没丢

- `_menu`（设置/提示词/菜单浮层）在 `Painter` 构造函数里 `new` 一次，`Restyle()` 只对它 `Attach`
  到新 panel（`BuildSidebar`），不重建实例，内部 `_rows`/设置态都在。
- 联系人/消息流/工具箱的内容是 Painter 字段（`_order`/`_history`/`_blocks` 等），
  `Rebuild()` 从这些字段重画，`Restyle()` 末尾也调了 `Rebuild()`。
- 只有 `_picker` 的模型清单是**纯 picker 实例状态**，随 `new` 一起被冲掉——这是唯一的漏网点。

## 修法

Painter 里保留"最近一次模型帧"（boot 帧也含模型清单），一次记下、多处可重放：

1. 新字段缓存最近模型帧 + context_range 解析结果（避免缓存里重复解析）。
2. `TakeModels(f)`：不管 `_picker` 在不在都先记一份；picker 在就照旧 `SetData`。
3. `Restyle()` 的 `Build()` 之后、恢复 `_field.text` 那段，调同一个重灌入口把缓存喂给新 picker。
   这样首次建面板（`_pendingModels` 路径）与换配色重建（`缓存`路径）走同一个 `ApplyModels`。

不改：菜单/联系人/滚轮/气泡/提示词/brain/协议/打包。

## 验证

- `dotnet build AIWord.csproj -c Release` → 0 警 0 错。
- 全量 `python -m pytest tests -q` → **220 passed**（基线 217 + 新增 `tests/test_model_rebuild.py` 3 条）。
- 变异验证四轮**全部 rc=1 变红**：① 缓存帧挪到 picker 判空之后（面板没建时 boot 帧丢失）；
  ② 删掉 Restyle 后的重放（就是用户看到的 bug）；③ 重放挪到 Build 之前（被 new 出来的空 picker 冲掉）；
  ④ 删掉 Npc 恢复。还原后全绿 —— 不是假绿。
- 投放 / 真机：见下方收尾记录。

## 收尾记录

- **投放**：用户 13:0x 确认关游戏（复核 `NO_GAME_PROCESS`）后跑 `pack_mod.py`，自动 build 0 警 0 错，
  三处产物 md5 暂存/游戏目录全对齐——DLL **`170a9ef663d8428b5238e2d9c58b0e79`**（取代 `3c149b91…`）、
  exe `8070a9b3…`、清单 `4c8b2867…`（未动）。包内 UTF-8 成员名 `_lastModelFrame`/`ApplyModels` 全核到。
  清单未变⇒模组编辑器里不用重新导入，完全重启游戏即可换 DLL。
- **真机待验**：切四套配色后 chip 仍是当前生效模型、模型管理仍有档位、点开切档仍生效。

## 收尾

详文留本 README；根因与验证数字同步到 `docs/CHANGELOG.md` 与 `协作交接.md`。
