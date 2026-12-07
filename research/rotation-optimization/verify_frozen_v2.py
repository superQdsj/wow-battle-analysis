"""Formal Frozen V2 Holdout Verification & Ablation Suite for Phase 8.5 Round 2.

Evaluates the frozen Round 2 strategies (`apls/opt_independent_v2.simc` and
`apls/opt_practical_mplus_v2.simc`) against BOTH the unmodified SimC Community
Default APL (`B0_community_baseline`) and Round 1's frozen strategy
(`apls/opt_independent_v1.simc`) across 6 strict verification suites:

  1. Official Phase 8 Benchmark Sync (didada_base, 240s + 100M HP, 3 Phase 8 seeds x N=1000)
     -- explicitly tagged as benchmark sync, NOT unseen holdout.
  2. Brand-New Unseen Durations, Variable Length & Unseen HP Targets (seeds 20270201-03)
  3. 6 Unseen Character Builds / Talents / Races / Tier / Stat Profiles x 2 Unseen Durations
  4. 8 Brand-New Unseen Combat Styles & Multi-Target (Light/HeavyMovement, Beastlord,
     DungeonSlice, HecticAddCleave 300s, 2T, 4T, 6T)
  5. Fairness & Non-Bug-Exploit Check (bugs=0 on unseen 270s & 120M HP) + Integrity Audit
  6. Formal V2 Leave-One-Out Ablation on unseen 270s + 120M HP (+ AoE BP ablation on HAC/4T)

Outputs: research/rotation-optimization/v2-verification-results.json
"""

from __future__ import annotations

import hashlib
import json
import math
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

OPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = OPT_DIR.parent.parent
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(OPT_DIR))

from sim_harness import (
    DIDADA_BASE,
    PHASE8_OFFICIAL_SEEDS,
    Scenario,
    SimResult,
    run_sim,
    top_ability_diffs,
    welch_test,
)

# Brand-new V2 holdout seeds (never used in R1 exploration, R1 holdout, or R2 dev/pruning)
V2_HOLDOUT_SEEDS = (20270201, 20270202, 20270203)

APL_V1_IND_PATH = OPT_DIR / "apls" / "opt_independent_v1.simc"
APL_V1_PRAC_PATH = OPT_DIR / "apls" / "opt_practical_mplus_v1.simc"
APL_V2_IND_PATH = OPT_DIR / "apls" / "opt_independent_v2.simc"
APL_V2_PRAC_PATH = OPT_DIR / "apls" / "opt_practical_mplus_v2.simc"
PROFILES_DIR = OPT_DIR / "profiles"

JOB_COUNTER = {"jobs": 0, "effective_iterations": 0}


def tracked_run(
    label: str,
    apl_text: str | None,
    scenario: Scenario,
    seed: int,
    effective_iterations: int,
) -> SimResult:
    JOB_COUNTER["jobs"] += 1
    JOB_COUNTER["effective_iterations"] += effective_iterations
    return run_sim(label, apl_text, scenario, seed=seed, effective_iterations=effective_iterations)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def count_exec_lines(apl_text: str) -> int:
    return sum(1 for line in apl_text.splitlines() if line.strip() and not line.strip().startswith("#"))


def pool_multi_seed(results: list[SimResult]) -> dict[str, float]:
    n_total = sum(r.iterations for r in results)
    mean_dps = sum(r.dps_mean * r.iterations for r in results) / n_total
    var_sum = sum(
        (r.iterations - 1) * (r.dps_std ** 2) + r.iterations * ((r.dps_mean - mean_dps) ** 2)
        for r in results
    )
    pooled_std = math.sqrt(var_sum / max(1, n_total - 1))
    ci95 = 1.96 * pooled_std / math.sqrt(n_total)
    mean_ttk = sum(r.ttk_mean * r.iterations for r in results) / n_total
    ttk_var = sum(
        (r.iterations - 1) * (r.ttk_std ** 2) + r.iterations * ((r.ttk_mean - mean_ttk) ** 2)
        for r in results
    )
    ttk_std = math.sqrt(ttk_var / max(1, n_total - 1))
    ttk_ci95 = 1.96 * ttk_std / math.sqrt(n_total)
    return {
        "n_total": n_total,
        "dps_mean": round(mean_dps, 2),
        "dps_std": round(pooled_std, 2),
        "dps_ci95": round(ci95, 2),
        "seed_range": round(max(r.dps_mean for r in results) - min(r.dps_mean for r in results), 2),
        "ttk_mean": round(mean_ttk, 3),
        "ttk_ci95": round(ttk_ci95, 3),
        "dmg_min": round(min(r.dmg_min for r in results), 1),
    }


def welch_pooled(a: dict[str, float], b: dict[str, float]) -> dict[str, float]:
    diff = a["dps_mean"] - b["dps_mean"]
    pct = diff / b["dps_mean"] * 100.0
    se = math.sqrt((a["dps_std"] ** 2) / a["n_total"] + (b["dps_std"] ** 2) / b["n_total"])
    t_stat = diff / se if se > 0 else 0.0
    p_val = math.erfc(abs(t_stat) / math.sqrt(2.0)) if se > 0 else 1.0
    return {
        "diff_dps": round(diff, 2),
        "diff_pct": round(pct, 3),
        "ci95": round(1.96 * se, 2),
        "t_stat": round(t_stat, 2),
        "p_value": p_val,
    }


def pack_res(r: SimResult) -> dict[str, Any]:
    return {
        "label": r.label,
        "scenario": r.scenario,
        "seed": r.seed,
        "iterations": r.iterations,
        "dps_mean": round(r.dps_mean, 2),
        "dps_std": round(r.dps_std, 2),
        "dps_ci95": round(r.dps_ci95, 2),
        "dps_p05": round(r.dps_p05, 2),
        "dps_p50": round(r.dps_p50, 2),
        "dps_p95": round(r.dps_p95, 2),
        "ttk_mean": round(r.ttk_mean, 3),
        "ttk_ci95": round(r.ttk_ci95, 3),
        "ttk_max": round(r.ttk_max, 3),
        "dmg_min": round(r.dmg_min, 1),
        "waiting_time": round(r.waiting_time, 3),
        "non_item_warnings": r.non_item_warnings,
        "folded_markers": r.folded_markers,
    }


def assert_clean(r: SimResult, target_hp: int | None = None) -> None:
    assert len(r.non_item_warnings) == 0, f"{r.label} ({r.scenario}) warnings: {r.non_item_warnings}"
    assert r.folded_markers == 0, f"{r.label} ({r.scenario}) folded markers: {r.folded_markers}"
    if target_hp is not None:
        assert r.dmg_min >= target_hp, f"{r.label} ({r.scenario}) truncated: dmg_min={r.dmg_min} < {target_hp}"


def make_v2_ablation_apl(remove_rule: str) -> str:
    """Build exact leave-one-out variant of OPT_independent_v2 by removing or reverting one named rule."""
    text = APL_V2_IND_PATH.read_text(encoding="utf-8")
    lines = text.splitlines()

    if remove_rule == "NO_ood_apex":
        lines = [
            l for l in lines
            if l not in (
                "actions.apex_prep+=/gloomblade,if=!variable.in_stealth&variable.need_aa&variable.targets<2&combo_points>=6",
                "actions.apex_prep+=/backstab,if=!variable.in_stealth&variable.need_aa&variable.targets<2&combo_points>=6",
            )
        ]
    elif remove_rule == "NO_dance_aa_guard":
        lines = [
            l.replace("&(buff.ancient_arts.up|buff.shadow_techniques.stack<5)", "")
            if l.startswith("actions.cds+=/shadow_dance,if=variable.ready_dance")
            else l
            for l in lines
        ]
    elif remove_rule == "NO_sb_res_dur10":
        # Revert V2 Haste-consistent (duration - 10) back to community (25 - duration)
        lines = [
            l.replace("cooldown.secret_technique.duration-10", "25-cooldown.secret_technique.duration")
            for l in lines
        ]
    elif remove_rule == "NO_smart_d2":
        # Revert V2 Smart SB Dance #2 back to V1 simple (sec<=6 | sb<=6)
        lines = [
            l.replace(
                "|(combo_points>=6&(buff.ancient_arts.up|buff.escalating_blade.stack=4))",
                "",
            )
            if l.startswith("actions.cds+=/shadow_dance,if=buff.shadow_blades.up")
            else l
            for l in lines
        ]
    elif remove_rule == "NO_bp_adaptive":
        # Revert V2 target-adaptive Black Powder back to V1 uniform 6s hold across all target counts
        new_lines = []
        for l in lines:
            if l.startswith("actions.finish+=/black_powder,if="):
                new_lines.append(
                    "actions.finish+=/black_powder,if=variable.targets>=(3-talent.potent_powder)&(cooldown.secret_technique.remains>=6|fight_remains<=8|buff.shadow_dance.up|buff.shadow_blades.up)"
                )
            elif l == "actions.apex_prep+=/shuriken_storm,if=!variable.in_stealth&variable.need_aa&cooldown.shadow_blades.ready&variable.targets>=3-set_bonus.midnight_season_2_2pc&combo_points>=6":
                continue
            else:
                new_lines.append(l)
        lines = new_lines
    elif remove_rule == "NO_pre_dance_goremaw":
        lines = [l for l in lines if not l.startswith("actions.cds+=/goremaws_bite,if=!variable.in_stealth")]
    elif remove_rule == "NO_goremaw_sb_hold25":
        lines = [l.replace("&(buff.shadow_blades.up|cooldown.shadow_blades.remains>25)", "") for l in lines]
    elif remove_rule == "NO_pool_rem6":
        lines = [
            l.replace("cooldown.secret_technique.remains>=6", "cooldown.secret_technique.remains>=3")
            if l.startswith("actions.finish+=")
            else l
            for l in lines
        ]
    elif remove_rule == "NO_sb_sec_ready":
        lines = [
            l.replace("cooldown.secret_technique.ready", "cooldown.secret_technique.remains<=5")
            if l.startswith("actions.cds+=/shadow_blades")
            else l
            for l in lines
        ]
    elif remove_rule == "NO_apex_sec_pre":
        lines = [
            l.replace("(buff.supercharge_1.up|cooldown.secret_technique.remains<=gcd.max)", "buff.supercharge_1.up")
            if l.startswith("actions.apex_prep")
            else l
            for l in lines
        ]
    elif remove_rule == "NO_apex_storm":
        lines = [l for l in lines if not l.startswith("actions.apex_prep+=/shuriken_storm,if=variable.need_aa&(buff.supercharge_1.up")]
    elif remove_rule == "NO_apex_backstab":
        lines = [l for l in lines if not l.startswith("actions.apex_prep+=/backstab,if=variable.need_aa&(buff.supercharge_1.up")]
    else:
        raise ValueError(f"Unknown ablation rule: {remove_rule}")

    out = "\n".join(lines) + "\n"
    assert out != text, f"Ablation {remove_rule} produced identical APL!"
    return out


def pack_welch(w: dict[str, float]) -> dict[str, float]:
    return {
        "diff_dps": round(w["diff_dps"], 2),
        "diff_pct": round(w["diff_pct"], 3),
        "ci95": round(w["ci95"], 2),
        "t_stat": round(w["t_stat"], 2),
        "p_value": w["p_value"],
    }


def main() -> None:
    t0 = time.time()
    started_at = datetime.now(timezone.utc).isoformat()

    apl_v1_ind = APL_V1_IND_PATH.read_text(encoding="utf-8")
    apl_v2_ind = APL_V2_IND_PATH.read_text(encoding="utf-8")
    apl_v2_prac = APL_V2_PRAC_PATH.read_text(encoding="utf-8")

    # Verify strict APL hygiene
    for name, txt in [("v2_ind", apl_v2_ind), ("v2_prac", apl_v2_prac)]:
        assert "community_fallback" not in txt, f"{name} must have zero community_fallback"
        n_lines = count_exec_lines(txt)
        assert n_lines < 80, f"{name} exceeds 80 executable lines ({n_lines})"

    # Verify Round 1 frozen deliverables untouched
    v1_results = json.loads((OPT_DIR / "verification-results.json").read_text(encoding="utf-8"))
    assert sha256_file(APL_V1_IND_PATH) == v1_results["metadata"]["opt_independent_v1_sha256"], "v1_ind modified!"
    assert sha256_file(APL_V1_PRAC_PATH) == v1_results["metadata"]["opt_practical_mplus_v1_sha256"], "v1_prac modified!"

    report: dict[str, Any] = {
        "metadata": {
            "started_at_utc": started_at,
            "opt_independent_v1_sha256": sha256_file(APL_V1_IND_PATH),
            "opt_independent_v2_sha256": sha256_file(APL_V2_IND_PATH),
            "opt_practical_mplus_v2_sha256": sha256_file(APL_V2_PRAC_PATH),
            "opt_independent_v2_exec_lines": count_exec_lines(apl_v2_ind),
            "opt_practical_mplus_v2_exec_lines": count_exec_lines(apl_v2_prac),
            "phase8_official_seeds": list(PHASE8_OFFICIAL_SEEDS),
            "v2_holdout_seeds": list(V2_HOLDOUT_SEEDS),
            "community_fallback_used": False,
            "v1_preserved_untouched": True,
        },
        "suite1_official_benchmark_sync": {},
        "suite2_unseen_durations_and_hp": {},
        "suite3_unseen_builds": {},
        "suite4_unseen_combat_styles_and_multitarget": {},
        "suite5_bugs0_fairness": {},
        "suite6_v2_ablation": {},
    }

    # =========================================================================
    # SUITE 1: Official Phase 8 Benchmark Sync (didada_base, 3 seeds x N=1000)
    # =========================================================================
    print("=== SUITE 1: Official Phase 8 Benchmark Sync (B0 vs v1 vs v2 vs v2_prac) ===", flush=True)
    suite1_scenarios = [
        Scenario(name="fixed_240s", fixed_time=1, max_time=240),
        Scenario(name="fixed_100m_hp", fixed_time=0, max_time=1200, target_health=100_000_000),
    ]
    for sc in suite1_scenarios:
        buckets: dict[str, list[SimResult]] = {"B0": [], "v1_ind": [], "v2_ind": [], "v2_prac": []}
        for seed in PHASE8_OFFICIAL_SEEDS:
            for key, apl in [
                ("B0", None),
                ("v1_ind", apl_v1_ind),
                ("v2_ind", apl_v2_ind),
                ("v2_prac", apl_v2_prac),
            ]:
                r = tracked_run(f"{key}_{sc.name}", apl, sc, seed=seed, effective_iterations=1000)
                assert_clean(r, sc.target_health)
                buckets[key].append(r)

        pooled = {k: pool_multi_seed(v) for k, v in buckets.items()}
        entry = {
            "is_unseen_holdout": False,
            "per_seed": {k: [pack_res(r) for r in v] for k, v in buckets.items()},
            "pooled": pooled,
            "v1_vs_B0": welch_pooled(pooled["v1_ind"], pooled["B0"]),
            "v2_vs_B0": welch_pooled(pooled["v2_ind"], pooled["B0"]),
            "v2_vs_v1": welch_pooled(pooled["v2_ind"], pooled["v1_ind"]),
            "v2_prac_vs_B0": welch_pooled(pooled["v2_prac"], pooled["B0"]),
            "v2_prac_vs_v1": welch_pooled(pooled["v2_prac"], pooled["v1_ind"]),
            "v2_prac_vs_v2": welch_pooled(pooled["v2_prac"], pooled["v2_ind"]),
            "top_ability_diffs_v2_vs_B0": [
                {"ability": a, "diff_dps": round(d, 1), "v2_uses": round(u2, 2), "b0_uses": round(u0, 2)}
                for a, d, u2, u0 in top_ability_diffs(buckets["v2_ind"][0], buckets["B0"][0], top_k=12)
            ],
            "top_ability_diffs_v2_vs_v1": [
                {"ability": a, "diff_dps": round(d, 1), "v2_uses": round(u2, 2), "v1_uses": round(u1, 2)}
                for a, d, u2, u1 in top_ability_diffs(buckets["v2_ind"][0], buckets["v1_ind"][0], top_k=10)
            ],
            "key_buffs_seed0": {
                k: {
                    "ancient_arts_procs": round(buckets[k][0].buff_procs.get("ancient_arts", 0.0), 2),
                    "ancient_arts_up": round(buckets[k][0].buff_uptime.get("ancient_arts", 0.0), 2),
                    "silent_storm_procs": round(buckets[k][0].buff_procs.get("silent_storm", 0.0), 2),
                    "flawless_form_up": round(buckets[k][0].buff_uptime.get("flawless_form", 0.0), 2),
                    "shadow_dance_procs": round(buckets[k][0].buff_procs.get("shadow_dance", 0.0), 2),
                    "shadow_blades_procs": round(buckets[k][0].buff_procs.get("shadow_blades", 0.0), 2),
                }
                for k in ("B0", "v1_ind", "v2_ind", "v2_prac")
            },
        }
        report["suite1_official_benchmark_sync"][sc.name] = entry
        print(
            f"  [SYNC] {sc.name:14s}: B0={pooled['B0']['dps_mean']:.1f} | "
            f"v1={pooled['v1_ind']['dps_mean']:.1f} ({entry['v1_vs_B0']['diff_pct']:+.2f}%) | "
            f"v2={pooled['v2_ind']['dps_mean']:.1f} ({entry['v2_vs_B0']['diff_pct']:+.2f}%, vs v1 {entry['v2_vs_v1']['diff_dps']:+.1f}) | "
            f"prac={pooled['v2_prac']['dps_mean']:.1f} ({entry['v2_prac_vs_B0']['diff_pct']:+.2f}%)",
            flush=True,
        )

    # =========================================================================
    # SUITE 2: 7 Brand-New Unseen Durations / Variable Length / HP Targets
    # =========================================================================
    print("=== SUITE 2: Unseen Durations / Variable Length / HP Targets ===", flush=True)
    suite2_specs = [
        (Scenario(name="v2_fixed_120s", fixed_time=1, max_time=120), V2_HOLDOUT_SEEDS[0]),
        (Scenario(name="v2_fixed_210s", fixed_time=1, max_time=210), V2_HOLDOUT_SEEDS[0]),
        (Scenario(name="v2_fixed_270s", fixed_time=1, max_time=270), V2_HOLDOUT_SEEDS[1]),
        (Scenario(name="v2_fixed_420s", fixed_time=1, max_time=420), V2_HOLDOUT_SEEDS[1]),
        (Scenario(name="v2_varlen_300s", fixed_time=0, max_time=300, vary_combat_length=0.20), V2_HOLDOUT_SEEDS[2]),
        (Scenario(name="v2_hp_80m", fixed_time=0, max_time=1200, target_health=80_000_000), V2_HOLDOUT_SEEDS[0]),
        (Scenario(name="v2_hp_120m", fixed_time=0, max_time=1500, target_health=120_000_000), V2_HOLDOUT_SEEDS[1]),
    ]
    for sc, seed in suite2_specs:
        res = {}
        for key, apl in [("B0", None), ("v1_ind", apl_v1_ind), ("v2_ind", apl_v2_ind), ("v2_prac", apl_v2_prac)]:
            r = tracked_run(f"{key}_{sc.name}", apl, sc, seed=seed, effective_iterations=1000)
            assert_clean(r, sc.target_health)
            res[key] = r
        w_v1 = pack_welch(welch_test(res["v1_ind"], res["B0"]))
        w_v2 = pack_welch(welch_test(res["v2_ind"], res["B0"]))
        w_v2_v1 = pack_welch(welch_test(res["v2_ind"], res["v1_ind"]))
        w_prac = pack_welch(welch_test(res["v2_prac"], res["B0"]))
        report["suite2_unseen_durations_and_hp"][sc.name] = {
            "is_unseen_holdout": True,
            "seed": seed,
            "results": {k: pack_res(r) for k, r in res.items()},
            "v1_vs_B0": w_v1,
            "v2_vs_B0": w_v2,
            "v2_vs_v1": w_v2_v1,
            "v2_prac_vs_B0": w_prac,
        }
        print(
            f"  [HOLD] {sc.name:16s}: B0={res['B0'].dps_mean:8.1f} | "
            f"v1={w_v1['diff_pct']:+.2f}% | v2={w_v2['diff_pct']:+.2f}% (vs v1 {w_v2_v1['diff_dps']:+.1f}) | "
            f"prac={w_prac['diff_pct']:+.2f}%",
            flush=True,
        )

    # =========================================================================
    # SUITE 3: 6 Unseen Character Builds x 2 Unseen Durations (210s & 80M HP)
    # =========================================================================
    print("=== SUITE 3: 6 Unseen Character Builds x 2 Unseen Durations ===", flush=True)
    build_profiles = [
        ("v2_gloomblade_belf", PROFILES_DIR / "v2_holdout_gloomblade_belf.simc", V2_HOLDOUT_SEEDS[0]),
        ("v2_troll_high_haste", PROFILES_DIR / "v2_holdout_troll_high_haste.simc", V2_HOLDOUT_SEEDS[0]),
        ("v2_dual_passive_trinkets", PROFILES_DIR / "v2_holdout_dual_passive_trinkets.simc", V2_HOLDOUT_SEEDS[1]),
        ("v2_2pc_only", PROFILES_DIR / "v2_holdout_2pc_only.simc", V2_HOLDOUT_SEEDS[1]),
        ("v2_human_low_haste", PROFILES_DIR / "v2_holdout_human_low_haste.simc", V2_HOLDOUT_SEEDS[2]),
        ("v2_no_danse_finality", PROFILES_DIR / "holdout_no_danse_finality.simc", V2_HOLDOUT_SEEDS[2]),
    ]
    for pname, ppath, seed in build_profiles:
        for mode_name, sc in [
            (f"{pname}_210s", Scenario(name=f"{pname}_210s", fixed_time=1, max_time=210, profile_path=ppath)),
            (f"{pname}_80m", Scenario(name=f"{pname}_80m", fixed_time=0, max_time=1200, target_health=80_000_000, profile_path=ppath)),
        ]:
            res = {}
            for key, apl in [("B0", None), ("v2_ind", apl_v2_ind), ("v2_prac", apl_v2_prac)]:
                r = tracked_run(f"{key}_{mode_name}", apl, sc, seed=seed, effective_iterations=1000)
                assert_clean(r, sc.target_health)
                res[key] = r
            w_v2 = pack_welch(welch_test(res["v2_ind"], res["B0"]))
            w_prac = pack_welch(welch_test(res["v2_prac"], res["B0"]))
            report["suite3_unseen_builds"][mode_name] = {
                "is_unseen_holdout": True,
                "profile": ppath.name,
                "seed": seed,
                "results": {k: pack_res(r) for k, r in res.items()},
                "v2_vs_B0": w_v2,
                "v2_prac_vs_B0": w_prac,
            }
            print(
                f"  [BLD ] {mode_name:30s}: B0={res['B0'].dps_mean:8.1f} | "
                f"v2={w_v2['diff_dps']:+8.1f} ({w_v2['diff_pct']:+.2f}%) | "
                f"prac={w_prac['diff_dps']:+8.1f} ({w_prac['diff_pct']:+.2f}%)",
                flush=True,
            )

    # =========================================================================
    # SUITE 4: 8 Brand-New Unseen Combat Styles & Multi-Target
    # =========================================================================
    print("=== SUITE 4: 8 Unseen Combat Styles & Multi-Target ===", flush=True)
    suite4_specs = [
        (Scenario(name="v2_light_movement_270s", fixed_time=1, max_time=270, fight_style="LightMovement"), V2_HOLDOUT_SEEDS[0], 1000),
        (Scenario(name="v2_heavy_movement_270s", fixed_time=1, max_time=270, fight_style="HeavyMovement"), V2_HOLDOUT_SEEDS[1], 1000),
        (Scenario(name="v2_beastlord_300s", fixed_time=1, max_time=300, fight_style="Beastlord"), V2_HOLDOUT_SEEDS[2], 1000),
        (Scenario(name="v2_dungeonslice", fixed_time=0, max_time=360, fight_style="DungeonSlice"), V2_HOLDOUT_SEEDS[1], 500),
        (Scenario(name="v2_hectic_add_cleave_300s", fixed_time=1, max_time=300, fight_style="HecticAddCleave"), V2_HOLDOUT_SEEDS[2], 1000),
        (Scenario(name="v2_cleave_2t_270s", fixed_time=1, max_time=270, desired_targets=2), V2_HOLDOUT_SEEDS[0], 1000),
        (Scenario(name="v2_aoe_4t_180s", fixed_time=1, max_time=180, desired_targets=4), V2_HOLDOUT_SEEDS[1], 1000),
        (Scenario(name="v2_aoe_6t_120s", fixed_time=1, max_time=120, desired_targets=6), V2_HOLDOUT_SEEDS[2], 1000),
    ]
    for sc, seed, iters in suite4_specs:
        res = {}
        for key, apl in [("B0", None), ("v1_ind", apl_v1_ind), ("v2_ind", apl_v2_ind), ("v2_prac", apl_v2_prac)]:
            r = tracked_run(f"{key}_{sc.name}", apl, sc, seed=seed, effective_iterations=iters)
            assert_clean(r)
            res[key] = r
        w_v1 = pack_welch(welch_test(res["v1_ind"], res["B0"]))
        w_v2 = pack_welch(welch_test(res["v2_ind"], res["B0"]))
        w_v2_v1 = pack_welch(welch_test(res["v2_ind"], res["v1_ind"]))
        w_prac = pack_welch(welch_test(res["v2_prac"], res["B0"]))
        report["suite4_unseen_combat_styles_and_multitarget"][sc.name] = {
            "is_unseen_holdout": True,
            "seed": seed,
            "iterations": iters,
            "results": {k: pack_res(r) for k, r in res.items()},
            "v1_vs_B0": w_v1,
            "v2_vs_B0": w_v2,
            "v2_vs_v1": w_v2_v1,
            "v2_prac_vs_B0": w_prac,
        }
        print(
            f"  [STYL] {sc.name:25s}: B0={res['B0'].dps_mean:9.1f} | "
            f"v1={w_v1['diff_pct']:+.2f}% | v2={w_v2['diff_pct']:+.2f}% (vs v1 {w_v2_v1['diff_dps']:+.1f}) | "
            f"prac={w_prac['diff_pct']:+.2f}%",
            flush=True,
        )

    # =========================================================================
    # SUITE 5: Fairness & Non-Bug-Exploit Check (bugs=0 on unseen 270s & 120M HP)
    # =========================================================================
    print("=== SUITE 5: Fairness & Non-Bug-Exploit Check (bugs=0) ===", flush=True)
    suite5_specs = [
        Scenario(name="v2_fixed_270s_bugs0", fixed_time=1, max_time=270, bugs=0),
        Scenario(name="v2_hp_120m_bugs0", fixed_time=0, max_time=1500, target_health=120_000_000, bugs=0),
    ]
    for sc in suite5_specs:
        res = {}
        for key, apl in [("B0", None), ("v1_ind", apl_v1_ind), ("v2_ind", apl_v2_ind), ("v2_prac", apl_v2_prac)]:
            r = tracked_run(f"{key}_{sc.name}", apl, sc, seed=V2_HOLDOUT_SEEDS[0], effective_iterations=1000)
            assert_clean(r, sc.target_health)
            res[key] = r
        w_v1 = pack_welch(welch_test(res["v1_ind"], res["B0"]))
        w_v2 = pack_welch(welch_test(res["v2_ind"], res["B0"]))
        w_prac = pack_welch(welch_test(res["v2_prac"], res["B0"]))
        report["suite5_bugs0_fairness"][sc.name] = {
            "is_unseen_holdout": True,
            "seed": V2_HOLDOUT_SEEDS[0],
            "results": {k: pack_res(r) for k, r in res.items()},
            "v1_vs_B0": w_v1,
            "v2_vs_B0": w_v2,
            "v2_prac_vs_B0": w_prac,
        }
        print(
            f"  [BUG0] {sc.name:20s}: B0={res['B0'].dps_mean:8.1f} | "
            f"v1={w_v1['diff_pct']:+.2f}% | v2={w_v2['diff_pct']:+.2f}% | prac={w_prac['diff_pct']:+.2f}%",
            flush=True,
        )

    # =========================================================================
    # SUITE 6: Formal V2 Holdout Leave-One-Out Ablation
    # =========================================================================
    print("=== SUITE 6: Formal V2 Holdout Leave-One-Out Ablation ===", flush=True)
    ab_sc_270 = Scenario(name="v2_ablation_270s", fixed_time=1, max_time=270)
    ab_sc_120m = Scenario(name="v2_ablation_120m", fixed_time=0, max_time=1500, target_health=120_000_000)
    base_270 = tracked_run("v2_full_270s", apl_v2_ind, ab_sc_270, seed=V2_HOLDOUT_SEEDS[0], effective_iterations=1000)
    base_120m = tracked_run("v2_full_120m", apl_v2_ind, ab_sc_120m, seed=V2_HOLDOUT_SEEDS[0], effective_iterations=1000)
    assert_clean(base_270)
    assert_clean(base_120m, 120_000_000)

    st_ablation_rules = [
        "NO_ood_apex",
        "NO_dance_aa_guard",
        "NO_sb_res_dur10",
        "NO_smart_d2",
        "NO_pre_dance_goremaw",
        "NO_goremaw_sb_hold25",
        "NO_pool_rem6",
        "NO_sb_sec_ready",
        "NO_apex_sec_pre",
        "NO_apex_storm",
        "NO_apex_backstab",
    ]
    st_ablation_out = {}
    for rule in st_ablation_rules:
        abl_apl = make_v2_ablation_apl(rule)
        r270 = tracked_run(f"abl_{rule}_270s", abl_apl, ab_sc_270, seed=V2_HOLDOUT_SEEDS[0], effective_iterations=1000)
        r120 = tracked_run(f"abl_{rule}_120m", abl_apl, ab_sc_120m, seed=V2_HOLDOUT_SEEDS[0], effective_iterations=1000)
        assert_clean(r270)
        assert_clean(r120, 120_000_000)
        # Positive delta_when_present = how much DPS this rule contributes
        d270 = pack_welch(welch_test(base_270, r270))
        d120 = pack_welch(welch_test(base_120m, r120))
        st_ablation_out[rule] = {
            "seed": V2_HOLDOUT_SEEDS[0],
            "v2_270s_contribution": d270,
            "v2_120m_contribution": d120,
            "ablated_270s_dps": round(r270.dps_mean, 2),
            "ablated_120m_dps": round(r120.dps_mean, 2),
        }
        print(
            f"  [ABL ] {rule:22s}: 270s contrib={d270['diff_dps']:+7.1f} ({d270['diff_pct']:+.2f}%) | "
            f"120M contrib={d120['diff_dps']:+7.1f} ({d120['diff_pct']:+.2f}%)",
            flush=True,
        )

    # AoE Black Powder adaptive ablation on unseen HAC 300s & 4T 180s
    abl_bp = make_v2_ablation_apl("NO_bp_adaptive")
    sc_hac = Scenario(name="v2_ablation_hac_300s", fixed_time=1, max_time=300, fight_style="HecticAddCleave")
    sc_4t = Scenario(name="v2_ablation_4t_180s", fixed_time=1, max_time=180, desired_targets=4)
    r_hac_full = tracked_run("v2_full_hac", apl_v2_ind, sc_hac, seed=V2_HOLDOUT_SEEDS[2], effective_iterations=1000)
    r_hac_abl = tracked_run("abl_NO_bp_adaptive_hac", abl_bp, sc_hac, seed=V2_HOLDOUT_SEEDS[2], effective_iterations=1000)
    r_4t_full = tracked_run("v2_full_4t", apl_v2_ind, sc_4t, seed=V2_HOLDOUT_SEEDS[1], effective_iterations=1000)
    r_4t_abl = tracked_run("abl_NO_bp_adaptive_4t", abl_bp, sc_4t, seed=V2_HOLDOUT_SEEDS[1], effective_iterations=1000)
    assert_clean(r_hac_full)
    assert_clean(r_hac_abl)
    assert_clean(r_4t_full)
    assert_clean(r_4t_abl)
    d_hac = pack_welch(welch_test(r_hac_full, r_hac_abl))
    d_4t = pack_welch(welch_test(r_4t_full, r_4t_abl))
    print(
        f"  [ABL ] {'NO_bp_adaptive':22s}: HAC 300s contrib={d_hac['diff_dps']:+7.1f} ({d_hac['diff_pct']:+.2f}%) | "
        f"4T 180s contrib={d_4t['diff_dps']:+7.1f} ({d_4t['diff_pct']:+.2f}%)",
        flush=True,
    )

    report["suite6_v2_ablation"] = {
        "is_unseen_holdout": True,
        "base_v2_270s_dps": round(base_270.dps_mean, 2),
        "base_v2_120m_dps": round(base_120m.dps_mean, 2),
        "st_rules": st_ablation_out,
        "aoe_bp_adaptive": {
            "hac_300s_contribution": d_hac,
            "aoe_4t_180s_contribution": d_4t,
            "full_hac_dps": round(r_hac_full.dps_mean, 2),
            "ablated_hac_dps": round(r_hac_abl.dps_mean, 2),
            "full_4t_dps": round(r_4t_full.dps_mean, 2),
            "ablated_4t_dps": round(r_4t_abl.dps_mean, 2),
        },
    }

    elapsed = round(time.time() - t0, 2)
    report["metadata"]["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
    report["metadata"]["elapsed_seconds"] = elapsed
    report["metadata"]["sim_jobs"] = JOB_COUNTER["jobs"]
    report["metadata"]["sim_effective_iterations"] = JOB_COUNTER["effective_iterations"]

    out_path = OPT_DIR / "v2-verification-results.json"
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(
        f"\nDONE! Saved {out_path.name} ({JOB_COUNTER['jobs']} jobs, "
        f"{JOB_COUNTER['effective_iterations']:,} effective iters, {elapsed:.1f}s).",
        flush=True,
    )


if __name__ == "__main__":
    main()
