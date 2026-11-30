# Phase 22 进度与验收记录

分支：`phase22-engine`（基线 `main` = `e77e8b4`）  
对照文档：[task.md](task.md)

---

## 一、工作内容（对照 task.md 第 3 节）

### 3.1 基础统一（必须完成）

| 项目 | 状态 | 提交 | 说明 |
| --- | --- | --- | --- |
| 1. 消除技能配置的全局可变状态：配置作为显式参数或不可变对象传入，补充项移入 `knowledge/` | **已完成** | `8e3bd77`、`f87a74b`、`90dfc8b`、`5290980` | `skills.SkillConfig` 不可变对象 + `skills.BASE` 只读视图；`analyzer`/`survival`/`replay` 显式传参；Phase 13 补充项、分配规则、派系限制迁入 `knowledge/dungeon-skills.json`；`link_cast_to_interval` 窗口与任意来源规则迁入 `SkillConfig.cast_link_ms` / `any_source_auras`，并完善 `extend()` / `from_json()` 支持与单测 |
| 2. 解除 `dungeon_cohort` 对 `dungeon` 内部函数的依赖，公共逻辑提取到职责明确的模块 | **已完成** | `8e3bd77` | 抽取 `battle_analysis/replay.py`，`dungeon` 与 `dungeon_cohort` 共同调用，彻底移除 `import dungeon as p13` |
| 3. 统一原始事件读取、事件处理与战斗窗口管理 | **已完成** | `8e3bd77`、`f87a74b` | 新增 `battle_analysis/events.py`（`Pull` 视图、派系映射 `schools`、`select`、`hit_batches`、`hit_amount`）；`collector.read_window_pages` 统一分页窗口读取（替代 `dungeon.transition` 与 `research/phase19/experiment.py` 重复实现） |
| 4. 统一 Buff 区间处理：显式表达观测边界、战斗截断与未知状态 | **已完成** | `8e3bd77`、`3ef0e6d`、`eeb572c` | 新增 `battle_analysis/buffs.py` 统一引擎、`survival` 与 Phase 20 的区间构建与覆盖判定；`3ef0e6d` 在非 legacy 引擎输出中显式写出 `boundary: {start, end}`；`eeb572c` 强制时间戳非递减排序契约并测试/明示不同来源同种 Buff 重叠与移除限制 |

### 3.2 历史能力沉淀（按条件选做：至少两个真实调用方）

| 候选能力 | 状态 | 提交 | 说明 / 原因 |
| --- | --- | --- | --- |
| 1. 基于 Buff 组合的实际减伤反推 | **已完成** | `f67d441`、`5290980`、`90d7586` | 抽取为 `battle_analysis/mitigation.py`（无职业/Boss/技能硬编码；`5290980` 加固除零与不可估计基线处理）。双调用方：`research/phase20/run_analysis.py`（发现 1，输出逐字节一致）与 `research/phase22/mitigation_probe.py`（26 场缓存、全已审核光环、全专精，按 `(pull, player, ability, source)` 分层配对并明确适用条件，接入 `regress.py`） |
| 2. 技能序列识别与技能槽位比较 | **不做** | — | 仅 `research/phase20/run_analysis.py` 用于敏锐盗贼输出循环槽位分析，无第二个非敏锐盗贼或跨 Boss 的真实调用方，不满足双调用方规则，保留在 `research/phase20/` |
| 3. 多跳伤害机制的提前中止与截断识别 | **不做** | — | Phase 17 已在 `battle_analysis/analyzer.py` 提供 `round_lifecycle`（`truncatedByPullEnd`、预期/实际跳数、逐人命中），`dungeon`、`dungeon_cohort` 与 `issue_evidence.py`（ISS-002）均已直接复用，无需重复新建模块 |
| 4. 多技能时间对齐与爆发窗口分析 | **不做** | — | 仅 `research/phase20/run_analysis.py` 用于敏锐盗贼嗜血/爆发对齐，暂无第二个真实调用方，不满足双调用方规则，保留在 `research/phase20/` |

---

## 二、Phase 15 审计问题实际解决程度（对照 task.md 第 5 节）

> **重要区分**：本阶段目标是以生产模块产出可追溯的结构化证据（[issue_evidence.py](issue_evidence.py) → [issue-evidence.json](issue-evidence.json)，纳入 `phase22_issue_evidence` 回归），不改写任何攻略（留待 Phase 23）。**生成结构化证据不等同于审计问题已关闭**，各问题实际状态如下：

| 问题 | 结构化证据 | 引擎侧改动 | 实际解决程度与未闭合部分 | 相关提交 |
| --- | --- | --- | --- | --- |
| **ISS-005（P0）**：保护祝福（1022）归因错误，达萨 4 次 BoP 遗漏 | 已产出（13 段 BoP 区间逐击派系：物理 26/26 零伤，非物理 0/19；6 处队列 player-round 迁出；达萨 4 次 BoP 施法 `ref`） | **已修正**跨派系误覆盖（`SkillConfig.school_limits`），非物理命中不再计入覆盖并保留 `schoolMismatch` | **引擎归因已修正，问题部分解决（未完全关闭）**：(1) 达萨 4 次 BoP “是否清除流血”因原始缓存不含 debuff 流**无法验证**；(2) 攻略修订留待 Phase 23 | `f87a74b`、`d058129` |
| **ISS-002（P0）**：达萨 Gilded Destruction R6 截断被当作整轮 | 已产出（25 轮中识别 2 轮击杀截断；对比击杀前应出跳数，将 7 次完整轮斗篷规避与 `team-04 R6` 1/1 应出跳区分） | **无新增改动**（直接复用 Phase 17 `analyzer.round_lifecycle`） | **引擎能力已就绪且证据完备，攻略层未关闭**：待 Phase 23 据证据修订攻略表述 | `d058129` |
| **ISS-003（P0）**：引擎只关联有伤害命中的 Buff，漏掉 Drain Fluids 取消与隐遁、消失消冲锋 | 已产出（Drain Fluids 12/12 单跳轮有目标自身施法，24 四跳轮无，1 截断单跳轮；Barrel Through 5 零命中轮中 2 次出现消失/隐遁，命中轮 0 次） | **已补齐** Barrel Through 的 `responseAnalysis` 配置（`knowledge/dungeon-mechanics.json`） | **引擎观测能力已补齐，问题部分解决（未完全关闭）**：(1) Barrel Through 消失/隐遁的时点记录仅表明“与取消一致”，**未直接证明**因果取消；(2) 攻略修订留待 Phase 23 | `4e09766`、`d058129` |
| **ISS-019（P2）**：80ms 与 100ms 分段、吸收匹配容差不统一 | 已产出（核实 Gilded 已为 250ms；量化 Spit Gold 6→5、Arc Lightning 2→1、Hunting Leap 8→5 在 80ms vs 100ms 下的拆分差异） | **未改动**（刻意保持现有口径，未修改任何容差） | **未解决（仅完成现状核实与差异量化）**：是否统一容差涉及语义与攻略口径变更，留待 Phase 23 评审决策 | `d058129` |

---

## 三、Golden 基准（`tests/golden/pipelines.json`）变更汇总

严格遵守 `task.md` 第 4 节“纯重构与语义修正分开”原则：

- **纯重构与加固提交（`tests/golden/pipelines.json` 0 改动）**：
  - `8e3bd77`（引擎基础统一：`SkillConfig`、`events`、`buffs`、`replay`、`read_window_pages`）
  - `f67d441`（抽取 `battle_analysis/mitigation.py` 与 `mitigation_probe`）
  - `90dfc8b`（`link_cast_to_interval` 去硬编码迁入 `SkillConfig`）
  - `5290980`（`mitigation` 除零保护 + `SkillConfig.extend`/`from_json` 补齐）
  - `eeb572c`（`buff_intervals` 排序契约与重叠测试）
  - `90d7586`（`mitigation_probe` 按 `(player, ability, source)` 分层与适用条件）
- **语义修正提交（仅 3 次更新 golden；`main` 流水线与全部历史研究复现均 0 改动）**：

| 提交 | 类型与原因 | `main` 变更文件数 | `dungeon` 变更文件数 | `dungeon_cohort` 变更文件数 | 影响范围 |
| --- | --- | --- | --- | --- | --- |
| `f87a74b` | 语义修正：派系限制光环覆盖（BoP 1022，ISS-005） | 0 | 0 | 17 | 仅影响 6 处队列 player-round（team-02 Gust/Spit R1、team-04 Gust/Spit R8 & Gilded R4、team-05 Arc R5）：BoP 移出非物理覆盖并记入 `schoolMismatch`，3 处 `sharedCasts -1`，`survival.json` 无变化 |
| `3ef0e6d` | 语义增强：Buff 观测边界显式化（task 3.1.4） | 0 | 27 | 65 | 纯新增字段：非 legacy 输出的 `incoming` / `uncertainAuras` 新增 `boundary: {start, end}`（`dungeon` +2,158 处、`dungeon_cohort` +5,589 处），其余字段无变化 |
| `4e09766` | 语义增强：Barrel Through 响应候选（ISS-003） | 0 | 5 | 11 | 纯新增字段：仅 `2140/barrel` 相关 `evidence.json`/`observations.json` 与汇总新增 `responseAnalysis`；`guide-input.md` 无变化 |
| **累计（`HEAD` vs `main`）** | 3 次语义提交叠加（部分文件同时获得多个新增字段） | **0** | **30** | **85** | `main`（含 Phase 9 冻结基线）、原始缓存（`cache` 指纹 `1621cb46…`）、Phase 16/19/20 历史对照全部零变动 |

---

## 四、审阅发现处理记录

| 审阅项 | 处理结果 | 提交 |
| --- | --- | --- |
| 1. `mitigation.py` 除零及不可估计场景 | `implied_reduction` 对 `without_focal >= 1.0` 或非有限值返回 `None`；`paired_estimates` 跳过不可估计配对；`observed_mitigation` 校验有限性；`summarize` 忽略 `None`；补充构造单测 | `5290980` |
| 2. `SkillConfig.extend()`、`from_json()` 对 `cast_link_ms`、`any_source_auras` 支持及测试 | 补齐 `extend()` 参数与 `from_json()` 键（`castLinkMs`、`anySourceAuras`），在 `tests/test_engine_core.py` 补充自定义规则与 `link_cast_to_interval` 单测 | `5290980` |
| 3. `mitigation_probe` 伤害技能与来源分层及适用条件 | 核实当前 26 场拉怪每 Boss 仅 1 个单来源技能（0 混合）；重构为显式按 `(targetID, abilityGameID, sourceID)` 分层并改用 `DEFAULT_KEY` 区间（38 个光环全部数值摘要逐项一致）；在输出 JSON 中记录 `abilityID`/`sourceID` 与 `applicability` 适用条件 | `90d7586` |
| 4. Buff 区间排序契约与不同来源同种 Buff 重叠/移除处理 | `buff_intervals` 强制非递减时间戳（乱序抛 `ValueError`，同毫秒保序），在 docstring 中明示 `DEFAULT_KEY` 与 `key=('targetID', 'abilityGameID')` 合并来源时的截断限制，并补充对应单测 | `eeb572c` |
| 5. Golden 基准变化汇总（区分纯重构与语义修正） | 见本文件第三节 | 本次文档提交 |
| 6. 明确各 Phase 15 审计问题实际解决程度（尤其 ISS-019） | 见本文件第二节 | 本次文档提交 |

---

## 五、验收项（对照 task.md 第 7 节）

| 验收项 | 状态 | 说明 |
| --- | --- | --- |
| 1. 三条生产流水线与 Phase 16、19、20 研究复现照常运行 | **已完成** | `make regress` 10/10 ok |
| 2. 新公共模块职责明确，有调用说明和测试，并用真实历史日志验证 | **已完成** | `tests/test_engine_core.py`、`tests/test_mitigation.py` 覆盖构造与真实日志（共 98 项单测） |
| 3. 通用模块经测试证明不依赖特定职业或 Boss 的硬编码 | **已完成** | 通用模块均以任意构造 ID 验证 |
| 4. 第 5 节选定问题均有结构化证据回答或说明原因 | **已完成** | 4 个问题均产出结构化证据并明确各自解决边界 |
| 5. 更新 `docs/architecture.md`、能力清单、`docs/development.md`，并在 `docs/history.md` 与 `research/README.md` 登记本阶段 | **已完成** | 全部同步更新 |
| 6. 在全新 worktree 中执行 `make accept`（零跳过、零未解释差异，缓存与历史冻结证据未改动） | **已完成** | 全新 worktree（`a7bba05` + `WOW_DATA_ROOT`）执行 `make accept`：98 run, 0 failed, 0 errors, 0 skipped；`regress --strict` 10/10 ok（含 `cache` 指纹校验）；历史冻结证据零改动 |
| 7. 推送至 `phase22-engine`（不合并 `main`）并按 task.md 第 7 节简洁汇报 | **已完成** | 已推送 `origin/phase22-engine`，暂不合并 `main` |

---

## 六、剩余技术债

1. **`main.py` 历史流水线中的专职硬编码**：`aggregator.py`、`cohort.py`、`guide_input.py` 仍包含针对黄金巨蛇、神圣骑士与敏锐盗贼的专用规则（保持不动以确保 Phase 9 基线稳定）。
2. **基础技能表仍在 Python 代码中**：`skills.py` 的 `BASE` 常量字典尚未整体迁入 `knowledge/` JSON（本阶段仅迁移了原运行时 `.update()` 的 Phase 13 补充项、分配规则与派系限制）。
3. **`buffs.buff_intervals` 合并来源模式限制**：`key=('targetID', 'abilityGameID')` 在多来源同种 Buff 重叠时会在首个 `removebuff` 处截断，仅保留用于 Phase 20 兼容；新调用方应使用默认 `DEFAULT_KEY`。
4. **ISS-019 容差口径待决策**：Spit Gold、Arc Lightning、Hunting Leap 的 80ms vs 100ms 分段差异已量化但未变更，留待 Phase 23 攻略修订时结合口径统一决策。
5. **原始缓存缺少 debuff 事件流**：依赖 debuff 状态的核验（如 ISS-005 达萨 4 次 BoP 是否清除流血）当前无法从缓存直接证明。
6. **Phase 17/18 脚本尚未纳入自动回归**：仍采用就地写回模式，未改造为 `--output` 接入 `tools/regress.py`。
7. **Phase 20 专属微操分析留在 `research/`**：技能序列/槽位比较与爆发窗口对齐目前仅服务敏锐盗贼，待出现第二个真实调用方后再按规则沉淀进 `battle_analysis/`。
