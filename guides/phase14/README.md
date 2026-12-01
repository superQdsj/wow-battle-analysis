> **状态：Deprecated（历史研究产物 / DO_NOT_USE）**。本目录内全部 6 份攻略及 [role-comparison.md](role-comparison.md) 均为 Phase 14 历史研究产物，包含 Phase 15 审计指出的已知错误，**不计划重写、不得作为当前可信攻略、事实来源或下游生成可信输入**。当前问题处置状态见 [docs/phase15-issue-tracker.md](../../docs/phase15-issue-tracker.md)，攻略状态总表见 [guides/README.md](../README.md#状态)。

# 第十四阶段：诸王之眠 +24 完整副本实战攻略验证

本阶段将完整副本样本扩充至 **5 场 +24 同阵容（血 DK / 武器战 / 元素萨 / 敏锐贼 / 神圣骑）完整通关日志**，在不修改核心引擎的前提下复用第十三阶段机制目录与冷却模型，产出三份面向实战决策的完整副本攻略。

## 样本队列（5 场 +24 完整副本）

| 队号 | WCL 报告 / Fight | 黄金巨蛇 | 姆沁巴 | 部落议会 | 达萨大王 |
| :---: | :--- | :---: | :---: | :---: | :---: |
| team-01 | [1fPnAdcbGTBJk28C/11](https://www.warcraftlogs.com/reports/1fPnAdcbGTBJk28C?fight=11) | 242.5s | 225.1s | 285.2s | 258.7s |
| team-02 | [kbFvg7yYjaTh3zAr/8](https://www.warcraftlogs.com/reports/kbFvg7yYjaTh3zAr?fight=8) | 247.2s | 236.4s | 284.7s | 229.9s |
| team-03 | [jm7nPhK9VCx1y2tk/52](https://www.warcraftlogs.com/reports/jm7nPhK9VCx1y2tk?fight=52) | 255.1s | 236.9s | 297.4s | 241.6s |
| team-04 | [ZjgCNa2kAH7GLvrw/1](https://www.warcraftlogs.com/reports/ZjgCNa2kAH7GLvrw?fight=1) | 250.6s | 251.8s | 294.5s | 256.2s |
| team-05 | [AF7PD3HBZJvGLxRY/6](https://www.warcraftlogs.com/reports/AF7PD3HBZJvGLxRY?fight=6) | 246.5s | 238.1s | 291.0s | 240.6s |

> 注：武器战 `Ysemeow` 在 `team-01` 与 `team-03` 中出现一次，其余 23 个角色位置均不重复。全部 20 场 Boss 战中仅 4 笔极少量未映射伤害（议会 `267257` 共 2 笔、达萨 `1303326` 共 2 笔）与少量未配对吸收，均完整保留在各队 `anomalies.json` 中以供核查。

## 三视角实战攻略

1. [敏锐盗贼全副本个人减伤攻略](subtlety-rogue.md)
2. [神圣圣骑士全副本治疗爆发与外部保护攻略](holy-paladin.md)
3. [五人固定队全副本协同与技能分配攻略](five-player-team.md)

## 重跑命令

```sh
python3 -m battle_analysis.dungeon_cohort --output ./results/phase14/replay
```

结构化汇总文件：[cohort-summary.json](../../results/phase14/analysis/cohort-summary.json) · 队列清单：[kings-rest-plus24.json](../../cohorts/kings-rest-plus24.json)
