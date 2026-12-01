# AI Agent 工作约定

本项目从 WCL 原始日志重建大秘境战斗，产出带原始事件引用的证据与攻略。先读 [README.md](README.md)，再按任务读 [docs/](docs)。

## 先知道的事

- 生产代码只在 `battle_analysis/`；入口是 `main.py`、`python3 -m battle_analysis.dungeon`、`python3 -m battle_analysis.dungeon_cohort`。
- 所有路径经 `battle_analysis/paths.py`。不要拼 `__file__`，不要硬编码 `results/...`、`raw`、`phase*/`。
- 原始缓存在 `data/`（不入库，`WOW_DATA_ROOT` 可覆盖）。worktree 里没有 `data/`：`export WOW_DATA_ROOT=<主工作区>/data`。
- `cohorts/*.json` 里的旧路径是有意保留的冻结标识，由 `paths.resolve` 映射；不要“修正”它们（原因见 [docs/data.md](docs/data.md#路径解析规则)）。
- `archive/` 是不运行的历史；`research/phaseNN/` 是阶段记录，报告原文中的旧路径按 [docs/history.md](docs/history.md#phase-21-路径对照) 换算。

## 必须遵守

1. **只读原始数据。** 不修改、移动或删除 `data/` 下的文件（迁移只能用 `tools/migrate_data.py`）。研究输出写到 `research/phaseNN/` 或 `results/`。
2. **默认零 WCL 请求。** 用 `--offline` 和现有缓存。需要补采时先征得同意并记录请求与响应。
3. **改动前后跑回归。** 开发中用 `make test`、`make regress`；交付或合并前必须 `make accept`（严格模式，任何跳过即失败）。开发模式退出码为 0 但有 `skipped` 时，不得汇报为“回归通过”。纯重构必须全部 `ok`；有意改变结果时说明原因、逐项核对差异后才 `--update-golden`。
4. **不动冻结基线。** `knowledge/phase9-baseline.json`、`cohorts/` 已有条目、`research/` 历史证据文件、`data/experiments/` 对照产物不随新口径改写。复现时用 `--output` 写到 `results/` 或临时目录（`make regress` 覆盖的 Phase 16、19、20 脚本都支持；Phase 17、18 脚本会写回本目录，重跑后用 `git diff` 核对）。
5. **攻略不等于知识。** 只有 `guides/` 中状态为 Published 的攻略可直接当作已确认事实引用。Audited、Experimental 的攻略可作为研究线索和假设来源，采用前须回查原始事件或结构化证据；标记为 Deprecated / `DO_NOT_USE` 的历史研究产物（如 `guides/phase14/`）**不得作为可信输入**。Phase 15 历史审查的未关闭项已收口至 [docs/phase15-issue-tracker.md](docs/phase15-issue-tracker.md)，只限制具体不可靠数据与历史结论，**不阻断项目继续正常开发**（[guides/README.md](guides/README.md#状态)）。
6. **证据先于结论。** 每条结论能追溯到 `文件#JSON Pointer`。区分现场观察、条件推算与未知；没有施放记录不等于技能不可用。
7. **不自动合并。** 阶段分支完成后交给人审阅，不推送、不合并 `main`，除非明确要求。

## 常见任务

| 任务 | 看哪里 |
| --- | --- |
| 改机制或技能配置 | [knowledge/README.md](knowledge/README.md)、[docs/development.md](docs/development.md#修改知识配置) |
| 理解分析逻辑与统计口径 | [docs/architecture.md](docs/architecture.md) |
| 新研究阶段 | [docs/development.md](docs/development.md#开展新研究阶段)、[research/README.md](research/README.md) |
| 生成或审核攻略 | [guides/README.md](guides/README.md#攻略提炼与审核原则) |
| 找某阶段的产物 | [docs/history.md](docs/history.md) |
| 查 Phase 15 审查问题状态与能力边界 | [docs/phase15-issue-tracker.md](docs/phase15-issue-tracker.md) |
| 缓存缺失或路径报错 | [docs/data.md](docs/data.md)；`python3 tools/migrate_data.py` 预览，`python3 tools/cache_integrity.py` 核对 |

## 命令速查

```sh
make test                                   # 单元测试（约 10 秒），汇报跳过
make regress                                # 全量离线回归（约 15 秒），汇报跳过
make accept                                 # 验收：严格模式，跳过即失败
python3 tools/regress.py --only main        # 单项回归
python3 main.py --offline --output results/run
python3 -m battle_analysis.dungeon --output results/p13
python3 -m battle_analysis.dungeon_cohort --output results/p14
```

输出目录必须是新目录或空目录。
