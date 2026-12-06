# 黄金风蛇 · 敏锐盗贼实战策略研究（Encounter `2139`）

本目录是围绕 **诸王之眠 +22–25 层「黄金风蛇」（Encounter `2139`）敏锐盗贼** 开展的整轮实战策略研究（Issue `#19–#28`，其中 `#26` 与 `#27` 重复）的总览。

- **适用范围**：仅限诸王之眠黄金风蛇 × 敏锐盗贼（欺诈者英雄天赋，+22–25 层，午夜 S2 版本数据）。其中的假设、时间点、指标与结论**不应**直接套用到其他首领、其他职业专精或其他研究方向。
- **研究状态**：已完成（攻略已按 `#25/#27/#28` 专项验证定稿）。下文「暂缓问题」仅是本研究的记录，不构成其他研究的待办或阻塞项。
- 同期产生的跨副本、跨首领探索（`#22`）是独立研究项目，见 [research/strategy-discovery/findings.md](../strategy-discovery/findings.md)；本研究只采用了其中的黄金风蛇跨队基准。

本轮研究的目标是验证并跑通一套从 WCL 原始事件流提炼高层实战策略的方法：跨越传统的单机制拆解与技能覆盖率统计，挖掘真正决定高层生死与限时节奏的攻防联动、跨拉怪冷却规划和目标切换决策，再通过大样本与客户端 DB2 定向核验完成攻略纠偏与定稿。

> **阅读提示**：本目录保留全部历史探索文档以便溯源，**不会删除已被修正或否定的早期记录**。查阅当前有效的实战攻略，请直接阅读下方「当前有效产物」；**不要**将 `history/` 下 `#19–#23` 的早期 `guide.md` 当作现行攻略。本研究的过程复盘与具体教训见 [retrospective.md](retrospective.md)。

## 目录结构

| 路径 | 内容 | 状态 |
| --- | --- | --- |
| [guide/](guide/) | 当前有效攻略 `guide.md`、证据溯源 `evidence.md`、取舍决策 `decisions.md`（`#24`，按 `#25/#27/#28` 修订） | **当前有效** |
| [verification/](verification/) | 专项验证报告与离线复现脚本：`talent/`（`#25`）、`burst/`（`#27`）、`defense/`（`#28`） | 有效验证依据 |
| [history/](history/) | 早期探索与单场案例（`#19`、`#20`、`#21`、`#23`），每份文档顶部均有状态提示 | 历史产物，部分结论已被否定或修正 |
| [retrospective.md](retrospective.md) | 本轮研究的演进过程与具体教训（原 `docs/research-methodology.md` 的案例部分） | 历史复盘 |

---

## 一、当前有效产物

- **当前有效实战攻略**：[guide/guide.md](guide/guide.md)
- **证据溯源与矛盾裁决**：[guide/evidence.md](guide/evidence.md)
- **内容取舍与后续研究决策**：[guide/decisions.md](guide/decisions.md)
- **定向专项验证报告（支持离线脚本复现）**：
  - 天赋分布与职业防御机制：[verification/talent/verification.md](verification/talent/verification.md)
  - 爆发策略与攻防联动：[verification/burst/verification.md](verification/burst/verification.md)
  - 防御策略跨样本实战验证：[verification/defense/verification.md](verification/defense/verification.md)

---

## 二、各阶段研究成果总览（`#19–#28`）

| 阶段 | Issue | 原分支 | 产物与复现脚本路径 | 样本范围与作用 | 当前状态 |
| --- | --- | --- | --- | --- | --- |
| **开放式探索 / 单场深度案例** | `#19` | `t3/battle-strategy-discovery` | [history/issue-19-single-fight/case-study.md](history/issue-19-single-fight/case-study.md)<br>[guide.md](history/issue-19-single-fight/guide.md) · [research-gaps.md](history/issue-19-single-fight/research-gaps.md) | 剖析 +24 单场 `1fPnAdcbGTBJk28C` F11（`等一只七影蝶`）及前置小怪施法；发现大怪黑火药 vs 活性黄金纯漏斗切换、小怪冷却延续、吐金佯攻漏尾跳与 G4 晚按 50ms 漏首跳。 | **历史产物（已归档）**；由 `#24` 综合，部分结论经 `#25/#27/#28` 修正 |
| **单场深度案例（同场）** | `#20` | `research/issue-20-golden-serpent-subtlety-case-study` | [history/issue-20-single-fight/case-study.md](history/issue-20-single-fight/case-study.md)<br>[guide.md](history/issue-20-single-fight/guide.md) · [research-gaps.md](history/issue-20-single-fight/research-gaps.md) | 与 `#19` 剖析**同一场战斗**，辅以 22 场敏锐贼横向核查；发现 G6 濒死（10.9%）与爆发影舞断档的攻防耦合、闪避 20% 魔减实测、满 4 层锋化之刃飞镖投掷防溢出（通用循环）。 | **历史产物（已归档）**；斗篷卡 0.0s 全免、吐金提前 0.2s 全盖等建议**已否定** |
| **单场深度案例（同场）** | `#21` | `t3/battle-strategy-analysis` | [history/issue-21-single-fight/case-study.md](history/issue-21-single-fight/case-study.md)<br>[guide.md](history/issue-21-single-fight/guide.md) · [research-gaps.md](history/issue-21-single-fight/research-gaps.md) | 与 `#19/#20` 剖析**同一场战斗**，联动同钥匙部族议会非范围流血与战后走廊施法；间接证实「飘忽不定」并发现战后 `+20s` 潜伏帷幕衔接第 3 轮暗刃。 | **历史产物（已归档）**；诱导转向归属、猩红之瓶 20 能量、吐金绝对不交斗篷等结论**已否定/修正** |
| **跨本横向探索** | `#22` | `t3/analyze-combat-strategies` | [research/strategy-discovery/findings.md](../strategy-discovery/findings.md)<br>脚本：[../prototype/strategy_probe.py](../../prototype/strategy_probe.py) | 离线挖掘 3 副本 11 首领 74 场击杀（含黄金风蛇 25 场）；给出蛇之风 6 跳跨 5.005s、斗篷 0/32 全盖、佯攻提前 0–1s 120/120 全盖、第 3 波 23/25 场 <35% 及血魔之握+群控基准，并更正旧蓝图/门道雷达误报。 | **历史产物（跨本基准仍有效）**；其余 10 首领发现留作后续研究参考 |
| **同玩家双场对照** | `#23` | `t3/golden-serpent-case-study` | [history/issue-23-two-fight-comparison/case-study.md](history/issue-23-two-fight-comparison/case-study.md)<br>[guide.md](history/issue-23-two-fight-comparison/guide.md) · [research-gaps.md](history/issue-23-two-fight-comparison/research-gaps.md) | 对照 `等一只七影蝶` 同坦同奶两场 +24（`1fPn` F11 vs `1PYx` F2）+ 两场小怪前置施法 + `DamageDone`；区分计划与临场操作，揭示小怪冷却锁死 G2 与「药水→暗刃→影舞→G6」传导链，提出 G1 斗篷+佯攻与奇数波提前闪避推算。 | **历史产物（已归档）**；单人「SD3 固定 21.6–22.9s」假设在 `#27` 证实不具普适性 |
| **攻略综合提炼 → 最终修订** | `#24` | `research/golden-serpent-subtlety-guide-synthesis` | [guide/guide.md](guide/guide.md)<br>[evidence.md](guide/evidence.md) · [decisions.md](guide/decisions.md) | 综合 `#19–#23` 并收敛出 `#25/#27/#28` 三项专项验证；已按三项验证结果原位修订为最终有效攻略与证据/决策文档（原始 `#24` 初稿留存于原分支）。 | **当前有效最终版本** |
| **专项验证：天赋与机制** | `#25` | `research/golden-serpent-subtlety-talent-verification` | [verification/talent/verification.md](verification/talent/verification.md)<br>脚本：[fetch_kr_talents.py](verification/talent/fetch_kr_talents.py) · [analyze_verification.py](verification/talent/analyze_verification.py) | N=93 严格去重 +23/+24 `CombatantInfo` + 本地 55 场黄金风蛇/其余三首领日志 + 国服客户端 DB2 + Murlok.io 前 50；核实高层 100% 欺诈者、「飘忽不定」主流、装死闪避魔减 0%、心灵手巧下猩红之瓶 10 能量及佯攻/隐匿无踪参数。 | **有效验证依据**（离线脚本可复现） |
| **重复 Issue** | `#26` | — | 无独立文档与分支 | 与 `#27` 重复，爆发策略与攻防联动验证全部归并至 `#27`。 | **重复 Issue（建议关闭，归并至 `#27`）** |
| **专项验证：爆发与攻防联动** | `#27` | `research/golden-serpent-subtlety-burst-verification` | [verification/burst/verification.md](verification/burst/verification.md)<br>脚本：[fetch_burst_supplement.py](verification/burst/fetch_burst_supplement.py) · [analyze_burst_verification.py](verification/burst/analyze_burst_verification.py) | 55 场 +23/+24（48 人、106 次双连舞）+ 补采 18 场 +24 `DamageDone`（含 2 对同玩家对照）+ 12 场战前/战后施法；揭示 `SD3-SB` 影分身（原报告称秘技）双峰与 `2:33–2:40` 雷区、对照 2 轮 vs 3 轮暗刃取舍、实证 152 次无团减波生存梯度与消失应急补隐匿无踪。 | **有效验证依据**（离线脚本可复现） |
| **专项验证：防御策略** | `#28` | `research/golden-serpent-subtlety-defense-verification` | [verification/defense/verification.md](verification/defense/verification.md)<br>脚本：[fetch_defense_supplement.py](verification/defense/fetch_defense_supplement.py) · [analyze_defense_verification.py](verification/defense/analyze_defense_verification.py) | 55 场 +23/+24（92 次斗篷、223 次吐金、14 场双闪避、54 场 G1 对照）+ 补采 6 场吐金 `Debuffs` 与 6 场战前 150s 施法；实证预开斗篷吃吐金、命中后佯攻分支、双佯攻断档边界、`2/7` 闪避变体、提前闪避仅限奇数波、G1 斗篷+佯攻强实证收益。 | **有效验证依据**（离线脚本可复现） |

> **样本独立性提醒**：`#19`、`#20`、`#21` 剖析的是**同一场战斗**（`1fPnAdcbGTBJk28C` Fight 11，敏锐贼 `等一只七影蝶`）；`#23` 增加了同一玩家的第二场战斗（`1PYxd8KL36QpjXMH` Fight 2）。查阅 `#19–#23` 时切勿将它们的一致观察视为多样本独立验证。

---

## 三、已被后续研究修正或否定的早期结论

下表汇总所有已被 `#24` 综合核验及 `#25`、`#27`、`#28` 专项验证修正或否定的早期结论，均忠实于对应验证报告的裁决：

| 早期结论（及来源） | 后续裁决 | 验证后的准确结论 | 验证出处 |
| --- | --- | --- | --- |
| 暗影斗篷卡读条 `0.0s` / 提前 `0.1s` 可盖满蛇之风全部 6 跳（`#20`、`#21`） | **否定** | 蛇之风 6 跳跨度 `5.005s` > 斗篷 `5.000s`，跨 25 场 32 次斗篷 `0/32` 盖满；实战只稳免 5 跳，第 1 波应配佯攻（54 场实证净省中位 ~29.5 万 / `-34.4%`，最低血量中位 `45.5% → 59.4%`）。 | `#22`、`#23`、`#24`、`#28` |
| 吐金在落地前最后 `0.2s` 按佯攻可同时盖住落点与第 3 跳（`#20`） | **否定** | 落点至第 3 跳中位 `5.994s`，提前 `0.2s` 按 `6.0s` 佯攻会在 `T+5.8s` 过期，必然漏掉第 3 跳（173 次吐金仅 `4/173` 四段全盖）；除常规提前佯攻外，满血非大怪期可选**命中后立刻按佯攻**将尾跳降至 `27.7%` 血量。 | `#24`、`#28` |
| 「诱导转向 (`457034`)」属于欺诈者树；保留「装死」时闪避对蛇之风的魔法减伤只是「变薄」（`#21`、`#24` 初稿） | **否定** | 诱导转向属于**死亡猎手**英雄天赋树（高层 `0/93`），欺诈者无法点出；带装死的欺诈者闪避对蛇之风魔法减伤为 **`0%`**，不可排进蛇之风减伤轴。 | `#25` |
| 无团减单佯攻波需留 `20` 点能量给猩红之瓶，第 1 场 G6 剩 `18` 点能量按不出（`#21`、`#24` 初稿） | **否定 → 修正** | 点出高层 `100%` 必点天赋「心灵手巧 (`378427`)」后，猩红之瓶实际仅耗 **`10` 点能量**（未点才需 `20` 点）。 | `#25` |
| 被点吐金「绝对不要交暗影斗篷」（`#21`、`#24` 初稿） | **否定 → 修正** | 55 场中 12 名 +23/+24 玩家共 `19` 次用斗篷处理吐金：其中 **`18` 次命中前预开**全零伤害、`10/10` 补采未挂 `265773`（注：日志无水池事件，不直接证实无金水），另 **`1` 次命中后开启**已承受 `293,749` 落点伤害；后续蛇之风 `19/19` 全活（中位最低 `52.7%`）。预开斗篷属成熟进阶打法（需下波蛇之风有闪避/团减/治疗兜底），仍禁止减益生效后近战秒驱与尾跳前开斗篷。 | `#28` |
| 第 2 轮暗影之刃开在 `2:28–2:32`，第 3 个影舞就会自然落在第 6 波前（`#23`、`#24` 初稿） | **修正（补前提）** | 106 次爆发中 `SD3 - SB` 呈双峰（`21.63s` vs `36.23–37.55s`），仅当第 2 发**影分身**（`280719`，`#27` 原称秘技）留到与第 3 个影舞同开（模式 A）时成立；真正必须避开的是 **`2:33–2:40` 真空带**（`0/12` 达 `≥5/6` 跳）；开在 `2:40–2:50` 时虽与第 2 个影舞重叠（`8/8`），但仅 `4/8` 达 `≥5/6` 跳，**不保证覆盖整波蛇之风**。 | `#27`（最终边界裁决见 `evidence.md`） |
| 2 轮暗刃固定绑定「约 `2:30–2:32` 对齐鲁莽药水」（`#23`、`#24` 初稿） | **修正** | 2 轮确为主流（`46/55 = 83.6%`），但 `20/55` 将爆发药水留给战后走廊（且**圣光潜力**药水同样适用）；3 轮暗刃在 18 场 `DamageDone` 中呈现更高的观察性 Boss 本体 DPS 倾向（非确定性因果收益），代价是战后门外有 `45–68s` 真空期，应按进门 CD、是否逼近 `4:09` 第 4 批召唤与走廊需求决策。 | `#27`（最终边界裁决见 `evidence.md`） |
| 「1/5 斗篷、3/7 闪避」为固定模板，或仅在 `3/7` 与 `2/6` 间二选一（`#20`、`#21`、`#24` 初稿） | **修正 / 补充** | 不存在唯一最优闪避轴；在点出飘忽不定前提下，需按小怪冷却（`-67s/-76s` 锁死 G2）与队伍团减空窗在 **`3/7`**、**`2/6`** 及新增实证的 **`2/7`** 间切换。 | `#24`、`#28` |
| 用第 2 层佯攻接吐金尾跳会导致「下一波蛇之风开始时佯攻还在冷却」（`#24` 初稿） | **精确化边界** | `4/4` 确实 `0/4` 全盖下一波蛇之风，但具体覆盖取决于进吐金时充能余量、Pandemic 刷新机制与其他减伤安排：奇数波多覆前 `3/6` 跳、后 `3/6` 跳断档（偶数波前 `3/6` 跳断档）；若下一波蛇之风本就安排暗影斗篷（且非 G1）则无断档风险。 | `#28` |
| 吐金前提前开闪避双盖尾跳与下一波蛇之风（`#23`、`#24` 初稿） | **限定范围 / 降级** | 仅限**奇数波**（间隔 `3s`，总跨度 `8s ≤ 10s`），偶数波（间隔 `6s`，总跨度 `11s > 10s`）数学上不可行且实证漏后 3 跳；全库仅 G1 见 `2` 例、G3/G7 为 `0/55`，定位为机制可行的进阶可选技巧。 | `#27`、`#28` |
| 活性黄金期间「此后直到战斗结束不要再按一次黑火药」（`#21`） | **修正为条件建议** | 纯漏斗依赖队友顺劈与控场，同层 `13/22` 敏锐贼仍穿插黑火药；队伍清怪慢、残怪逼坦克拉走时需补袖剑风暴防软泥摸 Boss。 | `#24` |
| 第 1 场 `31.15s` 消失续洞悉弱点、全程「零猩红之瓶 / 零生命药水」极限贪输出（`#20`、`#21`） | **舍弃 / 反对** | 前者第 2 场未复现，属临场习惯；后者在无团减裸佯攻波次已实证 `14.3%`（`7/49`）跌破 `20%` 濒死风险，不符合稳定限时底线（注：客户端官方名为**浓缩银月城生命药水** `1295247`）。 | `#23`、`#24`、`#27` |
| 项目旧产物说法：「5 秒法反正好对齐 5 秒蛇之风」「开场第 1 波最痛」（`prototype/golden-serpent-wireframe.md`）与「石像形态消阵风」（`tech_radar`） | **核对否定** | 蛇之风 6 跳跨 `5.005s`，法反最多盖 5 跳（`139/152` 盖 5 跳）；按非坦克最低血量看第 3 波（`23/25 <35%`）高于第 1 波（`18/25`）；石像形态消掉的是 `1.46s` 前的锯齿冲锋流血而非阵风。 | `#22`（第 14 节） |

---

## 四、尚未解决但决定暂缓的问题

### 1. 不影响玩家核心实战决策，明确暂缓的问题

以下问题在 `#19–#23` 的 `research-gaps.md` 中被多次提及，但经 `#24` 与 `#27` 评估，即使彻底查清也不会改变玩家在黄金风蛇上的按键与排轴决策，**不建议继续投入 WCL 配额或研究时间**：

1. **盗贼 `unmitigatedAmount` 多数时候比队友低 5% 的精确来源**（`#20`、`#23`、`#24`）：属于底层伤害结算或未知被动归因，不改变任何操作选择。
2. **第 1 场 G1 斗篷在 `15.999s` 同毫秒按下时，第 1 跳是免疫还是日志丢事件**（`#23`、`#24`）：跨 25 场 `0/32` 全盖已足够得出「不可指望斗篷免 6 跳」的结论。
3. **非爆发期暗影之舞对齐蛇之风（如 G3/G4）是刻意留牌还是巧合对齐秘技冷却**（`#24`、`#27`）：机制收益已成立，无需猜测玩家主观意图。
4. **「飞镖投掷防隐秘之刃溢出」与「开场 10 发黑火药」的精确小数点 DPS 差额**（`#24`）：前者属欺诈者通用单体循环，后者目标已足够明确。
5. **吐金点名是否与站位/距离有关**（`#24`）：近战无法为躲点名远离 Boss 输出，保持点到再应对即可。
6. **2 轮 vs 3 轮暗影之刃的整把钥匙全本最优建模**（`#24`、`#27`）：强依赖车队路线与合波方式，已有 18 场伤害对照与 12 场转场审计足以支撑条件决策规则。

### 2. 已知观测边界（留待后续确有必要时再补证）

1. **暗影斗篷处理吐金时的地面水池生成判定（`#28`）**：WCL 日志无水池生成事件，命中前预开不挂 `265773`、命中后开启同毫秒移除 `265773` 均已实证，但金水是否生成仅能按机制推算；若需 100% 实证需结合实测或第一视角录像。
2. **`CombatantInfo` 中 `TraitNodeID` 到 `SpellID` 的精确 ID 绑定（`#25`）**：本地客户端不含不分语言的 `TraitNodeEntry.db2`，`node 90692` 等节点 ID 未在 ID 层 1:1 绑定 `79008`；但结合 Murlok.io 前 50（78%）、本地 25/25 闪避实测与 4/4 非范围佯攻实测，已足够支撑「飘忽不定为主流」的结论。
3. **奇数波提前开闪避双盖吐金尾跳与蛇之风在 G3/G7 的实证样本（`#27`、`#28`）**：目前全库仅 G1 有 `2` 例实证，G3/G7 为 `0/55`，攻略已按「机制可行的进阶可选技巧」降级标注。

---

## 五、离线复现命令速查

以下专项验证脚本均只读 `data/` 本地缓存（零网络请求，路径经 `battle_analysis/paths.py` 解析）：

```sh
python3 research/golden-serpent-subtlety/verification/talent/analyze_verification.py
python3 research/golden-serpent-subtlety/verification/burst/analyze_burst_verification.py
python3 research/golden-serpent-subtlety/verification/defense/analyze_defense_verification.py
```

如需复现 `#22` 的 74 场跨首领探针（先执行 `make blueprint` 生成时间轴）：

```sh
python3 prototype/strategy_probe.py all --out results/strategy-probe
```
