# 诸王之眠四 Boss 分析

> Phase 21 起代码位于 [`battle_analysis/dungeon.py`](../../battle_analysis/dungeon.py)，配置移至 `knowledge/`，清单移至 `cohorts/`，原始缓存移至 `data/wcl/`（见 [docs/data.md](../../docs/data.md)）。

从项目根目录执行 `python3 -m battle_analysis.dungeon --output ./results/phase13/replay`。输入为 [固定清单](../../cohorts/kings-rest-pilot.json) 中的两个既有报告。重跑读取第八、十二阶段原始页，以及首次运行从同报告补采的四个 Boss 窗口和六组转场友方施法页（原 `results/phase13/cache`，现 `data/wcl/` 与 `data/wcl/supplementary/`）。

[机制配置](../../knowledge/dungeon-mechanics.json) 沿用四条已验规则，并给其他机制指定 WCL 的 NPC、主施法与伤害 ID。可唯一按主施法关联的机制调用现有分析器。对只记录起手、避伤命中、召唤或控制的机制，产物链接原始记录并标明计数单位。Boss 窗口的时间是相对开战时间，原始引用以清单中的对应缓存目录为准。

[技能审核](../../knowledge/dungeon-skills.json) 提供本阶段的知识与名义冷却。保护祝福和猩红之瓶的规则在本命令内加载。排班以同一报告内的施法和 Buff 证据为准，名义冷却提示用于发现需要预案的窗口。实际就绪还受充能、天赋和技能重置影响。

`guide-input.md` 可直接作为攻略输入。 `dungeon-input.json` 提供逐机制计数、每个 Boss 的代表性资源竞争窗口、转场用技与原始证据索引。每个 Boss 目录的 `allocation.json` 保留完整时间轴，`anomalies.json` 保留未映射伤害或未配对吸收。
