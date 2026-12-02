# 知识配置

分析结论直接取决于这里的配置。修改后执行 `make accept`，有预期差异时先逐项核对再更新回归指纹（见 [docs/development.md](../docs/development.md)）。

| 文件 | 内容 | 读取方 |
| --- | --- | --- |
| `boss-abilities.json` | 多副本 Boss 技能目录与 Wowhead 机制对照（按赛季与 Encounter ID 维护） | `boss_discovery`、`boss_timeline` |
| `defensive-skills.json` | 多专精 6 大口径防御技能目录（个人减伤、治疗大招、外部减伤、饰品、消耗品、种族技能，经 Wowhead 核验） | `defensive_strategy` |
| `data-layout.json` | 历史缓存位置到 `data/` 的迁移映射 | `paths`、`tools/migrate_data.py` |

基础技能归因与吸收分类规则（光环、施法映射、恢复与支援类、百分比减伤分类 `absorb_kind`）维护在 [`battle_analysis/skills.py`](../battle_analysis/skills.py)。

## 已核实的技能口径边界

- **闪避（5277）**：基础属性为物理闪避（样本中非平砍 Boss 机制技能 0 闪避）；部分样本对魔法 AoE 观测到条件性减伤，**不得定义为无条件固定减伤**，且因缺 `CombatantInfo` 未证实天赋来源。
- **自然守护者（31616）**：仅在跌破 35% 生命值且**存活后**触发被动恢复，绝不能防止超过最大生命值的单发秒杀。
- **防御姿态（386208）/ 大墓地的意志（206967）**：为百分比减伤（非护盾池），WoW Midnight 日志以 `absorbed` 事件记录，引擎标注为 `absorbKind='percent_damage_reduction'`，不得计作护盾实吸。
- **保护祝福（1022）**：物理免疫（`schoolLimits=1`），不计入非物理机制覆盖；能否清除流血需依赖 `Debuffs` 流核验。
