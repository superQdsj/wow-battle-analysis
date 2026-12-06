"""Score frozen, interpretable decisions and align observed burst sequences."""
import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
import json

from analyze import DANCE, FINISHERS, SECRET
from battle_analysis import paths
from export import checked_json, resolve
from round3_states import ARTS, DESTINATION, HOLDOUT, states_file


COUP = 441776
EVIS = 196819
POWDER = 319175
STAB = 53
STRIKE = 185438
STORM = 197835
GORE = 426591
REQUIRED_TALENTS = {112642: 1, 112610: 1, 125619: 1, 137062: 1, 117712: 1}


def full(row):
    return row["cp"] is not None and row["cp"] == row["cap"]


def old_secret(row):
    return (full(row) and row["dance"] and row["dance_age"] is not None
            and row["dance_age"] <= 2700 and (row["secret_age"] or 0) >= 16000)


def before_secret(row):
    return old_secret(row) and row["art"] == 1 and row["secret_age"] >= 18000


def previously_secret(row):
    return row["prior"] == SECRET and 0 < (row["prior_gap"] or 0) <= 1600


def prep_case(row):
    return full(row) and row["dance"] and row["art"] == 0 and (row["stacks"] or 0) >= 5


def stage(row):
    if previously_secret(row):
        return "after-secret"
    age = row["dance_age"]
    return "unknown" if age is None else "early" if age < 3000 else "late" if age >= 6500 else "middle"


def previous_rule(row):
    if old_secret(row):
        return "secret", SECRET
    if full(row) and row["dance"] and row["art"] and row["edge"] == 4:
        return "coup", COUP
    return None


def wider_rule(row):
    """A small decision list; return no exact guess in unresolved contexts."""
    points = row["cp"]
    if points is None:
        return None
    boss = row["target_context"] == "boss"
    multiple = row["target_context"] == "multiple"
    dance = row["dance"]
    edge, art = row["edge"], row["art"]
    age = row["dance_age"]
    ordinary = dance == 0 and row["blades"] == 0 and not row["vanish"]

    if before_secret(row):
        return "secret", SECRET
    if full(row) and dance and art and edge == 4 and not old_secret(row):
        return "coup", COUP
    if points < row["cap"]:
        if boss and (dance or row["vanish"]):
            return "stealth-builder", STRIKE
        if dance == 0 and not row["vanish"]:
            if boss:
                return "single-builder", STAB
            if multiple:
                return "cleave-builder", STORM
    if full(row) and dance and boss and edge is not None and edge < 4 and not old_secret(row):
        if art or (art == 0 and age is not None and age >= 3000 and not previously_secret(row)):
            return "dance-evis", EVIS
    if full(row) and ordinary and boss and edge is not None:
        if art == 0 and edge == 4:
            return "ordinary-prime", STAB
        if art == 0 and edge < 4 and row["prior"] in FINISHERS and 0 < (row["prior_gap"] or 0) <= 1600:
            return "ordinary-spend", EVIS
        if art and row["secret_age"] is not None and row["secret_age"] < 12000:
            return ("ordinary-spend", COUP if edge == 4 else EVIS)
    return None


def verdict(flag):
    return "yes" if flag else "no"


def signature(actions):
    return "/".join(str(r["action"]) for r in actions)


def single_sample(pull):
    counts, examples, distributions = Counter(), {}, defaultdict(list)
    sequences = defaultdict(Counter)
    rows = [row for row in pull["rows"] if row["action"] != DANCE]
    lookup = {r["refs"]["cast"]: r for r in pull["rows"]}
    dances = {d["entry"]: d for d in pull["dances"]}
    complete_dances = sorted(d["start"] for d in dances.values())

    def mark(name, flag, refs=()):
        key = f"{name}.{verdict(flag)}"
        counts[key] += 1
        if refs:
            examples.setdefault(key, list(refs))

    for row in rows:
        a, ref = row["action"], row["refs"]["cast"]
        finisher = a in FINISHERS
        if prep_case(row):
            phase = stage(row)
            mark(f"A.{phase}.builder", not finisher, (ref,))
            mark(f"A.{phase}.edge4{row['edge'] == 4}.builder", not finisher)
            mark(f"A.{phase}.major{bool(row['blades'])}.builder", not finisher)
            mark(f"A.{phase}.target.{row['target_context']}.builder", not finisher)
            mark(f"A.{phase}.stack_ge7{(row['stacks'] or 0) >= 7}.builder", not finisher)
            at_energy_cap = (None if row["energy"] is None or row["energy_cap"] is None
                             else row["energy"] == row["energy_cap"])
            if at_energy_cap is not None:
                mark(f"A.{phase}.energy_cap{at_energy_cap}.builder", not finisher)
            if phase != "unknown":
                predict_builder = phase in ("after-secret", "early")
                mark("A.phase_rule", predict_builder == (not finisher), (ref,))
            if at_energy_cap is not None:
                mark("A.energy_rule", at_energy_cap == (not finisher))
            if not {ARTS, 196911, 441786}.intersection(row["ties"]):
                mark(f"A.sensitivity.{phase}.builder", not finisher)
            if phase == "after-secret" and not finisher:
                mark(f"A.flex.edge4{row['edge'] == 4}", a in (114014, 5938), (ref,))

        if old_secret(row):
            edge = row["edge"] == 4
            mark(f"C.secret.art{bool(row['art'])}", a == SECRET, (ref,))
            mark(f"C.secret.age18{row['secret_age'] >= 18000}.art{bool(row['art'])}", a == SECRET, (ref,))
            if edge:
                mark(f"C.secret.contest.art{bool(row['art'])}.age18{row['secret_age'] >= 18000}", a == SECRET)
        old, new = previous_rule(row), wider_rule(row)
        for name, guess in (("old", old), ("new", new)):
            if guess:
                rule, action = guess
                mark(f"C.{name}.total", a == action, (ref,))
                mark(f"C.{name}.{rule}", a == action, (ref,))
        if old and new:
            mark("C.common.old", old[1] == a)
            mark("C.common.new", new[1] == a)
        elif new:
            mark("C.coverage_added", new[1] == a, (ref,))
        if (full(row) and row["dance"] == 0 and row["blades"] == 0 and row["target_context"] == "boss"
                and row["art"] and not row["vanish"]):
            index = bisect_right(complete_dances, row["t"])
            shortly = index < len(complete_dances) and complete_dances[index] - row["t"] <= 3000
            mark(f"C.before_known_dance{shortly}.builder", not finisher, (ref,))
        if (row["dance"] and full(row) and row["art"] and (row["secret_age"] or 0) >= 25000):
            mark("C.secret.nominal_25_at_full_art", a == SECRET, (ref,))
        if a == GORE and row["gore_age"] is not None:
            distributions["C.gore_gap_ms"].append(row["gore_age"])

    for row, next_row in zip(rows, rows[1:]):
        prime = prep_case(row) and previously_secret(row) and row["action"] not in FINISHERS
        if prime and 600 <= next_row["t"] - row["t"] <= 1600:
            mark("A.after-secret.next_finisher_refills",
                 next_row["action"] in FINISHERS and next_row["refill"] > 0,
                 (row["refs"]["cast"], next_row["refs"]["cast"]))

    for d in dances.values():
        actions = [lookup[key] for key in d["core"]]
        entry = lookup[d["entry"]]
        kind = d["kind"]
        used_secret = any(row["action"] == SECRET for row in actions)
        skipped = next(((index, row) for index, row in enumerate(actions)
                        if old_secret(row) and row["action"] != SECRET), None)
        if skipped:
            index, row = skipped
            following = next((later for later in actions[index + 1:] if later["action"] == SECRET), None)
            bucket = "short_clock" if row["secret_age"] < 18000 else "long_clock"
            mark(f"C.secret.old_miss_later.{bucket}.art{bool(row['art'])}", following is not None,
                 [row["refs"]["cast"], *([following["refs"]["cast"]] if following else [])])
            if following:
                distributions["C.secret.delay_after_old_miss_ms"].append(following["t"] - row["t"])
        role = f"solo-{'secret' if used_secret else 'no-secret'}" if kind == "solo" else kind
        counts[f"B.{role}.count"] += 1
        mark(f"B.{role}.entry_cp7_art", full(entry) and entry["art"] == 1, (d["entry"],))
        mark(f"B.{role}.entry_low", entry["cp"] is not None and entry["cp"] <= 2, (d["entry"],))
        if entry["energy"] is not None:
            distributions[f"B.{role}.entry_energy"].append(entry["energy"])
        if entry["stacks"] is not None:
            distributions[f"B.{role}.entry_stacks"].append(entry["stacks"])
        distributions[f"B.{role}.duration_ms"].append(d["end"] - d["start"])
        distributions[f"B.{role}.actions"].append(len(actions))
        mark(f"B.{role}.secret", used_secret, (d["entry"],))
        mark(f"B.{role}.secret_first", bool(actions and actions[0]["action"] == SECRET), (d["entry"],))
        mark(f"B.{role}.secret_first2", any(r["action"] == SECRET for r in actions[:2]), (d["entry"],))
        if role == "solo-no-secret":
            mark("B.solo-no-secret.recent_secret", entry["secret_age"] is not None and entry["secret_age"] < 16000,
                 (d["entry"],))
        if len(actions) >= 3:
            family = tuple(row["action"] in FINISHERS for row in actions[:3])
            mark(f"B.{role}.FBF", family == (True, False, True), (d["entry"],))
            mark(f"B.{role}.BFB", family == (False, True, False), (d["entry"],))
            sequences[f"B.{role}.first3"][signature(actions[:3])] += 1
            sequences[f"B.{role}.complete"][signature(actions)] += 1
        consecutive = sum(a["action"] in FINISHERS and b["action"] in FINISHERS
                          and 0 < b["t"] - a["t"] <= 1600 for a, b in zip(actions, actions[1:]))
        mark(f"B.{role}.double_finisher", consecutive > 0, (d["entry"],))
        if d["setup"]:
            start = [lookup[key] for key in d["setup"]]
            sequences[f"B.{role}.setup"][signature(start)] += 1
            mark(f"B.{role}.last_prep_builder", start[-1]["action"] not in FINISHERS, (d["entry"],))

    for window in pull["major"]:
        involved = [dances[ref] for ref in window["dances"]]
        mark("B.major.two", len(involved) == 2, window["dances"])
        if involved:
            first = involved[0]
            launch = {r["spell"]: r["time"] for r in window["launch"]
                      if r["spell"] in (121471, 1297761) and abs(r["time"] - window["start"]) < 100}
            tied = len(launch) == 2 and all(abs(t - first["start"]) <= 120 for t in launch.values())
            mark("B.major.launch_tied", tied, [first["entry"]])
        if len(involved) == 2:
            first, second = involved
            gap = second["start"] - first["end"]
            distributions["B.bridge_ms"].append(gap)
            distributions["B.second_start_after_first_ms"].append(second["start"] - first["start"])
            mark("B.bridge.max_one_core", len(window["between"][0]) <= 1, window["dances"])
            sequences["B.bridge.sequence"][signature([lookup[ref] for ref in window["between"][0]])] += 1
            covered = sum(lookup[ref]["t"] < window["end"] for ref in second["core"])
            if second["core"]:
                mark("B.second.extends_past_blades", covered < len(second["core"]), window["dances"])
                distributions["B.second.number_inside_blades"].append(covered)
                distributions["B.second.number_after_blades"].append(len(second["core"]) - covered)
            later_secret = [lookup[ref] for ref in second["core"] if lookup[ref]["action"] == SECRET]
            if later_secret:
                mark("B.second.secret_after_blades", later_secret[0]["t"] >= window["end"], window["dances"])
    traits = dict(pull["talents"]["entries"]) if pull["talents"] else {}
    return {"code": pull["sample"]["code"], "fight": pull["sample"]["fight"], "player": pull["sample"]["player"],
            "key": pull["sample"]["key"], "cohort": pull["sample"].get("cohort"),
            "matched_build": all(traits.get(id_) == rank for id_, rank in REQUIRED_TALENTS.items()),
            "actions": len(rows), "known": sum(row["cp"] is not None for row in rows),
            "counts": counts, "audit": pull["audit"], "examples": examples, "distributions": distributions,
            "sequences": sequences}


def summarize(values):
    if not values:
        return []
    values = sorted(values)
    return [len(values), values[0], values[(len(values)-1)//4],
            (values[len(values)//2] + values[(len(values)-1)//2]) / 2,
            values[3*(len(values)-1)//4], values[-1]]


def sample_groups(report, all_groups):
    groups = {"all": report, "matched": [r for r in report if r["matched_build"]]}
    for name in all_groups:
        groups[name] = [r for r in report if r["cohort"] == name]
    final = {}
    for name, group in groups.items():
        counts, audit = Counter(), Counter()
        sequences, distributions = defaultdict(Counter), defaultdict(list)
        for item in group:
            counts.update(item["counts"])
            audit.update(item["audit"])
            for slot, values in item["sequences"].items():
                sequences[slot].update(values)
            for slot, values in item["distributions"].items():
                distributions[slot].extend(values)
        final[name] = {"players": len(group), "actions": sum(p["actions"] for p in group),
                       "known_cp": sum(p["known"] for p in group), "counts": dict(sorted(counts.items())),
                       "audit": dict(sorted(audit.items())),
                       "distributions": {k: summarize(v) for k, v in sorted(distributions.items())},
                       "sequences": {k: v.most_common(8) for k, v in sorted(sequences.items())}}
    return final


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("group", choices=("exploration", "validation"))
    args = parser.parse_args()
    inputs = json.loads(states_file(args.group).read_bytes())
    if args.group == "validation":
        manifest = json.loads(HOLDOUT.read_bytes())
        if [p["sample"] for p in inputs] != manifest:
            raise ValueError("Validation states differ from the frozen manifest")
    scored = [single_sample(p) for p in inputs]
    groups = ("discovery", "holdout", "same-era", "transfer", "priority-validation") if args.group == "exploration" else ()
    grids = sample_groups(scored, groups)
    evidence = {}
    keep = ("A.after-secret.", "A.late.", "A.middle.", "A.early.", "A.flex.", "C.new.",
            "C.secret.age18", "C.secret.old_miss", "C.secret.nominal", "C.before_known", "B.bridge.", "B.second.", "B.major.two.")
    for pull, score in zip(inputs, scored, strict=True):
        for test, refs in score.pop("examples").items():
            if test.startswith(keep) and test not in evidence:
                evidence[test] = {"code": score["code"], "refs": refs}
            for ref in refs:
                if resolve(ref, pull["sha256"])["fight"] != score["fight"]:
                    raise ValueError(f"Wrong fight for {ref}")
        checked_json.cache_clear()
        for field in ("distributions", "sequences"):
            del score[field]
    result = {"groups": grids, "players": scored, "examples": evidence}
    paths.write_json(DESTINATION / f"{args.group}-summary.json", result)
    print(args.group, "players", grids["all"]["players"], "actions", grids["all"]["actions"])


if __name__ == "__main__":
    main()
