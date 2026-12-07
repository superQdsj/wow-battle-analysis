"""Attribute the frozen policy on development data and separate diagnostic scenarios."""
import argparse
import itertools
import json
from pathlib import Path
from shutil import which

from battle_analysis.paths import write_json
from experiment import OUTPUT, PROJECT, compare, digest, execute
from refine import line

SEEDS = (6231511, 7616947, 9127649)
N = 950


def two_targets(apl, powder, eviscerate, builder):
    unique_eviscerate = line(apl, "eviscerate")
    if not eviscerate:
        apl = apl.replace(unique_eviscerate + "\n", "")
    if not powder:
        old = line(apl, "black_powder")
        apl = apl.replace(old, old.replace("active_enemies>=2", "active_enemies>=3"))
    if not builder:
        # Use Shuriken Storm both in and out of Dance at two targets.
        apl = apl.replace("(variable.multi|active_enemies>=2&!variable.dance)", "active_enemies>=2")
    return apl


def one_factor(apl):
    hold = next(row for row in apl.splitlines() if row.startswith(
        "actions+=/call_action_list,name=prime,if=variable.spend&variable.art"))
    prep = next(row for row in apl.splitlines() if row.startswith(
        "actions+=/call_action_list,name=prime,if=variable.spend&!variable.art"))
    return {
        "without_hold": apl.replace(hold + "\n", ""),
        "without_prime": apl.replace(prep + "\n", ""),
        "without_late_spend": apl.replace("|variable.last_point&variable.dance&buff.shadow_dance.remains<=1.3", ""),
        "immediate_second_dance": apl.replace(
            "variable.blades&(variable.secret<3|buff.shadow_blades.elapsed<2|buff.shadow_blades.remains<5)",
            "variable.blades",
        ),
        "bite_with_room": apl.replace(line(apl, "goremaws_bite"),
                                      "actions+=/goremaws_bite,if=variable.room>=2&(!variable.stealth|variable.dance)"),
    }


def comparisons(runs, baseline):
    cells = {(r["scenario"], r["strategy"]) for r in runs}
    output = {}
    for scenario, strategy in sorted(cells):
        if strategy == baseline:
            continue
        a = [r for r in runs if (r["scenario"], r["strategy"]) == (scenario, strategy)]
        b = [r for r in runs if (r["scenario"], r["strategy"]) == (scenario, baseline)]
        result = {"dps": compare(a, b)}
        if a[0]["settings"]["hp"]:
            result["ttk"] = compare(a, b, "duration")
        output.setdefault(scenario, {})[strategy] = result
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--simc", default=which("simc"))
    parser.add_argument("--jobs", default=8, type=int)
    args = parser.parse_args()
    binary = Path(args.simc).resolve()
    frozen = json.loads((PROJECT / "freeze.json").read_text())
    apl = (PROJECT / "apls/independent.simc").read_text()
    if frozen["candidate_sha256"] != digest(apl.encode()):
        raise ValueError("Qualification must use the frozen candidate")
    community = (PROJECT / "apls/community.simc").read_text()
    controls = {"candidate": apl, "community": community}
    stages = {
        "qualification": (controls, ("single", "mid", "cleave", "waves_smoke", "health_smoke",
                                     "mechanic_duo", "mechanic_duo_default", "mechanic_single"), "community"),
        "ablation_2x2x2": ({
            f"p{p}e{e}b{b}": two_targets(apl, p, e, b)
            for p, e, b in itertools.product((0, 1), repeat=3)
        }, ("mid", "mechanic_duo", "mechanic_duo_default", "waves_smoke"), "p1e1b1"),
        "ablation_one_factor": ({"candidate": apl, **one_factor(apl)}, ("single", "mid", "cleave"), "candidate"),
    }
    for name, (apls, scenarios, baseline) in stages.items():
        runs = execute(binary, name, apls, scenarios, SEEDS, N, args.jobs)
        summary = comparisons(runs, baseline)
        write_json(OUTPUT / f"{name}.json", {"comparisons": summary, "runs": runs})
        print(name, json.dumps(summary, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
