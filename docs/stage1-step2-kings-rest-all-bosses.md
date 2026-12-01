# 阶段一 · Step 2：诸王之眠全部 4 个 Boss 机制还原与循环验证

> 对应计划：[docs/boss-cycle-and-defensives-plan.md](boss-cycle-and-defensives-plan.md) 阶段一 Step 2。  
> 样本范围：`data/wcl/` 全部 38 个拉怪目录（`2139` 20 场，`2142`/`2140`/`2143` 各 6 场，含 `+22`/`+24` 试点补充 `debuffs` 与 `interrupts` 页）。

---

## 1. 引擎泛化升级要点

为统一覆盖单目标、打断+召唤、多目标议会（含阵亡灵魂持续施法）与双伴生转阶段 Boss，对通用引擎做了四项泛化升级（全部保持零 Boss 硬编码、不触碰既有冻结基线）：

1. **排程技能 vs 条件/扰动技能分离**：在保留全量发现与时间轴的同时，循环识别只对排程技能（`scheduled: true`）建模，并自动测算条件施法（如 `271290` Open Coffin）对后续循环槽位造成的精确漂移（`conditionalDrifts`）。
2. **多阶段 / 多 Boss 自动分段（Phase Segmentation）**：依据 Boss NPC 首次施法激活自动切分阶段，并将各阶段时间轴重零点至 `T_phase`；同时在多目标议会中自动分离“当前活跃 Boss”与“已退场 Boss 灵魂背景施法”。
3. **补充 `interrupts` / `debuffs` 自动匹配与施法关联**：`--include-supplementary` 自动按报告/战斗/时间窗挂接 `debuffs` 与 `interrupts` 补充页，将每次打断精确关联到被断的 `begincast`（48/48 全量关联，0 条孤立）。
4. **多 ID 家族锚定**：正确处理同一技能的“瞬发预告 + 读条起手 + 结算伤害 + Debuff”多 ID 组合（如 Reban `Hunting Leap` 的 `269231` 瞬发预告 + `269232` 读条起手 + `1303039` Debuff）。

---

## 2. 诸王之眠 4 Boss 验证总表

复现命令（4 场均可在离线状态重复运行并输出逐字节一致结果）：

```sh
python3 -m battle_analysis.boss_timeline --encounter 2139 --include-supplementary --output results/boss-2139
python3 -m battle_analysis.boss_timeline --encounter 2142 --include-supplementary --output results/boss-2142
python3 -m battle_analysis.boss_timeline --encounter 2140 --include-supplementary --output results/boss-2140
python3 -m battle_analysis.boss_timeline --encounter 2143 --include-supplementary --output results/boss-2143
```

| Encounter | 机制原型 | 样本数 | Wowhead 对照覆盖 | 打断关联 | 检出循环 / 阶段结构 |
| --- | --- | ---: | --- | ---: | --- |
| **2139 · 黄金巨蛇** | 单 Boss 固定循环 + 召唤小怪 | 20 场 | 5 项实测、1 项仅单位元数据（Animated Gold）、1 项未触发（Luster）、2 项同拉小怪 | 0/0 | 单阶段 **65.0155s** 7-技能循环，**100.0%** 顺序匹配（20/20 场） |
| **2142 · 姆沁巴** | 单 Boss 循环 + 点名/棺材/打断小怪 + 条件漂移 | 6 场 | 10 项实测、1 项玩家侧未观测（Struggle）、1 项同拉小怪 | **29/29**（Wretched Discharge） | 单阶段 **65.6085s** 6-技能循环，**100.0%** 顺序匹配（6/6 场）；`Open Coffin` 导致中位漂移 `+4.580s` / `+2.373s` |
| **2140 · 部落议会** | 三 Boss 顺序激活 + 退场灵魂交替循环 + 图腾 | 6 场 | 11 项实测（含 3 图腾）、10 项同拉小怪 | **10/10**（Poison Nova） | 6/6 场自动检出 **Kula → Aka'ali → Zanazal** 三阶段；P2 Kula 灵魂 **20.233s** 循环；P3 双灵魂 **40.0625s** 交替循环（6/6 场） |
| **2143 · 达萨大王** | 双伴生转阶段（Reban → T'zala）+ 场地落矛 | 6 场 | 9 项实测、1 项被动链接未观测（Eternal Bond）、1 项同拉小怪 | **9/9**（Deathly Roar） | **P1（Dazar + Reban）44.011s** 7-技能循环（97.7% 匹配，6/6 场）；**P2（Dazar + T'zala）47.018s** 4-技能循环（100% 匹配，6/6 场） |

---

## 3. 各 Boss 深度发现

### 3.1 2142 · Mchimba the Embalmer（姆沁巴）

- **65.6085s 六技能大循环**（6/6 场 100% 匹配，18 轮完整 + 6 轮击杀截断）：
  - Slot 0 (`+0.0s`): `Drain Fluids`（每 **32.796s** 一次；Debuff 结束触发环境源 `267626` Desiccation）
  - Slot 1 (`+14.58s`): `Burn Corruption`（留地火 `267874` Burning Ground）
  - Slot 2 (`+24.33s`): `Awakening Slam`（每 **65.6s** 一次，约 5.7s 后刷出双 Half-Finished Mummy `273050` 读条 `267763` Wretched Discharge，试点 2 场 **29/29** 全部被打断）
  - Slot 3 (`+32.78s`): `Drain Fluids`
  - Slot 4 (`+44.95s`): `Burn Corruption`（因 Entomb 占用施法时间，Burn 间隔呈 **30.36s / 35.23s** 交替）
  - Slot 5 (`+54.66s`): `Entomb`（每 **65.6s** 一次）
- **条件扰动实证**：仅在 `kbFvg7yYjaTh3zAr-8-2142-auto` 观测到 2 次 `271290` Open Coffin（68.0s 与 205.3s），引擎自动量化其使后续同槽位周期发生中位 **+4,580 ms** 与 **+2,373 ms** 漂移；另仅在 `+22` 场开场 4ms 观测到 `1312848` Command Constructs（伴随 Interment Construct `137969`）。

### 3.2 2140 · The Council of Tribes（部落议会）

- **三阶段活跃序列**（6/6 场均为 `Kula → Aka'ali → Zanazal`，中位切阶段时点 `0s` / `72.93s` / `169.20s`）：
  - **P1 Kula**：`Whirling Axes` **15.781s**、`Severing Axe` **16.9935s**（2-技能循环 15.777s，5/6 场达标）。
  - **P2 Aka'ali**：`Barrel Through` **20.6485s**、`Debilitating Backhand` **23.070s**（Debuff `266238` Shattered Defenses 在补充页 2/6 场实证）；退场的 **Kula 灵魂**持续以 **20.233s** 周期施放 `Whirling Axes`。
  - **P3 Zanazal**：`Arc Lightning` **7.289s**、`Poison Nova` **21.871s**（试点 2 场 **10/10** 全部打断）、`Call of the Elements` **53.399s**（召唤 Explosive/Thundering/Torrent 三图腾）。由于三技能间隔互质且受召唤打断排程，Zanazal 活跃技能未形成单一短周期序列（引擎诚实报告为按单技能独立周期而非强行拟合循环）；但退场的 **Kula 灵魂 + Aka'ali 灵魂**在 6/6 场中清晰呈现 **40.0625s** 交替循环（两灵魂错开约 20s）。
- **同拉小怪剥离**：开场前 ~85s 同拉的 5 种小怪（Royal Berserker、Honored Raptor、Ghostly Brute、Spectral Shaman、Phantom Hex Priest）共 10 个技能被准确归为 `co_pulled_trash`，不干扰 Boss 阶段与循环建模。

### 3.3 2143 · King Dazar（达萨大王）

- **Phase 1（King Dazar + Reban）— 44.011s 7-技能固定循环**（6/6 场，97.7% 匹配）：
  - `+0.0s` Reban `Hunting Leap` → `+5.44s` Reban `Deathly Roar`（**9/9** 打断）→ `+6.43s` Dazar `Aerial Smash` → `+9.99s` Reban `Hunting Leap` → `+14.44s` Dazar `Blade Combo` → `+15.44s` Reban `Deathly Roar` → `+21.44s` Dazar `Gilded Destruction`
- **Phase 2（King Dazar + T'zala）— 47.018s 4-技能固定循环**（6/6 场，**100.0%** 匹配）：
  - 以 T'zala 首次 `1303324` Quaking Leap 为阶段锚点（中位 **93.029s**，区间 86.2–95.2s），重零点后 6/6 场严格遵循：
    - Slot 0 (`+0.0s`): `Quaking Leap`
    - Slot 1 (`+15.0s`): `Gilded Destruction`
    - Slot 2 (`+27.0s`): `Savage Maul`
    - Slot 3 (`+29.0s`): `Blade Combo`（与 Savage Maul 仅隔 2 秒形成经典高危坦克连招！）
- **非循环/不可观测项边界**：`Impaling Spear`（`1302945`）为周期场地落矛伤害、`Searing Gold`（`1303374`）为 Gilded Destruction 期间头前火伤，不强塞进排程循环；`Eternal Bond` 为 Dazar 与 T'zala 被动共享生命链接，标准 5 流无直接事件，在 Wowhead 对照表中诚实标为 `not_observed_in_sample`。

---

## 4. 验收结果

- `make accept` 严格通过：**111 项测试全过（0 失败、0 错误、0 跳过），3/3 条既有离线流水线回归指纹完全不变**。
- 全部 4 个 Boss 的输出目录（`results/boss-2139` / `2142` / `2140` / `2143`）重复运行逐字节一致，所有 `ref` 均通过原始 JSON 回查校验。
