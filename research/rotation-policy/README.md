# 欺诈者敏锐盗贼输出理论结构化与决策接口（Phase 4）

> **版本标识**：`policy_id = trickster-subtlety-rogue-gold-serpent` · `policy_version = 1.0.0-rc1` · `freeze_status = candidate_for_gate1`
> **代码基线**：`integrate/rotation-validation@dbb7823` · **客户端机制参考**：`12.1.5.70961`（`SpellName fdid=1990283`、`SpellDescription fdid=1140089`、`mechanic-tables.json`）

本目录将 [`research/rotation-discovery`](../rotation-discovery/README.md) 前三轮（59 场 +23/+24 黄金风蛇击杀、11,471 个核心输出动作）独立发现的输出理论，结构化为机器可读、可执行、可追溯且支持安全放弃的规则基线，供下游 **Phase 5（真实战斗日志回放）** 与 **Phase 7（SimC APL 转换）** 直接复用。

---

## 一、核心原则与信息隔离声明

1. **严格信息隔离**：本策略全部规则仅源自前三轮高层日志实证发现与本机客户端 `12.1.5.70961` DB2 机制核实，**未参考 SimulationCraft 默认敏锐盗贼 APL、Wowhead / Icy Veins / Method 完整优先级表或 Phase 6 调查结果**。
2. **诚实不完整（拒绝编造）**：对日志未证实或被反例推翻的 10 类场景（如黑火药精确目标数阈值、赤喉之咬精确优先级、舞内多目标低点生成、空 GCD 蓄能等），规则集显式留白，引擎返回 `abstain (uncovered_state)`。
3. **三值逻辑安全降级**：缺失或不可观测字段一律表示为 `None` / `"unknown"`。若高优先级规则因状态缺失无法求值且与低优先级匹配规则存在动作冲突，引擎禁止静默降级，必须返回 `unresolved (missing_required_state)` 并指出 `blocked_rules` 与 `missing_fields`。
4. **假设显式隔离**：所有 `unverified_hypothesis` 规则默认 `enabled_by_default = false`，仅在显式传入 `include_hypotheses=True`（如 Phase 8 消融实验）时参与评估。

---

## 二、目录结构与交付物

| 文件 | 职责 |
| --- | --- |
| [`policy.json`](policy.json) | 唯一权威机器可读规则集（27 条规则：19 条 `empirical_log` + 4 条 `known_mechanic` + 4 条 `unverified_hypothesis`；含技能注册表与 10 类显式未覆盖场景） |
| [`schema.md`](schema.md) | 战斗状态字段定义、实时精确态（SimC）vs WCL 日志代理映射、`Decision` 输出结构、三值逻辑与冲突裁决规范 |
| [`provenance.md`](provenance.md) | 逐条规则来源与证据矩阵、探索/留出指标与原始 WCL 引用、与第三轮 `wider_rule` 的演进差异、10 类故意留白清单 |
| [`engine.py`](engine.py) | 纯 Python 3.10+ 标准库可执行决策引擎（支持 Python `import`、批量决策、`round3_states.py` 行适配器、schema 自检与 CLI） |
| [`test_policy.py`](test_policy.py) | 自动化自测套件（覆盖 schema 合法性、全部核心规则、缺失字段与冲突阻塞、假设开关隔离、第三轮 `wider_rule` 口径对照及 CLI） |

---

## 三、快速使用

### 1. Python 接口（供 Phase 5 / Phase 7 直接导入）

```python
import sys
from pathlib import Path

sys.path.insert(0, str(Path("research/rotation-policy").resolve()))
from engine import PolicyEngine, state_from_round3_row

engine = PolicyEngine.from_file()

# 1) 实时 / SimC 状态（Phase 7 / 模拟校验）
decision = engine.decide(
    {
        "cp": 7,
        "cp_cap": 7,
        "dance_active": True,
        "art_active": True,
        "escalating_blade_stacks": 4,
        "dance_remaining_ms": 6800,
        "secret_ready": True,
        "active_targets": 1,
    },
    scope="core_gcd",
    mode="realtime",
)
# -> status="decided", action="secret_technique", spell_id=280719, rule_id="GCD-010-EARLY-DANCE-SECRET"

# 2) WCL 日志回放行（Phase 5，直接兼容 round3_states.py 行结构）
row = {
    "cp": 7,
    "cap": 7,
    "energy": 90,
    "dance": 1,
    "blades": 1,
    "art": 0,
    "stacks": 11,
    "edge": 2,
    "dance_age": 1100,
    "secret_age": 1000,
    "target_context": "boss",
    "vanish": False,
    "prior": 280719,
    "prior_gap": 1000,
}
replay_decision = engine.decide(state_from_round3_row(row), scope="core_gcd", mode="log_proxy")
# -> status="decided", decision_type="candidate_set", action_family="builder",
#    candidates=[shadowstrike, shuriken_storm], rule_id="GCD-030-DANCE-FULL-CP-PREP-AFTER-SECRET"

# 3) 爆发启动作用域（cooldown_launch）
launch = engine.decide(
    {
        "cp": 7,
        "cp_cap": 7,
        "energy": 75,
        "blades_active": False,
        "dance_active": False,
        "blades_ready": True,
        "trinket_ready": True,
        "secret_ready": True,
        "dance_charges": 2,
        "art_active": True,
    },
    scope="cooldown_launch",
    mode="realtime",
)
# -> status="decided", decision_type="launch_bundle",
#    actions=["shadow_blades", "trinket_heart_of_ulatrek", "shadow_dance"],
#    rule_id="CD-010-MAJOR-BURST-SYNC-LAUNCH"
```

### 2. CLI 调用示例

```sh
# 校验 policy.json 结构与规则统计
python3 research/rotation-policy/engine.py --validate

# 列出全部规则（按优先级排序）
python3 research/rotation-policy/engine.py --list-rules

# 单条状态决策
python3 research/rotation-policy/engine.py --scope core_gcd --mode realtime \
  --state '{"cp":7,"cp_cap":7,"dance_active":true,"art_active":true,"escalating_blade_stacks":4,"dance_remaining_ms":6800,"secret_ready":true,"active_targets":1}'

# 直接喂入 round3_states.py 风格日志行
python3 research/rotation-policy/engine.py --scope core_gcd --mode log_proxy \
  --round3-row '{"cp":7,"cap":7,"dance":1,"blades":0,"art":0,"stacks":10,"edge":2,"dance_age":1000,"secret_age":1000,"target_context":"boss","vanish":false,"prior":280719,"prior_gap":1000}'

# 批量 JSON / JSONL 决策
python3 research/rotation-policy/engine.py --scope core_gcd --batch results/rotation-policy/sample.jsonl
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

- **Phase 5（真实战斗日志回放）**：使用 `state_from_round3_row()` 与 `mode="log_proxy"` 进行严格因果回放，分别统计 `status == "decided"` 的覆盖率、`single_action` 精确命中率、`candidate_set` 候选/动作族命中率，以及 `unresolved`（缺失字段）与 `abstain`（理论显式未覆盖）两类拒答占比。
- **Phase 7（SimC APL 转换）**：通过 `engine.list_rules(rule_kind="decision")` 逐条遍历 `cooldown_launch` 与 `core_gcd` 规则，按 `priority` 顺序将 `condition` 中的 `exact` 分支直接映射为 SimC APL 条件行，并保留每行对应的 `rule_id` 注释用于一致性核验；`unverified_hypothesis` 规则默认不进入最小兜底 APL，留待 Phase 8 单独消融。
- **Gate 1 冻结说明**：当前版本 `1.0.0-rc1` 为可冻结候选版本，等待 Gate 1 人工审查通过后合入 `integrate/rotation-validation` 并冻结为 `1.0.0`。
