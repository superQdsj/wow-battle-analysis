# Phase 8.5 · 欺诈者敏锐盗贼独立策略


**续研已完成。** 原冻结候选的六场留出已验证，v2 另行冻结并完成七场独立留出。v2 赢得五场，并新增真实路线补证、真实装备转写及单机制诊断。下文保留第一阶段报告及其当时的状态。 [续研总览](continuation/README.md) · [最新结论](continuation/findings.md) · [冻结 v2 APL](apls/independent-v2.simc)

双目标连续接战时，冻结候选的总 DPS 比 SimC 默认 APL 高 **3.11%**（201 秒）和 **0.35%**（184 秒）。240 秒单目标和 162 秒四目标分别低 **0.55%** 和 **1.24%**。当前证据支持一个有实战验证价值的双目标打法，整套 APL 未达到稳定超越社区的目标。

共同冻结起点为 `697b9fa00341e53513ff79ee6a3a362e4d50a266`，对应 Phase 8 主体提交。策略在 `research/rotation-optimization-gpt` 的独立 worktree 开发，并在 2026-12-07 07:45:50 UTC 冻结。正式留出等待 #36 验收修正后的公共基准。共享 Issue 保持研究发现隔离。 [总 Issue #31](https://github.com/superQdsj/wow-battle-analysis/issues/31) · [Phase 8 #36](https://github.com/superQdsj/wow-battle-analysis/issues/36) · [Phase 8.5 #38](https://github.com/superQdsj/wow-battle-analysis/issues/38)

## 复现

在 worktree 根目录运行。需要 Python 3.10+、SimC `1210-01`、Live DBC `12.1.7.71319`，SimC 提交 `98b7c5e0d0598af4299c36b9dca1d89b25095914`。二进制可用 `--simc /path/to/simc` 指定。本机二进制 SHA-256 为 `415d38f47587387287da85e90833c6f0f1fdb9267e38342ac657545e1ed7c5c8`。

```sh
export PYTHONPATH=.
phase=research/rotation-optimization-gpt

python3 "$phase/experiment.py" calibrate
python3 "$phase/search.py"
python3 "$phase/refine.py"
python3 "$phase/targeted.py"
python3 "$phase/qualification.py"
python3 "$phase/trace.py"
python3 "$phase/log_audit.py" --raw /path/to/historical/rotation-discovery/raw
python3 "$phase/bundle.py"

python3 "$phase/test_research.py"
make accept
```

`calibrate` 只重跑旧 Phase 8 的社区组。三段搜索按顺序重建排名和候选。冻结候选的 A/B、单因素消融和双目标全因子消融都由 `qualification.py` 执行。`trace.py` 核对优先目标伤害。`log_audit.py` 读取历史第三轮原始缓存，SimC 实验可脱离 WCL 缓存运行。原始报告、输入和运行日志均落在 `results/rotation-optimization-gpt/`，已验证的精简汇总随分支交付。

快速直接运行候选。装备、天赋与战斗参数放在 APL 文件前面。

```sh
simc fight_style=Patchwerk desired_targets=2 fixed_time=1 max_time=201 \
  vary_combat_length=0 optimal_raid=1 deterministic=1 threads=1 \
  seed=6231511 iterations=951 \
  research/simc-feasibility/profiles/didada_base.simc \
  research/rotation-optimization-gpt/apls/independent.simc
```

正式复现的命令和公共验收清单格式见实验设计。向验收者提供新的公共基准与冻结 SHA 后，可原样执行留出。 [实验设计](experiment-design.md) · [冻结清单](freeze.json)

## 交付物

| 产物 | 内容 |
| --- | --- |
| [独立 APL](apls/independent.simc) · [社区对照入口](apls/community.simc) | 独立动作优先级和引擎原生的默认对照 |
| [发现与玩家建议](findings.md) | A/B 对比、机制、适用范围和泛化边界 |
| [逐条规则来源](provenance.md) · [探索记录](exploration-log.md) | WCL 证据、机制推导、搜索过程和失败方向 |
| [资格实验](evidence/qualification.json) · [双目标全因子](evidence/ablation_2x2x2.json) · [单因素消融](evidence/ablation_one_factor.json) | 各种子结果、DPS/TTK、环境哈希与模拟诊断 |
| [优先目标伤害](evidence/priority_trace.json) · [历史 WCL 耗点审计](evidence/wcl-spends.json) · [资源记录](evidence/resources.json) | 逐次模拟证据、真实事件 JSON Pointer 和累计资源 |
