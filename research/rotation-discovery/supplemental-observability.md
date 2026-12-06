# 不提供路线也能从 WCL 补齐什么

对 Didada（fight 8）和綾瀬沙季（fight 17）做了两次轻量查询。与上轮研究共用原来的敏锐施法、资源、Buff 和天赋快照，只补敌方施法和战斗开始 75 秒内的伤害等事件。两份原始响应和查询保存在 `results/rotation-discovery/mechanics/`。 [WCL 资源与坐标字段说明](https://forums.combatlogforums.com/t/warcraftlogs-api-positional-data/15492)

| 问题 | 已有／实测能取 | 剩余未知 |
| --- | --- | --- |
| 玩家站在哪里 | 上轮 `Casts(includeResources:true)` 已保存 `x/y/mapID/facing`，这两场样本战内 275/275 和 285/285 条盗贼施法行有坐标。资源变更、所受伤害和治疗也可补位置样本。 | 没有事件时的连续轨迹、实时视角和按键。 |
| Boss 与小怪站在哪里 | 原 `casts-enemies` 及主分析 `DamageDone` 没有打开位置字段。补采后，两场分别在敌方施法中拿到 35／34 个首领位置。在盗贼伤害的目标快照中，拿到 717／813 条 Boss 坐标、210／161 条守卫坐标、230／185 条活性黄金坐标。小怪按 actor ID 与实例编号区分。 | 并非每一毫秒、每个敌人都有样本，尤其是该角色尚未接触的敌人。 |
| 还活着、能否打、应该打哪个 | 带目标资源的命中行可读血量、地图与位置。可以把同地图、时差很近的玩家与目标点并起来估算距离，并用实际命中作证据。另一条全队 Boss 命中查询在两场分别得到 2,316／2,516 条带 Boss 位置的行。 | 完整目标列表、碰撞体、视线、免疫结束、玩家当前选中和团队优先级无法直接恢复。本次 `Summons` 返回队友召唤物，没给活性黄金的出生行。`Deaths` 两场前 75 秒均为空，不能当作 NPC 生存表。 |
| 施放前的技能冷却、充能 | 可以查上一次成功施放时间，结合已选天赋、可见的增益和静态技能表，给出有前提的冷却范围。在 12.1.5.70961 的表中，暗影之舞基础充能恢复 20 秒，影分身基础充能恢复 25 秒，暗影之刃基础冷却 90 秒。舞影成双为舞增加一层最大充能，已在快照中确认。 | 实时剩余充能、重置时刻、精确急速、客户端按键与动作锁都没有直接字段。影分身受急速影响，不能用基础 25 秒回填每一招的可用性。 |
| 天赋怎样影响点数 | `CombatantInfo` 的条目 ID 与等级可以通过同 build 的 `TraitNodeEntry → TraitDefinition → SpellID` 落到技能。深邃诡计与隐秘诡计各提高 1 点上限，和样本直接读到的 7 点上限一致。暗影技巧事件能核对实际增减。诡谋承袭、锋化之刃和静默风暴的事件可以定位动作上下文。 | 超荷充能、强制增压会改变有效终结点数。确认样本点了天赋后，仍需寻找其按键前状态。用本机技能名和同 build 的 SimC 判断的 7 个超荷光环 ID 没在这些研究动作的前序光环数据中出现。实际花费点数最可靠，不能按此复原全部有效伤害点数。 |

技能表见 [匹配结果与输入哈希](mechanic-tables.json)。本机 12.1.5.70961 SpellName（fdid 1990283）用于中文名，SpellDescription（fdid 1140089）核对了诡谋承袭会用暗影技巧回补连击点，以及致命一击按额外点数结算。静态表是该 build 的客户端数据，用来解释运行参数。 [DB2 技能充能表](https://wago.tools/db2/SpellCategory/csv?build=12.1.5.70961) · [同 build 的 SimC 盗贼模块](https://github.com/simulationcraft/simc/blob/9933ffb946fb55b1fa66657b848f519ac19006e1/engine/class_modules/sc_rogue.cpp) · [技能与天赋说明](https://www.wowhead.com/guide/classes/rogue/subtlety/abilities-talents-pve-dps)

## 可回查的例子

綾瀬沙季 +1.901 秒打黑火药时，盗贼坐标来自 `results/rotation-discovery/raw/HGBvLD7nwQhVrjcT-17-2-13/page-01.json#/data/reportData/report/casts/data/85`。往前 227 毫秒有同地图的首领位置，位于 `results/rotation-discovery/mechanics/HGBvLD7nwQhVrjcT.json#/data/reportData/report/rogueHits/data/21`。按项目坐标实验的尺度折算，两个时间进度不同的采样点间距约 7.95 码。距离是条件估计，施法的实际打击对象仍以该招伤害行为准。

同一份补采的 `/data/reportData/report/rogueHits/data/0` 有活化守卫的坐标与血量，`/805`（同一数组）是 +56.988 秒命中活性黄金实例 1 的位置与血量。首领施法时的位置还可单独见 `/data/reportData/report/enemyCasts/data/1`。 [原始 WCL 报告](https://www.warcraftlogs.com/reports/HGBvLD7nwQhVrjcT#fight=17)

无需跑图记录就能做部分位置分析。下一轮对黑火药与刺骨作更窄的对照时，可以先按目标血量、实际距离、有无同时命中与队伍伤害分工分层，只有数据接近时再比较选择。
