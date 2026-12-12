# 开发与验证

## 运行环境

需要 Python 3.11 及以上版本。浏览器修改器和命令行可以直接运行。桌面窗口和对应界面测试需要 Tkinter。

`启动工具.bat` 会依次探测 `GBA_TOOL_PYTHON`、`python`、`py`、Anaconda 和用户目录下的 Python 3.x，选出第一个符合版本要求的解释器。可用环境变量直接指定。

```powershell
$env:GBA_TOOL_PYTHON = "C:\ProgramData\anaconda3\python.exe"
```

用 `python -B run.py web --no-browser` 只启动本机服务，可使用终端输出的地址手动打开浏览器。运行 `python -B run.py gui` 可使用 Tkinter 桌面窗口。

## 工程与 ROM

编辑器读取 `workspace/default/base.gba` 中经过审计的 5.5 基准，SHA-256 为 `54fcca2edaeb359867d7bd3fc5bd88687e84ea069488be1b0a011bb3eefae6cc`。工程的 `project.json` 保存修改事务、批准空间和工作 ROM 指纹，`history/` 存放清单备份。重开工程时会校验基准并重放事务。保存可持久撤销和重做，构建输出独立 ROM 和报告。

编辑器 0.8.0 可直接打开旧版清单。保存需要共享空间快照的大工程时，会自动写成格式 2，原清单保留在 `history/`。格式 2 需要 0.8.0 或更新的编辑器。读取与写入共用 128 MiB 上限。同一工程在两个窗口打开时，第二个保存的窗口如遇版本冲突，请先记下本窗口的改动，重开工程后再应用。

修改器默认按版本号打开最新标准交付工程。启用工程缓存时，第一次完整校验成功后会在当前用户的系统临时目录保存工程状态。下次打开同一工程时，用基准 ROM、工程清单和工具文件的指纹确认缓存是否适用。命令行的工程校验会重放事务并检查 ROM。

`fork <已保存工程> <新目录>` 会校验并复制基准和清单，保留事务、重做记录及批准空间。游戏存档、构建产物和 `history/` 中的历史清单备份由原目录保管。开发新功能时，可从基准工程或具名版本工程分支。

`workspace/base/究极绿宝石5.5.gba` 的指纹为 `2c33a082a8d8d3ee70e8ba36f9f565572d4ac0510b4b9b31099de0413702a8ac`。它有独立的存档和表布局，是游戏内修改器的来源 ROM。桌面工具对该指纹开放只读识别。

## 常用命令

桌面修改器顶部的「开发工具」提供审计、验证和装配能力。面板会填入当前工程的基准 ROM、已保存工程与工作指纹。在桌面编辑器中打开配有工程的 ROM，或完成一次构建后，可直接用该文件执行模拟器启动检查。

报告路径可留空，任务完成后在面板查看结果并按需保存。装配读取磁盘上的已保存工程，填写新工程路径才会应用。需要让装配看到最新编辑时，先关闭面板并保存项目。

```powershell
python -B run.py --help
python -B run.py web --latest
python -B run.py gui --latest --tools
python -B run.py tools --help
python -B run.py rom-profiles
python -B run.py inspect "workspace/base/究极绿宝石5.5.gba"
python -B run.py fork workspace/default workspace/my-feature
python -B run.py tables workspace/my-feature
python -B run.py capacity workspace/my-feature
python -B run.py content-plan workspace/my-feature --file docs/content-blueprint.example.json
python -B run.py gen9-catalog --kind species
```

用 `build <工程目录> <新 ROM 路径>` 构建，用 `patch-create` 和 `patch-apply` 交换 IPS/BPS。具体参数用各子命令的 `--help` 查看。[扩展开发指南](extension-workflow.md)包含从预检、应用到回归验收的流程。

桌面工具可编辑物种、招式、特性、道具、进化、升级及蛋招式、机器与教学兼容、全国图鉴，以及支持的精灵图像与调色板。可导出叫声 WAV，亦可复用已有叫声。资源需要增长或与其他条目共享时，按已批准的范围分配并更新指针。

通用扩容评估针对原始 5.5，额外槽位上限依次为物种 120、招式 92、特性 47、道具 388。实际可扩容数量还取决于工程已批准的空间。通用内容导入通过 `content-plan`、`content-apply`、`content-verify` 或 `gen9-plan`、`gen9-apply` 处理已核实的字段。新增战斗机制需要对应的原生实现。

## 复核 next108 地址图

浏览器按需从本机服务读取 [next108_rom_map.json](../src/gba_tool/data/next108_rom_map.json)。重跑审计需要这个文件和其中 `rom.file` 指向的标准版 ROM。脚本先核对长度和 SHA-256，再复用已有的基础标注、补充证据、地图细目和图像归属，重算其余区段。请保留内置 JSON，它也是审计输入。

```powershell
python -B scripts/audit_next108_rom_map.py
python -B scripts/audit_next108_rom_map.py --write
$env:PYTHONPATH = "src;artifacts/research_lib"
python -B -m unittest discover -s tests -p "test_next108*.py"
python -B -m unittest discover -s tests -p "test_web*.py"
```

第一条只打印统计。`--write` 只更新内置地址图，重启本机服务后载入新版。外部证据文件须与 ROM 同指纹。`--evidence`、`--map-details`、`--image-owners` 分别替换相应证据集，传参时提供该类的完整数据。复查时留意以下几点。

- 以半开区间合并重复覆盖。已确认用途、仅识别格式和连续填充三项之和为 `classifiedBytes`。再加待核验、核准空段和 FF 候选，应恰好为 33,554,432 B。工程改动可与内容重叠，单独显示。
- 新的用途标注须有实读证据。仅确认压缩流、双帧图标或字库变体的结构时，保留在「仅识别格式」。地图脚本的标签、类型和区间相同时，只显示一条记录，保留原补充证据。再次执行 `--write` 应得到相同文件校验值。
- 复核地图细目时，用 [audit_next108_map_names.py](../scripts/audit_next108_map_names.py) 对同一标准版 ROM 分别运行普通模式和 `--tilesets-only`，以 `--output` 分别保存两份结果。重建时各传一次 `--map-details`。最长道路的单轴上限为 140 格。新旧布局目录一致但缺少地图头的条目，只按边界、网格与主副图集标注，不猜地图名。
- [图像比对](../scripts/audit_next108_archived_graphics.py)只扫描未占用的区间。分别按声明长度和完整末标记解码，再核对输入消耗量和输出前缀。旧副本不添加现用 `owners`。压缩前段与相邻资源共享最后一字节时，该字节归相邻现用资源，前段不声明为完整 LZ10 流。
- 在浏览器试查 `0x00E3CF64`、`0x00A908D4`、`0x0053FF6F`，分别核对字形、推定图标和待核验线索。搜「喷火龙」并选「升级招式」，检查共用记录的关联条目。测试窄屏目录、地址图与编辑页往返时，确认草稿仍在。
- 界面回归时，检查 375、768、1024、1440 像素宽度和横屏布局。用两项越界种族值测试错误定位，修正一项后确认另一项提示仍在。用键盘调整或移除升级招式，确认焦点回到列表。弹窗打开时按 `Ctrl+S` 不应提交外层草稿。

## 验证

```powershell
$env:PYTHONPATH = "src;artifacts/research_lib"
python -B -m unittest discover -s tests
python -B run.py tools verify-rom
python -B run.py tools verify-additions
python -B run.py tools native-helpers
python -B run.py tools emulator-smoke "artifacts/ue56-next108-development/究极绿宝石V5.5.1.gba"
```

`artifacts/research_lib` 提供 Unicorn 和 Capstone，原生 CPU 用例和招式反汇编依赖它们；缺少时相关用例无法运行。`verify-rom` 和 `verify-additions` 在临时工程上操作。mGBA 验证使用 libretro 核心，`emulator-smoke` 可通过 `--core` 指定本地核心。`native-helpers` 使用 LLVM 核对随包分发的 9 个 Thumb 辅助程序，源文件位于 `scripts/native/`。脚本及额外依赖见 [目录与脚本索引](script-index.md)。

全量测试的主要耗时在反复重放大工程的 747 笔事务。部分用例依赖本机资源，汇总结果时需单列跳过项。

| 情况 | 影响 |
| --- | --- |
| 缺少 next108 标准版 ROM | 需要回读发行 ROM 的地址审计用例 |
| 解释器缺少 Tkinter | `test_cli` 的 4 个 GUI 启动用例 |
| 缺少 `artifacts/ue56-petal-dance-ambiguity.json` | `test_gen9_learnsets` 的证据摘要校验 |
| 没有带构建报告的归档交付版 | `test_native_metronome_bans` 的 3 个用例 |

`test_native_metronome_bans` 需要一份已安装节拍器禁用表的 ROM。它优先读环境变量 `UE56_METRONOME_ROM`，否则自动使用 `artifacts/` 下最新的归档交付版。归档缺失时才跳过。

`scripts/releases/checks/test_official_rules.py` 期望的是 next106 的说明文本，next107 已把其中 35 条改写得更具体，因此它对 next108 及之后的 ROM 会断言失败。这是检查脚本过期，不是 ROM 问题；需要复核旧版说明时再使用它。

## 发布构建

生成 next108 独立发行包时，请指定新的或空的目录。打包命令从归档提取三个版本和全图鉴样档，在 mGBA 逐版从标题画面读取队伍与图鉴，并生成 `SHA256SUMS.txt`。`stage` 从 next107 归档重建或核验 next108，`test` 复测归档三版的战斗机制和配招。

```powershell
python -B scripts/releases/build_next108.py stage
python -B scripts/releases/build_next108.py test
python -B scripts/releases/build_next108.py package "outputs/next108-发行副本"
```

早期版本的重放与验收命令如下。

```powershell
python -B scripts/releases/build_next90.py replay
python -B scripts/releases/build_next101.py replay
python -B scripts/releases/build_next101.py test
python -B scripts/releases/verify_next101_modifier.py
```

next90 的发布工程是版本链起点。各版本的 `replay` 从保留工程重建并核对发布字节。`test` 运行对应版本的原生或 mGBA 验收。next91 至 next101 的构建入口为 `freeze` 和 `publish`，其中 `freeze` 要求对应的目标版本目录尚未创建。`verify_next101_modifier.py` 验证游戏内修改器版。

字节校验、单元测试、mGBA 场景及真机测试覆盖的范围见[内容与验收范围](content.md)。

[原生数据与分配](rom-internals.md)记录独立复核偏移和写入约束。[新增内容配置示例](content-blueprint.example.json)可用于预检。
