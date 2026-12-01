# 阶段一 · Step 1：现有能力盘点、架构设计与黄金巨蛇（2139）闭环验证

> 对应计划：[docs/boss-cycle-and-defensives-plan.md](boss-cycle-and-defensives-plan.md) 阶段一 Step 1。  
> 版本上下文：**World of Warcraft: Midnight Season 2**（WCL Zone 55，游戏版本 `gameVersion=1`，日志版本 `logVersion=17`）。

---

## 1. 现有代码能力与本地缓存盘点

### 1.1 生产流水线现有能力（`battle_analysis/`）

| 能力领域 | 现有模块 | 已实现范围 | 针对本调研目标的缺口 |
| --- | --- | --- | --- |
| WCL v2 采集与读取 | `collector.py`、`damage_done.py` | 支持 OAuth2 client credentials、`FIGHTS`/`MASTER`/`EVENTS`/`RANKINGS` 查询、5 类标准事件流分页采集与修订一致性校验 | 默认只拉取 5 类流（不含 `Debuffs`、`Interrupts`、`Deaths`、`CombatantInfo`）；主缓存无请求参数 sidecar；榜单筛选硬编码了神圣骑+敏锐贼 |
| 事件视图与 Buff 区间 | `events.py`、`buffs.py` | 统一 `Pull` 视图、显式观测边界的 Buff 区间、致死剥离宽限、派系位掩码 | 无全量敌方单位/技能自动扫描与 NPC 分类（Boss / 机制小怪 / 同拉小怪 / 环境） |
| 机制重放与对账 | `mechanics.py`、`analyzer.py`、`replay.py` | 依赖 `knowledge/encounters.json` 与 `knowledge/dungeon-mechanics.json` 的预配置机制，支持分段、吸收归类、跳数生命周期与资源竞争 | **无法从原始事件自动发现 Boss 全部技能**，也**无 Wowhead 文档逐项对照** |
| 时间轴与循环识别 | `analyzer.round_lifecycle` | 仅预测单次多跳技能的理论跳数与击杀截断 | **缺少全 Boss 技能统一时间轴重建、跨场对齐、循环/周期自动识别与转阶段分段** |
| 玩家防御归因 | `skills.py`、`responses.py`、`cooldown.py`、`survival.py`、`mitigation.py` | 不可变 `SkillConfig`、施法关联、百分比减伤/延后结算区分、局部名义冷却与致死分析 | 缺少覆盖全职业/专精与 6 大防御口径（个人减伤/免疫/主动吸收、治疗大招、外部减伤、饰品、消耗品、种族技能）的统一目录及“防御施法 → Boss 循环轮次”自动关联 |

### 1.2 本地 `data/wcl/` 基线缓存清点

- **事件缓存规模**：共 **20 场** 独立报告的诸王之眠（`rankingEncounterId=61762`）通关日志（19 场 `+24` + 1 场 `+22`），共 **38 个** Boss 拉怪目录：
  - `2139` 黄金巨蛇：**20 场**（19× `+24` + 1× `+22`）
  - `2142` 姆沁巴 / `2140` 部落议会 / `2143` 达萨大王：各 **6 场**（5× `+24` + 1× `+22`）
- **补充事件流**：`data/wcl/supplementary/` 含 2 场试点（`m4xcJpVKkYvfwbrZ` f=27 `+22` 与 `1fPnAdcbGTBJk28C` f=11 `+24`）的 `debuffs`、`interrupts` 与 Boss 间友方施法页。
- **本地已覆盖专精**（共 8 个职业/专精组合）：
  - **DPS（4 个）**：武器战（20 场）、敏锐贼（19 场）、元素萨（19 场）、奥法（2 场）
  - **治疗（2 个）**：神圣骑（19 场）、恢复德（1 场）
  - **坦克（2 个）**：血 DK（19 场）、防骑（1 场）
- **结论**：本地缓存足以直接跑通阶段一 Step 1（20 场 2139）与 Step 2（6 场 4 Boss）；阶段一 Step 3（1–2 个新副本）与阶段二（≥6 DPS + ≥3 治疗）需要通过 WCL v2 API 精简补采。

---

## 2. 新增模块化架构（不破坏冻结基线）

为严格保护 `knowledge/phase9-baseline.json`、`cohorts/*`、`data/experiments/*` 与 `make accept` 黄金指纹，新增独立模块与知识文件：

- [`battle_analysis/boss_discovery.py`](../battle_analysis/boss_discovery.py)：从 `fights.json`、`master-data.json`、5 类标准事件流及可选补充 `debuffs`/`interrupts` 自动发现所有敌方 NPC 与技能，自动区分为 `boss` / `encounter_add` / `co_pulled_trash` / `environment`（并剔除玩家环境源技能如 `145629` 反魔法领域）与近战平砍上下文，输出可回溯 `ref` 与 Wowhead 逐项对照表。
- [`battle_analysis/boss_cycles.py`](../battle_analysis/boss_cycles.py)：将多 ID 技能归一化为逻辑机制，按 `begincast`（瞬发回退 `cast`）重建逐场时间轴并关联完成施法/伤害/Debuff/打断事件；提供单技能间隔分布与聚类、跨场序列循环自动检测（支持开场前缀 + 稳态循环 + 击杀截断）、以及多目标/多阶段 NPC 活跃窗口检测。
- [`battle_analysis/boss_timeline.py`](../battle_analysis/boss_timeline.py)：CLI 入口，支持 `--encounter`、`--cache`、`--pulls`、`--knowledge`、`--include-supplementary`、`--output`，原子化写出 `discovery.json`、`wowhead-crosswalk.json`、`timelines.json`、`cycles.json` 与 `report.md`。
- [`knowledge/boss-abilities.json`](../knowledge/boss-abilities.json)：按赛季与 Encounter ID 维护的 Wowhead 机制对照目录（含多 ID 角色映射、预期观测状态与已知同拉小怪）。
- [`tests/test_boss_cycles.py`](../tests/test_boss_cycles.py)：单元测试（合成序列/开场前缀/击杀截断/零配置发现/同拉小怪隔离）+ 20 场 2139 真实缓存集成测试与原始 `ref` 回查验证。

---

## 3. 黄金巨蛇（Encounter 2139）闭环验证结果

运行命令：

```sh
python3 -m battle_analysis.boss_timeline --encounter 2139 --include-supplementary --output results/boss-2139
```

### 3.1 单位与技能自动发现（20 场缓存 + 2 场补充 Debuff）

- **Boss**：`The Golden Serpent`（NPC `135322`，20/20 场）
- **机制召唤物**：`Animated Gold`（NPC `135406`，20/20 场，仅出现在 `enemyNPCs` 元数据中，无主动施法/伤害输出）
- **同拉小怪（成功剥离）**：`Animated Guardian`（NPC `133935`，20/20 场，释放 `270003` Suppression Slam 与 `1310755` Heavy Slams，不污染 Boss 循环）
- **环境源**：`265914` Molten Gold（7/20 场有踩池伤害/Debuff）；玩家环境源 `145629` Anti-Magic Zone 被正确排除。

### 3.2 Wowhead 机制逐项对照表（Midnight Season 2）

| Wowhead 机制 | 核验状态 | 映射 Spell ID（角色） | 实测事件计数（20 场） | 出现场次 | 说明 |
| --- | --- | --- | --- | ---: | --- |
| [Spit Gold](https://www.wowhead.com/spell=265773/spit-gold) | `matched_observed` | `265773`（2s 施法 + 冲击伤 + 6s Debuff）、`1306736`（瞬发预告 + 2.5s Debuff）、`1312104`（DoT 跳伤） | `begincast 159`, `cast 318`, `damage 1,305`, `apply/removedebuff 60/60` | 20/20 | 一轮施法对应三个关联 ID，全部成功归并 |
| [Molten Gold](https://www.wowhead.com/spell=265914/molten-gold) | `matched_observed` | `265914`（环境地面火池） | `damage 40`, `apply/removedebuff 5/5` | 7/20 | 仅玩家踩池时产生事件 |
| [Tail Thrash](https://www.wowhead.com/spell=265910/tail-thrash) | `matched_observed` | `265910`（1.5s 坦克重击） | `begincast 159`, `cast 159`, `damage 159` | 20/20 | 物理单体 |
| [Serpentine Gust](https://www.wowhead.com/spell=1311987/serpentine-gust) | `matched_observed` | `1311987`（2s 施法）、`1311988`（5s 逐秒全团自然伤） | `begincast 158`, `cast 158`, `damage 4,698` | 20/20 | Midnight 重做 ID，每次约 30 笔全团命中 |
| [Lucre's Call](https://www.wowhead.com/spell=265923/lucres-call) | `matched_observed` | `265923`（2s 施法，活化金池） | `begincast 66`, `cast 65` | 20/20 | 每次活化场上的 Molten Gold |
| [Animated Gold](https://www.wowhead.com/npc=135406/animated-gold) | `matched_unit_only` | NPC `135406` | 无主动施法/伤害事件 | 20/20 | 仅在 `enemyNPCs` 中可见，高层队伍均在接触 Boss 前控杀 |
| [Luster](https://www.wowhead.com/spell=265991/luster) | `not_observed_in_sample` | `265991`（吸金护盾 + 25% 增伤） | `0` | 0/20 | 失败惩罚 Buff；20 场高层干净击杀均未触发 |
| Suppression Slam / Heavy Slams | `unmapped_discovered`（标注为同拉小怪） | `270003` / `1310755`（NPC `133935`） | `begincast 26`, `cast 27`, `damage 2,100` | 20/20 | 开场同拉 Animated Guardian，已明确与 Boss 机制区分 |

### 3.3 自动识别的 Boss 技能循环（20/20 场，100.0% 匹配）

引擎无需硬编码时间，从 20 场共 **542 次** Boss 排程施法中自动检测出精确的 **7 技能、65.0 秒固定大循环**（**100.0%** 顺序匹配率，66 个完整循环 + 14 个击杀截断循环）：

- **循环周期**：中位 **65,015.5 ms**（60 次跨周期测得范围 **64,976–65,070 ms**，误差 < ±55 ms）
- **开场前缀**：0 技能（开怪后 +5.0s 直接进入第 1 轮 Slot 0）

| Slot | 技能 | 循环内偏移中位数（最小–最大）ms | 观测轮次 | 第 1 轮实战时点（20/20） |
| ---: | --- | ---: | ---: | ---: |
| 0 | Spit Gold | `0 (0–0)` | 80 | `5.0s` |
| 1 | Tail Thrash | `3,001.5 (2,959–3,091)` | 80 | `8.0s` |
| 2 | Serpentine Gust | `9,001 (8,954–9,051)` | 80 | `14.0s` |
| 3 | Spit Gold | `25,000 (24,950–25,041)` | 79 | `30.0s` |
| 4 | Tail Thrash | `27,998 (27,940–28,051)` | 79 | `33.0s` |
| 5 | Serpentine Gust | `37,004 (36,961–37,041)` | 78 | `42.0s` |
| 6 | Lucre's Call | `49,005 (48,975–49,086)` | 66 | `54.0s` |

单技能间隔聚类同时印证了该 65s 双子块结构（A 块 + B 块 + C 召唤）：
- **Spit Gold / Tail Thrash**：交替间隔聚类 **25.0s** 与 **40.0s**（25 + 40 = 65s）
- **Serpentine Gust**：交替间隔聚类 **28.0s** 与 **37.0s**（28 + 37 = 65s）
- **Lucre's Call**：单一固定间隔 **65.0s**

### 3.4 回归验收

- `make accept` 严格通过：**104 项测试全过（原 94 + 新增 10），3 条既有流水线回归（`main` / `dungeon` / `dungeon_cohort`）零变更、零跳过**。
- 重复运行 `boss_timeline` 产出逐字节一致，且全部引用 `ref` 均可通过原始 JSON 回查校验。
