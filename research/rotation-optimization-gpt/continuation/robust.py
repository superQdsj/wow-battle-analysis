"""Stress the charge scheduler on additional development contexts before freezing."""
import argparse
import hashlib
import itertools
import json
from pathlib import Path
import random
from shutil import which
from statistics import mean
import sys

from battle_analysis.paths import write_json

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from experiment import OUTPUT, SCENARIOS, Scenario, compare, execute
from protocol import CONFIRM
from study import COMMUNITY, FAMILIES, fitness, scene_scores

EXTRA = {
    "xs154": Scenario(154),
    "xs263": Scenario(263, profile="haste"),
    "xh75": Scenario(2000, hp=75_000_000),
    "xd117": Scenario(117, 2),
    "xp209": Scenario(209, 5, profile="haste"),
    "xw189": Scenario(189, events=(
        "adds,count=1,first=4,duration=18,cooldown=43"
        "/adds,count=3,first=24,duration=14,cooldown=43"
        "/invulnerable,first=38,duration=3,cooldown=43"
    )),
}
FAMILIES["single"] += ("xs154", "xs263", "xh75")
FAMILIES["duo"] += ("xd117",)
FAMILIES["pack"] += ("xp209",)
FAMILIES["waves"] += ("xw189",)
SCENARIOS.update(EXTRA)

OPTIONS = {
    "reserve": ("base", "adaptive_short", "margin", "fast_cd", "per_pack", "lean", "wide"),
    "bridge": ("base", "earlier", "residual", "late", "energy"),
    "use_blades": ("base", "on_art", "opening", "later_arts", "fast_cd"),
    "prime_focus": ("base", "only_out", "cleave_mid", "early_late", "fast_prepare"),
    "casting": ("base", "high_refill", "gate_short", "always_packs"),
    "carry_gap": ("base", "no_relax", "energized", "stealth_gcd"),
}
DEFAULT = dict.fromkeys(OPTIONS, "base")


def transform(apl, opts):
    rows = []
    for row in apl.splitlines():
        if ",name=solo,value=" in row:
            budget = {
                "adaptive_short": "cooldown.shadow_blades.remains>6&cooldown.shadow_blades.remains>20*(2-cooldown.shadow_dance.charges_fractional)",
                "margin": "cooldown.shadow_blades.remains>8&cooldown.shadow_blades.remains>21*(2-cooldown.shadow_dance.charges_fractional)+1",
                "fast_cd": "cooldown.shadow_blades.remains>7&cooldown.shadow_blades.remains>20*(2-cooldown.shadow_dance.charges_fractional)-2*(cooldown.secret_technique.duration<15)",
                "per_pack": "cooldown.shadow_blades.remains>7-2*(active_enemies>=3)&cooldown.shadow_blades.remains>20*(2-cooldown.shadow_dance.charges_fractional)",
                "lean": "cooldown.shadow_blades.remains>5&cooldown.shadow_blades.remains>14*(2-cooldown.shadow_dance.charges_fractional)",
                "wide": "cooldown.shadow_blades.remains>12&cooldown.shadow_blades.remains>20*(2-cooldown.shadow_dance.charges_fractional)",
            }.get(opts["reserve"])
            if budget:
                row = row.split(",value=", 1)[0] + f",value=variable.secret<=2&({budget})"
        if "/shadow_dance,if=" in row:
            mode = opts["bridge"]
            if mode == "earlier":
                row = row.replace("buff.shadow_blades.remains<5", "buff.shadow_blades.remains<6.5")
            if mode == "residual":
                row = row.replace("buff.shadow_blades.remains<5",
                                  "buff.shadow_blades.remains<5|buff.lingering_shadow.stack>=35&variable.last_point")
            if mode == "late":
                row = row.replace("buff.shadow_blades.remains<5", "buff.shadow_blades.remains<3.5")
            if mode == "energy":
                row = row.replace("variable.secret<3|buff.shadow_blades.elapsed<2",
                                  "variable.secret<3&energy>=55|buff.shadow_blades.elapsed<2")
        if "/shadow_blades,if=" in row:
            mode = opts["use_blades"]
            if mode == "on_art":
                row = row.replace("(variable.art|buff.shadow_techniques.stack<5)", "variable.art")
            if mode == "opening":
                row = row.replace("(variable.art|buff.shadow_techniques.stack<5)",
                                  "(variable.art|buff.shadow_techniques.stack<5|buff.bloodlust.up)")
            if mode == "later_arts":
                row = row.replace("(variable.art|buff.shadow_techniques.stack<5)", "(variable.art|buff.bloodlust.up)")
            if mode == "fast_cd":
                row = row.replace("variable.secret<3", "variable.secret<2|cooldown.secret_technique.duration<15&variable.secret<5")
        if "/call_action_list,name=" in row and "_prime,if=variable.spend&!variable.art" in row:
            mode = opts["prime_focus"]
            old = "variable.dance&buff.shadow_dance.remains>2&(prev_gcd.1.secret_technique|buff.shadow_dance.elapsed<3)"
            new = {
                "only_out": "0",
                "cleave_mid": old + "|active_enemies>=3&variable.dance&buff.shadow_dance.remains>2.7",
                "early_late": old.replace("remains>2", "remains>1.25").replace("elapsed<3", "elapsed<3.5"),
                "fast_prepare": old + "|variable.blades&variable.dance&buff.shadow_dance.remains>2",
            }.get(mode, old)
            row = row.replace(old, new)
        if "/secret_technique,if=variable.last_point&(variable.dance" in row:
            mode = opts["casting"]
            if mode == "high_refill":
                row = row.replace("stack<5", "stack<6")
            if mode == "gate_short":
                row = row.replace("cooldown.shadow_dance.remains>4", "cooldown.shadow_dance.remains>6")
            if mode == "always_packs":
                row += "|active_enemies>=4&variable.last_point"
        if "/vanish,if=" in row or "/shadowmeld,if=" in row:
            mode = opts["carry_gap"]
            if mode == "no_relax":
                row += "&!variable.solo&!variable.major"
            if mode == "energized":
                row += "&energy>=50"
            if mode == "stealth_gcd":
                row = row.replace("variable.room>=3", "variable.room>=2")
        rows.append(row)
    return "\n".join(rows) + "\n"


def fitness_robust(scenes):
    normal, family = fitness(scenes)
    left = sorted(scenes.values())
    lower_tail = mean(left[:max(1, len(left) // 4)])
    return .70 * normal + .30 * lower_tail, family


def round_of(binary, base, specs, scenes, seeds, n, jobs, batch):
    arms = {"community": COMMUNITY}
    descriptions = {}
    by_content = set()
    for opts in specs:
        apl = transform(base, opts)
        if apl in by_content:
            continue
        by_content.add(apl)
        key = hashlib.sha256(apl.encode()).hexdigest()[:16]
        descriptions[key] = opts
        arms[key] = apl
    ranked = []
    for key, values in scene_scores(execute(binary, batch, arms, scenes, seeds, n, jobs)).items():
        objective, family = fitness_robust(values)
        ranked.append({"id": key, "score": objective, "families": family,
                       "scenes": values, "options": descriptions[key]})
    return sorted(ranked, key=lambda r: (-r["score"], r["id"]))


def local_options(anchor):
    for name, values in OPTIONS.items():
        for value in values:
            yield anchor | {name: value}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--simc", default=which("simc"))
    parser.add_argument("--jobs", default=8, type=int)
    args = parser.parse_args()
    binary = Path(args.simc).resolve()
    old = json.loads((OUTPUT / "continuation-priming.json").read_text())
    row = next(r for r in old["confirm"] if "single" in old["origins"].get(r["id"], {}))
    base = (OUTPUT / f"continuation-arm-{row['id']}.simc").read_text()
    scenes = ("s118", "s280", "d156", "p183", "w159", *EXTRA)
    first = round_of(binary, base, local_options(DEFAULT), scenes, (9119911,), 116,
                     args.jobs, "continuation-robust-fit")
    print("robust screening one", first[:3], flush=True)
    top = [r["options"] for r in first[:5]]
    rng = random.Random(10183)
    proposals = []
    for _ in range(44):
        child = dict(rng.choice(top))
        for group in rng.sample(list(OPTIONS), rng.randrange(1, 4)):
            child[group] = rng.choice(OPTIONS[group])
        proposals.append(child)
    further = round_of(binary, base, itertools.chain([DEFAULT], top, proposals), scenes, (9119911,),
                       116, args.jobs, "continuation-robust-fit")
    finalists = [DEFAULT, *[r["options"] for r in further[:9]], first[0]["options"]]
    replacements = round_of(binary, base, finalists, CONFIRM | EXTRA, (1123481, 1421579), 450,
                            args.jobs, "continuation-robust-confirm")
    result = {"base_id": row["id"], "one_factor": first, "interactions": further, "confirm": replacements}
    write_json(OUTPUT / "continuation-robust.json", result)
    for row in replacements:
        (OUTPUT / f"continuation-robust-{row['id']}.simc").write_text(transform(base, row["options"]))
    print("robust confirmed", replacements[:4], flush=True)


if __name__ == "__main__":
    main()
