# 知识配置

分析结论直接取决于这里的配置。修改后执行 `make regress`，说明差异原因（见 [docs/development.md](../docs/development.md)）。

| 文件 | 内容 | 读取方 |
| --- | --- | --- |
| `encounters.json` | 各 Boss 机制：来源 NPC、施法与伤害 ID、匹配窗口、分段与吸收容差、期望段数、榜单 ID | `mechanics`（所有流水线） |
| `dungeon-mechanics.json` | 诸王之眠四 Boss 机制目录与分角色攻略提示 | `dungeon`、`dungeon_cohort` |
| `dungeon-skills.json` | 技能审核结论、已识别输出技能、名义冷却、知识来源 | `dungeon`、`dungeon_cohort` |
| `skill-reviews.json` | `main.py` 技能审核原文（状态、备注、来源事件） | `skill_review` |
| `phase9-baseline.json` | Phase 9 十场冻结指纹（逐场、逐轮、逐次施法），不随新口径更新 | `validator` |
| `data-layout.json` | 旧缓存位置到 `data/` 的映射 | `paths`、`tools/migrate_data.py` |

技能归因规则（光环、施法映射、恢复与支援类）是代码，在 [`battle_analysis/skills.py`](../battle_analysis/skills.py)。
