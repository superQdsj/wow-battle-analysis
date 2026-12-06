# Phase 7：输出理论到 SimulationCraft APL 的转换与一致性验证

> **对应任务**：GitHub Issue #35（Epic #31） · **工作分支**：`research/rotation-apl`（基于 `integrate/rotation-validation@fa99409`）
> **冻结输入**：Phase 4 Policy `v1.0.0`（`research/rotation-policy/policy.json`，SHA-256 `4f34c60a5e35208be3360fb9242fa7bd69d8da7f9d53e08f74602b7e58d2ffab`）
> **锁定模拟环境**：`SimulationCraft 1210-01 for World of Warcraft 12.1.7.71319 Live`（分支 `midnight`，commit `98b7c5e0d0598af4299c36b9dca1d89b25095914`）

本目录将 Phase 4 冻结的欺诈者敏锐盗贼独立输出理论转换为可在 Phase 6 锁定 SimC 环境中稳定运行的自定义 APL，建立严格的六类来源隔离（日志实证 / 已知机制 / 实时语义改进 / 推导爆发启动假设 / 最小必要兜底 / 完整社区兜底），并通过将 SimC 逐招决策前状态直接喂回 Phase 4 冻结决策引擎完成自动化一致性核验，为下游 **Phase 8（DPS 对照与消融实验）** 提供可直接调用的策略矩阵与独立规则开关。

> **合规与冻结声明**：本阶段未修改 Phase 4 冻结理论（`research/rotation-policy/`）、未修改核心引擎（`battle_analysis/`、`knowledge/`、`data/`）及 `research/README.md`；未删减 SimC 社区默认 APL 的任何一行决策逻辑；仅完成可运行转换、冒烟模拟、一致性校验与归因核验，未提前开展完整大规模 DPS 消融实验。

---

## 一、目录结构与交付物

| 文件 | 职责 |
| --- | --- |
| [`generate_apl.py`](generate_apl.py) | 纯 Python 3.10+ 标准库 APL 生成器：校验冻结 `policy.json` SHA-256 与 `MECH-010` 构筑守卫，生成 5 套标准 `.simc` 策略与 `mapping.json`，并提供完整 Phase 8 消融/替换 CLI 与 Python 接口 |
| [`mapping.md`](mapping.md) / [`mapping.json`](mapping.json) | Phase 4 全部 27 条 `rule_id` ↔ SimC APL 逐条映射、六类来源隔离表、候选集单目标落点决策依据、近似/差异说明与 Phase 8 开关清单 |
| [`apls/`](apls/) | 生成的可运行 SimC 策略档案（共 5 套）：<br>• [`community_baseline.simc`](apls/community_baseline.simc)：SimC 社区默认 APL 基线对照<br>• [`research_minimal_fallback.simc`](apls/research_minimal_fallback.simc)：策略 A（独立研究规则 + 推导爆发启动假设 + 最小必要兜底，35 行）<br>• [`research_empirical_only_minimal.simc`](apls/research_empirical_only_minimal.simc)：中间对照 A0（纯 Phase 4 默认启用 15 条实证规则，零爆发启动假设 + 最小兜底，28 行）<br>• [`research_community_fallback.simc`](apls/research_community_fallback.simc)：策略 B（独立研究规则 + 推导爆发启动假设 + 100% 完整社区默认 APL 兜底，80 行）<br>• [`research_empirical_community_fallback.simc`](apls/research_empirical_community_fallback.simc)：中间对照 B0（纯 Phase 4 默认启用 15 条实证规则 + 100% 完整社区默认 APL 兜底，73 行） |
| [`verify_parity.py`](verify_parity.py) | 自动化校验与归因脚本：运行 5 套策略的 240s / 100M HP 冒烟模拟、单迭代逐招全状态 `PolicyEngine` 一致性核对、低能量降级对照、96 行超 86-marker 压力测试及 15 项 Phase 8 开关冒烟 |
| [`parity-report.md`](parity-report.md) | 一致性校验报告：5 套策略覆盖与三类/六类来源归因、100.0% 逐招一致性结果、86 行 marker 上限实测与无折叠方案、以及闭环模拟暴露的 4 项理论缺口 |
| [`attribution-summary.json`](attribution-summary.json) | `verify_parity.py` 产出的确定性结构化校验与归因摘要 |
| [`test_rotation_apl.py`](test_rotation_apl.py) | Phase 7 专项单元测试与集成测试套件 |

大体积 SimC 原始产物（JSON/HTML/战斗日志）一律写入被 Git 忽略的 `results/rotation-apl/`。

---

## 二、5 套策略对照矩阵总览

| 策略档案 | 可执行 APL 行数 | 爆发启动来源 | 兜底来源 | 240s 核心 GCD `empirical_log` 占比 | 逐招一致性（`core_gcd` / `cooldown_launch`） |
| --- | ---: | --- | --- | ---: | --- |
| `community_baseline.simc` | 53 | 社区默认 APL | 社区默认 APL | —（100% 社区） | 对照基线 |
| `research_minimal_fallback.simc`（策略 A） | **35**（`<80`） | `derived_launch_policy`（`CD-010/020/030/035`） | `minimal_fallback`（4 行） | **84.28%** | **100.0%** (194/194) / **100.0%** (14/14) |
| `research_empirical_only_minimal.simc`（对照 A0） | **28**（`<80`） | 无（严格匹配 Phase 4 默认基线） | `minimal_fallback`（4 行） | **73.43%** | **100.0%** (150/150) / — |
| `research_community_fallback.simc`（策略 B） | **80**（`<86`） | `derived_launch_policy` + 社区兜底 | 完整 53 行社区 APL（零删减） | **81.13%** | **100.0%** (179/179) / **100.0%** (11/11) |
| `research_empirical_community_fallback.simc`（对照 B0） | **73**（`<86`） | 社区默认 APL（严格隔离实证 GCD） | 完整 53 行社区 APL（零删减） | **81.30%** | **100.0%** (175/175) / — |

---

## 三、一键复现与验收命令

在仓库根目录执行（需已按 [Phase 6 README](../simc-feasibility/README.md) 编译并安装 SimC `midnight@98b7c5e` 至 `~/.local/bin/simc`，或设置 `SIMC_BIN`）：

```sh
# 1. 重新从 Phase 4 冻结 policy.json 生成 5 套标准 APL 与 mapping.json
python3 research/rotation-apl/generate_apl.py

# 2. 运行全量冒烟模拟、逐招一致性校验、86 行 marker 压力测试与 15 项 Phase 8 开关核验
python3 research/rotation-apl/verify_parity.py --iterations 201

# 3. 运行 Phase 7 专项单元测试
python3 -m unittest discover -s research/rotation-apl -p "test_*.py" -v

# 4. 仓库全量严格验收（零跳过）
make accept
```

### Phase 8 消融档案生成示例

```sh
# 示例 1：关闭满点补生成（GCD-030/035）
python3 research/rotation-apl/generate_apl.py --strategy research_minimal_fallback \
  --full-cp-prep off --iterations 1001 --output results/phase8/ablation_no_prep.simc

# 示例 2：关闭低置信度规则 GCD-060
python3 research/rotation-apl/generate_apl.py --strategy research_community_fallback \
  --gcd060 off --iterations 1001 --output results/phase8/ablation_no_gcd060.simc

# 示例 3：将影分身优先级降至 4 层锋化致命一击之后
python3 research/rotation-apl/generate_apl.py --strategy research_minimal_fallback \
  --secret-priority below_coup --iterations 1001 --output results/phase8/ablation_secret_below_coup.simc

# 示例 4：关闭实时语义改进（退回 Phase 4 日志代理间隔条件）
python3 research/rotation-apl/generate_apl.py --strategy research_minimal_fallback \
  --realtime-secret-ready off --realtime-gcd030-remains off \
  --iterations 1001 --output results/phase8/ablation_log_proxy_timing.simc

# 示例 5：双舞等待满点变体 + 启用未验证假设 HYP-030
python3 research/rotation-apl/generate_apl.py --strategy research_minimal_fallback \
  --double-dance wait_full_cp --enable-rule HYP-030-ORDINARY-HOLD-ART-BEFORE-DANCE \
  --iterations 1001 --output results/phase8/ablation_wait_dance2_hyp030.simc
```
