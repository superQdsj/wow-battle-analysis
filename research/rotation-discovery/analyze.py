"""Offline, per-pull measurements for the frozen Golden Serpent hypotheses."""
import argparse
from bisect import bisect_left, bisect_right
from collections import Counter
from hashlib import sha256
from itertools import pairwise
import json

from battle_analysis import collector, paths
from collect import read_bundle
from cohort import COHORTS, MANIFEST, OUTPUT


BUILDERS = {53, 185438, 197835, 426591, 114014, 5938}
FINISHERS = {196819, 280719, 319175, 441776}
DANCE, DANCE_AURA, SECRET = 185313, 185422, 280719
BLADES, TRINKET = 121471, 1297761
SHADOW_STACK, REFILL, SILENT, ESCALATING = 196911, 426595, 385727, 441786
ADD_CALL, GUARD, GOLD = 265923, 133935, 135406


def resource(event, resource_type):
    return next((item for item in event.get("classResources", ())
                 if item["type"] == resource_type), None)


def timed(sequence):
    return [event["timestamp"] for event in sequence]


def with_ref(path, alias, event, index):
    return {**event, "ref": f"{paths.display(path)}#{collector.EVIDENCE_ROOT}/{alias}/data/{index}"}


def combatant(sample, data, revision, receipts):
    candidates = [event for event in data["combatant"] if event["sourceID"] == sample["actor"]]
    probe = OUTPUT / "probes" / f"{sample['code']}.json"
    if not candidates and probe.is_file():
        raw = collector.read_report(probe)
        if raw["revision"] != revision or raw["code"] != sample["code"]:
            raise ValueError(f"Combatant probe revision mismatch: {probe}")
        receipts[paths.display(probe)] = sha256(probe.read_bytes()).hexdigest()
        candidates = [with_ref(probe, "allSource", event, index)
                      for index, event in enumerate(raw["allSource"]["data"])
                      if event["type"] == "combatantinfo" and event["sourceID"] == sample["actor"]]
    if len(candidates) != 1:
        return None
    event, = candidates
    return {"ref": event["ref"], "spec_id": event["specID"],
            "talents": sorted([item["id"], item["rank"]] for item in event["talentTree"]),
            "trinkets": sorted(item["id"] for item in event["gear"][12:14]),
            "haste_rating": event["hasteMelee"]}


class Series:
    def __init__(self, events):
        self.events = events
        self.timestamps = timed(events)

    def between(self, start, end):
        """Half-open interval in WCL report milliseconds."""
        return self.events[bisect_left(self.timestamps, start):bisect_left(self.timestamps, end)]

    def previous(self, timestamp, *, inclusive):
        search = bisect_right if inclusive else bisect_left
        index = search(self.timestamps, timestamp) - 1
        return self.events[index] if index >= 0 else None


def observed_state(series, when, *, inclusive=False):
    event = series.previous(when, inclusive=inclusive)
    if event is None:
        return None, event
    if event["type"] == "removebuff":
        return 0, event
    return event.get("stack", 1), event


def tag(event):
    return dict(timestamp=event["timestamp"], ability=event.get("abilityGameID"), ref=event["ref"])


def measure(sample):
    data, rev, receipts = read_bundle(sample)
    start, stop, actor, boss = (sample[field] for field in ("start", "end", "actor", "boss"))
    local = paths.resolve(sample["raw"])
    if rev != sample["revision"]:
        raise ValueError(f"WCL revision {rev} vs local {sample['revision']} for {sample['code']}")
    enemy, _ = collector.read_window_pages(
        local, "casts-enemies", sample["fight"], start, stop, revision=rev)
    for file in [local / "fights.json", local / "master-data.json",
                 *sorted(local.glob("casts-enemies-*.json"))]:
        receipts[paths.display(file)] = sha256(file.read_bytes()).hexdigest()

    casts = [e for e in data["casts"] if e["type"] == "cast" and e["sourceID"] == actor and not e.get("fake")]
    boss_casts = [e for e in casts if e["timestamp"] >= start]
    actions = Series([e for e in boss_casts if e["abilityGameID"] in BUILDERS | FINISHERS])
    damage = Series([e for e in data["damage"] if e["sourceID"] == actor and e["amount"] > 0])
    cp_gains = Series([e for e in data["resources"] if e["sourceID"] == actor == e["targetID"]
                       and e["resourceChangeType"] == 4])
    auras = {spell: Series([e for e in data["buffs"]
                            if e["sourceID"] == actor == e["targetID"] and e["abilityGameID"] == spell])
             for spell in (DANCE_AURA, BLADES, SILENT, ESCALATING, SHADOW_STACK)}
    metadata = collector.read_report(local / "master-data.json")["masterData"]
    npcs = {item["id"]: item["gameID"] for item in metadata["actors"] if item["type"] == "NPC"}

    counts = Counter()
    evidence = {}

    def mark(key, *references):
        counts[key] += 1
        if key not in evidence:
            evidence[key] = [tag(event) for event in references if event]

    boss_hits = [e for e in damage.between(start, stop + 1) if e["targetID"] == boss]
    calls = [{**e, "ref": f"{sample['raw']}/{e['ref']}"} for e in enemy
             if e["sourceID"] == boss and e["abilityGameID"] == ADD_CALL and e["type"] == "cast"]
    gold_hits = [e for e in damage.between(start, stop + 1) if npcs.get(e["targetID"]) == GOLD]
    early_guards = [e for e in damage.between(start, start + 12_000) if npcs.get(e["targetID"]) == GUARD]
    if early_guards:
        mark("opening.guard", early_guards[0])
        early_instances = {(e["targetID"], e.get("targetInstance", 1)) for e in early_guards}
        before_guards = [e for e in damage.between(start - 12_000, start)
                         if (e["targetID"], e.get("targetInstance", 1)) in early_instances]
        if before_guards:
            same_guard = next(e for e in early_guards if e["targetID"] == before_guards[-1]["targetID"]
                              and e.get("targetInstance", 1) == before_guards[-1].get("targetInstance", 1))
            mark("opening.same_guard_across_start", before_guards[-1], same_guard)
    if any(e["timestamp"] <= start + 5000 for e in boss_hits):
        mark("opening.boss_first_5s", boss_hits[0])

    blades = [e for e in casts if e["abilityGameID"] == BLADES]
    trinkets = [e for e in casts if e["abilityGameID"] == TRINKET]
    for cast in blades:
        nearest = min(trinkets, key=lambda e: abs(e["timestamp"] - cast["timestamp"]), default=None)
        paired = nearest is not None and abs(nearest["timestamp"] - cast["timestamp"]) <= 100
        mark("blades.paired" if paired else "blades.unpaired", cast, nearest)
    pre_blades = [e for e in blades if e["timestamp"] < start]
    in_blades = [e for e in blades if e["timestamp"] >= start]
    if in_blades and calls:
        first, call = in_blades[0], calls[0]
        near = abs(first["timestamp"] - call["timestamp"]) <= 5000
        mark("first_blades.near_call" if near else "first_blades.far_call", first, call)
    if in_blades and gold_hits:
        first, gold = in_blades[0], gold_hits[0]
        near = abs(first["timestamp"] - gold["timestamp"]) <= 5000
        mark("first_blades.near_gold" if near else "first_blades.far_gold", first, gold)

    dances = [e for e in boss_casts if e["abilityGameID"] == DANCE]
    for dance in dances:
        at = dance["timestamp"]
        window = actions.between(at, at + 7001)
        secrets = [(i, e) for i, e in enumerate(window) if e["abilityGameID"] == SECRET
                   and observed_state(auras[DANCE_AURA], e["timestamp"], inclusive=True)[0]]
        if secrets:
            index, event = secrets[0]
            mark(f"dance.secret_{index + 1}" if index < 2 else "dance.secret_late", dance, *window[:index + 1])
        else:
            mark("dance.no_secret", dance, *window[:2])
    for cast in actions.events:
        if cast["abilityGameID"] == SECRET:
            active, aura = observed_state(auras[DANCE_AURA], cast["timestamp"], inclusive=True)
            mark(f"secret.dance_{'unknown' if active is None else bool(active)}", cast, aura)

    anchor = None
    for cast in casts:
        time, spell = cast["timestamp"], cast["abilityGameID"]
        cp = resource(cast, 4)
        spent = cp is not None and cp.get("cost", 0) > 0
        if time >= start and spell in BUILDERS | FINISHERS:
            action = "finisher" if spell in FINISHERS else "builder"
            if spent:
                mark(f"spent.{spell}.{'cap' if cp['amount'] == cp['max'] == cp['cost'] else 'other'}", cast)
            elif spell in FINISHERS:
                mark("spent.snapshot_missing", cast)
            if spell in BUILDERS and spent:
                mark("builder.unexpected_cost", cast)
            if anchor is not None:
                before, bank = anchor
                gains = cp_gains.between(before["timestamp"], time)
                if time == before["timestamp"] or (gains and gains[0]["timestamp"] == before["timestamp"]):
                    mark("cp.ambiguous_anchor_ms", before, cast, *gains[:1])
                else:
                    value = bank + sum(e["resourceChange"] - e["waste"] for e in gains)
                    valid = 0 <= value <= 7 and all(e["maxResourceAmount"] == 7 for e in gains)
                    if valid:
                        mark(f"decision.{value}.{action}", before, *gains, cast)
                        if cp is not None:
                            mark("cp.match" if value == cp["amount"] else "cp.mismatch", before, *gains, cast)
                    else:
                        mark("cp.invalid", before, *gains, cast)
            if spell in {53, 185438, 197835, 196819, 319175}:
                recent = damage.between(time - 1500, time)
                targets = {(e["targetID"], e.get("targetInstance", 1)): e for e in recent}
                mode = ("multiple" if len(targets) >= 2 else "boss" if targets and next(iter(targets))[0] == boss
                        else "unknown")
                if spell in {196819, 319175}:
                    hits = [e for e in damage.between(time, time + 181) if e["abilityGameID"] == spell]
                    own_targets = {(e["targetID"], e.get("targetInstance", 1)) for e in hits}
                    mark(f"choice.finisher.{mode}.{spell}", cast, *list(targets.values())[:2])
                    mark(f"hit.finisher.{spell}.{min(2, len(own_targets))}", cast, *hits[:3])
                elif mode == "boss":
                    dancing, aura = observed_state(auras[DANCE_AURA], time, inclusive=True)
                    silent, buff = observed_state(auras[SILENT], time)
                    if dancing and silent is not None:
                        mark(f"choice.builder.silent_{bool(silent)}.{spell}", cast, aura, buff)
            if spell == 441776:
                stack, aura = observed_state(auras[ESCALATING], time)
                mark(f"coup.stack_{stack}", cast, aura)
        if spent:
            anchor = (cast, cp["amount"] - cp["cost"])

    for before, after in pairwise(actions.events):
        start_pair, end_pair = before["timestamp"], after["timestamp"]
        if before["abilityGameID"] not in FINISHERS or not 0 < end_pair - start_pair < 1600:
            continue
        stack, aura = observed_state(auras[SHADOW_STACK], start_pair)
        cap_stack = "unknown" if stack is None else "7plus" if stack >= 7 else "under7"
        next_action = "finisher" if after["abilityGameID"] in FINISHERS else "builder"
        mark(f"chain.stack.{cap_stack}.{next_action}", before, aura, after)
        if next_action == "finisher":
            gains = cp_gains.between(start_pair + 1, end_pair)
            refill = [e for e in gains if e["abilityGameID"] == REFILL
                      and e["resourceChange"] > e["waste"]]
            mark("chain.refill" if refill else "chain.no_refill", before, *gains, after)
            if not refill:
                tied = [e for e in cp_gains.between(start_pair, start_pair + 1)
                        if e["abilityGameID"] == REFILL and e["resourceChange"] > e["waste"]]
                if tied:
                    mark("chain.refill_same_ms_as_first_cast", before, *tied, after)

    return {
        "code": sample["code"], "fight": sample["fight"], "actor": actor, "player": sample["player"],
        "revision": rev, "key": sample["key"], "start": start, "end": stop,
        "combatant": combatant(sample, data, rev, receipts),
        "stream_counts": {alias: len(series) for alias, series in data.items()},
        "source_resource_events": sum(e.get("sourceID") == actor == e.get("targetID") for e in data["resources"]),
        "time_events": {"first_boss_hit": [tag(e) for e in boss_hits[:1]],
                        "guard": [tag(e) for e in early_guards[:1]], "calls": [tag(e) for e in calls],
                        "first_gold_hit": [tag(e) for e in gold_hits[:1]],
                        "pre_blades": [tag(e) for e in pre_blades], "in_blades": [tag(e) for e in in_blades],
                        "first_dance": [tag(e) for e in dances[:1]]},
        "counts": dict(sorted(counts.items())), "evidence": evidence, "input_sha256": receipts,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cohort", choices=COHORTS)
    args = parser.parse_args()
    rows = [row for row in json.loads(MANIFEST.read_bytes()) if row.get("cohort") == args.cohort]
    detail = [measure(sample) for sample in rows]
    total = Counter()
    coverage = Counter()
    examples = {}
    for row in detail:
        total.update(row["counts"])
        coverage.update(row["counts"].keys())
        for key, value in row["evidence"].items():
            examples.setdefault(key, value)
    out = {"cohort": args.cohort, "pulls": len(rows), "totals": dict(sorted(total.items())),
           "player_coverage": dict(sorted(coverage.items())), "examples": examples}
    paths.write_json(OUTPUT / f"{args.cohort}-detail.json", detail)
    paths.write_json(OUTPUT / f"{args.cohort}-summary.json", out)
    print(json.dumps({**out, "examples": len(examples)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
