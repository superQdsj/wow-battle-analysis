"""Map duration sensitivity and isolate stock APL end-of-fight rules."""
import argparse
import json
from pathlib import Path
import re
from shutil import which
import sys

from battle_analysis.paths import resolve, write_json

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from experiment import OUTPUT, PROJECT, SCENARIOS, Scenario, compare, execute

DURATIONS = (109, 123, 137, 151, 165, 179, 193, 207, 221, 235, 249, 277, 291, 305)
SEEDS = (617311, 839219)
END_EXPRESSIONS = re.compile(r"\bfight_remains\b|\btarget\.time_to_die(?:\.remains|-remains)?\b")


def explicit_default(path):
    # Ignore comments and profile metadata. This is a diagnostic only.
    return "\n".join(line for line in path.read_text().splitlines()
                     if line.startswith("actions")) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--simc", default=which("simc"))
    parser.add_argument("--stocks", required=True, type=resolve, help="Pinned SimC rogue_subtlety.simc source file")
    parser.add_argument("--candidate", type=resolve)
    parser.add_argument("--jobs", default=6, type=int)
    args = parser.parse_args()
    binary = Path(args.simc).resolve()
    explicit = explicit_default(args.stocks)
    muted = END_EXPRESSIONS.sub("99999", explicit)
    if explicit == muted:
        raise ValueError("Could not find any encounter endpoint expression in the stock APL")
    cases = {f"curve-{targets}t-{duration}": Scenario(duration, targets)
             for targets in (1, 2, 5) for duration in DURATIONS}
    cases["curve-fixed-hp"] = Scenario(2100, hp=99_000_000)
    SCENARIOS.update(cases)
    entries = {
        "archive": (PROJECT / "apls/independent.simc").read_text(),
        "community": (PROJECT / "apls/community.simc").read_text(),
        "endpoint_muted": muted,
    }
    if args.candidate:
        entries["candidate"] = args.candidate.read_text()
    parity = execute(binary, "continuation-default-parity",
                     {"automatic": entries["community"], "explicit": explicit},
                     ["curve-1t-123", "curve-2t-193", "curve-5t-221", "curve-fixed-hp"],
                     (SEEDS[0],), 120, args.jobs)
    parity_by_case = {}
    for row in parity:
        parity_by_case.setdefault(row["scenario"], []).append(row["dps"]["mean"])
    if any(abs(a - b) > 0.01 for a, b in parity_by_case.values()):
        raise ValueError(f"Explicit stock APL fails parity with SimC default: {parity_by_case}")
    runs = execute(binary, "continuation-curve", entries, cases, SEEDS, 300, args.jobs)
    by_scene = {}
    for row in runs:
        by_scene.setdefault(row["scenario"], {}).setdefault(row["strategy"], []).append(row)
    comparisons = {scene: {key: compare(group, arms["community"])
                           for key, group in arms.items() if key != "community"}
                   for scene, arms in by_scene.items()}
    write_json(OUTPUT / "continuation-curve.json", {
        "parity": parity_by_case, "comparisons": comparisons, "runs": runs,
    })
    print("Duration/endpoint audit completed", len(cases), "scenes", flush=True)


if __name__ == "__main__":
    main()
