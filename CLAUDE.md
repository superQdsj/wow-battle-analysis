# AI Agent 工作约定

先读 [README.md](README.md) 了解分析入口，按需查阅 [架构](docs/architecture.md)、[数据目录与缓存](docs/data.md) 与 [开发约定](docs/development.md)。

1. 生产代码位于 `battle_analysis/`，命令入口为 `main.py`、`python3 -m battle_analysis.dungeon` 和 `python3 -m battle_analysis.dungeon_cohort`。
2. 所有路径经 `battle_analysis/paths.py` 解析。原始缓存默认在 `data/`，worktree 可设置 `WOW_DATA_ROOT=<主工作区>/data` 共用缓存。分析只读缓存，迁移使用 `tools/migrate_data.py`。运行结果写入 `results/` 或临时目录。
3. 优先复用 `data/` 中的本地缓存和 `--offline`；需要补采时可直接发起 WCL v2 API 请求，但受限于 v2 rate limit，务必精简查询、避免重复拉取，并落盘缓存与记录请求响应。
4. 保持 `knowledge/phase9-baseline.json`、现有 `cohorts/` 清单和 `data/experiments/` 对照产物冻结。清单里的旧路径由 `paths.resolve` 映射。
5. 结论应能追溯到原始事件的 `文件#JSON Pointer`，并区分现场观察、条件推算与未知。未观察到施法时，技能可用性仍可能未知。
6. 改动前后跑回归，交付前运行 `make accept`。任何跳过都算验收失败。预期有结果差异时先逐项核对，再更新回归指纹。
7. 交付后由用户审阅，未经明确要求不推送或合并 `main`。
