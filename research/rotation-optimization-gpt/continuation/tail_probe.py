"""Explore finite-charge tradeoffs after validation, with no encounter-end inputs."""
import argparse
import json
from pathlib import Path
from shutil import which
from statistics import mean
import sys

from battle_analysis.paths import resolve, write_json

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from experiment import OUTPUT, PROJECT, SCENARIOS, Scenario, compare, execute
from protocol import FINAL
from temporal import END_EXPRESSIONS, explicit_default

CASES = {
    **{k: FINAL[k] for k in ("s144", "d273")},
    "q136s": Scenario(136),
    "q152s": Scenario(152),
    "q264d": Scenario(264, 2),
    "q283d": Scenario(283, 2),
    "q187p": Scenario(187, 5),
    "q95hp": Scenario(2000, hp=95_000_000),
}


def variations(apl):
    modes = {}
    for num, charge, energy in ((0, 1.3, 0), (1, 1.65, 45), (2, 1.8, 0), (3, 1.93, 55)):
        addon = (
            f"|!variable.stealth&variable.last_point&variable.secret<=1&"
            f"cooldown.shadow_dance.charges_fractional>={charge}"
        )
        if energy:
            addon += f"&energy>={energy}"
        modes[f"relax_{num}"] = "\n".join(
            row + addon if "/shadow_dance,if=" in row else row for row in apl.splitlines()
        ) + "\n"
    return modes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--simc", default=which("simc"))
    parser.add_argument("--stocks", required=True, type=resolve)
    parser.add_argument("--jobs", default=6, type=int)
    args = parser.parse_args()
    SCENARIOS.update(CASES)
    apl = (PROJECT / "apls/independent-v2.simc").read_text()
    stock = explicit_default(args.stocks)
    arms = {"community": (PROJECT / "apls/community.simc").read_text(),
            "end_muted": END_EXPRESSIONS.sub("99999", stock), "v2": apl, **variations(apl)}
    runs = execute(Path(args.simc).resolve(), "continuation-tail", arms, CASES,
                   (5335521, 6336599), 750, args.jobs)
    comparisons = {}
    for scene in CASES:
        options = {name: [r for r in runs if (r["scenario"], r["strategy"]) == (scene, name)]
                   for name in arms}
        baseline = options.pop("community")
        comparisons[scene] = {
            name: compare(rows, baseline) | {
                "mean_dances": mean(r["actions"]["shadow_dance"][0] for r in rows),
                "ttk": compare(rows, baseline, "duration") if CASES[scene].hp else None,
            }
            for name, rows in options.items()
        }
        comparisons[scene]["community_mean_dances"] = mean(r["actions"]["shadow_dance"][0] for r in baseline)
    write_json(OUTPUT / "continuation-tail.json", comparisons)
    for scene, data in comparisons.items():
        print(scene, {k: round(v["relative_pct"], 3) if isinstance(v, dict) else v for k, v in data.items()})
    print("Exploratory challenge only. The frozen v2 comparisons are unchanged.")


if __name__ == "__main__":
    main()
