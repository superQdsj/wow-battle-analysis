"""Check local rule interactions on health-driven pulls and fresh development cells."""
import argparse
import json
import os
from pathlib import Path
from statistics import mean

from battle_analysis.paths import write_json
from run import OUTPUT, arms, execute
from scenarios import DEVELOPMENT, Scene
from search import duo, gemini_base, observed_pack, replace_once, reserve, variants

SEEDS = (458513, 1155973, 2145871)
CASES = DEVELOPMENT | {
    "duo-offset": Scene(224, 2, profile="liaoluo", vary=.11),
    "pack-offset": Scene(169, 4, profile="exxiw"),
    "waves-overlap": Scene(241, events="adds,count=2,first=5,duration=21,cooldown=43"
                           "/adds,count=4,first=17,duration=13,cooldown=43"
                           "/invulnerable,first=36,duration=3,cooldown=43"),
    "route-dev": Scene(1000, route_health=47_000_000, events=(
        "pull,pull=1,enemies=Shard:4200000|Collector:1250000:humanoid:4"
        "/pull,pull=2,delay=8,enemies=BOSS_Warden:23000000|Acolyte:2000000"
        "/pull,pull=3,delay=12,enemies=Reaper:6800000|Hunter:1500000:humanoid:4"
    )),
}

FAMILIES = (("single", "short", "long", "hp"), ("duo", "duo-offset"),
            ("pack", "pack-offset"), ("waves", "waves-bugs-off", "waves-overlap"), ("route-dev",))


def art_priority(apl, mode):
    if mode == "all":
        conditions = "buff.ancient_arts.up"
    elif mode == "outside":
        conditions = "buff.ancient_arts.up&!buff.shadow_dance.up"
    else:
        conditions = "buff.ancient_arts.up&buff.shadow_dance.up"
    return replace_once(apl, "actions.finish+=/black_powder,if=",
                        f"actions.finish+=/black_powder,if=(variable.targets!=2|!({conditions}))&")


def duo_blades(apl):
    old = ("actions.cds+=/shadow_blades,if=variable.ready_dance&cooldown.shadow_dance.charges_fractional>=1"
           "&buff.ancient_arts.up&cooldown.secret_technique.ready")
    return replace_once(apl, old, old + "|variable.targets=2&variable.ready_dance"
                        "&cooldown.shadow_dance.charges>=1&cooldown.secret_technique.remains<2"
                        "&(buff.ancient_arts.up|buff.shadow_techniques.stack<5)")


def pack_budget(apl, bonus):
    anchor = "actions.cds+=/shadow_dance,if=buff.shadow_blades.up&"
    rule = ("actions.cds+=/shadow_dance,if=variable.ready_dance&variable.targets>=4"
            f"&cooldown.shadow_dance.charges_fractional>={bonus}&cooldown.secret_technique.remains<=2"
            "&cooldown.shadow_blades.remains>8\n")
    return replace_once(apl, anchor, rule + anchor)


def shadowmeld_guard(apl):
    old = "actions.cds+=/shadowmeld,if=energy>=50&!variable.in_stealth&combo_points.deficit>=2"
    return replace_once(apl, old, old + "&!buff.shadow_blades.up"
                        "&(cooldown.secret_technique.remains>2|!cooldown.shadow_dance.ready)")


def options(frozen):
    base = duo(gemini_base(frozen), "both")
    both = variants(frozen)
    full = both["detail+duo-both"]
    pack = both["duo-both+pack-both"]
    return {
        "practical": both["practical"], "duo": base, "duo-detail": full,
        "duo-art-all": art_priority(base, "all"),
        "duo-art-out": art_priority(base, "outside"),
        "duo-art-in": art_priority(base, "inside"),
        "duo-blades": duo_blades(full),
        "duo-art-in-blades": duo_blades(art_priority(full, "inside")),
        "duo-art-out-blades": duo_blades(art_priority(full, "outside")),
        "duo-art-all-blades": duo_blades(art_priority(full, "all")),
        "duo-pack": pack,
        "duo-pack-detail": observed_pack(full, "both"),
        "duo-pack-react": observed_pack(base, "react"),
        "duo-pack-detail-budget": pack_budget(observed_pack(full, "both"), 1.60),
        "duo-pack-budget": pack_budget(pack, 1.55),
        "duo-budget": pack_budget(base, 1.75),
        "duo-meld": shadowmeld_guard(full),
        "duo-pack-meld": shadowmeld_guard(pack),
        "duo-pack-art-in": art_priority(pack, "inside"),
        "duo-pack-art-out": art_priority(pack, "outside"),
        "duo-pack-art-in-blades": duo_blades(art_priority(pack, "inside")),
        "duo-pack-art-out-blades": duo_blades(art_priority(pack, "outside")),
        "duo-pack-reserve-11": reserve(pack, 11),
    }


def summarize(report, contenders):
    rankings = []
    for arm in contenders:
        gains = {}
        for scene, report_pairs in report["comparisons"].items():
            against = report_pairs.get(f"{arm}/practical")
            if against is None:
                gains[scene] = 0.0
                continue
            if scene.startswith("route"):
                total = -against["duration"]["pct"]
            else:
                total = against["dps"]["pct"]
            priority = against.get("priority", {}).get("pct", total)
            gains[scene] = .65 * total + .35 * priority
        families = [mean(gains[case] for case in family) for family in FAMILIES]
        score = .82 * mean(families) + .18 * min(gains.values())
        rankings.append({"arm": arm, "score": score, "family_scores": families, "scenes": gains})
    return sorted(rankings, key=lambda row: (-row["score"], row["arm"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=("probe", "repeat"))
    parser.add_argument("--simc", default=os.environ.get("SIMC_BIN", "~/.local/bin/simc"), type=Path)
    parser.add_argument("--jobs", type=int, default=10)
    args = parser.parse_args()
    frozen = arms()
    pool = options(frozen)
    if args.step == "probe":
        seeds, count = SEEDS[:1], 155
    else:
        probes = json.loads((OUTPUT / "probe.json").read_text())["ranking"]
        best = [row["arm"] for row in probes[:7]]
        best += [max(probes, key=lambda row: row["family_scores"][i])["arm"] for i in range(5)]
        pool = {key: pool[key] for key in dict.fromkeys(("practical", "duo-pack", *best))}
        seeds, count = SEEDS[1:], 480
    entries = pool | {key: frozen[key] for key in ("community", "gpt", "gemini", "gemini_practical")}
    result = execute(args.simc.expanduser().resolve(), entries, CASES, seeds, count, args.jobs,
                     [(key, "practical") for key in entries if key != "practical"])
    result["ranking"] = summarize(result, pool)
    write_json(OUTPUT / f"{args.step}.json", result)
    for key, apl in pool.items():
        (OUTPUT / f"refine-{key}.simc").write_text(apl)
    for row in result["ranking"]:
        print(row["arm"], round(row["score"], 3),
              [round(x, 3) for x in row["family_scores"]],
              min(row["scenes"].values()), flush=True)


if __name__ == "__main__":
    main()
