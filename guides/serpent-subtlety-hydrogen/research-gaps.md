# 黄金巨蛇（Encounter 2139）· 敏锐盗贼研究缺口

本文档记录在分析 19 场 +24 黄金巨蛇离线 WCL 缓存时发现的**具有潜在实战价值、但现有证据尚不足以支撑定论**的问题与补证需求。

---

## 一、输出收益与资源转化缺口（缺少 `DamageDone` 与实时连击点/能量流）

1. **2 次 `SB` 对齐药水 vs 3 次 `SB` 不对齐药水的净 DPS 量化**
   - **现状与缺口**：现有证据已证实当 `SB1 ≤ 45s` 时，延迟 `SB2` 对齐 `Potion of Recklessness` 会丢失第 3 次 `Shadow Blades` 窗口（如 `team-01`、`p9-team-04/05` vs `p9-team-03`）。但原始缓存缺少 `DamageDone` 事件流，无法直接比较“2 次药水对齐高质爆发”与“3 次非药水对齐爆发（其中第 3 次处于斩杀/收尾阶段）”的精确净伤害差值。
   - **补证需求**：拉取上述样本的 `DamageDone` 流与目标剩余血量曲线，测算 `SB2` 延迟门槛（如 `SB1` 阈值在 45s 还是 50s）。
2. **`Shuriken Storm` / `Black Powder` 顺劈与 Boss 本体压血权衡**
   - **现状与缺口**：19/19 场盗贼在同拉卫兵与 `Lucre's Call` 金怪波次均使用 `Shuriken Storm`（`13–34` 次），但 `Black Powder` 差异极大（`0–17` 次）。缺少 `DamageDone` 分目标明细，无法验证多打 `Black Powder` 是加速清怪还是浪费了 Boss 本体压血（尤其是冲击 `<239s` 跳过 R8 `Gust` 或 `<251s` 跳过第 4 波金怪的临界队）。
   - **补证需求**：结合 `DamageDone` 按 `targetID` 拆解 Boss 本体 DPS 与小怪顺劈占比。
3. **`SecTech → Shuriken Toss → Coup de Grace` 的单发伤害增益与充分必要条件**
   - **现状与缺口**：19 场黄金巨蛇中有 7 场复现该穿插，但仍缺实时连击点、能量与 `DamageDone` 数值，无法直接证明单发 `Coup de Grace` 的精确增伤，也无法解释无影舞无暗刃的反例。

---

## 二、机制交互与站位边界缺口（缺少 `Debuffs`、`CombatantInfo` 与坐标流）

4. **预开 `暗影斗篷` 免疫 `Spit Gold` 对团队放池（`Molten Gold`）的影响**
   - **现状与缺口**：5 次预开 `Cloak` 免疫 `Spit Gold`（`265773`）均证实盗贼自身 0 跳伤，但因原始缓存不含 `Debuffs` 流且缺少坐标与地面水池生成事件，**无法确认预开斗篷是否同时消除了盗贼脚下的 `Molten Gold` 金池生成**（若同时消池，则其团队空间收益将远高于单纯省 1 层佯攻）。
   - **补证需求**：采集 `Debuffs` 事件流（核查 `Spit Gold` 减益是否被免疫未挂上）并比对团队空间坐标。
5. **100% 躲避的机制（`Suppression Slam` / `Molten Gold`）真实致死阈值**
   - **现状与缺口**：19 场成功通关日志中 `Suppression Slam`（`270003`）与 `Molten Gold`（`265914`）对盗贼均记录 0 伤害，无法从本队列直接获取误吃后的单发致死伤害数值。
6. **天赋配置自动校验（缺少 `CombatantInfo` 事件）**
   - **现状与缺口**：`Evasion` 的 ~20% 魔法减伤归因于 `Elusiveness`，但部分个体配对波动区间（`9.5%–31.7%`）与 `Feint` 能量消耗/减伤天赋变体无法通过 `CombatantInfo` 逐场核实，只能从结果端反推。
