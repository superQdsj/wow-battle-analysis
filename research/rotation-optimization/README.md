# Phase 8.5：独立职业输出策略探索与优化（欺诈者敏锐盗贼）

> **所属总 Issue**：[#31](https://github.com/superQdsj/wow-battle-analysis/issues/31) · **本阶段 Issue**：[#38](https://github.com/superQdsj/wow-battle-analysis/issues/38) · **工作分支**：`research/rotation-optimization`（基于 `research/rotation-dps@697b9fa`，独立 worktree，未修改任何 Phase 4–8 冻结产物）

本目录记录以**欺诈者敏锐盗贼**为首个对象、在公平可复现条件下自主探索并优化独立输出策略的完整研究产物。最终交付的两套**零社区兜底**独立策略在 Phase 8 官方 3 种子基准（N=3,000）上分别超越 SimC 社区默认 APL **`+7,409.9 DPS`（`+3.08%`, 240s）与 `+8,361.2 / +8,422.2 DPS`（`+3.62% / +3.64%`, `-14.96s / -15.07s TTK`, 100M HP）**，并在 **24 组未参与优化的独立留出场景中胜出 23 组**（含 `DungeonSlice +4.16% / +4.80%`、`bugs=0 +3.09% / +3.86%`、4 套未见构筑/天赋/种族/无套装 8/8 全胜）。

---

## 核心产物导航

| 文件 | 用途说明 |
| --- | --- |
| [`findings.md`](findings.md) | **最终研究报告**：直接回答五大核心问题、机制根因拆解、24 组留出验证矩阵、大秘境实战边界、玩家操作建议与跨专精方法论推广。 |
| [`experiment-design.md`](experiment-design.md) | 实验设计、公平性红线、规则来源标签规范、探索 vs 独立留出验证隔离协议。 |
| [`exploration-log.md`](exploration-log.md) | 完整迭代探索过程日志（源码诊断 + Rounds 1–7 正反假设记录 + 留出反过拟合复盘）。 |
| [`apls/opt_independent_v1.simc`](apls/opt_independent_v1.simc) | **冻结主独立策略**（45 行可执行规则，0% 社区兜底，逐行标注来源，SHA-256 `12054208...`）。 |
| [`apls/opt_practical_mplus_v1.simc`](apls/opt_practical_mplus_v1.simc) | **冻结大秘境实用精简版**（42 行可执行规则，0% 社区兜底，零 `last_used` 微操计时，SHA-256 `e05e938f...`）。 |
| [`profiles/`](profiles/) | 4 套未参与探索的独立留出验证角色档案（MID2 高急速矮人+Omnium 符文、非死亡之舞终结、无影遁兽人、关闭午夜 S2 套装）。 |
| [`sim_harness.py`](sim_harness.py) | 确定性 SimC 运行封装、Welch t 检验、告警/marker 折叠断言与复合 DPS 拆解工具。 |
| [`verify_frozen.py`](verify_frozen.py) | 一键复现全部 6 套冻结独立验证套件（约 3 分钟，生成 `verification-results.json`）。 |
| [`verification-results.json`](verification-results.json) | 机器可读的 6 套独立验证与 12 项留出消融全量结果。 |
| [`test_rotation_optimization.py`](test_rotation_optimization.py) | 本阶段自动化完整性、SHA-256、历史隔离、结果断言与 SimC 冒烟测试。 |

---

## 快速复现命令

前提：本机已安装 Phase 6 锁定的 SimC 二进制（默认 `~/.local/bin/simc`，可通过 `SIMC_BIN` 覆盖）。

```sh
# 1. 运行本阶段专项测试（含冻结 SHA-256、零社区兜底、历史文件只读校验与实时 SimC 冒烟复现）
python3 -m unittest research/rotation-optimization/test_rotation_optimization.py -v

# 2. 全量重跑 6 套独立留出验证与 12 项消融（约 3 分钟，覆盖 verification-results.json）
python3 research/rotation-optimization/verify_frozen.py

# 3. 仓库严格综合验收（零跳过）
make accept
```
