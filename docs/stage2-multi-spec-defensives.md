# 阶段二：大秘境 11 Boss × 16 专精防御应对策略深度报告

> 本文档对应 [`docs/boss-cycle-and-defensives-plan.md`](boss-cycle-and-defensives-plan.md) 阶段二（Milestone 4）交付成果。全量数据由 `battle_analysis/defensive_strategy.py` 基于 11 个 Boss 时间轴（阶段一产出）与本地 WCL 原始日志自动生成，聚合产物位于 [`results/defensives-all11/summary.json`](../results/defensives-all11/summary.json)、[`results/defensives-all11/events.json`](../results/defensives-all11/events.json) 与 [`results/defensives-all11/report.md`](../results/defensives-all11/report.md)。文中每一条 `ref` 均严格采用 `<pull_dir>/<filename>#/data/reportData/report/events/data/<idx>` 格式，可直接回溯至本地 `data/wcl/` 原始事件。

---

## 1. 样本规模与专精覆盖总览

### 1.1 副本与 Boss 分布（74 场拉怪 × 3 个 Midnight Season 2 副本 × 11 个 Boss）

本批分析共覆盖 **74 场**高层大秘境 Boss 战斗（296 个非坦克玩家场次：`222` 个 DPS 场次 + `74` 个治疗场次），横跨 3 个 Midnight Season 2 副本的 **11 个 Boss**，共提取 **3,566 次主动防御动作**与 **2,568 次被动防御触发片段**（已剔除坦克专精：血 DK `61p`、熊德 `4p`、防骑 `4p`、酒仙 `3p`、防战 `2p`）：

| 副本 | Encounter ID | Boss 名称 | 拉怪场次 | 非坦克玩家场次 | 主循环周期 | 主动防御事件 | 被动触发片段 | 出场非坦克专精数 |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 诸王之眠 | `2139` | 黄金巨蛇（The Golden Serpent） | 25 | 100 | `65,015 ms` | 1,318 | 921 | 12 |
| 诸王之眠 | `2140` | 部族议会（The Council of Tribes） | 6 | 24 | `23,070 ms` | 324 | 172 | 6 |
| 诸王之眠 | `2142` | 殓尸者姆沁巴（Mchimba the Embalmer） | 6 | 24 | `65,608.5 ms` | 230 | 100 | 6 |
| 诸王之眠 | `2143` | 达萨大王（King Dazar） | 6 | 24 | `44,011 ms` | 328 | 179 | 6 |
| 塞塔里斯神庙 | `2124` | 阿德里斯与阿斯匹克斯（Adderis and Aspix） | 4 | 16 | `20,608 ms`（P2） | 190 | 168 | 11 |
| 塞塔里斯神庙 | `2125` | 米利克萨（Merektha） | 4 | 16 | 未检出单周期 | 113 | 111 | 11 |
| 塞塔里斯神庙 | `2126` | 加瓦兹特（Galvazzt） | 4 | 16 | 未检出单周期 | 177 | 158 | 11 |
| 塞塔里斯神庙 | `2127` | 塞塔里斯的化身（Avatar of Sethraliss） | 4 | 16 | 未检出单周期 | 168 | 101 | 11 |
| 红玉新生法池 | `2606` | 柯姬雅·焰蹄（Kokia Blazehoof） | 5 | 20 | `40,100.5 ms` | 260 | 242 | 12 |
| 红玉新生法池 | `2609` | 梅莉杜莎·寒磨损（Melidrussa Chillworn） | 5 | 20 | 阶段化高频交替 | 207 | 213 | 12 |
| 红玉新生法池 | `2623` | 基拉卡与埃克哈特·风暴脉（Kyrakka & Erkhart） | 5 | 20 | 双目标转阶段 | 251 | 203 | 12 |
| **合计** | **11 Boss** | **3 个副本** | **74** | **296** | — | **3,566** | **2,568** | **16（11 DPS + 5 治疗）** |

### 1.2 11 个 DPS 专精与 5 个治疗专精全量覆盖清单

本批样本自然覆盖 **11 个 DPS 专精**（远超计划要求的 ≥6）与 **5 个治疗专精**（远超计划要求的 ≥3）：

| 专精（英文 / 中文） | 职责 | 覆盖 Boss 数 | 玩家场次 | 独立玩家数 | 主动事件合计 | 个人减伤 | 治疗大招 | 外部减伤 | 饰品 | 消耗品 | 种族 | 被动片段 | 样本厚度定位 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `Warrior:Arms`（武器战） | DPS | 11 | 67 | 19 | 818 | 741 | 0 | 1 | 0 | 65 | 11 | 226 | 核心大样本（可统计排轴分布） |
| `Shaman:Elemental`（元素萨） | DPS | 11 | 55 | 21 | 160 | 130 | 0 | 3 | 0 | 20 | 7 | 275 | 核心大样本（可统计排轴分布） |
| `Rogue:Subtlety`（敏锐贼） | DPS | 11 | 48 | 21 | 691 | 678 | 0 | 0 | 0 | 11 | 2 | 529 | 核心大样本（可统计排轴分布） |
| `Paladin:Retribution`（惩戒骑） | DPS | 8 | 11 | 2 | 63 | 40 | 0 | 17 | 0 | 4 | 2 | 10 | 中等样本（跨 3 副本追踪） |
| `Mage:Arcane`（奥法） | DPS | 8 | 10 | 3 | 131 | 127 | 0 | 0 | 0 | 2 | 2 | 17 | 中等样本（诸王 + 塞塔里斯） |
| `Hunter:Survival`（生存猎） | DPS | 8 | 8 | 1 | 39 | 35 | 0 | 0 | 0 | 4 | 0 | 206 | 跨 3 副本单人长程案例 |
| `Rogue:Assassination`（奇袭贼） | DPS | 3 | 6 | 2 | 101 | 91 | 0 | 0 | 0 | 8 | 2 | 89 | 红玉新生法池双人样本 |
| `DeathKnight:Frost`（冰 DK） | DPS | 5 | 5 | 2 | 44 | 42 | 0 | 0 | 0 | 2 | 0 | 16 | 薄样本（仅作实战案例观察） |
| `DemonHunter:Devourer`（噬灭 DH） | DPS | 5 | 5 | 1 | 89 | 89 | 0 | 0 | 0 | 0 | 0 | 29 | 薄样本（仅作实战案例观察） |
| `Druid:Feral`（野德） | DPS | 4 | 4 | 2 | 53 | 47 | 0 | 0 | 0 | 1 | 5 | 21 | 薄样本（仅作实战案例观察） |
| `Rogue:Outlaw`（狂徒贼） | DPS | 3 | 3 | 1 | 47 | 47 | 0 | 0 | 0 | 0 | 0 | 46 | 薄样本（仅作实战案例观察） |
| `Paladin:Holy`（神圣骑） | 治疗 | 11 | 42 | 13 | 850 | 164 | 455 | 95 | 87 | 42 | 7 | 571 | 核心大样本（可统计排轴分布） |
| `Shaman:Restoration`（恢复萨） | 治疗 | 8 | 18 | 5 | 229 | 35 | 103 | 27 | 50 | 12 | 2 | 306 | 中大样本（跨 3 副本多人验证） |
| `Monk:Mistweaver`（织雾僧） | 治疗 | 7 | 7 | 1 | 107 | 9 | 41 | 22 | 30 | 5 | 0 | 171 | 跨 2 副本单人长程案例 |
| `Druid:Restoration`（恢复德） | 治疗 | 4 | 4 | 1 | 63 | 31 | 15 | 4 | 11 | 0 | 2 | 16 | 薄样本（诸王 4 Boss 完整链路） |
| `Evoker:Preservation`（恩护龙） | 治疗 | 3 | 3 | 1 | 81 | 10 | 60 | 3 | 4 | 4 | 0 | 40 | 薄样本（红玉 3 Boss 完整链路） |

> **薄样本统计声明**：冰 DK（5p/2 人）、噬灭 DH（5p/1 人）、野德（4p/2 人）、狂徒贼（3p/1 人）、恢复德（4p/1 人）、恩护龙（3p/1 人）以及单玩家多本样本（生存猎 8p/1 人、织雾僧 7p/1 人）均**仅代表高层实战个案观察**，用于验证技能轴与 Boss 机制的物理对齐方式，**不做全服/全职业分布泛化**。

---

## 2. 六大防御口径全量拆解与证据质量核查

### 2.1 六大主动口径与被动触发分离统计

全量 74 场战斗中，**主动防御动作 3,566 次**按 6 大口径精确拆分，且与 **2,568 次被动防御触发**严格隔离（任何 `isPassive=true` 效果均不计入主动次数）：

| 防御口径 | 主动次数 | 占比 | DPS 场均（222p） | 治疗场均（74p） | 核心代表技能（次数） |
| --- | ---: | ---: | ---: | ---: | --- |
| `personal_defensive`（主动个人减伤/免疫/自疗） | **2,316** | 64.9% | 9.311 | 3.365 | `feint` (624)、`spell_reflection` (396)、`divine_protection` (131)、`defensive_stance` (130)、`astral_shift` (126)、`die_by_the_sword` (99) |
| `healer_cd`（治疗团队大招/抬血/群减） | **674** | 18.9% | 0.000 | 9.108 | `holy_bulwark` (299)、`avenging_wrath` (112)、`ascendance` (69)、`temporal_anomaly` (47)、`aura_mastery` (44)、`healing_tide_totem` (21)、`invoke_chi_ji` (21) |
| `trinket`（主动防御/回血饰品） | **182** | 5.1% | 0.000 | 2.459 | `soulcoiler_ritual_vessel` (127)、`unstable_felheart_crystal` (55) |
| `consumable`（消耗品药水/治疗石） | **180** | 5.0% | 0.527 | 0.851 | `liquid_luster` (109，含偏进攻标注)、`silvermoon_health_potion` (71)、`healthstone` (0) |
| `external`（外部减伤/单体救援） | **172** | 4.8% | 0.095 | 2.041 | `blessing_of_sacrifice` (48)、`lay_on_hands` (33)、`earth_shield` (30)、`life_cocoon` (22)、`blessing_of_freedom` (16)、`blessing_of_protection` (15)、`ironbark` (4)、`time_dilation` (3)、`intervene` (1) |
| `racial`（种族防御/脱战技能） | **42** | 1.2% | 0.140 | 0.149 | `stoneform` (30)、`shadowmeld` (12) |
| **主动防御合计** | **3,566** | **100%** | **10.072** | **17.973** | **DPS 覆盖排程机制率 `1,488/5,514 (27%)`；治疗覆盖率 `1,204/1,838 (66%)`** |
| `passiveObservations`（被动触发，不计入主动） | **2,568** | 独立统计 | 6.595 | 14.919 | `preternatural_antivenom` (931)、`danger_sense` (605)、`natures_guardian` (227)、`wind_barrier` (220)、`dont_look_back` (202)、`second_wind` (138)、`yulons_grace` (91)、`healing_elixir` (80)、`aessinas_renewal` (36)、`first_in_last_out` (22)、`will_of_the_necropolis` (12)、`blood_draw` (4) |

按证据类型划分：
- `observed_cast_and_effect`：**3,264 次**（91.5%），同时观察到施法事件与光环/吸收/治疗生效事件；
- `observed_aura_only`：**264 次**（7.4%），含 30 次纯 Buff 种族技石像形态与 234 次孤立光环（详见 2.2 与第 6 节）；
- `observed_cast_only`：**38 次**（1.1%），仅观察到施法事件（如无后续治疗/吸收结算或目标未受击的瞬发技）。

### 2.2 关键日志取证细节与数据质量核查

1. **石像形态 `65116` 纯 Buff 识别（0 施法事件）**：
   - 在全部 74 场日志中，矮人种族技 `stoneform`（`65116`）共记录 **30 次**主动使用，**`castLogged=false` 占比 100%（0 次 `cast` 事件）**，全部通过 `buffs` 流中的 `applybuff` / `removebuff` 配对捕获并做去重与左截断过滤。
   - 典型原始证据（2139 武器战应对 Serpentine Gust）：`3RqCaFm7fhDWQjcK-6-2139-auto/buffs-01.json#/data/reportData/report/events/data/851`；神圣骑应对 Spit Gold：`N4Zq8TgJhBajdDAy-7-2139-auto/buffs-01.json#/data/reportData/report/events/data/368`。

2. **百分比减伤在 WCL 日志中被记为 `absorbed`（严格不混为护盾池）**：
   - **武器战防御姿态 `386208`**：130 次主动切姿态均标记 `percentDrAsAbsorb=true`，其 `healing` 流中的 `absorbed` 事件全部归入 `percentDamageReductionTotal`，`shieldAbsorbTotal=0`。例证（2124 武器战单次减免 `80,973` 伤害）：施法 `CMZywpTBbjRfgYc9-21-2124-auto/casts-friendlies-01.json#/data/reportData/report/events/data/523`，对应减伤吸收事件 `CMZywpTBbjRfgYc9-21-2124-auto/healing-01.json#/data/reportData/report/events/data/2158`。
   - **冰 DK 大墓地意志 `206967`**：12 次被动触发全部隔离在 `passiveObservations` 中，累计记录 `603,437` 点百分比减伤吸收（`shield_absorb=0`）。例证（2124 单片段减免 `75,192`）：`CMZywpTBbjRfgYc9-21-2124-auto/healing-01.json#/data/reportData/report/events/data/2825`。

3. **外部技能施法者 → 受益人精确归因**：
   - 全部 **172 次** `external` 事件中，**161 次**（93.6%）直接由 `cast` 的 `targetID` 精确归因（`cast_target`），4 次由非施法者光环目标归因（`aura_targets`），3 次回退为自施（`self_default`），仅 4 次因日志缺失目标而诚实标为 `unknown`。
   - 其中 **152 次给队友（`selfCast=false`）**、**20 次自施（`selfCast=true`）**。高频给予流向高度聚焦高脆皮/高承伤输出位：
     - 织雾僧 `life_cocoon` → 元素萨（15 次）、武器战（4 次）、敏锐贼（2 次）；
     - 神圣骑 `blessing_of_sacrifice` → 元素萨（14 次）、武器战（14 次）、血 DK（5 次）、敏锐贼（3 次）；
     - 神圣骑 `lay_on_hands` → 武器战（11 次）、神圣骑自救（7 次）、敏锐贼（4 次）、元素萨（4 次）；
     - 惩戒骑 `blessing_of_sacrifice` → 武器战（7 次）、恢复萨（2 次）。

4. **法术学派错配（`schoolMismatch`）实证检出（共 9 次）**：
   - **保护祝福 `1022`（物理免疫，`schoolLimitMask=1`）遇纯魔法伤害（7 次）**：其中 5 次发生在 2139 黄金巨蛇的 `Spit Gold`（火焰/魔法点名）、1 次在 2139 `Serpentine Gust`（魔法 AOE）、1 次在 2143 `Gilded Destruction`（魔法伤害）。这说明高层奶骑偶发习惯性给 `Spit Gold` 交保护，但日志证实该伤害并非物理学派。例证：`6Fvn7bLgTdaGpyD1-14-2139-auto/casts-friendlies-01.json#/data/reportData/report/events/data/47`（奶骑给敏锐贼交 BoP 覆盖 Spit Gold）。
   - **法术反射 `23920` 与暗影斗篷 `31224` 遇物理伤害（各 1 次）**：均发生在 2140 部族议会 `Barrel Through`（纯物理冲锋），例证：`1fPnAdcbGTBJk28C-11-2140-auto/casts-friendlies-01.json#/data/reportData/report/events/data/752`、`jm7nPhK9VCx1y2tk-52-2140-auto/casts-friendlies-01.json#/data/reportData/report/events/data/1429`。

5. **偏进攻/混用技能诚实标注**：
   - **`liquid_luster`（`1295132` / 光环 `1295147`，全能叠层战斗药水）**：共观测 **109 次**，已全部打上 `caveat`（*"Stacking Versatility combat potion (Lustrous Gleam 1295147); offensive-leaning, review before counting as defensive."*）。实战中其中位释放时点大幅早于 Boss 机制（例如武器战 `dStart=-3,516 ms`、奶骑 `dStart=-9,511 ms`、元素萨 `dStart=-5,624 ms`），多在嗜血/爆发期提前饮用，兼具输出与少量全能减伤。例证：`B2M43LgGNbjPvmTq-26-2125-auto/casts-friendlies-01.json#/data/reportData/report/events/data/27`。
   - **`soul_immolation`（`1241937`，噬灭 DH 灵魂献祭）**：5 场战斗共记录 **69 次**（占噬灭 DH 全部主动动作 77.5%），中位复用间隔仅 `12,819 ms`（远短于名义 CD `30,000 ms`），且 69 次中仅 19 次匹配到排程 Boss 机制（匹配率 27.5%），表明其在实战中**高度偏向输出/资源循环混用**，解读噬灭 DH 主动防御频次时必须将其与纯粹减伤（`blur` 17 次、`darkness` 3 次）区分看待。例证：`B2M43LgGNbjPvmTq-26-2124-auto/casts-friendlies-01.json#/data/reportData/report/events/data/79`。

---

## 3. 11 个 DPS 专精实战防御策略拆解

> 时点偏移口径：`dStart` = 技能施法时间 − Boss 技能读条开始时间（正值表示读条开始后交技，负值表示提前预铺）；`dHit` = 技能施法时间 − 首次伤害命中时间（负值表示在伤害落地前开出减伤）。

### 3.1 武器战（`Warrior:Arms`，67 场 / 19 人 / 11 Boss，818 次主动 + 226 次被动）

- **核心技能组合**：`spell_reflection`（`23920`，25s CD，396 次，匹配 271）、`defensive_stance`（`386208`，3s CD，130 次，匹配 112）、`die_by_the_sword`（`118038`，120s CD，99 次，匹配 74）、`impending_victory`（`202168`，25s CD，66 次，匹配 56）、`rallying_cry`（`97462`，180s CD，50 次，匹配 42）；消耗品 `liquid_luster`（46 次）、`silvermoon_health_potion`（19 次）；种族 `stoneform`（6 次）、`shadowmeld`（5 次）；外部 `intervene`（1 次）。被动：`second_wind`（138 次）、`preternatural_antivenom`（88 次）。
- **典型施法时点与冷却轴对齐**：
  - **法术反射 `23920`** 是武器战覆盖高频魔法 AOE 的绝对轴心：全本中位 `dStart=+2,270 ms`、`dHit=-36 ms`（卡伤害落地前 36 ms 精准弹出，既吃 20% 魔法减伤又最大化反伤/规避窗口）。在 2139 黄金巨蛇（65s 循环，每轮 2 次 Gust 间隔 28s/37s）中，中位复用间隔 `29,506.5 ms`，可实现**每轮双 Gust 几乎全勤覆盖**（C1S5 `20/22`、C2S2 `19/22`、C2S5 `21/22`、C3S2 `21/22`、C3S5 `22/22`、C4S2 `20/22`）。
  - **剑在人在 `118038`**（120s CD）中位 `dHit=-279 ms`，全本中位复用 `131,050 ms`（在 2139 中 `131,416 ms` ≈ **精准对齐 2 个 65s Boss 循环**，形成 `C1S2 (18/22)` → `C3S2 (17/22)` 的跨 2 轮固定锚点）。
  - **防御姿态 `386208`** 在物理/混合重击 Boss 中显著增多（2143 `Quaking Leap` 19 次、2140 `Barrel Through` 18 次），中位 `dHit=-396 ms`。
  - **胜利在望 `202168`** 与 **红药 `1295247`** 为典型**承伤后回血**（`dHit=+2,626 ms` / `+4,357 ms`）；**集结呐喊 `97462`**（180s CD，全本 50 次）则提前交出给团队兜底（`dHit=-2,756 ms`），多在 2139 中后段 Gust 或 2623 `Winds of Change` 开启。
- **真实事件 `ref` 例证**：
  - `spell_reflection` @ 2139 `Serpentine Gust` (C1S2, `dStart=+2170ms, dHit=+190ms`): `189gnHqXw3rWC4Qa-20-2139-auto/casts-friendlies-01.json#/data/reportData/report/events/data/107`
  - `die_by_the_sword` @ 2139 `Serpentine Gust` (C1S2, `dStart=-2990ms, dHit=-4970ms`): `189gnHqXw3rWC4Qa-20-2139-auto/casts-friendlies-01.json#/data/reportData/report/events/data/73`
  - `rallying_cry` @ 2139 `Serpentine Gust` (C3S5, `dStart=-4185ms, dHit=-6208ms`): `1b9v7Z4FqkCwxpdX-7-2139-auto/casts-friendlies-01.json#/data/reportData/report/events/data/997`

### 3.2 元素萨（`Shaman:Elemental`，55 场 / 21 人 / 11 Boss，160 次主动 + 275 次被动）

- **核心技能组合**：主动技能池极精简，仅依赖 `astral_shift`（`108271`，120s CD，96 次，匹配 85）与 `earth_elemental`（`198103`，180s CD，34 次，匹配 34），辅以 `liquid_luster`（11 次）、`silvermoon_health_potion`（9 次）、`stoneform`（7 次）及极少量 `earth_shield`（3 次）。被动托底占比极高：`natures_guardian`（186 次）、`preternatural_antivenom`（89 次）。
- **典型施法时点与冷却轴对齐**：
  - 元素萨主动个人减伤场均仅 `2.36` 次（远低于武器战 `11.06` 与敏锐贼 `14.13`），**高度依赖治疗外部减伤**（第 2.2 节显示元素萨是 `life_cocoon` 15 次、`blessing_of_sacrifice` 14 次的第一大受益专精）。
  - **星界转移 `108271`** 中位 `dStart=+2,047 ms`、`dHit=-819 ms`，全本复用中位 `114,008 ms`（在 2139 中 `102,102.5 ms`，体现天赋缩 CD 下的约 1.5 轮节奏：`C1S2 (14/20)` → `C2S5 (9/20)` → `C4S2 (6/20)`，错峰覆盖高危 Gust）。
  - **土元素 `198103`**（180s CD）全本复用中位 `198,937 ms`（匹配率 100%），中位 `dHit=-2,526 ms`，多用于提前拉高血量上限硬吃 `Serpentine Gust`（13 次）、`Barrel Through`（6 次）与 `Gilded Destruction`（6 次）。
- **真实事件 `ref` 例证**：
  - `astral_shift` @ 2139 `Serpentine Gust` (C1S2, `dStart=+1621ms, dHit=-346ms`): `189gnHqXw3rWC4Qa-20-2139-auto/casts-friendlies-01.json#/data/reportData/report/events/data/102`
  - `earth_elemental` @ 2139 `Serpentine Gust` (C1S5, `dStart=+3171ms, dHit=+1158ms`): `1b9v7Z4FqkCwxpdX-7-2139-auto/casts-friendlies-01.json#/data/reportData/report/events/data/284`

### 3.3 敏锐贼（`Rogue:Subtlety`，48 场 / 21 人 / 11 Boss，691 次主动 + 529 次被动）

- **核心技能组合**：`feint`（`1966`，15s CD，515 次，匹配 425）、`cloak_of_shadows`（`31224`，120s CD，66 次，匹配 56）、`evasion`（`5277`，120s CD，52 次，匹配 45）、`crimson_vial`（`185311`，30s CD，45 次，匹配 26）；消耗品 `silvermoon_health_potion`（10 次）、`liquid_luster`（1 次）；种族 `stoneform`（2 次）。被动：`danger_sense`（477 次）、`preternatural_antivenom`（52 次）。
- **典型施法时点与冷却轴对齐**：
  - **佯攻 `1966`**（15s CD）是全游戏最高频的主动减伤基石：全本中位复用 `17,950 ms`（2139 仅 `16,413 ms`），中位 `dStart=+1,751 ms`、`dHit=-718 ms`。在 2139 中实现了近乎 100% 的 Gust 覆盖（C1S5 `22/22`、C2S2 `22/22`、C2S5 `22/22`、C3S5 `20/22`、C4S2 `21/22`），且额外覆盖了大量 `Spit Gold` 点名（79 次）。
  - **暗影斗篷 `31224`**（120s CD）中位复用 `130,011 ms`（2139 中 `130,105.5 ms` ≈ 精确 2 个 65s 循环），形成 `C1S2 (16/22)` → `C3S2 (12/22)` 的标准奇偶循环免疫轴，`dHit=-372 ms`。
  - **闪避 `5277`**（120s CD）中位复用 `130,595 ms`，`dHit=-228 ms`，在 2139 多用于补位非斗篷轮次或应对物理点名/小怪威胁。
- **真实事件 `ref` 例证**：
  - `feint` @ 2139 `Spit Gold` (C1S0, `dStart=+1335ms, dHit=-669ms`): `189gnHqXw3rWC4Qa-20-2139-auto/casts-friendlies-01.json#/data/reportData/report/events/data/37`
  - `cloak_of_shadows` @ 2139 `Serpentine Gust` (C1S2, `dStart=+2646ms, dHit=+666ms`): `189gnHqXw3rWC4Qa-20-2139-auto/casts-friendlies-01.json#/data/reportData/report/events/data/109`
  - `crimson_vial` @ 2139 `Spit Gold` (C2S3, `dStart=+5501ms, dHit=+3489ms`): `189gnHqXw3rWC4Qa-20-2139-auto/casts-friendlies-01.json#/data/reportData/report/events/data/613`

### 3.4 惩戒骑（`Paladin:Retribution`，11 场 / 2 人 / 8 Boss，63 次主动 + 10 次被动）

- **核心技能组合**：`divine_protection_ret`（`403876`，60s CD，33 次，匹配 22）、`divine_shield`（`642`，300s CD，7 次，匹配 3）；**DPS 中最高的外部辅助贡献**（17 次：`blessing_of_sacrifice` 10 次、`lay_on_hands` 5 次、`blessing_of_freedom` 2 次）；消耗品 `liquid_luster`（2 次）、`silvermoon_health_potion`（2 次）；种族 `stoneform`（2 次）。（注：Holy 专属 `avenging_wrath` 已严格排除出惩戒骑治疗大招口径，由单元测试强制回归验证。）
- **典型施法时点与冷却轴对齐**：
  - **圣佑术（惩戒）`403876`**（60s CD）全本复用中位 `68,554 ms`，中位 `dHit=-194 ms`。在 2139 中复用中位 `65,263 ms`，**完美 1:1 锁定 65s 循环的首个 Gust**：`C1S2 (4/4)` → `C2S2 (3/4)` → `C3S2 (3/4)` → `C4S2 (4/4)`。
  - **牺牲祝福 `6940`** 中位 `dHit=-2,724 ms`，主要用于提前保护近战队友（给武器战 7 次）或治疗（给恢复萨 2 次）；**圣疗术 `633`** 多为承伤后急救（`dHit=+3,683 ms`，其中 4 次自救、1 次给生存猎）。
- **真实事件 `ref` 例证**：
  - `divine_protection_ret` @ 2139 `Serpentine Gust` (C1S2, `dStart=+1150ms, dHit=-855ms`): `JNkarzYMmDxAw3Wh-8-2139-auto/casts-friendlies-01.json#/data/reportData/report/events/data/110`
  - `blessing_of_sacrifice` → `Shaman:Restoration` @ 2139 `Serpentine Gust` (C1S2, `dStart=-4476ms, dHit=-6477ms`): `b39pVTZhqM1QFxK2-9-2139-auto/casts-friendlies-01.json#/data/reportData/report/events/data/58`

### 3.5 奥法（`Mage:Arcane`，10 场 / 3 人 / 8 Boss，131 次主动 + 17 次被动）

- **核心技能组合**：`prismatic_barrier`（`235450`，30s CD，72 次，匹配 57）、`alter_time`（`342245/342247`，60s CD，25 次，匹配 21）、`mirror_image`（`55342`，120s CD，16 次，匹配 13）、`ice_cold`（`414658`，240s CD，8 次，匹配 6）、`greater_invisibility`（`110959/110960`，120s CD，6 次，匹配 0）；种族 `stoneform`（2 次）；消耗品 `liquid_luster`（1 次）、`silvermoon_health_potion`（1 次）。
- **典型施法时点与冷却轴对齐**：
  - 奥法呈现典型的**多层次阶梯减伤体系**（场均主动防御高达 `13.1` 次）：
  - **棱光护体 `235450`**（30s CD）中位复用 `27,298 ms`（2139 中 `27,825 ms`），`dHit=-1,592 ms`，几乎卡 CD 覆盖 2139 的 Gust（15 次）与 Spit Gold（9 次）以及 2140 `Barrel Through`（7 次）。
  - **操控时间 `342245`**（60s CD）中位 `dStart=+2,264 ms`（`dHit=+166 ms`；注：复用中位 `7,220 ms` 系开启与主动提前回溯的二段施法间隔所致），在 2139 多用于 C1/C3 的 Gust 血线无损回溯。
  - **镜像 `55342`**（120s CD，中位复用 `95,772 ms`，`dHit=-2,331 ms`）与 **寒冰屏障/极寒 `414658`**（240s CD，中位复用 `193,947 ms`，`dHit=-283 ms`）承担重型减伤锚点（如 2139 `C1S2` 交 `ice_cold` `2/3`，`C2S5` 交 `mirror_image` `2/3`）。
- **真实事件 `ref` 例证**：
  - `prismatic_barrier` @ 2139 `Spit Gold` (C1S0, `dStart=+7404ms, dHit=+5379ms`): `B2M43LgGNbjPvmTq-33-2139-auto/casts-friendlies-01.json#/data/reportData/report/events/data/106`
  - `ice_cold` @ 2139 `Serpentine Gust` (C1S2, `dStart=+2293ms, dHit=+283ms`): `B2M43LgGNbjPvmTq-33-2139-auto/casts-friendlies-01.json#/data/reportData/report/events/data/141`
  - `mirror_image` @ 2139 `Serpentine Gust` (C2S2, `dStart=-4765ms, dHit=-6776ms`): `B2M43LgGNbjPvmTq-33-2139-auto/casts-friendlies-01.json#/data/reportData/report/events/data/656`

### 3.6 生存猎（`Hunter:Survival`，8 场 / 1 人 / 8 Boss，39 次主动 + 206 次被动）

- **核心技能组合**（单人跨 3 副本长程观察）：`survival_of_the_fittest`（`264735`，90s CD，16 次，匹配 10）、`exhilaration`（`109304`，120s CD，14 次，匹配 7）、`aspect_of_the_turtle`（`186265`，180s CD，5 次，匹配 3）、`silvermoon_health_potion`（4 次）。被动：`dont_look_back`（202 次护盾触发，累计吸收 `15,219,930`）、`preternatural_antivenom`（4 次）。
- **典型施法时点与冷却轴对齐**：
  - 主动技围绕 **适者生存 `264735`**（`dHit=-219 ms`，复用中位 `101,869 ms`，约跨 1.5–2 轮 Boss 循环）与 **意气风发 `109304`**（复用中位 `122,512 ms`）交替轮转；在 2139 中呈现 `C1S2` 灵龟守护+红药 → `C1S3` 意气风发 → `C1S5` 适者生存 → `C3S2` 适者生存 → `C3S5` 灵龟守护的清晰大招排布。在红玉 2609 中则于 `chillstorm#2` 交适者生存、`hailburst#4/#6` 交意气风发。
- **真实事件 `ref` 例证**：
  - `aspect_of_the_turtle` @ 2139 `Serpentine Gust` (C1S2, `dStart=+5575ms, dHit=+3574ms`): `b39pVTZhqM1QFxK2-9-2139-auto/casts-friendlies-01.json#/data/reportData/report/events/data/133`
  - `exhilaration` @ 2139 `Spit Gold` (C1S3, `dStart=+5514ms, dHit=+3495ms`): `b39pVTZhqM1QFxK2-9-2139-auto/casts-friendlies-01.json#/data/reportData/report/events/data/242`

### 3.7 奇袭贼（`Rogue:Assassination`，6 场 / 2 人 / 红玉 3 Boss，101 次主动 + 89 次被动）

- **核心技能组合**：`feint`（74 次，匹配 36，复用中位 `14,842 ms`）、`evasion`（7 次，匹配 4，复用中位 `121,599 ms`）、`cloak_of_shadows`（7 次，匹配 2，复用中位 `189,642 ms`）、`crimson_vial`（3 次）；消耗品 `liquid_luster`（5 次）、`silvermoon_health_potion`（3 次）；种族 `stoneform`（2 次）。被动：`danger_sense`（82 次）、`preternatural_antivenom`（7 次）。
- **典型施法时点与冷却轴对齐**：
  - 在红玉新生法池高频 AOE 环境下，奇袭贼延续盗贼系“**佯攻卡 CD 全覆**”策略：`feint` 复用中位 `14,842 ms`（几乎等于 15s 名义 CD），`dHit=-1,161 ms`，重点覆盖 2623 `Inferno Spit`（10 次）、`Winds of Change`（6 次）及 2609 `Hailburst`（8 次）/ `Chillstorm`（7 次）。`evasion`（`dHit=-2,535 ms`）与 `cloak_of_shadows`（`dHit=+3,000 ms`，多用于承伤后清 Debuff）则在 2606 `Ritual of Blazebinding` 和 2623 `Inferno Spit` 上跨 3 轮交替交出。
- **真实事件 `ref` 例证**：
  - `feint` @ 2609 `Hailburst` (hailburst#2, `dStart=-2495ms, dHit=-5496ms`): `4j6JmKVCpaFrQzHg-100-2609-auto/casts-friendlies-01.json#/data/reportData/report/events/data/195`
  - `evasion` @ 2606 `Ritual of Blazebinding` (C4S0, `dStart=+1546ms, dHit=-3462ms`): `4j6JmKVCpaFrQzHg-100-2606-auto/casts-friendlies-01.json#/data/reportData/report/events/data/820`

### 3.8 冰 DK（`DeathKnight:Frost`，5 场 / 2 人 / 塞塔里斯 4 Boss + 2139，44 次主动 + 16 次被动，薄样本）

- **核心技能组合**：`anti_magic_shell`（`48707`，60s CD，17 次，匹配 10）、`icebound_fortitude`（`48792`，120s CD，8 次，匹配 4）、`death_pact`（`48743`，120s CD，6 次，匹配 3）、`lichborne`（`49039`，120s CD，5 次，匹配 4）、`death_strike`（`49998`，4 次，匹配 2）、`anti_magic_zone`（`51052`，240s CD，2 次，匹配 1）、`silvermoon_health_potion`（2 次）。被动：`will_of_the_necropolis`（12 次，603,437 百分比减伤）、`blood_draw`（4 次）。
- **典型施法时点与冷却轴对齐**：
  - **反魔法护罩 `48707`** 是绝对核心（`dHit=-1,822 ms`，复用中位 `67,210 ms`），在 2139 中专门针对魔法点名 `Spit Gold` 精准 1:1 覆盖（C1S3 → C2S0 → C3S3 → C4S0，复用中位 `40,324 ms`），而将 **巫妖之躯 `49039`**（复用 `127,227 ms` ≈ 2 个 65s 循环，C1S5 & C3S5）与 **冰封之韧 `48792`**（C2S5）留给每轮第二个 `Serpentine Gust`。在塞塔里斯 2124 中，AMZ、AMS、冰韧、巫妖、天灾契约轮番覆盖 5 轮 `Thunder and Lightning` 与 `Tempest Winds`。
- **真实事件 `ref` 例证**：
  - `anti_magic_shell` @ 2139 `Spit Gold` (C1S3, `dStart=+1070ms, dHit=-1370ms`): `JNkarzYMmDxAw3Wh-8-2139-auto/casts-friendlies-01.json#/data/reportData/report/events/data/225`
  - `icebound_fortitude` @ 2139 `Serpentine Gust` (C2S5, `dStart=+1280ms, dHit=-717ms`): `JNkarzYMmDxAw3Wh-8-2139-auto/casts-friendlies-01.json#/data/reportData/report/events/data/751`

### 3.9 噬灭 DH（`DemonHunter:Devourer`，5 场 / 1 人 / 塞塔里斯 4 Boss + 2139，89 次主动 + 29 次被动，薄样本）

- **核心技能组合**：`soul_immolation`（`1241937`，30s 名义 CD，69 次，仅 19 次匹配排程机制，偏循环混用）、`blur`（`198589`，60s CD，17 次，匹配 9）、`darkness`（`196718`，300s CD，3 次，匹配 1）。被动：`first_in_last_out`（22 次）、`preternatural_antivenom`（7 次）。
- **典型施法时点与冷却轴对齐**：
  - 剔除混用型 `soul_immolation` 后，噬灭 DH 的纯防御排轴非常清晰：**疾影 `198589`**（`dHit=-1,080 ms`，全本复用中位 `51,610 ms`）作为 1 分钟常规减伤覆盖 `Serpentine Gust`（2139 C1S2 / C3S2 / C3S5）、`Thunder and Lightning`（2124）与 `Serpentstorm`（2125）；**幻影打击/黑暗 `196718`**（300s CD）作为团队减伤大招在 2139 `C2S5` 提前 2.7s 铺设（`dHit=-2,719 ms`）。
- **真实事件 `ref` 例证**：
  - `blur` @ 2139 `Serpentine Gust` (C1S2, `dStart=+1808ms, dHit=-202ms`): `B2M43LgGNbjPvmTq-33-2139-auto/casts-friendlies-01.json#/data/reportData/report/events/data/134`
  - `darkness` @ 2139 `Serpentine Gust` (C2S5, `dStart=-720ms, dHit=-2719ms`): `B2M43LgGNbjPvmTq-33-2139-auto/casts-friendlies-01.json#/data/reportData/report/events/data/912`

### 3.10 野德（`Druid:Feral`，4 场 / 2 人 / 2139 + 红玉 3 Boss，53 次主动 + 21 次被动，薄样本）

- **核心技能组合**：`frenzied_regeneration`（`22842`，36s CD，16 次，匹配 7）、`bear_form`（`5487`，0s CD，15 次，匹配 11）、`barkskin`（`22812`，60s CD，12 次，匹配 7）、`survival_instincts`（`61336`，180s CD，4 次，匹配 2）；种族 `shadowmeld`（5 次）；消耗品 `silvermoon_health_potion`（1 次）。被动：`aessinas_renewal`（20 次）、`preternatural_antivenom`（1 次）。
- **典型施法时点与冷却轴对齐**：
  - 野德呈现鲜明的“**变熊 + 狂暴回复**”二段连招特征：`bear_form` 在伤害落地前提前变身（`dHit=-580 ms`，复用中位 `25,552 ms`），随后在承伤瞬间接 `frenzied_regeneration`（`dHit=+1,063 ms`）抬血。**树皮术 `22812`**（60s CD，2139 复用中位 `70,585 ms`，`dHit=-340 ms`）在 2139 精准覆盖 `C1S3` / `C1S5` / `C2S5` / `C3S5`，而 `survival_instincts`（180s CD）锚定 `C1S2` 首轮重击。
- **真实事件 `ref` 例证**：
  - `bear_form` @ 2139 `Spit Gold` (C1S3, `dStart=+1088ms, dHit=-932ms`): `p4wfvDc728qnW1yY-1-2139-auto/casts-friendlies-01.json#/data/reportData/report/events/data/224`
  - `frenzied_regeneration` @ 2139 `Spit Gold` (C1S3, `dStart=+2205ms, dHit=+185ms`): `p4wfvDc728qnW1yY-1-2139-auto/casts-friendlies-01.json#/data/reportData/report/events/data/229`

### 3.11 狂徒贼（`Rogue:Outlaw`，3 场 / 1 人 / 红玉 3 Boss，47 次主动 + 46 次被动，薄样本）

- **核心技能组合**：`feint`（35 次，匹配 19，复用中位 `19,965 ms`）、`cloak_of_shadows`（5 次，匹配 1，复用中位 `142,216 ms`）、`evasion`（5 次，匹配 2，复用中位 `136,453 ms`）、`crimson_vial`（2 次，匹配 2）。被动：`danger_sense`（46 次）。
- **典型施法时点与冷却轴对齐**：
  - 与敏锐/奇袭同构，狂徒贼以 **佯攻 `1966`**（`dHit=-1,152 ms`）作为常规减伤骨干，在红玉 2609 `Hailburst`（5 次）、2623 `Winds of Change`（5 次）与 `Inferno Spit`（4 次）上稳定覆盖；在 2606 中精准对齐 `C1S0` / `C3S0` 的 `Ritual of Blazebinding`。
- **真实事件 `ref` 例证**：
  - `feint` @ 2609 `Hailburst` (hailburst#1, `dStart=+1802ms, dHit=-1216ms`): `V9jN81AzpcKWFt6T-20-2609-auto/casts-friendlies-01.json#/data/reportData/report/events/data/44`
  - `cloak_of_shadows` @ 2623 `Inferno Spit` (P2.inferno_spit#6, `dStart=+4874ms, dHit=+1780ms`): `V9jN81AzpcKWFt6T-20-2623-auto/casts-friendlies-01.json#/data/reportData/report/events/data/883`

---

## 4. 5 个治疗专精实战防御与团队排轴策略拆解

治疗专精整体排程机制覆盖率高达 **66%（1,204/1,838）**，场均主动防御/团队大招 **17.97 次**（约为 DPS 的 1.78 倍），且**全部 182 次主动防御饰品（`soulcoiler_ritual_vessel` 127 次、`unstable_felheart_crystal` 55 次）均由治疗专精贡献**。

### 4.1 神圣骑（`Paladin:Holy`，42 场 / 13 人 / 11 Boss，850 次主动 + 571 次被动）

- **个人自保（164 次）**：`divine_protection`（`498`，60s CD，131 次，复用中位 `65,268 ms`，`dHit=-964 ms`）与 `divine_shield`（`642`，300s CD，33 次，`dHit=-1,847 ms`）。在 2139 中，`divine_shield` 高频锚定首轮 `C1S2`（`12/20`），腾出治疗注意力直接稳住全队血线，随后由 60s CD 的 `divine_protection` 1:1 接管 `C2S2 (10/20)`、`C3S2 (12/20)`、`C4S2 (11/20)`。
- **团队大招（455 次）**：
  - `holy_bulwark`（`432459` / 光环 `432496`，60s 名义 CD，299 次，复用中位 `34,169 ms`）：因充能与提前预铺机制，中位 `dStart=-4,316 ms`、`dHit=-8,664 ms`，成为 2139 每轮双 Gust 的常规群体护盾基座（`C1S5 16/20`、`C2S5 18/20`、`C3S2 15/20`、`C4S2 14/20`）。
  - `avenging_wrath`（`31884`，120s CD，112 次，复用中位 `96,010 ms`，`dStart=-2,862 ms`）：提前 2.9s 开启应对高额持续团血缺口（2139 `C1S5 15/20`、`C3S2 14/20`）。
  - `aura_mastery`（`31821`，180s CD，44 次，复用中位 `174,515 ms`，`dHit=-1,774 ms`）：团队硬减伤大招，精准对齐 2139 第 2 轮或第 3 轮 Gust（每 3 轮循环 1 次）。
- **外部减伤（95 次）**：`blessing_of_sacrifice`（38 次，`dHit=-1,493 ms`，主要给元素萨 14 次、武器战 14 次、血 DK 5 次）、`lay_on_hands`（28 次，`dHit=+3,740 ms` 急救，给武器战 11 次、自救 7 次）、`blessing_of_protection`（15 次，含 7 次魔法伤 `schoolMismatch`）、`blessing_of_freedom`（14 次，重点应对 2142 `Entomb` / `Burn Corruption`）。
- **饰品 / 药水 / 种族**：主动饰品 `soulcoiler_ritual_vessel`（77 次，`dHit=-4,668 ms` 提前 4.7s 铺群盾，复用中位 `129,867 ms` ≈ 2 轮 2139 循环）、`unstable_felheart_crystal`（10 次）；被动饰品 `preternatural_antivenom`（571 次）；药水 `liquid_luster`（29 次）、`silvermoon_health_potion`（13 次）；种族 `stoneform`（7 次）。
- **真实事件 `ref` 例证**：
  - `aura_mastery` @ 2139 `Serpentine Gust` (C3S5, `dStart=+1166ms, dHit=-846ms`): `189gnHqXw3rWC4Qa-20-2139-auto/casts-friendlies-01.json#/data/reportData/report/events/data/1061`
  - `blessing_of_sacrifice` → `Warrior:Arms` @ 2139 `Serpentine Gust` (C1S5, `dStart=-2864ms, dHit=-4853ms`): `189gnHqXw3rWC4Qa-20-2139-auto/casts-friendlies-01.json#/data/reportData/report/events/data/248`
  - `soulcoiler_ritual_vessel` @ 2139 `Serpentine Gust` (C1S2, `dStart=-8075ms, dHit=-10086ms`): `1fPnAdcbGTBJk28C-11-2139-auto/casts-friendlies-01.json#/data/reportData/report/events/data/41`

### 4.2 恢复萨（`Shaman:Restoration`，18 场 / 5 人 / 8 Boss，229 次主动 + 306 次被动）

- **个人自保（35 次）**：`astral_shift`（30 次，复用中位 `96,686 ms`，`dHit=-584 ms`，在 2139 `C1S2` 达到 `4/4` 100% 覆盖）与 `earth_elemental`（5 次，`dHit=-6,892 ms`）。
- **团队大招（103 次）**：
  - `ascendance`（`114052`，180s 名义 CD，69 次，复用中位 `58,913 ms`，`dHit=-1,213 ms`）：受先祖指引/升腾触发机制影响，复用极高频（含 65 次 `orphanAura` 被动/联动触发光环），广泛覆盖 2139 Gust/Spit Gold 与 2609 Chillstorm。
  - `healing_tide_totem`（`108280`，180s CD，21 次，复用中位 `129,205 ms`，`dHit=+332 ms`）：落血后抬血大招，在 2139 中对齐 `C2S2 (2/4)` → `C4S2 (3/4)`（跨 2 轮循环）。
  - `spirit_link_totem`（`98008`，180s CD，13 次，`dHit=+1,040 ms`）：救急平衡血线，在 2139 `C2S5 (2/4)` 与 `C3S2` 交出。
- **外部减伤（27 次）**：`earth_shield`（27 次，`dHit=-12,638 ms` 提前补挂，主要给武器战 9 次、惩戒骑 6 次、生存猎 5 次）。
- **饰品 / 药水 / 种族**：主动饰品双核驱动——`unstable_felheart_crystal`（29 次，复用中位 `97,444 ms`）与 `soulcoiler_ritual_vessel`（21 次，复用中位 `131,525 ms`，2139 `C1S5 3/4` → `C3S5 3/4` 精准跨 2 轮）；被动 `wind_barrier`（220 次）、`preternatural_antivenom`（45 次）、`natures_guardian`（41 次）；药水 `liquid_luster`（7 次）、`silvermoon_health_potion`（5 次）；种族 `stoneform`（2 次）。
- **真实事件 `ref` 例证**：
  - `healing_tide_totem` @ 2139 `Serpentine Gust` (C1S5, `dStart=+3248ms, dHit=+1248ms`): `JNkarzYMmDxAw3Wh-8-2139-auto/casts-friendlies-01.json#/data/reportData/report/events/data/331`
  - `spirit_link_totem` @ 2139 `Serpentine Gust` (C2S2, `dStart=+357ms, dHit=-1662ms`): `JNkarzYMmDxAw3Wh-8-2139-auto/casts-friendlies-01.json#/data/reportData/report/events/data/554`

### 4.3 织雾僧（`Monk:Mistweaver`，7 场 / 1 人 / 塞塔里斯 4 Boss + 红玉 3 Boss，107 次主动 + 171 次被动）

- **个人自保（9 次）**：`fortifying_brew`（`115203`，360s 名义 CD，9 次，复用中位 `136,193 ms`，`dHit=-7,784 ms` 提前开启应对高危点名与 2126 `Induction`）。
- **团队大招（41 次）**：`invoke_chi_ji`（`325197`，120s CD，21 次，复用中位 `78,963 ms`，`dHit=-1,055 ms`）、`celestial_conduit`（`443028`，90s CD，14 次，复用中位 `114,588 ms`，`dHit=-1,969 ms`）、`revival`（`115310`，180s CD，6 次，复用中位 `199,515 ms`，`dHit=-2,918 ms`）。三套团队大招在 2124 与 2606 中形成无缝交替链。
- **外部减伤（22 次）**：`life_cocoon`（`116849`，120s 名义 CD，22 次，复用中位 `72,685 ms`，`dHit=-1,407 ms`）定向保护队内最脆皮输出（**15 次给元素萨**、4 次给武器战、2 次给敏锐贼）。
- **饰品 / 药水 / 被动**：主动饰品 `soulcoiler_ritual_vessel`（18 次，`dHit=-9,480 ms`）与 `unstable_felheart_crystal`（12 次），场均主动饰品高达 `4.29` 次；被动 `yulons_grace`（91 次护盾）与 `healing_elixir`（80 次自疗）；药水 `liquid_luster`（4 次）、`silvermoon_health_potion`（1 次）。
- **真实事件 `ref` 例证**：
  - `celestial_conduit` @ 2124 `Thunder and Lightning` (P1#1, `dStart=+2828ms, dHit=-1969ms`): `MVHjbrKhkRTBxvgz-8-2124-auto/casts-friendlies-01.json#/data/reportData/report/events/data/71`
  - `life_cocoon` → `Shaman:Elemental` @ 2606 `Molten Boulder` (C2S1, `dStart=-2815ms`): `tfdzHqBPmAXL86R4-3-2606-auto/casts-friendlies-01.json#/data/reportData/report/events/data/346`

### 4.4 恢复德（`Druid:Restoration`，4 场 / 1 人 / 诸王 4 Boss，63 次主动 + 16 次被动，薄样本）

- **个人自保（31 次）**：高占比个人变熊减伤——`bear_form`（20 次，复用中位 `24,747 ms`，`dHit=-950 ms`）、`barkskin`（6 次，`dHit=-1,366 ms`）、`frenzied_regeneration`（5 次），在诸王 4 Boss 面对 `Barrel Through` / `Gilded Destruction` / `Spit Gold` 时频繁切熊硬吃。
- **团队大招（15 次）**：`convoke_the_spirits`（`391528`，120s 名义 CD，13 次，复用中位 `65,144 ms`，`dHit=+424 ms`）——在 2139 中复用中位 `64,997 ms`，**精准 1:1 踩点每轮 65s 循环的首个 Gust**（C1S2 → C2S2 → C3S2 → C4S2），配合 `tranquility`（`740`，2 次，`dHit=+2,718 ms`）补位 C3S5。
- **外部 / 饰品 / 种族 / 被动**：`ironbark`（`102342`，4 次，`dHit=-1,174 ms`，2 次给元素萨、1 次给奥法等）；饰品 `soulcoiler_ritual_vessel`（7 次）+ `unstable_felheart_crystal`（4 次）；种族 `shadowmeld`（2 次）；被动 `aessinas_renewal`（16 次）。
- **真实事件 `ref` 例证**：
  - `convoke_the_spirits` @ 2139 `Serpentine Gust` (C1S2, `dStart=+2259ms, dHit=+250ms`): `m4xcJpVKkYvfwbrZ-27-2139-auto/casts-friendlies-01.json#/data/reportData/report/events/data/103`
  - `ironbark` → `Mage:Arcane` @ 2140 `Severing Axe` (P1.C3S1, `dStart=+3250ms, dHit=+1146ms`): `m4xcJpVKkYvfwbrZ-27-2140-auto/casts-friendlies-01.json#/data/reportData/report/events/data/294`

### 4.5 恩护龙（`Evoker:Preservation`，3 场 / 1 人 / 红玉 3 Boss，81 次主动 + 40 次被动，薄样本）

- **个人自保（10 次）**：`obsidian_scales`（`363916`，90s CD 双充能，10 次，复用中位 `11,013 ms` 体现连续双层覆盖，`dHit=-546 ms`）。
- **团队大招（60 次）**：高频预铺型体系——`temporal_anomaly`（`373861`，15s CD，47 次，复用中位 `15,474 ms`，`dHit=-1,528 ms`，几乎每轮 Boss 机制前稳定给出群体吸收球）、`stasis`（`370537`，90s CD，9 次，复用中位 `89,986 ms`，`dHit=-4,953 ms` 精准卡 CD 提前蓄力）、`zephyr`（`374227`，120s CD，3 次，`dHit=-1,727 ms` 团队 AOE 减伤）、`rewind`（`363534`，240s CD，1 次，`dStart=-3 ms`）。
- **外部 / 饰品 / 药水 / 被动**：`time_dilation`（`357170`，60s CD，3 次，复用中位 `59,516 ms`，`dHit=-4,000 ms` 提前挂延迟承伤给元素萨等队友）；主动饰品 `soulcoiler_ritual_vessel`（4 次）；被动 `preternatural_antivenom`（40 次）；消耗品 `liquid_luster`（3 次）、`silvermoon_health_potion`（1 次）。
- **真实事件 `ref` 例证**：
  - `temporal_anomaly` @ 2606 `Ritual of Blazebinding` (C1S0, `dStart=-4589ms, dHit=-9607ms`): `Kzg6XDw3V2FnWZcd-1-2606-auto/casts-friendlies-01.json#/data/reportData/report/events/data/19`
  - `time_dilation` → `Shaman:Elemental` @ 2606 `Ritual of Blazebinding` (C3S0, `dStart=+2878ms, dHit=-2115ms`): `Kzg6XDw3V2FnWZcd-1-2606-auto/casts-friendlies-01.json#/data/reportData/report/events/data/575`
  - `rewind` @ 2606 `Ritual of Blazebinding` (C3S0, `dStart=-3ms, dHit=-4996ms`): `Kzg6XDw3V2FnWZcd-1-2606-auto/casts-friendlies-01.json#/data/reportData/report/events/data/558`

---

## 5. 典型高规律循环 Boss 的多专精横向对照矩阵

### 5.1 2139 黄金巨蛇（25 场，65.0s 严格循环，C1–C4 8 轮 Serpentine Gust + Spit Gold）

黄金巨蛇每个 **65,015 ms** 循环严格包含 7 个槽位：`S0 Spit Gold (+5s)` → `S1 Tail Thrash (+8s)` → **`S2 Serpentine Gust (+14s)`** → `S3 Spit Gold (+30s)` → `S4 Tail Thrash (+33s)` → **`S5 Serpentine Gust (+42s)`** → `S6 Lucre's Call (+54s)`。两次 Gust 间隔交替为 **28s**（S2→S5）与 **37s**（S5→下轮 S2），为冷却轴对齐提供了教科书级标尺：

| 专精（场次） | C1S0 Spit (+5s) | **C1S2 Gust (+14s)** | C1S3 Spit (+30s) | **C1S5 Gust (+42s)** | **C2S2 Gust (+79s)** | **C2S5 Gust (+107s)** | **C3S2 Gust (+144s)** | **C3S5 Gust (+172s)** | **C4S2 Gust (+209s)** | 冷却轴对齐规律 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **敏锐贼** (22p) | 佯攻 8/22 | **斗篷 16/22**, 佯攻 16/22 | 佯攻 10/22 | **佯攻 22/22** | **佯攻 22/22** | **佯攻 22/22** | **佯攻 14/22, 斗篷 12/22** | **佯攻 20/22** | **佯攻 21/22** | 15s 佯攻全勤；120s 斗篷精准跨 2 轮（C1S2→C3S2，复用 130.1s） |
| **武器战** (22p) | 法反 7/22 | **剑在人在 18/22**, 法反 15/22 | 防姿 3/22 | **法反 20/22** | **法反 19/22**, 防姿 8/22 | **法反 21/22**, 呐喊 4/22 | **法反 21/22, 剑在人在 17/22** | **法反 22/22**, 药水 12/22 | **法反 20/22**, 呐喊 5/22 | 25s 法反每轮双 Gust 全覆（29.5s）；120s 剑在人在跨 2 轮（131.4s） |
| **元素萨** (20p) | 星界 4/20 | **星界 14/20** | · | 星界 4/20, 土元素 2/20 | 星界 1/20, 土元素 1/20 | **星界 9/20**, 土元素 3/20 | 星界 6/20, 土元素 3/20 | 星界 4/20, 土元素 4/20 | 星界 6/20 | 120s 星界约 1.5 轮错峰（复用 102.1s），空窗期依赖奶骑/织雾外部 |
| **惩戒骑** (4p) | 圣盾 1/4, 牺牲 1/4 | **圣佑 4/4** | · | · | **圣佑 3/4** | 圣佑 1/4 | **圣佑 3/4** | · | **圣佑 4/4** | 60s 圣佑精准 1:1 锁定每轮 S2（复用 65.3s） |
| **奥法** (3p) | 棱光 1/3 | **极寒 2/3**, 操控 1/3 | 棱光 2/3 | 操控/极寒/棱光各 1/3 | **棱光 3/3**, 操控/镜像 1/3 | **镜像 2/3, 棱光 2/3** | **操控 2/3, 棱光 2/3** | 棱光 2/3 | 棱光 2/3, 极寒 1/3 | 30s 棱光高频底盾（27.8s）；60s/120s/240s 阶梯接力 |
| **冰 DK** (1p, 薄) | · | 灵打 1/1 | **AMS 1/1** | **巫妖 1/1** | (C2S0 AMS) | **冰韧 1/1** | (C3S3 AMS) | **巫妖 1/1** | (C4S0 AMS) | AMS 专解 Spit Gold；120s 巫妖跨 2 轮（C1S5→C3S5），冰韧补 C2S5 |
| **野德** (1p, 薄) | · | **生本 1/1** | 树皮+熊+狂回 | **树皮 1/1** | **熊+狂回 1/1** | **树皮 1/1** | · | **树皮 1/1** | **熊+狂回 1/1** | 60s 树皮守 S5，变熊+狂暴回复守 S2，生本开局抗 C1S2 |
| **神圣骑** (20p) | 圣壁 7/20, 圣佑 5/20 | **圣盾 12/20, 牺牲 10/20** | 圣壁 11/20, 翅膀 9/20 | **圣壁 16/20, 翅膀 15/20, 魂器 12/20** | **圣壁 11/20, 圣佑 10/20, 光掌 5/20** | **圣壁 18/20, 圣佑 7/20, 光掌 5/20** | **圣壁 15/20, 翅膀 14/20, 圣佑 12/20** | **圣壁 14/20, 魂器 9/20** | **圣壁 14/20, 圣佑 11/20, 魂器 7/20** | 圣壁每轮双覆；翅膀/魂器跨 2 轮（C1S5→C3S2/C3S5）；圣佑 1:1 守 S2 |
| **恢复萨** (4p) | 星界 1/4, 奶潮 1/4 | **星界 4/4** | 升腾/地盾/晶核 | **魂器 3/4** | **奶潮 2/4, 晶核 2/4** | **星界 2/4, 灵魂链接 2/4** | **星界 2/4**, 魂器 1/4 | **魂器 3/4** | **奶潮 3/4, 晶核 2/4** | 魂器精准跨 2 轮（C1S5→C3S5）；奶潮+晶核跨 2 轮（C2S2→C4S2） |
| **恢复德** (1p, 薄) | 树皮 1/1 | **万灵 1/1**, 树皮 1/1 | 变熊 1/1 | · | **万灵 1/1** | **魂器 1/1** | **万灵 1/1** | **宁静 1/1** | **万灵 1/1** | 万灵 1:1 精准踩点每轮 S2（复用 65.0s），魂器与宁静轮守 S5 |

### 5.2 跨副本迁移：2606 柯姬雅·焰蹄（40.1s 循环）与 2609 梅莉杜莎（高频 Hailburst / Chillstorm）

将同一分析框架迁移至红玉新生法池（5 场）后，不同周期长度下的冷却轴重构规律同样清晰可见：

1. **2606 柯姬雅·焰蹄（5 场，主周期 `40,100.5 ms`：`S0 Ritual of Blazebinding → S1 Molten Boulder → S2 Searing Blows → S3 Molten Boulder`）**：
   - 周期缩短至 **40.1s** 后，**15s / 25s 短 CD 技能**仍保持每轮可覆（武器战 `spell_reflection` 复用中位 `40,093.5 ms`，**精确 1:1 锁死 40.1s 循环**；奇袭贼 `feint` 复用 `14,193 ms`、狂徒贼 `19,487 ms`、敏锐贼 `15,458 ms`、恩护龙 `temporal_anomaly` 复用 `14,163.5 ms` 覆盖 17/19 次排程机会）。
   - **90s / 120s 中长 CD 技能**由 2139 的“跨 2 轮（130s）”自动切换为“**跨 3 轮（120.3s）**”：`120s / 40.1s = 2.992 轮`，因此恩护龙 `soulcoiler_ritual_vessel`（复用 `136.1s`）、奇袭贼 `evasion`（`121.6s`）、狂徒贼 `cloak_of_shadows`（`120.1s`）、恢复萨 `astral_shift`（`121.3s`）均呈现标准的 3 轮对齐。
   - **新治疗专精排轴对比**：织雾僧在 `C1S1` 朱鹤 → `C1S3` 还魂 → `C2S1` 天神御身+作茧缚命 → `C3S0` 朱鹤 → `C3S2` 作茧缚命 → `C4S2` 朱鹤形成阶梯链；恩护龙则以每轮 `temporal_anomaly` 为底，在 `C1S1/C3S2` 交 `stasis`、`C2S3–C3S0` 交 `rewind + zephyr + time_dilation` 应对中段高压。

2. **2609 梅莉杜莎·寒磨损（5 场，高频交替 `Hailburst` + `Chillstorm`）**：
   - 因 Boss 转阶段打断单周期规律，各专精普遍采用“**高频底减伤 + 阶段大招轮换**”：
     - 盗贼三专精（奇袭 2p、敏锐 1p、狂徒 1p）`feint` 复用分别保持在 `14.9s` / `14.6s` / `26.1s`，几乎覆盖全部 `hailburst#1–#7` 与 `chillstorm#1–#6`；
     - 恩护龙（1p）`temporal_anomaly` 15 次复用中位 `14.4s`（覆盖 12 次 Hailburst/Chillstorm），`stasis`（`87.8s`）与 `time_dilation`（`59.5s`）精准卡 CD；
     - 织雾僧（1p）在 `chillstorm#1` 作茧缚命 → `chillstorm#2` 天神御身 → `hailburst#5` 还魂 → `chillstorm#6` 魂器依次交出；
     - 恢复萨（2p）依靠高频 `ascendance`（9 次，复用 `45.5s`）与全程 `earth_shield`（覆盖 `chillstorm#4–#7`）稳住持续冰霜 AOE。

---

## 6. 能力边界与诚实局限

严格区分 **现场观察（Observed）**、**条件推算（Conditional Estimate）** 与 **未知（Unknown）** 三类认知层级：

| 认知层级 | 具体内容 | 本批 74 场数据实证状态与影响 |
| --- | --- | --- |
| **现场观察（Observed）** | 施法、光环起止、伤害命中、治疗与吸收事件、施法者/受益人归因、学派错配 | 3,566 次主动事件 + 2,568 次被动片段全部带有可验证 `ref`，91.5% 同时观测到施法与生效事件。 |
| **条件推算（Conditional Estimate）** | 两次施法之间的冷却可用性、名义最大可用次数、最小循环间隔 | **缺失 `CombatantInfo`**：本地 WCL 事件流不含天赋树、英雄天赋分支与装备特效细节，无法直接证实天赋减 CD（如星界转移/圣佑/朱鹤/升腾缩短冷却）、双充能（如适者生存/黑曜鳞片/圣光壁垒）或重置机制。因此所有冷却可用性均诚实标注为 `conditional_estimate`。 |
| **未知（Unknown）** | 未观察到施法的技能是否处于冷却中，或是否被玩家刻意留存 | “未交技”不能等同于“技能在 CD”，也不能直接推断玩家意图。 |

### 6.1 四项具体工程与数据局限

1. **839 次未匹配到排程 Boss 机制的主动防御（占主动事件 23.5%）**：
   - 分析管线严格规定：仅当光环覆盖 Boss 施法至伤害窗口且有有效命中，或瞬发/外部/治疗大招落于 Boss 读条开始 `-4,000 ms ~ +8,000 ms` 内才归因于排程机制，**绝不强行挂靠**。
   - 这 839 次未匹配事件中，**565 次（67.3%）明确与未排程事件重叠**（`overlappingUnscheduled`，主要对应同拉小怪技能、Boss 召唤物点名或随机场地伤害）；其余 **274 次**主要源于循环混用技能（如噬灭 DH `soul_immolation` 50 次未匹配）、提前预铺的战斗药水/饰品，或脱战/仇恨处理型 `shadowmeld`（12 次中 11 次未匹配）。

2. **234 次孤立光环（`orphanAura`）**：
   - 全部 264 次 `observed_aura_only` 事件中，扣除 30 次原生无施法日志的 `stoneform`，剩余 **234 次**被诚实标记为 `orphanAura=true`（仅在 `buffs` 流看到光环而无匹配窗口内的 `cast` 事件）。
   - 主要来源：`holy_bulwark`（108 次，英雄天赋联动/二次传播护盾光环 `432496`）、`ascendance`（65 次，深渊/天赋被动触发升腾光环 `114052`）、`soulcoiler_ritual_vessel`（20 次，延迟传播/队友共享光环 `1307578`）、`soul_immolation`（16 次）、`frenzied_regeneration`（12 次）、`bear_form`（5 次）、`earth_shield`（4 次）、`obsidian_scales`（3 次）、`stasis`（1 次）。上述情况说明，在无 `CombatantInfo` 区分主动施法与天赋联动光环时，部分技能的主动计数存在轻度高估风险，后续可结合 `castLogged` 过滤做严格口径与宽松口径双轨展示。

3. **治疗石 `Healthstone`（`6262`）在本批 74 场中为 0 观测**：
   - 本批高层样本的队伍配置中**无任何术士（Warlock）出场**，因此消耗品口径下的 `healthstone`（`6262`）观测次数为 **0**（该能力已通过单元测试 `test_instant_heal_uses_timing_window_and_links_heal_events` 验证可正常提取，并非代码漏检）。

4. **单人/薄样本专精的代表性边界**：
   - 冰 DK（5p）、噬灭 DH（5p）、野德（4p）、狂徒贼（3p）、恢复德（4p）、恩护龙（3p）样本量有限，其排轴结论仅适用于对应场次的案例复盘；若需构建全服分布基线，后续可按需通过 WCL v2 API 针对缺失专精（含术士、牧师等）做定向补采。
