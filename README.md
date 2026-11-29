# 战斗分析生产流程

需要 Python 3.10 或更新版本。第十一阶段从 WCL 原始 JSON 重新计算矩阵、覆盖、时点分布和异常，再生成攻略输入。

## 重放第九阶段十场

```sh
python3 main.py --encounter 2139 --mechanic 1311987 \
  --samples 10 --key-level 24 --healer holy-paladin \
  --offline --output ./results
```

默认队列来自 `phase9/cohort.json`。有历史原始缓存时，上述命令可以离线重放。新检出若缺少原始缓存，可设置 `WCL_CLIENT_ID` 和 `WCL_CLIENT_SECRET`，去掉 `--offline` 后运行。采集器会按报告、Fight、Boss 和指定尝试缓存分页结果，完整下载并校验后再发布缓存。输出目录使用新目录或空目录。

使用 `--discover` 可按 WCL 榜单发现新的同条件样本，使用 `--ranking-pages` 指定扫描页数。黄金巨蛇队列要求每场各有一名神圣骑士和敏锐盗贼、同版本、+24 或指定层数成功击杀，且玩家不跨队重复。榜单页和原始数据缓存在 `--cache` 指定的目录，默认 `.wcl-cache`。需要重新查询榜单时可指定新的缓存目录。

也可用 `--manifest roster.json` 指定报告。每条至少包含 `code` 和 `fight`，可加 `pull` 选择具体 Boss 尝试。未指定且存在多次尝试时，自动选择唯一成功击杀的尝试。清单也可以加 `raw` 提供现有原始数据目录。自定义清单中的相对 `raw` 路径按清单目录解析。

## 产物与统计口径

| 文件 | 内容 |
| --- | --- |
| `guide-input.md` | 可直接交给 AI 的攻略资料，含逐轮时钟、覆盖、施法分布与骑士排班 |
| `statistics.json` | 逐场及逐轮统计、逐次施法、Buff 证据与分布 |
| `team-*/matrix.md`、`team-*/evidence.json` | 全队矩阵及逐条证据 |
| `sample-index.json` | 队号、战斗、Boss 尝试、原始缓存目录与分析文件 |
| `anomalies.json` | 事件对账、证据引用校验、异常段数、未匹配事件和未分类实吸 |
| `skill-review.json` | 审核候选、观察类型、队伍和原始事件 |
| `regression.json` | 完整十场冻结队列的 80 ms 控制组核对，以及 100 ms 口径带来的字段差异 |

证据中的 `文件名#JSON Pointer` 以各队的原始缓存目录为基准。黄金巨蛇的分段窗口从段内第一笔伤害起算。吸收按攻击者、受击者、伤害技能与时间差匹配，要求候选伤害唯一。分段容差与吸收容差分别配置为 100 ms。其他已配置机制沿用各自设置。

盗贼时点以本人该轮首笔已记录伤害为零点。同队、同轮、同一技能的最早施法记为首次记录。后续施法需要唯一关联 Buff，并有证据表明覆盖延伸到更晚的段，才记为补覆盖。其他后续施法记为待确认。闪避的覆盖仅表示时间重叠。

技能审核从机制附近的施法、伤害窗口内的 Buff 事件及机制实吸提取候选。首次出现时为 `pending`。使用 `--skill-reviews` 提供审核 JSON，按技能 ID 记录 `status`、`note` 和带 `code`、`fight`、`ref` 的 `sources`。状态支持 `observed_only`、`reviewed_non_defensive` 和 `reviewed_defensive`。队列会保留观察原文，复现包含该审核来源的样本时会验证它。若确认了技能的归因规则，再更新 `battle_analysis/skills.py` 并重跑。队 3 的 428488 已有实吸证据，目前为 `observed_only`。

## Arc Lightning 返伤证据

Phase 13/14 的结构化输出在 Arc Lightning 候选下提供 `damageDoneEvidence`。按报告、战斗、日志修订、施法者和时间窗口缓存。独立补采实验保存的完整请求与响应可导入同一个缓存根目录。

```sh
python3 -m battle_analysis.damage_done --cache .wcl-cache \
  path/to/damage-done-request.json path/to/damage-done-response.json
```

`python3 -m phase13.run --no-guide` 和 `python3 -m phase14.analyze_cohort` 默认只读取补采缓存。可用 `--damage-done-cache` 指定其他缓存根目录。提供 WCL 凭据后，显式加 `--collect-damage-done` 才会查询缺失窗口。同一事件匹配多个候选时，记录在 `ambiguousEvents` 中。没有唯一返伤证据时，技能结果仍待确认。返伤记录里的技能是返伤技能，触发法术的关联来自同一施法者和结算时序。

## 回归

```sh
python3 -m unittest discover -s tests -v
```

十场集成测试需要原始缓存。完整重放会核对第九阶段逐场、逐轮和逐次施法结果的冻结摘要指纹，然后输出新口径的差异。冻结指纹来自原始 `phase9/comparison.json` 的 `samples`、`byRound` 和 `timing`。
