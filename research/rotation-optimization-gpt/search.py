"""Deterministic development-only coordinate and interaction search."""
import argparse
import itertools
import json
from pathlib import Path
from shutil import which
from statistics import mean

from battle_analysis.paths import write_json
from experiment import DEV, DEV_SEED, OUTPUT, PROJECT, digest, execute

STORM = "variable.multi|buff.silent_storm.up"
PRIME = "variable.spend&!variable.art&buff.shadow_techniques.stack>=5&(variable.dance&buff.shadow_dance.remains>2&(prev_gcd.1.secret_technique|buff.shadow_dance.elapsed<3)|variable.major|variable.solo&!variable.dance)"
SECRET = "variable.last_point&(variable.dance|cooldown.shadow_dance.remains>3)"
DANCE = "!variable.stealth&(variable.blades|(variable.solo|cooldown.shadow_dance.charges_fractional>=1.85)&(variable.spend|combo_points<=2))"
BLADES = "variable.major&!variable.dance&!variable.stealth&variable.last_point"
BITE = "variable.room>=2&(!variable.stealth|variable.dance)"

GROUPS = {
    "storm": {
        "silent": STORM,
        "plain": "variable.multi",
        "variety": "variable.multi|variable.dance&!used_for_danse",
        "silent_variety": "variable.multi|buff.silent_storm.up&(!variable.dance|!used_for_danse)",
        "during": "variable.multi|buff.silent_storm.up&variable.dance",
        "conditional": "variable.multi|buff.silent_storm.up&!buff.the_rotten.up",
    },
    "targets": {
        "three": "variable.multi",
        "two": "active_enemies>=2",
        "two_dance": "variable.multi|active_enemies>=2&variable.dance",
        "two_outside": "variable.multi|active_enemies>=2&!variable.dance",
        "four": "active_enemies>=4",
        "filler_variety": "variable.multi&(used_for_danse|!variable.dance)|active_enemies>=5",
    },
    "powder": {
        "three": "variable.multi",
        "two": "active_enemies>=2",
        "four": "active_enemies>=4",
        "variety": "variable.multi|variable.dance&active_enemies>=2&!used_for_danse",
        "variety_one": "variable.multi|variable.dance&!used_for_danse&buff.shadow_blades.up",
        "low": "variable.multi&!buff.symbolic_victory.up",
    },
    "prime": {
        "phase": PRIME,
        "off": "0",
        "prep": "variable.spend&!variable.art&buff.shadow_techniques.stack>=5&(variable.dance&buff.shadow_dance.remains>1.3|variable.major|variable.solo&!variable.dance)",
        "earlier": PRIME.replace(">=5", ">=7"),
        "three": PRIME.replace("elapsed<3", "elapsed<4.5"),
        "out": "variable.spend&!variable.art&buff.shadow_techniques.stack>=5&(!variable.dance|buff.shadow_dance.remains>1.3)",
        "carry": "variable.spend&!variable.art&buff.shadow_techniques.stack>=5&(!variable.dance&((cooldown.shadow_blades.remains<4&cooldown.shadow_dance.charges>=1)|variable.solo)|variable.dance&buff.shadow_dance.remains>1.3)",
    },
    "secret": {
        "early": SECRET,
        "seven": SECRET.replace("last_point", "spend"),
        "inside": "variable.last_point&variable.dance",
        "always": "variable.last_point",
        "arts": "variable.last_point&(variable.dance&(variable.art|buff.shadow_techniques.stack<5|buff.shadow_dance.remains<2)|!variable.dance&cooldown.shadow_dance.remains>4)",
        "capped": "variable.last_point&(variable.dance|cooldown.shadow_dance.remains>7)",
        "six": "variable.spend|variable.last_point&(buff.supercharge_1.up|buff.supercharge_2.up)",
    },
    "dance": {
        "paired": DANCE,
        "aggressive": "!variable.stealth&(variable.blades|cooldown.shadow_blades.remains>10)&(variable.last_point|combo_points<=2)",
        "prepared": DANCE.replace("variable.spend|combo_points<=2", "variable.spend&variable.art|combo_points<=2"),
        "energy": DANCE + "&(energy>=60|variable.blades)",
        "room": DANCE.replace("variable.spend|combo_points<=2", "variable.last_point|combo_points<=3"),
        "bridge": DANCE.replace("variable.blades|", "variable.blades&(variable.last_point|combo_points<=2|buff.shadow_blades.remains<5)|"),
    },
    "blades": {
        "dance": BLADES,
        "open": "!variable.stealth&variable.last_point",
        "ready": BLADES.replace("&variable.last_point", ""),
        "arts": BLADES + "&(variable.art|buff.shadow_techniques.stack<5)",
        "in_dance": "variable.last_point&(variable.dance|variable.major)",
    },
    "bite": {
        "two": BITE,
        "any": "1",
        "after": "variable.room>=3",
        "before": "variable.spend|variable.room>=4",
        "burst": "variable.dance|variable.room>=4&cooldown.shadow_dance.remains>8",
        "prep": "variable.dance|variable.room>=2&(!variable.solo&!variable.major)|variable.spend&!variable.art&buff.shadow_techniques.stack>=5",
        "stable": "variable.room>=2&(active_enemies>=3|variable.dance|cooldown.shadow_dance.charges_fractional<0.75)",
    },
    "coup": {
        "six": "variable.last_point",
        "seven": "variable.spend",
        "fazed": "variable.spend|variable.last_point&variable.dance",
    },
    "reserve": {
        "phase": "2/13", "fast": "3/8", "slow": "1/16", "early": "5/12", "free": "4/0",
        "cap": "7/22",
    },
    "variety": {
        "off": "",
        "backstab": "gloomblade/backstab",
        "shiv": "shiv",
        "toss": "shuriken_toss",
        "many": "gloomblade/backstab/shuriken_toss/shiv",
    },
    "hold": {
        "off": "0",
        "short": "3",
        "long": "6",
    },
}
DEFAULT = {key: next(iter(options)) for key, options in GROUPS.items()}


def build(genome):
    original = (PROJECT / "apls/exploration-start.simc").read_text()
    options = {key: GROUPS[key][name] for key, name in genome.items()}
    storm = options["storm"].replace("variable.multi", f"({options['targets']})")
    ready, reservation = options["reserve"].split("/")
    for old, new in {
        STORM: storm, PRIME: options["prime"], SECRET: options["secret"], DANCE: options["dance"],
        BLADES: options["blades"], BITE: options["bite"],
        "black_powder,if=variable.spend&variable.multi": f"black_powder,if=variable.spend&({options['powder']})",
        "coup_de_grace,if=variable.last_point": f"coup_de_grace,if={options['coup']}",
        "variable.secret<=2&cooldown.shadow_blades.remains>13":
            f"variable.secret<={ready}&cooldown.shadow_blades.remains>{reservation}",
    }.items():
        original = original.replace(old, new)
    hold = options["hold"]
    if hold != "0":
        old = "actions+=/goremaws_bite"
        stop = (
            "actions+=/call_action_list,name=prime,if=variable.spend&variable.art&!variable.dance"
            f"&((cooldown.shadow_blades.remains<{hold}&cooldown.shadow_dance.charges>=1)"
            f"|variable.solo&cooldown.shadow_dance.remains<{hold})\n"
        )
        original = original.replace(old, stop + old)
    if options["variety"]:
        old = "actions+=/shuriken_storm,if="
        add = "".join(f"actions+=/{action},if=variable.dance&!used_for_danse&variable.room>=2\n"
                      for action in options["variety"].split("/"))
        original = original.replace(old, add + old, 1)
    return original


def genome_key(genome):
    return "_".join(list(genome.values()))


def score(runs):
    return mean(runs["single"]) * .50 + mean(runs["mid"]) * .25 + mean(runs["cleave"]) * .25


def evaluate(binary, genomes, seeds, count, jobs, batch):
    apls = {"community": (PROJECT / "apls/community.simc").read_text()}
    apls.update({genome_key(genome): build(genome) for genome in genomes})
    runs = execute(binary, batch, apls, DEV, seeds, count, jobs)
    control = {(r["scenario"], r["seed"]): r["dps"]["mean"] for r in runs if r["strategy"] == "community"}
    relative = {}
    for run in runs:
        if run["strategy"] == "community":
            continue
        by_scene = relative.setdefault(run["strategy"], {key: [] for key in DEV})
        baseline = control[run["scenario"], run["seed"]]
        by_scene[run["scenario"]].append(100 * (run["dps"]["mean"] / baseline - 1))
    results = [{"name": name, "score": score(sc), "scenarios": {k: mean(v) for k, v in sc.items()}}
               for name, sc in relative.items()]
    results.sort(key=lambda row: (-row["score"], row["name"]))
    write_json(OUTPUT / f"{batch}.json", results)
    print(batch, results[:5], flush=True)
    return results


def neighbors(genome, groups):
    for key in groups:
        for option in GROUPS[key]:
            yield genome | {key: option}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--simc", default=which("simc"))
    parser.add_argument("--jobs", type=int, default=6)
    args = parser.parse_args()
    binary = Path(args.simc).resolve()
    library = {genome_key(DEFAULT): DEFAULT}

    def evaluate_round(genomes, batch, seeds, count):
        unique = {genome_key(genome): genome for genome in genomes}
        library.update(unique)
        return evaluate(binary, list(unique.values()), seeds, count, args.jobs, batch)

    first = evaluate_round(neighbors(DEFAULT, GROUPS), "search-1", [DEV_SEED], 100)
    combined = dict(DEFAULT)
    for key in GROUPS:
        comparable = [r for r in first if all(library[r["name"]][k] == val for k, val in DEFAULT.items() if k != key)]
        combined[key] = library[comparable[0]["name"]][key]
    starts = [combined, *[library[row["name"]] for row in first[:3]]]
    second = evaluate_round(itertools.chain.from_iterable(neighbors(g, GROUPS) for g in starts),
                            "search-2", [DEV_SEED], 100)
    finalist_names = list(dict.fromkeys(row["name"] for row in second[:10] + first[:3])) + [genome_key(DEFAULT)]
    final = evaluate_round((library[name] for name in finalist_names), "search-confirm", [527667, 674614], 500)
    winner = library[final[0]["name"]]
    apl = build(winner)
    (OUTPUT / "winner.simc").write_text(apl)
    write_json(OUTPUT / "search-winner.json", {"genome": winner, "sha256": digest(apl.encode()), "ranked": final})


if __name__ == "__main__":
    main()
