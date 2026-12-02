# 数据目录与缓存

原始 WCL 数据不入库，统一放在数据根目录。默认是仓库下的 `data/`，可用环境变量 `WOW_DATA_ROOT` 指向别处（例如让多个 git worktree 共用一份缓存）。代码只通过 [`battle_analysis/paths.py`](../battle_analysis/paths.py) 取路径，不要在新代码里拼接 `__file__` 或硬编码 `results/...`。

## 布局

```
data/                                   (git 忽略；WOW_DATA_ROOT 可覆盖)
├── wcl/                                WCL 原始缓存根目录（--cache 默认值）
│   ├── <code>-<fight>-<encounter>-<pull|auto>/
│   │   ├── fights.json  master-data.json
│   │   └── casts-friendlies-01.json  casts-enemies-NN.json  damage-taken-NN.json  buffs-NN.json  healing-NN.json
│   ├── research-v1/                    扩展调研副本的分区缓存（如 ruby-life-pools、temple-of-sethraliss 等）
│   ├── rankings-<rankingEncounterId>/page-NNNN.json
│   ├── supplementary/                  可选补充事件页（debuffs / interrupts / Boss 间施法窗）
│   └── damage-done/                    按需补采的 DamageDone 窗口（--damage-done-cache 默认值）
├── experiments/                        独立补采的请求/响应对与实验对照产物（供单元测试核验）
│   ├── arc-lightning-*/                Arc Lightning 返伤请求与核对
│   └── drain-fluids/candidates.json    Drain Fluids 响应对照（tests/test_responses 读取）
├── derived/                            历史派生数据归档
├── attic/                              迁移时发现的逐字节重复目录，保留备查
└── MIGRATION.json                      迁移日志（tools/migrate_data.py --revert 使用）
```

`results/` 只放可重新生成的分析输出，可以清空。不要把任何流水线的固定输入放进 `results/`。

## 路径解析规则

`paths.resolve(reference, base)` 按以下顺序解析路径：

1. 以 `data/` 开头的相对路径一律映射到数据根目录（支持 `WOW_DATA_ROOT`）。
2. 相对 `base` 实际存在的路径直接使用。
3. 历史路径按 [`knowledge/data-layout.json`](../knowledge/data-layout.json) 映射到 `data/` 下对应位置（兼容旧检出或 `tools/migrate_data.py`）。

## 从旧布局迁移

在早期工作区里切到本分支后，可执行：

```sh
python3 tools/migrate_data.py            # 预览，每项显示 move / done / conflict / missing
python3 tools/migrate_data.py --apply    # 逐目录重命名，前后比对内容哈希，写 data/MIGRATION.json
```

迁移只做目录重命名，不改写文件内容；目标已存在时拒绝覆盖。需要回退时可执行 `python3 tools/migrate_data.py --revert`。
