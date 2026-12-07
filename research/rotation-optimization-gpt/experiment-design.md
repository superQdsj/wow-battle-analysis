# 实验设计与统计口径

## 探索、冻结与留出

项目历史、Phase 8 的探索对照和 WCL 缓存来自共同起点及其祖先。开发阶段读取外部职业机制时使用本机客户端和锁定 SimC 源码。社区对照由模拟器按相同角色自动分派。在整个开发过程中未通过另一研究组读取或交换新结果。

探索的三个固定时长场景为 240 秒单目标、201 秒双目标和 162 秒四目标。用 `50% / 25% / 25%` 加权相对 DPS 排序，单目标权重较高，用于保护 Boss 优先。搜索阶段先用单种子筛选，随后用同一开发场景的新种子确认候选。排名是选择工具，平均收益不能替代逐场比较。没有在 APL 内使用脚本场景 ID、战斗时长、剩余战斗时间、已知未来增援时刻或随机种子。

候选的 SHA-256 是 `6e715e0936d17b26f65be51890253cd7d307bc6706ee546bc625d453e8963315`。冻结后，资格实验以 3 个新种子、每组每种子 950 有效迭代重跑三个开发场景，再用 184 秒双目标敏感性、41M 固定血量和 100 秒合成增援波次做诊断。诊断的结果未回流到候选选择。正式留出另设如下六个未执行场景。 [冻结清单](freeze.json)

| 留出场景 | 角色及环境 |
| --- | --- |
| 127 秒单目标 | Didada 公共构筑 |
| 307 秒单目标 | Didada 公共构筑 |
| 固定 83M 血量 | Didada 公共构筑，`max_time=2400` |
| 223 秒双目标 | 急速评级扰动与 Exxiw 的专精功能天赋选择 |
| 269 秒六目标 | 精通评级扰动 |
| 251 秒合成波次 | 急速评级扰动，两类定时增援和短无敌 |

急速和精通档由 `gear_haste_rating=3600` 和 `gear_mastery_rating=3600` 输入指定。急速档在共同装等基础上换用历史 WCL 中 Exxiw 的功能天赋 `136807`（振奋处刑）替代 `112586`（黑暗帷幕）。来源是 `results/rotation-discovery/raw/Ghj2TCzv6RfZ9gBJ-3-2-75/page-01.json#/data/reportData/report/combatant/data/0/talentTree/70`，原始 SHA-256 为 `65775921a176af1a03787601fa435c99f3dba114e467444508391b1bf7826782`。这改变了功能点和属性档位，构筑泛化仍局限于相同核心天赋。客户端名称见 SpellName `fdid=1990283`。 [WCL fight 3](https://www.warcraftlogs.com/reports/Ghj2TCzv6RfZ9gBJ#fight=3)

## 公平性

- 同一场景的两组共享角色文件、技能合法性、装备、天赋、属性、增益、消耗品、目标、波次、持续时间或固定血量、输入种子及迭代数。模拟选项、DBC、角色装备与天赋、开战属性、目标和已解析战斗事件由脚本核对。装备差异只存在于不同场景之间。
- 社区对照文件只有注释，SimC 从角色和环境自动加载默认动作列表。候选使用自己的生成、终结、冷却和资源准备逻辑。静态场景使用 Patchwerk。波次场景使用 CastingPatchwerk，因为普通 Patchwerk 在初始化时清空自定义事件。附加的 casting 事件对两组一致，候选也没有打断动作。JSON 审计核对实际事件类型及数量，日志审计核对增援、无敌和多个目标的有效伤害。 [SimC 战斗风格初始化](https://github.com/simulationcraft/simc/blob/98b7c5e0d0598af4299c36b9dca1d89b25095914/engine/sim/sim.cpp#L2310-L2323)
- 两组共同采用 `threads=1`、`deterministic=1`、`vary_combat_length=0` 和 `optimal_raid=1`。检查固定时长的最小值与最大值等于配置值。固定血量检查每次最低总伤害 ≥ 目标血量，并检查最大 TTK 距硬上限足够远。固定血量 DPS 与 TTK 分别报告。
- SimC 对两件共同装备 Chosen Bloodslayer's Banded Poncho 和 Band of the Swarmcaller 提示其多目标分摊实现未验证。实测结果保留这些告警。额外的 `bugs=0` 只用于两组同步的机制敏感性实验，正式留出使用标准机制设定。
- SimC 多迭代报告去掉一个热身，脚本验证有效样本数。`report_iteration_data=0.5` 获取 DPS 样本并与报告均值核对。按种子块等权，基于每组每块的标准误估算均值差区间。相同输入种子用于复跑和方向一致性检查。两个策略的逐迭代种子集合会不同，区间使用独立样本的大样本近似。资格实验的 95% 区间为描述性；正式留出对六项 DPS 及一项 TTK 使用 Bonferroni 族内校正。
- 每个留出场景使用冻结的三组新种子，每组每种子 1,000 有效迭代。稳定超越须所有场景的校正后 DPS 差下界为正、固定血量 TTK 差上界为负，且三个种子方向一致。高层路线的实战收益仍需现场验证。

## Phase 8 验收后的正式执行

分支创建时 #36 仍开放。已用旧口径精确复现历史社区组 240 秒的 240,412.19 DPS、固定 100M 的 231,199.33 DPS 和 433.231 秒 TTK。该复现是运行器的校准。正式执行以修正后的公共基准为准。 [旧口径校准](evidence/calibrate.json) · [Phase 8 #36](https://github.com/superQdsj/wow-battle-analysis/issues/36)

取得验收提交后，核对角色文件、SimC 提交、固定血量处理、随机统计和社区对照；同步需要的变化后再运行。将经核对的完整 Phase 8 提交、SimC 提交和公共角色文件 SHA-256 保存为本地 `accepted-phase8.json`，字段为 `phase8_accepted_commit`、`simc_commit` 和 `character_sha256`。当前运行器适用于验收仍沿用这些输入和统计定义的情形。若公共口径改动，先更新受影响的运行参数与统计实现，保留候选和留出表，记录复现旧口径与新口径的差异。

```sh
export PYTHONPATH=.
phase=research/rotation-optimization-gpt
python3 "$phase/experiment.py" phase8 --accepted-protocol /path/to/accepted-phase8.json
python3 "$phase/experiment.py" holdout --accepted-protocol /path/to/accepted-phase8.json
```
