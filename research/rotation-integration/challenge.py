"""Resolve development leaders and challenge spend/reservation boundaries."""
import argparse
import os
from pathlib import Path

from battle_analysis.paths import write_json
from refine import CASES, art_priority, duo_blades, options, summarize
from run import OUTPUT, arms, execute
from search import replace_once

SEEDS = (417613, 1322963)
ITERATIONS = 440


def candidates(frozen):
    pool = options(frozen)
    detailed = pool["duo-pack-detail"]
    key = "(variable.targets<=2&cooldown.secret_technique.remains>=6)"
    return {
        **{key: pool[key] for key in ("practical", "duo-pack-art-in", "duo-pack-detail",
                                      "duo-pack-detail-budget", "duo-pack-art-in-blades")},
        "detail-art-in": art_priority(detailed, "inside"),
        "detail-art-out": art_priority(detailed, "outside"),
        "detail-duo-early-blades": duo_blades(detailed),
        "detail-duo-early-spend": replace_once(detailed, key,
            "(variable.targets=2&cooldown.secret_technique.remains>=3"
            "|variable.targets<2&cooldown.secret_technique.remains>=6)"),
        "detail-duo-full-spend": replace_once(detailed, key,
            "(variable.targets=2&combo_points>=cp_max_spend"
            "|variable.targets<=2&cooldown.secret_technique.remains>=6)"),
        "detail-pack-stable": replace_once(detailed, "variable.targets>=6|(",
            "variable.targets>=5|("),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--simc", default=os.environ.get("SIMC_BIN", "~/.local/bin/simc"), type=Path)
    parser.add_argument("--jobs", default=10, type=int)
    args = parser.parse_args()
    frozen = arms()
    entries = candidates(frozen)
    result = execute(args.simc.expanduser().resolve(), entries, CASES, SEEDS, ITERATIONS,
                     args.jobs, [(key, "practical") for key in entries if key != "practical"])
    result["ranking"] = summarize(result, entries)
    write_json(OUTPUT / "challenge.json", result)
    for key, apl in entries.items():
        (OUTPUT / f"challenge-{key}.simc").write_text(apl)
    for row in result["ranking"]:
        print(row["arm"], round(row["score"], 3),
              [round(x, 2) for x in row["family_scores"]], round(min(row["scenes"].values()), 2),
              flush=True)


if __name__ == "__main__":
    main()
