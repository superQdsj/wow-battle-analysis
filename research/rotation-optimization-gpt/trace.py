"""Check damage to the first target in development traces against SimC's totals."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import itertools
import json
import math
from pathlib import Path
import re
from shutil import which
from statistics import mean, stdev
import subprocess
import time

from battle_analysis.paths import write_json
from experiment import OUTPUT, PROJECT, SCENARIOS, SIMC_COMMIT, digest, render

DAMAGE = re.compile(
    r"Player 'Didada_Sample_Subtlety' Action '[^']+' \(\d+\) "
    r"(?:hits|ticks \([^)]*\) on) Enemy '([^']+)' for ([\d.eE+-]+) \w+ damage"
)
SEEDS = range(857113, 857145)


def extract(log):
    sums = Counter()
    for target, damage in DAMAGE.findall(log):
        sums[target] += float(damage)
    return sums


def trace(binary, key, arm, apl, seed, batch="priority_trace"):
    scenario = SCENARIOS[key]
    target = OUTPUT / batch / f"{key}--{arm}--{seed}"
    target.mkdir(parents=True, exist_ok=True)
    profile, raw, log = (target / file for file in ("input.simc", "raw.json", "combat.log"))
    # SimC writes combat traces for one iteration, which it includes in this report.
    content = render(scenario, apl, seed, 0) + "log=1\n"
    profile.write_text(content)
    start = time.monotonic()
    process = subprocess.run(
        ["/usr/bin/time", "-p", str(binary), str(profile), f"json2={raw}", f"output={log}"],
        capture_output=True, text=True, check=True, timeout=30,
    )
    report = json.loads(raw.read_text())
    if not SIMC_COMMIT.startswith(report["git_revision"]):
        raise ValueError("Unexpected SimC revision")
    combat = log.read_text()
    if scenario.events and not all(re.search(rf"{event} \(id=\d+\) starts\.", combat)
                                   for event in ("adds", "invulnerable")):
        raise ValueError("No add spawn or downtime in the combat trace")
    damage = extract(combat)
    actor, = report["sim"]["players"]
    observed = actor["collected_data"]["dmg"]["mean"]
    if not math.isclose(sum(damage.values()), observed, rel_tol=0, abs_tol=.05):
        raise ValueError(f"Damage log fails reconciliation in {target}: {sum(damage.values())} vs {observed}")
    if len([dmg for dmg in damage.values() if dmg > 0]) < 2:
        raise ValueError(f"No nonzero damage to multiple targets in {target}")
    report_targets = report["sim"]["targets"]
    primary = report_targets[0]["name"]
    row = {"scene": key, "strategy": arm, "seed": seed, "iterations": 1,
           "primary_dps": damage[primary] / scenario.duration,
           "total_dps": observed / scenario.duration, "damage_by_target": dict(damage),
           "profile_sha256": digest(content.encode()), "trace_sha256": digest(combat.encode()),
           "wall_seconds": round(time.monotonic() - start, 4),
           "cpu_seconds": sum(float(v) for v in re.findall(r"^(?:user|sys) (\d+\.\d+)\s*$", process.stderr, re.M))}
    write_json(target / "metrics.json", row)
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--simc", default=which("simc"))
    parser.add_argument("--jobs", type=int, default=6)
    args = parser.parse_args()
    binary = Path(args.simc).resolve()
    apls = {arm: (PROJECT / "apls" / f"{arm}.simc").read_text() for arm in ("independent", "community")}
    scenes = ("mid", "waves_smoke")
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        futures = [pool.submit(trace, binary, scene, arm, apls[arm], seed)
                   for scene, arm, seed in itertools.product(scenes, apls, SEEDS)]
        runs = [future.result() for future in futures]
    lookup = {(row["scene"], row["strategy"], row["seed"]): row for row in runs}
    comparisons = {}
    for scene in scenes:
        comparisons[scene] = {}
        for metric in ("primary_dps", "total_dps"):
            a = [lookup[scene, "independent", seed][metric] for seed in SEEDS]
            b = [lookup[scene, "community", seed][metric] for seed in SEEDS]
            deltas = [x - y for x, y in zip(a, b, strict=True)]
            delta = mean(deltas)
            half = 2.04 * stdev(deltas) / math.sqrt(len(deltas))
            comparisons[scene][metric] = {"candidate": mean(a), "community": mean(b),
                                          "relative_pct": 100 * delta / mean(b),
                                          "interval_pct": [100 * (v / mean(b)) for v in (delta - half, delta + half)]}
    write_json(OUTPUT / "priority_trace.json", {"comparisons": comparisons, "runs": runs})
    print(json.dumps(comparisons, indent=2))


if __name__ == "__main__":
    main()
