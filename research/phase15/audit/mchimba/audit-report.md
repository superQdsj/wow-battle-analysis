# Phase 15 独立审计报告：Boss 2 殓尸者姆沁巴（Mchimba the Embalmer, Encounter ID: 2142）

- **审计角色**：Agent B（独立战斗数据审计员、机制研究员与实战攻略质量审核员）
- **审计范围**：全部六份第十四阶段攻略（[subtlety-rogue.md](file:///Users/xialiqun/Desktop/wow-battle-analysis/phase14/subtlety-rogue.md)、[arms-warrior.md](file:///Users/xialiqun/Desktop/wow-battle-analysis/phase14/arms-warrior.md)、[elemental-shaman.md](file:///Users/xialiqun/Desktop/wow-battle-analysis/phase14/elemental-shaman.md)、[blood-death-knight.md](file:///Users/xialiqun/Desktop/wow-battle-analysis/phase14/blood-death-knight.md)、[holy-paladin.md](file:///Users/xialiqun/Desktop/wow-battle-analysis/phase14/holy-paladin.md)、[five-player-team.md](file:///Users/xialiqun/Desktop/wow-battle-analysis/phase14/five-player-team.md)）及 [role-comparison.md](file:///Users/xialiqun/Desktop/wow-battle-analysis/phase14/role-comparison.md) 中所有涉及姆沁巴（2142）的声明与战术。
- **独立验证脚本与产物**：
  - 独立验证脚本：[verify_mchimba.py](file:///Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/mchimba/verify_mchimba.py)（不调用任何项目引擎函数，直接解析 5 场原始 WCL JSON，退出码 0）
  - 完整计算统计：[computed-stats.json](file:///Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/mchimba/computed-stats.json)
  - 事实准确性审计：[accuracy-audit.json](file:///Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/mchimba/accuracy-audit.json)
  - 机制完整性审计：[mechanic-coverage.json](file:///Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/mchimba/mechanic-coverage.json)
  - 战术合理性审计：[tactical-audit.json](file:///Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/mchimba/tactical-audit.json)
  - 跨攻略一致性审计：[consistency-audit.json](file:///Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/mchimba/consistency-audit.json)
  - 数据与引擎能力审计：[data-gap-audit.json](file:///Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/mchimba/data-gap-audit.json)

---

## 一、审计数据概览与版本边界

- **样本质量核验**：5 场均为 +24 完整击杀（`kill=true`）、分页完整（`buffs` 仅 `team-02` / `team-04` 含 2 页且末页 `nextPageTimestamp=null`，其余流均单页完整）、游戏版本一致（`gameVersion=1, logVersion=17`，WoW **Midnight Season 2**，Nov 2026；无法确认客户端精确 build 号）。
- **重复样本玩家**：武器战士 `Ysemeow@白银之手` 同时出现在 `team-01` 和 `team-03`（占 2/5 样本），在姆沁巴造成显著统计倾斜——例如全本姆沁巴武器战 `16` 次 `拳击` 中有 **`15` 次（93.8%）来自这同一名玩家**，另 3 名独立武器战合计仅施放 1 次！
- **声明审计总计（58 条原子声明，`MC-001`–`MC-058`）**：
  - **`PASS`**：17 条（29.3%）
  - **`PARTIAL`**：28 条（48.3%）
  - **`FAIL`**：12 条（20.7%）
  - **`UNVERIFIABLE`**：1 条（1.7%）
- **按严重度分布（声明 + 战术 + 一致性 + 数据缺口）**：
  - **准确度声明（58 条）**：`P0` 3 条、`P1` 12 条、`P2` 23 条、`P3` 5 条、`NONE` 15 条
  - **战术建议（10 项）**：`P0` 3 项、`P1` 5 项、`P2` 1 项、`P3` 1 项
  - **跨攻略矛盾（10 项）**：`P0` 2 项、`P1` 5 项、`P2` 3 项
  - **数据与引擎缺口（13 项）**：`P0` 3 项、`P1` 4 项、`P2` 4 项、`P3` 2 项

---

## 二、最严重的 P0 / P1 问题清单（发布阻断项）

### P0-1：引擎盲区导致六份攻略集体遗漏 `Drain Fluids` 首跳后“消点名”核心高层逃课战术，敏锐贼攻略结论完全相反
- **涉及声明 / 冲突**：`MC-009`, `MC-014`, `MC-TAC-001`, `MC-CON-007`, `MC-GAP-001`
- **原始证据**：全部 37 轮 `Drain Fluids`（267618）中，有 **13 轮仅造成 1 跳伤害**（正常为 4 跳 6.0s），其中 **12 轮源于玩家在首跳后主动消点名**（第 13 轮为 `team-03 R8` 战斗结束前 635ms 截断）：
  - **敏锐盗贼 `消失（1856）` 5 次（4/5 队）**：`team-01 R1/R7`、`team-03 R3`、`team-04 R3`、`team-05 R3`（`team-01 R7` 血量仅 64.3%、`team-03 R3` 仅 77.7%，证实消失直接中断引导）。
  - **敏锐盗贼 `暗影斗篷（31224）` 3 次（3/5 队）**：`team-01 R2 (+752ms)`、`team-04 R4 (+1,451ms)`、`team-05 R2 (+975ms)`！
  - **暗夜精灵武器战 `影遁（58984）` 3 次（3/3 暗夜战）**：`team-01 R5 (+666ms)`、`team-03 R1 (+581ms)`、`team-05 R7 (+542ms，血量始终 ≤46.9% 未超 90%，100% 独立证实影遁直接中断 Drain Fluids！)`。
  - **神圣圣骑士 `圣盾术（642）` 1 次**：`team-03 R2 (+583ms，血量停留在 62.6–63.5%，100% 独立证实无敌直接中断 Drain Fluids！)`。
- **为什么攻略全错**：`analyzer.py` 仅在 Buff 区间**覆盖到伤害命中**时才关联施法；上述技能在首跳后施放并**取消了第 2–4 跳**，导致 Buff 内“0 命中”，被引擎静默丢弃！敏锐贼攻略因此得出完全错误的结论（`无需交暗影斗篷，5 队实测均未在 Mchimba 依赖斗篷`），且把 `team-01/05 R4`（恰恰是消失+斗篷双 CD 时被迫硬吃 4 跳，且实际交的是佯攻+闪避而非猩红之瓶）写成常规打法。

### P0-2：将 `Explosive Acids（1312143）` 错误混入 `Drain Fluids（267618）`，导致血 DK 攻略错误归因、敏锐/团队攻略虚报单跳伤害、全本漏写酸液躲避机制
- **涉及声明 / 冲突**：`MC-003`, `MC-033`, `MC-046`, `MC-TAC-002`, `MC-CON-004`, `MC-GAP-002`
- **原始证据**：
  - `blood-death-knight.md` 声称“偶发被点 `Drain Fluids`（仅 team-02 吃到 3 轮），AMS 实吸 2.76M”。**完全错误！** 5 场全部 37 轮 `Drain Fluids`（267618）中，**血 DK 被点名次数为 0/37**！
  - `team-02` 中 `Drain R2/R4/R6/R7` 真正被点 `Drain Fluids` 的全是武器战；命中血 DK 的 6 笔高额伤害全是 **`1312143`（`Explosive Acids`，每次 1.078–1.099M 自然伤）**，且第 4 轮（R7，`222.38s`，`1,099,444` 伤，AMS 100% 吸收）因超出 `6,900ms` 归窗落成未匹配事件！血 DK 实际用 AMS 在 `Explosive Acids` 吸收 **`3.86M`**（4 轮），而非在 `Drain Fluids` 吸收 `2.76M`（3 轮）。
  - `subtlety-rogue.md`（`758–1,099k`）与 `five-player-team.md`（`1.10M`）也因此把 `Explosive Acids` 的 `1,099k` 误报成 `Drain Fluids` 单跳上限（真实 `267618` 单跳上限为 **`878k`**）。
  - **全部六份攻略完全未提及 `Explosive Acids` 躲避/单吃机制！**

### P0-3：关键机制全线遗漏——`Command Constructs / Embalm`、`Burning Ground`、`Burn Corruption`（奶骑/团队/坦克漏写）、`Entomb` 的 `Struggle` 与 `Open Coffin`
- **涉及产物体**：`mechanic-coverage.json`, `MC-TAC-009`, `MC-GAP-013`, `MC-CON-008`
- **事实核验**：
  1. **`Command Constructs / Embalm（1312848）`**：6 份攻略 0 提及！虽因 5 支 +24 高手队开怪前清完构造体而 0 触发，但开荒玩家若把构造体拉进 Boss 战会直接触发重伤与控制灭团。
  2. **`Burning Ground（267874）`**：5 场全部出现（26 次施法，`team-02` 血 DK 误踩 1 跳 `783k`），6 份攻略 0 提及！连带 `Burn Corruption（267639）` 的放火与棺材通道站位管理也在全部 6 份攻略中缺失（且 `holy-paladin.md` 完全未写 `Burn Corruption`，而奶骑实际吃了 11/37 笔、`9.20M`，并列全队最高！）。
  3. **`Entomb（267702）` / `Struggle` / `Open Coffin（271290）`**：6 份攻略均未提被关者按 `Struggle` 报位置、均未提 Boss 读条 `Open Coffin`（`team-02` 实测出现 2 次 `begincast`，在开棺后中断），而 4 份攻略却围绕“奶骑被关棺”制定预案——实测 15/15 次 `Entomb` 全点 DPS（元素 7、敏锐 7、武器 1，**奶骑 0/15、血 DK 0/15**），外部资料亦确认 `Entomb` 仅点 DPS！
  4. **同拉 `Embalming Fluid · Putrid Seekers（1298104）`**：5 场 `enemyNPCs` 均出现，`team-01`（8 跳 `2.11M`，随后奶骑 `16.2s` 驱散）与 `team-02`（1 跳 `839k`）造成实伤，6 份攻略均未提。

### P1 核心问题汇总
1. **神圣圣骑士 `复仇之怒` 双覆盖统计错误 + `光环掌握` 排班自相矛盾**（`MC-040`, `MC-045`, `MC-TAC-003`, `MC-CON-002`, `MC-CON-006`）：`team-05` 第 2 次翅膀交在 `109.2s`，**晚于 `Slam R2`（102.4s）整整 6.8 秒**，因此双覆盖为 **3/5 队**而非 4/5 队；且 `holy-paladin.md` L53 建议新手在 R2 叠交 `翅膀+光掌` + R1/R3 交 `Soulcoil`，这会直接导致 R4（230–237s）光掌与饰品盾**双 CD 不可用**，与 L57“务必把光掌留给 R4”直接冲突！
2. **武器战 `防御姿态（386208）` 百分比减伤被误读为“实吸护盾”**（`MC-018`, `MC-019`, `MC-055`, `MC-GAP-003`）：所有 24 笔 `386208` `absorbed` 事件均精确等于减伤后伤害的 **`15.00%`**（如 `104,926 / 699,507 = 0.1500`），实为 WCL 将防御姿态 15% 固定全伤减免记入 `SPELL_ABSORBED`，并非有限护盾；且武器战总则把火伤 `Burn` 与自然伤 `Drain` 错误归入“物理重击/流血”行。
3. **元素萨 `Slam` `神圣壁垒` 口径错位（5/18 vs 7/18 `1.81M`）+ `自然守护者` 跨机制误归因**（`MC-028`, `MC-TAC-006`, `MC-GAP-004`, `MC-GAP-005`）：`1.81M` 实际来自 **7/18 轮** `432607` 护盾实吸（`team-03 R3` 与 `team-05 R2` 中 `432496` Buff 已结束但 `432607` 盾仍在）；6 次 `自然守护者` 中有 **2 次（`team-02 R3` -8.72s、`team-04 R4` -8.68s）是由 8.7 秒前的 `Burn Corruption` 触发**，落入 Slam `[-10s,+5s]` 窗口造成误归因——且实战中这反而意味着 `自然守护者` 进入 45s 内置 CD，**Slam 落地时无法再次救命！**
4. **快慢队 `236.5s` 分水岭过拟合 + 末轮截断忽略 + `team-05` 虚报 `Drain R8`**（`MC-012`, `MC-045`, `MC-049`, `MC-CON-003`）：`Slam R4` 实际时间跨度 `229.93s`（team-03）至 `237.19s`（team-05，倒地前 `930ms`），`team-02`（236.43s）则在 `235.67s` 读条中击杀 Boss；`team-05` 根本**没有第 8 轮 Drain**（仅 7 轮），而 `team-03 Drain R8` 仅存在 `635ms` 即被击杀截断。
5. **`role-comparison.md` 误判已有原始数据为“完全不可见”**（`MC-053`, `MC-057`, `MC-GAP-006`, `MC-GAP-007`）：原始 JSON 中已明确存在血 DK **`白骨之盾`（195181）叠层事件（364 笔）**、**`classResources`（符能）**、**`hitPoints/maxHitPoints`**、**`x/y` 坐标**、**武器战全程防御姿态覆盖率（0%–14.2%）**以及证明 `光环掌握` 队友减伤效果的 **`mitigated/unmitigatedAmount`**！同时血 DK 在姆沁巴的近战平砍占比高达 **`85.29%`**（远高于全本均值 `54.8%`），且 `鲜血护盾` 的 `67.10M` 吸收 100% 消耗在平砍上。

---

## 三、第十一节所有适用已知问题逐项核查结论（姆沁巴 2142）

| 编号 | 问题摘要 | 姆沁巴（2142）实测结论 |
| :---: | :--- | :--- |
| **#6** | 保护/无敌/斗篷/AMS 免疫边界 | 斗篷（3x）、消失（5x）、影遁（3x）、圣盾术（1x）均在姆沁巴实测取消 `Drain Fluids` 后 3 跳；AMS 吸收 `Slam`（1.71M）与 `Explosive Acids`（3.86M，非 Drain）；保护祝福 0 次（全法伤适用性正确）。 |
| **#7** | 复仇之怒 90–95s 能否支撑固定排班 | 姆沁巴实测间隔 `91.2–107.5s`（中位 `95.1s`）。仅在点出减 CD 天赋（≤95s）且开场 1–5s 交出时，才能在 `Slam R2`（98–104s）转好；`team-05`（间隔 `105.8s`）即错过了 `Slam R2`！必须标明天赋前提。 |
| **#8** | 实测施法间隔是否被误当真实冷却 | 姆沁巴中 `Soulcoil` 被写为“间隔 132s”（实测 129.6–140.3s）；`星界转移` 姆沁巴仅 1 组同场间隔（164.1s）；`吸血鬼` 中位 `29.1s`、`AMS` `65.7s`（均受天赋/使用时机影响，非固定冷却）。 |
| **#10** | 减伤安排是否考虑其他机制消耗 | 多处未充分考虑：`Burn Corruption`（Slam 前 8.7s）会消耗元素萨 `自然守护者` 内置 CD；`Drain R5/R7`（Slam 前 25–26s）交 `法术反射` 紧贴 25s CD；`Slam R2` 叠交 `光掌` 直接导致 `Slam R4` 无光掌。 |
| **#11** | 首次减伤与补覆盖施法是否区分 | `Drain` 首跳后补开（如战士防姿/剑在人在、元素星界）基本标注 `+relMs`；但 `team-03 R3 / team-05 R2` 延续的 `Holy Bulwark` 护盾（432607）与新施放未区分。 |
| **#13** | 末轮机制是否存在截断 | **存在！** `team-03 Drain R8`（236.23s）在 635ms 后被击杀截断（仅 1 跳）；`team-05 Slam R4`（237.19s）在 930ms 后 Boss 倒地（无后续木乃伊期）；`team-02 Slam R4`（235.67s）读条中被击杀；`team-04 Burn R8` 读条中被击杀。 |
| **#14** | 伤害总量单位是否清晰区分 | 存在混用：`holy-paladin.md` L44 写 `1.13–1.18M/人`（实为单人最高，非人均，全队每轮 3.88–4.87M）；`five-player-team.md` L44 写 `全队瞬发 1.13–1.18M` 语义模糊；各专精累计总伤未注明“5 场累计”。 |
| **#15** | `236.5s` 快慢队分界是否可推广 | **否！** 仅为 `team-02`（236.43s）与 `team-03`（236.87s）击杀时间中点；真实 `Slam R4` 施法时间本身在 `229.9–237.2s` 之间浮动超过 7 秒。 |
| **#16** | 80ms vs 100ms 伤害分段容差影响 | 经独立重算，姆沁巴全部 18 轮 `Slam` 与 37 轮 `Drain` 在 80ms 与 100ms 容差下**脉冲切分差异均为 0**（无影响）。 |
| **#17** | 法术反射是否证实实际魔法减伤 | **已从原始数据证实！** 武器战在 `Slam`（18/18）平均减伤率 `40.75%`（同期无个人减伤元素萨 `27.15%`），在 `Drain R5/R7` 覆盖跳减伤率 `27–37%` vs 未覆盖第 4 跳 `17.2%`——证实 20% 魔法减伤生效（非反射 Boss 技能）。 |
| **#18** | 防御姿态 `386208` 实吸是否正确解释 | **错误！** WCL 将防御姿态 15% 全伤百分比减免记为 `absorbed` 事件（实测每笔精确等于 `15.00%`），并非有限吸收护盾；攻略与引擎均误称为“实吸”。 |
| **#20 / #37 / #38** | 0 命中读条与打断施法次数能否证明成功打断与主断 | **不能！** 5 场共 81 次 `Wretched Discharge` 起手、0 完成、0 命中，但全队打断施法共 **95 次**（心灵冰冻 35、风剪 34、拳击 16、脚踢 10），至少 **14 次打断重叠/空断**；原始缓存无 `interrupt` 成功事件，无法证实单笔归属；且武器战 16 次拳击中 15 次来自重复玩家 `Ysemeow`。 |
| **#21–23** | 元素萨自然守护者与无星界轮依赖 | 自然守护者 6 次记录中 2 次被 Burn Corruption 误归因（仅 4 次为 Slam 触发）；无星界轮依赖的 `神圣壁垒` 为 7/18 轮（1.81M），非 5/18 轮，且漏记 4 轮 `光环掌握`。 |
| **#26–28** | 血 DK 招架、`hitType=8`、护盾区分 | 姆沁巴近战平砍 911 击中 `hitType=8`（招架）占 **468 次（51.4%）**；`鲜血护盾` 在姆沁巴 100%（67.10M）吸收近战平砍、0 吸收魔法技能；`AMS` 在 `team-02` 吸收的是 `Explosive Acids`（3.86M），被误记为 `Drain Fluids`（2.76M）。 |
| **#29–32** | 血 DK 灵界打击有效率、重叠与前打价值 | `before` 12.0%（49 次）vs `after` 55.9%（23 次）数值准确，但：（1）窗口不对称（前 10s vs 后 5s）；（2）`team-02` 有 **7 笔灵打同时重叠 Slam 与 Drain/Acids 窗口**；（3）忽略姆沁巴 85.3% 近战平砍与 67.1M 鲜血护盾消耗，不能将受击前低有效治疗率简单解读为“浪费符能”。 |
| **#33** | 光环掌握是否仅见施法者 Buff | Buff 31821 确实仅见于奶骑本人（`buffs` 与 `hit['buffs']` 快照均如此），但**原始 `damage-taken` 的 `mitigated/unmitigatedAmount` 已可量化证实全队减伤生效**（元素萨无个人减伤时平均减伤从 `27.15%` 升至 `38.05%`）。 |
| **#34** | 牺牲祝福目标与转伤是否一致 | **100% 一致！** 姆沁巴 4 次 `牺牲祝福`（`team-02 R3` 战、`team-03 R7` 萨、`team-04 R7` 战、`team-05 R6` 萨）的施法目标、双方 Buff 与奶骑转伤事件（6940）完全对应。 |
| **#35–36** | 饰品群体护盾实吸与时间重叠归因 | `Soulcoil Barrier`（1307578）有逐目标、逐笔实吸证据（如元素萨 8/18 轮 `3.08M`）；但 `Holy Bulwark` 存在 Buff（432496）与实吸（432607）不匹配。 |
| **#39–40** | 位移/控制/驱散归因与 0 施放技能解释 | 血 DK 死亡之握拉木乃伊缺位移证据；元素萨 0 次 `净化灵魂/清毒图腾` 被错误关联到姆沁巴疾病（元素萨本就无法驱散疾病，需奶骑 `Cleanse`！）；奶骑 `Cleanse` 在 `team-01`（16.2s）实有施放却被漏写。 |

---

## 四、各攻略姆沁巴章节发布评估（按维度拆分）

| 攻略文件 | 数值准确性 | 机制完整性 | 职业应对完整性 | 战术合理性 | 姆沁巴维度发布建议 |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `subtlety-rogue.md` | **差**（Cloak 0 依赖假、team-05 Drain R8 假、Burn 6/7 错、Drain 1.10M 混算） | **缺**（漏 Acids/Burning Ground/Command Constructs/Struggle/Open Coffin） | **缺**（漏 Vanish 5x & Cloak 3x 消 Drain！） | **存在 P0 误导** | **`REVISION_REQUIRED`** |
| `blood-death-knight.md` | **差**（Explosive Acids 误写成 Drain Fluids 且漏第 4 轮 1.10M；未报姆沁巴 85.3% 平砍占比） | **缺**（漏 Entomb/Burn/Burning Ground/Acids/Command Constructs/Putrid Seekers） | **部分**（缺平砍期与骨盾/符能实证） | **存在 P0 误导** | **`REVISION_REQUIRED`** |
| `holy-paladin.md` | **偏低**（team-05 翅膀错算双覆盖、漏 2 队第 3 次翅膀、Slam 1.18M/人口径误导） | **缺**（漏 Burn Corruption 11 击、Acids、Burning Ground、Command Constructs、Cleanse 救场） | **缺**（漏 team-03 圣盾术消 Drain、漏圣疗、漏 Cleanse） | **存在 P1 自相矛盾**（R2 叠光掌 vs R4 留光掌） | **`REVISION_REQUIRED`** |
| `arms-warrior.md` | **中**（Slam/Drain/Burn 核心数准确，但防姿 15% 减伤误标实吸、拳击未揭重复玩家） | **缺**（漏 Acids/Burning Ground/Command Constructs/Open Coffin；误把 Burn/Drain 归物理） | **部分**（漏暗夜影遁 3/13 消 Drain！） | **需修订（P1）** | **`REVISION_REQUIRED`** |
| `elemental-shaman.md` | **偏低**（壁垒 5/18 vs 7/18 错位、自然守护者 2/6 误归因、主断排名自相矛盾） | **缺**（漏 Acids/Burning Ground/Command Constructs/自中 Entomb 按 Struggle） | **部分**（误把疾病驱散关联到萨满诅咒/毒驱散） | **需修订（P1）** | **`REVISION_REQUIRED`** |
| `five-player-team.md` | **偏低**（Drain 1.10M 混算、236.5s 过拟合、忽略 team-05 R4 截断） | **缺**（漏 Command Constructs/Acids/Burn/Burning Ground/Open Coffin/Cleanse） | **部分**（漏全队 Drain 消点名配合；主断分工矛盾） | **存在 P0/P1 缺口** | **`REVISION_REQUIRED`** |
| `role-comparison.md` | **偏低**（误称骨盾/符能/防姿覆盖/坐标不可见；防姿误标实吸） | N/A | N/A | N/A | **`REVISION_REQUIRED`** |
