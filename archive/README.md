# 归档

Phase 1–9 的早期脚本、单场结果与可视化，按原样保存，不再维护或运行。其功能已由 `battle_analysis/` 取代。

| 目录 | 内容 |
| --- | --- |
| `early/` | Phase 1–5 黄金巨蛇治疗与团队减伤的 HTML 可视化（同名 JSON 为本地生成数据，未入库） |
| `phase06/`、`phase07/` | 单场采集、分析、技能库与冻结代码 |
| `phase08/` | 姆沁巴、议会、达萨机制配置与三场结果 |
| `phase09/` | 十场冻结队列的构建、汇总与可视化脚本 |

这些脚本按原目录结构相互导入并引用旧缓存位置，在当前布局下无法直接运行。需要复现时检出 Phase 20 提交（`23f2315`），并先执行 `python3 tools/migrate_data.py --revert`。

Phase 9 的冻结结论仍在使用：队列在 `cohorts/golden-serpent-plus24.json`，指纹在 `knowledge/phase9-baseline.json`，由 `main.py` 的回归核对。
