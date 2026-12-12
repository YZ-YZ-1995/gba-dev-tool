# 目录与脚本索引

## 文件放在哪里

| 路径 | 内容与用途 |
| --- | --- |
| [`run.py`](../run.py)、[`启动工具.bat`](../启动工具.bat) | 启动脚本打开本机浏览器修改器。`run.py` 还提供桌面修改器、工程管理和开发命令。 |
| [`src/gba_tool/`](../src/gba_tool/) | 编辑器、ROM 适配器和可复用的安装逻辑。`dev_tools.py` 维护 GUI 与 CLI 共用的开发命令和表单参数。字符映射、数据包及辅助程序在 `src/gba_tool/data/`。 |
| [`scripts/`](../scripts/)、[`tests/`](../tests/)、[`docs/`](./) | 开发脚本、回归用例、测试夹具、开发与交付说明。下一节按用途列出入口。 |
| `workspace/base/`、`workspace/default/` | 前者存本地 5.5 ROM 变体及对应存档，后者存通过指纹验证的基础编辑工程。两者布局和用途不同。 |
| `workspace/<主题>/` | 每项新功能的独立开发工程，用 `run.py fork` 建立。保留配套的 `base.gba` 和 `project.json`，`history/` 存工程清单的历史备份。候选构建和报告也可放在主题目录下。 |
| `artifacts/ue56-nextNN-development/` | 各版本的归档工程、已命名构建、校验记录和验收用存档。发布版本通过归档指纹和事务回放来复核。 |
| `artifacts/build-inputs/`、`references/` | 固定的构建输入与资料来源。若脚本校验文件指纹，请保留匹配的原文件及路径。素材与资料授权见各来源的说明。 |
| `artifacts/emulator/`、`artifacts/research_lib/` | 本地模拟器核心及原生研究依赖。`artifacts/存档备份/` 保管本地存档备份。 |
| `outputs/` | 独立发行包、正式资料表和历史展示资料。新交付使用单独子目录。 |

归档与发布脚本使用固定相对路径。整理本地数据时保留这些路径，在 `workspace/` 下按功能新建工作副本。网页测试截图和临时快照放在 `output/playwright/` 和 `.playwright-mcp/`，可与 Python 字节码缓存一同清理。使用 Git 时，[忽略规则](../.gitignore)会排除 ROM、存档、工作工程、归档、外部资料及发行输出。迁移工作环境时，按需要另外携带本地输入。`tests/fixtures/` 内的小型补丁夹具和校验元数据是测试源码的一部分。

## 按任务选择脚本

| 任务 | 入口与边界 |
| --- | --- |
| 日常编辑、内容预检、构建和补丁 | `run.py` 和 `启动工具.bat`。批量操作优先从 CLI 调用，流程见[开发与验证](development.md)。 |
| 核对 ROM 布局与兼容性 | `audit_rom_variant.py` 对比候选和已验证基准。`audit_capacity.py` 盘点基准的表容量和空间，`audit_expansion.py` 复核计数、原生字面量和指针证据，`audit_content_catalog.py` 产出原生效果、进化方式和携带道具的统计。项目当前状态用 `run.py capacity` 或 `run.py content-catalog` 查询。 |
| 更新网页地址图 | [audit_next108_rom_map.py](../scripts/audit_next108_rom_map.py) 读取标准版 ROM，调用同目录的 `audit_next108_*.py` 核对地图与天气、脚本、代码、字库、文本、训练家图像、旧表和联机镜像。另见[图像比对](../scripts/audit_next108_archived_graphics.py)、[文本索引](../scripts/audit_next108_messages.py)和[旧进化表](../scripts/audit_next108_extra_data.py)。[审计命令和输入](development.md#复核-next108-地址图) |
| 复查早期扩容证据 | `research_move_addition.py`、`research_ability_item_addition.py`、`research_species_addition.py`。这些探针针对早期的已知布局和编号，新的 ROM 粗查可从 `audit_rom_variant.py` 开始。 |
| 重建参考数据 | `build_gen9_pack.py` 从本地固定资料生成 `src/gba_tool/data/gen9.json`。`build_sv_champions_dataset.py` 会访问数据源并刷新 `references/sv-champions/`，在专门更新来源的任务中运行。 |
| 用已有装配报告补齐数据 | `import_assembled_evolutions.py` 和 `import_assembled_encounters.py` 接收已有工程、导入报告及输出计划。按各自 `--help` 提供输入，应用时优先输出到新的工程目录。 |
| 检查编辑器和内容事务 | `verify_local_rom.py` 覆盖表格往返、资源、撤销、构建和补丁。`verify_additions.py` 复用 [JSON 蓝图](content-blueprint.example.json)验证物种、招式、特性和道具的新增。两者使用临时工程。 |
| 验证原生逻辑及画面 | `build_native_helpers.py` 用 LLVM 编译 `scripts/native/` 下的 Thumb 辅助程序，与包内二进制比较。`tests/native_battle_harness.py` 和 `tests/support/` 提供测试辅助。`emulator_smoke.py` 以 mGBA 检查候选 ROM 能否运行及产生画面，具体剧情、机制和存档需要相应的场景测试。 |
| 回放或复验旧版 | `scripts/releases/build_nextNN.py` 保留每版具体的构建方式，子命令以各脚本 `--help` 为准。`release_tools.py` 提供工程回放、预算和收据写入，`edition_release.py` 复用三版构建及验收流程。`scripts/releases/checks/` 保存对应的原生、mGBA 和样档检查。`next102_save.py` 用于将 next101 存档迁移为新文件。 |
| 核对与打包当前交付 | `build_next108.py` 的 `stage` 构建并验证三版，`test` 复测归档三版，`package` 在新目录或空目录生成独立发行包并验证全图鉴样档。 [M-D 技术说明](champions-md.md) |

`artifacts/.game-public-workbook/` 还保存历史资料表的提取、生成和检查脚本。部分 `.mjs` 依赖原机器的 Node 运行时绝对路径。后续要维护的资料表生成脚本宜放入 `scripts/`，把输入表、输出路径和运行时依赖作为明确参数或文档约定。[next107 更新说明](next107-delivery.md)

## 命令速查

在项目根目录使用 Python 3.11 或更高版本。`gui` 桌面窗口还需要 Tkinter。以下审计示例读取本地基准和候选，显式指定的报告路径应使用新文件。

```powershell
python -B run.py --help
python -B run.py web --latest
python -B run.py tools --help
python -B run.py rom-profiles
python -B run.py tools audit-capacity --rom workspace/default/base.gba
python -B run.py tools audit-expansion workspace/default/base.gba
python -B run.py tools audit-content --rom workspace/default/base.gba --json artifacts/catalog-review.json
python -B run.py tools audit-variant "候选.gba" --baseline workspace/default/base.gba --json artifacts/variant-review.json
```

独立校验可选用下列命令。`verify_local_rom.py` 跑临时构建并写指定报告，`verify_additions.py` 的通过结果覆盖事务与字节结构，其空间夹具为测试用途。

```powershell
$env:PYTHONPATH = "src;artifacts/research_lib"
python -B -m unittest discover -s tests
python -B run.py tools verify-rom workspace/default/base.gba --report artifacts/local-check.json
python -B run.py tools verify-additions --rom workspace/default/base.gba --output artifacts/additions-check.json
python -B run.py tools native-helpers
python -B run.py tools emulator-smoke "候选.gba" --core artifacts/emulator/mgba_libretro.dll
python -B scripts/releases/build_next108.py --help
```

基础编辑器使用 Python 标准库。原生 CPU 用例依赖 Unicorn，招式证据反汇编需要 Capstone，两者随仓库放在 `artifacts/research_lib`，加入 `PYTHONPATH` 后即可使用。Thumb 辅助程序编译需要 llvmlite。mGBA 场景需要与本机匹配的 Libretro 核心，部分场景和冒烟截图输出依赖 Pillow。完整测试还可能读取本地基准 ROM、固定资料或保留版本。汇总结果时记录跳过的用例，发布验收应保留实际运行的场景和输入指纹。
