#!/usr/bin/env python3
"""Automated Policy <-> SimC APL parity verification and rule-attribution audit (Phase 7).

Pure Python 3.10+ standard library. Uses ``battle_analysis.paths`` for all paths.
Consumes:
  - Phase 4 frozen policy engine (``research/rotation-policy/engine.py`` + ``policy.json``)
  - Phase 7 generator (``research/rotation-apl/generate_apl.py`` + ``mapping.json``)
  - Phase 6 locked SimC binary (``~/.local/bin/simc`` / ``SIMC_BIN`` / ``--simc``)

Performs four auditable verifications:
  1. Multi-iteration smoke runs (240s fixed time + 100M HP sanity check) across all 5
     standard strategies, verifying zero syntax/runtime errors and collecting exact per-line
     execution attribution across the 6 provenance categories.
  2. Single-iteration deterministic full-state parity check (``iterations=1``,
     ``json2=...,full_states=1``, ``html=...``, ``log=1``): reconstructs every pre-decision
     ``CombatState`` and feeds it directly into Phase 4's frozen ``PolicyEngine.decide()``
     (both ``core_gcd`` and ``cooldown_launch`` scopes), comparing recommended vs actual
     SimC action, rule_id, candidate set resolution, legal degradations, and uncovered fallbacks.
  3. Empirical verification of SimC's 86-line ``separate_stats_by_actions`` marker cap,
     including an explicit >86-line stress test demonstrating exact marker folding behavior
     and verifying unfolded attribution via HTML APL ``total_executions`` and
     ``separate_stats_by_actions=0`` active-only markers.
  4. Phase 8 ablation toggle smoke verification (confirming every required switch produces
     error-free SimC runs and toggles the target rule without conducting full DPS ablations).

Raw SimC artifacts are written to ``results/rotation-apl/`` (git-ignored).
Compact deterministic verification summary is written to
``research/rotation-apl/attribution-summary.json``.
"""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict
import html as html_lib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Any

_BOOTSTRAP_ROOT = Path(__file__).resolve().parents[2]
if str(_BOOTSTRAP_ROOT) not in sys.path:
    sys.path.insert(0, str(_BOOTSTRAP_ROOT))

from battle_analysis import paths  # noqa: E402

PHASE4_DIR = paths.REPO_ROOT / "research" / "rotation-policy"
PHASE7_DIR = paths.REPO_ROOT / "research" / "rotation-apl"
RESULTS_DIR = paths.REPO_ROOT / "results" / "rotation-apl"

if str(PHASE4_DIR) not in sys.path:
    sys.path.insert(0, str(PHASE4_DIR))
if str(PHASE7_DIR) not in sys.path:
    sys.path.insert(0, str(PHASE7_DIR))

from engine import PolicyEngine  # noqa: E402
import generate_apl as gen  # noqa: E402


CORE_GCD_ACTIONS = frozenset({
    "secret_technique",
    "coup_de_grace",
    "eviscerate",
    "black_powder",
    "shadowstrike",
    "backstab",
    "shuriken_storm",
    "goremaws_bite",
    "shuriken_toss",
    "shiv",
})

COOLDOWN_LAUNCH_ACTIONS = frozenset({
    "shadow_blades",
    "shadow_dance",
    "use_item",
    "use_items",
    "voracious_heart_of_ulatek",
    "vanish",
    "shadowmeld",
    "potion",
})

TRINKET_COOLDOWN_NAMES = frozenset({
    "voracious_heart_of_ulatek",
    "item_270175",
    "trinket_1",
})

# Standard nominal energy costs (midnight S2 2pc gives backstab -10 energy: 40 -> 30)
SIMC_ENERGY_COSTS = {
    "secret_technique": 30,
    "coup_de_grace": 35,
    "eviscerate": 35,
    "black_powder": 35,
    "shadowstrike": 50,
    "backstab": 30,  # 40 base - 10 Midnight S2 2pc
    "shuriken_storm": 50,
    "goremaws_bite": 0,
    "shuriken_toss": 40,
    "shiv": 30,
}


def find_simc(explicit: str | None = None) -> Path:
    candidates = []
    if explicit:
        candidates.append(Path(explicit).expanduser())
    env_bin = os.environ.get("SIMC_BIN")
    if env_bin:
        candidates.append(Path(env_bin).expanduser())
    which_bin = shutil.which("simc")
    if which_bin:
        candidates.append(Path(which_bin))
    candidates.append(Path.home() / ".local" / "bin" / "simc")
    candidates.append(Path.home() / ".local" / "src" / "simc" / "build" / "simc")
    for cand in candidates:
        if cand.is_file() and os.access(cand, os.X_OK):
            return cand.resolve()
    raise FileNotFoundError("SimulationCraft CLI binary 'simc' not found. Pass --simc or set SIMC_BIN.")


def run_simc(simc_bin: Path, args: list[str]) -> tuple[str, str]:
    proc = subprocess.run(
        [str(simc_bin), *args],
        cwd=str(paths.REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"simc failed (exit {proc.returncode}): {' '.join(args)}\n"
            f"STDOUT:\n{proc.stdout[-2000:]}\nSTDERR:\n{proc.stderr[-2000:]}"
        )
    return proc.stdout, proc.stderr


def extract_warnings(stdout: str, stderr: str) -> list[str]:
    seen: list[str] = []
    for line in (stdout + "\n" + stderr).splitlines():
        s = line.strip()
        if any(s.startswith(p) for p in ("Implementation Not Yet Verified:", "Trivial: Warning:", "Warning:", "Error:")):
            if s not in seen:
                seen.append(s)
    return seen


def parse_html_apl_tables(html_text: str) -> list[dict[str, Any]]:
    """Parse SimC's full HTML Action Priority List tables (unaffected by 86-marker folding).

    SimC's ``print_html_player_action_priority_list`` (report_html_player.cpp:2488-2555)
    outputs one row per ``action_t*`` with ``a->total_executions / sim.iterations`` directly,
    even when ``a->marker == '.'`` past line 86.
    """
    m = re.search(
        r'<h3 class="toggle">Action Priority List</h3>(.*?)Sample Sequence Table',
        html_text,
        re.S,
    )
    if not m:
        return []
    sec = m.group(1)
    rows_out: list[dict[str, Any]] = []
    for tbl in re.findall(r'<table class="sc even">(.*?)</table>', sec, re.S):
        hdr = re.search(r'<th class="left">([^<]+)', tbl)
        raw_list = html_lib.unescape(hdr.group(1)).strip() if hdr else "unknown"
        if raw_list == "Default action list":
            alist = "default"
        elif raw_list.startswith("actions."):
            alist = raw_list[len("actions."):]
        else:
            alist = raw_list
        row_matches = re.findall(
            r'<tr>\s*<td class="right">(.*?)</td>\s*<td class="left">([^<]+)</td>\s*<td class="left">(.*?)</td>\s*</tr>',
            tbl,
            re.S,
        )
        for local_idx, (mk, cnt_s, expr_html) in enumerate(row_matches):
            # Strip trailing <br/><small><em>comment</em></small> if present
            expr_part = expr_html.split("<br/>", 1)[0]
            expr_clean = html_lib.unescape(re.sub(r"<[^>]+>", "", expr_part)).strip()
            act_name = expr_clean.split(",", 1)[0].strip()
            rows_out.append({
                "action_list": alist,
                "list_line_index": local_idx,
                "marker": mk.strip(),
                "mean_executions": float(cnt_s.strip()),
                "action": act_name,
                "expr": expr_clean,
            })
    return rows_out


def parse_html_sample_sequence(html_text: str) -> list[dict[str, str]]:
    """Parse SimC's HTML Sample Sequence Table (one row per combat/precombat action)."""
    rows = re.findall(
        r'<tr class="left"><td class="right">([^<]+)</td><td>(.*?)</td>'
        r'<td><b>([^<]+)</b>([^<]*)<br/>\[([^\]]+)\]</td>',
        html_text,
    )
    return [
        {
            "time": t.strip(),
            "marker": m.strip(),
            "action": a.strip(),
            "note": note.strip(),
            "action_list": al.strip(),
        }
        for t, m, a, note, al in rows
    ]


def parse_log_events(log_text: str) -> dict[str, Any]:
    """Extract exact buff/charge/stack timelines from SimC ``log=1`` combat log for parity state reconstruction."""
    dance_gains: list[float] = []
    dance_loses: list[float] = []
    blades_gains: list[float] = []
    blades_loses: list[float] = []
    dance_casts: list[float] = []
    trinket_uses: list[float] = []
    # Track exact pre-action escalating_blade stacks at each performed action (works around SimC's
    # buff_t::constant JSON snapshot omission before escalating_blade's first expiry).
    eb_before_perform: list[tuple[float, str, int]] = []
    cur_eb = 0

    for line in log_text.splitlines():
        m = re.match(r"^(\d+\.\d+)\s+(.*)$", line)
        if not m:
            continue
        ts = float(m.group(1))
        rest = m.group(2)

        m_perf = re.search(r"performs Action '([^']+)'", rest)
        if m_perf:
            eb_before_perform.append((ts, m_perf.group(1), cur_eb))

        m_eb_g = re.search(r"gains Buff 'escalating_blade' \(441786\) \(stacks=(\d+)\)", rest)
        if m_eb_g:
            cur_eb = int(m_eb_g.group(1))
        elif "loses Buff 'escalating_blade' (441786)" in rest:
            cur_eb = 0

        if "gains Buff 'shadow_dance' (185313)" in rest:
            dance_gains.append(ts)
        elif "loses Buff 'shadow_dance' (185313)" in rest:
            dance_loses.append(ts)
        elif "gains Buff 'shadow_blades' (121471)" in rest:
            blades_gains.append(ts)
        elif "loses Buff 'shadow_blades' (121471)" in rest:
            blades_loses.append(ts)
        elif "performs Action 'shadow_dance' (185313)" in rest:
            dance_casts.append(ts)
        elif "gains Buff 'voracious_heart_of_ulatek' (1297761)" in rest:
            trinket_uses.append(ts)

    return {
        "dance_gains": dance_gains,
        "dance_loses": dance_loses,
        "blades_gains": blades_gains,
        "blades_loses": blades_loses,
        "dance_casts": dance_casts,
        "trinket_uses": trinket_uses,
        "eb_before_perform": eb_before_perform,
    }


def attribute_apl_tables(
    apl_rows: list[dict[str, Any]],
    strategy_lines: list[dict[str, Any]],
    *,
    is_community_baseline: bool = False,
) -> dict[str, Any]:
    """Attribute every executed APL row in HTML APL table to provenance and Phase 4 rule_id."""
    meta_by_key: dict[tuple[str, int], dict[str, Any]] = {
        (m["action_list"], int(m["list_line_index"])): m for m in strategy_lines
    }

    per_rule: list[dict[str, Any]] = []
    gcd_by_prov: Counter[str] = Counter()
    cd_by_prov: Counter[str] = Counter()
    all_cast_by_prov: Counter[str] = Counter()
    by_rule_id: Counter[str] = Counter()
    folded_markers_all: list[dict[str, Any]] = []
    folded_markers_executed: list[dict[str, Any]] = []

    for row in apl_rows:
        alist = row["action_list"]
        if alist == "precombat":
            continue
        act = row["action"]
        if act in ("variable", "call_action_list", "run_action_list", "swap_action_list", "stealth", "apply_poison", "snapshot_stats"):
            continue
        cnt = row["mean_executions"]
        meta = meta_by_key.get((alist, row["list_line_index"]))

        if is_community_baseline:
            prov = "community_fallback"
            rule_id = None
            sub_prov = [f"community_baseline:{alist}"]
            cand_res = None
        elif meta is not None:
            prov = meta["provenance"]
            rule_id = meta["rule_id"]
            sub_prov = list(meta.get("sub_provenance", ()))
            cand_res = meta.get("candidate_resolution")
        else:
            prov = "community_fallback" if alist.startswith("z_comm_") else "unknown"
            rule_id = None
            sub_prov = []
            cand_res = None

        entry = {
            "action_list": alist,
            "list_line_index": row["list_line_index"],
            "marker": row["marker"],
            "action": act,
            "mean_executions": round(cnt, 2),
            "rule_id": rule_id,
            "provenance": prov,
            "sub_provenance": sub_prov,
            "candidate_resolution": cand_res,
            "expr": row["expr"],
        }
        if row["marker"] == ".":
            folded_markers_all.append(entry)
            if cnt > 0:
                folded_markers_executed.append(entry)

        if cnt <= 0:
            continue

        per_rule.append(entry)
        all_cast_by_prov[prov] += cnt
        if act in CORE_GCD_ACTIONS:
            gcd_by_prov[prov] += cnt
        elif act in COOLDOWN_LAUNCH_ACTIONS:
            cd_by_prov[prov] += cnt
        if rule_id:
            by_rule_id[rule_id] += cnt

    def _pct_map(counter: Counter[str]) -> dict[str, dict[str, float]]:
        total = sum(counter.values())
        return {
            k: {
                "mean_executions": round(v, 2),
                "share_pct": round((v / total * 100.0) if total > 0 else 0.0, 2),
            }
            for k, v in sorted(counter.items())
        }

    # Also compute exact realtime_semantic_refinement tagged subset of empirical_log casts
    rt_refinement_casts = sum(
        r["mean_executions"]
        for r in per_rule
        if any(s.startswith("realtime_semantic_refinement") for s in r["sub_provenance"])
    )
    cand_resolution_casts = sum(
        r["mean_executions"]
        for r in per_rule
        if r["candidate_resolution"] is not None
    )
    total_gcd = sum(gcd_by_prov.values())
    total_cd = sum(cd_by_prov.values())
    total_all = sum(all_cast_by_prov.values())

    return {
        "total_apl_rows_parsed": len(apl_rows),
        "folded_marker_rows_total": len(folded_markers_all),
        "folded_marker_rows_executed": len(folded_markers_executed),
        "total_mean_core_gcd_casts": round(total_gcd, 2),
        "total_mean_cooldown_casts": round(total_cd, 2),
        "total_mean_combat_casts": round(total_all, 2),
        "core_gcd_by_provenance": _pct_map(gcd_by_prov),
        "cooldown_by_provenance": _pct_map(cd_by_prov),
        "all_casts_by_provenance": _pct_map(all_cast_by_prov),
        "realtime_semantic_refinement_tagged_gcd_casts": {
            "mean_executions": round(rt_refinement_casts, 2),
            "share_of_core_gcd_pct": round((rt_refinement_casts / total_gcd * 100.0) if total_gcd > 0 else 0.0, 2),
        },
        "candidate_set_resolved_gcd_casts": {
            "mean_executions": round(cand_resolution_casts, 2),
            "share_of_core_gcd_pct": round((cand_resolution_casts / total_gcd * 100.0) if total_gcd > 0 else 0.0, 2),
        },
        "by_rule_id": {k: round(v, 2) for k, v in sorted(by_rule_id.items())},
        "executed_lines": per_rule,
    }


def _reconstruct_dance_charges_at(t: float, dance_casts: list[float], cds: dict[str, tuple[int, float]]) -> int:
    """Reconstruct exact available Shadow Dance charges (0, 1, or 2) at pre-decision time t.

    Shadow Dance has max_charges=2, base recharge=20.0s (not hasted, and Deepening Shadows is
    not present in 12.1 Subtlety / Didada build). ``cds`` tells us definitively when charges==0
    (``'shadow_dance' in cds``). When not down, simulate the 2-charge recharge queue from prior casts.
    """
    if "shadow_dance" in cds:
        return 0
    # Simulate 2-charge queue with 20.0s recharge across prior casts strictly before t
    charges = 2
    next_recharge: float | None = None
    for cast_t in dance_casts:
        if cast_t >= t - 1e-6:
            break
        while next_recharge is not None and next_recharge <= cast_t + 1e-6:
            charges = min(2, charges + 1)
            next_recharge = (next_recharge + 20.0) if charges < 2 else None
        if charges > 0:
            charges -= 1
            if next_recharge is None:
                next_recharge = cast_t + 20.0
    while next_recharge is not None and next_recharge <= t + 1e-6:
        charges = min(2, charges + 1)
        next_recharge = (next_recharge + 20.0) if charges < 2 else None
    return max(1, charges)


def _classify_uncovered_state(state: dict[str, Any]) -> str:
    """Classify why a single-target state fell into Phase 4 abstain (uncovered_state)."""
    cp = state["cp"]
    cp_cap = state["cp_cap"]
    dance = state["dance_active"]
    blades = state["blades_active"]
    art = state["art_active"]
    edge = state["escalating_blade_stacks"]
    sht = state["shadow_techniques_stacks"]
    elapsed = state["dance_elapsed_ms"]
    rem = state["dance_remaining_ms"]
    prior = state["prior_action"]
    gap = state["prior_action_gap_ms"]
    sec_age = state["secret_since_last_ms"]

    if cp == cp_cap and not dance and not blades:
        if art and (sec_age is None or sec_age >= 12000):
            return "UNCOV-04:ordinary_full_cp_art_far_from_secret(>=12s)"
        if not art and edge < 4 and prior not in ("eviscerate", "secret_technique", "black_powder", "coup_de_grace"):
            return "GAP-O3:ordinary_full_cp_no_art_edge<4_after_builder"
        if not art and edge < 4:
            return "GAP-O3b:ordinary_full_cp_no_art_edge<4_gap>1.6s"
        if state["vanish_active"]:
            return "GAP-O4:vanish_full_cp"
        return "GAP-O:ordinary_full_cp_other"

    if cp == cp_cap and not dance and blades:
        return "GAP-O1:blades_active_outside_dance_full_cp"

    if cp == cp_cap and dance and not art:
        if prior == "secret_technique" and gap is not None and 0 < gap <= 1600:
            if sht < 5:
                return "GAP-D3a:dance_after_secret_no_art_sht<5"
            if rem is not None and rem < 2000:
                return "GAP-D3b:dance_after_secret_no_art_remains<2s"
        if edge == 4:
            return "GAP-D1:dance_full_cp_no_art_edge4"
        if elapsed is not None and elapsed < 3000 and sht < 5:
            return "GAP-D2:dance_early_full_cp_no_art_sht<5"
        return "GAP-D:dance_full_cp_no_art_other"

    if cp < cp_cap and state["active_targets"] >= 2 and dance:
        return "UNCOV-02:dance_multi_low_cp"

    return "OTHER_UNCOVERED"


def verify_single_iteration_parity(
    *,
    strategy_name: str,
    trace_json: dict[str, Any],
    trace_html: str,
    trace_log: str,
    strategy_lines: list[dict[str, Any]],
    policy_engine: PolicyEngine,
    launch_enabled_rules: list[str],
    desired_targets: int = 1,
) -> dict[str, Any]:
    """Feed every pre-decision state from a deterministic SimC trace into Phase 4 PolicyEngine."""
    player = trace_json["sim"]["players"][0]
    seq = player["collected_data"].get("action_sequence", [])
    html_seq = [r for r in parse_html_sample_sequence(trace_html) if r["time"] != "Pre"]
    apl_tables = parse_html_apl_tables(trace_html)
    log_events = parse_log_events(trace_log)

    # Map (action_list, marker) -> metadata (for separate_stats=0 active markers, every executed line has unique marker)
    meta_by_list_expr: dict[tuple[str, str], dict[str, Any]] = {
        (m["action_list"], m["expr"]): m for m in strategy_lines
    }
    meta_by_list_marker: dict[tuple[str, str], dict[str, Any]] = {}
    for row in apl_tables:
        if row["marker"] and row["marker"] != ".":
            meta = meta_by_list_expr.get((row["action_list"], row["expr"]))
            if meta is not None:
                meta_by_list_marker[(row["action_list"], row["marker"])] = meta

    # Build lookup of pre-action escalating_blade stacks from log=1 (strictly causal)
    eb_log_by_ts_act: dict[tuple[int, str], list[int]] = {}
    for l_ts, l_act, l_eb in log_events["eb_before_perform"]:
        key = (int(round(l_ts * 1000)), l_act)
        eb_log_by_ts_act.setdefault(key, []).append(l_eb)

    # Filter json action_sequence to actual actions (exclude wait entries)
    json_actions = [e for e in seq if "name" in e]
    aligned_len = min(len(json_actions), len(html_seq))

    # Causal trackers across the single fight
    last_core_action: str = "none"
    last_core_time: float | None = None
    last_secret_time: float | None = None
    last_dance_start: float | None = None
    blades_window_start: float | None = None
    dances_in_current_blades = 0
    in_dance_prev = False

    gcd_total = 0
    gcd_phase4_decided = 0
    gcd_phase4_abstain = 0
    gcd_phase4_unresolved = 0

    gcd_single_exact_match = 0
    gcd_single_rule_match = 0
    gcd_single_total = 0

    gcd_cand_member_match = 0
    gcd_cand_rule_match = 0
    gcd_cand_total = 0
    gcd_cand_resolutions: Counter[str] = Counter()

    mismatches: list[dict[str, Any]] = []
    mismatch_categories: Counter[str] = Counter()
    uncovered_reasons: Counter[str] = Counter()
    uncovered_actions: Counter[str] = Counter()
    uncovered_provenance: Counter[str] = Counter()
    simulator_notes: Counter[str] = Counter()

    # Cooldown launch parity stats
    cd_checked = 0
    cd_from_p1 = 0
    cd_from_fallback = 0
    cd_p1_verified = 0
    cd_p1_mismatches: list[dict[str, Any]] = []
    cd_bundle_gaps_ms: list[int] = []
    last_blades_cast_t: float | None = None

    for idx in range(aligned_len):
        je = json_actions[idx]
        he = html_seq[idx]
        t = float(je["time"])
        act = str(je["name"])
        alist = he["action_list"]
        marker = he["marker"]
        meta = meta_by_list_marker.get((alist, marker))

        # Parse pre-decision buffs, cooldowns, resources
        buffs = {
            b["name"]: (int(b.get("stacks", 1)), float(b.get("remains", 0.0)))
            for b in je.get("buffs", [])
        }
        cds = {
            c["name"]: (int(c.get("stacks", 0)), float(c.get("remains", 0.0)))
            for c in je.get("cooldowns", [])
        }
        res = je.get("resources", {})
        res_max = je.get("resources_max", {})

        dance_up = "shadow_dance" in buffs
        blades_up = "shadow_blades" in buffs
        vanish_like_up = any(b in buffs for b in ("vanish", "stealth", "shadowmeld"))
        if "stealth" in buffs and act in CORE_GCD_ACTIONS:
            simulator_notes["pull_stealth_mapped_to_vanish_active"] += 1

        # Update causal window trackers
        if dance_up and not in_dance_prev:
            # Find the most recent shadow_dance buff gain <= t
            prior_gains = [g for g in log_events["dance_gains"] if g <= t + 1e-4]
            last_dance_start = prior_gains[-1] if prior_gains else t
        if not dance_up:
            in_dance_prev = False
        else:
            in_dance_prev = True

        if not blades_up:
            blades_window_start = None
            dances_in_current_blades = 0
        else:
            if blades_window_start is None:
                prior_bg = [g for g in log_events["blades_gains"] if g <= t + 1e-4]
                blades_window_start = prior_bg[-1] if prior_bg else t
            # Count Shadow Dance activations strictly BEFORE this decision timestamp t
            dances_in_current_blades = sum(
                1 for dg in log_events["dance_gains"] if blades_window_start - 0.01 <= dg < t - 1e-4
            )

        # Recover escalating_blade_stacks: SimC's json2 omits escalating_blade from action_sequence.buffs
        # before its first expiry (buff_t::constant quirk); fall back to causal log=1 stack snapshot.
        eb_from_json = buffs["escalating_blade"][0] if "escalating_blade" in buffs else 0
        eb_queue = eb_log_by_ts_act.get((int(round(t * 1000)), act))
        eb_from_log = eb_queue.pop(0) if eb_queue else None
        if eb_from_json == 0 and eb_from_log is not None and eb_from_log > 0:
            eb_stacks = eb_from_log
            simulator_notes["simc_json_constant_buff_quirk_escalating_blade"] += 1
        else:
            eb_stacks = eb_from_json

        dance_elapsed_ms = (
            int(round((t - last_dance_start) * 1000))
            if (dance_up and last_dance_start is not None)
            else None
        )
        dance_remaining_ms = int(round(buffs["shadow_dance"][1] * 1000)) if dance_up else None
        secret_ready = "secret_technique" not in cds
        blades_ready = "shadow_blades" not in cds
        trinket_ready = not any(name in cds for name in TRINKET_COOLDOWN_NAMES)
        dance_charges = _reconstruct_dance_charges_at(t, log_events["dance_casts"], cds)
        secret_since_last_ms = (
            int(round((t - last_secret_time) * 1000))
            if last_secret_time is not None
            else 999_999  # Clean pull: known not cast recently (matches SimC time-last_used = +inf)
        )
        prior_gap_ms = int(round((t - last_core_time) * 1000)) if last_core_time is not None else None
        in_major_bridge = bool(blades_up and (not dance_up) and dances_in_current_blades == 1)

        state: dict[str, Any] = {
            "cp": int(round(float(res.get("combo_points", 0)))),
            "cp_cap": int(round(float(res_max.get("combo_points", 7)))),
            "energy": int(round(float(res.get("energy", 0)))),
            "energy_cap": int(round(float(res_max.get("energy", 100)))),
            "dance_active": dance_up,
            "blades_active": blades_up,
            "art_active": "ancient_arts" in buffs,
            "shadow_techniques_stacks": buffs["shadow_techniques"][0] if "shadow_techniques" in buffs else 0,
            "escalating_blade_stacks": eb_stacks,
            "silent_storm_active": "silent_storm" in buffs,
            "premeditation_active": "premeditation" in buffs,
            "vanish_active": vanish_like_up,
            "dance_elapsed_ms": dance_elapsed_ms,
            "dance_remaining_ms": dance_remaining_ms,
            "secret_ready": secret_ready,
            "secret_since_last_ms": secret_since_last_ms,
            "blades_ready": blades_ready,
            "blades_remaining_ms": int(round(buffs["shadow_blades"][1] * 1000)) if blades_up else None,
            "trinket_ready": trinket_ready,
            "dance_charges": dance_charges,
            "in_major_bridge": in_major_bridge,
            "dance_index_in_blades": dances_in_current_blades if blades_up else 0,
            "active_targets": desired_targets,
            "prior_action": last_core_action,
            "prior_action_gap_ms": prior_gap_ms,
            "build_matched": True,
        }

        # --- Check 1: core_gcd parity ---
        if act in CORE_GCD_ACTIONS:
            gcd_total += 1
            dec = policy_engine.decide(state, scope="core_gcd", mode="realtime", include_hypotheses=False)
            apl_rule_id = meta["rule_id"] if meta else None
            apl_prov = meta["provenance"] if meta else ("community_fallback" if alist.startswith("z_comm_") else "unknown")

            if dec.status == "decided":
                gcd_phase4_decided += 1
                if dec.decision_type == "single_action":
                    gcd_single_total += 1
                    act_ok = (act == dec.action)
                    rule_ok = (apl_rule_id == dec.rule_id)
                    if act_ok:
                        gcd_single_exact_match += 1
                    if act_ok and rule_ok:
                        gcd_single_rule_match += 1
                    if not (act_ok and rule_ok):
                        # Diagnose root cause
                        expected_cost = SIMC_ENERGY_COSTS.get(dec.action or "", 0)
                        if state["energy"] < expected_cost:
                            cat = "legal_degradation:insufficient_energy"
                        elif dec.rule_id == "GCD-050-STEALTH-SINGLE-SHADOWSTRIKE" and not act_ok:
                            cat = "simulator_state_diff:stealth_stance_delay"
                        elif act_ok and not rule_ok:
                            cat = "attribution_mismatch:same_action_different_rule"
                        else:
                            cat = "translation_error"
                        mismatch_categories[cat] += 1
                        mismatches.append({
                            "index": idx,
                            "time": round(t, 3),
                            "category": cat,
                            "expected_rule": dec.rule_id,
                            "expected_action": dec.action,
                            "actual_action": act,
                            "actual_list": alist,
                            "actual_rule": apl_rule_id,
                            "state_brief": {
                                k: state[k]
                                for k in (
                                    "cp", "energy", "dance_active", "blades_active", "art_active",
                                    "shadow_techniques_stacks", "escalating_blade_stacks",
                                    "dance_elapsed_ms", "dance_remaining_ms", "secret_ready",
                                    "secret_since_last_ms", "prior_action", "prior_action_gap_ms",
                                )
                            },
                        })
                elif dec.decision_type == "candidate_set":
                    gcd_cand_total += 1
                    allowed = {c["action"] for c in dec.candidates}
                    mem_ok = act in allowed
                    rule_ok = (apl_rule_id == dec.rule_id)
                    if mem_ok:
                        gcd_cand_member_match += 1
                        gcd_cand_resolutions[f"{dec.rule_id}->{act}"] += 1
                    if mem_ok and rule_ok:
                        gcd_cand_rule_match += 1
                    if not (mem_ok and rule_ok):
                        expected_min_cost = min(SIMC_ENERGY_COSTS.get(c, 0) for c in allowed)
                        cat = (
                            "legal_degradation:insufficient_energy"
                            if state["energy"] < expected_min_cost
                            else "translation_error"
                        )
                        mismatch_categories[cat] += 1
                        mismatches.append({
                            "index": idx,
                            "time": round(t, 3),
                            "category": cat,
                            "expected_rule": dec.rule_id,
                            "expected_candidates": sorted(allowed),
                            "actual_action": act,
                            "actual_list": alist,
                            "actual_rule": apl_rule_id,
                            "state_brief": {
                                k: state[k]
                                for k in (
                                    "cp", "energy", "dance_active", "art_active",
                                    "shadow_techniques_stacks", "dance_elapsed_ms",
                                    "dance_remaining_ms", "prior_action", "prior_action_gap_ms",
                                )
                            },
                        })
            elif dec.status == "abstain":
                gcd_phase4_abstain += 1
                reason_tag = _classify_uncovered_state(state)
                uncovered_reasons[reason_tag] += 1
                uncovered_actions[act] += 1
                uncovered_provenance[apl_prov] += 1
                if apl_prov == "empirical_log":
                    mismatch_categories["translation_error:empirical_fired_on_abstain"] += 1
                    mismatches.append({
                        "index": idx,
                        "time": round(t, 3),
                        "category": "translation_error:empirical_fired_on_abstain",
                        "expected_rule": None,
                        "expected_action": "abstain",
                        "actual_action": act,
                        "actual_list": alist,
                        "actual_rule": apl_rule_id,
                        "uncovered_reason": reason_tag,
                    })
            else:
                gcd_phase4_unresolved += 1
                mismatch_categories[f"engine_unresolved:{dec.abstain_reason}"] += 1
                mismatches.append({
                    "index": idx,
                    "time": round(t, 3),
                    "category": f"engine_unresolved:{dec.abstain_reason}",
                    "missing_fields": dec.missing_fields,
                    "blocked_rules": dec.blocked_rules,
                    "actual_action": act,
                    "actual_list": alist,
                })

            # Advance causal core GCD tracker AFTER decision evaluation
            last_core_action = act
            last_core_time = t
            if act == "secret_technique":
                last_secret_time = t

        # --- Check 2: cooldown_launch parity ---
        elif act in COOLDOWN_LAUNCH_ACTIONS:
            cd_checked += 1
            if act == "shadow_blades":
                last_blades_cast_t = t
            if alist == "p1_launch_hyp":
                cd_from_p1 += 1
                apl_rule_id = meta["rule_id"] if meta else None
                if apl_rule_id == "CD-010-MAJOR-BURST-SYNC-LAUNCH" and act in ("use_item", "shadow_dance"):
                    # Bundle steps 2/3 occur within <= 120ms of shadow_blades step 1
                    gap_ms = int(round((t - last_blades_cast_t) * 1000)) if last_blades_cast_t is not None else -1
                    cd_bundle_gaps_ms.append(gap_ms)
                    if 0 <= gap_ms <= 120:
                        cd_p1_verified += 1
                    else:
                        cd_p1_mismatches.append({
                            "index": idx,
                            "time": round(t, 3),
                            "action": act,
                            "rule_id": apl_rule_id,
                            "bundle_gap_ms": gap_ms,
                        })
                else:
                    dec_cd = policy_engine.decide(
                        state,
                        scope="cooldown_launch",
                        mode="realtime",
                        enable_rules=launch_enabled_rules,
                    )
                    expected_acts = set(dec_cd.actions)
                    if act in expected_acts and dec_cd.rule_id == apl_rule_id:
                        cd_p1_verified += 1
                    else:
                        cd_p1_mismatches.append({
                            "index": idx,
                            "time": round(t, 3),
                            "action": act,
                            "actual_rule": apl_rule_id,
                            "engine_status": dec_cd.status,
                            "engine_rule": dec_cd.rule_id,
                            "engine_actions": dec_cd.actions,
                            "state_brief": {
                                k: state[k]
                                for k in (
                                    "cp", "dance_active", "blades_active", "blades_ready",
                                    "trinket_ready", "secret_ready", "dance_charges",
                                    "art_active", "in_major_bridge", "dance_index_in_blades",
                                )
                            },
                        })
            else:
                cd_from_fallback += 1

    return {
        "strategy": strategy_name,
        "trace_actions_aligned": aligned_len,
        "core_gcd": {
            "total_core_gcd_casts": gcd_total,
            "phase4_decided": gcd_phase4_decided,
            "phase4_abstain": gcd_phase4_abstain,
            "phase4_unresolved": gcd_phase4_unresolved,
            "phase4_coverage_pct": round((gcd_phase4_decided / gcd_total * 100.0) if gcd_total else 0.0, 2),
            "single_action_total": gcd_single_total,
            "single_action_exact_match": gcd_single_exact_match,
            "single_action_rule_and_action_match": gcd_single_rule_match,
            "single_action_exact_parity_pct": round(
                (gcd_single_exact_match / gcd_single_total * 100.0) if gcd_single_total else 100.0, 2
            ),
            "single_action_rule_parity_pct": round(
                (gcd_single_rule_match / gcd_single_total * 100.0) if gcd_single_total else 100.0, 2
            ),
            "candidate_set_total": gcd_cand_total,
            "candidate_set_member_match": gcd_cand_member_match,
            "candidate_set_rule_and_member_match": gcd_cand_rule_match,
            "candidate_set_parity_pct": round(
                (gcd_cand_member_match / gcd_cand_total * 100.0) if gcd_cand_total else 100.0, 2
            ),
            "candidate_resolutions": dict(sorted(gcd_cand_resolutions.items())),
            "overall_decided_parity_pct": round(
                ((gcd_single_rule_match + gcd_cand_rule_match) / gcd_phase4_decided * 100.0)
                if gcd_phase4_decided
                else 100.0,
                2,
            ),
            "mismatch_count": len(mismatches),
            "mismatch_categories": dict(sorted(mismatch_categories.items())),
            "mismatches_sample": mismatches[:15],
            "uncovered_reasons": dict(sorted(uncovered_reasons.items())),
            "uncovered_actions": dict(sorted(uncovered_actions.items())),
            "uncovered_provenance": dict(sorted(uncovered_provenance.items())),
            "simulator_state_notes": dict(sorted(simulator_notes.items())),
        },
        "cooldown_launch": {
            "total_cooldown_casts": cd_checked,
            "from_derived_launch_hyp": cd_from_p1,
            "from_fallback": cd_from_fallback,
            "derived_launch_verified": cd_p1_verified,
            "derived_launch_parity_pct": round(
                (cd_p1_verified / cd_from_p1 * 100.0) if cd_from_p1 else 100.0, 2
            ),
            "cd010_bundle_sync_gaps_ms": cd_bundle_gaps_ms,
            "derived_launch_mismatches": cd_p1_mismatches[:10],
        },
    }


def run_marker_cap_stress_test(simc_bin: Path, policy: dict[str, Any], policy_digest: str) -> dict[str, Any]:
    """Empirically verify SimC's 86-line marker cap using a >86-line community+all-hypotheses APL.

    Demonstrates:
      1. Where ``separate_stats_by_actions=1`` begins folding markers to ``'.'`` (at global line 86 / #87).
      2. That alphabetical sublist ordering (``p1_/p2_`` before ``z_comm_``) keeps 100% of research
         and hypothesis rules completely unfolded even past 86 total lines.
      3. That HTML ``Action Priority List`` table (``a->total_executions / sim.iterations``) never
         folds counts even for lines past #86.
      4. That ``separate_stats_by_actions=0`` + ``report_details=1`` assigns markers ONLY to executed
         actions, achieving 0 folded markers in both APL table and Sample Sequence while producing
         bit-for-bit identical DPS.
    """
    stress_cfg = gen.AplConfig(
        strategy_name="stress_over_86_lines",
        fallback_mode="community",
        launch_mode="derived_with_hyp040",
        enable_rules=(
            "HYP-010-AFTER-SECRET-EDGE4-FLEX-BUILDER",
            "HYP-020-DANCE-SINGLE-SILENT-STORM-CANDIDATE",
            "HYP-030-ORDINARY-HOLD-ART-BEFORE-DANCE",
        ),
        iterations=21,
    )
    lines, active = gen.build_apl_lines(policy, stress_cfg)
    # Add 12 non-constant probe variables in default to push total executable lines well past 86 (96 lines)
    # so real executed actions in z_comm_finish / z_comm_item empirically cross marker index 86 ('.').
    extra_probes = [
        gen.AplLineSpec(
            action_list="default",
            expr=f"variable,name=stress_probe_{i},value=combo_points+time",
            action="variable",
            rule_id=None,
            provenance="known_mechanic",
            sub_provenance=["marker_cap_stress_probe"],
            scope="dispatch",
            mapping_fidelity="exact",
            comment=f"[stress_probe_{i}] deterministic >86-line marker cap probe",
        )
        for i in range(1, 13)
    ]
    all_lines = []
    inserted = False
    for l in lines:
        if l.action_list == "default" and not inserted:
            all_lines.extend(extra_probes)
            inserted = True
        all_lines.append(l)

    marker_pred = gen.compute_simc_marker_assignment(all_lines)
    rendered = gen.render_simc_profile(stress_cfg, all_lines, policy_digest=policy_digest, active_rules=active)
    prof_path = RESULTS_DIR / "stress_over_86_lines.simc"
    prof_path.write_text(rendered, encoding="utf-8")

    # Run 1: separate_stats_by_actions=1
    j1_path = RESULTS_DIR / "stress_over_86_sep1.json"
    h1_path = RESULTS_DIR / "stress_over_86_sep1.html"
    run_simc(simc_bin, [str(prof_path), "separate_stats_by_actions=1", f"json2={j1_path}", f"html={h1_path}", "output=/dev/null"])
    j1 = json.loads(j1_path.read_text(encoding="utf-8"))
    h1 = h1_path.read_text(encoding="utf-8", errors="ignore")
    rows1 = parse_html_apl_tables(h1)

    # Run 2: separate_stats_by_actions=0
    j0_path = RESULTS_DIR / "stress_over_86_sep0.json"
    h0_path = RESULTS_DIR / "stress_over_86_sep0.html"
    run_simc(simc_bin, [str(prof_path), "separate_stats_by_actions=0", f"json2={j0_path}", f"html={h0_path}", "output=/dev/null"])
    j0 = json.loads(j0_path.read_text(encoding="utf-8"))
    h0 = h0_path.read_text(encoding="utf-8", errors="ignore")
    rows0 = parse_html_apl_tables(h0)

    dps1 = float(j1["sim"]["players"][0]["collected_data"]["dps"]["mean"])
    dps0 = float(j0["sim"]["players"][0]["collected_data"]["dps"]["mean"])

    sep1_folded_rows = [r for r in rows1 if r["marker"] == "."]
    sep1_folded_research = [r for r in sep1_folded_rows if r["action_list"].startswith(("p1_", "p2_"))]
    sep1_json_dot_stats = [
        s["name"] for s in j1["sim"]["players"][0].get("stats", []) if s.get("name", "").endswith("__.")
    ]
    sep0_folded_rows = [r for r in rows0 if r["marker"] == "."]
    sep0_marked_rows = [r for r in rows0 if r["marker"] and r["marker"] != "."]

    # Verify HTML APL total_executions counts match identically between sep1 and sep0 across ALL rows!
    counts_match = len(rows1) == len(rows0) and all(
        r1["action_list"] == r0["action_list"]
        and r1["action"] == r0["action"]
        and abs(r1["mean_executions"] - r0["mean_executions"]) < 1e-6
        for r1, r0 in zip(rows1, rows0)
    )

    return {
        "total_executable_lines": len(all_lines),
        "predicted_folded_lines_sep1": sum(1 for m in marker_pred if m["marker_folded"]),
        "observed_html_rows_sep1": len(rows1),
        "observed_folded_rows_sep1": len(sep1_folded_rows),
        "observed_folded_lists_sep1": sorted({r["action_list"] for r in sep1_folded_rows}),
        "observed_folded_research_rows_sep1": len(sep1_folded_research),
        "observed_json_dot_stats_sep1": sep1_json_dot_stats,
        "observed_folded_rows_sep0": len(sep0_folded_rows),
        "observed_unique_markers_allocated_sep0": len(sep0_marked_rows),
        "html_per_line_counts_identical_sep1_vs_sep0": counts_match,
        "dps_sep1": round(dps1, 4),
        "dps_sep0": round(dps0, 4),
        "dps_exact_bit_match_sep1_vs_sep0": (dps1 == dps0),
    }


def run_ablation_switch_smoke(simc_bin: Path, policy: dict[str, Any], policy_digest: str) -> list[dict[str, Any]]:
    """Smoke-test every Phase 8 ablation switch (11 iterations each — verifies switch mechanics only, NOT full DPS ablation)."""
    cases: list[tuple[str, dict[str, Any]]] = [
        ("full_cp_prep_off", {"full_cp_prep": "off"}),
        ("full_cp_prep_after_secret_only", {"full_cp_prep": "after_secret_only"}),
        ("full_cp_prep_always_prep", {"full_cp_prep": "always_prep"}),
        ("secret_priority_below_coup", {"secret_priority": "below_coup"}),
        ("secret_priority_early_only", {"secret_priority": "early_only"}),
        ("secret_priority_off", {"secret_priority": "off"}),
        ("double_dance_off", {"double_dance": "off"}),
        ("double_dance_wait_full_cp", {"double_dance": "wait_full_cp"}),
        ("gcd060_off", {"gcd060": "off"}),
        ("launch_prepared_only", {"launch_mode": "derived_prepared_only"}),
        ("launch_with_hyp040", {"launch_mode": "derived_with_hyp040"}),
        ("realtime_secret_proxy_ablation", {"realtime_secret_ready": False}),
        ("realtime_gcd030_elapsed_proxy_ablation", {"realtime_gcd030_remains": False}),
        ("gcd030_candidate_shuriken_storm", {"gcd030_candidate": "shuriken_storm", "gcd035_candidate": "shuriken_storm"}),
        ("guard_fallback_off", {"guard_fallback": False}),
    ]
    base = asdict(gen.PRESET_CONFIGS["research_minimal_fallback"])
    results: list[dict[str, Any]] = []

    for label, overrides in cases:
        cfg_dict = dict(base)
        cfg_dict.update(overrides)
        cfg_dict["strategy_name"] = f"toggle_{label}"
        cfg_dict["iterations"] = 11
        cfg = gen.AplConfig(**cfg_dict)
        lines, active = gen.build_apl_lines(policy, cfg)
        rendered = gen.render_simc_profile(cfg, lines, policy_digest=policy_digest, active_rules=active)
        p_simc = RESULTS_DIR / f"toggle_{label}.simc"
        p_json = RESULTS_DIR / f"toggle_{label}.json"
        p_html = RESULTS_DIR / f"toggle_{label}.html"
        p_simc.write_text(rendered, encoding="utf-8")
        out, err = run_simc(simc_bin, [str(p_simc), f"json2={p_json}", f"html={p_html}", "output=/dev/null"])
        j = json.loads(p_json.read_text(encoding="utf-8"))
        h = p_html.read_text(encoding="utf-8", errors="ignore")
        attr = attribute_apl_tables(parse_html_apl_tables(h), gen.compute_simc_marker_assignment(lines))
        warns = [w for w in extract_warnings(out, err) if not w.startswith("Implementation Not Yet Verified:")]
        results.append({
            "toggle_case": label,
            "overrides": overrides,
            "executable_apl_lines": len(lines),
            "runtime_warnings": warns,
            "smoke_dps_10iter": round(float(j["sim"]["players"][0]["collected_data"]["dps"]["mean"]), 2),
            "key_rule_counts": {
                k: attr["by_rule_id"].get(k, 0.0)
                for k in (
                    "CD-010-MAJOR-BURST-SYNC-LAUNCH",
                    "CD-020-MAJOR-SECOND-DANCE-BRIDGE",
                    "CD-035-SOLO-DANCE-SECRET-LOW-CP-PREMED",
                    "HYP-040-SOLO-DANCE-NO-SECRET-CHARGE-CAP",
                    "GCD-010-EARLY-DANCE-SECRET",
                    "GCD-015-ANY-DANCE-SECRET-READY",
                    "GCD-020-DANCE-COUP-WITH-ART",
                    "GCD-030-DANCE-FULL-CP-PREP-AFTER-SECRET",
                    "GCD-035-DANCE-FULL-CP-PREP-EARLY",
                    "GCD-060-ORDINARY-FULL-CP-PRIME-EDGE4",
                )
            },
        })
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run Phase 7 SimC smoke, attribution, and Policy parity verification.")
    parser.add_argument("--simc", default=None, help="Path to simc binary")
    parser.add_argument("--iterations", type=int, default=201, help="Iterations for multi-iter smoke attribution (default 201 = 200 effective)")
    parser.add_argument("--skip-toggles", action="store_true", help="Skip Phase 8 ablation toggle smoke tests")
    args = parser.parse_args(argv)

    simc_bin = find_simc(args.simc)
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Regenerate all standard strategies & mapping.json from frozen Policy v1.0.0
    mapping = gen.generate_standard_suite()
    policy, policy_digest = gen.load_and_verify_frozen_policy()
    engine = PolicyEngine(policy)

    strategies_report: dict[str, Any] = {}
    simc_meta: dict[str, Any] = {}

    for name, cfg in gen.PRESET_CONFIGS.items():
        prof_path = PHASE7_DIR / "apls" / f"{name}.simc"
        meta = mapping["strategies"][name]
        is_comm_base = (name == "community_baseline")

        # 1a. Multi-iteration fixed-240s smoke + per-line attribution
        j_240 = RESULTS_DIR / f"{name}_240s.json"
        h_240 = RESULTS_DIR / f"{name}_240s.html"
        t_240 = RESULTS_DIR / f"{name}_240s.txt"
        out, err = run_simc(
            simc_bin,
            [
                str(prof_path),
                f"iterations={args.iterations}",
                f"json2={j_240}",
                f"html={h_240}",
                f"output={t_240}",
            ],
        )
        d240 = json.loads(j_240.read_text(encoding="utf-8"))
        h240 = h_240.read_text(encoding="utf-8", errors="ignore")
        if not simc_meta:
            simc_meta = {
                "version": d240.get("version"),
                "git_branch": d240.get("git_branch"),
                "git_revision": d240.get("git_revision"),
                "wow_version": d240["sim"]["options"]["dbc"]["Live"]["wow_version"],
            }
        dps_block = d240["sim"]["players"][0]["collected_data"]["dps"]
        mean_se = float(dps_block.get("mean_std_dev", 0.0))
        apl_rows = parse_html_apl_tables(h240)
        attr_240 = attribute_apl_tables(apl_rows, meta["lines"], is_community_baseline=is_comm_base)

        # 1b. Quick 100M HP fixed-health sanity check (51 iters = 50 effective) to confirm no deadlock / timeout
        j_100m = RESULTS_DIR / f"{name}_100m_smoke.json"
        run_simc(
            simc_bin,
            [
                str(prof_path),
                "fixed_time=0",
                "override.target_health=100000000",
                "max_time=1800",
                "iterations=51",
                "report_iteration_data=0",
                "report_details=0",
                f"json2={j_100m}",
                "output=/dev/null",
            ],
        )
        d100 = json.loads(j_100m.read_text(encoding="utf-8"))
        dps100 = d100["sim"]["players"][0]["collected_data"]["dps"]
        len100 = d100["sim"]["statistics"]["simulation_length"]

        # 1c. Single-iteration full-state deterministic parity trace (240s, separate_stats_by_actions=0 for zero-fold sample sequence markers)
        parity_res: dict[str, Any] | None = None
        if not is_comm_base:
            j_tr = RESULTS_DIR / f"{name}_trace_1iter.json"
            h_tr = RESULTS_DIR / f"{name}_trace_1iter.html"
            l_tr = RESULTS_DIR / f"{name}_trace_1iter.log"
            run_simc(
                simc_bin,
                [
                    str(prof_path),
                    "iterations=1",
                    "log=1",
                    "separate_stats_by_actions=0",
                    f"json2={j_tr},full_states=1",
                    f"html={h_tr}",
                    f"output={l_tr}",
                ],
            )
            tr_json = json.loads(j_tr.read_text(encoding="utf-8"))
            tr_html = h_tr.read_text(encoding="utf-8", errors="ignore")
            tr_log = l_tr.read_text(encoding="utf-8", errors="ignore")
            launch_rules = [r for r in meta["active_phase4_rules"] if r.startswith(("CD-", "HYP-040"))]
            parity_res = verify_single_iteration_parity(
                strategy_name=name,
                trace_json=tr_json,
                trace_html=tr_html,
                trace_log=tr_log,
                strategy_lines=meta["lines"],
                policy_engine=engine,
                launch_enabled_rules=launch_rules,
                desired_targets=cfg.desired_targets,
            )

        strategies_report[name] = {
            "profile_path": meta["profile_path"],
            "executable_apl_lines": meta["executable_apl_lines"],
            "warnings_non_item": [
                w for w in extract_warnings(out, err) if not w.startswith("Implementation Not Yet Verified:")
            ],
            "smoke_240s": {
                "effective_iterations": int(dps_block["count"]),
                "dps_mean": round(float(dps_block["mean"]), 2),
                "dps_std_dev": round(float(dps_block["std_dev"]), 2),
                "dps_ci95_half_width": round(1.96 * mean_se, 2),
                "attribution": attr_240,
            },
            "smoke_100m_hp": {
                "effective_iterations": int(dps100["count"]),
                "dps_mean": round(float(dps100["mean"]), 2),
                "ttk_mean_sec": round(float(len100["mean"]), 3),
                "ttk_max_sec": round(float(len100["max"]), 3),
            },
            "parity_1iter_240s": parity_res,
        }

    # 2. Also run an unguarded fallback parity check (guard_fallback=False) to quantify natural energy degradation!
    unguarded_cfg = gen.AplConfig(
        strategy_name="research_minimal_fallback_unguarded",
        fallback_mode="minimal",
        launch_mode="derived_all",
        guard_fallback=False,
        iterations=1,
        separate_stats_by_actions=0,
    )
    ug_lines, ug_active = gen.build_apl_lines(policy, unguarded_cfg)
    ug_simc = RESULTS_DIR / "research_minimal_fallback_unguarded.simc"
    ug_simc.write_text(
        gen.render_simc_profile(unguarded_cfg, ug_lines, policy_digest=policy_digest, active_rules=ug_active),
        encoding="utf-8",
    )
    ug_j = RESULTS_DIR / "research_minimal_fallback_unguarded.json"
    ug_h = RESULTS_DIR / "research_minimal_fallback_unguarded.html"
    ug_l = RESULTS_DIR / "research_minimal_fallback_unguarded.log"
    run_simc(
        simc_bin,
        [str(ug_simc), "log=1", f"json2={ug_j},full_states=1", f"html={ug_h}", f"output={ug_l}"],
    )
    unguarded_parity = verify_single_iteration_parity(
        strategy_name="research_minimal_fallback_unguarded",
        trace_json=json.loads(ug_j.read_text(encoding="utf-8")),
        trace_html=ug_h.read_text(encoding="utf-8", errors="ignore"),
        trace_log=ug_l.read_text(encoding="utf-8", errors="ignore"),
        strategy_lines=gen.compute_simc_marker_assignment(ug_lines),
        policy_engine=engine,
        launch_enabled_rules=[r for r in sorted(ug_active) if r.startswith(("CD-", "HYP-040"))],
    )

    # 3. Empirical >86-line marker cap stress test
    marker_cap_audit = run_marker_cap_stress_test(simc_bin, policy, policy_digest)

    # 4. Phase 8 ablation toggle smoke tests
    toggle_checks = [] if args.skip_toggles else run_ablation_switch_smoke(simc_bin, policy, policy_digest)

    summary = {
        "schema_version": "1.0.0",
        "phase": "Phase 7 (Issue #35)",
        "frozen_policy_version": policy["policy_version"],
        "frozen_policy_sha256": policy_digest,
        "simc": simc_meta,
        "strategies": strategies_report,
        "unguarded_fallback_energy_degradation_check": unguarded_parity,
        "marker_cap_86_audit": marker_cap_audit,
        "phase8_ablation_toggle_smoke": toggle_checks,
    }

    summary_path = PHASE7_DIR / "attribution-summary.json"
    paths.write_json(summary_path, summary)
    print(f"Wrote {paths.display(summary_path)}")

    # Print concise audit digest
    digest = {}
    for sname, sdata in strategies_report.items():
        p = sdata["parity_1iter_240s"]
        attr = sdata["smoke_240s"]["attribution"]
        digest[sname] = {
            "lines": sdata["executable_apl_lines"],
            "folded_markers": attr["folded_marker_rows_total"],
            "dps_240s": sdata["smoke_240s"]["dps_mean"],
            "ttk_100m": sdata["smoke_100m_hp"]["ttk_mean_sec"],
            "core_gcd_by_prov": {k: v["share_pct"] for k, v in attr["core_gcd_by_provenance"].items()},
            "parity_decided_pct": p["core_gcd"]["overall_decided_parity_pct"] if p else None,
            "parity_mismatches": p["core_gcd"]["mismatch_count"] if p else None,
            "cd_launch_parity_pct": p["cooldown_launch"]["derived_launch_parity_pct"] if p else None,
        }
    print(json.dumps({
        "strategies": digest,
        "unguarded_mismatches": unguarded_parity["core_gcd"]["mismatch_categories"],
        "marker_cap_stress": marker_cap_audit,
        "toggles_tested": len(toggle_checks),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
