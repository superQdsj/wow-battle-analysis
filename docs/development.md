# 开发约定

## 测试与回归

```sh
make test      # tools/run_tests.py：单元与集成测试，汇报跳过
make regress   # tools/regress.py：通用流水线全量离线回归，汇报跳过
make accept    # 两者的 --strict：任何跳过都算失败，合并前必须通过
```

开发模式下缺缓存的测试和检查会跳过，退出码仍为 0，输出 `WARNING: incomplete ...`。`regress.py` 会检查所需 encounter 在 `data/wcl` 下是否存在缓存拉怪目录，缺失时列出缺失项。

`tools/regress.py` 在临时目录运行核心通用流水线（`boss_timeline_2139`、`boss_timeline_2140`、`defensive_strategy`）。它将输出中的临时输出目录、数据根目录和仓库根目录替换为 `<OUT>`、`<DATA>`、`<REPO>`，然后逐文件比对 `tests/golden/pipelines.json` 中的 SHA-256。比对前先用 `tools/evidence_check.py` 解析输出里的全部证据指针：断链、未知前缀、字段与原始事件不一致，或 `summary.json` 的 `eventIds` 在 `events.json` 中找不到，都会让该项失败。

- 纯重构必须 `make accept` 通过。
- 有意改变分析结果时，先说明原因并逐项检查差异，再执行 `python3 tools/regress.py --update-golden` 并把 `tests/golden/pipelines.json` 的变化和原因一起提交。

## 修改知识配置

| 要做的事 | 改哪里 | 之后 |
| --- | --- | --- |
| 新增或修正 Boss 机制与 Wowhead 对照（多副本通用） | `knowledge/boss-abilities.json` | 补/跑 `test_boss_cycles.py` 与 `make accept` |
| 新增或修正各专精 6 大口径防御技能目录 | `knowledge/defensive-skills.json` | 补/跑 `test_defensive_strategy.py` 与 `make accept` |
| 跨技能证据口径（施法关联时限、吸收分类） | `battle_analysis/skills.py` | 补单元测试并跑 `make accept` |

配置写入有证据或经 Wowhead 核验的结论。证据不足的技能保留观察标签，不推断未观测的使用次数、天赋来源或效果。

## 代码风格

- 仅用 Python 3.10+ 标准库。路径一律经 `battle_analysis.paths`。
- 输出 JSON 统一 `ensure_ascii=False, indent=2` 并以换行结尾（`paths.write_json`），保证逐字节可复现。
- 写输出目录先在临时目录完成再重命名，失败时不留半成品（见 `boss_timeline.py`、`defensive_strategy.py`）。
- 原始事件只读。每条结论都应能追溯到 `ref`。
