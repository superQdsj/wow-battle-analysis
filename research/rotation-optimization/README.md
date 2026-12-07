# Phase 8.5：独立职业输出策略探索与优化（欺诈者敏锐盗贼）

> **所属总 Issue**：[#31](https://github.com/superQdsj/wow-battle-analysis/issues/31) · **本阶段 Issue**：[#38](https://github.com/superQdsj/wow-battle-analysis/issues/38) · **工作分支**：`research/rotation-optimization`（基于 `research/rotation-dps@697b9fa`，独立 worktree，未修改任何 Phase 4–8 冻结产物与 Round 1 冻结产物）

本目录记录以**欺诈者敏锐盗贼**为首个对象、在公平可复现条件下自主探索并优化独立输出策略的两轮完整研究产物：

- **Round 2 最新冻结成果（V2）**：[`v2-findings.md`](v2-findings.md) · [`apls/opt_independent_v2.simc`](apls/opt_independent_v2.simc)（46 行，0% 社区兜底）· [`apls/opt_practical_mplus_v2.simc`](apls/opt_practical_mplus_v2.simc)（45 行，零微操实用版）。在 Phase 8 官方 3 种子基准（N=3,000）上超越 SimC 社区默认 APL **`+9,216.6 DPS`（`+3.83%`, 240s，较 `v1` 再增 `+1,806.8`）与 `+11,172.3 DPS`（`+4.83%`, `-19.85s TTK`, 100M HP，较 `v1` 再增 `+2,811.1`）**；零微操实战版亦达 **`+3.59% / +4.61%`**（同样大幅超越 `v1` 主版）。在 **29 组全新未见独立留出场景中 `29 / 29` 全正收益（`28 / 29` `p < 0.05`，`0` 负收益）**，彻底解决第一轮 `HecticAddCleave` 负边界（翻转为 `+1.58%`，`Beastlord +3.94%`，`6T +2.50%`，`bugs=0 +3.83% / +4.73%`），并结合 34 份 +24 诸王之眠 4 Boss 离线 WCL 日志完成实战交叉验证与两轮完整资源消耗记录。
- **Round 1 历史冻结基线（V1，原样保留未改动）**：[`findings.md`](findings.md) · [`apls/opt_independent_v1.simc`](apls/opt_independent_v1.simc) · [`apls/opt_practical_mplus_v1.simc`](apls/opt_practical_mplus_v1.simc) · [`verification-results.json`](verification-results.json)（240s `+3.08%`，100M HP `+3.62% / +3.64%`，24 组留出 23/24 胜）。

---

## 核心产物导航

### Round 2（V2 最新）

| 文件 | 用途说明 |
| --- | --- |
| [`v2-findings.md`](v2-findings.md) | **第二轮深入研究报告**：`B0` vs `v1` vs `v2` vs `v2_practical` 全景对比、V2 舞外精通终结技影分身等五大机制突破、29 组全新留出矩阵、4 Boss 离线 WCL 实证、单专精天花板评估与**两轮累计资源消耗总账**。 |
| [`v2-exploration-log.md`](v2-exploration-log.md) | 第二轮完整探索与自动优化日志（源码尸检、V2 Rounds 1–3 正反假设、17 轴坐标下降与跨种子剪枝记录）。 |
| [`apls/opt_independent_v2.simc`](apls/opt_independent_v2.simc) | **Round 2 冻结主独立策略**（46 行可执行规则，0% 社区兜底，SHA-256 `40f155e7...`）。 |
| [`apls/opt_practical_mplus_v2.simc`](apls/opt_practical_mplus_v2.simc) | **Round 2 冻结大秘境实用精简版**（45 行可执行规则，0% 社区兜底，零 `last_used` 微操，SHA-256 `67bede88...`）。 |
| [`auto_optimize_v2.py`](auto_optimize_v2.py) | 多目标 17 轴自动坐标下降 + 跨种子留一剪枝框架（算力与过程记录见 [`v2-optimizer-log.json`](v2-optimizer-log.json)）。 |
| [`verify_frozen_v2.py`](verify_frozen_v2.py) | 一键复现全部 6 套 V2 冻结独立验证与消融套件（156 作业 / 154,000 迭代，生成 [`v2-verification-results.json`](v2-verification-results.json)）。 |
| [`wcl-v2-crosscheck.json`](wcl-v2-crosscheck.json) | 34 份 +24 诸王之眠 4 个 Boss 离线 WCL 日志行为统计与可追溯 JSON 指针。 |
| [`profiles/v2_holdout_*.simc`](profiles/) | 5 套全新 V2 未见留出角色档案（幽暗之刃血精灵、巨魔高急速、双被动饰品、仅 2 件套、人类低急速高精通）。 |

### Round 1（V1 历史基线，原样保留） & 公共基础设施

| 文件 | 用途说明 |
| --- | --- |
| [`findings.md`](findings.md) | Round 1 研究报告（原样保留）。 |
| [`experiment-design.md`](experiment-design.md) | 实验设计、公平性红线、规则来源标签规范、探索 vs 独立留出验证隔离协议。 |
| [`exploration-log.md`](exploration-log.md) | Round 1 迭代探索过程日志（原样保留）。 |
| [`apls/opt_independent_v1.simc`](apls/opt_independent_v1.simc) / [`apls/opt_practical_mplus_v1.simc`](apls/opt_practical_mplus_v1.simc) | Round 1 冻结策略（原样保留，SHA-256 `12054208...` / `e05e938f...`）。 |
| [`verify_frozen.py`](verify_frozen.py) / [`verification-results.json`](verification-results.json) | Round 1 冻结验证脚本与全量结果（原样保留）。 |
| [`sim_harness.py`](sim_harness.py) | 确定性 SimC 运行封装、Welch t 检验、告警/marker 折叠断言与复合 DPS 拆解工具。 |
| [`test_rotation_optimization.py`](test_rotation_optimization.py) | 本阶段自动化完整性、V1/V2 SHA-256、零社区兜底、历史隔离、结果断言与 SimC 冒烟测试。 |

---

## 快速复现命令

前提：本机已安装 Phase 6 锁定的 SimC 二进制（默认 `~/.local/bin/simc`，可通过 `SIMC_BIN` 覆盖）。

```sh
# 1. 运行本阶段专项测试（含 V1/V2 冻结 SHA-256、零社区兜底、历史只读校验与 V1/V2 实时 SimC 冒烟复现）
python3 -m unittest research/rotation-optimization/test_rotation_optimization.py -v

# 2. 全量重跑 Round 2 6 套独立留出验证与消融（约 5 分钟，生成 v2-verification-results.json）
python3 research/rotation-optimization/verify_frozen_v2.py

# 3. 仓库严格综合验收（零跳过）
make accept
```
