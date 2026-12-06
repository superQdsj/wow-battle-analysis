# 真实战斗日志回放验证（Phase 5 · Stage 5A）

本目录实现面向敏锐盗贼（诸王之眠·黄金风蛇，Encounter `2139`）输出理论的**独立、严格防泄漏真实战斗日志回放验证框架**。当前交付为 **Stage 5A**（回放引擎、两类验证口径、因果防泄漏测试、全新留出样本元数据冻结），等待 Phase 4（#32）输出决策规则冻结并合入 `integrate/rotation-validation` 后进入 **Stage 5B** 执行正式留出验证。

> **Stage 5A 严格边界**：本阶段未采集、未读取任何新留出样本的输出事件流（`casts`、`buffs`、`debuffs`、`resources`、`damage`、`deaths`、`combatant`）；仅通过轻量适配层与占位 mock 完成回放工具与防泄漏测试，不自建另一套输出规则系统。

## 模块清单

| 文件 | 职责 |
| --- | --- |
| [holdout.py](holdout.py) | Stage 5A 纯元数据候选筛选、与前 59 场四维去重校验、冻结 `holdout-manifest.json`；以及带显式确认开关的 Stage 5B 采集入口（Stage 5A 未运行） |
| [holdout-manifest.json](holdout-manifest.json) | Stage 5A 冻结的 **16 场**全新留出样本元数据清单（含筛选条件、元数据 SHA-256、与前 59 场零交集去重校验记录） |
| [leakage.py](leakage.py) | 运行时因果防泄漏校验器：`ALLOWED_STATE_KEYS` 白名单、`FORBIDDEN_STATE_KEYS` 黑名单、非负冷却/间隔检查、以及所有证据 `ref` 的时间戳严格早于决策时刻断言 |
| [policy_adapter.py](policy_adapter.py) | 极简解耦决策协议（`PolicyProtocol` / `Decision` / `CallablePolicyAdapter`），供 Stage 5B 直接接入 Phase 4 `research/rotation-policy/engine.py`；附 Stage 5A 占位 `MockStage5APolicy` 与防泄漏指纹测试策略 `StateFingerprintPolicy` |
| [causal_state.py](causal_state.py) | 严格因果状态重建（`CausalTimeline.state_at`）与事后爆发窗口切分（`extract_posthoc_windows`，仅用于事后评估，绝不进入预测输入） |
| [replay.py](replay.py) | 双模式独立回放与评分 CLI（Mode A 施法节点对齐技能选择验证 + Mode B 按时间推进时机验证 + 爆发结构验证 + 第三轮基线同口径对照） |
| [test_leakage.py](test_leakage.py) | 因果防泄漏、同毫秒隔离、双模式分类、可观测性边界与留出清单去重的独立单元测试套件 |

## 两类验证口径（严格分离，互不替代）

### 验证模式 A：施法节点对齐的技能选择验证（`--mode cast-aligned`）

- **问题定义**：已知玩家在真实战斗时刻 `t` 按下了一次核心输出动作，仅以 `t` 之前的严格因果可观测状态为输入，预测该节点应释放哪个技能，与真实日志逐招对照。
- **输入边界**：
  - 连击点 `cp`/`cp_cap`：仅由严格早于 `t` 的终结技消耗锚点 + `(t_anchor, t)` 内的资源变更重建，绝不读取当前施法的 `actual_cp` 或同毫秒产点。
  - 光环与层数：严格取 `< t` 的最后事件（处理无 `stack` 刷新保留前值）；仅当同一毫秒内 `casts` 流中存在顺序更早的暗影之舞施法时，显式记录 `same_ms_dance_applied=True` 并在审计白名单内允许读取同毫秒舞光环启动。
  - 目标上下文：严格取 `[t - 1500, t)` 内的伤害事件。
  - 能量：提供严格 `< t` 的 `last_observed_energy`，以及当前施法前置能量快照 `energy`/`energy_cap`（仅读 `type=3` 的 `amount`/`max`，严禁读 `cost` 与 `type=4`）。
- **四分类误差体系**：
  1. `hit`（规则命中）：预测技能与实际一致；
  2. `acceptable_variant`（多个合理选择）：实际动作落在策略显式声明的 `alternatives` 等价变体集合内；
  3. `miss`（规则未命中）：策略给出明确预测但与实际动作冲突且不在合理变体集合内；
  4. `unpredictable`（无法预测）：策略未覆盖或状态缺失，细分子原因（`missing_cp_anchor`、`missing_target_context`、`missing_aura_state`、`rule_uncovered`）。
- **附加维度**：逐玩家分布（`min/p25/median/p75/max`）、逐 `rule_id` / `rule_source` 统计、完整爆发结构（暗影之刃双舞、首舞三招、桥接、次舞入场与独立小舞）与 `round3-scorecard.json` 同口径基线对照。

### 验证模式 B：按时间推进的时机验证（`--mode time-stepped`）

- **问题定义**：不假设「此时一定施法」，沿时间轴严格因果步进（默认 `gcd-aligned`：每次已观测 GCD 施法后推进至 `t_cast + gcd_ms`，空档期按 `idle_step_ms` 持续步进；亦支持均匀 `fixed-grid`），在每个决策点独立判断「施放核心技 / 开启爆发（暗影之舞、暗影之刃、主动饰品）/ 等待留资源（`wait`）/ 无法判定（`uncovered`）」。
- **与模式 A 的核心区别**：
  - 不读取任何当前施法的能量快照（`energy` 恒为 `None`，因为 WCL 不暴露连续回能轨迹）。
  - 所有光环、资源、伤害、时钟均严格 `< t`（零同毫秒放宽）。
  - 评估时先完成整场纯因果预测，再在事后核对 `[t, t + match_window_ms)` 的实际施法矩阵（`pred_cast_hit`、`pred_cast_acceptable_variant`、`pred_cast_wrong_spell`、`pred_cast_actual_wait`、`pred_wait_actual_wait`、`pred_wait_actual_cast`、`unpredictable`）及 `±burst_window_ms` 爆发启动窗口的 Precision / Recall / 时差分布。
- **显式量化可验证子集与不可验证边界**：
  - 输出分别报告 `all_ticks`、`verifiable_subset`（`cp_known` 且 `target_known` 且非 `downtime_unobservable`）与 `observability_bounded_subset`，并单独统计 `downtime_unobservable`、`missing_cp_anchor`、`missing_target_context`、`charge_or_haste_cd_unobservable`（如暗影之舞充能与影分身急速减 CD 在 WCL 中不可直接观测）。

## 防泄漏设计

1. **结构性字段隔离（`leakage.py`）**：
   - `ALLOWED_STATE_KEYS` 严格限定因果输入字段；`FORBIDDEN_STATE_KEYS` 与前缀规则显式拦截 `action`、`actual_cp`、`cost`、`refill`、`target`、`dance_end`、`dance_remaining_ms`、`next_dance_in_ms`、`future_*`、`next_*`、`post_*` 等字段。
   - `same_ms_aura_ties`、`same_ms_cp_gains` 等同毫秒诊断只留在 `audit_meta`，绝不放入传给策略的 `input_state`。
   - 每次调用策略前通过 `validate_causal_state(...)` 校验字段、非负间隔、Mode B 禁读快照、以及每条证据 `ref` 的时间戳；随后 `freeze_state(...)` 深拷贝隔离，防止策略篡改引擎状态。
2. **因果不变性测试（`test_leakage.py`）**：
   - 使用对 `CausalState` 每个字段都敏感的 `StateFingerprintPolicy`，在多个截断时刻 `T` 删除/修改/注入 `> T`（含 `T + 1 ms`）的施法、光环、资源、伤害事件，验证 Mode A 与 Mode B（`gcd-aligned` 与 `fixed-grid`）在所有 `<= T` 决策点上的时间网格、输入状态、证据指针与预测输出逐字节一致。
   - 验证篡改 Mode A 当前动作的 `abilityGameID`、`targetID`、`cost`、`actual_cp` 及 `[t, t+250)` `refill` 不改变当前时刻的输入状态与预测。
   - 验证同毫秒非前置事件（产点、光环变更、伤害、同毫秒更晚施法）不泄漏进当前状态。
3. **留出样本隔离（`holdout.py` + `replay.py`）**：
   - `assert_metadata_only_query` 在发起 WCL 请求前硬拦截包含 `events(`、`Casts`、`Buffs`、`Resources`、`DamageDone`、`CombatantInfo` 等关键字的查询。
   - `replay.py` 默认拒绝用 `mock` 策略运行在 `holdout-manifest.json` 上；`test_leakage.py` 同时断言 Stage 5A 阶段 `results/rotation-replay/raw/` 下不存在任何新留出样本的事件缓存。

## Stage 5A 冻结的新留出样本摘要

见 [holdout-manifest.json](holdout-manifest.json)（原始元数据响应缓存于 `results/rotation-replay/metadata/`）：

- **来源与规则**：严格承接第三轮所用榜单缓存（`data/experiments/kr-sub-rogue-talents/players-top100.json` 与 `players-extra.json`），仅通过 `fights` + `masterData` 元数据按原排名顺序筛选 `2026-11-15` 至 `2026-12-06`（UTC）、+23/+24、黄金风蛇（2139）击杀、`game_version=1 / log_version=17` 的全部剩余合格场次。
- **冻结规模**：共检查 38 个未用候选，冻结 **16 场**全新独立角色（均为 +23，跨 `2026-11-15` 至 `2026-11-29`，涵盖 CN / EU / US / KR 多个服务器）。选择 16 场以预留 Stage 5B 解码天赋后出现少量非主构筑变体的冗余空间（Stage 5B 将同时汇报全组与主构筑口径）。
- **四维去重校验**：相对前 59 场（第一轮 39 + 第二轮 8 + 第三轮 12），`report code`、`(code, fight)`、`character ID`、大小写折叠后的 `player` 名称均**零交集**，且 16 场内部无任何重复。

## 复现与运行命令

### Stage 5A 离线验证（当前可执行）

```sh
export PYTHONPATH=.

# 1. 运行因果防泄漏、双模式分类与留出清单隔离单元测试
python3 research/rotation-replay/test_leakage.py

# 2. 独立核验 holdout-manifest.json 与前 59 场的四维零交集
python3 research/rotation-replay/holdout.py verify

# 3. （可选）仅使用前 59 场已有历史缓存做 Stage 5A 占位 mock 联调（不触碰新 16 场）
python3 research/rotation-replay/replay.py \
  --mode both \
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
2. 在 `policy_adapter.py` / `replay.py` 中通过 `CallablePolicyAdapter` 接入 `research/rotation-policy/engine.py` 的冻结接口（不做任何针对留出样本的规则修改或调参）。
3. 加载 WCL 环境变量后采集冻结的 16 场新留出样本事件流至 `results/rotation-replay/raw/`：
   ```sh
   set -a; source .env; set +a
   PYTHONPATH=. python3 research/rotation-replay/holdout.py collect-stage5b --confirm-phase4-frozen
   ```
4. 运行正式回放并生成 Stage 5B 交付物 `replay-scorecard.json` 与 `replay-findings.md`：
   ```sh
   PYTHONPATH=. python3 research/rotation-replay/replay.py \
     --mode both \
     --manifest research/rotation-replay/holdout-manifest.json \
     --raw-root results/rotation-replay/raw \
     --probes-root results/rotation-replay/probes \
     --policy phase4 \
     --out-dir results/rotation-replay/stage5b-official \
     --save-traces
   ```
