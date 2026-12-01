# 知识配置

分析结论直接取决于这里的配置。修改后执行 `make regress`，说明差异原因（见 [docs/development.md](../docs/development.md)）。

| 文件 | 内容 | 读取方 |
| --- | --- | --- |
| `encounters.json` | 各 Boss 机制：来源 NPC、施法与伤害 ID、匹配窗口、分段与吸收容差、期望段数、榜单 ID | `mechanics`（所有流水线） |
| `dungeon-mechanics.json` | 诸王之眠四 Boss 机制目录与分角色攻略提示 | `dungeon`、`dungeon_cohort` |
| `dungeon-skills.json` | 技能审核结论、名义冷却、知识来源、已核实技能口径边界（`verifiedSkillNotes`） | `dungeon`、`dungeon_cohort` |
| `skill-reviews.json` | `main.py` 技能审核原文（状态、备注、来源事件） | `skill_review` |
| `phase9-baseline.json` | Phase 9 十场冻结指纹（逐场、逐轮、逐次施法），不随新口径更新 | `validator` |
| `data-layout.json` | 旧缓存位置到 `data/` 的映射 | `paths`、`tools/migrate_data.py` |

技能归因规则（光环、施法映射、恢复与支援类、百分比减伤分类 `absorb_kind`）是代码，在 [`battle_analysis/skills.py`](../battle_analysis/skills.py)。

## 已核实的技能口径边界（`verifiedSkillNotes`）

- **闪避（5277）**：基础属性为物理闪避（样本中 4 Boss 非平砍机制技能 0 闪避）；Phase 20/22 在 `2139 Gust` 与 `2143 Gilded` 样本观测到条件性减伤（中位约 20.0%），**不得定义为无条件固定减伤**，且因缺 `CombatantInfo` 未证实天赋来源（`ISS-010`）。
- **自然守护者（31616）**：仅在跌破 35% 生命值且**存活后**触发被动恢复，绝不能防止超过最大生命值的单发秒杀（`ISS-007`）。
- **防御姿态（386208）/ 大墓地的意志（206967）**：为百分比减伤（非护盾池），WoW Midnight 日志以 `absorbed` 事件记录，引擎标注为 `absorbKind='percent_damage_reduction'` 与 `百分比减伤(日志记为吸收)`，不得计作护盾实吸（`ISS-012`）。
- **保护祝福（1022）**：物理免疫（`schoolLimits=1`），不计入非物理机制覆盖；能否清除流血因缺 `Debuffs` 流无法直接验证（`ISS-005`）。
