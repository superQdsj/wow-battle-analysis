# 数据目录与缓存

原始 WCL 数据不入库，统一放在数据根目录，按以下顺序确定：

1. 环境变量 `WOW_DATA_ROOT`；
2. 仓库下的 `data/`（存在时）；
3. 在没有自己 `data/` 的 git worktree 里，自动使用主工作区的 `data/`，新建 worktree 无需任何配置即可共用缓存；
4. 都没有时仍是仓库下的 `data/`。

代码只通过 [`battle_analysis/paths.py`](../battle_analysis/paths.py) 取路径，不要在新代码里拼接 `__file__` 或硬编码 `results/...`。

## 布局

```
data/                                   (git 忽略；worktree 自动共用主工作区的；WOW_DATA_ROOT 可覆盖)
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
└── attic/                              逐字节重复的旧缓存目录，保留备查
```

`results/` 只放可重新生成的分析输出，可以清空。不要把任何流水线的固定输入放进 `results/`。

## 路径解析规则

`paths.resolve(reference, base)`：以 `data/` 开头的相对路径映射到数据根目录（规则同上），其他相对路径按 `base` 解析，绝对路径原样返回。
