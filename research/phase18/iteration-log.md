# Phase 18 迭代记录（死亡、致死伤害与关键生存失败分析）

## Round 1：只读调查（现有缓存与引擎能力审计）

- **研究问题**：当前 WCL 缓存包含哪些死亡相关数据？`DamageTaken` 是否包含 `overkill`/`hitPoints`/`maxHitPoints`？现有引擎具备哪些能力？部落议会武器战被 Arc Lightning 秒杀的真实证据是什么，信息在哪个环节遗漏？能否区分明确死亡、炼狱触发、普通低血量、血量缺失？
- **使用子 Agent**：`research`（`12207000-086b-4f6e-9a7c-489e18a75392`，新建只读会话）
- **新建原因**：Phase 18 首个只读调查任务，使用只读沙箱避免写权限风险。
- **关键实际证据（主 Agent 已直接核验）**：
  - 原始缓存（`battle_analysis/collector.py:30-36`）采集 5 类流：`casts-friendlies`、`casts-enemies`、`damage-taken`（`includeResources: True`）、`buffs`、`healing`（`includeResources: True`）；不含 `Deaths` 与 `Debuffs` 流。
  - 主案例确凿存在：[`results/phase14/analysis/team-02/2140/arc/evidence.json:150-185`](file:///Users/xialiqun/Desktop/wow-battle-analysis/results/phase14/analysis/team-02/2140/arc/evidence.json#L150-L185)（`kbFvg7yYjaTh3zAr` Fight 8，`Mjtwarrior` 武器战 `targetID: 48`），Arc Lightning 第 1 轮（`5791118` / `159.471s`）：`amount: 999540`, `mitigated: 53852`, `unmitigatedAmount: 1089865`, `overkill: 36473`, `hitPoints: 0`, `maxHitPoints: 999540`, 无 `buffs`。+3.041s 后血 DK `Warme` 施放战复 `61999`（Raise Ally）。
  - 信息遗漏根因在**分析引擎与结构化汇总层**：[`battle_analysis/analyzer.py:262-272`](file:///Users/xialiqun/Desktop/wow-battle-analysis/battle_analysis/analyzer.py#L262-L272) 的 `hitSummary` 未读取 `overkill`/`hitPoints`/`maxHitPoints`，[`results/phase14/analysis/team-02/2140/arc/matrix.md:8`](file:///Users/xialiqun/Desktop/wow-battle-analysis/results/phase14/analysis/team-02/2140/arc/matrix.md#L8) 仅输出 `无已分类技能覆盖`；[`battle_analysis/responses.py:27-56`](file:///Users/xialiqun/Desktop/wow-battle-analysis/battle_analysis/responses.py#L27-L56) 的 `health_context` 仅覆盖交了响应技能的轮次且未提取 `overkill`。
  - 另两线索存在性确认：同场 `team-02` `5781487` 血 DK `Warme` 出现 `hitPoints: 1` + `absorbed: 1,121,193`；5 队达萨大王（`2143`）均有完整 5 流缓存。
- **主 Agent 审查意见**：主案例原始证据非常清晰，核心遗漏确实在引擎消费与结构化汇总层，而非完全缺少原始数据。但在决定是否需要补采 `Deaths` 流之前，必须先用 5 场部落议会完整缓存做最小独立实验，核查是否存在“无 `overkill` 但实际死亡”、“炼狱吸收在 `healing` 中的真实技能 ID”、以及“低血量/缺血量负面对照”的边界情况。
- **下一轮决策**：进入 Round 2，委派子 Agent 基于 5 场部落议会离线缓存编写并运行独立实验脚本，验证 5 秒前窗关联、减伤 Buff、Boss 机制关联与四态区分能力。

---

## Round 2：最小独立实验（5 场部落议会离线验证）

- **研究问题**：使用 5 场部落议会完整离线缓存，能否准确识别死亡、保命触发（如炼狱）、普通低血量存活与血量缺失？事发前 5 秒窗口能否完整关联承伤、治疗、血量、减伤 Buff 与 Boss 机制？离线 5 流数据是否存在必须通过 WCL `Deaths` API 验证的缺口？
- **子 Agent 切换记录**：首次尝试原生 `self` 子 Agent（`56357c39-9931-4116-a347-8d83f8e0820c`）时，在 `run_command` 与 `write_file` 处触发交互式权限确认超时（60s）。按 Phase 18 阻塞处理规范，保留其已核实的 5 队清单与可复用函数交接信息，立即切换至 T3 `delegate_task`（`e5efbd7f-5a47-49f9-87fb-da573a0828e5`，继承 `full-access`）执行 Round 2。
- **实际证据（主 Agent 已全文通读 [`experiment_council_deaths.md`](file:///Users/xialiqun/Desktop/wow-battle-analysis/results/phase18/experiment_council_deaths.md)）**：
  - 扫描 5 场 2,110 条小队 `DamageTaken` 事件，四态完全可分、无交叉误判：
    - **明确致死（1 例）**：`team-02` 武器战 `Mjtwarrior` (`+159.471s`) 吃 `Arc Lightning (1305810)` 满血秒杀（`amount=999,540`, `overkill=36,473`, `hitPoints=0/999,540`, 无已分类减伤；`-2.348s` 满血；`+3.041s` `Warme` 战复 `61999`；`+3.863s` 起身）。同毫秒同轮 `Didada`（敏锐贼）因开 `佯攻(1966)` 减免 `261,055`，以 `8.82% HP` 存活。
    - **保命/假死触发（1 例）**：`team-02` 血 DK `Warme` (`+149.840s`) `-511ms` 先吃 `Barrel Through`，`0ms` 吃 `Melee(1)` 剩 `hitPoints=1/1,748,665`、`absorbed=1,121,193`、`overkill=0`；`healing-01.json` 同毫秒精确拆出 **`114556 Purgatory = 542,024`**、`206967 Will of the Necropolis = 576,027`、`157128 Saved by the Light = 3,142`；`+2.322s` 奶骑 `Holy Light` 被治疗吸收 `582,118`，`+3.017s` `healing-01.json` 直接出现 `removedebuff 116888 (Shroud of Purgatory)`，随后回血存活。
    - **普通低血量存活（13 例）**：均 `hitPoints > 1`、`overkill=0`、无假死吸收且快速回血继续施法（如 `team-03` `Ysemeow` 2.46% HP）。
    - **血量缺失（952 例）**：100% 为 `amount == 0`（招架 501 / 全吸收 384 / 免疫 29 / 躲闪 19 / 未命中 19），正伤害零缺失。
  - **窗口评估**：主窗口 `[-5s, +5s]` 覆盖瞬杀与直连伤害，但前置机制预告（如 `Debilitating Backhand` `-9.612s`、`Barrel Through` `-6.762s`）落在 `[-15s, -5s)`，建议主窗 `[-5s, +5s]` + 附加 `[-15s, -5s)` 前置机制施法 + 动态后置连续性追踪。
- **主 Agent 审查意见**：部落议会 5 场离线 5 流数据已能高度可靠地识别死亡与炼狱触发，无需仅为部落议会补采 WCL `Deaths` API。但在进入正式设计与集成前，必须先对另一已知死亡案例——**达萨大王（`2143`）5 场离线缓存（敏锐盗贼开启佯攻后死亡）**——做离线独立实验，核查是否存在多来源/多机制叠加致死、盗贼假死/佯攻覆盖判定边界或离线 5 流无法闭环的证据缺口。
- **下一轮决策**：进入 Round 3，新建 T3 `delegate_task` 对 5 场达萨大王（`2143`）离线缓存运行独立死亡与保命验证实验（零 API 请求）。

---

## Round 3：跨 Boss 离线实验（5 场达萨大王 `2143` 死亡与保命验证）

- **研究问题**：在达萨大王（`2143`）5 场离线缓存中，能否准确检出敏锐盗贼开启佯攻后死亡案例？是否存在多来源/多机制叠加、减伤覆盖边界异常或离线 5 流无法闭环的证据缺口？
- **子 Agent**：新建 T3 `delegate_task`（`40f24974-348d-4752-8b06-2ba9a1fc8a8f`，research 角色，不同 Boss 独立会话）。
- **实际证据（主 Agent 已核验 [`experiment_dazar_deaths.md`](file:///Users/xialiqun/Desktop/wow-battle-analysis/results/phase18/experiment_dazar_deaths.md)）**：
  - 扫描 5 场 3,353 条小队 `DamageTaken` 事件：明确致死 **1 例**、保命/假死 **0 例**、普通低血量存活 **11 例**、血量缺失 **1,092 例（100% 为 `amount==0`）**、队友战复 **1 次**、漏判战复 **0**、静默死亡 **0**。
  - **核心死亡案例**（`team-01` 敏锐盗贼 `等一只七影蝶`，`+99.036s`）：
    - 非单笔满血秒杀，而是**多来源叠加承伤 + 未获直接抬血**：`-4.992s`/`-3.985s` 两跳 `Gilded Destruction (1303267)` 将血量压至 `53.42%`，后续仅被动回血至 `67.02%`（`609,537/909,480`）；`-2.930s` 开启 `佯攻 (1966)`；`0ms` 吃 `T'zala` 的 `Quaking Leap (1303327)`，`unmitigated=1,259,887`、**`mitigated=616,583 (48.94%)` 为全队最高减免率**、净伤 `640,885` → `overkill=31,348 (3.45% maxHP)`、`hitPoints=0`。`+1.329s` 血 DK `大面包块` 战复 `61999`，`+2.619s` 起身。
  - **关键工程边界发现**：WCL `buffs` 流在致死前 **`-1ms`**（`6705715`）即记录 `removebuff 佯攻(1966)`，导致现行 `analyzer.covers()` 误判为 `'outside'`，而 `DamageTaken.buffs` 快照仍保留 `"1966.157128."`。

---

## Round 4：主 Agent 审查与架构决策

- **主 Agent 审查结论**：
  1. **无需补采 WCL V2 API**：全部 3 个 Phase 15 目标案例（部落议会武器战死亡、部落议会血 DK 炼狱、达萨大王敏锐盗贼佯攻后死亡）在现有离线 5 流缓存中均已形成高置信度证据闭环，且 10 场合计 5,463 条受击事件零静默死亡漏判、2,044 条血量缺失事件 100% 为 `amount==0`。按 Phase 18 原则（“现有数据足够则不补采”），不发起 API 请求，同时在输出中显式标注 `missingData`（无 `Deaths`/`Debuffs` 流）。
  2. **关键设计纠偏**：
     - 致死瞬间减伤校验必须联合 `DamageTaken.buffs` 快照并兼容 `0 < t - interval['end'] <= 10ms` 的死亡清光环边界（`snapshot_and_death_strip_boundary`），避免把有效减伤误判为未覆盖。
     - 必须在 Boss 场次级（而非单机制内）扫描全量小队承伤，才能同时捕获 `Melee(1)` 触发的炼狱以及 `Gilded Destruction` + `Quaking Leap` 跨机制叠加致死。
     - 严格区分客观事实（承伤/吸收/减免/血量/Buff/战复）与推断结论，不输出全量低血量告警，不开发 DK 资源模型或操作评分。
  3. **最小集成方案**：新增独立模块 `battle_analysis/survival.py`，在 `phase14/analyze_cohort.py` 中集成输出 `survival.json` 与 `cohort-summary.json` 的 `survivalSummary`/`survivalEvents`；新增 `tests/test_survival.py` 并运行全量回归测试；离线重跑 Phase 14 至隔离目录 `results/phase18/verification/phase14`（不触碰原始缓存与历史产物）。
- **下一轮决策**：进入 Round 5，新建 T3 `delegate_task`（implementation 角色）实施最小化正式集成、编写单元测试、执行全量回归与隔离目录 Phase 14 实测验证。

---

## Round 5：最小化正式集成、测试与离线回归验证

- **研究问题**：将死亡/致死伤害与有限保命技能（炼狱/假死）分析最小化集成到正式代码与 `cohort-summary.json`，验证全量自动化测试与 5 队 × 4 Boss 离线重跑结果。
- **子 Agent**：新建 T3 `delegate_task`（`1ebad2cb-e8d6-474c-b75f-5a8130f7cf37`，implementation 角色）。
- **实际产物与证据（主 Agent 已核验 `git diff`、`battle_analysis/survival.py` 与 `cohort-summary.json`）**：
  - 新增 [`battle_analysis/survival.py`](file:///Users/xialiqun/Desktop/wow-battle-analysis/battle_analysis/survival.py)、[`tests/test_survival.py`](file:///Users/xialiqun/Desktop/wow-battle-analysis/tests/test_survival.py)，最小化修改 [`phase14/analyze_cohort.py`](file:///Users/xialiqun/Desktop/wow-battle-analysis/phase14/analyze_cohort.py)（+7/-1 行）。未改动 `battle_analysis/analyzer.py`、原始缓存与任何历史产物。
  - 全量测试 `python3 -m unittest discover -s tests -v`：**47/47 通过**（含 Phase 9/16/17 回归及新增 8 项生存分析测试）。
  - 隔离目录重跑 [`results/phase18/verification/phase14/cohort-summary.json`](file:///Users/xialiqun/Desktop/wow-battle-analysis/results/phase18/verification/phase14/cohort-summary.json)（零 API 请求）：全部 20 个 Boss Pull 通过 `verify_references`，`hpMissingPositiveDamageCount == 0`；精确检出 `team-02 2140`（武器战 `Mjtwarrior` 致死 + 血 DK `Warme` 炼狱触发）与 `team-01 2143`（敏锐盗贼 `等一只七影蝶` 多源叠加致死，`佯攻 1966` 正确识别为 `snapshot_and_death_strip_boundary`），其余 18 个 Pull（含 `team-03 2140` `Ysemeow` 2.46% 低血量对照及 `2139`/`2142` 全 5 队）均为 0 误报。
- **主 Agent 审查意见**：代码改动极小、证据字段严谨、测试与离线实测 100% 一致，通过审查。
- **下一轮决策**：进入 Round 6，启动完全独立、无剧透的盲测攻略生成子 Agent，仅使用新版 `results/phase18/verification/phase14/cohort-summary.json` 生成 3 个目标职业-机制攻略片段，并与 `phase14/*.md` 旧攻略进行逐项对比。

---

## Round 6：独立盲测攻略生成与新旧对比

- **研究问题**：在不透露任何死亡玩家、轮次、Phase 15 审计结论或预期战术结论的前提下，独立子 Agent 仅凭新版 `cohort-summary.json` 能否自主识别全部 3 个危险案例，并输出准确、克制、有实战价值的攻略片段？
- **子 Agent**：新建 T3 `delegate_task`（`c0505296-ae0d-4db9-995d-912e853f07e2`，general 角色，完全盲测独立会话）。
- **实际产物**：[`results/phase18/guide-validation/blind-survival-snippets.md`](file:///Users/xialiqun/Desktop/wow-battle-analysis/results/phase18/guide-validation/blind-survival-snippets.md)、[`results/phase18/guide-validation/comparison.md`](file:///Users/xialiqun/Desktop/wow-battle-analysis/results/phase18/guide-validation/comparison.md)。
- **主 Agent 审查意见**：
  - 已全文核验盲测产物并与 `phase14/arms-warrior.md`、`phase14/subtlety-rogue.md`、`phase14/blood-death-knight.md` 逐项比对。
  - 盲测准确自主发现了原攻略遗漏的全部 2 起死亡（`team-02` 议会武器战满血秒杀、`team-01` 达萨盗贼开佯攻多源叠加致死）与 1 起炼狱触发（`team-02` 议会血 DK 0.51s 复合尖刺触发炼狱并存活），给出明确的实战血线/满血秒杀警告，严格遵守证据纪律（不误判佯攻失效、不责难治疗、不将 `1/5 场` 夸大为普遍概率、明确标注缺少 `Deaths`/`Debuffs` 流）。
- **最终决策**：Phase 18 全部 8 项停止条件均已满足，正式结束 Phase 18 并向用户提交精简最终汇报。

---

## 阶段汇总台账
- **有效协作轮数**：6 轮（Round 1 只读调查 → Round 2 部落议会离线实验 → Round 3 达萨大王离线实验 → Round 4 主 Agent 审查 → Round 5 最小正式集成与测试 → Round 6 独立盲测攻略生成）。
- **子 Agent 新建与复用**：共启动 6 个子 Agent（1 个原生 `research` 只读调查；1 个原生 `self` 在 `write_file`/`run_command` 遇 60s 交互权限超时阻塞并交接；4 个 T3 `delegate_task` 分别执行 Round 2 议会实验、Round 3 达萨实验、Round 5 开发测试与 Round 6 盲测，因跨 Boss/开发/盲测需上下文独立性均采用新建会话）。
- **实际 WCL API 请求次数**：**0 次**（全部基于现有离线 5 流缓存闭环）。
- **原始缓存与历史产物完整性**：**100% 完好**（零改动 `raw/`、`results/phase13/cache/`、`results/phase14/cache/`、`results/phase14/analysis/` 及 `battle_analysis/analyzer.py`）。
