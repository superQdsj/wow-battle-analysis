"""Test late-window, builder and charge-budget hypotheses on development scenes."""
import argparse
import itertools
import json
from pathlib import Path
from shutil import which

from battle_analysis.paths import write_json
from experiment import DEV, OUTPUT, PROJECT, digest, execute
from refine import add_if, insert_before, line, mutate
from search import build, score

GROUPS = {
    "ending": ("base", "one", "two", "five_cp", "never"),
    "delay": ("base", "recover", "bridge_early", "bridge_late", "both"),
    "prepare": ("base", "stacks", "dance_only", "expired", "late_blades"),
    "generator": ("base", "unseen", "open_ss", "ss_aoe", "storm_right", "aoe_point"),
    "major": ("base", "complete", "on_time", "no_extra", "full_only"),
    "bite": ("base", "low_cp", "peak", "no_full", "spend_next"),
    "minor": ("base", "fast", "due", "fully", "no_cap", "wide"),
}
DEFAULT = dict.fromkeys(GROUPS, "base")


def modify(apl, knobs):
    choice = knobs["ending"]
    if choice in ("one", "two", "five_cp", "never"):
        new = {"one": "variable.last_point&variable.dance&buff.shadow_dance.remains<=1",
               "two": "variable.last_point&variable.dance&buff.shadow_dance.remains<=2",
               "five_cp": "combo_points>=cp_max_spend-2&variable.dance&buff.shadow_dance.remains<=1.3",
               "never": "0"}[choice]
        apl = apl.replace("variable.last_point&variable.dance&buff.shadow_dance.remains<=1.3", new)
    choice = knobs["delay"]
    if choice == "recover":
        apl = add_if(apl, "secret_technique", "variable.last_point&variable.blades&buff.shadow_blades.remains<=2", "|")
    if choice in ("bridge_early", "bridge_late", "both"):
        threshold = {"bridge_early": 7, "bridge_late": 3, "both": 7}[choice]
        apl = apl.replace("buff.shadow_blades.remains<5", f"buff.shadow_blades.remains<{threshold}")
    if choice == "both":
        apl = add_if(apl, "secret_technique", "variable.last_point&variable.blades&buff.shadow_blades.remains<=2", "|")
    choice = knobs["prepare"]
    if choice == "stacks":
        apl = apl.replace("buff.shadow_techniques.stack>=5", "buff.shadow_techniques.stack>=cp_max_spend")
    if choice == "dance_only":
        old = next(s for s in apl.splitlines() if s.startswith("actions+=/call_action_list,name=prime,if=variable.spend&variable.art"))
        apl = apl.replace(old + "\n", "")
    if choice == "expired":
        apl = apl.replace("buff.shadow_dance.remains>2", "buff.shadow_dance.remains>1.3")
    if choice == "late_blades":
        apl = apl.replace("buff.shadow_dance.remains<2)", "buff.shadow_dance.remains<2|variable.blades&buff.shadow_blades.remains<2)")
    choice = knobs["generator"]
    if choice == "unseen":
        apl = insert_before(apl, "black_powder", "shadowstrike",
                            "variable.dance&variable.room<=1&buff.disorienting_strikes.up&!variable.art&buff.shadow_techniques.stack>=5")
    if choice == "open_ss":
        apl = insert_before(apl, "shuriken_storm", "shadowstrike",
                            "buff.stealth.up&active_enemies<=2")
    if choice == "ss_aoe":
        apl = insert_before(apl, "shuriken_storm", "shadowstrike",
                            "variable.dance&active_enemies>=3&!used_for_danse&!buff.silent_storm.up&variable.room>=2")
    if choice == "storm_right":
        apl = add_if(apl, "shuriken_storm", "active_enemies>=2|!buff.the_rotten.up|!buff.disorienting_strikes.up")
    if choice == "aoe_point":
        apl = add_if(apl, "shuriken_storm", "active_enemies<3|variable.room>=2|buff.silent_storm.up")
    choice = knobs["major"]
    if choice == "complete":
        apl = add_if(apl, "shadow_blades", "variable.art|variable.secret<1&buff.shadow_techniques.stack<5")
    if choice == "on_time":
        apl = add_if(apl, "shadow_blades", "variable.major&!variable.stealth&variable.spend&cooldown.shadow_blades.ready&variable.secret<1", "|")
    if choice == "no_extra":
        apl = apl.replace("cooldown.shadow_blades.remains>13", "cooldown.shadow_blades.remains>18")
    if choice == "full_only":
        apl = add_if(apl, "shadow_blades", "variable.spend")
    choice = knobs["bite"]
    if choice == "low_cp":
        apl = add_if(apl, "goremaws_bite", "variable.room>=3|variable.dance&variable.art")
    if choice == "peak":
        apl = insert_before(apl, "secret_technique", "goremaws_bite",
                            "variable.dance&variable.blades&variable.art&buff.shadow_dance.elapsed<2")
    if choice == "no_full":
        apl = add_if(apl, "goremaws_bite", "!variable.spend|!variable.art&buff.shadow_techniques.stack>=5")
    if choice == "spend_next":
        apl = add_if(apl, "goremaws_bite", "variable.last_point|variable.dance|variable.room>=4")
    choice = knobs["minor"]
    if choice == "fast":
        apl = apl.replace("variable.secret<=2", "variable.secret<=3.5")
    if choice == "due":
        apl = apl.replace("variable.secret<=2", "variable.secret<=0.25")
    if choice == "fully":
        apl = apl.replace("variable.last_point|combo_points<=3", "variable.spend|combo_points<=2")
    if choice == "no_cap":
        apl = apl.replace("|cooldown.shadow_dance.charges_fractional>=1.85", "")
    if choice == "wide":
        apl = apl.replace("(variable.last_point|combo_points<=3)", "1")
    return apl


def eval_options(binary, start, options, keys, seeds, count, jobs, batch):
    apls, mutations = {}, {}
    for option in options:
        apl = modify(start, option)
        key = digest(apl.encode())[:12]
        apls.setdefault(key, apl)
        mutations.setdefault(key, option)
    apls["community"] = (PROJECT / "apls/community.simc").read_text()
    runs = execute(binary, batch, apls, keys, seeds, count, jobs)
    community = {(r["scenario"], r["seed"]): r["dps"]["mean"] for r in runs if r["strategy"] == "community"}
    effects = {key: {scene: [] for scene in keys} for key in mutations}
    for r in runs:
        key = r["strategy"]
        if key != "community":
            control = community[r["scenario"], r["seed"]]
            effects[key][r["scenario"]].append(100 * (r["dps"]["mean"] / control - 1))
    ranked = sorted(mutations, key=lambda k: (-score(effects[k]), k))
    results = [{"sha_prefix": key, "knobs": mutations[key], "score": score(effects[key]),
                "seed_effects_pct": effects[key]} for key in ranked]
    print(batch, results[:3], flush=True)
    write_json(OUTPUT / f"{batch}.json", results)
    return results


def neighbors(knobs):
    return (knobs | {group: variant} for group, variants in GROUPS.items() for variant in variants)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--simc", default=which("simc"))
    parser.add_argument("--jobs", type=int, default=8)
    args = parser.parse_args()
    binary = Path(args.simc).resolve()
    first = json.loads((OUTPUT / "search-winner.json").read_text())
    second = json.loads((OUTPUT / "refine-winner.json").read_text())
    start = mutate(build(first["genome"]), second["genome"])
    round1 = eval_options(binary, start, neighbors(DEFAULT), DEV, [832861], 180, args.jobs, "targeted-1")
    top = [row["knobs"] for row in round1[:4]]
    round2 = eval_options(binary, start, itertools.chain.from_iterable(neighbors(n) for n in top),
                          DEV, [832861], 180, args.jobs, "targeted-2")
    finalists = [row["knobs"] for row in round2[:10] + round1[:4]] + [DEFAULT]
    confirmed = eval_options(binary, start, finalists, DEV, [2374619, 3279691], 650,
                             args.jobs, "targeted-confirm")
    winner = confirmed[0]["knobs"]
    apl = modify(start, winner)
    (OUTPUT / "targeted.simc").write_text(apl)
    write_json(OUTPUT / "targeted-winner.json",
               {"knobs": winner, "sha256": digest(apl.encode()), "ranked": confirmed})


if __name__ == "__main__":
    main()
