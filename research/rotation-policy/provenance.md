# 规则来源、证据矩阵与未覆盖边界（Provenance）

本文档记录 `research/rotation-policy/policy.json`（版本 `1.0.0-rc1`，基线 `integrate/rotation-validation@dbb7823`）中全部 **27 条结构化规则**的唯一证据来源、验证指标、与第三轮 `wider_rule` 的演进差异，以及 **10 类显式故意留白场景**。

> **严格信息隔离声明**：本规则集完全源于 `research/rotation-discovery` 前三轮（59 场 +23/+24 诸王之眠黄金风蛇击杀、11,471 个核心输出动作）的独立日志研究，以及本机 `12.1.5.70961` 客户端 DB2 静态表核实（`mechanic-tables.json`、`SpellName fdid=1990283`、`SpellDescription fdid=1140089`）。未参考任何社区默认 APL（包括 SimC 默认敏锐 APL、Wowhead / Icy Veins / Method 优先级列表）或 Phase 6 调查结果。

---

## 一、规则分类统计

| 来源类别（`source_type`） | 中文标签 | 数量 | 分布（`scope` / `rule_kind`） | 默认启用 |
| --- | --- | ---: | --- | --- |
| `empirical_log` | 日志发现 | **19** | `core_gcd` 15 条 + `cooldown_launch` 4 条（均为 `decision`） | 全部启用（19/19） |
| `known_mechanic` | 已知职业机制 | **4** | `all` 1 条 `guard` + `core_gcd` 3 条 `constraint` | 全部启用（4/4） |
| `unverified_hypothesis` | 未验证假设 | **4** | `core_gcd` 3 条 + `cooldown_launch` 1 条（均为 `decision`） | **默认全部关闭**（需显式 `include_hypotheses=True`） |
| **合计** | — | **27** | `guard` 1 / `constraint` 3 / `decision` 23 | 默认启用 23 条 |

---

## 二、逐条规则证据矩阵

### A. 已知职业机制（`known_mechanic`，4 条）

| `rule_id` | 类型 / 优先级 | 规则内容 | 置信度 | 客户端 / DB2 证据与报告溯源 |
| --- | --- | --- | --- | --- |
| `MECH-010-BUILD-SCOPE-GUARD` | `guard` / 1000 | 构筑不匹配或 `cp_cap != 7` 时拒答 `out_of_scope_build` | high | `mechanic-tables.json`（build `12.1.5.70961`）：`112642` 深邃诡计（`193531`）+ `112610` 隐秘诡计（`394320`）构成 7 点上限；`125619` 舞影成双（`394930`）、`137062` 诡谋承袭三段（`1268939`）、`117712` 致命一击（`441423`）；59/59 样本同构筑 |
| `MECH-020-SHADOWSTRIKE-STEALTH-CONSTRAINT` | `constraint` / 990 | `shadowstrike`（`185438` 暗影打击）必须处于暗影之舞（`185422`）或消失（`11327`）状态 | high | 本机客户端 `12.1.5.70961` `fdid=1990283` 核实官方名与潜行前提 |
| `MECH-030-COUP-ESCALATING-CONSTRAINT` | `constraint` / 980 | `coup_de_grace`（`441776` 致命一击）必须满足 `escalating_blade_stacks == 4` | high | 客户端 `fdid=1990283` + 第一轮 `findings.md` 实证 `536/536` 次致命一击均有 4 层锋化之刃前序证据 |
| `MECH-040-FINISHER-CP-ENERGY-CONSTRAINT` | `constraint` / 970 | 终结技需 `cp >= 1`；能量快照低于名义成本（30/35/40/50）仅告警不静默否定 | high | `round3-findings.md`：能量快照低于名义成本探索 `47/9,274`、留出 `10/2,197`；`fdid=1140089 @14162192` 核实诡谋承袭回补机制（第二轮留出有诡谋承袭 `411/411` 回补、无诡谋承袭 `0/366`） |

### B. 日志发现 — 爆发启动与双舞衔接（`empirical_log` · `cooldown_launch`，4 条）

| `rule_id` | 优先级 | 决策输出 | 置信度 | 探索组（47 人） | 新留出（12 人） | 原始证据 / 案例引用 |
| --- | ---: | --- | --- | --- | --- | --- |
| `CD-010-MAJOR-BURST-SYNC-LAUNCH` | 100 | `launch_bundle`: 暗影之刃 + 乌拉特克贪婪之心 + 暗影之舞（±120ms） | high | 同步启动 `93/99` (93.9%)；满点+诡谋入场 `95/99` (96.0%)；第一轮刃+饰品 ±100ms `116/116` | 同步启动 `20/24` (83.3%)；满点+诡谋入场 `24/24` (100.0%)；前两招含影分身 `24/24` | `round3-scorecard.json`（`B.major.launch_tied`、`B.major-1.entry_cp7_art`）；`round3-cases.json#major-low-second`（`mFD8vgdPW2GJhBrC-17-2-3/page-01.json#/data/reportData/report/casts/data/125`） |
| `CD-020-MAJOR-SECOND-DANCE-BRIDGE` | 90 | `single_action`: `shadow_dance`（`185313` 暗影之舞） | high | 双舞覆盖 `90/99` (90.9%)；桥接 ≤1 核心招 `74/90` (82.2%)；中位空档 `1033.5ms` | 双舞覆盖 `24/24` (100.0%)；桥接 ≤1 核心招 `19/24` (79.2%)；中位空档 `1228.5ms` | `round3-scorecard.json`（`B.major.two`、`B.bridge.max_one_core`）；`mFD8vgdPW2GJhBrC-17-2-3/page-01.json#/data/reportData/report/casts/data/136` |
| `CD-030-SOLO-DANCE-SECRET-PREPARED` | 80 | `single_action`: `shadow_dance`（`185313` 暗影之舞） | high | 满点+诡谋入场 `281/357` (78.7%)；前两招含影分身 `335/357` (93.8%) | 满点+诡谋入场 `71/87` (81.6%)；前两招含影分身 `82/87` (94.3%) | `round3-scorecard.json`（`B.solo-secret.entry_cp7_art`、`B.solo-secret.secret_first2`）；`round3-cases.json#solo-prepared` |
| `CD-035-SOLO-DANCE-SECRET-LOW-CP-PREMED` | 75 | `single_action`: `shadow_dance`（`185313` 暗影之舞，≤2 点借预谋入场） | medium | 低点入场 `60/357` (16.8%) | 低点入场 `13/87` (14.9%) | `round3-scorecard.json`（`B.solo-secret.entry_low`）；`round3-cases.json#solo-low-points`（寥落晨星 `Lb2JMGxwz1WDTPht#fight=7`） |

### C. 日志发现 — 核心 GCD 技能选择（`empirical_log` · `core_gcd`，15 条）

| `rule_id` | 优先级 | 决策输出 | 置信度 | 探索组（47 人） | 新留出（12 人） | 原始证据 / 案例引用 |
| --- | ---: | --- | --- | --- | --- | --- |
| `GCD-010-EARLY-DANCE-SECRET` | 100 | `single_action`: `secret_technique`（`280719` 影分身） | high | `409/420` (97.4%)；4 层锋化竞争 `133/139` (95.7%) | **`107/107` (100.0%)**；4 层锋化竞争 **`31/31` (100.0%)** | `C.new.secret`、`C.secret.contest.artTrue.age18True`；`mFD8vgdPW2GJhBrC-17-2-3/page-01.json#/data/reportData/report/casts/data/70` |
| `GCD-015-ANY-DANCE-SECRET-READY` | 95 | `single_action`: `secret_technique`（`280719` 影分身，全舞期就绪 / ≥25s 代理） | high | `102/106` (96.2%)；次舞尾影分身 `19/19` | **`31/31` (100.0%)**；次舞尾影分身 `2/2` | `C.secret.nominal_25_at_full_art`、`B.second.secret_after_blades`；`mechanic-tables.json#charge_categories/280719` (25000ms)；芝士水果 `mgVQD1JLjprT9FCA-38-2-919/page-01.json#/data/reportData/report/casts/data/243` |
| `GCD-020-DANCE-COUP-WITH-ART` | 90 | `single_action`: `coup_de_grace`（`441776` 致命一击） | high | `469/479` (97.9%)；第二轮新留出 `72/73` (98.6%) | **`114/116` (98.3%)** | `C.new.coup`；`mFD8vgdPW2GJhBrC-17-2-3/page-01.json#/data/reportData/report/casts/data/99` |
| `GCD-030-DANCE-FULL-CP-PREP-AFTER-SECRET` | 85 | `candidate_set` (`builder`): `[shadowstrike, shuriken_storm]` | high | 补生成 `371/392` (94.6%)；后续终结回补 `358/370` (96.8%) | **补生成 `93/93` (100.0%)**；后续终结回补 `91/92` (98.9%)；剔除同毫秒变化 `91/91` | `A.after-secret.builder`、`A.after-secret.next_finisher_refills`；`mFD8vgdPW2GJhBrC-17-2-3/page-01.json#/data/reportData/report/casts/data/98` |
| `GCD-035-DANCE-FULL-CP-PREP-EARLY` | 82 | `candidate_set` (`builder`): `[shadowstrike, shuriken_storm]` | medium | `120/166` (72.3%) | **`30/36` (83.3%)**（阶段总规则 `358/408 = 87.7%`） | `A.early.builder`、`A.phase_rule`；`mFD8vgdPW2GJhBrC-17-2-3/page-01.json#/data/reportData/report/casts/data/140` |
| `GCD-040-DANCE-SINGLE-EVIS-WITH-ART` | 78 | `single_action`: `eviscerate`（`196819` 刺骨） | high | 合并 `dance-evis`: `1183/1327` (89.1%) | 合并 `dance-evis`: **`287/314` (91.4%)** | `C.new.dance-evis`；`mFD8vgdPW2GJhBrC-17-2-3/page-01.json#/data/reportData/report/casts/data/145` |
| `GCD-042-DANCE-SINGLE-EVIS-MID-LATE` | 76 | `single_action`: `eviscerate`（`196819` 刺骨，舞中后段无诡谋直接终结） | high | `dance-evis` `89.1%`；舞中终结 `745/901` (82.7%)；舞尾终结 `240/267` (89.9%) | `dance-evis` `91.4%`；舞中终结 `182/219` (83.1%)；舞尾终结 `53/60` (88.3%) | `C.new.dance-evis`、`A.middle.builder`、`A.late.builder`；`mFD8vgdPW2GJhBrC-17-2-3/page-01.json#/data/reportData/report/casts/data/80` |
| `GCD-045-DANCE-LATE-MULTI-FINISHER` | 74 | `candidate_set` (`finisher`): `[eviscerate, black_powder]` | medium | 舞尾多目标终结 `87/98` (88.8%) | 舞尾多目标终结 **`22/25` (88.0%)** | `A.late.target.multiple.builder`；不编造刺骨 vs 黑火药目标数阈值 |
| `GCD-050-STEALTH-SINGLE-SHADOWSTRIKE` | 70 | `single_action`: `shadowstrike`（`185438` 暗影打击） | high | `603/713` (84.6%) | **`147/159` (92.5%)** | `C.new.stealth-builder`；`mFD8vgdPW2GJhBrC-17-2-3/page-01.json#/data/reportData/report/casts/data/143` |
| `GCD-055-ORDINARY-SINGLE-BACKSTAB` | 66 | `single_action`: `backstab`（`53` 背刺） | high | `786/899` (87.4%) | **`157/172` (91.3%)** | `C.new.single-builder`；`mFD8vgdPW2GJhBrC-17-2-3/page-01.json#/data/reportData/report/casts/data/118` |
| `GCD-056-ORDINARY-MULTI-SHURIKEN-STORM` | 65 | `single_action`: `shuriken_storm`（`197835` 袖剑风暴） | medium | `409/546` (74.9%) | **`97/150` (64.7%)** | `C.new.cleave-builder`；`mFD8vgdPW2GJhBrC-17-2-3/page-01.json#/data/reportData/report/casts/data/85` |
| `GCD-060-ORDINARY-FULL-CP-PRIME-EDGE4` | 55 | `single_action`: `backstab`（`53` 背刺，普通阶段 4 层锋化准备） | low | `141/184` (76.6%) | **`24/37` (64.9%)** | `C.new.ordinary-prime`；`round3-findings.md` 明确提示个体差异大；`mFD8vgdPW2GJhBrC-17-2-3/page-01.json#/data/reportData/report/casts/data/148` |
| `GCD-062-ORDINARY-FULL-CP-CHAIN-EVIS` | 54 | `single_action`: `eviscerate`（`196819` 刺骨，普通阶段连终结） | medium | 合并 `ordinary-spend`: `456/538` (84.8%) | 合并 `ordinary-spend`: **`98/126` (77.8%)** | `C.new.ordinary-spend`；`mFD8vgdPW2GJhBrC-17-2-3/page-01.json#/data/reportData/report/casts/data/117` |
| `GCD-064-ORDINARY-FULL-CP-COUP-RECENT-SECRET` | 53 | `single_action`: `coup_de_grace`（`441776` 致命一击） | medium | 合并 `ordinary-spend`: `456/538` (84.8%) | 合并 `ordinary-spend`: **`98/126` (77.8%)** | `C.new.ordinary-spend`（近期已用影分身 `<12s` / 剩余 CD `≥13s`） |
| `GCD-065-ORDINARY-FULL-CP-EVIS-RECENT-SECRET` | 52 | `single_action`: `eviscerate`（`196819` 刺骨） | medium | 合并 `ordinary-spend`: `456/538` (84.8%) | 合并 `ordinary-spend`: **`98/126` (77.8%)** | `C.new.ordinary-spend`（近期已用影分身 `<12s` / 剩余 CD `≥13s`） |

### D. 未验证假设（`unverified_hypothesis`，4 条，默认关闭）

以下 4 条规则均源自前三轮研究明确提出但尚未完成因果/模拟验证的现象，全部标记 `enabled_by_default: false`，仅当调用方显式开启 `include_hypotheses=True`（如 Phase 8 消融实验）时参与评估：

| `rule_id` | `scope` / 优先级 | 假设内容 | 现有观察线索 | 为何仍属未验证假设 |
| --- | --- | --- | --- | --- |
| `HYP-010-AFTER-SECRET-EDGE4-FLEX-BUILDER` | `core_gcd` / 86 | 影分身后 4 层锋化补生成时，将飞镖投掷（`114014`）与毒刃（`5938`）纳入候选集 | 留出 4 层锋化选飞镖/毒刃 `10/28` (35.7%)，探索 `63/120` (52.5%)；未满 4 层仅 `1/65` | 日志无法区分 DPS 收益、站位距离或毒药续杯动机（`round3-findings.md` §A） |
| `HYP-020-DANCE-SINGLE-SILENT-STORM-CANDIDATE` | `core_gcd` / 71 | 舞内单目标低点且静默风暴（`385727`）在场时，将袖剑风暴列为次级候选 | 发现 `72/193` (37.3%)、前向 `23/59` (39.0%) vs 移除后 `4/155`、`2/68` | 暗影打击仍占多数，单目标打袖剑风暴的净伤害收益未证实（`findings.md`） |
| `HYP-030-ORDINARY-HOLD-ART-BEFORE-DANCE` | `core_gcd` / 56 | 普通阶段满点带诡谋承袭且下一舞临近（`next_dance_imminent=true`）时，用背刺/赤喉之咬填充以保诡谋承袭 | 第三轮事后分层：3s 内开舞 `30/34` (88.2%) 选生成，未开舞仅 `32/104` (30.8%) | 事后开舞时间不能作为日志先验；保诡谋承袭相对直接终结的 DPS 收益待 Phase 8 模拟 |
| `HYP-040-SOLO-DANCE-NO-SECRET-CHARGE-CAP` | `cooldown_launch` / 60 | 暗影之舞充能满 2 层且暗影之刃/影分身未就绪时，开启无影分身独立舞防止充能溢出 | 日志见探索 `11/368`、留出 `2/89` 无影分身独立舞（`12/13` 近期打过影分身） | WCL 看不到实时充能层数，无法从日志定刚性启动阈值（`round3-findings.md` §B） |

---

## 三、与第三轮 `round3_score.py`（`wider_rule`）的演进与口径差异

| 维度 | 第三轮 `wider_rule`（`round3_score.py`） | 第四轮结构化策略（`policy.json` v1.0.0-rc1） | 变更原因与收益 |
| --- | --- | --- | --- |
| **动作空间与作用域** | 仅覆盖 `core_gcd` 单招硬预测（9 个分支），不包含爆发启动 | 拆分 `core_gcd`（15 实证 + 3 假设）与 `cooldown_launch`（4 实证 + 1 假设），覆盖大爆发双舞、桥接与独立小舞 | 直接对接 Phase 5 时间推进验证与 Phase 7 SimC 爆发排轴 |
| **满点补生成纳入决策** | `wider_rule` **未包含** Part A 满点补生成（影分身后 / 早舞 `art=0` 全部返回 `None`） | 新增 `GCD-030`（影分身后 `93/93`）与 `GCD-035`（其他舞初 `30/36`），以及舞尾多目标 `GCD-045`（`22/25`），以 `candidate_set` + `action_family` 表达 | 将第三轮最强发现可执行化，同时诚实保留动作族候选而非编造单招 |
| **全舞期影分身就绪** | 仅在早舞 `≤2.7s` 且 `secret_age ≥ 18s` 触发 `secret` | 保留 `GCD-010`（早舞 `≥18s`），并新增 `GCD-015`（全舞期 `secret_ready=true` 或代理 `≥25s`，留出 `31/31`），覆盖第二舞尾部影分身 | 与客户端 25s 基础充能一致，打通实时模式与日志代理模式 |
| **`secret_age=None` 缺失处理** | `(row["secret_age"] or 0) >= 16000` 将缺失静默当作 `0`（视为冷却中），可能放行 `coup` / `dance-evis` | 三值逻辑严格处理：`secret_ready` 与 `secret_since_last_ms` 同为 `None` 时返回 `unresolved (missing_required_state)`，禁止静默降级 | 消除开场首舞或日志截断窗口下的静默误判风险 |
| **实时状态 vs 日志代理** | 仅写死 WCL 代理字段（`dance_age`、`secret_age`、`target_context`） | 通过 `prefer_exact` 统一表达实时字段与日志代理，支持 `auto` / `realtime` / `log_proxy` 三模式并显式回传 `used_proxies` | Phase 5 防泄漏回放与 Phase 7 SimC 精确转换共用同一权威规则基线 |
| **剩余舞时间前置条件** | 仅看 `dance_age` | 落实 commit `dbb7823` 玩家攻略收紧要求：补生成显式检查 `dance_remaining_ms ≥ 2000`（代理 `dance_elapsed_ms < 6500` / `< 3000`） | 防止舞尾无时间打后续终结时机械补生成 |
| **构筑与机制校验** | `wider_rule` 不检查构筑或技能硬前置 | 内置 `MECH-010` 构筑守卫、`MECH-020/030/040` 机械约束及低能量快照非阻塞告警 | 防止跨构筑误用和非法动作输出 |

### 第三轮已知留出集口径核对（2,197 动作，非 Phase 5 新留出）

以 `mode="log_proxy"` 对第三轮既有的 12 人留出状态（2,197 个核心输出动作）做离线口径一致性核对（不含任何 Phase 5 新样本）：

| 指标 | 第三轮 `wider_rule` | 第四轮 `policy.json` (`1.0.0-rc1`) | 说明 |
| --- | ---: | ---: | --- |
| 共同覆盖节点完全一致 | — | **`1,181 / 1,181` (100.0%)** | 零回归，保留全部 `wider_rule` 实证分支 |
| 单动作（`single_action`）覆盖与命中 | `1,031 / 1,181` (87.3%) | **`1,032 / 1,182` (87.3%)** | 新增 `GCD-015` 晚舞影分身 `1/1` 命中 |
| 候选集（`candidate_set`）新增覆盖与动作族命中 | 未覆盖（0） | **`144 / 154` (93.5%)** | `GCD-030` `93/93` + `GCD-035` `30/36` + `GCD-045` `21/25` |
| 总覆盖率（`status == "decided"`） | `1,181 / 2,197` (53.8%) | **`1,336 / 2,197` (60.8%)** | 综合命中率 `1,176 / 1,336` (**88.0%**) |
| 缺失核心状态拒答（`unresolved`） | 返回 `None` | **`37`** (`missing_core_state`) | 与第三轮 `cp_unknown = 37` 完全一致 |
| 显式未覆盖放弃（`abstain`） | 返回 `None` | **`824`** (`uncovered_state`) | 全部对应下方 `UNCOV-01`–`UNCOV-10` 边界 |

---

## 四、故意留白与显式未覆盖场景清单（`uncovered_scenarios`）

以下 10 类场景因现有 59 场日志证据不足或被反例推翻，**刻意保留为空白**（引擎返回 `abstain (uncovered_state)` 或不推荐对应动作），绝不参考社区 APL 补齐：

1. **`UNCOV-01` 多目标终结技精确阈值（刺骨 vs 黑火药）**：多目标下刺骨仍占多数；日志缺乏完整目标存活/碰撞体/团队压单信息，无法定目标数阈值。
2. **`UNCOV-02` 舞内多目标低点生成技（暗影打击 vs 袖剑风暴）**：优先目标与顺劈竞争，未建立稳定规则。
3. **`UNCOV-03` 赤喉之咬（`426591`）精确插入优先级**：已知 45s 基础冷却与 46.3s 中位间隔，但相对背刺/暗影打击的优先级未冻结验证。
4. **`UNCOV-04` 普通阶段满点带诡谋承袭且距影分身 ≥12s**：无实时 CD 时无法判断下一舞是否临近（实时模式下仅作为默认关闭的 `HYP-030`）。
5. **`UNCOV-05` 早舞影分身 16–18s 急速灰色冷却区间**：无实时 `secret_ready` 时处于高急速可用/未就绪混杂带，不强行猜测。
6. **`UNCOV-06` 消失（`1856`）主动输出施放时机**：前三轮未对其主动开启时机建模，仅识别其生效后的潜行上下文。
7. **`UNCOV-07` 固定开场秒表与上一波残怪交技能**：已被 33/39 战前已交暗影之刃、39/39 带守卫进 Boss 的实证推翻。
8. **`UNCOV-08` 空 GCD 蓄能 / 等待回能阈值**：日志无连续能量轨迹与失败按键流，无法区分刻意蓄能与机制/走位中断。
9. **`UNCOV-09` 超荷充能（`470347`）与强制增压（`470668`）交互**：第二轮 7 个候选光环 ID 在按键前均未观测到，无法纳入日志规则。
10. **`UNCOV-10` 第一舞未结束直接刷新续开第二舞**：仅观测到探索 5 次、留出 2 次，样本过少不足以建立决策条件。
