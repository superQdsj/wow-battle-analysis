# 阶段历史

| 阶段 | 主题 | 主要产物（Phase 21 后的位置） | 提交 |
| --- | --- | --- | --- |
| 1–5 | 黄金巨蛇单场探索：治疗、团队减伤时间轴 | `archive/early/` | 18ff073（首个提交） |
| 6–7 | 单场重放、技能库、覆盖审计 | `archive/phase06/`、`archive/phase07/` | 18ff073 |
| 8 | 多 Boss 机制配置（姆沁巴、议会、达萨） | `archive/phase08/` | 18ff073 |
| 9 | 十场 +24 黄金巨蛇冻结队列与防御时点 | `archive/phase09/`、`cohorts/golden-serpent-plus24.json`、`knowledge/phase9-baseline.json` | 18ff073 |
| 10 | 神圣骑士、敏锐盗贼攻略与独立审核 | `guides/phase10/` | c77c439 |
| 11 | 统一证据流水线 `battle_analysis` 与 `main.py` | `battle_analysis/` | 083df3f |
| 12 | 生产验证：冷、热缓存，榜单发现 | `research/phase12/`、`data/derived/phase12-cold/` | 无独立提交，记录原仅存于本地 `results/phase12/`，Phase 21 收录 |
| 13 | 诸王之眠四 Boss 全机制分析 | `battle_analysis/dungeon.py`、`knowledge/dungeon-*.json`、`research/phase13/` | 12dfa2d |
| 14 | 五场 +24 完整通关与五职业攻略 | `battle_analysis/dungeon_cohort.py`、`guides/phase14/` | 70c19cb、9ea4f2e |
| 15 | 攻略事实准确性与数据能力独立审计 | `research/phase15/` | b575e18 |
| 16 | 响应候选、DamageDone 返伤证据、Drain Fluids 实验 | `battle_analysis/responses.py`、`damage_done.py`、`research/phase16/` | aabd717 |
| 17 | 机制生命周期与逐人命中汇总（达萨 Gilded） | `analyzer.round_lifecycle`、`research/phase17/` | 7b896e3 |
| 18 | 生存分析：致死、免死、战复 | `battle_analysis/survival.py`、`research/phase18/` | 5b6cbe9 |
| 19 | 冷却可用性：暗影斗篷、法术反射 | `battle_analysis/cooldown.py`、`research/phase19/` | 061c9f7、d927a03 |
| 20 | 敏锐盗贼高端微操与留出集验证 | `research/phase20/`、`guides/phase20/` | 98baae7、23f2315 |
| 21 | 工程化重构：目录分层、数据根目录、回归工具、文档 | 本文档、`tools/`、`docs/` | e77e8b4 |
| 22 | 分析引擎能力统一与沉淀：不可变 `SkillConfig`、`events`/`buffs`/`replay`/`mitigation` 公共模块、语义修正与 Phase 15 问题结构化证据 | `battle_analysis/{events,buffs,replay,mitigation}.py`、`research/phase22/` | 分支 `phase22-engine` |
| 23 | 最小纠错与历史审查收尾：四项重点问题核实修复（ISS-001/007/010/012）、隔离 Phase 14 历史攻略、同步知识入口与收口 `phase15-issue-tracker.md` | `docs/phase15-issue-tracker.md`、`research/phase23/progress.md` | 分支 `phase23-cleanup` |

## Phase 21 路径对照

| Phase 20 及以前 | Phase 21 |
| --- | --- |
| `phase13/run.py` → `python3 -m phase13.run` | `battle_analysis/dungeon.py` → `python3 -m battle_analysis.dungeon` |
| `phase14/analyze_cohort.py` | `battle_analysis/dungeon_cohort.py` |
| `battle_analysis/mechanics.json` | `knowledge/encounters.json` |
| `battle_analysis/skill_reviews.json` | `knowledge/skill-reviews.json` |
| `battle_analysis/phase9_baseline.json` | `knowledge/phase9-baseline.json` |
| `phase13/mechanics.json`、`phase13/skills.json` | `knowledge/dungeon-mechanics.json`、`knowledge/dungeon-skills.json` |
| `phase9/cohort.json` | `cohorts/golden-serpent-plus24.json` |
| `phase13/samples.json`、`phase14/samples.json` | `cohorts/kings-rest-pilot.json`、`cohorts/kings-rest-plus24.json` |
| `phase10/*.md`、`phase14/*.md` | `guides/phase10/`、`guides/phase14/` |
| `experiments/phase20/` → `python3 -m experiments.phase20.run_analysis` | `research/phase20/` → `python3 -m research.phase20.run_analysis` |
| `experiments/drain_fluids/` | `research/phase16/drain_fluids/` |
| `results/phase19/`（脚本与证据） | `research/phase19/` |
| `phase6`–`phase9/`、根目录 HTML | `archive/` |
| `raw/`、`phase*/**/raw/`、`results/phase1{2,3,4}/cache/` | `data/wcl/`（Boss 间与补充页在 `data/wcl/supplementary/`） |
| `results/experiments/` | `data/experiments/` |
| `results/phase12/cold/` | `data/derived/phase12-cold/` |
| `results/phase14/replay/` | `data/derived/phase14-replay/` |
| `results/phase16/damage-done/cache/` | `data/derived/phase16-damage-done/` |
| `.wcl-cache`（默认缓存） | `data/wcl` |
