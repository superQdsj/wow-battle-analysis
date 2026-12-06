# 敏锐盗贼机制、构筑与 SimC APL 表达式核验明细

本表逐项对照本机游戏客户端 `12.1.5.70961`（`tools/wow_client_grep.py`、`fdid=1990283` 技能名 / `fdid=1140089` 技能说明）、[mechanic-tables.json](../rotation-discovery/mechanic-tables.json)、SimC `midnight@98b7c5e` 源码（Live DBC `12.1.7.71319`）以及 [04_trace_1iter_seed.simc](profiles/04_trace_1iter_seed.simc) / [03_custom_apl_smoke.simc](profiles/03_custom_apl_smoke.simc) 的实测日志证据（摘要见 [smoke-summary.json](smoke-summary.json)）。

---

## 一、敏锐盗贼核心职业机制与天赋审计

| 机制 / 天赋 | 官方中文名与 ID（客户端 `12.1.5.70961`） | SimC 实现位置（`midnight@98b7c5e`） | 实测结果（`04_trace_1iter_seed`, 180s, `seed=20261206`） | 已知偏差 / 风险标注 |
| --- | --- | --- | --- | --- |
| 7 连击点上限 | 深邃诡计 `193531` + 隐秘诡计 `394320`（`fdid=1990283`） | `sc_rogue.cpp:1260-1263` (`consume_cp_max`) | 实测 `resources_max.combo_points = 7`，实际观测到 `7` 点消耗 | **无偏差**；同时两者各为暗影技巧增加 +2 上限（总上限 14 层） |
| 暗影技巧叠层 | 暗影技巧 `196912`（被动）/ `196911`（光环） | `sc_rogue.cpp:8130-8202` (`trigger_shadow_techniques*`)、`SpellDataDump/rogue.txt` (`196911` ICD 0.45s, base max 10 + labels 2943) | 180s 内触发 `286` 次叠层事件，实测最高叠至 `14` 层（10+2+2），生成技消耗余量补点并回能 | **次要建模差异**：客户端描述为平砍 28% 概率触发，SimC 按 WoW 实际伪随机计数模型实现（常规第 2 刀 50% / 第 3 刀必触，0.45s ICD），与实战社区实测一致；默认初始层数 `initial_shadow_techniques=-1`（0 层起步），不支持跨波次带入 |
| 迅影（暗影之舞内加速叠层） | 迅影 `426594`（`fdid=1990283`、`fdid=1140089`） | `sc_rogue.cpp:8137-8141, 8166-8172` | 暗影之舞期间 `shadow_techniques_upper` 从 3 降至 2（第 2 刀必触）且每次触发叠加 `2` 层；180s 实测观测到 `104` 次单次 `+2` 层跳变 | **无偏差**（与客户端“触发频率提高 + 额外产生 1 点”一致） |
| 诡谋承袭三段（核心回补与影分身克隆） | 诡谋承袭 `1268939` / `1268936` / `1268932`；光环 `1269163`（12s） | `sc_rogue.cpp:8197-8201`（触发）、`8668-8701`（终结技消耗）、`2088`（暗影增伤） | 180s 实测获得 `32` 次 `ancient_arts (1269163)`、消耗 `32` 次，通过 `Shadow Techniques (Ancient Arts)` 回补 **`219.0` 连击点**（均 `6.84` 点/次，溢出 `0`），并触发 `72` 次暗影克隆（含普通产点消耗与终结回补消耗） | **已知待核实点（`TOCHECK`）**：`sc_rogue.cpp:8684` 注释 `TOCHECK -- Does this enforce the 5 stack criteria on the finisher or just buff application? Or both?` —— SimC 仅在生成技施加 `ancient_arts` 光环时检查 `>=5` 层，终结技消耗时只要光环仍在即消耗当前全部可用暗影技巧层数，不再二次检验终结瞬间是否仍 `>=5` 层（通常仅当连打两次生成技消耗了层数才会出现 `<5` 层的边界情况） |
| 暗影之舞与舞影成双 | 暗影之舞 `185313`（基础 6s，充能恢复 20s）；舞影成双 `394930`（+1 充能） | `sc_rogue.cpp:5559-5597`（技能）、`7449-7528`（光环） | 实测 2 层充能可用，双舞最短间隔 `9.200s`（`t=4.000s` 首舞 → `t=13.200s` 次舞，与 WCL 留出中位 `9.10s` 一致）；无法在常规潜行或已有舞光环时刷新 | **实测说明**：开舞后 SimC 会模拟一次 `world_lag` 延迟事件（`waiting_for_stance_delay_ready_event`）才解锁潜行姿态，但对默认 `world_lag=0.1s` 下紧接的 GCD 行为与实战接近 |
| 侵蚀之影（急速延长舞时长） | 侵蚀之影 `185314`（`fdid=1990283`）；光环 `1271702` | `sc_rogue.cpp:7467-7476, 7512-7527` | 实测舞时长全部超过基础 6.0s：`7.317s`～`8.202s`；首舞开于 `4.000s` 初始 `7.317s`，因急速提升动态延长至 **`8.088s`**（结束于 `12.088s`） | **已知 `bugs=1` 行为**：`sc_rogue.cpp:7470-7474` 注明实测游戏内该急速加成不吃急速等级递减（DR），SimC 在默认 `bugs=1` 时忠实复现不吃 DR 的线上行为 |
| 影分身与急速减冷却 | 影分身 `280719`（基础 25s 充能，分类 `2461`）；强化影分身 `1279444`；迷乱打击 `441274` | `sc_rogue.cpp:5331-5504`；`SpellDataDump/rogue.txt`（分类 `2461` 受敏锐被动 `137035#10` 急速缩减及 `441274#3` 减 CD） | 180s 实测施放 `10` 次；嗜血期间实测冷却 **`13.365s`～`14.513s`**，非嗜血期间 **`17.375s`～`18.866s`**（`22.5s / (1 + haste)`），动态随急速实时缩放 | **次要细节**：克隆延迟命中在普通状态下为 `1.0s / 1.3s`，当 `ancient_arts` 激活时同步为 `0.5s`（`sc_rogue.cpp:5473-5476`）；`bugs=1` 下主克隆 AoE 副目标不吃减伤系数（`5349`），单目标 Patchwerk 无影响 |
| 暗影之刃 | 暗影之刃 `121471`（90s CD，16s 持续） | `sc_rogue.cpp:5508-5555` | 180s 实测开启 `2` 次，持续时间严格为 **`16.000s` / `16.000s`**，生成技双倍产点（`Shadow Blades` 额外产点 `16` 点）并触发 `shadow_blades_attack (279043)` 暗影附加伤害 | **无偏差** |
| 锋化之刃 4 层 → 致命一击 | 锋化之刃 `441786`（无形之刃 `441146` 叠层，4 层满）；致命一击 `441423` / `441776`（额外 +5 连击点结算 + 5 层完美形态） | `sc_rogue.cpp:6689-6722`（`unseen_blade_t`）、`6739-6917`（`coup_de_grace_t`） | 180s 实测 `escalating_blade (441786)` 叠满 4 层 `11` 次、施放 `coup_de_grace (441776)` `11` 次；无超荷时无情打击回能 **`48.0`**（`= 12 × 4`，即 `7 基础 + 5 致命一击奖励`），并刷新 `flawless_form` 至 5 层、立即清除锋化之刃 | **无偏差**（单目标 3 段伤害 `0ms / 300ms / 1000ms` 与额外点数结算全部复现） |
| 静默风暴 | 静默风暴 `385722`（被动）/ `385727`（光环，下一次袖剑风暴 +100% 暴击） | `sc_rogue.cpp:7357-7358, 11222-11225` | 潜行、消失、暗影之舞均正确触发/刷新 `silent_storm (385727)`（180s 实测 `14` 次触发/刷新事件），可由 `buff.silent_storm.up` 查询 | **无偏差** |
| 超荷充能与强制增压 | 超荷充能 `470347`（2/2 级：暗影之舞超荷 2 个点数，光环 `470398/470406/.../470416`）；强制增压 `470668`（+1 额外奖励） | `sc_rogue.cpp:1271-1280, 2029-2035, 8913-8959, 10960-10967` | 每次暗影之舞稳定触发 `supercharge_1 (470398)` 与 `supercharge_2 (470406)`（10 次舞 → 各 10 次触发），后续前 2 次伤害性终结技各消耗 1 个并按 `supercharger.effect2 + forced_induction.effect1` 增加有效连击点 | **设计差异与可用性说明**：12.x 改版后超荷充能不再要求精准停在某号连击点格，而是按“暗影之舞赋予防护/计数型超荷点数，任意终结技顺序消耗”实现。SimC 使用 7 个独立光环 `supercharge_1`..`supercharge_7` 从后往前消费，APL 可直接用 `buff.supercharge_1.up` 判断是否仍有超荷点数，或用 `effective_combo_points` 读取有效点数。这与 WCL 日志侧观测不到 7 个超荷光环形成互补（SimC 中反而完全可观测） |
| 预谋与赤喉之咬 | 预谋 `343160`（光环 `343173`）；赤喉之咬 `426591`（45s CD） | `sc_rogue.cpp:2709-2712, 7354-7355, 6442-6536` | 进潜行/暗影之舞正确触发 `premeditation (343173)`；赤喉之咬在舞内正确触发直伤、流血及终结技联动伤害 | **已知 `bugs=1` 行为**：`sc_rogue.cpp:6485, 6517-6523, 6533` 注明赤喉之咬流血暴击仅吃全暴击、且在 `bugs=1` 时仍触发预谋/暗影技巧产点逻辑及暗影克隆（含 `TOCHECK` 注释） |

---

## 二、样本装备、套装与饰品审计（Didada `kbFvg7yYjaTh3zAr#fight=8`）

| 构筑组件 | 物品 / 法术 ID | SimC 支持状态 | 实测证据（`01`/`04` 基准） | 偏差与注意事项 |
| --- | --- | --- | --- | --- |
| 午夜 S2 敏锐 2pc / 4pc 套装 | `setID=2064`（头 `271510` / 胸 `271513` / 腿 `271509` / 手 `271511`）；2pc `1296592` | **完全支持** | HTML 报告确认 `Rogue Subtlety 12.1 Class Set 2pc`（背刺能量 `-10`、伤害 `+100%`）与 `4pc` 全部自动生效；表达式 `set_bonus.midnight_season_2_2pc` / `4pc` 均可直接查询 | **无偏差** |
| 主动饰品：乌拉特克贪婪之心 | 物品 `270175`（ilvl 344）；主动法术 `1297761`；噬灭伤害 `1305374`；叠加敏捷光环 `1305376` | **完全支持（有次要 TODO）** | `unique_gear_midnight.cpp:3748-3801` 完整实现；180s 实测开启 `2` 次（90s CD，20s 持续），触发 `16` 次 `devour_morsel (1305374)` 物理伤害，叠加 `devoured_strength (1305376)` 至最高 `9` 层并在主 Buff 结束时同步清除 | `unique_gear_midnight.cpp:3793` 标注 `equip_se->proc_flags2_ = PF2_ALL_HIT; // TODO: confirm`（哪些攻击类型可触发噬灭尚未经 100% 穷举验证；对单目标高攻速敏锐盗贼影响轻微） |
| 被动饰品：扭曲恐兽触须 | 物品 `281215`（ilvl 341）；驱动 `1310404` / 新目标触发 `1310446`；光环 `1310414`（毁灭之力） | **完全支持** | `unique_gear_midnight.cpp:4822-4871` 完整实现；180s 实测开怪首击（`t=0.025s`）立即触发新目标保底 **`3` 层** `devastating_power (1310414)`，战斗中最高叠至 `8` 层 | **无偏差**（单目标仅首次接触触发 1 次 3 层保底，与客户端说明一致） |
| 披风与戒指特效 | 披风 `268253`（Chosen Bloodslayer's Banded Poncho）；戒指 `281029`（Band of the Swarmcaller） | **支持，带未验证警告** | SimC 运行时输出 2 条 `Implementation Not Yet Verified` 警告：两件装备均假设多目标伤害不分摊 | **单目标无影响**：Phase 8 单目标 Patchwerk 对照不受 AoE 分摊假设影响；若未来扩展多目标实验需注意 |
| 样本属性与副属性映射 | WCL `CombatantInfo` 快照 vs SimC `buffed_stats` | **高度一致** | 敏捷 `2820` vs `2824`（+0.14%）、精通 `1532` vs `1528`（-0.26%）、加速/吸血/闪避 `69/90/167` vs `69/90/167`（完全一致）；暴击/急速/全能差异（`982/795/107` vs `1068/644/176`）源于两件制造装公函、种族昼夜被动及食物/合剂快照差异 | 在 Phase 8 受控对照中，所有待比较 APL 共享同一锁定 `.simc` 角色面板，上述微小静态属性差异不引入组间偏差 |
| 消耗品：潮誓强化符文 | WCL 携带 `Tidesworn Augment Rune (1295329)` | **未注册（次要缺失）** | `engine/player/consumable.cpp:601-615` 仅注册 `void_touched (1264426)`，传 `augmentation=tidesworn` 报错退出（exit 30） | **替代方案**：使用同资料片 `augmentation=void_touched`（或 `augmentation=disabled` 在消融实验中关闭强化符文）；已在 `didada_base.simc` 明确标注 |
| 午夜 S2 Omnium 核心符文系统 | WCL `Buffs` 观测到萦绕符文 `1287665` 与精通狡诈符文 `1287771` | **SimC 支持但 WCL `CombatantInfo` 缺失** | SimC 支持 `omnium_talents=136822:1/...`（参见内置 `MID2_Rogue_Subtlety.simc`），但 WCL `CombatantInfo.talentTree` 与 `customPowerSet` 不包含该树，无法自动从 WCL 还原；且 SimC 对 `Rune of Unleashed Fire` 标有 `Implementation Not Yet Verified` | **Phase 7/8 建议**：在基准角色中统一省略（或统一锁定同一套）`omnium_talents`，避免无关系统噪声干扰手法消融结论 |

---

## 三、SimC 自定义 APL 状态表达式能力对照表

以下所有表达式均已在 [03_custom_apl_smoke.simc](profiles/03_custom_apl_smoke.simc) 中经 `simc` 真实解析与 200 次迭代运行验证（零语法/求值告警）。

| 战斗状态需求 | SimC 表达式 | 支持级别 | 说明与 Phase 7 使用注意 |
| --- | --- | --- | --- |
| 当前连击点 / 差额 | `combo_points`、`combo_points.deficit` | **原生支持** | 7 点构筑下返回 `0..7` |
| 连击点上限 / 有效连击点 | `cp_max_spend`、`effective_combo_points` | **原生支持** | `cp_max_spend=7`；`effective_combo_points` 自动叠加超荷充能与强制增压 |
| 能量 / 上限 / 差额 / 回复速率 | `energy`、`energy.max`、`energy.deficit`、`energy.regen` | **原生支持** | 另有 `energy.time_to_max`、`energy.time_to_X` 可用 |
| 暗影之舞状态 / 剩余 / **已持续时长** | `buff.shadow_dance.up`、`buff.shadow_dance.remains`、`buff.shadow_dance.elapsed` | **原生支持** | **`buff.shadow_dance.elapsed` 直接原生支持**（`buff.cpp:362-367`），可直接表达“舞初 <3s / 舞尾 ≥6.5s”等时间切分规则，无需自建计时变量 |
| 潜行/舞态统一判断 | `stealthed.rogue`、`stealthed.basic`、`stealthed.all` | **原生支持** | `stealthed.rogue` 覆盖潜行、消失、暗影之舞、诡诈 |
| 暗影技巧层数 / 距下次平砍触发预测 | `buff.shadow_techniques.stack`、`time_to_sht.1..4` | **原生支持** | 上限 14 层；`buff.shadow_techniques.react` 亦可配合反应时间使用 |
| 诡谋承袭活跃与剩余 | `buff.ancient_arts.up`、`buff.ancient_arts.down`、`buff.ancient_arts.remains` | **原生支持** | 对应光环 `1269163`（12s） |
| 锋化之刃层数 | `buff.escalating_blade.stack` | **原生支持** | `0..4`，4 层时 `coup_de_grace` 就绪 |
| 静默风暴 / 预谋 / 暗影之刃 / 洞悉弱点 | `buff.silent_storm.up`、`buff.premeditation.up`、`buff.shadow_blades.up`、`buff.find_weakness.up` | **原生支持** | 全部实测触发且可查询 `.remains` |
| 超荷充能点数存在性 | `buff.supercharge_1.up` .. `buff.supercharge_7.up` | **原生支持（略有变通）** | 因倒序消费，`buff.supercharge_1.up` 等价于“至少有 1 个超荷点数”；判断剩余个数可用 `buff.supercharge_1.up+buff.supercharge_2.up+...` |
| 影分身就绪 / 剩余 CD / 当前急速后冷却时长 | `cooldown.secret_technique.ready`、`cooldown.secret_technique.remains`、`cooldown.secret_technique.duration` | **原生支持** | `duration` 返回当前急速与天赋修正后的实时冷却周期 |
| 暗影之舞充能数与分数充能 | `cooldown.shadow_dance.charges`、`cooldown.shadow_dance.charges_fractional`、`cooldown.shadow_dance.remains` | **原生支持** | 双充能下 `charges_fractional` 范围 `0.0..2.0` |
| 暗影之刃 / 主动饰品冷却 | `cooldown.shadow_blades.ready`、`cooldown.shadow_blades.remains`、`trinket.1.cooldown.ready`、`trinket.1.cooldown.remains` | **原生支持** | `use_item,slot=trinket1` / `use_item,name=voracious_heart_of_ulatek` 均可调用 |
| 上一 GCD 技能 | `prev_gcd.1.secret_technique`（支持 `prev_gcd.1..N.<action>`） | **原生支持** | 精准识别“紧接影分身后的下一核心招” |
| 距上次施放某技能的精确间隔 | `time-action.secret_technique.last_used` | **原生支持** | `action.<name>.last_used` 返回上次施放时间戳（秒），与 `time` 相减即可得到精确间隔（注意首次施放前 `last_used` 为极小负值，需配合 `action.secret_technique.last_used>0` 或结合 `prev_gcd.1` 判断） |
| 目标数 / 血量百分比 / 剩余存活时间 / 战斗时间 | `active_enemies`、`spell_targets.shuriken_storm`、`target.health.pct`、`target.time_to_die`、`time`、`fight_remains` | **原生支持** | 固定时长下 `fight_remains = max_time - time`；固定血量下 `target.time_to_die` 由动态 DPS 估算 |
| 套装激活状态 | `set_bonus.midnight_season_2_2pc`、`set_bonus.midnight_season_2_4pc` | **原生支持** | 均在 Didada 构筑下求值为 `1` |
| 跨波次携带残余连击点/暗影技巧进 Boss 战 | `rogue.initial_shadow_techniques` 等 | **需变通 / 受限** | SimC 默认战斗从 0s 潜行满能 0 点起手；大秘境“带上一波残血守卫与满层暗影技巧接 Boss”的场景无法靠默认 Patchwerk 还原，需通过 SimC 专有选项或自定义 precombat 变通模拟，且无法模拟真实队友站位/停手指令 |
| 目标精确 3D 距离 / 碰撞体 / 视角 / 队友转火分工 | — | **无法表达** | Patchwerk 无空间坐标与走位；SimC 仅适合控制变量下的纯单体或抽象固定目标数手法/消融验证 |
