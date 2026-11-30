> **Phase 21 路径说明**：本文为 Phase 20 原始记录。代码已移至 `research/phase20/`（运行 `python3 -m research.phase20.run_analysis`，测试 `python3 -m unittest research/phase20/test_phase20.py`），攻略移至 `guides/phase20/advanced-subtlety-rogue.md`，清单与缓存路径对照见 [research/README.md](../README.md)。

# Independent Blind Verification Raw Deliverable

- **Verifier Conversation ID**: `ba35429b-7a4e-40c7-abe0-2543bd101203`
- **Completed At**: `2026-11-30T05:56:18Z`
- **Isolation Protocol**: Executed in a separate fresh agent context with zero access to `experiments/phase20/`; operated strictly on raw offline WCL JSON caches (`phase14/samples.json`, `phase9/cohort.json`, `results/phase12/cache/`) using 6 neutral, non-leading quantitative questions.
- **Canonical Reproduction Commands (post-reconciliation)**:
  ```sh
  /opt/homebrew/bin/python3 -m experiments.phase20.run_analysis
  /opt/homebrew/bin/python3 -m unittest experiments/phase20/test_phase20.py -v
  ```

---

## Verbatim Report from Blind Verifier (`ba35429b`)

# Independent Blind Verification Report — Kings' Rest +24 Subtlety Rogue (Midnight 12.0)

**Scope verified from raw WCL JSON caches only** (`phase14/samples.json`, `phase9/cohort.json`, `results/phase12/cache/`):
- **34 unique pulls**: 19 unique +24 Golden Serpent (`2139`) pulls + 15 other-boss pulls across 5 teams (`2142` Mchimba, `2140` Council of Tribes, `2143` King Dazar; 5 each). Every pull has exactly 1 active Subtlety Rogue. All paginated `*-01.json`/`*-02.json` files were loaded.

---

## Q1: `Evasion` (5277) on Magic AoE (`Serpentine Gust` 1311988 & `Gilded Destruction` 1303267)

**Observed facts (1,007 `hitType == 1` ticks across 24 pulls; 168 with `Evasion` active):**
- **Important logging detail**: `Aura Mastery` (`31821`) is logged as a self-buff on the Paladin actor, not on the Rogue (e.g., `1fPnAdcbGTBJk28C` B2139 `ts=5194382–5202399` on `tgt=3`). Tracking `Aura Mastery` party-wide and the other 4 DR buffs (`Feint` 1966, `Fade to Nothing` 386237, `AMZ` 145629, `Blessing of Sacrifice` 6940) on the Rogue:
  - **35 paired within-player comparisons** (same pull, identical 5-buff combo; 20 on `2139`, 15 on `2143`):
    - **35/35 (100%) strictly positive** (`min = +9.48%`, `max = +31.69%`).
    - **Median implied multiplicative DR = `20.00%`** (`mean = 20.15%`, `IQR = 17.50%–23.80%`).
    - Per boss: **Golden Serpent (`2139`, n=20)**: `median = 20.00%` (mean `20.42%`, range `9.72%–31.69%`); **King Dazar (`2143`, n=15)**: `median = 20.00%` (mean `19.78%`, range `9.48%–26.22%`).
  - **Sensitivity check (+`Beacon of the Savior` 1245369, a 10% DR buff)**:
    - **43 paired groups**, **43/43 positive**, **median = `20.00%`** (`mean = 20.48%`, `IQR = 19.39%–22.75%`); **25/43** fall within `[18%, 22%]` and **16/43** within `[19.5%, 20.5%]`.
    - Clean exact-20.00% examples: `GJgWMpTVHcwqkYtA` B2139 (`AMZ+Feint`: `65.35%` vs `56.69%` → `20.00%`), `cXbdMFxawr7qDRtT` B2139 (`Feint`: `58.54%` vs `48.17%` → `20.00%`), `ZjgCNa2kAH7GLvrw` B2143 (`FadeToNothing`: `35.30%` vs `19.12%` → `20.00%`; `none`: `28.11%` vs `10.13%` → `20.00%`).

**Interpretation & caveats:**
- `Evasion` (5277) measurably provides **~20.0% multiplicative DR against magic AoE** in these Midnight 12.0 logs. Residual spread (`~10%–32%`) comes from unstratified transient DR/Versatility buffs (e.g., `Beacon of the Savior`, `Smokescreen`, Versatility procs).

---

## Q2: Mchimba `Drain Fluids` (267618)

**Observed facts (11 Rogue instances across the 5 `2142` pulls; `team-02` had 0):**

| Pull & Rogue | # | Rel Time | Ticks | Tick Offsets (ms) | Post-Tick-1 HP% | Time to HP ≥ 90% | Rogue Defensives `[-2s, +4s]` |
|---|---:|---:|---:|---|---:|---:|---|
| `team-01` `1fPnAdcbGTBJk28C` (等一只七影蝶) | 1 | 7.9s | **1** | `[0]` | 30.6% | +946ms (90.6%) | `Feint` @+628ms, **`Vanish` @+1244ms** |
| `team-01` `1fPnAdcbGTBJk28C` | 2 | 40.7s | **1** | `[0]` | 54.2% | +435ms (100.0%) | **`Cloak` @+752ms** |
| `team-01` `1fPnAdcbGTBJk28C` | 3 | 106.3s | **4** | `[0, 2006, 4005, 6000]` | 29.9% | **+1633ms (100.0%)** | `Feint` @+629ms, `Evasion` @+2068ms *(no Vanish/Cloak)* |
| `team-01` `1fPnAdcbGTBJk28C` | 4 | 204.7s | **1** | `[0]` | 24.9% | +1909ms (100.0%) | `Feint` @+410ms, **`Vanish` @+905ms** |
| `team-02` `kbFvg7yYjaTh3zAr` (Didada) | — | — | 0 | — | — | — | *(0 Drain Fluids damage events on Rogue)* |
| `team-03` `jm7nPhK9VCx1y2tk` (驱夜断愁) | 1 | 73.6s | **1** | `[0]` | 53.5% | +1822ms (99.0%) | `Feint` @-62ms, **`Vanish` @+961ms** |
| `team-03` `jm7nPhK9VCx1y2tk` | 2 | 236.2s | **1** | `[0]` | 44.8% | +409ms (90.2%) | *(none — **boss died 0.7s later** at 236.9s)* |
| `team-04` `ZjgCNa2kAH7GLvrw` (圣糖刺客) | 1 | 73.3s | **1** | `[0]` | 35.6% | +832ms (100.0%) | `Feint` @+595ms, **`Vanish` @+1429ms** |
| `team-04` `ZjgCNa2kAH7GLvrw` | 2 | 106.1s | **1** | `[0]` | 32.7% | +797ms (100.0%) | `Crimson Vial` @-346ms, `Feint` @+1169ms, **`Cloak` @+1451ms** |
| `team-05` `AF7PD3HBZJvGLxRY` (丶吮指原味鸡) | 1 | 40.6s | **1** | `[0]` | 31.0% | +1149ms (100.0%) | `Feint` @+632ms, **`Cloak` @+975ms**, `Crimson Vial` @+2555ms |
| `team-05` `AF7PD3HBZJvGLxRY` | 2 | 77.1s | **1** | `[0]` | 43.8% | +645ms (93.4%) | `Feint` @-202ms, **`Vanish` @+825ms** |
| `team-05` `AF7PD3HBZJvGLxRY` | 3 | 109.9s | **4** | `[0, 1995, 4003, 6007]` | 33.7% | **+681ms (100.0%)** | `Feint` @+154ms, `Evasion` @+1477ms *(no Vanish/Cloak)* |

**What explains 1-tick vs 4-tick outcomes:**
- **Healing to ≥ 90% HP does NOT clear `Drain Fluids` in Midnight 12.0**: In both 4-tick instances (`team-01 #3` and `team-05 #3`), the Rogue reached **100.0% HP before tick 2** (`+1633ms` vs tick 2 at `+2006ms`; `+681ms` vs tick 2 at `+1995ms`) and still took all 4 ticks. Likewise, **22/26 (84.6%)** non-Rogue Drain Fluids instances ticked all 4 times.
- **Exact separator is `Vanish` (1856) or `Cloak of Shadows` (31224)** (plus 1 boss-death cutoff):
  - All **8** non-boss-death 1-tick instances had either **`Vanish`** (5/8, at `+825ms` to `+1429ms`) or **`Cloak of Shadows`** (3/8, at `+752ms` to `+1451ms`) cast between tick 1 and tick 2.
  - The 9th 1-tick instance (`team-03 #2`) ended because Mchimba died 0.7s after tick 1.
  - Both 4-tick instances had **neither** `Vanish` nor `Cloak` cast (`Cloak` had been used 64.8s and 68.3s earlier; `Vanish` 97.2s and 32.0s earlier).

---

## Q3: `Shuriken Toss` (114014) Usage

**Observed facts (34 pulls total):**
- **Total casts**: **54** across **26/34 pulls** (`2139`: 18, `2143`: 13, `2142`: 12, `2140`: 11).
- **Inside melee rotation, NOT ranged downtime filler**:
  - Excluding sub-cast clones (`282449` Secret Technique clone, `212743` Shuriken Storm clone), **53/54 (98.1%)** are immediately preceded by **`Secret Technique` (280719)** (1/54 by `Backstab` 53) at **median gap `1006ms`** (range `989–2015ms`, exact 1.0s GCD).
  - **54/54 (100.0%)** are immediately followed by **`Coup de Grace` (441776)** at **median gap `1002ms`** (range `963–2336ms`).
- **Comparison inside the exact `Secret Technique (280719) → [X] → Coup de Grace (441776)` slot (n=205 total across 34 pulls)**:
  - Slot breakdown: `Shadowstrike` (185438) **72 (35.1%)**, `Shuriken Storm` (197835) **70 (34.1%)**, `Shuriken Toss` (114014) **53 (25.9%)**, `Shiv` (5938) **8 (3.9%)**, `Backstab` (53) **2 (1.0%)**.
  - **Buffs active / triggered (`Shuriken Toss` n=53 vs `Shadowstrike` n=72 in the same slot)**:
    - `Shadow Blades` (`121471`) active: **`27/53 (50.9%)`** vs **`8/72 (11.1%)`** (**4.6× higher** on `Shuriken Toss`!)
    - `Shadow Dance` (`185422`) active: **`50/53 (94.3%)`** (50/54 = 92.6% overall) vs **`72/72 (100.0%)`**
    - `Premeditation` (`343173`) active: **`43/53 (81.1%)`** (consumed within 250ms in `39/53 = 73.6%`) vs **`51/72 (70.8%)`** (consumed `51/72 = 70.8%`)
    - `Silent Storm` (`385727`) active: **`44/53 (83.0%)`** vs **`53/72 (73.6%)`**
    - `Ancient Arts` (`1269163`) active before cast: **`0/53 (0.0%)`** vs **`0/72 (0.0%)`**; **triggered (`applybuff` within 250ms)**: **`48/53 (90.6%)`** vs **`72/72 (100.0%)`** (the 5 remaining `Shuriken Toss` casts likely reflect projectile travel >250ms or target/buff edge cases).

---

## Q4: King Dazar `Gilded Destruction` (1303267) + `Cloak of Shadows` (31224)

**Observed facts (5 King Dazar `2143` pulls; 8 total `Cloak of Shadows` casts — 8/8 near `Gilded Destruction`):**
- Normal (non-Cloak) `Gilded Destruction` rounds deal **15 damage events** (`1` initial hit at `+0ms` + `14` periodic ticks every 1.0s; e.g., `team-01` rounds 2, 3, 5).
- **Every single Cloak cast (8/8)** was pre-cast during the boss's 6.0s `begincast → cast` window, and **every single one (8/8)** resulted in **exactly 1 damage event** (`t_vs_cast = +0ms`, `hitType = 0`, `amount = 0`, `absorbed = 0`, `unmitigatedAmount = 0`) and **0 subsequent periodic ticks**.

---

## Q5: `Shadowstep` (36554) & `Shadow Blades` (121471)

### (a) `Shadowstep` (36554) across 20 pulls (`phase14/samples.json`)
- **Total casts**: **46** (`2139`: 2, `2142`: 16, `2140`: 17, `2143`: 11); **42/46 (91.3%) enemy NPCs**, **4/46 (8.7%) friendly Players** (all 4 from `team-01`).
- **Explosive Totem (`2140`)**: `Shadowstep → Explosive Totem` on **6/9 (66.7%)** attacked waves; median switch time **2460ms** vs **2757ms** (no-SS, n=3).
- **Burn Corruption / Entomb / Quaking Leap**: Raw max offensive cast gap is **longer** in SS cases due to **confounding by indication**; observational logs without position coordinates cannot isolate counterfactual uptime gain.

### (b) `Shadow Blades` (121471) across all 34 pulls
- **Total casts**: **85**; **85/85 (100.0%)** within ±2s of `Voracious Heart of Ula'tek` (`1297761`, median delta `0ms`).
- **`Potion of Recklessness` (`1236994`)**: **18/22 (81.8%)** within ±5s of SB (median delta `0ms`).
- **`Heroism`**: **4/10 (40.0%)** within ±5s; on Council (`2140`), 3/5 teams had SB on CD from prior trash.

---

## Q6: `Feint` (1966) vs `Shadow Dance` (185422)

- **Overall (34 pulls, 372 Feints)**: **154/372 (41.40%)** inside Shadow Dance vs **42.14%** baseline SD uptime (`0.982×`, `z = -0.29`).
- Per boss: `2139` `40.09%` vs `41.98%`; `2142` `52.17%` vs `42.76%`; `2140` `50.00%` vs `41.44%`; `2143` `27.78%` vs `42.98%`.
- **Conclusion**: No overall evidence that Subtlety Rogues avoid casting `Feint` during `Shadow Dance`.
