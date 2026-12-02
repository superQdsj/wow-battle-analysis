# 架构

## 数据流

```
WCL v2 API ──collector──▶ data/wcl/<pull>/（五类事件流分页 + fights + master-data + 可选 supplementary）
                               │  read_sample / read_window_pages：校验报告、战斗、Boss 尝试与分页
                               ▼
                    events.Pull（队伍/专精/派系/窗口）+ buffs（显式边界区间）
                               │
                               ▼
  主生产流水线（多副本、多专精通用）
  knowledge/boss-abilities.json
    └─▶ boss_discovery + boss_cycles
          └─▶ boss_timeline
                (discovery/timelines/cycles/report)
                        │
  knowledge/defensive-skills.json
    └─▶ defensive_strategy
          (summary/events/report)
                        │
  prototype/（读 results/boss-* 与 results/defensives）
    ├─▶ tech_radar             技能门道雷达
    └─▶ build_playbook_cards   单 Boss 卡片与 Boss × 专精写作线索
```

整条链路由 `make blueprint` 重建，见 [README](../README.md)。

每条证据都带 `文件名#JSON Pointer`（或 `<拉怪目录>/<文件>#JSON Pointer`）形式的 `ref`，原始缓存严格只读。

## 模块清单

### 1. 共享底层底座

| 模块 | 职责 |
| --- | --- |
| `paths` | 仓库、`knowledge/`、数据根目录的唯一入口、`write_json` 原子格式化与旧路径解析 |
| `collector` | WCL v2 GraphQL 查询、分页采集、缓存发布（先暂存后重命名）、`read_sample` 与 `read_window_pages` |
| `events` | 统一单场拉怪视图 `Pull`（队伍/专精/派系位掩码 `schools`/Boss 窗口/时间偏移）与目标血量字段校验（`has_target_hp`） |
| `buffs` | Buff 区间重建与显式观测边界（`applied`/`active_before_observation`、`removed`/`no_removal_observed`）、覆盖判定与活跃区间 |
| `skills` | 跨技能证据口径：施法→光环关联时限（`CAST_LINK_MS`）、环境来源光环与吸收事件分类（`absorb_kind`）；逐技能规则在 `knowledge/defensive-skills.json` |

### 2. 主生产流水线（多副本通用）

| 模块 | 职责 |
| --- | --- |
| `boss_discovery` | 自动发现敌方 NPC（含无主/敌方 `Pet`）、同拉小怪剥离、环境源筛选、补充 `debuffs`/`interrupts` 挂接与 Wowhead 逐项对照 |
| `boss_cycles` | 逐场规范时间轴重建、单技能间隔聚类、开场前缀+稳态循环检测、多阶段切分、退场灵魂背景循环、条件漂移量化与治疗型 Boss 血量曲线 |
| `boss_timeline` | Boss 机制发现与循环识别 CLI（支持多 `--cache` 合并与 `--include-supplementary`） |
| `defensive_strategy` | 多专精 6 大口径防御提取（个人减伤/治疗大招/外部减伤/饰品/消耗品/种族技能）、百分比减伤吸收分离、`schoolMismatch`、Boss 循环槽位对齐与冷却周期匹配 CLI |

### 3. 攻略原型（`prototype/`）

| 脚本 | 职责 |
| --- | --- |
| `tech_radar.py` | 从逃课/规避技与硬吃/抬血技倒推各 Boss 的高层门道，支持按技能或专精反查 |
| `build_playbook_cards.py` | 每个 Boss 一份精简 JSON 卡片，并可按 Boss × 专精现切写作线索 |

旧的单机制、副本与队列分析已移除（tag `legacy-dungeon-pipelines`）。需要致死、免死、战复等分析时，应接入 `defensive_strategy`，不要恢复旧入口。

## 证据口径与能力边界

- **标准 5 类流不含 `CombatantInfo`**：天赋减 CD、充能层数、配装与被动来源无法直接证实，冷却复用统一标为 `conditional_estimate`，未观察到施法不等于冷却不可用。
- **百分比减伤吸收分离**：WoW Midnight 日志将防御姿态（`386208`）、大墓地的意志（`206967`）等百分比减伤记作 `absorbed` 事件，引擎显式标注为 `percent_damage_reduction`，绝不计入护盾池。
- **被动与主动分离**：`isPassive`（如自然守护者 `31616`、被动触发饰品）单列为被动观察，不计入主动排轴决策，且明确标注触发条件边界（例如自然守护者不能防止超过最大生命值的单发秒杀）。
- **Boss 能量与精确血线**：标准 5 类流不含连续 Boss 能量与血量，血线转阶段标为由标志施法反推或需按需增采 `DamageDone`。
