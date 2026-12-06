# 治疗与团队个人生存资源的协同分配（黄金风蛇 2139）

本研究探索诸王之眠一号首领「黄金风蛇」（Encounter `2139`，+23/+24 层）中，治疗大型技能、团队减伤/吸收、外部减伤与 DPS 长短 CD 个人生存资源之间的真实协同规律，并评估其转化为治疗指挥攻略的实战价值。

- **研究报告**：[report.md](report.md)
- **过程记录**：[progress.md](progress.md)
- **样本清单（52 场）**：[samples.json](samples.json)
- **复现脚本**：
  - [analyze_coordination.py](analyze_coordination.py)（本地初探）
  - [fetch_prepull_and_combatant.py](fetch_prepull_and_combatant.py)（战前施法与 `CombatantInfo` 精简补采，缓存落盘至 `data/experiments/team-survival-coordination/`）
  - [analyze_full_coordination.py](analyze_full_coordination.py)（全量混杂控制分析：战前冷却还原 + 波次分层 Mantel-Haenszel + 外减同波配对对照 + 跨治疗验证）
  - [verify_details_and_cases.py](verify_details_and_cases.py)（死亡案例审计、圣疗前血量核对、吐金交互检验与典型战斗证据链提取）
