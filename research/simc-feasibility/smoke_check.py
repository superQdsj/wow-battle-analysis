#!/usr/bin/env python3
"""Run and summarize Phase 6 SimulationCraft feasibility benchmarks.

Pure Python 3.10+ standard library. Uses ``battle_analysis.paths`` for all
repository paths; writes raw SimC artifacts (JSON/HTML/log/txt) to
``results/simc-feasibility/`` and writes the compact reproducible summary to
``research/simc-feasibility/smoke-summary.json``.
"""
from __future__ import annotations

import argparse
import html as html_lib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

_BOOTSTRAP_ROOT = Path(__file__).resolve().parents[2]
if str(_BOOTSTRAP_ROOT) not in sys.path:
    sys.path.insert(0, str(_BOOTSTRAP_ROOT))

from battle_analysis import paths  # noqa: E402


PHASE_DIR = paths.REPO_ROOT / "research" / "simc-feasibility"
PROFILES_DIR = PHASE_DIR / "profiles"
RESULTS_DIR = paths.REPO_ROOT / "results" / "simc-feasibility"
SUMMARY_PATH = PHASE_DIR / "smoke-summary.json"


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
    raise FileNotFoundError(
        "SimulationCraft CLI binary 'simc' not found. Pass --simc or set SIMC_BIN."
    )


def run_simc(simc_bin: Path, args: list[str]) -> tuple[int, str, str]:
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
    return proc.returncode, proc.stdout, proc.stderr


def extract_warnings(stdout: str, stderr: str) -> list[str]:
    seen: list[str] = []
    for line in (stdout + "\n" + stderr).splitlines():
        s = line.strip()
        if any(
            s.startswith(prefix)
            for prefix in (
                "Implementation Not Yet Verified:",
                "Trivial: Warning:",
                "Warning:",
                "Error:",
            )
        ):
            if s not in seen:
                seen.append(s)
    return seen


def quantiles_from_iteration_data(sim_json: dict) -> dict[str, float | int]:
    it = sim_json.get("sim", {}).get("iteration_data", {})
    low = it.get("low", [])
    high = it.get("high", [])
    metrics = sorted(float(entry["metric"]) for entry in (low + high))
    n = len(metrics)
    if n == 0:
        return {"sample_count": 0}
    out: dict[str, float | int] = {"sample_count": n}
    for label, q in (("p05", 0.05), ("p25", 0.25), ("p50", 0.50), ("p75", 0.75), ("p95", 0.95)):
        idx = min(n - 1, max(0, int(round((n - 1) * q))))
        out[label] = round(metrics[idx], 2)
    return out


def summarize_dps_block(dps: dict) -> dict[str, float | int]:
    mean_se = float(dps.get("mean_std_dev", 0.0))
    return {
        "count": int(dps.get("count", 0)),
        "mean": round(float(dps.get("mean", 0.0)), 2),
        "median": round(float(dps.get("median", 0.0)), 2),
        "std_dev": round(float(dps.get("std_dev", 0.0)), 2),
        "mean_std_dev": round(mean_se, 2),
        "ci95_half_width": round(1.96 * mean_se, 2),
        "min": round(float(dps.get("min", 0.0)), 2),
        "max": round(float(dps.get("max", 0.0)), 2),
    }


def summarize_length_block(length: dict) -> dict[str, float | int]:
    out: dict[str, float | int] = {
        "count": int(length.get("count", 0)),
        "mean": round(float(length.get("mean", 0.0)), 3),
        "min": round(float(length.get("min", 0.0)), 3),
        "max": round(float(length.get("max", 0.0)), 3),
    }
    if "median" in length:
        out["median"] = round(float(length["median"]), 3)
    if "std_dev" in length:
        out["std_dev"] = round(float(length["std_dev"]), 3)
    if "mean_std_dev" in length:
        se = float(length["mean_std_dev"])
        out["mean_std_dev"] = round(se, 3)
        out["ci95_half_width"] = round(1.96 * se, 3)
    return out


def parse_html_apl_legend(html_text: str) -> list[dict[str, str | float]]:
    blocks = re.findall(
        r'<div class="flex label">([^<]+)</div>'
        r'<div class="flex label short"><span class="mono">\[([^\]]+)\]</span>:([0-9.]+)</div>'
        r"\s*<div>(.*?)</div>",
        html_text,
        flags=re.S,
    )
    rows: list[dict[str, str | float]] = []
    seen: set[tuple[str, str]] = set()
    for alist, marker, cnt, body in blocks:
        key = (alist.strip(), marker.strip())
        if key in seen:
            continue
        seen.add(key)
        expr = re.sub(r"<[^>]+>", " ", body)
        expr = html_lib.unescape(re.sub(r"\s+", " ", expr)).strip()
        rows.append(
            {
                "action_list": key[0],
                "marker": key[1],
                "mean_count": float(cnt),
                "condition": expr,
            }
        )
    return rows


def parse_html_sample_sequence(html_text: str) -> list[dict[str, str]]:
    rows = re.findall(
        r'<tr class="left"><td class="right">([^<]+)</td><td>([^<]*)</td>'
        r"<td><b>([^<]+)</b>([^<]*)<br/>\[([^\]]+)\]</td>",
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


def audit_trace_mechanisms(log_text: str, trace_json: dict, html_text: str) -> dict:
    lines = log_text.splitlines()
    player = trace_json["sim"]["players"][0]
    seq = player["collected_data"].get("action_sequence", [])

    # 1. Combo point cap
    max_cp_cap = max(
        (int(e.get("resources_max", {}).get("combo_points", 0)) for e in seq),
        default=0,
    )
    max_cp_observed = max(
        (int(e.get("resources", {}).get("combo_points", 0)) for e in seq),
        default=0,
    )

    # 2. Shadow Dance gains, loses, actual durations, and double-dance gap
    sd_events: list[tuple[str, float, float | None]] = []
    for l in lines:
        m_gain = re.match(
            r"^(\d+\.\d+)\s+Player '[^']+' gains Buff 'shadow_dance' \(185313\).*duration=(\d+\.\d+)",
            l,
        )
        if m_gain:
            sd_events.append(("gain", float(m_gain.group(1)), float(m_gain.group(2))))
            continue
        m_lose = re.match(
            r"^(\d+\.\d+)\s+Player '[^']+' loses Buff 'shadow_dance' \(185313\)",
            l,
        )
        if m_lose:
            sd_events.append(("lose", float(m_lose.group(1)), None))

    sd_windows: list[dict[str, float]] = []
    open_start: tuple[float, float] | None = None
    for kind, ts, dur in sd_events:
        if kind == "gain":
            open_start = (ts, dur or 0.0)
        elif kind == "lose" and open_start is not None:
            sd_windows.append(
                {
                    "start": round(open_start[0], 3),
                    "end": round(ts, 3),
                    "initial_duration": round(open_start[1], 3),
                    "actual_duration": round(ts - open_start[0], 3),
                }
            )
            open_start = None
    sd_gaps = [
        round(b["start"] - a["start"], 3)
        for a, b in zip(sd_windows, sd_windows[1:])
    ]

    # 3. Secret Technique casts & Haste-scaled cooldowns
    st_records: list[dict[str, float | bool]] = []
    for i, e in enumerate(seq):
        if e.get("name") == "secret_technique":
            nxt = seq[i + 1] if i + 1 < len(seq) else None
            st_cd = [
                c
                for c in (nxt or {}).get("cooldowns", [])
                if c.get("name") == "secret_technique"
            ]
            bl = any(b.get("name") == "bloodlust" for b in e.get("buffs", []))
            if nxt and st_cd:
                dt = float(nxt["time"]) - float(e["time"])
                effective_cd = round(dt + float(st_cd[0]["remains"]), 3)
            else:
                effective_cd = 0.0
            st_records.append(
                {
                    "time": round(float(e["time"]), 3),
                    "bloodlust": bl,
                    "observed_cooldown_sec": effective_cd,
                }
            )

    # 4. Shadow Techniques stacks & Shadowcraft (+2 stack jumps)
    sht_stacks = [
        int(m.group(1))
        for l in lines
        if (m := re.search(r"gains Buff 'shadow_techniques' \(196911\) \(stacks=(\d+)\)", l))
    ]
    sht_jumps_of_2 = 0
    prev_sht = 0
    for l in lines:
        m_g = re.search(r"gains Buff 'shadow_techniques' \(196911\) \(stacks=(\d+)\)", l)
        m_d = re.search(r"decrements Buff 'shadow_techniques' \(196911\) to (\d+)", l)
        m_l = re.search(r"loses Buff 'shadow_techniques' \(196911\)", l)
        if m_g:
            cur = int(m_g.group(1))
            if cur - prev_sht == 2:
                sht_jumps_of_2 += 1
            prev_sht = cur
        elif m_d:
            prev_sht = int(m_d.group(1))
        elif m_l:
            prev_sht = 0

    # 5. Ancient Arts triggers, consumes & Shadow Clones
    aa_gains = sum(1 for l in lines if "gains Buff 'ancient_arts' (1269163)" in l)
    aa_loses = sum(1 for l in lines if "loses Buff 'ancient_arts' (1269163)" in l)
    shadow_clone_triggers = sum(1 for l in lines if "triggers shadow clone attack" in l)
    aa_gain_entry = next(
        (
            g.get("combo_points", {})
            for g in player.get("gains", [])
            if g.get("name") == "Shadow Techniques (Ancient Arts)"
        ),
        {},
    )
    aa_cp_gain = round(float(aa_gain_entry.get("actual", 0.0)), 2)
    aa_cp_count = int(round(float(aa_gain_entry.get("count", 0.0))))

    # 6. Escalating Blade -> Coup de Grace & Relentless Strikes energy refund check
    eb_max_hits = sum(
        1 for l in lines if "gains Buff 'escalating_blade' (441786) (stacks=4)" in l
    )
    cdg_casts = sum(1 for l in lines if "performs Action 'coup_de_grace' (441776)" in l)
    cdg_rs_energies: list[float] = []
    for idx, l in enumerate(lines):
        if "performs Action 'coup_de_grace' (441776)" in l:
            for nxt_l in lines[idx + 1 : idx + 18]:
                m_rs = re.search(r"gains (\d+\.\d+) \(\d+\.\d+\) energy from Relentless Strikes", nxt_l)
                if m_rs:
                    cdg_rs_energies.append(float(m_rs.group(1)))
                    break

    # 7. Silent Storm, Supercharger, Shadow Blades
    silent_storm_events = sum(
        1
        for l in lines
        if ("'silent_storm' (385727)" in l or "refreshes silent_storm_" in l)
    )
    sc1_gains = sum(1 for l in lines if "gains Buff 'supercharge_1' (470398)" in l)
    sc2_gains = sum(1 for l in lines if "gains Buff 'supercharge_2' (470406)" in l)
    sb_durations: list[float] = []
    sb_start: float | None = None
    for l in lines:
        m_g = re.match(r"^(\d+\.\d+)\s+Player '[^']+' gains Buff 'shadow_blades' \(121471\)", l)
        m_l = re.match(r"^(\d+\.\d+)\s+Player '[^']+' loses Buff 'shadow_blades' \(121471\)", l)
        if m_g:
            sb_start = float(m_g.group(1))
        elif m_l and sb_start is not None:
            sb_durations.append(round(float(m_l.group(1)) - sb_start, 3))
            sb_start = None

    # 8. Trinkets & Midnight S2 Tier Set
    ulatek_uses = sum(1 for l in lines if "gains Buff 'voracious_heart_of_ulatek' (1297761)" in l)
    devour_morsel_hits = sum(1 for l in lines if "Action 'devour_morsel' (1305374) hits" in l)
    devoured_strength_max = max(
        (
            int(m.group(1))
            for l in lines
            if (m := re.search(r"gains Buff 'devoured_strength' \(1305376\) \(stacks=(\d+)\)", l))
        ),
        default=0,
    )
    tendril_stacks = [
        int(m.group(1))
        for l in lines
        if (m := re.search(r"gains Buff 'devastating_power' \(1310414\) \(stacks=(\d+)\)", l))
    ]
    mid2_2pc_active = "Rogue Subtlety 12.1 Class Set 2pc" in html_text
    mid2_4pc_active = "Rogue Subtlety 12.1 Class Set 4pc" in html_text

    # 9. Action source attribution (HTML sample sequence + legend + separate_stats JSON)
    html_seq = parse_html_sample_sequence(html_text)
    html_legend = parse_html_apl_legend(html_text)
    combat_seq = [r for r in html_seq if r["time"] != "Pre"]
    attributed_combat = [r for r in combat_seq if r["marker"] and r["action_list"]]
    sep_stats = [
        {
            "name": s["name"],
            "executes_mean": round(float(s.get("num_executes", {}).get("mean", 0.0)), 2),
        }
        for s in player.get("stats", [])
        if "__" in s.get("name", "")
    ]

    return {
        "max_combo_points_cap": max_cp_cap,
        "max_combo_points_observed": max_cp_observed,
        "shadow_dance": {
            "count": len(sd_windows),
            "min_actual_duration_sec": min((w["actual_duration"] for w in sd_windows), default=0.0),
            "max_actual_duration_sec": max((w["actual_duration"] for w in sd_windows), default=0.0),
            "min_gap_sec": min(sd_gaps, default=0.0),
            "first_three_windows": sd_windows[:3],
        },
        "secret_technique": {
            "cast_count": len(st_records),
            "bloodlust_cooldowns_sec": [r["observed_cooldown_sec"] for r in st_records if r["bloodlust"]],
            "non_bloodlust_cooldowns_sec": [r["observed_cooldown_sec"] for r in st_records if not r["bloodlust"]],
        },
        "shadow_techniques": {
            "gain_events": len(sht_stacks),
            "max_stacks_observed": max(sht_stacks, default=0),
            "shadowcraft_plus2_jumps": sht_jumps_of_2,
        },
        "ancient_arts": {
            "buff_gains": aa_gains,
            "buff_consumes_or_expires": aa_loses,
            "combo_points_refunded": aa_cp_gain,
            "refund_triggers": aa_cp_count,
            "shadow_clone_triggers": shadow_clone_triggers,
        },
        "coup_de_grace": {
            "escalating_blade_4stack_events": eb_max_hits,
            "coup_de_grace_casts": cdg_casts,
            "relentless_strikes_energy_refunds": cdg_rs_energies[:5],
        },
        "silent_storm_events": silent_storm_events,
        "supercharger": {
            "supercharge_1_gains": sc1_gains,
            "supercharge_2_gains": sc2_gains,
        },
        "shadow_blades": {
            "activations": len(sb_durations),
            "observed_durations_sec": sb_durations,
        },
        "trinkets": {
            "voracious_heart_of_ulatek_uses": ulatek_uses,
            "devour_morsel_hits": devour_morsel_hits,
            "devoured_strength_max_stacks": devoured_strength_max,
            "twisted_horrors_tendril_pull_stacks": tendril_stacks[0] if tendril_stacks else 0,
            "twisted_horrors_tendril_max_stacks": max(tendril_stacks, default=0),
        },
        "midnight_s2_tier_set": {
            "2pc_active": mid2_2pc_active,
            "4pc_active": mid2_4pc_active,
        },
        "action_source_attribution": {
            "json_action_sequence_len": len(seq),
            "html_combat_sequence_len": len(combat_seq),
            "html_attributed_combat_len": len(attributed_combat),
            "html_apl_legend_rules": len(html_legend),
            "json_separate_action_stats_count": len(sep_stats),
            "sample_attributed_casts": combat_seq[:8],
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Phase 6 SimC feasibility benchmarks.")
    parser.add_argument("--simc", default=None, help="Path to simc binary")
    args = parser.parse_args()

    simc_bin = find_simc(args.simc)
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Fixed 240s multi-iteration default APL
    p01_json = RESULTS_DIR / "01_default_fixed_time_240s.json"
    p01_txt = RESULTS_DIR / "01_default_fixed_time_240s.txt"
    _, out01, err01 = run_simc(
        simc_bin,
        [
            str(PROFILES_DIR / "01_default_fixed_time_240s.simc"),
            f"json2={p01_json}",
            f"output={p01_txt}",
        ],
    )
    j01 = json.loads(p01_json.read_text(encoding="utf-8"))
    pl01 = j01["sim"]["players"][0]

    # 2. Fixed 100,000,000 HP multi-iteration default APL
    p02_json = RESULTS_DIR / "02_default_fixed_100m_hp.json"
    p02_txt = RESULTS_DIR / "02_default_fixed_100m_hp.txt"
    _, out02, err02 = run_simc(
        simc_bin,
        [
            str(PROFILES_DIR / "02_default_fixed_100m_hp.simc"),
            f"json2={p02_json}",
            f"output={p02_txt}",
        ],
    )
    j02 = json.loads(p02_json.read_text(encoding="utf-8"))
    pl02 = j02["sim"]["players"][0]

    # 3. Minimal custom APL smoke test
    p03_json = RESULTS_DIR / "03_custom_apl_smoke.json"
    p03_html = RESULTS_DIR / "03_custom_apl_smoke.html"
    p03_txt = RESULTS_DIR / "03_custom_apl_smoke.txt"
    _, out03, err03 = run_simc(
        simc_bin,
        [
            str(PROFILES_DIR / "03_custom_apl_smoke.simc"),
            f"json2={p03_json},full_states=1",
            f"html={p03_html}",
            f"output={p03_txt}",
        ],
    )
    j03 = json.loads(p03_json.read_text(encoding="utf-8"))
    pl03 = j03["sim"]["players"][0]
    html03 = p03_html.read_text(encoding="utf-8", errors="ignore")
    custom_sep_stats = [
        {
            "name": s["name"],
            "executes_mean": round(float(s.get("num_executes", {}).get("mean", 0.0)), 2),
            "damage_pct": round(float(s.get("portion_amount", 0.0)) * 100.0, 2),
        }
        for s in pl03.get("stats", [])
        if "__" in s.get("name", "")
    ]

    # 4. Single-iteration detailed trace (log=1 + full_states + html + separate_stats)
    p04_json = RESULTS_DIR / "04_trace_1iter_seed.json"
    p04_html = RESULTS_DIR / "04_trace_1iter_seed.html"
    p04_log = RESULTS_DIR / "04_trace_1iter_seed.log"
    _, out04, err04 = run_simc(
        simc_bin,
        [
            str(PROFILES_DIR / "04_trace_1iter_seed.simc"),
            f"json2={p04_json},full_states=1",
            f"html={p04_html}",
            f"output={p04_log}",
        ],
    )
    j04 = json.loads(p04_json.read_text(encoding="utf-8"))
    log04 = p04_log.read_text(encoding="utf-8", errors="ignore")
    html04 = p04_html.read_text(encoding="utf-8", errors="ignore")
    trace_audit = audit_trace_mechanisms(log04, j04, html04)

    # 5. Determinism verification (threads=1 exact repeat vs threads=4 deterministic=0/1)
    det_results: dict[str, dict[str, float | int]] = {}
    for label, extra in (
        ("threads1_det1_a", ["iterations=101", "threads=1", "deterministic=1"]),
        ("threads1_det1_b", ["iterations=101", "threads=1", "deterministic=1"]),
        ("threads4_det0_a", ["iterations=101", "threads=4", "deterministic=0"]),
        ("threads4_det0_b", ["iterations=101", "threads=4", "deterministic=0"]),
        ("threads4_det1_a", ["iterations=101", "threads=4", "deterministic=1"]),
        ("threads4_det1_b", ["iterations=101", "threads=4", "deterministic=1"]),
    ):
        out_j = RESULTS_DIR / f"05_det_{label}.json"
        run_simc(
            simc_bin,
            [
                str(PROFILES_DIR / "01_default_fixed_time_240s.simc"),
                *extra,
                "report_iteration_data=0",
                f"json2={out_j}",
                "output=/dev/null",
            ],
        )
        jd = json.loads(out_j.read_text(encoding="utf-8"))
        dps_d = jd["sim"]["players"][0]["collected_data"]["dps"]
        det_results[label] = {
            "count": int(dps_d["count"]),
            "mean": float(dps_d["mean"]),
            "std_dev": float(dps_d["std_dev"]),
        }

    # Build final summary JSON
    bs = pl01["collected_data"]["buffed_stats"]
    summary = {
        "simc": {
            "version": j01.get("version"),
            "report_version": j01.get("report_version"),
            "git_branch": j01.get("git_branch"),
            "git_revision": j01.get("git_revision"),
            "build_date": j01.get("build_date"),
            "no_networking": j01.get("no_networking"),
            "dbc_version_used": j01["sim"]["options"]["dbc"]["version_used"],
            "wow_version": j01["sim"]["options"]["dbc"]["Live"]["wow_version"],
            "live_dbc": j01["sim"]["options"]["dbc"]["Live"],
        },
        "profile": {
            "name": pl01["name"],
            "source_wcl": "kbFvg7yYjaTh3zAr#fight=8 (Didada, Actor 34, +24 Golden Serpent)",
            "level": pl01["level"],
            "race": pl01["race"],
            "specialization": pl01["specialization"],
            "exported_talent_string": pl01.get("talents"),
            "buffed_stats": {
                "agility": bs["attribute"]["agility"],
                "stamina": bs["attribute"]["stamina"],
                "crit_rating": bs["stats"]["crit_rating"],
                "crit_pct": round(bs["stats"]["crit_pct"] * 100.0, 2),
                "haste_rating": bs["stats"]["haste_rating"],
                "haste_pct": round(bs["stats"]["haste_pct"] * 100.0, 2),
                "mastery_rating": bs["stats"]["mastery_rating"],
                "mastery_pct": round(bs["stats"]["mastery_pct"] * 100.0, 2),
                "versatility_rating": bs["stats"]["versatility_rating"],
                "versatility_pct": round(bs["stats"]["versatility_pct"] * 100.0, 2),
                "speed_rating": bs["stats"]["speed_rating"],
                "leech_rating": bs["stats"]["leech_rating"],
                "avoidance_rating": bs["stats"]["avoidance_rating"],
            },
            "warnings": extract_warnings(out01, err01),
        },
        "benchmarks": {
            "01_default_fixed_time_240s": {
                "profile": paths.display(PROFILES_DIR / "01_default_fixed_time_240s.simc"),
                "seed_configured": 20261206,
                "seed_final_iteration": j01["sim"]["options"]["seed"],
                "iterations_requested": 501,
                "fixed_time": j01["sim"]["options"]["fixed_time"],
                "max_time": j01["sim"]["options"]["max_time"],
                "vary_combat_length": j01["sim"]["options"]["vary_combat_length"],
                "dps": summarize_dps_block(pl01["collected_data"]["dps"]),
                "dps_quantiles": quantiles_from_iteration_data(j01),
                "fight_length": summarize_length_block(j01["sim"]["statistics"]["simulation_length"]),
            },
            "02_default_fixed_100m_hp": {
                "profile": paths.display(PROFILES_DIR / "02_default_fixed_100m_hp.simc"),
                "seed_configured": 20261206,
                "seed_final_iteration": j02["sim"]["options"]["seed"],
                "iterations_requested": 501,
                "fixed_time": j02["sim"]["options"]["fixed_time"],
                "target_health": j02["sim"]["overrides"].get("target_health"),
                "vary_combat_length": j02["sim"]["options"]["vary_combat_length"],
                "dps": summarize_dps_block(pl02["collected_data"]["dps"]),
                "dps_quantiles": quantiles_from_iteration_data(j02),
                "time_to_kill_sec": summarize_length_block(j02["sim"]["statistics"]["simulation_length"]),
                "total_damage": {
                    "min": round(float(pl02["collected_data"]["dmg"]["min"]), 1),
                    "mean": round(float(pl02["collected_data"]["dmg"]["mean"]), 1),
                    "max": round(float(pl02["collected_data"]["dmg"]["max"]), 1),
                },
            },
            "03_custom_apl_smoke": {
                "profile": paths.display(PROFILES_DIR / "03_custom_apl_smoke.simc"),
                "seed_configured": 20261206,
                "seed_final_iteration": j03["sim"]["options"]["seed"],
                "iterations_requested": 201,
                "warnings": extract_warnings(out03, err03),
                "dps": summarize_dps_block(pl03["collected_data"]["dps"]),
                "dps_quantiles": quantiles_from_iteration_data(j03),
                "separate_action_stats": custom_sep_stats,
                "html_apl_legend": parse_html_apl_legend(html03),
            },
            "04_trace_1iter_seed": {
                "profile": paths.display(PROFILES_DIR / "04_trace_1iter_seed.simc"),
                "seed_configured": 20261206,
                "seed_final_iteration": j04["sim"]["options"]["seed"],
                "max_time": j04["sim"]["options"]["max_time"],
                "log_lines": len(log04.splitlines()),
                "dps": round(float(j04["sim"]["players"][0]["collected_data"]["dps"]["mean"]), 2),
                "mechanisms_audit": trace_audit,
            },
            "05_determinism_check": {
                "runs": det_results,
                "threads1_det1_exact_match": (
                    det_results["threads1_det1_a"]["mean"] == det_results["threads1_det1_b"]["mean"]
                    and det_results["threads1_det1_a"]["std_dev"] == det_results["threads1_det1_b"]["std_dev"]
                ),
                "threads4_det0_exact_match": (
                    det_results["threads4_det0_a"]["mean"] == det_results["threads4_det0_b"]["mean"]
                ),
                "threads4_det1_abs_diff": abs(
                    det_results["threads4_det1_a"]["mean"] - det_results["threads4_det1_b"]["mean"]
                ),
            },
        },
    }

    paths.write_json(SUMMARY_PATH, summary)
    print(f"Wrote {paths.display(SUMMARY_PATH)}")
    print(json.dumps({
        "wow_version": summary["simc"]["wow_version"],
        "git_revision": summary["simc"]["git_revision"],
        "01_fixed_240s_dps": summary["benchmarks"]["01_default_fixed_time_240s"]["dps"]["mean"],
        "02_100m_hp_dps": summary["benchmarks"]["02_default_fixed_100m_hp"]["dps"]["mean"],
        "02_100m_hp_ttk": summary["benchmarks"]["02_default_fixed_100m_hp"]["time_to_kill_sec"]["mean"],
        "03_custom_smoke_dps": summary["benchmarks"]["03_custom_apl_smoke"]["dps"]["mean"],
        "05_threads1_exact": summary["benchmarks"]["05_determinism_check"]["threads1_det1_exact_match"],
        "05_threads4_det0_exact": summary["benchmarks"]["05_determinism_check"]["threads4_det0_exact_match"],
        "05_threads4_det1_diff": summary["benchmarks"]["05_determinism_check"]["threads4_det1_abs_diff"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
