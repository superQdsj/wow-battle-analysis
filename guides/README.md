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

目前没有 Published 攻略；`phase14/` 已标记为 Deprecated（历史研究产物 / DO_NOT_USE）。
