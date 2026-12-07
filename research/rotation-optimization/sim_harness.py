"""SimulationCraft experiment harness for Phase 8.5 (research/rotation-optimization).

Provides deterministic, reproducible SimC execution, exact per-iteration statistics,
Welch two-sample t-tests, fairness/warning/marker audits, and ability/buff diffing.
"""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any

from battle_analysis import paths

SIMC_BIN = Path(os.environ.get("SIMC_BIN", Path.home() / ".local" / "bin" / "simc"))
REPO_ROOT = paths.REPO_ROOT
DIDADA_BASE = REPO_ROOT / "research" / "simc-feasibility" / "profiles" / "didada_base.simc"

# Known harmless item warnings documented in Phase 6 (allowed on didada_base.simc)
ALLOWED_ITEM_WARNINGS = (
    "Chosen Bloodslayer's Banded Poncho",
    "Band of the Swarmcaller",
    "Rune of Unleashed Fire",
)

# Strict Exploration vs Holdout seeds
DEV_SEED_FAST = 20261299
DEV_SEED_CONFIRM = 20261298
PHASE8_OFFICIAL_SEEDS = (20261206, 20261213, 20261220)
HOLDOUT_SEEDS = (20270101, 20270102, 20270103)


@dataclass
class Scenario:
    name: str
    fixed_time: int = 1
    max_time: int = 240
    vary_combat_length: float = 0.0
    target_health: int | None = None
    desired_targets: int = 1
    fight_style: str = "Patchwerk"
    bugs: int = 1
    profile_path: Path = DIDADA_BASE
    extra_options: tuple[str, ...] = ()


@dataclass
class SimResult:
    label: str
    scenario: str
    seed: int
    iterations: int
    dps_mean: float
    dps_std: float
    dps_ci95: float
    dps_p05: float
    dps_p50: float
    dps_p95: float
    ttk_mean: float
    ttk_std: float
    ttk_ci95: float
    ttk_max: float
    dmg_min: float
    waiting_time: float
    non_item_warnings: list[str]
    folded_markers: int
    ability_dps: dict[str, float]
    compound_dps: dict[str, float]
    ability_uses: dict[str, float]
    buff_uptime: dict[str, float]
    buff_procs: dict[str, float]
    resource_overflow: dict[str, float]


def _percentile(sorted_vals: list[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = (len(sorted_vals) - 1) * p
    lo = int(math.floor(idx))
    hi = int(math.ceil(idx))
    if lo == hi:
        return sorted_vals[lo]
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (idx - lo)


def welch_test(a: SimResult, b: SimResult) -> dict[str, float]:
    """Compare candidate `a` minus baseline `b` via conservative two-sample Welch t-test."""
    diff = a.dps_mean - b.dps_mean
    pct = (diff / b.dps_mean * 100.0) if b.dps_mean else 0.0
    se_a = a.dps_std / math.sqrt(a.iterations) if a.iterations > 0 else 0.0
    se_b = b.dps_std / math.sqrt(b.iterations) if b.iterations > 0 else 0.0
    se = math.sqrt(se_a * se_a + se_b * se_b)
    ci95 = 1.96 * se
    t_stat = diff / se if se > 0 else 0.0
    # Two-sided normal approximation (exact for N >= 500)
    p_val = math.erfc(abs(t_stat) / math.sqrt(2.0)) if se > 0 else 1.0
    return {
        "diff_dps": diff,
        "diff_pct": pct,
        "se": se,
        "ci95": ci95,
        "t_stat": t_stat,
        "p_value": p_val,
    }


def _build_simc_text(
    scenario: Scenario,
    apl_text: str | None,
    seed: int,
    effective_iterations: int,
    json_out: Path,
    html_out: Path | None = None,
) -> str:
    lines = [
        f"fight_style={scenario.fight_style}",
        f"desired_targets={scenario.desired_targets}",
        f"fixed_time={scenario.fixed_time}",
        f"max_time={scenario.max_time}",
        f"vary_combat_length={scenario.vary_combat_length}",
        f"seed={seed}",
        "deterministic=1",
        "threads=1",
        f"iterations={effective_iterations + 1}",
        "report_iteration_data=0.5",
        "separate_stats_by_actions=1",
        "optimal_raid=1",
    ]
    if scenario.target_health is not None:
        lines.append(f"override.target_health={scenario.target_health}")
    lines.extend(scenario.extra_options)
    lines.append(f"input={scenario.profile_path}")
    if scenario.bugs == 0:
        lines.append("bugs=0")
    if apl_text is not None:
        lines.append("")
        lines.append("# Custom APL override")
        lines.append(apl_text.strip())
    lines.append("")
    lines.append(f"json2={json_out}")
    if html_out is not None:
        lines.append("report_details=1")
        lines.append(f"html={html_out}")
    return "\n".join(lines) + "\n"


def run_sim(
    label: str,
    apl_text: str | None,
    scenario: Scenario,
    seed: int = DEV_SEED_FAST,
    effective_iterations: int = 500,
    keep_html: Path | None = None,
) -> SimResult:
    """Execute SimC deterministically and parse comprehensive metrics."""
    assert SIMC_BIN.is_file(), f"SimC binary not found at {SIMC_BIN}"
    with tempfile.TemporaryDirectory(prefix="simc_opt_") as tmp:
        tmp_dir = Path(tmp)
        simc_file = tmp_dir / "run.simc"
        json_out = tmp_dir / "out.json"
        simc_file.write_text(
            _build_simc_text(scenario, apl_text, seed, effective_iterations, json_out, keep_html),
            encoding="utf-8",
        )
        proc = subprocess.run(
            [str(SIMC_BIN), str(simc_file)],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"SimC failed ({proc.returncode}) for {label}:\nSTDOUT:\n{proc.stdout[-1500:]}\nSTDERR:\n{proc.stderr[-1500:]}"
            )
        raw_warnings = []
        for line in (proc.stdout + "\n" + proc.stderr).splitlines():
            s = line.strip()
            if not s:
                continue
            if any(tok in s for tok in ("Warning:", "Error:", "Implementation Not Yet Verified")):
                if not any(ok in s for ok in ALLOWED_ITEM_WARNINGS):
                    raw_warnings.append(s)

        data = json.loads(json_out.read_text(encoding="utf-8"))

    player = data["sim"]["players"][0]
    cd = player["collected_data"]
    dps_obj = cd["dps"]
    dps_mean = float(dps_obj["mean"])
    dps_std = float(dps_obj.get("std_dev", 0.0))
    n = int(dps_obj.get("count", effective_iterations))
    dps_ci95 = 1.96 * dps_std / math.sqrt(n) if n > 0 else 0.0

    # Extract per-iteration DPS for exact quantiles
    it_data = data["sim"].get("iteration_data", {})
    iter_dps = []
    for bucket in ("low", "high"):
        for item in it_data.get(bucket, []):
            iter_dps.append(float(item["metric"]))
    iter_dps.sort()
    p05 = _percentile(iter_dps, 0.05) if iter_dps else dps_mean
    p50 = _percentile(iter_dps, 0.50) if iter_dps else dps_mean
    p95 = _percentile(iter_dps, 0.95) if iter_dps else dps_mean

    fl = cd.get("fight_length", {})
    ttk_mean = float(fl.get("mean", scenario.max_time))
    ttk_std = float(fl.get("std_dev", 0.0))
    ttk_ci95 = 1.96 * ttk_std / math.sqrt(n) if n > 0 else 0.0
    ttk_max = float(fl.get("max", ttk_mean))

    dmg_min = float(cd.get("dmg", {}).get("min", 0.0))
    waiting_time = float(cd.get("waiting_time", {}).get("mean", 0.0))

    # Aggregate ability stats & detect folded markers (ending with '__.')
    ability_dps: dict[str, float] = {}
    compound_dps: dict[str, float] = {}
    ability_uses: dict[str, float] = {}
    folded_markers = 0
    for st in player.get("stats", []):
        name = st["name"]
        if name.endswith("__."):
            folded_markers += 1
        base_name = name.split("__")[0]
        aps = st.get("portion_aps", 0.0)
        if isinstance(aps, dict):
            aps = aps.get("mean", 0.0)
        ca = float(st.get("compound_amount", 0.0))
        uses = st.get("num_executes", 0.0)
        if isinstance(uses, dict):
            uses = uses.get("mean", 0.0)
        if aps:
            ability_dps[base_name] = ability_dps.get(base_name, 0.0) + float(aps)
        if ca and ttk_mean > 0:
            compound_dps[base_name] = compound_dps.get(base_name, 0.0) + ca / ttk_mean
        if uses:
            ability_uses[base_name] = ability_uses.get(base_name, 0.0) + float(uses)

    buff_uptime: dict[str, float] = {}
    buff_procs: dict[str, float] = {}
    for bf in player.get("buffs", []):
        buff_uptime[bf["name"]] = float(bf.get("uptime", 0.0))
        buff_procs[bf["name"]] = float(bf.get("start_count", 0.0))

    res_overflow: dict[str, float] = {}
    for g in player.get("gains", []):
        for res_name, obj in g.items():
            if isinstance(obj, dict) and "overflow" in obj:
                res_overflow[res_name] = res_overflow.get(res_name, 0.0) + float(obj["overflow"])

    return SimResult(
        label=label,
        scenario=scenario.name,
        seed=seed,
        iterations=n,
        dps_mean=dps_mean,
        dps_std=dps_std,
        dps_ci95=dps_ci95,
        dps_p05=p05,
        dps_p50=p50,
        dps_p95=p95,
        ttk_mean=ttk_mean,
        ttk_std=ttk_std,
        ttk_ci95=ttk_ci95,
        ttk_max=ttk_max,
        dmg_min=dmg_min,
        waiting_time=waiting_time,
        non_item_warnings=raw_warnings,
        folded_markers=folded_markers,
        ability_dps=ability_dps,
        compound_dps=compound_dps,
        ability_uses=ability_uses,
        buff_uptime=buff_uptime,
        buff_procs=buff_procs,
        resource_overflow=res_overflow,
    )


def format_comparison(cand: SimResult, base: SimResult) -> str:
    w = welch_test(cand, base)
    return (
        f"{cand.label:34s} | DPS={cand.dps_mean:9.1f} ± {cand.dps_ci95:5.1f} "
        f"| Δ={w['diff_dps']:+8.1f} ({w['diff_pct']:+5.2f}%, p={w['p_value']:.2e}) "
        f"| TTK={cand.ttk_mean:6.2f}s | wait={cand.waiting_time:4.2f}s | warn={len(cand.non_item_warnings)} fold={cand.folded_markers}"
    )


def top_ability_diffs(cand: SimResult, base: SimResult, top_k: int = 12, use_compound: bool = True) -> list[tuple[str, float, float, float]]:
    d_c = cand.compound_dps if use_compound else cand.ability_dps
    d_b = base.compound_dps if use_compound else base.ability_dps
    keys = set(d_c) | set(d_b)
    diffs = []
    for k in keys:
        d = d_c.get(k, 0.0) - d_b.get(k, 0.0)
        u_c = cand.ability_uses.get(k, 0.0)
        u_b = base.ability_uses.get(k, 0.0)
        diffs.append((k, d, u_c, u_b))
    diffs.sort(key=lambda x: abs(x[1]), reverse=True)
    return diffs[:top_k]
