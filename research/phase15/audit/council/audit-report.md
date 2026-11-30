# Phase 15 独立审计报告：Boss 3 部落议会（The Council of Tribes, Encounter ID: 2140）

> **审计角色**：Agent C（独立战斗数据审计员、WoW 机制研究员与攻略质量审核员）  
> **审计范围**：Encounter 2140（部落议会）在全部 6 份第十四阶段职业/团队攻略（`subtlety-rogue.md`、`arms-warrior.md`、`elemental-shaman.md`、`blood-death-knight.md`、`holy-paladin.md`、`five-player-team.md`）及横向对比报告（`role-comparison.md`）中的所有声明、机制覆盖、战术建议、跨文档一致性与数据/引擎能力。  
> **独立验证方式**：编写独立 Python 脚本 [verify_council.py](file:///Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/council/verify_council.py) 直接解析 5 场原始 WCL JSON 缓存（路径取自 [samples.json](file:///Users/xialiqun/Desktop/wow-battle-analysis/phase14/samples.json)），**零调用** `battle_analysis.*`、`phase13.*` 或 `phase14.*` 计算函数，全量统计与原始事件引用持久化至 [computed-stats.json](file:///Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/council/computed-stats.json)。  
> **样本与版本确认**：5 场均为 WoW **Midnight Season 2**（`gameVersion=1, logVersion=17`，2026-11）+24 完整击杀、分页全部完整（`nextPageTimestamp=null`）；武器战 `Ysemeow@白银之手` 同时出现在 `team-01` 与 `team-03`（2/5 样本重复玩家）。外部机制资料仅作为版本机制辅助并与 WCL 实测证据严格分离标注。

---

## 一、五维审计总览与精确统计

### 1.1 任务 A：事实准确性统计（共 60 条原子声明，见 [accuracy-audit.json](file:///Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/council/accuracy-audit.json)）

| 攻略文件 | 声明总数 | PASS | PARTIAL | FAIL | UNVERIFIABLE |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `phase14/subtlety-rogue.md` | 14 | 2 | 6 | 6 | 0 |
| `phase14/arms-warrior.md` | 10 | 3 | 6 | 1 | 0 |
| `phase14/elemental-shaman.md` | 10 | 4 | 3 | 3 | 0 |
| `phase14/blood-death-knight.md` | 9 | 3 | 3 | 3 | 0 |
| `phase14/holy-paladin.md` | 8 | 3 | 4 | 1 | 0 |
| `phase14/five-player-team.md` | 5 | 0 | 1 | 4 | 0 |
| `phase14/role-comparison.md` | 4 | 1 | 0 | 3 | 0 |
| **合计** | **60** | **16 (26.7%)** | **23 (38.3%)** | **21 (35.0%)** | **0 (0.0%)** |

- **按严重程度分布（60 条声明）**：`P0`: **5** | `P1`: **19** | `P2`: **11** | `P3`: **9** | `NONE`: **16**。

### 1.2 其他四项审计汇总

| 审计维度 | 产物文件 | 总计 | 关键分布 |
| :--- | :--- | :---: | :--- |
| **任务 B：机制完整性** | [mechanic-coverage.json](file:///Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/council/mechanic-coverage.json) | **11 个机制** | **9/11 发布前必改**（含 `Whirling Axes`、`Thundering Totem`、`Torrent Totem` 3 个核心机制在 5/5 专精攻略中几乎 100% 遗漏） |
| **任务 C：战术合理性** | [tactical-audit.json](file:///Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/council/tactical-audit.json) | **9 条建议** | `UNSAFE_MUST_FIX`: **4** (`P0`) \| `NEEDS_REVISION`: **1** (`P1`) \| `INVALID_REVISE`: **1** (`P1`) \| `VALID_WITH_CAVEATS`: **2** \| `VALID`: **1** |
| **任务 D：跨攻略一致性** | [consistency-audit.json](file:///Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/council/consistency-audit.json) | **7 项矛盾** | `P0`: **1** \| `P1`: **4** \| `P2`: **2** |
| **任务 E：数据与引擎能力** | [data-gap-audit.json](file:///Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/council/data-gap-audit.json) | **8 项缺口** | `P0`: **2** \| `P1`: **3** \| `P2`: **2** \| `P3`: **1**；其中 **6/8 属于 `EXISTING_RAW_DATA`**（原始缓存已有数据但引擎未提取！） |

---

## 二、最严重的 P0 发布阻断问题（直接导致死亡/灭团）

### P0-1：武器战「法术反射：常规不用」+ 隐藏 `team-02` 满血秒杀（`CT-017`, `CT-022`, `CT-TAC-001`, `CT-CON-007`, `CT-GAP-001`）
- **原攻略错误**：`arms-warrior.md` L117 速查卡明确写“部落议会 | 法术反射（魔法）：**常规不用**”，正文 L75 建议仅靠治疗与自疗过渡 `Arc Lightning`。
- **原始日志铁证**：
  1. **5 队高手在 P3 共施放 23 次 `法术反射 (23920)`（全战 24 次），其中 17 次在 `Arc Lightning (1305810)` 精确同毫秒（`0–91ms`）提前耗尽 Buff（常规 5,000ms，实测仅持续 `14–1,721ms`）且武器战 0 承伤——证明法术反射可直接反射并免疫 `Arc Lightning`！**
  2. **引擎盲区成因**：被反射的法术不产生 `damage-taken` 事件，分析引擎只检查 `player_hits` 上的 Buff，因而错误统计为 `0` 覆盖，最终诱导攻略写出“常规不用”！
  3. **真实满血秒杀**：`team-02`（`kbFvg7yYjaTh3zAr` Fight 8）`+159.471s`（Arc R1），武器战满血无减伤吃一发 `Arc Lightning`，承受 `999,540` 伤害（`maxHP=999,540`，**过量致死 `36,473`**，未减伤 `1,089,865`，`buffs=""`），当场被**100% 满血一击秒杀**（`kbFvg7yYjaTh3zAr/8/9/damage-taken-01.json#/data/reportData/report/events/data/215`），迫使血 DK 在 `+162.512s` 交出 `复活盟友 (61999)`！战复起身后该战士立刻在 `+166.34s` 开始卡 CD 施放法术反射并成功反射 3 次闪电！

### P0-2：血 DK P2「Backhand 接 Barrel 4.2s」顺序颠倒 + 遗漏 `team-02` 炼狱（Purgatory）平砍致命危机（`CT-037`, `CT-TAC-004`, `CT-GAP-002`）
- **原攻略错误**：`blood-death-knight.md` L63/L114 写 `P2 Backhand 易伤接 Barrel（4.2s）` 并建议用死亡脚步原地硬吃。
- **原始日志铁证**：
  1. **真实时间轴顺序完全相反**：全部 5 队确定性时间轴均为 **先 `Barrel R1` → `4.20–4.27s` 后 `Backhand R1`**！而 `Backhand` → 下一轮 `Barrel` 的间隔逐轮缩短：`BH1→B2 = 16.4s` → `BH2→B3 = 14.0s` → `BH3→B4 = 11.5s` → **`BH4→B5 = 9.10s`**（在 `team-02`、`team-04` 出现 P2 第 5 轮分摊）。
  2. **致命炼狱事件（完全被引擎排除 `abilityGameID=1` 隐藏）**：`team-02` 中血 DK 未招架 `Backhand R4 (140.23s)` 挂上 10 秒 `Shattered Defenses` 物理易伤 → **`9.10s` 后**吃 `Barrel R5 (149.329s)` 高达 **`2,569,012`** 伤害 → **`0.511s` 后**（`+149.840s`）吃 Aka'ali **一刀平砍（`abilityGameID=1`）高达 `2,094,593`**（`973,400` 伤害 + `1,121,193` 吸收，其中 **`542,024` 为 `Purgatory (114556)` 防死吸收**），血量瞬间跌至 **`1 HP`** 并触发 **`Shroud of Purgatory (116888)`** 至 `+152.857s`（`kbFvg7yYjaTh3zAr/8/9/healing-01.json#/data/reportData/report/events/data/1741` & `1774`）！
  3. 血 DK 在议会战的近战平砍占比高达 **`58.08%`**（`162.08M` vs 技能 `116.99M`），且平砍消耗了 **`64.87M`（占总量 74%）** 的 `鲜血护盾 (77535)`！

### P0-3：敏锐贼推荐用「闪避（Evasion）」扛 P3 第 8 轮冲锋与闪电（`CT-013`, `CT-TAC-002`）
- **原攻略错误**：`subtlety-rogue.md` L68 建议慢队“提前留好斗篷、**闪避**”应对第 8 轮 `Barrel Through` 与 `Arc Lightning`。
- **原始日志铁证**：`evasionAudit` 实测 `Evasion (5277)` 开启期间，敏锐贼对 **`Barrel Through`（3/3 次：`team-03 R7` 458k、`team-04 R1` 410k、`team-05 R8` 153k）** 与 **`Arc Lightning`（2/2 次：`team-03` 455k、`team-05` 226k）** 全部为 `hitType=1` 实打实命中，**0 次闪避**（`team-05 Arc R14` 的 0 伤是 `暗影斗篷` 抗法而非闪避）！引导玩家交闪避硬吃将直接导致猝死。

### P0-4：五人攻略声称「5/5 队 R6/R7 全用 BoP+无敌」且可「提前指定非点名奶骑开圣盾术单吃」（`CT-052`, `CT-TAC-003`）
- **原攻略错误**：`five-player-team.md` L66 称 `5/5 队全部用保护祝福 + 圣盾术免疫单吃 P3 前两轮（R6/R7）... 另一轮若点奶骑或提前指定，奶骑开圣盾术单吃`。
- **原始日志与机制核查**：
  1. 仅 **3/5 队**（`team-02/04/05`）在 R6/R7 使用了 BoP+无敌；`team-01` 全程 **0 次圣盾术**（R7 靠武器战影遁取消），`team-03` 在 R7 **全队硬分摊（3.73M）**、R8 才给元素萨 BoP。
  2. WCL 中 `267494` 不记录 `targetID`，日志无法证明非点名奶骑可“提前指定拦截”；外部机制资料警告若未确认拦截规则或由非点名玩家单独开无敌，冲锋将直击原目标导致未分摊秒杀。

---

## 三、关键 P1 事实错误、跨攻略矛盾与机制/技巧遗漏

1. **P3 `Barrel Through` 与 `Arc Lightning` 最小间隔虚高 4.7 倍（`CT-004`, `CT-044`, `CT-051`, `CT-056`）**：5 份文档统一写 `1.88–2.82 秒`，但原始事件（甚至 `cohort-summary.json` 自身！）显示 3 支队伍间隔不足 1 秒：**`team-05 R8` 仅 `0.40 秒 (399ms)`、`team-02 R6` 仅 `0.55 秒 (553ms)`、`team-04 R8` 仅 `0.82 秒 (820ms)`**（另 `team-01 1.88s`、`team-03 1.88s`）。
2. **两大顶级高手取消冲锋神技被 6 份攻略 100% 遗漏（`CT-008`, `CT-045`, `CT-GAP-001`）**：
   - **`team-02 R8 (+263.30s)`**：敏锐贼在冲锋预告后 `1.51s`（`264.81s`）施放 **`消失 (Vanish 1856)`**，**彻底取消整轮 P3 冲锋（0 命中、无 `266951` 施法）**！
   - **`team-01 R7 (+251.07s)`**：暗夜精灵武器战在预告后 `1.11s`（`252.19s`）施放 **`影遁 (Shadowmeld 58984)`**，**彻底取消整轮 P3 冲锋（0 命中）**！
3. **保护祝福次数与受益者跨攻略矛盾（`CT-027`, `CT-CON-001`）**：`elemental-shaman.md` L17 称“**4 次保护祝福全给元素萨**”，直接与 `holy-paladin.md` L71 冲突。原始日志为 **5 次保护祝福**：4 次给元素萨（`t1 R6, t2 R6, t3 R8, t4 R7`），**第 5 次在 `team-05 R6 (199.6s)` 给了敏锐贼**（均记录为 `266951 hitType=10` 免疫）。
4. **`team-05` 集结呐喊 R2 vs R8 跨攻略矛盾（`CT-009`, `CT-031`, `CT-040`, `CT-045`, `CT-053`, `CT-CON-002`）**：`blood-death-knight.md` L68、`elemental-shaman.md` L75、`subtlety-rogue.md` L63、`five-player-team.md` L68 及 `holy-paladin.md` L73 均错误声称 `team-05 R8` 同步了武器战集结呐喊；实测 `team-05` 集结呐喊交于 **P2 R2 (`100.09s`)**，R8 实际配合 AMZ 的是奶骑 **`Soulcoil Barrier (277.35s)`**（且 `team-04 R8` 并未使用 Soulcoil，`team-03` 硬分摊在 R7 而非 R8）。
5. **血 DK「P1 奶骑铺了 14 次神圣壁垒」严重误计数（`CT-036`, `CT-CON-003`）**：5 场议会奶骑直接对血 DK 施放 `Holy Bulwark (432459)` 为 **`0/28 次`**！血 DK 在 P1 仅通过天赋联动获得 **5 次** Buff 覆盖；`14` 实际是 `allocation.json` 对多跳流血 `Bloodthirsty Axe` 的命中关联链接数。
6. **元素萨「自然守护者 Barrel 12 次 + Arc 11 次 = 23 次」跨窗重复计数（`CT-026`, `CT-GAP-005`）**：5 场部落议会全战自然守护者实际仅触发 **`16` 次（8.75M，0 过量）**；引擎 `[-10s, +5s]` 窗口在 7.3s 周期的 Arc 及邻近 Barrel 间严重重复计数（同理武器战 `复苏之风` 实测 **19 跳**被错算成 22 跳，`治疗药水` 实测仅 `team-03` **1 瓶**被错写成 R11/R12）。
7. **`team-02 Poison Nova` 3.4M 并非“团队伤害”且遗漏驱散/斗篷实证（`CT-005`, `CT-010`, `CT-050`）**：`team-02` 漏断的 `Poison Nova (237.75s)` **仅命中血 DK 一人（6 跳 3.40M）**；敏锐贼于 `239.00s` 交**暗影斗篷自清**（被 `subtlety-rogue.md` L64 误归因为“预开扛 Arc R11”！），奶骑于 `239.08s` 交 **`Cleanse (4987)` 驱散自保**（`holy-paladin.md` 完全遗漏！）。
8. **三大核心 Boss 机制在全部 5 份专精攻略中几乎 100% 遗漏（见 `mechanic-coverage.json`）**：
   - **`Whirling Axes (266206/266191)`**：全 3 阶段持续施放 **50 次**（9–11 次/场，包括 P2/P3 鬼魂施放！），实测造成 **`8.22M`** 伤害（单发最高 `752k`，血 DK 10 击、武器战 4 击），仅 `five-player-team.md` L63 顺带写了 4 个字“避开旋斧”。
   - **`Thundering Totem · Disruption (267257)`**：5 队共完成 **23 次读条**（32 次起手），实测命中奶骑 2 次（打断读条/锁法系），**6 份攻略 0 字提及**！
   - **`Torrent Totem · Torrent (267105)`**：3/5 队吃伤共 **`1.63M`**（奶骑单发最高 **`943k`** 险些秒杀！），**6 份攻略 0 字提及**！
9. **武器战 `team-02` Backhand R1 招架是主动嘲讽逃课而非“顺带”（`CT-020`）**：`team-02` 武器战开启 `剑在人在 (66.05s)` 后，在 `67.86s` **主动对 Aka'ali 施放 `嘲讽 (Taunt 355)`**，故意帮血 DK 100% 招架了第 1 轮 Backhand。
10. **缺失的 `Barrel R5` 与伪造的 `285s/290s` 快慢队分界（`CT-013`, `CT-053`, `CT-057`, `CT-CON-004`, `CT-CON-006`）**：P2 在 2/5 队（`team-02/04`）实测打出 **第 5 轮分摊**（其余 3 队 R5 在击杀 Aka'ali 时中断为 0 命中）；且 `team-02` 总时长最短（`284.69s`）却吃满 **8 次冲锋 + 16 轮闪电**，证明 P3 单阶段耗时（而非总战斗时长）才决定 R8 与闪电轮数。

---

## 四、第十一节已知问题逐项独立复核结论（部落议会适用项）

| 题号 | 审计结论（独立原始日志复核） |
| :--- | :--- |
| **#4** | **不一致**：P3 冲锋免疫单吃实测为 **5 次 BoP**（4 元素萨 + 1 `team-05 R6` 敏锐贼）与 **4 次圣盾术**（`t2 R7, t3 R6, t4 R6, t5 R7`），全部记录为 `266951 hitType=10` 免疫 0 伤；另 2 轮靠 **影遁（`t1 R7`）与消失（`t2 R8`）** 取消。`elemental-shaman.md` L17 与 `five-player-team.md` L66 均存在明显事实错误。 |
| **#5** | **闪避对 `Arc Lightning` 与 `Barrel Through` 均无效！** 实测闪避期吃满 3/3 次冲锋与 2/2 次闪电（`hitType=1`）；`subtlety-rogue.md` L68 建议留闪避应对 P3 冲锋/闪电为 **P0 错误**。 |
| **#6** | **存在边界模糊**：BoP 仅免疫物理（挡 `Barrel` 不挡 `Arc`）；`Cloak` 仅免疫魔法（挡 `Arc` 与自清 `Poison Nova`，不能清物理流血 `Severing Axe`，也不能挡物理 `Barrel`）；`AMZ` 仅减免魔法（挡 `Arc`，不减免物理 `Barrel`）。多处攻略未明确区分。 |
| **#7** | **依赖天赋条件**：议会 5 队奶骑复仇之怒均施放 3 次（P1 `16–31s`、P2 `112–129s`、P3 `208–222s`，间隔 ~90–96s），该排班强依赖减 CD 天赋（当前未查 `CombatantInfo` 天赋，须标注适用前提）。 |
| **#8** | **存在轻度混淆**：已标注实测间隔（如吸血鬼 29.5s、星界 91s），但未区分不同天赋流派导致的实际冷却差异。 |
| **#10** | **部分考虑不足**：`team-05` P2 R2 消耗集结呐喊导致 P3 R8 无集结，但 4 份攻略仍照抄“R8 同步集结”；武器战 P3 法术反射完全未计入排班。 |
| **#11** | **基本区分**，但 `Barrel`（瞬发）与 `Arc`（瞬发）较少存在补覆盖，主要是 `Severing Axe` / `Arc` 间未去重。 |
| **#13** | **存在末轮截断**：`team-05` 第 6 次 `Poison Nova` 起手于 `290.56s`（距 Boss 死亡仅 **`0.41s`**，属死亡截断而非被打断！）；`team-02` `Call of the Elements` 起手于 `283.54s`（距死亡 `1.15s`）；`team-04` `Arc Lightning` 起手于 `293.60s`（距死亡 `0.93s`）。 |
| **#14** | **存在严重单位混用（P2）**：贼/骑/团队攻略写“单场全队总伤”（如 Arc `26.8–34.9M`），战/萨/DK 攻略用同样字样“总伤”写“5 场个人累计承伤”（如 DK Arc `52.60M`），导致单人数值看起来比全队还高。 |
| **#15** | **伪规律，已被样本直接推翻**：总时长 `285s/290s` 无法预测 R8 与闪电轮数（最快队 `team-02 284.69s` 却有 8 冲锋 16 闪电，最慢队 `team-03 297.38s` 仅 14 闪电），实际由 **P3 单阶段耗时** 决定。 |
| **#16** | **未修复且直接影响了议会统计！** `phase13/run.py` 对非黄金巨蛇 Boss 仍硬编码 `pulseToleranceMs=80`，导致 **`team-04 Arc Lightning R8`（235.103s 敏锐贼，235.193s 血 DK，跨度 `90ms`）被错误拆分为 2 段脉冲**（100ms 下为正常 1 段）！ |
| **#17** | **时间覆盖不足以证明——更严重的是反向盲区！** 议会 P3 武器战 23 次法术反射中 17 次因成功反射而无 `damage-taken` 记录，反被引擎漏算为 0 覆盖，制造出“法反常规不用”的 P0 灾难！ |
| **#18** | **未正确解释（P2）**：实测 `386208` 每一笔 `absorbed` 事件占 `amount+absorbed` 的比例均精确等于 **`0.1500`（min=med=max=0.15）**，证明它是 15% 固定常驻减伤的战斗日志记录形式，并非可耗尽护盾“实吸”。 |
| **#19** | **已正确归类**为生命上限增益，但 4 份攻略错把 `team-05` 集结呐喊记在了 R8。 |
| **#20** | **不能等同于成功打断次数**：全战 `拳击 24 / 心灵冰冻 4 / 风剪 4` 中，血 DK 有 **2 次心灵冰冻打在小怪 `Phantom Hex Priest`**，且 `team-04 PN#5`、`team-05 PN#4/#5` 存在多人同轮重断，原始流缺 `Interrupts` 事件。 |
| **#21–22** | 自然守护者确实 0 过量触发，但 `elemental-shaman.md` L16 出现 **23 vs 16 次严重跨窗重复计数**，放大了其实际触发频率。 |
| **#23** | P2 无星界轮元素萨确实高度依赖土元素（6 轮）、神圣壁垒（14 次吸收 `2.92M`）与 Soulcoil（6 次 `2.33M`），但 `7/29` 计数与 14 次实吸存在口径差。 |
| **#24** | **独立原始坐标验证：高度成立！** 利用 `damage-taken`/`healing` 中的原始 `(x, y)` 坐标计算每位玩家到血 DK 的实时欧氏距离：元素萨在 54 轮未吃 `Arc Lightning` 时距血 DK 中位高达 **`21.62 码`**，在仅有的 6 轮受击时拉近至中位 **`7.09 码`**（同期近战/奶骑受击中位 `4.45–5.18 码`）！原攻略结论方向正确但缺乏坐标实证，且 `role-comparison.md` 误称坐标缺失。 |
| **#25** | **不准确（FAIL）**：实际为 **5 次 BoP**（4 元素萨 + 1 敏锐贼 `team-05 R6`），非“4 次全给元素萨”。 |
| **#26–27** | **过度归因**：血 DK `Backhand` 10/19 次 `hitType=8` 招架中，**8/12 次有符文刃舞、2/7 次无符文刃舞**（基础招架）；有刃舞时仍有 4/12 次吃满 1.08–1.29M 伤害并挂易伤。 |
| **#28** | 护盾类型区分准确，但遗漏了 **平砍消耗掉 74%（64.87M）鲜血护盾** 的事实。 |
| **#29–32** | 议会血 DK 共 429 次灵界打击（总有效率 `36.0%–57.6%`），现有攻略未单独给议会 `before/during/after` 数据，且因排除平砍遗漏了 `team-02` `Barrel R5 + 平砍` 触发炼狱时平砍对血盾与符能的连续压榨。 |
| **#33** | **已证实**：5 场议会中 `光环掌握 (31821)` Buff 确实 **100% 仅见于施法者奶骑本人**，无法从 Buff 流直接观测队友受覆。 |
| **#34** | 议会仅 **2 次牺牲祝福**（`t3` 266.9s 给武器战、`t4` 55.5s 给武器战，均记录到奶骑承伤流 `6940` 转伤 `0.89M / 0.56M`）；对血 DK 为 **0 次**。 |
| **#35** | `Soulcoil Barrier (1307578)` 在 `healing-01.json` 中存在逐目标、逐笔实吸事件（如元素萨 6 轮 `2.33M`），但 `team-04 R8` 并未施放 Soulcoil 却被 `holy-paladin.md` L73 错写在内。 |
| **#36** | 存在过度推断（如 `AMZ` 对物理冲锋、`光环掌握` 仅凭时间重叠）。 |
| **#37–40** | `Explosive Totem` 10/10 为击杀中断，`Poison Nova` 26/28 有邻近打断施法、1 漏断、1 死亡截断；0 施放的 `清毒图腾` 在 `elemental-shaman.md` 中诚实标注为未验证备选方案（合理），但 `team-02` 实际发生的奶骑 `Cleanse (4987)` 与盗贼 `Cloak` 清毒被遗漏！ |

---

## 五、数据与分析能力审计核心发现（反驳 `role-comparison.md` 的误判）

8 项能力缺口（详见 [data-gap-audit.json](file:///Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/council/data-gap-audit.json)）中，有 **6 项属于 `EXISTING_RAW_DATA`（现有缓存早已具备，仅引擎未提取）**，直接推翻了 `role-comparison.md` 多项“数据缺失”断言：

1. **空间坐标 `(x, y)` 已在原始缓存中**（`CT-GAP-003`）——成功验证元素萨 21.6 码远程躲避 `Arc Lightning`。
2. **血 DK 符能（`classResources type=6`）与白骨之盾层数（`applybuffstack`/`removebuffstack`，实测 2–12 层）已在原始缓存中**（`CT-GAP-004`）。
3. **武器战防御姿态全程覆盖率已在原始缓存中**（`CT-GAP-004`）——实测 5 场议会分别为 `9.88% / 6.94% / 9.25% / 4.36% / 11.93%`。
4. **死亡（`overkill > 0`）、炼狱防死（`114556/116888`）、战复（`61999`）与近战平砍（`abilityGameID=1`）全部已在原始缓存中**（`CT-GAP-002`）。
5. **零受击事件反射（法术反射提前耗尽）与消失/影遁取消冲锋全部已在原始缓存中**（`CT-GAP-001`）。
6. **唯一需要可选新增 WCL API 查询的缺口（`CT-GAP-007`）**：`Debuffs`（核实 `Barrel Through` 预告点名目标与 `Shattered Defenses` 精确持续时间）、`Interrupts`、`Dispels`、`CombatantInfo`（核实天赋构筑）。**现有 P0/P1 修复均无需任何新 API 调用即可完成。**

---

## 六、部落议会章节最终发布建议（按攻略文件）

严格依据第十四节验收标准（存在未解决 P0/P1 发布阻断问题不得给出 `READY`）：

| 攻略文件 | 议会章节发布建议 | 核心阻断原因 |
| :--- | :---: | :--- |
| `phase14/arms-warrior.md` | **`REVISION_REQUIRED`** | **P0**：错写“法术反射常规不用”（实测 17 次反射闪电）且隐藏 `team-02` 满血被闪电一击秒杀；另漏 `Whirling Axes`、影遁取消冲锋、复苏之风重复计数。 |
| `phase14/blood-death-knight.md` | **`REVISION_REQUIRED`** | **P0**：颠倒 P2 `Barrel/Backhand` 4.2s 顺序并遗漏 `team-02` 易伤冲锋+平砍打出炼狱；**P1**：虚报 P1 14 次神圣壁垒、错报 `team-05` R8 集结呐喊、漏 `Whirling Axes` 与图腾拉怪。 |
| `phase14/subtlety-rogue.md` | **`REVISION_REQUIRED`** | **P0**：推荐无效的 `闪避` 扛 P3 冲锋/闪电；**P1**：漏 `Vanish` 取消 R8 冲锋、错报 P3 最小间隔（1.88s vs 0.40s）、错报 `team-05` R8 集结与 `team-02` Poison Nova/斗篷因果、漏 `Whirling Axes`。 |
| `phase14/five-player-team.md` | **`REVISION_REQUIRED`** | **P0**：声称可“提前指定非点名奶骑无敌单吃”；**P1**：错报 5/5 队 R6/R7、`team-03/04/05` R8 组合、0.40s 间隔、Poison Nova 团伤、285s 伪分界及 3 个图腾/旋斧机制。 |
| `phase14/elemental-shaman.md` | **`REVISION_REQUIRED`** | **P1**：错报“4 次 BoP 全给元素萨”（实为 5 次，含敏锐贼 1 次）、自然守护者重复计数（23 vs 16）、错报 `team-05` R8 集结呐喊、漏 `Whirling Axes` 与雷鸣/激流图腾。 |
| `phase14/holy-paladin.md` | **`REVISION_REQUIRED`** | **P1**：完全遗漏 `Thundering Totem · Disruption`（23 次读条、2 次命中奶骑！）、`Torrent Totem`（943k 单发命中奶骑！）与 `Poison Nova` + `Cleanse` 驱散；错报 P3 间隔 1.88s 及 R8 Soulcoil+集结组合。 |
| `phase14/role-comparison.md` | **`REVISION_REQUIRED`** | **P1**：将 `EXISTING_RAW_DATA`（坐标 `x/y`、符能、骨盾层数、防姿全程覆盖率）误判为数据不可见，并沿用 1.88–2.82s 与 DRW 10/19 过度归因错误。 |

---

## 七、交付产物路径清单

- 独立验证脚本：[verify_council.py](file:///Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/council/verify_council.py)
- 独立计算全量结果：[computed-stats.json](file:///Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/council/computed-stats.json)
- 任务 A 事实准确性审计：[accuracy-audit.json](file:///Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/council/accuracy-audit.json)
- 任务 B 机制与专精完整性审计：[mechanic-coverage.json](file:///Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/council/mechanic-coverage.json)
- 任务 C 战术合理性审计：[tactical-audit.json](file:///Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/council/tactical-audit.json)
- 任务 D 跨攻略一致性审计：[consistency-audit.json](file:///Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/council/consistency-audit.json)
- 任务 E 数据与引擎能力审计：[data-gap-audit.json](file:///Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/council/data-gap-audit.json)
- 本审计报告：[audit-report.md](file:///Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/council/audit-report.md)
