"""Test independently attributable changes, then confirm promising combinations."""
import argparse
import json
import os
from pathlib import Path
import re
from statistics import mean

from battle_analysis.paths import write_json
from run import OUTPUT, arms, execute
from scenarios import DEVELOPMENT, DEVELOPMENT_SEEDS


def replace_once(apl, before, after):
    if apl.count(before) != 1:
        raise ValueError(f"Expected a unique source rule: {before}")
    return apl.replace(before, after)


def gemini_base(frozen, detailed=False):
    key = "gemini" if detailed else "gemini_practical"
    # All frozen uses are an OR branch with a single numeric comparison.
    apl = re.sub(r"\|fight_remains<=?\d+", "", frozen[key])
    return "\n".join(line for line in apl.splitlines() if line.startswith("actions")) + "\n"


def duo(apl, mode):
    """Add GPT's first-Danse Eviscerate and range-aware two-target generation."""
    if mode in ("finish", "both"):
        key = "actions.finish+=/black_powder,if="
        extra = ("actions.finish+=/eviscerate,if=variable.targets=2&buff.shadow_dance.up"
                 "&talent.danse_macabre&!used_for_danse&combo_points>=cp_max_spend\n")
        apl = replace_once(apl, key, extra + key)
    if mode in ("build", "both"):
        key = "actions.build=shuriken_storm,if=buff.shadow_dance.up&buff.premeditation.up"
        apl = replace_once(apl, key, key + "\n"
                           "actions.build+=/shuriken_storm,if=variable.targets=2&buff.shadow_dance.up"
                           "&buff.silent_storm.up&!used_for_danse\n"
                           "actions.build+=/shadowstrike,if=variable.targets=2&buff.shadow_dance.up")
    return apl


def observed_pack(apl, mode):
    """Use already observed count changes and no encounter event expressions."""
    key = "actions+=/variable,name=targets,value=spell_targets.shuriken_storm\n"
    state = ("actions+=/variable,name=pack_growth,value=variable.targets>variable.previous_targets"
             "&variable.previous_targets>0\n"
             "actions+=/variable,name=pack_added_at,value=time,if=variable.pack_growth\n"
             "actions+=/variable,name=previous_targets,value=variable.targets\n")
    apl = replace_once(apl, key, key + state)
    fresh = "variable.pack_added_at>0&time-variable.pack_added_at<=5"
    if mode in ("pool", "both"):
        apl = replace_once(apl, "variable.targets>=4&(!cooldown.shadow_blades.ready|buff.ancient_arts.up)",
                           f"variable.targets>=4&(variable.targets>=6|({fresh}))"
                           "&(!cooldown.shadow_blades.ready|buff.ancient_arts.up)"
                           "|variable.targets>=4&cooldown.secret_technique.remains>=6")
    if mode in ("react", "both"):
        key = "actions.cds+=/shadow_dance,if=buff.shadow_blades.up&"
        prior = ("actions.cds+=/shadow_dance,if=variable.ready_dance&variable.targets>=3"
                 f"&{fresh}&cooldown.secret_technique.remains<1.5"
                 "&cooldown.shadow_blades.remains>8\n")
        apl = replace_once(apl, key, prior + key)
    return apl


def spare_charge(apl, mode):
    key = "actions.cds+=/shadow_dance,if=buff.shadow_blades.up&"
    condition = ("variable.ready_dance&cooldown.shadow_dance.charges_fractional>=1.82"
                 "&cooldown.secret_technique.remains<=2"
                 "&cooldown.shadow_blades.remains>7&(!variable.need_aa|variable.targets>=3)")
    if mode == "wide":
        condition = condition.replace("remains<=2", "remains<=4")
    return replace_once(apl, key, f"actions.cds+=/shadow_dance,if={condition}\n" + key)


def gore(apl, mode):
    key = "actions.cds+=/shadow_blades,if="
    if mode == "pack":
        prior = ("actions.cds+=/goremaws_bite,if=!variable.in_stealth&variable.targets>=3"
                 "&combo_points>=cp_max_spend-1&cooldown.shadow_blades.ready"
                 "&cooldown.shadow_dance.ready&cooldown.secret_technique.remains<2.5\n")
        return replace_once(apl, key, prior + key)
    return replace_once(apl, "cooldown.secret_technique.remains<=1.5",
                        "cooldown.secret_technique.remains<=2.5")


def reserve(apl, seconds):
    return apl.replace("cooldown.secret_technique.duration-10",
                       f"cooldown.secret_technique.duration-{seconds}")


def spend(apl, mode):
    if mode == "duo-priority":
        key = "actions.finish+=/black_powder,if="
        return replace_once(apl, key, key + "(variable.targets!=2|!buff.ancient_arts.up)&")
    if mode == "full":
        return replace_once(apl, "name=finish,if=combo_points>=6",
                            "name=finish,if=combo_points>=cp_max_spend|buff.supercharge_1.up&combo_points>=6")
    return replace_once(apl, "variable.targets=3&cooldown.secret_technique.remains>=6",
                        "variable.targets=3&cooldown.secret_technique.remains>=3")


def fill(apl, mode):
    if mode == "lingering":
        key = "actions+=/call_action_list,name=finish"
        return replace_once(apl, key, "actions+=/backstab,if=!variable.in_stealth&variable.targets=1"
                            "&buff.lingering_shadow.stack>=28&combo_points<cp_max_spend\n"
                            + key)
    if mode == "cap_build":
        return replace_once(apl, "variable.in_stealth|energy>60", "variable.in_stealth|energy>52")
    return replace_once(apl, "actions.finish+=/secret_technique,if=buff.shadow_dance.up&combo_points>=7",
                        "actions.finish+=/secret_technique,if=buff.shadow_dance.up"
                        "&(combo_points>=cp_max_spend|buff.supercharge_1.up&combo_points>=6)")


def gpt_art(apl):
    for role in ("single", "duo", "pack"):
        key = f"actions.{role}_policy+=/secret_technique,if=variable.last_point&(variable.dance"
        rule = (f"actions.{role}_policy+=/call_action_list,name={role}_prime"
                ",if=variable.spend&!variable.stealth&!variable.art&buff.shadow_techniques.stack>=5"
                "&(active_enemies<=2|variable.major|variable.solo)\n")
        apl = replace_once(apl, key, rule + key)
    return apl


def variants(frozen):
    practical = gemini_base(frozen)
    detailed = gemini_base(frozen, detailed=True)
    entries = {"practical": practical, "detailed": detailed, "gpt-art": gpt_art(frozen["gpt"])}
    modules = {
        "duo-finish": (duo, "finish"), "duo-build": (duo, "build"), "duo-both": (duo, "both"),
        "pack-pool": (observed_pack, "pool"), "pack-react": (observed_pack, "react"),
        "pack-both": (observed_pack, "both"), "charge": (spare_charge, "narrow"),
        "charge-wide": (spare_charge, "wide"), "gore-pack": (gore, "pack"),
        "gore-early": (gore, "early"), "reserve-8": (reserve, 8), "reserve-12": (reserve, 12),
        "spend-full": (spend, "full"), "spend-duo-priority": (spend, "duo-priority"),
        "spend-3t": (spend, "3t"), "lingering": (fill, "lingering"),
        "cap-build": (fill, "cap_build"), "secret-supercharged": (fill, "secret"),
    }

    def add(keys, base=practical, prefix=""):
        apl = base
        for key in keys:
            transform, parameter = modules[key]
            apl = transform(apl, parameter)
        entries[prefix + "+".join(keys)] = apl

    for key in modules:
        add([key])
    for key in ("duo-finish", "duo-both", "charge", "pack-pool"):
        add([key], detailed, "detail+")
    for keys in (("duo-both", "pack-both"), ("duo-both", "gore-pack"),
                 ("duo-both", "spend-duo-priority"), ("duo-both", "charge"),
                 ("duo-finish", "charge"), ("gore-pack", "pack-pool"),
                 ("charge", "gore-pack"), ("reserve-12", "pack-pool")):
        add(keys)
    return entries


def rank(result):
    baseline = "practical"
    families = (("single", "short", "long", "hp"), ("duo",), ("pack",), ("waves", "waves-bugs-off"))
    ranked = []
    for arm in result["apl_sha256"]:
        if arm in ("community", "community_no_end", "gpt", "gemini", "gemini_practical"):
            continue
        scores = {}
        for scene in result["scenes"]:
            changes = result["comparisons"][scene].get(f"{arm}/{baseline}", {})
            total = changes.get("dps", {}).get("pct", 0)
            priority = changes.get("priority", {}).get("pct", total)
            scores[scene] = .60 * total + .40 * priority
        family_scores = [mean(scores[key] for key in family) for family in families]
        ranked.append({"arm": arm, "score": .75 * mean(family_scores) + .25 * min(scores.values()),
                       "family_scores": family_scores, "scene_scores": scores})
    return sorted(ranked, key=lambda row: (-row["score"], row["arm"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=("screen", "confirm"))
    parser.add_argument("--simc", default=os.environ.get("SIMC_BIN", "~/.local/bin/simc"), type=Path)
    parser.add_argument("--jobs", type=int, default=10)
    args = parser.parse_args()
    frozen = arms()
    entries = variants(frozen)
    if args.step == "screen":
        seeds, count = DEVELOPMENT_SEEDS[:1], 145
    else:
        # Winners by overall objective and by family, plus practical and detailed controls.
        screen = json.loads((OUTPUT / "screen.json").read_text())
        leaders = [row["arm"] for row in screen["ranking"][:6]]
        leaders += [max(screen["ranking"], key=lambda row: row["family_scores"][i])["arm"]
                    for i in range(4)]
        keys = dict.fromkeys(["practical", "detailed", *leaders])
        entries = {key: entries[key] for key in keys}
        entries.update({key: frozen[key] for key in ("community", "gpt", "gemini", "gemini_practical")})
        seeds, count = DEVELOPMENT_SEEDS[1:], 480
    pairings = [(key, "practical") for key in entries if key != "practical"]
    result = execute(args.simc.expanduser().resolve(), entries, DEVELOPMENT, seeds, count,
                     args.jobs, pairings)
    result["ranking"] = rank(result)
    write_json(OUTPUT / f"{args.step}.json", result)
    for key, apl in entries.items():
        if key not in frozen:
            (OUTPUT / f"{key}.simc").write_text(apl)
    print(f"{args.step}: {len(result['runs'])} jobs, {result['effective_iterations']} effective", flush=True)
    for row in result["ranking"][:12]:
        print(row["arm"], round(row["score"], 3),
              {k: round(v, 2) for k, v in row["scene_scores"].items()}, flush=True)


if __name__ == "__main__":
    main()
