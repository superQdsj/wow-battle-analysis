# 从高层日志发现敏锐盗贼输出手法

在诸王之眠黄金风蛇（2139）的 39 场 +23/+24 击杀中，仅从施法、资源、光环与命中事件出发，发现并复现了暗影之舞与影分身的搭配、暗影技巧回补后的连打终结、暗影之刃与主动饰品联用，以及单体向顺劈变化时的技能选择。开场时同一只活化守卫仍在受伤的现象在 39 场都出现。这里的首领起手需要放进整条路线的资源和冷却安排里看。

仅用重建的连击点预测下一次核心动作属于生成还是终结，+24 前向留出准确率为 **77.7%**，多数类参照为 **50.9%**。这个规则仍有 273 次预测错误。满点时继续用生成技占满点节点的 **29.5%**，说明还需要考虑暗影技巧等状态。日志能提供可执行的局部判断，完整技能优先级、最优时序与换打法的收益仍需要额外证据。

- [发现、留出验证、反例及后续方向](findings.md)
- [面向玩家的复盘与输出要点](player-guide.md)
- [数据可观测性与 WCL 字段探针](observability.md)
- [留出前冻结的假设与判据](hypotheses.md)
- [样本清单](samples.json)与[逐场结果、原始证据指针和 SHA-256](snapshot.json)
- [研究记录](progress.md)

![39 场首轮暗影之舞、暗影之刃和卢彻的召唤](burst-timing.png)

每行是一场，按首轮战内暗影之刃排序。横轴相对 WCL Boss 窗口起点，紫色范围为第一次卢彻的召唤前后约 5 秒。

## 第二轮逐招验证

追加 8 名独立玩家，验证了诡谋承袭准备、影分身与致命一击冲突时的选择，以及暗影之刃内的双舞节奏。另做了两场定向位置补采。

- [第二轮优先级研究与复现](priority-findings.md)
- [站位、充能和天赋补采](supplemental-observability.md)

## 第三轮完整输出手法

复用原 47 场，再以 12 名新玩家检验逐招条件，从满点分歧延伸到完整的双舞、小舞和普通阶段。

- [第三轮报告与离线复算](round3-findings.md)
- [玩家输出手法与完整回放](player-guide.md)
- [冻结判据](round3-hypotheses.md) · [新样本](round3-validation.json) · [逐玩家结果](round3-scorecard.json) · [带原始事件的时序案例](round3-cases.json)

## 如何复现

在仓库根目录运行。脚本通过 `battle_analysis.paths` 使用共享主 worktree 的 `data/`，或使用 `WOW_DATA_ROOT` 指向已有数据。Boss 元数据和敌方施法需要 `samples.json` 所列的原始缓存。WCL 源文件、查询、逐场明细都走 `results/rotation-discovery/`。本分支包含样本标识、统计结果、证据指针和输入哈希。离线可复算所需的原始 WCL 响应保留在本 worktree 的 `results/`。

有 raw 缓存时直接运行离线命令。若需补采，先导入现有 WCL 环境变量，例如在链接 worktree 中从主 worktree 加载已经配置的 `.env`。报告 revision 如有变化，脚本会报错。重新采集时需要同时更新对应的 Boss 元数据与敌方施法后再核对差异。

```sh
export PYTHONPATH=.
# 缓存缺失时使用 WCL v2，已有的 raw 响应直接复用
for cohort in discovery holdout transfer same-era; do
  python3 research/rotation-discovery/collect.py "$cohort"
done
python3 research/rotation-discovery/probe.py

# 以下可离线执行
for cohort in discovery holdout transfer same-era; do
  python3 research/rotation-discovery/collect.py "$cohort" --check
  python3 research/rotation-discovery/analyze.py "$cohort"
done
python3 research/rotation-discovery/export.py
cmp results/rotation-discovery/snapshot.json research/rotation-discovery/snapshot.json

# 图表依赖 Matplotlib，便于独立重画
uv run --no-project --with matplotlib python research/rotation-discovery/plot.py
```

`cohort.py` 可仅用本机元数据重建候选清单。默认写到 `results/`，作为复现时的核对。固定研究样本以提交的清单为准。此研究没有改动核心分析引擎。
