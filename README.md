# WoW 战斗分析

从 Warcraft Logs（WCL v2）的原始事件重建大秘境战斗，计算机制伤害、吸收、Buff 覆盖、技能使用与冷却，并输出可回查原始事件的证据。内置样本为诸王之眠 +22 / +24。

需要 Python 3.10 或更新版本，仅使用标准库。离线分析读取 `data/` 或 `WOW_DATA_ROOT` 指定的缓存，见 [数据目录与缓存](docs/data.md)。

## 跑一次，先看什么

第一次运行可以从单机制分析开始。它读取十场 +24 黄金巨蛇的离线日志。

```sh
python3 main.py --offline --output results/run
```

打开 `results/run/team-01/matrix.md`，可以直接看第一队每轮的伤害与技能覆盖。要看十队整体，打开 `results/run/statistics.json`，从 `byRound` 查逐轮统计，从 `timingByRole` 查施法时点分布。

| 想回答的问题 | 命令 | 先打开的主结果 |
| --- | --- | --- |
| 同一机制在多场战斗中怎么打？ | `python3 main.py --offline --output results/run` | `results/run/statistics.json` 中的 `byRound` 和 `timingByRole` |
| 两场诸王之眠的四个 Boss 分别发生了什么？ | `python3 -m battle_analysis.dungeon --output results/pilot` | `results/pilot/dungeon-input.json` 中的 `samples`，展开每场的 `bosses` 和 `betweenBosses` |
| 五场 +24 中，各队在哪些机制受伤、交技能或触发免死？ | `python3 -m battle_analysis.dungeon_cohort --output results/cohort` | `results/cohort/cohort-summary.json` 中的 `teams`，展开每队的 `bosses`，查看 `mechanics` 和 `survivalSummary` |

每次使用新的输出目录。各入口支持 `--help`。

### 从汇总追到原始事件

单机制明细位于 `team-*/`。两条副本流水线按 `<样本>/<Boss ID>/<机制键>/` 保存机制明细，Boss 级文件位于上一级目录。

| 文件 | 什么时候打开 |
| --- | --- |
| `matrix.md` | 想直接阅读一场战斗中某个机制的逐轮明细 |
| `evidence.json` | 想核对一次命中、吸收或施法。事件的 `ref` 指向原始缓存页及页内位置 |
| `observations.json` | 想查看副本里某个机制的施法、起手和命中计数。仅做事件计数的机制也会输出此文件 |
| `allocation.json` | 想查同一 Boss 的窗口重叠、技能共享或冷却提示 |
| `survival.json` | 想查致死、免死与战复的逐事件明细，由队列入口输出 |
| `anomalies.json` | 想检查未能归到机制的伤害、未匹配的吸收等异常 |

单机制入口还会输出 `sample-index.json`，用来定位每队的原始缓存和证据。`skill-review.json`、`skill-audit.json` 用于技能审核，冻结单机制样本还会生成 `regression.json` 用于基线校验。

## 目录

- [battle_analysis/](battle_analysis) 包含事件采集、计算、聚合和证据校验。
- [knowledge/](knowledge) 和 [cohorts/](cohorts) 提供机制与技能配置、样本清单及冻结基线。
- [tests/](tests) 和 [tools/](tools) 提供测试、离线回归与缓存迁移。
- 本地 `data/` 保存输入，`results/` 保存生成产物。两个目录均由 Git 忽略。

## WCL API 密钥

在线采集默认使用 **WCL v2 API**，凭证存放在项目根目录的 `.env`（已被 `.gitignore` 忽略，含 `WCL_CLIENT_ID`、`WCL_CLIENT_SECRET`，以及作为临时备用的 `WCL_V1_API_KEY`）。代码不会自动读取 `.env`，发起在线请求前需先将其导入环境变量（例如 `set -a; source .env; set +a`）。

## 验证

```sh
make test       # 单元与集成测试
make regress    # 三条分析流水线的离线输出回归
make accept     # 严格执行两项检查，任何跳过都算失败
```

计算口径见 [架构](docs/architecture.md)，配置修改与回归说明见 [开发约定](docs/development.md)。
