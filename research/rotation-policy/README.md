# 欺诈者敏锐盗贼输出理论结构化与决策接口（Phase 4）

> **版本标识**：`policy_id = trickster-subtlety-rogue-gold-serpent` · `policy_version = 1.0.0` · `freeze_status = frozen`
> **Gate 1 冻结提交**：`41c55983a9183438e498d7e7dbfb14f61db0f1e3`（来源审阅提交 `research/rotation-policy@730e853`，规则语义零变更）
> **代码基线**：`integrate/rotation-validation@dbb7823` · **客户端机制参考**：`12.1.5.70961`（`SpellName fdid=1990283`、`SpellDescription fdid=1140089`、`mechanic-tables.json`）

本目录将 [`research/rotation-discovery`](../rotation-discovery/README.md) 前三轮（59 场 +23/+24 黄金风蛇击杀、11,471 个核心输出动作）独立发现的输出理论，结构化为机器可读、可执行、可追溯且支持安全放弃的规则基线，供下游 **Phase 5（真实战斗日志回放）** 与 **Phase 7（SimC APL 转换）** 直接复用。

---

## 一、核心原则与信息隔离声明

1. **严格信息隔离**：本策略全部规则仅源自前三轮高层日志实证发现与本机客户端 `12.1.5.70961` DB2 机制核实，**未参考 SimulationCraft 默认敏锐盗贼 APL、Wowhead / Icy Veins / Method 完整优先级表或 Phase 6 调查结果**。
2. **区分“爆发结构观察”与“主动启动决策”**：前三轮日志证明了玩家开启爆发时的入场状态与窗口结构（沉淀于 `policy.json#observed_burst_structures`），但因缺乏未开启时刻的实时冷却/充能分母，由此推导出的主动启动规则（`CD-010/020/030/035`）与 `HYP-010/020/030/040` 统一归为 `unverified_hypothesis` 且默认关闭，绝不混入已验证实证基线。
3. **禁止不严格的固定时长换算**：实时模式与日志代理模式优先共用与原始研究语义一致的字段（`dance_elapsed_ms`、`secret_since_last_ms`），不做易受急速/持续时间波动扭曲的倒减换算；确实采用实时精确态替代历史代理的条款强制标注 `mapping_relation`。
4. **诚实不完整与三值安全降级**：11 类证据不足场景显式留白返回 `abstain (uncovered_state)`；高优先级规则因字段缺失求值为 `Unknown` 且与低优先级规则动作冲突时，禁止静默降级，必须返回 `unresolved (missing_required_state)`。

---

## 二、目录结构与交付物

| 文件 | 职责 |
| --- | --- |
| [`policy.json`](policy.json) | 权威机器可读规则集（27 条规则：15 `empirical_log` + 4 `known_mechanic` + 8 默认关闭的 `unverified_hypothesis`；另含 3 组 `observed_burst_structures` 与 11 类 `uncovered_scenarios`） |
| [`schema.md`](schema.md) | 战斗状态字段定义、双模式共用字段与 `prefer_exact` 映射性质清单、`Decision` 输出结构、三值逻辑与规则开关说明 |
| [`provenance.md`](provenance.md) | 爆发观察与启动假设三层区分、默认 19 条基线证据矩阵、59 场历史数据按粒度严格分离的一致性核对、11 类故意留白清单 |
| [`engine.py`](engine.py) | 纯 Python 3.10+ 标准库可执行决策引擎（含 `PolicyEngine`、`state_from_round3_row`、`enable_rules`/`disable_rules` 独立开关、`validate_policy` 与 CLI） |
| [`test_policy.py`](test_policy.py) | 自动化自测套件（覆盖 schema、核心规则、实时/代理边界、缺失字段与冲突阻塞、爆发启动假设与 `GCD-060` 独立开关、`wider_rule` 对照及 CLI） |

---

## 三、快速使用

### 1. Python 接口（供 Phase 5 / Phase 7 直接导入）

```python
import sys
from pathlib import Path

sys.path.insert(0, str(Path("research/rotation-policy").resolve()))
from engine import PolicyEngine, state_from_round3_row

engine = PolicyEngine.from_file()

# 1) 实时 / SimC 模式（使用原始语义字段 dance_elapsed_ms + 实时就绪 secret_ready）
decision = engine.decide(
    {
        "cp": 7,
        "cp_cap": 7,
        "dance_active": True,
        "art_active": True,
        "escalating_blade_stacks": 4,
        "dance_elapsed_ms": 1200,
        "secret_ready": True,
        "active_targets": 1,
    },
    scope="core_gcd",
    mode="realtime",
)
# -> status="decided", action="secret_technique", spell_id=280719,
#    rule_id="GCD-010-EARLY-DANCE-SECRET", warnings=["realtime_semantic_refinement_used"]

# 2) WCL 日志回放（Phase 5，直接兼容 round3_states.py 行结构）
row = {
    "cp": 7, "cap": 7, "energy": 90, "dance": 1, "blades": 1, "art": 0,
    "stacks": 11, "edge": 2, "dance_age": 1100, "secret_age": 1000,
    "target_context": "boss", "vanish": False, "prior": 280719, "prior_gap": 1000,
}
replay_decision = engine.decide(state_from_round3_row(row), scope="core_gcd", mode="log_proxy")
# -> status="decided", decision_type="candidate_set", action_family="builder",
#    candidates=[shadowstrike, shuriken_storm], rule_id="GCD-030-DANCE-FULL-CP-PREP-AFTER-SECRET"

# 3) Phase 8 消融开关示例：关闭低置信度实证规则 GCD-060，或显式启用推导爆发启动假设 CD-010
ablation = engine.decide(
    state_from_round3_row(row),
    scope="core_gcd",
    mode="log_proxy",
    disable_rules=["GCD-060-ORDINARY-FULL-CP-PRIME-EDGE4"],
)
launch = engine.decide(
    {
        "cp": 7, "cp_cap": 7, "energy": 75, "blades_active": False, "dance_active": False,
        "blades_ready": True, "trinket_ready": True, "secret_ready": True,
        "dance_charges": 2, "art_active": True,
    },
    scope="cooldown_launch",
    mode="realtime",
    enable_rules=["CD-010-MAJOR-BURST-SYNC-LAUNCH"],
)
# 默认 include_hypotheses=False 且未 enable_rules 时返回 abstain (uncovered_state)
```

### 2. CLI 调用示例

```sh
# 校验 policy.json 结构与规则统计
python3 research/rotation-policy/engine.py --validate

# 列出全部规则（按优先级排序）
python3 research/rotation-policy/engine.py --list-rules

# 单条实时状态决策（含独立开关示例）
python3 research/rotation-policy/engine.py --scope core_gcd --mode realtime \
  --disable-rule GCD-060-ORDINARY-FULL-CP-PRIME-EDGE4 \
  --state '{"cp":7,"cp_cap":7,"dance_active":false,"blades_active":false,"vanish_active":false,"art_active":false,"escalating_blade_stacks":4,"active_targets":1}'

# 显式启用爆发启动假设测试 cooldown_launch
python3 research/rotation-policy/engine.py --scope cooldown_launch --mode realtime \
  --enable-rule CD-010-MAJOR-BURST-SYNC-LAUNCH \
  --state '{"cp":7,"cp_cap":7,"blades_active":false,"dance_active":false,"blades_ready":true,"trinket_ready":true,"secret_ready":true,"dance_charges":2,"art_active":true}'
```

---

## 四、复现与验收命令

在仓库根目录执行：

```sh
# 1. 运行本阶段策略与引擎全量自测
python3 -m unittest discover -s research/rotation-policy -p "test_*.py" -v

# 2. 校验规则文件
python3 research/rotation-policy/engine.py --validate

# 3. 仓库全量严格验收（零跳过）
make accept
```

---

## 五、面向下游阶段对接说明

- **Phase 5（真实战斗日志回放）**：使用 `state_from_round3_row()` 与 `mode="log_proxy"` 进行严格因果回放，按 **精确技能预测（`single_action`）**、**候选技能集合（`candidate_set`）**、**动作类别（`action_family`）**、**状态不足（`unresolved`）** 与 **理论未覆盖（`abstain`）** 分别报告指标，禁止将不同粒度命中率合并。
- **Phase 7（SimC APL 转换）**：
  - 默认已验证基线包含 15 条 `empirical_log` 核心 GCD 规则与 4 条 `known_mechanic` 约束；所有 `cooldown_launch` 启动规则（`CD-010/020/030/035`、`HYP-040`）均为默认关闭的 `unverified_hypothesis`，须在 Phase 7/8 显式启用并标注假设来源；
  - `GCD-030`、`GCD-035`、`GCD-045` 仅冻结候选技能集合与动作类别语义，**不在 Phase 4 提前强制规定模拟中单选哪一技能**，具体候选落点由 Phase 7 实现并标注来源；
  - `GCD-060` 保留为低置信度实证规则，支持通过 `disable_rules` 在 Phase 8 独立消融对照。
- **Gate 1 冻结说明**：本规则集已通过 Gate 1 人工审阅并由 `1.0.0-rc2` 正式冻结为 `1.0.0`（合入 `integrate/rotation-validation`），下游 Phase 5B 与 Phase 7 必须直接消费本冻结基线，禁止事后调参或修改已审阅规则语义。

---

## 六、Gate 1 冻结记录（`v1.0.0`）

| 冻结元数据 | 值 |
| --- | --- |
| `policy_id` | `trickster-subtlety-rogue-gold-serpent` |
| `policy_version` | `1.0.0`（`freeze_status = frozen`） |
| `frozen_at_utc` | `2026-12-06T14:44:55Z` |
| 来源审阅分支与提交（`1.0.0-rc2`） | `research/rotation-policy` @ `730e85327f5be4f40093e2e6d65e7faea38d70ed` |
| Gate 1 冻结 Commit（`integrate/rotation-validation`） | `41c55983a9183438e498d7e7dbfb14f61db0f1e3` |
| `policy.json` SHA-256 | `4f34c60a5e35208be3360fb9242fa7bd69d8da7f9d53e08f74602b7e58d2ffab` |
| `engine.py` SHA-256 | `5a7e205819752db6f36f5d6f0ba69dbba6feb83cf584888b4f0fbeb64262c6db` |
| 规则统计 | 共 27 条：**默认启用 19 条**（4 `known_mechanic` + 15 `empirical_log`），默认关闭 8 条（`unverified_hypothesis`）；另含 3 组 `observed_burst_structures` 与 11 类 `uncovered_scenarios` |

### 默认启用规则清单（19 条）

| # | `rule_id` | `scope` | `rule_kind` | 优先级 | `source_type` | 置信度 | 决策类型 / 输出 |
| ---: | --- | --- | --- | ---: | --- | --- | --- |
| 1 | `MECH-010-BUILD-SCOPE-GUARD` | `all` | `guard` | 1000 | `known_mechanic` | `high` | `abstain`（构筑/7 点上限守卫） |
| 2 | `MECH-020-SHADOWSTRIKE-STEALTH-CONSTRAINT` | `core_gcd` | `constraint` | 990 | `known_mechanic` | `high` | `none`（暗影打击潜行/舞约束） |
| 3 | `MECH-030-COUP-ESCALATING-CONSTRAINT` | `core_gcd` | `constraint` | 980 | `known_mechanic` | `high` | `none`（致命一击 4 层锋化约束） |
| 4 | `MECH-040-FINISHER-CP-ENERGY-CONSTRAINT` | `core_gcd` | `constraint` | 970 | `known_mechanic` | `high` | `none`（终结技连击点与能量告警约束） |
| 5 | `GCD-010-EARLY-DANCE-SECRET` | `core_gcd` | `decision` | 100 | `empirical_log` | `high` | `single_action`: `secret_technique` (`280719`) |
| 6 | `GCD-015-ANY-DANCE-SECRET-READY` | `core_gcd` | `decision` | 95 | `empirical_log` | `high` | `single_action`: `secret_technique` (`280719`) |
| 7 | `GCD-020-DANCE-COUP-WITH-ART` | `core_gcd` | `decision` | 90 | `empirical_log` | `high` | `single_action`: `coup_de_grace` (`441776`) |
| 8 | `GCD-030-DANCE-FULL-CP-PREP-AFTER-SECRET` | `core_gcd` | `decision` | 85 | `empirical_log` | `high` | `candidate_set` (`builder`): `[shadowstrike, shuriken_storm]` |
| 9 | `GCD-035-DANCE-FULL-CP-PREP-EARLY` | `core_gcd` | `decision` | 82 | `empirical_log` | `medium` | `candidate_set` (`builder`): `[shadowstrike, shuriken_storm]` |
| 10 | `GCD-040-DANCE-SINGLE-EVIS-WITH-ART` | `core_gcd` | `decision` | 78 | `empirical_log` | `high` | `single_action`: `eviscerate` (`196819`) |
| 11 | `GCD-042-DANCE-SINGLE-EVIS-MID-LATE` | `core_gcd` | `decision` | 76 | `empirical_log` | `high` | `single_action`: `eviscerate` (`196819`) |
| 12 | `GCD-045-DANCE-LATE-MULTI-FINISHER` | `core_gcd` | `decision` | 74 | `empirical_log` | `medium` | `candidate_set` (`finisher`): `[eviscerate, black_powder]` |
| 13 | `GCD-050-STEALTH-SINGLE-SHADOWSTRIKE` | `core_gcd` | `decision` | 70 | `empirical_log` | `high` | `single_action`: `shadowstrike` (`185438`) |
| 14 | `GCD-055-ORDINARY-SINGLE-BACKSTAB` | `core_gcd` | `decision` | 66 | `empirical_log` | `high` | `single_action`: `backstab` (`53`) |
| 15 | `GCD-056-ORDINARY-MULTI-SHURIKEN-STORM` | `core_gcd` | `decision` | 65 | `empirical_log` | `medium` | `single_action`: `shuriken_storm` (`197835`) |
| 16 | `GCD-060-ORDINARY-FULL-CP-PRIME-EDGE4` | `core_gcd` | `decision` | 55 | `empirical_log` | `low` | `single_action`: `backstab` (`53`，支持 `disable_rules` 消融) |
| 17 | `GCD-062-ORDINARY-FULL-CP-CHAIN-EVIS` | `core_gcd` | `decision` | 54 | `empirical_log` | `medium` | `single_action`: `eviscerate` (`196819`) |
| 18 | `GCD-064-ORDINARY-FULL-CP-COUP-RECENT-SECRET` | `core_gcd` | `decision` | 53 | `empirical_log` | `medium` | `single_action`: `coup_de_grace` (`441776`) |
| 19 | `GCD-065-ORDINARY-FULL-CP-EVIS-RECENT-SECRET` | `core_gcd` | `decision` | 52 | `empirical_log` | `medium` | `single_action`: `eviscerate` (`196819`) |

> 默认关闭的 8 条 `unverified_hypothesis` 规则（需显式 `include_hypotheses=True` 或 `enable_rules=[...]`）：`CD-010-MAJOR-BURST-SYNC-LAUNCH`、`CD-020-MAJOR-SECOND-DANCE-BRIDGE`、`CD-030-SOLO-DANCE-SECRET-PREPARED`、`CD-035-SOLO-DANCE-SECRET-LOW-CP-PREMED`、`HYP-010-AFTER-SECRET-EDGE4-FLEX-BUILDER`、`HYP-020-DANCE-SINGLE-SILENT-STORM-CANDIDATE`、`HYP-030-ORDINARY-HOLD-ART-BEFORE-DANCE`、`HYP-040-SOLO-DANCE-NO-SECRET-CHARGE-CAP`。
