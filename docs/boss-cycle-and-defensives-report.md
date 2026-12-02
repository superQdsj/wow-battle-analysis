# 大秘境 Boss 机制循环识别与多专精防御应对调研总报告

> 对应计划：[docs/boss-cycle-and-defensives-plan.md](boss-cycle-and-defensives-plan.md)  
> 赛季与版本：**World of Warcraft: Midnight Season 2（WCL Zone 55，`gameVersion=1`，`logVersion=17`）**  
> 工作分支：`feat/boss-cycle-and-spec-defensives`（未推送远程、未合并 `main`）

---

## 1. 总目标达成情况一览

本调研与开发验证围绕两大递进目标全部完成闭环，所有核心指标均达到或显著超出原计划要求：

| 计划目标 | 要求标准 | 实际达成与实证规模 | 对应文档与产物 |
| --- | --- | --- | --- |
| **阶段一 · Step 1**：能力盘点 + 单 Boss 闭环 | 跑通黄金巨蛇（2139）技能发现、Wowhead 对照、时间轴与循环识别 | 20/20 场（后扩展至 **25/25 场**）100% 匹配 **65.015s** 7-技能循环；7 项 Wowhead 机制全量对照（5 实测 + 1 仅单位元数据 + 1 未触发失败惩罚） | [stage1-step1-inventory-and-golden-serpent.md](stage1-step1-inventory-and-golden-serpent.md) |
| **阶段一 · Step 2**：同副本全部 4 Boss | 扩展至诸王之眠 2139 / 2142 / 2140 / 2143，验证多目标议会、打断、召唤与转阶段 | 4 Boss 全部跑通：2139（65.0s）、2142（65.6s + Open Coffin 漂移量化）、2140（Kula→Aka'ali→Zanazal 三阶段 + 40.1s 退场灵魂循环）、2143（P1 44.0s + P2 47.0s）；**48/48** 补充打断全关联 | [stage1-step2-kings-rest-all-bosses.md](stage1-step2-kings-rest-all-bosses.md) |
| **阶段一 · Step 3**：泛化至 1～2 个新大秘境副本 | 当前赛季 +22～+24 层，WCL v2 精简采录并验证同一流水线 | 精简采集 **2 个新副本（+24）**（Ruby Life Pools 5 场×3 Boss + Temple of Sethraliss 4 场×4 Boss + 5 场多专精 KR 2139，共 36 场 `read_sample` 全过，小时配额剩余 98.1%），成功泛化至 **3 副本 / 11 Boss / 74 拉怪** | [stage1-step3-new-dungeons-generalization.md](stage1-step3-new-dungeons-generalization.md) |
| **阶段二**：多专精防御应对策略 | ≥6 DPS + ≥3 治疗，覆盖全部 6 大防御口径并还原循环轮次排轴 | 自然覆盖 **11 个 DPS 专精** + **5 个治疗专精**（16 专精），解析 **3,332 次主动防御**（6 大口径全有实证）+ **234 次无施法孤立光环（独立统计）** + **2,568 次独立被动触发**，全部 `ref` 可回溯原始 JSON | [stage2-multi-spec-defensives.md](stage2-multi-spec-defensives.md) |
| **工程质量与回归验收** | 维护通用流水线测试与回归，`make accept` 零跳过全过 | 旧单副本入口与 Phase 9 冻结基线已按确认下线；**`make accept` 148/148 单元测试 + 3/3 条通用流水线回归零跳过全过**；纯标准库、原子写出、逐字节可复现 | `Makefile` / `tests/` |

---

## 2. 新增生产能力与快速复现入口

所有新增代码均遵循 `CLAUDE.md` 与 `docs/development.md` 规范（纯 Python 3.10+ 标准库、`battle_analysis/paths.py` 统一路径、临时目录原子发布、原始缓存只读、全量可回溯 `ref`）：

### 2.1 新增模块与知识库

| 路径 | 职责 |
| --- | --- |
| [`battle_analysis/boss_discovery.py`](../battle_analysis/boss_discovery.py) | 自动发现敌方 NPC（含无主/敌方 `Pet`）、同拉小怪剥离、环境源筛选、补充 `debuffs`/`interrupts` 挂接与 Wowhead 逐项对照 |
| [`battle_analysis/boss_cycles.py`](../battle_analysis/boss_cycles.py) | 逐场规范时间轴重建、单技能间隔聚类、开场前缀+稳态循环检测、多阶段自动切分、退场灵魂背景循环、条件漂移量化与治疗型 Boss 血量曲线 |
| [`battle_analysis/boss_timeline.py`](../battle_analysis/boss_timeline.py) | Boss 机制发现与循环识别 CLI（支持多 `--cache` 合并与 `--include-supplementary`） |
| [`battle_analysis/defensive_strategy.py`](../battle_analysis/defensive_strategy.py) | 多专精 6 大口径防御提取（含纯 Buff 石像形态、百分比减伤吸收分离、外部技能施法者→受益人归因、`schoolMismatch`）、Boss 循环槽位对齐与冷却周期匹配 CLI |
| [`knowledge/boss-abilities.json`](../knowledge/boss-abilities.json) | Midnight Season 2 3 副本 11 Boss 的 Wowhead 机制映射目录（全部经 Wowhead Tooltip API 核验） |
| [`knowledge/defensive-skills.json`](../knowledge/defensive-skills.json) | 81 项 Wowhead 核验技能目录，覆盖 11 DPS + 5 治疗专精与全部 6 大防御口径 |
| [`tests/test_boss_cycles.py`](../tests/test_boss_cycles.py)、[`tests/test_defensive_strategy.py`](../tests/test_defensive_strategy.py) | 57 项新增单元与集成测试（均不依赖 `results/`，含原始 JSON `ref` 回查） |

### 2.2 一键离线复现命令

```sh
# 1. 运行单 Boss 或多缓存 Boss 时间轴与循环识别（示例：25 场黄金巨蛇 & 红玉老二 Kokia）
python3 -m battle_analysis.boss_timeline --encounter 2139 \
  --cache data/wcl --cache data/wcl/research-v1/kings-rest-extra-2139 \
  --include-supplementary --output results/boss-2139-all25

python3 -m battle_analysis.boss_timeline --encounter 2606 \
  --cache data/wcl/research-v1/ruby-life-pools --output results/boss-2606

# 2. 运行全 11 Boss / 16 专精防御应对分析
python3 -m battle_analysis.defensive_strategy \
  --boss-dir results/boss-2139-all25 results/boss-2142 results/boss-2140 results/boss-2143 \
             results/boss-2609 results/boss-2606 results/boss-2623 \
             results/boss-2124 results/boss-2125 results/boss-2126 results/boss-2127 \
  --output results/defensives-all11

# 3. 全量严格回归验收（151 测试 + 3 条既有流水线指纹）
make accept
```

---

## 3. 核心实战数据发现

### 3.1 阶段一：11 个 Boss 横跨 7 种循环与阶段原型

1. **高精度固定大循环**：`2139` 黄金巨蛇（25/25 场 **65.015s** 7-技能循环）、`2142` 姆沁巴（6/6 场 **65.6085s** 6-技能循环）、`2606` 柯姬雅（5/5 场 **40.1s** 4-技能能量循环）。
2. **条件扰动与时间轴漂移**：`2142` 姆沁巴仅在 1/6 场出现 `Open Coffin`，精确导致后续同槽位中位漂移 `+4.580s` 与 `+2.373s`；说明工程上必须将条件/惩罚施法与排程循环分离建模。
3. **多目标议会与退场灵魂**：`2140` 部落议会 6/6 场自动识别 `Kula → Aka'ali → Zanazal` 三阶段，同时将退场 Boss 灵魂剥离为独立背景循环（P2 Kula **20.23s**，P3 双灵魂 **40.06s** 错峰交替）。
4. **多阶段伴生与双 Boss 狂暴**：`2143` 达萨大王 P1（Reban **44.01s**）→ P2（T'zala **47.02s**）；`2623` 基拉卡与艾克哈特（Erkhart 持续 **25.5s**，Kyrakka 落地后由 **22.7s** 加速至 **17.0s**）；`2124` 阿德里斯与阿斯匹克斯（双王 ~**51s**，`Frenzy` 切入 **20.6s** 狂暴）。
5. **间歇分段型循环**：`2609` 梅莉杜莎（2 次 `Ice Bulwark` 间歇切开 **24.3s** `Hailburst/Chillstorm` 战斗子段）、`2125` 米利克萨（51.3–62.8s `Burrow` 间歇切开 6-技能战斗循环）。
6. **无主 `Pet` 与特殊治疗型 Boss**：`2126` 加瓦兹特中无主 `Pet` Lightning Spire 产生 1,890 笔 `Galvanized` 挡线伤害；`2127` 塞塔里斯化身通过 `Healing` 快照完整观测到 Boss 血量由 **~25%** 抬升至 **92.62%–99.58%** 与 2–3 轮脚本小怪波次。

### 3.2 阶段二：16 专精（11 DPS + 5 治疗）6 大口径防御策略规律

- **全局六大口径实证（74 拉怪，3,332 主动 + 234 独立孤立光环 + 2,568 被动）**：
  - `personal_defensive` **2,280**（DPS 场均 9.19 次，治疗 3.23 次）
  - `healer_cd` **500**（治疗场均 6.76 次，DPS 0.0 次，无跨专精误计；无施法记录的孤立光环如 `holy_bulwark` 108 次、`ascendance` 65 次已分离至 `orphanAuraObservations`）
  - `trinket` **162**（主动护盾饰品 `Soulcoiler Ritual Vessel` / `Unstable Felheart Crystal` 集中由治疗在重 AoE 轮次交出，另有被动 `Preternatural Antivenom` 归入被动池）
  - `consumable` **180**（`1295247` 大红药水 71 次 + 偏进攻/全能减伤战斗药水 `1295132` Liquid Luster 109 次；因 74 场无术士，`Healthstone` 0 观测）
  - `external` **168**（经施法目标精确归因施法者→受益人，并检出 `schoolMismatch` 关联——保留施法时序但不计入有效覆盖率）
  - `racial` **42**（含 `65116` 石像形态纯 Buff 流检出 30 次 / 0 施法，以及 `58984` 影遁 12 次）
- **冷却轴与 Boss 循环对齐模式**：
  - **短 CD 常规覆盖（≤30s）**：盗贼 `Feint`（15s）、武器战 `Spell Reflection`（25s）、奥法 `Prismatic Barrier`（25s）几乎实现每轮 `Serpentine Gust`（28s/37s）或 `Hailburst`/`Inferno` 全覆盖。
  - **中长 CD 错峰轮转（60s–120s）**：如 65s 黄金巨蛇循环下，`Cloak of Shadows` / `Astral Shift` / `Die by the Sword` / `Icebound Fortitude` / `Divine Protection` / `Aura Mastery` 按 1–2 轮循环（65s/130s）与队友/治疗大招交替排班。
  - **长 CD 关键波次与保底（180s–300s）**：`Healing Tide Totem` / `Revival` / `Rewind` / `Tranquility` 与 `Concentrated Silvermoon Health Potion`（5m）通常在单场 4 分钟击杀中仅安排 1–2 个最高压波次或兜底救急。

---

## 4. 真实瓶颈、能力边界与后续可行方向

严格遵守“不钻牛角尖”与证据可追溯原则，明确列出本调研验证出的边界与下一步低成本演进方向：

| 识别出的瓶颈 / 边界 | 真实原因（WCL 原始数据限制） | 当前引擎的诚实处理 | 后续可行方向 |
| --- | --- | --- | --- |
| Boss 能量条与精确血线不可见 | WCL 标准 5 类事件流不携带 Boss 连续 `hitPoints` 与能量值 | 将 Melidrussa `Ice Bulwark`、Kyrakka P2、Kokia/Galvazzt 能量触发标为“由标志施法反推”或 `not_observed_in_sample` | 对重点研究样本按需增采 WCL `DamageDone`（含目标血量资源快照）验证精确转阶段百分比 |
| 失败惩罚机制与部分机制零观测 | 高层 `+24` 干净击杀会主动规避 `Luster`、`Consume Charge`、`Capacitance` 等灭团惩罚 | Wowhead 对照表显式区分 `matched_unit_only` 与 `not_observed_in_sample` | 若需验证失败机制，可定向补采 1–2 场灭团（wipe）或中低层日志 |
| 冷却可用性仅能做条件推算 | 标准 5 流不含 `CombatantInfo`，无法确认天赋减 CD / 充能与配装 | `defensive_strategy` 一律将复用评估标记为 `conditional_estimate`，并单列 234 次 `orphanAura` | 扩展单次轻量的 `CombatantInfo` 采集流（每场仅 1 条极小事件，几乎零 rate limit 成本），即可将天赋/饰品/种族由“未知”升级为“直接观测” |
| 少数专精样本偏薄 + 0 术士样本 | 当前 `+24` 榜单 Meta 高度集中，恩护龙/狂徒贼（3 场）、野德/恢复德（4 场）样本偏薄且无术士 | 报告中显式标注薄样本与 `Healthstone` 0 观测边界，不泛化为全服规律 | 可从 `+20～+22` 榜单定向补采含术士及冷门治疗/DPS 专精的少量拉怪 |
