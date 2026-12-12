# V5.5.1 招式、特性与道具实现索引

编号和名称基于 next107 标准 ROM 的回读，M-D 更新随 next108 补入。表中的源码是安装该条目或改变其行为的入口。表首指针、地址换算、构建和验收见 [ROM 修改实现](rom-modification-guide.md)。累计数值和获取位置见[交付资料表](../outputs/究极绿宝石V5.5.1-next108-独立发行包/究极绿宝石V5.5.1资料.xlsx)。

## 69 个新增招式

| ID | 招式 | 在 ROM 中怎样结算 |
| --- | --- | --- |
| 938 | 太晶爆发 | 常态读一般属性特殊行。晶化后由属性与分类钩子读取晶化属性及计入等级变化的双攻。星晶状态提高威力，实际造成伤害后通过原生能力分支降双攻。 [晶化招式](../src/gba_tool/native_terastal_moves.py) |
| 939 | 线阱 | 复用接触惩罚型守住路径，记录当回合防护种类，对接触攻击者降速度。 [防护反击](../src/gba_tool/native_guard_reactions.py) |
| 940 | 下压踢 | 在命中路径处理混乱追加效果，未中分支接原飞膝踢的坠落伤害。 [下压踢](../src/gba_tool/native_axe_kick.py) |
| 941 | 扫墓 | 接濒死事件统计队伍次数，出招时按计数提高威力。 [扫墓](../src/gba_tool/native_last_respects.py) |
| 942 | 琉光冲激 | 复用伤害后降低目标能力脚本，参数指定特防降两级，并写强行清单。 [原生招式映射](../src/gba_tool/native_gen9_moves.py) |
| 943 | 上菜 | 命中后的追加流程读取发号施令关系及米立龙姿势，更新吃吼霸对应能力。亲子爱每次行动只结算一次提升。 [发号施令与上菜](../src/gba_tool/native_commander.py) |
| 944 | 喷射拳 | 用普通伤害模板，设置水属性、先制度 `+1` 和拳类标签。 [喷射拳](../src/gba_tool/native_jet_punch.py) |
| 945 | 辣椒精华 | 复用原生目标能力脚本，同一次变化提高攻击并降低防御，各两级。 [辣椒精华](../src/gba_tool/native_spicy_extract.py) |
| 946 | 疾速转轮 | 复用伤害后降低自身能力的原生脚本，设置速度降两级。 [疾速转轮](../src/gba_tool/native_spin_out.py) |
| 947 | 鼠数儿 | 扩展原生多段循环至十段，常态逐段判定命中，连续攻击与机变骰子走独立分支。 [鼠数儿](../src/gba_tool/native_population_bomb.py) |
| 948 | 冰旋 | 命中后调用原生场地结束命令。 [冰旋](../src/gba_tool/native_ice_spinner.py) |
| 949 | 巨剑突击 | 攻击后标记使用者，受击时由命中及伤害钩子处理必中与双倍伤害，固定伤害使用独立结算；行动状态由原生时序清理。 [巨剑突击](../src/gba_tool/native_glaive_rush.py) |
| 950 | 复生祈祷 | 接原队伍菜单选择倒下的合法后备，恢复一半最大 HP，必要时交回原生出场流程。 [复生祈祷](../src/gba_tool/native_revival_blessing.py) |
| 951 | 盐腌 | 从追加效果写入目标的战斗位，回合末调用原 HP 扣减脚本，普通目标扣最大 HP 的 1/16，水或钢 1/8，换下清除。 [盐腌](../src/gba_tool/native_salt_cure.py) |
| 952 | 三连钻 | 使用原生三段连续攻击脚本，走同一套命中与多段流程。 [三连钻](../src/gba_tool/native_triple_dive.py) |
| 953 | 晶光转转 | 将中毒接入原旋转清除流程，继续处理自身束缚和己方场地障碍。 [晶光转转](../src/gba_tool/native_mortal_spin.py) · [施招者濒死时的清除](../src/gba_tool/champions_faint_spin.py) |
| 954 | 描绘 | 复用扮演的合法特性检查及写入路径，并对存活搭档应用同一目标特性。 [描绘](../src/gba_tool/native_doodle.py) |
| 955 | 甩肉 | 调用原扣除半数最大 HP 和能力变化逻辑，提升攻击、特攻、速度。 [甩肉](../src/gba_tool/native_fillet_away.py) |
| 956 | 仆刀 | 普通伤害行设置命中值 `0` 绕过常规命中检查，并加锋锐清单。 [原生招式映射](../src/gba_tool/native_gen9_moves.py) |
| 957 | 千变万花 | 命中值 `0` 加必定要害清单，各自负责命中和要害。 [原生招式映射](../src/gba_tool/native_gen9_moves.py) |
| 958 | 闪焰高歌 | 复用伤害后提升自身能力的脚本，参数指定特攻，并装入相关标签。 [闪焰高歌](../src/gba_tool/torch_song_evidence.py) |
| 959 | 流水旋舞 | 复用蓄能焰袭的伤害后速度提升脚本，另加入舞者和强行识别路径。 [原生招式映射](../src/gba_tool/native_gen9_moves.py) · [舞者](../src/gba_tool/aqua_step_dancer.py) |
| 960 | 怒牛 | 接劈瓦类拆墙，按肯泰罗形态解析招式属性，另补极光幕。 [怒牛](../src/gba_tool/native_raging_bull.py) · [拆墙](../src/gba_tool/native_screen_break.py) |
| 961 | 淘金潮 | 追加效果使全场多目标攻击结束后只降自身一次特攻，金币累计后由原生胜利奖金路径发放。 [淘金潮](../src/gba_tool/native_make_it_rain.py) · [结算金币](../src/gba_tool/native_make_it_rain_payout.py) |
| 962 | 精神剑 | 电气场地生效时，在威力路径按原生定点倍率提高威力。 [精神剑](../src/gba_tool/native_psyblade.py) |
| 963 | 水蒸气 | 接天气修正，晴天下提高水蒸气的威力，并加入使用者解冻路径。 [水蒸气](../src/gba_tool/native_hydro_steam.py) · [解冻](../src/gba_tool/hydro_steam_thaw.py) |
| 964 | 大灾难 | 复用固定伤害脚本，按目标当前 HP 折半，另接专用招式分流。 [原生招式映射](../src/gba_tool/native_gen9_moves.py) · [大灾难分流](../src/gba_tool/ruination_hook.py) |
| 965 | 全开猛撞 | 用实际属性相性判定，在效果绝佳时增加伤害，设定物理分类。 [相性威力](../src/gba_tool/native_collision_course.py) |
| 966 | 闪电猛冲 | 共用效果绝佳的增伤逻辑，招式表指定电属性、特殊分类。 [相性威力](../src/gba_tool/native_collision_course.py) |
| 967 | 断尾 | 检查 HP 与合法后备，扣半血后调用原替身和换人路径，把替身交给换入者。 [断尾](../src/gba_tool/native_shed_tail.py) |
| 968 | 冷笑话 | 先执行原天气脚本，再检查可换后备，走普通换人。 [冷笑话](../src/gba_tool/native_chilly_reception.py) |
| 969 | 大扫除 | 复用原场地清除及能力脚本，清替身和双方场地障碍，再提高自身攻击、速度。 [大扫除](../src/gba_tool/native_tidy_up.py) |
| 970 | 雪景 | 复用冰雹天气位和天气脚本，伤害与防御钩子提供现代雪效果。 [雪天气](../src/gba_tool/native_snowscape.py) |
| 971 | 虫扑 | 模板参数指定伤害后降低目标速度，并接强行标签。 [原生招式映射](../src/gba_tool/native_gen9_moves.py) |
| 972 | 起草 | 复用蓄能焰袭的伤害后提高自身速度脚本，并接强行标签。 [原生招式映射](../src/gba_tool/native_gen9_moves.py) |
| 973 | 泼冷水 | 模板参数指定伤害后降低目标攻击，并接强行标签。 [原生招式映射](../src/gba_tool/native_gen9_moves.py) |
| 974 | 强力钻 | 使用普通伤害行，调整守住相关招式标志以越过保护。 [原生招式映射](../src/gba_tool/native_gen9_moves.py) |
| 975 | 双光束 | 复用固定两段路径，单次普通命中检查，设为超能力特殊且非接触。 [原生招式映射](../src/gba_tool/native_gen9_moves.py) |
| 976 | 愤怒之拳 | 按战斗受击记数提高威力，计数按队伍位置保存。加入拳类清单，出招历史也接弃世猴进化。 [愤怒之拳](../src/gba_tool/native_rage_fist.py) · [拳类](../src/gba_tool/native_rage_fist_trait.py) |
| 977 | 铠农炮 | 用自身能力下降的原生模板写入防御和特防各降一级。 [铠农炮](../src/gba_tool/native_armor_cannon.py) |
| 978 | 悔念剑 | 复用吸取拳的原生脚本，按实际伤害回血，并加锋锐标签。 [悔念剑](../src/gba_tool/native_bitter_blade.py) |
| 979 | 电光双击 | 复用燃尽类属性检查和移除指令；招式选择时检查电属性，晶化者成功出招后保留作为防守用的晶化属性。 [电光双击](../src/gba_tool/native_double_shock.py) · [选择限制](../src/gba_tool/champions_conditional_moves.py) · [晶化类型锁](../src/gba_tool/native_terastal_type_lock.py) |
| 980 | 巨力锤 | 以原无理取闹式上次出招记录限制连续使用，玩家、AI 和对战宫殿选择接入同一判断。 [连续使用限制](../src/gba_tool/native_repeat_limit.py) · [选择检查](../src/gba_tool/native_repeat_selection.py) |
| 981 | 复仇 | 实际扣血钩子跨物理／特殊统一记最近敌方来源和 HP，接原金属爆炸的 1.5 倍还击结算。 [复仇](../src/gba_tool/native_comeuppance.py) · [最终修订](../src/gba_tool/official_move_fixes.py) |
| 982 | 水波刀 | 复用劈开的高要害标志，将新编号登记为锋锐招式。 [原生招式映射](../src/gba_tool/native_gen9_moves.py) |
| 983 | 灼热暴冲 | 用伤害后追加状态脚本，附灼伤；失败和被其他招式调用时检查暴冲招式限制。 [五种暴冲](../src/gba_tool/native_torque.py) · [调用限制](../src/gba_tool/native_torque_copy_bans.py) |
| 984 | 黑暗暴冲 | 同组模板设为恶属性，附睡眠的追加效果。 [五种暴冲](../src/gba_tool/native_torque.py) |
| 985 | 剧毒暴冲 | 同组模板设为毒属性，接中毒追加效果。 [五种暴冲](../src/gba_tool/native_torque.py) |
| 986 | 格斗暴冲 | 同组模板设为格斗属性，接麻痹追加效果。 [五种暴冲](../src/gba_tool/native_torque.py) |
| 987 | 魔法暴冲 | 同组使用妖精属性并通过原伤害脚本附混乱。 [五种暴冲](../src/gba_tool/native_torque.py) |
| 988 | 血月 | 特殊伤害行接巨力锤同套连续使用限制，改变玩家和 AI 的可用性判断。 [连续使用限制](../src/gba_tool/native_repeat_limit.py) · [选择检查](../src/gba_tool/native_repeat_selection.py) |
| 989 | 刷刷茶炮 | 原生群体攻击、追加灼伤和吸取路径，next106 对实际伤害的一半向上取整，并保留原回复道具修正。 [刷刷茶炮](../src/gba_tool/native_matcha_gotcha.py) · [最终回复修订](../src/gba_tool/official_move_fixes.py) |
| 990 | 糖浆炸弹 | 通过追加效果记录目标、来源及剩余回合，回合末扣速度，换下等清理事件移除残留状态。 [糖浆炸弹](../src/gba_tool/native_syrup_bomb.py) · [来源记录](../src/gba_tool/native_syrup_bomb_storage.py) |
| 991 | 棘藤棒 | 底表为草属性高要害招式，实战由厄诡碰面具形态动态定属性，变身有对应的形态复制分支。 [面具](../src/gba_tool/native_ogerpon_masks.py) · [变身](../src/gba_tool/native_ivy_cudgel_transform.py) |
| 992 | 电光束 | 复用流星光束的蓄力及提升特攻脚本，雨天走免蓄力分支。实际雨天优先于超级日光的局部天气。 [电光束](../src/gba_tool/native_electro_shot.py) · [天气优先](../src/gba_tool/native_mega_sol_electro.py) |
| 993 | 晶光星群 | 常态为一般属性特殊行。星晶太乐巴戈斯出招时钩子改为星晶属性，按双攻定分类，双打目标转为对方全体。 [晶化招式](../src/gba_tool/native_terastal_moves.py) |
| 994 | 随机光 | 一次行动保存一次增强判定，在威力与战斗文字中共用该结果。 [随机光](../src/gba_tool/native_fickle_beam.py) |
| 995 | 火焰守护 | 复用线阱所用的原生保护流程，接触反击改为灼伤。 [防护反击](../src/gba_tool/native_guard_reactions.py) |
| 996 | 迅雷 | 特殊电系先制伤害，复用突袭类的对手攻击招式检查。 [迅雷](../src/gba_tool/native_thunderclap.py) |
| 997 | 强刃攻击 | 调整守住标志并加入锋锐清单，复用原伤害脚本。 [原生招式映射](../src/gba_tool/native_gen9_moves.py) |
| 998 | 迅子利刃 | 复用原固定两段脚本，命中值设为 `0`。 [迅子利刃](../src/gba_tool/native_tachyon_cutter.py) |
| 999 | 硬压 | 威力钩子读取目标当前 HP 占比，接原生目标 HP 威力计算。 [硬压](../src/gba_tool/native_hard_press.py) |
| 1000 | 龙声鼓舞 | 用原聚气状态提高搭档要害等级，龙属性搭档提高两级，其他搭档提高一级。 [龙声鼓舞](../src/gba_tool/native_dragon_cheer.py) |
| 1001 | 魅诱之声 | 检查目标本回合能力提升记录，满足条件时走原混乱追加效果。 [声音招式](../src/gba_tool/native_voice_noise.py) |
| 1002 | 豁出去 | 复用跺脚的行动失败记录，上一招失败时提高本招威力。 [豁出去](../src/gba_tool/native_temper_flare.py) |
| 1003 | 闪电强袭 | 复用飞踢类未命中自伤分支，并登记对变小的特殊判定。 [原生招式映射](../src/gba_tool/native_gen9_moves.py) |
| 1004 | 精神噪音 | 走原生伤害及两回合回复封锁流程，芳香幕可防止封锁。 [声音招式](../src/gba_tool/native_voice_noise.py) · [回复封锁](../src/gba_tool/native_healing_moves.py) |
| 1005 | 快手还击 | 以先制度 `+3` 进入战斗，复用目标招式优先度和行动检查，成功时施加畏缩。 [快手还击](../src/gba_tool/native_upper_hand.py) |
| 1006 | 邪毒锁链 | 复用伤害后的状态脚本，额外分流到剧毒，表行概率为 50%。 [邪毒锁链](../src/gba_tool/native_malignant_chain.py) · [剧毒分流](../src/gba_tool/malignant_chain_hook.py) |

## 47 条新增或复用的特性记录

`342–387` 是 46 个新增 ID，`332` 的旧槽用于「特上」。表末补列 Mega 席多蓝恩使用的原有特性 `195`。新增与已有的特性都从有效特性查询进入运行时判定。 [名称及原生记录扩展](../src/gba_tool/ability_addition.py) · [Mega 特性配置](../src/gba_tool/native_mega_profile_abilities.py)

| ID | 特性 | 在 ROM 中怎样触发 |
| --- | --- | --- |
| 332 | 特上 | 扩展原出场分派，Mega 米立龙变形或登场时调用原生自身能力提升脚本，特攻升一级。 [特上](../src/gba_tool/native_premium_grade.py) |
| 342 | 食土 | 地面属性命中进入原生吸收脚本，免疫并回复最大 HP 的 1/4。 [食土](../src/gba_tool/ability_addition.py) |
| 343 | 甩不掉的气味 | 将受接触时改变攻击者特性的分派接到原木乃伊类处理。 [气味](../src/gba_tool/lingering_aroma.py) |
| 344 | 掉出种子 | 受招式命中接青草制造者的场地建立脚本，并允许替换现有其他场地。 [种子](../src/gba_tool/seed_sower.py) · [场地替换](../src/gba_tool/seed_sower_terrain.py) |
| 345 | 热交换 | 在火属性受击时提高攻击，并接入原生灼伤免疫查询。 [热交换](../src/gba_tool/thermal_exchange.py) |
| 346 | 愤怒甲壳 | 复用怒火冲天的半血触发，换用自身攻击、特攻、速度提升和双防下降的脚本。 [战斗能力特性](../src/gba_tool/native_stat_abilities.py) |
| 347 | 洁净之盐 | 在异常状态入口阻止状态，受幽灵属性招式攻击时在伤害量计算中减伤。 [洁净之盐](../src/gba_tool/purifying_salt_status.py) |
| 348 | 焦香之躯 | 火属性命中复用食草一类的免疫及提升路径，设置防御升两级。 [焦香之躯](../src/gba_tool/well_baked_body.py) |
| 349 | 乘风 | 查询风类招式清单，受该类招式时免疫并升攻击，己方顺风也接原能力提升。 [风类互动](../src/gba_tool/wind_abilities.py) |
| 350 | 看门犬 | 威吓分支改为升自身攻击，强制换人查询增加对应免疫判定。 [看门犬](../src/gba_tool/guard_dog.py) |
| 351 | 搬岩 | 威力计算按有效特性和岩石属性接原倍率。 [岩石威力](../src/gba_tool/rocky_payload.py) |
| 352 | 风力发电 | 风招式命中或己方建立顺风时，通过原生蓄电状态触发。 [风类互动](../src/gba_tool/wind_abilities.py) |
| 353 | 全能变身 | 按真实队伍槽记录海豚侠退场，重新登场或战斗中升级时，以英雄形态重新投影能力。 [全能变身](../src/gba_tool/native_zero_to_hero.py) · [英雄形态美术](../src/gba_tool/native_palafin_hero_art.py) |
| 354 | 发号施令 | 双打验证米立龙与吃吼霸阵容后绑定，给宿主五项能力各升两级。next108 在单体招式执行时把指向被含住米立龙的目标改为吃吼霸，宿主自己瞄准被含住的伙伴时走失败脚本。 [发号施令](../src/gba_tool/native_commander.py) · [M-D 改向](../src/gba_tool/champions_md_commander.py) |
| 355 | 电力转换 | 受到攻击后设置原生蓄电，状态在电属性出招路径消耗。 [电力转换](../src/gba_tool/electromorphosis.py) · [蓄电时序](../src/gba_tool/native_charge_lifecycle.py) |
| 356 | 古代活性 | 晴天或驱劲能量激活，选择最高能力项，分别应用速度或其他能力倍率。 [悖谬特性](../src/gba_tool/native_paradox_abilities.py) · [出场时序](../src/gba_tool/native_paradox_entry.py) |
| 357 | 夸克充能 | 与古代活性共用能力比较和倍率，天气条件替换为电气场地。 [悖谬特性](../src/gba_tool/native_paradox_abilities.py) |
| 358 | 黄金之躯 | 原命中／免疫分派检查其他宝可梦的变化招式，符合时进入特性免疫分支。 [黄金之躯](../src/gba_tool/good_as_gold.py) |
| 359 | 灾祸之鼎 | 在战斗能力计算中让场上其他目标特攻乘 0.75，生效者及同特性者排除。 [四灾特性](../src/gba_tool/ruin_abilities.py) |
| 360 | 灾祸之剑 | 走四灾能力查询，对应防御乘 0.75。 [四灾特性](../src/gba_tool/ruin_abilities.py) |
| 361 | 灾祸之简 | 走四灾能力查询，对应攻击乘 0.75。 [四灾特性](../src/gba_tool/ruin_abilities.py) |
| 362 | 灾祸之玉 | 走四灾能力查询，对应特防乘 0.75。 [四灾特性](../src/gba_tool/ruin_abilities.py) |
| 363 | 绯红脉动 | 接原日照入场与晴天下攻击修正。 [绯红脉动](../src/gba_tool/orichalcum_pulse.py) |
| 364 | 强子引擎 | 接原电气制造者入场与电气场地下的特攻修正。 [强子引擎](../src/gba_tool/hadron_engine.py) |
| 365 | 跟风 | 汇总一次对手能力提升事件的实际提升幅度，经原生能力阶段检查后应用到持有者。 [分组能力复制](../src/gba_tool/native_stat_copy.py) |
| 366 | 反刍 | 记下实际吃掉的树果，在下一回合结束调用原生树果脚本。投掷者丢出的树果不入账。 [反刍](../src/gba_tool/native_cud_chew.py) · [投掷和重播修正](../src/gba_tool/official_ability_fixes.py) |
| 367 | 大将 | 入场读同伴濒死次数，伤害倍率每次加一成、上限五成，通过原生定点修正应用。 [大将](../src/gba_tool/native_supreme_overlord.py) |
| 368 | 同台共演 | 入场复制存活搭档的能力等级和聚气，使用原自我暗示的数据格式。 [同台共演](../src/gba_tool/native_stat_abilities.py) |
| 369 | 毒满地 | 读取实际物理／特殊类别，受物理攻击时调用原毒菱效果。 [毒满地](../src/gba_tool/toxic_debris.py) |
| 370 | 尾甲 | 扩展原生先制防护查询，保护己方宝可梦免受对方先制招式。 [尾甲](../src/gba_tool/armor_tail.py) |
| 371 | 菌丝之力 | 变化招式复用慢出与破格的查询，限定在同一优先度排序并忽略适用的对手特性。 [原生特性复用](../src/gba_tool/native_reuse_abilities.py) |
| 372 | 心眼 | 对相性和命中分派加入口，一般、格斗可击中幽灵，忽略目标闪避并防止自身命中下降。 [心眼](../src/gba_tool/native_ally_abilities.py) |
| 373 | 甘露之蜜 | 按队伍槽记录首次登场，调用原生能力下降分支降低对手闪避一级。 [甘露之蜜](../src/gba_tool/native_supersweet_syrup.py) |
| 374 | 款待 | 入场查找存活搭档并调用原生命值栏和回复脚本，回复其最大 HP 的 1/4。 [款待](../src/gba_tool/native_ally_abilities.py) |
| 375 | 毒锁链 | 把原毒手型分派扩展到该特性的命中判定，追加剧毒并处理替身绕过判定。 [毒锁链](../src/gba_tool/toxic_chain.py) · [替身判定](../src/gba_tool/toxic_chain_bypass.py) |
| 376 | 面影辉映 | 厄诡碰太晶发动和再次出场时，解析面具并调用相应能力升一级。 [晶化形态](../src/gba_tool/native_terastal_species.py) |
| 377 | 太晶变形 | 太乐巴戈斯的入场例程更新战斗形态、能力及特性为太晶甲壳。 [太晶变形](../src/gba_tool/native_tera_shift.py) |
| 378 | 太晶甲壳 | 满 HP 时在相性流程中应用抵抗，保留原免疫条件。同一多段行动保留首次命中判定。 [太晶甲壳](../src/gba_tool/native_tera_shell.py) |
| 379 | 归零化境 | 星晶太乐巴戈斯首次变形时清除天气和场地，供星晶状态逻辑识别持续加成资格。 [晶化形态](../src/gba_tool/native_terastal_species.py) · [星晶加成](../src/gba_tool/native_terastal.py) |
| 380 | 毒傀儡 | 在由持有者成功施加中毒后追加原生混乱。 [毒傀儡](../src/gba_tool/poison_puppeteer.py) |
| 381 | 贯穿钻 | 扩展实际接触与防护判断，对守住接原生 Z 招式的四分之一伤害路径。 [贯穿钻](../src/gba_tool/piercing_drill.py) · [部分防护](../src/gba_tool/native_champions_protect.py) |
| 382 | 龙皮肤 | 复用皮肤系招式转换，在一般招式的动态属性和增伤路径返回龙属性。 [龙皮肤](../src/gba_tool/dragonize.py) |
| 383 | 超级日光 | 在持有者的蓄力、气象球、火水招式、回复、生长、命中和防御分支中应用局部晴天判定，保留全场天气值。 [超级日光](../src/gba_tool/native_mega_sol.py) · [命中](../src/gba_tool/native_mega_sol_accuracy.py) · [防御](../src/gba_tool/native_mega_sol_defense.py) |
| 384 | 辣椒喷发 | 受招式实际伤害后使用原火焰之躯类灼伤脚本，按本特性条件触发。 [辣椒喷发](../src/gba_tool/spicy_spray.py) |
| 385 | 鳗鳗高升 | 合用飘浮对地面招式及陷阱的判定和异兽提升的击倒后最高项提升。 [原生特性复用](../src/gba_tool/native_reuse_abilities.py) |
| 386 | 火焰鬃毛 | 在火属性伤害路径按本次招式所用能力，调用攻击或特攻的 1.5 倍修正。 [攻击能力修正](../src/gba_tool/rocky_payload.py) |
| 387 | 波导防护 | 在有效特性及真实接触判定成立时，复用原生接触减伤分支，将所受伤害减半。 [波导防护](../src/gba_tool/aura_guard.py) |
| 195 | 遇水凝固 | Mega 席多蓝恩的特性槽绑定原有 ID，受水招攻击时仍走防御提高两级的原生路径。 [Mega 特性配置](../src/gba_tool/native_mega_profile_abilities.py) |

## 道具

交付资料表的新增道具范围对应 96 个有效记录，包含占用既有槽位的条目。表中合用相同 ROM 路径的道具按 ID 段列出。 [道具表与图标入口](../src/gba_tool/item_addition.py) · [保留与退役](../src/gba_tool/native_item_scope.py) · [编号压紧](../src/gba_tool/item_numbering.py)

| ID | 道具 | 写入的数据和实际用途 |
| --- | --- | --- |
| 245、246、769–778、780–799、805–809、844、848–849、857、860–862 | 发行资料表所列超级石 | 行内携带效果 `139` 指向 Mega 条件，按物种与持石匹配原生 `0xFB` 进化行。图标和描述独立指向资源，并按石种加入商店、地图拾取等取得方式。逐石与形态的关系可查 `forms`。 [Mega 路线](../src/gba_tool/native_next103_mega_routes.py) · [石头获取](../src/gba_tool/native_champions_mega_pickup.py) · [形态映射](../artifacts/ue56-next107-development/release-install.json) |
| 779 | 大白金宝玉 | 携带效果 `73` 接骑拉帝纳起源形态和幽灵、龙属性增威路径，配置地图拾取。 [大白金宝玉](../src/gba_tool/native_griseous_core.py) |
| 801–802 | 铜镜怪的碎片、来悲茶的碎片 | 配置野生携带和交换所需物品，124 号道路脚本按 10 枚换对应铠甲。 [铠甲兑换](../src/gba_tool/native_charcadet_trade.py) |
| 803 | 索财灵的硬币 | 商店、野生携带和背包 999 枚上限；进化检查读取数量并在成功后扣除。 [商店](../src/gba_tool/coin_shop.py) · [上限](../src/gba_tool/native_gimmighoul_coin_cap.py) · [进化](../src/gba_tool/gimmighoul_evolution.py) |
| 804、815–832、863 | 太晶珠、18 种普通碎块、星晶碎块 | 商品及原生队伍使用回调，按目标个体设置或清除晶化配置。普通碎块 ID 顺序为一般、火、水、电、草、冰、格斗、毒、地面、飞行、超能、虫、岩石、幽灵、龙、恶、钢、妖精。星晶独用 `863`。 [晶化道具](../src/gba_tool/native_terastal_items.py) |
| 810–811 | 恶之挂轴、水之挂轴 | 道具使用接进化石流程，按挂轴区分熊徒弟的一击流或连击流，并配置地图取得。 [挂轴](../src/gba_tool/kubfu_scrolls.py) |
| 812、814 | 庆祝之铠、咒术之铠 | 字段指定原生进化石式回调，逐道具匹配炭小侍进化目标，接商店与兑换。 [进化道具](../src/gba_tool/evolution_items.py) · [兑换](../src/gba_tool/native_charcadet_trade.py) |
| 813 | 头领凭证 | 写稀有野生持物，战斗击倒入口识别携带凭证的野生同类、记录符合条件的终结击杀，升级时检测达到三次。 [凭证](../src/gba_tool/leaders_crest.py) · [劈斩司令进化](../src/gba_tool/native_bisharp_evolution.py) |
| 833 | 驱劲能量 | 效果 `225` 进入悖谬特性触发，原生道具转移增加保护，符合条件的消耗在战后返还。 [触发](../src/gba_tool/native_paradox_abilities.py) · [转移](../src/gba_tool/native_booster_protection.py) · [返还](../src/gba_tool/native_booster_recovery.py) |
| 834 | 特性护具 | 效果 `224` 保护有效特性查询、替换、压制和忽略路径，变身复制有单独的例外处理。 [特性护具](../src/gba_tool/ability_shield.py) |
| 835 | 清净坠饰 | 效果 `221` 接能力下降判定，拦截来自其他宝可梦的降能力。 [清净坠饰](../src/gba_tool/clear_amulet.py) |
| 836 | 模仿香草 | 效果 `253` 在对手能力上升后一次性复制同组提升。培育屋另走蛋招式扫描与原生写招式。 [实战](../src/gba_tool/native_stat_copy.py) · [培育](../src/gba_tool/native_mirror_herb_learning.py) |
| 837 | 拳击手套 | 效果 `223` 复用拳类清单，对符合的招式增威并改接触判定。 [拳击手套](../src/gba_tool/punching_glove.py) |
| 838 | 密探斗篷 | 效果 `220` 从追加效果入口提供保护，主效果按原招式继续处理。 [密探斗篷](../src/gba_tool/covert_cloak.py) |
| 839 | 机变骰子 | 效果 `222` 接随机多段计数，鼠数儿及部分逐段判定招式有专用分支。 [随机多段](../src/gba_tool/loaded_dice.py) · [特殊多段](../src/gba_tool/loaded_dice_special.py) · [鼠数儿](../src/gba_tool/native_population_bomb.py) |
| 840 | 妖精之羽 | 效果 `80` 复用妖精属性增威路径，写入野生波克基古的携带配置。 [妖精之羽](../src/gba_tool/fairy_feather.py) |
| 841–843、859 | 蜜汁苹果、凡作茶碗、杰作茶碗、复合金属 | 走各自物种／品质的道具进化行，进入指定地图的售卖、领取或拾取事件。 [自然获取](../src/gba_tool/native_dlc_evolution_sites.py) · [品质进化](../src/gba_tool/native_artisan_tea.py) |
| 845–847 | 础石面具、水井面具、火灶面具 | 效果 `226` 标识持有的面具，战斗查询形态、属性和棘藤棒属性，伤害路径按参数 `20` 接 1.2 倍增益。 [面具](../src/gba_tool/native_ogerpon_masks.py) · [威力](../src/gba_tool/native_ogerpon_power.py) |
| 850–855 | 体力、肌力、抵抗、智力、精神、瞬发粘糕 | 复用药品类回调，通过道具字段选相应努力值，每枚增加 10 点，沿用上限与结果提示。 [粘糕](../src/gba_tool/mochi.py) |
| 856 | 净空粘糕 | 增加队伍使用回调，清除全部努力值并刷新能力、HP 与结果提示。 [净空粘糕](../src/gba_tool/fresh_mochi.py) |
| 858 | 晶耀护符 | 保留道具行与说明，现版效果和自然获取入口均未确认实装。 [保留范围](../src/gba_tool/native_item_scope.py) · [交付资料表](../outputs/究极绿宝石V5.5.1-next107-独立发行包/究极绿宝石V5.5.1资料.xlsx) |

## 既有对战规则

next108 对中毒激升、牵绊变身及发号施令的具体实现和官作证据见 [M-D 对照与实现](champions-md.md)。

| 环节 | 随发行 ROM 保留的改动 |
| --- | --- |
| 数值与标签 | 在 12 字节招式行写威力、命中、PP、概率等，例如祈愿的 PP、岩崩的命中和畏缩率。词条及标签随对应实现更新。 [招式数值](../src/gba_tool/champions_move_balance.py) · [扩展数值](../src/gba_tool/champions_additional_balance.py) · [补齐数值](../src/gba_tool/champions_remaining_move_values.py) · [招式标签](../src/gba_tool/champions_remaining_traits.py) |
| 异常与连续防护 | 麻痹无法行动概率采用 1/8，睡眠、冰冻各处理自己的回合计时。连续守住成功率查原 16 位随机数用的概率表。 [麻痹](../src/gba_tool/champions_paralysis.py) · [睡眠](../src/gba_tool/champions_sleep.py) · [冰冻](../src/gba_tool/champions_freeze.py) · [防护概率](../src/gba_tool/champions_protect_chain.py) |
| 出招选择与先制 | 再来一次用实际锁定的招式算优先度。首次登场招式沿用原登场位，并检查是否实际转为 Z 或极巨。喷出、珍藏、燃尽等将各自主条件接到选择阶段；诅咒在变幻自如改变属性后再选脚本。 [再来一次](../src/gba_tool/champions_encore_priority.py) · [首回合](../src/gba_tool/champions_first_turn.py) · [选择条件](../src/gba_tool/champions_conditional_moves.py) · [诅咒](../src/gba_tool/champions_protean_curse.py) |
| 换人、道具与回合次序 | 逃脱按键按实际速度排序。危险回避／跃跃欲逃、逃脱按键和急速折返类招式进入各自合法换人阶段。龙尾在目标树果前处理强制换人。青草场地按战斗位置处理，Mega 时保留本场速度互换。 [逃脱按键](../src/gba_tool/champions_eject_button_order.py) · [按键与换人](../src/gba_tool/champions_eject_button_pivots.py) · [危险回避](../src/gba_tool/champions_emergency_exit_pivots.py) · [龙尾](../src/gba_tool/champions_dragon_tail_berry.py) · [青草场地](../src/gba_tool/champions_grassy_terrain.py) · [速度互换](../src/gba_tool/champions_speed_swap.py) |
| 受击后的状态与场地 | 受击治愈检查实际命中及替身。施招者被接触反伤打到濒死时，部分道具效果及旋转清场仍能结算。岩斧和秘剑千涛在场地障碍饱和时照常伤害。 [受击治愈](../src/gba_tool/native_status_cure_on_hit.py) · [道具效果](../src/gba_tool/champions_faint_item_effects.py) · [旋转](../src/gba_tool/champions_faint_spin.py) · [场地障碍](../src/gba_tool/champions_damage_hazards.py) |
| 既有特性与道具例外 | 治愈之心更新概率，喝牛奶增加原生选友治疗，坚毅接替身判定，引火增益可随 Mega 保持，拍落按持有者与超级石的进化路线判断。原野生投球入口对大师球走捕获成功分支。 [治愈之心](../src/gba_tool/champions_healer.py) · [喝牛奶](../src/gba_tool/champions_milk_drink.py) · [坚毅](../src/gba_tool/champions_stalwart.py) · [引火](../src/gba_tool/champions_flash_fire.py) · [超级石保护](../src/gba_tool/native_booster_protection.py) · [大师球](../src/gba_tool/native_master_ball.py) |
