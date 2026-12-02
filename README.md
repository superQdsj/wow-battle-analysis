# WoW 战斗分析

从 Warcraft Logs（WCL v2）的原始事件重建大秘境（Mythic+）战斗，自动发现 Boss 技能并对照 Wowhead 机制文档、重建时间轴与技能释放循环、分析多专精 6 大口径防御资源排轴，并输出可回查原始事件的证据。

需要 Python 3.10 或更新版本，仅使用标准库。离线分析读取 `data/` 或 `WOW_DATA_ROOT` 指定的缓存，见 [数据目录与缓存](docs/data.md)。

## 主分析入口

| 想回答的问题 | 命令 | 主要产物 |
| --- | --- | --- |
| Boss 有哪些技能、与 Wowhead 如何对应、释放时间轴和循环规律是什么？ | `python3 -m battle_analysis.boss_timeline --encounter 2139 --cache data/wcl --include-supplementary --output results/boss-2139` | `discovery.json`、`wowhead-crosswalk.json`、`timelines.json`、`cycles.json`、`report.md` |
| 各 DPS / 治疗专精在实战中如何用防御资源应对 Boss 循环？ | `python3 -m battle_analysis.defensive_strategy --boss-dir results/boss-2139 --output results/defensives` | `summary.json`、`events.json`、`report.md` |

每次使用新的输出目录，各入口支持 `--help` 与多 `--cache` / 多 `--boss-dir` 合并输入。所有产物中的每条证据均带 `<拉怪目录>/<文件>#JSON Pointer` 形式的 `ref`，可直接回溯原始 WCL 事件。

## 目录

- [battle_analysis/](battle_analysis) 包含通用生产流水线（`boss_discovery`、`boss_cycles`、`boss_timeline`、`defensive_strategy`）、底层事件与缓存底座（`paths`、`collector`、`events`、`buffs`、`skills`、`validator`），以及可复用的微观分析库（`analyzer`、`survival`、`mitigation`、`responses`、`damage_done`、`cooldown`）。
- [knowledge/](knowledge) 提供多副本 Boss 机制对照目录（`boss-abilities.json`）与多专精防御技能目录（`defensive-skills.json`）。
- [tests/](tests) 和 [tools/](tools) 提供单元/集成测试、离线回归与缓存迁移工具。
- 本地 `data/` 保存原始输入缓存，`results/` 保存生成产物，均由 Git 忽略。

## WCL API 密钥

在线采集默认使用 **WCL v2 API**，凭证存放在项目根目录的 `.env`（已被 `.gitignore` 忽略，含 `WCL_CLIENT_ID`、`WCL_CLIENT_SECRET`）。代码不会自动读取 `.env`，发起在线请求前需先将其导入环境变量（例如 `set -a; source .env; set +a`）。

## 验证

```sh
make test       # 单元与集成测试
make regress    # 通用流水线的离线输出回归
make accept     # 严格执行两项检查，任何跳过都算失败
```

详细模块职责见 [架构](docs/architecture.md)，配置修改与回归流程见 [开发约定](docs/development.md)。
