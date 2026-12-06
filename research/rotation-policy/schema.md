# 战斗状态与决策输出 Schema 规范

本文档定义 `research/rotation-policy`（版本 `1.0.0`，Gate 1 正式冻结版）的输入战斗状态、实时状态 vs WCL 日志代理语义边界、规则谓词格式、三值逻辑与未知状态安全降级规范，供 **Phase 5（真实战斗日志回放）** 与 **Phase 7（SimC APL 转换）** 直接对接。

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

### 3. 窗口计时、实时冷却/充能与日志代理字段

> **核心语义原则**：
> 1. **禁止不严格的固定时长算术换算**：样本实测暗影之舞持续时长在 `7,380–10,632 ms` 间波动，影分身 25s 基础充能受急速动态缩放。因此，**绝不**将 `dance_elapsed_ms < 3000` 换算为 `dance_remaining_ms > 5000`，也**绝不**将 `secret_since_last_ms < 12000` 换算为 `secret_cooldown_remaining_ms >= 13000`。
> 2. **优先双模式共用原始研究语义字段**：Buff 已持续时间（`dance_elapsed_ms`，对应 SimC `buff.shadow_dance.elapsed`）与距上次技能施法时间（`secret_since_last_ms`）在实时与日志中均可直接观测，涉及原始研究切分点（`≤2.7s`、`<3s`、`≥3s`、`≥6.5s`、`<12s`）的规则在两种模式下统一直接使用原字段。
> 3. **实时替代代理时必须显式声明映射性质（`mapping_relation`）**：仅当实时字段能提供日志不可观测的能力时使用 `prefer_exact`，且每处必须声明属于 `observability_upgrade`、`semantic_refinement` 或 `semantic_refinement_hypothesis`，绝不伪装成已证明的算术等价。

#### A. 双模式共用原始语义字段（实时与 WCL 日志均直接可观测）

| 字段名 | 类型 | 实时 / SimC 语义 | WCL 日志语义 | 涉及规则 |
| --- | --- | --- | --- | --- |
| `dance_elapsed_ms` | `int \| null` | 本次暗影之舞已持续时间（ms，对应 `buff.shadow_dance.elapsed`） | 距本次开舞施法已过时间（`dance_age`） | `GCD-010`（`≤2700`）、`GCD-035`（`<3000`）、`GCD-042`（`≥3000`）、`GCD-045`（`≥6500`） |
| `secret_since_last_ms` | `int \| null` | 距上次施放影分身已过时间（ms） | 距上次观测到 `280719` 施法时间（`secret_age`） | `GCD-064`、`GCD-065`（`<12000`，双模式共用）；另作 `GCD-010/015/020/040` 的 `log_proxy` 代理 |
| `dance_since_last_ms` | `int \| null` | 距上次开舞施法时间（ms） | 距上次观测到 `185313` 施法时间 | 辅助审计/预留字段 |
| `blades_since_last_ms` | `int \| null` | 距上次暗影之刃施法时间（ms） | 距上次观测到 `121471` 施法时间 | 辅助审计/预留字段 |
| `goremaw_since_last_ms` | `int \| null` | 距上次赤喉之咬施法时间（ms） | `gore_age` | 未覆盖优先级预留字段 |
| `in_major_bridge` / `dance_index_in_blades` | `bool \| null` / `int \| null` | 暗影之刃内第一舞结束至第二舞开始之间的桥接状态 | 可由前序光环状态机因果追踪（不含未来信息） | 推导启动假设 `CD-020`（默认关闭） |

#### B. 仅实时精确字段（WCL 因果回放中为 `null`）

| 字段名 | 类型 | 语义说明 |
| --- | --- | --- |
| `secret_ready` | `bool \| null` | 影分身（`280719`）实时冷却是否就绪 |
| `dance_remaining_ms` | `int \| null` | 暗影之舞剩余时间（ms，`buff.shadow_dance.remains`）；仅在 `GCD-030` / `HYP-010` 作为显式标注的实时语义改进假设使用，不用于替代 `<3s / ≥3s / ≥6.5s` |
| `dance_charges` | `int \| null` | 暗影之舞当前可用充能数（0–2）；用于默认关闭的爆发启动假设 `CD-010/020/030/035`、`HYP-040` |
| `blades_ready` / `blades_remaining_ms` | `bool \| null` / `int \| null` | 暗影之刃就绪状态与剩余时间 |
| `trinket_ready` | `bool \| null` | 乌拉特克贪婪之心（`1297761`）就绪状态 |
| `secret_cooldown_remaining_ms` | `int \| null` | 影分身实时剩余冷却（ms）；**不参与** `GCD-064/065` 的默认条件，仅保留供后续阶段实验参考 |
| `goremaw_ready` | `bool \| null` | 赤喉之咬实时就绪状态（预留） |
| `next_dance_imminent` | `bool \| null` | 下一舞临近前瞻标记；禁止在 WCL 日志先验填充，仅用于默认关闭的 `HYP-030` |

#### C. 全部 `prefer_exact` 映射关系清单（绝无隐式等价换算）

| 涉及规则 | 实时分支（`exact`） | 日志代理分支（`proxy`） | `mapping_relation` | 语义说明 |
| --- | --- | --- | --- | --- |
| `GCD-040/042/045/050/055/056/060/062/064/065`、`HYP-020/030` | `active_targets == 1` 或 `>= 2` | `target_context == "single_boss"` 或 `"multiple"` | `observability_upgrade` | 实时精确可攻击目标数替代 WCL 1.5s 近期命中窗口代理（二者在存在未命中副目标时可能不同） |
| `GCD-010` | `secret_ready == true` | `secret_since_last_ms >= 18000` | `semantic_refinement` | 实时实际就绪替代早舞 18s 历史间隔代理（可覆盖急速缩短至 `<18s` 的就绪态，运行时附加 `realtime_semantic_refinement_used` 标记） |
| `GCD-015` | `secret_ready == true` | `secret_since_last_ms >= 25000` | `semantic_refinement` | 实时实际就绪替代 DB2 基础 25s 保守间隔代理（兼容第二舞尾部急速缩短冷却） |
| `GCD-020`、`GCD-040` | `secret_ready == false` | `secret_since_last_ms < 25000` 且（`dance_elapsed_ms > 2700` 或 `< 16000`） | `semantic_refinement` | 实时直接确认影分身未就绪，消除日志代理在 16–18s 早舞灰色区间的不可判性 |
| `GCD-030`、`HYP-010` | `dance_remaining_ms >= 2000` | `dance_elapsed_ms < 6500` | `semantic_refinement_hypothesis` | 实时以剩余舞时间 `>=2000ms` 落实 commit `dbb7823`「够打后续终结」前提；属于语义改进假设（`2000ms` 精确阈值待模拟验证，非固定时长等价），运行时附加 `realtime_semantic_refinement_hypothesis_used` 标记 |

### 4. 目标上下文、前序动作与构筑元信息

| 字段名 | 类型 | 说明 |
| --- | --- | --- |
| `active_targets` | `int \| null` | 实时精确可攻击目标数（SimC 可见，WCL 日志为 `null`） |
| `target_context` | `"single_boss" \| "multiple" \| "unknown" \| null` | WCL 动作前 1.5s 伤害命中代理（适配器将 `"boss"` 归一为 `"single_boss"`）；`"unknown"` 视为未知 |
| `target_time_to_die_ms` / `priority_target_single` | `int \| null` / `bool \| null` | 预留扩展字段（日志不可观测） |
| `prior_action` | `str \| null` | 上一个核心输出动作的规范名（`"none"` 表示本场尚无前序核心动作；支持整型 spell ID 自动转换；`null` 表示未知） |
| `prior_action_gap_ms` / `prior_refill_cp` | `int \| null` | 距上一核心动作的毫秒差 / 上次终结技暗影技巧回补点数 |
| `build_matched` | `bool \| null` | 是否符合 5 项核心天赋主构筑；`false` 触发 `MECH-010` 拒答 `out_of_scope_build` |
| `observation_mode` | `"auto" \| "realtime" \| "log_proxy" \| null` | 可随状态或 `decide(..., mode=...)` 指定（调用参数优先） |

---

## 二、观测模式（`observation_mode`）边界

| 模式 | `prefer_exact` 行为 | 适用场景 |
| --- | --- | --- |
| `auto`（默认） | 优先求值 `exact`；仅当 `exact` 为 `Unknown` 时降级求值 `proxy`，并将代理字段写入 `Decision.used_proxies` | 通用测试与混合输入 |
| `realtime` | **严格仅求值 `exact`**，禁用全部日志代理；实时字段缺失时直接返回 `Unknown`（不回退到 `proxy`）；使用非等价语义改进时在 `warnings` 中显式标注 `realtime_semantic_refinement_used` 或 `realtime_semantic_refinement_hypothesis_used` | Phase 7 SimC 映射校验、实时界面决策 |
| `log_proxy` | **严格仅求值 `proxy`**，即使输入字典意外带入实时字段也忽略，强制按 WCL 因果可观测口径运行，并在 `used_proxies` 与 `warnings`（`log_proxy_used`）中记录 | Phase 5 WCL 防泄漏日志回放 |

---

## 三、输出决策结构（`Decision`）与规则开关

`PolicyEngine.decide()` 接口签名（保持向后兼容）：

```python
engine.decide(
    raw_state,
    *,
    scope="core_gcd",           # "core_gcd" | "cooldown_launch"
    mode=None,                  # "auto" | "realtime" | "log_proxy"
    include_hypotheses=False,   # True 时批量启用全部 unverified_hypothesis 规则
    enable_rules=None,          # 可选 Iterable[str]，按 rule_id 显式启用指定规则
    disable_rules=None,         # 可选 Iterable[str]，按 rule_id 显式关闭指定规则（如 GCD-060）
) -> Decision
```

`Decision.to_dict()` 输出结构与三种 `status`（`decided` / `unresolved` / `abstain`）保持稳定不变：

1. **`decided`**：命中明确规则且通过 `MECH-*` 硬约束检验，无高优未知冲突阻塞。
   - `decision_type = "single_action"`：精确单技能推荐（`action` / `spell_id` 非空）。
   - `decision_type = "candidate_set"`：候选技能集合与动作类别推荐（`action = None`，`candidates` 非空，`action_family` 标明 `builder`/`finisher`）。
   - `decision_type = "launch_bundle"`：多非 GCD 技能协同启动窗口（`actions` / `spell_ids` 非空）。
2. **`unresolved`**：因观测缺失或机械约束异常无法安全决策（`missing_core_state`、`missing_required_state`、`mechanic_constraint_violation`）。
3. **`abstain`**：构筑越界（`out_of_scope_build`）或属于独立理论显式留白边界（`uncovered_state`）。

---

## 四、规则谓词与冲突裁决

- 声明式 6 类算子：`eq`/`ne`/`lt`/`le`/`gt`/`ge`/`in`、`field_eq`/`field_lt`、`all_of`、`any_of`、`not`、`prefer_exact`（强制携带 `mapping_relation`）。
- 严格优先级 + 高优未知冲突阻塞：高优先级规则求值为 `Unknown`（且 `blocking_on_unknown = true`）并与低优先级匹配规则存在动作冲突时，禁止静默降级，必须返回 `unresolved (missing_required_state)`。
- 低能量快照非阻塞告警：仅附加 `energy_below_nominal_cost:<action>(<energy><<cost>)` 而不静默否定施法。
