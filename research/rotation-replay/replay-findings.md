# 真实战斗日志回放正式留出验证报告（Phase 5 · Stage 5B）

> **验证状态**：Stage 5B 正式留出验证完成（零事后调参、零规则修改）  
> **代码与集成基线**：`integrate/rotation-validation@fa99409`（工作分支 `research/rotation-replay`）  
> **被测冻结策略**：`trickster-subtlety-rogue-gold-serpent` · `policy_version = 1.0.0` · `freeze_status = frozen`（Gate 1 冻结提交 `41c55983a9183438e498d7e7dbfb14f61db0f1e3`，默认启用 19 条规则：4 `known_mechanic` + 15 `empirical_log`，8 条 `unverified_hypothesis` 默认关闭）  
> **核心冻结哈希（SHA-256）**：
> - `research/rotation-policy/policy.json`：`4f34c60a5e35208be3360fb9242fa7bd69d8da7f9d53e08f74602b7e58d2ffab`
> - `research/rotation-policy/engine.py`：`5a7e205819752db6f36f5d6f0ba69dbba6feb83cf584888b4f0fbeb64262c6db`
> - `research/rotation-replay/holdout-manifest.json`：`3408ce022c12e7356229d587f0192a7913556be4e6fb8a9a72bd97da70f27fc2`  
> **机器可读产物**：[`replay-scorecard.json`](replay-scorecard.json)（含全部 16 场输入文件 SHA-256、逐场/逐规则/逐错误分类指标及可追溯 `文件#JSON Pointer`）  
> **一键复现命令**：`PYTHONPATH=. python3 research/rotation-replay/run_stage5b.py`

---

## 一、执行摘要

本报告在 **16 场全新独立留出样本**（Stage 5A 仅凭元数据筛选冻结、与前 59 场研究样本在 `report code`、`(code, fight)`、`character ID`、大小写折叠角色名四个维度**严格零交集**；均为 +23 诸王之眠·黄金风蛇击杀，跨越 2026-11-15 至 2026-11-29，覆盖 CN / EU / US / KR 服务器，合计 **2,997 个核心输出动作**）上，直接调用 Phase 4 Gate 1 冻结决策引擎（`v1.0.0`，`mode="log_proxy"`），严格分离完成两类回放验证：

1. **验证模式 A（施法节点对齐的技能选择验证 · `cast-aligned`）**：
   - **精确技能预测（`exact_spell`）**：覆盖 `1,353 / 2,997`（**45.15%**），覆盖内精确命中 `1,210 / 1,353`（**89.43%**），全体精确命中 **40.37%**；16 名玩家个体覆盖内精确命中率分布为 `min 84.52% / p25 85.94% / median 89.41% / p75 92.08% / max 96.30%`，无单场主导效应。
   - **候选技能集合预测（`candidate_set`）**：合并覆盖 `1,549 / 2,997`（**51.69%**），命中 `1,367 / 1,549`（**88.25%**）；其中**纯多候选集规则**（`GCD-030` / `GCD-035` / `GCD-045`）单独统计为 `157 / 196`（**80.10%**）。
   - **动作类别预测（`action_category`）**：覆盖 `1,549 / 2,997`（**51.69%**），动作类别（`builder` / `finisher`）命中 `1,461 / 1,549`（**94.32%**，玩家中位 **95.11%**，范围 `88.07%–100.0%`）；默认冻结策略无纯类别规则（`category_only = 0`）。
   - **不可预测原因严格三分**：任意预测覆盖 `1,549`（**51.69%**）+ 状态不足 `278`（**9.28%**，其中 `267` 次源于严格三态保留未观测 `vanish_active=None`）+ 理论显式未覆盖 `1,170`（**39.04%**）= **2,997（100.00%）**；零 `out_of_scope_build`（16/16 名玩家全部符合 5 项核心主构筑天赋），零连击点账本偏差（`1,465 / 1,465` 验证终结技 `cp_mismatch = 0`）。
   - **敏感性稳健性**：完全关闭当前施法能量快照（`--strict-no-current-cast-energy`）结果**100.00% 完全不变**（`89.43%`）；关闭同毫秒开舞（`--no-same-ms-dance`）为 `89.00%`（`-0.43pp`）；排除全部 `same_ms_state_ties` 后精确命中率升至 **`94.26%`（805 / 854）**。
2. **验证模式 B（时间推进时机验证 · `time-stepped`）**：
   - Phase 4 `v1.0.0` 默认冻结基线**未启用任何主动爆发启动或等待规则**（`CD-010/020/030/035`、`HYP-040` 默认关闭，`UNCOV-08` / `UNCOV-11` 显式留白）。回放适配器严格遵守「不把 `core_gcd` 技能选择建议当作主动施法时机决策、不把理论未定义解释为等待」原则。
   - 在 `gcd-aligned`（**2,993** 决策点）与独立 `fixed-grid`（**3,697** 决策点）双网格下，默认基线均 **100.0% 诚实归入 `theory_timing_undefined`**，主动等待 `explicit_wait = 0`，双通道预测施法数均为 `0`。
   - **独立辅助实验（不混入主指标）**：显式开启 `cooldown_launch` 假设（`--include-hypotheses`）并在 WCL `log_proxy` 下探测，有 `984 / 2,993`（`32.9%`，`gcd-aligned`）与 `1,149 / 3,697`（`31.1%`，`fixed-grid`）个节点满足可观测爆发入场前提，但全部因 WCL 不可观测的实时冷却/充能字段（`dance_charges`、`blades_ready`、`secret_ready`、`trinket_ready`）被 Phase 4 三值逻辑诚实阻塞于 `unverifiable_state`，**零编造爆发施法**——实证表明主动爆发启动时机无法仅靠原始 WCL 日志完成闭环验证，须交由 Phase 7/8 SimC 模拟验证。
3. **爆发结构泛化验证（`OBS-BURST-01~03`）**：
   - 在 16 场新样本的全部 **34 次完整大爆发**中，首舞满点+诡谋承袭入场 **`34/34 (100.0%)`**、首招即影分身 **`34/34 (100.0%)`**、前三招 `F→B→F` **`32/34 (94.1%)`**、三技能 ±120ms 同步 **`30/34 (88.2%)`**、完整刃覆双舞 **`30/34 (88.2%)`**、次舞尾超暗影之刃 **`27/30 (90.0%)`**；全部 **116 次独立小舞**中 `115/116 (99.1%)` 含影分身，前两招影分身 **`109/115 (94.8%)`**。

---

## 二、接口语义对齐与防泄漏审计

### 1. Gate 1 接口语义审查落实（[`policy_adapter.py`](policy_adapter.py) + [`replay.py`](replay.py)）

| 审查项 | Phase 4 (`engine.py` v1.0.0) | Phase 5A/5B (`policy_adapter.py` / `replay.py`) | 核实方式 |
| --- | --- | --- | --- |
| 状态不足 / 机制约束阻塞 | `status="unresolved"`（`missing_core_state` / `missing_required_state` / `mechanic_constraint_violation`） | `decision_kind="abstain"` -> Mode A `insufficient_state` / Mode B `unverifiable_state` | 保留原始 `abstain_reason`、`missing_fields`、`blocked_rules` |
| 理论未覆盖 / 构筑越界 | `status="abstain"`（`uncovered_state` / `out_of_scope_build`） | `decision_kind="unresolved"` -> Mode A `theory_uncovered` / Mode B `theory_timing_undefined` | 标记 `authoritative_three_valued_logic=True`，`_classify_mode_a` **绝不**用外部启发式覆盖为 `insufficient_state` |
| `prior_action=None` 语义 | `"none"` 表示确认无前序核心动作；`None` 表示未知 | 仅当 `observability["prior_action_confirmed_none"] is True`（已确认完整 `casts` 流且之前无核心招）才转为 `"none"`；日志缺失/未确认时保留 `None` | 单元测试显式验证 `GCD-042` 在确认无前序时命中、日志缺失时阻塞为 `abstain (missing_required_state)` |
| 三态光环与构筑守卫 | `None` 禁止静默转 `False`/`0`；`build_matched=False` 触发 `MECH-010` | `dance/blades/art/stacks/edge/silent/pre/vanish` 全部严格三态透传；`build_matched` 仅由严格 `< t` 的 `CombatantInfo` 因果推导 | `vanish=None` 如实阻塞舞外规则，绝不静默转 `False` |
| Mode B 时机隔离 | `scope="cooldown_launch"` 默认 0 条启用规则 | `timing_fn` 仅调用 `scope="cooldown_launch"`，绝不回退到 `core_gcd` 技能选择，绝不将 `uncovered_state` 伪装为 `wait` | 单元测试验证 `decide_action` 命中 `cast` 的状态在 `decide_timing` 仍返回 `unresolved (theory_timing_undefined)` |

### 2. 防泄漏验证结果

- **专项单元测试（[`test_leakage.py`](test_leakage.py)）**：**18 / 18 通过**（含 5 项 Stage 5B 新增接口语义、哈希冻结、三态/前序动作与 Mode B 隔离测试）。
- **Phase 4 策略测试（`research/rotation-policy/test_policy.py`）**：**27 / 27 通过**。
- **Stage 5B 实录未来篡改压测**：对新留出样本前 3 场（`y4VPAaZn8TcXWLtm-27`、`gkvqmYfXR1DyLcpB-1`、`bhcxPDHaYMGdzFLp-16`）在 25% / 50% / 75% 截断并篡改/注入 `> cutoff`（含 `+1ms`）施法、光环、资源、伤害事件，覆盖 Mode A、Mode B `gcd-aligned`、Mode B `fixed-grid` 共 **27 次对照检查，0 漂移**（见 `replay-scorecard.json#anti_leakage_audit`）。
- **样本零交集校验（`holdout.py verify`）**：16 场新留出 vs 前 59 场（39 + 8 + 12）四维零交集通过（`zero_overlap_passed: true`），且 `holdout-manifest.json` 保持 Stage 5A 冻结原件 SHA-256 不变。

---

## 三、验证模式 A：施法节点对齐的技能选择验证（主验证）

### 1. 严格分离难度的核心指标总览（N = 2,997，16 场全新 +23 样本）

| 指标层级 | 覆盖动作数 | 覆盖率 | 命中数 | 覆盖内命中率 | 全体命中率 | 口径说明 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| **精确技能预测（`exact_spell`）** | 1,353 | 45.15% | 1,210 | **89.43%** | 40.37% | 仅统计 `single_action` 精确单技能规则（12 条），绝不混入候选集或类别 |
| **候选技能集合（`candidate_set` · 合并）** | 1,549 | 51.69% | 1,367 | **88.25%** | 45.61% | 含 `single_action` 与多候选集规则 |
| ↳ 其中：**纯多候选集合（`multi_candidate_only`）** | 196 | 6.54% | 157 | **80.10%** | 5.24% | 仅统计 `GCD-030` / `GCD-035` / `GCD-045`（2 技能候选集） |
| **动作类别预测（`action_category` · 合并）** | 1,549 | 51.69% | 1,461 | **94.32%** | 48.75% | `builder` vs `finisher` 方向正确率（无 `category_only` 规则） |
| **状态不足拒答（`insufficient_state`）** | 278 | **9.28%** | — | — | — | Phase 4 `unresolved` -> Phase 5A `abstain`：`missing_core_state` 8（`cp/cp_cap`）+ `missing_required_state` 270（`vanish_active` 267、`target_context` 3） |
| **理论显式未覆盖（`theory_uncovered`）** | 1,170 | **39.04%** | — | — | — | Phase 4 `abstain` -> Phase 5A `unresolved`：全部为 `uncovered_state`（1,170），`out_of_scope_build` = 0 |
| **合计核验** | 2,997 | **100.00%** | — | — | — | `1,549 (51.69%) + 278 (9.28%) + 1,170 (39.04%) = 2,997` |

**错误四分类明细**：`hit`（精确单技能命中）**1,210** · `acceptable_variant`（多候选集合命中）**157** · `miss`（精确或候选集未命中）**182**（其中 `143` 为精确单技能未命中，`39` 为多候选集未命中）· `unpredictable` **1,448**（`278` 状态不足 + `1,170` 理论未覆盖）。

### 2. 逐规则泛化表现（全部 15 条默认启用 `empirical_log` 决策规则）

| `rule_id` | 置信度 | 粒度 | 触发数 | 精确命中率 | 候选集命中率 | 动作类别命中率 | 未命中数 | 与第三轮留出（12 人）对照 |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| `GCD-010-EARLY-DANCE-SECRET` | high | `exact_spell` | 143 | **99.30%** (142/143) | 99.30% | **100.00%** | 1 | 第三轮 100.0% (107/107)，高度稳健 |
| `GCD-015-ANY-DANCE-SECRET-READY` | high | `exact_spell` | 1 | **100.00%** (1/1) | 100.00% | 100.00% | 0 | 第三轮 100.0%（含早舞分流后仅晚舞触发） |
| `GCD-020-DANCE-COUP-WITH-ART` | high | `exact_spell` | 157 | **97.45%** (153/157) | 97.45% | 98.73% | 4 | 第三轮 98.3% (114/116)，高度稳健 |
| `GCD-030-DANCE-FULL-CP-PREP-AFTER-SECRET` | high | `candidate_set` | 122 | — | **78.69%** (96/122) | **97.54%** (119/122) | 26 | 类别 97.5% 逼近第三轮 100%；23/26 缺口为 4 层锋化飞镖/毒刃（`HYP-010`） |
| `GCD-035-DANCE-FULL-CP-PREP-EARLY` | medium | `candidate_set` | 47 | — | **76.60%** (36/47) | **82.98%** (39/47) | 11 | 第三轮动作族 83.3% (30/36)，完全一致 |
| `GCD-040-DANCE-SINGLE-EVIS-WITH-ART` | high | `exact_spell` | 180 | **95.00%** (171/180) | 95.00% | 96.67% | 9 | 优于第三轮合并 `dance-evis` 91.4% |
| `GCD-042-DANCE-SINGLE-EVIS-MID-LATE` | high | `exact_spell` | 219 | **85.84%** (188/219) | 85.84% | 85.84% | 31 | 第三轮舞中 83.1% / 舞尾 88.3%，高度一致 |
| `GCD-045-DANCE-LATE-MULTI-FINISHER` | medium | `candidate_set` | 27 | — | **92.59%** (25/27) | **92.59%** (25/27) | 2 | 高于第三轮 88.0% (22/25) |
| `GCD-050-STEALTH-SINGLE-SHADOWSTRIKE` | high | `exact_spell` | 229 | **82.10%** (188/229) | 82.10% | **99.56%** (228/229) | 41 | 低于第三轮 92.5%；但 23/41 为静默风暴选袖剑风暴（`HYP-020`），类别 99.6% |
| `GCD-055-ORDINARY-SINGLE-BACKSTAB` | high | `exact_spell` | 175 | **96.00%** (168/175) | 96.00% | 97.71% | 7 | 高于第三轮 91.3% (157/172) |
| `GCD-056-ORDINARY-MULTI-SHURIKEN-STORM` | medium | `exact_spell` | 77 | **72.73%** (56/77) | 72.73% | 96.10% | 21 | 高于第三轮 64.7% (97/150)，仍是压单 vs 顺劈个体差异区 |
| `GCD-060-ORDINARY-FULL-CP-PRIME-EDGE4` | low | `exact_spell` | 43 | **86.05%** (37/43) | 86.05% | 88.37% | 6 | 显著高于第三轮 64.9% (24/37) |
| `GCD-062-ORDINARY-FULL-CP-CHAIN-EVIS` | medium | `exact_spell` | 82 | **76.83%** (63/82) | 76.83% | 76.83% | 19 | 与第三轮 `ordinary-spend` 77.8% 基本一致 |
| `GCD-064-ORDINARY-FULL-CP-COUP-RECENT-SECRET` | medium | `exact_spell` | 9 | **100.00%** (9/9) | 100.00% | 100.00% | 0 | 第三轮 8/8 (100.0%)，完全一致 |
| `GCD-065-ORDINARY-FULL-CP-EVIS-RECENT-SECRET` | medium | `exact_spell` | 38 | **89.47%** (34/38) | 89.47% | 89.47% | 4 | 第三轮 32/33 (97.0%)，稳健泛化 |

### 3. 16 场逐玩家分布（无单场主导效应，16/16 构筑匹配，0 CP 偏差）

| 场次 (`code-fight`) | 玩家 | 构筑匹配 | 动作数 | 精确覆盖率 | 精确命中率 | 多候选命中率 | 动作类别命中率 | 状态不足 | 理论未覆盖 | CP 偏差 |
| --- | --- | :---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `y4VPAaZn8TcXWLtm-27` | 伊贺流忍者 | 是 | 192 | 45.31% | 89.66% (78/87) | 78.57% (11/14) | 94.06% (95/101) | 1 | 90 | 0 |
| `gkvqmYfXR1DyLcpB-1` | 揉碎一抹月光 | 是 | 188 | 28.72% | 96.30% (52/54) | 83.33% (10/12) | 98.48% (65/66) | 48 | 74 | 0 |
| `bhcxPDHaYMGdzFLp-16` | 丶秘奥闪光 | 是 | 182 | 54.40% | 93.94% (93/99) | 77.78% (7/9) | 95.37% (103/108) | 3 | 71 | 0 |
| `tb8cQh3jRyKPdqAL-9` | Skratos | 是 | 186 | 39.78% | 86.49% (64/74) | 100.00% (8/8) | 91.46% (75/82) | 13 | 91 | 0 |
| `ZNx8mHbpz2dRcCJq-35` | Pipx | 是 | 176 | 47.16% | 89.16% (74/83) | 64.29% (9/14) | 94.85% (92/97) | 6 | 73 | 0 |
| `7w8hanNbBpQDP6rV-25` | 王猪猪 | 是 | 188 | 52.66% | 84.85% (84/99) | 100.00% (10/10) | 88.07% (96/109) | 0 | 79 | 0 |
| `DbNadvtg8Q4z1Wrc-4` | Xanarog | 是 | 172 | 52.91% | 94.51% (86/91) | 100.00% (11/11) | 97.06% (99/102) | 3 | 67 | 0 |
| `2Ctdc8LwXgNjQaAf-14` | Savrinn | 是 | 207 | 58.94% | 90.98% (111/122) | 88.89% (8/9) | 96.18% (126/131) | 11 | 65 | 0 |
| `24FYc1NMGVDxWCAL-35` | Rougep | 是 | 160 | 55.63% | 85.39% (76/89) | 92.31% (12/13) | 91.18% (93/102) | 11 | 47 | 0 |
| `pQm6ayfw9ThDKkMX-4` | 小李开个帷幕 | 是 | 198 | 23.23% | 93.48% (43/46) | 62.50% (10/16) | 100.00% (62/62) | 67 | 69 | 0 |
| `LbhFK1twWrNJZ7A8-25` | 로셀리니 | 是 | 186 | 54.30% | 92.08% (93/101) | 81.82% (9/11) | 95.54% (107/112) | 8 | 66 | 0 |
| `MaFmjNKLC3bBQDft-18` | 小心月亮乄 | 是 | 192 | 33.33% | 85.94% (55/64) | 50.00% (8/16) | 90.00% (72/80) | 31 | 81 | 0 |
| `tpnzxDPN1kXmBHh6-2` | 夜幕余温 | 是 | 203 | 48.28% | 89.80% (88/98) | 86.67% (13/15) | 92.92% (105/113) | 0 | 90 | 0 |
| `cWHjKpnBPyQ13FJw-2` | Xavreth | 是 | 189 | 44.44% | 84.52% (71/84) | 91.67% (11/12) | 95.83% (92/96) | 19 | 74 | 0 |
| `N4g76vtjnzPFpcRM-12` | Varogue | 是 | 186 | 30.11% | 87.50% (49/56) | 78.57% (11/14) | 94.29% (66/70) | 54 | 62 | 0 |
| `4j6JmKVCpaFrQzHg-112` | 姜云升丶 | 是 | 192 | 55.21% | 87.74% (93/106) | 75.00% (9/12) | 95.76% (113/118) | 3 | 71 | 0 |
| **16 场分位分布** | — | **16/16** | **2,997** | `23.2%–58.9%` (中位 `47.7%`) | `84.5%–96.3%` (中位 **`89.4%`**) | `50.0%–100%` | `88.1%–100%` (中位 **`95.1%`**) | **278** | **1,170** | **0** |

> **逐玩家覆盖率波动原因说明**：4 名精确覆盖率较低的玩家（`小李开个帷幕` 23.2%、`揉碎一抹月光` 28.7%、`Varogue` 30.1%、`小心月亮乄` 33.3%）同时也是 `insufficient_state` 最高的 4 人（`67 / 48 / 54 / 31`，合计 `200 / 278`）。原因并非理论未覆盖，而是他们在开怪前 60s 及战斗前中段未施放过消失（`1856`），在严格三态光环语义下 `vanish_active` 保持 `None`（未观测），从而由 Phase 4 三值逻辑安全阻塞舞外规则（`GCD-055/056/060/062/064/065`）。

### 4. 与第三轮历史基线（`round3-scorecard.json` / Phase 4 `provenance.md`）同口径对照

| 指标（严格分粒度） | 第三轮历史留出（12 人 · N=2,197，`round3_states.py`） | 第三轮历史留出（12 人 · N=2,197，Stage 5B 严格三态因果引擎） | **Stage 5B 新留出（16 人 · N=2,997，严格三态因果引擎）** | 解读 |
| --- | ---: | ---: | ---: | --- |
| **精确技能覆盖率 / 覆盖内命中率** | `53.8%` (`1,182`) / `87.3%` (`1,032`) | `46.29%` (`1,017`) / `88.69%` (`902`) | **`45.15%` (`1,353`) / `89.43%` (`1,210`)** | 同口径下新留出精确命中率较第三轮再升 **`+0.74pp`**（相对 `wider_rule` `+2.13pp`） |
| **纯多候选集合覆盖率 / 集合命中率** | `7.0%` (`154`) / `85.1%` (`131`) | `7.01%` (`154`) / `85.06%` (`131`) | **`6.54%` (`196`) / `80.10%` (`157`)** | 新样本中 4 层锋化飞镖/毒刃变体占比略高（23/122），但动作类别命中仍达 97.5% |
| **动作类别覆盖内命中率** | `93.0%` (`1,243/1,336`) | `93.34%` (`1,093/1,171`) | **`94.32%` (`1,461/1,549`)** | 高出第三轮基线 **`+1.3pp`** |
| **状态不足拒答率（`insufficient_state`）** | `1.7%` (`37`) | `9.19%` (`202` = 37 CP + 165 `vanish=None`) | **`9.28%` (`278` = 8 CP + 3 target + 267 `vanish=None`)** | 差异几乎完全源于严格三态保留 `vanish_active=None` 而非 `round3_states.py` 的静默置 `False` |
| **理论显式未覆盖率（`theory_uncovered`）** | `37.5%` (`824`) | `37.51%` (`824`) | **`39.04%` (`1,170`)** | 跨批次高度稳定（`+1.5pp`） |

### 5. 敏感性对照与快照审计（`sensitivity_controls`）

| 对照口径 | 精确覆盖率 | 精确命中率 | 候选集命中率 | 动作类别命中率 | 结论 |
| --- | ---: | ---: | ---: | ---: | --- |
| **正式主验证（默认因果快照）** | 45.15% (`1,353`) | **89.43%** (`1,210/1,353`) | 88.25% | 94.32% | 基准 |
| **`--strict-no-current-cast-energy`（零当前施法字段）** | 45.15% (`1,353`) | **89.43%** (`1,210/1,353`) | 88.25% | 94.32% | **零差异**（Phase 4 能量仅作非阻塞 warning，不参与主决策硬条件） |
| **`--no-same-ms-dance`（严格禁用同毫秒开舞）** | 44.28% (`1,327`) | **89.00%** (`1,181/1,327`) | 87.91% | 94.28% | 仅 `-0.43pp`，结论稳健 |
| **排除全部 `same_ms_state_ties` 子集（`N=1,755`）** | 48.66% (`854`) | **94.26%** (`805/854`) | — | — | 无同毫秒跨流歧义时精确命中率升至 94.3% |

- **快照审计（`snapshot_audit`）**：验证终结技 `cp_verified = 1,465`、`cp_mismatch = 0`、`cp_unknown = 8`；能量快照 `energy_snapshot_present = 2,997`，其中 `energy_ge_listed_cost = 2,986`、`energy_below_listed_cost = 11`（0.37%，与第三轮 10/2,197 = 0.46% 一致，证实 Phase 4 `MECH-040` 非阻塞低能量告警设计在真实留出样本上完全必要）。

---

## 四、爆发结构泛化验证（`OBS-BURST-01~03` 事后窗口核验）

下表对比前三轮观察与本次 16 场全新留出样本的事后爆发窗口结构（仅用于事后评分，绝不进入预测输入）：

| 结构指标 | 探索组（47 人） | 第三轮留出（12 人） | **Stage 5B 新留出（16 人）** | 泛化评估 |
| --- | ---: | ---: | ---: | --- |
| `OBS-BURST-01` 大爆发首舞满点+诡谋入场 (`B.major-1.entry_cp7_art`) | 95/99 (96.0%) | 24/24 (100.0%) | **34/34 (100.0%)** | 完美复现 |
| `OBS-BURST-01` 大爆发首舞首招即影分身 (`B.major-1.secret_first`) | — | 24/24 (前两招) | **34/34 (100.0%)** | 完美复现（全部首招即放） |
| `OBS-BURST-01` 大爆发首舞前三招 `F→B→F` (`B.major-1.FBF`) | 90/99 (90.9%) | 24/24 (100.0%) | **32/34 (94.1%)** | 高度稳定 |
| `OBS-BURST-01` 刃+饰品+首舞 ±120ms 同步 (`B.major.launch_tied`) | 93/99 (93.9%) | 20/24 (83.3%) | **30/34 (88.2%)** | 高度稳定 |
| `OBS-BURST-02` 完整暗影之刃覆盖双舞 (`B.major.two`) | 90/99 (90.9%) | 24/24 (100.0%) | **30/34 (88.2%)** | 4 次单舞分布于 3 名玩家（`Skratos` 1、`Pipx` 1、`로셀리니` 2） |
| `OBS-BURST-02` 双舞间最多插 1 招核心 (`B.bridge.max_one_core`) | 74/90 (82.2%) | 19/24 (79.2%) | **24/30 (80.0%)** | 与前两轮几乎完全一致 |
| `OBS-BURST-02` 第二舞尾超暗影之刃 (`B.second.extends_past_blades`) | 73/90 (81.1%) | 20/24 (83.3%) | **27/30 (90.0%)** | 高度稳定；且次舞内出现的影分身 `6/6 (100%)` 在刃结束后 |
| `OBS-BURST-03` 独立小舞带影分身 (`B.solo-secret / total`) | 357/368 (97.0%) | 87/89 (97.8%) | **115/116 (99.1%)** | 仅 1 次无影分身独立小舞 |
| `OBS-BURST-03` 独立小舞前两招影分身 (`B.solo-secret.secret_first2`) | 335/357 (93.8%) | 82/87 (94.3%) | **109/115 (94.8%)** | 高度稳定（首招即放 `97/115 = 84.3%`） |
| `OBS-BURST-03` 独立小舞满点诡谋 vs 低点入场 | 281 (78.7%) / 60 (16.8%) | 71 (81.6%) / 13 (14.9%) | **101/115 (87.8%) / 12/115 (10.4%)** | 主分支与低点次分支稳定复现 |

**按爆发阶段拆分的 Mode A 技能预测表现**：

| 爆发阶段 (`burst_role`) | 总动作数 | 精确覆盖 | 精确命中率 | 候选集命中率 | 动作类别命中率 | 不可预测数 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `major-1`（大爆发首舞） | 287 | 176 | **93.18%** (164/176) | 88.02% (191/217) | **94.93%** (206/217) | 70 |
| `solo-secret`（独立小舞） | 954 | 579 | **91.54%** (530/579) | 89.99% (620/689) | **95.65%** (659/689) | 265 |
| `major-2`（大爆发次舞） | 244 | 128 | **87.50%** (112/128) | 88.02% (147/167) | **95.21%** (159/167) | 77 |
| `solo-no-secret`（无影分身小舞） | 9 | 8 | **100.00%** (8/8) | 100.00% (9/9) | **100.00%** (9/9) | 0 |
| `outside-dance`（舞外常规期） | 1,503 | 462 | **85.71%** (396/462) | 85.65% (400/467) | **91.65%** (428/467) | 1,036 |

核心发现：**爆发窗口内（`major-1` 93.2%、`solo-secret` 91.5%、`major-2` 87.5%）的理论泛化精度显著高于舞外常规期（85.7%）**；而舞外常规期同时也是理论未覆盖（多目标终结、满点带诡谋距影分身 ≥12s）与 `vanish=None` 状态阻塞的主要集中区。

---

## 五、验证模式 B：时间推进时机验证（严格分离于 Mode A）

### 1. 方法学声明（同步记录于 `replay-scorecard.json`）

- **开环历史状态回放（`open_loop_historical_state = true`）**：无论 `gcd-aligned` 还是 `fixed-grid`，每时刻的状态轨迹均重建自真实玩家的历史日志，预测不会反馈改写后续状态，不等同于闭环自主控制整场战斗。
- **步进策略双对照**：`gcd-aligned` 的步进时刻 `t_prev_gcd + 1000ms` 依赖玩家过往施法节奏；`fixed-grid`（每 1000ms 固定推进）完全独立于玩家施法时刻。
- **零越界与零伪装原则**：Phase 4 `v1.0.0` 默认基线 `supports_timing_decisions = false`（0 条启用的 `cooldown_launch` 规则，且 `UNCOV-08` 显式不定义 `wait/pool` 阈值）。回放引擎绝不把 `core_gcd` 动作选择规则充当时机决策，也绝不把 `uncovered_state` 记为 `explicit_wait`。

### 2. 默认冻结基线（v1.0.0）正式 Mode B 验证结果

| 步进策略 | 总决策点 | `verifiable_cast` | `partially_verifiable` | `unverifiable_state` | `theory_timing_undefined` | 显式等待 (`explicit_wait`) | 1-to-1 `gcd_core` 预测/实际 | 1-to-1 `off_gcd_burst` 预测/实际 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **`gcd-aligned`** | **2,993** | 0 | 0 | 0 | **2,993 (100.0%)** | **0** | 0 / 2,997 | 0 / 270 |
| **`fixed-grid`（独立对照）** | **3,697** | 0 | 0 | 0 | **3,697 (100.0%)** | **0** | 0 / 2,997 | 0 / 270 |

**6 维 WCL 时机可观测性审计（全部决策点上的客观状态边界）**：

| 可观测性维度 | `gcd-aligned` (N=2,993) | `fixed-grid` (N=3,697) | 对时机验证的含义 |
| --- | --- | --- | --- |
| `timing_rule` | `theory_timing_undefined`: 2,993 | `theory_timing_undefined`: 3,697 | 默认冻结理论尚未定义任何主动开启或等待规则 |
| `gcd` | `inferred_ready`: 2,193 / `on_gcd`: 800 | `inferred_ready`: 635 / `on_gcd`: 3,062 | 独立固定网格上 82.8% 时刻位于玩家已触发 GCD 内 |
| `target` | `recent_hit_proxy`: 2,972 / `unknown`: 21 | `recent_hit_proxy`: 3,675 / `unknown`: 22 | 仅能以近 1.5s 命中作代理，无法证明近战距离/视线 |
| `auras` (`dance`) | `observed`: 2,993 | `observed`: 3,697 | 暗影之舞状态可观测（但 `vanish` 在未施放前为 `None`） |
| `downtime` | `active_window`: 2,993 | `active_window`: 3,697 | 黄金风蛇整场持续接战，无 >2.5s 无伤害空档 |
| `energy` & `cooldown_charge` | `not_applicable`（无触发时机规则；原始 WCL 缺连续被动回能与实时充能/急速减 CD） | 同左 | **如实保留未知**：WCL 原始日志无法提供验证主动爆发/等待所需的实时冷却分母 |

---

## 六、独立辅助实验（与主验证指标严格隔离，不计入正式得分）

> **隔离声明**：以下两项实验仅用于诊断默认关闭的假设规则与低置信度消融开关在 16 场留出样本上的行为，写入 `replay-scorecard.json#independent_auxiliary_experiments`（`not_part_of_primary_metrics: true`），**不替代、不混入**第三节和第五节的主验证指标。

### 1. 辅助实验 A：Mode B 启用爆发启动假设探测（`--include-hypotheses`，`mode="log_proxy"`）

启用 Phase 4 默认关闭的 5 条 `cooldown_launch` 假设规则（`CD-010`、`CD-020`、`CD-030`、`CD-035`、`HYP-040`）并在严格因果 `log_proxy` 下回放：

| 步进策略 | 总决策点 | `unverifiable_state`（满足可观测入场前提，被不可观测实时冷却阻塞） | `theory_timing_undefined`（不满足可观测入场前提） | 实际预测爆发数 | 阻塞缺失字段频次 |
| --- | ---: | ---: | ---: | ---: | --- |
| **`gcd-aligned`** | 2,993 | **984 (32.88%)** | 2,009 (67.12%) | **0** | `dance_charges`: 984, `blades_ready`: 930, `secret_ready`: 930, `trinket_ready`: 503, `in_major_bridge/dance_index_in_blades`: 61, `blades_active`: 7 |
| **`fixed-grid`** | 3,697 | **1,149 (31.08%)** | 2,548 (68.92%) | **0** | `dance_charges`: 1,149, `blades_ready`: 1,079, `secret_ready`: 1,079, `trinket_ready`: 665, `in_major_bridge/dance_index_in_blades`: 80, `blades_active`: 10 |

- **阻塞规则分布（`gcd-aligned`）**：`CD-010` 503 次、`CD-030` 503 次、`CD-035` 427 次、`CD-020` 61 次。
- **科学结论**：即使显式打开全部推导启动假设，在严格防泄漏的 WCL 日志回放中，**没有任何一次决策会编造虚假爆发启动**——约三分之一的时间点落入「结构前提满足但实时冷却/充能不可观测」的 `unverifiable_state`，从机制上坐实了 **WCL 日志可以验证 $P(\text{结构}\mid\text{已开启})$，但主动启动策略 $P(\text{立即开启}\mid\text{状态})$ 必须交由 Phase 7/8 SimC 闭环验证**。

### 2. 辅助实验 B：Mode A 关闭低置信度规则 `GCD-060` 消融对照

| 口径 | 精确覆盖率 | 精确命中率 | 动作类别命中率 | 状态不足率 | 理论未覆盖率 | 相对主验证变化 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| 主验证（默认冻结 19 规则） | 45.15% (`1,353`) | 89.43% (`1,210/1,353`) | 94.32% | 9.28% (`278`) | 39.04% (`1,170`) | 基准 |
| 关闭 `GCD-060` 消融 | 43.71% (`1,310`) | 89.54% (`1,173/1,310`) | 94.49% | 8.24% (`247`) | 41.51% (`1,244`) | 精确命中仅 `+0.11pp`，精确覆盖 `-1.44pp`（且因减少 31 次 `vanish=None` 阻塞，`insufficient_state` 下降 `1.04pp`） |

> 在新留出样本上 `GCD-060` 自身精确命中率达到 **86.05%（37/43）**，表现明显优于第三轮（64.9%），表明其在主构筑中具有真实泛化信号而非纯噪声，但是否保留的最终 DPS 评判仍留待 Phase 8 消融实验。

---

## 七、系统性误差分类、未覆盖解剖与可追溯案例

### 1. 全部 182 次未命中（`miss`）结构化归因

前五大结构性集群合计占全部 182 次未命中的 **60.4%（110/182）**，且几乎全部对应 Phase 4 已经识别的未验证变体或上下文代理边界：

| 排名 | 规则与偏差模式 | 次数 | 占比 | 根因分析与理论归属 |
| ---: | --- | ---: | ---: | --- |
| 1 | `GCD-050`: 预测 `暗影打击` -> 实际 `袖剑风暴` | **30** | 16.5% | **23/30 (76.7%) 发生在 `silent_storm_active == 1`**，直接独立复现默认关闭的 `HYP-020-DANCE-SINGLE-SILENT-STORM-CANDIDATE`！动作类别（`builder`）仍为 99.6% 命中 |
| 2 | `GCD-030`: 预测 `[暗影打击, 袖剑风暴]` -> 实际 `飞镖投掷` (21) / `毒刃` (2) | **23** | 12.6% | **23/23 (100.0%) 发生在 `escalating_blade_stacks == 4`**（`edge < 4` 为 `0` 次！），强力独立复现默认关闭的 `HYP-010-AFTER-SECRET-EDGE4-FLEX-BUILDER`；`GCD-030` 动作类别命中高达 **97.54% (119/122)** |
| 3 | `GCD-042`: 预测 `刺骨` -> 实际 `暗影打击` | **20** | 11.0% | 舞中段（刚过 `dance_age >= 3000ms`，如 `3071–3283ms`）仍有玩家在 `stacks >= 7` 下插生成技补诡谋承袭，说明 `3000ms` 硬阈值在舞持续时长波动（7.4–10.6s）下存在自然过渡带 |
| 4 | `GCD-062`: 预测 `刺骨` -> 实际 `背刺` | **19** | 10.4% | 普通阶段刚终结回满点后，部分玩家未连打刺骨而转打背刺为下一轮小舞/诡谋做准备（与 `UNCOV-04` 前瞻动机相邻） |
| 5 | `GCD-056`: 预测 `袖剑风暴` -> 实际 `背刺` | **17** | 9.3% | 1.5s 伤害代理判定 `multiple`，但玩家实际在黄金风蛇单体压本体（或小怪已远离顺劈范围），属 WCL 目标代理的固有上限 |
| 6 | 其他分散未命中（`GCD-035` 终结/飞镖 11、`GCD-040` 9、`GCD-050` 非袖剑 11、`GCD-055` 7、`GCD-060` 6、`GCD-020` 4、`GCD-065` 4、`GCD-030` 终结 3、`GCD-045` 2、`GCD-010` 1 等） | **73** | 40.1% | 含赤喉之咬插入（`UNCOV-03`）、极少数早舞先致命一击后影分身等个体变招 |

### 2. 全部 1,170 次理论显式未覆盖（`theory_uncovered`）解剖

| 未覆盖分桶（映射至 Phase 4 `uncovered_scenarios`） | 次数 | 占未覆盖比例 | 说明 |
| --- | ---: | ---: | --- |
| `UNCOV-01` 多目标满点终结（舞外 241 + 舞内非尾/带诡谋 265） | **506** | 43.2% | 理论明确不编造刺骨 vs 黑火药精确目标数阈值（仅舞尾 `GCD-045` 给候选集） |
| `UNCOV-04` 普通阶段满点带诡谋且距影分身 ≥12s | **241** | 20.6% | 日志无前瞻开舞时间（对应实时未验证假设 `HYP-030`） |
| 普通阶段满点、无诡谋、锋化 `<4` 且非连终结 | **238** | 20.3% | 常规期非连终结满点（例如蓄满点后走位/等冷却），Phase 4 未建规则 |
| `UNCOV-02` 舞内多目标低点生成技（暗影打击 vs 袖剑风暴） | **141** | 12.1% | 压优先目标与顺劈竞争，未冻结稳定规则 |
| 暗影之刃活跃但舞外桥接期满点 | **26** | 2.2% | 双舞桥接区间（`blades_active=True, dance_active=False`） |
| 其他边界（舞中无诡谋 4 层锋化 5、`UNCOV-05` 16–18s 影分身灰色区间 4、舞初低暗影技巧 4 等） | **18** | 1.5% | `UNCOV-05` 在新留出中实证复现 4 次 |

### 3. 可追溯典型案例清单（全部可凭 `文件#JSON Pointer` 与 `replay-scorecard.json#input_sha256` 离线核查）

| 案例类别 | 场次 / 偏移 | 实际动作与原始事件 JSON Pointer | 冻结策略决策与关键前序状态 | 说明 |
| --- | --- | --- | --- | --- |
| **典型命中（高优竞争）** | `24FYc1NMGVDxWCAL-35` · `23,104ms` | **影分身** (`280719`) · `results/rotation-replay/raw/24FYc1NMGVDxWCAL-35-2-6/page-01.json#/data/reportData/report/casts/data/101` | `GCD-010` -> `影分身`（`exact_match`）；`cp=7, dance=1, art=1, edge=4, dance_age=75ms, secret_age=18877ms` | 4 层锋化竞争下仍严格优先影分身 |
| **典型命中（致命一击）** | `24FYc1NMGVDxWCAL-35` · `25,109ms` | **致命一击** (`441776`) · `results/rotation-replay/raw/24FYc1NMGVDxWCAL-35-2-6/page-01.json#/data/reportData/report/casts/data/105` | `GCD-020` -> `致命一击`（`exact_match`）；`cp=7, dance=1, art=1, edge=4, secret_age=2005ms` | 影分身刚进入冷却后立刻兑现 4 层致命一击 |
| **典型候选集命中** | `24FYc1NMGVDxWCAL-35` · `5,220ms` | **暗影打击** (`185438`) · `results/rotation-replay/raw/24FYc1NMGVDxWCAL-35-2-6/page-01.json#/data/reportData/report/casts/data/80` | `GCD-030` -> `[暗影打击, 袖剑风暴]`（`candidate_set_match`）；`cp=7, dance=1, art=0, stacks=14, prior=280719(993ms)` | 满点影分身后主动补生成重挂诡谋承袭 |
| **典型未命中（唯一 GCD-010 失误）** | `24FYc1NMGVDxWCAL-35` · `2,028ms` | **致命一击** (`441776`) · `results/rotation-replay/raw/24FYc1NMGVDxWCAL-35-2-6/page-01.json#/data/reportData/report/casts/data/75` | `GCD-010` -> `影分身`（`miss`）；`cp=7, dance=1, art=1, edge=4, dance_age=163ms, secret_age=30379ms` | 全 16 场 143 次 `GCD-010` 中唯一例外：先打致命一击，随后 `3225ms` 暗影打击补诡谋、`4227ms` 同一舞内仍补打影分身（`casts/data/77`） |
| **典型未命中（复现 `HYP-010`）** | `24FYc1NMGVDxWCAL-35` · `42,963ms` | **飞镖投掷** (`114014`) · `results/rotation-replay/raw/24FYc1NMGVDxWCAL-35-2-6/page-01.json#/data/reportData/report/casts/data/123` | `GCD-030` -> `[暗影打击, 袖剑风暴]`（`outside_candidate_set`）；`cp=7, dance=1, art=0, stacks=13, edge=4, prior=280719(998ms)` | 4 层锋化下选用远程低耗飞镖投掷（动作类别仍为 `builder`），验证默认候选集未纳入 `HYP-010` 的边界 |
| **典型未命中（复现 `HYP-020`）** | `24FYc1NMGVDxWCAL-35` · `51,164ms` | **袖剑风暴** (`197835`) · `results/rotation-replay/raw/24FYc1NMGVDxWCAL-35-2-6/page-01.json#/data/reportData/report/casts/data/134` | `GCD-050` -> `暗影打击`（`miss`）；`cp=0, dance=1, silent=1, target_context=boss` | 舞内单目标静默风暴在场改打袖剑风暴（23/30 同类未命中均带静默风暴） |
| **典型理论未覆盖（`UNCOV-05`）** | `DbNadvtg8Q4z1Wrc-4` · `90,288ms` | **影分身** (`280719`) · `results/rotation-replay/raw/DbNadvtg8Q4z1Wrc-4-2-5/page-01.json#/data/reportData/report/casts/data/164` | Phase 4 `abstain(uncovered_state)` -> Phase 5A `unresolved`；`dance_age=118ms, secret_age=17814ms` | 16–18s 急速灰色区间，严格归类为 `theory_uncovered` 而非 `insufficient_state` |
| **典型理论未覆盖（`UNCOV-04`）** | `24FYc1NMGVDxWCAL-35` · `37,109ms` | **背刺** (`53`) · `results/rotation-replay/raw/24FYc1NMGVDxWCAL-35-2-6/page-01.json#/data/reportData/report/casts/data/114` | Phase 4 `abstain(uncovered_state)` -> Phase 5A `unresolved`；`cp=7, dance=0, art=1, secret_age=14005ms, vanish=None` | 即使 `vanish=None`，因所有规则均被明确求值为 `False`，正确归类为 `theory_uncovered` 而非状态不足 |
| **典型状态不足（三态 `vanish`）** | `24FYc1NMGVDxWCAL-35` · `11,233ms` | **袖剑风暴** (`197835`) · `results/rotation-replay/raw/24FYc1NMGVDxWCAL-35-2-6/page-01.json#/data/reportData/report/casts/data/89` | Phase 4 `unresolved(missing_required_state)` -> Phase 5A `abstain`；`missing_fields=["vanish_active"]`, `blocked=["GCD-056"]` | 严格三态不静默假设未出现过的消失 Buff 为未激活 |
| **典型状态不足（缺 CP 锚点）** | `N4g76vtjnzPFpcRM-12` · `22,055ms` | **暗影打击** (`185438`) · `results/rotation-replay/raw/N4g76vtjnzPFpcRM-12-2-1/page-01.json#/data/reportData/report/casts/data/102` | Phase 4 `unresolved(missing_core_state)` -> Phase 5A `abstain`；`missing_fields=["cp", "cp_cap"]` | 尚未获得有效终结技消耗锚点，拒绝猜测连击点 |

---

## 八、独立输出理论的实际战斗泛化评估与下游移交

1. **已充分验证、强泛化的理论核心**：
   - Phase 4 `v1.0.0` 在 16 场全新独立留出战斗上实现 **89.43% 覆盖内精确技能命中率**（16 名玩家全部 ≥84.5%，排除同毫秒状态平局达 **94.26%**）与 **94.32% 动作类别命中率**，未出现任何过拟合衰退（甚至略高于第三轮历史留出基线）。
   - 核心高置信度规则（`GCD-010` 99.3%、`GCD-020` 97.5%、`GCD-040` 95.0%、`GCD-055` 96.0%、`GCD-030` 类别 97.5%）与爆发窗口结构（`OBS-BURST-01` 首舞满点诡谋 34/34、首招影分身 34/34；`OBS-BURST-03` 独立小舞带影分身 115/116）在跨区服（CN/EU/US/KR）全新玩家上表现出极高的一致性。
2. **明确划定的边界与未验证区域（留待 Phase 7 / 8 / 9）**：
   - **主动爆发启动与等待时机（Mode B）**：默认冻结理论诚实保持 `theory_timing_undefined`，且 WCL 缺少实时充能/冷却/连续回能观测，无法在回放阶段闭环验证 `CD-010/020/030/035` 与 `HYP-040`——应由 Phase 7/8 在 SimC 中显式启用并做闭环 DPS 消融检验。
   - **两大高频实战变体（`HYP-010` 与 `HYP-020`）**：在 16 场全新留出中均得到强力复现（`GCD-030` 23/23 灵活生成全在 4 层锋化、`GCD-050` 23/30 袖剑风暴全在静默风暴在场），值得在 Phase 8 模拟中检验其真实 DPS 净收益。
   - **显式留白覆盖缺口（39.04%）**：主要由多目标终结（`UNCOV-01` 43.2%）、舞外满点带诡谋远影分身（`UNCOV-04` 20.6%）、舞外非连终结满点（20.3%）与舞内多目标低点生成（`UNCOV-02` 12.1%）构成，属于独立日志研究的真实可观测边界。
3. **纪律声明**：本阶段未修改 Phase 4 任何冻结规则或阈值，未调整留出样本清单，未自行合并分支，亦未提前开展 Phase 7/8 任务。
