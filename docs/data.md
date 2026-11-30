# 数据目录与缓存

原始 WCL 数据不入库，统一放在数据根目录。默认是仓库下的 `data/`，可用环境变量 `WOW_DATA_ROOT` 指向别处（例如让多个 git worktree 共用一份缓存）。代码只通过 [`battle_analysis/paths.py`](../battle_analysis/paths.py) 取路径，不要在新代码里拼接 `__file__` 或硬编码 `results/...`。

## 布局

```
data/                                   (git 忽略；WOW_DATA_ROOT 可覆盖)
├── wcl/                                采集器缓存根目录（main.py --cache 默认值）
│   ├── <code>-<fight>-<encounter>-<pull|auto>/
│   │   ├── fights.json  master-data.json
│   │   └── casts-friendlies-01.json  casts-enemies-NN.json  damage-taken-NN.json  buffs-NN.json  healing-NN.json
│   ├── rankings-<rankingEncounterId>/page-NNNN.json
│   ├── supplementary/<sample>-between-<boss>-<boss>/   Boss 间友方施法页（dungeon 流水线）
│   ├── supplementary/<sample>-<boss>-debuffs|interrupts/   Phase 13 补充事件页
│   └── damage-done/                    按需补采的 DamageDone 窗口（--damage-done-cache 默认值）
├── experiments/                        独立补采的请求/响应对与实验对照产物（测试会读取）
│   ├── arc-lightning-*/                Phase 16 Arc Lightning 返伤请求与核对
│   └── drain-fluids/candidates.json    Phase 16 Drain Fluids 冻结对照（tests/test_responses 读取；重跑默认写 results/phase16/）
├── derived/                            早期运行的输出，被后续流水线当作输入
│   ├── phase12-cold/                   Phase 12 冷启动生产输出；dungeon 技能审核队列的输入
│   ├── phase14-replay/                 Phase 14 集成前的冻结重放；Phase 16 Drain Fluids 实验的对照
│   └── phase16-damage-done/            Phase 16 导入的 DamageDone 缓存（Phase 19 返伤核对使用）
├── attic/                              迁移时发现的逐字节重复目录，保留备查
└── MIGRATION.json                      迁移日志（tools/migrate_data.py --revert 使用）
```

`results/` 只放可重新生成的分析输出，可以清空。不要把任何流水线的输入放进 `results/`。

## 路径解析规则

`paths.resolve(reference, base)` 按以下顺序解析清单或产物里记录的路径：

1. 以 `data/` 开头的相对路径一律映射到数据根目录。
2. 相对 `base` 实际存在的路径直接使用（自定义清单可指向自带原始页，或指向旧版本检出）。
3. Phase 20 及以前的位置（如 `raw`、`phase9/samples/team-03/raw`、`results/phase14/cache/...`，以及仓库内的绝对路径）按 [`knowledge/data-layout.json`](../knowledge/data-layout.json) 映射到新位置。

`cohorts/` 中的清单仍写旧路径，这是有意保留的：Phase 9 冻结指纹把清单里的 `raw`、`result` 字段计入样本哈希，改写会让 80 ms 对照校验失败；其他清单保持一致，并让历史产物中记录的路径仍可解析。新建清单请直接写 `data/wcl/...`。

## 从旧布局迁移

在 Phase 20 或更早的工作区里切到本分支后执行：

```sh
python3 tools/migrate_data.py            # 预览，每项显示 move / done / conflict / missing
python3 tools/migrate_data.py --apply    # 逐目录重命名，前后比对内容哈希，写 data/MIGRATION.json
python3 tools/cache_integrity.py         # 应输出 jsonFiles 410、sha256 1621cb46…（与 Phase 19 记录一致）
```

迁移只做目录重命名，不改写文件内容；目标已存在时拒绝覆盖。`data/MIGRATION.json` 是逐步落盘的日志：每次重命名前后各写一次，`--apply` 或 `--revert` 中断后直接重跑即可，未完成的那一项按磁盘实际状态归位；状态无法判断时脚本停止并提示人工检查。需要回到 Phase 20 或更早的提交时，先执行 `python3 tools/migrate_data.py --revert` 恢复旧位置，再 `git checkout`。

## 新数据

- 黄金巨蛇等单 Boss 队列：`python3 main.py --discover` 或 `--manifest`，缓存自动写入 `data/wcl/`。需要 `WCL_CLIENT_ID`、`WCL_CLIENT_SECRET`。
- DamageDone 补采：`python3 -m battle_analysis.damage_done request.json response.json` 导入到 `data/wcl/damage-done/`；导入后 `dungeon`、`dungeon_cohort` 默认会读到它，产物会随之变化。
- 研究阶段默认零新增 WCL 请求，只读共享缓存。确需补采时在阶段文档中记录请求与响应。
