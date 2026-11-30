# 第十五阶段独立审计报告：Boss 1 · 黄金巨蛇（Golden Serpent, Encounter ID: 2139）

- **审计执行角色**：Agent A（独立战斗数据审计员 / 魔兽世界机制研究员 / 实战攻略质量审核员）
- **审计范围**：Encounter ID `2139`（黄金巨蛇）在全部 6 份第十四阶段攻略（[subtlety-rogue.md](file:///Users/xialiqun/Desktop/wow-battle-analysis/phase14/subtlety-rogue.md)、[arms-warrior.md](file:///Users/xialiqun/Desktop/wow-battle-analysis/phase14/arms-warrior.md)、[elemental-shaman.md](file:///Users/xialiqun/Desktop/wow-battle-analysis/phase14/elemental-shaman.md)、[blood-death-knight.md](file:///Users/xialiqun/Desktop/wow-battle-analysis/phase14/blood-death-knight.md)、[holy-paladin.md](file:///Users/xialiqun/Desktop/wow-battle-analysis/phase14/holy-paladin.md)、[five-player-team.md](file:///Users/xialiqun/Desktop/wow-battle-analysis/phase14/five-player-team.md)）及 [role-comparison.md](file:///Users/xialiqun/Desktop/wow-battle-analysis/phase14/role-comparison.md) 中的全部声明、机制覆盖、战术建议、跨文档一致性与数据能力声明。
- **数据来源与独立性**：直接解析 5 场 +24 完整通关原始 WCL JSON 缓存（`gameVersion=1, logVersion=17`，Nov 2026，WoW Midnight Season 2），由完全独立的纯标准库脚本 [verify_golden_serpent.py](file:///Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/golden-serpent/verify_golden_serpent.py) 生成 [computed-stats.json](file:///Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/golden-serpent/computed-stats.json)，**未导入或调用任何项目原有分析引擎代码**。外部游戏机制资料与 WCL 实测日志严格分开标注。

---

## 1. 审计总览（分维度独立统计）

> 严格按第十五阶段要求分五个独立维度汇报，不使用单一综合评分掩盖高危缺陷。

### 1.1 任务 A：事实准确性统计（[accuracy-audit.json](file:///Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/golden-serpent/accuracy-audit.json)）
共提取并独立复核 **64 条原子声明（`GS-001`–`GS-064`）**：

| 攻略文件 | 声明总数 | `PASS` | `PARTIAL` | `FAIL` | `UNVERIFIABLE` | P0 | P1 | P2 | P3 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `phase14/subtlety-rogue.md` | 15 | 3 | 7 | 5 | 0 | 1 | 5 | 5 | 1 |
| `phase14/arms-warrior.md` | 12 | 6 | 1 | 5 | 0 | 2 | 3 | 1 | 0 |
| `phase14/elemental-shaman.md` | 9 | 5 | 1 | 3 | 0 | 0 | 2 | 2 | 0 |
| `phase14/blood-death-knight.md` | 10 | 3 | 4 | 3 | 0 | 0 | 3 | 4 | 0 |
| `phase14/holy-paladin.md` | 7 | 1 | 3 | 3 | 0 | 2 | 2 | 2 | 0 |
| `phase14/five-player-team.md` | 5 | 1 | 1 | 3 | 0 | 0 | 3 | 1 | 0 |
| `phase14/role-comparison.md` | 6 | 0 | 3 | 3 | 0 | 0 | 2 | 2 | 2 |
| **合计（去重前原子声明）** | **64** | **19** | **20** | **25** | **0** | **5** | **20** | **17** | **3** |

> 注：以上统计中，64 条原子声明里仍有若干条目（如 GS-004/021/030/046/052 共同指向 Spit→Gust 间隔错误）反映跨文档传播的同一根本问题；表内统计准确呈现每一份攻略实际存在的缺陷暴露面。

### 1.2 任务 B：机制与职业应对完整性（[mechanic-coverage.json](file:///Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/golden-serpent/mechanic-coverage.json)）
- **独立建立 Boss + 同拉小怪完整机制目录**：共 **9 项机制**（`GS-MECH-01`–`GS-MECH-09`）。
  - `COMPLETE`：**0 / 9**
  - `PARTIAL`：**5 / 9**（Serpentine Gust、Spit Gold、Lucre's Call/Animated Gold/Luster、Tail Thrash、Guardian Heavy Slams）
  - `MISSING`：**4 / 9**（**Molten Gold 金池**、**Boss 近战平砍**、**同拉卫兵正面 Suppression Slam 270003**、**同拉卫兵近战平砍**）
- **最关键机制遗漏**：
  1. **同拉卫兵 `Suppression Slam (270003)`**：5/5 队全部施放（7 次起手 / 6 次完成，如 team-02 恰在 16.0s 与 Gust R1 首段重合），因高手 100% 躲开导致 0 命中，**全部 6 份攻略 0 字提及**！
  2. **`Spit Gold` 的 `1312104` 初始 AoE 溅射 + 集中放池**：实测 `1312104` 命中 94 笔（波及血 DK 6 笔），在 `team-04` 227.09s 导致武器战与奶骑同毫秒双吃两笔 `1312104`（武器战瞬掉 818k 跌至 18.5% HP！）；且全部 6 份攻略几乎未指导放池规划。
  3. **`Serpentine Gust` 击退站位**：5/6 攻略漏写 Gust 击退与防进金池站位。
  4. **同拉卫兵 `Heavy Slams (1310755)` 为物理 AoE（<50% HP 触发 `Released Inhibitors`）且免疫硬控**：全部 6 份攻略未标物理伤害类型，导致误判斗篷与保护祝福边界。
  5. **黄金巨蛇战坦克近战平砍**：占血 DK 2139 原始承伤 **46.75%**（110.81M），并吞噬 **73.6%** 的鲜血护盾（50.93M，R1/R2 在 Tail 前 5s 打掉 307k–1,142k 血盾）。

### 1.3 任务 C：战术合理性与可执行性（[tactical-audit.json](file:///Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/golden-serpent/tactical-audit.json)）
共审计 **10 条核心战术排班/指导**（`GS-TAC-001`–`GS-TAC-010`）：
- `FAIL`：**5 条**（P0 3 条：第 4 波小怪错绑 R8 Gust、物理 BoP 误用于魔法 Gust/Spit、五人表武器战剑在人在 R3+R6 仅 93s < 120s CD；P1 2 条：固定 R7 集结呐喊、元素萨 R1→R4 缺天赋前提且依赖自然守护者被动稳血）
- `CONDITIONAL_PASS_NEEDS_REVISION` / `PARTIAL` / `MISSING_CRITICAL_FALLBACK`：**4 条**（奶骑 2/5/8 轴缺 90s 减 CD 天赋与 18s 持续说明、盗贼佯攻双充能/闪避 30% 减伤/team-05 斗篷免疫 Spit、血 DK AMZ/神圣壁垒/开场双平砍、奶骑 50% 概率被点 Spit Gold 缺应对方案）
- `PASS_WITH_MINOR_GAPS`：**1 条**（武器战自身法反+剑在人在 R1+R5 主轴）

### 1.4 任务 D：跨攻略一致性（[consistency-audit.json](file:///Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/golden-serpent/consistency-audit.json)）
共识别 **11 项跨文档矛盾**（`GS-CON-001`–`GS-CON-011`）：**P0 3 项**、**P1 4 项**、**P2 4 项**。

### 1.5 任务 E：数据与分析能力缺口（[data-gap-audit.json](file:///Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/golden-serpent/data-gap-audit.json)）
共识别 **13 项缺口**（`GS-GAP-001`–`GS-GAP-013`，**P0 1 项 / P1 6 项 / P2 4 项 / P3 2 项**，允许单缺口多标签）：
- `EXISTING_RAW_DATA`（已有原始数据但引擎未提取/提取有误）：**8 项**（含纠正 `role-comparison.md` 3 处错误声称“日志不可见”的项目：白骨之盾层数、符能 `classResources`、防御姿态全程覆盖率及玩家 `x,y` 坐标！）
- `KNOWLEDGE_REQUIRED`：**5 项**
- `ADDITIONAL_API_REQUIRED`：**4 项**（`CombatantInfo` 天赋验证[最高性价比、每场仅 5 条]、敌方 `Buffs` 验 Luster/Released Inhibitors、`Debuffs` 验 Spit 点名与金怪控场、`DamageDone` 验转火与防姿代价）
- `NOT_RELIABLY_OBSERVABLE`：**1 项**（0 命中机制在成功通关样本中的实际致死伤害）

---

## 2. 最严重的事实错误与阻断性问题（Top P0 / P1 清单）

### P0 级（直接误导实战操作，发布前必须修复）
1. **【P0 · 时间轴因果颠倒】`255s+ 第 4 波小怪会强化/叠加第 8 轮 Gust`**（`GS-012`, `GS-015`, `GS-049`, `GS-055`, `GS-060`, `GS-TAC-003`, `GS-CON-009`）
   - **原始证据**：`Lucre's Call (265923)` 严格每 65.0s 完成一次（`56.0 / 121.0 / 186.0 / 251.0s`，起手 `54.0 / 119.0 / 184.0 / 249.0s`）。`team-04 (250.65s)` 在 `249.12s` 已起手第 4 轮，`team-03 (255.15s)` 在 `251.03s` 完成第 4 轮（`jm7nPhK9VCx1y2tk/52/2/casts-enemies-01.json#/data/reportData/report/events/data/67`）。而 **Gust R8 固定在 `239.0–244.1s` 已全部打完**！第 4 波小怪在 R8 结束 **7 秒后**才召唤，物理上绝对不可能叠加或强化 R8 Gust；且吃满 R8 6 段的门槛是 `244.1s`（4/5 队均吃满），而非 `255s`。
2. **【P0 · 技能伤害类型误导】把物理免疫 `保护祝福 (1022)` 写成魔法机制 `Serpentine Gust` 与 `Spit Gold` 的保护/稳血牌**（`GS-022`, `GS-026`, `GS-047`, `GS-TAC-004`, `GS-CON-008`）
   - **原始证据**：`team-02` 6.42s BoP（`kbFvg7yYjaTh3zAr/8/2/casts-friendlies-01.json#/data/reportData/report/events/data/48`）实测免疫了 **5 笔卫兵物理 `Heavy Slams`**（`hitType=10`），期间 4 笔魔法 `Spit Gold` 与 1 笔 `Gust R1` 均**全额命中**！`team-04` 229.08s BoP（`ZjgCNa2kAH7GLvrw/1/2/casts-friendlies-01.json#/data/reportData/report/events/data/1374`）期间 3 笔 `Spit Gold` 全额命中且于 Gust R8 落地同毫秒过期。引导玩家对魔法机制交 BoP 不仅救不了人，还会封禁武器战近战物理攻击！
3. **【P0 · 不可执行跨攻略冲突】五人队总表将武器战 `剑在人在` 错排在 `R3 + R6`（仅隔 93s < 120s CD）**（`GS-054`, `GS-TAC-009`, `GS-CON-002`）
   - **原始证据**：4/5 队武器战实测走 `R1 (16s) + R5 (146s)`（隔 130s），0/5 队在 R3 或 R6 交剑在人在。五人队总表不仅与武器战攻略直接矛盾，还排出冷却不可能转好的方案。

### P1 级（关键事实/统计/机制/排班错误，发布前必须修复）
4. **【P1 · 重大机制反转】敏锐盗贼 `闪避 (5277)` 在当前版本对 `Serpentine Gust` 实测提供 ~30% 魔法减伤，却被引擎与攻略错判为“仅时间重叠”**（`GS-010`, `GS-TAC-005`, `GS-GAP-001`）
   - **原始证据**：全部 5 队盗贼在 Gust 共 7 轮主动开启闪避；以 `team-01` 同人同机制无其他 Buff 差异的命中比对（`82.03s` vs `45.00s`），仅多出 `5277` 即让 `raw/unmitigatedAmount` 从 **`0.4671` 降至 `0.3252`（精确 -30.4% 额外减伤！）**，5 队全部一致（约 25–30% 减伤，符合 Midnight `Elusiveness` 天赋效果）。
5. **【P1 · 漏判关键操作】将 `team-05` 盗贼错称为“延迟斗篷流”，完全漏掉其 `6.14s` 预开斗篷免疫 `Spit Gold R1`**（`GS-008`, `GS-CON-011`）
   - **原始证据**：`team-05` 盗贼在 `6.14s` 开启斗篷，命中 `Spit Gold R1`（`AF7PD3HBZJvGLxRY/6/2/damage-taken-01.json#/data/reportData/report/events/data/25`）记录 `hitType=10`（0 伤、0 后续跳伤），同时卫兵 `Heavy Slams` 全额命中（证明 Heavy Slams 为物理）。
6. **【P1 · 全系列时间间隔错误】六份攻略全称“每次 Spit 结束距 Gust 仅约 3.0 秒”**（`GS-004`, `GS-021`, `GS-030`, `GS-046`, `GS-052`）
   - **原始证据**：40 对间隔中，奇数轮（R1/R3/R5/R7，20/40）确实为 `2.97–3.03s`，但**偶数轮（R2/R4/R6/R8，20/40）全部为 `5.98–6.03s`**（因 Gust 间隔 28s/37s 交替）。此外 `Tail Thrash` 为瞬发打击（9.5/34.5/...s），非“与 Spit 持续重叠 3.5 秒”。
7. **【P1 · 统计单位严重混用】“总伤”同时指代“单场全队 55.8–62.0M”与“5 场累计个人 60.35–73.51M”**（`GS-020`, `GS-030`, `GS-041`, `GS-CON-001`）
   - **原始证据**：血 DK 写 Gust “总伤 73.51M”（实际为 5 场个人累计，单场均 14.70M），竟然大于五人攻略写的全队“总伤 55.8–62.0M”。
8. **【P1 · 重复玩家未去重 + 过度推广】将 `R7 集结呐喊` 写成“全队公认固定 R7（3/5 队共识）”**（`GS-019`, `GS-TAC-002`, `GS-CON-006`）
   - **原始证据**：`team-01` 与 `team-03` 为同一武器战 `Ysemeow@白银之手`！仅 2/4 名独立武器战在 R7 交集结，且在 1/4/7 轴（R7 双开翅膀+光掌）固定 R7 反而严重溢出。
9. **【P1 · 血 DK 攻略两处硬错误】`AMZ` 与 `神圣壁垒` 归因全错**（`GS-043`, `GS-044`, `GS-CON-004`, `GS-CON-005`）
   - **原始证据**：1）4 次 AMZ 有 2 次（`team-04 R2`、`team-02 R8`）与奶骑复仇之怒直接重叠，并非“4 支队伍精准交在无翅膀空窗轮”；2）5 场奶骑共施放 24 次神圣壁垒，**对血 DK 直接施放 0/24 次**，血 DK 攻略的“同拉卫兵铺 11 次”系误将 `allocation.json` 对 `mode='hits'` 生成的 11 笔命中链接错数成 11 次施法！
10. **【P1 · 天赋前提缺失 + 被动误用】奶骑 `2/5/8` 翅膀轴与元素萨 `R1→R4` 星界轴缺减 CD 天赋前提；元素萨把 `<35%` 被动 `自然守护者` 写成无减伤轮稳血方案且含 4 次串窗误归**（`GS-029`, `GS-031`, `GS-032`, `GS-045`, `GS-TAC-001`, `GS-TAC-007`）
    - **原始证据**：5 队奶骑复仇之怒持续均为 **18.0s**（非名义 20s）且 CD 被天赋压至 ~90s；无减 CD 天赋（120s）无法执行 2/5/8 或元素萨 R1→R4。元素萨 `team-04 R1`（8.4s）与 `team-02 R4`（99.1s）的自然守护者实际触发在 Spit Gold 期而非 Gust 期。
11. **【P1 · 重大机制遗漏】Spit Gold `1312104` 初始溅射（可双吃 876k）、Molten Gold 放池、卫兵正面 `Suppression Slam (270003)`、血 DK 2139 近战平砍（46.75% 承伤、吞噬 73.6% 鲜血护盾）、奶骑 50% 概率被点 Spit Gold 应对**（见 `mechanic-coverage.json` 与 `GS-TAC-010`）。
12. **【P1 · 错误的数据缺失声明】`role-comparison.md` 将白骨之盾层数、符能 `classResources`、防御姿态全程覆盖率（0.0%–1.85%）误标为“日志不可见/未知”**（`GS-057`, `GS-058`, `GS-GAP-003`, `GS-GAP-004`）。

---

## 3. 第十一节已知问题逐项核查结论（黄金巨蛇适用项）

| 题号 | 问题摘要 | 独立验证结论（黄金巨蛇 2139） |
| :---: | :--- | :--- |
| **#5** | 闪避是否对 `Serpentine Gust` 有效？ | **有效（约 30% 减伤）！** 经 `unmitigatedAmount` 严格单变量校验，5 队盗贼开闪避期间 Gust 承伤比下降 ~25–30%（`team-01`: `0.4671 → 0.3252`），直接推翻 `skills.py` 与盗贼攻略“仅时间重叠”的旧结论。 |
| **#6** | 保护祝福、圣盾术、暗影斗篷、AMS 免疫边界是否正确？ | **部分错误（P0）**：攻略错误将仅免疫物理的保护祝福(1022)列为魔法 Gust/Spit 协同（实测 BoP 仅免疫卫兵物理 Heavy Slams）；漏掉暗影斗篷免疫 Spit Gold R1（`team-05` `hitType=10`）及斗篷对物理 Heavy Slams 无效；血 DK AMS 正确（仅吸魔法 Gust 13.34M，且可踩 Molten Gold `hitType=10` 0 伤）。 |
| **#7** | 复仇之怒 90–95s 实测间隔是否足以支持固定 2/5/8 或 1/4/7？ | **有条件成立，不可无前提固定**：仅点出减 CD 天赋（使 CD ~90s、实测持续 18.0s 而非 20s）且 R2 提前至 36–39s 预开时成立；未点减 CD 天赋（120s）必卡 CD，应改用 team-01 的 2/7 轴。 |
| **#8** | 吸血鬼/星界/法反/斗篷施法间隔是否被误解为真实 CD？ | **存在混淆**：元素萨 R1→R4（97–101s）需点 `Planes Traveler` (90s CD) 而非默认成立；血 DK 吸血鬼 29.5s 依赖赤红渴望持续耗符能；法反 25s / 斗篷 120s 符合真实 CD。 |
| **#9** | R7 集结呐喊是否应描述为全队公认/固定安排？ | **不应（FAIL）**：3/5 场中有 2 场来自同一玩家 `Ysemeow`（独立玩家仅 2/4），且与 1/4/7 翅膀轴（R7 双开翅膀+光掌）冲突。 |
| **#10** | 减伤安排是否考虑其他机制对同一技能的消耗？ | **不足**：盗贼攻略漏掉 `team-05` Spit R1 消耗斗篷导致 Gust R1 无斗篷；未提醒单充能佯攻无法同时覆盖间隔仅 9s 的奇数轮 Spit→Gust；元素萨 R1 提前在 Spit 期交星界导致 Gust R1 漏尾段。 |
| **#11** | 首次减伤与补覆盖施法是否被正确区分？ | **未清晰区分**：盗贼 R1/R5 把首段前预开佯攻混称为“佯攻补尾段”，Gust 36 轮佯攻混写 31 轮预开与 5 轮首段后补开；奶骑 `team-01 R2` (+2.7s) 与 `team-03 R8` (+0.6s) 翅膀为首段后补开亦未标出。 |
| **#13** | 黄金巨蛇末轮是否存在机制截断？ | **存在**：快队 `team-01 (242.5s)` R8 Gust 仅完整打出 **4/6 段**（20 笔命中）即击杀 Boss；其余 4 队打满 6 段（244.1s）。 |
| **#14** | 伤害总量是否正确区分单场/五场累计/个人/全队？ | **严重混乱（P1）**：见 `GS-CON-001`，3 份单职业攻略把 5 场个人累计写成“总伤”，与另外 3 份的单场全队“总伤”数字交叉冲突。 |
| **#15** | 快慢队 255s 分界是否为机制规律？ | **错误（P0）**：255s 只是 `team-03` 击杀时长，真实机制规律是 244.1s（R8 打满 6 段）与 **251.0s**（65s 周期第 4 轮 Lucre's Call，在 R8 结束 7 秒后）。 |
| **#16** | 80ms vs 100ms 容差问题是否影响 Phase 14 统计？ | **确有实际影响（P2）**：`phase13/run.py` 硬编码 80ms 导致 1）`team-04` Spit R7 拆成 6 段而非 5 段（初始命中跨度 98ms）；2）`team-04` Tail R7 鲜血护盾吸收因 82ms 时间差被丢弃 **183,959 (0.18M)**（真实 16.84M 错报为 16.65M）。 |
| **#17** | 法术反射时间覆盖是否足以证明实际减伤？ | **已由 `unmitigatedAmount` 独立证实**：Gust 不可反弹但 23920 确实稳定提供 ~20% 魔法减伤（`0.54` vs 基线 `0.70–0.82`）。 |
| **#18** | 防御姿态实际吸收事件是否被正确解释？ | **未正确解释（P2）**：386208 实测 `absorbed/raw = 0.1500` 恒定，是 15% 百分比减伤以 absorbed 记账，并非有限护盾；大墓地的意志(206967)同理。 |
| **#19** | 集结呐喊是否被正确归类为生命上限增益？ | **归类正确**：且经原始 `maxHitPoints` 校验，实测精确提升全队最大生命值 **+17.0%**（`999,520 → 1,169,438`），持续 **15.6 秒**。 |
| **#21/#22** | 自然守护者回血能否证明避免死亡 / 是否被误当主动防御？ | **不能证明避免死亡，且存在误用（P1）**：`team-01` 触发自然守护者后 0.26s 奶骑圣光术即造成 322k 过量治疗；攻略中将自然守护者写成 R3/R4“稳血”手段且将 4 次 Spit 触发误归 Gust，属典型陷阱 #17/#18。 |
| **#23** | 未观察到星界的轮次是否确有特定外部保护证据？ | **部分过度简化**：R3 `team-01` 有光掌、`team-05` 有 AMZ（攻略漏提），R4 `team-02` 既无星界也无自然守护者（仅常规群疗）。 |
| **#26/#27** | 符文刃舞招架归因与 `hitType=8` 解释（2139） | 2139 中 `Tail Thrash` 为 **0/40 次招架**（不可招架）；符文刃舞的招架收益完全体现在近战平砍上（刃舞期平砍招架率 **70.0%** [159/227] vs 无刃舞 **26.3%** [44/167]，直接验证刃舞大幅提升招架但不可把全部招架 100% 归因于刃舞，因无刃舞时也有 26.3% 基础招架）。 |
| **#28** | 鲜血护盾、AMS 与其他吸收是否正确区分？ | **大体正确但有瑕疵**：鲜血护盾(仅物理)、AMS(仅魔法)、永恒脐带(全伤)区分准确；但大墓地的意志(206967)被误标为护盾实吸，且漏报 73.6% 鲜血护盾实际消耗于近战平砍(50.93M)。 |
| **#29–#32** | 灵界打击 `before/during/after` 有效率、重复统计与前打护盾/平砍 | 单窗口数值(48.6% / 68.9%)精确，但因 Tail 与 Gust 仅隔 6.5s，**95 笔灵界打击被同时计入 Tail 与 Gust 两个窗口（重复统计）**；且未剥离同期 46.75% 平砍承压与 Tail 前 5s 平砍消耗 307k–1,142k 鲜血护盾的影响，不可仅凭有效率高判定受击后灵打绝对更优。 |
| **#33** | 光环掌握是否仅见施法者 Buff，能否验证其余 4 人覆盖？ | Buff 流确仅见奶骑自身（0 条队友 Buff）；但利用现有 `damage-taken` 的 `unmitigatedAmount` 已成功间接验证全队约 15% 减伤生效（元素萨无个人减伤 Gust 承伤比 `0.71–0.78 → 0.56–0.69`）。 |
| **#34** | 牺牲祝福施法目标、Buff 目标、转伤事件是否一致？ | **完全一致**：7 次施法均准确对应受术者 Buff 与奶骑承受的 65 笔 `6940` 转伤事件（共 2.20M）。 |
| **#35** | Soulcoil 群体护盾是否有逐目标、逐笔实吸证据？ | **完整具备**：5 场 10 次施法均存在逐目标 Buff 与逐笔实吸（每人每场 ~0.78–1.34M；唯 `team-05` 血 DK 仅吃到 1/2 次）。 |
| **#36** | 团队技能是否被过度描述为必然有效？ | **存在**：保护祝福(1022)在魔法 Gust/Spit 仅时间重叠即被误写成有效保护；AMZ 在 2 队与翅膀叠加却被写成精准填补无翼轮。 |
| **#37–#40** | 0 命中敌方读条、打断/控场归因与 0 次施放技能 | 黄金巨蛇战无可打断读条（各职业打断均为 0 次，合理）；同拉卫兵 `Suppression Slam (270003)` 6 次完成 0 命中系全员走位躲避（非打断，卫兵免疫硬控），但被全部攻略遗漏；金怪控场技能（震荡波/风暴之锤/电能/陷地/雷霆/死握/血魔）仅证明施法，缺敌方 Debuff 验证实际控制时长；元素萨 0 次驱散/石壁合理说明边界未错判无效。 |

---

## 4. 各攻略黄金巨蛇（2139）章节发布建议

| 攻略文件 | 2139 发布建议 | 核心阻断原因 |
| :--- | :---: | :--- |
| `phase14/subtlety-rogue.md` | **`REVISION_REQUIRED`** | P0 第 4 波小怪错绑 R8 Gust；P1 错判闪避 30% 减伤、漏判 team-05 斗篷免疫 Spit R1、Spit→Gust 间隔错、漏写 1312104 溅射/放池/Suppression Slam/Gust 击退 |
| `phase14/arms-warrior.md` | **`REVISION_REQUIRED`** | P0 物理 BoP 误写为魔法 Gust/Spit 稳血；P1 5 场个人累计总伤口径混淆、R7 集结夸大重复玩家样本、Spit→Gust 间隔错、漏写 1312104 溅射/放池/Suppression Slam |
| `phase14/elemental-shaman.md` | **`REVISION_REQUIRED`** | P1 R1→R4 缺 Planes Traveler 天赋前提、过度依赖自然守护者被动且含串窗误归、总伤口径混淆、Spit→Gust 间隔错、漏写 1312104 溅射/放池/Suppression Slam |
| `phase14/blood-death-knight.md` | **`REVISION_REQUIRED`** | P1 奶骑直接铺神圣壁垒 11+4 次全错（实为 0/24）、AMZ 全在无翼轮事实错误、总伤口径混淆、漏写 2139 平砍 46.75% 与血盾消耗 73.6%、漏写拉 Boss 离金怪与 Suppression Slam |
| `phase14/holy-paladin.md` | **`REVISION_REQUIRED`** | P0 物理 BoP 误入魔法 Gust R1/R8 排班、第 4 波小怪错绑 R8；P1 2/5/8 轴缺减 CD 天赋前提且误写 20s(实 18s)、缺奶骑 50% 被点 Spit 应对、漏写 Suppression Slam |
| `phase14/five-player-team.md` | **`REVISION_REQUIRED`** | P0 武器战剑在人在错排 R3+R6 (93s<120s CD)、第 4 波小怪与 R8 时间线错；P1 固定 R7 集结冲突、Spit→Gust 间隔错、缺场地站位与 65s 控怪链 |

---

## 5. 审计产物清单

1. 独立验证脚本：[verify_golden_serpent.py](file:///Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/golden-serpent/verify_golden_serpent.py)
2. 独立计算统计结果与原始事件索引：[computed-stats.json](file:///Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/golden-serpent/computed-stats.json)
3. 任务 A · 事实准确性审计：[accuracy-audit.json](file:///Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/golden-serpent/accuracy-audit.json)
4. 任务 B · 机制与职业应对完整性审计：[mechanic-coverage.json](file:///Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/golden-serpent/mechanic-coverage.json)
5. 任务 C · 战术合理性与可执行性审计：[tactical-audit.json](file:///Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/golden-serpent/tactical-audit.json)
6. 任务 D · 跨攻略一致性审计：[consistency-audit.json](file:///Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/golden-serpent/consistency-audit.json)
7. 任务 E · 数据与分析能力缺口审计：[data-gap-audit.json](file:///Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/golden-serpent/data-gap-audit.json)
8. 本综合审计报告：[audit-report.md](file:///Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/golden-serpent/audit-report.md)
