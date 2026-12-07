"""Freeze the new APL, then run its registered holdout and explicit sensitivity checks."""
import argparse
from dataclasses import asdict, replace
from datetime import datetime, timezone
import json
from pathlib import Path
from shutil import which
from statistics import NormalDist
import sys

from battle_analysis.paths import write_json

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from experiment import OUTPUT, PROJECT, SCENARIOS, compare, digest, execute
from protocol import FINAL, SEEDS

HERE = PROJECT / "continuation"
FREEZE = HERE / "v2-freeze.json"
APL = PROJECT / "apls/independent-v2.simc"
ITERATIONS = 1500
DEVELOPMENT_INPUTS = (
    "continuation-evolution.json", "continuation-windows.json", "continuation-priming.json",
    "continuation-robust.json", "continuation-waves.json",
)


def frozen_scenes():
    return {name: asdict(scene) for name, scene in FINAL.items()}


def freeze():
    if FREEZE.exists() or APL.exists():
        raise FileExistsError("Candidate already frozen")
    chosen = OUTPUT / "continuation-final-choice.simc"
    metadata = json.loads((OUTPUT / "continuation-waves.json").read_text())
    apl = chosen.read_bytes()
    if not digest(apl).startswith(metadata["chosen"]):
        raise ValueError("The choice differs from the development ranking")
    APL.write_bytes(apl)
    write_json(FREEZE, {
        "frozen_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "candidate_sha256": digest(apl),
        "community_sha256": digest((PROJECT / "apls/community.simc").read_bytes()),
        "archive_v1_sha256": digest((PROJECT / "apls/independent.simc").read_bytes()),
        "benchmark_base": "697b9fa00341e53513ff79ee6a3a362e4d50a266",
        "prior_work": "f5783f5b01f4e4ebc746e31eb6106bdb474892b9",
        "selection_sources": {file: digest((OUTPUT / file).read_bytes()) for file in DEVELOPMENT_INPUTS},
        "holdout": frozen_scenes(), "seeds": SEEDS, "iterations_per_arm_seed": ITERATIONS,
        "success_criterion": (
            "All seven candidate minus built-in default DPS intervals have a positive lower bound "
            "and all seeds agree. Fixed-health TTK interval must have a negative upper bound with "
            "all seeds agreeing. The eight comparisons are jointly Bonferroni-adjusted at 95%."
        ),
    })
    print(APL)


def compare_batch(runs, keys, critical):
    comparisons = {}
    for key in keys:
        active = [r for r in runs if r["scenario"] == key]
        control = [r for r in active if r["strategy"] == "community"]
        out = {}
        for label in sorted({r["strategy"] for r in active} - {"community"}):
            arm = [r for r in active if r["strategy"] == label]
            out[label] = {"dps": compare(arm, control, critical=critical)}
            if SCENARIOS[key].hp:
                out[label]["ttk"] = compare(arm, control, "duration", critical)
        comparisons[key] = out
    return comparisons


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--simc", default=which("simc"))
    parser.add_argument("--jobs", type=int, default=8)
    parser.add_argument("--freeze", action="store_true")
    parser.add_argument("--sensitivity", action="store_true")
    args = parser.parse_args()
    if args.freeze:
        freeze()
        return
    protocol = json.loads(FREEZE.read_text())
    apls = {
        "v2": APL.read_text(),
        "v1": (PROJECT / "apls/independent.simc").read_text(),
        "community": (PROJECT / "apls/community.simc").read_text(),
    }
    hashes = {"v2": "candidate_sha256", "v1": "archive_v1_sha256", "community": "community_sha256"}
    if (
        any(digest(apls[k].encode()) != protocol[v] for k, v in hashes.items())
        or protocol["holdout"] != frozen_scenes()
        or protocol["seeds"] != list(SEEDS)
        or protocol["iterations_per_arm_seed"] != ITERATIONS
    ):
        raise ValueError("Frozen arms or holdout specification differs")
    if args.sensitivity:
        keys = {f"{key}-bugs-off": replace(FINAL[key], bugs=0) for key in ("s144", "d211m", "p263", "w289h")}
        SCENARIOS.update(keys)
        name, count = "continuation-v2-sensitivity", 1100
        apls.pop("v1")
    else:
        keys, name, count = FINAL, "continuation-v2-holdout", ITERATIONS
    runs = execute(Path(args.simc).resolve(), name, apls, keys, SEEDS, count, args.jobs)
    critical = NormalDist().inv_cdf(1 - 0.05 / (2 * (len(keys) + sum(bool(s.hp) for s in keys.values()))))
    results = compare_batch(runs, keys, critical)
    passed = all(
        arm["dps"]["interval"][0] > 0 and min(arm["dps"]["seed_deltas"]) > 0
        and (not "ttk" in arm or (arm["ttk"]["interval"][1] < 0 and max(arm["ttk"]["seed_deltas"]) < 0))
        for arm in (result["v2"] for result in results.values())
    )
    write_json(OUTPUT / f"{name}.json", {"holdout": not args.sensitivity, "critical_z": critical,
               "candidate_sha256": protocol["candidate_sha256"], "all_positive": passed,
               "comparisons": results, "runs": runs})
    print(json.dumps(results, indent=2), flush=True)


if __name__ == "__main__":
    main()
