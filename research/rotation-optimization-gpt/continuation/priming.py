"""Test attack-speed maintenance and major-window preparation without end timers."""
import argparse
import itertools
import json
from pathlib import Path
from shutil import which
import sys

from battle_analysis.paths import write_json

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from experiment import OUTPUT, digest, execute
from policy import make
from protocol import CONFIRM
from study import COMMUNITY, fitness, scene_scores
from windows import compile_window, edit, insert_before

SND = ("base", "start6", "start4", "refresh6", "refresh5", "during_idle", "reset_burst")
MAJOR = ("base", "pool5", "ready_charge", "first_gore", "align", "pool7", "prepare_packs")


def prime(apl, snd, major):
    # Model a real buff: faster swings increase Shadow Techniques opportunities.
    # The 6-point global fallback would copy stock behavior; keep refresh explicit.
    if snd != "base":
        expression = {
            "start6": "!buff.slice_and_dice.up&variable.last_point",
            "start4": "!buff.slice_and_dice.up&combo_points>=4",
            "refresh6": "buff.slice_and_dice.remains<=2&variable.last_point",
            "refresh5": "buff.slice_and_dice.remains<=1.5&combo_points>=cp_max_spend-2",
            "during_idle": "!variable.dance&buff.slice_and_dice.remains<=4&variable.spend",
            "reset_burst": "buff.slice_and_dice.remains<=3&variable.last_point&(!variable.dance|!variable.blades)",
        }[snd]
        apl = insert_before(apl, "actions+=/shadow_blades,if=", f"actions+=/eviscerate,if={expression}")
    if major == "pool5":
        apl = edit(apl, "actions+=/shadow_blades,if=", "variable.art|buff.shadow_techniques.stack>=5", "&")
    if major == "ready_charge":
        apl = edit(apl, "actions+=/shadow_blades,if=", "cooldown.shadow_dance.charges_fractional>=1.6", "&")
    if major == "first_gore":
        apl = insert_before(apl, "actions+=/shadow_blades,if=",
                            "actions+=/goremaws_bite,if=variable.major&variable.last_point&!variable.dance")
    if major == "align":
        apl = edit(apl, "actions+=/shadow_blades,if=", "variable.art&variable.spend&variable.secret<1.5", "&")
    if major == "pool7":
        apl = edit(apl, "actions+=/shadow_blades,if=",
                   "variable.art&buff.shadow_techniques.stack>=cp_max_spend|buff.shadow_techniques.stack<3", "&")
    if major == "prepare_packs":
        apl = edit(apl, "actions+=/shadow_blades,if=",
                   "active_enemies<=1|variable.art|buff.shadow_techniques.stack<3", "&")
    return apl


def context(single, duo, pack):
    """Dispatch each GCD by current active targets, sharing actor state and cooldowns."""
    precombat = [row for row in single.splitlines() if row.startswith("actions.precombat")]
    root = [
        *precombat, "actions=auto_attack",
        "actions+=/call_action_list,name=single_policy,if=active_enemies<=1",
        "actions+=/call_action_list,name=duo_policy,if=active_enemies=2",
        "actions+=/call_action_list,name=pack_policy,if=active_enemies>=3",
    ]
    for label, apl in (("single", single), ("duo", duo), ("pack", pack)):
        main_count = 0
        for line in apl.splitlines():
            if line.startswith("actions+="):
                assignment = "=" if main_count == 0 else "+="
                root.append(line.replace("actions+=", f"actions.{label}_policy{assignment}", 1)
                            .replace("name=prime,", f"name={label}_prime,")
                            .replace("name=decay,", f"name={label}_decay,"))
                main_count += 1
            elif line.startswith(("actions.prime", "actions.decay")):
                root.append(line.replace("actions.", f"actions.{label}_", 1))
    return "\n".join(root) + "\n"


def audit(binary, arms, runs, seed, n, jobs, batch):
    records = execute(binary, batch, {"community": COMMUNITY, **arms}, runs, seed, n, jobs)
    return sorted(({"id": k, "score": fitness(v)[0], "families": fitness(v)[1], "scenes": v}
                   for k, v in scene_scores(records).items()), key=lambda row: (-row["score"], row["id"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--simc", default=which("simc"))
    parser.add_argument("--jobs", default=8, type=int)
    args = parser.parse_args()
    binary = Path(args.simc).resolve()
    prior = json.loads((OUTPUT / "continuation-windows.json").read_text())
    templates = {r["id"]: compile_window(make(prior["anchor_genomes"][r["anchor"]]), r["options"])
                 for r in prior["final"]}
    best = prior["final"][0]
    pack = max(prior["final"], key=lambda r: r["families"]["pack"])
    single = max(prior["final"], key=lambda r: r["families"]["single"])
    duo = max(prior["final"], key=lambda r: r["families"]["duo"])
    arms = {}
    trace = {}
    for base in {best["id"], pack["id"], single["id"]}:
        for snd, mg in itertools.product(SND, MAJOR):
            if base != best["id"] and snd != "base" and mg != "base":
                continue
            apl = prime(templates[base], snd, mg)
            k = digest(apl.encode())[:16]
            arms[k] = apl
            trace[k] = {"template": base, "snd": snd, "major": mg}
    fits = tuple(name for name in CONFIRM if name != "h56")
    early = audit(binary, arms, fits, (207731,), 108, args.jobs, "continuation-priming-fit")
    # Keep robust winners and family specialists; then test their dispatch in waves.
    pool = early[:9] + [max(early, key=lambda r: r["families"][g]) for g in ("single", "duo", "pack", "waves")]
    plain = {r["id"]: arms[r["id"]] for r in pool}
    dispatch = {}
    for a, b, c in itertools.product(
        (max(early, key=lambda r: r["families"]["single"])["id"], early[0]["id"]),
        (max(early, key=lambda r: r["families"]["duo"])["id"], early[0]["id"]),
        (max(early, key=lambda r: r["families"]["pack"])["id"], early[0]["id"]),
    ):
        members = [arms[a], arms[b], arms[c]]
        if len(set(members)) == 1:
            continue
        apl = context(*members)
        name = digest(apl.encode())[:16]
        dispatch[name] = apl
        trace[name] = {"single": a, "duo": b, "pack": c}
    # Independent variant approximating the v1 target-count selector.
    apl = context(templates[single["id"]], templates[duo["id"]], templates[pack["id"]])
    name = digest(apl.encode())[:16]
    dispatch[name] = apl
    trace[name] = {"single_window": single["id"], "duo_window": duo["id"], "pack_window": pack["id"]}
    models = {"window": templates[best["id"]], **plain, **dispatch}
    final = audit(binary, models, CONFIRM, (409807, 509909), 520, args.jobs, "continuation-priming-confirm")
    for row in final:
        name = row["id"]
        (OUTPUT / f"continuation-arm-{name}.simc").write_text(models[name])
    result = {"screen": early, "confirm": final, "origins": trace, "window_reference": best["id"]}
    write_json(OUTPUT / "continuation-priming.json", result)
    print("priming confirmed", final[:5], flush=True)


if __name__ == "__main__":
    main()
