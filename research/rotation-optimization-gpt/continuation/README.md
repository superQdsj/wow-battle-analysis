# Phase 8.5 续研 · 从双目标优势到稳健性验证

冻结 v2 在原版默认 APL 的七项独立留出中赢了五项，距离全场景稳定超越仍差两项。新增证据支持双目标优先伤害、小幅固定血量击杀收益和特定多目标爆发规则。极高急速档的波次结论依赖舞时长建模，两套 WCL 装备转写则在两种机制设定下均保持正收益。研究保留了上一版 APL、冻结清单及当时的发现。 [续研结论](findings.md) · [上一版 APL](../apls/independent.simc)

| 交付物 | 用途 |
| --- | --- |
| [冻结 v2 APL](../apls/independent-v2.simc) · [冻结清单](v2-freeze.json) | 完整独立策略、注册场景、随机种子、版本与哈希 |
| [研究过程与来源](research-log.md) | 搜索、规则来源、模型实验及未能突破的方向 |
| [v1 原留出](evidence/v1-holdout.json) · [v2 正式留出](evidence/v2-holdout.json) | 置信区间、种子方向与角色、环境校验 |
| [时长扫描](evidence/curve.json) · [消融](evidence/v2-ablation.json) · [优先目标](evidence/v2-priority.json) | 社区端点行为、规则贡献和逐目标伤害 |
| [机制开关](evidence/v2-sensitivity.json) · [单机制干预](evidence/model-probe.json) · [真实构筑](evidence/real-build.json) | 定位高急速模型敏感性并复核常见属性 |
| [路线原始证据索引](evidence/wcl.json) · [属性来源](evidence/real-build-sources.json) · [累计资源](evidence/resources.json) | 原始 WCL 事件 JSON Pointer、装备转换、历时和资源 |

## 从仓库根目录复跑

基准继续采用 SimC `1210-01`、Live DBC `12.1.7.71319` 和 `98b7c5e0d0598af4299c36b9dca1d89b25095914`。使用你授权的现有公共基准 `697b9fa00341e53513ff79ee6a3a362e4d50a266`，不必把 #36 当作运行依赖。所有常规 SimC 组以同一固定角色文件、战斗环境、可观察事件、种子和迭代数成对运行。各入口接受 `--simc` 和 `--jobs`。原始 `simc` 输入、完整报告和战斗日志落在 `results/rotation-optimization-gpt/`。

```sh
export PYTHONPATH=.
phase=research/rotation-optimization-gpt/continuation

python3 "$phase/archive_validation.py"
python3 "$phase/validate.py"
python3 "$phase/validate.py" --sensitivity
python3 "$phase/attribution.py"
python3 "$phase/attribution.py" --priority
python3 "$phase/real_gear.py"
python3 "$phase/test_continuation.py"
make accept
```

重新搜索时按下列顺序运行，末尾产出新的开发排名与选择。交付版本的 APL 及哈希已冻结。各研究场景由 `protocol.py` 和各入口声明；原 v2 七场留出在选择结束前未运行。若重新搜索使用已公开的留出结果，应对新候选注册不同场景与种子。

```sh
python3 "$phase/study.py"
python3 "$phase/windows.py"
python3 "$phase/priming.py"
python3 "$phase/robust.py"
python3 "$phase/waves.py"
```

诊断和数据重建命令。使用原 SimC 源文件检查显式默认 APL 与二进制原生默认行为一致。单机制诊断仅在结果目录中构建替代二进制，需已编译锁定版本的 Unix Makefiles 构建目录及 `compile_commands.json`。归档的 WCL 装备可直接复跑；`--raw` 用于重新生成 profile。路线重新下载需要 WCL v2 凭证，若已有缓存，请用 `--offline` 重跑。

```sh
stocks=/path/to/simc/ActionPriorityLists/default/rogue_subtlety.simc
python3 "$phase/temporal.py" --stocks "$stocks" --candidate research/rotation-optimization-gpt/apls/independent-v2.simc
python3 "$phase/tail_probe.py" --stocks "$stocks"
python3 "$phase/model_probe.py" --simc-build /path/to/simc/build
python3 "$phase/wcl_route.py" --offline
python3 "$phase/real_gear.py" --raw /path/to/historical/rotation-discovery/raw
python3 "$phase/publish.py"
```

### 统计口径

v2 正式留出每组每场 4 × 1,500 有效迭代。SimC 每次多跑一个热身，完整样本数量与 SimC 报告均值均由脚本校验。基于种子块等权合并的均值差，以大样本标准误构造区间。七项 DPS 和一项固定血量 TTK 用 Bonferroni 控制 95% 区间族。要求全部 DPS 区间下界为正，TTK 区间上界为负，所有种子方向一致。诊断与规则消融使用各自的独立种子，95% 区间用于判断方向和效应量。

时长扫描的「默认 APL 去掉结束估计」和局部模型二进制均是对称实验中的**诊断对照**。正式判定只比较原生未改默认 APL。v2 的时间表达式只计算已出现增援和个人冷却的相对经过时间，不使用 SimC 的战斗结束时刻、目标预计死亡时间或未来事件。 [统计及场景注册](v2-freeze.json)
