# Phase 8.5 实验设计、公平性红线与防过拟合验证协议

> **对应任务**：GitHub Issue #38（Epic #31，位于 Phase 8 #36 与 Phase 9 #37 之间）
> **工作分支**：`research/rotation-optimization`（基于 `research/rotation-dps@697b9fa`，独立 worktree）
> **核心代码**：[`sim_harness.py`](sim_harness.py) · [`verify_frozen.py`](verify_frozen.py) · [`verification-results.json`](verification-results.json)

---

## 一、实验公平性与隔离红线

为确保任何相对 SimC 社区默认 APL（`B0_community_baseline`）的 DPS 优势均来自**真实、公平、可复现的职业输出决策改进**，本阶段强制执行以下六条硬约束：

1. **历史成果零覆盖**：不修改 `research/rotation-discovery/`、`research/rotation-policy/`（`policy.json` SHA-256 `4f34c60a...`）、`research/rotation-replay/`、`research/simc-feasibility/`、`research/rotation-apl/`、`research/rotation-dps/`、`battle_analysis/` 及只读缓存 `data/`。
2. **控制变量严格一致**：每次对照实验中，候选策略与 `B0_community_baseline` 共用完全相同的 SimC 二进制（`SimulationCraft 1210-01`, `midnight@98b7c5e`, Live DBC `12.1.7.71319`）、角色构筑（装备、天赋、属性、种族、附魔、宝石、合剂/食物/药水/符文/油）、团队增益（`optimal_raid=1`）、战斗环境、目标数与随机种子；唯一自变量为 APL 逻辑。
3. **独立性界定（零社区兜底）**：主候选策略 [`apls/opt_independent_v1.simc`](apls/opt_independent_v1.simc) 与实用精简版 [`apls/opt_practical_mplus_v1.simc`](apls/opt_practical_mplus_v1.simc) 均**不包含任何社区默认 APL 兜底子列表**（`0% community_fallback`），独立完成全部战斗决策，且总可执行行数分别为 **44 行**与 **39 行**（远低于 SimC 86 行单字符 marker 折叠上限，`folded_markers == 0`）。
4. **来源诚实可溯**：每条规则均在 `.simc` 文件及报告中显式标注来源标签，严格区分四类来源，绝不将参考社区后得到的结构冒充为独立发现：
   - `wcl_discovery`：来自 Phase 1–5 +23/+24 黄金风蛇 WCL 实战日志发现（如双舞结构、满点补生成、静默风暴袖剑风暴 `HYP-020`、4 层锋化毒刃 `HYP-010`、舞前保诡谋 `HYP-030` 及本阶段回查证实的 58.9% 舞前赤喉之咬）；
   - `mechanic_derivation`：基于本机客户端 DBC 与 `sc_rogue.cpp` 职业机制的第一性原理推导（如死亡之舞 `lashe_macabre` 唯一技能触发、`shadow_clone_shadowstrike` 保护、赤喉之咬 14s +20% 终结技暗影增伤、诡谋承袭 15%/层暗影克隆概率、`build_at_max_for_apex` 缺失 `combo_points>=6` 门控修复等）；
   - `sim_exploration`：在独立开发种子上通过受控消融与参数扫描确立的具体阈值（如 6s 舞前预留窗口、1 GCD 影分身前预触发诡谋、25s 赤喉谐波预留、6.0s 暗影之刃次舞对齐窗口）；
   - `community_inspired`：与 SimC 社区默认 APL 共享或受其启发的通用框架结构（如 `trinket_sync_slot`、药水/饰品/种族通用同步、`energy>60` 常规能量池、高急速 `<18s` 舞外影分身、常规 `shadowmeld` / `vanish` 占位等）。
5. **非模拟器缺陷核验（`bugs=0` 对照）**：SimC 默认 `bugs=1` 复现部分线上 Bug（如赤喉之咬触发预谋/暗影技巧、侵蚀之影无急速 DR 等）。本协议强制在 **`bugs=0`** 下对 `fixed_240s` 与 `fixed_100m_hp` 执行独立重测（Suite 5），确保策略优势不依赖任何模拟器或线上 Bug。
6. **统计与截断完整性断言**：沿用 Phase 8 验收口径——`deterministic=1`、`threads=1`、`report_iteration_data=0.5`、`separate_stats_by_actions=1`、固定 1 亿血量锁定 `max_time=2400` 且断言 `dmg_min >= target_health`（零超时截断）、`non_item_warnings == 0`、`folded_markers == 0`，全部组间显著性采用保守的双样本 **Welch t 检验**（汇报 $\Delta\text{DPS}$、95% CI 与双侧 $p$ 值）。

---

## 二、探索场景与独立验证（留出）场景严格分离

为彻底杜绝参数过拟合（winner's curse）与特定时长/构筑/种子绑定，整个研究划分为**探索开发期**与**冻结验证期**两个不可逆阶段：

| 阶段 | 使用种子 | 使用构筑 | 使用场景 | 允许操作 |
| --- | --- | --- | --- | --- |
| **探索开发期（Rounds 1–7）** | 仅开发种子：`20261299`（N=500 速扫）、`20261298`（N=1,000 开发确认） | 仅 `didada_base.simc` | `dev_240s`、`dev_100m_hp`（均单目标 Patchwerk） | 机制推导、单迭代时间轴诊断、多轴假设扫描、组合与开发期消融 |
| **冻结节点** | — | — | — | 锁定 `opt_independent_v1.simc` 与 `opt_practical_mplus_v1.simc`，记录 SHA-256，之后**零修改** |
| **独立验证期（Suites 1–6）** | **Phase 8 官方 3 种子**（`20261206`、`20261213`、`20261220`）+ **全新留出 3 种子**（`20270101`、`20270102`、`20270103`） | `didada_base.simc` + **4 套未参与探索的新构筑** | **24 组独立验证场景** + **12 项留出消融**（单次运行，无论胜负如实汇报） | 仅允许只读评估与事后诊断，严禁依据留出结果回改冻结策略 |

### 冻结独立验证六大测试套件（`verify_frozen.py`）

1. **Suite 1 — Phase 8 官方口径同步基准**：`didada_base.simc` × `fixed_240s` 与 `fixed_100m_hp` × Phase 8 官方 3 种子 × `N=1,000`（每策略每场景 **3,000 次有效迭代**），直接对齐 Phase 8 基准表（验证 `B0_community` 与 Phase 8 记录 `240,412.2 / 231,199.3 DPS` 逐位一致）。
2. **Suite 2 — 未见战斗时长、随机时长与未见血量档位**：全新留出种子 `20270101–03` × `150s`、`180s`、`300s`、`360s`、`varlen_240s`（`vary_combat_length=0.20`，192s–288s 均匀浮动，专测抗时长过拟合）、`60M HP`、`150M HP`（各 `N=1,000`）。
3. **Suite 3 — 4 套未见角色构筑/天赋/种族/套装档位**（留出种子 `20270101`，各跑 `240s` + `100M HP` × `N=1,000`）：
   - [`profiles/holdout_mid2_haste_dwarf.simc`](profiles/holdout_mid2_haste_dwarf.simc)：SimC 官方 `MID2_Rogue_Subtlety` 装备与副属性（高急速 `1025` / 低暴击 `548` / 精通 `1241` / 全能 `432`）、矮人种族、不同被动饰品（`zuljins_guillotine_technique`）、不同药水（`lights_potential_2`）与 **Omnium 核心符文开启**，搭配欺诈者天赋；
   - [`profiles/holdout_no_danse_finality.simc`](profiles/holdout_no_danse_finality.simc)：卸下死亡之舞（`112618`）改点终结（`112608:1`），检验非死亡之舞构筑的泛化能力；
   - [`profiles/holdout_orc_no_meld.simc`](profiles/holdout_orc_no_meld.simc)：兽人种族（血性狂怒，无暗夜精灵影遁），检验种族中立性；
   - [`profiles/holdout_no_tier_set.simc`](profiles/holdout_no_tier_set.simc)：`disable_set_bonuses=1` 完全关闭午夜 S2 2pc/4pc 套装，剥离套装特效与纯粹职业机制收益。
4. **Suite 4 — 多目标与大秘境战斗风格**（留出种子 `20270101`）：`2T 240s`、`3T 180s`、`5T 120s`、`HecticAddCleave`（高移动+短命周期小怪，各 `N=1,000`）、`DungeonSlice`（SimC 大秘境 Boss+小怪混合波次模拟，`N=500`）。
5. **Suite 5 — 公平性与非 Bug 依赖核验**：`bugs=0` × `fixed_240s` 与 `fixed_100m_hp`（留出种子 `20270101`，`N=1,000`）。
6. **Suite 6 — 12 项独立策略规则留出逐项消融（Leave-One-Out）**：在留出种子 `20270101`（`240s` + `100M HP`，各 `N=1,000`）上逐条移除每项新规则，诚实区分「留出强显著核心支柱」与「仅在开发期显现的微调噪声」。
