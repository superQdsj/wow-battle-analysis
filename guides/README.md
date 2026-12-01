# 攻略

由 AI 基于结构化证据生成的攻略产物。生成过程、审核与盲测记录在 [`research/`](../research)。**只有状态为 Published 的攻略可以直接当作已确认事实**；其余状态的攻略可作为研究线索和假设来源，结论采用前须回查原始事件或结构化证据。

## 状态

| 状态 | 含义 |
| --- | --- |
| Experimental | 实验性攻略：研究阶段产物，未经发布审计 |
| Audited | 已经独立审核，但可能存在未解决问题；以本表备注为准 |
| Published | 满足正式发布条件：审核通过，阻断发布的问题已全部关闭 |
| Deprecated | 已过时或被替代 |

每篇攻略开头标注状态。状态变化时同时更新开头标注和下表。

| 攻略 | 状态 | 备注 |
| --- | --- | --- |
| [phase10/holy-paladin.md](phase10/holy-paladin.md)、[phase10/subtlety-rogue.md](phase10/subtlety-rogue.md) | Audited | +24 黄金巨蛇。Phase 10 独立审核后修订（[review.md](phase10/review.md)）；依据 Phase 9 冻结队列，未纳入 Phase 15 审计。`input.md` 是生成输入 |
| [phase14/](phase14)（五职业个人攻略、五人协同、角色对比） | Deprecated（历史研究产物 / DO_NOT_USE） | Phase 15 审计登记 23 项问题（含 18 项历史发布阻断）。本目录保留为历史研究产物，**不计划重写**，**不得作为当前可信攻略、事实来源或下游生成可信输入**；历史发布阻断仅限制对 `guides/phase14/` 结论的采信，**不阻断项目继续正常开发**。当前状态：[phase15-issue-tracker.md](../docs/phase15-issue-tracker.md)；历史快照：[issue-register.json](../research/phase15/audit/issue-register.json) |
| [phase20/advanced-subtlety-rogue.md](phase20/advanced-subtlety-rogue.md) | Experimental | 黄金巨蛇 8 场留出集验证；其余三 Boss 各 5 场仅来自探索集。研究记录在 `research/phase20/` |
| [serpent-subtlety-hydrogen/guide.md](serpent-subtlety-hydrogen/guide.md) | Experimental | +24 黄金巨蛇敏锐盗贼（19 场全量原始日志，附独立 [evidence.md](serpent-subtlety-hydrogen/evidence.md) 与 [research-gaps.md](serpent-subtlety-hydrogen/research-gaps.md)）；基于下方攻略第一性原理生成，未经正式发布审计 |

目前没有 Published 攻略；`phase14/` 已标记为 Deprecated（历史研究产物 / DO_NOT_USE）。

## 攻略提炼与审核原则

生成、修订或审核进阶攻略时，除“证据先于结论”外，须以以下四条高层实战第一性原理作为筛选与排雷基准：

1. **最小防御代价存活原则**：只要不构成血线危机，顶尖玩家永远用最少的防御技能、最少的 GCD 与充能过机制。**在单一机制上交多个个人减伤，默认按“溢出、冗余或应激失误”审查**，绝不因为“掉血更少”就把多技能叠交包装成最优套路。
2. **机制叠加与血线危机边界**：在判定一次多技能施放是否为冗余/失误之前，须先核查当刻是否存在**第二层并发威胁**（如同拉小怪的不同派系伤害、刚吃点名后的残血状态、治疗大招空窗等）。只有存在明确叠加压力时，多交减伤才属于合理条件化应对；脱离该叠加态后，不应推广为通用套路。
3. **输出转化原则**：防御端省下的 GCD、充能与冷却应转化为本体压血与爆发对齐；攻略只保留能直接改变玩家按键时机、资源分配或机制决策的内容，不堆砌无操作价值的统计描述。
4. **证据与意图克制原则**：不虚构数据，不将相关性直接当作因果关系，不沿用已被审计否定的结论；日志能证明技能交互的客观结果（如某技能无法消除某 DoT、是否占 GCD），但不对兼具输出与防御双用途技能的主观施放意图做无根据猜测。
