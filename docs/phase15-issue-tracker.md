# Phase 15 审查问题（ISS-001 ~ ISS-023）收口总表

> **更新基线**：`phase23-cleanup`（基于 `main` / `phase22-engine` `9ea4b3f`）  
> **历史审查快照（只读保留，未改写）**：[audit-report.md](../research/phase15/audit/audit-report.md) · [issue-register.json](../research/phase15/audit/issue-register.json)  
> **受影响历史攻略**：[guides/phase14/](../guides/phase14/README.md) 全部 6 份攻略及 [role-comparison.md](../guides/phase14/role-comparison.md)（已整体标记为 `Deprecated / DO_NOT_USE`）

---

## 一、收口原则与开发解除阻断声明

1. **历史快照只读保留**：[audit-report.md](../research/phase15/audit/audit-report.md) 与 [issue-register.json](../research/phase15/audit/issue-register.json) 作为 Phase 15 独立审查历史快照原样保留，不改写原始审查结论。
2. **取消历史发布阻断项对当前开发的全局阻断作用**：Phase 15 登记的 18 项发布阻断仅代表 [guides/phase14/](../guides/phase14/README.md) 当时未达到正式发布标准，**不再阻碍后续正常开发、测试与新需求推进**。
3. **保留对具体不可靠数据与历史结论的使用限制**：`guides/phase14/` 不重写，已整体隔离为 `Deprecated / DO_NOT_USE`；同时对系统尚未支持的统计口径（如坦克平砍/血盾、缺失 WCL API 流、跨机制重叠治疗窗）在代码与文档中显式标明边界。
4. **状态定义（本表统一使用四类状态）**：
   - `FIXED`：已经核实并修复（若仅局部修复，如实写明已修范围与未闭合部分，不整体虚标为已修复）。
   - `SUPERSEDED`：已经被后续可靠的研究成果或引擎能力取代，并附带证据边界。
   - `DEFERRED`：暂不处理，不阻碍后续开发。
   - `DO_NOT_USE`：相关历史数据或结论不得作为可信输入。

### 按 Phase 23 收口处理方式统计

| 收口分类 | 当前状态 | 数量 | 问题编号 |
| :--- | :--- | :---: | :--- |
| **核实并局部修复** | 引擎/知识局部 `FIXED`（历史攻略 `DO_NOT_USE`；未开发通用模型部分 `DEFERRED`） | 4 | `ISS-001`、`ISS-007`、`ISS-010`、`ISS-012` |
| **同步已有研究成果及证据边界** | `SUPERSEDED`（历史攻略 `DO_NOT_USE`） | 5 | `ISS-002`、`ISS-003`、`ISS-005`、`ISS-006`、`ISS-017` |
| **隔离历史攻略中的错误结论** | `DO_NOT_USE` | 6 | `ISS-004`、`ISS-008`、`ISS-011`、`ISS-013`、`ISS-020`、`ISS-022` |
| **暂不处理** | `DEFERRED`（对应历史攻略 `DO_NOT_USE`） | 8 | `ISS-009`、`ISS-014`、`ISS-015`、`ISS-016`、`ISS-018`、`ISS-019`、`ISS-021`、`ISS-023` |

---

## 二、23 项问题收口状态一览

### A. P0 历史发布阻断项（`ISS-001` ~ `ISS-009`）

| 编号 | 审查出的问题 | 当前状态 | 核实结论、已修内容与证据边界 |
| :---: | :--- | :--- | :--- |
| **ISS-001** | 隐匿 2 起真实阵亡 + 1 起血 DK 炼狱；死亡同毫秒 `removebuff` 致 `analyzer` 漏记佯攻；反写“法反常规不用” | **引擎 `FIXED`；历史攻略 `DO_NOT_USE`** | • **Phase 16/18/19**：`responses.py`、`damage_done.py` 补齐 `2140/arc` 法反返伤；`survival.py` 检出致死/炼狱/战复并处理死亡同毫秒剥离<br>• **Phase 23**：核实 `analyzer.py` 与 `replay.py` 仍仅调 `buffs.covers()`；新增 `events.is_lethal_damage()` 与 `buffs.covers_damage()`，仅对致死伤害应用 10ms 死亡剥离快照宽限，非致死伤害（含 `cheat_death_trigger`）保持严格区间判定<br>• **历史攻略**：不重写，`phase14/*.md` 标记为 `DO_NOT_USE` |
| **ISS-002** | 达萨 `Gilded R6` 因击杀截断至 0.01–2.00s，却称“整套 16 秒 AoE”并误计入斗篷免疫证据 | **`SUPERSEDED`；历史攻略 `DO_NOT_USE`** | • **Phase 17 / 20 / 22**：`analyzer.round_lifecycle` 与 `issue-evidence.json` 严格区分完整轮与击杀截断轮（7 次完整免疫 vs `team-04 R6` 1/1 应出跳截断）<br>• **证据边界**：缺 `Debuffs` 流无法直接验证 DoT 施加/移除（关联 `ISS-018`）；历史攻略 `DO_NOT_USE` |
| **ISS-003** | 引擎只关联“有伤害命中的 Buff”，漏掉姆沁巴 12/37 次 Drain 取消与议会 2 次消失/影遁消冲锋 | **`SUPERSEDED`；历史攻略 `DO_NOT_USE`** | • **Phase 16 / 20 / 22**：`responses.py` 已为 `2142/drain` 与 `2140/barrel` 补齐 `responseAnalysis`，`issue-evidence.json` 给出完整结构化证据<br>• **证据边界**：`Barrel Through` 仅观测到消失/隐遁与零命中一致，**未直接证明**因果取消；历史攻略 `DO_NOT_USE` |
| **ISS-004** | 黄金巨蛇第 4 波小怪（251s）与 R8 Gust（244s 结束）时间轴因果颠倒 | **`DO_NOT_USE`** | • 属 Phase 14 攻略编写错误（引擎 `lucre` 与 `gust` 本就分开记录）；历史攻略已隔离，不重写 |
| **ISS-005** | 物理免疫“保护祝福（1022）”误归给黄金巨蛇纯魔法 Gust/Spit；达萨 4 次真实 BoP 零提及 | **`SUPERSEDED`；历史攻略 `DO_NOT_USE`** | • **Phase 22**：`SkillConfig.school_limits` 与 `dungeon-skills.json` 为 `1022` 设物理限制，非物理命中移入 `schoolMismatch`；`issue-evidence.json` 列出达萨 4 次 BoP 施法 `ref`<br>• **证据边界**：达萨 4 次 BoP 是否清除流血因缺 `Debuffs` 流**无法验证**（关联 `ISS-018`）；历史攻略 `DO_NOT_USE` |
| **ISS-006** | 将 `Explosive Acids (1312143)` 与 `Drain Fluids (267618)` 混并，虚构血 DK 3 次被点 Drain | **`SUPERSEDED`；历史攻略 `DO_NOT_USE`** | • **Phase 16**：已从 `knowledge/dungeon-mechanics.json` `2142/drain` 的 `damage` 列表中移除 `1312143`<br>• **证据边界**：`1312143` 尚未作为独立机制补入目录（归入 `ISS-009` 延期）；历史攻略 `DO_NOT_USE` |
| **ISS-007** | 元素萨“自然守护者（31616）”被误作防单发秒杀底线，且 `[-10s, +5s]` 宽窗导致跨机制误归因/重复计数 | **知识与未受击误归因局部 `FIXED`；通用治疗归因引擎 `DEFERRED`；历史攻略 `DO_NOT_USE`** | • **Phase 23**：核实 `analyzer.matrix()` 对本轮未受击玩家（`firstHitMs is None`）仍渲染个人 `recovery` 治疗（如 `team-01/2140/sever R2` 元素萨）；已修复为仅在 `first is not None` 时渲染个人恢复，并在 `skills.py`、`dungeon-skills.json`、`analyzer.py`（`rules.healWindowPolicy` 与矩阵表头）与 `cohort-summary.json`（`dataScope`）明示 `31616` 不能防单发秒杀且 `heals` 为重叠上下文窗<br>• **延期范围**：不开发通用治疗因果归因与跨机制去重引擎 |
| **ISS-008** | 关键排班轮次与时序写错（达萨 Maul+Blade 错写、议会 4.2s 反向、巨蛇剑在人在 R3+R6、议会无敌预指定） | **`DO_NOT_USE`** | • 纯 Phase 14 攻略编写错误；历史攻略已隔离，不重写 |
| **ISS-009** | 四 Boss 共 14+ 项重要机制系统性遗漏 | **`DEFERRED`；历史攻略 `DO_NOT_USE`** | • 机制目录覆盖范围由未来攻略产品需求决定，本阶段不补齐全部副本机制（含 `1312143`、P1 80s 转阶段等） |

---

### B. P1 历史发布阻断项（`ISS-010` ~ `ISS-018`）

| 编号 | 审查出的问题 | 当前状态 | 核实结论、已修内容与证据边界 |
| :---: | :--- | :--- | :--- |
| **ISS-010** | 敏锐贼“闪避（5277）”0 闪避但实测 16%–30% 减伤，与 `skills.py`“仅时间重叠”及攻略定位矛盾 | **知识入口 `FIXED` + 研究 `SUPERSEDED`；天赋来源验证 `DEFERRED`；历史攻略 `DO_NOT_USE`** | • **Phase 20 / 22**：`research/phase20/report.md` 与 `research/phase22/mitigation-probe.json` 证实魔法 AoE 样本中位约 20.0% 条件性减伤，非平砍技能 0 闪避<br>• **Phase 23**：更新 `skills.py`、`guide_input.py`、`docs/architecture.md`、`knowledge/dungeon-skills.json#/verifiedSkillNotes/5277`，明确区分**物理闪避基础属性 / 特定样本条件减伤 / 缺 `CombatantInfo` 未证实天赋来源**，不将其定义为无条件固定减伤；冻结快照 `mitigation-probe.json` 保持零改动<br>• **延期范围**：不补采 `CombatantInfo` 验证天赋来源（`ISS-018`） |
| **ISS-011** | 统计单位混淆：“5 场累计个人总伤”与“单场全队总伤”混称“总伤” | **`DO_NOT_USE`** | • 纯 Phase 14 攻略编写错误；历史攻略已隔离，不重写 |
| **ISS-012** | 防御姿态（386208，15%）与大墓地的意志（206967，35%）百分比减伤被误标为“实吸” | **分类与展示局部 `FIXED`；`rawDamage` 整体重构 `DEFERRED`；历史攻略 `DO_NOT_USE`** | • **Phase 23**：核实缓存中 `386208`（队列 88 笔精确 15.0%）与 `206967`（队列 124 笔，低血量 ≤35%）均为 WCL 以 `absorbed` 事件记录的百分比减伤；已在 `skills.py` 新增 `absorb_kind()` 与 `ABSORB_LABELS`（`百分比减伤(日志记为吸收)`），在 `analyzer.py` 非 legacy `wave['absorbs']` 输出 `absorbKind`，并在 `dungeon-skills.json` 与 `cohort-summary.json` `dataScope` 明示口径<br>• **延期范围**：不重构 `events.hit_amount` / `mitigation.py` 的 `rawDamage` 口径 |
| **ISS-013** | 核心职业数字与跨攻略冲突（39 项跨文档矛盾） | **`DO_NOT_USE`** | • 纯 Phase 14 攻略编写错误；历史攻略已隔离，不重写 |
| **ISS-014** | 达萨 4 vs 5 轮 Gilded 分水岭归因错误、血 DK 每轮 AMS 不可执行、矮人石像形态清 Maul 遗漏 | **`DEFERRED`；历史攻略 `DO_NOT_USE`** | • 暂不开发 P1 压血转阶段与石像形态清流血引擎识别；`dungeon-skills.json` `65116` 保持 `observed` |
| **ISS-015** | 血 DK 结构性数据错误：排除平砍（`abilityGameID=1`）与平砍耗盾、Blade 招架少算、灵打宽窗重复、壁垒直施/弹射未分 | **`DEFERRED`；历史攻略 `DO_NOT_USE`** | • 暂不开发完整血 DK / 坦克承伤与耗盾模型；已在 `cohort-summary.json` `dataScope` 与 `docs/architecture.md` 明确排除平砍、不得将目录机制数据描述为完整坦克承伤统计 |
| **ISS-016** | `role-comparison.md` 将 4 类缓存已有数据误判为“不可见” | **`DEFERRED`；历史攻略 `DO_NOT_USE`** | • 第 4 类（实际减伤率反推）已由 Phase 20/22 `mitigation.py` 补齐；其余 3 类（符能/骨盾、`(x,y)` 坐标、防姿全程覆盖率）暂不开发引擎提取；`role-comparison.md` 已隔离为 `DO_NOT_USE` |
| **ISS-017** | 动态/天赋依赖型冷却被当作固定排班周期，未注明天赋前提 | **`SUPERSEDED`；历史攻略 `DO_NOT_USE`** | • **Phase 19**：`battle_analysis/cooldown.py` 已区分观察、条件推算与未知，不再将施法间隔等同于真实冷却<br>• **证据边界**：`cooldown.py` 目前为独立模块（供 Phase 19 脚本调用），尚未接入 `dungeon` / `dungeon_cohort`（二者 `allocation.json` 仍输出基于固定 `nominalMs` 的名义冷却 `nominalReuseRisks`）；且天赋前提缺 `CombatantInfo` 无法验证（`ISS-018`）；历史攻略 `DO_NOT_USE` |
| **ISS-018** | 缺失 WCL API 事件流（`Interrupts`、`Dispels`、`Debuffs`、`CombatantInfo`、`Deaths`） | **`DEFERRED`；历史攻略 `DO_NOT_USE`** | • 暂不补采 WCL API 事件流；已在 `cohort-summary.json` `dataScope`、`survival.py`、`docs/architecture.md`、`knowledge/dungeon-skills.json` 明示缺失流边界，不得将未经验证的打断、驱散、免疫/清流血、天赋因果当作事实 |

---

### C. P2 历史非阻断项（`ISS-019` ~ `ISS-023`）

| 编号 | 审查出的问题 | 当前状态 | 核实结论、已修内容与证据边界 |
| :---: | :--- | :--- | :--- |
| **ISS-019** | 80ms vs 100ms 伤害分段与吸收匹配容差未统一 | **`DEFERRED`** | • Phase 22 `issue-evidence.json` 已量化差异；Phase 23 决定暂不统一，保持当前口径（`main.py` 100ms + 80ms 控制组、`dungeon`/`dungeon_cohort` 默认 80ms 与 `gilded` 250ms） |
| **ISS-020** | 重复玩家 `Ysemeow@白银之手` 未披露导致统计偏差 | **`DO_NOT_USE`** | • `cohort-summary.json` 已输出 `duplicatePlayers`；Phase 14 攻略未披露问题随历史攻略隔离为 `DO_NOT_USE` |
| **ISS-021** | 跨 Boss 转场冷却引用混入 +22 恢复德样本，且缺 `team-02..05` 转场施法缓存 | **`DEFERRED`；历史攻略 `DO_NOT_USE`** | • 暂不补采 `team-02..05` 转场窗口；历史攻略 `DO_NOT_USE` |
| **ISS-022** | 黄金巨蛇奇偶轮 3s/6s 间隔、姆沁巴分水岭及末轮截断、议会 R5 漏写 | **`DO_NOT_USE`** | • `round_lifecycle` 仅配置于 `2143/gilded`；Phase 14 攻略表述错误已隔离为 `DO_NOT_USE` |
| **ISS-023** | 0 施法技能过度推断与高层技巧遗漏 | **`DEFERRED`；历史攻略 `DO_NOT_USE`** | • Drain 断条、Barrel 消冲锋、Arc 法反、闪避减伤、达萨 BoP 已有 Phase 16–22 结构化证据；其余技巧整理及 Phase 14 攻略补写暂不进行 |

---

## 三、当前开发入口与已知边界摘要

1. **禁止将 Phase 14 历史攻略作为事实输入**：[guides/phase14/](../guides/phase14/README.md) 全部文档状态为 `Deprecated / DO_NOT_USE`。
2. **可靠事实与结构化证据入口**：
   - 已核实技能口径：`knowledge/dungeon-skills.json#/verifiedSkillNotes`、`knowledge/README.md`、`battle_analysis/skills.py`。
   - 结构化研究证据：`research/phase16/`、`research/phase19/`、`research/phase20/`、`research/phase22/`（`mitigation-probe.json`、`issue-evidence.json`）。
   - 系统能力与显式边界：`docs/architecture.md`。
3. **继续正常开发**：本表无全局开发阻断项；新需求在遵守 [CLAUDE.md](../CLAUDE.md) 证据规则与上述能力边界的前提下正常推进。
