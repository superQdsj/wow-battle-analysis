# Phase 4 输出理论 ↔ SimC APL 逐条映射与来源隔离表（Phase 7）

> **冻结理论输入**：`research/rotation-policy/policy.json`（`policy_id = trickster-subtlety-rogue-gold-serpent`，`policy_version = 1.0.0`，`freeze_status = frozen`，SHA-256 `4f34c60a5e35208be3360fb9242fa7bd69d8da7f9d53e08f74602b7e58d2ffab`）
> **SimC 锁定环境**：`SimulationCraft 1210-01 for World of Warcraft 12.1.7.71319 Live`（分支 `midnight`，commit `98b7c5e0d0598af4299c36b9dca1d89b25095914`）
> **机器可读映射表**：[`mapping.json`](mapping.json) · **生成器**：[`generate_apl.py`](generate_apl.py)

---

## 一、六类规则来源严格隔离规范

为避免将爆发启动假设、实时状态语义改进、候选集单选落点或兜底策略的收益错误归入「独立日志发现成果」，本阶段为每一条生成的 SimC APL 规则强制标注主来源（`provenance`）与次级元标签（`sub_provenance` / `candidate_resolution`）：

| # | 来源类别（`provenance`） | 归属含义 | 对应 SimC 子列表 | 是否属于 Phase 4 默认冻结实证基线 |
| ---: | --- | --- | --- | --- |
| 1 | `empirical_log` | Phase 4 冻结的 15 条 `core_gcd` 日志实证决策规则（`GCD-010` ~ `GCD-065`） | `actions.p2_research_gcd` | **是**（15 条，其中 `GCD-060` 标为低置信度可独立消融） |
| 2 | `known_mechanic` | Phase 4 的 4 条已知职业机制守卫/硬约束（`MECH-010` ~ `MECH-040`）、`precombat` 机械起手及防能量抢占守卫变量 `research_gcd_covered` | `actions.precombat` / `actions` / SimC 引擎原生校验 | **是**（4 条机械约束） |
| 3 | `realtime_semantic_refinement` | 依 Phase 4 `prefer_exact` 声明的实时状态语义改进（以 `sub_provenance` 显式附加于 `GCD-010/015/020/030/040` 与 `HYP-010`，支持独立切换回日志代理时间条件） | `actions.p2_research_gcd`（次级元标签） | **否（实时映射改进，独立可开关）** |
| 4 | `derived_launch_policy` | 根据 Phase 4 `OBS-BURST-01~03` 推导出的主动爆发启动假设（`CD-010/020/030/035`）以及可选未验证假设（`HYP-010/020/030/040`）；Phase 4 默认全部关闭 | `actions.p1_launch_hyp`（及显式启用时的 `p2_research_gcd`） | **否（默认关闭的 `unverified_hypothesis`）** |
| 5 | `minimal_fallback` | 仅在 Phase 4 理论显式 `abstain` 状态下防卡死的 4 行最小基础兜底（满点 4 层致命一击、满点刺骨、潜行低点暗打、非潜行低点背刺） | `actions.p3_fallback_min` | **否（工程兜底）** |
| 6 | `community_fallback` | SimC 内置 `ActionPriorityLists/default/rogue_subtlety.simc` 的**全部 53 行可执行规则**（零删减、原样保留逻辑），仅通过 `z_comm_*` 子列表前缀隔离挂接 | `actions.z_comm_entry` / `z_comm_build` / `z_comm_cds` / `z_comm_fill` / `z_comm_finish` / `z_comm_item` / `z_comm_race` | **否（社区兜底 / 对照基线）** |

> **关键约束**：Phase 4 默认冻结基线（19 条：`4 known_mechanic + 15 empirical_log`）**不包含任何主动爆发启动规则**。因此本阶段除策略 A（`research_minimal_fallback.simc`）与策略 B（`research_community_fallback.simc`）外，额外提供两个中间对照策略：`research_empirical_only_minimal.simc`（零启动假设 + 最小兜底）与 `research_empirical_community_fallback.simc`（零启动假设 + 社区兜底负责爆发启动与未覆盖态），以彻底隔离 `derived_launch_policy` 与 `empirical_log` 的各自贡献。

---

## 二、Phase 4 全部 27 条规则 ↔ SimC APL 逐条映射表

### A. 已知职业机制守卫与约束（`known_mechanic`，4 条）

| `rule_id` | 优先级 | 规则语义 | SimC 落地与执行方式 | 映射保真度 |
| --- | ---: | --- | --- | --- |
| `MECH-010-BUILD-SCOPE-GUARD` | 1000 | 构筑须含 5 项核心天赋且 `cp_cap == 7` | `generate_apl.py` 在生成前静态核验 `didada_base.simc` 包含全部 5 个 `entry_id:rank`（`112642:1` 深邃诡计、`112610:1` 隐秘诡计、`125619:1` 舞影成双、`137062:1` 诡谋承袭、`117712:1` 致命一击），并在 SimC 运行时核验 `resources_max.combo_points == 7` | `exact` |
| `MECH-020-SHADOWSTRIKE-STEALTH-CONSTRAINT` | 990 | `shadowstrike` 仅在舞/潜行/消失期间可用 | SimC 引擎原生强制检查，同时 APL 条件显式对齐 `buff.shadow_dance.up\|(buff.vanish.up\|buff.stealth.up\|buff.shadowmeld.up)` | `exact`（含开怪潜行对齐说明） |
| `MECH-030-COUP-ESCALATING-CONSTRAINT` | 980 | `coup_de_grace` 需 4 层 `escalating_blade` | SimC 引擎原生强制检查，同时 APL 条件显式写出 `buff.escalating_blade.stack=4` | `exact` |
| `MECH-040-FINISHER-CP-ENERGY-CONSTRAINT` | 970 | 终结技需 `cp>=1`，能量不足在 SimC 中自动等待或降级 | 由 SimC 引擎原生执行动态能耗（含午夜 S2 2pc 背刺 `-10` 能量）；另设 `variable.research_gcd_covered` 防兜底分支在低能量时抢占已命中研究规则的 GCD（可通过 `--guard-fallback off` 关闭对照） | `exact` |

### B. 日志实证核心 GCD 规则（`empirical_log` · `actions.p2_research_gcd`，15 条）

| `rule_id` | 优先级 | 决策输出 | SimC APL 表达式（默认实时模式） | 实时语义改进 / 候选落点标注 |
| --- | ---: | --- | --- | --- |
| `GCD-010-EARLY-DANCE-SECRET` | 100 | `secret_technique` | `secret_technique,if=combo_points=cp_max_spend&buff.shadow_dance.up&buff.ancient_arts.up&buff.shadow_dance.elapsed<=2.7&cooldown.secret_technique.ready` | `buff.shadow_dance.elapsed<=2.7` 双模式共用；`cooldown.secret_technique.ready` 为 `realtime_semantic_refinement`（可切回 `>=18s`） |
| `GCD-015-ANY-DANCE-SECRET-READY` | 95 | `secret_technique` | `secret_technique,if=combo_points=cp_max_spend&buff.shadow_dance.up&buff.ancient_arts.up&cooldown.secret_technique.ready` | `cooldown.secret_technique.ready` 为 `realtime_semantic_refinement`（可切回 `>=25s`） |
| `GCD-020-DANCE-COUP-WITH-ART` | 90 | `coup_de_grace` | `coup_de_grace,if=combo_points=cp_max_spend&buff.shadow_dance.up&buff.ancient_arts.up&buff.escalating_blade.stack=4&!cooldown.secret_technique.ready` | `!cooldown.secret_technique.ready` 为 `realtime_semantic_refinement`（可切回 `<25&(elapsed>2.7\|<16)`） |
| `GCD-030-DANCE-FULL-CP-PREP-AFTER-SECRET` | 85 | `candidate_set`: `[shadowstrike, shuriken_storm]` | ST：`shadowstrike,if=combo_points=cp_max_spend&buff.shadow_dance.up&!buff.ancient_arts.up&buff.shadow_techniques.stack>=5&prev_gcd.1.secret_technique&(time-action.secret_technique.last_used)>0&(time-action.secret_technique.last_used)<=1.6&buff.shadow_dance.remains>=2&active_enemies=1`<br>MT：`shuriken_storm,if=...&active_enemies>=2` | `buff.shadow_dance.remains>=2` 为 `realtime_semantic_refinement_hypothesis`（可切回 `elapsed<6.5`）；ST→`shadowstrike` / MT→`shuriken_storm` 标注为 `candidate_resolution`（非 Phase 4 实证排序） |
| `GCD-035-DANCE-FULL-CP-PREP-EARLY` | 82 | `candidate_set`: `[shadowstrike, shuriken_storm]` | ST：`shadowstrike,if=combo_points=cp_max_spend&buff.shadow_dance.up&!buff.ancient_arts.up&buff.shadow_techniques.stack>=5&buff.shadow_dance.elapsed<3&!(prev_gcd.1.secret_technique&(time-action.secret_technique.last_used)>0&(time-action.secret_technique.last_used)<=1.6)&active_enemies=1`<br>MT：`shuriken_storm,if=...&active_enemies>=2` | `buff.shadow_dance.elapsed<3` 双模式共用；ST→`shadowstrike` / MT→`shuriken_storm` 标注为 `candidate_resolution` |
| `GCD-040-DANCE-SINGLE-EVIS-WITH-ART` | 78 | `eviscerate` | `eviscerate,if=combo_points=cp_max_spend&buff.shadow_dance.up&buff.ancient_arts.up&buff.escalating_blade.stack<4&active_enemies=1&!cooldown.secret_technique.ready` | `active_enemies=1` 为 `observability_upgrade`；`!cooldown.secret_technique.ready` 为 `realtime_semantic_refinement` |
| `GCD-042-DANCE-SINGLE-EVIS-MID-LATE` | 76 | `eviscerate` | `eviscerate,if=combo_points=cp_max_spend&buff.shadow_dance.up&!buff.ancient_arts.up&buff.escalating_blade.stack<4&buff.shadow_dance.elapsed>=3&active_enemies=1&!(prev_gcd.1.secret_technique&...)` | `buff.shadow_dance.elapsed>=3` 双模式共用；`active_enemies=1` 为 `observability_upgrade` |
| `GCD-045-DANCE-LATE-MULTI-FINISHER` | 74 | `candidate_set`: `[eviscerate, black_powder]` | `eviscerate,if=combo_points=cp_max_spend&buff.shadow_dance.up&!buff.ancient_arts.up&buff.escalating_blade.stack<4&buff.shadow_dance.elapsed>=6.5&active_enemies>=2&!(prev_gcd.1.secret_technique&...)` | 单目标不触发；多目标默认落点 `eviscerate` 标注为 `candidate_resolution`（支持 `--gcd045-candidate black_powder` 替换） |
| `GCD-050-STEALTH-SINGLE-SHADOWSTRIKE` | 70 | `shadowstrike` | `shadowstrike,if=combo_points<cp_max_spend&(buff.shadow_dance.up\|(buff.vanish.up\|buff.stealth.up\|buff.shadowmeld.up))&active_enemies=1` | `active_enemies=1` 为 `observability_upgrade`；开怪常规潜行 `buff.stealth.up` 按 `schema.md` 对齐 `vanish_active` |
| `GCD-055-ORDINARY-SINGLE-BACKSTAB` | 66 | `backstab` | `backstab,if=combo_points<cp_max_spend&!buff.shadow_dance.up&(!buff.vanish.up&!buff.stealth.up&!buff.shadowmeld.up)&active_enemies=1` | `active_enemies=1` 为 `observability_upgrade` |
| `GCD-056-ORDINARY-MULTI-SHURIKEN-STORM` | 65 | `shuriken_storm` | `shuriken_storm,if=combo_points<cp_max_spend&!buff.shadow_dance.up&(!buff.vanish.up&!buff.stealth.up&!buff.shadowmeld.up)&active_enemies>=2` | 单目标不触发；`active_enemies>=2` 为 `observability_upgrade` |
| `GCD-060-ORDINARY-FULL-CP-PRIME-EDGE4` | 55 | `backstab` | `backstab,if=combo_points=cp_max_spend&!buff.shadow_dance.up&!buff.shadow_blades.up&(!buff.vanish.up&!buff.stealth.up&!buff.shadowmeld.up)&!buff.ancient_arts.up&buff.escalating_blade.stack=4&active_enemies=1` | 低置信度实证规则，支持 `--gcd060 off` / `--disable-rule` 独立消融 |
| `GCD-062-ORDINARY-FULL-CP-CHAIN-EVIS` | 54 | `eviscerate` | `eviscerate,if=combo_points=cp_max_spend&!buff.shadow_dance.up&!buff.shadow_blades.up&(!buff.vanish.up&!buff.stealth.up&!buff.shadowmeld.up)&!buff.ancient_arts.up&buff.escalating_blade.stack<4&((prev_gcd.1.<fin>&(time-action.<fin>.last_used)>0&(time-action.<fin>.last_used)<=1.6)|...)&active_enemies=1` | 仅对本 APL 中实际实例化的终结技生成 `action.<fin>.last_used` 项，避免 SimC `No expression found` 报错（未实例化技能永不可能为前序动作，语义完全等价） |
| `GCD-064-ORDINARY-FULL-CP-COUP-RECENT-SECRET` | 53 | `coup_de_grace` | `coup_de_grace,if=combo_points=cp_max_spend&!buff.shadow_dance.up&!buff.shadow_blades.up&(!buff.vanish.up&!buff.stealth.up&!buff.shadowmeld.up)&buff.ancient_arts.up&buff.escalating_blade.stack=4&(time-action.secret_technique.last_used)<12&active_enemies=1` | 保持原始研究语义 `secret_since_last_ms < 12000`，不做受急速扭曲的剩余冷却倒减换算 |
| `GCD-065-ORDINARY-FULL-CP-EVIS-RECENT-SECRET` | 52 | `eviscerate` | `eviscerate,if=combo_points=cp_max_spend&!buff.shadow_dance.up&!buff.shadow_blades.up&(!buff.vanish.up&!buff.stealth.up&!buff.shadowmeld.up)&buff.ancient_arts.up&buff.escalating_blade.stack<4&(time-action.secret_technique.last_used)<12&active_enemies=1` | 保持原始研究语义 `secret_since_last_ms < 12000` |

### C. 爆发启动假设（`derived_launch_policy` · `actions.p1_launch_hyp`，Phase 4 默认关闭，4 条）

| `rule_id` | 推导源观察 | 优先级 | SimC APL 表达式 | 转换说明与来源隔离 |
| --- | --- | ---: | --- | --- |
| `CD-010-MAJOR-BURST-SYNC-LAUNCH` | `OBS-BURST-01` | 100 | 3 行同毫秒非 GCD 协同包：<br>1. `shadow_blades,if=!buff.shadow_blades.up&!buff.shadow_dance.up&cooldown.shadow_blades.ready&trinket.1.cooldown.ready&cooldown.secret_technique.ready&cooldown.shadow_dance.charges>=1&combo_points=cp_max_spend&buff.ancient_arts.up`<br>2. `use_item,slot=trinket1,if=buff.shadow_blades.up&buff.shadow_blades.elapsed<=0.12`<br>3. `shadow_dance,if=buff.shadow_blades.up&buff.shadow_blades.elapsed<=0.12&!buff.shadow_dance.up&cooldown.shadow_dance.charges>=1&combo_points=cp_max_spend&buff.ancient_arts.up` | Phase 4 `launch_bundle`（`unordered_window_ms=120`）在 SimC 中因单次非 GCD 施放即改写 `shadow_blades` 状态，故以 `buff.shadow_blades.elapsed<=0.12` 串起第 2、3 步；实测三技能间隔严格 `0ms` |
| `CD-020-MAJOR-SECOND-DANCE-BRIDGE` | `OBS-BURST-02` | 90 | `shadow_dance,if=buff.shadow_blades.up&!buff.shadow_dance.up&cooldown.shadow_dance.charges>=1&buff.shadow_blades.elapsed>0.5&(time-action.shadow_dance.last_used)>=(buff.shadow_blades.elapsed-0.5)&(time-action.shadow_dance.last_used)<=(buff.shadow_blades.elapsed+0.5)` | 精确识别 `dance_index_in_blades==1`（首舞始于刃初 `elapsed≈0`，首舞结束后 `time-last_used ≈ blades.elapsed`，次舞后不成立）；支持 `--double-dance {derived,off,wait_full_cp}` |
| `CD-030-SOLO-DANCE-SECRET-PREPARED` | `OBS-BURST-03` | 80 | `shadow_dance,if=!buff.shadow_dance.up&!buff.shadow_blades.up&!cooldown.shadow_blades.ready&cooldown.shadow_dance.charges>=1&cooldown.secret_technique.ready&combo_points=cp_max_spend&buff.ancient_arts.up` | 忠实按 Phase 4 `!blades_ready` 转换，不偷渡社区 APL 的 `shadow_blades.remains>=25-secret.duration` |
| `CD-035-SOLO-DANCE-SECRET-LOW-CP-PREMED` | `OBS-BURST-03` | 75 | `shadow_dance,if=!buff.shadow_dance.up&!buff.shadow_blades.up&!cooldown.shadow_blades.ready&cooldown.shadow_dance.charges>=1&cooldown.secret_technique.ready&combo_points<=2` | 支持 `--launch-mode derived_prepared_only` 独立关闭以对照满点入舞与低点入舞 |

### D. 其他默认关闭的未验证假设（`unverified_hypothesis`，Phase 8 可按 `rule_id` 显式启用，4 条）

| `rule_id` | 作用域 / 优先级 | SimC 转换状态与近似说明 |
| --- | --- | --- |
| `HYP-010-AFTER-SECRET-EDGE4-FLEX-BUILDER` | `core_gcd` / 86 | 完整映射至 `p2_research_gcd`（位于 `GCD-030` 之前），支持 `--enable-rule HYP-010-...` 并可切换 `shuriken_toss` / `shiv` |
| `HYP-020-DANCE-SINGLE-SILENT-STORM-CANDIDATE` | `core_gcd` / 71 | 完整映射至 `p2_research_gcd`（位于 `GCD-050` 之前），测试单目标舞内静默风暴用 `shuriken_storm` 替代 `shadowstrike` |
| `HYP-030-ORDINARY-HOLD-ART-BEFORE-DANCE` | `core_gcd` / 56 | 近似映射：`next_dance_imminent` 在 Phase 4 无固定公式，此处显式定义为 `cooldown.secret_technique.remains<=3&cooldown.shadow_dance.charges_fractional>=0.85` 并标注 `approximation` |
| `HYP-040-SOLO-DANCE-NO-SECRET-CHARGE-CAP` | `cooldown_launch` / 60 | 完整映射至 `p1_launch_hyp`（`cooldown.shadow_dance.charges>=2`），支持 `--launch-mode derived_with_hyp040` 或 `--enable-rule` |

---

## 三、候选技能集合（`candidate_set`）单目标落地决策依据

Phase 4 刻意不强行规定三条 `candidate_set` 规则在单目标模拟中的单选顺序。本阶段落地如下，并**明确声明新增的技能排序属于 Phase 7 工程落点（`candidate_resolution`），而非 Phase 4 已验证研究结论**：

1. **`GCD-030`（影分身后满点补生成）与 `GCD-035`（其他舞初满点补生成）**：
   - Phase 4 冻结候选集：`[shadowstrike, shuriken_storm]`（动作族：`builder`）。
   - 默认单目标落点：`active_enemies=1` 选用 **`shadowstrike`**，`active_enemies>=2` 选用 **`shuriken_storm`**。
   - 决策依据：与已验证的单目标舞内基础生成规则 `GCD-050`（暗影打击 `147/159 = 92.5%`）保持动作一致；单目标舞内静默风暴打袖剑风暴在 Phase 4 属于默认关闭的未验证假设 `HYP-020`。
   - Phase 8 替换开关：`--gcd030-candidate` / `--gcd035-candidate` 支持 `st_shadowstrike_aoe_storm`、`shadowstrike`、`shuriken_storm`、`silent_storm_shuriken` 四种落点，可在 Phase 8 独立检验候选落点敏感性。
2. **`GCD-045`（舞尾多目标满点终结）**：
   - Phase 4 冻结候选集：`[eviscerate, black_powder]`（动作族：`finisher`）。
   - 默认落点：`eviscerate`（与 `findings.md` 中多目标实录仍以刺骨占多数的观察一致；支持 `--gcd045-candidate black_powder` 替换）。单目标 Patchwerk 基准下该规则零触发。

---

## 四、实时机制映射、近似表达与差异记录

1. **原生复用 SimC 职业机制（不重复实现）**：7 连击点上限（`cp_max_spend=7`）、暗影技巧伪随机叠层与迅影 `+2` 跳层、诡谋承袭回补与暗影克隆、锋化之刃 4 层触发致命一击、侵蚀之影动态急速延长暗影之舞时长、影分身动态急速减冷却、午夜 S2 套装背刺 `-10` 能量均直接由 SimC 引擎计算。
2. **动态急速与时间切分**：
   - 遵循 Phase 4 铁律，**绝不做固定 8s 倒减或固定 25s 倒减换算**；`GCD-010/035/042/045` 直接使用 SimC 原生 `buff.shadow_dance.elapsed`，`GCD-064/065` 直接使用 `time-action.secret_technique.last_used < 12`。
   - `GCD-010/015/020/040` 的 `cooldown.secret_technique.ready` 与 `GCD-030` 的 `buff.shadow_dance.remains>=2` 严格标注为实时语义改进（`realtime_semantic_refinement`），并可通过 `--realtime-secret-ready off` 与 `--realtime-gcd030-remains off` 一键退回日志代理阈值。
3. **超荷连击点（`UNCOV-09`）**：Phase 4 所有满点判定严格基于实际连击点 `cp == cp_cap`（`combo_points=cp_max_spend`），不使用 `effective_combo_points` 或 `buff.supercharge_1.up` 提前终结，以保持与冻结理论 100% 一致（社区兜底分支内部保留其原有的 `buff.supercharge_1.up` 逻辑，但归因计入 `community_fallback`）。
4. **开怪常规潜行对齐**：`schema.md` 将 `vanish_active` 定义为实时 `buff.vanish.up / stealthed.all`。在 SimC Patchwerk `t=0.000s` 开怪时角色处于 `buff.stealth.up`（非舞潜行），映射为 `(buff.vanish.up|buff.stealth.up|buff.shadowmeld.up)`，每场仅在首招（1 次）触发 `GCD-050` 暗影打击，无其他影响。
5. **首次影分身前的 `action.secret_technique.last_used`**：SimC 初始化 `last_used = timespan_t::min()`，故首招影分身前 `time - last_used ≈ +9.22e15s`，使 `<12` 精确为假、`>=18/25` 精确为真，与干净开怪（无近期影分身）语义一致。
6. **防能量抢占守卫（`variable.research_gcd_covered`）**：当某条研究规则（如 `GCD-035` 暗影打击，能耗 50）在逻辑上命中但当前能量仅 36–49 时，若不加守卫，SimC 会跳过该行并落入能耗更低的兜底终结技（如刺骨，能耗 35）。默认启用的 `variable.research_gcd_covered` 仅对兜底入口生效，确保在研究规则覆盖状态下等待回能而非被兜底抢占；可通过 `--guard-fallback off` 关闭以观察自然能量降级。
7. **社区兜底完整保留策略**：`research_community_fallback.simc` 与 `research_empirical_community_fallback.simc` 原封不动保留 SimC `rogue_subtlety.simc` 全部 53 行可执行语句（6 行 `precombat` + 5 行辅助 `variable` + 1 行 `stealth` + 9 行主逻辑 `z_comm_entry` + 5 行 `z_comm_build` + 7 行 `z_comm_cds` + 4 行 `z_comm_fill` + 7 行 `z_comm_finish` + 4 行 `z_comm_item` + 5 行 `z_comm_race`），零删减、零改写社区优先级条件。

---

## 五、Phase 8 消融与替换开关清单（`generate_apl.py`）

| 实验维度 | CLI 开关 | 可选值（首项为默认） | 影响范围 |
| --- | --- | --- | --- |
| 策略预设 | `--strategy` | `community_baseline` / `research_minimal_fallback` / `research_empirical_only_minimal` / `research_community_fallback` / `research_empirical_community_fallback` | 策略矩阵与兜底类型 |
| 满点补生成 | `--full-cp-prep` | `on` / `after_secret_only` / `off` / `always_prep` | `GCD-030`、`GCD-035` 启停与替换 |
| 满点补生成候选落点 | `--gcd030-candidate` / `--gcd035-candidate` | `st_shadowstrike_aoe_storm` / `shadowstrike` / `shuriken_storm` / `silent_storm_shuriken` | `GCD-030/035` 候选集单选落点 |
| 影分身优先级 | `--secret-priority` | `default` / `below_coup` / `early_only` / `off` | `GCD-010`、`GCD-015`、`GCD-020` 相对排序与启停 |
| 双舞及资源准备 | `--double-dance` | `derived` / `off` / `wait_full_cp` | `CD-020` 启停与满点等待变体 |
| 低置信度规则 `GCD-060` | `--gcd060` | `on` / `off` | `GCD-060-ORDINARY-FULL-CP-PRIME-EDGE4` |
| 爆发启动假设 | `--launch-mode` | `derived_all` / `derived_prepared_only` / `derived_with_hyp040` / `none` | `CD-010/020/030/035`、`HYP-040` |
| 实时语义改进（影分身就绪） | `--realtime-secret-ready` | `on` / `off` | `GCD-010/015/020/040` 实时就绪 vs 历史间隔代理 |
| 实时语义改进（舞余量阈值） | `--realtime-gcd030-remains` | `on` / `off` | `GCD-030`/`HYP-010` `remains>=2` vs `elapsed<6.5` |
| 单条规则精确开关 | `--enable-rule` / `--disable-rule` | 任意 Phase 4 `rule_id`（可重复指定） | 任意决策规则（含 `HYP-010/020/030/040`） |
| 兜底防抢占守卫 | `--guard-fallback` | `on` / `off` | `variable.research_gcd_covered` 能量等待 vs 自然降级 |
| 多目标终结候选落点 | `--gcd045-candidate` | `eviscerate` / `black_powder` | `GCD-045` 候选集落点 |
