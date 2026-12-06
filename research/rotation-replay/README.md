# 真实战斗日志回放验证（Phase 5 · Stage 5A + 5B 完成）

本目录实现面向欺诈者敏锐盗贼（诸王之眠·黄金风蛇，Encounter `2139`）输出理论的**独立、严格防泄漏真实战斗日志回放验证体系**，并已完成 **Stage 5B 正式留出验证**（基于 Gate 1 冻结的 Phase 4 `v1.0.0` 决策引擎与 Stage 5A 冻结的 16 场全新留出样本，零事后调参拟合）。

> **核心结论速览**（完整报告见 [`replay-findings.md`](replay-findings.md)，机器可读指标与输入哈希见 [`replay-scorecard.json`](replay-scorecard.json)）：
> - **Mode A（施法节点对齐技能选择 · `N = 2,997`，16 场新留出）**：精确技能命中率 **`89.43%`**（`1,210/1,353`，覆盖 `45.15%`，逐玩家 `84.52%–96.30%`，排除同毫秒平局 **`94.26%`**）；纯多候选集合命中率 **`80.10%`**（`157/196`）；动作类别命中率 **`94.32%`**（`1,461/1,549`）；状态不足 `9.28%`（`278`，含严格三态未观测 `vanish_active=None` `267` 次）+ 理论显式未覆盖 `39.04%`（`1,170`）。
> - **Mode B（时间推进时机验证 · `gcd-aligned` 2,993 点 / `fixed-grid` 3,697 点）**：默认冻结基线不含主动爆发启动/等待规则，双网格均 **100.0% 诚实归入 `theory_timing_undefined`**（`explicit_wait = 0`、零误用 `core_gcd` 充当时机决策）；独立辅助实验启用 `cooldown_launch` 假设后，32.9% / 31.1% 决策点被不可观测的实时冷却/充能阻塞于 `unverifiable_state`（0 编造施法）。

## 模块与交付物清单

| 文件 | 职责 |
| --- | --- |
| [`holdout.py`](holdout.py) | Stage 5A 纯元数据候选筛选、与前 59 场四维去重核验、`holdout-manifest.json` 冻结，以及带 `--confirm-phase4-frozen` 保护的 Stage 5B 采集入口 |
| [`holdout-manifest.json`](holdout-manifest.json) | Stage 5A 冻结的 **16 场**全新留出样本元数据清单（SHA-256 `3408ce02...`，与前 59 场四维零交集，Stage 5B 原封不动消费） |
| [`leakage.py`](leakage.py) | 运行时因果防泄漏校验器：`ALLOWED_STATE_KEYS` 白名单、`FORBIDDEN_STATE_KEYS` 黑名单、非负间隔检查、Mode B 禁读施法快照断言、证据 `ref` 时间戳严格 `< t` 断言 |
| [`causal_state.py`](causal_state.py) | 严格因果状态重建（`CausalTimeline.state_at`）：保留三态光环（`None` 未观测、`0`/`False` 已观测未激活、`>=1`/`True` 激活）、因果 `build_matched` 与 `prior_action_confirmed_none`、GCD 就绪跟踪、能量快照溯源与同毫秒歧义审计；以及仅用于事后评分的爆发窗口切分（`extract_posthoc_windows`） |
| [`policy_adapter.py`](policy_adapter.py) | 解耦决策协议与 Phase 4 冻结适配器（`build_phase4_policy_adapter`）：落实 Gate 1 接口语义互反（Phase 4 `unresolved` -> Phase 5A `abstain`；Phase 4 `abstain` -> Phase 5A `unresolved`）、保留原始 `abstain_reason`、区分 `prior_action` 已知无前序 vs 日志未知，以及 Mode B `cooldown_launch` 独立隔离 |
| [`replay.py`](replay.py) | 双模式独立回放与评分 CLI（支持 `--policy phase4`、`--mode`、`--step-strategy both`、敏感性开关及独立辅助假设开关） |
| [`run_stage5b.py`](run_stage5b.py) | Stage 5B 一键复现与 `replay-scorecard.json` 导出脚本（含冻结哈希核验、主验证、敏感性对照、独立辅助实验与实录防泄漏压测） |
| [`test_leakage.py`](test_leakage.py) | 18 项独立单元测试：因果防泄漏、重叠窗口 1-to-1 去重、双通道隔离、三态 Buff、四级可验证性、Gate 1 Phase 4 接口语义互反与 `prior_action` 区分、Mode B 无回退隔离、冻结哈希与留出隔离 |
| [`replay-scorecard.json`](replay-scorecard.json) | **Stage 5B 机器可读正式留出验证评分卡**（含冻结策略与清单哈希、16 场原始缓存 SHA-256、Mode A/B 主指标、敏感性对照、严格隔离的辅助实验、防泄漏审计与可追溯案例） |
| [`replay-findings.md`](replay-findings.md) | **Stage 5B 完整留出验证报告**（两类验证分离呈现、逐规则与逐玩家分布、爆发结构验证、误差与未覆盖解剖、可追溯案例及泛化能力评估） |

## 两类验证口径（严格分离，互不替代）

### 验证模式 A：施法节点对齐的技能选择验证（`--mode cast-aligned`）

- **问题定义**：已知玩家在真实战斗时刻 `t` 按下了一次核心输出动作，仅以 `t` 之前的严格因果可观测状态为输入，调用 Phase 4 冻结策略（`scope="core_gcd"`, `mode="log_proxy"`），并与真实日志逐招对照。
- **严格分离难度层级**：
  1. **精确技能预测（`exact_spell`）**：仅统计 `single_action` 规则，绝不被候选集或动作类别污染。
  2. **候选技能集合（`candidate_set`）**：另单列 `multi_candidate_only` 子集（`GCD-030` / `GCD-035` / `GCD-045`）。
  3. **动作类别（`action_category`）**：统计 `builder` / `finisher` 方向正确率，另单列 `category_only`。
  4. **覆盖与未预测三分（`coverage_and_gaps`）**：`any_prediction_coverage_rate` + `insufficient_state_rate`（Phase 4 `unresolved` -> Phase 5A `abstain`）+ `theory_uncovered_rate`（Phase 4 `abstain` -> Phase 5A `unresolved`）= 100%。
- **因果与快照边界审计**：严格三态保留未观测光环（`None` 不静默转 `False`/`0`）；支持 `--strict-no-current-cast-energy` 与 `--no-same-ms-dance` 敏感性对照，并单列 `sensitivity_excluding_same_ms_ties`。

### 验证模式 B：按时间推进的时机验证（`--mode time-stepped`）

- **方法学披露**：`gcd-aligned` 与独立 `fixed-grid` 均属开环历史状态回放（`open_loop_historical_state: true`），不等同于闭环自主控制整场战斗。
- **时机隔离**：调用 Phase 4 `scope="cooldown_launch"`（默认 0 条启用规则），**严禁**将 `core_gcd` 技能选择规则冒充为主动施法时机决策，也**严禁**将 `abstain` / `unresolved` 解释为显式等待（`explicit_wait` 仅统计 `decision_kind == "wait"`）。
- **四级可验证性切分与双口径**：区分 `verifiable_cast` / `partially_verifiable` / `unverifiable_state` / `theory_timing_undefined`，同时输出窗口级（附重叠重复审计）与事件级 1-to-1 分通道（`gcd_core` / `off_gcd_burst`）匹配指标。

## 复现与验收命令

在仓库根目录执行（纯 Python 3.10+ 标准库）：

```sh
export PYTHONPATH=.

# 1. 运行 18 项防泄漏、时机边界与 Phase 4 接口语义单元测试
python3 research/rotation-replay/test_leakage.py

# 2. 独立核验 holdout-manifest.json 与前 59 场的四维零交集
python3 research/rotation-replay/holdout.py verify

# 3. （如本地尚未缓存 16 场原始事件流）导入 WCL 凭证后采集至 results/rotation-replay/raw/
set -a; source .env; set +a
python3 research/rotation-replay/holdout.py collect-stage5b --confirm-phase4-frozen

# 4. 一键离线复现 Stage 5B 正式留出验证、敏感性对照、独立辅助实验、实录防泄漏审计并导出 replay-scorecard.json
python3 research/rotation-replay/run_stage5b.py

# 5. 或单独调用 replay.py 运行默认冻结基线双模式回放
python3 research/rotation-replay/replay.py \
  --mode both \
  --step-strategy both \
  --manifest research/rotation-replay/holdout-manifest.json \
  --raw-root results/rotation-replay/raw \
  --probes-root results/rotation-replay/probes \
  --policy phase4 \
  --out-dir results/rotation-replay/stage5b-official \
  --save-traces

# 6. 仓库全量严格验收（零跳过）
make accept
```
