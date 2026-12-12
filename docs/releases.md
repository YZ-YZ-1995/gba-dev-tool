# 版本与交付

## 当前交付

目前交付版本为 **究极绿宝石 V5.5.1 next108**。本版更新中毒激升、牵绊变身、发号施令的单体目标，并补充 82 个 M-D 招式回忆配对。GitHub 公开版本不附带存档。继续个人进度时，将选定的 ROM 与个人存档配对。 [更新说明](next108-delivery.md) · [M-D 规则实现](champions-md.md)

| 版本 | ROM SHA-256 | Mega 形态 |
| --- | --- | --- |
| [标准版 ROM](../outputs/究极绿宝石V5.5.1-next108-独立发行包/究极绿宝石V5.5.1-标准版.gba) | `eb08d184c73b67a568feebb811a436e7add79ca42610e4dd44e3e41be222523e` | 战后恢复 |
| [含修改器版 ROM](../outputs/究极绿宝石V5.5.1-next108-独立发行包/究极绿宝石V5.5.1-含修改器.gba) | `5aad79c4e4eea2aae8e732940acfc124e3e217e09e0995814a723f80d44d0572` | 战后恢复 |
| [含修改器永久 Mega 版 ROM](../outputs/究极绿宝石V5.5.1-next108-独立发行包/究极绿宝石V5.5.1-含修改器-永久Mega.gba) | `958bf97aed2f44ac11852274e29a6ec3900fdd124d66b6f0647f3deb19be2b6c` | 成功 Mega 后持续保留 |

原始发行清单包含本地验收样档的指纹。核对 GitHub 版本时只需检查所下载的文件。在含修改器的版本中，面对宝可梦中心电脑按住 R 再按 A 领取修改器，从背包「重要道具」打开。 [发行包校验清单](../outputs/究极绿宝石V5.5.1-next108-独立发行包/SHA256SUMS.txt)

### Mega 形态

为原先共用物种编号的 Mega 形态新增了 47 个独立内部编号（1320–1366），包括雷丘 X/Y、米立龙和三个 Mega Z。每个形态沿用该宝可梦的全国图鉴编号。按游戏原有条件在战斗中发动 Mega，永久版支持保留 96 种 Mega 形态。

双击 `启动工具.bat` 打开本版标准工程。选中宝可梦后打开「形态预览」，可查看同族常规、Mega、超极巨等形态的普通和异色正背面精灵图。

### 迁移个人存档

从 next102 至 next107 升级时，复制个人游戏内存档并改为所选 ROM 的同名 `.sav`。保存过新增独立形态的存档可在当前交付版继续使用。

如从 next101 升级，先在项目目录运行以下命令，将旧 Flash 存档中的退役道具迁移到对应的低编号。将迁移后的副本与所选 ROM 配对使用。

```powershell
python -B scripts/releases/next102_save.py "旧.sav" "新.sav"
```

### M-D 和晶化机制验收

三版验收包含发号施令双打实战、两项特性说明显示、原生牵绊变身和中毒激升判定、82 个新增回忆配对。晶化仍覆盖不同发动顺序，以及与搭档的 Mega、Z、极巨在同回合共存。 [三版验收](../artifacts/ue56-next108-development/champions-md-verification.json) · [晶化回归用例](../scripts/releases/checks/test_crystal_followup_mgba.py)

## 保留版本

### next103 验收

原生测试逐项检查 47 个新增形态的进化目标、战后恢复与体重。mGBA 验收包括雷丘 X/Y、米立龙三种原姿势、席多蓝恩、烈咬陆鲨 Z 与原有 Mega。永久版另检验卸下进化石、保存后重新读档、继续战斗与电脑存取，两种含修改器版本另检查新增编号的选取、写入与预览。[原生进化路线](../artifacts/ue56-next103-development/next103-compiled-mega-native.json) · [标准版实测](../artifacts/ue56-next103-development/next103-standard-mgba.json) · [含修改器版实测](../artifacts/ue56-next103-development/next103-modifier-mgba.json) · [永久 Mega 版实测](../artifacts/ue56-next103-development/next103-permanent-mgba.json)

### next102 交付与验收

| 文件 | SHA-256 |
| --- | --- |
| [标准版 ROM](../artifacts/ue56-next102-development/究极绿宝石V5.5.1.gba) | `69c16455b8b7a22d32b502f430e2aaf3a6dc0bad8f012b6adecafe06701647f7` |
| [含修改器版 ROM](../artifacts/ue56-next102-development/究极绿宝石V5.5.1（next102）-含修改器.gba) | `8aa2cd6981b763d3e6fb64a9b283faab51cf2868b901a7a59c58ae5f87f97479` |
| [含修改器永久 Mega 版 ROM](../artifacts/ue56-next102-development/究极绿宝石V5.5.1（next102）-含修改器-永久Mega.gba) | `e733bbddc0ff4f19d70c5a4302af2f3a92b9423b49b4f7ea4e172f4d515fc69d` |
| 三版共用全图鉴存档（本地归档） | `0cfa3a4af3daca101112979e37b5fc5db3b625113f1338e7222fe731c5293010` |
| 工程收藏存档（本地归档） | `d8d336c6a361d6728d66049514c0e8b4971b75b365846ceaf639339b337fd845` |

在两个含修改器版中，面对宝可梦中心的电脑，按住 R 再按 A 领取修改器，然后从背包的「重要道具」使用。永久 Mega 版支持 49 种有独立物种编号的 Mega 形态。雷丘 X/Y 等共用编号的扩展 Mega 和 Z 形态的专属战斗能力沿用原有战斗规则。

标准版在 mGBA 通过新游戏入口、两份迁移存档四个 Flash 世代的冷加载、背包、树果标签以及普通和极巨化对战检查。含修改器版通过 R+A 领取、宝可梦和道具预览及道具列表跳过退役编号检查。GBA 真机待验。[标准版实测](../artifacts/ue56-next102-development/next102-standard-mgba-69c16455.json) · [含修改器版实测](../artifacts/ue56-next102-development/next102-modifier-verification.json)

永久 Mega 版在 mGBA 通过实际发动 Mega、战后保持、队伍菜单取下进化石、原生存档冷读及第二场战斗检查。[永久 Mega 实测](../artifacts/ue56-next102-development/next102-permanent-mega-verification.json) · [永久 Mega 版修改器实测](../artifacts/ue56-next102-development/next102-permanent-mega-modifier.json)

### 版本沿革

next101 的原交付含 Excel 资料表和原版 ROM。保留的[标准工程基准](../workspace/default/base.gba)为《究极绿宝石 5.5 · 失落之古遗》，SHA-256 为 `54fcca2edaeb359867d7bd3fc5bd88687e84ea069488be1b0a011bb3eefae6cc`。

各构建的完整 SHA-256、事务数和相关验证记录见综合验收文件。next94 起命名使用 V5.5.1。

| 版本 | 主要改动 | 文件 |
| --- | --- | --- |
| next108 | 补充 M-D 三项战斗行为和 82 个招式回忆配对。 | [标准工程](../artifacts/ue56-next108-development/project) · [机制与配招验收](../artifacts/ue56-next108-development/champions-md-verification.json) · [M-D 技术说明](champions-md.md) |
| next107 | 校订新增招式、特性与道具说明，逐条核对游戏内换行和末字显示。 | [独立发行包](../outputs/究极绿宝石V5.5.1-next107-独立发行包/) · [标准工程](../artifacts/ue56-next107-development/project) · [机制验收](../artifacts/ue56-next107-development/catalog-wording-verification.json) · [文本显示验收](../artifacts/ue56-next107-development/catalog-layout-verification.json) |
| next106 | 按官作规则修正反刍、复仇、刷刷茶炮，更新游戏文本并复核换行。 | [标准工程](../artifacts/ue56-next106-development/project) · [机制验收](../artifacts/ue56-next106-development/official-rules-verification.json) · [文本显示验收](../artifacts/ue56-next106-development/official-text-layout-verification.json) |
| next105 | 同队的不同宝可梦可任意排序发动晶化、Mega 进化、Z 招式和极巨化。 | [归档目录](../artifacts/ue56-next105-development/) · [工程目录](../artifacts/ue56-next105-development/project) · [战斗验收](../artifacts/ue56-next105-development/crystal-coexistence-verification.json) |
| next104 | 先晶化后，同队的其他宝可梦可发动 Mega 进化、Z 招式和极巨化。 | [归档 ROM 与工程](../artifacts/ue56-next104-development/) · [战斗验收](../artifacts/ue56-next104-development/crystal-followup-verification.json) |
| next103 | 新增 47 个独立 Mega 形态编号。永久版覆盖 96 种 Mega。桌面编辑器可切换同族形态及普通、异色正背面预览。 | [归档 ROM 与工程](../artifacts/ue56-next103-development/) · [综合验收](../artifacts/ue56-next103-development/next103-play-verification.json) |
| next102 | 退役 754–767 共 14 个重复道具编号，保留对应低编号。迁移 33 处普通训练家持物和 7 处战斗设施持物索引。清空 70 个「喋兹喋兹喋兹」特性名称，保留编号和说明。 | [交付目录](../artifacts/ue56-next102-development/) · [工程目录](../artifacts/ue56-next102-development/project) |
| next101 | 发号施令生效时，米立龙在极巨飞冲等招式结算后保持隐藏。 | [ROM](../artifacts/ue56-next101-development/究极绿宝石V5.5.1.gba) · [综合验收](../artifacts/ue56-next101-development/next101-verification-897a89c6.json) · [雨天双打](../artifacts/ue56-next101-development/next101-commander-redraw-897a89c6.json) |
| next100 | 极巨化在第三回合结束时还原，发动回合计入。修复极巨招式低伤害以及米立龙的战斗图和生命值栏显示。 | [ROM](../artifacts/ue56-next100-development/究极绿宝石V5.5.1.gba) · [综合验收](../artifacts/ue56-next100-development/next100-verification-ee5536fa.json) · [对战实测](../artifacts/ue56-next100-development/next100-battle-fixes-ee5536fa.json) |
| next99 | 恢复原版开机声明，核对标题、新游戏和继续游戏。 | [ROM](../artifacts/ue56-next99-development/究极绿宝石V5.5.1.gba) · [综合验收](../artifacts/ue56-next99-development/next99-verification-f7015e80.json) · [开机实测](../artifacts/ue56-next99-development/next99-startup-notice-f7015e80.json) |
| next98 | 保存确认和训练家卡显示四位图鉴数量，队伍、能力页和对战显示四位 HP，后备宝可梦可查看当前战斗形态特性。 | [ROM](../artifacts/ue56-next98-development/究极绿宝石V5.5.1.gba) · [综合验收](../artifacts/ue56-next98-development/next98-verification-9e1e4b21.json) · [界面实测](../artifacts/ue56-next98-development/next98-display-9e1e4b21.json) |
| next97 | 超级席多蓝恩获得遇水凝固。超级米立龙三种姿势获得特上（暂译）。 | [ROM](../artifacts/ue56-next97-development/究极绿宝石V5.5.1.gba) · [综合验收](../artifacts/ue56-next97-development/next97-verification-cec96d84.json) · [对战实测](../artifacts/ue56-next97-development/next97-mega-abilities-cec96d84.json) |
| next96 | 「继续游戏」页支持四位图鉴数量。 | [ROM](../artifacts/ue56-next96-development/究极绿宝石V5.5.1.gba) · [综合验收](../artifacts/ue56-next96-development/next96-verification-b4b1bb8b.json) |
| next95 | 修复全国图鉴 962 至 1025 号的列表显示。列表和详情支持四位编号，左侧已见和已捕获计数可显示 1025。 | [ROM](../artifacts/ue56-next95-development/究极绿宝石V5.5.1.gba) · [综合验收](../artifacts/ue56-next95-development/next95-verification-0fd83056.json) |
| next94 | 树果标签翻页可双向跳过无标签条目，退出时回到当前树果，并将相关代码纳入工程校验。 | [ROM](../artifacts/ue56-next94-development/究极绿宝石V5.5.1.gba) · [综合验收](../artifacts/ue56-next94-development/next94-verification-b148e899.json) |
| next93 | 补齐背包树果编号，调整太晶和星晶演出，修复新版 Mega、全能海豚侠和星晶太乐巴戈斯的战斗详情外观及星晶攻击触发变色。 | [ROM](../artifacts/ue56-next93-development/究极绿5.6-next93-太晶演出与形态修复.gba) · [综合验收](../artifacts/ue56-next93-development/next93-verification-9c74690f.json) |
| next92 | 修复背包数量三位显示，将太晶珠迁到重要道具栏，为太晶及星晶提供独立菜单图标和持续晶化效果。 | [ROM](../artifacts/ue56-next92-development/究极绿5.6-next92-背包数量与太晶外观.gba) · [综合验收](../artifacts/ue56-next92-development/next92-verification-bac04d8b.json) |
| next91 | 重排 20 件太晶道具的说明，区分太晶和星晶演出，加入星晶太乐巴戈斯战斗外观与归零化境说明。同名收藏存档采用最终进化形态。 | [ROM](../artifacts/ue56-next91-development/究极绿5.6-next91-星晶演出与收藏更新.gba) · [综合验收](../artifacts/ue56-next91-development/next91-verification-90139402.json) · [存档验收](../artifacts/ue56-next91-development/next91-collection-90139402.json) |
| next90 | 本地单打和双打加入 18 种太晶属性及星晶属性，支持碎块赋予和太晶珠取消。 | [ROM](../artifacts/ue56-next90-development/究极绿5.6-next90-太晶化与星晶化.gba) · [综合验收](../artifacts/ue56-next90-development/next90-verification-eb999a55.json) |

当前游戏内容、资料来源和待验事项见[内容与验收范围](content.md)。
