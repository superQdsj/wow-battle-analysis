"""Measure the state-dependent rotation and test fixed rules on other rogues."""
import argparse
from collections import Counter, defaultdict
from itertools import pairwise
import json

from analyze import DANCE, DANCE_AURA, ESCALATING, SECRET, SHADOW_STACK
from battle_analysis import paths
from cohort import COHORTS, MANIFEST, OUTPUT, PRIORITY_MANIFEST
from priority_states import ARTS, CORE, pull_state


EARLY_DANCE_MS = 2700
SECRET_ELAPSED_MS = 16_000
COUP = 441776
EVISCERATE = 196819
MIN_TRAINING_NODES = 20


def full(row):
    return row["cp"] is not None and row["cp"] == row["cap"]


def early_secret(row):
    dance = row["age"][DANCE]
    secret = row["age"][SECRET]
    return (bool(row["auras"][DANCE_AURA]) and dance is not None and dance <= EARLY_DANCE_MS
            and secret is not None and secret >= SECRET_ELAPSED_MS)


def exact_rule(row):
    if not full(row):
        return None
    if early_secret(row):
        return SECRET
    if row["auras"][DANCE_AURA] and row["auras"][ARTS] and row["auras"][ESCALATING] == 4:
        return COUP
    return None


def cases_for(sample, rows, blades):
    results, examples = Counter(), {}
    actions = [r for r in rows if r["action"] in CORE]
    dances = [r for r in rows if r["action"] == DANCE]

    def record(test, condition, *observations):
        key = f"{test}.{'yes' if condition else 'no'}"
        results[key] += 1
        examples.setdefault(key, list(observations))

    for row in actions:
        aura = row["auras"]
        if row["actual_cp"] is not None and row["cp"] is not None:
            record("cp_snapshot_matches", row["actual_cp"] == row["cp"], row)
        if row["supercharged_indicators"] is not None:
            record("supercharged_observed", bool(row["supercharged_indicators"]), row)
        if row["finisher"] and aura[ARTS] is not None:
            record("refill.art_present" if aura[ARTS] else "refill.art_removed", row["refill"] > 0, row)
            if aura[ARTS] and aura[SHADOW_STACK] is not None:
                group = "at_least_cap" if aura[SHADOW_STACK] >= (row["cap"] or 7) else "below_cap"
                record(f"full_refill.{group}", row["refill"] == (row["cap"] or 7), row)
        if not full(row):
            continue
        if aura[ARTS] is not None and aura[DANCE_AURA] is not None:
            location = "dance" if aura[DANCE_AURA] else "outside"
            status = "present" if aura[ARTS] else "removed"
            record(f"finisher.{location}.{status}", row["finisher"], row)
        prediction = exact_rule(row)
        if prediction:
            record(f"exact.{prediction}", row["action"] == prediction, row)
            record("exact.eviscerate_baseline", row["action"] == EVISCERATE, row)
        if early_secret(row) and aura[ESCALATING] == 4:
            record("secret.with_escalating_4", row["action"] == SECRET, row)
        if aura[DANCE_AURA] and aura[ARTS] == 0 and (aura[SHADOW_STACK] or 0) >= 5:
            record("prep.builder_selected", not row["finisher"], row)

    for before, after in pairwise(actions):
        aura = before["auras"]
        if (full(before) and aura[DANCE_AURA] and aura[ARTS] == 0
                and (aura[SHADOW_STACK] or 0) >= 5 and not before["finisher"]
                and 600 <= after["timestamp"] - before["timestamp"] <= 1600):
            record("prep.art_by_next_action", bool(after["auras"][ARTS]), before, after)
            record("prep.next_finisher_refills", after["finisher"] and after["refill"] > 0, before, after)

    for interval in blades:
        inside = [dance for dance in dances if interval["start"] <= dance["timestamp"] < interval["end"]]
        if interval["end"] - interval["start"] < 10_000:
            continue
        record("blades.two_dances", len(inside) == 2, *inside)
        for index, dance in enumerate(inside[:2], 1):
            at = dance["timestamp"]
            secret = next((row for row in actions if at <= row["timestamp"] <= at + EARLY_DANCE_MS
                           and row["action"] == SECRET and row["auras"][DANCE_AURA]), None)
            record(f"blades.dance_{index}.secret_early", secret is not None, dance,
                   *([secret] if secret else []))
    for dance in dances:
        age = dance["age"][SECRET]
        if age is None or age < SECRET_ELAPSED_MS or dance["cp"] is None or dance["auras"][ARTS] is None:
            continue
        at = dance["timestamp"]
        secret = next((row for row in actions if at <= row["timestamp"] <= at + EARLY_DANCE_MS
                       and row["action"] == SECRET and row["auras"][DANCE_AURA]), None)
        prepared = full(dance) and dance["auras"][ARTS]
        record("entry.full_and_art" if prepared else "entry.other", secret is not None, dance,
               *([secret] if secret else []))

    return {"code": sample["code"], "fight": sample["fight"], "player": sample["player"],
            "actions": len(actions), "known": sum(row["cp"] is not None for row in actions),
            "observed_secret_gaps_ms": [r["age"][SECRET] for r in actions
                                       if r["action"] == SECRET and r["age"][SECRET] is not None],
            "counts": results, "examples": examples}


def point_key(row):
    return row["cp"], row["cap"]


def rotation_key(row):
    aura = row["auras"]
    return point_key(row), aura[ARTS], aura[DANCE_AURA], early_secret(row)


def train(rows, key):
    frequency = defaultdict(Counter)
    for row in rows:
        frequency[key(row)][row["finisher"]] += 1
    return frequency


def assess(rows, points, contextual):
    stats = Counter()
    for row in rows:
        base = points[point_key(row)]
        group = contextual.get(rotation_key(row))
        if not group or sum(group.values()) < MIN_TRAINING_NODES:
            group = base
        for name, frequency in (("points", base), ("context", group)):
            probability = ((frequency[True] + 1) / (sum(frequency.values()) + 2))
            stats[f"{name}.correct"] += int((probability >= 0.5) == row["finisher"])
            stats[f"{name}.squared_error"] += (probability - row["finisher"]) ** 2
        stats["evaluated"] += 1
    for key in tuple(stats):
        if key.endswith("squared_error"):
            stats[key] = round(stats[key], 8)
    return dict(stats)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cohorts", nargs="+", choices=(*COHORTS, "priority-validation"))
    parser.add_argument("--output", default="results/rotation-discovery/priority-results.json")
    args = parser.parse_args()
    manifests = json.loads(MANIFEST.read_bytes())
    if "priority-validation" in args.cohorts:
        manifests.extend(json.loads(PRIORITY_MANIFEST.read_bytes()))
    groups = {}
    training = []
    for group in dict.fromkeys(["discovery", *args.cohorts]):
        samples = []
        for sample in (r for r in manifests if r.get("cohort") == group):
            rows, blades, talent_trace, receipts = pull_state(sample)
            known = [row for row in rows if row["action"] in CORE and row["cp"] is not None]
            if group == "discovery":
                training.extend(known)
            result = cases_for(sample, rows, blades)
            result["talents"] = talent_trace
            samples.append((result, known, receipts))
        groups[group] = samples
    points, contextual = train(training, point_key), train(training, rotation_key)

    export = {}
    for group, samples in groups.items():
        totals = Counter()
        predictions = Counter()
        examples = {}
        players = []
        for result, known, receipts in samples:
            totals.update(result["counts"])
            measured = assess(known, points, contextual)
            predictions.update(measured)
            for key, observed in result.pop("examples").items():
                examples.setdefault(key, {"code": result["code"], "rows": observed})
            result["classifier"] = measured
            result["input_sha256"] = receipts
            players.append(result)
        print(group, len(players), dict(sorted(totals.items())), dict(predictions), flush=True)
        export[group] = {"totals": dict(sorted(totals.items())), "classifier": dict(predictions),
                         "examples": examples, "players": players}
    paths.write_json(paths.resolve(args.output), export)


if __name__ == "__main__":
    main()
