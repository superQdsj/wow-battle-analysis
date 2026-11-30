# 架构

## 数据流

```
WCL v2 API ──collector──▶ data/wcl/<pull>/（五类事件流分页 + fights + master-data）
                               │  read_sample：校验报告、战斗、Boss 尝试、分页游标与日志修订
                               ▼
knowledge/encounters.json ─▶ analyzer.analyze(loaded, encounter, rule)
knowledge/dungeon-*.json        机制施法 → 伤害分段 → 逐人命中、吸收、Buff 覆盖、施法关联
battle_analysis/skills.py       可选：responses（响应候选）、lifecycle（轮次生命周期）、damage_done（返伤证据）
                               ▼
               ┌───────────────┼──────────────────────────┐
        pipeline.process   dungeon.run              dungeon_cohort.run
        （main.py）        四 Boss × 全机制          五队 × 四 Boss
        aggregator 汇总     allocation 资源竞争       + survival 生存
        validator 冻结回归  transition Boss 间用技    + cooldown 冷却可用性
        skill_review 队列   技能审核队列              cohort-summary.json
        guide_input.md      guide-input.md
                               ▼
                 AI 攻略生成 → 独立审核 / 盲测（guides/、research/）
```

每条证据都带 `文件名#JSON Pointer` 形式的 `ref`，以对应原始缓存目录为基准。`validator.verify_references` 在写出前逐条回查原始页，引用不能解析即失败。

## 模块

| 模块 | 职责 |
| --- | --- |
| `paths` | 仓库、`knowledge/`、`cohorts/`、数据根目录的唯一入口；旧路径解析 |
| `collector` | WCL GraphQL 查询、分页采集、缓存发布（先暂存后重命名）、`read_sample` 读取校验、`choose_pull` 选择 Boss 尝试 |
| `mechanics` | 读取并校验 `knowledge/encounters.json`，按名称或施法、伤害 ID 选机制，解析来源 NPC 与目标 |
| `analyzer` | 核心：伤害分段（`waves_from_events`）、Buff 区间、吸收匹配、施法关联、轮次生命周期、矩阵渲染 |
| `skills` | 已审核的技能规则：光环、施法到光环或治疗的映射、恢复类、支援类、角色排序 |
| `responses` | 以施法计时的响应候选，独立于伤害覆盖（Phase 16） |
| `damage_done` | 按需补采 DamageDone 窗口并缓存，关联返伤类正向证据（Phase 16） |
| `survival` | 致死伤害、免死触发、战复（Phase 18） |
| `cooldown` | 固定间隔下的冷却可用性评估，区分观察、条件推算与未知（Phase 19） |
| `aggregator` | 黄金巨蛇队列的逐轮汇总、盗贼与治疗时点、施法角色分类 |
| `cohort` | 冻结清单读取、榜单发现、阵容校验 |
| `skill_review` | 从机制附近事件生成技能审核候选与队列 |
| `validator` | 引用回查、伤害对账、Phase 9 冻结指纹比对 |
| `guide_input` | 渲染可直接交给 AI 的攻略输入 Markdown |
| `pipeline` | `main.py` 的编排：采集 → 分析 → 校验 → 写出 |
| `dungeon` | 四 Boss 全机制流水线（原 `phase13/run.py`） |
| `dungeon_cohort` | 五队完整通关汇总（原 `phase14/analyze_cohort.py`） |

## 统计口径（main.py）

- 黄金巨蛇的分段窗口从段内第一笔伤害起算。吸收按攻击者、受击者、伤害技能与时间差匹配，要求候选伤害唯一。分段容差与吸收容差各为 100 ms；其他机制沿用各自配置。
- `regression.json` 用 80 ms 旧口径重放十场冻结队列，与 `knowledge/phase9-baseline.json` 的逐场、逐轮、逐次施法指纹比对，再列出 100 ms 口径的字段差异。
- 盗贼时点以本人该轮首笔已记录伤害为零点。同队、同轮、同技能最早的施法记为首次记录。后续施法需要唯一关联 Buff，且有证据表明覆盖延伸到更晚的段，才记为补覆盖；其余记为待确认。闪避的覆盖仅表示时间重叠。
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

## 已知技术债

- `dungeon.run` 与 `dungeon_cohort.run` 在运行时向 `skills.AURAS`、`CAST_TO_AURA`、`RECOVERY` 写入 Phase 13 审核结论（全局可变状态）。测试用 `patch.object` 隔离。改为显式参数会改变调用约定，留待后续阶段。
- `dungeon_cohort` 以 `p13` 别名复用 `dungeon` 的函数，两者共享大量逐 Boss 逻辑，可抽取公共层。
- `aggregator`、`cohort` 中仍有针对黄金巨蛇、神圣骑士与敏锐盗贼的专用规则。
