# 研究阶段

每个阶段一个目录，保存任务说明、实验脚本、结构化证据、报告与盲测记录。研究结论经最小集成进入 `battle_analysis/` 或 `knowledge/` 后，本目录仍保留当时的原始记录。

| 阶段 | 状态 | 入口 / 内容 |
| --- | --- | --- |
| [phase12](phase12) | 快照 | 生产验证报告、冷热缓存测量、请求日志 |
| [phase13](phase13) | 已集成 | 四 Boss 流水线说明 → `python3 -m battle_analysis.dungeon` |
| [phase15](phase15) | 快照 | 审计任务书与四 Boss、全局审计报告；脚本含硬编码绝对路径，不再运行。`computed-stats.json`（1–2 MB）未收录，原件在本地 `results/phase15/audit/` |
| [phase16](phase16) | 可复现 | `python3 -m research.phase16.drain_fluids.run`（默认输出 `results/phase16/drain-fluids/candidates.json`，与冻结对照 `data/experiments/drain-fluids/candidates.json` 比对）；`arc_lightning_reflection/verify.py` 为当时脚本快照；攻略盲测记录 |
| [phase17](phase17) | 快照，可重跑 | `python3 research/phase17/experiment_dazar_gilded.py`；重跑结果多出 7b896e3 之后的配置字段，入库 JSON 保留原始版本 |
| [phase18](phase18) | 可复现 | `python3 research/phase18/experiment_{council,dazar}_deaths.py`，输出与入库文件逐字节一致 |
| [phase19](phase19) | 可复现 | `python3 -m research.phase19.experiment`、`verify_spell_reflection`、`build_guide_input`；见下方说明 |
| [phase20](phase20) | 可复现 | `python3 -m research.phase20.run_analysis [--output FILE]`（默认覆盖本目录 `evidence.json`）；`python3 -m unittest research/phase20/test_phase20.py` |
| [phase22](phase22) | 可复现 | 引擎能力统一与沉淀：`mitigation_probe.py`（减伤反推双调用方验证，输出 `mitigation-probe.json`）、`issue_evidence.py`（Phase 15 ISS-002/003/005/019 结构化证据，输出 `issue-evidence.json`）、`progress.md`（进度、golden 变更汇总与问题解决度说明） |
| [phase23](phase23) | 收尾记录 | Phase 15 审查收尾与最小纠错：`progress.md`（四项核实修复、历史攻略隔离与 `docs/phase15-issue-tracker.md` 收口记录） |

可复现阶段由 `make regress` 持续核对（Phase 16、19、20、22）。Phase 18 需手动重跑核对。

## 读历史记录时的路径对照

Phase 21 之前写成的报告、迭代日志和提示词保留原文，其中的路径按 [docs/history.md](../docs/history.md#phase-21-路径对照) 换算。`file:///Users/...` 形式的绝对链接同理。研究脚本改为经 `battle_analysis.paths` 读取清单与缓存，旧缓存路径通过 `knowledge/data-layout.json` 解析。

## 说明

- Phase 19 的 `--archive` 参数默认为当前仓库。`spell-reflection-verification.json` 保留 Phase 19 原始版本；按新布局重跑时，只有 17 处 `rawFile` 从 `results/phase16/damage-done/cache/...` 变为 `data/derived/phase16-damage-done/...`，其余逐字节一致。
- 本地 `results/phase20/` 中有一份早期草稿（引用已不存在的 `analyze_micro_tech.py`），被本目录的最终版本取代，未收录。
- `results/phase16`–`phase18` 的 `verification/` 目录是流水线重放输出（每个 100 MB 以上），可重新生成，未收录。
