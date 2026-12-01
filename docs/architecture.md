# 架构

## 数据流

```
WCL v2 API ──collector──▶ data/wcl/<pull>/（五类事件流分页 + fights + master-data）
                               │  read_sample / read_window_pages：校验报告、战斗、Boss 尝试与分页
                               ▼
                    events.Pull（队伍/专精/派系/窗口）+ buffs（显式边界区间）
                               │
knowledge/encounters.json ─▶ analyzer.analyze(loaded, encounter, rule, skill_config=...)
knowledge/dungeon-*.json        机制施法 → 伤害分段 → 逐人命中、吸收、派系校验、Buff 边界、施法关联
battle_analysis/skills.py       可选：responses（响应候选）、lifecycle（轮次生命周期）、
  (不可变 SkillConfig)                damage_done（返伤证据）、mitigation（Buff 组合减伤反推）
                               ▼
               ┌───────────────┼──────────────────────────┐
        pipeline.process   dungeon.run              dungeon_cohort.run
        （main.py）        经 replay 共享逐 Boss    经 replay 共享逐 Boss
        aggregator 汇总    四 Boss × 全机制         五队 × 四 Boss
        validator 冻结回归 allocation 资源竞争      + survival 生存
        skill_review 队列  transition Boss 间用技   + cooldown 冷却可用性
        guide_input.md     guide-input.md           cohort-summary.json
                               ▼
                 AI 攻略生成 → 独立审核 / 盲测（guides/、research/）
```

每条证据都带 `文件名#JSON Pointer` 形式的 `ref`，以对应原始缓存目录为基准。`validator.verify_references` 在写出前逐条回查原始页，引用不能解析即失败。

## 模块

| 模块 | 职责 |
| --- | --- |
| `paths` | 仓库、`knowledge/`、`cohorts/`、数据根目录的唯一入口；旧路径解析 |
| `collector` | WCL GraphQL 查询、分页采集、缓存发布（先暂存后重命名）、`read_sample` 读取校验、`read_window_pages` 窗口分页读取、`choose_pull` 选择 Boss 尝试 |
| `events` | 统一单场拉怪视图 `Pull`（队伍/专精/派系位掩码 `schools`/Boss 窗口/时间偏移）、通用事件选择与分批（`select`、`hit_batches`、`hit_amount`）、目标生命与致死判定（`has_target_hp`、`is_lethal_damage`）（Phase 22–23） |
| `buffs` | Buff 区间重建与显式观测边界（`applied`/`active_before_observation`、`removed`/`no_removal_observed`）、覆盖判定 `covers` / `covers_damage`（仅致死事件适用死亡剥离宽限）、`first_evidence` 闭区间策略；要求输入按时间戳非递减排序（Phase 22–23） |
| `mechanics` | 读取并校验 `knowledge/encounters.json`，按名称或施法、伤害 ID 选机制，解析来源 NPC 与目标 |
| `analyzer` | 核心：伤害分段（`waves_from_events`）、吸收匹配与 `absorbKind` 分类、施法关联（经 `SkillConfig` 策略）、派系不匹配记录（`schoolMismatch`）、致死 Buff 覆盖、轮次生命周期（`round_lifecycle`）、`[-10s, +5s]` 治疗上下文窗（`matrix` 仅对受击玩家渲染个人恢复）、矩阵渲染 |
| `skills` | 不可变 `SkillConfig`（`BASE` 及历史只读视图）：光环、施法映射、恢复/支援类、派系限制（`school_limits`、`inherited_school_abilities`）、百分比减伤归类（`absorb_kind`）、施法关联窗口与任意来源光环（`cast_link_ms`、`any_source_auras`）；支持 `extend()` 与 `from_json()` 从 `knowledge/` 扩展 |
| `replay` | 逐 Boss 机制重放公共层（`engine_rule`、`analyze_mechanic`、`allocation`、`anomalies`、`replay_boss`），由 `dungeon` 与 `dungeon_cohort` 共同调用（Phase 22） |
| `mitigation` | 基于 Buff 组合签名的条件减伤反推（`observed_mitigation`、`group_by_signature`、`paired_estimates`、`summarize`），零职业/Boss/技能硬编码；对零残余伤害基线返回 `None` 避免除零（Phase 22） |
| `responses` | 以施法计时的响应候选，独立于伤害覆盖（Phase 16） |
| `damage_done` | 按需补采 DamageDone 窗口并缓存，关联返伤类正向证据（Phase 16） |
| `survival` | 致死伤害、免死触发、战复（Phase 18；Phase 22 改为显式传入 `skill_config` 并复用 `buffs`） |
| `cooldown` | 固定间隔下的冷却可用性评估，区分观察、条件推算与未知（Phase 19） |
| `aggregator` | 黄金巨蛇队列的逐轮汇总、盗贼与治疗时点、施法角色分类 |
| `cohort` | 冻结清单读取、榜单发现、阵容校验 |
| `skill_review` | 从机制附近事件生成技能审核候选与队列 |
| `validator` | 引用回查、伤害对账、Phase 9 冻结指纹比对 |
| `guide_input` | 渲染可直接交给 AI 的攻略输入 Markdown |
| `pipeline` | `main.py` 的编排：采集 → 分析 → 校验 → 写出 |
| `dungeon` | 四 Boss 全机制流水线（原 `phase13/run.py`，经 `replay` 执行逐 Boss 重放） |
| `dungeon_cohort` | 五队完整通关汇总（原 `phase14/analyze_cohort.py`，经 `replay` 执行逐 Boss 重放） |

## 引擎能力清单

| 能力 | 模块 / 入口 | 知识输入 | 真实调用方 | 证据性质 |
| --- | --- | --- | --- | --- |
| 机制分段、伤害/吸收对账与 Buff 覆盖（含观测边界与派系校验） | `analyzer.analyze`、`buffs`、`events` | `knowledge/encounters.json`、`knowledge/dungeon-*.json`、`skills.SkillConfig` | `pipeline`、`dungeon`、`dungeon_cohort`、`research/phase22/issue_evidence.py` | 现场观察（带原始 `ref`） |
| 多跳伤害生命周期与击杀截断识别 | `analyzer.round_lifecycle` | `knowledge/dungeon-mechanics.json`（`lifecycle` 配置） | `replay`（`dungeon`/`dungeon_cohort`）、`research/phase22/issue_evidence.py` | 现场观察 + 击杀前应出跳数对照 |
| 独立于伤害覆盖的响应施法候选 | `responses.analyze` | `knowledge/dungeon-mechanics.json`（`responseAnalysis`） | `replay`、`research/phase16/drain_fluids/run.py`、`research/phase22/issue_evidence.py` | 现场观察（记录时点与目标，不直接断定取消） |
| DamageDone 返伤正向证据 | `damage_done` | `knowledge/dungeon-mechanics.json` | `replay`、`research/phase19/verify_spell_reflection.py` | 现场观察 |
| 致死、免死与战复生存分析 | `survival.analyze_survival` | `skills.SkillConfig` | `dungeon_cohort`、`research/phase18/` | 现场观察 |
| 固定间隔冷却可用性评估 | `cooldown` | `knowledge/dungeon-skills.json`（名义冷却） | `replay.allocation`、`dungeon_cohort`、`research/phase19/` | 区分观察、条件推算与未知 |
| 逐 Boss 重放与技能资源竞争分配 | `replay.replay_boss`、`replay.allocation` | `knowledge/dungeon-mechanics.json`、`knowledge/dungeon-skills.json` | `dungeon`、`dungeon_cohort` | 现场观察 + 条件推算 |
| Buff 组合实际减伤反推 | `mitigation` | 调用方分层与 `knowledge/dungeon-skills.json#/mitigationProbe` | `research/phase20/run_analysis.py`、`research/phase22/mitigation_probe.py` | 条件推算（假设未标注修正量在配对组间一致） |

> 仍留在 `research/phase20/` 未进入正式引擎的专职分析：敏锐盗贼技能序列/槽位比较、嗜血与爆发窗口对齐（仅单一专精调用方，不满足 Phase 22 双调用方提取规则）。

## 统计口径（main.py）

- 黄金巨蛇的分段窗口从段内第一笔伤害起算。吸收按攻击者、受击者、伤害技能与时间差匹配，要求候选伤害唯一。分段容差与吸收容差各为 100 ms；其他机制沿用各自配置。
- `regression.json` 用 80 ms 旧口径重放十场冻结队列，与 `knowledge/phase9-baseline.json` 的逐场、逐轮、逐次施法指纹比对，再列出 100 ms 口径的字段差异。
- 盗贼时点以本人该轮首笔已记录伤害为零点。同队、同轮、同技能最早的施法记为首次记录。后续施法需要唯一关联 Buff，且有证据表明覆盖延伸到更晚的段，才记为补覆盖；其余记为待确认。闪避（`5277`）基础属性为物理闪避（非平砍 Boss 技能观测为 0 闪避），样本对魔法 AoE 观测到条件性减伤（约 20% 中位，天赋来源缺 `CombatantInfo` 未证实），不可当作无条件固定减伤或替代斗篷。
- 技能审核从机制附近施法、伤害窗口内 Buff 事件及机制实吸提取候选，首次出现为 `pending`。`--skill-reviews` 提供审核 JSON（按技能 ID 记录 `status`、`note` 和带 `code`、`fight`、`ref` 的 `sources`），状态为 `observed_only`、`reviewed_non_defensive`、`reviewed_defensive`。确认归因规则后更新 `skills.py` 并重跑。

## 产物（main.py）

| 文件 | 内容 |
| --- | --- |
| `guide-input.md` | 可直接交给 AI 的攻略资料：逐轮时钟、覆盖、施法分布与骑士排班 |
| `statistics.json` | 逐场、逐轮统计，逐次施法、Buff 证据与分布 |
| `team-*/matrix.md`、`team-*/evidence.json` | 全队矩阵及逐条证据 |
| `sample-index.json` | 队号、战斗、Boss 尝试、原始缓存目录与分析文件 |
| `anomalies.json` | 事件对账、引用校验、异常段数、未匹配事件与未分类实吸 |
| `skill-review.json` | 审核候选、观察类型、队伍和原始事件 |
| `regression.json` | 80 ms 控制组核对及 100 ms 口径的字段差异 |

## Arc Lightning 返伤证据

`dungeon` 与 `dungeon_cohort` 在 Arc Lightning 候选下提供 `damageDoneEvidence`，按报告、战斗、日志修订、施法者和时间窗口缓存于 `--damage-done-cache`（默认 `data/wcl`）。默认只读缓存；提供 WCL 凭据并加 `--collect-damage-done` 才查询缺失窗口。同一事件匹配多个候选时记入 `ambiguousEvents`。没有唯一返伤证据时技能结果仍待确认。

## 明确不支持 / 暂不提供的能力边界（Phase 23 收口）

- **通用治疗因果归因引擎（ISS-007）**：`evidence.json` 中的 `heals` 仅为 `[-10s, +5s]` 宽时序上下文窗，跨机制重叠且未去重；不得跨机制相加计触发。
- **完整血 DK / 坦克承伤与耗盾模型（ISS-015）**：生产流水线聚焦目录机制，排除 `abilityGameID=1` 近战平砍，未提取符能与骨盾层数；不得将目录机制统计表述为完整坦克承伤或血盾消耗。
- **缺失 WCL API 事件流（ISS-018）**：缓存不含 `Interrupts`、`Dispels`、`Debuffs`、`CombatantInfo`、`Deaths`，不得将未经验证的打断归属、驱散、Debuff/流血清除或天赋来源当作事实。
- **副本机制目录完整覆盖（ISS-009）**与 **80ms / 100ms 容差统一（ISS-019）**：机制目录按未来攻略产品需求维护；分段与吸收匹配容差保持现有口径。
- **全队跨 Boss 转场缓存（ISS-021）**：除 `team-01` 外暂不补采 `team-02..05` 转场窗口。

## 已知技术债

- `aggregator`、`cohort`、`guide_input` 中仍有针对黄金巨蛇、神圣骑士与敏锐盗贼的专用规则（保持不动以维护 Phase 9 基线）。
- `skills.py` 中的基础技能表（`BASE` 常量字典）仍以 Python 常量定义，尚未整体迁入 `knowledge/` JSON（Phase 22 已将原运行时 `.update()` 的 Phase 13 补充项、分配规则与派系限制迁入 `knowledge/dungeon-skills.json`）。
- `buffs.buff_intervals(..., key=('targetID', 'abilityGameID'))` 合并来源模式在多来源同种 Buff 重叠时会在首个 `removebuff` 处提前截断区间（保留仅用于 Phase 20 兼容；通用调用方应使用默认的 `DEFAULT_KEY`）。
- ISS-019 容差口径（Spit Gold、Arc Lightning、Hunting Leap 的 80ms vs 100ms 分段差异）已量化，Phase 23 决定保持现有口径、延期处理。
- 原始缓存不含 debuff 事件流，依赖 debuff 的核验（如达萨 BoP 是否清除流血）受数据范围限制无法直接证明。
- Phase 17/18 研究脚本仍采用就地写回模式，尚未改造为 `--output` 接入 `tools/regress.py`。
