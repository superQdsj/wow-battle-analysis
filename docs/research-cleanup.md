# 研究结果清理

在该研究所属的 worktree 根目录运行。先结束写入该结果目录的实验任务。

```sh
python3 -m tools.clean_research rotation-optimization-gpt --dry-run
python3 -m tools.clean_research rotation-optimization-gpt --dry-run --verbose
python3 -m tools.clean_research rotation-optimization-gpt --apply
```

省略模式时执行 dry-run。工具统计文件数量和已分配字节。目录总占用可以用 `du -sk results/rotation-optimization-gpt` 实测。

## 用于其他专精或研究

在 `research/<研究名>/cleanup.json` 中配置该研究的策略。结果位于同一 worktree 的 `results/<研究名>/`。从本次 [策略](../research/rotation-optimization-gpt/cleanup.json) 的结构开始，替换为本研究的名称。

- `simc_batches` 必须逐个列出已确认可再生的开发批次。批次脚本应能根据保存的代码、候选定义、配置及种子重建输入。仅在单次运行目录具有匹配的 `metrics.json` 和输入 SHA-256 时，清理 `raw.json`、`run.log` 和 `input.simc`。工具保留指标和批次排名。新研究默认采用审计版本 2。兼容已验证可重新模拟的旧缓存时，可通过 `metrics_audit_versions` 声明支持的版本，其中 JSON `null` 表示旧版指标没有审计版本。
- `build_artifacts` 逐个列出已验证可以重建的对象文件或可执行文件，使用 `<名称>-build/<文件名>`。保留构建配置、源码和日志。
- 正式证据和 WCL 缓存应放在独立目录。未列出的批次、正式证据与缓存命名的路径、Git 跟踪文件、共享数据根和符号链接均受保护。清理前用 `--verbose` 检查路径清单。

## 两轮输出研究

本项目清理开发搜索及候选筛选批次中的可再生文件。第一轮旧指标若缺少升级所需的完整报告或运行日志，实验入口会重新运行该次 SimC，再生成当前审计版本的指标。续研的正式留出、资格实验、优先目标跟踪、关键消融、模型对照及真实构筑保留完整报告和输入。早期 `continuation-search-low` 中缺少完整指标的 637 次运行保留原始报告和日志，续研资源汇总脚本会读取这些记录。注册时记录 SHA-256 的开发汇总 JSON 也保留原文件，供独立验收比对。

续研 WCL 缓存位于 `results/rotation-optimization-gpt/continuation-wcl/`。第一轮耗点审计和续研装备转换还依赖历史 `rotation-discovery` 的原始缓存，复现时通过原入口的 `--raw` 参数指定。SimC 单机制探针可用原续研说明中的 `model_probe.py --simc-build ...` 重建，需锁定版本的本机构建。
