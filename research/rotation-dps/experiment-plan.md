# Phase 8 正式实验设计方案（Experiment Plan）

> **对应任务**：GitHub Issue #36（Epic #31） · **工作分支**：`research/rotation-dps`（基于 `origin/integrate/rotation-validation@ab1e0e9`）
> **研究目标**：在不修改 Phase 4 冻结输出理论（`v1.0.0`）与 Phase 5B 留出验证结果的前提下，通过严格控制变量的大规模 SimulationCraft 对照与消融实验，量化验证从真实高层日志中发现的敏锐盗贼输出理论的真实模拟伤害价值，并诚实暴露其理论缺口、副作用与适用边界。

---

## 一、严格控制变量与运行协议

所有实验组共用**完全相同**的模拟器二进制、角色构筑、团队增益与统计协议，唯一变量为 APL 决策逻辑：

| 控制维度 | 锁定值 | 核验方式 |
| --- | --- | --- |
| **SimC 引擎版本** | `SimulationCraft 1210-01`（`midnight@98b7c5e0d0598af4299c36b9dca1d89b25095914`，Live DBC `12.1.7.71319`） | 每次运行核验零非装备告警（仅允许 Phase 6 已记录的 2 条披风/戒指 `Implementation Not Yet Verified` 提示） |
| **Phase 4 冻结输入** | `research/rotation-policy/policy.json`（`v1.0.0`, `frozen`，SHA-256 `4f34c60a5e35208be3360fb9242fa7bd69d8da7f9d53e08f74602b7e58d2ffab`） | 启动前强制校验 SHA-256 与 `MECH-010` 构筑守卫 |
| **Phase 5B 留出清单** | `research/rotation-replay/holdout-manifest.json`（SHA-256 `3408ce022c12e7356229d587f0192a7913556be4e6fb8a9a72bd97da70f27fc2`） | 启动前强制校验 SHA-256 零变更 |
| **角色构筑与属性** | `research/simc-feasibility/profiles/didada_base.simc`（Didada +24 黄金风蛇：77 项天赋、16 件装备含午夜 S2 4 件套、乌拉特克贪婪之心 + 扭曲恐兽触须、同款合剂/食物/药水/符文/油） | `input=research/simc-feasibility/profiles/didada_base.simc` 统一引用 |
| **战斗环境与团队增益** | `fight_style=Patchwerk`、`desired_targets=1`、`vary_combat_length=0`、`optimal_raid=1` | 写入每份 `.simc` 文件头 |
| **确定性与统计输出** | `deterministic=1`、`threads=1`、`iterations=1001`（**1,000 次有效迭代**）、`report_iteration_data=0.5`（导出 100% 全部 1,000 轮逐迭代 DPS）、`report_details=1`、`separate_stats_by_actions=1` | 强制断言 `effective_iterations == 1000`、`folded_marker_rows_total == 0` |

### 双场景与 `max_time` 截断/畸变控制（重要方法学修正）

1. **场景一：固定 240 秒单目标战斗（`fixed_240s`）**
   - 参数：`fixed_time=1`、`max_time=240`、`vary_combat_length=0`。
   - 意义：对标 +23/+24 黄金风蛇实战约 4 分钟单目标击杀窗（约 3 轮 90s 暗影之刃周期），严控战斗时长 `min == max == 240.000s`。
2. **场景二：固定一亿血量单目标战斗（`fixed_100m_hp`）**
   - 参数：`fixed_time=0`、`override.target_health=100000000`、`max_time=2400`、`vary_combat_length=0`。
   - **为什么必须锁定 `max_time=2400`？** 实测发现 SimC 在 `fixed_time=0` 下的硬截断上限为 `2 × max_time`，且 `max_time` 决定 `fight_remains` 初始预期值：
     - 若沿用 SimC 默认 `max_time=300`，当实际击杀时间达到 `~430–450s` 时，`t ≥ 280s` 之后 `fight_remains` 会持续为 `0`，导致社区 APL 的 `fight_remains<=20/10` 斩杀兜底提前 150 秒错误触发，人为拉低社区基准 DPS 约 `-9,184 DPS`（从 `232,202` 降至 `223,018`）；
     - 若设置 `max_time=240`，`2 × max_time = 480s` 更会直接截断慢速迭代（实测 `dmg_min = 98,952,980 < 100,000,000`）；
     - 实测 `max_time ∈ {600, 1200, 1800, 2400}` 在社区基线上**逐位完全一致**（`232,201.75 DPS`、`431.24s TTK`），且 `max_time=2400`（硬截断 `4800s`）可确保即使最慢的零爆发对照 `A0`（`~1,550s`）也 100% 真实击杀目标、`0` 次截断且不提前触发 `fight_remains` 畸变。
   - 强断言：每次 `fixed_100m_hp` 运行均自动校验 `dmg.min >= 100,000,000` 且 `fight_length.max < 4799s`。

### 探索与确认分离的多随机种子协议

严格遵循研究原则第 9 条（区分探索与确认）：

- **正式五套基准策略**：在 **3 个独立随机种子**（`20261206`、`20261213`、`20261220`）上分别运行 `1,000` 次有效迭代（每策略每场景合计 **3,000 次有效迭代**），同时汇报主种子与三随机种子汇总结果及种子间极差。
- **参数探索扫描（实验 A 剩余舞时间阈值、实验 D 暗影之刃预留阈值）**：先在**独立探索种子 `20261299`**（500 次有效迭代）上扫描候选阈值；
- **正式确认消融（实验 A–G 全矩阵）**：全部锁定变体在**独立确认种子 `20261206`（主确认，240s + 100M HP 各 1,000 次有效迭代）与 `20261213`（独立复现确认，240s 1,000 次有效迭代）** 上正式评估，彻底杜绝参数筛选偏差（winner's curse）。
- **统计显著性检验**：由于不同 APL 在首个分歧动作后会消耗不同的 RNG 流，严格采用保守的双样本 **Welch t 检验**（汇报差值 $\Delta\text{DPS}$、95% 置信区间 $\pm 1.96\sqrt{\text{SE}_A^2 + \text{SE}_B^2}$、$t$ 统计量与双侧 $p$ 值），不误用假设 RNG 完全同步的配对误差。

---

## 二、来源隔离标签规范

所有实验臂均强制标注规则来源，绝不将模拟新增假设混作已验证日志理论：

1. `empirical_log`：Phase 4 冻结的 15 条核心 GCD 日志发现规则（`GCD-010` ~ `GCD-065`）；
2. `known_mechanic`：4 条已知职业机制约束（`MECH-010` ~ `MECH-040`）与 `precombat` 准备；
3. `realtime_semantic_refinement`：Phase 7 按 Phase 4 `prefer_exact` 引入的实时状态改进（`cooldown.secret_technique.ready`、`buff.shadow_dance.remains>=2`）；
4. `candidate_resolution`：Phase 7 对多候选集规则（`GCD-030/035/045`）的单目标技能落点选择；
5. `derived_launch_policy`：Phase 4 依据 `OBS-BURST-01~03` 推导、默认关闭的 4 条爆发启动假设（`CD-010/020/030/035`）及未验证假设（`HYP-010/020/030/040`）；
6. `simulation_experiment_hypothesis`：**Phase 8 新增模拟实验假设**（例如 `GCD-060` 增加 `sht>=5`、独立防启动死锁准备、独立小舞暗影之刃冷却预留、自定义舞余量阈值），明确标明未经日志验证；
7. `minimal_fallback` / `community_fallback`：4 行最小兜底 / 完整 53 行社区默认 APL 兜底（零删减）。

---

## 三、正式实验矩阵总览

### 第零部分：五套标准策略正式基准（`B0`–`B4`）

| 实验 ID | 策略名称 | 核心 GCD | 爆发启动 | 兜底 | 场景与种子 |
| --- | --- | --- | --- | --- | --- |
| `B0_community_baseline` | 社区默认 APL | 社区 53 行 | 社区 | 社区 | 240s + 100M HP × 3 种子 × 1,000 迭代 |
| `B1_empirical_only_minimal` | 独立规则 + 最小兜底（无爆发，A0） | 冻结 15 条 | 无 | 最小 4 行 | 同上 |
| `B2_research_minimal` | 独立规则 + 推导启动 + 最小兜底（策略 A） | 冻结 15 条 | `CD-010/020/030/035` | 最小 4 行 | 同上 |
| `B3_empirical_community` | 独立规则 + 社区兜底（B0） | 冻结 15 条 | 社区兜底 | 社区 53 行 | 同上 |
| `B4_research_community` | 独立规则 + 推导启动 + 社区兜底（策略 B） | 冻结 15 条 | 推导 + 社区兜底 | 社区 53 行 | 同上 |

### 实验 A–G 重点消融与控制变量设计

- **实验 A（满点补生成 `GCD-030/035`）**：在策略 A 与锁定社区全冷却控制组 `E3` 双载体上，对比默认、关闭补生成（`off`）、仅影分身后（`after_secret_only`）、全舞段补生成（`always_prep`）、候选生成技替换（`shadowstrike` / `shuriken_storm` / `silent_storm_shuriken`）及剩余舞时间阈值（探索 `0/1/1.5/2/2.5/3s` → 确认 `0/1/2/3s` + `elapsed<6.5s`）。重点观测 DPS、诡谋承袭触发次数、连击点回补、连击点/能量溢出与舞内终结技数量。
- **实验 B（影分身优先级 `GCD-010/015` vs `GCD-020`）**：在策略 A 与控冷却 `E3` 双载体上，对比默认（影分身 > 4 层致命一击）、反转优先级（`below_coup`）、关闭晚舞影分身（`early_only`）及完全关闭影分身（`off`），并辅以单迭代确定性时间轴审计影分身冷却浪费与首舞 `F→B→F` 爆发结构变化。
- **实验 C（`GCD-060` 与爆发启动死锁剥离）**：采用 **2 载体 × 4 变体**设计严格区分规则自身输出收益与爆发死锁间接损失：
  - 在策略 A（存在启动死锁）上对比：原始 `GCD-060`、关闭 `GCD-060`（复现死锁）、`GCD-060 + sht>=5`（`simulation_experiment_hypothesis`）、关闭 `GCD-060` + 独立防死锁准备（`cd_ready_sht5` 与 `any_sht5`）；
  - 在无启动死锁载体 `E3`（锁定社区全冷却）与 `B3`（对照 B0）上对比：原始 `GCD-060`、关闭 `GCD-060`、`GCD-060 + sht>=5`，纯测量 `GCD-060` 自身直接 DPS 收益。
- **实验 D（独立小舞 `CD-030/035` 与大爆发 `CD-010` 竞争及双舞桥接 `CD-020`）**：
  - 对比原始启动器、禁低点独立小舞（`CD-035 OFF`）、叠加 `HYP-040`、探索多种暗影之刃冷却预留条件（`rem10/15/20/25`、动态 `blades>=secret.duration`、`blades>=25-secret.duration`、2 充能豁免）并在确认种子上验证动态预留与固定 20s 预留（全部标注 `simulation_experiment_hypothesis`），再叠加 `HYP-030` 舞前保留诡谋承袭；
  - 在原始启动器与解决大爆发饿死后的 `D4` 上分别对比第二舞立即衔接（`derived`）、等待满点+诡谋（`wait_full_cp`）、仅等满点（`wait_full_cp_only`）与关闭第二舞桥接（`off`）。
- **实验 E（核心 GCD、爆发启动与社区兜底的因子隔离）**：将冷却启动层（`p1_*`）提升至 `actions` 最顶端（先于一切 GCD 决策，消除 Phase 7 中 `p2_research_gcd` 抢先执行对社区冷却时机的干扰），构建清晰控制矩阵：
  - **行 1（固定相同顶层社区全冷却 × 5 种核心 GCD 引擎）**：`E1` 朴素 4 行最小 GCD（无影分身）、`E2` 朴素 5 行 GCD（含基础影分身）、`E3` 独立研究 15 条实证 GCD + 最小兜底、`E4` 独立研究 15 条实证 GCD + 社区 GCD 兜底、`E5` 社区 GCD（核验与 `B0_community_baseline` 逐位等价）；
  - **列 2（固定独立研究 GCD + 最小兜底 × 冷却启动瀑布拆解）**：`B1` 无冷却 → `B2` 推导启动 → `E6` 仅社区核心冷却（刃+舞+饰品） → `E7` +爆发药水 → `E8` +消失/影遁/种族 → `E3` +赤喉之咬；
  - **交互交叉组**：`E9` 推导启动 + 社区 GCD、`E10` 改进预留推导启动 + 社区 GCD、`E11` 推导启动 + 朴素含影分身 GCD；并核查全部冷却技能的实际施法次数与单迭代时间轴，明确记录闭环战斗中因资源状态内生反馈导致的不可完全解耦边界。
- **实验 F（实时语义改进与能量等待守卫）**：在策略 A、控冷却 `E3` 与策略 B 上分别独立关闭 `realtime_secret_ready`、`realtime_gcd030_remains`、`guard_fallback` 及三者全关，定量拆解等待时间（`waiting_time`）、总前景施法数、能量/连击点溢出与 DPS 变化。
- **实验 G（Phase 5B 新留出结构性变体 `HYP-020` & `HYP-010`）**：先经单迭代机制日志核验两者在单目标 Patchwerk 构筑下均真实生效（静默风暴每轮爆发自然触发、`shuriken_toss` 40 能量与 `shiv` 10 能量均能在 7 点满点时真实触发 `ancient_arts`），随后在策略 A 与控冷却 `E3` 双载体上执行独立对照实验，并严格区分单目标木桩数值收益与大秘境实战移位/功能性场景边界。

---

## 四、验收与复现口径

1. 全部 233 组正式/探索模拟 `non_item_warnings == 0`、`folded_marker_rows_total == 0`、`effective_iterations` 精确匹配设定值；
2. 全部固定 1 亿血量模拟 `all_iterations_killed_target == true`（`dmg_min >= 100,000,000`，零超时截断）；
3. `E5_commfull_commgcd` 与 `B0_community_baseline` 在 240s 与 100M HP 上均逐位等价（绝对误差 `0.00 DPS`），验证因子隔离框架零逻辑漂移；
4. Phase 8 专项测试 `research/rotation-dps/test_rotation_dps.py` 与仓库严格验收 `make accept`（零跳过）全量通过。
