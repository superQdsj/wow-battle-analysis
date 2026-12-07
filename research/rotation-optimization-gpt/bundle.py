"""Publish compact summaries and a chart from reconciled development runs."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
import os
import platform
from subprocess import check_output

from battle_analysis.paths import display, write_json
from experiment import OUTPUT, PROJECT

EVIDENCE = PROJECT / "evidence"
STARTED = datetime.fromisoformat("2026-12-07T07:34:22+00:00")
BATCHES = (
    "calibrate", "qualification", "ablation_2x2x2", "ablation_one_factor", "priority_trace",
    "search-1", "search-2", "search-confirm", "search-winner",
    "refine-1", "refine-2", "refine-confirm", "refine-winner",
    "targeted-1", "targeted-2", "targeted-confirm", "targeted-winner", "wcl-spends",
)


def collect(original_session):
    EVIDENCE.mkdir(exist_ok=True)
    for name in BATCHES:
        data = json.loads((OUTPUT / f"{name}.json").read_text())
        if isinstance(data, dict) and "runs" in data:
            for row in data["runs"]:
                row.pop("alignment_first_iteration", None)
                row.pop("stats", None)
                if name.startswith("ablation"):
                    row.pop("actions", None)
                    row.pop("buffs", None)
        write_json(EVIDENCE / f"{name}.json", data)
    rows = []
    for path in OUTPUT.glob("*/*/metrics.json"):
        entry = json.loads(path.read_text())
        rows.append((path.parent.parent.name, entry))
    per_batch = {}
    for name, row in rows:
        counts = per_batch.setdefault(name, Counter())
        counts.update({
            "simc_jobs": 1,
            "effective_iterations": row["iterations"],
            "iterations_requested": row["iterations"] + (name != "priority_trace"),
            "summed_cpu_seconds": row["cpu_seconds"],
            "summed_job_wall_seconds": row["wall_seconds"],
        })
    ended = datetime.now(timezone.utc)
    totals = Counter()
    for counts in per_batch.values():
        totals.update(counts)
    for counts in [totals, *per_batch.values()]:
        for key in ("summed_cpu_seconds", "summed_job_wall_seconds"):
            counts[key] = round(counts[key], 2)
    resources = {
        "wall_snapshot_utc": ended.isoformat(timespec="seconds"),
        "runtime_machine": platform.platform(),
        "logical_cpus": os.cpu_count(),
        "counted_persisted_simc": totals,
        "raw_and_intermediate_bytes": sum(p.stat().st_size for p in OUTPUT.rglob("*") if p.is_file()),
        "per_batch": dict(sorted(per_batch.items())),
    }
    if platform.system() == "Darwin":
        resources.update({
            "cpu": check_output(["sysctl", "-n", "machdep.cpu.brand_string"], text=True).strip(),
            "memory_bytes": int(check_output(["sysctl", "-n", "hw.memsize"], text=True)),
        })
    if original_session:
        resources.update({
            "model": "gpt-6.2-sol",
            "reasoning_effort": "high",
            "runtime": "T3 Code / Codex",
            "subagents": 0,
            "wall_start_utc": STARTED.isoformat(),
            "elapsed_seconds": round((ended - STARTED).total_seconds()),
            "known_successful_jobs_not_in_persisted_counts": {
                "superseded_invalid_wave_jobs": 30,
                "superseded_invalid_wave_effective_iterations": 28500,
                "standalone_single_iteration_probes": 2,
            },
            "attempts_failed_before_simulation": 3,
            "scope": (
                "Persisted metrics include exploration and diagnostic runs. Earlier wave diagnostics "
                "with plain Patchwerk are included in resource counts and excluded from evidence. "
                "Superseded wave runs and two manual trace probes have no complete resource totals."
            ),
            "wcl_api_requests": 0,
        })
    write_json(EVIDENCE / "resources.json", resources)


def chart():
    data = json.loads((EVIDENCE / "qualification.json").read_text())["comparisons"]
    labels = {
        "single": "1 target · 240 s",
        "mid": "2 targets · 201 s",
        "cleave": "4 targets · 162 s",
        "waves_smoke": "Add waves + downtime · 100 s",
        "health_smoke": "41M health · DPS",
        "mechanic_duo": "2 targets · 184 s · bugs off",
        "mechanic_duo_default": "2 targets · 184 s · default",
        "mechanic_single": "1 target · 184 s · bugs off",
    }
    left, step = 318, 99

    def x(value):
        return left + (value + 2) * step

    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="935" height="435" viewBox="0 0 935 435">',
        '<rect width="935" height="435" fill="#fbfcfe"/>',
        '<g font-family="Helvetica, Arial, sans-serif" fill="#172438">',
        '<text x="27" y="38" font-size="22" font-weight="700">Frozen candidate vs. SimC default</text>',
        '<text x="27" y="63" font-size="14">Relative DPS change, % · Development and diagnostics · 2,850 fights per arm and scene</text>',
    ]
    for tick in range(-2, 5):
        xpos = x(tick)
        color = "#7a879b" if tick == 0 else "#dce3ee"
        svg.append(f'<path d="M{xpos} 84V391" stroke="{color}"/>')
        svg.append(f'<text x="{xpos}" y="409" text-anchor="middle" font-size="13">{tick:+d}%</text>')
    for index, (key, label) in enumerate(labels.items()):
        y = 107 + index * 38
        result = data[key]["candidate"]["dps"]
        effect = result["relative_pct"]
        lo, hi = (100 * bound / result["reference"] for bound in result["interval"])
        color = "#147062" if effect > 0 else "#a74330"
        svg.extend([
            f'<text x="27" y="{y + 5}" font-size="14">{label}</text>',
            f'<path d="M{x(lo)} {y}H{x(hi)} M{x(lo)} {y-4}V{y+4} M{x(hi)} {y-4}V{y+4}" stroke="{color}" stroke-width="2"/>',
            f'<circle cx="{x(effect)}" cy="{y}" r="5" fill="{color}"/>',
            f'<text x="{x(hi)+11}" y="{y+5}" font-size="13" fill="{color}">{effect:+.2f}%</text>',
        ])
    svg.append("</g></svg>")
    (EVIDENCE / "dps-effects.svg").write_text("\n".join(svg) + "\n")
    print(display(EVIDENCE / "dps-effects.svg"))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--original-session", action="store_true",
                     help="Include manual resource accounting for the original GPT worktree run.")
    collect(cli.parse_args().original_session)
    chart()
