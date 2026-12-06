# WoW 战斗分析

从 Warcraft Logs（WCL v2）的原始事件重建大秘境（Mythic+）Boss 战：Boss 技能与 Wowhead 对照、释放时间轴与循环、各专精的防御资源排轴。每条结论都能回查到原始事件。

需要 Python 3.10 或更新版本，仅使用标准库。分析只读 `data/`（或 `WOW_DATA_ROOT`）下的离线缓存，见 [数据目录与缓存](docs/data.md)。

## 运行分析

| 入口 | 产物 |
| --- | --- |
| `python3 -m battle_analysis.boss_timeline` | `results/boss-<encounter>/`：Boss 技能发现、Wowhead 对照、时间轴与循环 |
| `python3 -m battle_analysis.defensive_strategy` | `results/defensives/`：多专精防御排轴 |

各入口都支持 `--help`，常用参数见 [Makefile](Makefile) 的 `blueprint` 目标。产物写到 `results/`（Git 忽略，可随时清空重跑）。

覆盖范围：诸王之眠（2139、2142、2140、2143）、红玉新生法池（2609、2606、2623）、塞塔里斯神庙（2124、2125、2126、2127）。

## 目录

- [battle_analysis/](battle_analysis)：生产流水线（`boss_discovery`、`boss_cycles`、`boss_timeline`、`defensive_strategy`）和底层模块（`paths`、`collector`、`events`、`buffs`、`skills`）。
- [knowledge/](knowledge)：Boss 技能目录（`boss-abilities.json`）和防御技能目录（`defensive-skills.json`），分析结论直接取决于这里。
- [prototype/](prototype)：实验中的攻略蓝图、门道雷达和卡片生成器（`make blueprint` 重建整条链路），见其 README。
- [research/](research/README.md)：研究项目索引，每个项目自带总览、成果与历史记录。
- [tests/](tests)、[tools/](tools)：测试与离线回归。
- [docs/wow-client.md](docs/wow-client.md)：查本机游戏客户端的官方中文原文（参考资料，`tools/wow_client_grep.py`）。
- [docs/research-methodology.md](docs/research-methodology.md)：可选的实战研究经验参考（非必经流程）。
- `data/`：原始缓存；`results/`：生成产物。两者都由 Git 忽略。

旧的单机制、副本与队列分析已移除，需要时可 checkout tag `legacy-dungeon-pipelines`。

## 补采数据

优先复用 `data/` 中的缓存。需要补采时走 WCL v2 API（`collector.cached_sample`），凭证放在项目根目录的 `.env`（已被 Git 忽略），内含 `WCL_CLIENT_ID` 和 `WCL_CLIENT_SECRET`。代码不会自动读取 `.env`，请求前先导入环境变量：

```sh
set -a; source .env; set +a
```

v2 有速率限制，请精简查询、避免重复拉取。

## 验证

```sh
make test       # 单元与集成测试
make regress    # 流水线离线输出回归
make accept     # 两项都以严格模式运行，任何跳过都算失败
```

模块职责与证据口径见 [架构](docs/architecture.md)，改配置与更新回归指纹见 [开发约定](docs/development.md)。
