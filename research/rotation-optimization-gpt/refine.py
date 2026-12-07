"""Refine the development winner using explicit resource and damage-window mutations."""
import argparse
import itertools
import json
from pathlib import Path
from shutil import which

from battle_analysis.paths import write_json
from experiment import DEV, OUTPUT, PROJECT, digest, execute
from search import build, genome_key, score

GCD = "actions+=/"
GROUPS = {
    "finisher": {
        "base": "",
        "hasted": "effective_combo_points>=cp_max_spend+1&combo_points>=cp_max_spend-2",
        "all_effective": "effective_combo_points>=cp_max_spend&combo_points>=cp_max_spend-2",
        "energy": "variable.last_point&energy>=85",
        "full_next": "variable.last_point&variable.dance&buff.shadow_dance.remains<=1.3",
    },
    "secret_order": {
        "base": "", "art_priority": "art", "defer_one": "later", "no_delay_aoe": "aoe",
        "consume_rotten": "rotten", "good_effective": "effective",
    },
    "coup_order": {
        "base": "", "front_aoe": "front", "max_wait_dance": "hold", "skip_aoe": "skip",
        "cycle": "cycle", "effective": "effective",
    },
    "preparation": {
        "base": "", "one_buffed_storm": "storm", "reservoir": "pool", "just_bite": "bite",
        "more": "more", "actual_refund": "refill",
    },
    "bite_timing": {
        "base": "", "front_dance": "early", "hold_for_dance": "hold", "cast": "cast",
        "after_secr": "after", "before_secr": "before",
    },
    "blade_open": {
        "base": "", "secr_ready": "secr", "max": "max", "max_art": "art",
        "pre_buff": "buff",
    },
    "dance_launch": {
        "base": "", "near": "near", "enough": "enough", "cap": "cap", "energy": "energy",
        "double_prepared": "second", "double_gap": "gap", "spread": "spread",
    },
    "outside_stealth": {
        "base": "", "free": "free", "secr": "secr", "full": "full", "no_meld": "no_meld",
    },
    "targeting": {
        "base": "", "small_danse": "small", "four_variety": "large",
        "mid_shadowstrike": "ss", "no_storm_solo": "no",
    },
}
DEFAULT = {key: next(iter(values)) for key, values in GROUPS.items()}


def line(apl, skill):
    return next(row for row in apl.splitlines() if row.startswith(f"{GCD}{skill},if="))


def add_if(apl, skill, test, join="&"):
    old = line(apl, skill)
    prefix, cond = old.split(",if=")
    return apl.replace(old, f"{prefix},if=({cond}){join}({test})")


def insert_before(apl, before, skill, test):
    old = line(apl, before)
    return apl.replace(old, f"{GCD}{skill},if={test}\n{old}")


def mutate(apl, genome):
    opts = {key: GROUPS[key][name] for key, name in genome.items()}
    if opts["finisher"]:
        for spender in ("black_powder", "eviscerate"):
            old = line(apl, spender)
            apl = apl.replace(old, old.replace("variable.spend", f"(variable.spend|{opts['finisher']})"))
    choice = opts["secret_order"]
    if choice == "art":
        apl = insert_before(apl, "secret_technique", "call_action_list,name=prime",
                            "variable.dance&variable.spend&!variable.art&buff.shadow_techniques.stack>=5&buff.shadow_dance.remains>1.6")
    if choice == "later":
        apl = add_if(apl, "secret_technique", "!variable.dance|buff.shadow_dance.elapsed>=1|buff.shadow_dance.remains<1.5")
    if choice == "aoe":
        apl = add_if(apl, "secret_technique", "variable.last_point&active_enemies>=3", "|")
    if choice == "rotten":
        apl = insert_before(apl, "secret_technique", "shadowstrike",
                            "variable.dance&buff.the_rotten.up&variable.room>=2")
    if choice == "effective":
        apl = add_if(apl, "secret_technique", "effective_combo_points>=cp_max_spend&combo_points>=cp_max_spend-2", "|")
    choice = opts["coup_order"]
    if choice == "front":
        apl = insert_before(apl, "secret_technique", "coup_de_grace", "variable.spend&active_enemies>=3&buff.escalating_blade.stack>=4")
    if choice == "hold":
        apl = add_if(apl, "coup_de_grace", "variable.dance|cooldown.shadow_dance.remains>4|!variable.solo")
    if choice == "skip":
        apl = add_if(apl, "coup_de_grace", "active_enemies<4|!used_for_danse&variable.dance")
    if choice == "cycle":
        apl = add_if(apl, "coup_de_grace", "combo_points>=cp_max_spend-2&buff.escalating_blade.stack>=4", "|")
    if choice == "effective":
        apl = add_if(apl, "coup_de_grace", "effective_combo_points>=cp_max_spend&combo_points>=cp_max_spend-2", "|")
    choice = opts["preparation"]
    if choice == "storm":
        apl = apl.replace("actions.prime=shuriken_storm,if=", "actions.prime=shuriken_storm,if=!buff.the_rotten.up&")
    if choice == "pool":
        apl = apl.replace("actions+=/call_action_list,name=prime,if=variable.spend&variable.art",
                          "actions+=/pool_resource,if=variable.spend&variable.art")
    if choice == "bite":
        apl = insert_before(apl, "secret_technique", "goremaws_bite",
                            "variable.spend&!variable.art&buff.shadow_techniques.stack>=5&variable.dance&buff.shadow_dance.remains>=2")
    if choice == "more":
        apl = apl.replace("buff.shadow_dance.elapsed<3", "buff.shadow_dance.elapsed<5")
    if choice == "refill":
        apl = apl.replace("!variable.art&buff.shadow_techniques.stack>=5",
                          "!variable.art&buff.shadow_techniques.stack>=cp_max_spend")
    choice = opts["bite_timing"]
    if choice == "early":
        apl = insert_before(apl, "secret_technique", "goremaws_bite",
                            "variable.dance&buff.shadow_dance.elapsed<2&active_enemies>=2")
    if choice == "hold":
        apl = add_if(apl, "goremaws_bite", "variable.dance|!variable.solo&!variable.major&cooldown.shadow_dance.remains>4")
    if choice == "cast":
        apl = add_if(apl, "goremaws_bite", "!variable.stealth|variable.dance", "|")
    if choice == "after":
        apl = add_if(apl, "goremaws_bite", "variable.dance&prev_gcd.1.secret_technique", "|")
    if choice == "before":
        apl = insert_before(apl, "secret_technique", "goremaws_bite",
                            "variable.dance&variable.secret=0&!variable.art&active_enemies>=3")
    choice = opts["blade_open"]
    if choice == "secr":
        apl = add_if(apl, "shadow_blades", "variable.secret<3")
    if choice == "max":
        apl = add_if(apl, "shadow_blades", "variable.spend")
    if choice == "art":
        apl = add_if(apl, "shadow_blades", "variable.art|buff.shadow_techniques.stack<5")
    if choice == "buff":
        apl = add_if(apl, "shadow_blades", "variable.blades|variable.dance&buff.shadow_dance.elapsed<1", "|")
    choice = opts["dance_launch"]
    if choice == "near":
        apl = apl.replace("variable.secret<=2", "variable.secret<=0.5")
    if choice == "enough":
        apl = apl.replace("variable.secret<=2", "variable.secret<=3.5")
    if choice == "cap":
        apl = apl.replace("charges_fractional>=1.85", "charges_fractional>=1.95")
    if choice == "energy":
        apl = add_if(apl, "shadow_dance", "energy>=65|variable.blades")
    if choice == "second":
        apl = apl.replace("variable.blades|(variable.solo", "variable.blades&(variable.last_point|combo_points<=2)|(variable.solo")
    if choice == "gap":
        apl = apl.replace("variable.blades|(variable.solo",
                          "variable.blades&(variable.secret<3|buff.shadow_blades.elapsed<2|buff.shadow_blades.remains<5)|(variable.solo")
    if choice == "spread":
        apl = apl.replace("variable.blades|(variable.solo",
                          "variable.blades&(buff.shadow_blades.elapsed<2|variable.secret<3)|(variable.solo")
    choice = opts["outside_stealth"]
    if choice == "free":
        apl = apl.replace("variable.room>=3&cooldown.shadow_dance.remains>3", "variable.room>=3")
    if choice == "secr":
        apl = apl.replace("variable.room>=3&cooldown.shadow_dance.remains>3", "variable.room>=3&variable.secret>3")
    if choice == "full":
        apl = apl.replace("variable.room>=3&cooldown.shadow_dance.remains>3",
                          "(variable.room>=3|variable.spend&!variable.art&buff.shadow_techniques.stack>=5)&cooldown.shadow_dance.remains>3")
    if choice == "no_meld":
        apl = apl.replace(line(apl, "shadowmeld") + "\n", "")
    choice = opts["targeting"]
    if choice == "small":
        apl = insert_before(apl, "black_powder", "eviscerate",
                            "variable.spend&variable.dance&active_enemies=2&!used_for_danse")
    if choice == "large":
        apl = insert_before(apl, "black_powder", "eviscerate",
                            "variable.spend&variable.dance&active_enemies<=4&!used_for_danse")
    if choice == "ss":
        apl = insert_before(apl, "shuriken_storm", "shadowstrike",
                            "variable.dance&active_enemies<=3&buff.the_rotten.up")
    if choice == "no":
        apl = add_if(apl, "shuriken_storm", "active_enemies>=2")
    return apl


def label(genome):
    return "_".join(genome.values())


def evaluate(binary, start, mutations, tag, seeds, iterations, jobs):
    options = {label(g): g for g in mutations}
    apls = {name: mutate(start, g) for name, g in options.items()}
    # APL-identical genotypes consume one simulation.
    unique = {digest(apl.encode()): (name, apl) for name, apl in reversed(list(apls.items()))}
    apls = dict(unique.values())
    apls["community"] = (PROJECT / "apls/community.simc").read_text()
    runs = execute(binary, tag, apls, DEV, seeds, iterations, jobs)
    control = {(r["scenario"], r["seed"]): r["dps"]["mean"] for r in runs if r["strategy"] == "community"}
    candidates = {}
    for r in runs:
        if r["strategy"] != "community":
            relative = 100 * (r["dps"]["mean"] / control[r["scenario"], r["seed"]] - 1)
            candidates.setdefault(r["strategy"], {key: [] for key in DEV})[r["scenario"]].append(relative)
    ranked = sorted(candidates, key=lambda key: (-score(candidates[key]), key))
    data = [{"genome": options[key], "score": score(candidates[key]), "seeds": candidates[key]} for key in ranked]
    write_json(OUTPUT / f"{tag}.json", data)
    print(tag, [(round(row["score"], 3), label(row["genome"])) for row in data[:6]], flush=True)
    return data


def neighbors(genome):
    return (genome | {group: choice} for group, options in GROUPS.items() for choice in options)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--simc", default=which("simc"))
    parser.add_argument("--jobs", type=int, default=8)
    args = parser.parse_args()
    binary = Path(args.simc).resolve()
    search_winner = json.loads((OUTPUT / "search-winner.json").read_text())["genome"]
    start = build(search_winner)
    stage = evaluate(binary, start, neighbors(DEFAULT), "refine-1", [903337], 160, args.jobs)
    local = [row["genome"] for row in stage[:4]]
    combined = {group: next(r["genome"][group] for r in stage if all(
        k == group or value == DEFAULT[k] for k, value in r["genome"].items())) for group in GROUPS}
    stage2 = evaluate(binary, start, itertools.chain.from_iterable(neighbors(g) for g in [combined, *local]),
                      "refine-2", [903337], 160, args.jobs)
    finalists = [row["genome"] for row in stage2[:12] + stage[:3]] + [DEFAULT]
    confirmed = evaluate(binary, start, finalists, "refine-confirm", [1156901, 1754807], 550, args.jobs)
    winner = confirmed[0]["genome"]
    apl = mutate(start, winner)
    write_json(OUTPUT / "refine-winner.json",
               {"start": genome_key(search_winner), "genome": winner, "sha256": digest(apl.encode()), "ranked": confirmed})
    (OUTPUT / "refined.simc").write_text(apl)


if __name__ == "__main__":
    main()
