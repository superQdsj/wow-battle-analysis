"""Enrich the existing rogue state reconstruction and segment complete aura windows."""
from collections import Counter, defaultdict
from itertools import pairwise
import json

from analyze import BLADES, DANCE, DANCE_AURA, ESCALATING, SECRET, SHADOW_STACK, SILENT, TRINKET, Series, resource
from battle_analysis import paths
from battle_analysis.buffs import buff_intervals
from collect import read_bundle
from cohort import MANIFEST, OUTPUT, PRIORITY_MANIFEST, PROJECT
from priority_states import ARTS, CORE, pull_state


HOLDOUT = PROJECT / "round3-validation.json"
DESTINATION = OUTPUT / "round3"
VANISH = 1856
VANISH_AURA = 11327
STACK_AURAS = {ESCALATING, SHADOW_STACK}
WINDOWS = {DANCE_AURA, BLADES}
WATCH = {DANCE, BLADES, TRINKET, VANISH}


def samples():
    prior = json.loads(MANIFEST.read_bytes()) + json.loads(PRIORITY_MANIFEST.read_bytes())
    return [sample for sample in prior if "cohort" in sample]


def ref(event):
    return event["ref"] if event else None


def tag(raw, origin):
    return {"spell": raw["abilityGameID"], "time": raw["timestamp"] - origin, "ref": raw["ref"]}


def energy_values(event):
    power = resource(event, 3) if event.get("resourceActor") == 1 else None
    return [power.get(field) for field in ("amount", "max", "cost")] if power else [None] * 3


def state_for(sample):
    bundle = read_bundle(sample)
    streams = bundle[0]
    historical, _, talents, receipts = pull_state(sample, bundle=bundle)
    actor, origin, end = (sample[name] for name in ("actor", "start", "end"))
    casts = [event for event in streams["casts"] if event["sourceID"] == actor
             and event["type"] == "cast" and not event.get("fake")]
    cp_gains = Series([event for event in streams["resources"] if event["resourceChangeType"] == 4
                       and event["targetID"] == actor == event["sourceID"]])
    buffs = defaultdict(list)
    for event in streams["buffs"]:
        if event["targetID"] == event["sourceID"] == actor:
            buffs[event["abilityGameID"]].append(event)
    aura_streams = {ability: Series(events) for ability, events in buffs.items()}
    empty = Series([])
    intervals = {ability: buff_intervals(buffs[ability]) for ability in WINDOWS}
    clock = Series([e for e in casts if e["abilityGameID"] in WATCH])
    damage = Series([e for e in streams["damage"] if e["sourceID"] == actor and e["amount"] > 0])
    old_states = {row["refs"]["cast"]: row for row in historical}
    audit = Counter()
    uncommon = Counter()
    rows = []
    previous = previous_raw = last_secret = last_dance = last_vanish = None
    for order, raw in enumerate(casts):
        spell, time = raw["abilityGameID"], raw["timestamp"]
        row = old_states.get(raw["ref"])
        energy, max_energy, cost = energy_values(raw)
        if time >= origin and spell not in CORE and cost:
            uncommon[spell] += 1
        if row:
            aura = row["auras"]
            # A refresh without a stack count preserves the previous observed count.
            # Use the original branch when the last record already contains a count.
            for ability in STACK_AURAS:
                series = aura_streams.get(ability, empty)
                latest = series.previous(time, inclusive=False)
                if latest and latest["type"] == "refreshbuff" and "stack" not in latest:
                    for prior in reversed(series.between(0, time)):
                        if prior["type"] != "refreshbuff" or "stack" in prior:
                            aura[ability] = 0 if prior["type"] == "removebuff" else prior.get("stack", 1)
                            row["refs"]["auras"][ability] = ref(prior)
                            audit[f"refresh_stack_{ability}"] += 1
                            break
            ties = sorted(ability for ability in (*STACK_AURAS, ARTS, SILENT, *WINDOWS)
                          if aura_streams.get(ability, empty).between(time, time + 1))
            cp_now = cp_gains.between(time, time + 1)
            # The strictly pre-action ledger stays the primary value. Count a
            # successful spender's own timestamp separately from prior anchors.
            if row["actual_cp"] is not None and row["cp"] is not None:
                audit["cp_verified"] += 1
                audit["cp_mismatch"] += row["actual_cp"] != row["cp"]
            if row["cp"] is None:
                audit["cp_unknown"] += 1
            if cp_now:
                audit["cp_current_ms"] += 1
            if cost is not None and energy is not None and energy < cost:
                audit["energy_below_listed_cost"] += 1
            if previous_raw and previous_raw["timestamp"] == time and spell in CORE:
                audit["same_ms_core"] += 1
            changes = [e for e in damage.between(time - 1500, time) if e["abilityGameID"] == 1]
            vanished = aura_streams.get(VANISH_AURA, empty).previous(time, inclusive=False)
            fresh_vanish = (last_vanish is not None and time - last_vanish["timestamp"] <= 1300
                            and (previous_raw is None or previous_raw["timestamp"] < last_vanish["timestamp"]))
            detail = {
                "action": spell, "t": time - origin, "order": order, "cp": row["cp"], "cap": row["cap"],
                "actual_cp": row["actual_cp"], "energy": energy, "energy_cap": max_energy, "cost": cost,
                "art": aura[ARTS], "dance": aura[DANCE_AURA], "blades": aura[BLADES], "stacks": aura[SHADOW_STACK],
                "edge": aura[ESCALATING], "silent": aura[SILENT], "pre": aura[343173],
                "dance_age": row["age"][DANCE], "secret_age": time - last_secret["timestamp"] if last_secret else None,
                "gore_age": row["age"][426591], "target_context": row["target_context"],
                "target": raw["targetID"], "target_instance": raw.get("targetInstance"),
                "last_auto_target": changes[-1]["targetID"] if changes else None,
                "vanish": bool(vanished and vanished["type"] != "removebuff") or fresh_vanish,
                "prior": previous["action"] if previous else None,
                "prior_refill": previous.get("refill") if previous else None,
                "prior_gap": time - previous_raw["timestamp"] if previous_raw else None,
                "refill": row["refill"], "ties": ties, "cp_current_ms": len(cp_now),
                "refs": {"cast": raw["ref"], "cp": row["refs"]["cp"],
                         "auras": row["refs"]["auras"], "targets": row["refs"]["targets"],
                         "secret": ref(last_secret), "dance": ref(last_dance),
                         "prior": previous["refs"]["cast"] if previous else None,
                         "refill": row["refs"]["refill"]},
            }
            rows.append(detail)
            if spell in CORE:
                previous, previous_raw = detail, raw
        elif spell in CORE:
            previous, previous_raw = {"action": spell, "refs": {"cast": raw["ref"]}}, raw
        if spell == SECRET:
            last_secret = raw
        elif spell == DANCE:
            last_dance = raw
        elif spell == VANISH:
            last_vanish = raw

    def complete(ability):
        return [span for span in intervals[ability] if span["start"] is not None and span["end"] is not None
                and origin <= span["start"] < span["end"] <= end]

    def edges(span):
        return {"start": span["start"] - origin, "end": span["end"] - origin,
                "refs": [ref(span["events"][0]), ref(span["events"][-1])]}

    actions = [r for r in rows if r["action"] in CORE]
    dances = [r for r in rows if r["action"] == DANCE]
    dance_windows = []
    for span in complete(DANCE_AURA):
        activation = []
        for event in span["events"]:
            if event["type"] not in {"applybuff", "refreshbuff"}:
                continue
            matching = [r for r in dances if abs(origin + r["t"] - event["timestamp"]) <= 120]
            if len(matching) == 1 and all(r != matching[0] for _, r in activation):
                activation.append((event, matching[0]))
            elif event["type"] == "refreshbuff":
                audit["dance_refresh_without_unique_cast"] += 1
        if not activation or activation[0][0]["timestamp"] != span["start"]:
            audit["dance_without_unique_cast"] += 1
            continue
        audit["dance_refresh_split"] += len(activation) - 1
        for index, (begin, dance) in enumerate(activation):
            reactivated = index + 1 < len(activation)
            stop_event, next_dance = activation[index + 1] if reactivated else (span["events"][-1], None)
            start, stop = begin["timestamp"], stop_event["timestamp"]
            within = []
            for row in actions:
                time = origin + row["t"]
                begins_in_dance = time > start or time == start and row["order"] > dance["order"]
                ends_in_dance = time < stop or (time == stop and next_dance is not None
                                               and row["order"] < next_dance["order"])
                if begins_in_dance and ends_in_dance:
                    within.append(row)
            before = [r for r in actions if r["order"] < dance["order"] and dance["t"] - r["t"] <= 5000][-3:]
            prepull = [tag(e, origin) for e in casts if e["abilityGameID"] in CORE
                       and max(origin - 5000, start - 5000) <= e["timestamp"] < origin]
            utility = [tag(e, origin) for e in casts if start < e["timestamp"] < stop
                       and e["abilityGameID"] not in CORE | WATCH]
            dance_windows.append({"start": start - origin, "end": stop - origin,
                                  "refs": [ref(begin), ref(stop_event)], "refreshed": reactivated,
                                  "entry": dance["refs"]["cast"], "setup": [r["refs"]["cast"] for r in before],
                                  "prepull": prepull[-3:] if not before else [], "utility": utility,
                                  "core": [r["refs"]["cast"] for r in within], "kind": "solo"})
    major_windows = []
    for span in complete(BLADES):
        start, stop = span["start"], span["end"]
        # The first Dance may precede the Blades aura by a few ms. A Dance
        # already in progress by more than 500 ms is recorded as partial.
        overlap = [d for d in dance_windows if d["start"] < stop - origin and d["end"] > start - origin]
        aligned = [d for d in overlap if d["start"] >= start - origin - 500]
        for index, dance in enumerate(aligned, 1):
            dance["kind"] = f"major-{index}"
        for dance in overlap:
            if dance not in aligned:
                dance["kind"] = "major-partial"
        transitions = []
        for first, second in pairwise(aligned):
            transitions.append([r["refs"]["cast"] for r in actions if first["end"] <= r["t"] < second["start"]])
        launch = [tag(e, origin) for e in clock.between(start - 3000, start + 3001)]
        major_windows.append({**edges(span), "dances": [d["entry"] for d in aligned],
                              "partial": [d["entry"] for d in overlap if d not in aligned],
                              "between": transitions, "launch": launch})

    return {"sample": sample, "talents": talents, "rows": rows, "major": major_windows,
            "dances": dance_windows, "audit": audit, "other_costed_casts": uncommon, "sha256": receipts}


def states_file(group):
    return DESTINATION / f"{group}-states.json"


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("group", choices=("exploration", "validation"))
    args = parser.parse_args()
    rows = samples() if args.group == "exploration" else json.loads(HOLDOUT.read_bytes())
    output = []
    for sample in rows:
        state = state_for(sample)
        output.append(state)
        print(sample["code"], sample["player"], len(state["rows"]), len(state["dances"]), flush=True)
    DESTINATION.mkdir(parents=True, exist_ok=True)
    states_file(args.group).write_text(json.dumps(output, ensure_ascii=False, separators=(",", ":")) + "\n")
