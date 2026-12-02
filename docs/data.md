# 数据目录与缓存

原始 WCL 数据不入库，统一放在数据根目录。默认是仓库下的 `data/`，可用环境变量 `WOW_DATA_ROOT` 指向别处（例如让多个 git worktree 共用一份缓存）。代码只通过 [`battle_analysis/paths.py`](../battle_analysis/paths.py) 取路径，不要在新代码里拼接 `__file__` 或硬编码 `results/...`。

## 布局

```
data/                                   (git 忽略；WOW_DATA_ROOT 可覆盖)
├── wcl/                                WCL 原始缓存根目录（--cache 默认值）
│   ├── <code>-<fight>-<encounter>-<pull|auto>/
│   │   ├── fights.json  master-data.json
│   │   └── casts-friendlies-01.json  casts-enemies-NN.json  damage-taken-NN.json  buffs-NN.json  healing-NN.json
│   ├── research-v1/                    红玉新生法池、塞塔里斯神庙与额外 2139 拉怪的缓存（make blueprint 读取）
│   ├── rankings-<rankingEncounterId>/page-NNNN.json   历史排行榜分页缓存（当前代码不读取）
│   ├── supplementary/                  可选补充事件页（debuffs / interrupts / Boss 间施法窗）
│   └── damage-done/                    旧 damage_done 模块补采的 DamageDone 窗口（历史缓存）
├── experiments/                        独立补采的请求/响应对与实验对照产物（历史，当前代码不读取）
│   ├── arc-lightning-*/                Arc Lightning 返伤请求与核对
│   └── drain-fluids/candidates.json    Drain Fluids 响应对照
├── derived/                            历史派生数据归档
├── attic/                              迁移时发现的逐字节重复目录，保留备查
└── MIGRATION.json                      Phase 21 目录迁移日志（历史）
```

`results/` 只放可重新生成的分析输出，可以清空。不要把任何流水线的固定输入放进 `results/`。

## 路径解析规则

`paths.resolve(reference, base)`：以 `data/` 开头的相对路径映射到数据根目录（支持 `WOW_DATA_ROOT`），其他相对路径按 `base` 解析，绝对路径原样返回。
