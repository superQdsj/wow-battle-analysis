#!/usr/bin/env python3
"""Phase 8 formal DPS benchmark and ablation experiment runner.

Pure Python 3.10+ standard library. Runs all formal benchmarks (5 standard
strategies × 2 scenarios × 3 independent seeds × 1,000 effective iterations),
exploration sweeps (independent exploration seed), formal ablations A-G
(primary + confirmation seeds × 1,000 effective iterations), and 1-iteration
deterministic timeline audits, writing raw artifacts under ``results/rotation-dps/``
and machine-readable summaries to ``research/rotation-dps/scorecard.json`` and
``research/rotation-dps/experiment-matrix.json``.
"""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict
import json
import math
from pathlib import Path
import statistics
import sys
import time
from typing import Any

_BOOTSTRAP_ROOT = Path(__file__).resolve().parents[2]
if str(_BOOTSTRAP_ROOT) not in sys.path:
    sys.path.insert(0, str(_BOOTSTRAP_ROOT))

from battle_analysis import paths  # noqa: E402

_THIS_DIR = Path(__file__).resolve().parent
if str(_THIS_DIR) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR))

import configs as cfg_mod  # noqa: E402


PHASE8_DIR = paths.REPO_ROOT / "research" / "rotation-dps"
RESULTS_DIR = paths.REPO_ROOT / "results" / "rotation-dps"
HOLDOUT_MANIFEST_PATH = paths.REPO_ROOT / "research" / "rotation-replay" / "holdout-manifest.json"
FROZEN_HOLDOUT_SHA256 = "3408ce022c12e7356229d587f0192a7913556be4e6fb8a9a72bd97da70f27fc2"

TRACKED_ACTIONS = (
    "secret_technique",
    "coup_de_grace",
    "eviscerate",
    "shadowstrike",
    "backstab",
    "shuriken_storm",
    "shuriken_toss",
    "shiv",
    "goremaws_bite",
    "shadow_blades",
    "shadow_dance",
    "use_item",
    "use_items",
    "potion",
    "vanish",
    "shadowmeld",
)

DANCE_FINISHER_RULES = frozenset({
    "GCD-010-EARLY-DANCE-SECRET",
    "GCD-015-ANY-DANCE-SECRET-READY",
    "GCD-020-DANCE-COUP-WITH-ART",
    "GCD-040-DANCE-SINGLE-EVIS-WITH-ART",
    "GCD-042-DANCE-SINGLE-EVIS-MID-LATE",
    "GCD-045-DANCE-LATE-MULTI-FINISHER",
})

TRACKED_BUFFS = (
    "shadow_blades",
    "shadow_dance",
    "ancient_arts",
    "shadow_techniques",
    "escalating_blade",
    "silent_storm",
)

TIMELINE_AUDIT_EXPS = (
    "B0_community_baseline",
    "B2_research_minimal",
    "B3_empirical_community",
    "B4_research_community",
    "B_min_secret_below_coup",
    "C1_min_gcd060_off_deadlock",
    "C2_min_gcd060_sht5",
    "C8_min_gcd060_off_hold_for_art",
    "D1_no_cd035",
    "D4_res_blades_no_cd035_dyn",
    "D11_d6_plus_hold_for_art",
    "D7_bridge_wait_full_cp_orig",
    "E3_commfull_resmin",
    "E4_commfull_rescomm",
    "E5_commfull_commgcd",
    "E9_derived_commgcd",
)


# ---------------------------------------------------------------------------
# Exact Statistical Helpers (pure Python stdlib)
# ---------------------------------------------------------------------------

def percentile_linear(sorted_vals: list[float], q: float) -> float:
    """Linear-interpolated percentile (q in [0, 100]) on sorted values."""
    n = len(sorted_vals)
    if n == 0:
        return 0.0
    if n == 1:
        return float(sorted_vals[0])
    pos = (n - 1) * (q / 100.0)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return float(sorted_vals[lo])
    frac = pos - lo
    return float(sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac)


def summarize_samples(values: list[float]) -> dict[str, float]:
    """Compute mean, sample std, SE, 95% CI, and exact percentiles."""
    n = len(values)
    if n == 0:
        raise ValueError("Cannot summarize empty sample list")
    svals = sorted(values)
    mean = sum(svals) / n
    std = statistics.stdev(svals) if n > 1 else 0.0
    se = std / math.sqrt(n)
    ci95_half = 1.96 * se
    return {
        "n": n,
        "mean": round(mean, 2),
        "std": round(std, 2),
        "se": round(se, 2),
        "ci95_half": round(ci95_half, 2),
        "ci95_low": round(mean - ci95_half, 2),
        "ci95_high": round(mean + ci95_half, 2),
        "min": round(svals[0], 2),
        "p05": round(percentile_linear(svals, 5.0), 2),
        "p25": round(percentile_linear(svals, 25.0), 2),
        "p50": round(percentile_linear(svals, 50.0), 2),
        "p75": round(percentile_linear(svals, 75.0), 2),
        "p95": round(percentile_linear(svals, 95.0), 2),
        "max": round(svals[-1], 2),
    }


def welch_compare(mean_a: float, se_a: float, mean_b: float, se_b: float) -> dict[str, Any]:
    """Two-sample Welch comparison of A minus B (appropriate for divergent SimC RNG streams)."""
    diff = mean_a - mean_b
    diff_se = math.sqrt(se_a * se_a + se_b * se_b)
    ci95_half = 1.96 * diff_se
    t_stat = diff / diff_se if diff_se > 0 else 0.0
    # Two-sided normal p-value (accurate to <1e-4 for df >= 1000)
    p_val = math.erfc(abs(t_stat) / math.sqrt(2.0))
    rel_pct = (100.0 * mean_a / mean_b) if mean_b > 0 else 0.0
    diff_pct = (100.0 * diff / mean_b) if mean_b > 0 else 0.0
    return {
        "delta_dps": round(diff, 2),
        "delta_pct": round(diff_pct, 3),
        "rel_pct": round(rel_pct, 3),
        "diff_se": round(diff_se, 2),
        "diff_ci95_half": round(ci95_half, 2),
        "t_stat": round(t_stat, 2),
        "p_value": float(f"{p_val:.3e}"),
        "significant_p05": bool(p_val < 0.05),
        "significant_p01": bool(p_val < 0.01),
        "significant_p001": bool(p_val < 0.001),
    }


# ---------------------------------------------------------------------------
# SimC Execution & Telemetry Extraction
# ---------------------------------------------------------------------------

def extract_run_metrics(
    vp: Any,
    sim_json: dict[str, Any],
    html_text: str,
    strategy_lines: list[dict[str, Any]],
    *,
    is_community_baseline: bool,
    scenario: dict[str, Any],
    expected_effective_iters: int,
) -> dict[str, Any]:
    """Extract DPS, TTK, resource, buff, action, and attribution telemetry from one SimC run."""
    pl = sim_json["sim"]["players"][0]
    cd = pl["collected_data"]
    dps_cd = cd["dps"]
    dmg_cd = cd["dmg"]
    len_cd = cd["fight_length"]
    eff_iters = int(dps_cd["count"])
    if eff_iters != expected_effective_iters:
        raise RuntimeError(f"Expected {expected_effective_iters} effective iterations, got {eff_iters}")

    # Full per-iteration DPS distribution from report_iteration_data=0.5
    iter_data = sim_json["sim"].get("iteration_data", {})
    iter_dps = [float(x["metric"]) for x in iter_data.get("low", [])] + [
        float(x["metric"]) for x in iter_data.get("high", [])
    ]
    if len(iter_dps) == eff_iters:
        dps_stats = summarize_samples(iter_dps)
        # Sanity check against SimC's own mean
        if abs(dps_stats["mean"] - float(dps_cd["mean"])) > 1.0:
            raise RuntimeError(
                f"iteration_data mean {dps_stats['mean']} differs from SimC dps mean {dps_cd['mean']}"
            )
    else:
        se = float(dps_cd.get("mean_std_dev", 0.0))
        dps_stats = {
            "n": eff_iters,
            "mean": round(float(dps_cd["mean"]), 2),
            "std": round(float(dps_cd["std_dev"]), 2),
            "se": round(se, 2),
            "ci95_half": round(1.96 * se, 2),
            "ci95_low": round(float(dps_cd["mean"]) - 1.96 * se, 2),
            "ci95_high": round(float(dps_cd["mean"]) + 1.96 * se, 2),
            "min": round(float(dps_cd["min"]), 2),
            "p05": None,
            "p25": None,
            "p50": round(float(dps_cd.get("median", dps_cd["mean"])), 2),
            "p75": None,
            "p95": None,
            "max": round(float(dps_cd["max"]), 2),
        }

    # TTK & fixed-HP kill integrity (use sim.statistics.simulation_length which carries std_dev & mean_std_dev)
    sim_len_stat = sim_json["sim"].get("statistics", {}).get("simulation_length", len_cd)
    ttk_std = float(sim_len_stat.get("std_dev", 0.0))
    ttk_se = float(sim_len_stat.get("mean_std_dev", ttk_std / math.sqrt(eff_iters) if eff_iters > 0 else 0.0))
    ttk_stats: dict[str, Any] = {
        "mean_sec": round(float(len_cd["mean"]), 3),
        "std_sec": round(ttk_std, 3),
        "se_sec": round(ttk_se, 3),
        "ci95_half_sec": round(1.96 * ttk_se, 3),
        "min_sec": round(float(len_cd["min"]), 3),
        "max_sec": round(float(len_cd["max"]), 3),
    }
    if scenario["target_health"] is not None:
        th = float(scenario["target_health"])
        # Derive exact per-iteration TTK distribution from iter_dps (within <0.1% overkill tolerance)
        if len(iter_dps) == eff_iters:
            est_ttks = sorted(th / d for d in iter_dps if d > 0)
            ttk_stats["p05_sec"] = round(percentile_linear(est_ttks, 5.0), 3)
            ttk_stats["p25_sec"] = round(percentile_linear(est_ttks, 25.0), 3)
            ttk_stats["p50_sec"] = round(percentile_linear(est_ttks, 50.0), 3)
            ttk_stats["p75_sec"] = round(percentile_linear(est_ttks, 75.0), 3)
            ttk_stats["p95_sec"] = round(percentile_linear(est_ttks, 95.0), 3)
        dmg_min = float(dmg_cd["min"])
        dmg_mean = float(dmg_cd["mean"])
        dmg_max = float(dmg_cd["max"])
        hard_cap = float(scenario["max_time"]) * 2.0
        killed_all = dmg_min >= th and float(len_cd["max"]) < hard_cap - 1.0
        ttk_stats["dmg_min"] = round(dmg_min, 1)
        ttk_stats["dmg_mean"] = round(dmg_mean, 1)
        ttk_stats["dmg_max"] = round(dmg_max, 1)
        ttk_stats["all_iterations_killed_target"] = bool(killed_all)
        ttk_stats["truncated_by_max_time"] = not bool(killed_all)
        if not killed_all:
            raise RuntimeError(
                f"100M HP truncation detected! dmg_min={dmg_min}, max_len={len_cd['max']}, hard_cap={hard_cap}"
            )

    # Waiting time & foreground GCD counts & resource overflows
    wait_cd = cd.get("waiting_time", {})
    fg_cd = cd.get("executed_foreground_actions", {})
    ov_cd = cd.get("resource_overflowed", {})
    gains_by_name = {g["name"]: g for g in pl.get("gains", [])}

    def _gain_val(gname: str, res: str, field_name: str) -> float:
        g = gains_by_name.get(gname, {})
        sub = g.get(res)
        if not isinstance(sub, dict):
            return 0.0
        return round(float(sub.get(field_name, 0.0)), 2)

    resources = {
        "waiting_time_mean_sec": round(float(wait_cd.get("mean", 0.0)), 3),
        "waiting_time_max_sec": round(float(wait_cd.get("max", 0.0)), 3),
        "executed_foreground_actions_mean": round(float(fg_cd.get("mean", 0.0)), 2),
        "energy_overflow_mean": round(float(ov_cd.get("energy", {}).get("mean", 0.0)), 2),
        "cp_overflow_mean": round(float(ov_cd.get("combo_points", {}).get("mean", 0.0)), 2),
        "ancient_arts_refill_cp_mean": _gain_val("Shadow Techniques (Ancient Arts)", "combo_points", "actual"),
        "ancient_arts_refill_count_mean": _gain_val("Shadow Techniques (Ancient Arts)", "combo_points", "count"),
        "shadow_techniques_cp_actual": _gain_val("Shadow Techniques", "combo_points", "actual"),
        "shadow_techniques_energy_actual": _gain_val("Shadow Techniques", "energy", "actual"),
        "shadowstrike_cp_actual": _gain_val("shadowstrike", "combo_points", "actual"),
        "shadowstrike_cp_overflow": _gain_val("shadowstrike", "combo_points", "overflow"),
        "backstab_cp_actual": _gain_val("backstab", "combo_points", "actual"),
        "backstab_cp_overflow": _gain_val("backstab", "combo_points", "overflow"),
        "shuriken_storm_cp_actual": _gain_val("shuriken_storm", "combo_points", "actual"),
        "shuriken_storm_cp_overflow": _gain_val("shuriken_storm", "combo_points", "overflow"),
        "premeditation_cp_actual": _gain_val("Premeditation", "combo_points", "actual"),
        "premeditation_cp_overflow": _gain_val("Premeditation", "combo_points", "overflow"),
    }

    # Buffs
    buffs_by_name = {b["name"]: b for b in pl.get("buffs", [])}
    buffs_out: dict[str, dict[str, float]] = {}
    for bname in TRACKED_BUFFS:
        b = buffs_by_name.get(bname)
        if b:
            buffs_out[bname] = {
                "start_count": round(float(b.get("start_count", 0.0)), 2),
                "refresh_count": round(float(b.get("refresh_count", 0.0)), 2),
                "uptime_pct": round(float(b.get("uptime", 0.0)), 2),
            }
        else:
            buffs_out[bname] = {"start_count": 0.0, "refresh_count": 0.0, "uptime_pct": 0.0}

    # HTML APL table attribution (immune to 86-line marker cap)
    apl_rows = vp.parse_html_apl_tables(html_text)
    attr = vp.attribute_apl_tables(apl_rows, strategy_lines, is_community_baseline=is_community_baseline)

    action_counts: Counter[str] = Counter()
    dance_finishers_research = 0.0
    for r in attr["executed_lines"]:
        act = r["action"]
        cnt = float(r["mean_executions"])
        action_counts[act] += cnt
        if r.get("rule_id") in DANCE_FINISHER_RULES:
            dance_finishers_research += cnt

    # Aggregate damage share from JSON stats by base spell name (strip __<marker>)
    dmg_share_by_spell: Counter[str] = Counter()
    for st in pl.get("stats", []):
        raw_name = st.get("name", "")
        base_name = raw_name.split("__", 1)[0]
        dmg_share_by_spell[base_name] += float(st.get("portion_amount", 0.0)) * 100.0

    # Also sum clone/bonus spell damage shares for key finishers
    actions_summary = {
        a: round(float(action_counts.get(a, 0.0)), 2) for a in TRACKED_ACTIONS if action_counts.get(a, 0.0) > 0
    }
    if "use_items" in actions_summary and "use_item" not in actions_summary:
        actions_summary["trinket_uses"] = actions_summary["use_items"]
    else:
        actions_summary["trinket_uses"] = round(
            float(action_counts.get("use_item", 0.0) + action_counts.get("use_items", 0.0)), 2
        )

    damage_share_pct = {
        k: round(v, 2)
        for k, v in sorted(dmg_share_by_spell.items(), key=lambda kv: -kv[1])[:12]
        if v >= 0.5
    }

    return {
        "dps": dps_stats,
        "ttk": ttk_stats,
        "resources": resources,
        "buffs": buffs_out,
        "actions_mean_count": actions_summary,
        "dance_finishers_research_mean": round(dance_finishers_research, 2),
        "damage_share_top_pct": damage_share_pct,
        "attribution": {
            "folded_marker_rows_total": attr["folded_marker_rows_total"],
            "folded_marker_rows_executed": attr["folded_marker_rows_executed"],
            "core_gcd_total_mean": attr["total_mean_core_gcd_casts"],
            "cooldown_total_mean": attr["total_mean_cooldown_casts"],
            "core_gcd_by_provenance": attr["core_gcd_by_provenance"],
            "cooldown_by_provenance": attr["cooldown_by_provenance"],
            "realtime_semantic_refinement_tagged_gcd_casts": attr["realtime_semantic_refinement_tagged_gcd_casts"],
            "candidate_set_resolved_gcd_casts": attr["candidate_set_resolved_gcd_casts"],
            "by_rule_id_mean_executions": attr["by_rule_id"],
        },
    }


def run_single_job(
    simc_bin: Path,
    gen: Any,
    vp: Any,
    policy: dict[str, Any],
    policy_digest: str,
    spec: cfg_mod.ExperimentSpec,
    *,
    scenario: dict[str, Any],
    iterations: int,
    seed: int,
    tag: str,
) -> dict[str, Any]:
    """Generate profile, invoke SimC, and extract all structured telemetry."""
    prof_text, strat_lines, exec_lines, active_rules = cfg_mod.render_experiment_profile(
        gen,
        policy,
        policy_digest,
        spec,
        scenario=scenario,
        iterations=iterations,
        seed=seed,
    )
    run_stem = f"{spec.exp_id}_{scenario['scenario_id']}_s{seed}_{tag}"
    out_dir = RESULTS_DIR / spec.group
    out_dir.mkdir(parents=True, exist_ok=True)
    p_simc = out_dir / f"{run_stem}.simc"
    p_json = out_dir / f"{run_stem}.json"
    p_html = out_dir / f"{run_stem}.html"
    p_simc.write_text(prof_text, encoding="utf-8")

    out, err = vp.run_simc(
        simc_bin,
        [str(p_simc), f"json2={p_json}", f"html={p_html}", "output=/dev/null"],
    )
    non_item_warnings = [
        w for w in vp.extract_warnings(out, err) if not w.startswith("Implementation Not Yet Verified:")
    ]
    if non_item_warnings:
        raise RuntimeError(f"Non-item SimC warnings in {run_stem}: {non_item_warnings}")

    sim_json = json.loads(p_json.read_text(encoding="utf-8"))
    html_text = p_html.read_text(encoding="utf-8", errors="ignore")
    is_comm = spec.builder_kind == "phase7_preset" and spec.params.get("preset") == "community_baseline"
    metrics = extract_run_metrics(
        vp,
        sim_json,
        html_text,
        strat_lines,
        is_community_baseline=is_comm,
        scenario=scenario,
        expected_effective_iters=iterations - 1,
    )
    return {
        "exp_id": spec.exp_id,
        "group": spec.group,
        "scenario_id": scenario["scenario_id"],
        "seed": seed,
        "tag": tag,
        "iterations_arg": iterations,
        "effective_iterations": iterations - 1,
        "executable_apl_lines": exec_lines,
        "non_item_warnings": non_item_warnings,
        "metrics": metrics,
    }


def run_timeline_audit(
    simc_bin: Path,
    gen: Any,
    vp: Any,
    policy: dict[str, Any],
    policy_digest: str,
    spec: cfg_mod.ExperimentSpec,
    *,
    seed: int = cfg_mod.PRIMARY_SEED,
) -> dict[str, Any]:
    """Run a 1-iteration 240s deterministic trace to extract exact cooldown cast timestamps and burst sequences."""
    prof_text, _, _, _ = cfg_mod.render_experiment_profile(
        gen,
        policy,
        policy_digest,
        spec,
        scenario=cfg_mod.SCENARIO_240S,
        iterations=1,
        seed=seed,
    )
    out_dir = RESULTS_DIR / "timelines"
    out_dir.mkdir(parents=True, exist_ok=True)
    p_simc = out_dir / f"{spec.exp_id}_1iter.simc"
    p_html = out_dir / f"{spec.exp_id}_1iter.html"
    p_log = out_dir / f"{spec.exp_id}_1iter.log"
    p_simc.write_text(prof_text, encoding="utf-8")

    vp.run_simc(
        simc_bin,
        [str(p_simc), "log=1", "separate_stats_by_actions=0", f"html={p_html}", f"output={p_log}"],
    )
    seq = vp.parse_html_sample_sequence(p_html.read_text(encoding="utf-8", errors="ignore"))
    ts_by_action: dict[str, list[float]] = {
        "shadow_blades": [],
        "shadow_dance": [],
        "secret_technique": [],
        "coup_de_grace": [],
        "potion": [],
        "vanish": [],
        "shadowmeld": [],
        "goremaws_bite": [],
        "trinket1": [],
    }
    first_30s: list[dict[str, Any]] = []
    for row in seq:
        t_raw = row["time"].strip()
        if not t_raw or t_raw.startswith("-"):
            continue
        try:
            if ":" in t_raw:
                mm_s, ss_s = t_raw.split(":", 1)
                t_sec = round(int(mm_s) * 60.0 + float(ss_s), 3)
            else:
                t_sec = round(float(t_raw), 3)
        except ValueError:
            continue
        act = row["action"]
        if act in ts_by_action:
            ts_by_action[act].append(t_sec)
        elif act in ("use_item", "use_items", "voracious_heart_of_ulatek"):
            ts_by_action["trinket1"].append(t_sec)
        if t_sec <= 30.0 and act not in ("apply_poison", "snapshot_stats", "stealth", "auto_attack"):
            first_30s.append({"t": t_sec, "action": act, "list": row["action_list"]})

    # Compute secret_technique inter-cast gaps and blades-to-dance sync
    sec_ts = ts_by_action["secret_technique"]
    sec_gaps = [round(sec_ts[i] - sec_ts[i - 1], 2) for i in range(1, len(sec_ts))]
    return {
        "exp_id": spec.exp_id,
        "seed": seed,
        "cast_timestamps": {k: v for k, v in ts_by_action.items() if v},
        "secret_inter_cast_gaps_sec": sec_gaps,
        "first_30s_sequence": first_30s,
    }


def pool_multi_seed_runs(runs: list[dict[str, Any]], *, is_100m: bool) -> dict[str, Any]:
    """Pool multiple independent seeds (each N=1000) into an overall multi-seed summary."""
    k = len(runs)
    means = [r["metrics"]["dps"]["mean"] for r in runs]
    # Exact pooled mean across equal-sized independent seed blocks
    pooled_mean = sum(means) / k
    # Pooled SE from within-seed variances (total N = k * 1000)
    within_var_sum = sum(r["metrics"]["dps"]["std"] ** 2 for r in runs)
    n_each = runs[0]["effective_iterations"]
    pooled_std = math.sqrt(within_var_sum / k)
    pooled_se = pooled_std / math.sqrt(k * n_each)
    seed_spread = max(means) - min(means)

    out: dict[str, Any] = {
        "num_seeds": k,
        "total_effective_iterations": k * n_each,
        "seeds": [r["seed"] for r in runs],
        "per_seed_dps_mean": {str(r["seed"]): r["metrics"]["dps"]["mean"] for r in runs},
        "pooled_dps_mean": round(pooled_mean, 2),
        "pooled_dps_std": round(pooled_std, 2),
        "pooled_dps_se": round(pooled_se, 2),
        "pooled_dps_ci95_half": round(1.96 * pooled_se, 2),
        "seed_to_seed_range_dps": round(seed_spread, 2),
        "seed_to_seed_range_pct": round(100.0 * seed_spread / pooled_mean, 3) if pooled_mean > 0 else 0.0,
    }
    if is_100m:
        ttk_means = [r["metrics"]["ttk"]["mean_sec"] for r in runs]
        ttk_pooled = sum(ttk_means) / k
        ttk_var_sum = sum(r["metrics"]["ttk"]["std_sec"] ** 2 for r in runs)
        ttk_se = math.sqrt(ttk_var_sum / k) / math.sqrt(k * n_each)
        out["per_seed_ttk_mean_sec"] = {str(r["seed"]): r["metrics"]["ttk"]["mean_sec"] for r in runs}
        out["pooled_ttk_mean_sec"] = round(ttk_pooled, 3)
        out["pooled_ttk_ci95_half_sec"] = round(1.96 * ttk_se, 3)
        out["all_seeds_zero_truncation"] = all(r["metrics"]["ttk"]["all_iterations_killed_target"] for r in runs)
    return out


# ---------------------------------------------------------------------------
# Main Orchestrator
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run Phase 8 formal DPS benchmarks and ablations A-G.")
    parser.add_argument("--simc", default=None, help="Path to simc binary")
    parser.add_argument("--workers", type=int, default=8, help="Parallel SimC workers (each threads=1)")
    parser.add_argument("--skip-timelines", action="store_true", help="Skip 1-iter timeline audits")
    args = parser.parse_args(argv)

    t0 = time.perf_counter()
    gen, vp = cfg_mod.load_phase7_modules()

    # 1. Verify frozen inputs & SimC version
    policy, policy_digest = gen.load_and_verify_frozen_policy()
    holdout_digest = gen.sha256_file(HOLDOUT_MANIFEST_PATH)
    if holdout_digest != FROZEN_HOLDOUT_SHA256:
        raise RuntimeError(f"holdout-manifest.json SHA-256 mismatch: {holdout_digest}")
    build_guard = gen.verify_mech010_build_guard(policy)

    simc_bin = vp.find_simc(args.simc)
    simc_meta = {
        "binary": str(simc_bin),
        "locked_version": gen.SIMC_LOCKED_VERSION,
        "locked_commit": gen.SIMC_LOCKED_COMMIT,
    }
    print(f"[Phase 8] Verified frozen policy v{policy['policy_version']} ({policy_digest[:12]}), "
          f"SimC binary={simc_bin}", flush=True)

    bench_specs = cfg_mod.build_benchmark_specs()
    expl_specs = cfg_mod.build_exploration_specs()
    abl_specs = cfg_mod.build_ablation_specs()
    all_specs = bench_specs + abl_specs
    spec_by_id = {s.exp_id: s for s in all_specs}

    # Save experiment-matrix.json first
    matrix_doc = {
        "schema_version": "1.0.0",
        "phase": "Phase 8 (Issue #36)",
        "frozen_policy_version": policy["policy_version"],
        "frozen_policy_sha256": policy_digest,
        "frozen_holdout_manifest_sha256": holdout_digest,
        "build_guard": build_guard,
        "simc": simc_meta,
        "protocol": {
            "primary_seed": cfg_mod.PRIMARY_SEED,
            "benchmark_seeds": list(cfg_mod.BENCHMARK_SEEDS),
            "exploration_seed": cfg_mod.EXPLORATION_SEED,
            "confirmation_seeds": list(cfg_mod.CONFIRMATION_SEEDS),
            "formal_iterations_arg": cfg_mod.FORMAL_ITERATIONS,
            "formal_effective_iterations": cfg_mod.FORMAL_ITERATIONS - 1,
            "exploration_effective_iterations": cfg_mod.EXPLORATION_ITERATIONS - 1,
            "scenarios": [cfg_mod.SCENARIO_240S, cfg_mod.SCENARIO_100M_HP],
            "simc_flags": {
                "fight_style": "Patchwerk",
                "desired_targets": 1,
                "vary_combat_length": 0,
                "optimal_raid": 1,
                "deterministic": 1,
                "threads": 1,
                "report_iteration_data": 0.5,
                "report_details": 1,
                "separate_stats_by_actions": 1,
            },
        },
        "benchmarks": [asdict(s) for s in bench_specs],
        "exploration_sweeps": [asdict(s) for s in expl_specs],
        "ablations": [asdict(s) for s in abl_specs],
    }
    paths.write_json(PHASE8_DIR / "experiment-matrix.json", matrix_doc)

    # 2. Schedule all jobs
    jobs: list[tuple[cfg_mod.ExperimentSpec, dict[str, Any], int, int, str]] = []

    # 2a. Formal Benchmarks: 5 strategies × 2 scenarios × 3 independent seeds × 1,000 effective iterations
    for spec in bench_specs:
        for sc in (cfg_mod.SCENARIO_240S, cfg_mod.SCENARIO_100M_HP):
            for seed in cfg_mod.BENCHMARK_SEEDS:
                jobs.append((spec, sc, cfg_mod.FORMAL_ITERATIONS, seed, "bench"))

    # 2b. Exploration Sweeps: dedicated EXPLORATION_SEED=20261299 × 500 effective iterations (240s)
    for spec in expl_specs:
        jobs.append((spec, cfg_mod.SCENARIO_240S, cfg_mod.EXPLORATION_ITERATIONS, cfg_mod.EXPLORATION_SEED, "explore"))

    # 2c. Formal Confirmation Ablations A-G:
    #     - Primary seed 20261206 × 1,000 effective iterations on 240s (all) AND 100M HP (where run_100m=True)
    #     - Independent confirmation seed 20261213 × 1,000 effective iterations on 240s (all) for robustness!
    for spec in abl_specs:
        for seed in cfg_mod.CONFIRMATION_SEEDS:
            jobs.append((spec, cfg_mod.SCENARIO_240S, cfg_mod.FORMAL_ITERATIONS, seed, "confirm"))
        if spec.run_100m:
            jobs.append((spec, cfg_mod.SCENARIO_100M_HP, cfg_mod.FORMAL_ITERATIONS, cfg_mod.PRIMARY_SEED, "confirm"))

    print(f"[Phase 8] Launching {len(jobs)} SimC runs with {args.workers} parallel workers...", flush=True)
    raw_results: list[dict[str, Any]] = []
    done_cnt = 0
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futs = {
            pool.submit(
                run_single_job,
                simc_bin,
                gen,
                vp,
                policy,
                policy_digest,
                spec,
                scenario=sc,
                iterations=iters,
                seed=seed,
                tag=tag,
            ): (spec.exp_id, sc["scenario_id"], seed, tag)
            for spec, sc, iters, seed, tag in jobs
        }
        for fut in as_completed(futs):
            res = fut.result()
            raw_results.append(res)
            done_cnt += 1
            if done_cnt % 25 == 0 or done_cnt == len(jobs):
                elapsed = time.perf_counter() - t0
                print(f"  progress: {done_cnt}/{len(jobs)} runs complete ({elapsed:.1f}s)", flush=True)

    # Sort deterministically
    raw_results.sort(key=lambda r: (r["group"], r["exp_id"], r["scenario_id"], r["seed"], r["tag"]))

    # Index results: (exp_id, scenario_id, seed) -> result
    by_key: dict[tuple[str, str, int], dict[str, Any]] = {
        (r["exp_id"], r["scenario_id"], r["seed"]): r for r in raw_results
    }

    # 3. 1-iteration deterministic timeline audits
    timelines: dict[str, Any] = {}
    if not args.skip_timelines:
        print(f"[Phase 8] Running {len(TIMELINE_AUDIT_EXPS)} 1-iter deterministic timeline audits...", flush=True)
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            tfuts = {
                pool.submit(
                    run_timeline_audit,
                    simc_bin,
                    gen,
                    vp,
                    policy,
                    policy_digest,
                    spec_by_id[eid],
                ): eid
                for eid in TIMELINE_AUDIT_EXPS
                if eid in spec_by_id
            }
            for fut in as_completed(tfuts):
                tres = fut.result()
                timelines[tres["exp_id"]] = tres
        timelines = dict(sorted(timelines.items()))

    # 4. Assemble structured scorecard with comparisons & multi-seed pools
    # 4a. Benchmarks
    comm_240_primary = by_key[("B0_community_baseline", "fixed_240s", cfg_mod.PRIMARY_SEED)]
    comm_100m_primary = by_key[("B0_community_baseline", "fixed_100m_hp", cfg_mod.PRIMARY_SEED)]

    benchmarks_out: dict[str, Any] = {"fixed_240s": {}, "fixed_100m_hp": {}}
    for sc_id, is_100m in (("fixed_240s", False), ("fixed_100m_hp", True)):
        comm_runs = [by_key[("B0_community_baseline", sc_id, s)] for s in cfg_mod.BENCHMARK_SEEDS]
        comm_pool = pool_multi_seed_runs(comm_runs, is_100m=is_100m)
        comm_p_run = by_key[("B0_community_baseline", sc_id, cfg_mod.PRIMARY_SEED)]
        for spec in bench_specs:
            runs = [by_key[(spec.exp_id, sc_id, s)] for s in cfg_mod.BENCHMARK_SEEDS]
            pooled = pool_multi_seed_runs(runs, is_100m=is_100m)
            p_run = by_key[(spec.exp_id, sc_id, cfg_mod.PRIMARY_SEED)]
            vs_comm_primary = welch_compare(
                p_run["metrics"]["dps"]["mean"],
                p_run["metrics"]["dps"]["se"],
                comm_p_run["metrics"]["dps"]["mean"],
                comm_p_run["metrics"]["dps"]["se"],
            )
            vs_comm_pooled = welch_compare(
                pooled["pooled_dps_mean"],
                pooled["pooled_dps_se"],
                comm_pool["pooled_dps_mean"],
                comm_pool["pooled_dps_se"],
            )
            benchmarks_out[sc_id][spec.exp_id] = {
                "label": spec.label,
                "provenance_note": spec.provenance_note,
                "executable_apl_lines": p_run["executable_apl_lines"],
                "primary_seed_run": p_run["metrics"],
                "multi_seed_pooled": pooled,
                "vs_community_primary": vs_comm_primary,
                "vs_community_pooled": vs_comm_pooled,
            }

    # 4b. Exploration Sweeps (exploration seed 20261299)
    exploration_out: dict[str, dict[str, Any]] = {"explore_a": {}, "explore_d": {}}
    for spec in expl_specs:
        r = by_key[(spec.exp_id, "fixed_240s", cfg_mod.EXPLORATION_SEED)]
        ref_r = by_key.get((spec.ref_exp_id, "fixed_240s", cfg_mod.EXPLORATION_SEED)) if spec.ref_exp_id else None
        vs_ref = (
            welch_compare(
                r["metrics"]["dps"]["mean"],
                r["metrics"]["dps"]["se"],
                ref_r["metrics"]["dps"]["mean"],
                ref_r["metrics"]["dps"]["se"],
            )
            if ref_r
            else None
        )
        exploration_out[spec.group][spec.exp_id] = {
            "label": spec.label,
            "provenance_note": spec.provenance_note,
            "seed": cfg_mod.EXPLORATION_SEED,
            "effective_iterations": r["effective_iterations"],
            "executable_apl_lines": r["executable_apl_lines"],
            "dps": r["metrics"]["dps"],
            "resources": r["metrics"]["resources"],
            "buffs": r["metrics"]["buffs"],
            "actions_mean_count": r["metrics"]["actions_mean_count"],
            "vs_ref": vs_ref,
        }

    # 4c. Formal Confirmation Ablations A-G
    ablations_out: dict[str, dict[str, Any]] = {}
    for spec in abl_specs:
        grp = ablations_out.setdefault(spec.group, {})
        r240_p = by_key[(spec.exp_id, "fixed_240s", cfg_mod.PRIMARY_SEED)]
        r240_runs = [by_key[(spec.exp_id, "fixed_240s", s)] for s in cfg_mod.CONFIRMATION_SEEDS]
        pool_240 = pool_multi_seed_runs(r240_runs, is_100m=False)

        ref_240_p = by_key[(spec.ref_exp_id, "fixed_240s", cfg_mod.PRIMARY_SEED)] if spec.ref_exp_id else None
        vs_ref_240 = (
            welch_compare(
                r240_p["metrics"]["dps"]["mean"],
                r240_p["metrics"]["dps"]["se"],
                ref_240_p["metrics"]["dps"]["mean"],
                ref_240_p["metrics"]["dps"]["se"],
            )
            if ref_240_p
            else None
        )
        # Confirmation seed 20261213 delta check (checks sign & magnitude consistency!)
        vs_ref_240_rep = None
        if spec.ref_exp_id and (spec.ref_exp_id, "fixed_240s", 20261213) in by_key:
            r240_rep = by_key[(spec.exp_id, "fixed_240s", 20261213)]
            ref_rep = by_key[(spec.ref_exp_id, "fixed_240s", 20261213)]
            vs_ref_240_rep = welch_compare(
                r240_rep["metrics"]["dps"]["mean"],
                r240_rep["metrics"]["dps"]["se"],
                ref_rep["metrics"]["dps"]["mean"],
                ref_rep["metrics"]["dps"]["se"],
            )

        vs_comm_240 = welch_compare(
            r240_p["metrics"]["dps"]["mean"],
            r240_p["metrics"]["dps"]["se"],
            comm_240_primary["metrics"]["dps"]["mean"],
            comm_240_primary["metrics"]["dps"]["se"],
        )

        entry: dict[str, Any] = {
            "label": spec.label,
            "description": spec.description,
            "provenance_note": spec.provenance_note,
            "ref_exp_id": spec.ref_exp_id,
            "executable_apl_lines": r240_p["executable_apl_lines"],
            "fixed_240s": {
                "primary_seed_run": r240_p["metrics"],
                "confirmation_pooled_2seeds": pool_240,
                "vs_ref_primary": vs_ref_240,
                "vs_ref_seed_20261213": vs_ref_240_rep,
                "vs_community_primary": vs_comm_240,
            },
        }

        if spec.run_100m and (spec.exp_id, "fixed_100m_hp", cfg_mod.PRIMARY_SEED) in by_key:
            r100_p = by_key[(spec.exp_id, "fixed_100m_hp", cfg_mod.PRIMARY_SEED)]
            ref_100_p = (
                by_key.get((spec.ref_exp_id, "fixed_100m_hp", cfg_mod.PRIMARY_SEED))
                if spec.ref_exp_id
                else None
            )
            vs_ref_100 = (
                welch_compare(
                    r100_p["metrics"]["dps"]["mean"],
                    r100_p["metrics"]["dps"]["se"],
                    ref_100_p["metrics"]["dps"]["mean"],
                    ref_100_p["metrics"]["dps"]["se"],
                )
                if ref_100_p
                else None
            )
            vs_comm_100 = welch_compare(
                r100_p["metrics"]["dps"]["mean"],
                r100_p["metrics"]["dps"]["se"],
                comm_100m_primary["metrics"]["dps"]["mean"],
                comm_100m_primary["metrics"]["dps"]["se"],
            )
            ttk_delta = (
                round(r100_p["metrics"]["ttk"]["mean_sec"] - ref_100_p["metrics"]["ttk"]["mean_sec"], 3)
                if ref_100_p
                else None
            )
            entry["fixed_100m_hp"] = {
                "primary_seed_run": r100_p["metrics"],
                "vs_ref_primary": vs_ref_100,
                "ttk_delta_vs_ref_sec": ttk_delta,
                "vs_community_primary": vs_comm_100,
            }

        grp[spec.exp_id] = entry

    # Integrity audit checks
    max_folded = max(r["metrics"]["attribution"]["folded_marker_rows_total"] for r in raw_results)
    all_100m_killed = all(
        r["metrics"]["ttk"]["all_iterations_killed_target"]
        for r in raw_results
        if r["scenario_id"] == "fixed_100m_hp"
    )
    e5_vs_b0_240 = abs(
        by_key[("E5_commfull_commgcd", "fixed_240s", cfg_mod.PRIMARY_SEED)]["metrics"]["dps"]["mean"]
        - comm_240_primary["metrics"]["dps"]["mean"]
    )
    e5_vs_b0_100m = abs(
        by_key[("E5_commfull_commgcd", "fixed_100m_hp", cfg_mod.PRIMARY_SEED)]["metrics"]["dps"]["mean"]
        - comm_100m_primary["metrics"]["dps"]["mean"]
    )

    scorecard = {
        "schema_version": "1.0.0",
        "phase": "Phase 8 (Issue #36)",
        "frozen_policy_version": policy["policy_version"],
        "frozen_policy_sha256": policy_digest,
        "frozen_holdout_manifest_sha256": holdout_digest,
        "simc": simc_meta,
        "integrity_checks": {
            "total_simc_runs": len(raw_results),
            "max_folded_marker_rows": max_folded,
            "all_100m_hp_iterations_killed_target": all_100m_killed,
            "e5_factorial_equivalence_abs_diff_240s_dps": round(e5_vs_b0_240, 4),
            "e5_factorial_equivalence_abs_diff_100m_dps": round(e5_vs_b0_100m, 4),
        },
        "benchmarks": benchmarks_out,
        "exploration_sweeps": exploration_out,
        "ablations": ablations_out,
        "timeline_audits_1iter_240s": timelines,
    }

    out_path = PHASE8_DIR / "scorecard.json"
    paths.write_json(out_path, scorecard)
    elapsed_total = time.perf_counter() - t0
    print(f"[Phase 8] Complete in {elapsed_total:.1f}s! Wrote {paths.display(out_path)}", flush=True)
    print(json.dumps(scorecard["integrity_checks"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
