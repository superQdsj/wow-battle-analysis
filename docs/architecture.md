# 架构

## 数据流

```
WCL v2 API ──collector──▶ data/wcl/<pull>/（五类事件流分页 + fights + master-data + 可选 supplementary）
                               │  read_sample / read_window_pages：校验报告、战斗、Boss 尝试与分页
                               ▼
                    events.Pull（队伍/专精/派系/窗口）+ buffs（显式边界区间）
                               │
       ┌───────────────────────┴───────────────────────────────┐
       ▼                                                       ▼
  主生产流水线（多副本、多专精通用）                     微观分析库（按需调用/复盘）
  knowledge/boss-abilities.json                         analyzer（逐跳分段、吸收对账、生命周期）
    └─▶ boss_discovery + boss_cycles                    survival（致死、免死、战复）
          └─▶ boss_timeline                             mitigation（Buff 组合实测减伤%反推）
                (discovery/timelines/cycles/report)     responses（施法响应/规避候选）
                        │                               damage_done（DamageDone 返伤正向证据）
  knowledge/defensive-skills.json                       cooldown（固定间隔冷却可用性评估）
    └─▶ defensive_strategy
          (summary/events/report)
```

每条证据都带 `文件名#JSON Pointer`（或 `<拉怪目录>/<文件>#JSON Pointer`）形式的 `ref`，原始缓存严格只读。

## 模块清单

### 1. 共享底层底座

| 模块 | 职责 |
| --- | --- |
| `paths` | 仓库、`knowledge/`、数据根目录的唯一入口、`write_json` 原子格式化与旧路径解析 |
| `collector` | WCL v2 GraphQL 查询、分页采集、缓存发布（先暂存后重命名）、`read_sample` 与 `read_window_pages` |
| `events` | 统一单场拉怪视图 `Pull`（队伍/专精/派系位掩码 `schools`/Boss 窗口/时间偏移）、通用事件选择与致死判定 |
| `buffs` | Buff 区间重建与显式观测边界（`applied`/`active_before_observation`、`removed`/`no_removal_observed`）、覆盖判定与致死剥离宽限 |
| `skills` | 不可变 `SkillConfig`（`BASE`）：基础光环、施法映射、恢复/支援类、派系限制与百分比减伤吸收分类（`absorb_kind`） |
| `validator` | 原始事件 `ref` 回查（`verify_references`）与逐笔伤害/吸收对账（`verify_accounting`） |

### 2. 主生产流水线（多副本通用）

| 模块 | 职责 |
| --- | --- |
| `boss_discovery` | 自动发现敌方 NPC（含无主/敌方 `Pet`）、同拉小怪剥离、环境源筛选、补充 `debuffs`/`interrupts` 挂接与 Wowhead 逐项对照 |
| `boss_cycles` | 逐场规范时间轴重建、单技能间隔聚类、开场前缀+稳态循环检测、多阶段切分、退场灵魂背景循环、条件漂移量化与治疗型 Boss 血量曲线 |
| `boss_timeline` | Boss 机制发现与循环识别 CLI（支持多 `--cache` 合并与 `--include-supplementary`） |
| `defensive_strategy` | 多专精 6 大口径防御提取（个人减伤/治疗大招/外部减伤/饰品/消耗品/种族技能）、百分比减伤吸收分离、`schoolMismatch`、Boss 循环槽位对齐与冷却周期匹配 CLI |

### 3. 微观分析库（独立可复用）

| 模块 | 职责 |
| --- | --- |
| `analyzer` | 单机制逐跳伤害分段（`waves_from_events`）、1:1 吸收匹配、施法关联、派系校验、轮次生命周期（`round_lifecycle`）与 `matrix` 渲染 |
| `survival` | 致死伤害、免死触发、战复与死亡前窗口分析（`analyze_survival`） |
| `mitigation` | 基于 Buff 组合签名的条件减伤%反推（`observed_mitigation`、`group_by_signature`、`paired_estimates`、`summarize`），零职业/Boss/技能硬编码 |
| `responses` | 独立于伤害覆盖的施法响应候选（如消失/影遁/斗篷规避点名） |
| `damage_done` | 按需补采并缓存 WCL `DamageDone` 窗口，关联返伤类正向证据（如法术反射） |
| `cooldown` | 固定间隔下的冷却可用性评估，严格区分观察、条件推算与未知 |

## 证据口径与能力边界

- **标准 5 类流不含 `CombatantInfo`**：天赋减 CD、充能层数、配装与被动来源无法直接证实，冷却复用统一标为 `conditional_estimate`，未观察到施法不等于冷却不可用。
- **百分比减伤吸收分离**：WoW Midnight 日志将防御姿态（`386208`）、大墓地的意志（`206967`）等百分比减伤记作 `absorbed` 事件，引擎显式标注为 `percent_damage_reduction`，绝不计入护盾池。
- **被动与主动分离**：`isPassive`（如自然守护者 `31616`、被动触发饰品）单列为被动观察，不计入主动排轴决策，且明确标注触发条件边界（例如自然守护者不能防止超过最大生命值的单发秒杀）。
- **宽治疗窗不做因果归因**：`analyzer` 中的 `heals` 为 `[-10s, +5s]` 时序上下文窗，跨机制重叠且未去重。
- **Boss 能量与精确血线**：标准 5 类流不含连续 Boss 能量与血量，血线转阶段标为由标志施法反推或需按需增采 `DamageDone`。
