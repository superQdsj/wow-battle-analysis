"""Formal Frozen Holdout Verification & Ablation Suite for Phase 8.5.

Evaluates the frozen independent candidate APL (`apls/opt_independent_v1.simc`)
and human-executable M+ practical variant (`apls/opt_practical_mplus_v1.simc`)
against the unmodified SimC Community Default APL (`B0_community_baseline`)
across 6 strict verification suites:
  1. Official Phase 8 Benchmark Sync (didada_base, 240s + 100M HP, 3 Phase 8 seeds x N=1000)
  2. Unseen Durations, Variable Fight Length & Unseen HP Targets (new holdout seeds 20270101-03)
  3. Unseen Character Builds / Talents / Races / Tier Toggle (4 independent profiles)
  4. Multi-Target (2T/3T/5T) & M+ Fight Styles (HecticAddCleave, DungeonSlice)
  5. Fairness & Non-Bug-Exploit Verification (bugs=0 on 240s & 100M HP, SHA-256 & warning audit)
  6. Formal Leave-One-Out Ablation of all 12 independent rules (holdout seed 20270101, N=1000)
"""

from __future__ import annotations

import hashlib
import json
import math
import sys
from pathlib import Path
from typing import Any

OPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = OPT_DIR.parent.parent
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(OPT_DIR))

from sim_harness import (
    DIDADA_BASE,
    HOLDOUT_SEEDS,
    PHASE8_OFFICIAL_SEEDS,
    Scenario,
    SimResult,
    run_sim,
    top_ability_diffs,
    welch_test,
)

APL_IND_PATH = OPT_DIR / "apls" / "opt_independent_v1.simc"
APL_PRAC_PATH = OPT_DIR / "apls" / "opt_practical_mplus_v1.simc"
PROFILES_DIR = OPT_DIR / "profiles"


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def count_exec_lines(apl_text: str) -> int:
    return sum(1 for line in apl_text.splitlines() if line.strip() and not line.strip().startswith("#"))


def pool_multi_seed(results: list[SimResult]) -> dict[str, float]:
    n_total = sum(r.iterations for r in results)
    mean_dps = sum(r.dps_mean * r.iterations for r in results) / n_total
    # Pooled variance across equal-N seeds
    var_sum = sum((r.iterations - 1) * (r.dps_std ** 2) + r.iterations * ((r.dps_mean - mean_dps) ** 2) for r in results)
    pooled_std = math.sqrt(var_sum / max(1, n_total - 1))
    ci95 = 1.96 * pooled_std / math.sqrt(n_total)
    mean_ttk = sum(r.ttk_mean * r.iterations for r in results) / n_total
    ttk_var = sum((r.iterations - 1) * (r.ttk_std ** 2) + r.iterations * ((r.ttk_mean - mean_ttk) ** 2) for r in results)
    ttk_std = math.sqrt(ttk_var / max(1, n_total - 1))
    ttk_ci95 = 1.96 * ttk_std / math.sqrt(n_total)
    return {
        "n_total": n_total,
        "dps_mean": mean_dps,
        "dps_std": pooled_std,
        "dps_ci95": ci95,
        "seed_range": max(r.dps_mean for r in results) - min(r.dps_mean for r in results),
        "ttk_mean": mean_ttk,
        "ttk_ci95": ttk_ci95,
        "dmg_min": min(r.dmg_min for r in results),
    }


def welch_pooled(a: dict[str, float], b: dict[str, float]) -> dict[str, float]:
    diff = a["dps_mean"] - b["dps_mean"]
    pct = diff / b["dps_mean"] * 100.0
    se = math.sqrt((a["dps_std"] ** 2) / a["n_total"] + (b["dps_std"] ** 2) / b["n_total"])
    t_stat = diff / se if se > 0 else 0.0
    p_val = math.erfc(abs(t_stat) / math.sqrt(2.0)) if se > 0 else 1.0
    return {"diff_dps": diff, "diff_pct": pct, "ci95": 1.96 * se, "t_stat": t_stat, "p_value": p_val}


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


def make_ablation_apl(remove_rule: str) -> str:
    """Build exact leave-one-out variant of OPT_independent_v1 by removing one named rule."""
    text = APL_IND_PATH.read_text(encoding="utf-8")
    lines = text.splitlines()

    if remove_rule == "NO_pre_dance_goremaw":
        lines = [l for l in lines if not l.startswith("actions.cds+=/goremaws_bite,if=!variable.in_stealth")]
    elif remove_rule == "NO_goremaw_sb_hold":
        lines = [
            l.replace("&(buff.shadow_blades.up|cooldown.shadow_blades.remains>25)", "")
            for l in lines
        ]
    elif remove_rule == "NO_pool_rem6":
        lines = [
            l.replace("cooldown.secret_technique.remains>=6|fight_remains<=8", "cooldown.secret_technique.remains>=3")
            for l in lines
        ]
    elif remove_rule == "NO_dance2_align":
        lines = [
            l.replace(
                "actions.cds+=/shadow_dance,if=buff.shadow_blades.up&(cooldown.secret_technique.remains<=6.0|buff.shadow_blades.remains<=6.0)",
                "actions.cds+=/shadow_dance,if=buff.shadow_blades.up",
            )
            for l in lines
        ]
    elif remove_rule == "NO_sb_sec_ready":
        lines = [l.replace("&cooldown.secret_technique.ready", "") if ("shadow_blades,if=" in l or "goremaws_bite,if=!variable.in_stealth" in l) else l for l in lines]
    elif remove_rule == "NO_apex_sec_pre_gcd":
        lines = [l.replace("cooldown.secret_technique.remains<=gcd.max", "cooldown.secret_technique.ready") for l in lines]
    elif remove_rule == "NO_apex_storm":
        lines = [l for l in lines if not ("actions.apex_prep+=/shuriken_storm,if=" in l and "buff.silent_storm.up" in l)]
    elif remove_rule == "NO_apex_backstab":
        lines = [l for l in lines if not l.startswith("actions.apex_prep+=/backstab,if=")]
    elif remove_rule == "NO_apex_shiv_eb4":
        lines = [l for l in lines if not l.startswith("actions.apex_prep+=/shiv,if=")]
    elif remove_rule == "NO_7cp_sec_coup":
        lines = [l.replace("&combo_points>=7", "&combo_points>=6") for l in lines]
    elif remove_rule == "NO_vanish_ss_guard":
        lines = [
            l.replace(
                "actions.cds+=/vanish,if=!variable.in_stealth&energy>=40&combo_points<=2&(time<5|!buff.silent_storm.up|buff.shadow_blades.up|fight_remains<20)",
                "actions.cds+=/vanish,if=!variable.in_stealth&energy>=50&combo_points<=2",
            )
            for l in lines
        ]
    elif remove_rule == "NO_opener_storm":
        lines = [
            l.replace(
                "actions.build=shuriken_storm,if=buff.stealth.up&buff.silent_storm.up&buff.premeditation.up",
                "actions.build=shuriken_storm,if=0",
            )
            for l in lines
        ]
    else:
        raise ValueError(f"Unknown ablation: {remove_rule}")
    return "\n".join(lines) + "\n"


def main() -> None:
    apl_ind = APL_IND_PATH.read_text(encoding="utf-8")
    apl_prac = APL_PRAC_PATH.read_text(encoding="utf-8")

    out: dict[str, Any] = {
        "metadata": {
            "opt_independent_v1_sha256": sha256_file(APL_IND_PATH),
            "opt_independent_v1_exec_lines": count_exec_lines(apl_ind),
            "opt_practical_mplus_v1_sha256": sha256_file(APL_PRAC_PATH),
            "opt_practical_mplus_v1_exec_lines": count_exec_lines(apl_prac),
            "phase8_official_seeds": list(PHASE8_OFFICIAL_SEEDS),
            "holdout_seeds": list(HOLDOUT_SEEDS),
        },
        "suite1_phase8_sync": {},
        "suite2_unseen_durations_hp": {},
        "suite3_unseen_builds": {},
        "suite4_multitarget_mplus": {},
        "suite5_fairness_bugs0": {},
        "suite6_holdout_ablation": {},
    }

    # =========================================================================
    # SUITE 1: Official Phase 8 Benchmark Sync (3 official seeds x N=1000)
    # =========================================================================
    print("=== SUITE 1: OFFICIAL PHASE 8 SYNC (3 SEEDS x N=1000 = 3,000 ITERS) ===", flush=True)
    for sc in [
        Scenario(name="fixed_240s", fixed_time=1, max_time=240),
        Scenario(name="fixed_100m_hp", fixed_time=0, max_time=2400, target_health=100_000_000),
    ]:
        arm_runs: dict[str, list[SimResult]] = {"B0_community": [], "OPT_independent_v1": [], "OPT_practical_mplus_v1": []}
        for seed in PHASE8_OFFICIAL_SEEDS:
            for arm_name, apl_txt in [
                ("B0_community", None),
                ("OPT_independent_v1", apl_ind),
                ("OPT_practical_mplus_v1", apl_prac),
            ]:
                r = run_sim(arm_name, apl_txt, sc, seed=seed, effective_iterations=1000)
                assert_clean(r, sc.target_health)
                arm_runs[arm_name].append(r)
        pooled = {k: pool_multi_seed(v) for k, v in arm_runs.items()}
        w_ind = welch_pooled(pooled["OPT_independent_v1"], pooled["B0_community"])
        w_prac = welch_pooled(pooled["OPT_practical_mplus_v1"], pooled["B0_community"])
        # Record compound ability diff on primary seed (20261206)
        diffs_primary = [
            {"ability": k, "delta_cdps": round(d, 1), "comm_uses": round(ub, 2), "opt_uses": round(uc, 2)}
            for k, d, uc, ub in top_ability_diffs(arm_runs["OPT_independent_v1"][0], arm_runs["B0_community"][0], 15, use_compound=True)
        ]
        out["suite1_phase8_sync"][sc.name] = {
            "pooled": pooled,
            "welch_ind_vs_comm": w_ind,
            "welch_prac_vs_comm": w_prac,
            "per_seed": {k: [pack_res(r) for r in v] for k, v in arm_runs.items()},
            "primary_seed_compound_diffs": diffs_primary,
        }
        print(
            f"  [{sc.name:13s}] B0={pooled['B0_community']['dps_mean']:9.1f} | "
            f"IND={pooled['OPT_independent_v1']['dps_mean']:9.1f} ({w_ind['diff_dps']:+7.1f}, {w_ind['diff_pct']:+.2f}%, p={w_ind['p_value']:.2e}) | "
            f"PRAC={pooled['OPT_practical_mplus_v1']['dps_mean']:9.1f} ({w_prac['diff_dps']:+7.1f}, {w_prac['diff_pct']:+.2f}%, p={w_prac['p_value']:.2e})",
            flush=True,
        )
        if sc.target_health:
            print(
                f"                  TTK: B0={pooled['B0_community']['ttk_mean']:.2f}s -> "
                f"IND={pooled['OPT_independent_v1']['ttk_mean']:.2f}s ({pooled['OPT_independent_v1']['ttk_mean']-pooled['B0_community']['ttk_mean']:+.2f}s) | "
                f"PRAC={pooled['OPT_practical_mplus_v1']['ttk_mean']:.2f}s ({pooled['OPT_practical_mplus_v1']['ttk_mean']-pooled['B0_community']['ttk_mean']:+.2f}s)",
                flush=True,
            )

    # =========================================================================
    # SUITE 2: Unseen Fight Durations, Variable Length & Unseen HP Targets
    # =========================================================================
    print("\n=== SUITE 2: UNSEEN DURATIONS, VARIABLE LENGTH & UNSEEN HP (HOLDOUT SEEDS) ===", flush=True)
    suite2_scenarios = [
        (Scenario(name="holdout_150s", fixed_time=1, max_time=150), HOLDOUT_SEEDS[0], 1000),
        (Scenario(name="holdout_180s", fixed_time=1, max_time=180), HOLDOUT_SEEDS[1], 1000),
        (Scenario(name="holdout_300s", fixed_time=1, max_time=300), HOLDOUT_SEEDS[2], 1000),
        (Scenario(name="holdout_360s", fixed_time=1, max_time=360), HOLDOUT_SEEDS[0], 1000),
        (Scenario(name="holdout_varlen_240s", fixed_time=1, max_time=240, vary_combat_length=0.20), HOLDOUT_SEEDS[1], 1000),
        (Scenario(name="holdout_60m_hp", fixed_time=0, max_time=2400, target_health=60_000_000), HOLDOUT_SEEDS[0], 1000),
        (Scenario(name="holdout_150m_hp", fixed_time=0, max_time=3600, target_health=150_000_000), HOLDOUT_SEEDS[2], 1000),
    ]
    for sc, seed, iters in suite2_scenarios:
        r_comm = run_sim("B0_community", None, sc, seed=seed, effective_iterations=iters)
        r_ind = run_sim("OPT_independent_v1", apl_ind, sc, seed=seed, effective_iterations=iters)
        r_prac = run_sim("OPT_practical_mplus_v1", apl_prac, sc, seed=seed, effective_iterations=iters)
        assert_clean(r_comm, sc.target_health)
        assert_clean(r_ind, sc.target_health)
        assert_clean(r_prac, sc.target_health)
        w_ind = welch_test(r_ind, r_comm)
        w_prac = welch_test(r_prac, r_comm)
        out["suite2_unseen_durations_hp"][sc.name] = {
            "B0_community": pack_res(r_comm),
            "OPT_independent_v1": pack_res(r_ind),
            "OPT_practical_mplus_v1": pack_res(r_prac),
            "welch_ind_vs_comm": w_ind,
            "welch_prac_vs_comm": w_prac,
        }
        print(
            f"  [{sc.name:20s}] B0={r_comm.dps_mean:9.1f} | "
            f"IND={r_ind.dps_mean:9.1f} ({w_ind['diff_dps']:+7.1f}, {w_ind['diff_pct']:+.2f}%, p={w_ind['p_value']:.2e}) | "
            f"PRAC={r_prac.dps_mean:9.1f} ({w_prac['diff_dps']:+7.1f}, {w_prac['diff_pct']:+.2f}%)",
            flush=True,
        )

    # =========================================================================
    # SUITE 3: Unseen Character Builds / Talents / Races / No-Tier (240s + 100M HP)
    # =========================================================================
    print("\n=== SUITE 3: UNSEEN CHARACTER BUILDS / TALENTS / RACES / NO-TIER (HOLDOUT SEED 20270101) ===", flush=True)
    build_profiles = [
        ("build_mid2_haste_dwarf", PROFILES_DIR / "holdout_mid2_haste_dwarf.simc"),
        ("build_no_danse_finality", PROFILES_DIR / "holdout_no_danse_finality.simc"),
        ("build_orc_no_meld", PROFILES_DIR / "holdout_orc_no_meld.simc"),
        ("build_no_tier_set", PROFILES_DIR / "holdout_no_tier_set.simc"),
    ]
    for bname, ppath in build_profiles:
        out["suite3_unseen_builds"][bname] = {}
        for mode, sc in [
            ("240s", Scenario(name=f"{bname}_240s", fixed_time=1, max_time=240, profile_path=ppath)),
            ("100m_hp", Scenario(name=f"{bname}_100m", fixed_time=0, max_time=2400, target_health=100_000_000, profile_path=ppath)),
        ]:
            r_comm = run_sim("B0_community", None, sc, seed=HOLDOUT_SEEDS[0], effective_iterations=1000)
            r_ind = run_sim("OPT_independent_v1", apl_ind, sc, seed=HOLDOUT_SEEDS[0], effective_iterations=1000)
            r_prac = run_sim("OPT_practical_mplus_v1", apl_prac, sc, seed=HOLDOUT_SEEDS[0], effective_iterations=1000)
            assert_clean(r_comm, sc.target_health)
            assert_clean(r_ind, sc.target_health)
            assert_clean(r_prac, sc.target_health)
            w_ind = welch_test(r_ind, r_comm)
            w_prac = welch_test(r_prac, r_comm)
            out["suite3_unseen_builds"][bname][mode] = {
                "B0_community": pack_res(r_comm),
                "OPT_independent_v1": pack_res(r_ind),
                "OPT_practical_mplus_v1": pack_res(r_prac),
                "welch_ind_vs_comm": w_ind,
                "welch_prac_vs_comm": w_prac,
            }
            print(
                f"  [{bname:24s} {mode:7s}] B0={r_comm.dps_mean:9.1f} | "
                f"IND={r_ind.dps_mean:9.1f} ({w_ind['diff_dps']:+7.1f}, {w_ind['diff_pct']:+.2f}%, p={w_ind['p_value']:.2e}) | "
                f"PRAC={r_prac.dps_mean:9.1f} ({w_prac['diff_dps']:+7.1f}, {w_prac['diff_pct']:+.2f}%)",
                flush=True,
            )

    # =========================================================================
    # SUITE 4: Multi-Target & M+ Combat Styles (Holdout Seed 20270101)
    # =========================================================================
    print("\n=== SUITE 4: MULTI-TARGET & M+ COMBAT STYLES (HOLDOUT SEED 20270101) ===", flush=True)
    suite4_scenarios = [
        (Scenario(name="holdout_2t_240s", fixed_time=1, max_time=240, desired_targets=2), 1000),
        (Scenario(name="holdout_3t_180s", fixed_time=1, max_time=180, desired_targets=3), 1000),
        (Scenario(name="holdout_5t_120s", fixed_time=1, max_time=120, desired_targets=5), 1000),
        (Scenario(name="holdout_hectic_add_cleave", fixed_time=1, max_time=240, fight_style="HecticAddCleave"), 1000),
        (Scenario(name="holdout_dungeonslice", fixed_time=0, max_time=360, vary_combat_length=0.0, fight_style="DungeonSlice"), 500),
    ]
    for sc, iters in suite4_scenarios:
        r_comm = run_sim("B0_community", None, sc, seed=HOLDOUT_SEEDS[0], effective_iterations=iters)
        r_ind = run_sim("OPT_independent_v1", apl_ind, sc, seed=HOLDOUT_SEEDS[0], effective_iterations=iters)
        r_prac = run_sim("OPT_practical_mplus_v1", apl_prac, sc, seed=HOLDOUT_SEEDS[0], effective_iterations=iters)
        assert_clean(r_comm)
        assert_clean(r_ind)
        assert_clean(r_prac)
        w_ind = welch_test(r_ind, r_comm)
        w_prac = welch_test(r_prac, r_comm)
        out["suite4_multitarget_mplus"][sc.name] = {
            "B0_community": pack_res(r_comm),
            "OPT_independent_v1": pack_res(r_ind),
            "OPT_practical_mplus_v1": pack_res(r_prac),
            "welch_ind_vs_comm": w_ind,
            "welch_prac_vs_comm": w_prac,
        }
        print(
            f"  [{sc.name:26s}] B0={r_comm.dps_mean:9.1f} | "
            f"IND={r_ind.dps_mean:9.1f} ({w_ind['diff_dps']:+7.1f}, {w_ind['diff_pct']:+.2f}%, p={w_ind['p_value']:.2e}) | "
            f"PRAC={r_prac.dps_mean:9.1f} ({w_prac['diff_dps']:+7.1f}, {w_prac['diff_pct']:+.2f}%)",
            flush=True,
        )

    # =========================================================================
    # SUITE 5: Fairness & Non-Bug-Exploit Verification (bugs=0)
    # =========================================================================
    print("\n=== SUITE 5: FAIRNESS & NON-BUG-EXPLOIT CHECK (bugs=0, HOLDOUT SEED 20270101, N=1000) ===", flush=True)
    for sc in [
        Scenario(name="fairness_bugs0_240s", fixed_time=1, max_time=240, bugs=0),
        Scenario(name="fairness_bugs0_100m_hp", fixed_time=0, max_time=2400, target_health=100_000_000, bugs=0),
    ]:
        r_comm = run_sim("B0_community", None, sc, seed=HOLDOUT_SEEDS[0], effective_iterations=1000)
        r_ind = run_sim("OPT_independent_v1", apl_ind, sc, seed=HOLDOUT_SEEDS[0], effective_iterations=1000)
        r_prac = run_sim("OPT_practical_mplus_v1", apl_prac, sc, seed=HOLDOUT_SEEDS[0], effective_iterations=1000)
        assert_clean(r_comm, sc.target_health)
        assert_clean(r_ind, sc.target_health)
        assert_clean(r_prac, sc.target_health)
        w_ind = welch_test(r_ind, r_comm)
        w_prac = welch_test(r_prac, r_comm)
        out["suite5_fairness_bugs0"][sc.name] = {
            "B0_community": pack_res(r_comm),
            "OPT_independent_v1": pack_res(r_ind),
            "OPT_practical_mplus_v1": pack_res(r_prac),
            "welch_ind_vs_comm": w_ind,
            "welch_prac_vs_comm": w_prac,
        }
        print(
            f"  [{sc.name:24s}] B0={r_comm.dps_mean:9.1f} | "
            f"IND={r_ind.dps_mean:9.1f} ({w_ind['diff_dps']:+7.1f}, {w_ind['diff_pct']:+.2f}%, p={w_ind['p_value']:.2e}) | "
            f"PRAC={r_prac.dps_mean:9.1f} ({w_prac['diff_dps']:+7.1f}, {w_prac['diff_pct']:+.2f}%)",
            flush=True,
        )

    # =========================================================================
    # SUITE 6: Formal Holdout Leave-One-Out Ablation (12 rules, seed 20270101, N=1000)
    # =========================================================================
    print("\n=== SUITE 6: FORMAL HOLDOUT LEAVE-ONE-OUT ABLATION (SEED 20270101, N=1000) ===", flush=True)
    sc240_h = Scenario(name="ablation_240s", fixed_time=1, max_time=240)
    sc100_h = Scenario(name="ablation_100m_hp", fixed_time=0, max_time=2400, target_health=100_000_000)
    ref_240 = run_sim("OPT_independent_v1", apl_ind, sc240_h, seed=HOLDOUT_SEEDS[0], effective_iterations=1000)
    ref_100 = run_sim("OPT_independent_v1", apl_ind, sc100_h, seed=HOLDOUT_SEEDS[0], effective_iterations=1000)
    comm_240_h = run_sim("B0_community", None, sc240_h, seed=HOLDOUT_SEEDS[0], effective_iterations=1000)
    comm_100_h = run_sim("B0_community", None, sc100_h, seed=HOLDOUT_SEEDS[0], effective_iterations=1000)
    out["suite6_holdout_ablation"]["reference"] = {
        "B0_240s": pack_res(comm_240_h),
        "OPT_240s": pack_res(ref_240),
        "B0_100m": pack_res(comm_100_h),
        "OPT_100m": pack_res(ref_100),
    }
    ablation_rules = [
        "NO_pre_dance_goremaw",
        "NO_goremaw_sb_hold",
        "NO_pool_rem6",
        "NO_sb_sec_ready",
        "NO_apex_sec_pre_gcd",
        "NO_apex_storm",
        "NO_apex_backstab",
        "NO_apex_shiv_eb4",
        "NO_dance2_align",
        "NO_7cp_sec_coup",
        "NO_opener_storm",
        "NO_vanish_ss_guard",
    ]
    abl_rows = {}
    for rule in ablation_rules:
        apl_ab = make_ablation_apl(rule)
        a240 = run_sim(rule, apl_ab, sc240_h, seed=HOLDOUT_SEEDS[0], effective_iterations=1000)
        a100 = run_sim(rule, apl_ab, sc100_h, seed=HOLDOUT_SEEDS[0], effective_iterations=1000)
        assert_clean(a240)
        assert_clean(a100, 100_000_000)
        w240 = welch_test(a240, ref_240)
        w100 = welch_test(a100, ref_100)
        abl_rows[rule] = {
            "240s": pack_res(a240),
            "100m": pack_res(a100),
            "delta_240s_vs_opt": w240,
            "delta_100m_vs_opt": w100,
            "delta_ttk_vs_opt": round(a100.ttk_mean - ref_100.ttk_mean, 3),
        }
        print(
            f"  {rule:24s} | Δ240s={w240['diff_dps']:+8.1f} (p={w240['p_value']:.2e}) | "
            f"Δ100M={w100['diff_dps']:+8.1f} (ΔTTK={a100.ttk_mean-ref_100.ttk_mean:+5.2f}s, p={w100['p_value']:.2e})",
            flush=True,
        )
    out["suite6_holdout_ablation"]["ablations"] = abl_rows

    out_path = OPT_DIR / "verification-results.json"
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"\nSaved complete verification suite results to {out_path}", flush=True)


if __name__ == "__main__":
    main()
