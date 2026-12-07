"""Explore priority changes around actual buff windows and finite charge budgets."""
import argparse
import itertools
import json
from pathlib import Path
import random
from shutil import which
import sys

from battle_analysis.paths import write_json

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from experiment import OUTPUT, digest, execute
from policy import make
from protocol import CONFIRM, FIT
from study import COMMUNITY, fitness, scene_scores

FACTORS = {
    "after_dance": ("base", "spend", "backstab", "stab_if_ready", "early_coup", "late_secret"),
    "bite_window": ("base", "first", "no_art", "pre_blades", "post_dance", "shallow", "any"),
    "spend_at_six": ("base", "all", "only_aoe", "high_rate", "blade_refill", "overflow", "energy"),
    "dance_entry": ("base", "demand_second", "hold_scarce", "short_bridge", "pressure", "full_charge"),
    "anticipation": ("base", "secret_first", "wait_arts", "low_energy", "hold_last", "hold_no_burst"),
    "splash": ("base", "big", "stable", "gain", "ignore_pack_coup", "quick_coup"),
}
DEFAULT = dict.fromkeys(FACTORS, "base")


def insert_before(apl, prefix, addition):
    position = apl.index(prefix)
    return apl[:position] + addition + "\n" + apl[position:]


def edit(apl, prefix, expr, merge=""):
    out = []
    for row in apl.splitlines():
        if row.startswith(prefix):
            start, test = row.split(",if=", 1)
            row = f"{start},if=({test}){merge}({expr})" if merge else f"{start},if={expr}"
        out.append(row)
    return "\n".join(out) + "\n"


def compile_window(apl, options):
    out = apl
    aftermath = options["after_dance"]
    if aftermath in ("spend", "backstab", "stab_if_ready", "early_coup", "late_secret"):
        clauses = {
            "spend": "actions+=/call_action_list,name=decay,if=!variable.dance&variable.last_point&buff.lingering_shadow.stack>=33",
            "backstab": "actions+=/backstab,if=!variable.dance&!variable.stealth&active_enemies<=2&buff.lingering_shadow.stack>=35&variable.room>=2",
            "stab_if_ready": "actions+=/backstab,if=!variable.dance&!variable.stealth&active_enemies=1&buff.lingering_shadow.stack>=28&(!variable.spend|!variable.art&buff.shadow_techniques.stack>=5)",
            "early_coup": "actions+=/coup_de_grace,if=variable.last_point&!variable.dance&buff.lingering_shadow.stack>=28",
            "late_secret": "actions+=/secret_technique,if=variable.last_point&!variable.dance&variable.blades&buff.lingering_shadow.stack>=28",
        }
        out = insert_before(out, "actions+=/vanish,if=", clauses[aftermath])
        if aftermath == "spend":
            out += ("actions.decay=coup_de_grace\nactions.decay+=/black_powder,if=active_enemies>=2\n"
                    "actions.decay+=/eviscerate\n")
    bite = options["bite_window"]
    early_bite = {
        "first": "variable.dance&!prev_gcd.1.goremaws_bite&buff.shadow_dance.elapsed<=1.5",
        "no_art": "variable.dance&!variable.art&(active_enemies>=3|variable.spend)",
        "pre_blades": "variable.major&!variable.dance&variable.spend&!variable.art&buff.shadow_techniques.stack>=5",
        "post_dance": "!variable.dance&buff.lingering_shadow.stack>=35&variable.room>=2",
    }
    if bite in early_bite:
        before = "actions+=/shadow_blades,if=" if bite == "pre_blades" else "actions+=/secret_technique,if="
        out = insert_before(out, before, f"actions+=/goremaws_bite,if={early_bite[bite]}")
    if bite in ("any", "shallow"):
        cond = "1" if bite == "any" else "!variable.stealth&(variable.room>=2|variable.dance&!variable.art)"
        out = edit(out, "actions+=/goremaws_bite,if=", cond)
    spend = options["spend_at_six"]
    flexible = {
        "all": "variable.last_point",
        "only_aoe": "active_enemies>=3&variable.last_point",
        "high_rate": "variable.last_point&(active_enemies>=4|variable.blades)",
        "blade_refill": "variable.last_point&variable.blades&variable.art",
        "overflow": "variable.last_point&(variable.art|buff.supercharge_1.up&buff.shadow_techniques.stack>=3)",
        "energy": "variable.last_point&energy>82",
    }
    if spend in flexible:
        for spell in ("eviscerate", "black_powder"):
            rows = []
            for line in out.splitlines():
                if line.startswith(f"actions+=/{spell},if=") and "used_for_danse" not in line:
                    expr = flexible[spend]
                    if spell == "black_powder":
                        expr += "&active_enemies>=2"
                    line += f"|({expr})"
                rows.append(line)
            out = "\n".join(rows) + "\n"
    dance = options["dance_entry"]
    if dance == "demand_second":
        out = edit(out, "actions+=/shadow_blades,if=",
                   "cooldown.shadow_dance.charges_fractional>=1.42", "&")
    if dance == "hold_scarce":
        out = edit(out, "actions+=/shadow_dance,if=",
                   "variable.blades|cooldown.shadow_dance.charges_fractional>=1.28", "&")
    if dance == "short_bridge":
        out = edit(out, "actions+=/shadow_dance,if=",
                   "!variable.stealth&variable.blades&variable.last_point&buff.lingering_shadow.stack>=24", "|")
    if dance == "pressure":
        out = edit(out, "actions+=/shadow_dance,if=",
                   "!variable.stealth&active_enemies>=4&variable.last_point&cooldown.shadow_blades.remains>6", "|")
    if dance == "full_charge":
        out = edit(out, "actions+=/shadow_dance,if=",
                   "!variable.stealth&cooldown.shadow_dance.charges>=2&energy>=50", "|")

    bank = options["anticipation"]
    if bank == "secret_first":
        out = edit(out, "actions+=/shadow_blades,if=",
                   "variable.secret<=1.2|variable.art&variable.spend&buff.shadow_techniques.stack>=8", "&")
    if bank == "wait_arts":
        out = edit(out, "actions+=/shadow_blades,if=", "variable.art&variable.spend", "&")
    if bank == "low_energy":
        out = insert_before(out, "actions+=/shuriken_storm,if=",
                            "actions+=/pool_resource,if=!variable.dance&!variable.blades&energy<48&cooldown.shadow_dance.remains<3")
    if bank == "hold_last":
        out = insert_before(out, "actions+=/shadow_dance,if=",
                            "actions+=/call_action_list,name=prime,if=variable.spend&!variable.dance&!variable.art&buff.shadow_techniques.stack>=5&cooldown.shadow_dance.charges>=1&(variable.major|variable.solo)")
    if bank == "hold_no_burst":
        out = edit(out, "actions+=/shadow_dance,if=",
                   "variable.blades|variable.secret<1|cooldown.shadow_dance.charges>=2", "&")
    splash = options["splash"]
    if splash in ("big", "stable", "gain"):
        expr = {
            "big": "active_enemies>=4",
            "stable": "active_enemies>=3&!variable.art",
            "gain": "active_enemies>=3&variable.last_point&variable.room<2",
        }[splash]
        out = edit(out, "actions+=/secret_technique,if=", "variable.last_point&(" + expr + ")", "|")
    if splash == "ignore_pack_coup":
        out = edit(out, "actions+=/coup_de_grace,if=", "active_enemies<5|variable.art", "&")
    if splash == "quick_coup":
        out = edit(out, "actions+=/coup_de_grace,if=", "active_enemies>=3&variable.last_point", "|")
    return out


def key(text):
    return digest(text.encode())[:16]


def evaluate(binary, anchors, options, keys, seeds, count, jobs, batch):
    arms = {"community": COMMUNITY, **anchors}
    desc = {name: {"anchor": name, "options": DEFAULT} for name in anchors}
    for name, changes in options:
        apl = compile_window(anchors[name], changes)
        k = key(apl)
        if apl not in arms.values():
            arms[k] = apl
            desc[k] = {"anchor": name, "options": changes}
    rows = execute(binary, batch, arms, keys, seeds, count, jobs)
    records = []
    for name, scenes in scene_scores(rows).items():
        score, families = fitness(scenes)
        records.append({"id": name, "score": score, "scenes": scenes, "families": families, **desc[name]})
    return sorted(records, key=lambda row: (-row["score"], row["id"]))


def single_changes(anchor, states):
    for key, values in FACTORS.items():
        for value in values:
            if value != states[key]:
                yield anchor, states | {key: value}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--simc", default=which("simc"))
    parser.add_argument("--jobs", default=8, type=int)
    args = parser.parse_args()
    binary = Path(args.simc).resolve()
    prior = json.loads((OUTPUT / "continuation-evolution.json").read_text())
    candidates = [row for row in prior["confirmed"] if row["genome"] is not None]
    anchors = {"overall": make(candidates[0]["genome"])}
    for group in ("single", "pack"):
        row = max(candidates, key=lambda value: value["families"][group])
        if make(row["genome"]) not in anchors.values():
            anchors[group] = make(row["genome"])
    trial = itertools.chain.from_iterable(single_changes(arm, DEFAULT) for arm in anchors)
    first = evaluate(binary, anchors, trial, FIT, (713027,), 104, args.jobs, "continuation-windows-fit")
    write_json(OUTPUT / "continuation-windows-1.json", first)
    print("window stage 1", first[:3], flush=True)
    elite = [*first[:5], max(first, key=lambda row: row["families"]["pack"]),
             max(first, key=lambda row: row["families"]["single"])]
    randomizer = random.Random(41089)
    trial = []
    for _ in range(130):
        arm = randomizer.choice(elite)
        state = dict(arm["options"])
        for factor in randomizer.sample(list(FACTORS), randomizer.randrange(1, 4)):
            state[factor] = randomizer.choice(FACTORS[factor])
        trial.append((arm["anchor"], state))
    second = evaluate(binary, anchors, trial, FIT, (713027,), 104, args.jobs, "continuation-windows-fit")
    write_json(OUTPUT / "continuation-windows-2.json", second)
    breed = sorted({r["id"]: r for r in first + second}.values(), key=lambda row: -row["score"])
    elite = breed[:11] + [max(breed, key=lambda r: r["families"][g]) for g in ("single", "pack", "duo", "waves")]
    final = evaluate(binary, anchors, [(r["anchor"], r["options"]) for r in elite], CONFIRM,
                     (819779, 943621), 400, args.jobs, "continuation-windows-confirm")
    write_json(OUTPUT / "continuation-windows.json", {"final": final, "anchor_genomes": {
        name: next(r["genome"] for r in candidates if make(r["genome"]) == apl) for name, apl in anchors.items()
    }})
    print("window confirmed", final[:3], flush=True)


if __name__ == "__main__":
    main()
