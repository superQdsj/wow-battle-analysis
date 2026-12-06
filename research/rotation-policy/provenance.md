# 规则来源、证据矩阵与历史一致性核对（Provenance）

本文档记录 `research/rotation-policy/policy.json`（版本 `1.0.0`，由 `1.0.0-rc2@730e853` 经 Gate 1 正式冻结，研究基线 `integrate/rotation-validation@dbb7823`）中全部 **27 条结构化规则**、**3 组已验证爆发结构观察（`observed_burst_structures`）** 与 **11 类显式故意留白场景（`uncovered_scenarios`）** 的证据来源，并按严格分离粒度给出 59 场历史数据的一致性核对结果。

> **严格信息隔离声明**：本规则集完全源于 `research/rotation-discovery` 前三轮（59 场 +23/+24 诸王之眠黄金风蛇击杀、11,471 个核心输出动作）的独立日志研究，以及本机 `12.1.5.70961` 客户端 DB2 静态表核实（`mechanic-tables.json`、`SpellName fdid=1990283`、`SpellDescription fdid=1140089`）。未参考任何社区默认 APL（包括 SimC 默认敏锐 APL、Wowhead / Icy Veins / Method 优先级列表）或 Phase 6 调查结果。

---

## 一、规则分类统计（修正前后对照）

| 来源类别（`source_type`） | 中文标签 | 修正前 (`rc1` / `d68c6c6`) | 修正后 (`rc2`) | 变化说明 |
| --- | --- | ---: | ---: | --- |
| `empirical_log` | 日志发现（已验证决策基线） | 19 | **15** | 全部为 `core_gcd` 决策规则（均有完整日志决策分母支持）；默认 15/15 启用（其中低置信度 `GCD-060` 支持 `disable_rules` 独立开关） |
| `known_mechanic` | 已知职业机制 | 4 | **4** | `all` 1 条构筑守卫（`guard`）+ `core_gcd` 3 条硬约束（`constraint`）；默认 4/4 启用 |
| `unverified_hypothesis` | 未验证假设（默认全部关闭） | 4 | **8** | 原 `CD-010/020/030/035` 移入 `unverified_hypothesis`（`hypothesis_kind=derived_launch_policy`），与原 `HYP-010/020/030/040` 一并默认关闭，供 Phase 7/8 显式启用检验 |
| **规则合计** | — | 27（默认启用 23） | **27（默认启用 19）** | 另单独沉淀 `observed_burst_structures` 3 组已验证爆发结构观察，`uncovered_scenarios` 增至 11 类 |

---

## 二、爆发结构观察 vs 主动启动决策假设（三层严格区分）

此前 `rc1` 将 `CD-010/020/030/035` 标为高/中置信度实证决策规则，混淆了两个不等价的条件概率：

- **日志已证明的**：$P(\text{入场状态与窗口结构} \mid \text{玩家实际开启爆发})$（例如开启大爆发时 `24/24` 满点带诡谋承袭、`24/24` 完整刃覆双舞）。
- **主动启动规则需要的**：$P(\text{应立即开启爆发} \mid \text{当前冷却/资源条件满足})$。因 WCL 日志无法观测全战斗中所有冷却/充能就绪但玩家选择延后开启的时刻，缺乏完整决策机会分母（即便是 `CD-020` 双舞桥接，留出组也有 `14/24` 先插 ≥1 招核心动作而非首舞结束即刻开舞）。

因此，`rc2` 显式拆分为三层：

### 第 1 层：已通过日志验证的爆发结构及入场状态（`observed_burst_structures`，高置信度实证观察，非主动启动触发器）

| `structure_id` | 已验证结构结论（$P(\text{结构} \mid \text{已开启})$） | 探索组（47 人） | 第三轮留出（12 人） | 证据溯源 |
| --- | --- | --- | --- | --- |
| `OBS-BURST-01-MAJOR-SYNC-AND-ENTRY` | 暗影之刃 + 乌拉特克贪婪之心 ±100ms 同用（第一轮 `116/116`）；三技能 ±120ms 协同；首舞满点+诡谋入场；前两招含影分身；前三招 `F→B→F`；入场能量不要求满能（最低 20 / 36） | 协同 `93/99`；满点诡谋 `95/99`；前两招影分身 `98/99`；`F→B→F` `90/99` | 协同 `20/24`；满点诡谋 `24/24`；前两招影分身 `24/24`；`F→B→F` `24/24` | `findings.md`、`round3-findings.md#B`、`round3-cases.json#major-low-second` |
| `OBS-BURST-02-MAJOR-DOUBLE-DANCE-BRIDGE` | 完整暗影之刃覆盖两次舞；双舞间最多 1 核心招占多数（中位空档 `1033.5ms` / `1228.5ms`）；次舞按入场资源展开（低点或满点）且尾部常超出暗影之刃 | 双舞 `90/99`；桥接 ≤1 招 `74/90`；尾超刃 `73/90` | 双舞 `24/24`；桥接 ≤1 招 `19/24`（0 招 10 次、1 招 9 次、>1 招 5 次）；尾超刃 `20/24` | `round3-findings.md#B`、`round3-scorecard.json` |
| `OBS-BURST-03-SOLO-DANCE-ENTRY-BRANCHES` | 独立小舞绝大多数带影分身且前两招施放；入场以满点+诡谋为主，并存在 ≤2 点借预谋入场次分支及少量无影分身独立舞 | 带影分身 `357/368`；满点诡谋 `281/357`；低点 `60/357`；无影分身 `11/368` | 带影分身 `87/89`；满点诡谋 `71/87`；低点 `13/87`；无影分身 `2/89` | `round3-findings.md#B`、`round3-cases.json#solo-*` |

### 第 2 层：根据观察结果推导出的主动启动决策假设（`source_type = unverified_hypothesis`，`hypothesis_kind = derived_launch_policy`，默认关闭）

| `rule_id` | 推导来源 | 执行输出（显式启用时） | 为何不纳入默认实证基线 |
| --- | --- | --- | --- |
| `CD-010-MAJOR-BURST-SYNC-LAUNCH` | `OBS-BURST-01` | `launch_bundle`: 暗影之刃 + 乌拉特克贪婪之心 + 暗影之舞（±120ms） | 缺乏所有条件同时就绪时的完整决策机会分母（无法排除路线/小怪延后开启） |
| `CD-020-MAJOR-SECOND-DANCE-BRIDGE` | `OBS-BURST-02` | `single_action`: `shadow_dance` | 留出组仅 `10/24` 零核心招立即续开，`14/24` 先插 ≥1 招核心动作，立即开启时机未验证 |
| `CD-030-SOLO-DANCE-SECRET-PREPARED` | `OBS-BURST-03` | `single_action`: `shadow_dance` | WCL 看不到实时舞充能与影分身就绪分母，不能由入场占比推导出「满足即立刻开舞」 |
| `CD-035-SOLO-DANCE-SECRET-LOW-CP-PREMED` | `OBS-BURST-03` | `single_action`: `shadow_dance`（≤2 点入场） | 同上，且日志未证明低点立即开舞相对先攒满点再开的 DPS 优劣 |

### 第 3 层：尚未验证的启动时机与变体假设（`source_type = unverified_hypothesis`，默认关闭）

| `rule_id` | `scope` / 优先级 | `hypothesis_kind` | 观察线索与未验证原因 |
| --- | --- | --- | --- |
| `HYP-040-SOLO-DANCE-NO-SECRET-CHARGE-CAP` | `cooldown_launch` / 60 | `unverified_timing_hypothesis` | 探索 `11/368`、留出 `2/89` 无影分身独立舞（`12/13` 近期用过影分身），日志无充能观测，无法定刚性触发阈值 |
| `HYP-010-AFTER-SECRET-EDGE4-FLEX-BUILDER` | `core_gcd` / 86 | `unverified_variant_hypothesis` | 4 层锋化影分身后选飞镖投掷/毒刃：探索 `63/120` (52.5%)、留出 `10/28` (35.7%) vs 未满 4 层 `1/65`；DPS 收益与站位/毒药动机未证实 |
| `HYP-020-DANCE-SINGLE-SILENT-STORM-CANDIDATE` | `core_gcd` / 71 | `unverified_variant_hypothesis` | 舞内单目标静默风暴在场选袖剑风暴：发现 `72/193`、前向 `23/59` vs 移除后 `4/155`、`2/68`；暗影打击仍占多数，净收益未证实 |
| `HYP-030-ORDINARY-HOLD-ART-BEFORE-DANCE` | `core_gcd` / 56 | `unverified_timing_hypothesis` | 事后分层 3s 内开舞 `30/34` (88.2%) 选生成保诡谋承袭（未开舞 `32/104`）；事后变量不能作日志先验，DPS 收益待模拟 |

---

## 三、默认启用基线逐条证据矩阵（19 条：4 `known_mechanic` + 15 `empirical_log`）

### A. 已知职业机制（`known_mechanic`，4 条）

| `rule_id` | 类型 / 优先级 | 规则内容 | 置信度 | 客户端 / DB2 证据与报告溯源 |
| --- | --- | --- | --- | --- |
| `MECH-010-BUILD-SCOPE-GUARD` | `guard` / 1000 | 构筑不匹配或 `cp_cap != 7` 时拒答 `out_of_scope_build` | high | `mechanic-tables.json`（build `12.1.5.70961`）：`112642` 深邃诡计（`193531`）+ `112610` 隐秘诡计（`394320`）-> 7 点；`125619` 舞影成双（`394930`）、`137062` 诡谋承袭（`1268939`）、`117712` 致命一击（`441423`）；59/59 样本同构筑 |
| `MECH-020-SHADOWSTRIKE-STEALTH-CONSTRAINT` | `constraint` / 990 | `shadowstrike`（`185438` 暗影打击）需暗影之舞（`185422`）或消失（`11327`） | high | 本机客户端 `12.1.5.70961` `fdid=1990283` 核实官方名与潜行前提 |
| `MECH-030-COUP-ESCALATING-CONSTRAINT` | `constraint` / 980 | `coup_de_grace`（`441776` 致命一击）需 `escalating_blade_stacks == 4` | high | 客户端 `fdid=1990283` + 第一轮 `findings.md` `536/536` 实证前序 4 层锋化 |
| `MECH-040-FINISHER-CP-ENERGY-CONSTRAINT` | `constraint` / 970 | 终结技需 `cp >= 1`；快照能量低于名义成本（30/35/40/50）仅告警不静默否定 | high | `round3-findings.md`（探索 `47/9,274`、留出 `10/2,197`）；`fdid=1140089 @14162192` 核实诡谋承袭回补机制（第二轮留出 `411/411` vs `0/366`） |

### B. 日志发现 — 核心 GCD 技能选择（`empirical_log` · `core_gcd`，15 条）

| `rule_id` | 优先级 | 决策输出 | 置信度 | 探索组（47 人） | 第三轮留出（12 人） | 实时 vs 代理语义关系 |
| --- | ---: | --- | --- | --- | --- | --- |
| `GCD-010-EARLY-DANCE-SECRET` | 100 | `single_action`: `secret_technique`（`280719`） | high | `409/420` (97.4%)；4 层竞争 `133/139` | **`107/107` (100.0%)**；4 层竞争 `31/31` | `dance_elapsed_ms<=2700` 双模式共用；`secret_ready` 为 `semantic_refinement` |
| `GCD-015-ANY-DANCE-SECRET-READY` | 95 | `single_action`: `secret_technique`（`280719`） | high | `102/106` (96.2%)；次舞尾 `19/19` | **`31/31` (100.0%)**；次舞尾 `2/2` | `secret_ready` 替代 25s 代理为 `semantic_refinement` |
| `GCD-020-DANCE-COUP-WITH-ART` | 90 | `single_action`: `coup_de_grace`（`441776`） | high | `469/479` (97.9%)；第二轮留出 `72/73` | **`114/116` (98.3%)** | `secret_ready=false` 替代 16s/25s 代理为 `semantic_refinement` |
| `GCD-030-DANCE-FULL-CP-PREP-AFTER-SECRET` | 85 | `candidate_set` (`builder`): `[shadowstrike, shuriken_storm]` | high | 动作族 `371/392` (94.6%)；后续回补 `358/370` | **动作族 `93/93` (100.0%)**；后续回补 `91/92` | `dance_remaining_ms>=2000` 替代 `<6500` 为 `semantic_refinement_hypothesis`；候选选择留待 Phase 7 |
| `GCD-035-DANCE-FULL-CP-PREP-EARLY` | 82 | `candidate_set` (`builder`): `[shadowstrike, shuriken_storm]` | medium | 动作族 `120/166` (72.3%) | **动作族 `30/36` (83.3%)** | `dance_elapsed_ms<3000` 双模式共用（无剩余时长换算）；候选选择留待 Phase 7 |
| `GCD-040-DANCE-SINGLE-EVIS-WITH-ART` | 78 | `single_action`: `eviscerate`（`196819`） | high | 合并 `dance-evis` `1183/1327` (89.1%) | 合并 `dance-evis` **`287/314` (91.4%)**（本支 `144/146`） | 目标 `observability_upgrade`；`secret_ready=false` 为 `semantic_refinement` |
| `GCD-042-DANCE-SINGLE-EVIS-MID-LATE` | 76 | `single_action`: `eviscerate`（`196819`） | high | 舞中终结 `745/901`；舞尾终结 `240/267` | 舞中 `182/219`；舞尾 `53/60`（本支 `143/168`） | `dance_elapsed_ms>=3000` 双模式共用；目标 `observability_upgrade` |
| `GCD-045-DANCE-LATE-MULTI-FINISHER` | 74 | `candidate_set` (`finisher`): `[eviscerate, black_powder]` | medium | 舞尾多目标终结 `87/98` (88.8%) | 舞尾多目标终结 **`22/25` (88.0%)**（非紧接影分身 `21/25`） | `dance_elapsed_ms>=6500` 双模式共用；目标 `observability_upgrade` |
| `GCD-050-STEALTH-SINGLE-SHADOWSTRIKE` | 70 | `single_action`: `shadowstrike`（`185438`） | high | `603/713` (84.6%) | **`147/159` (92.5%)** | 目标 `observability_upgrade` |
| `GCD-055-ORDINARY-SINGLE-BACKSTAB` | 66 | `single_action`: `backstab`（`53`） | high | `786/899` (87.4%) | **`157/172` (91.3%)** | 目标 `observability_upgrade` |
| `GCD-056-ORDINARY-MULTI-SHURIKEN-STORM` | 65 | `single_action`: `shuriken_storm`（`197835`） | medium | `409/546` (74.9%) | **`97/150` (64.7%)** | 目标 `observability_upgrade` |
| `GCD-060-ORDINARY-FULL-CP-PRIME-EDGE4` | 55 | `single_action`: `backstab`（`53`，`ablation_toggle=true`） | low | `141/184` (76.6%) | **`24/37` (64.9%)** | 支持 `disable_rules` 独立开关供 Phase 8 消融；目标 `observability_upgrade` |
| `GCD-062-ORDINARY-FULL-CP-CHAIN-EVIS` | 54 | `single_action`: `eviscerate`（`196819`） | medium | 合并 `ordinary-spend` `456/538` (84.8%) | 合并 `ordinary-spend` `98/126` (77.8%)（本支 `58/85`） | 目标 `observability_upgrade` |
| `GCD-064-ORDINARY-FULL-CP-COUP-RECENT-SECRET` | 53 | `single_action`: `coup_de_grace`（`441776`） | medium | 合并 `ordinary-spend` `456/538` (84.8%) | 合并 `ordinary-spend` `98/126` (77.8%)（本支 `8/8`） | `secret_since_last_ms<12000` 双模式共用（不做剩余冷却换算）；目标 `observability_upgrade` |
| `GCD-065-ORDINARY-FULL-CP-EVIS-RECENT-SECRET` | 52 | `single_action`: `eviscerate`（`196819`） | medium | 合并 `ordinary-spend` `456/538` (84.8%) | 合并 `ordinary-spend` `98/126` (77.8%)（本支 `32/33`） | `secret_since_last_ms<12000` 双模式共用；目标 `observability_upgrade` |

---

## 四、已有 59 场历史数据一致性核对（严格分离粒度，非 Phase 5 新独立留出验证）

> **口径声明**：下表是在前三轮**既有 59 场历史数据**（47 场探索 9,274 动作 + 12 场第三轮留出 2,197 动作，合计 11,471 动作）上以 `mode="log_proxy"` 执行的**历史数据一致性核对**，仅用于确认规则结构化编码与第三轮基线口径一致，**不代表新样本的独立留出验证结果**（新留出验证留待 Phase 5B）。不同粒度（精确单技能、候选集合、动作类别）严格分列，绝不合并为单一综合命中率与第三轮 87.3% 精确命中率直接比较。

### 1. 默认启用基线（`include_hypotheses=False`，`GCD-060` 启用）

| 分层指标（严格分离粒度） | 历史探索组（47 场 · N=9,274） | 历史第三轮留出（12 场 · N=2,197） | 59 场历史合并（N=11,471） |
| --- | ---: | ---: | ---: |
| **参照：第三轮 `wider_rule`（精确单技能）** | 覆盖 `5,106/9,274` (55.1%) · 命中 `4,456/5,106` (**87.3%**) | 覆盖 `1,181/2,197` (53.8%) · 命中 `1,031/1,181` (**87.3%**) | 覆盖 `6,287/11,471` (54.8%) · 命中 `5,487/6,287` (**87.3%**) |
| **与 `wider_rule` 共同节点一致数** | `5,105/5,106`（1 处由 `GCD-015` 接管晚舞影分身） | **`1,181/1,181` (100.0%)** | `6,286/6,287` (99.98%) |
| **精确技能预测（`single_action`）覆盖率 / 精确命中率** | `5,106/9,274` (**55.1%**) / `4,455/5,106` (**87.3%**) | `1,182/2,197` (**53.8%**) / `1,032/1,182` (**87.3%**) | `6,288/11,471` (**54.8%**) / `5,487/6,288` (**87.3%**) |
| **候选技能集合（`candidate_set`）覆盖率 / 集合命中率** | `645/9,274` (**7.0%**) / `506/645` (**78.4%**) | `154/2,197` (**7.0%**) / `131/154` (**85.1%**) | `799/11,471` (**7.0%**) / `637/799` (**79.7%**) |
| **候选集合子集动作类别（`builder`/`finisher`）命中率** | `573/645` (**88.8%**) | `144/154` (**93.5%**) | `717/799` (**89.7%**) |
| **全决策集动作类别（`action_family`）覆盖率 / 命中率** | `5,751/9,274` (**62.0%**) / `5,335/5,751` (**92.8%**) | `1,336/2,197` (**60.8%**) / `1,243/1,336` (**93.0%**) | `7,087/11,471` (**61.8%**) / `6,578/7,087` (**92.8%**) |
| **状态不足拒答比例（`unresolved`）** | `85/9,274` (**0.9%**；`core=65, req=20`) | `37/2,197` (**1.7%**；`core=37, req=0`) | `122/11,471` (**1.1%**；`core=102, req=20`) |
| **理论显式未覆盖比例（`abstain / uncovered_state`）** | `3,438/9,274` (**37.1%**) | `824/2,197` (**37.5%**) | `4,262/11,471` (**37.2%**) |

> 说明：`candidate_set` 集合精确命中率（`78.4%` / `85.1%`）低于其动作类别命中率（`88.8%` / `93.5%`），主要因为默认 `GCD-030` 候选集仅含 `[shadowstrike, shuriken_storm]`，刻意未纳入默认关闭的 4 层锋化飞镖投掷/毒刃变体（`HYP-010`）。

### 2. 独立关闭 `GCD-060` 对照（`disable_rules=["GCD-060-ORDINARY-FULL-CP-PRIME-EDGE4"]`）

| 指标 | 历史第三轮留出（N=2,197） | 59 场历史合并（N=11,471） | 相对默认变化 |
| --- | ---: | ---: | --- |
| 精确技能预测（`single_action`）覆盖率 / 精确命中率 | `1,145/2,197` (**52.1%**) / `1,008/1,145` (**88.0%**) | `6,067/11,471` (**52.9%**) / `5,322/6,067` (**87.7%**) | 精确命中率 `+0.7pp`（留出）/ `+0.4pp`（合并）；精确覆盖 `-1.7pp` / `-1.9pp` |
| 候选技能集合（`candidate_set`）覆盖率 / 集合命中率 | `154/2,197` (7.0%) / `131/154` (85.1%) | `799/11,471` (7.0%) / `637/799` (79.7%) | 无变化 |
| 显式未覆盖比例（`abstain`） | `861/2,197` (**39.2%**) | `4,483/11,471` (**39.1%**) | 仅释放原 `GCD-060` 覆盖节点（37 / 221） |

---

## 五、故意留白与显式未覆盖场景清单（`uncovered_scenarios`，11 类）

1. **`UNCOV-01` 多目标终结技精确阈值（刺骨 vs 黑火药）**：多目标下刺骨仍占多数；日志缺乏完整目标血量/碰撞体/团队压单优先级。
2. **`UNCOV-02` 舞内多目标低点生成技（暗影打击 vs 袖剑风暴）**：优先目标与顺劈竞争，未建立稳定规则。
3. **`UNCOV-03` 赤喉之咬（`426591`）精确插入优先级**：已知 45s 基础冷却与 46.3s 中位间隔，但优先级未冻结验证。
4. **`UNCOV-04` 普通阶段满点带诡谋承袭且距影分身 ≥12s**：无实时 CD 时无法判断下一舞是否临近（实时仅作默认关闭的 `HYP-030`）。
5. **`UNCOV-05` 早舞影分身 16–18s 急速灰色冷却区间**：日志代理不强行猜测（实时模式下以 `secret_ready` 语义改进解歧）。
6. **`UNCOV-06` 消失（`1856`）主动输出施放时机**：前三轮未对其主动开启时机建模。
7. **`UNCOV-07` 固定开场秒表与上一波残怪交技能**：已被 33/39 战前已交暗影之刃、39/39 带守卫进 Boss 的实证推翻。
8. **`UNCOV-08` 空 GCD 蓄能 / 等待回能阈值**：日志无连续能量轨迹与按键队列。
9. **`UNCOV-09` 超荷充能（`470347`）与强制增压（`470668`）交互**：7 个候选光环在按键前均未观测到。
10. **`UNCOV-10` 第一舞未结束直接刷新续开第二舞**：仅见探索 5 次、留出 2 次，样本不足。
11. **`UNCOV-11` 默认实证基线下的主动爆发开启时机分母**：日志证实了已开启爆发的结构与入场状态（`OBS-BURST-01~03`），但缺乏所有冷却就绪时刻的完整决策机会分母，故 `CD-010/020/030/035` 与 `HYP-040` 全部默认关闭，留待 Phase 7/8 显式启用检验。
