"""Compare local rule removals and audit priority damage after v2 freeze."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import itertools
import json
from pathlib import Path
from shutil import which
from statistics import mean, stdev
import sys

from battle_analysis.paths import write_json

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from experiment import OUTPUT, PROJECT, compare, digest, execute
from protocol import CONFIRM, FINAL
from trace import trace
from validate import APL, FREEZE


def edit(apl, rule):
    if rule == "charge_budget":
        return "\n".join(
            row.split(",value=", 1)[0] + ",value=variable.secret<=2&cooldown.shadow_blades.remains>13"
            if ",name=solo,value=" in row else row
            for row in apl.splitlines()
        ) + "\n"
    if rule == "decay_backstab":
        drop = lambda line: "/backstab,if=" in line and "buff.lingering_shadow.stack>=28" in line
    elif rule == "bite_pre_blades":
        drop = lambda line: "/goremaws_bite,if=variable.major&" in line
    elif rule == "bite_on_cp":
        drop = lambda line: "/goremaws_bite,if=variable.dance&!variable.art" in line
    elif rule == "duo_evis":
        drop = lambda line: "/eviscerate,if=" in line and "active_enemies=2&!used_for_danse" in line
    elif rule == "decay_secret":
        drop = lambda line: "/secret_technique,if=variable.last_point&!variable.dance&variable.blades&buff.lingering_shadow.stack>=28" in line
    else:
        raise ValueError(rule)
    return "\n".join(row for row in apl.splitlines() if not drop(row)) + "\n"


def local_ablations(binary, apl, jobs):
    variants = {"v2": apl}
    for rule in ("charge_budget", "decay_backstab", "bite_pre_blades", "bite_on_cp", "duo_evis", "decay_secret"):
        amended = edit(apl, rule)
        if amended != apl:
            variants["without_" + rule] = amended
    scenes = ("s118", "s192", "d239h", "p183", "p218m", "w159", "w226h")
    if not set(scenes) <= CONFIRM.keys():
        raise ValueError("Rule ablations must use development scenes")
    runs = execute(binary, "continuation-v2-ablation", variants, scenes,
                   (7023161, 8026477, 9030833), 780, jobs)
    results = {}
    for scene in scenes:
        all_arms = {name: [r for r in runs if r["scenario"] == scene and r["strategy"] == name]
                    for name in variants}
        results[scene] = {name: compare(rows, all_arms["v2"])
                          for name, rows in all_arms.items() if name != "v2"}
    return {"comparisons": results, "runs": runs}


def target_damage(binary, apl, jobs):
    seeds = range(3196501, 3196549)
    scenes = ("d211m", "w289h")
    if not set(scenes) <= FINAL.keys():
        raise ValueError("Unexpected target damage scene")
    arms = {"v2": apl, "community": (PROJECT / "apls/community.simc").read_text()}
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        futures = [pool.submit(trace, binary, scene, name, arms[name], seed, "continuation-v2-priority")
                   for scene, name, seed in itertools.product(scenes, arms, seeds)]
        records = [future.result() for future in futures]
    lookup = {(r["scene"], r["strategy"], r["seed"]): r for r in records}
    results = {}
    for scene in scenes:
        out = {}
        for metric in ("primary_dps", "total_dps"):
            v = [lookup[scene, "v2", seed][metric] for seed in seeds]
            c = [lookup[scene, "community", seed][metric] for seed in seeds]
            effect = [a - b for a, b in zip(v, c, strict=True)]
            se = stdev(effect) / len(seeds) ** .5
            avg = mean(effect)
            out[metric] = {"v2": mean(v), "community": mean(c), "delta_pct": 100 * avg / mean(c),
                           "interval_pct": [100 * (avg + sign * 2.013 * se) / mean(c) for sign in (-1, 1)]}
        results[scene] = out
    return {"comparisons": results, "runs": records}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--simc", default=which("simc"))
    parser.add_argument("--jobs", default=8, type=int)
    parser.add_argument("--priority", action="store_true")
    args = parser.parse_args()
    binary = Path(args.simc).resolve()
    apl = APL.read_text()
    if digest(apl.encode()) != json.loads(FREEZE.read_text())["candidate_sha256"]:
        raise ValueError("Frozen APL has changed")
    if args.priority:
        data = target_damage(binary, apl, args.jobs)
        name = "priority"
    else:
        data = local_ablations(binary, apl, args.jobs)
        name = "ablation"
    write_json(OUTPUT / f"continuation-v2-{name}.json", data)
    print(json.dumps(data["comparisons"], indent=2))


if __name__ == "__main__":
    main()
