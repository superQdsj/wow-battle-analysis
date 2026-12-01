# WoW 战斗分析

从 Warcraft Logs（WCL v2）真实高层大秘境日志中，按机制逐轮重建伤害、减伤、治疗与技能使用，输出带原始事件引用的结构化证据，再交给 AI 生成并审核职业攻略。当前样本为诸王之眠（Kings' Rest）+22/+24。

需要 Python 3.10 或更新版本，无第三方依赖。

## 快速开始

```sh
make test       # 单元测试（含 Phase 20 研究测试），汇报跳过数
make regress    # 全量离线回归：缓存指纹 + 三条生产流水线 + 研究复现，汇报跳过数
make accept     # 验收：上面两项的严格模式，任何跳过都算失败
```

依赖数据的测试和检查需要本地原始缓存（`data/`，不入库，见 [docs/data.md](docs/data.md)）。缺缓存时开发模式会跳过并汇报，退出码仍为 0，**这不算通过全量回归**；合并前用 `make accept`。从 Phase 20 或更早的工作区升级时，先执行 `python3 tools/migrate_data.py --apply`。

## 三条生产流水线

| 命令 | 用途 | 主要产物 |
| --- | --- | --- |
| `python3 main.py --offline --output results/run` | 单 Boss 单机制队列分析（默认：+24 黄金巨蛇 Serpentine Gust 十场冻结队列），含 Phase 9 冻结回归 | `guide-input.md`、`statistics.json`、`team-*/matrix.md`、`regression.json` |
| `python3 -m battle_analysis.dungeon --output results/p13` | 四 Boss 全机制重放（+22/+24 两场），技能审核与资源竞争 | `dungeon-input.json`、`guide-input.md`、各 Boss `allocation.json` |
| `python3 -m battle_analysis.dungeon_cohort --output results/p14` | 五场 +24 完整通关的队列汇总（含响应、生命周期、生存、名义冷却分配） | `cohort-summary.json`、各队各 Boss 证据 |

`main.py --help` 列出采集选项（`--discover`、`--manifest`、`--skill-reviews` 等）。统计口径见 [docs/architecture.md](docs/architecture.md)。

## 目录

| 目录 | 内容 | 维护方式 |
| --- | --- | --- |
| [`battle_analysis/`](battle_analysis) | 生产代码：采集、分析、聚合、校验、流水线 | 正式维护，改动须过回归 |
| [`knowledge/`](knowledge) | 机制配置、技能审核、冻结基线、数据布局表 | 正式维护，变更即改变分析结论 |
| [`cohorts/`](cohorts) | 样本清单（报告、战斗、缓存位置） | 冻结；新增队列另建文件 |
| [`guides/`](guides) | 攻略产物，每篇标注状态（Experimental / Audited / Published / Deprecated） | 目前没有 Published；`phase14/` 为 Deprecated（`DO_NOT_USE`），见 [guides/README.md](guides/README.md#状态) |
| [`research/`](research) | 各阶段研究：任务、实验脚本、证据、报告、盲测 | Phase 16、19、20 可复现；其余为快照 |
| [`archive/`](archive) | Phase 1–9 早期脚本与可视化 | 冻结，不再运行 |
| [`tools/`](tools) | 数据迁移、缓存指纹、全量回归 | 正式维护 |
| [`tests/`](tests) | 单元与离线集成测试；`tests/golden/` 为流水线输出指纹 | 正式维护 |
| [`docs/`](docs) | 架构、数据、开发约定、阶段历史 | 随改动更新 |
| `data/`、`results/` | 原始缓存与派生输入 / 可重建输出 | 不入库 |

## 文档

- [docs/architecture.md](docs/architecture.md)：模块职责、数据流、证据与统计口径
- [docs/data.md](docs/data.md)：数据根目录、路径解析、迁移
- [docs/development.md](docs/development.md)：测试与回归、修改配置、开展新研究阶段
- [docs/history.md](docs/history.md)：Phase 1–23 演进与各阶段产物位置
- [docs/phase15-issue-tracker.md](docs/phase15-issue-tracker.md)：Phase 15 审查问题收口状态（`FIXED` / `SUPERSEDED` / `DEFERRED` / `DO_NOT_USE`）
- [CLAUDE.md](CLAUDE.md)：给 AI Agent 的工作约定
