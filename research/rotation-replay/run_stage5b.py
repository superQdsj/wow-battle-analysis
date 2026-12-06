"""Reproducible Stage 5B formal holdout verification runner and scorecard exporter.

Runs Phase 4's Gate 1 frozen policy (v1.0.0, zero tuning) on the Stage 5A frozen
16-fight holdout manifest and exports the git-tracked machine-readable scorecard
`research/rotation-replay/replay-scorecard.json`.

Strictly separates:
1. Primary Official Verification (default frozen v1.0.0, 19 enabled rules:
   4 known_mechanic + 15 empirical_log; 0 cooldown_launch rules enabled).
2. Sensitivity Controls (strict no-current-cast-energy; no-same-ms-dance).
3. Independent Auxiliary Experiments (explicitly labeled and NEVER mixed into
   primary metrics):
   - Mode B cooldown_launch hypothesis probe (`include_hypotheses=True`, `log_proxy`)
   - Mode A `GCD-060` low-confidence ablation (`disable_rules=["GCD-060-..."]`)
4. Real-log Anti-Leakage Future-Mutation Audit on actual holdout streams.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import sys
from typing import Any

from battle_analysis import paths

REPLAY_DIR = paths.REPO_ROOT / "research" / "rotation-replay"
if str(REPLAY_DIR) not in sys.path:
    sys.path.insert(0, str(REPLAY_DIR))

from causal_state import CausalTimeline, read_raw_bundle  # noqa: E402
from holdout import HOLDOUT_MANIFEST, PROBES_DIR, RAW_DIR, load_prior_samples, verify_deduplication  # noqa: E402
from policy_adapter import build_phase4_policy_adapter  # noqa: E402
from replay import evaluate_cast_aligned, evaluate_time_stepped, load_samples_from_manifest, run_replay  # noqa: E402
from test_leakage import _mutate_future  # noqa: E402

EXPECTED_MANIFEST_SHA256 = "3408ce022c12e7356229d587f0192a7913556be4e6fb8a9a72bd97da70f27fc2"
EXPECTED_POLICY_JSON_SHA256 = "4f34c60a5e35208be3360fb9242fa7bd69d8da7f9d53e08f74602b7e58d2ffab"
EXPECTED_ENGINE_PY_SHA256 = "5a7e205819752db6f36f5d6f0ba69dbba6feb83cf584888b4f0fbeb64262c6db"

OFFICIAL_OUT_DIR = paths.REPO_ROOT / "results" / "rotation-replay" / "stage5b-official"
TRACKED_SCORECARD = REPLAY_DIR / "replay-scorecard.json"


def _classify_uncovered_bucket(st: dict[str, Any]) -> str:
    cp, cap = st["cp"], st["cp_cap"]
    full = cp is not None and cap is not None and cp == cap
    dance = st["dance"]
    blades = st["blades"]
    art = st["art"]
    edge = st["edge"]
    tc = st["target_context"]
    d_age = st["dance_age_ms"]
    s_age = st["secret_age_ms"]

    if not full and dance and tc == "multiple":
        return "UNCOV-02: dance_low_cp_multiple_targets"
    if full and not dance and not blades and art and (s_age is None or s_age >= 12000):
        return "UNCOV-04: ordinary_full_cp_with_art_secret_ge_12s"
    if full and dance and tc == "multiple" and (d_age is None or d_age < 6500):
        return "UNCOV-01: dance_full_cp_multiple_targets_non_late"
    if full and dance and art and tc == "multiple":
        return "UNCOV-01: dance_full_cp_with_art_multiple_targets"
    if full and not dance and tc == "multiple":
        return "UNCOV-01: outside_dance_full_cp_multiple_targets"
    if full and dance and art and d_age is not None and d_age <= 2700 and s_age is not None and 16000 <= s_age < 18000:
        return "UNCOV-05: early_dance_secret_16_18s_haste_gray_zone"
    if full and not dance and blades:
        return "blades_active_outside_dance_bridge_full_cp"
    if full and not dance and not blades and not art and edge is not None and edge < 4:
        return "ordinary_full_cp_no_art_edge_lt4_non_chain"
    if full and dance and not art and edge == 4:
        return "dance_full_cp_no_art_edge4_mid_late"
    if full and dance and not art and (st["stacks"] is None or st["stacks"] < 5) and d_age is not None and d_age < 3000:
        return "dance_early_full_cp_no_art_stacks_lt5"
    return f"other(full={full},dance={bool(dance)},blades={bool(blades)},art={bool(art)},tc={tc})"


def _brief_case(sample_key: str, rec: dict[str, Any], note: str = "") -> dict[str, Any]:
    st = rec["input_state"]
    pred = rec["prediction"]
    meta = pred.get("metadata") or {}
    return {
        "sample": sample_key,
        "offset_ms": rec["offset_ms"],
        "actual_action": rec["actual"]["action"],
        "actual_action_name": rec["actual"]["action_name"],
        "actual_ref": rec["actual"]["ref"],
        "decision_kind": pred["decision_kind"],
        "granularity": pred["granularity"],
        "predicted_action": pred["action"],
        "predicted_action_name": pred["action_name"],
        "candidate_actions": pred["candidate_actions"],
        "rule_id": pred["rule_id"],
        "classification": rec["classification"],
        "subreason": rec["subreason"],
        "phase4_status": meta.get("phase4_status"),
        "phase4_abstain_reason": meta.get("phase4_abstain_reason"),
        "phase4_missing_fields": meta.get("phase4_missing_fields", []),
        "phase4_blocked_rules": meta.get("phase4_blocked_rules", []),
        "key_state": {
            "cp": st["cp"],
            "cp_cap": st["cp_cap"],
            "dance": st["dance"],
            "blades": st["blades"],
            "art": st["art"],
            "stacks": st["stacks"],
            "edge": st["edge"],
            "silent": st["silent"],
            "vanish": st["vanish"],
            "dance_age_ms": st["dance_age_ms"],
            "secret_age_ms": st["secret_age_ms"],
            "target_context": st["target_context"],
            "prior_action": st["prior_action"],
            "prior_gap_ms": st["prior_gap_ms"],
        },
        "state_refs": rec["state_refs"],
        "note": note,
    }


def _analyze_traces(traces_dir: Path) -> dict[str, Any]:
    miss_pairs: Counter[str] = Counter()
    gcd030_misses: Counter[str] = Counter()
    gcd050_storm_by_silent: Counter[str] = Counter()
    uncov_buckets: Counter[str] = Counter()
    mode_b_preconds: dict[str, dict[str, Counter[str]]] = {
        "gcd-aligned": defaultdict(Counter),
        "fixed-grid": defaultdict(Counter),
    }

    exemplars: dict[str, dict[str, Any]] = {}

    for p in sorted(traces_dir.glob("*-modeA.json")):
        skey = p.name.replace("-modeA.json", "")
        recs = json.loads(p.read_bytes())
        for r in recs:
            cls = r["classification"]
            pred = r["prediction"]
            act = r["actual"]
            st = r["input_state"]
            rid = pred["rule_id"]

            if cls == "hit":
                if rid == "GCD-010-EARLY-DANCE-SECRET" and st["edge"] == 4 and "hit_gcd010_edge4_contest" not in exemplars:
                    exemplars["hit_gcd010_edge4_contest"] = _brief_case(
                        skey, r, "早舞满点+诡谋+4层锋化竞争下仍精确命中影分身"
                    )
                elif rid == "GCD-020-DANCE-COUP-WITH-ART" and "hit_gcd020_dance_coup" not in exemplars:
                    exemplars["hit_gcd020_dance_coup"] = _brief_case(
                        skey, r, "影分身冷却期满点+诡谋+4层锋化精确命中致命一击"
                    )
                elif rid == "GCD-055-ORDINARY-SINGLE-BACKSTAB" and "hit_gcd055_ordinary_backstab" not in exemplars:
                    exemplars["hit_gcd055_ordinary_backstab"] = _brief_case(
                        skey, r, "舞外单目标非满点精确命中背刺"
                    )
            elif cls == "acceptable_variant":
                if rid == "GCD-030-DANCE-FULL-CP-PREP-AFTER-SECRET" and "cand_hit_gcd030_prep_after_secret" not in exemplars:
                    exemplars["cand_hit_gcd030_prep_after_secret"] = _brief_case(
                        skey, r, "影分身后满点缺诡谋、暗影技巧>=5层命中候选集生成技（暗影打击）"
                    )
                elif rid == "GCD-045-DANCE-LATE-MULTI-FINISHER" and "cand_hit_gcd045_late_multi_finisher" not in exemplars:
                    exemplars["cand_hit_gcd045_late_multi_finisher"] = _brief_case(
                        skey, r, "舞尾多目标满点命中终结技候选集 [刺骨, 黑火药]"
                    )
            elif cls == "miss":
                pred_lbl = pred["action_name"] or "/".join(str(x) for x in pred["candidate_actions"])
                miss_pairs[f"{rid} | {pred_lbl} -> {act['action_name']}"] += 1
                if rid == "GCD-030-DANCE-FULL-CP-PREP-AFTER-SECRET":
                    gcd030_misses[f"edge4={st['edge'] == 4} | {act['action_name']}"] += 1
                    if st["edge"] == 4 and act["action"] == 114014 and "miss_gcd030_edge4_shuriken_toss" not in exemplars:
                        exemplars["miss_gcd030_edge4_shuriken_toss"] = _brief_case(
                            skey, r, "4层锋化影分身后选用飞镖投掷（动作类别仍为builder，独立复现默认关闭的 HYP-010 变体）"
                        )
                if rid == "GCD-050-STEALTH-SINGLE-SHADOWSTRIKE" and act["action"] == 197835:
                    gcd050_storm_by_silent[f"silent={st['silent']}"] += 1
                    if st["silent"] == 1 and "miss_gcd050_silent_storm" not in exemplars:
                        exemplars["miss_gcd050_silent_storm"] = _brief_case(
                            skey, r, "舞内单目标静默风暴在场时玩家选袖剑风暴（独立复现默认关闭的 HYP-020 变体）"
                        )
                if rid == "GCD-010-EARLY-DANCE-SECRET" and "miss_gcd010_lone_miss" not in exemplars:
                    exemplars["miss_gcd010_lone_miss"] = _brief_case(
                        skey, r, "全 16 场唯一一次 GCD-010 未命中：先打4层致命一击，2 GCD 后同一舞内补打影分身"
                    )
                if rid == "GCD-042-DANCE-SINGLE-EVIS-MID-LATE" and act["action"] == 185438 and "miss_gcd042_mid_dance_prep" not in exemplars:
                    exemplars["miss_gcd042_mid_dance_prep"] = _brief_case(
                        skey, r, "舞中段（>=3s）玩家仍插入暗影打击补诡谋承袭而非直接刺骨"
                    )
                if rid == "GCD-062-ORDINARY-FULL-CP-CHAIN-EVIS" and act["action"] == 53 and "miss_gcd062_ordinary_rebuild" not in exemplars:
                    exemplars["miss_gcd062_ordinary_rebuild"] = _brief_case(
                        skey, r, "普通阶段终结回满点后未连打刺骨，转打背刺准备下一轮诡谋承袭"
                    )
            elif cls == "unpredictable":
                kind = r["eval"]["unpredictable_kind"]
                if kind == "theory_uncovered":
                    bucket = _classify_uncovered_bucket(st)
                    uncov_buckets[bucket] += 1
                    if bucket.startswith("UNCOV-04") and "uncov04_ordinary_full_art" not in exemplars:
                        exemplars["uncov04_ordinary_full_art"] = _brief_case(
                            skey, r, "Phase 4 abstain(uncovered_state) -> Phase 5A unresolved：普通阶段满点带诡谋且距影分身>=12s（UNCOV-04）"
                        )
                    elif bucket.startswith("UNCOV-05") and "uncov05_secret_16_18s_gray" not in exemplars:
                        exemplars["uncov05_secret_16_18s_gray"] = _brief_case(
                            skey, r, "Phase 4 abstain(uncovered_state) -> Phase 5A unresolved：早舞影分身 16-18s 急速灰色区间（UNCOV-05）"
                        )
                    elif bucket.startswith("UNCOV-02") and "uncov02_dance_low_cp_multi" not in exemplars:
                        exemplars["uncov02_dance_low_cp_multi"] = _brief_case(
                            skey, r, "Phase 4 abstain(uncovered_state) -> Phase 5A unresolved：舞内多目标低点生成技（UNCOV-02）"
                        )
                    elif bucket.startswith("UNCOV-01: outside_dance") and "uncov01_multi_finisher" not in exemplars:
                        exemplars["uncov01_multi_finisher"] = _brief_case(
                            skey, r, "Phase 4 abstain(uncovered_state) -> Phase 5A unresolved：多目标终结技刺骨 vs 黑火药阈值未定义（UNCOV-01）"
                        )
                else:
                    mf = tuple(pred.get("metadata", {}).get("phase4_missing_fields", ()))
                    if mf == ("vanish_active",) and "insuff_unobserved_vanish" not in exemplars:
                        exemplars["insuff_unobserved_vanish"] = _brief_case(
                            skey, r, "Phase 4 unresolved(missing_required_state) -> Phase 5A abstain：消失光环在60s窗口内未出现过事件，保持三态 None 阻塞舞外规则"
                        )
                    elif mf == ("cp", "cp_cap") and "insuff_missing_cp_anchor" not in exemplars:
                        exemplars["insuff_missing_cp_anchor"] = _brief_case(
                            skey, r, "Phase 4 unresolved(missing_core_state) -> Phase 5A abstain：首个终结技锚点前连击点未知"
                        )
                    elif mf == ("target_context",) and "insuff_missing_target" not in exemplars:
                        exemplars["insuff_missing_target"] = _brief_case(
                            skey, r, "Phase 4 unresolved(missing_required_state) -> Phase 5A abstain：近1.5s无伤害事件导致目标上下文未知"
                        )

    for strat in ("gcd-aligned", "fixed-grid"):
        for p in sorted(traces_dir.glob(f"*-modeB-{strat}.json")):
            for r in json.loads(p.read_bytes()):
                for k, v in r["precondition_check"].items():
                    mode_b_preconds[strat][k][v] += 1

    return {
        "miss_taxonomy": {
            "total_misses": sum(miss_pairs.values()),
            "top_miss_pairs": [{"pattern": k, "count": v} for k, v in miss_pairs.most_common(20)],
            "gcd030_after_secret_misses_by_edge4": dict(sorted(gcd030_misses.items())),
            "gcd050_shuriken_storm_misses_by_silent_storm": dict(sorted(gcd050_storm_by_silent.items())),
        },
        "uncovered_taxonomy": {
            "total_theory_uncovered": sum(uncov_buckets.values()),
            "buckets": [{"bucket": k, "count": v} for k, v in uncov_buckets.most_common()],
        },
        "mode_b_precondition_audit": {
            strat: {k: dict(sorted(v.items())) for k, v in sorted(dims.items())}
            for strat, dims in mode_b_preconds.items()
        },
        "verified_case_exemplars": exemplars,
    }


def _compact_mode_a_player(p: dict[str, Any]) -> dict[str, Any]:
    return {
        "sample": p["sample"],
        "metrics": p["metrics"],
        "sensitivity_excluding_same_ms_ties": p["sensitivity_excluding_same_ms_ties"],
        "snapshot_audit": p["snapshot_audit"],
        "burst_structure": {
            "counts": p["burst_structure"]["counts"],
            "window_audit": p["burst_structure"]["window_audit"],
        },
    }


def _compact_mode_b_player(p: dict[str, Any]) -> dict[str, Any]:
    return {
        "sample": {k: p["sample"][k] for k in ("code", "fight", "player", "key")},
        "total_ticks": p["window_level"]["all_ticks"]["total_ticks"],
        "verifiability_tier_counts": {
            tier: p["window_level"][tier]["total_ticks"]
            for tier in ("verifiable_cast", "partially_verifiable", "unverifiable_state", "theory_timing_undefined")
        },
        "explicit_wait_predicted": p["window_level"]["all_ticks"]["explicit_wait"]["predicted_waits"],
        "gcd_core_actual_events": p["event_level_one_to_one"]["gcd_core"]["actual_events"],
        "off_gcd_burst_actual_events": p["event_level_one_to_one"]["off_gcd_burst"]["actual_events"],
    }


def _run_real_log_leakage_audit(samples: list[dict[str, Any]], raw_root: Path, probes_root: Path, policy) -> dict[str, Any]:
    checks = 0
    drifts = 0
    tested_samples = []
    for samp in samples[:3]:
        streams, rev, receipts = read_raw_bundle(samp, raw_root, probes_root=probes_root)
        tl_base = CausalTimeline(samp, streams, receipts=receipts, revision=rev)
        base_a = evaluate_cast_aligned(tl_base, policy)["records"]
        base_bg = evaluate_time_stepped(tl_base, policy, step_strategy="gcd-aligned")["records"]
        base_bf = evaluate_time_stepped(tl_base, policy, step_strategy="fixed-grid")["records"]
        dur = samp["end"] - samp["start"]
        for frac in (0.25, 0.50, 0.75):
            cutoff = samp["start"] + int(dur * frac)
            mut_streams = _mutate_future(streams, cutoff, samp["actor"], samp["boss"], samp["fight"])
            tl_mut = CausalTimeline(samp, mut_streams, receipts=receipts, revision=rev)
            mut_a = evaluate_cast_aligned(tl_mut, policy)["records"]
            mut_bg = evaluate_time_stepped(tl_mut, policy, step_strategy="gcd-aligned")["records"]
            mut_bf = evaluate_time_stepped(tl_mut, policy, step_strategy="fixed-grid")["records"]
            for b_recs, m_recs in ((base_a, mut_a), (base_bg, mut_bg), (base_bf, mut_bf)):
                bp = [r for r in b_recs if r["timestamp"] <= cutoff]
                mp = [r for r in m_recs if r["timestamp"] <= cutoff]
                checks += 1
                if len(bp) != len(mp) or any(
                    b["input_state"] != m["input_state"] or b["prediction"] != m["prediction"]
                    for b, m in zip(bp, mp, strict=True)
                ):
                    drifts += 1
        tested_samples.append(f"{samp['code']}-{samp['fight']}")
    if drifts != 0:
        raise RuntimeError(f"Real-log anti-leakage stress test failed with {drifts} drifts!")
    return {
        "tested_holdout_samples": tested_samples,
        "cutoffs": ["25%", "50%", "75%"],
        "modes": ["mode_a_cast_aligned", "mode_b_gcd_aligned", "mode_b_fixed_grid"],
        "total_checks": checks,
        "drifts": drifts,
        "passed": drifts == 0,
    }


def _collect_aux_cooldown_missing_fields(samples: list[dict[str, Any]], raw_root: Path, probes_root: Path, hyp_policy) -> dict[str, Any]:
    out = {}
    for strat in ("gcd-aligned", "fixed-grid"):
        mf_counts: Counter[str] = Counter()
        blocked_counts: Counter[str] = Counter()
        for samp in samples:
            tl = CausalTimeline.from_cache(samp, raw_root, probes_root=probes_root)
            res = evaluate_time_stepped(tl, hyp_policy, step_strategy=strat)
            for r in res["records"]:
                if r["verifiability_tier"] == "unverifiable_state":
                    meta = r["prediction"].get("metadata") or {}
                    for mf in meta.get("phase4_missing_fields", ()):
                        mf_counts[mf] += 1
                    for br in meta.get("phase4_blocked_rules", ()):
                        blocked_counts[br] += 1
        out[strat] = {
            "missing_fields_blocking_hypotheses": dict(sorted(mf_counts.items())),
            "blocked_cooldown_rules": dict(sorted(blocked_counts.items())),
        }
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", default=paths.display(HOLDOUT_MANIFEST))
    parser.add_argument("--raw-root", default=paths.display(RAW_DIR))
    parser.add_argument("--probes-root", default=paths.display(PROBES_DIR))
    parser.add_argument("--out-scorecard", default=paths.display(TRACKED_SCORECARD))
    parser.add_argument("--work-dir", default=paths.display(OFFICIAL_OUT_DIR))
    args = parser.parse_args()

    manifest_path = paths.resolve(args.manifest)
    raw_root = paths.resolve(args.raw_root)
    probes_root = paths.resolve(args.probes_root)
    work_dir = paths.resolve(args.work_dir)
    out_scorecard = paths.resolve(args.out_scorecard)

    manifest_sha = sha256(manifest_path.read_bytes()).hexdigest()
    if manifest_sha != EXPECTED_MANIFEST_SHA256:
        raise SystemExit(f"Frozen manifest SHA-256 mismatch: {manifest_sha} != {EXPECTED_MANIFEST_SHA256}")

    samples = load_samples_from_manifest(manifest_path)
    prior, prior_counts = load_prior_samples()
    dedup = verify_deduplication(samples, prior)
    if not dedup["zero_overlap_passed"]:
        raise SystemExit(f"Deduplication failed: {dedup['overlaps']}")

    official_policy = build_phase4_policy_adapter(require_frozen=True)
    meta = official_policy.policy_metadata
    if meta["policy_json_sha256"] != EXPECTED_POLICY_JSON_SHA256 or meta["engine_py_sha256"] != EXPECTED_ENGINE_PY_SHA256:
        raise SystemExit(f"Frozen Phase 4 SHA-256 mismatch: {meta}")

    work_dir.mkdir(parents=True, exist_ok=True)
    official_sc = run_replay(
        samples,
        raw_root,
        official_policy,
        mode="both",
        probes_root=probes_root,
        step_strategy="both",
        out_dir=work_dir,
        save_traces=True,
    )
    paths.write_json(work_dir / "scorecard.json", official_sc)

    trace_analysis = _analyze_traces(work_dir / "traces")

    # Sensitivity controls (default frozen policy, stricter observation boundaries)
    sens_no_energy = run_replay(
        samples,
        raw_root,
        official_policy,
        mode="cast-aligned",
        probes_root=probes_root,
        include_current_cast_energy=False,
    )
    sens_no_same_ms_dance = run_replay(
        samples,
        raw_root,
        official_policy,
        mode="cast-aligned",
        probes_root=probes_root,
        allow_same_ms_dance=False,
    )

    # Independent auxiliary experiments (explicitly separated from primary official metrics!)
    aux_hyp_policy = build_phase4_policy_adapter(include_hypotheses=True, require_frozen=True)
    aux_mode_b_hyp = run_replay(
        samples,
        raw_root,
        aux_hyp_policy,
        mode="time-stepped",
        probes_root=probes_root,
        step_strategy="both",
    )
    aux_hyp_missing = _collect_aux_cooldown_missing_fields(samples, raw_root, probes_root, aux_hyp_policy)

    aux_no_gcd060_policy = build_phase4_policy_adapter(
        disable_rules=["GCD-060-ORDINARY-FULL-CP-PRIME-EDGE4"], require_frozen=True
    )
    aux_mode_a_no_gcd060 = run_replay(
        samples,
        raw_root,
        aux_no_gcd060_policy,
        mode="cast-aligned",
        probes_root=probes_root,
    )

    leakage_audit = _run_real_log_leakage_audit(samples, raw_root, probes_root, official_policy)

    final_scorecard = {
        "schema_version": "5B-1.0.0",
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "stage": "5B-official-frozen-holdout-verification",
        "policy_metadata": meta,
        "manifest": {
            "path": paths.display(manifest_path),
            "sha256": manifest_sha,
            "holdout_sample_count": len(samples),
            "prior_breakdown": prior_counts,
            "deduplication": dedup,
        },
        "input_sha256": official_sc["input_sha256"],
        "round3_baseline": official_sc["round3_baseline"],
        "primary_official_verification": {
            "policy_name": official_policy.name,
            "default_frozen_baseline": True,
            "mode_a_cast_aligned": {
                "description": official_sc["mode_a_cast_aligned"]["description"],
                "summary": official_sc["mode_a_cast_aligned"]["summary"],
                "miss_taxonomy": trace_analysis["miss_taxonomy"],
                "uncovered_taxonomy": trace_analysis["uncovered_taxonomy"],
                "players": [_compact_mode_a_player(p) for p in official_sc["mode_a_cast_aligned"]["players"]],
            },
            "mode_b_time_stepped": {
                "description": official_sc["mode_b_time_stepped"]["description"],
                "independent_fixed_grid_control_included": True,
                "strategies": {
                    strat: {
                        "summary": block["summary"],
                        "precondition_audit": trace_analysis["mode_b_precondition_audit"][strat],
                        "players": [_compact_mode_b_player(p) for p in block["players"]],
                    }
                    for strat, block in official_sc["mode_b_time_stepped"]["strategies"].items()
                },
            },
        },
        "sensitivity_controls": {
            "strict_no_current_cast_energy": {
                "description": "Mode A with include_current_cast_energy=False (zero current-cast fields read)",
                "summary": {
                    k: sens_no_energy["mode_a_cast_aligned"]["summary"][k]
                    for k in ("exact_spell", "candidate_set", "action_category", "coverage_and_gaps")
                },
            },
            "no_same_ms_dance": {
                "description": "Mode A with allow_same_ms_dance=False (strictly excluding same-millisecond Dance)",
                "summary": {
                    k: sens_no_same_ms_dance["mode_a_cast_aligned"]["summary"][k]
                    for k in ("exact_spell", "candidate_set", "action_category", "coverage_and_gaps")
                },
            },
        },
        "independent_auxiliary_experiments": {
            "not_part_of_primary_metrics": True,
            "disclosure": (
                "Experiments below toggle default-disabled hypotheses or ablation switches and are strictly "
                "separated from primary frozen-policy verification metrics."
            ),
            "mode_b_cooldown_launch_hypotheses_probe": {
                "policy_name": aux_hyp_policy.name,
                "enabled_cooldown_launch_rules": aux_hyp_policy.policy_metadata["enabled_cooldown_launch_rules"],
                "strategies": {
                    strat: {
                        "summary": block["summary"],
                        "missing_field_audit": aux_hyp_missing[strat],
                    }
                    for strat, block in aux_mode_b_hyp["mode_b_time_stepped"]["strategies"].items()
                },
            },
            "mode_a_disable_gcd060_ablation": {
                "policy_name": aux_no_gcd060_policy.name,
                "disabled_rules": ["GCD-060-ORDINARY-FULL-CP-PRIME-EDGE4"],
                "summary": {
                    k: aux_mode_a_no_gcd060["mode_a_cast_aligned"]["summary"][k]
                    for k in ("exact_spell", "candidate_set", "action_category", "coverage_and_gaps")
                },
            },
        },
        "anti_leakage_audit": leakage_audit,
        "verified_case_exemplars": trace_analysis["verified_case_exemplars"],
    }

    paths.write_json(out_scorecard, final_scorecard)
    print(f"Wrote {paths.display(out_scorecard)} ({out_scorecard.stat().st_size / 1024:.1f} KB)")
    sa = final_scorecard["primary_official_verification"]["mode_a_cast_aligned"]["summary"]
    print(
        f"  Primary Mode A: N={sa['total_actions']}, "
        f"exact={sa['exact_spell']['hits']}/{sa['exact_spell']['covered']} ({sa['exact_spell']['covered_accuracy']}), "
        f"multi_cand={sa['candidate_set']['multi_candidate_only_hits']}/{sa['candidate_set']['multi_candidate_only_covered']} ({sa['candidate_set']['multi_candidate_only_accuracy']}), "
        f"cat={sa['action_category']['hits']}/{sa['action_category']['covered']} ({sa['action_category']['covered_accuracy']}), "
        f"insuff={sa['coverage_and_gaps']['insufficient_state_count']} ({sa['coverage_and_gaps']['insufficient_state_rate']}), "
        f"uncov={sa['coverage_and_gaps']['theory_uncovered_count']} ({sa['coverage_and_gaps']['theory_uncovered_rate']})"
    )
    print(f"  Anti-leakage real-log audit: {leakage_audit['total_checks']} checks, {leakage_audit['drifts']} drifts")


if __name__ == "__main__":
    main()
