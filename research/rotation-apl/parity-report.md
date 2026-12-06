# Phase 7：APL 一致性校验、规则归因与理论缺口报告（Parity & Attribution Report）

> **对应任务**：GitHub Issue #35（Epic #31） · **工作分支**：`research/rotation-apl`（基于 `integrate/rotation-validation@fa99409`）
> **冻结策略**：`trickster-subtlety-rogue-gold-serpent` v`1.0.0`（SHA-256 `4f34c60a5e35208be3360fb9242fa7bd69d8da7f9d53e08f74602b7e58d2ffab`）
> **SimC 版本**：`SimulationCraft 1210-01 for World of Warcraft 12.1.7.71319 Live`（`midnight@98b7c5e`）
> **自动化校验脚本**：[`verify_parity.py`](verify_parity.py) · **确定性结构化结果**：[`attribution-summary.json`](attribution-summary.json)

---

## 一、核心验证结论

1. **5 套策略全部无报错稳定运行，零语法/运行告警**：社区基线（`community_baseline`）、策略 A（`research_minimal_fallback`）、中间对照 A0（`research_empirical_only_minimal`）、策略 B（`research_community_fallback`）及中间对照 B0（`research_empirical_community_fallback`）均在固定 240s（200 次有效迭代）与固定 1 亿血量（50 次有效迭代，无超时截断）下完成冒烟验证。
2. **Phase 4 冻结引擎 ↔ SimC APL 逐招一致性达到 100.0%（0 翻译错误）**：将 4 套自定义策略的单次确定性 240s 完整模拟（`seed=20261206`）中每一个核心 GCD 与冷却动作的**决策前实时状态**直接喂给 Phase 4 冻结引擎 `PolicyEngine.decide(..., mode="realtime")`，全部研究覆盖态的动作与 `rule_id` 均实现 **100.0% 精确一致**，全部 `abstain` 态均严格落入预期兜底分支（0 次误归因）。
3. **研究规则在覆盖区间真正主导决策（81%–84% 核心 GCD），来源边界完全清晰**：
   - 策略 A（最小兜底）：`empirical_log` 占核心 GCD **84.28%**（188.74/223.94 招），`minimal_fallback` 占 **15.72%**（35.20 招）；爆发冷却 100% 由显式标注的 `derived_launch_policy`（15.85 招）驱动。
   - 策略 B（社区兜底，100% 完整保留 53 行社区可执行 APL）：`empirical_log` 占核心 GCD **81.13%**（182.11/224.47 招），`community_fallback` 占 **18.87%**（42.36 招）；爆发冷却中 `derived_launch_policy` 占 **72.49%**、`community_fallback` 占 **27.51%**。
4. **86 行 SimC marker 归因上限已彻底核验并建立无折叠追踪方案**：
   - 5 套标准策略的可执行 APL 行数分别为 `53 / 35 / 28 / 80 / 73` 行，**全部 ≤ 80 行，实测折叠行数为 0**（在不删减社区 APL 任何一行逻辑的前提下自然满足上限！）。
   - 经专门构造 **96 行（>86）压力测试**实测验证：`separate_stats_by_actions=1` 确实在 `z_comm_finish` / `z_comm_item` 折叠 5 行至 `.`（但因 `p1_/p2_` 字母序前置，研究规则折叠 **0 行**）；而 SimC HTML `Action Priority List` 表（`a->total_executions / sim.iterations`）**永不折叠**，且 `separate_stats_by_actions=0` 仅对实际执行的 49 行分配唯一 marker（**0 折叠**）并与 `sep1` 保持**逐位一致 DPS**（`229612.9164 == 229612.9164`）。
5. **在闭环模拟中如实暴露出 4 项研究理论缺口**（不篡改 Phase 4 冻结规则，完整记录交由 Phase 8 消融实验定量验证）。

---

## 二、5 套策略冒烟模拟与动作来源归因总表

> **口径声明**：下表为固定 `seed=20261206`、`deterministic=1`、`threads=1`、`vary_combat_length=0` 下的 **Phase 7 冒烟验证（240s 为 200 次有效迭代；100M HP 为 50 次有效迭代）**，用于验证可运行性、无卡死及动作来源覆盖归因，**不是 Phase 8 正式大规模 DPS 对照与消融实验结论**。

| 策略 | 可执行 APL 行数 | 折叠 marker 行数 | 240s 冒烟 DPS（±95% CI） | 100M HP 冒烟均值 TTK | 核心 GCD：`empirical_log` | 核心 GCD：兜底占比 | 其中实时语义改进标注占比 | 其中候选集落点占比 | 冷却动作来源 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `community_baseline`（社区对照） | 53 | 0 | `240,489.41 ± 1,011.12` | `430.283s` | — | `100.00%`（社区） | — | — | `100%` 社区（24.00） |
| `research_minimal_fallback`（策略 A） | **35** | **0** | `191,504.95 ± 1,521.71` | `524.738s` | **84.28%** (188.74) | `15.72%` 最小兜底 (35.20) | `16.75%` (37.52) | `5.64%` (12.63) | `100%` 推导启动假设（15.85） |
| `research_empirical_only_minimal`（对照 A0） | **28** | **0** | `67,243.71 ± 341.68` | `1,550.114s` | **73.43%** (148.35) | `26.57%` 最小兜底 (53.67) | `0.00%` (0.00) | `0.00%` (0.00) | `0`（零启动假设） |
| `research_community_fallback`（策略 B） | **80** | **0** | `227,887.80 ± 977.73` | `468.951s` | **81.13%** (182.11) | `18.87%` 社区兜底 (42.36) | `18.35%` (41.18) | `4.65%` (10.44) | `72.49%` 推导启动假设 (14.47) / `27.51%` 社区 (5.49) |
| `research_empirical_community_fallback`（对照 B0） | **73** | **0** | `231,330.45 ± 1,011.13` | `453.810s` | **81.30%** (181.59) | `18.70%` 社区兜底 (41.77) | `18.54%` (41.42) | `4.94%` (11.03) | `100%` 社区（19.93） |

### 逐条 Phase 4 规则在 240s 冒烟中的平均触发次数（策略 A vs 策略 B）

| `rule_id` | 来源类别 | 策略 A（最小兜底） | 策略 B（社区兜底） | 对照 B0（纯实证+社区兜底） |
| --- | --- | ---: | ---: | ---: |
| `CD-010-MAJOR-BURST-SYNC-LAUNCH`（3 招协同包） | `derived_launch_policy` | `6.78`（约 2.26 轮） | `8.78`（约 2.93 轮） | `0.00`（未启用） |
| `CD-020-MAJOR-SECOND-DANCE-BRIDGE` | `derived_launch_policy` | `2.11` | `2.78` | `0.00`（未启用） |
| `CD-030-SOLO-DANCE-SECRET-PREPARED` | `derived_launch_policy` | `1.63` | `2.91` | `0.00`（未启用） |
| `CD-035-SOLO-DANCE-SECRET-LOW-CP-PREMED` | `derived_launch_policy` | `5.33` | `0.00` | `0.00`（未启用） |
| `GCD-010-EARLY-DANCE-SECRET` | `empirical_log` + `realtime_semantic_refinement` | `7.25` | `7.67` | `7.60` |
| `GCD-015-ANY-DANCE-SECRET-READY` | `empirical_log` + `realtime_semantic_refinement` | `1.85` | `0.83` | `0.81` |
| `GCD-020-DANCE-COUP-WITH-ART` | `empirical_log` + `realtime_semantic_refinement` | `7.62` | `9.19` | `9.08` |
| `GCD-030-DANCE-FULL-CP-PREP-AFTER-SECRET` | `empirical_log` + `rt_hyp` + `candidate_resolution` | `7.46` | `5.28` | `5.71` |
| `GCD-035-DANCE-FULL-CP-PREP-EARLY` | `empirical_log` + `candidate_resolution` | `5.17` | `5.16` | `5.32` |
| `GCD-040-DANCE-SINGLE-EVIS-WITH-ART` | `empirical_log` + `realtime_semantic_refinement` | `13.34` | `18.21` | `18.22` |
| `GCD-042-DANCE-SINGLE-EVIS-MID-LATE` | `empirical_log` | `19.70` | `24.93` | `25.04` |
| `GCD-045-DANCE-LATE-MULTI-FINISHER` | `empirical_log` + `candidate_resolution` | `0.00`（单目标） | `0.00`（单目标） | `0.00`（单目标） |
| `GCD-050-STEALTH-SINGLE-SHADOWSTRIKE` | `empirical_log` | `25.50` | `29.24` | `28.96` |
| `GCD-055-ORDINARY-SINGLE-BACKSTAB` | `empirical_log` | `72.82` | `54.71` | `52.83` |
| `GCD-056-ORDINARY-MULTI-SHURIKEN-STORM` | `empirical_log` | `0.00`（单目标） | `0.00`（单目标） | `0.00`（单目标） |
| `GCD-060-ORDINARY-FULL-CP-PRIME-EDGE4` | `empirical_log`（低置信度） | `17.26` | `13.60` | `14.43` |
| `GCD-062-ORDINARY-FULL-CP-CHAIN-EVIS` | `empirical_log` | `7.04` | `7.97` | `8.18` |
| `GCD-064-ORDINARY-FULL-CP-COUP-RECENT-SECRET` | `empirical_log` | `1.24` | `2.46` | `2.58` |
| `GCD-065-ORDINARY-FULL-CP-EVIS-RECENT-SECRET` | `empirical_log` | `2.49` | `2.86` | `2.83` |

> **关键观察**：对比对照 A0（`67,243.71 DPS`，0 爆发启动）与策略 A（`191,504.95 DPS`，加入推导启动假设），定量证实**主动爆发启动规则的贡献不可归入 Phase 4 默认冻结实证基线**，必须在报告与 Phase 8 中严格分列。

---

## 三、Policy ↔ APL 自动化逐招一致性校验（`verify_parity.py`）

对 4 套自定义策略分别运行单次确定性 240s 完整追踪（`iterations=1`, `seed=20261206`, `log=1`, `json2=...,full_states=1`, `html=...`, `separate_stats_by_actions=0`），重构每一步施法前的完整 `CombatState` 并直接调用冻结引擎 `PolicyEngine.decide(..., mode="realtime")`：

| 策略 | 核心 GCD 总数 | Phase 4 `decided`（覆盖率） | `single_action` 动作+规则精确一致 | `candidate_set` 成员+规则一致 | `core_gcd` 总一致率 | 翻译错误数 | 推导启动假设（`cooldown_launch`）一致率 | `CD-010` 三技能同步偏差 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `research_minimal_fallback`（策略 A） | 225 | 194 (86.22%) | **186/186 (100.0%)** | **8/8 (100.0%)** | **100.0%** | **0** | **14/14 (100.0%)** | `[0ms, 0ms]` |
| `research_empirical_only_minimal`（对照 A0） | 205 | 150 (73.17%) | **150/150 (100.0%)** | 0/0 (—) | **100.0%** | **0** | 0/0 (100.0%) | `[]` |
| `research_community_fallback`（策略 B） | 222 | 179 (80.63%) | **168/168 (100.0%)** | **11/11 (100.0%)** | **100.0%** | **0** | **11/11 (100.0%)** | `[0ms, 0ms, 0ms]` |
| `research_empirical_community_fallback`（对照 B0） | 225 | 175 (77.78%) | **160/160 (100.0%)** | **15/15 (100.0%)** | **100.0%** | **0** | 0/0 (100.0%) | `[]` |

### 1. 候选集合单目标落点核对

在单目标追踪中，`candidate_set` 规则 100% 落入 Phase 4 冻结候选集内部：
- 策略 A：`GCD-030 -> shadowstrike`（5 次），`GCD-035 -> shadowstrike`（3 次）；
- 策略 B：`GCD-030 -> shadowstrike`（6 次），`GCD-035 -> shadowstrike`（5 次）；
- 对照 B0：`GCD-030 -> shadowstrike`（7 次），`GCD-035 -> shadowstrike`（8 次）。

### 2. 技能不可用时的合法降级核对（`--guard-fallback off` 对照）

为专门检验低能量状态下的合法降级行为，额外运行了 `research_minimal_fallback_unguarded`（关闭 `variable.research_gcd_covered` 守卫）：
- 在 225 次核心 GCD 中，出现 **0 次翻译错误** 与 **2 次 `legal_degradation:insufficient_energy`**（分别在 `t=103.202s` 能量 36、`t=219.700s` 能量 39）：
  - 此时 `GCD-035` 命中并推荐候选集 `[shadowstrike, shuriken_storm]`（均需 50 能量）；
  - 关闭守卫后，SimC 合法跳过不可用的 50 能量暗影打击，落入 `p3_fallback_min` 施放 35 能量终结技（`eviscerate` / `coup_de_grace`）；
  - 开启默认守卫后，SimC 等待 ~0.3s 能量回满 50 并忠实执行 `GCD-035`，实现 100.0% 一致性。

### 3. 规则未覆盖态（`abstain`）兜底路径分布

全部 `abstain` 态 **0 次误触发 `empirical_log` 规则**，100% 路由至对应兜底分支。单次追踪中的未覆盖子类型分解如下：

| 未覆盖状态分类 | 策略 A（31 次） | 策略 B（43 次） | 对照 B0（50 次） | 实际兜底动作对比 |
| --- | ---: | ---: | ---: | --- |
| `GAP-O3`：舞外满点、无诡谋承袭、锋化 `<4`、前序为生成技 | 28 | 31 | 33 | 策略 A 打 `eviscerate`；策略 B 在 `secret.remains>=3` 时打 `eviscerate`，`<3s` 时保点数打 `backstab` |
| `UNCOV-04`：舞外满点、有诡谋承袭、距上次影分身 `≥12s` | 2 | 8 | 7 | 策略 A 直接打 `coup_de_grace`/`eviscerate`（消费掉诡谋承袭）；策略 B 按社区逻辑保诡谋承袭打 `backstab`（类似 `HYP-030`） |
| `GAP-D1`：舞内满点、无诡谋承袭、锋化 `4` 层（非舞初/非影分身后） | 1 | 1 | 2 | 策略 A/B 均打 `coup_de_grace` |
| `GAP-D2`：舞初 `<3s` 满点、无诡谋承袭、暗影技巧 `<5` 层 | 0 | 3 | 4 | 策略 B 穿插 `goremaws_bite`（`UNCOV-03`）或直接终结 |
| `GAP-D3b`：影分身后满点、无诡谋承袭、舞余量 `<2s` | 0 | 0 | 1 | 对照 B0 直接终结 |
| `GAP-O1`：暗影之刃内、舞外满点 | 0 | 0 | 3 | 对照 B0 由社区兜底处理（策略 A/B 由 `CD-020` 立即桥接二舞） |

### 4. 区分三类差异来源（翻译错误 vs 模拟器状态差异 vs 理论缺口）

| 类别 | 发现明细 | 性质与处理 |
| --- | --- | --- |
| **翻译错误（`translation_error`）** | **0 处** | 全部 4 套自定义策略在默认守卫下实现 `100.0%` 动作与 `rule_id` 一致 |
| **模拟器状态/可观测性差异（`simulator_state_diff`）** | 1. **开怪常规潜行映射**：`t=0.000s` 的 `buff.stealth.up` 按 `schema.md` 映射为 `vanish_active=true`（每场仅 1 次）。<br>2. **干净开怪的 `secret_since_last_ms`**：首次施放影分身前 SimC 返回 `+inf`（明确未在 12s 内施放），校验器以 `999_999ms` 对齐而非缺失态 `None`。<br>3. **SimC `buff_t::constant` JSON 快照缺陷（重要实测发现）**：SimC `player_collected_data.cpp:40` 过滤 `b->constant` 光环；`escalating_blade (441786)` 在 `t=0.000s` 首击获得后、首次消耗过期（`t≈14s`）前被 SimC 标为 `constant=true`，导致 `json2 action_sequence.buffs` 遗漏该光环（每场前 12–16 招），但 `log=1` 完整记录每一层叠层与消失。`verify_parity.py` 结合 `log=1` 严格因果还原层数并记录计数。 | 非策略或翻译错误，已全部在校验器中显式标注与记录 |
| **研究理论本身的明显缺口（`theory_gap`）** | 详见下文第五节（4 项闭环模拟暴露的理论缺口，如实记录，不篡改 Phase 4 冻结规则） | 交由 Phase 8 消融实验定量评估 |

---

## 四、SimC 86 行 APL Marker 归因上限实测核验与可靠追踪方案

### 1. 标准策略实测结果（零删减社区逻辑、零折叠）

经实查 SimC 源码（`ActionPriorityLists/default/rogue_subtlety.simc` 共 82 个文本行，含 29 行注释/空行，实际**可执行 `actions*` 语句为 53 行**）：
- 最小兜底策略：`research_minimal_fallback.simc` **35 行**、`research_empirical_only_minimal.simc` **28 行**（远低于 80 行目标，100% 独立 marker）。
- 社区兜底策略：**原封不动保留全部 53 行社区可执行语句（零删减）**，合并研究规则后 `research_community_fallback.simc` 共 **80 行**、`research_empirical_community_fallback.simc` 共 **73 行**，全部 `< 86`，实测折叠行数为 **0**！

### 2. 超 86 行压力测试与无折叠归因方案（96 行实测）

为防 Phase 8 叠加全部可选假设（`HYP-010/020/030/040`）或扩展探测变量后突破 86 行上限，我们在 `verify_parity.py` 中构造了 **96 行可执行 APL 压力测试**（`research_community_fallback` + 全部 4 条 `HYP-*` + 12 行非折叠变量），实测对比 `separate_stats_by_actions=1` 与 `separate_stats_by_actions=0`：

| 核验指标 | `separate_stats_by_actions=1` | `separate_stats_by_actions=0` | 结论 |
| --- | ---: | ---: | --- |
| 总可执行 APL 行数 | `96` | `96` | 超出 86 行上限 `+10` 行 |
| HTML `Action Priority List` 表实际折叠行数（`marker == '.'`） | `5`（全部位于 `z_comm_finish`、`z_comm_item`） | **`0`**（仅向实际执行的 49 行分配唯一 marker） | `build_action_markers()`（`report_html_player.cpp:5001`）按需分配可避免样本序列折叠 |
| 研究规则子列表（`p1_*`/`p2_*`）折叠行数 | **`0`** | **`0`** | 因 `sorted_action_priority_lists()` 按字母序排序（`player.cpp:532`），`p1_/p2_` 永排在 `z_comm_` 之前，研究规则永不折叠 |
| JSON `stats` 折叠至 `__ .` 的动作 | `["eviscerate__.", "potion__."]` | 无 `__` 拆分 | 证实 `sep1` JSON 伤害拆分在第 87 行起折叠 |
| HTML `Action Priority List` 逐行平均施放次数（`a->total_executions / iterations`） | **与 `sep0` 逐行 100% 相等** | **与 `sep1` 逐行 100% 相等** | **HTML APL 表的逐行计数直接读自每个 `action_t*`（`report_html_player.cpp:2548`），完全不受 86 行 marker 上限影响** |
| 模拟均值 DPS | `229,612.9164` | `229,612.9164` | **`dps_exact_bit_match = true`（逐位完全一致）** |

### 3. 可归因范围与明确限制声明

1. **施放次数归因（全量多迭代）**：**无行数上限限制**。通过解析 SimC HTML `Action Priority List` 表的 `(action_list, list_line_index, mean_executions)`，即使总行数超过 86，仍可对 100% 每一条研究规则与每一条社区兜底规则做零折叠归因（同时注意：`report_html_player.cpp:2544` 在 `j=81` 会输出未转义的 `<` 字符作为 marker，解析器须兼容非转义 `<`）。
2. **逐招样本序列归因（单迭代一致性校验）**：在单目标战斗中实际触发的不同 APL 行仅 ~25–50 行（远低于 86），开启 `separate_stats_by_actions=0` + `report_details=1` 可确保 100% 已执行动作拥有唯一无冲突 marker；且 `[action_list]` 列在任何模式下均不折叠。
3. **JSON 逐行伤害占比归因（`separate_stats_by_actions=1`）的边界限制**：若未来超大型组合 APL 超过 86 行，第 87 行起的 JSON `stats` 伤害占比会合并至 `<action>__.`。得益于本阶段将 `p1_/p2_` 置于字母序前列，**全部研究规则与爆发启动假设永远享有 100% 独立 JSON 伤害归因**；仅排在最末的社区兜底尾部行会在超 86 行时于 JSON 伤害维度发生折叠（而全部 5 套标准策略本身 ≤80 行，无任何折叠）。

---

## 五、闭环模拟暴露的研究理论缺口（交由 Phase 8 后续验证）

以下 4 项缺口均在严格保持 Phase 4 冻结规则 v1.0.0 零修改的前提下由闭环模拟真实暴露：

1. **缺口 1（最显著）：干净起手下 `GCD-060` 关闭引发的 `ancient_arts` 启动死锁（`CD-010` × `UNCOV-07` × `GCD-060`）**
   - 在大秘境黄金风蛇实战日志中，39/39 场带上一波活化守卫进 Boss 战，玩家进场时已预攒暗影技巧与诡谋承袭（`UNCOV-07`）。
   - 在 SimC 干净单目标 Patchwerk 起手（`t=0`, 0 连击点、0 暗影技巧）下，低点数时的常规背刺（`GCD-055`）会在 `1–4` 层时不断消耗暗影技巧补点，导致舞外暗影技巧难以攒至 `≥5` 层以触发 `ancient_arts`。
   - 策略 A 中，默认开启的低置信度规则 `GCD-060` 在 7 点满点 + 4 层锋化时继续打背刺，**无意间充当了触发首个 `ancient_arts` 的唯一入口**；一旦在 Phase 8 消融中关闭 `GCD-060`（`--gcd060 off`），最小兜底策略中 `ancient_arts` 几乎永不触发，导致要求 `art_active=true` 的 `CD-010` 全程无法开启（0 次暗影之刃！），并连带卡死要求 `!blades_ready` 的 `CD-030`/`CD-035`（10 次冒烟均值骤降至 `65.8k DPS`）！
2. **缺口 2：`CD-035` 低点独立小舞与 `CD-010` 暗影之刃的冷却/充能竞争**
   - `CD-030`/`CD-035` 仅判断 `!cooldown.shadow_blades.ready`，没有「暗影之刃即将转好时预留舞充能与影分身」的前瞻窗口。在策略 A 中，`CD-035` 频繁触发（5.33 次/场）抢走影分身与舞充能，使 240s 内的 `CD-010` 暗影之刃从 3.00 轮压降至仅 ~2.26 轮（而在策略 B 中因社区兜底在 `UNCOV-04` 保留诡谋承袭，反使 `CD-035` 降至 0 次、`CD-010` 回升至 ~2.93 轮）。
3. **缺口 3：`UNCOV-04` 与 `GAP-O3` 占未覆盖兜底的 ~95%**
   - 策略 A 的 35.20 招兜底与策略 B 的 42.36 招兜底高度集中在舞外满点区间（`GAP-O3` 占 ~75–90%，`UNCOV-04` 占 ~6–19%）。策略 B 相对策略 A 的主要差距来源是社区兜底在 `UNCOV-04` 自动执行了类似 `HYP-030` 的「影分身临近 `<3s` 时保诡谋承袭打背刺」，以及在舞内未覆盖态补入了 `goremaws_bite`（`UNCOV-03`，约 3.1 次/场）、药水与额外小舞。
4. **缺口 4：`GCD-060` 缺少 `shadow_techniques_stacks >= 5` 前置条件**
   - 在策略 A 中 `GCD-060` 平均每场触发 17.26 次：当暗影技巧 `<5` 层时，即使满点 4 层锋化打背刺也无法触发诡谋承袭，仍会连续空转背刺直到平砍叠满 5 层。该现象直接解释了 Phase 4 中 `GCD-060` 留出命中率偏低（64.9%）且个体差异大的现象，极适合作为 Phase 8 核心消融项。

---

## 六、Phase 8 消融开关冒烟核验汇总（15 项全通过）

在 `verify_parity.py` 中对全部 15 个 Phase 8 消融/替换开关执行了 10 次有效迭代冒烟测试（**仅核验开关有效性与零报错，不作为正式 DPS 结论**）：

| 开关测试项 | APL 行数 | 运行告警 | 目标规则计数变化核验 |
| --- | ---: | ---: | --- |
| `full_cp_prep_off` | 31 | 0 | `GCD-030=0.00`、`GCD-035=0.00`（成功关闭） |
| `full_cp_prep_after_secret_only` | 33 | 0 | `GCD-030=5.36`、`GCD-035=0.00`（仅保留影分身后分支） |
| `full_cp_prep_always_prep` | 33 | 0 | `GCD-030` 替换规则升至 `38.09`（全舞段满点补生成生效） |
| `secret_priority_below_coup` | 35 | 0 | `GCD-020` 升至 `GCD-010/015` 之前，`GCD-010` 降为 `5.00`、`GCD-015` 升至 `3.55` |
| `secret_priority_early_only` | 34 | 0 | `GCD-015=0.00`（仅保留早舞影分身） |
| `secret_priority_off` | 33 | 0 | `GCD-010/015=0.00`，无 `action.secret_technique.last_used` 报错 |
| `double_dance_off` | 34 | 0 | `CD-020=0.00`（关闭双舞桥接） |
| `double_dance_wait_full_cp` | 35 | 0 | `CD-020=2.18`（延迟至满点+诡谋或刃余量 `<=6s` 生效） |
| `gcd060_off` | 34 | 0 | `GCD-060=0.00`（同时暴露上述缺口 1：`CD-010` 启动死锁） |
| `launch_prepared_only` | 34 | 0 | `CD-035=0.00`、`CD-010` 升至 `7.65`（约 2.55 轮） |
| `launch_with_hyp040` | 36 | 0 | `HYP-040=0.18`（2 层充能防溢出假设激活） |
| `realtime_secret_proxy_ablation` | 35 | 0 | 退回日志间隔代理 `>=18s / >=25s`，`GCD-015` 降至 `0.55` |
| `realtime_gcd030_elapsed_proxy_ablation` | 35 | 0 | 退回 `buff.shadow_dance.elapsed<6.5`，`GCD-030=6.64` |
| `gcd030_candidate_shuriken_storm` | 33 | 0 | 候选集单目标替换为 `shuriken_storm`，零报错运行 |
| `guard_fallback_off` | 34 | 0 | 移除 `research_gcd_covered` 守卫，显式复现 2 次低能量自然降级 |
