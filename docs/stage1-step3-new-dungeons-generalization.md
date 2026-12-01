# 阶段一 · Step 3：泛化至两个新大秘境副本（+24）验证报告

> 对应计划：[docs/boss-cycle-and-defensives-plan.md](boss-cycle-and-defensives-plan.md) 阶段一 Step 3。  
> 赛季与数据源：**World of Warcraft: Midnight Season 2（WCL Zone 55）**，通过 WCL v2 API 精简采集并落盘至独立研究命名空间 `data/wcl/research-v1/`（完整请求与响应日志见 `data/wcl/research-v1/collection-log.json`，清单见 `data/wcl/research-v1/manifest.json`）。

---

## 1. 精简采集策略与缓存验证

严格遵循 `CLAUDE.md` 的 WCL v2 配额约束：
- 仅查询 `worldData` 1 次 + 2 页 `+24` 榜单（`Ruby Life Pools 112521`、`Temple of Sethraliss 61877`），并在同一 `(report, fight)` 内复用 `fights.json` 与 `master-data.json`（同一报告 `B2M43LgGNbjPvmTq` 跨副本复用 `master-data.json`）。
- 共执行 **251 次** 精简 GraphQL 请求（全部 0 错误，最终小时配额剩余 **98.1%**），采集并经 `collector.read_sample` **36/36 全量校验通过**：
  - **Ruby Life Pools（红玉新生法池，+24）**：5 场 × 3 Boss = **15 个拉怪**（`2609` / `2606` / `2623`）
  - **Temple of Sethraliss（塞塔里斯神庙，+24）**：4 场 × 4 Boss = **16 个拉怪**（`2124` / `2125` / `2126` / `2127`）
  - **Kings' Rest 额外多专精黄金巨蛇（+24）**：5 场 × 1 Boss = **5 个拉怪**（与既有 20 场合并共 **25 场** `2139`，同时为阶段二补齐多专精样本）

---

## 2. 引擎跨副本泛化升级

在不引入任何副本硬编码前提下，仅对通用引擎增加了 4 项基础能力：
1. **无主/敌方 `Pet` 单位识别**：`boss_discovery.py` 仅排除友方玩家及友方玩家宠物，不再误过滤如 `135445` Lightning Spire 等 `type="Pet"` 且 `petOwner=null` 的敌方机械/图腾单位。
2. **多缓存目录合并发现**：`boss_timeline.py` 支持重复传入 `--cache` 参数（如同时读取 `data/wcl` 与 `data/wcl/research-v1/kings-rest-extra-2139` 分析 25 场 `2139`）。
3. **间歇分段与战斗段内循环**：支持对被转阶段间歇切开的 Boss（如 Melidrussa 两次 `Ice Bulwark`、Merektha 多次 `Burrow`）在各战斗子段内自动重建循环与统计间歇时长。
4. **治疗型 Boss 进度曲线**：当目标 Boss 出现友方 `Healing` 含生命快照（如 `2127` Avatar of Sethraliss）时，自动提取从 ~25% 升至 ~100% 的可观测治疗恢复曲线。

---

## 3. 7 个新 Boss + 25 场黄金巨蛇泛化验证总表

所有 8 组输出目录（`results/boss-2609`、`2606`、`2623`、`2124`、`2125`、`2126`、`2127`、`2139-all25`）的所有 `ref` 均通过原始 JSON 逐条回查校验：

| 副本 / Encounter | 拉怪数 | Wowhead 对照（实测/映射） | 自动识别的循环 / 阶段 / 波次与诚实边界 |
| --- | ---: | ---: | --- |
| **RLP · 2609 Melidrussa Chillworn** | 5 | `7/8` | 战斗子段内 `Hailburst` + `Chillstorm` 严格每 **24.3s** 重复；每场均检出 2 次转阶段间歇（`Awaken Whelps` / `Frost Overload`）。`Ice Bulwark` 仅见于主数据技能表，触发血线在标准 5 流中不可直接观测。 |
| **RLP · 2606 Kokia Blazehoof** | 5 | `8/8` | **5/5 场** 检出 **40.1s** 4-技能固定循环（`Ritual of Blazebinding` 满能量 40.1s 周期）；小怪 Firestorm 的 `Inferno`（~14.2s）与 `Blaze Volley`（~7.3s）按单怪独立统计。Boss 能量条不可观测。 |
| **RLP · 2623 Kyrakka and Erkhart Stormvein** | 5 | `6/6` | 双 Boss 分离建模：Erkhart 全程维持 **25.5s** 固定循环；Kyrakka 由 P1（**22.7s**）切换至 P2（**17.0s**），首次落地 `Inferno Spit` 准确标定 P2 起点（132.7–171.6s）。HP 转阶段阈值不可直接观测。 |
| **ToS · 2124 Adderis and Aspix** | 4 | `7/7` | 双 Boss 约 **51.0s** 周期（Adderis 51.0s 稳定，Aspix 1/4 场满足完整序列拟合）；`Frenzy` 在 **4/4 场** 准确标定单王阵亡后的 **20.6s** 狂暴循环。因无 `Deaths` 流，精确死亡时刻属条件推算。 |
| **ToS · 2125 Merektha** | 4 | `10/10` | 全部 10 项 Wowhead 机制均命中实证（含直接观测到 `Burrowquake`）；检出 **8 轮完整 + 4 轮截断** 6-技能战斗循环，由 **51.3–62.8s** 可变长 `Burrow` 间歇分隔。 |
| **ToS · 2126 Galvazzt** | 4 | `2/7` | 检出 `Induction` 每 **23.1s** 重复，且无主 `Pet` 单位 Lightning Spire 产生 **1,890 笔** `Galvanized` 挡线伤害。Boss 能量机制（`Consume Charge` / `Capacitance` 等）在标准 5 流无直接事件，在对照表中诚实标为 `not_observed_in_sample`（高层队伍全程挡线未放满能量）。 |
| **ToS · 2127 Avatar of Sethraliss** | 4 | `13/15` | 特殊治疗型 Boss：检出 2 轮（4/4 场）至 3 轮（3/4 场）脚本小怪波次、每场 2 次 `Consume Lifeforce` 爆发与 36 次 `Fixate` 群体引导；从 `Healing` 快照提取 Avatar 血量由 **~25%** 恢复至 **92.62%–99.58%**。 |
| **KR · 2139 The Golden Serpent（扩展至 25 场）** | 25 | `5/7 + 1 仅单位` | 新增 5 场异构阵容 `+24` 后，**25/25 场** 仍保持 100% 匹配 7-技能 **65.015s** 循环，验证了引擎对跨队伍样本的鲁棒性。 |

---

## 4. 跨副本泛化结论与已识别瓶颈

1. **泛化能力验证通过**：同一套 `boss_discovery` + `boss_cycles` + `boss_timeline` 流水线成功覆盖 **3 个副本、11 个 Boss、74 个 `+22/+24` 拉怪**，横跨 7 种不同 Boss 设计原型（单王固定循环、打断/条件漂移、三王议会+退场灵魂、双伴生转阶段、能量/HP 间歇切段、挡线无主 Pet、治疗波次型 Boss）。
2. **诚实数据边界（WCL 标准 5 流局限）**：
   - 缺少 Boss `hitPoints` / `energy` 连续采样 → HP 触发转阶段（Melidrussa、Kyrakka）与能量机制（Kokia、Galvazzt）无法直接观测触发阈值，只能通过标志性施法（如 `Inferno Spit`、`Awaken Whelps`）反推转阶段时刻。
   - 缺少 `Deaths` 流 → 双 Boss 单杀时刻（Adderis & Aspix）需借由 `Frenzy` 标志施法标定。
   - 高层干净击杀会主动规避失败惩罚机制（如 `Luster`、`Consume Charge`、`Capacitance`），在 Wowhead 对照中呈现为预期内的 `not_observed_in_sample`，证明“数据还原 + Wowhead 对照”结合是完整理解 Boss 机制的必要手段。

---

## 5. 回归验收

- `make accept` 严格通过：**150 项测试全过（0 失败、0 错误、0 跳过），3/3 条既有离线回归指纹零变动**。
- 诸王之眠既有 4 个 Boss 复跑结果与 Step 2 完全一致（仅 `2140` 中敌方图腾 `Healing Tide Totem` 现通过无主/敌方 Pet 识别被更准确归类为同拉小怪）。
