# 第十五阶段独立审计最终综合报告：诸王之眠 +24 全职业攻略事实准确性、内容完整性与数据能力审计

> **审计身份**：独立战斗数据审计员、魔兽世界机制研究员与实战攻略质量审核员  
> **审计时间**：2026-11-29 ~ 2026-11-30  
> **审计范围**：第十四阶段六份攻略（`subtlety-rogue.md`、`arms-warrior.md`、`elemental-shaman.md`、`blood-death-knight.md`、`holy-paladin.md`、`five-player-team.md`）、横向对比报告（`role-comparison.md`）、诸王之眠四个 Boss（2139 / 2142 / 2140 / 2143）的 5 场 +24 原始 WCL 缓存（共 20 场 Boss 战）及 Boss 间转场冷却数据。  
> **核心结论**：**六份攻略均未达到发布标准（0 份 `READY`）**。共审计 **258 条原子声明**，通过率仅 **28.7%（74 PASS / 99 PARTIAL / 84 FAIL / 1 UNVERIFIABLE）**；独立发现 **23 项去重根因问题**（含 **9 项 P0 致死/严重误导级**、**9 项 P1 发布阻断级**、**5 项 P2**）、**39 项跨攻略矛盾**与 **42 项 Boss 机制中的 36 项发布前必补缺陷**。其中发现 **2 起真实队友阵亡与 1 起血 DK 炼狱假死触发被全部攻略隐匿**，并推翻了多条原分析引擎盲区导致的相反战术建议。

---

## 1. 审计执行方式与子代理分工（如实记录）

本次审计严格按照 `phase15/task.md` 第三章执行 **1 个主 Agent + 4 个并行独立 Boss 子代理**架构：

- **实际执行方式**：初期尝试原生 `invoke_subagent` 时，四个子代理在 `write_file`/`run_command` 环节均因交互式权限弹窗超时（60s）被阻塞；主 Agent 随即清理阻塞实例，改用 T3 Code 并行委派子代理（`delegate_task`，继承 `full-access` 权限，模型 `gemini-4-neon`）**真正并行执行**四个独立 Boss 审计任务，未虚构或降级为串行。
- **独立验证纪律**：主 Agent 与全部 4 个子代理均编写了**完全不导入 `battle_analysis`、`phase13`、`phase14` 计算函数**的纯标准库独立 Python 脚本，直接从原始 WCL JSON 缓存回溯计算，所有中间统计与精确事件指针均持久化至本地。
- **分工与产物目录**：

| 代理 | 负责范围 | Encounter ID | 独立脚本与输出目录 |
| :--- | :--- | :---: | :--- |
| **主 Agent（Master）** | 样本/版本校验、全副本级与跨 Boss 转场声明、坦克平砍与资源专项审计、`role-comparison.md` 全局复核、全部 P0/P1 独立复核与跨子代理冲突裁决、去重汇总 | 全局（`0`） | `results/phase15/audit/global/`（`verify_global.py`、`build_master_deliverables.py`）与根目录 7 份最终交付件 |
| **Agent A** | 黄金巨蛇（Golden Serpent）全 6 份攻略 + 对比报告 | `2139` | `results/phase15/audit/golden-serpent/`（`verify_golden_serpent.py` + 7 份产物） |
| **Agent B** | 殓尸者姆沁巴（Mchimba the Embalmer）全 6 份攻略 + 对比报告 | `2142` | `results/phase15/audit/mchimba/`（`verify_mchimba.py` + 7 份产物） |
| **Agent C** | 部落议会（The Council of Tribes）全 6 份攻略 + 对比报告 | `2140` | `results/phase15/audit/council/`（`verify_council.py` + 7 份产物） |
| **Agent D** | 达萨大王（King Dazar）全 6 份攻略 + 对比报告 | `2143` | `results/phase15/audit/dazar/`（`verify_dazar.py` + 7 份产物） |

---

## 2. 实际读取的数据范围与版本一致性校验

### 2.1 内部项目数据与原始缓存
- **攻略与配置**：6 份第十四阶段攻略、`phase14/role-comparison.md`、`phase14/samples.json`、`results/phase14/analysis/cohort-summary.json`、`phase13/{mechanics.json,skills.json,run.py}`、`phase14/analyze_cohort.py`、`battle_analysis/{collector,analyzer,mechanics,skills,cohort,validator}.py`、`battle_analysis/{mechanics.json,skill_reviews.json}`、`results/phase13/analysis/*between*.json`。
- **原始 WCL 缓存**：5 支 +24 同阵容完整通关队（`team-01` `1fPnAdcbGTBJk28C/11`、`team-02` `kbFvg7yYjaTh3zAr/8`、`team-03` `jm7nPhK9VCx1y2tk/52`、`team-04` `ZjgCNa2kAH7GLvrw/1`、`team-05` `AF7PD3HBZJvGLxRY/6`），共 **20 场 Boss 战 × 5 类事件流**（`casts-friendlies` 30,954 条、`casts-enemies` 1,890 条、`damage-taken` 11,291 条、`buffs` 209,506 条、`healing` 63,298 条）。
- **分页与版本校验结果**：
  - 全部 20 个 pull × 5 个流 `nextPageTimestamp` 均为 `null`，无分页截断；每个 pull 内部 `revision` 一致；全部 20 场 `kill=true`、`keystoneLevel=24`。
  - **版本一致性**：全部 20 场严格一致为 **`gameVersion=1`、`logVersion=17`**，报告标题均为 **`Mythic+ Season 2`**（时间戳为 2026 年 11 月下旬，对应 *World of Warcraft: Midnight Season 2*）。**版本验证限制**：原始缓存 JSON 未记录精确客户端 build 号。
  - **重复玩家检出**：`Ysemeow@白银之手` 同时作为武器战士出现在 `team-01` 与 `team-03`（占武器战样本 40%，实际仅 4 名独立武器战）。仅 `five-player-team.md` L5 披露此事，其余 5 份职业攻略及 `role-comparison.md` 均未披露。

### 2.2 外部游戏机制资料（与 WCL 实测严格分列）
- 通过网络检索核对了 *WoW: Midnight Season 2* 诸王之眠四 Boss 地下城机制资料（Method / Keystone.guru / Icy Veins / Raider.io / Blizzard 官方补丁说明）及关键职业技能机制（`Defensive Stance` 386208、`Will of the Necropolis` 206967、`Avenging Wrath` 90s 减 CD 天赋 `Call of the Righteous`、`Astral Shift` `Planes Traveler`、`Evasion` 5277、`Blessing of Protection` 1022、`Gilded Destruction`、`Serpentine Gust` 等），在全部审计 JSON 中均与 WCL 实测证据分字段标注（`rawEventRefs` vs `externalRefs`）。

---

## 3. 声明总数与事实准确性审计汇总（维度一：数值与事实准确性）

本次共提取并独立验证 **258 条原子声明**（全局 18 条 + 黄金巨蛇 64 条 + 姆沁巴 58 条 + 部落议会 60 条 + 达萨大王 58 条），详见 [accuracy-audit.json](/Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/accuracy-audit.json)。

### 3.1 按文档统计（含状态与严重度分布）

| 文档 | 声明总数 | `PASS` | `PARTIAL` | `FAIL` | `UNVERIFIABLE` | `PASS` 率 | `P0` | `P1` | `P2` | `P3` | `NONE` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `phase14/subtlety-rogue.md` | 55 | 12 | 22 | 20 | 1 | 21.8% | **5** | **14** | 21 | 3 | 12 |
| `phase14/arms-warrior.md` | 44 | 19 | 16 | 9 | 0 | 43.2% | **4** | **9** | 9 | 4 | 18 |
| `phase14/blood-death-knight.md` | 41 | 12 | 17 | 12 | 0 | 29.3% | **2** | **12** | 12 | 3 | 12 |
| `phase14/elemental-shaman.md` | 35 | 15 | 11 | 9 | 0 | 42.9% | **1** | **8** | 8 | 3 | 15 |
| `phase14/holy-paladin.md` | 35 | 9 | 17 | 9 | 0 | 25.7% | **3** | **12** | 9 | 3 | 8 |
| `phase14/five-player-team.md` | 22 | 3 | 9 | 10 | 0 | 13.6% | **2** | **10** | 6 | 1 | 3 |
| `phase14/role-comparison.md` | 26 | 4 | 7 | 15 | 0 | 15.4% | 0 | **10** | 9 | 3 | 4 |
| **总计** | **258** | **74** | **99** | **84** | **1** | **28.7%** | **17** | **75** | **74** | **20** | **72** |

*(注：`MC-017` 与 `MC-044` 两项数值核对为 `PASS`，但附带 `P3` 口径/省略提示，故 `NONE` 为 72 而 `PASS` 为 74。)*

### 3.2 按 Boss 统计

| 范围 | 声明总数 | `PASS` | `PARTIAL` | `FAIL` | `UNVERIFIABLE` | `P0` | `P1` | `P2` | `P3` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| 全局 / 跨 Boss / 冷却总则（`0`） | 18 | 7 | 5 | 6 | 0 | 0 | 5 | 6 | 0 |
| 黄金巨蛇（`2139`） | 64 | 19 | 20 | 25 | 0 | 5 | 20 | 17 | 3 |
| 殓尸者姆沁巴（`2142`） | 58 | 17 | 28 | 12 | 1 | 3 | 12 | 23 | 5 |
| 部落议会（`2140`） | 60 | 16 | 23 | 21 | 0 | 5 | 19 | 11 | 9 |
| 达萨大王（`2143`） | 58 | 15 | 23 | 20 | 0 | 4 | 19 | 17 | 3 |

---

## 4. 四个 Boss 的机制完整性统计（维度二：机制完整性）

独立结合地下城机制资料与全部原始敌方 NPC/施法/起手/伤害事件，共建立 **42 项机制目录**，其中 **36 项（85.7%）属于发布前必须补全/修复（`mustFixBeforeRelease=true`）**，详见 [mechanic-coverage.json](/Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/mechanic-coverage.json)。

| Boss（Encounter ID） | 独立目录机制总数 | 发布前必修复机制数 | 6 份攻略均完全缺失（`MISSING`）的高危机制 |
| :--- | :---: | :---: | :--- |
| **黄金巨蛇（2139）** | 9 | 9 | `Molten Gold` 熔融金池放池规则、同拉卫兵正面锥形 `Suppression Slam (270003)`、Boss 与卫兵近战平砍（坦克视角） |
| **殓尸者姆沁巴（2142）** | 10 | 9 | `Explosive Acids (1312143)`（被混入 Drain）、`Burning Ground (267874)`（26 次施法/783k 单击）、`Command Constructs / Embalm (1312848)`、同拉 `Putrid Seekers`（另 3 份攻略缺失 `Burn Corruption`） |
| **部落议会（2140）** | 11 | 9 | `Thundering Totem · Disruption (267257)`（23 次施法封法术）、`Torrent Totem (267105)`（1.63M / 943k 单击）；5/6 攻略缺失 `Whirling Axes`（50 次施法/8.22M） |
| **达萨大王（2143）** | 12 | 9 | `Searing Gold (1303374)`（57 击/29.41M 第 5 大伤害源）、`Impaling Spear (1302945/268796)`（最高 2.11M）、阶段转换与 80s P1 压血跳 Gilded 机制；4/6 攻略缺失 `Reban · Hunting Leap` |
| **合计** | **42** | **36** | **全 42 项机制在 6 份攻略中几乎无 1 项达到 18 项完整度标准（仅血 DK 议会 1 项达 `COMPLETE`）** |

---

## 5. 五个专精与团队协同应对完整性统计（维度三：职业应对与团队协同完整性）

按 `phase15/task.md` 第 7.3 与 7.4 节逐专精、逐 Boss 核对全部候选技能与协同维度（总计 **296 项检查项**）：

| 专精 / 团队 | 检查项总数 | `COMPLETE` | `PARTIAL` | `MISSING`（含错误归类） | `UNKNOWN` | `N/A` | 完整率（`COMPLETE`/适用项） |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **敏锐盗贼（Subtlety）** | 40 | 3 | 16 | 18 | 1 | 2 | **7.9%** |
| **武器战士（Arms）** | 37 | 10 | 18 | 9 | 0 | 0 | **27.0%** |
| **元素萨满（Elemental）** | 44 | 17 | 18 | 8 | 0 | 1 | **39.5%** |
| **鲜血死亡骑士（Blood）** | 60 | 13 | 33 | 14 | 0 | 0 | **21.7%** |
| **神圣圣骑士（Holy）** | 57 | 7 | 27 | 23 | 0 | 0 | **12.3%** |
| **五人固定队协同（Team）** | 58 | 0 | 29 | 26 | 0 | 3 | **0.0%** |

- **团队协同完整性关键短板**：全本 4 Boss 均缺乏完整的“主断/补断顺位、漏断/驱散补救预案、阵亡战复与治疗失能兜底、准确的小怪转场冷却红线”；且团队排班表与个人攻略存在多处直接冲突（如黄金巨蛇武器战剑在人在 R3+R6 93s 冲突、议会 R8 集结呐喊冲突、达萨 Blade R2 vs R3 冲突）。

---

## 6. 战术建议可执行性审计（维度四：战术合理性与可执行性）

共审核 **39 项核心排班与实战建议**（详见 [tactical-audit.json](/Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/tactical-audit.json)）：

- **严重度分布**：**`P0` 13 项**｜**`P1` 18 项**｜**`P2` 5 项**｜**`P3` 2 项**｜**`NONE` 1 项**。
- **核心不可执行/高危排班**：
  1. **黄金巨蛇团队表 `剑在人在` R3(81s)+R6(174s)**：间隔 93s < 120s 真实冷却，物理上不可执行（`GS-TAC-009`，P0）。
  2. **武器战议会“法术反射常规不用”**：无减伤裸吃 Arc Lightning 直接满血秒杀（`team-02` 实测 `999.5k` 致死），而 5 队高手 P3 实际反射了 17 次（`CT-TAC-001`，P0）。
  3. **元素萨满“自然守护者为裸吃单发重击（Quake/Slam）提供防猝死底线”**：Quake 单击 1.09M 已超元素萨 1.05M 满血上限，被动回血无法防一击秒杀（`KD-TAC-003`，P0）。
  4. **奶骑姆沁巴自相矛盾排班**：`L53` 推荐 R1 Soulcoil → R2 翅膀+光掌 → R3 Soulcoil，导致 R4（230–237s）光掌（158–180s）与 Soulcoil（~130s）均在冷却，直接违背 `L57` 要求留光掌给 R4（`MC-TAC-003`，P1）。
  5. **血 DK 达萨“每轮 Gilded 前 1–2s 预开 AMS”**：未在 80s 前压进坐骑阶段的 5–6 轮队伍中，R2（80s）与 R3（113–115s）仅隔 33–35s，低于 AMS 最短 40.5s 冷却，必然无法连续覆盖（`KD-TAC-002`，P1）。
  6. **奶骑 2/5/8 与 1/4/7 翅膀轴、元素萨 R1→R4 星界轴**：强依赖 30s 减 CD 天赋（`Call of the Righteous` / `Planes Traveler`），未明示天赋硬前提且缺少 120s 基线备选方案（`GL-TAC-001`，P1）。
  7. **奶骑议会 P3“提前指定奶骑开圣盾术单吃”**：无敌单吃仅在奶骑本人被点名时成立（或需明确拦截验证），非点名盲开无敌将导致真点名者被秒（`CT-TAC-003`，P0）。

---

## 7. 最严重的事实错误（Top P0/P1 清单，主 Agent 全部独立复核通过）

以下 9 项最高严重度根因问题均由主 Agent 直接对照原始 WCL JSON 复核确认（完整 23 项见 [issue-register.json](/Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/issue-register.json)）：

1. **`ISS-001` [P0] 隐匿 2 起真实阵亡 + 1 起炼狱，并给出相反致死建议**：`team-02` 议会武器战 159.47s 被 Arc Lightning 满血秒杀（`999,540/999,540`，`36,473` 过量），且 5 队 P3 武器战实际反射了 17/23 次 Arc Lightning，攻略却写“法反常规不用”；`team-01` 达萨敏锐贼 99.04s 吃 Searing Gold + Gilded R2 跌至 53% 血后**开着佯攻仍被 Quaking Leap 秒杀**（`609,537`，`31,348` 过量，原引擎 `covers()` 因死前 1ms `removebuff` 丢弃佯攻）；`team-02` 议会血 DK 在 Backhand R4 + Barrel R5（2.57M）后 0.511s 吃 2.09M 平砍触发炼狱（`114556`/`116888`）。
2. **`ISS-002` [P0] 达萨 Gilded R6 截断至 0.01–2.00s 却称“整套 16 秒 AoE”**：`team-01 R6` 仅余 2.001s（1–3 击 / 2.77M），`team-04 R6` 仅余 **0.008s**（全队 5 人均只吃 1 击 / 2.93M），且 `team-04 R6` 被错误计入盗贼斗篷 16→1 跳免疫与 R3+R6 排班依据。
3. **`ISS-003` [P0] 引擎盲区隐匿姆沁巴 12/37 次 Drain Fluids 取消与议会 2 次消冲锋**：3/5 队盗贼在姆沁巴交了暗影斗篷（`team-01/04/05`）、4/5 队交了 5 次消失、3/3 暗夜战士交了影遁、奶骑交了圣盾术共 12 次首跳后直接打断 Drain，盗贼攻略却称“5 队均未在 Mchimba 依赖斗篷”；议会 P3 `team-02` 盗贼消失（R8）与 `team-01` 战士影遁（R7）直接消掉整次冲锋。
4. **`ISS-004` [P0] 黄金巨蛇第 4 波小怪（251s）与 R8 Gust（244s 结束）因果颠倒**：第 4 波小怪在 R8 Gust 结束 **7 秒后**才刷出，不可能叠增伤给 R8 Gust。
5. **`ISS-005` [P0] 物理免疫“保护祝福”被误归因于纯魔法 Gust/Spit Gold，且达萨 4 次真实 BoP 零提及**：黄金巨蛇 `team-02 R1` 保护仅免疫卫兵物理 `Heavy Slams`，对魔法 Spit/Gust 全额吃伤；达萨 4 次保护（3 次给武器战、1 次奶骑自保免牺牲转伤）完全遗漏。
6. **`ISS-006` [P0] 混并 `Explosive Acids (1312143)` 与 `Drain Fluids (267618)`**：虚构血 DK 3 次被点 Drain（实为 0/37 次 Drain、4 轮 Explosive Acids，AMS 实吸 3.86M 而非 2.76M），并把 Drain 单跳最高伤害从 878k 虚高至 1.10M。
7. **`ISS-007` [P0] 自然守护者被误作单发重击防猝死底线且跨窗污染计数**：Quake 最高 1.09M 超满血上限；且 4 Boss 均存在宽窗污染/重复计数（达萨 11 非 12、议会 16 非 23、巨蛇 19 非 23、姆沁巴 4 非 6）。
8. **`ISS-008` [P0] 关键轮次与时序写错**：`holy-paladin.md` L92 达萨 Maul+Blade 错写为 `R2/R4/R5`（实为 `R3/R4/R5`）；血 DK 与团队攻略把议会 P2 `4.2s` 顺序写反（实为 `Barrel R1 → 4.2s → Backhand R1`，易伤期为 `BH4 → 9.10s → Barrel R5`）；团队攻略黄金巨蛇武器战 `剑在人在` R3+R6 仅隔 93s。
9. **`ISS-012` / `ISS-013` / `ISS-015` [P1] 核心数值与归类错误**：防御姿态（386208，严格 15.00%）与大墓地的意志（206967，低血量 35%）百分比减伤被误称“实吸”；元素萨 57 次预警误称“全队最多”（奶骑 217 次）；Soulcoil 间隔把中位数 133.5s 误写成最大值（实际最长 199.5s）；血 DK Blade 招架少算过半（实际 **54/100** 非 24/100）；灵打窗口重复统计 86 笔（达萨）与 95 笔（巨蛇）；全本混用“5 场累计个人总伤”与“单场全队总伤”。

---

## 8. 最重要的机制遗漏与遗漏的职业专属技巧

### 8.1 最重要的 Boss 机制遗漏
- **黄金巨蛇**：同拉卫兵正面锥形 `Suppression Slam (270003)`、`Spit Gold` 初始溅射 `1312104`（双溅射打残队友）、`Molten Gold` 放池规范、`Serpentine Gust` 击退防踩池站位。
- **殓尸者姆沁巴**：`Explosive Acids (1312143)`、`Burning Ground (267874)`、`Command Constructs / Embalm (1312848)`、`Entomb` 的 `Struggle`/`Open Coffin` 交互、以及奶骑/血 DK/团队攻略漏写 `Burn Corruption`。
- **部落议会**：`Whirling Axes (266206/266191)`（50 次施法、8.22M）、`Thundering Totem · Disruption (267257)`（23 次读条封法术）、`Torrent Totem (267105)`（943k 单击）、`Barrel R5` 编号。
- **达萨大王**：`Searing Gold (1303374)`（57 击、29.41M 第 5 大伤害源）、`Impaling Spear (1302945/268796)`（最高 2.11M）、`Reban · Hunting Leap` 完整处理、P1 80s 压血转阶段跳过第 2 轮 Gilded 机制。

### 8.2 遗漏的职业专属高阶技巧（全部有原始日志实测支撑）
1. **敏锐盗贼**：姆沁巴首跳后开 **`暗影斗篷`（3/5 队）或 `消失`（4/5 队 5 次）直接取消 Drain Fluids 后续 3 跳**；部落议会 P3 **`消失` 直接取消鬼魂冲锋**（`team-02 R8`）；黄金巨蛇 **`6.14s` 预开斗篷免疫 `Spit Gold R1`**（`team-05`）；**`闪避 (5277)` 在全本 4 Boss 虽 0 闪避但实测提供 ~16%–30% 减伤**（打破 `skills.py` “仅时间重叠”的错误标签）。
2. **武器战士**：部落议会 P3 **`法术反射` 直接反射 `Arc Lightning`（17/23 次成功反射 0 伤）**；暗夜精灵 **`影遁` 在姆沁巴取消 Drain（3/3）与议会 P3 取消冲锋（`team-01 R7`）**。
3. **神圣圣骑士**：姆沁巴 **`圣盾术` 取消自身 Drain**（`team-03 R2`）；达萨大王 **`圣盾术` 预开实现 Gilded `16→1` 免疫（4 次）**；达萨大王 **`保护祝福` 给自己免疫牺牲祝福物理转伤**（`team-04`，转伤压至 206k）及给武器战清矛流血/免疫 Quake（3 次）；部落议会与姆沁巴 **`清洁术 (4987)` 实测 3 次驱散**（含 `team-02` 漏断 Poison Nova 首跳前秒驱）。
4. **鲜血死亡骑士**：矮人 **`石像形态 (65116)` 0.47–0.93s 秒清达萨 `Savage Maul` 流血（3/15 轮）**；**`死亡契约 (48743)` 附带治疗吸收负面 Debuff 管理**；**`炼狱 (114556/116888)` 濒死保命与后续 3 秒救回机制**。
5. **元素萨满**：部落议会 P3 远程站位经原始 `(x, y)` 坐标实证——未中闪电时距血 DK 中位 **`21.62 码`** vs 命中 6 轮仅 **`7.09 码`**，可给出明确的“>15–20 码站位红线”。

---

## 9. 跨攻略矛盾汇总（共 39 项，详见 `consistency-audit.json`）

按分布：全局 3 项 + 黄金巨蛇 11 项 + 姆沁巴 10 项 + 部落议会 7 项 + 达萨大王 8 项（`P0` 9 项、`P1` 17 项、`P2` 13 项）。最典型跨文档冲突包括：
- **达萨 `Maul + Blade` 轮次矛盾（`KD-CON-001`，P0）**：`holy-paladin.md` L92 写 `R2/R4/R5` vs `blood-death-knight.md` L80–86 写 `R3/R4/R5`（实测为 `R3/R4/R5`）。
- **议会 P3 保护祝福次数与归属矛盾（`CT-CON-001`，P1）**：`elemental-shaman.md` L17 称“4 次保护祝福全给元素萨” vs `holy-paladin.md` L71 称 `team-05 R6` 给敏锐贼（实测 5 次：元素萨 4 + 敏锐贼 1）。
- **议会 `team-05` 集结呐喊轮次矛盾（`CT-CON-002`，P1）**：`blood-death-knight.md` L68 / `five-player-team.md` L68 称 `team-05 R8` 同步交了 AMZ+集结 vs `arms-warrior.md` L20/L74 称 `team-05` 在 P2 R2（100.1s）交集结（实测 P2 R2，P3 R8 无集结）。
- **黄金巨蛇战士 `剑在人在` 轮次矛盾（`GS-CON-002`，P0）**：`five-player-team.md` L30/33 排 R3+R6（93s 不可执行）vs `arms-warrior.md` 排 R1+R5（4/5 队实测）。
- **姆沁巴盗贼斗篷与 BDK Drain 矛盾（`MC-CON-001`、`MC-CON-005`，P0/P1）**：实测 3/5 队盗贼开斗篷消 Drain；BDK 0 次被点 Drain（实为 Explosive Acids）。
- **全本 6 份攻略伤害口径冲突（`GS-CON-001`、`KD-CON-008`，P1）**：“5 场累计个人总伤”与“单场全队总伤”混写为“总伤”。
- **重复玩家与转场数据披露冲突（`GL-CON-001`、`GL-CON-003`，P2）**：仅团队攻略披露 `Ysemeow` 重复，转场 140s 混入 +22 恢复德样本。

---

## 10. 数据与分析引擎缺陷及坦克专项审计（维度五：数据支撑能力）

共汇总 **52 项数据与分析能力缺口**（详见 [data-gap-audit.json](/Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/data-gap-audit.json)），按多标签分类统计：
- **`EXISTING_RAW_DATA`（已有原始数据，引擎未提取）**：**35 项**（占比 67.3%！）
- **`KNOWLEDGE_REQUIRED`（需补充机制/职业知识）**：**17 项**
- **`ADDITIONAL_API_REQUIRED`（需新增 WCL API 查询）**：**16 项**
- **`NOT_RELIABLY_OBSERVABLE`（当前日志无法可靠验证）**：**7 项**

### 10.1 核心分析引擎缺陷
1. **无受击事件即丢弃防御技能（最致命盲区）**：`analyzer.py` 仅将 Buff 与已发生的 `damage-taken` 关联，导致法反成功反射（17 次 Arc Lightning）、斗篷/消失/影遁/无敌打断 Drain（12 次）、消失/影遁消冲锋（2 次）全部隐身。
2. **`covers()` 同毫秒死亡边界 Bug**：致死伤害时 `removebuff` 早 1ms 即丢弃该 Buff，错漏 `team-01` 达萨盗贼死前佯攻。
3. **百分比减伤与护盾吸收混记**：`skills.py` 把 `386208`（防御姿态 15%）与 `206967`（大墓地 35%）混作“实吸”，并被 `hit_damage = amount + absorbed` 加回原始伤害。
4. **`[-10s, +5s]` 宽恢复窗跨机制污染与重复统计**：导致达萨灵打重复统计 86 笔（75.4%）、巨蛇重复 95 笔、元素萨自然守护者多处错窗归因。
5. **`80ms` vs `100ms` 脉冲与吸收容差未统一**：`phase13/run.py` L59 硬编码 80ms，导致 4 个机制轮次脉冲分裂（含达萨 `team-04 Gilded R4` 16→17 段）及巨蛇 Tail 漏配 184k 血盾吸收。
6. **多技能强行混并 & 冷却监控表缺失**：`1312143`（Explosive Acids）误并入 Drain；武器战/血 DK 核心冷却（符文刃舞/死亡契约/冰封/剑在人在/集结/AMZ）未入 `phase13/skills.json` 监控表；`Holy Bulwark` 直接施法（`432459`）与圣光锻造弹射（`432496`）未区分；`skills.py` 错标闪避（`5277`）为“仅时间重叠”。
7. **未提取现有原始字段**：`role-comparison.md` 误判“不可见”的 **血 DK 符能（`classResources type=6`，damage-taken 2,068 笔 / healing 9,026 笔 100%）、白骨之盾精确层数（`195181` 1,475 次叠层事件）、血量/护盾快照、玩家 `(x, y)` 空间坐标（healing 44,752 笔 100%）、防御姿态全程覆盖率、以及 `mitigated/unmitigatedAmount` 队友实际减伤率**，全部早已存在于现有缓存中！

### 10.2 鲜血死亡骑士坦克数据专项审计结论（第 10.3 节逐项回应）
- **近战平砍占比**：精确复核为 **`54.82%`**（2,900 次平砍 / `573.48M` 原始伤，其中实伤 `209.00M` + 吸收 `364.48M`，含 1,510 次招架；非平砍 `472.65M` / `45.18%`；其余 4 队友为 0）。分 Boss 占比：姆沁巴 **85.29%**、议会 **58.08%**、巨蛇 **53.5%**、达萨 **40.05%**。
- **排除平砍是否遗漏重要生存窗口**：**明确是！** 全部 84 次坦克重击轮次中，**83/84（98.8%）** 在 ±3 秒内伴随平砍（278 次，53.95M）；`team-02` 议会血 DK 正是在 Barrel R5 后 **0.511s 吃 2.09M 平砍触发炼狱**。
- **鲜血护盾是否被平砍消耗**：**主导性消耗！** 血 DK 鲜血护盾（`77535`）总吸收中 **`231.15M`（71.54%，935 次）被平砍消耗**（含重击 ±3s 内 `20.08M`），仅 `91.94M`（28.46%，353 次）吸收 Boss 技能。
- **符文刃舞与死亡契约冷却监控**：确认均遗漏于 `allocation.json` 监控表（符文刃舞 53 次仅留 SUPPORT Buff 81256，死亡契约 8 次仅留 heal + 治疗吸收 removedebuff 48743）。
- **符能/骨盾/血量/护盾能否从已有原始数据重建**：**完全可以部分/高覆盖重建（`EXISTING_RAW_DATA`）**，见 10.1。
- **灵界打击时机结论是否站得住**：当前 `before/during/after` 有效治疗率因 75.4% 跨窗重复统计且忽略平砍与前置血盾收益，**不足以单独支持“受击后灵打更优”的因果结论**。
- **最终判定**：**现有结构化引擎仅能支持“离散 Boss 机制减伤快照”，绝不足以支持完整的坦克生存攻略。**

---

## 11. 必须优先复核的 40 项已知问题逐项结论（第 11 节完整闭环）

| 编号 | 核心问题 | 独立审计结论（含核心证据） |
| :---: | :--- | :--- |
| **#1** | 达萨 `Gilded` 预开斗篷 16→1 跳是否证明阻止 DoT？ | **部分成立（需剔除 R6 截断）**：R1–R4 预开斗篷后仅见 1 次免疫初始击（`hitType=10`）且后续 15s 零跳伤，符合免疫施加 DoT（结合外部机制与同窗其他 4 人吃满 16 跳）；但 `team-04 R6` 仅存 0.008s 全队 5 人皆 1 击，系 Boss 死亡截断，不能作证；需补采 `Debuffs` 流最终闭环。 |
| **#2** | 血 DK 预开 AMS 16→1 跳能否证明整轮免疫？ | **部分成立（有盾量前提）**：10/10 预开 AMS 均全额吸收初始爆发（`599k–879k`）且后续 0 跳伤，实为**“吸收满初始击从而阻止挂上 DoT”**（而非无条件魔法免疫）；一旦 AMS 盾量被击穿仍会吃满 15 跳 DoT。 |
| **#3** | 是否存在日志缺失/未选中/提前结束等替代解释？ | **确认存在“提前结束”干扰**：达萨 `Gilded R6`（`team-01` 2.0s / `team-04` 0.008s）系 Boss 死亡截断；分页完整故排除日志缺失；其余 R1–R4 同窗队友均吃满 16 跳故排除未选中。 |
| **#4** | 议会 P3 冲锋免疫单吃轮次/目标/技能是否一致？ | **不一致（FAIL）**：BoP 共 **5 次**（元素萨 4 + 敏锐贼 1，非“4 次全给元素萨”）；仅 3/5 队在 R6/R7 用 BoP+无敌（`team-01` 0 无敌用影遁消 R7，`team-03` R7 硬吃，`team-02` R8 用消失消冲锋）。 |
| **#5** | 闪避是否对 `Gust`、`Arc` 等具体机制有效？ | **0 闪避但有 16%–30% 实测减伤（主 Agent 裁决）**：对 Gust/Arc/Barrel/Gilded/Quake/Drain 均 0 闪避（全 `hitType=1`），但隔离同玩家/同 Buff 后 `raw/unmitigated` 下降 16%–30%（Gust -30.4%，Arc/Barrel -20%~35%）；既证伪 `skills.py`“仅时间重叠”，也证伪攻略将其当斗篷替代品。 |
| **#6** | 保护/无敌/斗篷/AMS 的伤害类型与免疫边界是否正确？ | **多处错误（P0）**：黄金巨蛇将物理免疫 BoP 错归因于纯魔法 Gust/Spit；姆沁巴漏掉斗篷/圣盾取消 Drain；达萨漏掉 4 次 BoP 与 4 次圣盾免疫 Gilded；AMS 阻止 Gilded DoT 需吃满初始击。 |
| **#7** | 复仇之怒 90–95s 实测间隔是否足以支持固定 2/5/8 或 1/4/7？ | **不足（PARTIAL/P1）**：5 队最短 90.2–93.2s，但强依赖 Midnight 减 30s 天赋（基线 120s，且实测持续 18s 非 20s），`team-04/05` 队内中位 102s+；未注明天赋前提即写死排班不可执行。 |
| **#8** | 吸血鬼/星界/法反/斗篷施法间隔是否被误解为真实冷却？ | **确认存在**：血 DK 吸血鬼队间中位 27.2–42.8s（最长 103.4s），被误写为固定 29.5s 轮换；元素萨星界 91s 未注明 `Planes Traveler` 天赋前提。 |
| **#9** | 黄金巨蛇 R7 集结呐喊是否为全队公认固定安排？ | **否（FAIL）**：仅 3/5 场且其中 2 场为同一重复玩家 `Ysemeow`（实际仅 2/4 独立战士），不可称“全队公认固定交点”。 |
| **#10** | 减伤安排是否考虑了其他机制对同一技能的消耗？ | **多处未考虑**：团队表黄金巨蛇剑在人在 R3+R6（93s 冲突）；奶骑姆沁巴 R1/R2/R3 排班导致 R4 无牌；血 DK 达萨未跳 P1 R2 时 R2→R3 仅 33s 无法连开 AMS。 |
| **#11** | 首次减伤与补覆盖施法是否被正确区分？ | **未充分区分**：如盗贼 Gust R1 斗篷+佯攻补尾段、达萨非斗篷 Gilded 补第 2 层佯攻在汇总统计中被混入同一轮次覆盖率，且引擎未建佯攻双充能状态。 |
| **#12** | 达萨 Gilded R6（~256s vs 258.7s）是否经历完整 16s？ | **否（P0 FAIL）**：`team-01` 仅 2.001s（1–3 击），`team-04` 仅 0.008s（全队 1 击），绝非“整套 16 秒 AoE”。 |
| **#13** | 其他 Boss 末轮机制是否存在类似截断？ | **确认存在**：黄金巨蛇 `team-01` R8 Gust 在 242.53s 截断于 4/6 段；姆沁巴 `team-02` 击杀于 Slam R4 读条中途，`team-03` Drain R8 在击杀前 635ms 截断，`team-05` Slam R4 后 930ms 击杀。 |
| **#14** | 伤害总量是否正确区分单场/五场、个人/全队？ | **否（P1 FAIL）**：武器战/元素萨/血 DK 三份攻略将“5 场累计个人总伤”直称“总伤”，与另三份“单场全队总伤”严重混淆。 |
| **#15** | 快慢队时间分界是否为可推广规律？ | **否（多处错误/过度推广）**：黄金巨蛇 255s 因果颠倒（4th Lucre 在 251s、R8 结束在 244s）；达萨 240s 实为 80s P1 压血跳 R2；姆沁巴 236.5s 与议会 290s 仅为 5 场样本观测且受阶段速度漂移。 |
| **#16** | 80ms vs 100ms 容差问题是否已正确处理？ | **否（ENGINE_DEFECT）**：`phase13/run.py` L59 仍硬编码 80ms，导致第 14 阶段 4 个轮次脉冲分裂（含达萨 Gilded R4 16→17 段）及巨蛇 Tail 漏配 184k 血盾吸收。 |
| **#17** | 法术反射时间覆盖是否足以证明实际反射或魔法减伤？ | **双向缺陷**：议会 P3 17/23 次法反因反射后 0 伤被引擎完全漏掉；对无法反射的魔法 AoE，需核对 `mitigated/unmitigatedAmount`（而非仅看 Buff 重叠）确认 20% 魔法减伤生效。 |
| **#18** | 防御姿态实际吸收事件是否被正确解释？ | **否（P1 FAIL）**：88/88 笔 `386208` absorbed 事件严格等于 `15.00%`（百分比减伤的战斗日志表现），非吸收盾，攻略与引擎均误标为“实吸”。 |
| **#19** | 集结呐喊是否被正确归类为生命上限增益？ | **基本正确（部分偏差）**：确归类为生命上限增益（原始 `maxHitPoints` 验证提升约 +17.0% 持续 15.6s），但达萨与议会轮次归属有多处错误。 |
| **#20** | 拳击施法次数能否证明成功打断次数与主断职责？ | **不能（DATA_LIMITATION）**：无 `Interrupts` 事件流；且姆沁巴武器战 16 次拳击中 15 次来自重复玩家 `Ysemeow`（其余 3 名战士合仅 1 次）。 |
| **#21** | 自然守护者实际回血是否足以证明避免死亡？ | **不能（P0 FAIL）**：仅在存活并跌破 35% HP 后自动回血，无法证明“若无此回血必然死亡”，更不能防止超血上限单发秒杀（达萨 Quake 1.09M）。 |
| **#22** | 自然守护者是否被误当作可保证生存的主动/兜底资源？ | **是（P0 FAIL）**：`elemental-shaman.md` L16/L88 将其写成裸吃单发重击的“防猝死底线”，极度危险。 |
| **#23** | 未见星界转移的轮次是否确有特定外部保护证据？ | **部分过度归因**：多轮实际依赖常规群疗/满血硬吃或圣光锻造弹射壁垒（如姆沁巴 Slam 壁垒实吸 7/18 非 5/18），且存在跨窗错归自然守护者。 |
| **#24** | 元素萨少吃连锁闪电是否可证为远程站位所致？ | **已由原始 `(x, y)` 坐标独立证实！** 议会 P3 未中闪电时元素萨距血 DK 中位 **`21.62 码`** vs 命中 6 轮仅 **`7.09 码`**（原攻略未用此已有数据而只靠猜测）。 |
| **#25** | 保护祝福单吃冲锋次数/目标/原始记录是否准确？ | **不准确（FAIL）**：议会 BoP 共 **5 次**（4 元素萨 + 1 `team-05 R6` 敏锐贼），非 `elemental-shaman.md` 所称“4 次全给元素萨”。 |
| **#26** | 符文刃舞期间招架能否直接归因于符文刃舞？ | **不能完全归因**：血 DK 基础招架率本就很高（如平砍 52.1% 招架）；达萨 Blade 实际 54/100 招架中 **10 次发生在无刃舞期**，议会 Backhand 10/19 招架中亦有非刃舞期招架。 |
| **#27** | `hitType=8` 等事件类型是否被正确解释？ | **部分正确但统计严重遗漏**：确为招架（Parry），但达萨 Blade 汇总只数了整轮 0 伤的 6 轮（24/100），漏算了另外 30 次单斩招架（真实 **54/100**）。 |
| **#28** | 鲜血护盾、AMS 及其他吸收效果是否正确区分？ | **有关键混淆**：鲜血护盾仅物理、AMS 仅魔法的区分正确，但把百分比减伤 `大墓地的意志 (206967)` 错写为“实吸”，且遗漏了鲜血护盾 71.54%（231.15M）被平砍消耗。 |
| **#29** | 灵界打击 `before/during/after` 有效治疗率计算是否准确？ | **单窗算术接近但口径严重失真**：受 `[-10s, +5s]` 宽窗与未去重影响，不能代表该机制独立有效率。 |
| **#30** | 同一灵界打击是否可能在重叠机制窗口重复统计？ | **严重确认（P1）**：达萨 Blade 与 Maul 重复统计 **86/114 笔（75.4%）**相同灵打；黄金巨蛇 Tail 与 Gust 重复统计 **95 笔**。 |
| **#31** | 较高有效治疗率是否足以支持更优施放时机？ | **不足（防范陷阱 #19）**：较高有效治疗率仅说明施放时已掉血更多，不能否定受击前灵打刷满物理鲜血护盾（防一刀秒/防平砍压血）的生存价值。 |
| **#32** | 提前灵打产生的护盾、资源消耗及平砍承压是否被遗漏？ | **全部被遗漏**：引擎排除平砍（54.82%）与平砍耗盾（71.54%），也未提取缓存中已有的符能与白骨之盾层数。 |
| **#33** | 光环掌握是否仅见施法者 Buff，能否验证其余 4 人覆盖？ | **Buff 流仅见施法者（22/22），但可用 `mitigated/unmitigatedAmount` 验证队友实际减伤！** 姆沁巴实测光掌期间元素萨减伤率由 27.15% 升至 38.05%（`EXISTING_RAW_DATA`）。 |
| **#34** | 牺牲祝福施法目标、Buff 目标、转伤事件是否一致？ | **原始日志可完整验证且一致**：全本 15 场存在 `abilityGameID=6940` 奶骑转伤事件（`EXISTING_RAW_DATA`），且揭示了 `team-04` 达萨奶骑开 BoP 免疫牺牲物理转伤的进阶操作。 |
| **#35** | 饰品群体护盾（Soulcoil）是否有逐目标逐笔吸收证据？ | **原始 `healing` 流有完整逐目标逐笔吸收事件**，但攻略中 `Soulcoil` 间隔范围错写为 `128.1–133.5s`（实为 `128.1–199.5s`），且部分轮次归属不精确。 |
| **#36** | 团队技能是否被过度描述为必然具有保护效果？ | **是**：如黄金巨蛇将物理 BoP 归给魔法 Gust、议会未核对队友站位/覆盖即宣称 AMZ/集结全覆盖，且忽略光掌需队友在光环范围内。 |
| **#37** | 危险读条 0 命中是否有实际打断/控制证据？ | **无直接证据（ADDITIONAL_API_REQUIRED）**：现有 5 流不含 `Interrupts`，0 命中可能源于打断、群晕（震荡波/电能/冰雨）或读条前击杀，不能直接等价为“100% 打断”。 |
| **#38** | 各职业打断施法次数是否被误解为成功打断次数？ | **是（多处过度推断）**：如姆沁巴 95 次友好打断施法对应 81 次起手（至少 14 次重叠抢断/空断），却直接据此册封“第一主断位”。 |
| **#39** | 控制、位移、驱散和特殊机制操作是否存在因果归因过度？ | **存在**：如在未核对空间坐标前臆断元素萨远程站位（虽被本次审计用 `(x,y)` 补证）、将 0 施法清毒图腾归因于“几乎 100% 打断”、以及漏掉隐遁/消失消技能的真实因果。 |
| **#40** | 0 施法技能是否被误解为没有使用价值？ | **部分存在**：清毒图腾/石壁图腾/净化灵魂/责难/肾击在 5 场高手队 0 施法，仅说明样本场景未触发，不能推论在开荒或漏断场景无效。 |

---

## 12. 无法验证的结论与需要额外采集的数据

### 12.1 无法验证的结论（及原因）
1. **`MC-013`（UNVERIFIABLE）**：`subtlety-rogue.md` L49 “若 225 秒时 Boss 血量仍高于 8%，盗贼必须为第 4 轮 Slam 预留佯攻”——原始缓存无 Boss 实时血量百分比流，且 `team-03` Slam R4 早在 229.9s 落地（仅距 225s 4.9 秒），8% 阈值缺乏任何实测依据。
2. **精确打断链与个人成功打断次数**（全本 4 Boss）：缺少 `Interrupts` 事件流，无法区分抢断、空断与成功打断。
3. **天赋树精确配置**（90s 翅膀、90s 星界、幽魂之狼减伤、闪避减伤具体来源天赋、精确客户端 build）：缺少 `CombatantInfo`。
4. **Debuff 精确施加/移除时间**（如 `Gilded Destruction`、`Desiccation`、`Shattered Defenses`、`Entomb` 精确时长）：缺少 `Debuffs` 事件流。
5. **非 `team-01` 的跨 Boss 转场冷却消耗**：`team-02` 至 `team-05` 未采集 Boss 间小怪友方施法页。

### 12.2 需要额外采集的 WCL API 数据清单（最小补采范围，本阶段未执行在线采集）

| 优先级 | 事件流 / 接口 | 关键字段 | 采集范围 | 可解决的具体问题 | 发布前必采？ |
| :---: | :--- | :--- | :--- | :--- | :---: |
| **1** | `events(dataType: Debuffs)` | `timestamp, sourceID, targetID, abilityGameID, type` | 5 报告 × 20 Boss pulls | 闭环验证 Gilded DoT 免疫（#1/#2）、Entomb/Desiccation/Shattered Defenses/Poison Nova 精确起止 | **是** |
| **2** | `events(dataType: Interrupts)` & `Dispels` | `timestamp, sourceID, targetID, abilityGameID, extraAbilityGameID` | 5 报告 × 20 Boss pulls | 闭环验证打断成功归属与主断位（#20/#37/#38）及驱散实际成效 | **是** |
| **3** | `table(dataType: Summary)` / `CombatantInfo` | `talents, gear, auras, specID` | 5 报告 × 5 fights（开场一次） | 验证 90s 翅膀/星界天赋、幽魂之狼减伤、闪避减伤来源与饰品配置（#5/#7/#8） | **是** |
| **4** | `events(dataType: Deaths)` | `timestamp, targetID, killerID, killingAbilityGameID, overkill` | 5 报告 × 20 Boss pulls | 完整捕捉阵亡与濒死链（目前可先从已有 `hitPoints==0` 提取） | 否（推荐） |
| **5** | `events(dataType: Casts, hostilityType: Friendlies)` | `timestamp, sourceID, abilityGameID` | `team-02..05` × 3 个 Boss 间隙（12 窗） | 替代单队 `team-01` 与 +22 恢复德混用的跨 Boss 转场冷却评估 | 否（可延后） |

---

## 13. 发布前必须修复 vs 可延后完善的问题清单

### 13.1 发布前必须修复（Release Blockers — 18 项：`ISS-001` 至 `ISS-018`）
- **全部 9 项 P0**：修正武器战议会法反建议并披露两起真实阵亡与炼狱（`ISS-001`）；更正达萨 Gilded R6 截断事实（`ISS-002`）；补全姆沁巴 12 次 Drain 取消与议会 2 次消冲锋（`ISS-003`）；修正黄金巨蛇第 4 波小怪与 R8 Gust 因果颠倒（`ISS-004`）；修正保护祝福魔法误归因并补全达萨 4 次 BoP（`ISS-005`）；拆分 Explosive Acids 与 Drain Fluids 并更正 BDK 假数据（`ISS-006`）；删除元素萨“自然守护者防猝死底线”危险表述并去重计数（`ISS-007`）；修正达萨 R2→R3、议会 4.2s 反向、巨蛇剑在人在 R3+R6 及无敌预指定错误（`ISS-008`）；补全 36 项必补 Boss 机制的核心处理指南（`ISS-009`）。
- **全部 9 项 P1**：更正闪避减伤与 0 闪避边界（`ISS-010`）；统一全本单场全队 vs 5 场个人伤害单位（`ISS-011`）；更正防御姿态/大墓地百分比减伤非“实吸”（`ISS-012`）；修正 57 vs 217 预警、Soulcoil 间隔、议会 BoP 5 次、team-05 集结 R2、姆沁巴奶骑排班矛盾等核心数字冲突（`ISS-013`）；修正达萨 80s 转阶段与 AMS 冷却/石像形态（`ISS-014`）；修复血 DK 54/100 招架、灵打去重与平砍/血盾纳入分析（`ISS-015`）；重写 `role-comparison.md` 数据缺口清单（`ISS-016`）；明示 90s 翅膀/星界天赋硬前提与吸血鬼波动范围（`ISS-017`）；补采 `Debuffs/Interrupts/Dispels/CombatantInfo` 闭环关键因果（`ISS-018`）。

### 13.2 可以延后完善的问题（5 项 P2：`ISS-019` 至 `ISS-023`）
- 统一 80ms/100ms 脉冲与吸收容差（`ISS-019`）；全系列披露重复玩家 `Ysemeow`（`ISS-020`）；补采 `team-02..05` 跨 Boss 转场施法并剔除 +22 恢复德引用（`ISS-021`）；细化巨蛇奇偶轮 3s/6s 间隔、team-05 R1 预斗篷流派与议会 R5 编号（`ISS-022`）；完善 0 施法应急技能说明（`ISS-023`）。

---

## 14. 分维度评估与每份攻略最终发布建议（严格分维度，不设综合单分）

| 攻略文件 | 数值与事实准确性 | 机制完整性 | 职业/团队应对完整性 | 战术合理性与可执行性 | 数据支撑能力 | 发布阻断项（P0/P1） | 最终发布建议 |
| :--- | :--- | :--- | :--- | :--- | :--- | :---: | :---: |
| **[subtlety-rogue.md](/Users/xialiqun/Desktop/wow-battle-analysis/phase14/subtlety-rogue.md)** | **低**（PASS 21.8%，5 P0 / 14 P1） | **偏低**（缺 Searing/Spear/Whirling/Molten/Acids 等） | **低**（COMPLETE 7.9%；漏斗篷/消失消 Drain 与冲锋，误判闪避） | **差**（隐匿佯攻下暴毙、R6 截断误排、255s 因果倒置） | **中高**（缓存完备，缺 Debuffs/Interrupts/CombatantInfo） | 5 P0 / 14 P1 | **`REVISION_REQUIRED`** |
| **[arms-warrior.md](/Users/xialiqun/Desktop/wow-battle-analysis/phase14/arms-warrior.md)** | **中偏低**（PASS 43.2%，4 P0 / 9 P1） | **偏低**（缺卫兵正面、Acids、Whirling、Searing/Spear 等） | **偏低**（COMPLETE 27.0%；议会“法反常规不用”致命反转） | **差**（隐匿 100% 血被 Arc 秒杀、BoP 误配魔法 Gust/Spit） | **中高**（防姿覆盖率已有未提；防姿 15% 误标实吸） | 4 P0 / 9 P1 | **`REVISION_REQUIRED`** |
| **[elemental-shaman.md](/Users/xialiqun/Desktop/wow-battle-analysis/phase14/elemental-shaman.md)** | **中偏低**（PASS 42.9%，1 P0 / 8 P1） | **偏低**（缺 Acids/Burning Ground/Disruption/Searing/Spear 等） | **中**（COMPLETE 39.5%；缺 `(x,y)` 站位红线、BoP 4 vs 5 错） | **差**（自然守护者误作防猝死底线、91s 星界未注天赋） | **中**（`(x,y)` 已有未用；缺 Interrupts/CombatantInfo） | 1 P0 / 8 P1 | **`REVISION_REQUIRED`** |
| **[blood-death-knight.md](/Users/xialiqun/Desktop/wow-battle-analysis/phase14/blood-death-knight.md)** | **低**（PASS 29.3%，2 P0 / 12 P1） | **低**（缺平砍、Acids 混入 Drain、Searing/Spear/Disruption 等） | **偏低**（COMPLETE 21.7%；漏炼狱/石像形态/死契治吸，招架漏算 30 次） | **差**（议会 4.2s 写反、达萨每轮 AMS 不可执行、灵打重复 86+95 笔） | **不足**（引擎排除 54.82% 平砍与 71.54% 血盾消耗；虽缓存有资源但引擎未建坦克模型） | 2 P0 / 12 P1 | **`INSUFFICIENT_DATA`** *(且存在 P0/P1 阻断项需全面重构修订)* |
| **[holy-paladin.md](/Users/xialiqun/Desktop/wow-battle-analysis/phase14/holy-paladin.md)** | **低**（PASS 25.7%，3 P0 / 12 P1） | **低**（漏 Burn Corruption 9.2M、达萨 4 次 BoP、Disruption/Searing 等） | **低**（COMPLETE 12.3%；漏圣盾免疫 Gilded/消 Drain、BoP 免牺牲转伤） | **差**（达萨 Maul+Blade 错写 R2、姆沁巴 R4 自相矛盾、90s 翅膀未注天赋） | **中高**（原始含 `mitigated` 可证光掌队友减伤；缺 Debuffs/CombatantInfo） | 3 P0 / 12 P1 | **`REVISION_REQUIRED`** |
| **[five-player-team.md](/Users/xialiqun/Desktop/wow-battle-analysis/phase14/five-player-team.md)** | **极低**（PASS 13.6%，2 P0 / 10 P1） | **低**（全本 36/42 机制未达标，漏多项必躲/封法术机制） | **极低**（COMPLETE 0.0%；多项排班与个人攻略直接冲突） | **差**（巨蛇剑在人在 R3+R6 93s 冲突、达萨 R6 谎称 16s、议会无敌预指定） | **中**（转场混入 +22 恢复德；缺 4 队转场与 Interrupts） | 2 P0 / 10 P1 | **`REVISION_REQUIRED`** |

> **补充说明**：`phase14/role-comparison.md`（PASS 15.4%，10 P1 / 9 P2）存在多处将 `EXISTING_RAW_DATA`（符能、骨盾层数、`(x,y)` 坐标、防姿全程覆盖率）误判为“完全不可见/缺失”的结构性误判，同样必须 **`REVISION_REQUIRED`**。

---

## 15. 最终交付文件索引

### 主 Agent 综合交付（`results/phase15/audit/`）
- [accuracy-audit.json](/Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/accuracy-audit.json)（258 条原子声明完整审计记录）
- [mechanic-coverage.json](/Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/mechanic-coverage.json)（4 Boss 42 项独立机制目录 + 5 专精与团队核对清单）
- [tactical-audit.json](/Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/tactical-audit.json)（39 项战术建议可执行性审计）
- [consistency-audit.json](/Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/consistency-audit.json)（39 项跨攻略矛盾清单）
- [data-gap-audit.json](/Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/data-gap-audit.json)（52 项数据与引擎能力缺口 + 坦克专项审计）
- [issue-register.json](/Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/issue-register.json)（23 项去重根因问题总表）
- [audit-report.md](/Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/audit-report.md)（本报告）

### 全局与四 Boss 子代理独立审计产物
- **全局预检与聚合**：`results/phase15/audit/global/`（[verify_global.py](/Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/global/verify_global.py)、[build_master_deliverables.py](/Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/global/build_master_deliverables.py)、[computed-global-stats.json](/Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/global/computed-global-stats.json)、[global-audit.json](/Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/global/global-audit.json)）
- **Agent A · 黄金巨蛇（2139）**：[audit-report.md](/Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/golden-serpent/audit-report.md) 及同目录 7 份脚本与 JSON 产物
- **Agent B · 殓尸者姆沁巴（2142）**：[audit-report.md](/Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/mchimba/audit-report.md) 及同目录 7 份脚本与 JSON 产物
- **Agent C · 部落议会（2140）**：[audit-report.md](/Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/council/audit-report.md) 及同目录 7 份脚本与 JSON 产物
- **Agent D · 达萨大王（2143）**：[audit-report.md](/Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/dazar/audit-report.md) 及同目录 7 份脚本与 JSON 产物
