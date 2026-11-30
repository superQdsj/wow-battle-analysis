# Phase 18 Round 2：5 场部落议会（2140）离线死亡与生存边界实验报告

## 1. 实验范围与全局统计

- **数据来源**：`phase14/samples.json` 全部 5 场部落议会（`encounterID: 2140`）离线 5 流缓存（`casts-friendlies`、`casts-enemies`、`damage-taken`、`buffs`、`healing`），严格只读、零 API 请求。
- **扫描规模**：共扫描 **2,110** 条小队成员 `DamageTaken` 事件。

| 队伍 | 报告 / Fight | 层数 | 时长 | 击杀 | 明确致死 | 保命/假死 | 普通低血量(<=10%) | 血量缺失 | 队友战复 | 漏判战复 | >=12s施法中断 |
| --- | --- | ---: | ---: | :---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| team-01 | `1fPnAdcbGTBJk28C` F11 | +24 | 285.2s | 是 | 0 | 0 | 3 | 240 | 0 | 0 | 0 |
| team-02 | `kbFvg7yYjaTh3zAr` F8 | +24 | 284.7s | 是 | 1 | 1 | 2 | 123 | 1 | 0 | 0 |
| team-03 | `jm7nPhK9VCx1y2tk` F52 | +24 | 297.4s | 是 | 0 | 0 | 6 | 159 | 0 | 0 | 0 |
| team-04 | `ZjgCNa2kAH7GLvrw` F1 | +24 | 294.5s | 是 | 0 | 0 | 1 | 209 | 0 | 0 | 0 |
| team-05 | `AF7PD3HBZJvGLxRY` F6 | +24 | 291.0s | 是 | 0 | 0 | 1 | 221 | 0 | 0 | 0 |
| **合计** | 5 场 | — | — | 5/5 | **1** | **1** | **13** | **952** | **1** | **0** | **0** |

### 战复与静默死亡交叉核查
- **队友战复**：全 5 场仅检出 1 次真实战复施法：`team-02` 血 DK `Warme` 在 `+162.512s` 对武器战 `Mjtwarrior` 施放 `61999`（Raise Ally），与 `+159.471s` 的明确致死事件精确对应（间隔 `+3.041s`）。
- **非战复同名技能排除**：全 5 场另检出 3 次 `46585`（Raise Dead，DK 召唤食尸鬼，`targetID=-1`），已通过技能 ID 与目标校验排除。
- **静默死亡反查**：全 5 场 `mismatchedRaHp0 = 0`、`healingHp0 = 0`、`unmatchedBattleRes = 0`，且全 5 场 `>=12s` 施法中断数为 `0`（`Mjtwarrior` 死后仅 `+3.863s` 即被战复起身并施放 `Battle Shout`），无任何未解释静默死亡。

---

## 2. 明确致死案例（1 例）

### team-02 · Mjtwarrior (Arms) · `t=5791118` (+159.471s) · Arc Lightning (1305810)

- **触发事件**：`amount=999,540`, `absorbed=0`, `mitigated=53,852`, `unmitigated=1089865`, `overkill=36,473`, `HP=0/999540 (0.0%)` (`damage-taken-01.json#/data/reportData/report/events/data/215`)
- **事发瞬间减伤/护盾 Buff**：已分类防御 = `无`；已审阅支持/其他 = `无`；未分类 Buff 数 = 8
- **同期 Boss 机制（前 5s 施法）**：Arc Lightning(arc)@-2ms
- **前置上下文（-15s 至 -5s 机制施法）**：Whirling Axes(whirl)@-14851ms
- **事发后 5s 与连续性**：正伤害 0 笔（0），治疗 5 笔（有效 29,811，被吸收 0，过量 0），5s 内最高血量 62.98%（回升>=50% 耗时 3743ms），下次施法 +3.863s (Battle Shout)，战复 Warme 施放 Raise Ally(61999) @+3.041s。

**前 5 秒承伤明细 `[-5000ms, 0ms]`**：

| 相对时刻 | 来源 | 技能 | 实伤 | 吸收 | 过杀 | 剩余血量 |
| ---: | --- | --- | ---: | ---: | ---: | --- |
| +0ms | Zanazal the Wise | Arc Lightning (1305810) | 999,540 | 0 | 36,473 | 0/999,540 (0.0%) |

**前 5 秒与后 5 秒关键治疗/吸收明细**：

| 窗口 | 相对时刻 | 类型 | 来源 | 技能 | 有效量 | 过量 | 被吸收(治疗吸收) | 血量 |
| --- | ---: | --- | --- | --- | ---: | ---: | ---: | --- |
| 前5s | -4674ms | heal | Didada | Rune of Unleashed Fire (1263002) | 11,873 | 0 | 0 | 366,841/999,540 (36.7%) |
| 前5s | -4624ms | heal | Bbpaladin | Light of Dawn (85222) | 13,806 | 0 | 0 | 380,647/999,540 (38.08%) |
| 前5s | -4448ms | heal | 小奈电下 | Rune of Lingering (1287665) | 742 | 0 | 0 | 381,389/999,540 (38.16%) |
| 前5s | -4039ms | heal | Mjtwarrior | Second Wind (202147) | 67,769 | 0 | 0 | 449,158/999,540 (44.94%) |
| 前5s | -4039ms | heal | Mjtwarrior | Rune of Unleashed Fire (1263002) | 11,872 | 0 | 0 | 461,030/999,540 (46.12%) |
| 前5s | -3663ms | heal | Didada | Rune of Lingering (1287665) | 742 | 0 | 0 | 461,772/999,540 (46.2%) |
| 前5s | -3437ms | heal | 小奈电下 | Rune of Lingering (1287665) | 742 | 0 | 0 | 462,514/999,540 (46.27%) |
| 前5s | -3031ms | heal | Mjtwarrior | Second Wind (202147) | 67,769 | 0 | 0 | 530,283/999,540 (53.05%) |
| 前5s | -3031ms | heal | Mjtwarrior | Rune of Lingering (1287665) | 742 | 0 | 0 | 531,025/999,540 (53.13%) |
| 前5s | -2681ms | heal | Didada | Rune of Lingering (1287665) | 742 | 0 | 0 | 531,767/999,540 (53.2%) |
| 前5s | -2445ms | heal | 小奈电下 | Rune of Lingering (1287665) | 742 | 0 | 0 | 532,509/999,540 (53.28%) |
| 前5s | -2348ms | heal | Bbpaladin | Holy Light (82326) | 319,145 | 0 | 0 | 851,654/999,540 (85.2%) |
| 前5s | -2348ms | heal | Bbpaladin | Flash of Light (19750) | 147,886 | 361,358 | 0 | 999,540/999,540 (100.0%) |
| 前5s | -2027ms | heal | Mjtwarrior | Rune of Lingering (1287665) | 0 | 742 | 0 | 999,540/999,540 (100.0%) |
| 前5s | -1668ms | heal | Didada | Rune of Lingering (1287665) | 0 | 742 | 0 | 999,540/999,540 (100.0%) |
| 前5s | -1442ms | heal | 小奈电下 | Rune of Lingering (1287665) | 0 | 742 | 0 | 999,540/999,540 (100.0%) |
| 前5s | -1035ms | heal | Mjtwarrior | Rune of Lingering (1287665) | 0 | 742 | 0 | 999,540/999,540 (100.0%) |
| 前5s | -667ms | heal | Didada | Rune of Lingering (1287665) | 0 | 742 | 0 | 999,540/999,540 (100.0%) |
| 前5s | -449ms | heal | 小奈电下 | Rune of Lingering (1287665) | 0 | 742 | 0 | 999,540/999,540 (100.0%) |
| 前5s | -33ms | heal | Mjtwarrior | Rune of Lingering (1287665) | 0 | 742 | 0 | 999,540/999,540 (100.0%) |
| 后5s | +3743ms | heal | Bbpaladin | Rune of Unleashed Fire (1263002) | 11,873 | 0 | 0 | 611,596/999,540 (61.19%) |
| 后5s | +4246ms | heal | Mjtwarrior | Leech (143924) | 22 | 0 | 0 | 611,618/999,540 (61.19%) |
| 后5s | +4326ms | heal | Didada | Rune of Unleashed Fire (1263002) | 11,872 | 0 | 0 | 623,490/999,540 (62.38%) |
| 后5s | +4566ms | heal | Mjtwarrior | Fueled by Violence (383104) | 5,154 | 0 | 0 | 628,644/999,540 (62.89%) |
| 后5s | +4751ms | heal | Bbpaladin | Rune of Lingering (1287665) | 890 | 0 | 0 | 629,534/999,540 (62.98%) |

- **证据等级（`confirmed_lethal_damage_and_inferred_death` / `high_offline_convergent`）**：
  - 可确认：DamageTaken 记录确凿致死伤害：amount=999540, overkill=36473, hitPoints=0/999540 (damage-taken-01.json#/data/reportData/report/events/data/215)；事发瞬间伤害事件 buffs=''，已分类个人/团队减伤 Buff 数为 0；事发后玩家施法中断 3.863s（下一次施法在 +3.863s）；事发后 +3.041s 队友 Warme 对其施放战复 Raise Ally (61999)
  - 仅可推断：玩家在此时刻实际死亡（由 overkill>0 + hitPoints==0 + 施法中断 + 战复四重信号交叉推断；离线缓存不含 WCL Deaths 流）
  - 缺流无法确认：WCL 官方 Deaths 流中的精确死亡事件时间戳、官方 death 序号与官方死因摘要；事发瞬间目标身上的全部 Debuff（离线缓存无 Debuffs 流，无法直接核验是否带有易伤/流血等减益）；战复读条/瞬发后玩家接受复活并重新起身的精确时刻（仅能看到下一次施法时刻）

---

## 3. 保命 / 假死触发案例（1 例：血 DK 炼狱实证）

### team-02 · Warme (Blood) · `t=5781487` (+149.840s) · Melee (1)

- **触发事件**：`amount=973,400`, `absorbed=1,121,193`, `mitigated=851,297`, `unmitigated=2945890`, `overkill=0`, `HP=1/1748665 (0.0%)` (`damage-taken-01.json#/data/reportData/report/events/data/213`)
- **同毫秒吸收拆分（`healing` 流 `type=='absorbed'`）**：`206967` Will of the Necropolis = **576,027** (`healing-01.json#/data/reportData/report/events/data/1739`)；`157128` Saved by the Light = **3,142** (`healing-01.json#/data/reportData/report/events/data/1740`)；`114556` Purgatory = **542,024** (`healing-01.json#/data/reportData/report/events/data/1741`)
- **事发瞬间减伤/护盾 Buff**：已分类防御 = `Dance of Midnight(1264407)`；已审阅支持/其他 = `Dancing Rune Weapon(81256), Saved by the Light(157128), Bone Shield(195181), Voracious(274009), Blood-Soaked Ground(434034), Blood Debt(1310372)`；未分类 Buff 数 = 19
- **同期 Boss 机制（前 5s 施法）**：无配置机制施法
- **前置上下文（-15s 至 -5s 机制施法）**：Debilitating Backhand(backhand)@-9612ms, Barrel Through(barrel)@-6762ms, Whirling Axes(whirl)@-5220ms
- **事发后 5s 与连续性**：正伤害 0 笔（0），治疗 12 笔（有效 967,835，被吸收 582,118，过量 0），5s 内最高血量 55.35%（回升>=50% 耗时 4813ms），下次施法 +6.975s (Heart Strike)，战复 无。
- **后 5s `healing` 流光环事件**：removebuff Saved by the Light(157128) @+0ms, removedebuff Shroud of Purgatory(116888) @+3017ms

**前 5 秒承伤明细 `[-5000ms, 0ms]`**：

| 相对时刻 | 来源 | 技能 | 实伤 | 吸收 | 过杀 | 剩余血量 |
| ---: | --- | --- | ---: | ---: | ---: | --- |
| -511ms | Aka'ali the Conqueror | Barrel Through (1310761) | 823,594 | 1,745,418 | 0 | 941,114/1,764,708 (53.33%) |
| +0ms | Aka'ali the Conqueror | Melee (1) | 973,400 | 1,121,193 | 0 | 1/1,748,665 (0.0%) |

**前 5 秒与后 5 秒关键治疗/吸收明细**：

| 窗口 | 相对时刻 | 类型 | 来源 | 技能 | 有效量 | 过量 | 被吸收(治疗吸收) | 血量 |
| --- | ---: | --- | --- | --- | ---: | ---: | ---: | --- |
| 前5s | -4254ms | heal | Bbpaladin | Hammer and Anvil (433722) | 0 | 13,729 | 0 | 2,294,120/2,294,120 (100.0%) |
| 前5s | -3085ms | heal | Warme | Death Strike (45470) | 0 | 319,635 | 0 | 2,294,120/2,294,120 (100.0%) |
| 前5s | -1852ms | heal | Bbpaladin | Beacon of Light (53652) | 0 | 21,048 | 0 | 1,764,708/1,764,708 (100.0%) |
| 前5s | -1188ms | heal | Warme | Death Strike (45470) | 0 | 162,614 | 0 | 1,764,708/1,764,708 (100.0%) |
| 前5s | -511ms | absorbed | Warme | Will of the Necropolis (206967) | 466,800 | 0 | 0 | — |
| 前5s | -511ms | absorbed | Bbpaladin | Lesser Bulwark (1239002) | 28,818 | 0 | 0 | — |
| 前5s | -511ms | absorbed | Bbpaladin | Beacon of the Savior (1245369) | 30,768 | 0 | 0 | — |
| 前5s | -511ms | absorbed | Bbpaladin | Glistening Radiance (1241866) | 81,176 | 0 | 0 | — |
| 前5s | -511ms | absorbed | Warme | Umbilicus Eternus (391527) | 315,690 | 0 | 0 | — |
| 前5s | -511ms | absorbed | Warme | Blood Shield (77535) | 746,201 | 0 | 0 | — |
| 前5s | -511ms | absorbed | Warme | Frost Shield (207203) | 75,965 | 0 | 0 | — |
| 前5s | -233ms | heal | Warme | Vampiric Strike (434422) | 40,843 | 0 | 0 | 973,401/1,748,665 (55.67%) |
| 前5s | +0ms | absorbed | Warme | Will of the Necropolis (206967) | 576,027 | 0 | 0 | — |
| 前5s | +0ms | absorbed | Bbpaladin | Saved by the Light (157128) | 3,142 | 0 | 0 | — |
| 前5s | +0ms | absorbed | Warme | Purgatory (114556) | 542,024 | 0 | 0 | — |
| 后5s | +2322ms | heal | Bbpaladin | Holy Light (82326) | 60,481 | 0 | 582,118 | 60,482/1,748,665 (3.46%) |
| 后5s | +2352ms | heal | Bbpaladin | Hammer and Anvil (433722) | 9,275 | 0 | 0 | 69,757/1,748,665 (3.99%) |
| 后5s | +2352ms | heal | Bbpaladin | Hammer and Anvil (433722) | 18,920 | 0 | 0 | 88,677/1,748,665 (5.07%) |
| 后5s | +2352ms | heal | Bbpaladin | Rune of Unleashed Fire (1263002) | 12,103 | 0 | 0 | 100,780/1,748,665 (5.76%) |
| 后5s | +2352ms | heal | Bbpaladin | Sacred Weapon (441590) | 12,918 | 0 | 0 | 113,698/1,748,665 (6.5%) |
| 后5s | +3353ms | heal | Bbpaladin | Rune of Lingering (1287665) | 908 | 0 | 0 | 114,606/1,748,665 (6.55%) |
| 后5s | +3518ms | heal | Bbpaladin | Flash of Light (19750) | 377,654 | 0 | 0 | 492,260/1,748,665 (28.15%) |
| 后5s | +3539ms | heal | Bbpaladin | Sacred Weapon (441590) | 15,479 | 0 | 0 | 507,739/1,748,665 (29.04%) |
| 后5s | +4165ms | heal | 小奈电下 | Healing Surge (8004) | 86,969 | 0 | 0 | 594,708/1,748,665 (34.01%) |
| 后5s | +4351ms | heal | Bbpaladin | Rune of Lingering (1287665) | 865 | 0 | 0 | 595,573/1,748,665 (34.06%) |
| 后5s | +4709ms | heal | Bbpaladin | Word of Glory (85673) | 221,070 | 0 | 0 | 816,643/1,748,665 (46.7%) |
| 后5s | +4813ms | heal | Bbpaladin | Word of Glory (85673) | 151,193 | 0 | 0 | 967,836/1,748,665 (55.35%) |

- **证据等级（`confirmed_cheat_death_proc_survived` / `high_offline_confirmed`）**：
  - 可确认：DamageTaken 记录 hitPoints=1/1748665 且 absorbed=1,121,193、overkill=0 (damage-taken-01.json#/data/reportData/report/events/data/213)；同毫秒 healing 流 type=='absorbed' 明确拆分吸收来源：Will of the Necropolis(206967)=576,027, Saved by the Light(157128)=3,142, Purgatory(114556)=542,024；事发后 5s 内共收到 12 笔治疗（含治疗吸收结算），最高血量回升至 55.35%，且直至战斗结束未出现 hitPoints==0 或战复；healing 流中观测到关联光环移除：['Saved by the Light@0ms', 'Shroud of Purgatory@3017ms']
  - 仅可推断：此次为保命/假死机制（如血 DK 炼狱 Purgatory）成功触发并被奶过阈值，未转化为死亡
  - 缺流无法确认：无 Debuffs 流，无法直接查看事发前目标身上的易伤 Debuff（如 Shattered Defenses）完整持续时间与叠层；无 Deaths 流，对全战斗零死亡的最终权威背书仍依赖 DamageTaken/Healing/Casts 交叉校验

---

## 4. 普通低血量存活负面对照（全 5 场共 13 例，精选 5 例展开）

| 队伍 | 玩家 (专精) | 时刻 | 触发技能 | 实伤 / 吸收 | 剩余血量 | 事发减伤 Buff | 后 5s 最高血量 | 下次施法 |
| --- | --- | ---: | --- | --- | --- | --- | ---: | ---: |
| team-01 | 呆呆骑丶 (Holy) | +175.169s | Arc Lightning (1305810) | 912,679 / 0 | 44,641/957,320 (4.66%) | 无已分类减伤 | 86.25% | +1.124s |
| team-02 | Didada (Subtlety) | +159.471s | Arc Lightning (1305810) | 828,810 / 0 | 80,170/908,980 (8.82%) | 佯攻 | 100.0% | +1.942s |
| team-03 | Ysemeow (Arms) | +208.959s | Arc Lightning (1305810) | 974,960 / 0 | 24,560/999,520 (2.46%) | 无已分类减伤 | 80.62% | +0.277s |
| team-04 | 圣糖刺客 (Subtlety) | +286.504s | Barrel Through (1310761) | 959,021 / 63,818 | 104,626/1,063,647 (9.84%) | 暗影斗篷, 集结呐喊, 反魔法领域, Fade to Nothing | 100.0% | +0.493s |
| team-05 | 丶吮指原味鸡 (Subtlety) | +252.716s | Arc Lightning (1305810) | 882,403 / 54,568 | 27,077/909,480 (2.98%) | 无已分类减伤 | 100.0% | +0.112s |

### team-01 · 呆呆骑丶 (Holy) · `t=6366223` (+175.169s) · Arc Lightning (1305810)

- **触发事件**：`amount=912,679`, `absorbed=0`, `mitigated=124,873`, `unmitigated=1037552`, `overkill=0`, `HP=44641/957320 (4.66%)` (`damage-taken-01.json#/data/reportData/report/events/data/356`)
- **事发瞬间减伤/护盾 Buff**：已分类防御 = `无`；已审阅支持/其他 = `Infusion of Light(54149), Divine Guidance(460822), Preternatural Antivenom(1305846)`；未分类 Buff 数 = 4
- **同期 Boss 机制（前 5s 施法）**：Arc Lightning(arc)@0ms
- **前置上下文（-15s 至 -5s 机制施法）**：Arc Lightning(arc)@-7284ms
- **事发后 5s 与连续性**：正伤害 0 笔（0），治疗 21 笔（有效 781,031，被吸收 0，过量 0），5s 内最高血量 86.25%（回升>=50% 耗时 1141ms），下次施法 +1.124s (Flash of Light)，战复 无。

- **证据等级（`confirmed_low_hp_survival` / `high_offline_confirmed`）**：
  - 可确认：DamageTaken 记录低血量存活：hitPoints=44641/957320 (4.66%)，overkill=0 (damage-taken-01.json#/data/reportData/report/events/data/356)；非假死特征（hitPoints > 1），事发后 5s 内获得 21 笔治疗，血量最高回升至 86.25%；事发后下一次施法间隔 1.124s，未触发战复且后续未出现致死事件
  - 仅可推断：属于高危低血量存活（负面对照），不应误报为死亡或假死
  - 缺流无法确认：无 Debuffs 流，无法核验事发时目标是否携带未造成瞬时伤害的减益（如减速、易伤、流血初始层数）

### team-02 · Didada (Subtlety) · `t=5791118` (+159.471s) · Arc Lightning (1305810)

- **触发事件**：`amount=828,810`, `absorbed=0`, `mitigated=261,055`, `unmitigated=1089865`, `overkill=0`, `HP=80170/908980 (8.82%)` (`damage-taken-01.json#/data/reportData/report/events/data/216`)
- **事发瞬间减伤/护盾 Buff**：已分类防御 = `佯攻(1966)`；已审阅支持/其他 = `无`；未分类 Buff 数 = 9
- **同期 Boss 机制（前 5s 施法）**：Arc Lightning(arc)@-2ms
- **前置上下文（-15s 至 -5s 机制施法）**：Whirling Axes(whirl)@-14851ms
- **事发后 5s 与连续性**：正伤害 0 笔（0），治疗 19 笔（有效 828,810，被吸收 0，过量 181,662），5s 内最高血量 100.0%（回升>=50% 耗时 3717ms），下次施法 +1.942s (Backstab)，战复 无。

- **证据等级（`confirmed_low_hp_survival` / `high_offline_confirmed`）**：
  - 可确认：DamageTaken 记录低血量存活：hitPoints=80170/908980 (8.82%)，overkill=0 (damage-taken-01.json#/data/reportData/report/events/data/216)；非假死特征（hitPoints > 1），事发后 5s 内获得 19 笔治疗，血量最高回升至 100.0%；事发后下一次施法间隔 1.942s，未触发战复且后续未出现致死事件
  - 仅可推断：属于高危低血量存活（负面对照），不应误报为死亡或假死
  - 缺流无法确认：无 Debuffs 流，无法核验事发时目标是否携带未造成瞬时伤害的减益（如减速、易伤、流血初始层数）

### team-03 · Ysemeow (Arms) · `t=51088649` (+208.959s) · Arc Lightning (1305810)

- **触发事件**：`amount=974,960`, `absorbed=0`, `mitigated=62,592`, `unmitigated=1037552`, `overkill=0`, `HP=24560/999520 (2.46%)` (`damage-taken-01.json#/data/reportData/report/events/data/335`)
- **事发瞬间减伤/护盾 Buff**：已分类防御 = `无`；已审阅支持/其他 = `无`；未分类 Buff 数 = 16
- **同期 Boss 机制（前 5s 施法）**：Arc Lightning(arc)@0ms
- **前置上下文（-15s 至 -5s 机制施法）**：Arc Lightning(arc)@-13355ms, Barrel Through(barrel)@-11523ms, Disruption(disruption)@-7503ms
- **事发后 5s 与连续性**：正伤害 0 笔（0），治疗 14 笔（有效 781,264，被吸收 0，过量 0），5s 内最高血量 80.62%（回升>=50% 耗时 3333ms），下次施法 +0.277s (Impending Victory)，战复 无。
- **后 5s `healing` 流光环事件**：removebuff Second Wind(458245) @+1011ms

- **证据等级（`confirmed_low_hp_survival` / `high_offline_confirmed`）**：
  - 可确认：DamageTaken 记录低血量存活：hitPoints=24560/999520 (2.46%)，overkill=0 (damage-taken-01.json#/data/reportData/report/events/data/335)；非假死特征（hitPoints > 1），事发后 5s 内获得 14 笔治疗，血量最高回升至 80.62%；事发后下一次施法间隔 0.277s，未触发战复且后续未出现致死事件
  - 仅可推断：属于高危低血量存活（负面对照），不应误报为死亡或假死
  - 缺流无法确认：无 Debuffs 流，无法核验事发时目标是否携带未造成瞬时伤害的减益（如减速、易伤、流血初始层数）

### team-04 · 圣糖刺客 (Subtlety) · `t=2386977` (+286.504s) · Barrel Through (1310761)

- **触发事件**：`amount=959,021`, `absorbed=63,818`, `mitigated=378,419`, `unmitigated=1401258`, `overkill=0`, `HP=104626/1063647 (9.84%)` (`damage-taken-01.json#/data/reportData/report/events/data/450`)
- **同毫秒吸收拆分（`healing` 流 `type=='absorbed'`）**：`1241866` Glistening Radiance = **63,818** (`healing-01.json#/data/reportData/report/events/data/2958`)
- **事发瞬间减伤/护盾 Buff**：已分类防御 = `暗影斗篷(31224), 集结呐喊(97463), 反魔法领域(145629), Fade to Nothing(386237)`；已审阅支持/其他 = `Glistening Radiance(1241866)`；未分类 Buff 数 = 14
- **同期 Boss 机制（前 5s 施法）**：无配置机制施法
- **前置上下文（-15s 至 -5s 机制施法）**：Arc Lightning(arc)@-6474ms, Barrel Through(barrel)@-6267ms
- **事发后 5s 与连续性**：正伤害 0 笔（0），治疗 24 笔（有效 959,021，被吸收 0，过量 92,464），5s 内最高血量 100.0%（回升>=50% 耗时 1293ms），下次施法 +0.493s (Shadowstrike)，战复 无。
- **后 5s `healing` 流光环事件**：removebuff Glistening Radiance(1241866) @+0ms

- **证据等级（`confirmed_low_hp_survival` / `high_offline_confirmed`）**：
  - 可确认：DamageTaken 记录低血量存活：hitPoints=104626/1063647 (9.84%)，overkill=0 (damage-taken-01.json#/data/reportData/report/events/data/450)；非假死特征（hitPoints > 1），事发后 5s 内获得 24 笔治疗，血量最高回升至 100.0%；事发后下一次施法间隔 0.493s，未触发战复且后续未出现致死事件
  - 仅可推断：属于高危低血量存活（负面对照），不应误报为死亡或假死
  - 缺流无法确认：无 Debuffs 流，无法核验事发时目标是否携带未造成瞬时伤害的减益（如减速、易伤、流血初始层数）

### team-05 · 丶吮指原味鸡 (Subtlety) · `t=2617057` (+252.716s) · Arc Lightning (1305810)

- **触发事件**：`amount=882,403`, `absorbed=54,568`, `mitigated=100,581`, `unmitigated=1037552`, `overkill=0`, `HP=27077/909480 (2.98%)` (`damage-taken-01.json#/data/reportData/report/events/data/441`)
- **同毫秒吸收拆分（`healing` 流 `type=='absorbed'`）**：`1241866` Glistening Radiance = **54,568** (`healing-01.json#/data/reportData/report/events/data/2796`)
- **事发瞬间减伤/护盾 Buff**：已分类防御 = `无`；已审阅支持/其他 = `Glistening Radiance(1241866), Voracious Heart of Ula'tek(1297761)`；未分类 Buff 数 = 12
- **同期 Boss 机制（前 5s 施法）**：Arc Lightning(arc)@-1ms
- **前置上下文（-15s 至 -5s 机制施法）**：Arc Lightning(arc)@-14597ms, Call of the Elements(totems)@-7007ms
- **事发后 5s 与连续性**：正伤害 0 笔（0），治疗 20 笔（有效 882,403，被吸收 0，过量 356,851），5s 内最高血量 100.0%（回升>=50% 耗时 823ms），下次施法 +0.112s (Backstab)，战复 无。
- **后 5s `healing` 流光环事件**：removebuff Glistening Radiance(1241866) @+0ms

- **证据等级（`confirmed_low_hp_survival` / `high_offline_confirmed`）**：
  - 可确认：DamageTaken 记录低血量存活：hitPoints=27077/909480 (2.98%)，overkill=0 (damage-taken-01.json#/data/reportData/report/events/data/441)；非假死特征（hitPoints > 1），事发后 5s 内获得 20 笔治疗，血量最高回升至 100.0%；事发后下一次施法间隔 0.112s，未触发战复且后续未出现致死事件
  - 仅可推断：属于高危低血量存活（负面对照），不应误报为死亡或假死
  - 缺流无法确认：无 Debuffs 流，无法核验事发时目标是否携带未造成瞬时伤害的减益（如减速、易伤、流血初始层数）

---

## 5. 血量缺失对照（共 952 例，精选 3 类代表样本）

### 缺失原因分布（5 场合计）

| 原因分类 | 事件数 | 是否存在 `amount > 0` |
| --- | ---: | :---: |
| `missing_hp|hitType=8(parry)|amt>0=False|abs>0=False` | 501 | 否 |
| `missing_hp|hitType=1(normal_hit)|amt>0=False|abs>0=True` | 384 | 否 |
| `missing_hp|hitType=10(immune)|amt>0=False|abs>0=False` | 29 | 否 |
| `missing_hp|hitType=7(dodge)|amt>0=False|abs>0=False` | 19 | 否 |
| `missing_hp|hitType=0(miss)|amt>0=False|abs>0=False` | 19 | 否 |

> **关键发现**：全部 952 条缺失 `hitPoints` 的小队受击事件均为 `amount == 0`（全吸收 384、招架 501、免疫 29、躲闪 19、未命中 19），**没有任何一笔正伤害事件缺失受击者血量或出现 `resourceActor` 错位**。

### 3 个代表性样本

| 类别 | 队伍 | 玩家 (专精) | 时刻 | 技能 | `hitType` | `amount` | `absorbed` | `ref` |
| --- | --- | --- | ---: | --- | --- | ---: | ---: | --- |
| full_absorb | team-01 | 呆呆骑丶 (Holy) | +15.611s | Bloodthirsty Axe (1301851) | 1 (normal_hit) | 0 | 183,774 | `damage-taken-01.json#/data/reportData/report/events/data/20` |
| immune | team-01 | Gravy (Elemental) | +216.980s | Barrel Through (266951) | 10 (immune) | 0 | 0 | `damage-taken-01.json#/data/reportData/report/events/data/406` |
| parry | team-01 | 大面包块 (Blood) | +3.680s | Melee (1) | 8 (parry) | 0 | 0 | `damage-taken-01.json#/data/reportData/report/events/data/1` |

---

## 6. 实验结论与方法评估

1. **四态区分能力**：在 5 场部落议会离线 5 流缓存中，明确致死（1 例）、保命/假死触发（1 例）、普通低血量存活（13 例）与血量缺失（952 例，全部为 amount==0 的全吸收/招架/躲闪/未命中/免疫）四态完全可分，无交叉误判。
2. **战复与漏判校验**：5 场共检出 1 次指向队友的战复施法（team-02 血 DK Warme 在 +162.512s 对武器战 Mjtwarrior 施放 61999 Raise Ally），与 +159.471s 的明确致死事件精准对应（+3.041s）；另见 3 次 46585 Raise Dead（召唤食尸鬼，targetID=-1）已排除。全 5 场无“有战复但无致死伤害”的漏判（unmatchedBattleRes=0），且全 5 场无任何 >=12s 的施法中断（longCastGapsGe12s=0；Mjtwarrior 死后仅 +3.863s 即战复起身施放 Battle Shout）。
3. **±5 秒窗口评估**：前 5 秒窗口足以捕捉瞬发秒杀（Arc Lightning）和直接致死连击（如 Warme -511ms 吃 Barrel Through + 0ms 吃 Melee 触发炼狱），但在坦克保命与分摊案例中，关键前置机制施法落在 -15s 至 -5s 区间（如 Warme 的 Debilitating Backhand @-9612ms、Barrel Through 预告 @-6762ms；team-04 圣糖刺客的 Barrel Through 预告 @-6267ms）。后 5 秒窗口足以覆盖本次快速战复起身（Mjtwarrior +3.041s 战复、+3.863s 下次施法）、炼狱结算（Warme +2.322s 吃 Holy Light 消 582,118 治疗吸收、+3.017s 消 Shroud of Purgatory、+4.813s 回血至 55.35%）与 5 例低血量抬血（均在 0.8s~3.7s 内回升至 >=50%），但 Warme 的下一次施法（Heart Strike）发生在 +6.975s，且实战中普通队伍战复等待常超过 5s。建议主分析窗口保留 [-5s, +5s]，并固定附带 [-15s, -5s) 前置机制上下文与直至下次施法/回血>=50%的动态后置跟踪。
4. **离线 5 流充分性与 WCL API 缺口**：离线 5 流对‘直接伤害致死/假死/低血量/缺血量’已高度有效，但仍存在三项无法仅靠离线 5 流闭环的证据缺口：(1) 无官方 WCL Deaths 流，无法 100% 排除极端非 DamageTaken 死亡（如机制瞬杀/自杀/无 overkill 边界）或获取官方死亡时间戳与序号；(2) 无 Debuffs 流，无法确认事发瞬间目标身上的易伤/破甲/流血等减益（例如 Debilitating Backhand 的 Shattered Defenses 是否仍在 Warme 身上导致 294 万原始平砍）；(3) 无法直接获取战复接受时刻（Mjtwarrior 仅能由 +3.743s 血量跳变至 61.19% 与 +3.863s Battle Shout 间接推断）。因此后续若要构建正式通用死亡分析模块，建议在采集层按需补充 Deaths 流作为死亡真值锚点，并评估是否补充 Debuffs 流。
