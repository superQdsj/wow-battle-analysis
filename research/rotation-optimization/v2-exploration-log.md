# Phase 8.5 第二轮迭代探索与自动优化日志（V2）

> 本日志记录第二轮（Round 2）从源码诊断、人工机制探测（V2 Rounds 1–3）、多目标自动化坐标下降与跨种子剪枝（[`auto_optimize_v2.py`](auto_optimize_v2.py)），到冻结 V2 策略并在 29 组全新未见场景上独立验证的完整过程。第一轮探索日志 [`exploration-log.md`](exploration-log.md) 原样保留未修改。

---

## 阶段 0：第一轮冻结策略 `v1` 源码级尸检（`sc_rogue.cpp` + `SpellDataDump/rogue.txt`）

- **时间**：`2026-12-07 17:22 +0900`
- **SimC 环境**：`~/.local/bin/simc`（`SimulationCraft 1210-01`, `midnight@98b7c5e`, Live DBC `12.1.7.71319`）
- **核心机制发现**：
  1. **终结技影分身 vs 攒星影分身的精通倍率断层**：审计 `sc_rogue.cpp` 发现 `eviscerate_shadow_clone (1269205)`、`coup_de_grace_shadow_clone` 与 `secret_technique_shadow_clone (1269560)` 均受 `Mastery: Executioner (+105.1%) × Flawless Form (+20.0%) = 2.46×` 乘算，而 `backstab_shadow_clone (1269209)` **不受精通加成（`1.00×`）**。第一轮 `actions.apex_prep` 仅覆盖暗舞内，舞外高星且 `ST>=5` 无 `Ancient Arts` 时直接打刺骨错失了大量 `2.46×` 精通影分身。
  2. **`Cloud Cover`（441429/441587/441640）与 `Flawless Form`（441326）核查**：`Cloud Cover` 仅将 `Fazed` 层数上限 +2（总 3 层，1ms ICD，12s 持续）；暗刃开场 0.5s 即满 3 层，无需刻意延后技能。`Flawless Form` 在 `v1` 中覆盖率已达 `99.3%`，无优化空间。
  3. **社区暗刃预留公式的急速反向 Bug**：SimC 社区默认使用 `cooldown.shadow_blades.remains >= 25 - cooldown.secret_technique.duration`，导致急速越高（`duration` 越短），预留窗口反而越长；物理一致形式应为 `cooldown.secret_technique.duration - K`（急速越高预留越短）。

---

## 阶段 1–3：人工结构假设探测（`DEV_SEED_FAST=20261299`, `N=500`, 4 开发场景：`dev_240s / dev_100m_hp / dev_3t / dev_hac`）

共运行 `272` 次结构探索 SimC 作业（`136,000` 有效迭代）+ `2` 次 1-iter 尸检作业：

| 探索轮次 | 正向突破（保留进入自动化搜索空间） | 负向/证伪假设（彻底放弃） |
| --- | --- | --- |
| **V2 Round 1（96 作业）** | **`H1e_ood_apex_st5_noSB`**：舞外单体 `CP>=6 & !AA & ST>=5` 先打背刺/幽暗之刃，较 `v1` 暴涨 **`+1,698`（240s） / `+1,964`（100M HP）**，100M HP 首次突破 `+9,915 (+4.28%)`！ | `H2/H3` 暗舞内扩展 `apex_prep` 至非超载/非秘技状态（`ST>=7/12/14`, `remains>=2.5`, `EB=4`）：100M HP 亏损 `-676 ~ -3,496 DPS`；`H7a/H7d` 无保护 `bp_pool=0` 在 3T 触发暗刃 AA 死锁暴跌 `-207,258 DPS`（立即定位根因：需配套舞外 AoE 飞镖风暴 AA 解锁行）。 |
| **V2 Round 2（88 作业）** | **`R2_17_dance_aa_guard`**：暗舞入口增加 `&(buff.ancient_arts.up\|buff.shadow_techniques.stack<5)` 1-GCD AA 保护，4 场景全正（`+9,191 / +10,469 / +6,773 / +12,027`）；**`R2_10_bp_t3_6_t4_0`**：`3T` 保持 6s 蓄星、`>=4T` 非暗刃等待时立即打黑火药，`dev_hac` 从 `-5,461` 翻正至 `+6,171` 且 `dev_3t` 达 `+14,246`！ | 暗舞内低星（`CP=0`）打背刺/飞镖风暴/毒刃凑死亡之舞（`-507 ~ -9,483 DPS`，损失暗打影分身与 2 星）；暗舞高充能 `charges_fractional>=1.85/1.95` 强制开舞（100M HP 亏 `-1.2k ~ -8.3k`）。 |
| **V2 Round 3（88 作业）** | **`R3_03` `sb_res = secret_technique.duration - 8 / -10`**：100M HP 冲上 `+10,933 (+4.72%)`；**Smart SB Dance #2**：`sec<=6 \| sb<=6 \| (cp>=6 & (aa \| eb=4))` 防止在舞外 1 秒前浪费 AA 与致命一击。 | 暗刃强等暗舞充能 `>=1.2/1.35/1.5`（亏 `-900 ~ -1,800 DPS`）；动态 `Lingering Shadow` 能量阈值（亏 `-300 ~ -1,000 DPS`）；提前 3 秒预开主动饰品（亏 `-1.5k ~ -2.8k`）。 |

---

## 阶段 4：多目标自动化坐标下降 + 跨种子剪枝（[`auto_optimize_v2.py`](auto_optimize_v2.py)）

- **精确算力记录**（详见 [`v2-optimizer-log.json`](v2-optimizer-log.json)）：**`416` 次 SimC 作业、`236,000` 次有效迭代、耗时 `490.5s`**。
- **第 1–2 轮坐标下降（`DEV_SEED_FAST=20261299`, `N=500`, 17 个策略轴）**：
  - 联合目标函数：`0.35 × 100M_HP% + 0.30 × 240s% + 0.20 × 3T% + 0.15 × HAC%`。
  - Pass 2 收敛：全部 17 轴无任何单轴改动可提升 `>+0.04%` 综合目标。自动剔除了 `trinket_with_gore`、`aoedance` 等高噪声选项。
- **跨种子留一剪枝（未见开发种子 `DEV_SEED_PRUNE=20261297`, `N=1,000`）**：
  - 自动剔除在跨种子上不能稳定正贡献的 2 条候选规则（`hold_last_sc`、`sb_wait_gore`）与第一轮残余微操（`vanish_no_ss`、`opener_storm`、`apex_shiv_eb4`、`7-CP Coup de Grace`）。
  - 剪枝后定稿冻结：`v2_ind_clean`（综合目标 `+3.7451%`：100M `+4.76%`, 240s `+3.71%`, 3T `+3.38%`, HAC `+1.13%`）与零微操 `v2_prac_clean`（综合目标 `+3.6362%`：100M `+4.69%`, 240s `+3.52%`, 3T `+3.38%`, HAC `+0.93%`）。

---

## 阶段 5：机制饱和度审计与冻结后 29 组全新独立留出验证

- **冻结产物**：[`apls/opt_independent_v2.simc`](apls/opt_independent_v2.simc)（46 行）与 [`apls/opt_practical_mplus_v2.simc`](apls/opt_practical_mplus_v2.simc)（45 行），策略冻结后零修改。
- **全新留出验证**（[`verify_frozen_v2.py`](verify_frozen_v2.py)，`156` 次作业 / `154,000` 次有效迭代 / `289.1s`，结果见 [`v2-verification-results.json`](v2-verification-results.json)）：
  - 官方基准同步（`N=3,000`）：`fixed_240s` `+3.83%`（`+9,216.6` vs `B0`，`+1,806.8` vs `v1`）；`fixed_100m_hp` **`+4.83%`**（`+11,172.3` vs `B0`，`+2,811.1` vs `v1`，`-19.85s TTK`）。
  - 29 组全新未见留出（全新种子 `20270201–03`）：**`29 / 29` 全正收益（`28 / 29` `p < 0.05`，`0` 负收益）**，同时如实记录了 `4T 180s` 与 `DungeonSlice` 相对 `v1` 的持久 4 目标蓄星相界回落（零泄漏、未回头调参）。
