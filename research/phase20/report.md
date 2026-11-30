> **Phase 21 路径说明**：本文为 Phase 20 原始记录。代码已移至 `research/phase20/`（运行 `python3 -m research.phase20.run_analysis`，测试 `python3 -m unittest research/phase20/test_phase20.py`），攻略移至 `guides/phase20/advanced-subtlety-rogue.md`，清单与缓存路径对照见 [research/README.md](../README.md)。

# Phase 20 研究报告：高端敏锐盗贼微观操作与进阶技巧挖掘

> **游戏版本与数据口径**：WoW Midnight 12.0 · 诸王之眠（Kings' Rest）+24 限时通关 WCL 离线缓存  
> **样本规模（严格区分战斗样本与独立玩家）**：
> - **34 场独立 Boss 战斗**，覆盖 **17 名独立敏锐盗贼玩家**。
> - **黄金巨蛇（`2139`）19 场**：11 场探索集（11 名玩家）+ **8 场留出集（8 名玩家，其中 `驱夜断愁`、`黑川茜贼贼` 2 人与探索集跨报告重复，纯未见新玩家为 6 人）**。
> - **其余三 Boss（`2142` 姆沁巴、`2140` 部落议会、`2143` 达萨大王）各 5 场（共 15 场）**：均来自探索集中的 5 支完整通关队伍，**未经独立留出集验证**。
> - **大秘境共享 `code + fight` 说明**：WCL 大秘境日志将整场钥石的所有 Boss 存入同一个 `fight` ID（例如 `1fPnAdcbGTBJk28C / fight=11` 同时包含该队 4 个 Boss）。因此本阶段 [evidence.json](file:///Users/xialiqun/Desktop/wow-battle-analysis/experiments/phase20/evidence.json) 中每条证据均以 `(code, fight, encounter_id, cache_dir, pull_id, ts_ms)` 唯一定位原始缓存与事件。
>
> **可复现入口与原始盲测产物**：
> - 数据生成：`/opt/homebrew/bin/python3 -m experiments.phase20.run_analysis`（生成 [evidence.json](file:///Users/xialiqun/Desktop/wow-battle-analysis/experiments/phase20/evidence.json)）
> - 专项测试：`/opt/homebrew/bin/python3 -m unittest experiments/phase20/test_phase20.py -v`（10/10 通过；仓库既有 54 项回归测试 54/54 通过）
> - 独立盲测原始交付物：[blind-verification.md](file:///Users/xialiqun/Desktop/wow-battle-analysis/experiments/phase20/blind-verification.md)

---

## 1. 研究发现的产生方式（发现溯源）

| 发现编号与主题 | 产生方式分类 | 实际发现路径说明 |
|---|---|---|
| **发现 1**：`Evasion`（`5277`）实测 ~20% 魔法 AoE 减伤 | **已有知识/审计线索引导 + 程序定量验证** | 既有文档（`README.md`、`phase14/subtlety-rogue.md`）标注“仅时序重叠”，同时 Phase 15 审计（`ISS-010`）已提示存在 16%–30% 减伤；本阶段构建按同场同 Buff 严格配对的乘法反推脚本，并结合盲测发现的团队级 `Aura Mastery` 归属与战末封口，在 34 场（含 8 场黄金巨蛇留出集）上收敛至中位 `20.0%`。 |
| **发现 2**：姆沁巴 `Drain Fluids`（`267618`）的 `Vanish`/`Cloak` 断条 | **程序主动扫描 + 审计交叉印证** | 程序批量扫描 26 场探索集全部 `Vanish`（`1856`）施放前后敌方施法与承伤事件时，自动聚簇出姆沁巴 `Drain Fluids` 首跳后 0.8–1.5s 密集交消失的异常峰值，进一步核对全部 11 次点名的血线与斗篷施放后确认 12.0 满血不消跳、唯消失/斗篷断条（并与 Phase 15 `ISS-003` 相互印证）。 |
| **发现 3**：`SecTech → Shuriken Toss → Coup de Grace`（`114014`）穿插 | **纯程序主动扫描发现** | **首次发现过程**：在探索筛选阶段，程序主动扫描所有位移与远程填充技能（`Shadowstep`、`Sprint`、`Shuriken Toss`）与最近 Boss 机制的时间差，并打印前后相邻技能；结果发现 `Shuriken Toss` 与 Boss 位移/远离机制毫无关联，而打印出的前后序列几乎清一色呈现 `Secret Technique → Shuriken Toss → Coup de Grace`。随后才立项做槽位三向对比与联合 Buff 条件分析。 |
| **发现 4**：达萨 `Gilded Destruction` 读条期预开斗篷 `hitType=0, amount=0` | **已有攻略细节复核 + 程序逐事件核验** | 复核 `phase14/subtlety-rogue.md`“仅记录到 1 笔伤害”表述时，程序检查原始 `damage-taken` 的 `amount`/`hitType` 与 Boss 死亡截断，确认实为 `amount=0, hitType=0` 完全免疫，并按 Phase 15 `ISS-002` 严格剔除 `team-04 R6` 死亡截断轮次。 |
| **发现 5**：`Shadow Blades` 同步/延迟对齐 & `Shadowstep` 边界 | **AI 提出假设 + 程序验证与反例核查** | 针对“爆发与饰品/药水/嗜血对齐”及“暗步保输出连贯性”假设编写统计脚本；验证了饰品/药水高同步性，同时通过反例与盲测识别出大秘境跨波次冷却混杂及 `Shadowstep` 适应症混杂。 |

---

## 2. 核心实证发现（5 项）

### 发现 1：`Evasion`（闪避 `5277`）对魔法 AoE 提供中位 `20.0%` 乘法减伤（纠偏既有认知）

- **【实测事实】** 在 24 场 `2139`/`2143` 日志的 `1,007` 笔 `hitType == 1` 魔法 AoE 伤害（其中 `168` 笔覆盖 `Evasion`）中，控制同场、同玩家、完全一致的其余减伤组合（`Feint` `1966`、`Fade to Nothing` `386237`、`AMZ` `145629`、`Blessing of Sacrifice` `6940`、团队级 `Aura Mastery` `31821`）：
  - **35/35（100%）**配对组为严格正减伤，**隐含乘法减伤中位数 = `20.0%`**（个体配对区间 **`9.48%–31.69%`**，并非每组均精确等于 20%；`2139` n=20 中位 `20.0%`，`2143` n=15 中位 `20.0%`）。
  - 加入 `Beacon of the Savior`（`1245369`）敏感性分层后，**43/43** 为正，中位数仍为 **`20.0%`**。
  - **黄金巨蛇留出集复现（仅 `2139`）**：5/8 场使用闪避，6/6 配对组为正，中位 `22.0%`（含 `Beacon` 分层 9/9 为正、中位 `20.0%`）。
- **【机制推断】** 来源于盗贼通用天赋 `Elusiveness` 在 Midnight 12.0 为 `Evasion` 附加的全伤减免；个体配对围绕 `20%` 的残余波动来自未分层临时减伤/全能触发。

---

### 发现 2：姆沁巴 `Drain Fluids`（`267618`）满血不消 4 跳，`Vanish` / `Cloak` 可中止后 3 跳

- **【实测事实】** 5 场 `2142`（无留出集）共 11 次点名敏锐盗贼（`team-02` 0 次），剔除 1 次因 Boss 0.7s 后死亡截断的 `team-03 #2` 后，其余 **10 次**形成完美分离：
  - **`Vanish` 断条（5/10）**：首跳后 `+825 ~ +1,429 ms` 施放 → 全部仅 **1 跳**。
  - **`Cloak of Shadows` 断条（3/10）**：首跳后 `+752 ~ +1,451 ms` 施放 → 全部仅 **1 跳**。
  - **反例（无 `Vanish` 且无 `Cloak`，2/10）**：均在第 2 跳前被治疗抬至 **100.0% 满血**，但依然吃满 **4 跳**：
    - `team-01-2142`（`results/phase13/cache/1fPnAdcbGTBJk28C-11-2142-auto`）：首跳后 **`+1,633 ms`**（`ts=5960479`，`Flash of Light` `19750`）血量达 **`909,480 / 909,480`（100.0%）**，仍吃 `[0, 2006, 4005, 6000]ms` 全部 4 跳。
    - `team-05-2142`（`results/phase14/cache/AF7PD3HBZJvGLxRY-6-2142-auto`）：首跳后 **`+681 ms`**（`ts=2106640`，`Holy Light` `82326`）血量达 **`909,480 / 909,480`（100.0%）**，仍吃 `[0, 1995, 4003, 6007]ms` 全部 4 跳。
  - 同队其他职业对照组：**22/26（84.6%）**吃满 4 跳。
- **【代价与边界】** 断条规避后 3 跳（约 1.8–2.4M 单体伤害），代价为消耗 `Vanish` 或 2 分钟 `Cloak`。**缺少 `DamageDone` 明细，无法评估提前交 `Vanish` 对盗贼个人 DPS 的净影响**（不能断言“零 DPS 亏损”）；且 10/10 均为首跳后反应性断条，未观测到读条期预消失规避第 1 跳。

---

### 发现 3：`Secret Technique → Shuriken Toss → Coup de Grace`（`114014`）穿插及其联合条件边界

- **【实测事实】** 全量 34 场共观测到 **54 次 `Shuriken Toss`**（覆盖 26/34 场）：
  - **53/54（98.1%）**紧接 `Secret Technique`（`280719`），**1/54** 紧接 `Backstab`（`53`）；**54/54（100.0%）**紧接 `Coup de Grace`（`441776`），前后间隔均为标准 1 GCD（中位 `1,006ms` / `1,002ms`）。虽然 WCL 无空间坐标不能直接证实站位距离，但前后均紧邻近战技能强烈指向近战输出循环内穿插，而非远程停手填充。
  - **黄金巨蛇留出集复现（仅 `2139`）**：3/8 场共 4 次，4/4 为 `SecTech → Shuriken Toss → CdG`，3/4 在 `Shadow Blades` 内。
  - 在 `Secret Technique → [X] → Coup de Grace` 完整槽位（**全部 5 种技能合计 `n = 219`**，前 3 种合计 **`207`**，其余为 `Shiv` 9 次、`Backstab` 3 次；注：盲测脚本因非 GCD 过滤表略有差异统计为 `n = 205`，核心比例一致）的三向对比：

| 中间 GCD `[X]` | 次数 | `Shadow Blades` 激活率 | 触发 `Ancient Arts`（≤400ms） | 消耗 `Silent Storm` | 同影舞后段再打 `Shadowstrike` | 同影舞不重复技能均值 |
|---|---:|---:|---:|---:|---:|---:|
| **`Shuriken Toss`** | 53 | **50.9%**（27/53） | **100.0%**（弹道中位 139ms） | **0.0%** | **81.1%**（43/53） | **5.50** |
| **`Shadowstrike`** | 80 | **10.0%**（8/80） | **100.0%**（瞬发 ~23ms） | **0.0%** | **90.0%**（72/80） | **4.45** |
| **`Shuriken Storm`** | 74 | 31.1%（23/74） | **100.0%** | **87.8%** | 83.8%（62/74） | 5.04 |

- **联合条件分布 `(SD, SB, Premeditation, SilentStorm)` 与反例（全部 54 次 `Shuriken Toss` vs 同槽位 80 次 `Shadowstrike`）**：

| 联合状态 `(SD, SB, Premed, SilSt)` | `Shuriken Toss` 次数 | 同状态 `Shadowstrike` 次数 | 观察说明 |
|---|---:|---:|---|
| `(1, 1, 1, 1)` | **27** | 6 | 暗刃 + 预谋 + 影舞全激活时，`Shuriken Toss` 占 `27/33 (81.8%)`，显著偏好。 |
| `(1, 0, 1, 1)` | **16** | 52 | 无暗刃但有预谋时，主流仍为 `Shadowstrike`，`Shuriken Toss` 仅占 `23.5%`。 |
| `(1, 0, 0, 0)` | **6** | 19 | 仅影舞激活、无暗刃无预谋，仍有 6 次使用。 |
| `(0, 0, 0, 0)`（**反例/边界**） | **4** | 0 | 影舞、暗刃、预谋均未激活（`p9-team-04` 56.99s `Backstab→ST→CdG`、`p9-team-05` 16.73s、`p9-team-10` 40.85s、`team-04-2142` 36.73s）。 |
| `(1, 0, 0, 1)` | **1** | 1 | 边际单次。 |

- **【机制推断与限制】** 在 `(SD=1, SB=1, Premed=1)` 条件下，`Shuriken Toss` 可避免重复 `Shadowstrike` 并使影舞不重复技能均值提升约 `+1.05` 个（契合 `Danse Macabre` 机制），且不消耗 `Silent Storm`。但 **4 例无影舞无暗刃反例**与 **16 例无暗刃样本**表明，**现有仅含 Buff 的日志不足以确定该操作的完整充分必要条件**（缺少实时连击点、能量与 `DamageDone` 数值，无法直接量化单发 `Coup de Grace` 的伤害增益）。

---

### 发现 4：达萨大王 `Gilded Destruction`（`1303267`）读条期预开斗篷实现 `hitType=0, amount=0` 免疫

- **【实测事实】** 5 场 `2143`（无留出集）共 8 次斗篷应对 `Gilded Destruction`，**8/8** 在 6 秒读条结束前 `-1,096 ~ -3,763 ms` 预开，全部仅记录 1 条 **`hitType=0, amount=0, absorbed=0`** 事件：
  - **7/8 非截断完整轮次**：施法后剩余战斗时长 `> 15s`，队友吃满 15–16 跳，盗贼后续 **0 跳周期伤害**（含 `team-05 R1`，斗篷在施法后 1.25s 结束仍 0 跳），可证实读条期预开阻断 DoT 挂载。
  - **1/8 Boss 死亡截断轮次**：`team-04 R6`（`remaining_fight_after_cast_ms = 0`），仅能证明初始命中 `hitType=0, amount=0`，**不能单独作为 15 秒 DoT 阻断证据**（与 Phase 15 `ISS-002` 一致）。
- **【数据边界】** 0 次施法完成后反应性开斗篷样本，因此日志**不能验证**后置斗篷是否可驱散已生效的 DoT。

---

### 发现 5：爆发时间对齐（饰品/药水）与 `Shadowstep` 的边界

- **【实测事实】** 34 场共 85 次 `Shadow Blades`（`121471`）：
  - **85/85（100.0%）**与 `Voracious Heart of Ula'tek`（`1297761`）在 `±2s` 内同步（中位差值 `0 ms`，范围 `-83 ~ +2 ms`；高度一致于宏绑定，但日志无法直接读取宏文本）。
  - **18/22（81.8%）**`Potion of Recklessness`（`1236994`）在 `±5s` 内与 `Shadow Blades` 同步。
  - 黄金巨蛇（`2139`）全部 **6 场** 2-SB 且延迟 `SB2` 超过 15 秒（间隔 `108.2–119.1s`，含探索集 4 场 + 留出集 2 场）的战斗，**6/6** 均在 `±1s` 内对齐 5 分钟冷却的 `Potion of Recklessness`。因缺少 `DamageDone`，**无法直接测算该延迟相对卡 CD 施放的净 DPS 损益**。
  - 部落议会 `Explosive Totem`：盗贼参与攻击的 **9 波**中 **6/9（66.7%）**直接对图腾施放 `Shadowstep`（落地后 `113–266ms` 接首刀）；5 队全部 10 波均 0 爆炸，无法据此推断“显著降低漏爆风险”。友方 `Shadowstep`（4/46）全部来自 `team-01` 一人。

---

## 3. 否定假设与不可证实假设

| 假设 | 实测结果 | 严谨结论 |
|---|---|---|
| **H-Neg1：整体上避开在 `Shadow Dance` 内打 `Feint`** | 34 场 372 次 `Feint` 中 **154/372（41.40%）**在影舞内 vs 基准影舞覆盖 **42.14%**（`z = -0.28`）；黄金巨蛇留出集 `38.9%` vs `41.2%`。 | **未发现整体避开的统计证据**（不排除个别玩家或单 Boss 如达萨大王 `27.8%` 的局部习惯）。 |
| **H-Neg2：主动对齐 `Fade to Nothing`（`386237`）覆盖 Boss 大招** | 黄金巨蛇 `Gust` 命中时 FTN 覆盖 `39.8%` vs 全场基准 `42.7%`；达萨 `Quaking Leap` `10.5%` vs `43.3%`。 | **未发现主动对齐证据**，属正常影舞循环自然重叠。 |
| **H-Neg3：`Shadowstep` 缩短 `Burn Corruption` / `Entomb` / `Quaking Leap` 原始停手时间** | 使用 `Shadowstep` 的轮次原始最大输出间隔反而更长（`Burn Corruption` `1,839ms` vs `1,217ms`；`Entomb` `5,849ms` vs `3,523ms`）。 | **不可证实（适应症混杂）**；缺少 `(x, y)` 坐标无法构建反事实。 |

---

## 4. 独立盲测验证对账

独立盲测 Agent（`ba35429b`，原始报告见 [blind-verification.md](file:///Users/xialiqun/Desktop/wow-battle-analysis/experiments/phase20/blind-verification.md)）在不接触 `experiments/phase20/` 的条件下完成 6 题独立重算：
- **盲测直接纠错 2 项**：① 指出 `Aura Mastery`（`31821`）记在奶骑自身而非盗贼，需团队级跟踪；② 暴露我方初版 `build_buff_intervals` 未封闭战末仍激活的 Buff（修复后 Q1 由 `35/36` 收敛为 **`35/35`**，Q6 由 `153/372` 收敛为 **`154/372`**，双方完全一致）。
- **细微差异核实**：Q3 `Ancient Arts` 触发率盲测 `90.6%`（250ms 窗）vs 我方 `100.0%`（400ms 窗），核实 5 次差值系弹道飞行 `251–312ms`；Q3 槽位总次数 `205` vs `219` 系非 GCD 过滤表差异；采纳盲测提出的 `Shadowstep` 适应症混杂与达萨后置斗篷未验证边界。

---

## 5. 可沉淀技术能力评估与 Phase 15 审计对照

### 5.1 本阶段 5 项方法的可沉淀评估（不直接修改正式引擎）

| 方法名称 | 当前实现程度 | 职业依赖度 | 跨职业/跨副本泛化潜力 |
|---|---|---|---|
| **Buff 组合乘法减伤反推** | 原型完整（`analyze_evasion_magic_dr`，支持跨 Actor 团队光环与敏感性分层） | 中（需配置目标职业与团队 DR Buff ID 表） | **高**：可直接用于全职业/全副本自动核验任意减伤 Buff 的实测乘法系数，替代静态人工标注。 |
| **技能槽位比较（Slot Comparator）** | 原型完整（`analyze_shuriken_toss_weave`，支持三向 Buff 与联合状态分布） | 高（锚点技能与状态 Buff 高度依赖专精） | **中-高**：框架本身职业无关，只需替换专精的 `Pre/Post` 锚点与关键 Buff 列表即可挖掘其他 DPS 穿插技巧。 |
| **多跳机制截断识别** | 原型完整（`analyze_drain_fluids` + `analyze_gilded_cloak`，关联跳数、血线事件与战末截断） | 低-中（截断候选技能表需按职业配置：消失/斗篷/无敌/影遁/冰箱等） | **高**：可直接泛化至所有多跳点名 DoT/通道机制，补齐引擎“仅看有伤事件”的结构性盲区。 |
| **多技能时间对齐** | 原型完整（`analyze_shadow_blades_and_shadowstep`，统计 `±Δt` 同步率与长延迟归因） | 低（仅需配置主爆发、饰品、药水、嗜血 ID） | **高**：天然跨职业通用，但大秘境起手阶段需引入前波次冷却状态或标记跨波次混杂。 |
| **Buff 战末区间封口** | 通用基础工具函数（`build_buff_intervals(..., end_ms=p.end_ms)`，已配单元测试） | **零职业依赖** | **极高**：应作为 `battle_analysis/` 所有 Buff 区间重构函数的标准基础修复。 |

### 5.2 对照 Phase 15 审计问题登记表（仅记录纠偏证据，不关闭旧审计问题）

| Phase 15 审计编号 | 原审计问题摘要 | Phase 20 提供的纠偏/补充证据 |
|---|---|---|
| **`ISS-010` (P1)** | 敏锐盗贼闪避（`5277`）跨攻略矛盾，实测 16%–30% 减伤 | 扩展至 34 场（含 8 场黄金巨蛇留出集）并加入团队级 `Aura Mastery` 与战末封口后，35/35（敏感性 43/43）配对为正，精确收敛至中位 **`20.0%`**。 |
| **`ISS-003` (P0)** | 引擎仅关联有伤 Buff，漏掉姆沁巴 `Drain Fluids` 取消 | 补齐敏锐盗贼 11 次点名的完整血线（含 2 例 4 跳反例达 100% 血量的原始治疗事件引用）与 `Vanish`（5/5）/`Cloak`（3/3）断条分离证据。 |
| **`ISS-002` (P0)** | 达萨 `Gilded Destruction` R6 被 Boss 死亡截断，误计入斗篷免疫 | 在 `evidence.json` 中显式标记 `boss_death_truncated`，将 8 次预开斗篷严格拆分为 **7 次非截断完整免疫 + 1 次 `team-04 R6` 死亡截断**。 |
| **`ISS-018` (P1)** | 缺少 `Debuffs`/`DamageDone`/`CombatantInfo` 导致因果无法闭合 | 本阶段同样确认该数据边界：无法直接测算 `Shuriken Toss` 穿插与延迟等药水的净 DPS 收益，亦无法验证达萨后置斗篷驱散。 |
