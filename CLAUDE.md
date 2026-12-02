# AI Agent 工作约定

先读 [README.md](README.md) 了解分析入口，按需查阅 [架构](docs/architecture.md)、[数据目录与缓存](docs/data.md) 与 [开发约定](docs/development.md)。

1. 生产代码位于 `battle_analysis/`，主命令入口为 `python3 -m battle_analysis.boss_timeline`（Boss 技能发现、Wowhead 对照、时间轴与循环识别）和 `python3 -m battle_analysis.defensive_strategy`（多专精 6 大口径防御策略分析）。`make blueprint` 重建整条蓝图链路（11 个 Boss 时间轴 → 防御排轴 → `prototype/` 门道雷达与卡片）。底层模块为 `paths`、`collector`、`events`、`buffs`、`skills`；旧流水线与微观分析库已移除，见 tag `legacy-dungeon-pipelines`。
2. 所有路径经 `battle_analysis/paths.py` 解析。原始缓存默认在 `data/`，worktree 可设置 `WOW_DATA_ROOT=<主工作区>/data` 共用缓存。分析只读缓存，运行结果写入 `results/` 或临时目录。
3. 优先复用 `data/` 中的本地缓存；需要补采时可直接发起 WCL v2 API 请求，但受限于 v2 rate limit，务必精简查询、避免重复拉取，并落盘缓存与记录请求响应。
4. 结论应能追溯到原始事件的 `文件#JSON Pointer`，并区分现场观察、条件推算与未知。未观察到施法时，技能可用性仍可能未知。
5. 改动前后跑回归，交付前运行 `make accept`。任何跳过都算验收失败。预期有结果差异时先逐项核对，再更新回归指纹（`python3 tools/regress.py --update-golden`）。
6. 交付后由用户审阅，未经明确要求不推送或合并 `main`。
