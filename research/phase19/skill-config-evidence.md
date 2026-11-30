# 技能配置依据

五份缓存的 `masterData.gameVersion=1`、`logVersion=17` 是 WCL 元数据。报告标题为 Mythic+ Season 2，报告起始时间在 2026-11-25 至 2026-11-29 UTC。按报告时间、正式服赛季和 Blizzard 公告推断为 Midnight 12.1.5。缓存未保存客户端构建号及实时热修复标识。当地现有正式服安装的 `.build.info` 中 `Product=wow`、`Version=12.1.5.70961`，这里只用它交叉确认同期候选构建。以 `12.1.5.70961` 提取以下客户端 DB2 基础行。 [Blizzard 12.1.5 上线公告](https://worldofwarcraft.blizzard.com/en-us/news/24307306) · [Blizzard 11 月 24 日热修复](https://worldofwarcraft.blizzard.com/en-us/news/24307310/hotfix-16-ottobre-2026)

| 技能 | 表 | 原始行中的字段 |
| --- | --- | --- |
| 暗影斗篷 31224 | SpellCooldowns | ID 1990，DifficultyID=0，RecoveryTime=120000，CategoryRecoveryTime=0，AuraSpellID=0 |
| 暗影斗篷 31224 | SpellCategories | ID 5820，DifficultyID=0，Category=0，ChargeCategory=0 |
| 法术反射 23920 | SpellCooldowns | ID 1444，DifficultyID=0，RecoveryTime=1000，CategoryRecoveryTime=0，AuraSpellID=0 |
| 法术反射 23920 | SpellCategories | ID 4053，DifficultyID=0，ChargeCategory=1692 |
| 法术反射 23920 | SpellCategory | ID 1692，MaxCharges=1，ChargeRecoveryTime=25000 |

客户端表由 Wago Tools 导出，按 `SpellID`（恢复和映射表）及 `ID`（类别表）过滤。法术反射的 1 秒记录与 25 秒单充能恢复同时存在，25 秒才是本实验对连续使用进行比较的基线。 [SpellCooldowns CSV](https://wago.tools/db2/SpellCooldowns/csv?build=12.1.5.70961) · [SpellCategories CSV](https://wago.tools/db2/SpellCategories/csv?build=12.1.5.70961) · [SpellCategory CSV](https://wago.tools/db2/SpellCategory/csv?build=12.1.5.70961)

## 证据边界

- `RecoveryTime` 和充能类别描述客户端基础值。对某个样本套用固定间隔，还需要确认玩家的有效天赋、装备、共享类别和触发修正，且相关时段无重置、改速、漏记或额外施法。
- 五场 WCL 缓存没有 CombatantInfo、技能剩余冷却或重置流。施法、Buff、资源和汇总装等能帮助核对事件归属，无法枚举玩家完整生效配置。没有从施法间隔反推出某人未选择天赋或未装备道具。
- Phase 13 已记录暗影斗篷 120 秒名义值，但当时链接没有固定构建。Phase 19 用同补丁的数据库记录复核，只在注明假设的基线情景中计算。客户端表未证明服务端每次实际恢复时刻。

## 法术反射的天赋修正

同构建的 `SpellName` 将 391271 标识为 Honed Reflexes。`SpellEffect` 行 1170200 中 `SpellID=391271`、`EffectAura=454`（充能恢复倍率）、`EffectBasePointsF=-10`、`EffectMiscValue_0=1692`。单用这一修正时，25 秒情景变为 22.5 秒。SpellEffect 行 1284983 另有触发技能 1271964；反射样本缓存无法把这两个 ID 归给某名武器战。两种时间均为基线情景。 [SpellName CSV](https://wago.tools/db2/SpellName/csv?build=12.1.5.70961) · [SpellEffect CSV](https://wago.tools/db2/SpellEffect/csv?build=12.1.5.70961) · [Aura 454 字段释义](https://github.com/TrinityCore/TrinityCore/blob/master/src/server/game/Spells/Auras/SpellAuraDefines.h)
