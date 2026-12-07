# 冻结候选规则来源

以下按冻结 APL 的执行顺序。证据表中的阈值均适用于目标版本。SimC 的默认对照只用于比较输出和资源。新方案未从社区规则复制或调用任何动作列表。历史 Phase 8 采用过带社区冷却或兜底的实验组，这里只借鉴其公开给双方的历史实验结论。 [冻结 APL](apls/independent.simc) · [历史 Phase 8 结论](../rotation-dps/findings.md)

| APL 动作或条件 | 来源 | 依据与限制 |
| --- | --- | --- |
| 施毒、潜行、普攻、战前属性快照 | `mechanic_derivation` | 等同正常角色准备，共享装备与消耗品。未设置额外战前资源。 |
| 满点、缺口、诡谋、舞状态、暗影之刃和影分身冷却 | `mechanic_derivation` | 使用 APL 的即时资源、光环和冷却读数。没有用日志未来事件或场景终点。 |
| 大爆发双舞、药水和饰品与暗影之刃同步 | `wcl_discovery` · `mechanic_derivation` | 历史 24/24 大爆发含双舞，20/24 的三启动技能在 120 ms 内。两件基准饰品由角色文件控制，该角色的施放取决于装备实际可用性。 |
| 暗影之刃在可开舞、有 6/7 点、影分身 3 秒内转好时开启，蓄到 5 层时优先准备诡谋 | `wcl_discovery` · `sim_exploration` | WCL 观察支持预备资源，具体阈值由开发搜索确定。历史留出首舞满点且带诡谋为 24/24。 |
| 小舞预留 13 秒、近满充能分支、低点或近满点开舞；暗影之刃里第二舞以影分身和窗尾调整 | `mechanic_derivation` · `sim_exploration` | 使用可见充能与暗影之刃窗口，不读取战斗脚本。小舞预留和桥接不是独立实战收益结论。 |
| 舞外缺点时用消失或影遁进入可用生成状态 | `mechanic_derivation` · `sim_exploration` | 独立处理可用的额外潜行。实战消失、影遁也能承担功能任务，须由玩家选择。 |
| 舞内尽快打影分身，满点缺诡谋且能补时可先准备；小舞赶不上时允许舞外打 | `wcl_discovery` · `mechanic_derivation` · `sim_exploration` | WCL 着重支持满点准备与早舞影分身，6 点和舞外分支来自模拟。新审计的 130 次有点数快照的影分身全为 7 点。 |
| 舞初或影分身后满足 5 层且有后续 GCD 时，满点补生成；大爆发临近短暂持有诡谋 | `wcl_discovery` · `mechanic_derivation` · `sim_exploration` | 第三轮 Time/SHT 条件支持前半句。舞外预留源自已冻结的 HYP-030，6 秒阈值由当前搜索确定。 |
| 赤喉之咬在可以输出时按较宽条件使用 | `mechanic_derivation` · `sim_exploration` | 模拟源码中的标记、直接伤害及随后终结触发一起解释收益。当前模型含赤喉触发暗影技巧的特殊处理，阈值不可直接外推到实战。 |
| 满点或舞内 6 点兑现致命一击 | `wcl_discovery` · `sim_exploration` | 保留致命一击与影分身的优先关系。6 点宽容由模拟给出，历史 160 次有快照的致命一击均为 7 点。 |
| 双目标满点时每舞用一次刺骨；其余满点双目标优先用黑火药 | `mechanic_derivation` · `sim_exploration` | 黑火药的多目标收益与刺骨首次触发死亡之舞的组合。两技能与生成技的交互经全因子消融。 |
| 常规刺骨/黑火药在舞尾允许早一点评估终结 | `sim_exploration` | 光环只剩约一个 GCD 时节省最后一个生成，该变体在双目标独立消融区间跨零。 |
| 三目标以上用袖剑风暴；恰两目标舞内保留静默风暴的袖剑风暴并用暗影打击补足；舞外可用袖剑风暴 | `wcl_discovery` · `mechanic_derivation` · `sim_exploration` | 历史 WCL 支持主生成动作及静默风暴变体。双目标的舞内外切换为新实验方案，适用于同时可触达两个目标。 |
| 增加舞内技能种类的探索 | `sim_exploration` | 毒刃、飞镖投掷和额外背刺的追求收益在开发搜索中淘汰，冻结 APL 不含这些探索规则。 |

事件证据索引保留每一场的原始文件哈希和每技能耗点类别首例的 JSON Pointer。满点补生成的历史原例见 `nQ7qF8123GKLcpNx-2-2-1/page-01.json#/data/reportData/report/casts/data/296` 至同数组的 `298`。SimC 在生成动作结算剩余暗影技巧时检查诡谋门槛，带诡谋的伤害终结可以回补点数。 [WCL 耗点审计](evidence/wcl-spends.json) · [历史第三轮](../rotation-discovery/round3-findings.md) · [SimC 暗影技巧](https://github.com/simulationcraft/simc/blob/98b7c5e0d0598af4299c36b9dca1d89b25095914/engine/class_modules/sc_rogue.cpp#L8176-L8203) · [SimC 诡谋承袭](https://github.com/simulationcraft/simc/blob/98b7c5e0d0598af4299c36b9dca1d89b25095914/engine/class_modules/sc_rogue.cpp#L8668-L8700)
