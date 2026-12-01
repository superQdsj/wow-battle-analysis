# 黄金巨蛇（Encounter 2139）· 敏锐盗贼证据文档

本文档记录 [`guide.md`](guide.md) 中每项实战建议的原始日志依据、统计验证与适用边界，并列出已剔除/纠偏的历史错误结论。

---

## 一、数据来源与样本范围

- **原始离线 WCL 缓存**：`WOW_DATA_ROOT=/Users/xialiqun/Desktop/wow-battle-analysis/data`（只读，零网络请求），共 **19 场独立 +24 黄金巨蛇（Encounter 2139）敏锐盗贼通关日志**（战斗时长 `235.3s – 261.7s`，覆盖 17 名独立玩家，全部为 `Trickster` 英雄天赋，全部在开场同拉至少 1 名 `Shadow-Borne Guardian` `133935`）。
  - 探索集 11 场：`team-01..05` + `p9-team-02..07`
  - 留出/扩展集 8 场：`p9-team-08..10` + `p12-3RqCaFm7fhDWQjcK / CjrmV1Ht8MBLNAQZ / DTNp3wMR7jdCnKWr / N4Zq8TgJhBajdDAy / hLDXVWNBCwaR3j6r`
- **参考与交叉验证基线**：
  - Phase 15 黄金巨蛇独立审计（[audit-report.md](../../research/phase15/audit/golden-serpent/audit-report.md)）
  - Phase 20 进阶微操研究（[report.md](../../research/phase20/report.md)）
  - Phase 22 引擎减伤反推与结构化证据（[mitigation-probe.json](../../research/phase22/mitigation-probe.json)、[issue-evidence.json](../../research/phase22/issue-evidence.json)）

---

## 二、核心结论的实证依据

### 1. 战斗时间轴与击杀阈值
- **`Serpentine Gust`（`1311987` / `1311988`）**：
  - 18/19 场完整出现 8 轮施法（`~16 / 44 / 81 / 109 / 146 / 174 / 211 / 239s`），每轮 6 段魔法 AoE，脉冲严格间隔 `1000ms`（总跨度 `~5000ms`）。
  - **快杀截断/跳过**：`p12-3RqCaFm7fhDWQjcK`（`235.3s`）仅打 **7 轮**，完全跳过 R8；`team-01`（`241.9s`）与 `p12-DTNp3wMR7jdCnKWr`（`239.9s`）在 R8 期间击杀 Boss 截断尾段。
- **`Spit Gold`（`265773` / `1312104`）**：
  - 施法 `265773` 完成后，DoT 严格在 **`+2000ms / +4000ms / +6000ms`** 跳出 3 跳。
  - **奇偶轮间隔差异**（Phase 15 审计已证，19 场复核一致）：奇数轮（R1/R3/R5/R7）`Spit` 末跳距下轮 `Gust` 首段约 **3.0s**；偶数轮（R2/R4/R6/R8）间隔约 **6.0s**。
  - **初始溅射 `1312104` 与佯攻时机**：19 场中盗贼共受击 73 笔（中位 `334,379`，最高 `529,652`），盗贼自身未出现单轮双吃；Phase 15 记录 `team-04` 227.09s 武器战与奶骑同毫秒双吃 `1312104`（武器战瞬掉 818k 跌至 18.5% HP）。常规吃伤的 65 轮 `Spit Gold` 中，**57/65** 选择在施法落地前预开佯攻（覆盖初始溅射与前 2 跳、裸吃第 3 跳，总伤中位 `1.32M`），仅 **7/65** 在落地后延迟开佯攻（裸吃初始溅射、覆盖全部 3 跳，总伤中位 `1.36M`）。
- **`Lucre's Call`（`265923`）**：
  - 19/19 场严格每 `65.0s` 完成召唤（`~56 / 121 / 186 / 251s`），仅战斗时长 `≥ 251s` 的 5 场（`team-03` 255.1s、`p9-team-02` 256.2s、`p9-team-08` 254.5s、`p12-CjrmV1Ht8MBLNAQZ` 261.7s、`p12-hLDXVWNBCwaR3j6r` 257.8s）出现第 4 波。
  - 全 19 场 Boss 均记录 **0 次**小怪增益或回血（`BossBuffs=0, BossHeals=0`）。
- **同拉卫兵（`133935`）**：
  - 19/19 场开场均同拉卫兵，`Heavy Slams`（`1310755`）每 ~2.7s 一跳（物理 AoE，持续至卫兵死亡，范围 `14.6s – 55.5s`，100% 重叠 `Gust` R1），`Suppression Slam`（`270003`）正面读条全部靠走位躲避（0 命中）。

### 2. 技能 GCD 实证与最小防御代价审查
- **无 GCD 技能实证**（基于 19 场盗贼相邻施法间隔）：
  - `Feint`（`1966`，n=212）：与前后核心技能（`Shadowstrike`、`Eviscerate`、`Secret Technique`、`Coup de Grace`）最小施法间隔仅 **`10–29ms`**（`min=1ms`），证实 **12.0 版本 `佯攻` 不占用输出 GCD**。
  - `Evasion`（`5277`，n=24）：`min=1ms, p10=64ms`（无 GCD）。
  - `Cloak of Shadows`（`31224`，n=35）：`min=223ms, p10=259ms`（无 GCD）。
  - `Crimson Vial`（`185311`，n=12）：`min=672ms, p10=758ms, med=1107ms`（**占用 1 个 GCD**）。
- **单技能过 `Gust` 与低血线条件边界**（19 场全量 ~151 轮 `Gust` 逐轮核查）：
  - **极简存活标杆 `p12-N4Zq8TgJhBajdDAy`**：整场 `248.7s` 仅交 **`8 次佯攻 + 2 次斗篷 + 0 闪避 + 0 猩红之瓶`**（防御端 **0 GCD 消耗**），R1/R5 单斗篷（`minHP = 61.4% / 69.6%`），R2/R3/R6/R7/R8 单佯攻（`minHP = 41.3% – 59.1%`），仅 R4 接在 `Spit` 后单佯攻降至 `27.0%`。
  - **单 `佯攻` 覆盖全样本（n=97）**：纯 `Gust`（n=58）最低血线中位 **`45.8%`**；但全部 12 次跌破 `25% HP` 的险情中，**10/12 发生在无任何团队减伤（`teamCD=False`）的空窗轮**，其余为 `佯攻` 晚开漏前 2 段（`p9-team-09 R2`, `minHP=12.4%`）、早开漏末 2 段（`p9-team-03 R8`, `minHP=7.9%`）或 `Spit` 后残血进 `Gust`（`p9-team-07 R7`, `startHP=39.2% → minHP=19.8%`）。
  - **纯冗余叠交反例**：`Cloak + Feint`（纯 `Gust` n=3，`minHP=84.7%`）与 `Cloak + Feint + Evasion`（`Spit` n=1，`minHP=82.4%`；`HS+Spit` n=1，`minHP=76.9%`）均属无危机状态下的防御溢出。
- **`暗影斗篷`（`31224`）两类高阶用法实证（n=35）**：
  - **用于 `Gust`（30/35）**：因斗篷持续 `5.0s` 而 `Gust` 6 段跨越 `5.0s`，预开组（`-32 ~ -715ms`）固定免疫 1–5 段并吃第 6 段；后开组（`+14 ~ +813ms`）吃第 1 段并免疫 2–6 段（其中 `team-03 R5` 与 `p9-team-07 R5` 第 1 段由队伍护盾全额吸收后实现 0 掉血过全轮）。**15/30** 次为单斗篷无佯攻（最低血线中位 `61–73%`）。
  - **用于预免疫 `Spit Gold`（5/35）**：`team-05 R1`（`-883ms`）、`p9-team-02 R1`（`-992ms`）、`p9-team-05 R2`（`-1235ms`）、`p12-3RqCaFm7fhDWQjcK R2`（`-952ms`）及 `R6`（`-10ms`）在 `265773` 施法完成前开启斗篷，**5/5 记录 `hitType=10/0, amount=0` 且 0 后续跳伤**，同时把 `佯攻` 留给紧接的 `Gust`。
- **`闪避`（`5277`）的真实作用边界**：
  - **对魔法 AoE 有效**：Phase 20 在 35/35 同场同 Buff 配对（含 8 场黄金巨蛇留出集 6/6 为正）中测得隐含乘法减伤中位数 **`20.0%`**（来源 `Elusiveness`）。因此 `teamCD=False` 或 `post-Spit` 时用 `Feint + Evasion`（`n=7` 纯 Gust 无团队减伤组 `minHP=48.3%, med=53.3%`）属于合理无 GCD 加固。
  - **对卫兵 `Heavy Slams` 不可闪避**：实测 `p9-team-06 / 07 / 08`、`p12-CjrmV1Ht8MBLNAQZ` 在开闪避期间 `1310755` 仍为 `hitType=1` 命中（仅享受 `Elusiveness` 百分比减伤，非 100% 闪避）。

### 3. 输出转化、爆发规划与小怪细节
- **`Shadow Blades`（`121471`）90s CD 与 2 vs 3 爆发抉择**：
  - 4 场打出 3 次 `SB` 的实测间隔为 **`90.0s – 96.3s`**（`p9-team-03`: `[33.0, 123.7, 215.2]`；`p9-team-07`: `[8.7, 105.0, 198.9]`；`p12-3RqCaFm7fhDWQjcK`: `[37.6, 130.0, 220.3]`；`p12-hLDXVWNBCwaR3j6r`: `[38.2, 128.2, 219.7]`），证实 `SB` 为 **90s 冷却**。
  - 反观 `team-01`（`SB1=37.2s → SB2=156.3s` align `Pot=156.3s`）、`p9-team-04`（`28.7s → 147.6s` align `Pot=147.4s`）、`p9-team-05`（`35.8s → 154.1s` align `Pot=153.9s`），因延迟 `SB2` 对齐 5 分钟药水导致失去 `SB3` 窗口；而 `p9-team-03` 不延迟 `SB2`（`123.7s`），仍在 `159.6s` 正常吃药并打满 3 次 `SB`。仅当 `SB1 ≥ 54.7s`（如 `team-02 / p9-team-02 / p9-team-09 / p9-team-10 / p12-DTNp3wMR7jdCnKWr / p12-N4Zq8TgJhBajdDAy`）时，`SB3` 已超出击杀时间，延迟 `SB2` 对齐药水才无爆发次数损失。
- **`SecTech → Shuriken Toss → Coup de Grace` 穿插**：
  - 全量 34 场 54 次 `Shuriken Toss`（含 2139 全量 11/19 场共 18 次，其中影舞核心窗口 7/19 场 12 次），**53/54** 紧接 `Secret Technique`，**54/54** 紧接 `Coup de Grace`；在 `(SD=1, SB=1, Premed=1)` 状态下占该槽位 `27/33 (81.8%)`，不消耗 `Silent Storm`（0%）且使同影舞不重复技能均值从 `4.45` 升至 `5.50`（详细反例与边界见 Phase 20 报告）。
- **卫兵与金怪处理**：
  - 19/19 场盗贼在开场 `0–40s` 与金怪波次均频繁施放 `Shuriken Storm`（`13–34` 次/场），17/19 场穿插 `Black Powder`（`2–17` 次/场）；**19/19 场在金怪波次对小怪使用 `Kidney Shot` / `Cheap Shot` / `Blind` 均为 0 次**。
- **`Vanish`（`1856`）用途**：
  - 13/19 场共 21 次 `Vanish` **100% 用于输出循环**（接 `Shadowstrike` / `Shuriken Storm` / `Shadow Dance`），0 次用于防御取消机制。

---

## 三、已剔除或纠偏的历史错误清单

| 来源 | 原错误/过时表述 | 纠偏结论与依据 |
| --- | --- | --- |
| `phase14` 全系列 / `P0` | “超过 255s 出第 4 波小怪会强化/叠加第 8 轮 `Gust`” | **错误（时间线因果颠倒）**：`Lucre's Call` 固定在 `251.0s` 完成第 4 轮，而 `Gust R8` 在 `239.0–244.1s` 已打完。 |
| `phase14` 奶骑/战/总表 / `P0` | “`保护祝福 (1022)` 可保护魔法 `Gust` 与 `Spit Gold`” | **错误（派系误判）**：保护仅免疫物理（实测免疫卫兵 `Heavy Slams` `hitType=10`），对魔法 `Gust`/`Spit` 全额命中且会封禁近战物理攻击。 |
| `phase14/subtlety-rogue.md` | “`闪避` 在 `Gust` 仅有时序重叠，不可作有效减伤” | **错误（机制反转）**：12.0 `Elusiveness` 对魔法 AoE 提供中位 `20.0%` 乘法减伤，可用作无团队大招轮次的无 GCD 加固。 |
| `phase14/subtlety-rogue.md` | “`team-05` 为延迟斗篷流（R1 用佯攻配壁垒）” | **漏判关键操作**：`team-05` 实际在 `5.8s`（`-883ms`）开斗篷**完全免疫 `Spit Gold R1`**，因此 `Gust R1` 才改用佯攻；19 场中共有 3 名独立盗贼（4 场 / 5 次，`黑川茜贼贼` 跨两场复现）采用此打法。 |
| `phase14` 全系列 | “每次 `Spit Gold` 结束距 `Gust` 约 3.0 秒” | **半对半错**：仅奇数轮（R1/R3/R5/R7）间隔 `~3.0s`，偶数轮（R2/R4/R6/R8）间隔为 **`~6.0s`**。 |
| `phase10/subtlety-rogue.md` | “`R1/R5` 需预开斗篷 + `佯攻` 补第 6 段” | **过度保守/冗余**：在健康血线或有基础群疗下，15/30 次单斗篷即可安全过机制（最低血线中位 `61–73%`），且改在首段落地后 `+0.1~0.5s` 开斗篷可直接免疫第 2–6 段。 |
| `phase20` 建议部分 | “只要 R1 早交斗篷或无条件按 `1/5` 排班” | **已条件化收紧**：明确单技能过机制优先，仅在无团队减伤、卫兵 `Heavy Slams` 叠压或 `post-Spit` 残血时才叠交第 2 个减伤。 |
