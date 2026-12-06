# 战斗状态与决策输出 Schema 规范

本文档定义 `research/rotation-policy`（版本 `1.0.0-rc1`）的输入战斗状态、实时状态 vs WCL 日志代理映射、规则谓词格式、三值逻辑与未知状态安全降级规范，供 **Phase 5（真实战斗日志回放）** 与 **Phase 7（SimC APL 转换）** 直接对接。

---

## 一、输入战斗状态（`CombatState`）

状态以扁平 JSON 对象 / Python `Mapping[str, Any]` 表示。**所有字段均允许为 `null`（Python `None`），表示当前流不可观测或未知。** 引擎禁止将 `None` 静默当作 `false` 或 `0`。

### 1. 资源字段

| 字段名 | 类型 | 实时 / SimC 语义 | WCL 日志回放语义（`round3_states.py`） | 缺失处理 |
| --- | --- | --- | --- | --- |
| `cp` | `int \| null` | 当前精确连击点（0–7） | 前序终结技消耗锚点 + 离散产点账本重建值；无锚点时为 `null` | `core_gcd` 缺少 `cp` 时直接返回 `unresolved (missing_core_state)` |
| `cp_cap` | `int \| null` | 连击点上限（本构筑固定为 7） | 资源流 `maxResourceAmount`（7） | 缺少时返回 `unresolved (missing_core_state)`；非 7 时 `MECH-010` 拒答 `out_of_scope_build` |
| `energy` | `int \| null` | 当前精确能量 | 施法事件 `classResources(type=3).amount` 快照 | 允许缺失；仅当 `< nominal_energy_cost` 时附加非阻塞 `warning` |
| `energy_cap` | `int \| null` | 能量上限 | 施法事件 `classResources(type=3).max` | 允许缺失；不作为主决策硬条件 |

### 2. 光环与层数字段（中文名核对自 12.1.5.70961 `fdid=1990283`）

| 字段名 | 类型 | 游戏内光环 ID | 实时 / SimC 语义 | WCL 日志回放语义 |
| --- | --- | --- | --- | --- |
| `dance_active` | `bool \| null` | `185422`（暗影之舞） | `buff.shadow_dance.up` | `Buffs` 流状态（允许与 `185313` 同毫秒生效）；窗口前无记录为 `null` |
| `blades_active` | `bool \| null` | `121471`（暗影之刃） | `buff.shadow_blades.up` | 严格早于施法的 `Buffs` 状态；无记录为 `null` |
| `art_active` | `bool \| null` | `1269163`（诡谋承袭） | 诡谋承袭已激活待消耗状态 | 严格早于施法的 `1269163` 光环状态；无记录为 `null` |
| `shadow_techniques_stacks` | `int \| null` | `196911`（暗影技巧） | 当前暗影技巧层数 | 严格早于施法的层数（无 `stack` 的 `refreshbuff` 继承前序层数） |
| `escalating_blade_stacks` | `int \| null` | `441786`（锋化之刃） | 当前锋化之刃层数（0–4） | 严格早于施法的层数（0–4）；无记录为 `null` |
| `silent_storm_active` | `bool \| null` | `385727`（静默风暴） | `buff.silent_storm.up` | 严格早于施法的 `385727` 状态；无记录为 `null` |
| `premeditation_active` | `bool \| null` | `343173`（预谋） | `buff.premeditation.up` | 严格早于施法的 `343173` 状态；无记录为 `null` |
| `vanish_active` | `bool \| null` | `11327`（消失） | `buff.vanish.up` / `stealthed.all` | `11327` 光环活跃，或距 `1856` 消失施法 ≤1300ms 且其间无核心招式 |

### 3. 窗口时长、实时冷却/充能与日志代理字段

本组字段显式隔离**实时精确态（SimC / 客户端 UI 可见）**与**WCL 日志可观测代理（回放可见）**，禁止在纯日志回放中回填未来信息（如事后舞结束时刻、未来开舞时刻）。

| 概念 | 实时精确字段（SimC） | 日志可观测代理字段（WCL） | 对应关系与边界说明 |
| --- | --- | --- | --- |
| 暗影之舞阶段 | `dance_remaining_ms: int \| null` | `dance_elapsed_ms: int \| null`（`dance_age`） | 样本单舞中位时长约 8.1–8.4s：`elapsed ≤ 2700` ↔ `remaining ≥ 5300`（早舞）；`elapsed < 3000` ↔ `remaining > 5000`（舞初）；`elapsed ≥ 6500` ↔ `remaining ≤ 1500`（舞尾）；`remaining ≥ 2000` ↔ `elapsed < 6500`（足够剩余舞时间） |
| 影分身可用性 | `secret_ready: bool \| null`、`secret_cooldown_remaining_ms: int \| null` | `secret_since_last_ms: int \| null`（`secret_age`） | DB2 基础充能 25s 且受急速缩短。早舞代理 ≥18s（`107/107` 留出验证）；全舞期保守代理 ≥25s（`31/31`）；排除竞争代理要求 `<25s` 且（非早舞或 `<16s`）；16–18s 早舞灰色区间不猜。普通阶段距下次尚远代理 `<12s` ↔ 实时剩余 `≥13s` |
| 暗影之舞充能 | `dance_charges: int \| null` | `dance_since_last_ms: int \| null` | 仅实时可用于爆发启动（`cooldown_launch`）；日志中充能不可精确观测 |
| 暗影之刃冷却/剩余 | `blades_ready: bool \| null`、`blades_remaining_ms: int \| null` | `blades_since_last_ms: int \| null` | DB2 基础冷却 90s；大爆发启动需实时 `blades_ready=true` |
| 主动饰品冷却 | `trinket_ready: bool \| null` | — | 乌拉特克贪婪之心（`1297761`），大爆发启动需与暗影之刃同步就绪 |
| 赤喉之咬冷却 | `goremaw_ready: bool \| null` | `goremaw_since_last_ms: int \| null`（`gore_age`） | DB2 基础冷却 45s；目前为未覆盖优先级字段，保留供后续扩展 |
| 双舞桥接上下文 | `in_major_bridge: bool \| null`、`dance_index_in_blades: int \| null` | 同左（可由前序光环状态机因果追踪） | 仅基于已发生的暗影之刃与舞结束事件标记，不含未来信息 |
| 下一舞临近前瞻 | `next_dance_imminent: bool \| null` | 禁止在日志先验填充 | 仅用于默认关闭的未验证假设 `HYP-030`（SimC 中由实时 CD 推导） |

### 4. 目标上下文与前序动作字段

| 字段名 | 类型 | 说明 |
| --- | --- | --- |
| `active_targets` | `int \| null` | 实时精确可攻击目标数（SimC 可见，WCL 日志为 `null`） |
| `target_context` | `"single_boss" \| "multiple" \| "unknown" \| null` | WCL 动作前 1.5s 伤害命中代理（适配器自动将 `"boss"` 映射为 `"single_boss"`）；`"unknown"` 视为未知 |
| `target_time_to_die_ms` | `int \| null` | 优先目标预计存活时间（日志不可观测，保留供实时/后续扩展） |
| `priority_target_single` | `bool \| null` | 团队是否要求压单优先目标（日志不可观测） |
| `prior_action` | `str \| null` | 上一个核心输出动作的规范名（或 `"none"` 表示本场尚未有前序核心动作；适配器支持整型 spell ID 自动转换；`null` 表示未知） |
| `prior_action_gap_ms` | `int \| null` | 距上一个核心输出动作的毫秒差 |
| `prior_refill_cp` | `int \| null` | 上一次终结技实际触发的暗影技巧回补点数（辅助回放审计） |

### 5. 构筑与观测模式元信息

| 字段名 | 类型 | 说明 |
| --- | --- | --- |
| `build_matched` | `bool \| null` | 是否符合 5 项核心天赋主构筑；`false` 立即触发 `MECH-010` 拒答 `out_of_scope_build`，`null` 表示未提供/假定符合 |
| `observation_mode` | `"auto" \| "realtime" \| "log_proxy" \| null` | 可随状态或 `decide(..., mode=...)` 指定（调用参数优先） |

---

## 二、观测模式（`observation_mode`）语义

| 模式 | `prefer_exact` 行为 | 适用场景 |
| --- | --- | --- |
| `auto`（默认） | 优先求值 `exact`（实时字段）；仅当 `exact` 为 `Unknown` 时降级求值 `proxy`（日志代理），并把用到的代理字段写入 `Decision.used_proxies` | 通用测试、混合来源输入 |
| `realtime` | **仅求值 `exact`**，禁用全部日志代理；实时字段缺失时直接返回 `Unknown` | Phase 7 SimC 映射校验、实时界面决策 |
| `log_proxy` | **仅求值 `proxy`**，即使状态中意外带入实时字段也忽略，强制按 WCL 因果可观测口径运行 | Phase 5 WCL 防泄漏日志回放 |

---

## 三、输出决策结构（`Decision`）

`PolicyEngine.decide()` 返回不可变 `Decision` 对象（`.to_dict()` 可直接序列化为 JSON）：

```json
{
  "status": "decided | unresolved | abstain",
  "scope": "core_gcd | cooldown_launch",
  "decision_type": "single_action | candidate_set | launch_bundle | abstain | none",
  "action": "secret_technique | null",
  "spell_id": 280719,
  "action_name_zh": "影分身",
  "actions": ["secret_technique"],
  "spell_ids": [280719],
  "action_family": "finisher | builder | cooldown | null",
  "candidates": [
    {
      "action": "secret_technique",
      "spell_id": 280719,
      "name_zh": "影分身",
      "role": "primary",
      "note": "..."
    }
  ],
  "rule_id": "GCD-010-EARLY-DANCE-SECRET",
  "source_type": "empirical_log | known_mechanic | unverified_hypothesis | null",
  "confidence": "high | medium | low | null",
  "reason": "中文决策依据",
  "abstain_reason": "null | out_of_scope_build | missing_core_state | missing_required_state | mechanic_constraint_violation | uncovered_state",
  "missing_fields": [],
  "used_proxies": ["dance_elapsed_ms", "secret_since_last_ms"],
  "blocked_rules": [],
  "warnings": ["log_proxy_used"],
  "observation_mode": "log_proxy",
  "policy_version": "1.0.0-rc1"
}
```

### 三种 `status` 与安全降级规范

1. **`decided`**：命中明确规则且通过 `known_mechanic` 约束校验，没有高优先级冲突规则被缺失字段阻塞。
   - `decision_type = "single_action"`：唯一首选动作（`action` 与 `spell_id` 非空）。
   - `decision_type = "candidate_set"`：多个合理候选或动作族推荐（如满点补生成返回 `["shadowstrike", "shuriken_storm"]`、`action_family = "builder"`；舞尾多目标返回 `["eviscerate", "black_powder"]`、`action_family = "finisher"`）。
   - `decision_type = "launch_bundle"`：多非 GCD 技能协同启动窗口（如 `CD-010` 返回 `["shadow_blades", "trinket_heart_of_ulatrek", "shadow_dance"]`，`unordered_window_ms = 120`）。
2. **`unresolved`**：无法安全决策，原因属于**观测缺失或机械约束异常**，而非“理论无规则”：
   - `missing_core_state`：`core_gcd` 缺少 `cp` 或 `cp_cap`。
   - `missing_required_state`：某条高优先级规则因缺失字段求值为 `Unknown`，且与低优先级匹配规则存在动作冲突（禁止静默降级误判），或所有可能适用的规则均因字段缺失受阻。`blocked_rules` 与 `missing_fields` 明确指出阻塞位置。
   - `mechanic_constraint_violation`：命中规则违反 `MECH-*` 硬机制约束（运行时防御断言）。
3. **`abstain`**：状态完整或明确越界，但引擎诚实放弃决策：
   - `out_of_scope_build`：命中 `MECH-010`，构筑不匹配或 `cp_cap != 7`。
   - `uncovered_state`：所有启用规则均明确求值为 `False`，属于独立研究理论显式留白的未覆盖边界（见 `policy.json#uncovered_scenarios`）。

---

## 四、规则谓词格式（`policy.json`）

规则条件采用最小化的声明式 JSON 表达式（仅 6 类算子，无脚本执行）：

- 比较算子：`eq`、`ne`、`lt`、`le`、`gt`、`ge`、`in`（作用于单个 `field` 与常量 `value`）
- 字段间比较：`field_eq`、`field_lt`（作用于 `field` 与 `other_field`，如 `cp == cp_cap`）
- 三值布尔组合：`all_of`（Kleene AND，`False` 短路）、`any_of`（Kleene OR，`True` 短路）、`not`（`Unknown` 保持 `Unknown`）
- 双口径适配：`prefer_exact`（含 `exact`、`proxy`、`proxy_fields` 三个键，按 `observation_mode` 解析）

---

## 五、冲突裁决与非阻塞告警

1. **严格优先级**：同一 `scope` 内按 `priority` 降序（同优先级按 `rule_id` 字典序）评估；首个确定为 `True` 且无更高优先级未知冲突规则阻塞的规则胜出。
2. **冲突阻塞判定**：若高优先级规则 `H`（`blocking_on_unknown = true`）求值为 `Unknown`，且低优先级规则 `L` 求值为 `True`：
   - 若 `H` 与 `L` 的动作集合不同（例如 `GCD-010` 影分身 vs `GCD-020` 致命一击），立即返回 `unresolved (missing_required_state)` 并在 `warnings` 中记录 `suppressed_lower_rule:<L>`；
   - 若 `blocking_on_unknown = false`（如可选假设细化规则 `HYP-020` 静默风暴），缺失 `silent_storm_active` 不阻塞底层高置信规则，仅记录至 `missing_fields`。
3. **低能量快照非阻塞告警**：WCL 日志中因动态折扣与并发回能存在少量能量快照低于名义成本的合法施法（留出 10/2,197），因此引擎不因 `energy < nominal_energy_cost` 否定推荐动作，而是在 `warnings` 中显式附加 `energy_below_nominal_cost:<action>(<energy><<cost>)`。
