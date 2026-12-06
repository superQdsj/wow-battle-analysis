# Phase 6：SimulationCraft 环境与机制可行性调查

本目录存放 GitHub Issue #34（所属总 Issue #31）的 SimulationCraft（SimC）实证可行性调查产物，覆盖环境编译、WoW 12.1.5/12.1.7 版本核验、欺诈者敏锐盗贼样本构筑映射、核心机制实测、自定义 APL 状态表达式验证、实验统计与动作归因追踪方案。

> **信息隔离声明**：本阶段允许调研与运行 SimC 内置的敏锐盗贼社区默认 APL 以评估其作为 Phase 8 基线对照组与 Phase 7 兜底分支的可行性。在 Phase 4 独立输出理论冻结前，本目录内容不向 Phase 4 共享文档输出社区默认 APL 的具体优先级逻辑；本分支未修改 `battle_analysis/`、`knowledge/`、`data/`、`research/rotation-discovery/` 或 `research/README.md`。

## 目录结构

- [feasibility-report.md](feasibility-report.md)：可行性调查主报告（总结论、8 项核验维度、已知偏差清单、Phase 7 & 8 接口与运行参数建议）。
- [mechanisms-audit.md](mechanisms-audit.md)：敏锐盗贼关键机制、饰品、套装与 APL 状态表达式逐项审计对照表（含本机客户端 `12.1.5.70961` 原文、SimC 源码位置与实测证据）。
- [profiles/](profiles/)：可复现的基准 `.simc` 配置文件：
  - [didada_base.simc](profiles/didada_base.simc)：基于实证样本 Didada（WCL `kbFvg7yYjaTh3zAr#fight=8`，+24 黄金风蛇）1:1 映射的欺诈者敏锐盗贼角色构筑。
  - [01_default_fixed_time_240s.simc](profiles/01_default_fixed_time_240s.simc)：单目标 Patchwerk 固定 240 秒多迭代基线（500 次有效迭代）。
  - [02_default_fixed_100m_hp.simc](profiles/02_default_fixed_100m_hp.simc)：单目标 Patchwerk 固定一亿血量（`override.target_health=100000000`）多迭代基线（500 次有效迭代）。
  - [03_custom_apl_smoke.simc](profiles/03_custom_apl_smoke.simc)：最小自定义 APL 冒烟测试（覆写 `actions=`，验证 30+ 战斗状态表达式与逐规则归因，非 Phase 7 输出理论）。
  - [04_trace_1iter_seed.simc](profiles/04_trace_1iter_seed.simc)：单次确定性迭代全量日志追踪（`log=1` + `json2=...,full_states=1` + `html` + `separate_stats_by_actions=1`）。
- [smoke_check.py](smoke_check.py)：纯 Python 3.10+ 标准库一键复现与审计脚本。
- [smoke-summary.json](smoke-summary.json)：上述 5 组实测的确定性结构化结果摘要。

体积较大的 SimC 原始报告（JSON/HTML/战斗日志/文本输出）一律写入被 Git 忽略的 `results/simc-feasibility/`；SimC 源码与编译产物存放于仓库外置目录（`~/.local/src/simc` 与 `~/.local/bin/simc`），不提交二进制或大文件。

## 环境版本与编译复现

本机验证环境与 SimC 精确版本：

| 项目 | 实测值 |
| --- | --- |
| 宿主机环境 | macOS 26.6.2 (`Darwin 25.6.0`, Apple Silicon `arm64`, 15 CPU cores) |
| 编译器 / 构建工具 | AppleClang 21.0.0 (`/usr/bin/clang++`), CMake (`/opt/homebrew/bin/cmake`) |
| SimC 仓库与分支 | `https://github.com/simulationcraft/simc.git` · 分支 `midnight` |
| SimC 精确 Commit | `98b7c5e0d0598af4299c36b9dca1d89b25095914`（短哈希 `98b7c5e`） |
| SimC CLI 版本 | `SimulationCraft 1210-01`（`no-networking`, Release CLI） |
| SimC Live DBC 版本 | `12.1.7.71319 Live`（hotfix `2026-12-05/71319`，hash `5a896343e4675b1721c8683a260812bd2301f9fa827b399cc0f3d59bb2f57286`） |
| 对照本机客户端版本 | 国服 `12.1.5.70961`（与 `research/rotation-discovery/mechanic-tables.json` 一致；经核验 `SpellDataDump/rogue.txt` 与 `sc_rogue.cpp` 在 `12.1.5.70961`→`12.1.7.71319` 间零技能数据变动） |

### 从源码编译 SimC CLI（外置安装，不污染仓库）

```sh
mkdir -p "$HOME/.local/src" "$HOME/.local/bin"
git clone --branch midnight https://github.com/simulationcraft/simc.git "$HOME/.local/src/simc"
git -C "$HOME/.local/src/simc" checkout 98b7c5e0d0598af4299c36b9dca1d89b25095914

cmake -S "$HOME/.local/src/simc" -B "$HOME/.local/src/simc/build" \
  -DCMAKE_BUILD_TYPE=Release \
  -DBUILD_GUI=OFF \
  -DBUILD_TESTING=OFF \
  -DSC_NO_NETWORKING=ON
cmake --build "$HOME/.local/src/simc/build" --target simc -j "$(sysctl -n hw.ncpu)"
ln -sf "$HOME/.local/src/simc/build/simc" "$HOME/.local/bin/simc"
```

本机实测全量 Release 编译耗时约 29 秒。

## 一键冒烟复现

在仓库根目录执行（自动查找 `SIMC_BIN`、`PATH` 或 `~/.local/bin/simc`，也可通过 `--simc` 指定路径）：

```sh
python3 research/simc-feasibility/smoke_check.py
```

脚本会依次真实运行全部 4 个基准 `.simc` 配置与 6 组线程/确定性对照实验，原始产物写入 `results/simc-feasibility/`，汇总结果落盘至 [smoke-summary.json](smoke-summary.json)。也可手动单独运行任意 `.simc` 文件（须在仓库根目录执行以解析 `input=` 路径）：

```sh
~/.local/bin/simc research/simc-feasibility/profiles/02_default_fixed_100m_hp.simc \
  json2=results/simc-feasibility/02_default_fixed_100m_hp.json \
  output=results/simc-feasibility/02_default_fixed_100m_hp.txt
```
