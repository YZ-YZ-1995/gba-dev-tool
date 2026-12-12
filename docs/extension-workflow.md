# 扩展开发指南

## 选择入口

| 想做的改动 | 从哪里开始 | 验收重点 |
| --- | --- | --- |
| 修改已有编号的数值、名字、说明、学习列表或兼容性 | 用桌面编辑器，或用 `get` 查看字段、`set --data` 修改。批量处理可用 `export`、`import`。 | 重开工程读回字段，检查文本及菜单显示。 |
| 用已有行为新增一个招式、道具、特性或物种 | 用 `content-catalog` 确认已有行为，填写 [内容蓝图](content-blueprint.example.json)，依次运行 `content-plan`、`content-apply`、`content-verify`。 | 新条目本身，以及学习、携带、获取等引用入口。 |
| 批量导入已收录的世代资料 | 用 `gen9-catalog` 查键名，以 `gen9-plan` 核对映射、容量和拒绝原因，再执行 `gen9-apply`。 | 保存应用报告，在工程中核对实际 ID、对应文本、学习和进化引用。 |
| 增加真正的新战斗效果、场外行为或玩法 | 先在 `src/gba_tool/` 写入经过证据核验的实现和安装事务，再把它接到对应的内容导入或发布入口。 | 触发和不触发的路径、与旧机制的交互、事务重放及游戏内场景。 |

桌面工作流从修改器顶部的「开发工具」开始。可在窗口内运行审计、验证、模拟器检查和装配。`python -B run.py tools --help` 提供相同工具的批量入口。完整文件职责见 [目录与脚本索引](script-index.md)。

## 1. 为功能建立工作工程

```powershell
python -B run.py rom-profiles
python -B run.py fork workspace/default workspace/my-feature
python -B run.py capacity workspace/my-feature
python -B run.py content-catalog workspace/my-feature --kind summary
```

上例使用基础工程，便于验证首次新增。要延续现有游戏版本，可把 `fork` 的来源换成 `artifacts/ue56-next108-development/project`。分支包含当前已保存的事务和批准空间，目标目录必须是新的。来源是已验证的独立 ROM 时，可用 `create <ROM> <新工程目录>` 建立工程。用 `inspect <ROM>` 核对来源指纹和写入状态。

把新需求涉及的条目、触发条件、已有模板或原生入口、获取方式及验收场景记在同一改动里。未发布的配置和报告可放在功能工作目录。要长期维护的配置、原生代码及测试分别放入对应的源码目录。

## 2. 复用已有行为

以 [示例蓝图](content-blueprint.example.json) 为格式参考，保留 `format` 和本次需要的节，另存到工作目录。示例同时用在四类新增内容的临时工程验收中。

在打开的工程中，进入「开发工具」→「内容蓝图」，选中文件并点「预检」。通过后点「应用到当前工程」，再点「回读验证」。这三个操作使用修改器中已应用的工作数据。应用可撤销，验证通过后用「保存项目」写入工程清单。用脚本批量运行时，使用下方的命令。

- **招式**　用 `content-catalog <工程> --template <模板编号>` 查询经审核的模板。模板带有原生效果、目标、几率和动画映射。按需填写名称、说明及可编辑字段，核对升级、蛋招式及学习器入口。
- **道具**　通用新增使用已验证的 181 号模板。用 `content-catalog <工程> --kind acquisition` 查获取方式。通用蓝图支持野生携带。商店、赠送或专用使用回调需要已有的对应机制安装器或独立实现。
- **特性**　通用效果入口为 `earth_eater`。首次安装默认吸收属性 4，首次选用其他属性时需要同步填写说明。已装入的触发属性可省略或再次声明为相同值。
- **物种**　用项目内部编号填写学习招式、特性、道具与进化目标。种族值顺序为 HP、攻击、防御、速度、特攻、特防。`tm` 和 `tutor` 配置该物种的兼容位，`tm_moves` 和 `tutor_moves` 会改动整个游戏共用的目录槽位。

通用蓝图使用固定的首批槽位。物种、招式、特性和道具的编号分别为 1200、938、342、800。继续在已有版本中添加条目前，先查看这些编号的占用情况。扩容用 `capacity` 核对表与空间，额外编号的引用、学习或获取方式和运行时行为需逐项接入。

```powershell
$featureProject = "workspace/my-feature"
$featureSpec = "$featureProject/content.json"
python -B run.py content-plan $featureProject --file $featureSpec
```

确认 `status` 为 `ready`，记录警告中的分配和兼容限制，再运行应用和回读。容量报告中的候选空间需有独立的归属和引用证据，测试夹具里的 FF 区域仅供事务验收。见 [原生数据与分配](rom-internals.md)。

```powershell
python -B run.py content-apply $featureProject --file $featureSpec
if ($LASTEXITCODE -ne 0) { throw "内容应用失败" }
python -B run.py content-verify $featureProject --file $featureSpec --output "$featureProject/content-verification.json"
if ($LASTEXITCODE -ne 0) { throw "内容验证失败" }
python -B run.py validate $featureProject
```

在脚本中，可用退出码 2 识别 `content-plan` 被阻止、`content-verify` 失败或 `validate` 存在错误，详细问题和跳过项在 JSON 中。

## 3. 实现原生机制

1. **收集证据。** 记录基准和候选 ROM 的 SHA-256，确认原有调用点、指针、字段宽度及可用空间。可用 `run.py tools audit-expansion` 看原始计数和引用，用 `run.py analyze`、`pointer-audit` 检查当前工程。字面量匹配只是定位线索。
2. **就近复用。** 招式模板和映射参照 `native_gen9_moves.py`。特性触发器可参照 `thermal_exchange.py` 的 `authorize`、`install`、`validate`。道具携带效果可参照 `fairy_feather.py` 对已有行为和获取路径的核验。上述文件在 `src/gba_tool/`，对应的测试在 `tests/`。
3. **接入事务与重放。** 在安装前确认原始和工作字节符合预期。用 `Project` 和 ROM 事务写入，跨表变更一并提交。需要新授权区域的安装器，参照现有模块在 `Project` 初始化和重开时恢复权限，并在验证阶段检查安装后的结构。允许正在使用的旧版本继续重开和重放。涉及训练师校验覆盖范围时，沿用 `native_trainer_integrity` 的校验和刷新方式。
4. **分层验证。** 用测试覆盖拒绝条件、已验证的字节变化及撤销/重做。修改原生运行逻辑时，使用现有的 Unicorn 测试辅助并验证目标场景。构建本地候选后，在 mGBA 验证触发、跳过和与其他机制交互的路径。道具还需检查获取、背包或持有状态。涉及存档时用副本验证跨版本读写。

若要接入其他 ROM 家族，先在 `rom_profiles.py` 和 `adapters.py` 审核指纹及布局，再为相关表、钩子、资源和重放路径补齐独立证据。工具可检查未知镜像的头和指纹。现有写入器和版本发布脚本依赖已核实的布局。

## 4. 复核和归档

用 `run.py build <工程> <新 ROM 路径>` 生成候选镜像和构建报告，也可用 `patch-create <工程> <新补丁路径>` 生成基于审定基准的补丁。用 `run.py tools emulator-smoke <候选 ROM>` 检查启动和画面，按功能运行专门的验收场景。归档时记录输入和工作镜像指纹、使用的配置、验证报告以及实际测试过的场景。

对于延续现有三版发行链的新版本，可在 `scripts/releases/` 写薄版本配方并复用 `edition_release.stage_release`。配方传入上一版三个 ROM 的已审核指纹、记录事务并返回证据的 `install(project)`，以及可由 Windows 工作进程调用的模块级 `verify(path, digest)`。验收函数返回 `status="pass"` 及实际 `rom_sha256`，共享流程检查三个版本的差异、标准工程重放和报告，成功后建成具名归档。可用 `verified_stage` 复核归档，具体说明、样档和独立打包规则由版本配方负责。 [发布构建](development.md#发布构建) · [next108 配方](../scripts/releases/build_next108.py)
