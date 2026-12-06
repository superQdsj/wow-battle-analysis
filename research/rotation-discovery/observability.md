# 日志可观测性

数据来自 WCL v2 的 [事件类型](https://www.warcraftlogs.com/v2-api-docs/warcraft/eventdatatype.doc.html) 与 [Report 查询](https://www.warcraftlogs.com/v2-api-docs/warcraft/report.doc.html)。下表的字段行为来自实际响应。主采集查询和探针请求与响应一起缓存。样本的 `masterData.gameVersion=1` 和 `logVersion=17` 是 WCL 元数据，客户端精确补丁及热修版本无法从这两个数字推定。中文技能名称核对自本机 12.1.5.70961 SpellName 表（fdid 1990283）。

| 状态 | 可观测性和用法 |
| --- | --- |
| 完成施法与时间 | `Casts` 返回服务器时间戳、施法者、技能、记录目标。仅分析敏锐角色的选定技能 ID。`197835` 与 `212743` 都叫袖剑风暴，后者在施法流可能标 `fake: true`，资源流仍记录其产点。影分身 `280719` 带终结成本，`282449` 是随后的同名事件。仅按技能名或 `fake` 划分玩家动作都会出错。 |
| 能量与连击点 | `Casts(includeResources:true)` 在受检施法中返回玩家资源快照（`resourceActor=1`）。能量 type 3 普遍存在，连击点 type 4 常只出现在有消耗的终结技。终结技快照是动作前的状态，依据 amount、cost、下一个资源事件与后续动作独立交叉核对。舞等没有点数快照的动作不能直接读入场连击点。 |
| 离散资源变更 | `Resources` 返回 `resourceChange`、`waste`、`maxResourceAmount` 等。实测 `targetID` 下依然有队友的记录。统计时再次检查施法者和对象都是研究角色，使用 type 4 的 `resourceChange - waste`。`sourceID` 探针能缩小本案的资源流。资源重建以最近一次已记录成本的施法重置，校对下一次快照。同毫秒先后无法确定的锚排除。没有锚的开场动作、负值或超过 7 的账本、现有查询范围以外的得失都留空。回能、自然恢复与空档期的精确能量轨迹没有重建。 |
| 光环与层数 | `Buffs` 提供 apply、refresh、remove 及部分叠层事件。舞的起止用 `185422`，施法用 `185313`。读取同毫秒的舞开始以统计贴边施法，静默风暴、锋化之刃、暗影技巧层数只看严格早于动作的事件。窗口起点无证据时记未知。跨流毫秒顺序、未记录的热修状态和客户端光环延迟均未知。 |
| Debuffs | `targetID:34` 的主查询返回 0，探针中 `sourceID:34` 返回了首领施加给角色 34 的吐金等事件。`hostilityType:Enemies` 查到了角色施加给敌人的光环，且需要继续翻页。主分析以缓存的首领施法和实际命中作为机制指标，空 Debuffs 流无法判定角色是否被点名。 |
| 命中与敌人实例 | `DamageDone` 提供来源、技能、目标、伤害、部分伤害事件的 Buff 字符串。一个实例用 WCL actor ID 与 `targetInstance` 标识。本研究记录该玩家已经碰到哪些目标。角色站位、路径、当前选中、能否及是否值得打到第二个目标，无法由这条流完整确定。合并时间窗还可能混入延迟伤害。 |
| 天赋、饰品、属性 | `CombatantInfo` 的 `talentTree` 是节点条目 ID 与等级，`gear` 提供装备、饰品和套装数据，属性为快照。一份报告在开钥匙后 120 秒内查该流为空，但 Boss 开头的 `All` 查询附带了一条角色快照。该时间戳需要结合实际事件核实，尤其不能用它证明玩家此后始终使用同一装备。 |
| GCD、充能、实际按键 | 施法完成时间差可以识别约 1 秒的节奏和亚秒组合。等待、施法队列、失败按键、可见 GCD、充能剩余、减冷却生效时刻和技能可选集没有直接字段。`Deaths` 的目标筛选只作为探针保存。输出空档不拿来判定死亡、跑位或留技能的动机。 |

第二轮已实测开启资源字段可以补获首领、小怪和玩家的位置，以及从固定客户端 build 解码天赋与基础冷却。分场覆盖率与边界见 [补采调查](supplemental-observability.md)。

## 关键原始行

- [Didada，WCL fight 8](https://www.warcraftlogs.com/reports/kbFvg7yYjaTh3zAr#fight=8)。资源和施法主缓存为 `results/rotation-discovery/raw/kbFvg7yYjaTh3zAr-8-2-34/page-01.json`，指针 `/data/reportData/report/casts/data/0` 的能量为 100、成本 35，连击点为 7、成本 7。该动作在 Boss 起点前，也显示短取样窗会切掉上一波的一部分。
- 同一报告的 `results/rotation-discovery/probes/kbFvg7yYjaTh3zAr.json#/data/reportData/report/debuffSource/data/1` 记录 206→34 的吐金。`.../debuffEnemy/data/3` 记录 34→206 的光环。
- 等一只七影蝶的补获快照在 `results/rotation-discovery/probes/1PYxd8KL36QpjXMH.json#/data/reportData/report/allSource/data/0`。`/data/reportData/report/combatant/data` 是空数组。
