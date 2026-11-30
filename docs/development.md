# 开发约定

## 测试与回归

```sh
make test      # tools/run_tests.py：tests/ 与 research/phase20 测试，汇报跳过
make regress   # tools/regress.py：全量离线回归，汇报跳过
make accept    # 两者的 --strict：任何跳过都算失败，合并前必须通过
```

开发模式下缺缓存的测试和检查会跳过，退出码仍为 0，输出 `WARNING: incomplete ...`。`regress.py` 按每项检查实际读取的清单、缓存目录、派生输入和对照文件判断是否缺失，并列出缺失项。

`tools/regress.py` 依次执行：

| 检查 | 对照 |
| --- | --- |
| `cache` | 旧路径下 410 个 JSON 的 Phase 19 指纹 `1621cb46…`，确认原始缓存未被改动 |
| `main`、`dungeon`、`dungeon_cohort` | 三条流水线完整输出，逐文件 SHA-256 与 `tests/golden/pipelines.json` 比对（绝对路径替换为 `<REPO>`、`<DATA>`） |
| `phase16_drain_fluids`、`phase19_experiment`、`phase19_guide_input`、`phase20_evidence`、`phase22_mitigation_probe`、`phase22_issue_evidence` | 研究脚本以 `--output` 写入临时目录，与入库或冻结对照文件逐字节比对；对照文件只读，检查后再核对其哈希 |

- 纯重构必须 `make accept` 通过。
- 有意改变分析结果时，先说明原因并逐项检查差异，再执行 `python3 tools/regress.py --update-golden` 并把 `tests/golden/pipelines.json` 的变化和原因一起提交。
- `knowledge/phase9-baseline.json` 是 Phase 9 冻结指纹，不随新口径更新；改变 80 ms 控制组结果属于回归错误。

## 修改知识配置

| 要做的事 | 改哪里 | 之后 |
| --- | --- | --- |
| 新增或修正单 Boss 机制（NPC、施法、伤害 ID、容差） | `knowledge/encounters.json` | `make regress`，检查 `regression.json` |
| 诸王之眠四 Boss 机制目录、攻略提示 | `knowledge/dungeon-mechanics.json` | `make regress` |
| 技能审核结论、名义冷却、副本补充归因与派系/施法关联策略 | `knowledge/dungeon-skills.json` | `make regress` |
| 基础技能归因规则（`SkillConfig` / `BASE`） | `battle_analysis/skills.py` | 补单元测试，`make regress` |
| 技能审核原文（main.py） | `knowledge/skill-reviews.json` | 复现含该来源的样本会被校验 |

配置写入有证据的结论。证据不足的技能保留观察标签，不推断使用次数或效果。

## 开展新研究阶段

1. 从最新 `main` 建分支或 worktree。worktree 没有 `data/`，设置 `WOW_DATA_ROOT=<主工作区>/data` 共用缓存。
2. 在 `research/phaseNN/` 放任务说明、实验脚本、结构化证据和报告。脚本通过 `battle_analysis.paths` 读取清单和缓存，输出写到本目录或 `results/phaseNN/`，不写入 `data/`。
3. 默认零新增 WCL 请求。区分现场观察、条件推算与未知。
4. 结论稳定后再做最小集成：把规则移入 `battle_analysis/` 或 `knowledge/`，补测试，更新 golden 并说明差异。
5. 正式攻略放 `guides/phaseNN/`，盲测与审核记录放 `research/phaseNN/`。
6. 在 [history.md](history.md) 和 [research/README.md](../research/README.md) 登记本阶段。

## 代码风格

- 仅用标准库。路径一律经 `battle_analysis.paths`。
- 输出 JSON 统一 `ensure_ascii=False, indent=2` 并以换行结尾（`pipeline.write_json`），保证逐字节可复现。
- 写输出目录先在临时目录完成再重命名，失败时不留半成品（见 `main.py`、`dungeon.py`）。
- 原始事件只读。每条结论都应能追溯到 `ref`。
