# Phase 8：DPS 对照与关键规则消融实验（Rotation DPS）

> **对应任务**：GitHub Issue #36（Epic #31） · **工作分支**：`research/rotation-dps`（基于 `origin/integrate/rotation-validation@ab1e0e9`）
> **冻结理论输入**：Phase 4 Policy `v1.0.0`（`research/rotation-policy/policy.json`，SHA-256 `4f34c60a5e35208be3360fb9242fa7bd69d8da7f9d53e08f74602b7e58d2ffab`）
> **留出清单校验**：Phase 5B `research/rotation-replay/holdout-manifest.json`（SHA-256 `3408ce022c12e7356229d587f0192a7913556be4e6fb8a9a72bd97da70f27fc2`）
> **锁定模拟环境**：`SimulationCraft 1210-01 for World of Warcraft 12.1.7.71319 Live`（`midnight@98b7c5e0d0598af4299c36b9dca1d89b25095914`）

本目录在严格控制变量的 SimulationCraft 单目标 Patchwerk 环境下，对 Phase 7 交付的五套标准策略开展双场景（固定 240s 与固定一亿血量）、多随机种子（每策略每场景 3,000 次有效迭代）正式基准对照，并围绕 7 组重点科学问题（实验 A–G）执行 233 组受控模拟与 16 组单迭代确定性时间轴审计，定量评估独立日志输出理论的真实伤害价值、规则副作用与理论缺口。

> **合规与冻结声明**：本阶段未修改 Phase 4 冻结理论（`research/rotation-policy/`）、未修改 Phase 5B 正式留出结果（`research/rotation-replay/`）、未修改 Phase 7 产物（`research/rotation-apl/`）、未删减社区默认 APL 任何逻辑、未触碰核心引擎（`battle_analysis/`、`knowledge/`、`data/`）及 `research/README.md`。全部 Phase 8 新增模拟假设均显式标注 `provenance = "simulation_experiment_hypothesis"`。

---

## 一、交付物目录

| 文件 | 职责 |
| --- | --- |
| [`experiment-plan.md`](experiment-plan.md) | 正式实验设计、控制变量协议（含 `max_time=2400` 防截断/防畸变论证）、探索与确认种子隔离方案与验收口径 |
| [`findings.md`](findings.md) | 核心研究结论、双场景正式基准对照表、策略 A → 社区基线 100% DPS 差距瀑布拆解、六大核心问题逐项回答及木桩 vs 大秘境适用边界 |
| [`ablation-report.md`](ablation-report.md) | 实验 A–G 完整消融与交互效应详报（含探索 vs 确认对照、资源溢出、诡谋承袭、舞内终结技、冷却排轴与单迭代时间轴证据） |
| [`scorecard.json`](scorecard.json) | 机器可读全量实验结果（233 组模拟均值/标准差/95% CI/分位数/TTK/Welch t 检验/资源与规则归因/时间轴审计） |
| [`experiment-matrix.json`](experiment-matrix.json) | 确定性生成的全部实验臂配置、参数与来源隔离清单 |
| [`configs.py`](configs.py) | 纯 Python 3.10+ 标准库实验矩阵定义与因子隔离 APL 构建器（复用 Phase 7 `generate_apl.py`） |
| [`run_experiments.py`](run_experiments.py) | 一键并行实验调度、统计计算与完整性校验脚本（原始 SimC `.simc/.json/.html/.log` 输出至 Git 忽略的 `results/rotation-dps/`） |
| [`test_rotation_dps.py`](test_rotation_dps.py) | Phase 8 专项单元测试与产物完整性校验套件 |

---

## 二、核心结论速览

| 策略 / 对照组 | 固定 240s（三种子 N=3,000） | 相对社区 | 固定 1 亿血量 TTK（三种子 N=3,000） | 相对社区 |
| --- | ---: | ---: | ---: | ---: |
| 社区默认 APL（`B0`） | `240,412.19 ± 251.03` | `100.00%` | `433.23 ± 0.43s` (`231,199 DPS`) | `100.00%` |
| 独立研究规则 + 最小兜底，无爆发（`B1` / A0） | `67,339.07 ± 85.69` | `28.01%` | `1,546.50 ± 0.82s` (`64,691 DPS`) | `27.98%` |
| 独立研究规则 + 推导启动 + 最小兜底（`B2` / 策略 A） | `192,029.28 ± 413.07` | `79.88%` | `521.13 ± 0.68s` (`192,346 DPS`) | `83.19%` |
| 独立研究规则 + 社区兜底（`B3` / 对照 B0） | `231,961.76 ± 254.27` | `96.48%` | `452.80 ± 0.46s` (`221,205 DPS`) | `95.68%` |
| 独立研究规则 + 推导启动 + 社区兜底（`B4` / 策略 B） | `228,571.19 ± 250.13` | `95.08%` | `465.56 ± 0.47s` (`215,147 DPS`) | `93.06%` |
| *实验 E 解耦对照：`E4`（研究 GCD 78.7% + 顶置社区冷却）* | *`239,333.71 ± 441.52` (主)* | *`99.44%`* | *`434.56 ± 0.73s` (`230,506 DPS`)* | *`99.72%`* |

---

## 三、一键复现与验收命令

在仓库（或 worktree）根目录执行，需已安装锁定版本 SimC `midnight@98b7c5e` 至 `~/.local/bin/simc`（或设置 `SIMC_BIN`）：

```sh
# 1. 重跑全量 233 组正式基准、探索扫描与消融实验 A-G 及 16 组时间轴审计（约 60 秒）
python3 research/rotation-dps/run_experiments.py --workers 10

# 2. 运行 Phase 8 专项测试（校验冻结哈希、86 行上限、来源隔离与 scorecard 完整性）
python3 -m unittest research/rotation-dps/test_rotation_dps.py -v

# 3. 运行 Phase 4 / 5B / 7 / 8 全套研究专项测试
python3 -m unittest research/rotation-policy/test_policy.py \
  research/rotation-replay/test_leakage.py \
  research/rotation-apl/test_rotation_apl.py \
  research/rotation-dps/test_rotation_dps.py -v

# 4. 仓库严格验收（零跳过）
make accept
```
