# 开发约定

## 测试与回归

```sh
make test      # tools/run_tests.py：分析测试，汇报跳过
make regress   # tools/regress.py：全量离线回归，汇报跳过
make accept    # 两者的 --strict：任何跳过都算失败，合并前必须通过
```

开发模式下缺缓存的测试和检查会跳过，退出码仍为 0，输出 `WARNING: incomplete ...`。`regress.py` 按每项检查实际读取的清单、缓存目录、派生输入和对照文件判断是否缺失，并列出缺失项。

`tools/regress.py` 在临时目录运行三条计算流水线。它将输出中的绝对路径替换为 `<REPO>` 和 `<DATA>`，然后逐文件比对 `tests/golden/pipelines.json` 中的 SHA-256。

- 纯重构必须 `make accept` 通过。
- 有意改变分析结果时，先说明原因并逐项检查差异，再执行 `python3 tools/regress.py --update-golden` 并把 `tests/golden/pipelines.json` 的变化和原因一起提交。
- `knowledge/phase9-baseline.json` 是 Phase 9 冻结指纹，不随新口径更新；改变 80 ms 控制组结果属于回归错误。

## 修改知识配置

| 要做的事 | 改哪里 | 之后 |
| --- | --- | --- |
| 新增或修正单 Boss 机制（NPC、施法、伤害 ID、容差） | `knowledge/encounters.json` | `make regress`，检查 `regression.json` |
| 诸王之眠四 Boss 机制目录 | `knowledge/dungeon-mechanics.json` | `make regress` |
| 技能审核结论、名义冷却、副本补充归因与派系/施法关联策略 | `knowledge/dungeon-skills.json` | `make regress` |
| 基础技能归因规则（`SkillConfig` / `BASE`） | `battle_analysis/skills.py` | 补单元测试，`make regress` |
| 技能审核原文（main.py） | `knowledge/skill-reviews.json` | 复现含该来源的样本会被校验 |

配置写入有证据的结论。证据不足的技能保留观察标签，不推断使用次数或效果。

## 代码风格

- 仅用标准库。路径一律经 `battle_analysis.paths`。
- 输出 JSON 统一 `ensure_ascii=False, indent=2` 并以换行结尾（`pipeline.write_json`），保证逐字节可复现。
- 写输出目录先在临时目录完成再重命名，失败时不留半成品（见 `main.py`、`dungeon.py`）。
- 原始事件只读。每条结论都应能追溯到 `ref`。
