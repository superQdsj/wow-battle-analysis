"""Compile independent policies from published skill rules and a decision genome."""
from experiment import PROJECT

ARCHIVE = (PROJECT / "apls/independent.simc").read_text()
GENES = {
    "blade_start": ("archive", "prepared", "relaxed", "banked", "mid_dance", "late_dance", "charge", "no_art"),
    "dance_reserve": ("archive", "charge_budget", "tight_budget", "long", "short", "none"),
    "minor_dance": ("archive", "strict_art", "entry", "any", "timed", "instant"),
    "second_dance": ("archive", "continuous", "ready", "late", "refill", "stagger"),
    "secret": ("archive", "on_cd", "near_dance", "refill", "cap", "three_first", "charged"),
    "coup": ("archive", "earlier", "full", "burst_first", "fast_charge", "hold", "skip_pack"),
    "art": ("archive", "deeper", "cheap", "no_hold", "any_dance", "combo", "prefer_coup"),
    "bite": ("archive", "before_burst", "window", "later_in_dance", "conserve_points", "clip", "shallow"),
    "builder": ("archive", "far_pack", "one_storm", "one_shadowstrike", "set_backstab", "filling", "priority"),
    "spenders": ("archive", "late_two", "charged", "aoe_fast", "tight", "varied_pack", "two_no_evis"),
    "stealth": ("archive", "art", "weakness", "hold_cd", "focus", "quick"),
    "items": ("archive", "first_dance", "any_burst", "blade_begin", "separate"),
}
DEFAULT = dict.fromkeys(GENES, "archive")


def replace_line(apl, prefix, value):
    lines = apl.splitlines(keepends=True)
    matches = [i for i, row in enumerate(lines) if row.startswith(prefix)]
    if len(matches) != 1:
        raise ValueError(f"Expected one APL line starting {prefix!r}, got {len(matches)}")
    lines[matches[0]] = value + "\n" if value else ""
    return "".join(lines)


def condition(apl, spell, expr):
    return replace_line(apl, f"actions+=/{spell},if=", f"actions+=/{spell},if={expr}")


def before(apl, spell, action, expr):
    prefix = f"actions+=/{spell},if="
    old = next(row for row in apl.splitlines() if row.startswith(prefix))
    return replace_line(apl, prefix, f"actions+=/{action},if={expr}\n{old}")


def make(genes):
    policy = ARCHIVE
    major = "variable.major&!variable.dance&!variable.stealth&variable.last_point"
    arts_or_prep = "(variable.art|buff.shadow_techniques.stack<5)"
    launch = {
        "prepared": f"{major}&variable.spend&variable.art&variable.secret<3",
        "relaxed": f"{major}&{arts_or_prep}",
        "banked": f"{major}&{arts_or_prep}&variable.secret<2&cooldown.shadow_dance.charges_fractional>=1.55",
        "charge": f"{major}&cooldown.shadow_dance.charges_fractional>=1.75&variable.secret<4",
        "no_art": f"{major}&variable.secret<3",
    }
    style = genes["blade_start"]
    if style in launch:
        policy = condition(policy, "shadow_blades", launch[style])
    if style in ("mid_dance", "late_dance"):
        delay = 1 if style == "mid_dance" else 2
        policy = condition(policy, "shadow_blades",
                           f"variable.dance&buff.shadow_dance.elapsed>={delay}&(variable.last_point|buff.shadow_dance.elapsed>={delay+2})")

    reserve = {
        "charge_budget": "cooldown.shadow_blades.remains>7&cooldown.shadow_blades.remains>20*(2-cooldown.shadow_dance.charges_fractional)",
        "tight_budget": "cooldown.shadow_blades.remains>5&cooldown.shadow_blades.remains>18*(2-cooldown.shadow_dance.charges_fractional)",
        "long": "cooldown.shadow_blades.remains>19",
        "short": "cooldown.shadow_blades.remains>7",
        "none": "1",
    }.get(genes["dance_reserve"], "cooldown.shadow_blades.remains>13")
    secret_limit = {"timed": 4, "instant": 0.3}.get(genes["minor_dance"], 2)
    policy = replace_line(policy, "actions+=/variable,name=solo,",
                          f"actions+=/variable,name=solo,value=variable.secret<={secret_limit}&({reserve})")
    entry = {
        "strict_art": "(variable.spend&variable.art|combo_points<=2)",
        "entry": "(variable.last_point|combo_points<=1|variable.blades)",
        "any": "1",
        "timed": "(variable.spend|combo_points<=2)&energy>=55",
        "instant": "(variable.spend|combo_points<=3)",
    }.get(genes["minor_dance"], "(variable.last_point|combo_points<=3)")
    secondary = {
        "continuous": "variable.blades",
        "ready": "variable.blades&(variable.secret<1.3|buff.shadow_blades.elapsed<2|buff.shadow_blades.remains<=5.5)",
        "late": "variable.blades&(variable.secret<2|buff.shadow_blades.elapsed<2|buff.shadow_blades.remains<=2.6)",
        "refill": "variable.blades&(variable.last_point|combo_points<=2|buff.shadow_blades.remains<5)",
        "stagger": "variable.blades&(buff.shadow_blades.elapsed<2|variable.secret<3&variable.last_point)",
    }.get(genes["second_dance"], "variable.blades&(variable.secret<3|buff.shadow_blades.elapsed<2|buff.shadow_blades.remains<5)")
    stagger = "|cooldown.shadow_blades.ready&variable.last_point" if style in ("mid_dance", "late_dance") else ""
    policy = condition(policy, "shadow_dance",
                       f"!variable.stealth&({secondary}|(variable.solo|cooldown.shadow_dance.charges_fractional>=1.85)&({entry}){stagger})")

    secret = {
        "on_cd": "variable.last_point",
        "near_dance": "variable.last_point&(variable.dance|variable.blades|cooldown.shadow_dance.remains>5)",
        "refill": "variable.last_point&(variable.art|!variable.dance&cooldown.shadow_dance.remains>5|variable.dance&buff.shadow_dance.remains<2)",
        "cap": "variable.spend&(variable.dance|cooldown.shadow_dance.remains>3)",
        "three_first": "variable.last_point&(active_enemies>=3|variable.dance|cooldown.shadow_dance.remains>6)",
        "charged": "(variable.spend|variable.last_point&buff.supercharge_1.up)&(variable.dance|cooldown.shadow_dance.remains>4)",
    }
    if genes["secret"] in secret:
        policy = condition(policy, "secret_technique", secret[genes["secret"]])
    coup = {
        "earlier": "variable.last_point",
        "full": "variable.spend",
        "fast_charge": "variable.last_point|variable.dance&combo_points>=cp_max_spend-2&buff.supercharge_1.up",
        "hold": "variable.spend&(variable.dance|!variable.solo&!variable.major|cooldown.shadow_dance.remains>5)",
        "skip_pack": "variable.spend&(active_enemies<=4|variable.art&variable.dance)",
    }
    if genes["coup"] in coup:
        policy = condition(policy, "coup_de_grace", coup[genes["coup"]])
    if genes["coup"] == "burst_first":
        policy = before(policy, "secret_technique", "coup_de_grace",
                        "variable.spend&variable.dance&variable.blades&buff.ancient_arts.up")

    art = genes["art"]
    if art in ("deeper", "any_dance", "combo", "prefer_coup"):
        old = "variable.dance&buff.shadow_dance.remains>2&(prev_gcd.1.secret_technique|buff.shadow_dance.elapsed<3)"
        new = {
            "deeper": old + "&buff.shadow_techniques.stack>=cp_max_spend",
            "any_dance": "variable.dance&buff.shadow_dance.remains>1.7",
            "combo": "variable.dance&buff.shadow_dance.remains>1.5&(variable.blades|buff.shadow_techniques.stack>=cp_max_spend)",
            "prefer_coup": old + "&buff.escalating_blade.stack<4",
        }[art]
        policy = policy.replace(old, new)
    if art == "no_hold":
        policy = replace_line(policy, "actions+=/call_action_list,name=prime,if=variable.spend&variable.art", "")
    if art == "cheap":
        policy = replace_line(policy, "actions.prime=shuriken_storm,if=",
                              "actions.prime=shuriken_storm,if=active_enemies>=2&(variable.multi|!variable.dance|buff.silent_storm.up)")
        policy = policy.replace("actions.prime+=/shadowstrike\n", "actions.prime+=/backstab,if=!variable.blades&active_enemies=1\nactions.prime+=/shadowstrike\n")

    bite = {
        "window": "!variable.stealth&(variable.dance|cooldown.shadow_dance.remains>5|variable.room>=3)",
        "later_in_dance": "!variable.stealth&(!variable.dance|buff.shadow_dance.elapsed>=2)",
        "conserve_points": "!variable.stealth&(variable.room>=2|variable.art&variable.dance)",
        "shallow": "variable.dance|variable.room>=4",
    }
    if genes["bite"] in bite:
        policy = condition(policy, "goremaws_bite", bite[genes["bite"]])
    if genes["bite"] == "before_burst":
        policy = before(policy, "secret_technique", "goremaws_bite",
                        "variable.last_point&variable.dance&variable.blades&buff.shadow_dance.elapsed<2")
    if genes["bite"] == "clip":
        policy = before(policy, "secret_technique", "goremaws_bite",
                        "variable.dance&!variable.art&variable.room>=3&buff.shadow_dance.remains>=4")

    builder = genes["builder"]
    gen = {
        "far_pack": "active_enemies>=4|active_enemies=3&!variable.dance|active_enemies=2&!variable.dance|buff.silent_storm.up&variable.dance",
        "one_storm": "active_enemies>=3|active_enemies=2&!variable.dance|buff.silent_storm.up&variable.dance&!used_for_danse",
        "filling": "active_enemies>=3&(variable.room>=2|buff.silent_storm.up)|active_enemies=2&!variable.dance|buff.silent_storm.up&variable.dance",
        "priority": "active_enemies>=5|active_enemies>=3&!variable.dance|buff.silent_storm.up&variable.dance",
    }
    if builder in gen:
        policy = condition(policy, "shuriken_storm", gen[builder])
    if builder == "one_shadowstrike":
        policy = before(policy, "shuriken_storm", "shadowstrike",
                        "variable.dance&active_enemies>=3&!used_for_danse&!buff.silent_storm.up")
    if builder == "set_backstab":
        policy = before(policy, "shuriken_storm", "backstab",
                        "variable.dance&active_enemies<=2&set_bonus.midnight_season_2_2pc&!used_for_danse&variable.room>=2")

    spend = genes["spenders"]
    triggers = {
        "late_two": "variable.spend|variable.last_point&variable.dance&buff.shadow_dance.remains<=2",
        "charged": "variable.spend|variable.last_point&buff.supercharge_1.up",
        "aoe_fast": "variable.spend|active_enemies>=3&variable.last_point&variable.dance",
        "tight": "variable.spend",
    }
    if spend in triggers:
        old = "(variable.spend|variable.last_point&variable.dance&buff.shadow_dance.remains<=1.3)"
        policy = policy.replace(old, f"({triggers[spend]})")
    if spend == "varied_pack":
        policy = policy.replace("variable.spend&variable.dance&active_enemies=2&!used_for_danse",
                                "variable.spend&variable.dance&active_enemies>=2&active_enemies<=4&!used_for_danse")
    if spend == "two_no_evis":
        policy = replace_line(policy, "actions+=/eviscerate,if=variable.spend&variable.dance&active_enemies=2", "")

    stealth = {
        "art": "variable.room>=3|variable.spend&!variable.art&buff.shadow_techniques.stack>=5",
        "weakness": "variable.room>=3&buff.find_weakness.remains<5",
        "hold_cd": "variable.room>=3&!variable.major&!variable.solo",
        "focus": "variable.room>=2&active_enemies<=3",
        "quick": "variable.room>=2",
    }
    if genes["stealth"] in stealth:
        for spell in ("vanish", "shadowmeld"):
            policy = condition(policy, spell, f"!variable.dance&!variable.stealth&!variable.blades&({stealth[genes['stealth']]})")
    items = {
        "first_dance": "variable.blades&variable.dance",
        "any_burst": "variable.blades|variable.dance&cooldown.shadow_blades.remains>17",
        "blade_begin": "variable.blades&buff.shadow_blades.elapsed<3",
        "separate": "variable.blades&variable.dance|cooldown.shadow_blades.remains>17",
    }
    if genes["items"] in items:
        item = items[genes["items"]]
        policy = policy.replace("slot=trinket1,if=variable.blades", f"slot=trinket1,if={item}")
        policy = policy.replace("slot=trinket2,if=variable.blades", f"slot=trinket2,if={item}")
        if genes["items"] != "separate":
            policy = condition(policy, "potion", item)
    return policy
