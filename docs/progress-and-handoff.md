# 执行进度与交接文档（Progress & Handoff）

> 更新时间：2026-12-02 01:06  
> 当前分支：`feat/boss-cycle-and-spec-defensives`（基于 `main` `04512a7`）  
> 总计划：[docs/boss-cycle-and-defensives-plan.md](boss-cycle-and-defensives-plan.md)

---

## 1. 里程碑状态总览

| 里程碑 | 状态 | 关键产出 / Commit |
| --- | --- | --- |
| M0：切分支 & 初始规划与规范提交 | ✅ 已完成 | `bb2b5a5`（`CLAUDE.md`、`docs/boss-cycle-and-defensives-plan.md`），基线 `make accept` 94 tests + 3 regressions 通过 |
| M1：阶段一 Step 1（能力盘点 + 通用引擎 + 黄金巨蛇 2139 闭环） | ✅ 已完成（即将提交） | `boss_discovery.py`、`boss_cycles.py`、`boss_timeline.py`、`knowledge/boss-abilities.json`、`tests/test_boss_cycles.py`、`docs/stage1-step1-inventory-and-golden-serpent.md`；20/20 场 2139 检出 65.0s 7-技能循环（100% 匹配）；`make accept` 104 tests + 3 regressions 全过 |
| M2：阶段一 Step 2（诸王之眠全部 4 个 Boss：2139 / 2142 / 2140 / 2143） | 🔄 进行中 | 已完成 2142/2140/2143 6 场时间轴与 Wowhead Tooltip 前置调研；下一步扩展 `knowledge/boss-abilities.json` 与 `boss_cycles.py` 多阶段/议会/漂移支持并验证 4 Boss |
| M3：阶段一 Step 3（泛化至 2 个新赛季副本 +24：Ruby Life Pools & Temple of Sethraliss） | 🔄 采集中 | 已通过精简 WCL 查询确认 Midnight Season 2（Zone 55）榜单，备用 `antigravity` 账号正在采集 RLP（5 场×3 Boss）、ToS（4 场×4 Boss）及 5 场多专精 KR 2139 落盘至 `data/wcl/research-v1/` |
| M4：阶段二（多专精防御应对策略：≥6 DPS + ≥3 治疗，6 大口径） | ⏳ 待开始 | 依赖 M2/M3 引擎与 `data/wcl/research-v1/` 多专精数据（预计覆盖 5 治疗 + 10+ DPS 专精） |
| M5：总报告沉淀与最终验收 | ⏳ 待开始 | 汇总 `docs/boss-cycle-and-defensives-report.md` 并最终运行 `make accept` |

---

## 2. 关键缓存与产物路径

- 既有基线缓存（只读）：`data/wcl/`（20 场诸王之眠，38 个拉怪目录 + `supplementary/` 2 场试点 debuffs/interrupts）
- 赛季元数据与榜单缓存：
  - `data/wcl/world-data-expansions.json`（确认 Midnight Season 2 = Zone 55）
  - `data/wcl/rankings-61762/page-0001.json`（Kings' Rest +24）
  - `data/wcl/rankings-112521/page-0001.json`（Ruby Life Pools +24）
  - `data/wcl/rankings-61877/page-0001.json`（Temple of Sethraliss +24）
- 新增研究采集缓存（独立命名空间）：`data/wcl/research-v1/`（`ruby-life-pools/`、`temple-of-sethraliss/`、`kings-rest-extra-2139/`，`manifest.json`、`collection-log.json`）
- Step 1 离线验证输出：`results/boss-2139/`

---

## 3. 下一步行动

1. 提交 M1（Step 1 代码、测试、知识库与文档）。
2. 派发 `codex` 推进 M2（Step 2）：扩展 `knowledge/boss-abilities.json` 覆盖 2142 / 2140 / 2143，增强 `boss_cycles.py` 处理多阶段（2143 P1 44s / P2 47s）、多目标议会 + 灵魂循环（2140 Kula/Aka'ali/Zanazal）与机制扰动漂移（2142 Open Coffin），跑通全部 4 Boss 并补充测试与文档。
3. 待 `antigravity` 完成 `data/wcl/research-v1/` 采集后，派发子任务验证 Step 3（RLP + ToS 全部 7 个新 Boss 的技能还原、Wowhead 对照与循环识别）。
4. 推进阶段二：构建 `knowledge/defensive-skills.json`（覆盖 6 大防御口径）与 `battle_analysis/defensive_strategy.py`，输出 ≥6 DPS + ≥3 治疗专精的高层实战防御应对策略报告。

---

## 4. 已知约束与边界

- 原始标准 5 流缓存不含 `Deaths`、`Dispels`、`CombatantInfo` 与全量 `Debuffs`/`Interrupts`（仅试点 2 场有补充 debuffs/interrupts）；分析与报告中需显式区分“现场观察”、“条件推算”与“未知”。
- 所有改动必须保持 `knowledge/phase9-baseline.json`、`cohorts/*`、`data/experiments/*` 与 `make accept` 黄金指纹不变。
