"""Dual-mode causal combat log replay and verification engine.

Strictly separates two verification modes and never mixes metric difficulty tiers:
- Mode A (`cast-aligned`): Cast-Aligned Action Selection. Reconstructs strictly
  causal pre-cast state at real core cast timestamps and separately reports:
  exact-spell accuracy, candidate-set accuracy, action-category accuracy,
  coverage, insufficient-state vs theory-uncovered rates, same-ms sensitivity,
  and post-hoc burst structure.
- Mode B (`time-stepped`): Time-Stepped / Timing Verification. Advances a
  strictly causal clock (`gcd-aligned`, `fixed-grid`, or both side-by-side) and
  separately reports:
  1. Window-level metrics (with explicit overlap / duplicate-match audit),
  2. Event-level 1-to-1 matched metrics separated by GCD vs off-GCD channels,
  3. Four-tier verifiability split (`verifiable_cast`, `partially_verifiable`,
     `unverifiable_state`, `theory_timing_undefined`),
  4. Explicit open-loop historical-state & player-timing disclosures.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
from typing import Any

from battle_analysis import paths

from causal_state import (
    BLADES,
    BURST_OPENERS,
    CORE_ACTIONS,
    DANCE,
    FINISHERS,
    OFF_GCD_SPELLS,
    SECRET,
    TRINKET,
    CausalTimeline,
    extract_posthoc_windows,
    posthoc_energy_snapshot_audit,
    pre_cast_energy_snapshot,
    resource_of_type,
)
from leakage import freeze_state
from policy_adapter import (
    NOMINAL_ENERGY_COST,
    SELF_TARGETED_SPELLS,
    SPELL_COOLDOWN_CLASS,
    SPELL_NAMES,
    Decision,
    MockStage5APolicy,
    PolicyProtocol,
    build_phase4_policy_adapter,
    spell_category,
)

PROJECT = paths.REPO_ROOT / "research" / "rotation-replay"
DISCOVERY_DIR = paths.REPO_ROOT / "research" / "rotation-discovery"
OUTPUT = paths.REPO_ROOT / "results" / "rotation-replay"
DEFAULT_MANIFEST = PROJECT / "holdout-manifest.json"
DEFAULT_RAW_ROOT = OUTPUT / "raw"
DEFAULT_PROBES_ROOT = OUTPUT / "probes"

VERIFIABILITY_TIERS = (
    "verifiable_cast",
    "partially_verifiable",
    "unverifiable_state",
    "theory_timing_undefined",
)


def safe_rate(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator, 4) if denominator > 0 else None


def quantiles(values: list[float | int]) -> dict[str, Any]:
    if not values:
        return {"count": 0, "min": None, "p25": None, "median": None, "p75": None, "max": None}
    ordered = sorted(values)
    n = len(ordered)
    median = (ordered[n // 2] + ordered[(n - 1) // 2]) / 2
    return {
        "count": n,
        "min": ordered[0],
        "p25": ordered[(n - 1) // 4],
        "median": round(median, 4) if isinstance(median, float) else median,
        "p75": ordered[3 * (n - 1) // 4],
        "max": ordered[-1],
    }


def _state_insufficiency_reason(state: dict[str, Any]) -> str | None:
    if state["cp"] is None:
        return "missing_cp_anchor"
    if state.get("observability", {}).get("downtime_unobservable"):
        return "downtime_unobservable"
    if state["target_context"] == "unknown":
        return "missing_target_context"
    if state["dance"] is None:
        return "unobserved_dance_aura"
    if state["art"] is None or state["edge"] is None:
        return "unobserved_core_aura"
    return None


def _classify_mode_a(decision: Decision, actual_action: int, state: dict[str, Any]) -> dict[str, Any]:
    """Evaluate a Mode A decision across separated difficulty tiers without conflation."""
    actual_cat = spell_category(actual_action)
    granularity = decision.granularity

    if decision.decision_kind == "abstain":
        reason = (
            decision.metadata.get("phase4_abstain_reason")
            or decision.reason
            or _state_insufficiency_reason(state)
            or "policy_abstain_insufficient_state"
        )
        return {
            "classification": "unpredictable",
            "unpredictable_kind": "insufficient_state",
            "subreason": reason,
            "granularity": "none",
            "exact_hit": None,
            "candidate_set_hit": None,
            "category_hit": None,
        }

    if decision.decision_kind in ("unresolved", "wait"):
        # If the policy itself uses authoritative three-valued logic (e.g., Phase 4 engine),
        # `unresolved` (Phase 4 `abstain`) means every enabled rule evaluated to definitively False
        # (or a guard rejected the build). NEVER reclassify it into `insufficient_state`!
        authoritative_tvl = bool(decision.metadata.get("authoritative_three_valued_logic"))
        if not authoritative_tvl:
            state_gap = _state_insufficiency_reason(state)
            if state_gap is not None:
                return {
                    "classification": "unpredictable",
                    "unpredictable_kind": "insufficient_state",
                    "subreason": state_gap,
                    "granularity": "none",
                    "exact_hit": None,
                    "candidate_set_hit": None,
                    "category_hit": None,
                }
        return {
            "classification": "unpredictable",
            "unpredictable_kind": "theory_uncovered",
            "subreason": decision.metadata.get("phase4_abstain_reason") or decision.reason or "rule_uncovered",
            "granularity": "none",
            "exact_hit": None,
            "candidate_set_hit": None,
            "category_hit": None,
        }

    # decision_kind == "cast"
    cat_hit = (decision.action_category == actual_cat) if (decision.action_category is not None and actual_cat is not None) else None

    if granularity == "exact_spell":
        exact_hit = decision.action == actual_action
        cand_hit = actual_action in decision.candidate_actions
        if exact_hit:
            cls, sub = "hit", "exact_match"
        elif cand_hit:
            cls, sub = "acceptable_variant", "candidate_alternative_match"
        else:
            cls, sub = "miss", "conflict_or_alternative_play"
        return {
            "classification": cls,
            "unpredictable_kind": None,
            "subreason": sub,
            "granularity": granularity,
            "exact_hit": exact_hit,
            "candidate_set_hit": cand_hit,
            "category_hit": cat_hit,
        }

    if granularity == "candidate_set":
        cand_hit = actual_action in decision.candidate_actions
        return {
            "classification": "acceptable_variant" if cand_hit else "miss",
            "unpredictable_kind": None,
            "subreason": "candidate_set_match" if cand_hit else "outside_candidate_set",
            "granularity": granularity,
            "exact_hit": None,
            "candidate_set_hit": cand_hit,
            "category_hit": cat_hit,
        }

    # granularity == "action_category" (never counted as exact-spell hit!)
    return {
        "classification": "category_hit" if cat_hit else "category_miss",
        "unpredictable_kind": None,
        "subreason": "action_category_match" if cat_hit else "action_category_mismatch",
        "granularity": granularity,
        "exact_hit": None,
        "candidate_set_hit": None,
        "category_hit": cat_hit,
    }


def _burst_role_lookup(windows: dict[str, Any]) -> dict[str, str]:
    role_by_ref: dict[str, str] = {}
    for d in windows["dances"]:
        used_secret = any(c["abilityGameID"] == SECRET for c in d["core_casts"])
        role = f"solo-{'secret' if used_secret else 'no-secret'}" if d["kind"] == "solo" else d["kind"]
        for c in d["core_casts"]:
            role_by_ref[c["ref"]] = role
    return role_by_ref


def _evaluate_burst_structure(
    timeline: CausalTimeline,
    windows: dict[str, Any],
    mode_a_records: list[dict[str, Any]],
) -> dict[str, Any]:
    counts: Counter[str] = Counter()
    examples: dict[str, list[str]] = {}
    distributions: dict[str, list[int]] = defaultdict(list)

    def mark(name: str, flag: bool, refs: list[str] = ()) -> None:
        key = f"{name}.{'yes' if flag else 'no'}"
        counts[key] += 1
        if refs:
            examples.setdefault(key, list(refs))

    dances_by_entry = {d["entry_ref"]: d for d in windows["dances"]}
    for d in windows["dances"]:
        entry_cast = d["entry_cast"]
        entry_state, _, _ = timeline.state_at(
            entry_cast["timestamp"],
            mode="cast_aligned",
            cast_order_limit=entry_cast["_order"],
            cast_pre_energy=pre_cast_energy_snapshot(entry_cast)[0],
            cast_pre_energy_cap=pre_cast_energy_snapshot(entry_cast)[1],
        )
        actions = d["core_casts"]
        used_secret = any(c["abilityGameID"] == SECRET for c in actions)
        role = f"solo-{'secret' if used_secret else 'no-secret'}" if d["kind"] == "solo" else d["kind"]
        counts[f"B.{role}.count"] += 1
        entry_full_art = (
            entry_state["cp"] is not None
            and entry_state["cp"] == entry_state["cp_cap"]
            and entry_state["art"] == 1
        )
        entry_low = entry_state["cp"] is not None and entry_state["cp"] <= 2
        mark(f"B.{role}.entry_cp7_art", entry_full_art, [d["entry_ref"]])
        mark(f"B.{role}.entry_low", entry_low, [d["entry_ref"]])
        distributions[f"B.{role}.duration_ms"].append(d["end_ms"] - d["start_ms"])
        distributions[f"B.{role}.actions"].append(len(actions))
        mark(f"B.{role}.secret", used_secret, [d["entry_ref"]])
        mark(f"B.{role}.secret_first", bool(actions and actions[0]["abilityGameID"] == SECRET), [d["entry_ref"]])
        mark(f"B.{role}.secret_first2", any(c["abilityGameID"] == SECRET for c in actions[:2]), [d["entry_ref"]])
        if len(actions) >= 3:
            family = tuple(c["abilityGameID"] in FINISHERS for c in actions[:3])
            mark(f"B.{role}.FBF", family == (True, False, True), [d["entry_ref"]])
            mark(f"B.{role}.BFB", family == (False, True, False), [d["entry_ref"]])

    for mw in windows["major"]:
        involved = [dances_by_entry[ref] for ref in mw["dances"] if ref in dances_by_entry]
        mark("B.major.two", len(involved) == 2, mw["dances"])
        if involved:
            first = involved[0]
            launch = {
                ev["spell"]: ev["timestamp"]
                for ev in mw["launch"]
                if ev["spell"] in (BLADES, TRINKET) and abs(ev["timestamp"] - mw["start_ms"]) < 100
            }
            tied = len(launch) == 2 and all(abs(ts - first["start_ms"]) <= 120 for ts in launch.values())
            mark("B.major.launch_tied", tied, [first["entry_ref"]])
        if len(involved) == 2:
            first, second = involved
            distributions["B.bridge_ms"].append(second["start_ms"] - first["end_ms"])
            distributions["B.second_start_after_first_ms"].append(second["start_ms"] - first["start_ms"])
            mark("B.bridge.max_one_core", len(mw["between"][0]) <= 1, mw["dances"])
            covered = sum(c["timestamp"] < mw["end_ms"] for c in second["core_casts"])
            if second["core_casts"]:
                mark("B.second.extends_past_blades", covered < len(second["core_casts"]), mw["dances"])
            later_secret = [c for c in second["core_casts"] if c["abilityGameID"] == SECRET]
            if later_secret:
                mark("B.second.secret_after_blades", later_secret[0]["timestamp"] >= mw["end_ms"], mw["dances"])

    role_by_ref = _burst_role_lookup(windows)
    by_burst_role: dict[str, Counter[str]] = defaultdict(Counter)
    for rec in mode_a_records:
        role = role_by_ref.get(rec["actual"]["ref"], "outside-dance")
        by_burst_role[role]["total"] += 1
        by_burst_role[role][rec["classification"]] += 1
        if rec["eval"]["exact_hit"] is not None:
            by_burst_role[role]["exact_covered"] += 1
            by_burst_role[role]["exact_hit"] += int(rec["eval"]["exact_hit"])
        if rec["eval"]["candidate_set_hit"] is not None:
            by_burst_role[role]["candidate_covered"] += 1
            by_burst_role[role]["candidate_hit"] += int(rec["eval"]["candidate_set_hit"])
        if rec["eval"]["category_hit"] is not None:
            by_burst_role[role]["category_covered"] += 1
            by_burst_role[role]["category_hit"] += int(rec["eval"]["category_hit"])

    role_summary = {}
    for role, ctr in sorted(by_burst_role.items()):
        total = ctr["total"]
        role_summary[role] = {
            "total": total,
            "exact_covered": ctr["exact_covered"],
            "exact_hit": ctr["exact_hit"],
            "exact_accuracy": safe_rate(ctr["exact_hit"], ctr["exact_covered"]),
            "candidate_covered": ctr["candidate_covered"],
            "candidate_hit": ctr["candidate_hit"],
            "candidate_accuracy": safe_rate(ctr["candidate_hit"], ctr["candidate_covered"]),
            "category_covered": ctr["category_covered"],
            "category_hit": ctr["category_hit"],
            "category_accuracy": safe_rate(ctr["category_hit"], ctr["category_covered"]),
            "unpredictable": ctr["unpredictable"],
        }

    return {
        "counts": dict(sorted(counts.items())),
        "distributions": {k: quantiles(v) for k, v in sorted(distributions.items())},
        "examples": examples,
        "mode_a_by_burst_role": role_summary,
        "window_audit": windows["audit"],
    }


def _summarize_mode_a_records(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute strictly separated skill prediction metrics from Mode A records."""
    total = len(records)
    class_counts: Counter[str] = Counter()
    insuff_reasons: Counter[str] = Counter()
    uncov_reasons: Counter[str] = Counter()
    missing_fields_counts: Counter[str] = Counter()

    exact_cov = exact_hits = 0
    cand_cov = cand_hits = 0
    multi_cand_cov = multi_cand_hits = 0
    cat_cov = cat_hits = 0
    cat_only_cov = cat_only_hits = 0
    any_cov = 0
    insuff_count = 0
    uncov_count = 0

    for rec in records:
        ev = rec["eval"]
        class_counts[rec["classification"]] += 1
        if rec["classification"] == "unpredictable":
            if ev["unpredictable_kind"] == "insufficient_state":
                insuff_count += 1
                insuff_reasons[rec["subreason"]] += 1
                for mf in rec["prediction"].get("metadata", {}).get("phase4_missing_fields", ()):
                    missing_fields_counts[mf] += 1
            else:
                uncov_count += 1
                uncov_reasons[rec["subreason"]] += 1
        else:
            any_cov += 1

        if ev["exact_hit"] is not None:
            exact_cov += 1
            exact_hits += int(ev["exact_hit"])
        if ev["candidate_set_hit"] is not None:
            cand_cov += 1
            cand_hits += int(ev["candidate_set_hit"])
            if len(rec["prediction"]["candidate_actions"]) > 1:
                multi_cand_cov += 1
                multi_cand_hits += int(ev["candidate_set_hit"])
        if ev["category_hit"] is not None:
            cat_cov += 1
            cat_hits += int(ev["category_hit"])
            if ev["granularity"] == "action_category":
                cat_only_cov += 1
                cat_only_hits += int(ev["category_hit"])

    return {
        "total_actions": total,
        # Explicitly separated prediction difficulty tiers (never mixed!)
        "exact_spell": {
            "covered": exact_cov,
            "hits": exact_hits,
            "coverage_rate": safe_rate(exact_cov, total),
            "covered_accuracy": safe_rate(exact_hits, exact_cov),
            "overall_accuracy": safe_rate(exact_hits, total),
        },
        "candidate_set": {
            "covered": cand_cov,
            "hits": cand_hits,
            "coverage_rate": safe_rate(cand_cov, total),
            "covered_accuracy": safe_rate(cand_hits, cand_cov),
            "overall_accuracy": safe_rate(cand_hits, total),
            "multi_candidate_only_covered": multi_cand_cov,
            "multi_candidate_only_hits": multi_cand_hits,
            "multi_candidate_only_accuracy": safe_rate(multi_cand_hits, multi_cand_cov),
        },
        "action_category": {
            "covered": cat_cov,
            "hits": cat_hits,
            "coverage_rate": safe_rate(cat_cov, total),
            "covered_accuracy": safe_rate(cat_hits, cat_cov),
            "overall_accuracy": safe_rate(cat_hits, total),
            "category_only_covered": cat_only_cov,
            "category_only_hits": cat_only_hits,
            "category_only_accuracy": safe_rate(cat_only_hits, cat_only_cov),
        },
        "coverage_and_gaps": {
            "any_prediction_covered": any_cov,
            "any_prediction_coverage_rate": safe_rate(any_cov, total),
            "insufficient_state_count": insuff_count,
            "insufficient_state_rate": safe_rate(insuff_count, total),
            "theory_uncovered_count": uncov_count,
            "theory_uncovered_rate": safe_rate(uncov_count, total),
            "insufficient_state_breakdown": dict(sorted(insuff_reasons.items())),
            "insufficient_state_missing_fields": dict(sorted(missing_fields_counts.items())),
            "theory_uncovered_breakdown": dict(sorted(uncov_reasons.items())),
        },
        "error_classification": {
            "hit": class_counts["hit"],
            "acceptable_variant": class_counts["acceptable_variant"],
            "category_hit": class_counts["category_hit"],
            "miss": class_counts["miss"],
            "category_miss": class_counts["category_miss"],
            "unpredictable": class_counts["unpredictable"],
        },
    }


def evaluate_cast_aligned(
    timeline: CausalTimeline,
    policy: PolicyProtocol,
    *,
    include_current_cast_energy: bool = True,
    allow_same_ms_dance: bool = True,
) -> dict[str, Any]:
    """Mode A: Cast-Aligned Action Selection verification for one pull."""
    in_pull_core = [
        c
        for c in timeline.casts
        if timeline.start <= c["timestamp"] <= timeline.end and c["abilityGameID"] in CORE_ACTIONS
    ]

    records: list[dict[str, Any]] = []
    by_rule: dict[str, Counter[str]] = defaultdict(Counter)
    by_source: dict[str, Counter[str]] = defaultdict(Counter)
    snapshot_audit: Counter[str] = Counter()
    exemplars: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for cast in in_pull_core:
        t = cast["timestamp"]
        actual_action = cast["abilityGameID"]
        pre_e, pre_e_cap = pre_cast_energy_snapshot(cast)

        state, state_refs, audit_meta = timeline.state_at(
            t,
            mode="cast_aligned",
            cast_order_limit=cast["_order"],
            cast_pre_energy=pre_e,
            cast_pre_energy_cap=pre_e_cap,
            include_current_cast_energy=include_current_cast_energy,
            allow_same_ms_dance=allow_same_ms_dance,
        )
        decision = policy.decide_action(freeze_state(state))
        ev = _classify_mode_a(decision, actual_action, state)

        # Post-hoc snapshot audits (NEVER fed to policy!).
        actual_cp_res = resource_of_type(cast, 4)
        actual_cp = actual_cp_res["amount"] if actual_cp_res else None
        if state["cp"] is None:
            snapshot_audit["cp_unknown"] += 1
        elif actual_cp is not None:
            snapshot_audit["cp_verified"] += 1
            if state["cp"] != actual_cp:
                snapshot_audit["cp_mismatch"] += 1

        e_audit = posthoc_energy_snapshot_audit(cast)
        if e_audit["present"]:
            snapshot_audit["energy_snapshot_present"] += 1
        if e_audit["ge_cost"]:
            snapshot_audit["energy_ge_listed_cost"] += 1
        if e_audit["below_cost"]:
            snapshot_audit["energy_below_listed_cost"] += 1

        if audit_meta["same_ms_cp_gains"] > 0:
            snapshot_audit["same_ms_cp_gains"] += 1
        if audit_meta["same_ms_aura_ties"]:
            snapshot_audit["same_ms_aura_ties"] += 1
        if audit_meta["same_ms_state_tie"]:
            snapshot_audit["same_ms_state_ties"] += 1
        if audit_meta["same_ms_cross_stream_ambiguous"]:
            snapshot_audit["same_ms_cross_stream_ambiguous"] += 1

        rule_key = decision.rule_id or f"<{decision.decision_kind}>"
        for grp, key in ((by_rule, rule_key), (by_source, decision.rule_source)):
            grp[key]["total"] += 1
            grp[key][ev["classification"]] += 1
            if ev["exact_hit"] is not None:
                grp[key]["exact_covered"] += 1
                grp[key]["exact_hit"] += int(ev["exact_hit"])
            if ev["candidate_set_hit"] is not None:
                grp[key]["candidate_covered"] += 1
                grp[key]["candidate_hit"] += int(ev["candidate_set_hit"])
            if ev["category_hit"] is not None:
                grp[key]["category_covered"] += 1
                grp[key]["category_hit"] += int(ev["category_hit"])

        record = {
            "mode": "cast_aligned",
            "timestamp": t,
            "offset_ms": t - timeline.start,
            "input_state": state,
            "state_refs": state_refs,
            "audit_meta": audit_meta,
            "prediction": decision.to_dict(),
            "actual": {
                "action": actual_action,
                "action_name": SPELL_NAMES.get(actual_action),
                "action_category": spell_category(actual_action),
                "ref": cast["ref"],
            },
            "classification": ev["classification"],
            "subreason": ev["subreason"],
            "eval": ev,
        }
        records.append(record)
        if len(exemplars[ev["classification"]]) < 5:
            exemplars[ev["classification"]].append(
                {
                    "offset_ms": record["offset_ms"],
                    "predicted": decision.action,
                    "candidate_actions": list(decision.candidate_actions),
                    "actual": actual_action,
                    "rule_id": decision.rule_id,
                    "subreason": ev["subreason"],
                    "actual_ref": cast["ref"],
                }
            )

    metrics = _summarize_mode_a_records(records)
    clean_records = [r for r in records if not r["audit_meta"]["same_ms_state_tie"]]
    sensitivity_clean = _summarize_mode_a_records(clean_records)

    windows = extract_posthoc_windows(timeline)
    burst = _evaluate_burst_structure(timeline, windows, records)

    def _summarize_group(group_map: dict[str, Counter[str]]) -> dict[str, Any]:
        out = {}
        for key, ctr in sorted(group_map.items()):
            out[key] = {
                "total": ctr["total"],
                "exact_covered": ctr["exact_covered"],
                "exact_hit": ctr["exact_hit"],
                "exact_accuracy": safe_rate(ctr["exact_hit"], ctr["exact_covered"]),
                "candidate_covered": ctr["candidate_covered"],
                "candidate_hit": ctr["candidate_hit"],
                "candidate_accuracy": safe_rate(ctr["candidate_hit"], ctr["candidate_covered"]),
                "category_covered": ctr["category_covered"],
                "category_hit": ctr["category_hit"],
                "category_accuracy": safe_rate(ctr["category_hit"], ctr["category_covered"]),
                "hit": ctr["hit"],
                "acceptable_variant": ctr["acceptable_variant"],
                "miss": ctr["miss"],
                "unpredictable": ctr["unpredictable"],
            }
        return out

    return {
        "mode": "cast_aligned",
        "config": {
            "include_current_cast_energy": include_current_cast_energy,
            "allow_same_ms_dance": allow_same_ms_dance,
        },
        "sample": {
            "code": timeline.sample["code"],
            "fight": timeline.sample["fight"],
            "player": timeline.sample["player"],
            "key": timeline.sample["key"],
            "talents": timeline.talents,
        },
        "metrics": metrics,
        "sensitivity_excluding_same_ms_ties": {
            "excluded_count": len(records) - len(clean_records),
            "remaining_actions": len(clean_records),
            "exact_spell": sensitivity_clean["exact_spell"],
            "candidate_set": sensitivity_clean["candidate_set"],
            "action_category": sensitivity_clean["action_category"],
        },
        "by_rule_id": _summarize_group(by_rule),
        "by_rule_source": _summarize_group(by_source),
        "burst_structure": burst,
        "snapshot_audit": dict(sorted(snapshot_audit.items())),
        "exemplars": dict(exemplars),
        "records": records,
    }


def _generate_causal_tick_schedule(
    timeline: CausalTimeline,
    *,
    step_strategy: str = "gcd-aligned",
    gcd_ms: int = 1000,
    idle_step_ms: int = 1000,
) -> list[int]:
    """Generate decision timestamps using ONLY strictly causal past information.

    Invariant: mutating any event with `timestamp > T` NEVER creates, removes,
    or alters any tick timestamp `<= T`.
    """
    if step_strategy not in ("gcd-aligned", "fixed-grid"):
        raise ValueError(f"Unsupported step_strategy: {step_strategy!r}")

    ticks: list[int] = []
    t = timeline.start
    while t <= timeline.end:
        ticks.append(t)
        if step_strategy == "fixed-grid":
            t += gcd_ms
        else:
            window_casts = timeline.gcd_casts.between(t, t + idle_step_ms)
            if window_casts:
                earliest = window_casts[0]["timestamp"]
                t = max(t + 1, earliest + gcd_ms)
            else:
                t += idle_step_ms
    return ticks


def _assess_mode_b_verifiability(
    state: dict[str, Any],
    decision: Decision,
) -> tuple[str, dict[str, str], list[str]]:
    """Classify a Mode B decision into 4 mutually exclusive verifiability tiers.

    Checks all 6 cast-legality / observability dimensions:
    1. gcd (not_required | inferred_ready | on_gcd | unknown)
    2. energy (not_required | exact_sufficient | exact_insufficient | unobservable_passive_regen)
    3. cooldown_charge (no_cd | nominal_cd_partial | unobservable_charge_or_cdr | not_applicable)
    4. target (self_targeted | recent_hit_proxy | unknown)
    5. auras (observed | unobserved)
    6. downtime (active_window | downtime_unobservable)

    NEVER treats `abstain` or `unresolved` as an active `wait` decision.
    """
    obs = state["observability"]
    downtime_status = "downtime_unobservable" if obs["downtime_unobservable"] else "active_window"
    reasons: list[str] = []

    if decision.decision_kind == "unresolved":
        preconds = {
            "gcd": obs["gcd_state"],
            "energy": "not_applicable",
            "cooldown_charge": "not_applicable",
            "target": obs["target_attackability"],
            "auras": "unobserved" if state["dance"] is None else "observed",
            "downtime": downtime_status,
            "timing_rule": "theory_timing_undefined",
        }
        return "theory_timing_undefined", preconds, ["theory_timing_undefined"]

    if decision.decision_kind == "abstain":
        preconds = {
            "gcd": obs["gcd_state"],
            "energy": "unobservable_passive_regen" if state["energy"] is None else "exact",
            "cooldown_charge": "not_applicable",
            "target": obs["target_attackability"],
            "auras": "unobserved" if state["dance"] is None else "observed",
            "downtime": downtime_status,
            "timing_rule": "abstain_missing_state",
        }
        if downtime_status == "downtime_unobservable":
            reasons.append("downtime_unobservable")
        if not obs["cp_known"]:
            reasons.append("missing_cp_anchor")
        if not obs["target_known"]:
            reasons.append("missing_target_context")
        if state["dance"] is None:
            reasons.append("unobserved_dance_aura")
        if not reasons:
            reasons.append(decision.reason or "policy_abstain")
        return "unverifiable_state", preconds, reasons

    if decision.decision_kind == "wait":
        preconds = {
            "gcd": obs["gcd_state"],
            "energy": "unobservable_passive_regen" if state["energy"] is None else "exact",
            "cooldown_charge": "not_applicable",
            "target": obs["target_attackability"],
            "auras": "unobserved" if state["dance"] is None else "observed",
            "downtime": downtime_status,
            "timing_rule": "explicit_wait_rule",
        }
        if downtime_status == "downtime_unobservable":
            reasons.append("downtime_unobservable")
        if not obs["cp_known"]:
            reasons.append("missing_cp_anchor")
        if state["dance"] is None:
            reasons.append("unobserved_dance_aura")
        if reasons:
            return "unverifiable_state", preconds, reasons
        # Wait motive (pooling vs boss mechanic/movement) is only partially verifiable in WCL.
        return "partially_verifiable", preconds, ["wait_motive_partial_in_wcl", "energy_passive_regen_unobservable"]

    # decision_kind == "cast"
    target_spells = decision.candidate_actions if decision.candidate_actions else ()
    channel = decision.channel

    # 1. GCD check
    if channel == "off_gcd_burst":
        gcd_status = "not_required"
    else:
        gcd_status = obs["gcd_state"]  # "inferred_ready" | "on_gcd" | "unknown"

    # 2. Energy check
    if target_spells:
        max_cost = max(NOMINAL_ENERGY_COST.get(s, 40) for s in target_spells)
    else:
        max_cost = 35  # category-only core cast requires energy in general
    if max_cost == 0:
        energy_status = "not_required"
    elif state["energy"] is not None:
        energy_status = "exact_sufficient" if state["energy"] >= max_cost else "exact_insufficient"
    else:
        energy_status = "unobservable_passive_regen"

    # 3. Cooldown / charge check
    if target_spells:
        cd_classes = {SPELL_COOLDOWN_CLASS.get(s, "unobservable_charge_or_cdr") for s in target_spells}
        if "unobservable_charge_or_cdr" in cd_classes:
            cd_status = "unobservable_charge_or_cdr"
        elif "nominal_cd_partial" in cd_classes:
            cd_status = "nominal_cd_partial"
        else:
            cd_status = "no_cd"
    else:
        cd_status = "no_cd"

    # 4. Target check
    all_self_targeted = bool(target_spells) and all(s in SELF_TARGETED_SPELLS for s in target_spells)
    if all_self_targeted:
        target_status = "self_targeted"
    else:
        target_status = obs["target_attackability"]  # "recent_hit_proxy" | "unknown"

    # 5. Aura check
    auras_status = "unobserved" if state["dance"] is None else "observed"

    preconds = {
        "gcd": gcd_status,
        "energy": energy_status,
        "cooldown_charge": cd_status,
        "target": target_status,
        "auras": auras_status,
        "downtime": downtime_status,
        "timing_rule": "cast_rule",
    }

    # Unverifiable blockers
    if downtime_status == "downtime_unobservable":
        reasons.append("downtime_unobservable")
    if not obs["cp_known"]:
        reasons.append("missing_cp_anchor")
    if auras_status == "unobserved":
        reasons.append("unobserved_dance_aura")
    if target_status == "unknown":
        reasons.append("missing_target_context")
    if cd_status == "unobservable_charge_or_cdr":
        reasons.append("cooldown_charge_unobservable")
    if gcd_status == "on_gcd":
        reasons.append("predicted_while_on_gcd")

    if reasons:
        return "unverifiable_state", preconds, reasons

    # Partial preconditions (honest WCL limits — never promoted to full verifiable_cast!)
    partial_reasons: list[str] = []
    if energy_status == "unobservable_passive_regen":
        partial_reasons.append("energy_passive_regen_unobservable")
    if target_status == "recent_hit_proxy":
        partial_reasons.append("target_attackability_proxy_only")
    if cd_status == "nominal_cd_partial":
        partial_reasons.append("nominal_cd_partial_bound")
    if gcd_status == "unknown":
        partial_reasons.append("gcd_readiness_unknown")
    if decision.granularity != "exact_spell":
        partial_reasons.append(f"non_exact_granularity_{decision.granularity}")

    if partial_reasons:
        return "partially_verifiable", preconds, partial_reasons

    return "verifiable_cast", preconds, ["all_cast_preconditions_verified"]


def _one_to_one_channel_match(
    pred_records: list[dict[str, Any]],
    actual_casts: list[dict[str, Any]],
    *,
    channel: str,
    window_before_ms: int,
    window_after_ms: int,
) -> dict[str, Any]:
    """Strict 1-to-1 event-level matching for one channel (`gcd_core` or `off_gcd_burst`).

    Each actual cast event is matched to AT MOST ONE prediction tick, and each
    prediction tick claims AT MOST ONE actual cast event.
    """
    preds = [
        (idx, rec)
        for idx, rec in enumerate(pred_records)
        if rec["prediction"]["decision_kind"] == "cast" and rec["prediction"]["channel"] == channel
    ]

    # Build candidate edges: (priority_rank, abs_delta, actual_ts, pred_ts, pred_idx, act_idx, kind, delta)
    # Lower priority_rank wins: 0=exact, 1=candidate_set, 2=category, 3=wrong_spell_same_channel.
    edges: list[tuple[int, int, int, int, int, int, str, int]] = []
    # Also track which prediction ticks had ANY matching-spell actual inside their window (for duplicate-claim audit).
    preds_with_eligible_match: set[int] = set()

    for p_idx, rec in preds:
        pt = rec["timestamp"]
        p_action = rec["prediction"]["action"]
        p_cands = set(rec["prediction"]["candidate_actions"])
        p_cat = rec["prediction"]["action_category"]
        p_gran = rec["prediction"]["granularity"]

        for a_idx, act in enumerate(actual_casts):
            delta = act["timestamp"] - pt
            # Half-open upper bound `[pt - window_before_ms, pt + window_after_ms)`
            if not (-window_before_ms <= delta < window_after_ms):
                continue
            a_spell = act["abilityGameID"]
            a_cat = spell_category(a_spell)
            if p_gran == "exact_spell" and a_spell == p_action:
                rank, kind = 0, "exact"
                preds_with_eligible_match.add(p_idx)
            elif p_cands and a_spell in p_cands:
                rank, kind = 1, "candidate_set"
                preds_with_eligible_match.add(p_idx)
            elif p_gran == "action_category" and p_cat is not None and a_cat == p_cat:
                rank, kind = 2, "category"
                preds_with_eligible_match.add(p_idx)
            else:
                rank, kind = 3, "wrong_spell"
            edges.append((rank, abs(delta), act["timestamp"], pt, p_idx, a_idx, kind, delta))

    edges.sort()
    matched_preds: dict[int, tuple[int, str, int]] = {}
    matched_actuals: set[int] = set()

    for _, _, _, _, p_idx, a_idx, kind, delta in edges:
        if p_idx in matched_preds or a_idx in matched_actuals:
            continue
        matched_preds[p_idx] = (a_idx, kind, delta)
        matched_actuals.add(a_idx)

    exact_1to1 = 0
    cand_1to1 = 0
    cat_1to1 = 0
    wrong_1to1 = 0
    unmatched_fp = 0
    dup_on_claimed = 0
    deltas: list[int] = []

    exact_preds = sum(1 for _, r in preds if r["prediction"]["granularity"] == "exact_spell")
    cand_preds = sum(1 for _, r in preds if r["prediction"]["granularity"] in ("exact_spell", "candidate_set"))

    for p_idx, rec in preds:
        if p_idx in matched_preds:
            _, kind, delta = matched_preds[p_idx]
            if kind == "exact":
                exact_1to1 += 1
                cand_1to1 += 1
                cat_1to1 += 1
                deltas.append(delta)
            elif kind == "candidate_set":
                cand_1to1 += 1
                if rec["prediction"]["action_category"] is not None:
                    cat_1to1 += 1
                deltas.append(delta)
            elif kind == "category":
                cat_1to1 += 1
                deltas.append(delta)
            else:
                wrong_1to1 += 1
                if p_idx in preds_with_eligible_match:
                    dup_on_claimed += 1
        else:
            unmatched_fp += 1
            if p_idx in preds_with_eligible_match:
                dup_on_claimed += 1

    unmatched_actuals_fn = len(actual_casts) - len(matched_actuals)
    return {
        "channel": channel,
        "window_rule": f"[t - {window_before_ms}, t + {window_after_ms})",
        "actual_events": len(actual_casts),
        "predicted_cast_ticks": len(preds),
        "exact_spell_predictions": exact_preds,
        "candidate_set_predictions": cand_preds,
        "exact_matched_1to1": exact_1to1,
        "candidate_set_matched_1to1": cand_1to1,
        "category_matched_1to1": cat_1to1,
        "wrong_spell_matched_1to1": wrong_1to1,
        "unmatched_predictions_fp": unmatched_fp,
        "duplicate_prediction_on_already_claimed_event": dup_on_claimed,
        "unmatched_actuals_fn": unmatched_actuals_fn,
        "exact_precision": safe_rate(exact_1to1, exact_preds),
        "exact_recall": safe_rate(exact_1to1, len(actual_casts)),
        "candidate_set_precision": safe_rate(cand_1to1, cand_preds),
        "candidate_set_recall": safe_rate(cand_1to1, len(actual_casts)),
        "timing_delta_ms": quantiles(deltas),
    }


def _match_burst_launches(
    predicted_ticks: list[dict[str, Any]],
    actual_casts: list[dict[str, Any]],
    spell_id: int,
    burst_window_ms: int,
) -> dict[str, Any]:
    """Strict 1-to-1 event-level burst opener matching within [-burst_window_ms, +burst_window_ms)."""
    preds = [
        r
        for r in predicted_ticks
        if r["prediction"]["decision_kind"] == "cast"
        and (
            r["prediction"]["action"] == spell_id
            or (
                r["prediction"].get("metadata", {}).get("phase4_decision_type") == "launch_bundle"
                and spell_id in r["prediction"].get("candidate_actions", ())
            )
        )
    ]
    actuals = [c for c in actual_casts if c["abilityGameID"] == spell_id]

    edges = []
    for p_idx, pred in enumerate(preds):
        pt = pred["timestamp"]
        for a_idx, act in enumerate(actuals):
            delta = act["timestamp"] - pt
            if -burst_window_ms <= delta < burst_window_ms:
                edges.append((abs(delta), act["timestamp"], pt, p_idx, a_idx, delta))
    edges.sort()

    used_p: set[int] = set()
    used_a: set[int] = set()
    matched_deltas: list[int] = []
    for _, _, _, p_idx, a_idx, delta in edges:
        if p_idx in used_p or a_idx in used_a:
            continue
        used_p.add(p_idx)
        used_a.add(a_idx)
        matched_deltas.append(delta)

    tp = len(used_p)
    fp = len(preds) - tp
    fp_unverifiable = sum(
        1
        for idx, pred in enumerate(preds)
        if idx not in used_p and pred["verifiability_tier"] == "unverifiable_state"
    )
    fn = len(actuals) - len(used_a)
    return {
        "spell_id": spell_id,
        "spell_name": SPELL_NAMES.get(spell_id),
        "actual_launches": len(actuals),
        "predicted_launches": len(preds),
        "matched_tp": tp,
        "false_positives": fp,
        "fp_in_unverifiable_state": fp_unverifiable,
        "missed_fn": fn,
        "precision": safe_rate(tp, len(preds)),
        "recall": safe_rate(tp, len(actuals)),
        "timing_delta_ms": quantiles(matched_deltas),
    }


def evaluate_time_stepped(
    timeline: CausalTimeline,
    policy: PolicyProtocol,
    *,
    step_strategy: str = "gcd-aligned",
    gcd_ms: int = 1000,
    idle_step_ms: int = 1000,
    match_window_ms: int = 1000,
    burst_window_ms: int = 2000,
) -> dict[str, Any]:
    """Mode B: Time-Stepped / Timing Verification for one pull."""
    ticks = _generate_causal_tick_schedule(
        timeline,
        step_strategy=step_strategy,
        gcd_ms=gcd_ms,
        idle_step_ms=idle_step_ms,
    )

    # Phase 1: Strictly causal prediction pass (ZERO lookahead).
    causal_decisions: list[dict[str, Any]] = []
    for t in ticks:
        state, state_refs, audit_meta = timeline.state_at(t, mode="time_stepped")
        decision = policy.decide_timing(freeze_state(state))
        causal_decisions.append(
            {
                "mode": "time_stepped",
                "step_strategy": step_strategy,
                "timestamp": t,
                "offset_ms": t - timeline.start,
                "input_state": state,
                "state_refs": state_refs,
                "audit_meta": audit_meta,
                "prediction": decision.to_dict(),
                "_decision": decision,
            }
        )

    # Phase 2: Post-hoc scoring (channel-separated, window-level AND 1-to-1 event-level).
    in_pull_gcd_core = [
        c
        for c in timeline.casts
        if timeline.start <= c["timestamp"] <= timeline.end and c["abilityGameID"] in CORE_ACTIONS
    ]
    in_pull_off_gcd = [
        c
        for c in timeline.casts
        if timeline.start <= c["timestamp"] <= timeline.end and c["abilityGameID"] in OFF_GCD_SPELLS
    ]

    def _new_bucket() -> dict[str, Any]:
        return {
            "counts": Counter(),
            "timing_deltas_ms": [],
            "matched_actual_refs": [],
            "unpredictable_reasons": Counter(),
        }

    buckets = {
        "all_ticks": _new_bucket(),
        **{tier: _new_bucket() for tier in VERIFIABILITY_TIERS},
    }
    precondition_boundaries: Counter[str] = Counter()
    records: list[dict[str, Any]] = []

    for item in causal_decisions:
        t = item["timestamp"]
        state = item["input_state"]
        decision: Decision = item.pop("_decision")

        tier, preconds, tier_reasons = _assess_mode_b_verifiability(state, decision)
        for r in tier_reasons:
            precondition_boundaries[r] += 1

        # Channel-separated post-hoc window `[t, t + match_window_ms)`.
        gcd_window = timeline.core_casts.between(t, t + match_window_ms)
        off_gcd_window = timeline.off_gcd_casts.between(t, t + match_window_ms)

        matched_ref = None
        timing_delta = None
        exact_hit: bool | None = None
        cand_hit: bool | None = None
        cat_hit: bool | None = None

        if decision.decision_kind == "abstain":
            outcome = "abstain_insufficient_state"
            subreason = decision.reason or "insufficient_state"
        elif decision.decision_kind == "unresolved":
            outcome = "unresolved_theory_undefined"
            subreason = decision.reason or "theory_timing_undefined"
        elif decision.decision_kind == "wait":
            # Explicit policy wait: check GCD core channel for action vs wait.
            if not gcd_window:
                outcome = "pred_wait_actual_wait"
                subreason = "wait_confirmed"
            else:
                outcome = "pred_wait_actual_cast"
                subreason = "player_cast_during_predicted_wait"
                matched_ref = gcd_window[0]["ref"]
                timing_delta = gcd_window[0]["timestamp"] - t
        else:
            # decision_kind == "cast": match ONLY against its own channel!
            chan_window = off_gcd_window if decision.channel == "off_gcd_burst" else gcd_window
            gran = decision.granularity

            exact_ev = next((c for c in chan_window if decision.action is not None and c["abilityGameID"] == decision.action), None)
            cand_ev = next((c for c in chan_window if c["abilityGameID"] in decision.candidate_actions), None)
            cat_ev = next(
                (c for c in chan_window if decision.action_category is not None and spell_category(c["abilityGameID"]) == decision.action_category),
                None,
            )

            if gran == "exact_spell":
                exact_hit = exact_ev is not None
                cand_hit = cand_ev is not None
                cat_hit = cat_ev is not None if decision.action_category is not None else None
                if exact_ev is not None:
                    outcome, subreason = "pred_cast_exact_hit", "exact_timing_match"
                    matched_ref, timing_delta = exact_ev["ref"], exact_ev["timestamp"] - t
                elif cand_ev is not None:
                    outcome, subreason = "pred_cast_candidate_hit", "candidate_timing_match"
                    matched_ref, timing_delta = cand_ev["ref"], cand_ev["timestamp"] - t
                elif chan_window:
                    outcome, subreason = "pred_cast_wrong_spell", "different_spell_in_same_channel"
                    matched_ref, timing_delta = chan_window[0]["ref"], chan_window[0]["timestamp"] - t
                else:
                    outcome, subreason = "pred_cast_actual_wait", "no_same_channel_cast_in_window"
            elif gran == "candidate_set":
                cand_hit = cand_ev is not None
                cat_hit = cat_ev is not None if decision.action_category is not None else None
                if cand_ev is not None:
                    outcome, subreason = "pred_cast_candidate_hit", "candidate_set_timing_match"
                    matched_ref, timing_delta = cand_ev["ref"], cand_ev["timestamp"] - t
                elif chan_window:
                    outcome, subreason = "pred_cast_wrong_spell", "outside_candidate_set_in_same_channel"
                    matched_ref, timing_delta = chan_window[0]["ref"], chan_window[0]["timestamp"] - t
                else:
                    outcome, subreason = "pred_cast_actual_wait", "no_same_channel_cast_in_window"
            else:
                # action_category only
                cat_hit = cat_ev is not None
                if cat_ev is not None:
                    outcome, subreason = "pred_cast_category_hit", "action_category_timing_match"
                    matched_ref, timing_delta = cat_ev["ref"], cat_ev["timestamp"] - t
                elif chan_window:
                    outcome, subreason = "pred_cast_wrong_spell", "wrong_category_in_same_channel"
                    matched_ref, timing_delta = chan_window[0]["ref"], chan_window[0]["timestamp"] - t
                else:
                    outcome, subreason = "pred_cast_actual_wait", "no_same_channel_cast_in_window"

        for bname in ("all_ticks", tier):
            b = buckets[bname]
            b["counts"]["total"] += 1
            b["counts"][outcome] += 1
            if exact_hit is not None:
                b["counts"]["exact_covered"] += 1
                b["counts"]["exact_hits"] += int(exact_hit)
            if cand_hit is not None:
                b["counts"]["candidate_covered"] += 1
                b["counts"]["candidate_hits"] += int(cand_hit)
            if cat_hit is not None:
                b["counts"]["category_covered"] += 1
                b["counts"]["category_hits"] += int(cat_hit)
            if outcome in ("abstain_insufficient_state", "unresolved_theory_undefined"):
                b["unpredictable_reasons"][subreason] += 1
            if outcome in ("pred_cast_exact_hit", "pred_cast_candidate_hit", "pred_cast_category_hit") and timing_delta is not None:
                b["timing_deltas_ms"].append(timing_delta)
                if matched_ref is not None:
                    b["matched_actual_refs"].append(matched_ref)

        records.append(
            {
                **item,
                "verifiability_tier": tier,
                "precondition_check": preconds,
                "verifiability_reasons": tier_reasons,
                "actual_window": {
                    "gcd_core": [
                        {
                            "action": c["abilityGameID"],
                            "action_name": SPELL_NAMES.get(c["abilityGameID"]),
                            "timestamp": c["timestamp"],
                            "delta_ms": c["timestamp"] - t,
                            "ref": c["ref"],
                        }
                        for c in gcd_window
                    ],
                    "off_gcd_burst": [
                        {
                            "action": c["abilityGameID"],
                            "action_name": SPELL_NAMES.get(c["abilityGameID"]),
                            "timestamp": c["timestamp"],
                            "delta_ms": c["timestamp"] - t,
                            "ref": c["ref"],
                        }
                        for c in off_gcd_window
                    ],
                },
                "outcome": outcome,
                "subreason": subreason,
                "matched_ref": matched_ref,
                "timing_delta_ms": timing_delta,
            }
        )

    def _finalize_bucket(bucket: dict[str, Any]) -> dict[str, Any]:
        c = bucket["counts"]
        total = c["total"]
        abstain = c["abstain_insufficient_state"]
        unresolved = c["unresolved_theory_undefined"]
        covered = total - abstain - unresolved
        pred_waits = c["pred_wait_actual_wait"] + c["pred_wait_actual_cast"]
        matched_refs = bucket["matched_actual_refs"]
        unique_refs = len(set(matched_refs))
        duplicate_matches = len(matched_refs) - unique_refs
        return {
            "total_ticks": total,
            "covered_ticks": covered,
            "coverage_rate": safe_rate(covered, total),
            "insufficient_state_abstain_ticks": abstain,
            "insufficient_state_rate": safe_rate(abstain, total),
            "theory_undefined_unresolved_ticks": unresolved,
            "theory_undefined_rate": safe_rate(unresolved, total),
            "exact_spell": {
                "covered": c["exact_covered"],
                "hits": c["exact_hits"],
                "covered_accuracy": safe_rate(c["exact_hits"], c["exact_covered"]),
            },
            "candidate_set": {
                "covered": c["candidate_covered"],
                "hits": c["candidate_hits"],
                "covered_accuracy": safe_rate(c["candidate_hits"], c["candidate_covered"]),
            },
            "action_category": {
                "covered": c["category_covered"],
                "hits": c["category_hits"],
                "covered_accuracy": safe_rate(c["category_hits"], c["category_covered"]),
            },
            "explicit_wait": {
                "predicted_waits": pred_waits,
                "confirmed_waits": c["pred_wait_actual_wait"],
                "false_waits_player_cast": c["pred_wait_actual_cast"],
                "wait_hit_rate": safe_rate(c["pred_wait_actual_wait"], pred_waits),
            },
            "outcome_matrix": {
                "pred_cast_exact_hit": c["pred_cast_exact_hit"],
                "pred_cast_candidate_hit": c["pred_cast_candidate_hit"],
                "pred_cast_category_hit": c["pred_cast_category_hit"],
                "pred_cast_wrong_spell": c["pred_cast_wrong_spell"],
                "pred_cast_actual_wait": c["pred_cast_actual_wait"],
                "pred_wait_actual_wait": c["pred_wait_actual_wait"],
                "pred_wait_actual_cast": c["pred_wait_actual_cast"],
                "abstain_insufficient_state": abstain,
                "unresolved_theory_undefined": unresolved,
            },
            "window_overlap_audit": {
                "window_positive_matches": len(matched_refs),
                "unique_actual_casts_matched": unique_refs,
                "duplicate_actual_cast_matches": duplicate_matches,
            },
            "matched_timing_delta_ms": quantiles(bucket["timing_deltas_ms"]),
            "unpredictable_breakdown": dict(sorted(bucket["unpredictable_reasons"].items())),
        }

    # Event-level 1-to-1 matching separated by GCD vs off-GCD channel.
    event_level_1to1 = {
        "gcd_core": _one_to_one_channel_match(
            records,
            in_pull_gcd_core,
            channel="gcd_core",
            window_before_ms=0,
            window_after_ms=match_window_ms,
        ),
        "off_gcd_burst": _one_to_one_channel_match(
            records,
            in_pull_off_gcd,
            channel="off_gcd_burst",
            window_before_ms=burst_window_ms,
            window_after_ms=burst_window_ms,
        ),
    }

    burst_timing = {
        str(spell): _match_burst_launches(records, in_pull_off_gcd, spell, burst_window_ms)
        for spell in (DANCE, BLADES, TRINKET)
    }

    return {
        "mode": "time_stepped",
        "step_strategy": step_strategy,
        "methodology_disclosures": {
            "open_loop_historical_state": True,
            "open_loop_note": (
                "State trajectory is reconstructed from the real player's historical combat log "
                "(teacher-forced / open-loop). Even on fixed-grid ticks, predictions do NOT feed back "
                "into a simulator and do NOT equate to closed-loop autonomous fight control."
            ),
            "tick_schedule_depends_on_past_player_casts": step_strategy == "gcd-aligned",
            "policy_supports_timing_decisions": bool(getattr(policy, "supports_timing_decisions", False)),
        },
        "config": {
            "step_strategy": step_strategy,
            "gcd_ms": gcd_ms,
            "idle_step_ms": idle_step_ms,
            "match_window_ms": match_window_ms,
            "burst_window_ms": burst_window_ms,
        },
        "sample": {
            "code": timeline.sample["code"],
            "fight": timeline.sample["fight"],
            "player": timeline.sample["player"],
            "key": timeline.sample["key"],
            "talents": timeline.talents,
        },
        "window_level": {name: _finalize_bucket(bucket) for name, bucket in buckets.items()},
        "event_level_one_to_one": event_level_1to1,
        "precondition_boundary_counts": dict(sorted(precondition_boundaries.items())),
        "burst_launch_timing": burst_timing,
        "records": records,
    }


def load_round3_baseline() -> dict[str, Any] | None:
    """Read Round 3 validation scorecard (read-only) for comparable baseline reporting."""
    path = DISCOVERY_DIR / "round3-scorecard.json"
    if not path.is_file():
        return None
    data = json.loads(path.read_bytes())
    val = data.get("validation", {}).get("groups", {}).get("all")
    if not val:
        return None
    counts = val.get("counts", {})
    total = val.get("actions", 0)
    new_yes = counts.get("C.new.total.yes", 0)
    new_no = counts.get("C.new.total.no", 0)
    new_cov = new_yes + new_no
    phase_yes = counts.get("A.phase_rule.yes", 0)
    phase_no = counts.get("A.phase_rule.no", 0)
    return {
        "source": paths.display(path),
        "players": val.get("players"),
        "actions": total,
        "wider_rule": {
            "covered": new_cov,
            "coverage_rate": safe_rate(new_cov, total),
            "hits": new_yes,
            "covered_accuracy": safe_rate(new_yes, new_cov),
            "overall_accuracy": safe_rate(new_yes, total),
        },
        "full_cp_phase_rule_category_level": {
            "total": phase_yes + phase_no,
            "hits": phase_yes,
            "accuracy": safe_rate(phase_yes, phase_yes + phase_no),
        },
        "note": "Round 3 used cast-aligned evaluation only (Mode A equivalent); no Mode B time-stepped baseline existed.",
    }


def aggregate_mode_a(per_pull: list[dict[str, Any]]) -> dict[str, Any]:
    total_actions = sum(p["metrics"]["total_actions"] for p in per_pull)
    ex_cov = sum(p["metrics"]["exact_spell"]["covered"] for p in per_pull)
    ex_hits = sum(p["metrics"]["exact_spell"]["hits"] for p in per_pull)
    ca_cov = sum(p["metrics"]["candidate_set"]["covered"] for p in per_pull)
    ca_hits = sum(p["metrics"]["candidate_set"]["hits"] for p in per_pull)
    mc_cov = sum(p["metrics"]["candidate_set"]["multi_candidate_only_covered"] for p in per_pull)
    mc_hits = sum(p["metrics"]["candidate_set"]["multi_candidate_only_hits"] for p in per_pull)
    cat_cov = sum(p["metrics"]["action_category"]["covered"] for p in per_pull)
    cat_hits = sum(p["metrics"]["action_category"]["hits"] for p in per_pull)
    co_cov = sum(p["metrics"]["action_category"]["category_only_covered"] for p in per_pull)
    co_hits = sum(p["metrics"]["action_category"]["category_only_hits"] for p in per_pull)
    any_cov = sum(p["metrics"]["coverage_and_gaps"]["any_prediction_covered"] for p in per_pull)
    insuff_total = sum(p["metrics"]["coverage_and_gaps"]["insufficient_state_count"] for p in per_pull)
    uncov_total = sum(p["metrics"]["coverage_and_gaps"]["theory_uncovered_count"] for p in per_pull)

    err_totals: Counter[str] = Counter()
    insuff_bd: Counter[str] = Counter()
    insuff_mf_bd: Counter[str] = Counter()
    uncov_bd: Counter[str] = Counter()
    by_rule: dict[str, Counter[str]] = defaultdict(Counter)
    by_source: dict[str, Counter[str]] = defaultdict(Counter)
    burst_counts: Counter[str] = Counter()
    burst_role_totals: dict[str, Counter[str]] = defaultdict(Counter)
    snapshot_audit: Counter[str] = Counter()

    per_player_exact_cov = []
    per_player_exact_acc = []
    per_player_cand_acc = []
    per_player_cat_acc = []

    clean_total = clean_ex_cov = clean_ex_hits = 0

    for p in per_pull:
        m = p["metrics"]
        if m["exact_spell"]["coverage_rate"] is not None:
            per_player_exact_cov.append(m["exact_spell"]["coverage_rate"])
        if m["exact_spell"]["covered_accuracy"] is not None:
            per_player_exact_acc.append(m["exact_spell"]["covered_accuracy"])
        if m["candidate_set"]["covered_accuracy"] is not None:
            per_player_cand_acc.append(m["candidate_set"]["covered_accuracy"])
        if m["action_category"]["covered_accuracy"] is not None:
            per_player_cat_acc.append(m["action_category"]["covered_accuracy"])

        err_totals.update(m["error_classification"])
        insuff_bd.update(m["coverage_and_gaps"]["insufficient_state_breakdown"])
        insuff_mf_bd.update(m["coverage_and_gaps"].get("insufficient_state_missing_fields", {}))
        uncov_bd.update(m["coverage_and_gaps"]["theory_uncovered_breakdown"])
        snapshot_audit.update(p["snapshot_audit"])
        burst_counts.update(p["burst_structure"]["counts"])

        sens = p["sensitivity_excluding_same_ms_ties"]
        clean_total += sens["remaining_actions"]
        clean_ex_cov += sens["exact_spell"]["covered"]
        clean_ex_hits += sens["exact_spell"]["hits"]

        for role, stats in p["burst_structure"]["mode_a_by_burst_role"].items():
            for k in ("total", "exact_covered", "exact_hit", "candidate_covered", "candidate_hit", "category_covered", "category_hit", "unpredictable"):
                burst_role_totals[role][k] += stats[k]
        for rule_id, stats in p["by_rule_id"].items():
            for k in ("total", "exact_covered", "exact_hit", "candidate_covered", "candidate_hit", "category_covered", "category_hit", "hit", "acceptable_variant", "miss", "unpredictable"):
                by_rule[rule_id][k] += stats[k]
        for src, stats in p["by_rule_source"].items():
            for k in ("total", "exact_covered", "exact_hit", "candidate_covered", "candidate_hit", "category_covered", "category_hit", "hit", "acceptable_variant", "miss", "unpredictable"):
                by_source[src][k] += stats[k]

    def _finalize_map(mapping: dict[str, Counter[str]]) -> dict[str, Any]:
        out = {}
        for k, ctr in sorted(mapping.items()):
            out[k] = {
                **dict(ctr),
                "exact_accuracy": safe_rate(ctr["exact_hit"], ctr["exact_covered"]),
                "candidate_accuracy": safe_rate(ctr["candidate_hit"], ctr["candidate_covered"]),
                "category_accuracy": safe_rate(ctr["category_hit"], ctr["category_covered"]),
            }
        return out

    return {
        "players": len(per_pull),
        "total_actions": total_actions,
        "exact_spell": {
            "covered": ex_cov,
            "hits": ex_hits,
            "coverage_rate": safe_rate(ex_cov, total_actions),
            "covered_accuracy": safe_rate(ex_hits, ex_cov),
            "overall_accuracy": safe_rate(ex_hits, total_actions),
        },
        "candidate_set": {
            "covered": ca_cov,
            "hits": ca_hits,
            "coverage_rate": safe_rate(ca_cov, total_actions),
            "covered_accuracy": safe_rate(ca_hits, ca_cov),
            "overall_accuracy": safe_rate(ca_hits, total_actions),
            "multi_candidate_only_covered": mc_cov,
            "multi_candidate_only_hits": mc_hits,
            "multi_candidate_only_accuracy": safe_rate(mc_hits, mc_cov),
        },
        "action_category": {
            "covered": cat_cov,
            "hits": cat_hits,
            "coverage_rate": safe_rate(cat_cov, total_actions),
            "covered_accuracy": safe_rate(cat_hits, cat_cov),
            "overall_accuracy": safe_rate(cat_hits, total_actions),
            "category_only_covered": co_cov,
            "category_only_hits": co_hits,
            "category_only_accuracy": safe_rate(co_hits, co_cov),
        },
        "coverage_and_gaps": {
            "any_prediction_covered": any_cov,
            "any_prediction_coverage_rate": safe_rate(any_cov, total_actions),
            "insufficient_state_count": insuff_total,
            "insufficient_state_rate": safe_rate(insuff_total, total_actions),
            "theory_uncovered_count": uncov_total,
            "theory_uncovered_rate": safe_rate(uncov_total, total_actions),
            "insufficient_state_breakdown": dict(sorted(insuff_bd.items())),
            "insufficient_state_missing_fields": dict(sorted(insuff_mf_bd.items())),
            "theory_uncovered_breakdown": dict(sorted(uncov_bd.items())),
        },
        "per_player_distributions": {
            "exact_spell_coverage_rate": quantiles(per_player_exact_cov),
            "exact_spell_covered_accuracy": quantiles(per_player_exact_acc),
            "candidate_set_covered_accuracy": quantiles(per_player_cand_acc),
            "action_category_covered_accuracy": quantiles(per_player_cat_acc),
        },
        "sensitivity_excluding_same_ms_ties": {
            "remaining_actions": clean_total,
            "excluded_actions": total_actions - clean_total,
            "exact_spell_covered": clean_ex_cov,
            "exact_spell_hits": clean_ex_hits,
            "exact_spell_covered_accuracy": safe_rate(clean_ex_hits, clean_ex_cov),
        },
        "error_classification": dict(sorted(err_totals.items())),
        "by_rule_id": _finalize_map(by_rule),
        "by_rule_source": _finalize_map(by_source),
        "burst_structure": {
            "counts": dict(sorted(burst_counts.items())),
            "mode_a_by_burst_role": _finalize_map(burst_role_totals),
        },
        "snapshot_audit": dict(sorted(snapshot_audit.items())),
    }


def aggregate_mode_b(per_pull: list[dict[str, Any]]) -> dict[str, Any]:
    bucket_names = ("all_ticks", *VERIFIABILITY_TIERS)
    agg_window: dict[str, Any] = {}
    for bname in bucket_names:
        mat: Counter[str] = Counter()
        unpred: Counter[str] = Counter()
        total = covered = abstain = unresolved = 0
        ex_cov = ex_hits = ca_cov = ca_hits = cat_cov = cat_hits = 0
        w_pos = w_uniq = w_dup = 0
        for p in per_pull:
            bm = p["window_level"][bname]
            total += bm["total_ticks"]
            covered += bm["covered_ticks"]
            abstain += bm["insufficient_state_abstain_ticks"]
            unresolved += bm["theory_undefined_unresolved_ticks"]
            ex_cov += bm["exact_spell"]["covered"]
            ex_hits += bm["exact_spell"]["hits"]
            ca_cov += bm["candidate_set"]["covered"]
            ca_hits += bm["candidate_set"]["hits"]
            cat_cov += bm["action_category"]["covered"]
            cat_hits += bm["action_category"]["hits"]
            w_pos += bm["window_overlap_audit"]["window_positive_matches"]
            w_uniq += bm["window_overlap_audit"]["unique_actual_casts_matched"]
            w_dup += bm["window_overlap_audit"]["duplicate_actual_cast_matches"]
            mat.update(bm["outcome_matrix"])
            unpred.update(bm["unpredictable_breakdown"])
        pred_waits = mat["pred_wait_actual_wait"] + mat["pred_wait_actual_cast"]
        agg_window[bname] = {
            "total_ticks": total,
            "covered_ticks": covered,
            "coverage_rate": safe_rate(covered, total),
            "insufficient_state_abstain_ticks": abstain,
            "insufficient_state_rate": safe_rate(abstain, total),
            "theory_undefined_unresolved_ticks": unresolved,
            "theory_undefined_rate": safe_rate(unresolved, total),
            "exact_spell": {"covered": ex_cov, "hits": ex_hits, "covered_accuracy": safe_rate(ex_hits, ex_cov)},
            "candidate_set": {"covered": ca_cov, "hits": ca_hits, "covered_accuracy": safe_rate(ca_hits, ca_cov)},
            "action_category": {"covered": cat_cov, "hits": cat_hits, "covered_accuracy": safe_rate(cat_hits, cat_cov)},
            "explicit_wait": {
                "predicted_waits": pred_waits,
                "confirmed_waits": mat["pred_wait_actual_wait"],
                "false_waits_player_cast": mat["pred_wait_actual_cast"],
                "wait_hit_rate": safe_rate(mat["pred_wait_actual_wait"], pred_waits),
            },
            "outcome_matrix": dict(sorted(mat.items())),
            "window_overlap_audit": {
                "window_positive_matches": w_pos,
                "unique_actual_casts_matched": w_uniq,
                "duplicate_actual_cast_matches": w_dup,
            },
            "unpredictable_breakdown": dict(sorted(unpred.items())),
        }

    # Aggregate 1-to-1 event-level matching by channel.
    agg_1to1: dict[str, Any] = {}
    for chan in ("gcd_core", "off_gcd_burst"):
        ctr: Counter[str] = Counter()
        for p in per_pull:
            em = p["event_level_one_to_one"][chan]
            for field in (
                "actual_events",
                "predicted_cast_ticks",
                "exact_spell_predictions",
                "candidate_set_predictions",
                "exact_matched_1to1",
                "candidate_set_matched_1to1",
                "category_matched_1to1",
                "wrong_spell_matched_1to1",
                "unmatched_predictions_fp",
                "duplicate_prediction_on_already_claimed_event",
                "unmatched_actuals_fn",
            ):
                ctr[field] += em[field]
        agg_1to1[chan] = {
            **dict(ctr),
            "exact_precision": safe_rate(ctr["exact_matched_1to1"], ctr["exact_spell_predictions"]),
            "exact_recall": safe_rate(ctr["exact_matched_1to1"], ctr["actual_events"]),
            "candidate_set_precision": safe_rate(ctr["candidate_set_matched_1to1"], ctr["candidate_set_predictions"]),
            "candidate_set_recall": safe_rate(ctr["candidate_set_matched_1to1"], ctr["actual_events"]),
        }

    boundary_totals: Counter[str] = Counter()
    burst_agg: dict[str, Counter[str]] = defaultdict(Counter)
    for p in per_pull:
        boundary_totals.update(p["precondition_boundary_counts"])
        for spell_key, stats in p["burst_launch_timing"].items():
            for field in ("actual_launches", "predicted_launches", "matched_tp", "false_positives", "fp_in_unverifiable_state", "missed_fn"):
                burst_agg[spell_key][field] += stats[field]

    burst_summary = {}
    for spell_key, ctr in sorted(burst_agg.items()):
        burst_summary[spell_key] = {
            "spell_name": SPELL_NAMES.get(int(spell_key)),
            **dict(ctr),
            "precision": safe_rate(ctr["matched_tp"], ctr["predicted_launches"]),
            "recall": safe_rate(ctr["matched_tp"], ctr["actual_launches"]),
        }

    disclosures = per_pull[0]["methodology_disclosures"] if per_pull else {}
    return {
        "players": len(per_pull),
        "methodology_disclosures": disclosures,
        "window_level": agg_window,
        "event_level_one_to_one": agg_1to1,
        "precondition_boundary_counts": dict(sorted(boundary_totals.items())),
        "burst_launch_timing": burst_summary,
    }


def load_samples_from_manifest(manifest_path: Path) -> list[dict[str, Any]]:
    payload = json.loads(manifest_path.read_bytes())
    if isinstance(payload, list):
        return [row for row in payload if "excluded" not in row]
    if isinstance(payload, dict) and "samples" in payload:
        return payload["samples"]
    raise ValueError(f"Unrecognized manifest format in {manifest_path}")


def run_replay(
    samples: list[dict[str, Any]],
    raw_root: Path,
    policy: PolicyProtocol,
    *,
    mode: str = "both",
    probes_root: Path | None = None,
    step_strategy: str = "both",
    gcd_ms: int = 1000,
    idle_step_ms: int = 1000,
    match_window_ms: int = 1000,
    burst_window_ms: int = 2000,
    include_current_cast_energy: bool = True,
    allow_same_ms_dance: bool = True,
    out_dir: Path | None = None,
    save_traces: bool = False,
) -> dict[str, Any]:
    """Run Mode A, Mode B, or both on a list of samples and build an auditable scorecard."""
    strategies = ("gcd-aligned", "fixed-grid") if step_strategy == "both" else (step_strategy,)
    mode_a_pulls: list[dict[str, Any]] = []
    mode_b_by_strategy: dict[str, list[dict[str, Any]]] = {s: [] for s in strategies}
    input_sha256: dict[str, dict[str, str]] = {}

    if save_traces and out_dir is not None:
        (out_dir / "traces").mkdir(parents=True, exist_ok=True)

    for sample in samples:
        timeline = CausalTimeline.from_cache(sample, raw_root, probes_root=probes_root)
        sample_key = f"{sample['code']}-{sample['fight']}"
        input_sha256[sample_key] = timeline.receipts

        if mode in ("cast-aligned", "both"):
            res_a = evaluate_cast_aligned(
                timeline,
                policy,
                include_current_cast_energy=include_current_cast_energy,
                allow_same_ms_dance=allow_same_ms_dance,
            )
            records_a = res_a.pop("records")
            if save_traces and out_dir is not None:
                paths.write_json(out_dir / "traces" / f"{sample_key}-modeA.json", records_a)
            mode_a_pulls.append(res_a)

        if mode in ("time-stepped", "both"):
            for strat in strategies:
                res_b = evaluate_time_stepped(
                    timeline,
                    policy,
                    step_strategy=strat,
                    gcd_ms=gcd_ms,
                    idle_step_ms=idle_step_ms,
                    match_window_ms=match_window_ms,
                    burst_window_ms=burst_window_ms,
                )
                records_b = res_b.pop("records")
                if save_traces and out_dir is not None:
                    paths.write_json(out_dir / "traces" / f"{sample_key}-modeB-{strat}.json", records_b)
                mode_b_by_strategy[strat].append(res_b)

    scorecard: dict[str, Any] = {
        "schema_version": 2,
        "policy_name": policy.name,
        "policy_metadata": getattr(policy, "policy_metadata", {}),
        "mode_requested": mode,
        "sample_count": len(samples),
        "round3_baseline": load_round3_baseline(),
        "input_sha256": input_sha256,
    }
    if mode in ("cast-aligned", "both"):
        scorecard["mode_a_cast_aligned"] = {
            "description": "Cast-Aligned Action Selection (real player cast timestamps; causal pre-cast state; separated metric difficulty tiers)",
            "summary": aggregate_mode_a(mode_a_pulls),
            "players": mode_a_pulls,
        }
    if mode in ("time-stepped", "both"):
        scorecard["mode_b_time_stepped"] = {
            "description": (
                "Time-Stepped / Timing Verification (open-loop historical-state replay; "
                "window-level + 1-to-1 event-level channel-separated matching; 4-tier verifiability split)"
            ),
            "independent_fixed_grid_control_included": "fixed-grid" in strategies,
            "strategies": {
                strat: {
                    "summary": aggregate_mode_b(pulls),
                    "players": pulls,
                }
                for strat, pulls in mode_b_by_strategy.items()
            },
        }
    return scorecard


def _resolve_policy(
    name: str,
    *,
    include_hypotheses: bool = False,
    enable_rules: list[str] | None = None,
    disable_rules: list[str] | None = None,
) -> PolicyProtocol:
    if name == "mock":
        return MockStage5APolicy()
    if name == "phase4":
        return build_phase4_policy_adapter(
            include_hypotheses=include_hypotheses,
            enable_rules=enable_rules,
            disable_rules=disable_rules,
            require_frozen=True,
        )
    raise ValueError(f"Unknown policy: {name!r}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("cast-aligned", "time-stepped", "both"), default="both")
    parser.add_argument("--manifest", default=paths.display(DEFAULT_MANIFEST))
    parser.add_argument("--raw-root", default=paths.display(DEFAULT_RAW_ROOT))
    parser.add_argument("--probes-root", default=paths.display(DEFAULT_PROBES_ROOT))
    parser.add_argument("--policy", choices=("mock", "phase4"), default="phase4")
    parser.add_argument("--include-hypotheses", action="store_true", help="Independent sensitivity ONLY: enable Phase 4 unverified_hypothesis rules")
    parser.add_argument("--enable-rule", action="append", default=[], help="Independent sensitivity ONLY: enable specific Phase 4 rule_id")
    parser.add_argument("--disable-rule", action="append", default=[], help="Independent sensitivity ONLY: disable specific Phase 4 rule_id")
    parser.add_argument("--step-strategy", choices=("gcd-aligned", "fixed-grid", "both"), default="both")
    parser.add_argument("--gcd-ms", type=int, default=1000)
    parser.add_argument("--idle-step-ms", type=int, default=1000)
    parser.add_argument("--match-window-ms", type=int, default=1000)
    parser.add_argument("--burst-window-ms", type=int, default=2000)
    parser.add_argument("--strict-no-current-cast-energy", action="store_true")
    parser.add_argument("--no-same-ms-dance", action="store_true")
    parser.add_argument("--out-dir", default=paths.display(OUTPUT / "dev-run"))
    parser.add_argument("--save-traces", action="store_true")
    parser.add_argument("--limit", type=int, default=None, help="optional max sample count for dev smoke tests")
    args = parser.parse_args()

    manifest_path = paths.resolve(args.manifest)
    if args.policy == "mock" and manifest_path.resolve() == DEFAULT_MANIFEST.resolve():
        raise SystemExit(
            "Refusing to run Stage 5A mock policy against frozen Stage 5B holdout-manifest.json. "
            "Use historical samples (e.g., research/rotation-discovery/round3-validation.json) for Stage 5A dev testing."
        )

    samples = load_samples_from_manifest(manifest_path)
    if args.limit is not None:
        samples = samples[: args.limit]
    raw_root = paths.resolve(args.raw_root)
    probes_root = paths.resolve(args.probes_root)
    out_dir = paths.resolve(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    policy = _resolve_policy(
        args.policy,
        include_hypotheses=args.include_hypotheses,
        enable_rules=args.enable_rule,
        disable_rules=args.disable_rule,
    )
    scorecard = run_replay(
        samples,
        raw_root,
        policy,
        mode=args.mode,
        probes_root=probes_root,
        step_strategy=args.step_strategy,
        gcd_ms=args.gcd_ms,
        idle_step_ms=args.idle_step_ms,
        match_window_ms=args.match_window_ms,
        burst_window_ms=args.burst_window_ms,
        include_current_cast_energy=not args.strict_no_current_cast_energy,
        allow_same_ms_dance=not args.no_same_ms_dance,
        out_dir=out_dir,
        save_traces=args.save_traces,
    )
    scorecard["manifest"] = {
        "path": paths.display(manifest_path),
        "sha256": sha256(manifest_path.read_bytes()).hexdigest(),
    }
    out_file = out_dir / "scorecard.json"
    paths.write_json(out_file, scorecard)

    print(f"Wrote {paths.display(out_file)} ({len(samples)} samples, policy={policy.name}, mode={args.mode})")
    if "mode_a_cast_aligned" in scorecard:
        sa = scorecard["mode_a_cast_aligned"]["summary"]
        print(
            f"  Mode A: actions={sa['total_actions']}, "
            f"exact={sa['exact_spell']['covered_accuracy']} (cov={sa['exact_spell']['coverage_rate']}), "
            f"cand={sa['candidate_set']['covered_accuracy']}, "
            f"cat={sa['action_category']['covered_accuracy']}, "
            f"insuff_state={sa['coverage_and_gaps']['insufficient_state_rate']}, "
            f"theory_uncov={sa['coverage_and_gaps']['theory_uncovered_rate']}"
        )
    if "mode_b_time_stepped" in scorecard:
        for strat, block in scorecard["mode_b_time_stepped"]["strategies"].items():
            wl = block["summary"]["window_level"]
            ev1 = block["summary"]["event_level_one_to_one"]["gcd_core"]
            print(
                f"  Mode B [{strat}]: ticks={wl['all_ticks']['total_ticks']} "
                f"(verif={wl['verifiable_cast']['total_ticks']}, partial={wl['partially_verifiable']['total_ticks']}, "
                f"unverif={wl['unverifiable_state']['total_ticks']}, undef={wl['theory_timing_undefined']['total_ticks']}), "
                f"win_dup={wl['all_ticks']['window_overlap_audit']['duplicate_actual_cast_matches']}, "
                f"1to1_gcd_exact_P={ev1['exact_precision']}/R={ev1['exact_recall']}"
            )


if __name__ == "__main__":
    main()
