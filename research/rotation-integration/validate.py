"""Reproduce the independent Phase 8.7 holdout after the candidate is committed."""
import argparse
from dataclasses import asdict
import json
import os
from pathlib import Path
import subprocess

from battle_analysis.paths import resolve, write_json
from holdout_cases import HOLDOUT, HOLDOUT_ITERATIONS, HOLDOUT_SEEDS
from run import END, OUTPUT, ROOT, arms, digest, execute

CANDIDATE = ROOT / "unified.simc"
FREEZE = ROOT / "freeze.json"
FORBIDDEN = ("raid_event.", "expected_combat_length", "health.pct", "time_to_die",
             "simulation_length", "fight_style", "target.health", "target.time_to_pct")


def manifest():
    stock = arms()
    text = CANDIDATE.read_text()
    if END.search(text) or any(term in text for term in FORBIDDEN):
        raise ValueError("The candidate uses an excluded encounter input")
    if any(not row.startswith(("actions", "#")) for row in text.splitlines() if row.strip()):
        raise ValueError("The candidate includes profile or environment settings")
    return {
        "apl_sha256": {"unified": digest(CANDIDATE.read_bytes()), **{k: digest(v) for k, v in stock.items()}},
        "scenes": {key: asdict(scene) for key, scene in HOLDOUT.items()},
        "seeds": list(HOLDOUT_SEEDS), "iterations_per_arm_seed": HOLDOUT_ITERATIONS,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--register", action="store_true")
    parser.add_argument("--simc", default=os.environ.get("SIMC_BIN", "~/.local/bin/simc"), type=Path)
    parser.add_argument("--jobs", type=int, default=10)
    args = parser.parse_args()
    if args.register:
        if FREEZE.exists():
            raise ValueError("Final freeze already exists")
        write_json(FREEZE, manifest())
        return
    definition = manifest()
    if definition != json.loads(FREEZE.read_text()):
        raise ValueError("Final candidate or holdout does not match the manifest")
    for path in (CANDIDATE, FREEZE, ROOT / "holdout_cases.py"):
        reference = path.relative_to(resolve("."))
        committed = subprocess.check_output(["git", "show", f"HEAD:{reference}"], cwd=resolve("."))
        if committed != path.read_bytes():
            raise ValueError(f"Commit final input before testing: {reference}")
    entries = {"unified": CANDIDATE.read_text(), **arms()}
    result = execute(args.simc.expanduser().resolve(), entries, HOLDOUT, HOLDOUT_SEEDS,
                     HOLDOUT_ITERATIONS, args.jobs,
                     [("unified", key) for key in entries if key != "unified"])
    write_json(OUTPUT / "holdout.json", result)
    print(f"holdout: {len(result['runs'])} runs / {result['effective_iterations']} iterations", flush=True)


if __name__ == "__main__":
    main()
