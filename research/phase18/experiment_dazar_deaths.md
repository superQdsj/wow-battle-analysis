# Phase 18 Round 3：5 场达萨大王（2143）跨 Boss 离线死亡与生存边界实验报告

## 1. 实验范围与全局统计

- **数据来源**：`phase14/samples.json` 全部 5 场达萨大王（`encounterID: 2143`）离线 5 流缓存（`casts-friendlies`、`casts-enemies`、`damage-taken`、`buffs`、`healing`），严格只读、零 API 请求。
- **扫描规模**：共扫描 **3,353** 条小队成员 `DamageTaken` 事件。

| 队伍 | 报告 / Fight | 层数 | 时长 | 击杀 | 明确致死 | 保命/假死 | 普通低血量(<=10%) | 血量缺失 | 队友战复 | 漏判战复 | >=12s施法中断 |
| --- | --- | ---: | ---: | :---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| team-01 | `1fPnAdcbGTBJk28C` F11 | +24 | 258.7s | 是 | 1 | 0 | 0 | 279 | 1 | 0 | 0 |
| team-02 | `kbFvg7yYjaTh3zAr` F8 | +24 | 229.9s | 是 | 0 | 0 | 2 | 172 | 0 | 0 | 0 |
| team-03 | `jm7nPhK9VCx1y2tk` F52 | +24 | 241.6s | 是 | 0 | 0 | 6 | 182 | 0 | 0 | 0 |
| team-04 | `ZjgCNa2kAH7GLvrw` F1 | +24 | 256.2s | 是 | 0 | 0 | 1 | 226 | 0 | 0 | 0 |
| team-05 | `AF7PD3HBZJvGLxRY` F6 | +24 | 240.6s | 是 | 0 | 0 | 2 | 233 | 0 | 0 | 0 |
| **合计** | 5 场 | — | — | 5/5 | **1** | **0** | **11** | **1092** | **1** | **0** | **0** |

### 战复、假死与静默死亡交叉核查
- **队友战复**：全 5 场仅检出 **1** 次真实战复施法：`team-01` 血 DK `大面包块` 在 `+100.365s` 对敏锐盗贼 `等一只七影蝶` 施放 `61999`（Raise Ally），与 `+99.036s` 的明确致死事件精确对应（间隔 `+1.329s`）。
- **非战复同名技能排除**：全 5 场另检出 **7** 次 `46585`（Raise Dead，DK 召唤食尸鬼，`targetID=-1`），已通过技能 ID 与目标校验排除。
- **保命/假死反查**：全 5 场 `hp==1 + absorbed>0` 为 `0` 例，`hp==1` 无吸收为 `0` 例，且 `buffs`/`healing` 流中对 `Cheat Death (45181/45182)`、`Purgatory (114556/116888/123981)`、`Ardent Defender (66235)`、`Cauterize (87023/87024)`、`Guardian Spirit (47788/48153)` 的事件提及数均为 **0**。
- **静默死亡反查**：全 5 场 `mismatchedRaHp0 = 0`、`healingHp0 = 0`、`unmatchedBattleRes = 0`，`>=12s` 施法中断数为 **0**（`等一只七影蝶` 死后仅 `+2.619s` 即被战复起身并施放 `Shuriken Storm`），无任何未解释静默死亡。

---

## 2. 明确致死案例（1 例：敏锐盗贼开启佯攻后死亡深度复盘）

### team-01 · 等一只七影蝶 (Subtlety) · `t=6705716` (+99.036s) · Quaking Leap (1303327)

- **触发事件**：来源 `T'zala`，`amount=609,537`, `absorbed=2,419`, `mitigated=616,583` (48.94%), `unmitigated=1259887`, `overkill=31,348`, `HP=0/909480 (0.0%)` (`damage-taken-01.json#/data/reportData/report/events/data/327`)
- **同/近毫秒吸收拆分（`healing` 流 `type=='absorbed'`）**：`157128` Saved by the Light = **2,419** (@-6ms, `healing-01.json#/data/reportData/report/events/data/1618`)
- **事发瞬间减伤/护盾 Buff**：已分类防御 = `佯攻(1966)[snapshot+removebuff@-1ms[covers=outside]]`；已审阅支持/其他 = `Beacon of Light(53563)[unknown], Saved by the Light(157128)[snapshot+removebuff@-1ms[covers=outside]], Crimson Vial(185311)[unknown]`；未分类 Buff 数 = 16
- **同期 Boss/坐骑机制（前 5s 施法）**：T'zala:Quaking Leap(quake,cast)@-1385ms, Reban:Deathly Roar(roar,begincast)@-402ms
- **前置上下文（-15s 至 -5s 机制施法）**：Hunting Leap(hunting,cast)@-6413ms, Quaking Leap(quake,begincast)@-5394ms
- **事发后 5s 与连续性**：正伤害 0 笔（0），治疗 3 笔（有效 26,556，被吸收 0，过量 0），5s 内最高血量 62.92%（回升>=50% 耗时 3251ms），下次施法 +2.619s (Shuriken Storm)，战复 大面包块 施放 Raise Ally(61999) @+1.329s。

**前置承伤上下文 `[-15000ms, -5000ms)`**：

| 相对时刻 | 来源 | 技能 | 实伤 | 吸收 | 减免 (%) | 剩余血量 | `buffs` 快照 |
| ---: | --- | --- | ---: | ---: | ---: | --- | --- |
| -14993ms | King Dazar | Gilded Destruction (1303267) | 36,631 | 54,820 | 84,565 (48.04%) | 872,849/909,480 (95.97%) | `1966.1307578.1317581.` |
| -13992ms | King Dazar | Gilded Destruction (1303267) | 55,505 | 35,945 | 84,566 (48.04%) | 853,975/909,480 (93.9%) | `1966.157128.1307578.1317581.` |
| -12986ms | King Dazar | Gilded Destruction (1303267) | 127,252 | 33,340 | 15,424 (8.76%) | 782,228/909,480 (86.01%) | `157128.` |
| -12010ms | King Dazar | Gilded Destruction (1303267) | 142,403 | 18,189 | 15,424 (8.76%) | 767,077/909,480 (84.34%) | `` |
| -10988ms | King Dazar | Gilded Destruction (1303267) | 104,129 | 19,447 | 52,440 (29.79%) | 773,123/909,480 (85.01%) | `157128.386237.1245369.` |
| -9995ms | King Dazar | Gilded Destruction (1303267) | 79,376 | 44,200 | 52,440 (29.79%) | 816,244/909,480 (89.75%) | `157128.386237.1245369.` |
| -8992ms | King Dazar | Gilded Destruction (1303267) | 143,182 | 1,351 | 31,483 (17.89%) | 762,331/909,480 (83.82%) | `157128.386237.` |
| -8159ms | King Dazar | Searing Gold (1303374) | 576,586 | 1,535 | 125,931 (17.89%) | 247,136/909,480 (27.17%) | `157128.386237.` |
| -8002ms | King Dazar | Gilded Destruction (1303267) | 144,533 | 0 | 31,483 (17.89%) | 102,603/909,480 (11.28%) | `386237.` |
| -6999ms | King Dazar | Gilded Destruction (1303267) | 115,627 | 28,906 | 31,483 (17.89%) | 756,045/909,480 (83.13%) | `386237.` |
| -5995ms | King Dazar | Gilded Destruction (1303267) | 142,995 | 1,538 | 31,483 (17.89%) | 643,338/909,480 (70.74%) | `157128.386237.` |

**前 5 秒承伤明细 `[-5000ms, 0ms]`**：

| 相对时刻 | 来源 | 技能 | 实伤 | 吸收 | 减免 (%) | 原始伤害 | 过杀 | 剩余血量 | `buffs` 快照 |
| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| -4992ms | King Dazar | Gilded Destruction (1303267) | 113,733 | 30,800 | 31,483 (17.89%) | 176,016 | 0 | 601,152/909,480 (66.1%) | `157128.386237.` |
| -3985ms | King Dazar | Gilded Destruction (1303267) | 142,498 | 2,035 | 31,483 (17.89%) | 176,016 | 0 | 485,810/909,480 (53.42%) | `157128.386237.` |
| +0ms | T'zala | Quaking Leap (1303327) | 609,537 | 2,419 | 616,583 (48.94%) | 1,259,887 | 31,348 | 0/909,480 (0.0%) | `1966.157128.` |

**同波 Quaking Leap (1303327) 小队队友受击横向对照**：

| 相对时刻 | 玩家 (专精) | 原始伤害 | 减免 (%) | 吸收 | 实伤 | 过杀 | 剩余血量 | `buffs` 快照 |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| -842ms | 呆呆骑丶 (Holy) | 1,259,887 | 440,095 (34.93%) | 206,093 | 613,699 | 0 | 117,046/957,320 (12.23%) | `379017.432496.432607.1245369.1271383.` |
| +0ms |  **等一只七影蝶 (Subtlety)** | 1,259,887 | 616,583 (48.94%) | 2,419 | 609,537 | 31,348 | 0/909,480 (0.0%) | `1966.157128.` |
| +818ms | Gravy (Elemental) | 1,259,887 | 372,166 (29.54%) | 225,416 | 662,305 | 0 | 321,417/1,044,180 (30.78%) | `157128.355634.432496.432607.1245369.1317581.` |
| +1651ms | Ysemeow (Arms) | 1,259,887 | 492,822 (39.12%) | 176,176 | 590,889 | 0 | 408,631/999,520 (40.88%) | `157128.386208.1239002.1245369.1317581.` |

**前 5 秒与后 5 秒治疗/吸收明细**：

| 窗口 | 相对时刻 | 类型 | 来源 | 技能 | 有效量 | 过量 | 被吸收 | 血量 |
| --- | ---: | --- | --- | --- | ---: | ---: | ---: | --- |
| 前5s | -4992ms | absorbed | 等一只七影蝶 | Danger Sense (1267220) | 28,906 | 0 | 0 | — |
| 前5s | -4992ms | absorbed | 呆呆骑丶 | Saved by the Light (157128) | 1,894 | 0 | 0 | — |
| 前5s | -4731ms | heal | 等一只七影蝶 | Leech (143924) | 27,156 | 0 | 0 | 628,308/909,480 (69.08%) |
| 前5s | -3985ms | absorbed | 呆呆骑丶 | Saved by the Light (157128) | 2,035 | 0 | 0 | — |
| 前5s | -3794ms | heal | 呆呆骑丶 | Hammer and Anvil (433722) | 8,525 | 0 | 0 | 494,335/909,480 (54.35%) |
| 前5s | -3533ms | heal | 等一只七影蝶 | Leech (143924) | 19,251 | 0 | 0 | 513,586/909,480 (56.47%) |
| 前5s | -2956ms | heal | 呆呆骑丶 | Hammer and Anvil (433722) | 8,526 | 0 | 0 | 522,112/909,480 (57.41%) |
| 前5s | -2595ms | heal | 呆呆骑丶 | Beacon of Light (53652) | 21,745 | 0 | 0 | 543,857/909,480 (59.8%) |
| 前5s | -2304ms | heal | 等一只七影蝶 | Leech (143924) | 11,534 | 0 | 0 | 555,391/909,480 (61.07%) |
| 前5s | -2190ms | heal | 等一只七影蝶 | Slice and Dice (426605) | 9,095 | 0 | 0 | 564,486/909,480 (62.07%) |
| 前5s | -1087ms | heal | 等一只七影蝶 | Leech (143924) | 9,896 | 0 | 0 | 574,382/909,480 (63.15%) |
| 前5s | -801ms | heal | 呆呆骑丶 | Beacon of Light (53652) | 13,343 | 0 | 0 | 587,725/909,480 (64.62%) |
| 前5s | -788ms | heal | 呆呆骑丶 | Rune of Unleashed Fire (1263002) | 11,526 | 0 | 0 | 599,251/909,480 (65.89%) |
| 前5s | -751ms | heal | 呆呆骑丶 | Beacon of Light (53652) | 10,286 | 0 | 0 | 609,537/909,480 (67.02%) |
| 前5s | -6ms | absorbed | 呆呆骑丶 | Saved by the Light (157128) | 2,419 | 0 | 0 | — |
| 后5s | +3251ms | heal | 呆呆骑丶 | Hammer and Anvil (433722) | 17,424 | 0 | 0 | 563,111/909,480 (61.92%) |
| 后5s | +3366ms | heal | 等一只七影蝶 | Leech (143924) | 1,919 | 0 | 0 | 565,030/909,480 (62.13%) |
| 后5s | +4571ms | heal | 等一只七影蝶 | Leech (143924) | 7,213 | 0 | 0 | 572,243/909,480 (62.92%) |

- **前 5 秒玩家自身施法**：`-4495ms` Black Powder(319175) → `-3496ms` Black Powder(319175) → `-2930ms` Feint(1966) → `-2046ms` Shuriken Storm(212743) → `-2046ms` Shuriken Storm(197835) → `-152ms` Crimson Vial(185311)

- **证据等级（`confirmed_lethal_damage_and_inferred_death` / `high_offline_convergent`）**：
  - 可确认：DamageTaken 记录确凿致死伤害：T'zala 的 Quaking Leap(1303327)，amount=609,537, absorbed=2,419, mitigated=616,583 (48.94%), unmitigated=1,259,887, overkill=31,348, hitPoints=0/909480 (damage-taken-01.json#/data/reportData/report/events/data/327)；前 5 秒窗口存在多来源叠加承伤（2 个敌人来源、2 个技能，合计实伤 865,768），致死前最后观测血量仅 609,537/909,480 (67.02%)；事发瞬间伤害事件 buffs='1966.157128.'，已分类减伤/护盾 Buff：佯攻(1966)（注意：buffs 流中 佯攻(1966) removebuff@-1ms，属死亡清除光环 -1ms 边界）；事发后玩家施法中断 2.619s（下一次施法在 +2.619s：Shuriken Storm）；事发后 +1.329s 队友 大面包块 对其施放战复 Raise Ally (61999)
  - 仅可推断：玩家在此时刻实际死亡（由 overkill>0 + hitPoints==0 + -1ms 死亡清 Buff + 施法中断 + +1.329s 战复五重信号交叉推断；离线缓存不含 WCL Deaths 流）；佯攻（1966）已生效且显著降低末击伤害（mitigated=616,583 占 48.94%，为同波 4 名受击队友中最高减免率），致死系前序 Gilded Destruction 压血后未获直接抬血（仅 67.02% HP + 2,419 吸收）与 Quaking Leap 叠加所致，不能将“开减伤后死亡”误判为“减伤失效”
  - 缺流无法确认：WCL 官方 Deaths 流中的精确死亡事件时间戳、官方 death 序号与官方死因摘要；事发瞬间目标身上的全部 Debuff（离线缓存无 Debuffs 流，无法直接核验是否携带未造成瞬时伤害的易伤/减速/流血等减益）；战复施放后玩家接受复活并重新起身的精确时刻（仅能由 +2.619s 首次施法与 +3.251s 血量跳变至 61.92% 间接推断）；敏锐盗贼是否点出假死天赋（Cheat Death 31230）或假死是否处于冷却（5 场缓存无天赋树与全程冷却流，仅知本场未触发 45181/45182）

---

## 3. 普通低血量存活负面对照（全 5 场共 11 例，精选 5 例展开）

| 队伍 | 玩家 (专精) | 时刻 | 触发技能 | 实伤 / 吸收 / 减免 | 剩余血量 | 事发减伤 Buff | 后 5s 最高血量 | 下次施法 |
| --- | --- | ---: | --- | --- | --- | --- | ---: | ---: |
| team-02 | 小奈电下 (Elemental) | +64.657s | Aerial Smash (1303115) | 987,084 / 62,754 / 210,049 | 58,816/1,045,900 (5.62%) | 无已分类减伤 | 92.95% | +0.446s |
| team-02 | Warme (Blood) | +164.584s | Blade Combo (268589) | 683,283 / 707,716 / 3,350,605 | 27,688/1,700,537 (1.63%) | 牺牲祝福, 神圣壁垒 | 122.47% | +0.302s |
| team-03 | 驱夜断愁 (Subtlety) | +94.011s | Gilded Destruction (1303267) | 97,151 / 0 / 88,129 | 86,001/909,480 (9.46%) | 佯攻 | 100.0% | +0.413s |
| team-03 | 风摧雪 (Elemental) | +144.022s | Quaking Leap (1303327) | 965,698 / 62,754 / 231,435 | 80,202/1,045,900 (7.67%) | 无已分类减伤 | 100.0% | +0.773s |
| team-04 | Smalln (Holy) | +192.713s | Quaking Leap (1303327) | 870,910 / 57,601 / 331,376 | 89,110/960,020 (9.28%) | 无已分类减伤 | 100.0% | +0.176s |

### team-02 · 小奈电下 (Elemental) · `t=6106708` (+64.657s) · Aerial Smash (1303115)

- **触发事件**：来源 `King Dazar`，`amount=987,084`, `absorbed=62,754`, `mitigated=210,049` (16.67%), `unmitigated=1259887`, `overkill=0`, `HP=58816/1045900 (5.62%)` (`damage-taken-01.json#/data/reportData/report/events/data/133`)
- **同/近毫秒吸收拆分（`healing` 流 `type=='absorbed'`）**：`1241866` Glistening Radiance = **62,754** (@+0ms, `healing-01.json#/data/reportData/report/events/data/732`)
- **事发瞬间减伤/护盾 Buff**：已分类防御 = `无`；已审阅支持/其他 = `Call of the Ancestors(447244)[interval], Glistening Radiance(1241866)[unknown]`；未分类 Buff 数 = 13
- **同期 Boss/坐骑机制（前 5s 施法）**：Reban:Hunting Leap(hunting,cast)@-2646ms, King Dazar:Aerial Smash(aerial,cast)@-1638ms
- **前置上下文（-15s 至 -5s 机制施法）**：Hunting Leap(hunting,cast)@-12646ms, Deathly Roar(roar,begincast)@-6649ms, Aerial Smash(aerial,begincast)@-5635ms
- **事发后 5s 与连续性**：正伤害 0 笔（0），治疗 31 笔（有效 913,337，被吸收 0，过量 0），5s 内最高血量 92.95%（回升>=50% 耗时 18ms），下次施法 +0.446s (Chain Lightning)，战复 无。

- **证据等级（`confirmed_low_hp_survival` / `high_offline_confirmed`）**：
  - 可确认：DamageTaken 记录低血量存活：hitPoints=58,816/1,045,900 (5.62%)，overkill=0 (damage-taken-01.json#/data/reportData/report/events/data/133)；非假死特征（hitPoints > 1），事发后 5s 内获得 31 笔治疗，血量最高回升至 92.95%；事发后下一次施法间隔 0.446s，未触发战复且后续未出现致死事件
  - 仅可推断：属于高危低血量存活（负面对照），不应误报为死亡或假死
  - 缺流无法确认：无 Debuffs 流，无法核验事发时目标是否携带未造成瞬时伤害的减益（如 Savage Maul 物理易伤）

### team-02 · Warme (Blood) · `t=6206635` (+164.584s) · Blade Combo (268589)

- **触发事件**：来源 `King Dazar`，`amount=683,283`, `absorbed=707,716`, `mitigated=3,350,605` (70.66%), `unmitigated=4741604`, `overkill=0`, `HP=27688/1700537 (1.63%)` (`damage-taken-01.json#/data/reportData/report/events/data/342`)
- **同/近毫秒吸收拆分（`healing` 流 `type=='absorbed'`）**：`206967` Will of the Necropolis = **414,881** (@+0ms, `healing-01.json#/data/reportData/report/events/data/1897`)
- **事发瞬间减伤/护盾 Buff**：已分类防御 = `牺牲祝福(6940)[snapshot+snapshot_and_interval], 神圣壁垒(432496)[snapshot+snapshot_and_interval]`；已审阅支持/其他 = `Bone Shield(195181)[snapshot+snapshot_only], Hemostasis(273947)[interval], Voracious(274009)[interval], Blood-Soaked Ground(434034)[snapshot+snapshot_and_interval], Blood Debt(1310372)[interval]`；未分类 Buff 数 = 21
- **同期 Boss/坐骑机制（前 5s 施法）**：T'zala:Savage Maul(maul,begincast)@-4306ms, T'zala:Savage Maul(maul,cast)@-2308ms, King Dazar:Blade Combo(blade,begincast)@-2306ms, King Dazar:Blade Combo(blade,cast)@-803ms
- **前置上下文（-15s 至 -5s 机制施法）**：Gilded Destruction(gilded,cast)@-10293ms
- **事发后 5s 与连续性**：正伤害 4 笔（468,212），治疗 15 笔（有效 1,692,206，被吸收 279,659，过量 636,804），5s 内最高血量 122.47%（回升>=50% 耗时 302ms），下次施法 +0.302s (Death Strike)，战复 无。

- **证据等级（`confirmed_low_hp_survival` / `high_offline_confirmed`）**：
  - 可确认：DamageTaken 记录低血量存活：hitPoints=27,688/1,700,537 (1.63%)，overkill=0 (damage-taken-01.json#/data/reportData/report/events/data/342)；非假死特征（hitPoints > 1），事发后 5s 内获得 15 笔治疗，血量最高回升至 122.47%；事发后下一次施法间隔 0.302s，未触发战复且后续未出现致死事件
  - 仅可推断：属于高危低血量存活（负面对照），不应误报为死亡或假死
  - 缺流无法确认：无 Debuffs 流，无法核验事发时目标是否携带未造成瞬时伤害的减益（如 Savage Maul 物理易伤）

### team-03 · 驱夜断愁 (Subtlety) · `t=51399800` (+94.011s) · Gilded Destruction (1303267)

- **触发事件**：来源 `King Dazar`，`amount=97,151`, `absorbed=0`, `mitigated=88,129` (47.57%), `unmitigated=185280`, `overkill=0`, `HP=86001/909480 (9.46%)` (`damage-taken-01.json#/data/reportData/report/events/data/269`)
- **事发瞬间减伤/护盾 Buff**：已分类防御 = `佯攻(1966)[snapshot+snapshot_and_interval]`；已审阅支持/其他 = `Sacred Weapon(432502)[snapshot+snapshot_and_interval], Rune of Void-Tainted Shell(1287955)[snapshot+snapshot_and_interval]`；未分类 Buff 数 = 10
- **同期 Boss/坐骑机制（前 5s 施法）**：Reban:Hunting Leap(hunting,cast)@-2603ms, T'zala:Quaking Leap(quake,begincast)@-1595ms
- **前置上下文（-15s 至 -5s 机制施法）**：Gilded Destruction(gilded,cast)@-13988ms
- **事发后 5s 与连续性**：正伤害 4 笔（720,123），治疗 10 笔（有效 903,281，被吸收 0，过量 16,107），5s 内最高血量 100.0%（回升>=50% 耗时 413ms），下次施法 +0.413s (Concentrated Silvermoon Health Potion)，战复 无。

- **证据等级（`confirmed_low_hp_survival` / `high_offline_confirmed`）**：
  - 可确认：DamageTaken 记录低血量存活：hitPoints=86,001/909,480 (9.46%)，overkill=0 (damage-taken-01.json#/data/reportData/report/events/data/269)；非假死特征（hitPoints > 1），事发后 5s 内获得 10 笔治疗，血量最高回升至 100.0%；事发后下一次施法间隔 0.413s，未触发战复且后续未出现致死事件
  - 仅可推断：属于高危低血量存活（负面对照），不应误报为死亡或假死
  - 缺流无法确认：无 Debuffs 流，无法核验事发时目标是否携带未造成瞬时伤害的减益（如 Savage Maul 物理易伤）

### team-03 · 风摧雪 (Elemental) · `t=51449811` (+144.022s) · Quaking Leap (1303327)

- **触发事件**：来源 `T'zala`，`amount=965,698`, `absorbed=62,754`, `mitigated=231,435` (18.37%), `unmitigated=1259887`, `overkill=0`, `HP=80202/1045900 (7.67%)` (`damage-taken-01.json#/data/reportData/report/events/data/383`)
- **同/近毫秒吸收拆分（`healing` 流 `type=='absorbed'`）**：`1241866` Glistening Radiance = **62,754** (@+0ms, `healing-01.json#/data/reportData/report/events/data/2061`)
- **事发瞬间减伤/护盾 Buff**：已分类防御 = `无`；已审阅支持/其他 = `Call of the Ancestors(447244)[interval], Glistening Radiance(1241866)[unknown]`；未分类 Buff 数 = 10
- **同期 Boss/坐骑机制（前 5s 施法）**：T'zala:Quaking Leap(quake,begincast)@-4585ms, T'zala:Quaking Leap(quake,cast)@-587ms
- **事发后 5s 与连续性**：正伤害 0 笔（0），治疗 11 笔（有效 965,698，被吸收 0，过量 212,968），5s 内最高血量 100.0%（回升>=50% 耗时 14ms），下次施法 +0.773s (Stormkeeper)，战复 无。

- **证据等级（`confirmed_low_hp_survival` / `high_offline_confirmed`）**：
  - 可确认：DamageTaken 记录低血量存活：hitPoints=80,202/1,045,900 (7.67%)，overkill=0 (damage-taken-01.json#/data/reportData/report/events/data/383)；非假死特征（hitPoints > 1），事发后 5s 内获得 11 笔治疗，血量最高回升至 100.0%；事发后下一次施法间隔 0.773s，未触发战复且后续未出现致死事件
  - 仅可推断：属于高危低血量存活（负面对照），不应误报为死亡或假死
  - 缺流无法确认：无 Debuffs 流，无法核验事发时目标是否携带未造成瞬时伤害的减益（如 Savage Maul 物理易伤）

### team-04 · Smalln (Holy) · `t=2719286` (+192.713s) · Quaking Leap (1303327)

- **触发事件**：来源 `T'zala`，`amount=870,910`, `absorbed=57,601`, `mitigated=331,376` (26.3%), `unmitigated=1259887`, `overkill=0`, `HP=89110/960020 (9.28%)` (`damage-taken-01.json#/data/reportData/report/events/data/510`)
- **同/近毫秒吸收拆分（`healing` 流 `type=='absorbed'`）**：`1241866` Glistening Radiance = **57,601** (@+0ms, `healing-01.json#/data/reportData/report/events/data/2586`)
- **事发瞬间减伤/护盾 Buff**：已分类防御 = `无`；已审阅支持/其他 = `Infusion of Light(54149)[interval], Saved by the Light(157128)[snapshot+snapshot_and_interval], Divine Steed(276111)[interval], Sacred Weapon(432502)[snapshot+snapshot_and_interval], Divine Guidance(460822)[interval], Glistening Radiance(1241866)[unknown], Beacon of the Savior(1244893)[unknown], Beacon of the Savior(1245369)[snapshot+snapshot_and_interval], Rune of Void-Tainted Shell(1287955)[snapshot+snapshot_and_interval], Preternatural Antivenom(1305846)[unknown]`；未分类 Buff 数 = 7
- **同期 Boss/坐骑机制（前 5s 施法）**：T'zala:Quaking Leap(quake,begincast)@-4617ms, T'zala:Quaking Leap(quake,cast)@-570ms
- **事发后 5s 与连续性**：正伤害 0 笔（0），治疗 18 笔（有效 218,710，被吸收 0，过量 169,082），5s 内最高血量 100.0%（回升>=50% 耗时 115ms），下次施法 +0.176s (Holy Bulwark)，战复 无。

- **证据等级（`confirmed_low_hp_survival` / `high_offline_confirmed`）**：
  - 可确认：DamageTaken 记录低血量存活：hitPoints=89,110/960,020 (9.28%)，overkill=0 (damage-taken-01.json#/data/reportData/report/events/data/510)；非假死特征（hitPoints > 1），事发后 5s 内获得 18 笔治疗，血量最高回升至 100.0%；事发后下一次施法间隔 0.176s，未触发战复且后续未出现致死事件
  - 仅可推断：属于高危低血量存活（负面对照），不应误报为死亡或假死
  - 缺流无法确认：无 Debuffs 流，无法核验事发时目标是否携带未造成瞬时伤害的减益（如 Savage Maul 物理易伤）

---

## 4. 血量缺失对照（共 1,092 例，精选 3 类代表样本）

### 缺失原因分布（5 场合计）

| 原因分类 | 事件数 | 是否存在 `amount > 0` |
| --- | ---: | :---: |
| `missing_hp|hitType=1(normal_hit)|amt>0=False|abs>0=True` | 647 | 否 |
| `missing_hp|hitType=8(parry)|amt>0=False|abs>0=False` | 411 | 否 |
| `missing_hp|hitType=0(miss)|amt>0=False|abs>0=False` | 14 | 否 |
| `missing_hp|hitType=7(dodge)|amt>0=False|abs>0=False` | 11 | 否 |
| `missing_hp|hitType=10(immune)|amt>0=False|abs>0=False` | 9 | 否 |

> **关键发现**：全部 1,092 条缺失 `hitPoints` 的小队受击事件均为 `amount == 0`（全吸收、招架、未命中、躲闪、免疫），**正伤害事件零缺失、零 `resourceActor` 错位**，与部落议会（2140）结论完全一致。

### 3 个代表性样本

| 类别 | 队伍 | 玩家 (专精) | 时刻 | 技能 | `hitType` | `amount` | `absorbed` | `ref` |
| --- | --- | --- | ---: | --- | --- | ---: | ---: | --- |
| full_absorb | team-01 | Gravy (Elemental) | +1.578s | Seriously Sharp Seashell (1292299) | 1 (normal_hit) | 0 | 1,786 | `damage-taken-01.json#/data/reportData/report/events/data/1` |
| immune | team-01 | 呆呆骑丶 (Holy) | +255.703s | Gilded Destruction (1303267) | 10 (immune) | 0 | 0 | `damage-taken-01.json#/data/reportData/report/events/data/813` |
| parry | team-01 | 大面包块 (Blood) | +3.182s | Melee (1) | 8 (parry) | 0 | 0 | `damage-taken-01.json#/data/reportData/report/events/data/3` |

---

## 5. 实验结论与方法评估

1. **四态区分能力**：在 5 场达萨大王（2143）离线 5 流缓存（共 3,353 条小队 DamageTaken）中，明确致死（1 例）、保命/假死触发（0 例，且 buffs/healing 流中假死相关技能提及为 0 条）、普通低血量存活（11 例）与血量缺失（1092 例，其中 amount>0 为 0 例，100% 为 amount==0）四态完全可分，无交叉误判。
2. **战复与静默死亡反查**：5 场共检出 1 次指向队友的战复施法（team-01 血 DK 大面包块在 +100.365s 对敏锐贼 等一只七影蝶 施放 61999 Raise Ally），与 +99.036s 的明确致死事件精确对应（间隔 +1.329s）；另检出 7 次 46585 Raise Dead（DK 召唤食尸鬼，targetID=-1）已排除。全 5 场 unmatchedBattleRes=0、longCastGapsGe12s=0、mismatchedRaHp0=0、healingHp0=0，无任何静默死亡漏判。
3. **敏锐盗贼佯攻后死亡核心发现**：team-01 敏锐盗贼 等一只七影蝶（+99.036s）并非单笔满血秒杀，而是典型的多来源叠加承伤 + 未及时直接抬血致死：(1) 前置 -8.159s 吃 Boss 正面 Searing Gold (576,586) 与持续 Gilded Destruction 压至 11.28% HP（随后奶回 83.13%）；(2) [-5s, 0s] 内，Boss 末两跳 Gilded Destruction（-4.992s 实伤 113,733、-3.985s 实伤 142,498，此时佯攻尚未开启）将血量压至 485,810 (53.42%)；(3) 随后 3.985s 内仅靠被动吸血/道标/锤砧等恢复 123,727 至 609,537 (67.02%)，无直接爆发抬血，且 -152ms 施放的猩红之瓶（185311）未及跳出首跳；(4) -2.930s 开启的佯攻（1966）确凿覆盖了 0ms 坐骑 T'zala 的 Quaking Leap（1303327），将 1,259,887 原始伤害减免 616,583（48.94%，同波 4 名受击队友中最高减免率），但剩余 640,885（扣 2,419 圣光救赎吸收后）仍超过 609,537 当前血量，过杀 31,348（仅占最大生命值 3.45%）。严格遵守证据纪律：开佯攻后死亡绝不等于佯攻失效；满血状态下该击仅剩 29.53% 血量即可存活。
4. **WCL 死亡清光环 `-1ms` 边界发现**：本次实验发现一项对正式引擎至关重要的 WCL 日志边界行为：在致死伤害发生瞬间（t=6705716），WCL buffs 流将玩家死亡清除光环 removebuff Feint(1966) 与 removebuff Saved by the Light(157128) 记录在 t-1ms（6705715），导致现行 battle_analysis.analyzer.covers() 因 when > end 返回 'outside'；而同毫秒 DamageTaken 事件的 buffs 快照字段仍保留 '1966.157128.'。因此正式死亡分析模块在校验致死瞬间减伤覆盖时，绝不能仅依赖 buff_intervals 严格闭区间，必须联合 DamageTaken.buffs 快照并兼容死亡清光环 [-10ms, 0ms) 边界。
5. **离线 5 流充分性与 WCL V2 `Deaths` API 缺口评估**：对达萨大王 5 场缓存而言，离线 5 流（DamageTaken + Healing + Buffs + Casts-Friendlies + Casts-Enemies）已经提供了完整的死因证据链（多来源承伤、血量演变、减伤生效量化、-1ms 清光环、+1.329s 战复、+2.619s 起身施法），**无需为了核查达萨大王当前案例而补采 WCL V2 Deaths API**。但面向未来通用正式模块，仍存在与部落议会一致的三类结构性缺口：(1) 无 Deaths 流作为官方死亡真值锚点，无法 100% 排除极端非 DamageTaken 死亡（如机制瞬杀/自杀）或直接读取官方 death 序号；(2) 无 Debuffs 流，无法确认事发瞬间是否携带未造成瞬时伤害的易伤/减益（如 Savage Maul 物理易伤）；(3) 无战复接受精确时刻与天赋树信息（无法确认盗贼是否点出假死 31230 或假死是否在冷却）。结论：现阶段无需为 Phase 18 离线验证补采 API；在后续正式采集/分析架构设计中，建议将 Deaths 流作为轻量可选真值流按需接入。
