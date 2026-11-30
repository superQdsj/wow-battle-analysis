# Phase 15 独立审计报告：Boss 4 · 达萨大王（King Dazar，Encounter ID: 2143）

- **审计角色**：Agent D（独立战斗数据审计员、WoW 机制研究员、实战攻略质量审核员）
- **审计范围**：诸王之眠 +24（WoW Midnight Season 2，`gameVersion=1, logVersion=17`，2026-11）Boss 4 达萨大王（`2143`），覆盖全部 6 份攻略（`subtlety-rogue.md`、`arms-warrior.md`、`elemental-shaman.md`、`blood-death-knight.md`、`holy-paladin.md`、`five-player-team.md`）及 `role-comparison.md` 中与达萨大王相关的全部结论。
- **验证方法**：完全独立编写并运行 [`verify_dazar.py`](/Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/dazar/verify_dazar.py)（零导入原 `battle_analysis` / `phase13` / `phase14` 代码），直接解析 5 支队伍原始 WCL JSON 缓存并核验分页完整性与 revision 一致性（5/5 完整通关、分页完整、版本一致；确认 `Ysemeow@白银之手` 在 `team-01` 和 `team-03` 重复担任武器战）。所有独立重算结果与原始事件引用保存在 [`computed-stats.json`](/Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/dazar/computed-stats.json)。

---

## 一、审计统计总览

### 1.1 任务 A：原子声明事实准确性统计（[`accuracy-audit.json`](/Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/dazar/accuracy-audit.json)）

共提取并独立核验 **58 条**达萨大王原子声明（`KD-001` 至 `KD-058`）：

| 攻略文件 | 声明总数 | PASS | PARTIAL | FAIL | UNVERIFIABLE | P0 | P1 | P2 | P3 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `phase14/subtlety-rogue.md` | 11 | 3 | 4 | 4 | 0 | 1 | 2 | 5 | 0 |
| `phase14/arms-warrior.md` | 9 | 4 | 3 | 2 | 0 | 0 | 3 | 2 | 0 |
| `phase14/elemental-shaman.md` | 6 | 2 | 3 | 1 | 0 | 1 | 0 | 2 | 1 |
| `phase14/blood-death-knight.md` | 13 | 4 | 5 | 4 | 0 | 0 | 5 | 3 | 1 |
| `phase14/holy-paladin.md` | 8 | 1 | 4 | 3 | 0 | 1 | 4 | 2 | 0 |
| `phase14/five-player-team.md` | 5 | 1 | 2 | 2 | 0 | 1 | 2 | 1 | 0 |
| `phase14/role-comparison.md` | 6 | 0 | 2 | 4 | 0 | 0 | 3 | 2 | 1 |
| **合计** | **58** | **15 (25.9%)** | **23 (39.7%)** | **20 (34.5%)** | **0 (0%)** | **4** | **19** | **17** | **3** |

### 1.2 任务 B–E 统计摘要

- **机制完整性（[`mechanic-coverage.json`](/Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/dazar/mechanic-coverage.json)）**：独立建立 **12 项**达萨大王机制目录；其中 **4 项关键机制完全或几乎完全遗漏**（`Searing Gold` 29.41M/57 击、`Impaling Spear` 2.67M/9 击及 BoP 清流血、`Reban · Hunting Leap` 28.85M 在 4/6 攻略缺失、`阶段转换/共享血量与 80s 压血跳过第 2 轮 P1 Gilded`），**9 项**被标为发布前必须修复（`mustFixBeforeRelease: true`）。
- **战术合理性（[`tactical-audit.json`](/Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/dazar/tactical-audit.json)）**：审核 **8 项**核心实战建议（`P0` **3 项**、`P1` **3 项**、`P2` **2 项**）—— `UNEXECUTABLE` **2 项**（BDK 5–6 轮队每轮预开 AMS；奶骑 Blade R2/R4/R5 错误轮次外部排班）、`FLAWED` **4 项**（元素萨靠自然守护者裸吃 Quake；盗贼 R1+R3/R3+R6 斗篷；奶骑为截断 R6 强压 R1/R2 光掌；团队错位排班与整套 R6 误判）、`CONDITIONAL` **2 项**（武器战排班、BDK 灵打/死亡契约）、`EXECUTABLE` **0 项**。
- **跨攻略一致性（[`consistency-audit.json`](/Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/dazar/consistency-audit.json)）**：检出 **8 项**跨攻略矛盾（`P0` **3 项**、`P1` **3 项**、`P2` **2 项**）。
- **数据与引擎能力（[`data-gap-audit.json`](/Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/dazar/data-gap-audit.json)）**：检出 **10 项**数据与引擎缺口（`P0` **3 项**、`P1` **4 项**、`P2` **2 项**、`P3` **1 项**），其中 **7 项属于 `EXISTING_RAW_DATA`**（原始缓存中已有数据，引擎未提取或存在 Bug，无需补采 API！）。

---

## 二、最严重的 P0 / P1 核心发现（原始事件铁证）

### P0-1：隐匿唯一阵亡案例 + 引擎 `covers()` 致命 Bug（`KD-007`, `KD-CON-007`, `KD-GAP-001`）
- **原始证据**：`team-01` 敏锐盗贼（等一只七影蝶）在 **`+99.036s`** 被 `Quaking Leap` 击杀（`609,537` 伤害，`31,348` 过量致死，`1fPnAdcbGTBJk28C/11/11/damage-taken-01.json#/data/reportData/report/events/data/327`），血 DK 于 `100.37s` 战复（`61999`）。
- **真实经过**：`90.88s` 盗贼先误吃未进攻略的 **`Searing Gold`（578k）**，接续吃 `Gilded R2` 尾跳跌至 `485k/909k`（53% HP），4 秒后哪怕**提前 2.93s 开着佯攻（`buffs: "1966.157128."`）** 依然被 `Quaking Leap` 一击秒杀！
- **引擎 Bug**：因致死瞬间 WCL 在 `99.035s`（早 1ms）发出 `removebuff 1966`（`buffs-01.json#.../4233`），`battle_analysis/analyzer.py` 第 50 行先判断 `when > end` 返回 `'outside'` 丢弃了佯攻，导致攻略误报 `18/19` 且完全隐瞒了“开佯攻残血吃 Quake 也会暴毙”的救命教训！

### P0-2：元素萨满把被动 `自然守护者` 当“防猝死底线”且窗口污染虚报次数（`KD-024`, `KD-TAC-003`, `KD-GAP-003`）
- **原始证据**：`elemental-shaman.md` L16/L88 声称 `Quake 12 次自然守护者（6.35M，0 过量）提供防猝死底线`。
- **独立重算**：
  1. 真正由 `Quaking Leap` 触发的仅 **11 次（`5.83M`）**！第 12 次（`team-01` `92.04s`，`522,090`）发生在 `Quake R1`（`99.85s`）**之前 7.82 秒**，由 `Gilded R2` 触发，却被 `[-10s, +5s]` 治疗窗口误归给 `Quake`！
  2. **机制致命误导**：`Quaking Leap` 实测打元素萨最高 **`1,090,794`**，已超过元素萨无土元素满血上限 **`1,045,900`**（`team-03 Q2` 实测仅剩 `80,202 / 7.7% HP`！）。`自然守护者` 是**受击存活且跌破 35% 血后才触发的回血**，毫无减伤或免死效果——残血裸吃会直接被一击秒杀、根本不会触发！

### P0-3：神圣圣骑士攻略写错 `Maul + Blade` 重叠轮次为 `R2/R4/R5`（`KD-040`, `KD-TAC-004`, `KD-CON-001`）
- **原始证据**：`holy-paladin.md` L92 明确写 `Savage Maul + Blade Combo（R2/R4/R5 100% 重叠 ~8.5 秒）`，直接与 `blood-death-knight.md` L80–86（`Blade R3/R4/R5`）矛盾。
- **真实日志**：全部 5 队 `Blade R2` 发生在 **`68.5–71.0s`**，而 `Savage Maul R1` 直到 **`115.2–123.1s`** 才出现（相隔 **44–52 秒**！）。真正与 Maul 同步的永远是 **`Blade R3 / R4 / R5`**。奶骑照此攻略排班会把牺牲/壁垒误交到安全的 R2，放空致命的 R3！

### P0-4：把被 Boss 击杀截断为 0.01–2.00 秒的 `Gilded R6` 谎称为“整套 16 秒 AoE”（`KD-002`, `KD-050`, `KD-CON-002`, `KD-GAP-004`）
- **原始证据**：`five-player-team.md` L87 宣称慢队“多吃 R5 和 R6 两轮整套 16 秒 AoE”。
- **真实日志**：
  - `team-01` R6 于 `255.70s` 施放，`258.68s` 击杀（仅余 `3.0s`，跨度 **`2.00s`**，奶骑 1 次免疫，其余 4 人仅吃 **3 击**，全队总伤 `2.77M`，仅为 R5 `13.82M` 的 20%）。
  - `team-04` R6 于 `256.09s` 施放，`256.18s` 击杀（仅余 **`0.1s`**，跨度 **`0.01s`**，**全队 5 人均仅吃 1 次初始爆发、0 跳 DoT**，总伤 `2.93M`！）。
  - 且完整 `Gilded Destruction` 持续时间是 **15.00 秒**（1 次初始爆发 + 15 跳火焰 DoT = 16 次受击），**不是 16 秒**！

### P1 核心发现摘要
1. **彻底遗漏 80 秒 P1 压血跳过机制，导致全本 6 份攻略“240s 快慢队分水岭”与 R2–R4 轮次全面错位（`KD-011`, `KD-019`, `KD-042`, `KD-049`, `KD-CON-003`）**：`team-02 (229.9s)` 和 `team-05 (240.6s)` 之所以仅吃 4 轮 Gilded，是因为在 **80.0s 前压进坐骑阶段直接跳过了第 2 轮 P1 Gilded（80s）**！仅慢 1 秒的 `team-03 (241.6s)` 没压进 80s 就吃了 5 轮（`36/80/113/160/207s`）。且 `team-05` 早已吃满 **4 轮 Quaking Leap**！更致命的是：在未跳过 80s 的 5–6 轮队中，`R2(80s)` 与 `R3(113–115s)` 仅隔 **33.4–35.0 秒**，**血 DK 就算点出 40s 天赋也绝不可能每轮预开 AMS**（`KD-TAC-002` 为 `UNEXECUTABLE`，`team-03` 实测正是跳过 R2 才保住 R3/R4/R5）！
2. **彻底遗漏矮人 `石像形态（65116）` 秒清 3/15 轮 `Savage Maul` 流血 + 误将 `gapMs=-8.5s` 读成 8.5 秒重叠时长（`KD-005`, `KD-033`, `KD-047`, `KD-CON-006`）**：`Blade Combo` 全程仅 **2.4 秒**，不可能重叠 8.5 秒（`-8.5s` 是 Blade 起点距 Maul 终点的负差值！）。且在 `team-03 Maul R2`、`team-04 Maul R1`、`team-05 Maul R2` 中，血 DK 均在受击后 `0.47–0.93s` 开 `Stoneform (65116)` 瞬间清掉流血，使 Maul 变为 1 击（`0ms` 重叠），实际三重叠为 **12/15 轮**！
3. **彻底遗漏 29.41M 的 `Searing Gold`（57 击，全战第 5 大伤害源，直接诱发盗贼阵亡）与 `Impaling Spear`（9 击，最高 2.11M）及全部 4 次 `保护祝福（1022）`（`KD-020`, `KD-045`, `KD-CON-005`）**：4 次 BoP 中 3 次给武器战（`team-01 241.7s` 驱散矛流血、`team-05 183.1s` 免疫矛与 Quake 0 伤、`team-02 228.9s` 预保 Quake），1 次 `team-04 167.6s` 奶骑给坦克牺牲后**对自己开保护免疫物理转伤**（将转伤从 `941k–1.23M` 压至 `206k`！）——直接推翻 `arms-warrior.md` L107 的断言！
4. **血 DK `Blade Combo` 招架数严重少算过半（`54/100` 误报为 `24/100`）且过度归因于符文刃舞（`KD-027`, `KD-051`）**：实际 `hitType=8` 共 **54/100 斩**（其中 **44 次**有刃舞、**10 次**无刃舞靠基础招架），攻略只数了 6 整轮 0.00M（24 斩）。
5. **血 DK `灵界打击` 在 Blade 与 Maul 表格中重复统计 86 笔相同事件（占比 75.4%）（`KD-032`, `KD-GAP-003`）**，且 `死亡契约` 有效治疗范围 `0.7–0.9M` 错误（实测 **`0.21M–1.34M`**）并漏讲 30% 最大生命值治疗吸收盾副作用（`KD-031`）。
6. **WCL 百分比减伤被误标为“实吸护盾”（`KD-013`, `KD-029`, `KD-GAP-002`）**：武器战 `防御姿态 (386208)` 逐笔占比严格等于 **`15.00%`**（固定 15% 减伤），血 DK `大墓地的意志 (206967)` 为跌破 35% 血的 35% 减伤，均非护盾。
7. **`role-comparison.md` 多项数据缺口误判为“日志不可见”（`KD-052`, `KD-053`, `KD-056`, `KD-GAP-006`）**：原始缓存早已包含血 DK **白骨之盾精确层数（Blade 100/100 斩：5–12 层，中位 11）**、**符能（Blade 42/100 斩：26–125 符能）**、**武器战全程防御姿态覆盖率（7.1%–12.3%）** 与 **受击瞬间 x/y/facing 坐标**！

---

## 三、第十一节已知问题逐项独立裁定（达萨大王适用项）

| 题号 | 问题摘要 | 独立验证裁定 |
| :---: | :--- | :--- |
| **#1** | 盗贼斗篷 Gilded 16→1 跳是否证明阻止挂 DoT？ | **部分证实（7/7 完整轮支持，但需剔除截断 R6）**：7 轮完整 15s Gilded 中预开斗篷均仅产生 1 条 `hitType=0, amount=0, absorbed=0` 抵抗记录且后续 0 跳，结合斗篷 5s 抗法机制可确认阻止挂 DoT（无 debuff 流直接证据）；`team-04 R6` 因 0.1s 后击杀全队仅 1 击，不可作证据。另发现奶骑预开 **圣盾术（642）** 4 次出现同类 `hitType=10, 0 伤, 16→1 跳` 免疫！ |
| **#2** | 血 DK 预开 AMS 16→1 跳能否证明整轮免疫？ | **不可称作无条件免疫**：10/10 预开 AMS 均为 `hitType=1, amount=0, absorbed=599k–879k`——实为 AMS **100% 吸收了初始火焰爆发**从而阻止挂上 15s DoT；若护盾不足或提前破盾则 DoT 仍会挂上。 |
| **#3** | 是否存在截断/其他解释？ | **是！** 除免疫/吸收外，`team-01 R6`（3 击）与 `team-04 R6`（1 击）系 Boss 击杀截断；`team-03/04/05` 3 轮 1 击 `Savage Maul` 系矮人 `Stoneform (65116)` 秒清流血。 |
| **#5/#6** | 闪避/BoP/圣盾/斗篷/AMS 边界是否正确？ | **遗漏严重**：BoP 在达萨实测清除了 `Impaling Spear` 流血（team-01）、免疫了 `Impaling Spear + Quaking Leap`（team-05, `1303326 hitType=10`）、免疫了 `Sacrifice` 物理转伤（team-04）；圣盾术免疫 Gilded DoT（4 次）与 Quake（team-05）——攻略均遗漏或不全。 |
| **#7/#8** | 复仇之怒/光掌/AMS/星界等实测间隔是否误当真实冷却？ | **是！** 尤其把光掌跨本最短 `157.7s` 当成达萨必可 160–170s 转好（达萨实测 174.5–219.9s，基础 CD 180s），把血 DK 40s 天赋 AMS 与 60s 无天赋混淆且忽略 80s→114s 仅 34s 间隔。 |
| **#10/#11** | 是否考虑跨机制冷却消耗与补覆盖区分？ | **不足**：未考虑 80s P1 Gilded 消耗 AMS/斗篷/光掌对 P2 三重叠轮的影响；`team-01` R2 68.2s 牺牲祝福被误归给 80.0s Gilded R2。 |
| **#12** | Gilded R6（~256s）是否经历完整 16 秒伤害？ | **绝非完整！** `team-01` 仅 2.00s（3 击，2.77M），`team-04` 仅 0.01s（1 击，2.93M）；`five-player-team.md` L87 构成 P0 事实错误。 |
| **#14** | 伤害总量是否区分单场/5场、个人/全队？ | **严重混乱！** 盗贼/奶骑/团队攻略用“单场全队 36.8–63.2M”，战士/萨满/血 DK 攻略用“5 场累计个人 58–61M”，均未标明口径。 |
| **#15** | 240s 快慢队分界是否为机制规律？ | **否！** 真正机制规律是 **80s P1 压血跳过第 2 轮 P1 Gilded**（4 vs 5 轮），以及 ~231s 跳过第 4 轮 Quake（`team-02` 229.9s 跳过，而 `team-05` 240.6s 已吃到第 4 轮 Quake）。 |
| **#16** | 80ms vs 100ms 容差是否影响第 14 阶段统计？ | **是！** `team-04 Gilded R4` 在 80ms 下裂为 17 段（100ms 为 16 段），`team-04 Gilded R1` 在 80/100ms 均裂为 17 段（115ms 跨度），`team-02 Hunting Leap R5` 在 80ms 为 8 段 vs 100ms 为 5 段。 |
| **#17** | 武器战法术反射能否证明实际减伤？ | **已独立验证有效魔法减伤**：无剑在/防姿时，法反使 Gilded `raw/unmitigated` 中位比值从 `0.745–0.798` 降至 `0.526–0.620`（实降约 20% 魔法减伤，无反射伤害）；但 95/355 分母仅含开启法反的 23 轮（全 25 轮为 372 段）。 |
| **#18/#19** | 防御姿态实吸与集结呐喊归类是否正确？ | 集结呐喊正确归类为生命上限增益（12/12 覆盖 BDK Blade 证实）；但防御姿态（386208）被错误标注为“实吸”，原始比值严格等于 **15.00%** 固定减伤。 |
| **#20/#37/#38** | 拳击/风剪/心灵冰冻能否证明打断成功与 0 漏断？ | **不能直接证明**：原始缓存无 `interrupt` 成功事件，仅能确认 24 次 `Deathly Roar` 起手 0 完成施法、0 命中，加全队 37 次打断施法（风剪 16、心灵冰冻 13、拳击 6、脚踢 2）。 |
| **#21/#22/#23** | 元素萨自然守护者是否避免死亡/误作主动底线？无星界轮是否依赖特定外部？ | **严重误导（P0）**：11 次真实 Quake 触发（非 12 次）均在存活剩余 7.7%–30.6% HP 后才回血，无法防一击秒杀；无星界的 19 轮 Quake 中仅 8 轮有神圣壁垒、3 轮有土元素，其余 ~8–10 轮纯靠满血硬吃。 |
| **#26/#27/#28** | 刃舞招架归因、`hitType=8`、血盾/AMS/大墓地吸收区分？ | `Blade` 实际 `54/100` 招架（44 有刃舞、10 无刃舞），非 `24/100`；血盾/AMS/永恒脐带/冰霜护盾（3.35M 遗漏）区分正确，但 `大墓地的意志 (206967)` 2.73M 实为低血量 35% 减伤非护盾。 |
| **#29–#32** | 灵打有效率、跨窗口重复统计、平砍与资源？ | 单窗计算数值一致，但 **Blade 与 Maul 重复计入 86 笔完全相同灵打事件（75.4%）**；达萨平砍占 BDK 总伤 **40.05%** 且耗掉 **48.25M 鲜血护盾**；原始日志可还原 100/100 骨盾层数（5–12）与 42/100 符能（26–125）。 |
| **#33–#36** | 光掌、牺牲祝福、Soulcoil 证据边界？ | 光掌（31821）确仅见施法者自身 Buff；牺牲祝福（6940）5 次施法/Buff/转伤全部一致（且发现 team-04 自开 BoP 免疫物理转伤）；Soulcoil（1307578）具有逐目标、逐笔实吸证据（已独立核验）。 |
| **#39/#40** | 控制位移过度归因 & 0 施放技能判定？ | 攻略合理避免了把 0 施放驱散/图腾判定为无效，但遗漏了 `Sacred Weapon`（每场 4–6 次）、`Stoneform`（清 3 轮 Maul）及 `BoP`（4 次）。 |

---

## 四、各攻略达萨大王章节发布建议

| 攻略文件 | 达萨章节评级 | 发布阻断原因（P0/P1） |
| :--- | :---: | :--- |
| `phase14/subtlety-rogue.md` | **REVISION_REQUIRED** | 隐瞒 P0 阵亡案例（开佯攻吃 Quake 暴毙）与 `18/19` 误报；遗漏 `Searing Gold` 与 `Impaling Spear`；错误 240s 分水岭、16s 时长与 R6 截断；R1+R3 斗篷 118.2s CD 陷阱。 |
| `phase14/arms-warrior.md` | **REVISION_REQUIRED** | 防御姿态 15% 减伤误标为“实吸”；断言武器战不需保护祝福直接违背 3/4 达萨 BoP 给武器战的事实；遗漏 `Searing Gold`、`Impaling Spear` 与 80s 压血分界。 |
| `phase14/elemental-shaman.md` | **REVISION_REQUIRED** | P0 致命误导（将受击后回血的自然守护者当防秒杀底线且窗口污染虚报 12 vs 11 次）；遗漏 8 码分散、`Searing Gold`、`Impaling Spear` 与 80s 压血分界。 |
| `phase14/blood-death-knight.md` | **REVISION_REQUIRED** | Blade 招架少算过半（24/100 vs 54/100）；8.5s 重叠时长错误；Blade R4(4.73M) vs R5(5.03M) 自相矛盾与 R2 误标；遗漏石像形态清 3 轮 Maul 与 Searing Gold 面向；灵打 86 笔跨窗重复统计；5–6 轮队每轮预开 AMS 不可执行；死亡契约范围错误且漏吸收盾风险。 |
| `phase14/holy-paladin.md` | **REVISION_REQUIRED** | P0 致命轮次错误（Maul+Blade 错写 R2/R4/R5）；完全遗漏 4 次保护祝福（含自保免疫 Sac 转伤）与圣盾免疫 Gilded/Quake；误将 team-01 68.2s 坦克牺牲归给 Gilded R2；围绕截断 R6 制定 R1/R2 强压光掌策略；遗漏 team-03 光铸师自施复制机制。 |
| `phase14/five-player-team.md` | **REVISION_REQUIRED** | P0 错误宣称慢队吃“R5 和 R6 两轮整套 16 秒 AoE”；R2–R4 阶段全面错位与错误 240s 分水岭；8.5s 重叠错误；遗漏 Searing Gold、Impaling Spear、8 码分散、P1 集火 Reban、石像形态与 BoP 协同。 |

---

## 五、交付产物索引

1. [`verify_dazar.py`](/Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/dazar/verify_dazar.py) — 独立复现验证脚本
2. [`computed-stats.json`](/Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/dazar/computed-stats.json) — 完整独立重算数据与原始事件引用
3. [`accuracy-audit.json`](/Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/dazar/accuracy-audit.json) — 任务 A：58 条原子声明事实准确性审计
4. [`mechanic-coverage.json`](/Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/dazar/mechanic-coverage.json) — 任务 B：12 项机制（18 维度）+ 5 专精与团队完整性审计
5. [`tactical-audit.json`](/Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/dazar/tactical-audit.json) — 任务 C：8 项战术可执行性审计
6. [`consistency-audit.json`](/Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/dazar/consistency-audit.json) — 任务 D：8 项跨攻略矛盾审计
7. [`data-gap-audit.json`](/Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/dazar/data-gap-audit.json) — 任务 E：10 项数据与引擎能力缺口审计
8. [`audit-report.md`](/Users/xialiqun/Desktop/wow-battle-analysis/results/phase15/audit/dazar/audit-report.md) — 本报告
