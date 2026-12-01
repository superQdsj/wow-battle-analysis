# Phase 23 进度与验收记录

分支：`phase23-cleanup`（基线 `main` / `phase22-engine` = `9ea4b3f`）  
收口总表：[docs/phase15-issue-tracker.md](../../docs/phase15-issue-tracker.md)

---

## 一、基线核对

- 基线提交：`9ea4b3f`（已包含 Phase 22 `phase22-engine` 全部修复）。
- 开工前 `make accept`：98 run, 0 failed, 0 errors, 0 skipped；`regress --strict` 10/10 ok（含 `cache` 指纹 `1621cb46…`）。

---

## 二、四项重点问题核实与修复记录

| 编号 | 核实结论 | 实际修改 | 验证结果 |
| :--- | :--- | :--- | :--- |
| **`ISS-001`** | **部分存在**：`survival.py` 已在 Phase 18/22 处理死亡同毫秒 `removebuff`（`snapshot_after_removal`），但 `analyzer.py` L197 与 `replay.py` L168 仍仅调用 `buffs.covers()`，导致 `team-01/2143/quake` R1 致死命中漏记 `1966`（佯攻）与 `157128`（Saved by the Light）。同时全缓存扫描检出多起非致死伤害在 `157128` 移除后 1–10ms 命中，不能无条件推广宽限。 | `events.py` 新增 `has_target_hp`、`is_lethal_damage`；`buffs.py` 新增 `covers_damage(..., lethal=False)`（仅致死事件适用 10ms 死亡剥离宽限）；`analyzer.py`、`replay.py`、`survival.py` 统一改用 `covers_damage`。 | 新增构造单测（致死含快照、非致死含快照、致死无快照、`cheat_death_trigger`）及 `team-01/2143/quake` 实测对照均通过。 |
| **`ISS-007`** | **部分存在**：`analyzer.py` L236 使用 `[-10s, +5s]` 宽窗且未跨机制去重；`matrix()` 在玩家本轮未受击（`first is None`）时仍渲染个人 `recovery` 治疗，导致 `team-01/2140/sever R2` 未中斧元素萨输出 `自然守护者 522,090`。 | `analyzer.matrix()` 仅在 `first is not None` 时渲染个人恢复，并在矩阵表头及 `evidence.json` `rules.healWindowPolicy` 明示 `[-10s, +5s]` 重叠上下文窗口径；`skills.py` 与 `knowledge/dungeon-skills.json#/verifiedSkillNotes/31616` 明示自然守护者仅在受击存活后触发、不能防单发秒杀；不开发通用治疗归因引擎。 | 单测验证 `team-01/2140/sever` `matrix.md` 表格行不再出现 `自然守护者` 且保留边界说明。 |
| **`ISS-010`** | **入口残留过时标签**：Phase 20/22 已证实 `5277`（闪避）对非平砍 Boss 技能 0 闪避、在 `2139 Gust` 与 `2143 Gilded` 魔法 AoE 样本中观测到中位 20.0% 条件性减伤，但 `skills.py` L20、`guide_input.py` L24、`docs/architecture.md` L74 仍写为“仅时间重叠”。 | 更新 `skills.py`、`guide_input.py`、`docs/architecture.md`、`knowledge/dungeon-skills.json#/verifiedSkillNotes/5277`，明确区分物理闪避基础属性、特定样本条件性减伤、缺 `CombatantInfo` 未证实天赋来源；`mitigation_probe.py` 通过 `PHASE22_ROLE_SNAPSHOT` 保持冻结 `mitigation-probe.json` 零改动。 | 单测校验标签与 `verifiedSkillNotes`；`phase22_mitigation_probe` 回归逐字节 `ok`。 |
| **`ISS-012`** | **明确存在**：原始缓存核实 `386208`（队列 88 笔精确 15.0%）与 `206967`（队列 124 笔，低血量 ≤35%）均为 WCL 以 `absorbed` 记录的百分比减伤，但 `skills.py` 将 `386208` 放入 `SPOTLIGHT_ABSORBS` 且未在 `ABSORB_LABELS` 覆盖，导致 `matrix.md` 误标为 `实吸`。 | `skills.py` 新增 `PERCENT_DR_ABSORBS`、`absorb_kind()` 与 `ABSORB_LABELS`（`百分比减伤(日志记为吸收)`）；`analyzer.py` 非 legacy `wave['absorbs']` 新增 `absorbKind`；`knowledge/dungeon-skills.json` 补录说明（并修正 L302 死链）；不重构 `rawDamage`。 | 单测验证 `absorb_kind()` 及 `team-01/2140/sever` `matrix.md` 与 `evidence.json`。 |

---

## 三、其余 Issue 收口、历史攻略隔离与防误用边界

- **同步已有研究成果（`SUPERSEDED`）**：`ISS-002`、`ISS-003`、`ISS-005`、`ISS-006`、`ISS-017` 收口至 `docs/phase15-issue-tracker.md`，明确各自的证据边界。
- **隔离历史攻略（`DO_NOT_USE`）**：`ISS-004`、`ISS-008`、`ISS-011`、`ISS-013`、`ISS-020`、`ISS-022`；不重写 `guides/phase14/`，在 `guides/README.md`、`guides/phase14/README.md`、`guides/phase20/advanced-subtlety-rogue.md`、`CLAUDE.md`、`README.md` 统一标记 `guides/phase14/` 为 `Deprecated / DO_NOT_USE`，并取消 Phase 15 历史阻断项对继续开发的全局阻断作用。
- **暂不处理（`DEFERRED`）**：`ISS-009`、`ISS-014`、`ISS-015`、`ISS-016`、`ISS-018`、`ISS-019`、`ISS-021`、`ISS-023`；在 `dungeon_cohort.py` 输出的 `cohort-summary.json` 新增 `dataScope` 节点，并在 `docs/architecture.md` 新增“明确不支持 / 暂不提供的能力边界”小节。

---

## 四、Golden 差异与验收记录

- **更新 `tests/golden/pipelines.json` 前回归结果**：`cache`、`phase16_drain_fluids`、`phase19_experiment`、`phase19_guide_input`、`phase20_evidence`、`phase22_mitigation_probe`、`phase22_issue_evidence` 全部 `ok`（7 ok）；仅三条生产流水线因本次语义修复发生变化：
  - `main`：7 个文件变化（`guide-input.md` 闪避口径文案 + `team-02/05/07/08/09/10` `matrix.md` 防御姿态标签）；`statistics.json`、`regression.json`（Phase 9 80ms 冻结基线）、`evidence.json` 零改动。
  - `dungeon` / `dungeon_cohort`：变化严格限于 `rules.healWindowMs`/`healWindowPolicy`、`absorbKind`、`matrix.md` 表头/未受击恢复/防御姿态标签、`team-01/2143/quake` 致死覆盖与 `cohort-summary.json` `dataScope`。
- **更新 golden 后最终验收**：
  - `make accept`：`104 run, 0 failed, 0 errors, 0 skipped`；`regress --strict` 10/10 `ok`（含 `cache` 指纹校验与全部 6 项研究复现）。
  - Phase 18 脚本复跑（`experiment_council_deaths.py`、`experiment_dazar_deaths.py`）与 `research/phase15/`、`research/phase22/mitigation-probe.json`、`knowledge/phase9-baseline.json` 均保持零差异。
