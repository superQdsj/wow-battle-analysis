"""Dual-mode causal combat log replay and verification engine.

Strictly separates two verification modes:
- Mode A (`cast-aligned`): Cast-Aligned Action Selection. Given the strictly
  causal pre-cast state at each real core action timestamp, predict the skill
  and compare against the actual cast.
- Mode B (`time-stepped`): Time-Stepped / Timing Verification. Advance a
  strictly causal clock across the pull, deciding at each tick whether to cast
  (core skill or burst opener), wait/pool, or abstain, and evaluate against
  actual cast timing, wait windows, burst launch windows, and explicit WCL
  observability boundaries.

Never conflates Mode A results with Mode B results.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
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
    pre_cast_energy_snapshot,
    resource_of_type,
)
from leakage import freeze_state
from policy_adapter import (
    Decision,
    MockStage5APolicy,
    PolicyProtocol,
    SPELL_NAMES,
)

PROJECT = paths.REPO_ROOT / "research" / "rotation-replay"
DISCOVERY_DIR = paths.REPO_ROOT / "research" / "rotation-discovery"
OUTPUT = paths.REPO_ROOT / "results" / "rotation-replay"
DEFAULT_MANIFEST = PROJECT / "holdout-manifest.json"
DEFAULT_RAW_ROOT = OUTPUT / "raw"
DEFAULT_PROBES_ROOT = OUTPUT / "probes"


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


def _unpredictable_subreason(state: dict[str, Any], decision: Decision) -> str:
    if state["cp"] is None:
        return "missing_cp_anchor"
    if state.get("observability", {}).get("downtime_unobservable"):
        return "downtime_unobservable"
    if state["target_context"] == "unknown":
        return "missing_target_context"
    if state["dance"] is None or state["art"] is None or state["edge"] is None:
        return "missing_aura_state"
    return decision.reason or "rule_uncovered"


def _classify_mode_a(decision: Decision, actual_action: int, state: dict[str, Any]) -> tuple[str, str]:
    if decision.decision_kind != "cast":
        return "unpredictable", _unpredictable_subreason(state, decision)
    if decision.action == actual_action:
        return "hit", "exact_match"
    if actual_action in decision.alternatives:
        return "acceptable_variant", "alternative_match"
    return "miss", "conflict_or_alternative_play"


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

    # Also cross-tabulate Mode A policy accuracy by burst role.
    role_by_ref = _burst_role_lookup(windows)
    by_burst_role: dict[str, Counter[str]] = defaultdict(Counter)
    for rec in mode_a_records:
        role = role_by_ref.get(rec["actual"]["ref"], "outside-dance")
        by_burst_role[role]["total"] += 1
        by_burst_role[role][rec["classification"]] += 1

    role_summary = {}
    for role, ctr in sorted(by_burst_role.items()):
        total = ctr["total"]
        covered = ctr["hit"] + ctr["acceptable_variant"] + ctr["miss"]
        role_summary[role] = {
            "total": total,
            "covered": covered,
            "coverage_rate": safe_rate(covered, total),
            "hit": ctr["hit"],
            "acceptable_variant": ctr["acceptable_variant"],
            "miss": ctr["miss"],
            "unpredictable": ctr["unpredictable"],
            "covered_accuracy": safe_rate(ctr["hit"], covered),
            "overall_accuracy": safe_rate(ctr["hit"], total),
        }

    return {
        "counts": dict(sorted(counts.items())),
        "distributions": {k: quantiles(v) for k, v in sorted(distributions.items())},
        "examples": examples,
        "mode_a_by_burst_role": role_summary,
        "window_audit": windows["audit"],
    }


def evaluate_cast_aligned(
    timeline: CausalTimeline,
    policy: PolicyProtocol,
) -> dict[str, Any]:
    """Mode A: Cast-Aligned Action Selection verification for one pull."""
    in_pull_core = [
        c
        for c in timeline.casts
        if timeline.start <= c["timestamp"] <= timeline.end and c["abilityGameID"] in CORE_ACTIONS
    ]

    records: list[dict[str, Any]] = []
    class_counts: Counter[str] = Counter()
    unpredictable_reasons: Counter[str] = Counter()
    by_rule: dict[str, Counter[str]] = defaultdict(Counter)
    by_source: dict[str, Counter[str]] = defaultdict(Counter)
    cp_audit: Counter[str] = Counter()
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
        )
        decision = policy.decide_action(freeze_state(state))
        classification, subreason = _classify_mode_a(decision, actual_action, state)

        # Post-hoc CP ledger verification against spender's own snapshot (NEVER fed to policy!).
        actual_cp_res = resource_of_type(cast, 4)
        actual_cp = actual_cp_res["amount"] if actual_cp_res else None
        if state["cp"] is None:
            cp_audit["cp_unknown"] += 1
        elif actual_cp is not None:
            cp_audit["cp_verified"] += 1
            if state["cp"] != actual_cp:
                cp_audit["cp_mismatch"] += 1
        if audit_meta["same_ms_cp_gains"] > 0:
            cp_audit["same_ms_cp_gains"] += 1
        if audit_meta["same_ms_aura_ties"]:
            cp_audit["same_ms_aura_ties"] += 1

        class_counts[classification] += 1
        if classification == "unpredictable":
            unpredictable_reasons[subreason] += 1

        rule_key = decision.rule_id or "<uncovered>"
        by_rule[rule_key]["total"] += 1
        by_rule[rule_key][classification] += 1
        by_source[decision.rule_source]["total"] += 1
        by_source[decision.rule_source][classification] += 1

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
                "ref": cast["ref"],
            },
            "classification": classification,
            "subreason": subreason,
        }
        records.append(record)
        if len(exemplars[classification]) < 5:
            exemplars[classification].append(
                {
                    "offset_ms": record["offset_ms"],
                    "predicted": decision.action,
                    "actual": actual_action,
                    "rule_id": decision.rule_id,
                    "subreason": subreason,
                    "actual_ref": cast["ref"],
                }
            )

    total = len(records)
    hits = class_counts["hit"]
    variants = class_counts["acceptable_variant"]
    misses = class_counts["miss"]
    unpredictable = class_counts["unpredictable"]
    covered = hits + variants + misses

    windows = extract_posthoc_windows(timeline)
    burst = _evaluate_burst_structure(timeline, windows, records)

    def _summarize_group(group_map: dict[str, Counter[str]]) -> dict[str, Any]:
        out = {}
        for key, ctr in sorted(group_map.items()):
            tot = ctr["total"]
            cov = ctr["hit"] + ctr["acceptable_variant"] + ctr["miss"]
            out[key] = {
                "total": tot,
                "covered": cov,
                "hit": ctr["hit"],
                "acceptable_variant": ctr["acceptable_variant"],
                "miss": ctr["miss"],
                "unpredictable": ctr["unpredictable"],
                "covered_accuracy": safe_rate(ctr["hit"], cov),
                "covered_accuracy_with_variants": safe_rate(ctr["hit"] + ctr["acceptable_variant"], cov),
            }
        return out

    return {
        "mode": "cast_aligned",
        "sample": {
            "code": timeline.sample["code"],
            "fight": timeline.sample["fight"],
            "player": timeline.sample["player"],
            "key": timeline.sample["key"],
            "talents": timeline.talents,
        },
        "metrics": {
            "total_actions": total,
            "covered_actions": covered,
            "coverage_rate": safe_rate(covered, total),
            "covered_hits": hits,
            "covered_hits_including_variants": hits + variants,
            "covered_accuracy": safe_rate(hits, covered),
            "covered_accuracy_with_variants": safe_rate(hits + variants, covered),
            "overall_accuracy": safe_rate(hits, total),
            "overall_accuracy_with_variants": safe_rate(hits + variants, total),
            "error_classification": {
                "hit": hits,
                "acceptable_variant": variants,
                "miss": misses,
                "unpredictable": unpredictable,
                "unpredictable_breakdown": dict(sorted(unpredictable_reasons.items())),
            },
        },
        "by_rule_id": _summarize_group(by_rule),
        "by_rule_source": _summarize_group(by_source),
        "burst_structure": burst,
        "cp_audit": dict(sorted(cp_audit.items())),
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
            # Look only within [t, t + idle_step_ms) for the earliest GCD cast.
            # Notice: any resulting next tick `t_next` is strictly > every event
            # that influenced `t_next`, so events > T never alter ticks <= T.
            window_casts = timeline.gcd_casts.between(t, t + idle_step_ms)
            if window_casts:
                earliest = window_casts[0]["timestamp"]
                t = max(t + 1, earliest + gcd_ms)
            else:
                t += idle_step_ms
    return ticks


def _match_burst_launches(
    predicted_ticks: list[dict[str, Any]],
    actual_casts: list[dict[str, Any]],
    spell_id: int,
    burst_window_ms: int,
) -> dict[str, Any]:
    preds = [r for r in predicted_ticks if r["prediction"]["decision_kind"] == "cast" and r["prediction"]["action"] == spell_id]
    actuals = [c for c in actual_casts if c["abilityGameID"] == spell_id]

    used_actuals: set[int] = set()
    matched_deltas: list[int] = []
    tp = 0
    fp = 0
    fp_charge_unobservable = 0

    for pred in preds:
        pt = pred["timestamp"]
        best_idx = None
        best_abs = burst_window_ms + 1
        for idx, act in enumerate(actuals):
            if idx in used_actuals:
                continue
            dist = abs(act["timestamp"] - pt)
            if dist <= burst_window_ms and dist < best_abs:
                best_abs = dist
                best_idx = idx
        if best_idx is not None:
            used_actuals.add(best_idx)
            tp += 1
            matched_deltas.append(actuals[best_idx]["timestamp"] - pt)
        else:
            fp += 1
            obs = pred["input_state"]["observability"]
            if spell_id == DANCE and not obs["dance_charge_exact"]:
                fp_charge_unobservable += 1

    fn = len(actuals) - len(used_actuals)
    return {
        "spell_id": spell_id,
        "spell_name": SPELL_NAMES.get(spell_id),
        "actual_launches": len(actuals),
        "predicted_launches": len(preds),
        "matched_tp": tp,
        "false_positives": fp,
        "fp_charge_or_cd_unobservable": fp_charge_unobservable,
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
                "timestamp": t,
                "offset_ms": t - timeline.start,
                "input_state": state,
                "state_refs": state_refs,
                "audit_meta": audit_meta,
                "prediction": decision.to_dict(),
                "_decision": decision,
            }
        )

    # Phase 2: Post-hoc scoring against actual cast timeline (strictly after predictions).
    watched_casts = [
        c
        for c in timeline.casts
        if timeline.start <= c["timestamp"] <= timeline.end
        and c["abilityGameID"] in (CORE_ACTIONS | BURST_OPENERS)
    ]
    watched_by_t = timeline.cast_series

    def _new_bucket() -> dict[str, Any]:
        return {"counts": Counter(), "timing_deltas_ms": [], "unpredictable_reasons": Counter()}

    buckets = {
        "all_ticks": _new_bucket(),
        "verifiable_subset": _new_bucket(),
        "observability_bounded_subset": _new_bucket(),
    }
    boundary_causes: Counter[str] = Counter()
    records: list[dict[str, Any]] = []

    for item in causal_decisions:
        t = item["timestamp"]
        state = item["input_state"]
        decision: Decision = item.pop("_decision")
        obs = state["observability"]

        # Identify observability boundaries on this tick.
        tick_boundaries: list[str] = []
        if obs["downtime_unobservable"]:
            tick_boundaries.append("downtime_unobservable")
        if not obs["cp_known"]:
            tick_boundaries.append("missing_cp_anchor")
        if not obs["target_known"]:
            tick_boundaries.append("missing_target_context")
        if decision.decision_kind == "cast" and decision.action in (DANCE, SECRET):
            tick_boundaries.append("charge_or_haste_cd_unobservable")
        for b in tick_boundaries:
            boundary_causes[b] += 1
        is_verifiable = (
            obs["cp_known"]
            and obs["target_known"]
            and not obs["downtime_unobservable"]
        )

        # Post-hoc window [t, t + match_window_ms) of actual watched casts.
        window_events = [
            c
            for c in watched_by_t.between(t, t + match_window_ms)
            if c["abilityGameID"] in (CORE_ACTIONS | BURST_OPENERS)
        ]

        matched_ref = None
        timing_delta = None
        if decision.decision_kind == "uncovered":
            outcome = "unpredictable"
            subreason = _unpredictable_subreason(state, decision)
        elif decision.decision_kind == "wait":
            if not window_events:
                outcome = "pred_wait_actual_wait"
                subreason = "wait_confirmed"
            else:
                outcome = "pred_wait_actual_cast"
                subreason = "player_acted_during_predicted_wait"
                matched_ref = window_events[0]["ref"]
                timing_delta = window_events[0]["timestamp"] - t
        else:
            # decision_kind == "cast"
            exact = next((c for c in window_events if c["abilityGameID"] == decision.action), None)
            alt = next((c for c in window_events if c["abilityGameID"] in decision.alternatives), None)
            if exact is not None:
                outcome = "pred_cast_hit"
                subreason = "exact_timing_match"
                matched_ref = exact["ref"]
                timing_delta = exact["timestamp"] - t
            elif alt is not None:
                outcome = "pred_cast_acceptable_variant"
                subreason = "alternative_timing_match"
                matched_ref = alt["ref"]
                timing_delta = alt["timestamp"] - t
            elif window_events:
                outcome = "pred_cast_wrong_spell"
                subreason = "different_spell_cast_in_window"
                matched_ref = window_events[0]["ref"]
                timing_delta = window_events[0]["timestamp"] - t
            else:
                outcome = "pred_cast_actual_wait"
                subreason = "no_cast_in_window"

        target_buckets = ["all_ticks", "verifiable_subset" if is_verifiable else "observability_bounded_subset"]
        for bname in target_buckets:
            buckets[bname]["counts"][outcome] += 1
            buckets[bname]["counts"]["total"] += 1
            if outcome == "unpredictable":
                buckets[bname]["unpredictable_reasons"][subreason] += 1
            if outcome in ("pred_cast_hit", "pred_cast_acceptable_variant") and timing_delta is not None:
                buckets[bname]["timing_deltas_ms"].append(timing_delta)

        records.append(
            {
                **item,
                "verifiable": is_verifiable,
                "observability_boundaries": tick_boundaries,
                "actual_window": [
                    {
                        "action": c["abilityGameID"],
                        "action_name": SPELL_NAMES.get(c["abilityGameID"]),
                        "timestamp": c["timestamp"],
                        "delta_ms": c["timestamp"] - t,
                        "ref": c["ref"],
                    }
                    for c in window_events
                ],
                "outcome": outcome,
                "subreason": subreason,
                "matched_ref": matched_ref,
                "timing_delta_ms": timing_delta,
            }
        )

    def _finalize_bucket(bucket: dict[str, Any]) -> dict[str, Any]:
        c = bucket["counts"]
        total = c["total"]
        covered = total - c["unpredictable"]
        exact_hits = c["pred_cast_hit"] + c["pred_wait_actual_wait"]
        hits_with_variants = exact_hits + c["pred_cast_acceptable_variant"]
        pred_casts = (
            c["pred_cast_hit"]
            + c["pred_cast_acceptable_variant"]
            + c["pred_cast_wrong_spell"]
            + c["pred_cast_actual_wait"]
        )
        pred_waits = c["pred_wait_actual_wait"] + c["pred_wait_actual_cast"]
        return {
            "total_ticks": total,
            "covered_ticks": covered,
            "coverage_rate": safe_rate(covered, total),
            "covered_timing_accuracy": safe_rate(exact_hits, covered),
            "covered_timing_accuracy_with_variants": safe_rate(hits_with_variants, covered),
            "overall_timing_accuracy": safe_rate(exact_hits, total),
            "cast_vs_wait_matrix": {
                "pred_cast_hit": c["pred_cast_hit"],
                "pred_cast_acceptable_variant": c["pred_cast_acceptable_variant"],
                "pred_cast_wrong_spell": c["pred_cast_wrong_spell"],
                "pred_cast_actual_wait": c["pred_cast_actual_wait"],
                "pred_wait_actual_wait": c["pred_wait_actual_wait"],
                "pred_wait_actual_cast": c["pred_wait_actual_cast"],
                "unpredictable": c["unpredictable"],
            },
            "pred_cast_total": pred_casts,
            "pred_cast_hit_rate": safe_rate(c["pred_cast_hit"], pred_casts),
            "pred_wait_total": pred_waits,
            "pred_wait_hit_rate": safe_rate(c["pred_wait_actual_wait"], pred_waits),
            "matched_timing_delta_ms": quantiles(bucket["timing_deltas_ms"]),
            "unpredictable_breakdown": dict(sorted(bucket["unpredictable_reasons"].items())),
        }

    burst_timing = {
        str(spell): _match_burst_launches(records, watched_casts, spell, burst_window_ms)
        for spell in (DANCE, BLADES, TRINKET)
    }

    return {
        "mode": "time_stepped",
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
        "metrics": {name: _finalize_bucket(bucket) for name, bucket in buckets.items()},
        "observability_boundary_counts": dict(sorted(boundary_causes.items())),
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
        "full_cp_phase_rule": {
            "total": phase_yes + phase_no,
            "hits": phase_yes,
            "accuracy": safe_rate(phase_yes, phase_yes + phase_no),
        },
        "note": "Round 3 used cast-aligned evaluation only (Mode A equivalent); no Mode B time-stepped baseline existed.",
    }


def aggregate_mode_a(per_pull: list[dict[str, Any]]) -> dict[str, Any]:
    total_actions = sum(p["metrics"]["total_actions"] for p in per_pull)
    covered = sum(p["metrics"]["covered_actions"] for p in per_pull)
    hits = sum(p["metrics"]["covered_hits"] for p in per_pull)
    hits_var = sum(p["metrics"]["covered_hits_including_variants"] for p in per_pull)

    err_totals: Counter[str] = Counter()
    unpred_totals: Counter[str] = Counter()
    by_rule: dict[str, Counter[str]] = defaultdict(Counter)
    by_source: dict[str, Counter[str]] = defaultdict(Counter)
    burst_counts: Counter[str] = Counter()
    burst_role_totals: dict[str, Counter[str]] = defaultdict(Counter)
    cp_audit: Counter[str] = Counter()

    per_player_coverage = []
    per_player_cov_acc = []
    per_player_overall_acc = []

    for p in per_pull:
        m = p["metrics"]
        if m["coverage_rate"] is not None:
            per_player_coverage.append(m["coverage_rate"])
        if m["covered_accuracy"] is not None:
            per_player_cov_acc.append(m["covered_accuracy"])
        if m["overall_accuracy"] is not None:
            per_player_overall_acc.append(m["overall_accuracy"])

        ec = m["error_classification"]
        for k in ("hit", "acceptable_variant", "miss", "unpredictable"):
            err_totals[k] += ec[k]
        unpred_totals.update(ec["unpredictable_breakdown"])
        cp_audit.update(p["cp_audit"])
        burst_counts.update(p["burst_structure"]["counts"])
        for role, stats in p["burst_structure"]["mode_a_by_burst_role"].items():
            for k in ("total", "covered", "hit", "acceptable_variant", "miss", "unpredictable"):
                burst_role_totals[role][k] += stats[k]
        for rule_id, stats in p["by_rule_id"].items():
            for k in ("total", "covered", "hit", "acceptable_variant", "miss", "unpredictable"):
                by_rule[rule_id][k] += stats[k]
        for src, stats in p["by_rule_source"].items():
            for k in ("total", "covered", "hit", "acceptable_variant", "miss", "unpredictable"):
                by_source[src][k] += stats[k]

    def _finalize_map(mapping: dict[str, Counter[str]]) -> dict[str, Any]:
        out = {}
        for k, ctr in sorted(mapping.items()):
            out[k] = {
                **dict(ctr),
                "covered_accuracy": safe_rate(ctr["hit"], ctr["covered"]),
                "covered_accuracy_with_variants": safe_rate(ctr["hit"] + ctr["acceptable_variant"], ctr["covered"]),
            }
        return out

    return {
        "players": len(per_pull),
        "total_actions": total_actions,
        "covered_actions": covered,
        "coverage_rate": safe_rate(covered, total_actions),
        "covered_hits": hits,
        "covered_hits_including_variants": hits_var,
        "covered_accuracy": safe_rate(hits, covered),
        "covered_accuracy_with_variants": safe_rate(hits_var, covered),
        "overall_accuracy": safe_rate(hits, total_actions),
        "overall_accuracy_with_variants": safe_rate(hits_var, total_actions),
        "per_player_distributions": {
            "coverage_rate": quantiles(per_player_coverage),
            "covered_accuracy": quantiles(per_player_cov_acc),
            "overall_accuracy": quantiles(per_player_overall_acc),
        },
        "error_classification": {
            **{k: err_totals[k] for k in ("hit", "acceptable_variant", "miss", "unpredictable")},
            "unpredictable_breakdown": dict(sorted(unpred_totals.items())),
        },
        "by_rule_id": _finalize_map(by_rule),
        "by_rule_source": _finalize_map(by_source),
        "burst_structure": {
            "counts": dict(sorted(burst_counts.items())),
            "mode_a_by_burst_role": _finalize_map(burst_role_totals),
        },
        "cp_audit": dict(sorted(cp_audit.items())),
    }


def aggregate_mode_b(per_pull: list[dict[str, Any]]) -> dict[str, Any]:
    bucket_names = ("all_ticks", "verifiable_subset", "observability_bounded_subset")
    agg_buckets: dict[str, Any] = {}
    for bname in bucket_names:
        mat: Counter[str] = Counter()
        unpred: Counter[str] = Counter()
        total = 0
        covered = 0
        for p in per_pull:
            bm = p["metrics"][bname]
            total += bm["total_ticks"]
            covered += bm["covered_ticks"]
            mat.update(bm["cast_vs_wait_matrix"])
            unpred.update(bm["unpredictable_breakdown"])
        exact = mat["pred_cast_hit"] + mat["pred_wait_actual_wait"]
        with_var = exact + mat["pred_cast_acceptable_variant"]
        pred_casts = (
            mat["pred_cast_hit"]
            + mat["pred_cast_acceptable_variant"]
            + mat["pred_cast_wrong_spell"]
            + mat["pred_cast_actual_wait"]
        )
        pred_waits = mat["pred_wait_actual_wait"] + mat["pred_wait_actual_cast"]
        agg_buckets[bname] = {
            "total_ticks": total,
            "covered_ticks": covered,
            "coverage_rate": safe_rate(covered, total),
            "covered_timing_accuracy": safe_rate(exact, covered),
            "covered_timing_accuracy_with_variants": safe_rate(with_var, covered),
            "overall_timing_accuracy": safe_rate(exact, total),
            "cast_vs_wait_matrix": dict(sorted(mat.items())),
            "pred_cast_total": pred_casts,
            "pred_cast_hit_rate": safe_rate(mat["pred_cast_hit"], pred_casts),
            "pred_wait_total": pred_waits,
            "pred_wait_hit_rate": safe_rate(mat["pred_wait_actual_wait"], pred_waits),
            "unpredictable_breakdown": dict(sorted(unpred.items())),
        }

    boundary_totals: Counter[str] = Counter()
    burst_agg: dict[str, Counter[str]] = defaultdict(Counter)
    for p in per_pull:
        boundary_totals.update(p["observability_boundary_counts"])
        for spell_key, stats in p["burst_launch_timing"].items():
            for field in ("actual_launches", "predicted_launches", "matched_tp", "false_positives", "fp_charge_or_cd_unobservable", "missed_fn"):
                burst_agg[spell_key][field] += stats[field]

    burst_summary = {}
    for spell_key, ctr in sorted(burst_agg.items()):
        burst_summary[spell_key] = {
            "spell_name": SPELL_NAMES.get(int(spell_key)),
            **dict(ctr),
            "precision": safe_rate(ctr["matched_tp"], ctr["predicted_launches"]),
            "recall": safe_rate(ctr["matched_tp"], ctr["actual_launches"]),
        }

    return {
        "players": len(per_pull),
        "metrics": agg_buckets,
        "observability_boundary_counts": dict(sorted(boundary_totals.items())),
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
    step_strategy: str = "gcd-aligned",
    gcd_ms: int = 1000,
    idle_step_ms: int = 1000,
    match_window_ms: int = 1000,
    burst_window_ms: int = 2000,
    out_dir: Path | None = None,
    save_traces: bool = False,
) -> dict[str, Any]:
    """Run Mode A, Mode B, or both on a list of samples and build an auditable scorecard."""
    mode_a_pulls: list[dict[str, Any]] = []
    mode_b_pulls: list[dict[str, Any]] = []
    input_sha256: dict[str, dict[str, str]] = {}

    if save_traces and out_dir is not None:
        (out_dir / "traces").mkdir(parents=True, exist_ok=True)

    for sample in samples:
        timeline = CausalTimeline.from_cache(sample, raw_root, probes_root=probes_root)
        sample_key = f"{sample['code']}-{sample['fight']}"
        input_sha256[sample_key] = timeline.receipts

        if mode in ("cast-aligned", "both"):
            res_a = evaluate_cast_aligned(timeline, policy)
            records_a = res_a.pop("records")
            if save_traces and out_dir is not None:
                paths.write_json(out_dir / "traces" / f"{sample_key}-modeA.json", records_a)
            mode_a_pulls.append(res_a)

        if mode in ("time-stepped", "both"):
            res_b = evaluate_time_stepped(
                timeline,
                policy,
                step_strategy=step_strategy,
                gcd_ms=gcd_ms,
                idle_step_ms=idle_step_ms,
                match_window_ms=match_window_ms,
                burst_window_ms=burst_window_ms,
            )
            records_b = res_b.pop("records")
            if save_traces and out_dir is not None:
                paths.write_json(out_dir / "traces" / f"{sample_key}-modeB.json", records_b)
            mode_b_pulls.append(res_b)

    scorecard: dict[str, Any] = {
        "schema_version": 1,
        "policy_name": policy.name,
        "mode_requested": mode,
        "sample_count": len(samples),
        "round3_baseline": load_round3_baseline(),
        "input_sha256": input_sha256,
    }
    if mode in ("cast-aligned", "both"):
        scorecard["mode_a_cast_aligned"] = {
            "description": "Cast-Aligned Action Selection (real player cast timestamps; causal pre-cast state only)",
            "summary": aggregate_mode_a(mode_a_pulls),
            "players": mode_a_pulls,
        }
    if mode in ("time-stepped", "both"):
        scorecard["mode_b_time_stepped"] = {
            "description": "Time-Stepped / Timing Verification (causal clock stepping; action vs wait + burst launch timing + observability boundaries)",
            "config": {
                "step_strategy": step_strategy,
                "gcd_ms": gcd_ms,
                "idle_step_ms": idle_step_ms,
                "match_window_ms": match_window_ms,
                "burst_window_ms": burst_window_ms,
            },
            "summary": aggregate_mode_b(mode_b_pulls),
            "players": mode_b_pulls,
        }
    return scorecard


def _resolve_policy(name: str) -> PolicyProtocol:
    if name == "mock":
        return MockStage5APolicy()
    if name == "phase4":
        policy_engine = paths.REPO_ROOT / "research" / "rotation-policy" / "engine.py"
        if not policy_engine.is_file():
            raise SystemExit(
                "Phase 4 frozen policy (`research/rotation-policy/engine.py`) is not yet present on this branch. "
                "Stage 5B must wait until Phase 4 is frozen and merged into integrate/rotation-validation."
            )
        raise SystemExit(
            "Phase 4 engine detected; wire its exact frozen interface into CallablePolicyAdapter in Stage 5B."
        )
    raise ValueError(f"Unknown policy: {name!r}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("cast-aligned", "time-stepped", "both"), default="both")
    parser.add_argument("--manifest", default=paths.display(DEFAULT_MANIFEST))
    parser.add_argument("--raw-root", default=paths.display(DEFAULT_RAW_ROOT))
    parser.add_argument("--probes-root", default=paths.display(DEFAULT_PROBES_ROOT))
    parser.add_argument("--policy", choices=("mock", "phase4"), default="mock")
    parser.add_argument("--step-strategy", choices=("gcd-aligned", "fixed-grid"), default="gcd-aligned")
    parser.add_argument("--gcd-ms", type=int, default=1000)
    parser.add_argument("--idle-step-ms", type=int, default=1000)
    parser.add_argument("--match-window-ms", type=int, default=1000)
    parser.add_argument("--burst-window-ms", type=int, default=2000)
    parser.add_argument("--out-dir", default=paths.display(OUTPUT / "dev-run"))
    parser.add_argument("--save-traces", action="store_true")
    parser.add_argument("--limit", type=int, default=None, help="optional max sample count for Stage 5A dev smoke tests")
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

    policy = _resolve_policy(args.policy)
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
        out_dir=out_dir,
        save_traces=args.save_traces,
    )
    out_file = out_dir / "scorecard.json"
    paths.write_json(out_file, scorecard)

    print(f"Wrote {paths.display(out_file)} ({len(samples)} samples, policy={policy.name}, mode={args.mode})")
    if "mode_a_cast_aligned" in scorecard:
        sa = scorecard["mode_a_cast_aligned"]["summary"]
        print(
            f"  Mode A (Cast-Aligned): actions={sa['total_actions']}, "
            f"coverage={sa['coverage_rate']}, covered_acc={sa['covered_accuracy']}, "
            f"overall_acc={sa['overall_accuracy']}, classes={sa['error_classification']}"
        )
    if "mode_b_time_stepped" in scorecard:
        sb = scorecard["mode_b_time_stepped"]["summary"]["metrics"]
        print(
            f"  Mode B (Time-Stepped all): ticks={sb['all_ticks']['total_ticks']}, "
            f"verifiable={sb['verifiable_subset']['total_ticks']}, "
            f"bounded={sb['observability_bounded_subset']['total_ticks']}, "
            f"verifiable_cov_acc={sb['verifiable_subset']['covered_timing_accuracy']}"
        )


if __name__ == "__main__":
    main()
