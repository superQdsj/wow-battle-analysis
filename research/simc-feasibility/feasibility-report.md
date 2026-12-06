# Phase 6：SimulationCraft 环境与机制可行性调查报告

> **对应任务**：GitHub Issue #34（Epic #31） · **工作分支**：`research/simc-feasibility`（基于 `integrate/rotation-validation@dbb7823`）
> **实测复现脚本**：[smoke_check.py](smoke_check.py) · **实测摘要**：[smoke-summary.json](smoke-summary.json) · **逐项机制审计**：[mechanisms-audit.md](mechanisms-audit.md)

## 一、可行性总结论

**结论：条件可行（Conditionally Feasible —— 无核心版本或机制阻塞项，可直接支撑 Phase 7 与 Phase 8，但须严格锁定若干运行参数与已知次要偏差）。**

1. **版本与数据完全兼容，无版本漂移阻塞**：本机编译的 SimC `midnight` 分支（commit `98b7c5e0d0598af4299c36b9dca1d89b25095914`）内置 Live DBC 为 **`12.1.7.71319`**（hotfix `2026-12-05/71319`）。经逐行比对 SimC 历史提交 `9933ffb`（精确对应本机国服客户端与 `mechanic-tables.json` 的 `12.1.5.70961`）至 `f30ed72` / `98b7c5e`，**`SpellDataDump/rogue.txt`、`engine/class_modules/sc_rogue.cpp` 及内置敏锐 APL 均无任何技能数值或机制变更**（仅版本头一行差异）。
2. **核心机制与主构筑高度忠实支持**：从真实 WCL 样本 Didada（`kbFvg7yYjaTh3zAr#fight=8`，+24 黄金风蛇）导出的 77 项天赋节点、16 件装备（含午夜 S2 4 件套 `setID=2064`）、主动饰品乌拉特克贪婪之心（`270175`/`1297761`）与被动饰品扭曲恐兽触须（`281215`/`1310404`）全部无报错运行；7 连击点、暗影技巧叠层（最高 14 层）与迅影双倍跳层、诡谋承袭回补与暗影克隆、锋化之刃 4 层触发致命一击、静默风暴、双充能暗影之舞及侵蚀之影急速动态延时、影分身急速减冷却、暗影之刃、超荷充能与强制增压均在真实模拟日志中逐一验证通过。
3. **固定 1 亿血量、固定时长、自定义 APL 与逐规则归因全部跑通**：
   - 在午夜压缩后的数值体系下，单目标敏锐盗贼基准 DPS 约 `22.4万～24.0万`，**固定 1 亿血量（`override.target_health=100000000`）击杀时长中位数约 `448.0s`（约 7 分 28 秒）**，完全落在合理战斗窗口内，不触及超时截断。
   - **发现并解决 4 个关键工程陷阱**（详见下文）：`fixed_time=1` 默认仍启用 ±20% 时长浮动（须加 `vary_combat_length=0`）；全局传 `enemy_health=` 会被静默忽略（须用 `override.target_health=`）；多线程未开 `deterministic=1` 时即使固定 `seed` 也不可逐字节复现；`separate_stats_by_actions=1` + `report_details=1` HTML 可实现跨全量迭代的逐 APL 规则行命中归因（存在 86 行 marker 上限）。

---

## 二、8 项核验维度实证结果

### 1. SimC 环境编译、版本与 WoW 补丁核验

- **安装方式**：macOS 26.6.2（Apple Silicon `arm64`，15 核）无 Homebrew 预编译包，从官方 GitHub 仓库 `simulationcraft/simc` 的 `midnight` 分支拉取源码，通过 CMake Release 模式离线编译纯 CLI 二进制（`-DBUILD_GUI=OFF -DBUILD_TESTING=OFF -DSC_NO_NETWORKING=ON`），外置安装至 `~/.local/bin/simc`，耗时 29 秒。
- **精确标识**：
  - Git commit：`98b7c5e0d0598af4299c36b9dca1d89b25095914`（分支 `midnight`）
  - CLI 版本：`SimulationCraft 1210-01 for World of Warcraft 12.1.7.71319 Live (hotfix 2026-12-05/71319, git build midnight 98b7c5e, no-networking)`
  - PTR DBC 同步包含 `12.2.0.71269`（默认关闭，`ptr=0`，本项研究始终使用 Live 数据）。
- **12.1.5.70961 vs 12.1.7.71319 核验**：
  - 本机 WoW 国服客户端 `.build.info` 与 [mechanic-tables.json](../rotation-discovery/mechanic-tables.json) 均为 `12.1.5.70961`。
  - 经 GitHub Compare 核对 SimC `9933ffb`（`12.1.5.70961` 数据更新提交）至 `f30ed72`（`12.1.7.71319`）与 `98b7c5e`（HEAD）：`sc_rogue.cpp` 自 `2026-10-15`（`e0a0fdd`）起无任何修改；`SpellDataDump/rogue.txt` 仅首行版本号变更（`+1/-1`），全部敏锐盗贼技能冷却、充能、伤害系数、天赋效果均逐字一致。

### 2. 样本构筑到 `.simc` Profile 的映射核验

以 `observability.md` 与 `supplemental-observability.md` 的代表样本 **Didada**（WCL `kbFvg7yYjaTh3zAr#fight=8`，Actor 34，+24 黄金风蛇）构建基准配置 [didada_base.simc](profiles/didada_base.simc)：

- **天赋树**：WCL `CombatantInfo.talentTree` 共 78 条记录，其中 77 条（32 职业树 + 31 专精树 + 14 欺诈者英雄树）按 `entry_id:rank` 通过 `class_talents=` / `spec_talents=` / `hero_talents=` 直接导入 SimC，**零缺失、零报错**；第 78 条（`123370`，nodeID `99842`）为英雄树选择节点，由 `hero_talents=` 隐式指定。SimC 同步反推出标准游戏内天赋代码：
  `CUQAAAAAAAAAAAAAAAAAAAAAAAgx2MAAAAAwsMGLTjxyYMDzYYmZmxMz2MmZsMmZmZmxgxMbDAAAADGDYMLGGYgZRL0iNMDYmBzMDA`
- **装备与属性核对**：16 件实战装备（含 4 件 `setID=2064` 午夜 S2 套装、`270175` 乌拉特克贪婪之心、`281215` 扭曲恐兽触须、全部附魔与宝石 ID）均被 SimC 正确识别。面板对照如下：

| 属性 / 副属性等级 | WCL `CombatantInfo` 快照 | SimC `buffed_stats` 实测 | 偏差与原因说明 |
| --- | ---: | ---: | --- |
| 敏捷（Agility） | `2,820` | `2,824` | `+0.14%`（种族/强化符文微小差异） |
| 精通等级（Mastery） | `1,532` | `1,528` (`105.09%`) | `-0.26%` |
| 暴击 / 急速 / 全能等级 | `982 / 795 / 107` | `1,068 / 644 / 176` | 2 件制造装（肩/脚）公函、种族昼夜被动与食物/合剂快照差异 |
| 加速 / 吸血 / 闪避等级 | `69 / 90 / 167` | `69 / 90 / 167` | **完全一致（0 偏差）** |

- **映射缺口（如实记录）**：
  1. WCL 样本携带的 **潮誓强化符文**（`Tidesworn Augment Rune`, `1295329`）未注册于 SimC `engine/player/consumable.cpp`，直接传 `augmentation=tidesworn` 会报初始化错误（exit 30），基准档案改用同资料片已注册的 `augmentation=void_touched`（`1264426`）。
  2. 午夜 S2 的 **Omnium 核心符文系统**（WCL 运行时观测到萦绕符文 `1287665` 与精通狡诈符文 `1287771`）不出现在 `CombatantInfo.talentTree`，且 SimC 对 `Rune of Unleashed Fire` 标有 `Implementation Not Yet Verified`；基准档案明确省略 `omnium_talents` 以避免与输出手法无关的噪声。
  3. 样本披风（`268253`）与戒指（`281029`）触发 2 条 SimC `Implementation Not Yet Verified` 警告（多目标伤害默认不分摊），单目标 Patchwerk 场景不受影响。

### 3. 敏锐盗贼核心机制实测核验

在 [04_trace_1iter_seed.simc](profiles/04_trace_1iter_seed.simc)（180s，`seed=20261206`，`log=1`，共 `10,488` 行战斗日志）中逐项实测确认，完整对照见 [mechanisms-audit.md](mechanisms-audit.md)，关键实测数值如下：

- **7 连击点上限**：`resources_max.combo_points = 7`，实际观测到 `7` 点满点终结。
- **暗影技巧与迅影**：触发 `286` 次叠层事件，实测最高叠至 **`14` 层**（基础 10 + 深邃诡计 2 + 隐秘诡计 2）；舞内观测到 **`104` 次单次 `+2` 层跳变**（迅影生效）。
- **诡谋承袭**：获得并消耗 `32` 次 `ancient_arts (1269163)`，通过 `Shadow Techniques (Ancient Arts)` 回补 **`219.0` 连击点**（均 `6.84` 点/次，溢出 `0`），触发 `72` 次暗影克隆。
- **暗影之舞、舞影成双与侵蚀之影**：180s 内开启 `10` 次，最短双舞间隔 **`9.200s`**（与 WCL 第三轮留出中位 `9.10s` 吻合）；单次舞持续 **`7.317s`～`8.202s`**，首舞初始 `7.317s` 并在急速上升后动态延长至 **`8.088s`**。
- **影分身急速减冷却**：180s 内施放 `10` 次；嗜血期间实测冷却 **`13.365s`～`14.513s`**，非嗜血期间 **`17.375s`～`18.866s`**。
- **锋化之刃 → 致命一击**：`escalating_blade (441786)` 满 4 层 `11` 次、施放 `coup_de_grace (441776)` `11` 次；无超荷时无情打击回能 `48.0`（对应 `7 + 5 = 12` 有效连击点）。
- **静默风暴 / 超荷充能 / 暗影之刃**：静默风暴触发/刷新 `14` 次；每次暗影之舞稳定赋予 `supercharge_1` 与 `supercharge_2`（各 `10` 次）；暗影之刃开启 `2` 次，持续严格为 `16.000s`。
- **双饰品实测**：乌拉特克贪婪之心开启 `2` 次，触发 `16` 次 `devour_morsel` 伤害并叠加 `devoured_strength` 至 `9` 层；扭曲恐兽触须首击保底叠加 `3` 层 `devastating_power`，战斗最高 `8` 层。

### 4. 自定义 APL 与战斗状态表达能力实测

在 [03_custom_apl_smoke.simc](profiles/03_custom_apl_smoke.simc) 中完全覆写 `actions=` 并运行 200 次有效迭代（`DPS = 220,152.81 ± 899.68`），通过 5 个 `variable` 探针一次性验证了 30+ 关键状态表达式，**全部零错误解析与求值**：

- **原生直接支持（覆盖 Phase 7 全部核心决策条件）**：`combo_points`、`cp_max_spend`、`effective_combo_points`、`energy` / `.max` / `.deficit` / `.regen`、`stealthed.rogue`、`buff.shadow_dance.up` / `.remains` / **`.elapsed`**、`buff.shadow_techniques.stack`、`buff.ancient_arts.up` / `.remains`、`buff.escalating_blade.stack`、`buff.silent_storm.up`、`buff.premeditation.up`、`buff.supercharge_1.up`、`cooldown.secret_technique.ready` / `.remains` / `.duration`、`cooldown.shadow_dance.charges` / `.charges_fractional` / `.remains`、`cooldown.shadow_blades.ready` / `.remains`、`trinket.1.cooldown.ready`、`prev_gcd.1.secret_technique`、**`time-action.secret_technique.last_used`**、`active_enemies`、`spell_targets.shuriken_storm`、`target.health.pct`、`target.time_to_die`、`time`、`fight_remains`、`set_bonus.midnight_season_2_2pc` / `4pc`。
- **受限或无法表达**：跨大秘境波次继承残余连击点/暗影技巧的起手状态（需特殊起手设置，且默认 Patchwerk 不含前一波小怪）、空间坐标/走位/Boss 停手或转火分工机制。

### 5. 实验控制与统计能力实测

下表汇总全部真实运行的基准实验结果（精确参数见各 `.simc` 文件，所有均在单目标 Patchwerk、`seed=20261206`、`deterministic=1`、`threads=1`、`vary_combat_length=0` 下完成）：

| 基准实验 | 模式与参数 | 有效迭代数 | DPS 均值 ± 95% CI | DPS 标准差 | DPS 分位数 (`p05 / p50 / p95`) | 战斗时长 / 击杀时间 (TTK) |
| --- | --- | ---: | ---: | ---: | --- | --- |
| `01_default_fixed_time_240s` | `fixed_time=1`, `max_time=240` | 500 (`iterations=501`) | `240,452.92 ± 623.02` | `7,107.74` | `228,700 / 240,336 / 252,483` | 严格 `240.000s`（min=max=240.0） |
| `02_default_fixed_100m_hp` | `fixed_time=0`, `override.target_health=100000000` | 500 (`iterations=501`) | `223,834.14 ± 573.61` | `6,544.01` | `213,759 / 223,333 / 234,296` | **`447.489s ± 1.144s`**（中位 `448.043s`，区间 `407.60s`～`487.48s`，标准差 `13.050s`） |
| `03_custom_apl_smoke` | `fixed_time=1`, `max_time=240`, 自定义最小 APL | 200 (`iterations=201`) | `220,152.81 ± 899.68` | `6,491.53` | `209,938 / 219,893 / 231,130` | 严格 `240.000s` |
| `04_trace_1iter_seed` | `fixed_time=1`, `max_time=180`, `iterations=1`, `log=1` | 1 | `243,073.67` | — | — | `180.000s`（10,488 行日志） |

**实测暴露的 4 项关键实验控制细节**：

1. **固定血量必须用 `override.target_health=`（或目标作用域 `enemy=...` 后接 `enemy_health=`）**：在全局位置直接写 `enemy_health=100000000` 会触发 `Trivial: Warning: Unknown option 'enemy_health'` 并被静默忽略，导致 SimC 按预期 DPS 自动生成约 70M 血量。改用 `override.target_health=100000000` 后，500 次迭代总伤害 `min=100,000,050.8`、`mean=100,078,151.2`（仅 0.078% 终结一击溢出），严格实现固定 1 亿血量击杀。
2. **固定时长必须显式设置 `vary_combat_length=0`**：SimC 默认 `vary_combat_length=0.20`，即使指定 `fixed_time=1 max_time=300`，战斗时长仍会在 `240s～360s` 间波动；加 `vary_combat_length=0` 后全部迭代严格锁定为 `240.000s`。
3. **随机种子确定性与线程陷阱（实测对照 `05_determinism_check`）**：
   - `threads=1` + `deterministic=1`：两次运行均值 `240281.1263503628` vs `240281.1263503628`（**逐位完全一致**，`count=100`）。
   - `threads=4` + `deterministic=0`：跨次运行存在线程合并顺序与动态工作窃取导致的浮点或迭代分布漂移（同脚本两次重复运行分别观测到 `240397.53804231127` 与 `240397.53804231118`，前测无 `deterministic=1` 的 100 迭代 4 线程对照亦出现约 `38.0 DPS` 漂移）。
   - `threads=4` + `deterministic=1`：两次运行均值 `239805.56581142123`（差值 `0.0`），但每条工作线程各丢弃 1 次预热迭代，使 `iterations=101` 仅收集到 `count=97`（而非 `100`）；且 `deterministic=1` 与 `target_error!=0` 互斥（`sim.cpp:4453`）。
   - `deterministic=1` 时 SimC 会从初始 `seed` 派生每轮确定性子种子，`json2` 的 `sim.options.seed` 显示的是最后一次迭代的派生种子，而非初始输入值。
4. **全量逐迭代分位数与逐轮种子提取**：结合 `deterministic=1`、`iterations=N+1`（偶数 `N`）、`threads=1` 与 `report_iteration_data=0.5`，SimC 会在 JSON 的 `sim.iteration_data.low` + `high` 中导出 **100% 全部 `N` 次有效迭代的精确 DPS 与单轮种子**，使 Phase 8 无需修改 SimC 源码即可直接计算精确分位数（p5/p25/p50/p75/p95）、95% CI 与配对/非参数检验，并可按单轮种子精确复现任意极端样本。

### 6. 可观测性与动作来源追踪实测（支撑 Phase 7/8 规则覆盖归因）

实测验证了 3 条互补追踪链路：

1. **逐 APL 规则行全迭代统计（纯 JSON，强烈推荐给 Phase 7/8）**：开启 `separate_stats_by_actions=1` 后，SimC 为每条 APL 规则行分配唯一单字符 `marker`，并在 JSON `sim.players[0].stats` 中按 `<action_name>__<marker>` 拆分输出全量迭代平均施放次数与伤害占比（如 `03_custom_apl_smoke` 拆出 `secret_technique__H: 12.68`、`coup_de_grace__I: 14.19`、`eviscerate__K: 84.48` 等 9 条逐规则统计）。结合 `report_details=1` 生成的 HTML APL 图例即可建立 `marker ↔ (action_list, if_expr)` 精确映射。
   - **已发现硬上限**：`engine/player/player.cpp:4285-4290` 中单字符 marker 仅覆盖前 **86 条** APL 规则（`0-9`, `A-Z`, `a-z` 等），第 87 条起全部折叠为 `.`。Phase 7 编写自定义 APL 时应将总规则行数控制在 `<80` 行以内（必要时拆为聚焦子列表），即可保证 100% 规则行无冲突归因。
2. **单次迭代逐招全状态快照（JSON + HTML）**：开启 `json2=<path>,full_states=1`（注意不是顶层选项 `json_full_states=1`，顶层传参会被忽略），`action_sequence` 逐招输出时间戳、技能名/ID、能量与连击点快照、全部 Buff（含层数与剩余时间）、全部 Cooldown（含充能与剩余时间）及目标 Debuff；配合 `report_details=1` 的 HTML Sample Sequence 表，在 `04_trace_1iter_seed` 中 **189/189（100%）战斗内施法均精确归因到 `(marker, action_list)`**。
3. **毫秒级事件战斗日志**：`iterations=1 log=1` 输出完整事件流（180s 约 10,488 行），含每次平砍、暗影技巧触发、资源增减、无情打击回能、诡谋承袭回补与暗影克隆命中，用于机制核验与异常排查。

### 7. 社区默认 APL 调研（严格遵守信息隔离）

- **位置与规模**：SimC 内置敏锐盗贼默认 APL 位于 `$SIMC_SRC/ActionPriorityLists/default/rogue_subtlety.simc`（共 72 行，含 `precombat`、`default`、`build`、`cds`、`fill`、`finish`、`item`、`race` 8 个动作列表，同时兼容死亡猎手与欺诈者两套英雄天赋）。
- **作为基线对照组与兜底分支的可行性**：
  - 在 Didada 样本构筑下无需任何修改即可直接稳定跑通（固定 240s 均值 `240,452.92 DPS`，固定 1 亿血量均值 `223,834.14 DPS` / `447.49s` TTK），且在苹果芯片上 500 次迭代单线程仅需约 0.5 秒，完全满足 Phase 8 大规模消融与基线对照的性能要求。
  - 在 Phase 7 构造“社区 APL 兜底”对照版本时，可将 Phase 4 独立理论规则置于高优先级前置子列表（例如 `actions.theory_*`），未覆盖状态再落入隔离命名的兜底列表（例如 `actions.fallback_community_*`），配合 `separate_stats_by_actions=1` 即可直接统计“理论规则命中占比 vs 社区兜底触发占比”，实现完全透明的规则覆盖归因。
  - **隔离合规声明**：本报告仅记录社区默认 APL 的文件结构与基准指标，不向 Phase 4 共享任何社区输出规则或优先级逻辑。

### 8. 已知实现偏差、局限与风险清单

| 类别 | 具体问题 / 偏差 | 严重度 | 对 Phase 7 / Phase 8 的影响与应对 |
| --- | --- | --- | --- |
| 机制细节 | `sc_rogue.cpp:8684`：`ancient_arts` 消耗时标注 `TOCHECK`，未二次检验终结瞬间暗影技巧是否仍 `>=5` 层 | 低 | 仅在连续施放多个生成技把已存层数消耗到 `<5` 后才可能出现差异；记录于审计报告，不阻塞验证 |
| 饰品细节 | `unique_gear_midnight.cpp:3793`：乌拉特克贪婪之心 `PF2_ALL_HIT` 标有 `TODO: confirm` | 低 | 同一角色横向比较不同 APL 时同受影响，不扭曲相对排序 |
| 装备细节 | 披风 `268253`、戒指 `281029` 标有 `Implementation Not Yet Verified`（多目标伤害不分摊） | 低 | 单目标 Patchwerk 完全不受影响；若做多目标实验建议替换为常规属性装备或单列敏感性分析 |
| 消耗品缺失 | `Tidesworn Augment Rune (1295329)` 未注册于 `consumable.cpp` | 极低 | 使用 `augmentation=void_touched` 或统一禁用强化符文 |
| 资料片系统 | Omnium 核心符文未记录于 WCL `CombatantInfo.talentTree` | 低 | 基准角色统一省略 `omnium_talents` 以聚焦职业输出循环本身 |
| 游戏内 Bug 模拟 | SimC 默认 `bugs=1` 忠实复现若干线上 Bug（侵蚀之影无 DR、赤喉之咬触发预谋/暗影技巧等） | 信息 | 与当前线上日志环境保持一致，Phase 7/8 保持默认 `bugs=1` 即可 |
| 归因硬上限 | `separate_stats_by_actions=1` 单字符 `marker` 上限为 86 条 APL 规则 | 中（可控） | Phase 7 自定义 APL 总行数须 `<80` 行，否则超过 86 行的规则会被合并到 `.` |
| 场景边界 | Patchwerk 无大秘境跨波次残余资源起手、无空间距离与队友转火 | 中（固有边界） | 明确将 SimC 定位为“受控单目标（及抽象多目标）理论 DPS 与规则消融实验室”，与 Phase 5 真实大秘境日志回放形成互补而非替代 |

---

## 三、对 Phase 7 & Phase 8 的接口与运行参数建议

### 1. 推荐标准运行参数（Phase 8 基准协议）

```ini
# 固定环境变量与统计协议
fight_style=Patchwerk
desired_targets=1
vary_combat_length=0
seed=20261206
deterministic=1
threads=1
report_iteration_data=0.5
report_details=1
separate_stats_by_actions=1
optimal_raid=1

# 场景 A：固定 240 秒（对标黄金风蛇 ~4 分钟击杀窗）
fixed_time=1
max_time=240
iterations=1001   # 1 次预热 + 1,000 次有效迭代（约 1 秒完成）

# 场景 B：固定一亿血量（测量击杀时间 TTK 与长轴 DPS）
fixed_time=0
override.target_health=100000000
iterations=1001   # 1 次预热 + 1,000 次有效迭代（约 1.8 秒完成）
```

> **为什么推荐 `threads=1`？** 实测 Apple Silicon 单线程跑 `1,001` 次 240s 迭代仅耗时约 1 秒，却可换来 **100% 逐位可复现性**、精确 `count=1000`（不被多线程各扣预热迭代）以及 `report_iteration_data=0.5` 恰好导出全部 `500 + 500 = 1,000` 条逐迭代 DPS 与种子。若单组消融矩阵极大需要多线程加速，须同时开启 `deterministic=1` 并显式记录实际 `count`。

### 2. Phase 7 规则归因接口规范

1. **命名规范**：自定义 APL 严格区分子列表命名，例如 `actions.theory_cds`、`actions.theory_finish`、`actions.theory_build` 与 `actions.fallback_min` / `actions.fallback_community`，总有效规则行数保持 `<80` 行。
2. **多迭代覆盖归因**：运行带 `separate_stats_by_actions=1` 与 `report_details=1`，通过 HTML APL 图例提取 `marker → (action_list, if_expr)`，再与 JSON `sim.players[0].stats` 中的 `<action>__<marker>` 关联，即可零误差统计每条理论规则与兜底规则在 1,000 次迭代中的平均触发次数与覆盖率。
3. **单迭代一致性校验**：对固定 `seed` 运行 `iterations=1` + `json2=...,full_states=1` + `html=...`，将 JSON 每步决策前的完整状态快照（连击点、能量、Buff 层数/剩余/已持续、CD/充能）与 HTML Sample Sequence 的 `(marker, action_list)` 合并，即可直接对接 Phase 4 的 Python 决策引擎做逐招一致性交叉核验。
