# 样本清单

| 文件 | 样本 | 使用者 |
| --- | --- | --- |
| `golden-serpent-plus24.json` | 十场 +24 黄金巨蛇（Phase 9 冻结队列），每场一名神圣骑士与敏锐盗贼 | `main.py` 默认队列、Phase 20 |
| `kings-rest-pilot.json` | +24、+22 各一场四 Boss（Phase 13） | `battle_analysis.dungeon` |
| `kings-rest-plus24.json` | 五场 +24 同阵容完整通关，20 场 Boss 战（Phase 14） | `battle_analysis.dungeon_cohort`、Phase 16–20 |

清单是冻结输入，不要改写已有条目。`raw`、`pulls` 中的路径是 Phase 20 及以前的位置，由 `battle_analysis.paths.resolve` 映射到 `data/wcl/`。这些字符串会进入样本指纹与产物，改写会让 Phase 9 冻结回归失败并改变产物字节，详见 [docs/data.md](../docs/data.md#路径解析规则)。

新队列另建文件，路径直接写 `data/wcl/<code>-<fight>-<encounter>-<pull|auto>`，或只写 `code`、`fight`（可选 `pull`），由采集器按同一命名规则查找或下载。
