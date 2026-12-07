"""Run the previously registered Phase 8.5 holdout against the available pinned benchmark."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
from shutil import which
from statistics import NormalDist
import sys

from battle_analysis.paths import write_json

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from experiment import HOLDOUT, HOLDOUT_SEEDS, OUTPUT, PROJECT, compare, digest, execute


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--simc", default=which("simc"))
    parser.add_argument("--jobs", type=int, default=8)
    args = parser.parse_args()
    settings = json.loads((PROJECT / "freeze.json").read_text())
    policies = {arm: (PROJECT / "apls" / f"{arm}.simc").read_text() for arm in ("independent", "community")}
    if (
        settings["candidate_sha256"] != digest(policies["independent"].encode())
        or settings["community_sha256"] != digest(policies["community"].encode())
        or settings["holdout"] != {key: asdict(scenario) for key, scenario in HOLDOUT.items()}
        or settings["holdout_seeds"] != list(HOLDOUT_SEEDS)
    ):
        raise ValueError("Archived candidate inputs do not match the registration")
    n = settings["effective_iterations_per_arm_per_seed"]
    runs = execute(Path(args.simc).resolve(), "continuation-v1-holdout", policies,
                   HOLDOUT, HOLDOUT_SEEDS, n, args.jobs)
    critical = NormalDist().inv_cdf(1 - 0.05 / (2 * (len(HOLDOUT) + 1)))
    comparisons = {}
    for key, scene in HOLDOUT.items():
        active = [row for row in runs if row["scenario"] == key]
        a = [r for r in active if r["strategy"] == "independent"]
        b = [r for r in active if r["strategy"] == "community"]
        comparisons[key] = {"dps": compare(a, b, critical=critical)}
        if scene.hp:
            comparisons[key]["ttk"] = compare(a, b, "duration", critical)
    out = {"validation_basis": settings["phase8_exploration_base"],
           "candidate_sha256": settings["candidate_sha256"],
           "comparisons": comparisons, "runs": runs}
    write_json(OUTPUT / "continuation-v1-holdout.json", out)
    print(json.dumps(comparisons, indent=2))


if __name__ == "__main__":
    main()
