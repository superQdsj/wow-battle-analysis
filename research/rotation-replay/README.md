# 真实战斗日志回放验证（Phase 5 · Stage 5A）

本目录实现面向敏锐盗贼（诸王之眠·黄金风蛇，Encounter `2139`）输出理论的**独立、严格防泄漏真实战斗日志回放验证框架**。当前交付为 **Stage 5A**（回放引擎、两类验证口径、因果防泄漏与边界测试、全新留出样本元数据冻结），等待 Phase 4（#32）输出决策规则冻结并合入 `integrate/rotation-validation` 后进入 **Stage 5B** 执行正式留出验证。

> **Stage 5A 严格边界**：本阶段未采集、未读取任何新留出样本的输出事件流（`casts`、`buffs`、`debuffs`、`resources`、`damage`、`deaths`、`combatant`）；仅通过轻量适配层与占位 mock 完成回放工具与防泄漏测试，不自建另一套输出规则系统，亦不补全 Phase 4 尚未定义的时机/等待规则。

## 模块清单

| 文件 | 职责 |
| --- | --- |
| [holdout.py](holdout.py) | Stage 5A 纯元数据候选筛选、与前 59 场四维去重校验、冻结 `holdout-manifest.json`；以及带 `--confirm-phase4-frozen` 显式确认开关的 Stage 5B 采集入口（Stage 5A 未运行） |
| [holdout-manifest.json](holdout-manifest.json) | Stage 5A 冻结的 **16 场**全新留出样本元数据清单（含筛选条件、元数据 SHA-256、与前 59 场零交集去重校验记录） |
| [leakage.py](leakage.py) | 运行时因果防泄漏校验器：`ALLOWED_STATE_KEYS` 白名单、`FORBIDDEN_STATE_KEYS` 黑名单、非负间隔检查、Mode B 禁读施法快照断言、以及所有证据 `ref` 时间戳严格 `< t` 断言 |
| [policy_adapter.py](policy_adapter.py) | 轻量解耦决策协议（`PolicyProtocol` / `Decision` / `CallablePolicyAdapter`），明确区分 `cast` / 显式 `wait` / `abstain`（状态不足）/ `unresolved`（理论未定义），支持 `exact_spell` / `candidate_set` / `action_category` 粒度与 `gcd_core` / `off_gcd_burst` 通道 |
| [causal_state.py](causal_state.py) | 严格因果状态重建（`CausalTimeline.state_at`）：保留三态光环（`None` 未观测、`0`/`False` 已观测未激活、`>=1`/`True` 激活）、GCD 就绪跟踪、能量快照溯源与同毫秒跨流歧义审计；以及仅用于事后评分的爆发窗口切分（`extract_posthoc_windows`） |
| [replay.py](replay.py) | 双模式独立回放与评分 CLI：Mode A 施法节点对齐技能选择验证 + Mode B 时间推进时机验证（窗口级与事件级 1-to-1 双口径、四级可验证性切分、`gcd-aligned` + `fixed-grid` 双对照） |
| [test_leakage.py](test_leakage.py) | 13 项独立单元测试：因果防泄漏、重叠窗口重复计数与 1-to-1 去重、同毫秒 GCD/非 GCD 通道隔离、边界时间戳、未观测 Buff 三态语义、四级可验证性与指标分级隔离、留出清单隔离校验 |

## 两类验证口径（严格分离，互不替代）

### 验证模式 A：施法节点对齐的技能选择验证（`--mode cast-aligned`）

- **问题定义**：已知玩家在真实战斗时刻 `t` 按下了一次核心输出动作，仅以 `t` 之前的严格因果可观测状态为输入，预测该节点应释放的技能、候选集合或动作类别，并与真实日志逐招对照。
- **不混同不同难度的技能预测指标**：
  1. **精确技能命中率（`exact_spell`）**：仅统计 `granularity == "exact_spell"` 的预测（`covered`、`hits`、`coverage_rate`、`covered_accuracy`、`overall_accuracy`），绝不被候选集或类别预测污染。
  2. **候选技能集合命中率（`candidate_set`）**：统计命中 `candidate_actions`（含主预测与策略显式声明的 `alternatives`），并单独列出多候选子集（`multi_candidate_only`）。
  3. **动作类别命中率（`action_category`）**：按 `builder` / `finisher` / `burst_opener` / `stealth_utility` 统计，并单独列出纯类别规则子集（`category_only`）。
  4. **覆盖率与未预测切分（`coverage_and_gaps`）**：严格划分 `any_prediction_coverage_rate` + `insufficient_state_rate`（状态不足 / 策略 `abstain`）+ `theory_uncovered_rate`（状态已观测但理论无规则 `unresolved`）= 100%。
- **因果与快照边界审计**：
  - 连击点仅由严格 `< t` 的终结技锚点与 `(t_anchor, t)` 资源增益重建，绝不读取当前动作 `actual_cp` 或同毫秒产点。
  - 当前施法能量快照仅读 `type=3` 的 `amount`/`max`（严禁读 `cost` 与 `type=4`），并在事后审计 `energy_ge_listed_cost` vs `energy_below_listed_cost`；同时提供 `--strict-no-current-cast-energy` 开关以在零当前施法字段口径下对照。
  - 未观测 Buff 保持 `None` 并记录在 `observability.unobserved_auras`，绝不静默转为未激活（`0` / `False`）。
  - 同毫秒跨流事件（光环变更、产点、同毫秒开舞）在 `audit_meta` 中显式标记 `same_ms_state_tie` 与 `same_ms_cross_stream_ambiguous`，并在报告中单列 `sensitivity_excluding_same_ms_ties` 敏感性结果（亦支持 `--no-same-ms-dance` 严格关闭同毫秒开舞读取）。
- **附加维度**：逐玩家分布（`min/p25/median/p75/max`）、逐 `rule_id` / `rule_source` 统计、完整爆发结构验证与 `round3-scorecard.json` 同口径基线对照。

### 验证模式 B：按时间推进的时机验证（`--mode time-stepped`）

- **重要方法学披露（写入 JSON 产物 `methodology_disclosures`）**：
  - **开环历史状态回放（`open_loop_historical_state: true`）**：无论采用 `gcd-aligned` 还是 `fixed-grid`，每时刻的状态轨迹均来自真实玩家的历史战斗日志，预测结果不会反馈改写后续战斗状态；**不等同于让理论自主控制整场战斗**（闭环控制由 Phase 7/8 SimC 模拟验证）。
  - **步进网格对玩家行为的依赖**：`gcd-aligned` 虽然严格因果（修改 `> T` 的事件不影响任何 `<= T` 的决策点与预测），但其步进时刻 `t_prev_gcd_cast + gcd_ms` 仍依赖真实玩家过往的施法节奏；因此 `--step-strategy` 默认为 `both`，同步输出与玩家施法时刻完全独立的 `fixed-grid` 固定时间网格作为独立对照。
- **窗口级 vs 事件级 1-to-1 双口径（杜绝重叠窗口重复计数）**：
  - **通道分离**：将实际施法与预测严格分为 `gcd_core`（核心 GCD 技能）与 `off_gcd_burst`（暗影之舞、暗影之刃、主动饰品、消失）两条通道。同一毫秒同时发生的暗影之舞 + 影分身互不冲突，不会错误计为 `wrong_spell`。
  - **窗口级指标（`window_level`）**：每个决策点 `t` 独立检查其所属通道在半开区间 `[t, t + match_window_ms)` 内的实际施法，并附 `window_overlap_audit` 显式披露 `window_positive_matches`、`unique_actual_casts_matched` 与 `duplicate_actual_cast_matches`。
  - **事件级一对一指标（`event_level_one_to_one`）**：分别对 `gcd_core`（`[t, t + match_window_ms)`）与 `off_gcd_burst`（`[t - burst_window_ms, t + burst_window_ms)`）执行严格的一对一匹配（每次实际施法最多被一个预测节点认领，每个预测节点最多认领一次实际施法），输出精确/候选集 Precision & Recall、时差分布，并单独统计 `duplicate_prediction_on_already_claimed_event`。
- **四级可验证性边界（绝不强行推算或将缺规则伪装成等待）**：
  每个 Mode B 决策点按 6 项前提（`gcd`、`energy`、`cooldown_charge`、`target`、`auras`、`downtime`）及策略语义，互斥归入以下四类之一并分桶汇报：
  1. `verifiable_cast`（可验证的施法决策）：全部合法施法前提（GCD 就绪、无需能量或精确能量足够、无冷却/充能不确定性、光环已观测、非停手空档、目标可攻击性已证实）均已核实。在标准原始 WCL 日志下，由于缺乏连续被动回能与近战距离/视线证明，该桶保持严格保守，绝不通过强行推算制造命中率。
  2. `partially_verifiable`（只能验证部分条件的决策）：核心结构状态已观测，但至少存在一项 WCL 代理/部分边界（如耗能技能缺少精确回能 `energy_passive_regen_unobservable`、目标可攻击性仅能以近 1.5s 命中作代理 `target_attackability_proxy_only`、90s 名义大招冷却边界 `nominal_cd_partial_bound`、或显式等待规则 `wait` 无法排除走位/停手动机）。
  3. `unverifiable_state`（因状态不足无法验证的决策）：存在明确不可验证阻塞项（`downtime_unobservable`、`missing_cp_anchor`、`unobserved_dance_aura`、`missing_target_context`、`cooldown_charge_unobservable`（如暗影之舞充能/深化暗影减 CD、影分身急速减 CD、赤喉之咬冷却）、`predicted_while_on_gcd`，或策略显式 `abstain`）。
  4. `theory_timing_undefined`（理论本身尚未定义的时机或等待决策）：策略返回 `unresolved`。**严禁**将 `abstain` 或 `unresolved` 计入 `explicit_wait`（主动等待仅统计策略显式输出的 `decision_kind == "wait"`）。

## 防泄漏设计

1. **结构性字段隔离（`leakage.py`）**：
   - `ALLOWED_STATE_KEYS` 严格白名单；`FORBIDDEN_STATE_KEYS` 与前缀拦截 `action`、`actual_cp`、`cost`、`refill`、`target`、`dance_end`、`dance_remaining_ms`、`next_dance_in_ms`、`future_*`、`next_*`、`post_*` 等字段。
   - `same_ms_*` 诊断只留在 `audit_meta`，绝不进入传给策略的 `input_state`。
   - 每次调用策略前运行 `validate_causal_state(...)` 并深拷贝 `freeze_state(...)`。
2. **因果不变性与边界测试（`test_leakage.py` · 13 项）**：
   - 使用对 `CausalState` 全字段敏感的 `StateFingerprintPolicy`，在多个截断时刻 `T` 删除/修改/注入 `> T`（含 `T + 1 ms`）的施法、光环、资源、伤害事件，验证 Mode A 与 Mode B（`gcd-aligned` 和 `fixed-grid`）在所有 `<= T` 决策点上逐字节一致。
   - 验证篡改 Mode A 当前动作的 `abilityGameID`/`targetID`/`cost`/`actual_cp`/`refill`（及严格模式下连同 `energy`）不影响当前状态与预测。
   - 验证同毫秒非前置事件隔离、未观测 Buff 保持 `None`、重叠窗口重复计数审计与 1-to-1 去重、同毫秒 GCD/非 GCD 通道无冲突、半开窗口边界 `[t, t + w)`、四级可验证性与 `abstain`/`unresolved` 不计入 `wait`、以及 Mode A 指标分级不混同。
3. **留出样本隔离（`holdout.py` + `replay.py`）**：
   - `assert_metadata_only_query` 硬拦截任何含 `events(`/事件流关键字的 WCL 查询。
   - `replay.py` 默认拒绝用 `mock` 运行在 `holdout-manifest.json` 上；`test_leakage.py` 断言 Stage 5A 阶段 `results/rotation-replay/raw/` 下无任何新留出样本缓存。

## Stage 5A 冻结的新留出样本摘要

见 [holdout-manifest.json](holdout-manifest.json)（原始元数据响应缓存于 `results/rotation-replay/metadata/`）：

- **来源与规则**：承接既有榜单缓存（`data/experiments/kr-sub-rogue-talents/players-top100.json` 与 `players-extra.json`），仅通过 `fights` + `masterData` 元数据按原排名顺序筛选 `2026-11-15` 至 `2026-12-06`（UTC）、+23/+24、黄金风蛇（2139）击杀、`game_version=1 / log_version=17` 的全部剩余合格场次。
- **冻结规模**：检查 38 个未用候选，冻结 **16 场**全新独立角色（均为 +23，跨 `2026-11-15` 至 `2026-11-29`，涵盖 CN / EU / US / KR 服务器）。
- **四维去重校验**：相对前 59 场（第一轮 39 + 第二轮 8 + 第三轮 12），`report code`、`(code, fight)`、`character ID`、大小写折叠后的 `player` 名称均**零交集**，且 16 场内部无重复。

## 复现与运行命令

### Stage 5A 离线验证（当前可执行）

```sh
export PYTHONPATH=.

# 1. 运行 13 项防泄漏、1-to-1 时机、可观测性边界与留出清单隔离单元测试
python3 research/rotation-replay/test_leakage.py

# 2. 独立核验 holdout-manifest.json 与前 59 场的四维零交集
python3 research/rotation-replay/holdout.py verify

# 3. （可选）仅使用前 59 场历史缓存做 Stage 5A 占位 mock 联调（同步输出 gcd-aligned 与 fixed-grid 对照）
python3 research/rotation-replay/replay.py \
  --mode both \
  --step-strategy both \
  --manifest research/rotation-discovery/round3-validation.json \
  --raw-root <历史缓存目录>/raw \
  --probes-root <历史缓存目录>/probes \
  --policy mock \
  --out-dir results/rotation-replay/stage5a-dev-smoke \
  --save-traces

# 4. 仓库全量严格验收
make accept
```

### Stage 5B 正式留出验证（须等待 Phase 4 冻结并合入 `integrate/rotation-validation`）

1. 将 `research/rotation-replay` 同步至最新 `integrate/rotation-validation`（包含冻结版 `research/rotation-policy/policy.json` 与 `engine.py`）。
2. 通过 `CallablePolicyAdapter` 接入 `research/rotation-policy/engine.py` 的冻结接口（零事后调参拟合）。
3. 加载 WCL 环境变量后采集冻结的 16 场新留出样本事件流至 `results/rotation-replay/raw/`：
   ```sh
   set -a; source .env; set +a
   PYTHONPATH=. python3 research/rotation-replay/holdout.py collect-stage5b --confirm-phase4-frozen
   ```
4. 运行正式双模式回放（含 `gcd-aligned` 与 `fixed-grid` 双对照）并交付 `replay-scorecard.json` 与 `replay-findings.md`：
   ```sh
   PYTHONPATH=. python3 research/rotation-replay/replay.py \
     --mode both \
     --step-strategy both \
     --manifest research/rotation-replay/holdout-manifest.json \
     --raw-root results/rotation-replay/raw \
     --probes-root results/rotation-replay/probes \
     --policy phase4 \
     --out-dir results/rotation-replay/stage5b-official \
     --save-traces
   ```
