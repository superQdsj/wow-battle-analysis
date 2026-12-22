# 纸面原型：黄金巨蛇 · 奶骑视角

先从玩家需求出发写出"理想的一页攻略"，再给每句话标注数据来源，找出数据侧真正需要补的东西。这一页不是生产代码，也不是正式攻略。

- [index.html](index.html)：页面原型，直接用浏览器打开。右上角的"数据来源标注"会切换到审阅模式，每句话旁边显示来源，页面底部显示缺口清单。
- [pressure.py](pressure.py)：全队承伤压力的探索脚本，按每秒和每轮风、吐金、甩尾分别统计。

## 页面结构（结论优先）

1. 一句话定性加三条事实：65 秒循环、8 阵风阵阵都疼、开场 45 秒最难。
2. 四行时间轴：把 4 个 65 秒循环叠起来，背景是全队每秒承伤，可以叠加高层奶骑在每阵风交的技能。
3. 技能卡：Boss 的 4 个技能加开场守卫，每张卡写发生什么、对你有什么影响、怎么处理。
4. 你的 8 阵风：20 名高层奶骑在每阵风交技能的比例，最后一行总结"这阵风靠什么过"。
5. 你可能没注意到：从数据中挑出的 4 条细节。
6. 零交流的野队：你的节奏如何成为全队的默契。

## 来源标注

| 标注 | 含义 |
| --- | --- |
| 日志实测 | 直接来自原始事件统计 |
| 推算 | 由实测数据推导，或对行为意图的合理解释 |
| 需要新数据 | 现有缓存或分析覆盖不到 |
| 需要人工判断 | 数据给不出答案，需要高层玩家解读 |

## 主要数字的出处

| 结论 | 来源 |
| --- | --- |
| 65.015 秒循环，25/25 场 | `results/boss-2139-all25/report.md` 中的 Detected cycle |
| 每阵风全队承伤约 1.1 倍总血量，最低血线 20%–30% | `pressure.json` 中的 `rounds.serpentine_gust`（伤害窗口为读条后 8 秒，按全队最大血量之和归一） |
| 前两次吐金 105% / 94%，之后约 65%–71% | `pressure.json` 中的 `rounds.spit_gold` |
| 每阵风的奶骑技能比例 | `results/defensives-2139/report.md` 的 Cycle / slot matrix；复仇之怒和集结按"风读条前 13 秒到后 5 秒"重新统计 |
| 第一阵风无敌加牺牲：12/20 名开无敌，其中 9 名同时给牺牲 | `results/defensives-2139/events.json`；在 `1fPnAdcb…`、`DTNp3wMR…`、`kbFvg7yY…` 三场原始 `damage-taken` 中核对过：无敌期间风为 `hitType 10`（免疫），牺牲转移（6940）伤害为 0 |
| 是否开无敌与第一轮是否被吐金点名无关（6/10 对 6/10） | 探索统计，未固化为脚本 |
| 25 场 0 人死亡 | `pressure.json` 中的 `deaths` |

## 复现

```sh
export WOW_DATA_ROOT=<主工作区>/data
python3 -m battle_analysis.boss_timeline --encounter 2139 \
  --cache $WOW_DATA_ROOT/wcl --cache $WOW_DATA_ROOT/wcl/research-v1/kings-rest-extra-2139 \
  --include-supplementary --output results/boss-2139-all25
python3 -m battle_analysis.defensive_strategy --boss-dir results/boss-2139-all25 --output results/defensives-2139
python3 prototypes/holy-paladin-serpent/pressure.py
```
