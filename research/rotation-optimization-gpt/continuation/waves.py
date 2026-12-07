"""Try causal cooldown reactions to observed changes in target count."""
import argparse
import itertools
import json
from pathlib import Path
from shutil import which
from statistics import mean
import sys

from battle_analysis.paths import write_json

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from experiment import OUTPUT, SCENARIOS, Scenario, digest, execute
from robust import EXTRA
from protocol import CONFIRM
from study import COMMUNITY, scene_scores

WAVES = {
    "z175": Scenario(175, events=(
        "adds,count=3,first=16,duration=11,cooldown=40"
        "/adds,count=1,first=34,duration=10,cooldown=40"
        "/invulnerable,first=14,duration=2.2,cooldown=40"
    )),
    "z245": Scenario(245, profile="mastery", events=(
        "adds,count=2,first=7,duration=19,cooldown=59"
        "/adds,count=4,first=35,duration=15,cooldown=59"
        "/invulnerable,first=53,duration=3,cooldown=59"
    )),
    "z195": Scenario(195, events=(
        "adds,count=2,first=11,duration=21,cooldown=54"
        "/adds,count=1,first=23,duration=16,cooldown=54"
        "/invulnerable,first=40,duration=4,cooldown=54"
    )),
}
SCENARIOS.update(WAVES)
FIT = ("w159", "w226h", "xw189", *WAVES)


def reactive(apl, wait, spend, late):
    if (wait, spend, late) == (0, 0, 0):
        return apl
    where = "actions=auto_attack\n"
    adjust = (
        "actions+=/variable,name=fresh_pack,value=active_enemies>variable.prev_enemies&variable.prev_enemies>0\n"
        "actions+=/variable,name=pack_started,value=time,if=variable.fresh_pack\n"
        "actions+=/variable,name=seen_transition,value=1,if=active_enemies!=variable.prev_enemies&variable.prev_enemies>0\n"
        "actions+=/variable,name=blade_recharging_at,value=time,if=!cooldown.shadow_blades.ready\n"
        "actions+=/variable,name=prev_enemies,value=active_enemies\n"
    )
    out = apl.replace(where, where + adjust)
    rows = []
    for row in out.splitlines():
        if "/shadow_blades,if=" in row and wait:
            row = row.replace(",if=", ",if=(") + (
                f")&(!variable.seen_transition|active_enemies>=2|time-variable.blade_recharging_at>{wait})"
            )
        if "/shadow_dance,if=" in row and spend:
            row += ("|!variable.stealth&active_enemies>=3&variable.pack_started>0&"
                    f"time-variable.pack_started<={spend}&variable.last_point&variable.secret<2.5"
                    "&(cooldown.shadow_blades.remains>8|variable.blades)")
        if "/secret_technique,if=" in row and "variable.last_point&(variable.dance" in row and late:
            row += ("|active_enemies>=3&variable.last_point&variable.pack_started>0&"
                    f"time-variable.pack_started<={late}&cooldown.shadow_dance.charges<1")
        rows.append(row)
    return "\n".join(rows) + "\n"


def grade(rows):
    league = scene_scores(rows)
    return sorted(({"id": arm, "score": .55 * mean(value.values()) + .45 * min(value.values()),
                    "scenes": value} for arm, value in league.items()), key=lambda x: (-x["score"], x["id"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--simc", default=which("simc"))
    parser.add_argument("--jobs", default=8, type=int)
    args = parser.parse_args()
    binary = Path(args.simc).resolve()
    prior = json.loads((OUTPUT / "continuation-robust.json").read_text())
    base = (OUTPUT / f"continuation-robust-{prior['confirm'][0]['id']}.simc").read_text()
    arms = {"community": COMMUNITY}
    rules = {}
    for spec in itertools.product((0, 2, 4, 7), (0, 1.5, 3), (0, 2, 4)):
        apl = reactive(base, *spec)
        key = digest(apl.encode())[:16]
        rules[key] = spec
        arms[key] = apl
    fit = grade(execute(binary, "continuation-waves-fit", arms, FIT, (287117,), 120, args.jobs))
    base_key = digest(base.encode())[:16]
    contender_keys = list(dict.fromkeys([base_key] + [row["id"] for row in fit[:7]]))
    finalists = {"community": COMMUNITY, **{key: arms[key] for key in contender_keys}}
    confirmed = grade(execute(binary, "continuation-waves-confirm", finalists, FIT,
                              (387119, 487121), 460, args.jobs))
    leader = confirmed[0]["id"]
    # Practical threshold to avoid adding reactive state for noise-sized improvement.
    old = next(row for row in confirmed if row["id"] == base_key)
    accepted = confirmed[0]["score"] >= old["score"] + .25
    chosen = leader if accepted else base_key
    (OUTPUT / "continuation-final-choice.simc").write_text(arms[chosen])
    write_json(OUTPUT / "continuation-waves.json", {"base": base_key, "chosen": chosen,
               "reactive_accepted": accepted, "rules": rules, "fit": fit, "confirm": confirmed})
    print("reactive accepted:", accepted, "confirmed:", confirmed[:4], flush=True)


if __name__ == "__main__":
    main()
