# 2026-12-13 工坊发布：自包含大脑 + 路径无关自启

## 症状与目标

现状：`config.json` 的 `braind` 要填**绝对路径**，C# 用 `python <绝对路径>` 拉大脑。
玩家从创意工坊订阅后机器上只有 DLL —— 没有 Python、没有 `brain/` 源码，
路径改成相对的也无处可指。表现为面板一直「连接中」，模型清单空白。

目标：**玩家零安装**。工坊包里带一个自包含 `AIWordBrain.exe`，
DLL 从自身安装环境推导它的位置并拉起；`config.json` 里不写任何机器相关的路径。

## 借鉴 agent_loop 的实证（不重新踩坑）

来源：`E:\agent_loop\docs\release\PACKAGING.md`、`csharp/app/ModPaths.cs`、`csharp/bridge/Launcher.cs`。

1. `ModAssets/` 是官方编辑器**逐字节原样带走**的槽位（md5 实证）—— exe 放这里，导出即完整包。
2. `ModCode/dll/` 只能有**一个 DLL**（游戏把里面所有 dll 当 mod 程序集加载）—— exe 绝不进这层。
3. **官方加载器下 `Assembly.Location` 是空串**（从字节流载入）—— 不能只靠 DLL 自身定位包根，
   必须从游戏根扫 `ModExportData/Mod_*/ModAssets/AIWordBrain.exe`。
4. onefile 运行时是**两个进程**：`p.Kill()` 只杀引导器、子进程继续占端口 → `taskkill /T /F`。
5. Python 侧要有**父进程看门狗**：游戏退了自己退，否则 Steam「正在停止」卡住 + 孤儿占端口。
6. 自包含 exe 靠**文件名**判形态（是不是解释器），不是「有没有 .exe」；
   exe 形态不补脚本路径，`python.exe` 形态才补。
7. 编码三件套 `PYTHONUTF8=1` / `PYTHONIOENCODING=utf-8` / `PYTHONDONTWRITEBYTECODE=1`，
   并清掉 `PYTHONPATH` / `PYTHONHOME`（中文游戏路径 + 玩家机器上碰巧装的同名包）。

与 agent_loop 的差异：本项目大脑依赖只有 `websockets` 一个（LLM 走 stdlib urllib），
用户数据根 `%LOCALAPPDATA%\AI_word` 已与安装路径无关，**不需要**它那套 config/prompts 迁移。

## 定稿：启动配方优先级

按 `LaunchRecipe { Exe, Script, Source }` 列表从上往下取第一个可用的：

| 序 | 来源 | Exe | Script | 用途 |
|---|---|---|---|---|
| 1 | `config.braind` 填了 `.exe` | 该路径 | 无 | 高级用户手动覆盖 |
| 2 | `config.braind` 填了 `.py` | `config.brain_python` | 该路径 | 开发机 / 手动跑源码 |
| 3 | 游戏根 `ModExportData/Mod_*/ModAssets/AIWordBrain.exe` | 命中项 | 无 | **工坊发行默认** |
| 4 | 游戏根 `Mods/AIWordBrain.exe` | 该路径 | 无 | MelonLoader 通道自测 |
| 5 | 用户数据根 `AI_word/brain/AIWordBrain.exe` | 该路径 | 无 | 免工坊的本地常驻 |
| 6 | PATH 上的 `python` + 包内 `braind.py` | `python` | 包内脚本 | 老部署兜底 |

- `brain_autostart=false` 仍然一票否决；端口已有人听仍然跳过（谁起的都不动）。
- 判据没有「必须配 braind」这一条了 —— 找不到入口才是失败，且失败要把试过的候选打进日志。
- 端口从 config 读，`--port N` 随入口一起下发（braind.py 本来就认这个参数），闭合端口回环。

## 判据与接线分层

- `app/BrainLocatorCore.cs`：**纯函数**，零 Unity / 零文件 IO。
  `Pick(recipes, fileExists, exeExists)` 返回第一个可用配方；
  `IsInterpreter(exe)` 用文件名判形态。harness 直接链接，做变异校验。
- `app/BrainLocator.cs`：接线层，扫目录、拼候选、`File.Exists` / PATH 解析。
- `Launcher.TryStart` 调 `BrainLocator`，只管进程与日志。

## 打包

`scripts/dev/pack_brain.py`：PyInstaller `--onefile --console --collect-submodules websockets`，
产物 `dist/brain/AIWordBrain.exe`。`--console`（不是 `--noconsole`）：后者把 stdio 设 None，
日志一写就崩；黑框由 C# `CreateNoWindow` 管。

`pack_mod.py` 把 exe 复制进 `stage/ModAssets/AIWordBrain.exe`（工坊导出会带走）。

## 验收清单

- [x] harness：六条配方按序命中、跳过不可用、全空返回 Missing（22 项）；变异把随包候选删掉后测试变红
- [x] Python 契约测试钉住 `pack_brain` 的 PyInstaller 参数和 `pack_mod` 的 exe 投放位置
- [x] `pack_brain.py --dry-run` / `--check` 参数正确；PyInstaller 6.22.3 实打成功。
      **最终产物 11,019,379 字节 / md5 `8070a9b33750ed52e3aa84e0ce41af33`**（含提示词库新默认 + 记忆功能）
- [x] exe 双层校验：`CArchiveReader` toc 含 `base_library.zip` + 解出 `encodings`
      （这是坏包判据——10:18 那次缺它，exe 起不来报 `No module named 'encodings'`）；
      启动握手 → boot（5 模型 / active=qwen3.7-flash / 6 动作）+ prompts + **chat_dir** 三帧齐全；
      8891/8895/8898/8899 试跑端口均收干净
- [x] `pack_mod.py` 完整投放正常；主工程 `dotnet build -c Release` 0 错误 0 警告
- [x] **部署到游戏目录（12-13 10:24）**：exe 与 DLL 均已投到 `Mod_DngScv` 包，
      源 / 暂存 / 游戏目录三处 exe md5 全对齐 `8070a9b3…`，DLL md5 `15c09242…`（含三方最新 C#；
      `ModCode/dll/` 仍只有一个 DLL）；密钥护栏 `audit_no_user_config` 通过。
      从**游戏目录那份 exe** 直接启动复验三帧齐全。8799 已空（无临时大脑占位）。
      与 qoder-记忆线 10:22 出包轮收敛到同一份产物，无分歧。
- [x] 真机（用户 10:37 确认）：游戏内按他设的键（实际 `Q`，默认才是 F7）打开面板 → **已连上大脑**。
      端到端验证自启链路：8799 空 → Launcher 拉起随包 exe → 按 Q 连上。同轮记忆线也确认连大脑、
      进档通讯录有人、气泡上屏、设置页目录小节出现。
- [ ] 真机续验：模型清单逐档显示、记忆功能（回放/压缩/翻页/改目录回执）、日志中文乱码、杀软误报
      —— 连上只是第一步，这些要用户在连上后继续点。
      **待投放**：用户改的热键文案 + 记忆线目录框修复都还在源码未进 DLL（当时游戏开着 pid 42716），
      关游戏后跑一次 `pack_mod.py` 同时带上。
- [x] 退出游戏后大脑自退、端口释放：12-13 假游戏 PID 看门狗实测——杀父后 2.0s 内
      brain 进程退出 + 8893 端口释放。KillTree（C# 侧 taskkill /T）未单独实机，但看门狗这条独立成立。
- [ ] 真机：中文路径下日志不乱码；杀软不误报
      —— 12-13 中文路径启动本身正常（WS 握手成功、模型清单正常）；日志走管道被缓冲看不到内容，
      乱码/杀软仍需游戏内 `braind.log` 与真实机器裁决。

## 落地清单

新增：
- `csharp/app/BrainLocatorCore.cs`（纯判据）、`csharp/app/BrainLocator.cs`（接线）
- `scripts/dev/pack_brain.py`（PyInstaller onefile）
- `tests/test_brain_bundle.py`（5 条契约）
- `docs/journal/2026-12-13-工坊自包含大脑/`（本文）

改动：
- `csharp/app/Launcher.cs`：用 BrainLocator 解析入口；环境变量契约（中文编码 + 清 PYTHONPATH）；
  `taskkill /T /F` 杀进程树；下发 `AI_WORD_PPID`
- `csharp/app/LauncherCore.cs`：第三个参数语义 `braindSet` → `entryFound`
- `csharp/app/Runtime.cs`：`TryStart` 传游戏根
- `csharp/app/Config.cs`：`braind` 降为可选手动覆盖，默认说明改为"不用配"
- `csharp/tests/harness/{Program.cs,aiword-harness.csproj}`：链接新判据、加 `--selftest` 入口、22 项检查
- `scripts/braind.py`：frozen 守卫 + 父进程看门狗（stdlib ctypes）
- `scripts/dev/pack_mod.py`：把 exe 投放到 `ModAssets/AIWordBrain.exe`（不在 `ModCode/dll`）


## 用户配置/密钥不进包（12-13 加护栏）

实证三层都干净：真密钥只在 `%LOCALAPPDATA%\AI_word\model_keys.json`（含 sk-ws-…），
项目目录里的 `sk-` 命中全是注释/测试桩；PyInstaller 归档 82 条目无一敏感文件名；
整个 exe 字节流 + 解包后内容都搜不到 `sk-`/模型 id/base_url/model_keys.json/active_id。
项目与编辑器工程里没有任何 json 配置文件。

加了一道打包护栏，防以后回归：`pack_mod.audit_no_user_config(stage)` 在投放前审计，
包里出现 `models.json`/`model_keys.json`/任何 `.json`/`.bak` 或 `sk-` 明文就拒绝投放。
契约 `tests/test_brain_bundle.py::test_no_user_config_can_leak_into_bundle` 钉死三道闸门
（投放审计 + pack_brain 无 `--add-data` + paths.py 数据根不写死开发机路径）；
变异验证：正常包放行、塞配置/明文密钥都被抓。全测试 159 项绿。

## 没验的（诚实列出）

- 没有干净机器 / 工坊上传链路，exe 随包走 + 杀软误报只能等真机裁决。
- `Assembly.Location` 在官方桥下是否为空串是 agent_loop 的实测，本项目未复验；
  候选表不依赖它，所以不影响结论。

## 收尾

- 详文留在本 README；完结后再考虑归档。
