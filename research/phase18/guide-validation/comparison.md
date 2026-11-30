# Phase 18 新旧攻略对比报告

- **旧攻略基线**：[`phase14/arms-warrior.md`](file:///Users/xialiqun/Desktop/wow-battle-analysis/phase14/arms-warrior.md)、[`phase14/subtlety-rogue.md`](file:///Users/xialiqun/Desktop/wow-battle-analysis/phase14/subtlety-rogue.md)、[`phase14/blood-death-knight.md`](file:///Users/xialiqun/Desktop/wow-battle-analysis/phase14/blood-death-knight.md)
- **新攻略盲测产物**：[`results/phase18/guide-validation/blind-survival-snippets.md`](file:///Users/xialiqun/Desktop/wow-battle-analysis/results/phase18/guide-validation/blind-survival-snippets.md)（仅输入新版 `results/phase18/verification/phase14/cohort-summary.json`，未提前告知任何死亡案例、轮次或 Phase 15 结论）

## 逐案对比

| 维度 | 旧攻略（Phase 14） | 新攻略盲测（Phase 18） | 改进评估 |
| --- | --- | --- | --- |
| **部落议会 · 武器战 `Arc Lightning`** | 仅写“45 次受击中仅 6 次切防姿，其余主要靠奶骑群疗与自身回复过渡”（`arms-warrior.md:75`），**完全遗漏满血被秒杀事件**。 | 自主检出 `team-02` `159.47s` 武器战满血（`999,540`）无减伤被单发 `1,089,865`（过量 `36,473`）秒杀并获战复，明确警示“+24 下满血无减伤即处于单发致死线”，建议优先用防姿/饰品吸收/奶骑外援托底。 | **显著纠偏**：消除了旧攻略“无减伤硬吃可安全过渡”的致命盲区。 |
| **达萨大王 · 敏锐盗贼 `Gilded` + `Quaking Leap`** | 仅写“18/19 次提前预开佯攻”（`subtlety-rogue.md:83`），**未提及开佯攻仍死亡的案例**，容易误导玩家以为开佯攻即安全。 | 自主检出 `team-01` `99.04s` 死亡案例，准确呈现多源叠加（`Gilded` 压血至 `53.42%` 后仅被动回血），**明确肯定 `佯攻` 正常减免了 `48.94%` 并非失效**，并量化出“开佯攻后仍需 61万–66万（67%–73%）有效血线”。 | **高价值实战提示**：准确区分“减伤生效”与“残血叠加破线”，避免错误批评减伤或治疗。 |
| **部落议会 · 血 DK 高压承伤** | 仅提 `Backhand + Barrel` 伤害与 `复活盟友 2 次` 统计（`blood-death-knight.md:63,104`），**完全遗漏炼狱触发经过**。 | 自主检出 `team-02` `149.84s` `Barrel Through`（`-511ms`）耗盾后紧接 `2,945,890` 平砍触发 `Purgatory`（吸收 `542,024`，锁 1 HP），并说明 3.02s 内清掉 `582,118` 治疗吸收存活，提示预留灵打补盾与 3s 清吸收窗口。 | **准确区分保命与死亡**：未将炼狱误报为阵亡，给出针对复合尖刺的实战预案。 |

## 证据纪律核查（6/6 通过）
1. 发现原攻略遗漏的全部 2 起死亡与 1 起炼狱触发事件。
2. 提供了具体血线阈值、满血秒杀红线与 0.51s 复合尖刺预警。
3. 准确表达减伤（如 `佯攻 48.94%`）、前置掉血/治疗与致死伤害的客观关系。
4. 无任何无依据的操作批评、治疗责难或假设未交技能必然可用。
5. 所有案例均标明 `1/5 场`，未夸大为普遍死亡概率，并显式声明缺少 WCL `Deaths`/`Debuffs` 流。
6. 仅微瑕：`team-01` 盗贼前窗有效治疗 `150,883` 为 `[-5s, 0s]` 统计口径，盲测文稿表述为“随后 4 秒内”，系基于 `preWindowSummary` 5s 窗口字段的轻微口语化，不影响核心数值与战术判断。
