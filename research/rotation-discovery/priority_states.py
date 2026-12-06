"""Construct pre-cast states and independently observed outcomes for one rogue."""
from collections import defaultdict

from analyze import (BLADES, BUILDERS, DANCE, DANCE_AURA, ESCALATING, FINISHERS,
                     SECRET, SHADOW_STACK, SILENT, Series, combatant, observed_state, resource)
from battle_analysis.buffs import buff_intervals
from collect import read_bundle
from mechanic_tables import ENTRIES
from priority_metadata import read_checked_metadata


ARTS = 1269163
SUPERCHARGED = {470398, 470406, 470409, 470412, 470414, 470415, 470416}
GLOOMBLADE = 200758
CORE = BUILDERS | FINISHERS | {GLOOMBLADE}
CLOCKS = {DANCE, SECRET, BLADES, 426591}
AURAS = {DANCE_AURA, BLADES, SILENT, ESCALATING, SHADOW_STACK,
         ARTS, 343173, 393969, 385960} | SUPERCHARGED


def aura_detail(series, time, *, inclusive=False):
    value, event = observed_state(series, time, inclusive=inclusive)
    return value, event["ref"] if event else None


def pull_state(sample, *, bundle=None):
    data, revision, receipts = bundle if bundle is not None else read_bundle(sample)
    if revision != sample["revision"]:
        read_checked_metadata(sample, revision, receipts)
    actor, start, boss = (sample[key] for key in ("actor", "start", "boss"))
    auras = defaultdict(list)
    for event in data["buffs"]:
        if event["sourceID"] == actor == event["targetID"] and event["abilityGameID"] in AURAS:
            auras[event["abilityGameID"]].append(event)
    indexed = {spell: Series(auras[spell]) for spell in AURAS}
    cp_gains = Series([e for e in data["resources"]
                       if e["sourceID"] == actor == e["targetID"] and e["resourceChangeType"] == 4])
    hostile_hits = Series([e for e in data["damage"] if e["sourceID"] == actor and e["amount"] > 0])
    casts = [e for e in data["casts"] if e["type"] == "cast" and e["sourceID"] == actor and not e.get("fake")]
    rows = []
    anchor = None
    last = {}
    for cast in casts:
        time, spell = cast["timestamp"], cast["abilityGameID"]
        cp, energy = resource(cast, 4), resource(cast, 3)
        spent = cp is not None and cp.get("cost", 0) > 0
        if time >= start and spell in CORE | {DANCE}:
            value, cap, cp_refs = None, None, []
            if anchor:
                prior, bank, max_cp = anchor
                previous_time = prior["timestamp"]
                gains = cp_gains.between(previous_time, time)
                estimated = bank + sum(e["resourceChange"] - e["waste"] for e in gains)
                if (time > previous_time and all(e["timestamp"] > previous_time for e in gains)
                        and 0 <= estimated <= max_cp and all(e["maxResourceAmount"] == max_cp for e in gains)):
                    value, cap = estimated, max_cp
                    cp_refs = [prior["ref"], *(e["ref"] for e in gains)]
            statuses = {ability: aura_detail(indexed[ability], time)
                        for ability in AURAS if ability not in SUPERCHARGED}
            # When Dance was logged before this action in the same cast stream, allow an
            # observed simultaneous aura start. Other auras only use strictly earlier events.
            if last.get(DANCE, {}).get("timestamp") == time:
                statuses[DANCE_AURA] = aura_detail(indexed[DANCE_AURA], time, inclusive=True)
            charges = [aura_detail(indexed[ability], time) for ability in sorted(SUPERCHARGED)]
            seen_supercharged = any(detail[1] for detail in charges)
            supercharged = sum(bool(detail[0]) for detail in charges) if seen_supercharged else None
            hits = hostile_hits.between(time - 1500, time)
            targets = {(e["targetID"], e.get("targetInstance", 1)): e for e in hits}
            target_context = ("multiple" if len(targets) >= 2 else
                              "boss" if targets and next(iter(targets))[0] == boss else "unknown")
            refills = []
            if spell in FINISHERS:
                refills = [e for e in cp_gains.between(time, time + 250)
                           if e["abilityGameID"] == 426595 and e["resourceChange"] > e["waste"]]
            rows.append({
                "timestamp": time, "offset": time - start, "action": spell,
                "finisher": spell in FINISHERS, "cp": value, "cap": cap,
                "actual_cp": cp["amount"] if cp else None,
                "energy": energy["amount"] if energy and cast.get("resourceActor") == 1 else None,
                "energy_cap": energy["max"] if energy and cast.get("resourceActor") == 1 else None,
                "auras": {ability: detail[0] for ability, detail in statuses.items()},
                "supercharged_indicators": supercharged,
                "age": {ability: time - last[ability]["timestamp"] if ability in last else None
                        for ability in sorted(CLOCKS)},
                "target_context": target_context,
                "refill": sum(e["resourceChange"] - e["waste"] for e in refills),
                "refs": {"cast": cast["ref"], "cp": cp_refs,
                         "auras": {ability: detail[1] for ability, detail in statuses.items() if detail[1]},
                         "clocks": {ability: last[ability]["ref"] for ability in sorted(CLOCKS) if ability in last},
                         "targets": [e["ref"] for e in list(targets.values())[:2]],
                         "refill": [e["ref"] for e in refills]},
            })
        if spent:
            anchor = (cast, cp["amount"] - cp["cost"], cp["max"])
        if spell in CLOCKS:
            last[spell] = cast
    blades = [interval for interval in buff_intervals(auras[BLADES])
              if interval["start"] is not None and interval["start"] >= start
              and interval["end"] is not None and interval["end"] <= sample["end"]]
    build = combatant(sample, data, revision, receipts)
    talent_trace = {"ref": build["ref"], "entries": [entry for entry in build["talents"]
                                                       if entry[0] in ENTRIES]} if build else None
    return rows, blades, talent_trace, receipts
