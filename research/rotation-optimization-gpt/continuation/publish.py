"""Publish compact continuation evidence, resource accounting and static figures."""
import argparse
from collections import Counter
from datetime import datetime, timezone
from html import escape
import json
import os
import platform
from pathlib import Path
import re
from statistics import mean
import sys

from battle_analysis.paths import write_json

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from experiment import OUTPUT, PROJECT

EVIDENCE = PROJECT / "continuation/evidence"
FILES = (
    "v1-holdout", "curve", "evolution", "windows", "priming", "robust", "waves", "wcl",
    "v2-holdout", "v2-sensitivity", "v2-ablation", "v2-priority",
    "model-probe", "real-build", "real-build-sources", "tail",
)
WALL_START = datetime.fromisoformat("2026-12-07T08:14:17+00:00")
ARM_COLORS = {"archive": "#748399", "candidate": "#007768", "endpoint_muted": "#a64a32"}


def read(name):
    return json.loads((OUTPUT / f"continuation-{name}.json").read_text())


def compact(name, data):
    if name == "curve":
        data.pop("runs")
    for row in data.get("runs", []):
        row.pop("stats", None)
        row.pop("alignment_first_iteration", None)
        if name in ("v2-ablation", "v2-sensitivity"):
            row.pop("buffs", None)
            row.pop("actions", None)
    return data


def resource_accounting(original_session):
    historical = json.loads((PROJECT / "evidence/resources.json").read_text())
    totals = Counter()
    details = {}
    for part in sorted(OUTPUT.glob("continuation-*")):
        counts = Counter()
        if not part.is_dir():
            continue
        for job in sorted(path for path in part.iterdir() if path.is_dir()):
            metric = job / "metrics.json"
            raw = job / "raw.json"
            if metric.exists():
                value = json.loads(metric.read_text())
                counts.update({"jobs": 1, "measured_iterations": value["iterations"],
                               "cpu_seconds": value["cpu_seconds"], "summed_wall_seconds": value["wall_seconds"]})
            elif "--95" in job.name and raw.is_file():
                data = json.loads(raw.read_text())
                value = data["sim"]["players"][0]["collected_data"]["dps"]["count"]
                timing = (job / "run.log").read_text()
                seconds = sum(float(v) for v in re.findall(r"^(?:user|sys) (\d+\.\d+)\s*$", timing, re.M))
                counts.update({"jobs": 1, "discarded_odd_report": value, "cpu_seconds": seconds})
        if counts:
            details[part.name] = dict(counts)
            totals.update(counts)
    for row in [totals, *details.values()]:
        for key in ("cpu_seconds", "summed_wall_seconds"):
            if key in row:
                row[key] = round(row[key], 2)
    prior = historical["counted_persisted_simc"]
    manual = historical["known_successful_jobs_not_in_persisted_counts"]
    rollup = {
        "known_effective_iterations": (
            prior["effective_iterations"] + manual["superseded_invalid_wave_effective_iterations"]
            + manual["standalone_single_iteration_probes"] + totals["measured_iterations"] + totals["discarded_odd_report"]
        ),
        "known_simc_jobs": (
            prior["simc_jobs"] + manual["superseded_invalid_wave_jobs"]
            + manual["standalone_single_iteration_probes"] + totals["jobs"]
        ),
        "measured_cpu_seconds": round(prior["summed_cpu_seconds"] + totals["cpu_seconds"], 2),
    }
    snapshot = datetime.now(timezone.utc)
    probe_logs = (OUTPUT / "continuation-simc-probe-build").glob("*.log")
    probe_build_cpu = sum(float(v) for log in probe_logs
                          for v in re.findall(r"^(?:user|sys) (\d+\.\d+)\s*$", log.read_text(), re.M))
    resources = {
        "snapshot_utc": snapshot.isoformat(timespec="seconds"),
        "platform": platform.platform(),
        "probe_build_cpu_seconds": round(probe_build_cpu, 2),
        "logical_cpus": os.cpu_count(),
        "continuation": dict(totals),
        "per_batch": details,
        "cumulative_since_v1": rollup,
        "raw_and_intermediate_bytes": sum(p.stat().st_size for p in OUTPUT.rglob("*") if p.is_file()),
        "boundary": "Lower bound. Replaced raw logs from retries after telemetry parsing errors may omit CPU and iterations.",
    }
    if original_session:
        resources.update({
            "model": "gpt-6.2-sol",
            "reasoning_effort": "high",
            "subagents": 0,
            "started_utc": WALL_START.isoformat(),
            "continuation_wall_seconds": round((snapshot - WALL_START).total_seconds()),
            "cumulative_research_wall_seconds": historical["elapsed_seconds"] + round((snapshot - WALL_START).total_seconds()),
            "wcl_graphql_downloads": len(list((OUTPUT / "continuation-wcl").glob("*/*.request.json"))),
            "wcl_oauth_requests": 1,
        })
    return resources


def begin_chart(width, height, title, subtitle):
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        f'<rect width="{width}" height="{height}" fill="#fcfdff"/>',
        '<g fill="#19283d" font-family="Helvetica, Arial, sans-serif">',
        f'<text x="24" y="33" font-size="22" font-weight="700">{escape(title)}</text>',
        f'<text x="24" y="57" font-size="13">{escape(subtitle)}</text>',
    ]


def write_chart(lines, name):
    (EVIDENCE / name).write_text("\n".join(lines + ["</g>", "</svg>"]) + "\n")


def duration_chart():
    curves = read("curve")["comparisons"]
    shown = ("archive", "candidate", "endpoint_muted")
    values = [data[arm]["relative_pct"] for key, data in curves.items()
              if key.startswith(("curve-1t-", "curve-2t-", "curve-5t-")) for arm in shown]
    lo, hi = min(-4, int(min(values)) - 1), max(5, int(max(values)) + 1)
    width, height = 1060, 435
    svg = begin_chart(width, height, "DPS by fight length", "Relative to SimC default · development diagnostics · 600 fights per arm and duration")
    for index, arm in enumerate(shown):
        x = 27 + 225 * index
        labels = {"archive": "Archived v1", "candidate": "Frozen v2", "endpoint_muted": "Default without end rules"}
        svg.extend([
            f'<path d="M{x} 82h25" stroke="{ARM_COLORS[arm]}" stroke-width="3"/>',
            f'<text x="{x+31}" y="86" font-size="13">{labels[arm]}</text>',
        ])
    for index, targets in enumerate((1, 2, 5)):
        x0, xsize, y0, ysize = 55 + index * 348, 286, 139, 240
        x = lambda sec: x0 + xsize * (sec - 109) / (305 - 109)
        y = lambda percent: y0 + ysize * (hi - percent) / (hi - lo)
        svg.append(f'<text x="{x0}" y="{y0-13}" font-size="16" font-weight="700">{targets} target{"s" if targets > 1 else ""}</text>')
        for pct in range(lo, hi + 1):
            if pct % 2:
                continue
            shade = "#9caabd" if pct == 0 else "#e3e9f1"
            svg.append(f'<path d="M{x0} {y(pct):.1f}h{xsize}" stroke="{shade}"/>')
            if not index:
                svg.append(f'<text x="{x0-9}" y="{y(pct)+4:.1f}" text-anchor="end" font-size="11">{pct:+d}%</text>')
        for sec in (109, 151, 193, 249, 305):
            svg.append(f'<text x="{x(sec):.1f}" y="{y0+ysize+18}" text-anchor="middle" font-size="11">{sec}s</text>')
        for arm in shown:
            points = sorted((int(key.rsplit("-", 1)[1]), data[arm]["relative_pct"])
                            for key, data in curves.items() if key.startswith(f"curve-{targets}t-"))
            coords = " ".join(f"{x(sec):.1f},{y(value):.1f}" for sec, value in points)
            svg.append(f'<polyline fill="none" stroke="{ARM_COLORS[arm]}" stroke-width="2" points="{coords}"/>')
            for sec, value in points:
                svg.append(f'<circle cx="{x(sec):.1f}" cy="{y(value):.1f}" r="2.6" fill="{ARM_COLORS[arm]}"/>')
    write_chart(svg, "duration-effects.svg")
    return {
        str(n): {arm: mean(v[arm]["relative_pct"] for k, v in curves.items() if k.startswith(f"curve-{n}t-"))
                 for arm in shown}
        for n in (1, 2, 5)
    }


def holdout_chart():
    result = read("v2-holdout")["comparisons"]
    labels = {
        "s144": "1 target · 144 s", "s318": "1 target · 318 s · haste", "h116": "116M health · DPS",
        "d211m": "2 targets · 211 s · mastery", "d273": "2 targets · 273 s",
        "p263": "6 targets · 263 s", "w289h": "Add waves · 289 s · haste",
    }
    colors = {"v1": "#748399", "v2": "#007768"}
    effects = [
        100 * mark / arm["dps"]["reference"] for v in result.values() for arm in v.values()
        for mark in arm["dps"]["interval"]
    ]
    lo, hi = min(-2, int(min(effects)) - 1), max(3, int(max(effects)) + 1)
    x = lambda value: 310 + 600 * ((value - lo) / (hi - lo))
    svg = begin_chart(980, 460, "Frozen v2 on independent holdout",
                      "DPS change versus built-in default · 6,000 fights per arm and scenario · adjusted 95% intervals")
    for i, (arm, label) in enumerate((("v1", "Archived v1"), ("v2", "Frozen v2"))):
        pos = 27 + i * 151
        svg.extend([
            f'<circle cx="{pos+3}" cy="84" r="4" fill="{colors[arm]}"/>',
            f'<text x="{pos+13}" y="88" font-size="13">{label}</text>',
        ])
    for pct in range(lo, hi + 1):
        shade = "#9caabd" if pct == 0 else "#e3e9f1"
        svg.extend([
            f'<path d="M{x(pct):.1f} 108V418" stroke="{shade}"/>',
            f'<text x="{x(pct):.1f}" y="440" text-anchor="middle" font-size="11">{pct:+d}%</text>',
        ])
    for i, (name, label) in enumerate(labels.items()):
        y = 129 + 44 * i
        svg.append(f'<text x="24" y="{y+4}" font-size="14">{label}</text>')
        for j, arm in enumerate(("v1", "v2")):
            center = y - 7 + j * 14
            data = result[name][arm]["dps"]
            bounds = [100 * v / data["reference"] for v in data["interval"]]
            p = data["relative_pct"]
            svg.append(f'<path d="M{x(bounds[0]):.1f} {center}H{x(bounds[1]):.1f}" stroke="{colors[arm]}" stroke-width="2"/>')
            svg.append(f'<circle cx="{x(p):.1f}" cy="{center}" r="4" fill="{colors[arm]}"/>')
            if arm == "v2":
                svg.append(f'<text x="{x(bounds[1])+9:.1f}" y="{center+4}" fill="{colors[arm]}" font-size="12">{p:+.2f}%</text>')
    write_chart(svg, "v2-holdout-effects.svg")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original-session", action="store_true")
    args = parser.parse_args()
    EVIDENCE.mkdir(exist_ok=True)
    for name in FILES:
        write_json(EVIDENCE / f"{name}.json", compact(name, read(name)))
    write_json(EVIDENCE / "resources.json", resource_accounting(args.original_session))
    write_json(EVIDENCE / "duration-aggregates.json", duration_chart())
    holdout_chart()


if __name__ == "__main__":
    main()
