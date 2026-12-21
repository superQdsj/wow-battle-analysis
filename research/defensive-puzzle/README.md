# 10 秒减伤拼图：交互式减伤排轴雏形（Issue `#41`）

- **状态**：雏形，等待选方向。三个可点原型共用一套模型，不是成品。
- **切片**：诸王之眠「黄金风蛇」（Encounter `2139`）× 敏锐盗贼，本地缓存里 59 场击杀（+22 ×1、+23 ×20、+24 ×38）。
- **入口**：本地直接用浏览器打开 [`prototypes/index.html`](prototypes/index.html)，无需服务器、无网络请求（字体除外）。

## 一、结论先行

| 原型 | 形态 | 玩家做什么 | 适合 |
| --- | --- | --- | --- |
| **A 时间轴拼图** [`timeline.html`](prototypes/timeline.html) | 桌面，真实时间轴 | 把手牌（斗篷 / 闪避 / 消失 / 影舞 / 瓶 / 药水）拖到蛇之风上，冷却条自动往后推并写出几点转好 | 写攻略的人、想理解“为什么”的玩家、和治疗坦克对团减 |
| **B 波次棋盘** [`grid.html`](prototypes/grid.html) | 手机，一波一行 | 每行一排开关，冷却中自动变斜线；每行一条“漏风血条” | 想自己改轴、但只有手机的玩家 |
| **C 10 秒卡片** [`ten-second.html`](prototypes/ten-second.html) | 进本前，零操作 | 只答 5 个问题，工具自己排，只列这把要记的 3–5 件事，条件一改就标出“变了” | 真正只有几十秒的玩家 |

**我的建议**：不必三选一，它们正好是同一个模型的三层深度——**C 当默认入口**（结论优先），点“我要自己改”展开成 **B**，桌面或攻略页嵌 **A**（证据层）。如果只能先做一个，做 C：它最贴近 issue 的“10 秒”，而且最能检验模型推荐是否靠谱；A/B 的“自己拼”更有趣，但玩家真正进本前不会去拖块。

## 二、切片与主要取舍

1. **先做 1 Boss × 1 专精，但数据结构按可复用来写。** 黄金风蛇是最适合排轴的 Boss：7 技能循环周期中位 `65.015s`、标准差 `18ms`、25/25 匹配（`make blueprint` 的 `cycles.json`）；8 波蛇之风首跳时间在 59 场里稳定在 0:16 / 0:44 / 1:21 / 1:49 / 2:26 / 2:54 / 3:31 / 3:59。拼图需要的结构只有三块，换 Boss/专精时逐块替换：
   - **Boss 时刻表**：波次、吐金、召唤、守卫（由 `extract_wave_pressure.py` 从缓存抽取，`puzzle-data.js`）；
   - **手牌**：技能 ID、冷却、持续、减伤系数（`puzzle-core.js` 的 `SKILLS` / `MODEL.f`）；
   - **条件**：只问会改变排法的事（下条）。
2. **条件只问 5 件事**：天赋（飘忽不定 / 装死）、哪几波有团减、进门前 1 分钟内交过哪个 2 分钟大招、第 2 轮暗影之刃大概几点、打不打得到第 8 波。其他攻略分支（吐金预开斗篷、奇数波提前闪避等）留在攻略里，不进工具。
3. **佯攻不当拼图块。** 每波都按、2 层充能，放进来只会让操作翻倍；工具假设每波都有。
4. **观察 / 推算 / 推荐三种说法外观不同**（`puzzle.css` 的 `.tag.obs/.est/.rec`）：实线框是日志里看到的，虚线框是模型算的，青色底是自动推荐。玩家手摆的块是黑色，推荐的是青色。
5. **导出两种。** MRT 战术板（`{time:m:ss}` 倒数 + `{spell:id}` 图标，提前 3 秒提醒）；一句发给队友的话，重点不是“我会交什么”，而是“第几波我薄、团减往这放”“第几波团减和我大招重了可以挪”——这才是队友能用上的信息。

## 三、红黄绿怎么定：模型推算对着日志观察

每波亮灯看“坏情况（最差一成）还剩多少血”：`< 22%` 红（危险）、`22–30%` 黄（吃紧）、`≥ 30%` 绿（稳）。

```text
m      = Π 各层系数      佯攻 0.6 · 斗篷 0.3（只稳盖 5/6 跳）· 闪避 0.8（飘忽不定；装死为 1）
                         隐匿无踪 0.9（半截 0.95）· 团减 0.85
坏情况剩血 = 100 − 25 − 93·m − 守卫项 + 回血        一般剩血 = 100 − 15 − 76.7·m − 守卫项 + 回血
守卫项（仅第 1 波，活化守卫在场 56/59）：坏 14×0.6、一般 10×0.6；回血：猩红之瓶 +15、生命药水 +30（拍的数）
```

常数用敏锐贼自己身上蛇之风每一跳挂着的光环分组标定（412 个“敏锐贼 × 波次”，最低血量 = 首跳 −0.2s 到末跳 +0.8s 内任意受伤事件的 `hitPoints/maxHitPoints` 最小值）：

| 防线（观察分组） | 样本 | 观察中位 | 观察最差一成 | 跌破 20% | 推算一般 | 推算坏情况 | 代表事件 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 只按佯攻 | 60 | 39.0% | 19.0% | 8/60 | 39% | 19% | `189gnHqXw3rWC4Qa-20-2139-auto/damage-taken-01.json#/data/reportData/report/events/data/207` |
| 佯攻 + 团减 | 32 | 50.6% | 26.0% | 3/32 | 46% | 28% | `189gnHqXw3rWC4Qa-20-2139-auto/damage-taken-01.json#/data/reportData/report/events/data/467` |
| 佯攻 + 半截隐匿无踪 | 52 | 45.8% | 25.4% | 2/52 | 41% | 22% | `189gnHqXw3rWC4Qa-20-2139-auto/damage-taken-01.json#/data/reportData/report/events/data/145` |
| 佯攻 + 隐匿无踪 | 53 | 44.7% | 32.0% | 0/53 | 44% | 25% | `189gnHqXw3rWC4Qa-20-2139-auto/damage-taken-01.json#/data/reportData/report/events/data/257` |
| 佯攻 + 闪避 | 23 | 48.2% | 30.4% | 0/23 | 48% | 30% | `189gnHqXw3rWC4Qa-20-2139-auto/damage-taken-01.json#/data/reportData/report/events/data/364` |
| 半截隐匿无踪 + 团减 | 57 | 53.3% | 33.4% | 1/57 | 48% | 30% | `issue-18-party-timelines/runs/1MFyXncVjKG94tYZ-7/1MFyXncVjKG94tYZ-7-2139-2/damage-taken-01.json#/data/reportData/report/events/data/183` |
| 隐匿无踪 + 团减 | 36 | 61.1% | 31.6% | 0/36 | 50% | 32% | `issue-18-party-timelines/runs/1MFyXncVjKG94tYZ-7/1MFyXncVjKG94tYZ-7-2139-2/damage-taken-01.json#/data/reportData/report/events/data/486` |
| 闪避 + 团减 | 24 | 55.7% | 41.6% | 1/24 | 54% | 37% | `issue-18-party-timelines/runs/1MFyXncVjKG94tYZ-7/1MFyXncVjKG94tYZ-7-2139-2/damage-taken-01.json#/data/reportData/report/events/data/429` |
| 暗影斗篷（+佯攻） | 70 | 64.9% | 38.5% | 1/70 | 71% | 58% | `189gnHqXw3rWC4Qa-20-2139-auto/damage-taken-01.json#/data/reportData/report/events/data/71` |

（代表事件指针相对数据根 `data/wcl/`。）

**这张表说明什么、不说明什么：**

- 梯度和历史研究的结论一致：只按佯攻的波次 8/60 跌破 20%，多叠一层闪避或盖满的隐匿无踪后降到 0。
- 分组是观察，不是因果：没有控制装等、治疗、是否刚被点吐金，也没有区分波次。
- 模型在两处有已知偏差，界面里照实写了：**斗篷推算偏乐观**（日志里的斗篷多交在第 1 波守卫在场和奇数波刚吃完吐金时）；**隐匿无踪推算偏悲观**（日志里盖满隐匿无踪的波次最差一成 32%，模型只给 25%，可能是会对齐影舞的玩家本身更稳）。
- 自动排轴（`solve`）在所有合法的斗篷 / 闪避 / 消失组合（2 分钟冷却，每样至多 2 次）里穷举，再贪心补影舞、猩红之瓶和药水；代价 = 红灯 100、黄灯 8（按该波出现概率加权，第 8 波只有 31/59 场打到）+ 消失 4、瓶 2、药水 3、影舞 1、团减重叠 3。它只认模型，不认攻略惯例：例如团减全在奇数波时，它会把斗篷挪去 2/6 波，第 1 波只剩“影舞 + 团减”（黄灯）；此时第 1 波的说明里会附上研究里的强实证（54 场对照，“斗篷 + 佯攻”最低血量中位 59.4% vs 只按佯攻 36.9%）。

各波全队非坦克的压力底色（同一脚本输出，`puzzle-data.js` 的 `waves`）：

| 波 | 首跳 | 场数 | 守卫在场 | 半数非坦克挂团减 | 非坦克最低血中位 | 跌破 35% | 代表施法 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 1 | 16.0s | 59 | 56 | 10 | 41.8% | 36% | `189gnHqXw3rWC4Qa-20-2139-auto/casts-enemies-01.json#/data/reportData/report/events/data/6` |
| 2 | 44.0s | 59 | 9 | 38 | 39.8% | 42% | `…/casts-enemies-01.json#/data/reportData/report/events/data/14` |
| 3 | 81.0s | 59 | 1 | 19 | 36.5% | 47% | `…/casts-enemies-01.json#/data/reportData/report/events/data/23` |
| 4 | 109.0s | 59 | 0 | 22 | 41.3% | 34% | `…/casts-enemies-01.json#/data/reportData/report/events/data/30` |
| 5 | 146.0s | 59 | 0 | 12 | 43.0% | 33% | `…/casts-enemies-01.json#/data/reportData/report/events/data/39` |
| 6 | 174.0s | 59 | 0 | 35 | 42.7% | 33% | `…/casts-enemies-01.json#/data/reportData/report/events/data/46` |
| 7 | 211.1s | 58 | 0 | 28 | 40.2% | 41% | `…/casts-enemies-01.json#/data/reportData/report/events/data/55` |
| 8 | 239.1s | 31 | 0 | 9 | 42.7% | 35% | `…/casts-enemies-01.json#/data/reportData/report/events/data/62` |

团减最常落在第 2、6、7 波，所以“2/6/7 波有团减”是默认预设。

## 四、数据契合度与缺口

**已经够用的**：Boss 时刻表（毫秒级稳定）；每波压力底色；敏锐贼按防线分层的最低血量（412 个样本）；冷却、充能、天赋对闪避的影响（引用历史研究里已经过客户端核验的结论：飘忽不定闪避对风 20%、装死 0%；进门前 67 秒内交过闪避会卡掉第 2 波）。

**模型里没有、需要时再补的**（都在原型总览页“还不知道的”里列给玩家看）：

1. **入风血量**：奇数波吐金第 3 跳后 3 秒就来风，被点名的两个人进风时血不满。日志里有点名（`1306736`）和吐金跳伤，可以按“这波我被点了”加一个条件。
2. **团减强度**：所有团减按 −15%。光环掌握、盘魂壁障、反魔法领域、集结呐喊差别很大，`knowledge/defensive-skills.json` 已经有光环 ID，可以按具体技能分档。
3. **影舞可用性**：现在只判断“第 6 波能不能对上”（按第 2 轮暗刃时间），没有模拟能量、连击点和影舞充能，对齐影舞的输出代价按固定小成本。
4. **回血数值**：猩红之瓶 +15%、生命药水 +30% 是拍的，没有用日志校准。
5. **MRT 语法**：`{time:m:ss}` 是否按首领开怪计时、在大秘境里是否触发，需要进游戏核对。
6. **只有一个专精**：手牌和系数是敏锐贼的；换专精要重新标定 `MODEL.f`，标定脚本的分组逻辑可以照搬。

## 五、下一步可以怎么走

1. **选定方向后收敛成一个页面**（建议 C 为入口 + B 为展开层），把 A 的时间轴做成攻略页里的插图。
2. **抽象出 `boss + spec` 两个 JSON**：Boss 时刻表已经能从 `boss_timeline` 的 `cycles.json` 自动生成；专精手牌从 `defensive-skills.json` 取冷却和类型，只有减伤系数需要人工核验 + 日志标定。下一个候选是同副本的部族议会（多阶段、有返场，能检验结构是否够用）。
3. **从个人拼图走向队伍拼图**：团减空窗本质是治疗/坦克的排轴。同一条时间轴上让治疗摆团减、DPS 摆个人减伤，“空窗”和“重叠”就从提示变成能直接拖动解决的东西；导出的话术也能变成一张全队 MRT。
4. **“你为什么会死”**：现在的漏风条是模型推算。下一步可以接真实日志：选一场自己的记录，把那波每一跳实际挂着的光环和掉血叠到同一张漏风图上，直接看到“这跳没盖到”。

## 六、复现

```sh
# 只读本地缓存（data/wcl），输出 results/defensive-puzzle/wave-pressure.json，并刷新原型用的数据包
python3 research/defensive-puzzle/extract_wave_pressure.py --bundle research/defensive-puzzle/prototypes/puzzle-data.js
```

文件说明：

| 文件 | 内容 |
| --- | --- |
| [`extract_wave_pressure.py`](extract_wave_pressure.py) | 抽 Boss 时刻表、每波压力、敏锐贼防线分组；零网络请求，路径经 `battle_analysis/paths.py` |
| [`prototypes/puzzle-data.js`](prototypes/puzzle-data.js) | 上面脚本生成的数据包（勿手改） |
| [`prototypes/puzzle-core.js`](prototypes/puzzle-core.js) | 共用模型：冷却推演、风险模型、自动排轴、MRT/话术导出 |
| [`prototypes/puzzle.css`](prototypes/puzzle.css) | 共用样式（观察/推算/推荐三种标签、红黄绿、漏风条） |
| [`prototypes/index.html`](prototypes/index.html) | 总览：三个原型对比 + 模型对照日志的标定图 |
