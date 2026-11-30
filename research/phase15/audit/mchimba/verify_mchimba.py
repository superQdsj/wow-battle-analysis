#!/usr/bin/env python3
"""Independent Phase 15 raw-log verification script for Boss 2: Mchimba the Embalmer (2142).

Parses raw WCL V2 JSON caches directly without importing any project analysis modules.
Writes complete verified metrics and raw event references to computed-stats.json.
"""
from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median
from typing import Any

ROOT = Path(__file__).resolve().parents[4]
SAMPLES_PATH = ROOT / "phase14" / "samples.json"
OUT_DIR = Path(__file__).resolve().parent
OUT_STATS = OUT_DIR / "computed-stats.json"

ENCOUNTER_ID = 2142


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def load_stream(cache_dir: Path, stem: str, code: str, fight_id: int, pull_id: int):
    files = sorted(cache_dir.glob(f"{stem}-*.json"))
    events = []
    pagination = []
    for fpath in files:
        raw = load_json(fpath)
        ev_obj = raw["data"]["reportData"]["report"]["events"]
        data = ev_obj.get("data", [])
        next_ts = ev_obj.get("nextPageTimestamp")
        pagination.append({
            "file": fpath.name,
            "count": len(data),
            "nextPageTimestamp": next_ts,
        })
        for idx, ev in enumerate(data):
            ev_copy = dict(ev)
            ev_copy["_ref"] = f"{code}/{fight_id}/{pull_id}/{fpath.name}#/data/reportData/report/events/data/{idx}"
            events.append(ev_copy)
    return events, pagination


def build_buff_intervals(buff_events: list[dict], party_ids: set[int]):
    """Reconstruct buff intervals from raw buffs stream, including stack events."""
    current: dict[tuple[int, int, int], dict] = {}
    intervals: list[dict] = []
    for ev in buff_events:
        if ev.get("targetID") not in party_ids:
            continue
        t = ev.get("type")
        if t not in {"applybuff", "refreshbuff", "removebuff", "applybuffstack", "removebuffstack"}:
            continue
        key = (ev.get("sourceID"), ev.get("targetID"), ev.get("abilityGameID"))
        iv = current.get(key)
        if iv is None:
            iv = {
                "sourceID": key[0],
                "targetID": key[1],
                "abilityID": key[2],
                "start": ev["timestamp"] if t == "applybuff" else None,
                "end": None,
                "firstEventType": t,
                "startRef": ev["_ref"],
                "endRef": None,
                "events": [],
                "stacks": [],
            }
            intervals.append(iv)
            current[key] = iv
        iv["events"].append({"type": t, "timestamp": ev["timestamp"], "stack": ev.get("stack"), "ref": ev["_ref"]})
        if "stack" in ev:
            iv["stacks"].append({"timestamp": ev["timestamp"], "stack": ev["stack"], "type": t, "ref": ev["_ref"]})
        if t == "removebuff":
            iv["end"] = ev["timestamp"]
            iv["endRef"] = ev["_ref"]
            del current[key]
    return intervals


def buff_covers_hit(iv: dict, hit: dict) -> str:
    ts = hit["timestamp"]
    start, end = iv["start"], iv["end"]
    if (start is not None and ts < start) or (end is not None and ts > end):
        return "outside"
    snap = str(hit.get("buffs", "")).split(".")
    if str(iv["abilityID"]) in snap:
        return "snapshot_and_interval" if start is not None else "snapshot_only"
    if start is None or ts in (start, end):
        return "boundary_unknown"
    return "interval_only"


def group_pulses(hits: list[dict], tolerance_ms: int) -> list[list[dict]]:
    pulses: list[list[dict]] = []
    for h in sorted(hits, key=lambda x: x["timestamp"]):
        if not pulses or h["timestamp"] - pulses[-1][0]["timestamp"] > tolerance_ms:
            pulses.append([h])
        else:
            pulses[-1].append(h)
    return pulses


def hit_raw_dmg(h: dict) -> int:
    return h.get("amount", 0) + h.get("absorbed", 0)


def fmt_m(val: int | float) -> float:
    return round(val / 1_000_000, 4)


def fmt_k(val: int | float) -> float:
    return round(val / 1_000, 2)


def analyze_team(sample: dict) -> dict:
    tid = sample["id"]
    code = sample["code"]
    fight_id = sample["fight"]
    cache_dir = ROOT / sample["pulls"][str(ENCOUNTER_ID)]

    fights_raw = load_json(cache_dir / "fights.json")
    master_raw = load_json(cache_dir / "master-data.json")
    report = fights_raw["data"]["reportData"]["report"]
    fight = report["fights"][0]
    pull = [p for p in fight["dungeonPulls"] if p.get("encounterID") == ENCOUNTER_ID][0]
    pull_id = pull["id"]
    start_ts = pull["startTime"]
    end_ts = pull["endTime"]
    duration_ms = end_ts - start_ts

    md = master_raw["data"]["reportData"]["report"]["masterData"]
    actors_by_id = {a["id"]: a for a in md["actors"]}
    abilities_by_id = {a["gameID"]: a["name"] for a in md["abilities"]}
    ability_meta = {a["gameID"]: a for a in md["abilities"]}

    party = {}
    spec_to_aid = {}
    for aid, spec in zip(fight["friendlyPlayers"], fight["friendlySpecs"]):
        act = actors_by_id[aid]
        party[aid] = {
            "id": aid,
            "name": act["name"],
            "server": act.get("server"),
            "class": act.get("subType"),
            "spec": spec,
        }
        spec_to_aid[spec] = aid
    party_ids = set(party.keys())

    streams = {}
    pagination = {}
    for stem in ["buffs", "casts-enemies", "casts-friendlies", "damage-taken", "healing"]:
        evs, pag = load_stream(cache_dir, stem, code, fight_id, pull_id)
        streams[stem] = evs
        pagination[stem] = pag

    # Check raw data schema & field availability
    stream_schemas = {}
    for stem, evs in streams.items():
        types = Counter(e.get("type") for e in evs)
        fields = sorted({k for e in evs for k in e.keys() if not k.startswith("_")})
        stream_schemas[stem] = {
            "count": len(evs),
            "types": dict(types),
            "fields": fields,
        }

    # Enemy inventory
    enemy_npcs_pull = pull.get("enemyNPCs", [])
    enemy_actor_ids = {n["id"] for n in enemy_npcs_pull}
    enemy_npc_info = []
    for n in enemy_npcs_pull:
        act = actors_by_id.get(n["id"], {})
        enemy_npc_info.append({
            "actorID": n["id"],
            "gameID": n["gameID"],
            "name": act.get("name"),
            "instanceCount": n.get("instanceCount"),
            "groupCount": n.get("groupCount"),
        })

    # All enemy cast / begincast spells
    enemy_casts_summary = defaultdict(lambda: {
        "begincasts": 0, "casts": 0, "sourceActorIDs": set(), "sourceNames": set(),
        "timesMs": [], "begincastTimesMs": [], "sampleRefs": [],
    })
    for ev in streams["casts-enemies"]:
        aid_sp = ev.get("abilityGameID")
        rec = enemy_casts_summary[aid_sp]
        src = ev.get("sourceID")
        rec["sourceActorIDs"].add(src)
        rec["sourceNames"].add(actors_by_id.get(src, {}).get("name", str(src)))
        rel = ev["timestamp"] - start_ts
        if ev["type"] == "begincast":
            rec["begincasts"] += 1
            rec["begincastTimesMs"].append(rel)
        elif ev["type"] == "cast":
            rec["casts"] += 1
            rec["timesMs"].append(rel)
        if len(rec["sampleRefs"]) < 4:
            rec["sampleRefs"].append(ev["_ref"])

    enemy_casts_out = {}
    for sp_id, rec in sorted(enemy_casts_summary.items()):
        enemy_casts_out[str(sp_id)] = {
            "spellID": sp_id,
            "name": abilities_by_id.get(sp_id, f"Unknown({sp_id})"),
            "abilityType": ability_meta.get(sp_id, {}).get("type"),
            "begincasts": rec["begincasts"],
            "casts": rec["casts"],
            "sourceActorIDs": sorted(rec["sourceActorIDs"]),
            "sourceNames": sorted(rec["sourceNames"]),
            "castTimesMs": rec["timesMs"],
            "begincastTimesMs": rec["begincastTimesMs"],
            "sampleRefs": rec["sampleRefs"],
        }

    # All damage-taken spells (to friendly players)
    dmg_by_spell = defaultdict(lambda: {
        "hits": 0, "amount": 0, "absorbed": 0, "rawDamage": 0, "mitigated": 0,
        "unmitigated": 0, "maxRaw": 0, "maxAmount": 0,
        "sources": set(), "targets": Counter(), "hitTypes": Counter(), "sampleRefs": [],
    })
    for ev in streams["damage-taken"]:
        if ev.get("type") != "damage" or ev.get("targetID") not in party_ids:
            continue
        sp_id = ev.get("abilityGameID")
        rec = dmg_by_spell[sp_id]
        raw_d = hit_raw_dmg(ev)
        rec["hits"] += 1
        rec["amount"] += ev.get("amount", 0)
        rec["absorbed"] += ev.get("absorbed", 0)
        rec["rawDamage"] += raw_d
        rec["mitigated"] += ev.get("mitigated", 0)
        rec["unmitigated"] += ev.get("unmitigatedAmount", 0)
        rec["maxRaw"] = max(rec["maxRaw"], raw_d)
        rec["maxAmount"] = max(rec["maxAmount"], ev.get("amount", 0))
        src = ev.get("sourceID")
        rec["sources"].add(f"{src}:{actors_by_id.get(src, {}).get('name', 'Env')}")
        rec["targets"][party[ev["targetID"]]["spec"]] += 1
        rec["hitTypes"][ev.get("hitType")] += 1
        if len(rec["sampleRefs"]) < 3:
            rec["sampleRefs"].append(ev["_ref"])

    dmg_summary_out = {}
    for sp_id, rec in sorted(dmg_by_spell.items(), key=lambda x: -x[1]["rawDamage"]):
        dmg_summary_out[str(sp_id)] = {
            "spellID": sp_id,
            "name": abilities_by_id.get(sp_id, f"Unknown({sp_id})"),
            "abilityType": ability_meta.get(sp_id, {}).get("type"),
            "hits": rec["hits"],
            "amount": rec["amount"],
            "absorbed": rec["absorbed"],
            "rawDamage": rec["rawDamage"],
            "rawDamageM": fmt_m(rec["rawDamage"]),
            "maxRaw": rec["maxRaw"],
            "maxAmount": rec["maxAmount"],
            "mitigated": rec["mitigated"],
            "unmitigated": rec["unmitigated"],
            "sources": sorted(rec["sources"]),
            "targets": dict(rec["targets"]),
            "hitTypes": {str(k): v for k, v in rec["hitTypes"].items()},
            "sampleRefs": rec["sampleRefs"],
        }

    # Build buff intervals and friendly cast index
    intervals = build_buff_intervals(streams["buffs"], party_ids)
    friendly_casts = [e for e in streams["casts-friendlies"] if e.get("type") == "cast" and e.get("sourceID") in party_ids]
    friendly_casts_by_src_spell = defaultdict(list)
    for c in friendly_casts:
        friendly_casts_by_src_spell[(c["sourceID"], c["abilityGameID"])].append(c)

    # All friendly casts summary by spec & spell
    friendly_cast_counts = defaultdict(Counter)
    for c in friendly_casts:
        sp = party[c["sourceID"]]["spec"]
        friendly_cast_counts[sp][c["abilityGameID"]] += 1

    # Helper: link cast to buff interval
    CAST_TO_AURA = {
        1966: 1966, 31224: 31224, 5277: 5277, 185311: 185311,
        23920: 23920, 386208: 386208, 118038: 118038, 97462: 97463,
        108271: 108271, 198103: 381755,
        48707: 48707, 55233: 55233, 48792: 48792, 49039: 49039, 49028: 81256, 51052: 145629,
        31884: 31884, 31821: 31821, 6940: 6940, 1022: 1022, 432459: 432496,
        1291894: 1307578, 498: 498, 642: 642, 1254339: 1255200,
    }
    AURA_TO_CAST = {v: k for k, v in CAST_TO_AURA.items()}

    def find_cast_for_interval(iv: dict):
        if iv["start"] is None:
            return None
        aid_aura = iv["abilityID"]
        cast_sp = AURA_TO_CAST.get(aid_aura)
        if not cast_sp:
            return None
        if aid_aura == 145629 and iv["sourceID"] == -1:
            cands = [c for c in friendly_casts if c["abilityGameID"] == 51052]
        else:
            cands = friendly_casts_by_src_spell.get((iv["sourceID"], cast_sp), [])
        max_lag = 2200 if aid_aura == 1307578 else 500
        matches = [c for c in cands if -50 <= iv["start"] - c["timestamp"] <= max_lag]
        return matches[0] if len(matches) == 1 else (matches[0] if matches else None)

    TRACKED_AURAS = {
        1966, 31224, 5277, 185311, 1264407, 386237,
        23920, 386208, 118038, 97463,
        108271, 381755,
        48707, 55233, 48792, 49039, 81256, 145629, 195181, 77535, 391527, 434034, 206967,
        31884, 31821, 6940, 1022, 432496, 1307578, 498, 642, 1255200,
    }

    absorbs_all = [e for e in streams["healing"] if e.get("type") == "absorbed" and e.get("targetID") in party_ids]
    heals_all = [e for e in streams["healing"] if e.get("type") == "heal" and e.get("targetID") in party_ids]

    # Identify Boss actor ID(s) (Mchimba = 134993)
    mchimba_ids = {n["id"] for n in enemy_npcs_pull if n["gameID"] == 134993}
    mummy_ids = {n["id"] for n in enemy_npcs_pull if n["gameID"] == 273050}

    # Helper to inspect a round's coverage & absorbs
    def inspect_round_defensives(hits: list[dict], window_start_ts: int, window_end_ts: int, damage_spell_ids: set[int]):
        by_spec = {}
        for aid, pinfo in party.items():
            sp = pinfo["spec"]
            phits = sorted([h for h in hits if h["targetID"] == aid], key=lambda x: x["timestamp"])
            if not phits:
                continue
            first_ts = phits[0]["timestamp"]
            last_ts = phits[-1]["timestamp"]
            cov_list = []
            for iv in intervals:
                if iv["targetID"] != aid or iv["abilityID"] not in TRACKED_AURAS:
                    continue
                hit_states = [buff_covers_hit(iv, h) for h in phits]
                covered_idx = [i for i, st in enumerate(hit_states) if st not in {"outside", "boundary_unknown"}]
                if not covered_idx:
                    continue
                c = find_cast_for_interval(iv)
                cov_list.append({
                    "abilityID": iv["abilityID"],
                    "name": abilities_by_id.get(iv["abilityID"], str(iv["abilityID"])),
                    "sourceSpec": party[iv["sourceID"]]["spec"] if iv["sourceID"] in party else str(iv["sourceID"]),
                    "coveredHits": len(covered_idx),
                    "totalHits": len(phits),
                    "castMs": (c["timestamp"] - start_ts) if c else None,
                    "castRelMs": (c["timestamp"] - first_ts) if c else None,
                    "castRef": c["_ref"] if c else None,
                    "buffStartMs": (iv["start"] - start_ts) if iv["start"] is not None else None,
                    "buffEndMs": (iv["end"] - start_ts) if iv["end"] is not None else None,
                    "buffStartRef": iv["startRef"],
                    "evidenceTypes": sorted(set(st for st in hit_states if st not in {"outside", "boundary_unknown"})),
                })
            # Matching absorbs within 80ms of any player hit
            p_abs = []
            for ab in absorbs_all:
                if ab["targetID"] != aid or ab.get("extraAbilityGameID") not in damage_spell_ids:
                    continue
                for h in phits:
                    if ab.get("attackerID") == h["sourceID"] and abs(ab["timestamp"] - h["timestamp"]) <= 80:
                        p_abs.append({
                            "abilityID": ab["abilityGameID"],
                            "name": abilities_by_id.get(ab["abilityGameID"], str(ab["abilityGameID"])),
                            "sourceSpec": party[ab["sourceID"]]["spec"] if ab["sourceID"] in party else str(ab["sourceID"]),
                            "amount": ab.get("amount", 0),
                            "timestampMs": ab["timestamp"] - start_ts,
                            "deltaMs": ab["timestamp"] - h["timestamp"],
                            "ref": ab["_ref"],
                            "hitRef": h["_ref"],
                        })
                        break
            # Matching notable heals (Nature's Guardian 31616, Crimson Vial 185311, LoH 633, Death Pact 48743, Impending Victory 202166, Healing Potion 1295247)
            notable_heals = []
            for he in heals_all:
                if he["targetID"] != aid:
                    continue
                if not (first_ts - 10000 <= he["timestamp"] <= min(end_ts, last_ts + 5000)):
                    continue
                if he["abilityGameID"] in {31616, 185311, 633, 48743, 202166, 1295247, 8004, 326808}:
                    phase = "before" if he["timestamp"] < first_ts else ("after" if he["timestamp"] > last_ts else "during")
                    notable_heals.append({
                        "abilityID": he["abilityGameID"],
                        "name": abilities_by_id.get(he["abilityGameID"], str(he["abilityGameID"])),
                        "amount": he.get("amount", 0),
                        "overheal": he.get("overheal", 0),
                        "phase": phase,
                        "relMs": he["timestamp"] - first_ts,
                        "ref": he["_ref"],
                    })
            # Check hit snapshot details (HP, mitigated, unmitigated, buffs)
            hit_details = []
            for h in phits:
                hit_details.append({
                    "tsMs": h["timestamp"] - start_ts,
                    "spellID": h["abilityGameID"],
                    "amount": h.get("amount", 0),
                    "absorbed": h.get("absorbed", 0),
                    "raw": hit_raw_dmg(h),
                    "mitigated": h.get("mitigated", 0),
                    "unmitigated": h.get("unmitigatedAmount", 0),
                    "hitType": h.get("hitType"),
                    "hp": h.get("hitPoints"),
                    "maxHp": h.get("maxHitPoints"),
                    "hpPct": round(100.0 * h["hitPoints"] / h["maxHitPoints"], 1) if h.get("hitPoints") is not None and h.get("maxHitPoints") else None,
                    "hasAMBuffInSnap": "31821" in str(h.get("buffs", "")).split("."),
                    "hasSpellReflectInSnap": "23920" in str(h.get("buffs", "")).split("."),
                    "hasDefStanceInSnap": "386208" in str(h.get("buffs", "")).split("."),
                    "hasFeintInSnap": "1966" in str(h.get("buffs", "")).split("."),
                    "ref": h["_ref"],
                })
            by_spec[sp] = {
                "hits": len(phits),
                "firstHitMs": first_ts - start_ts,
                "lastHitMs": last_ts - start_ts,
                "amount": sum(h.get("amount", 0) for h in phits),
                "absorbed": sum(h.get("absorbed", 0) for h in phits),
                "rawDamage": sum(hit_raw_dmg(h) for h in phits),
                "maxRaw": max(hit_raw_dmg(h) for h in phits),
                "maxAmount": max(h.get("amount", 0) for h in phits),
                "coverage": cov_list,
                "absorbs": p_abs,
                "notableHeals": notable_heals,
                "hitDetails": hit_details,
            }
        # Healer self-buffs overlapping the damage window (Avenging Wrath 31884, Aura Mastery 31821)
        holy_aid = spec_to_aid["Holy"]
        healer_buffs = []
        for iv in intervals:
            if iv["targetID"] != holy_aid or iv["abilityID"] not in {31884, 31821}:
                continue
            if iv["start"] is None:
                continue
            if iv["start"] <= window_end_ts and (iv["end"] is None or iv["end"] >= window_start_ts):
                c = find_cast_for_interval(iv)
                healer_buffs.append({
                    "abilityID": iv["abilityID"],
                    "name": abilities_by_id.get(iv["abilityID"]),
                    "startMs": iv["start"] - start_ts,
                    "endMs": (iv["end"] - start_ts) if iv["end"] is not None else None,
                    "castMs": (c["timestamp"] - start_ts) if c else None,
                    "castRelToWindowMs": (c["timestamp"] - window_start_ts) if c else None,
                    "castRef": c["_ref"] if c else None,
                    "buffStartRef": iv["startRef"],
                })
        return by_spec, healer_buffs

    # 1. AWAKENING SLAM (1312146)
    slam_casts = [e for e in streams["casts-enemies"] if e["type"] == "cast" and e["abilityGameID"] == 1312146 and e["sourceID"] in mchimba_ids]
    slam_begins = [e for e in streams["casts-enemies"] if e["type"] == "begincast" and e["abilityGameID"] == 1312146 and e["sourceID"] in mchimba_ids]
    slam_hits_all = [e for e in streams["damage-taken"] if e["type"] == "damage" and e["abilityGameID"] == 1312146 and e["sourceID"] in mchimba_ids and e["targetID"] in party_ids]

    slam_rounds = []
    for idx, c in enumerate(slam_casts, 1):
        rhits = [h for h in slam_hits_all if -50 <= h["timestamp"] - c["timestamp"] <= 250]
        p80 = group_pulses(rhits, 80)
        p100 = group_pulses(rhits, 100)
        w_start = rhits[0]["timestamp"] if rhits else c["timestamp"]
        w_end = rhits[-1]["timestamp"] if rhits else c["timestamp"]
        by_spec, healer_buffs = inspect_round_defensives(rhits, w_start, w_end, {1312146})
        # Also check BDK Death Strike (45470) before/during/after on this Slam
        bdk_aid = spec_to_aid["Blood"]
        ds_before, ds_during, ds_after = [], [], []
        if rhits:
            pos_ts = [h["timestamp"] for h in rhits if h.get("amount", 0) > 0]
            h_first = pos_ts[0] if pos_ts else w_start
            h_last = pos_ts[-1] if pos_ts else w_end
            for he in heals_all:
                if he["targetID"] == bdk_aid and he["abilityGameID"] == 45470:
                    ts = he["timestamp"]
                    if h_first - 10000 <= ts <= min(end_ts, h_last + 5000):
                        rec = {"tsMs": ts - start_ts, "relMs": ts - h_first, "amount": he.get("amount", 0), "overheal": he.get("overheal", 0), "ref": he["_ref"]}
                        if ts < h_first:
                            ds_before.append(rec)
                        elif ts > h_last:
                            ds_after.append(rec)
                        else:
                            ds_during.append(rec)
        slam_rounds.append({
            "round": idx,
            "castMs": c["timestamp"] - start_ts,
            "castRef": c["_ref"],
            "timeUntilFightEndMs": end_ts - c["timestamp"],
            "hitCount": len(rhits),
            "pulses80ms": len(p80),
            "pulses100ms": len(p100),
            "firstHitMs": (rhits[0]["timestamp"] - start_ts) if rhits else None,
            "lastHitMs": (rhits[-1]["timestamp"] - start_ts) if rhits else None,
            "totalRawDamage": sum(hit_raw_dmg(h) for h in rhits),
            "maxSingleRaw": max((hit_raw_dmg(h) for h in rhits), default=0),
            "healerBuffs": healer_buffs,
            "players": by_spec,
            "bdkDeathStrike": {
                "before": ds_before,
                "during": ds_during,
                "after": ds_after,
            },
        })

    # 2. DRAIN FLUIDS (267618) / EXPLOSIVE ACIDS (1312143)
    drain_casts = [e for e in streams["casts-enemies"] if e["type"] == "cast" and e["abilityGameID"] == 267618 and e["sourceID"] in mchimba_ids]
    drain_begins = [e for e in streams["casts-enemies"] if e["type"] == "begincast" and e["abilityGameID"] == 267618 and e["sourceID"] in mchimba_ids]
    drain_hits_all = [e for e in streams["damage-taken"] if e["type"] == "damage" and e["abilityGameID"] in {267618, 1312143} and e["sourceID"] in mchimba_ids and e["targetID"] in party_ids]

    drain_rounds = []
    matched_drain_refs = set()
    for idx, c in enumerate(drain_casts, 1):
        rhits = [h for h in drain_hits_all if -50 <= h["timestamp"] - c["timestamp"] <= 6900]
        for h in rhits:
            matched_drain_refs.add(h["_ref"])
        p80 = group_pulses(rhits, 80)
        p100 = group_pulses(rhits, 100)
        w_start = rhits[0]["timestamp"] if rhits else c["timestamp"]
        w_end = rhits[-1]["timestamp"] if rhits else c["timestamp"]
        by_spec, healer_buffs = inspect_round_defensives(rhits, w_start, w_end, {267618, 1312143})
        hit_spells = Counter(h["abilityGameID"] for h in rhits)
        drain_rounds.append({
            "round": idx,
            "castMs": c["timestamp"] - start_ts,
            "castTargetSpec": party[c["targetID"]]["spec"] if c.get("targetID") in party else None,
            "castRef": c["_ref"],
            "timeUntilFightEndMs": end_ts - c["timestamp"],
            "hitCount": len(rhits),
            "hitBySpell": {str(k): v for k, v in hit_spells.items()},
            "pulses80ms": len(p80),
            "pulses100ms": len(p100),
            "firstHitMs": (rhits[0]["timestamp"] - start_ts) if rhits else None,
            "lastHitMs": (rhits[-1]["timestamp"] - start_ts) if rhits else None,
            "spanMs": (rhits[-1]["timestamp"] - rhits[0]["timestamp"]) if len(rhits) >= 2 else 0,
            "totalRawDamage": sum(hit_raw_dmg(h) for h in rhits),
            "maxSingleRaw": max((hit_raw_dmg(h) for h in rhits), default=0),
            "targetsHit": sorted(by_spec.keys()),
            "healerBuffs": healer_buffs,
            "players": by_spec,
        })
    unmatched_drain_hits = [
        {"tsMs": h["timestamp"] - start_ts, "spellID": h["abilityGameID"], "target": party[h["targetID"]]["spec"], "raw": hit_raw_dmg(h), "ref": h["_ref"]}
        for h in drain_hits_all if h["_ref"] not in matched_drain_refs
    ]

    # 3. BURN CORRUPTION (267639) & BURNING GROUND (267874)
    burn_casts = [e for e in streams["casts-enemies"] if e["type"] == "cast" and e["abilityGameID"] == 267639 and e["sourceID"] in mchimba_ids]
    burn_hits_all = [e for e in streams["damage-taken"] if e["type"] == "damage" and e["abilityGameID"] == 267639 and e["sourceID"] in mchimba_ids and e["targetID"] in party_ids]
    burn_rounds = []
    for idx, c in enumerate(burn_casts, 1):
        rhits = [h for h in burn_hits_all if -50 <= h["timestamp"] - c["timestamp"] <= 250]
        w_start = rhits[0]["timestamp"] if rhits else c["timestamp"]
        w_end = rhits[-1]["timestamp"] if rhits else c["timestamp"]
        by_spec, healer_buffs = inspect_round_defensives(rhits, w_start, w_end, {267639})
        burn_rounds.append({
            "round": idx,
            "castMs": c["timestamp"] - start_ts,
            "castRef": c["_ref"],
            "hitCount": len(rhits),
            "totalRawDamage": sum(hit_raw_dmg(h) for h in rhits),
            "maxSingleRaw": max((hit_raw_dmg(h) for h in rhits), default=0),
            "targetsHit": sorted(by_spec.keys()),
            "players": by_spec,
        })

    burning_ground_hits = [
        {
            "tsMs": h["timestamp"] - start_ts,
            "target": party[h["targetID"]]["spec"],
            "raw": hit_raw_dmg(h),
            "amount": h.get("amount", 0),
            "absorbed": h.get("absorbed", 0),
            "ref": h["_ref"],
        }
        for h in streams["damage-taken"]
        if h["type"] == "damage" and h["abilityGameID"] == 267874 and h["targetID"] in party_ids
    ]

    # 4. COMMAND CONSTRUCTS / EMBALM (1312848 or any construct ability)
    cmd_casts = [e for e in streams["casts-enemies"] if e["abilityGameID"] == 1312848]
    cmd_hits = [e for e in streams["damage-taken"] if e["type"] == "damage" and e["abilityGameID"] == 1312848 and e["targetID"] in party_ids]
    cmd_rounds = []
    for idx, c in enumerate([x for x in cmd_casts if x["type"] == "cast"], 1):
        rhits = [h for h in cmd_hits if -50 <= h["timestamp"] - c["timestamp"] <= 500]
        w_start = rhits[0]["timestamp"] if rhits else c["timestamp"]
        w_end = rhits[-1]["timestamp"] if rhits else c["timestamp"]
        by_spec, healer_buffs = inspect_round_defensives(rhits, w_start, w_end, {1312848})
        cmd_rounds.append({
            "round": idx,
            "castMs": c["timestamp"] - start_ts,
            "castRef": c["_ref"],
            "hitCount": len(rhits),
            "totalRawDamage": sum(hit_raw_dmg(h) for h in rhits),
            "maxSingleRaw": max((hit_raw_dmg(h) for h in rhits), default=0),
            "targetsHit": sorted(by_spec.keys()),
            "healerBuffs": healer_buffs,
            "players": by_spec,
        })

    # 5. ENTOMB (267702) / STRUGGLE / OPEN COFFIN
    entomb_events = [e for e in streams["casts-enemies"] if e["abilityGameID"] == 267702]
    # Check friendly casts for Struggle / Open Coffin / anything coffin-related
    coffin_keywords = ("coffin", "struggle", "entomb", "tomb", "sarcophag", "open")
    friendly_coffin_casts = []
    for c in streams["casts-friendlies"]:
        sp_name = abilities_by_id.get(c.get("abilityGameID"), "")
        if any(k in sp_name.lower() for k in coffin_keywords):
            friendly_coffin_casts.append({
                "type": c["type"],
                "tsMs": c["timestamp"] - start_ts,
                "sourceSpec": party[c["sourceID"]]["spec"] if c.get("sourceID") in party else str(c.get("sourceID")),
                "spellID": c["abilityGameID"],
                "name": sp_name,
                "targetID": c.get("targetID"),
                "ref": c["_ref"],
            })
    # Also check buffs for Entomb / Open Coffin / Struggle
    entomb_related_buffs = []
    for b in streams["buffs"]:
        sp_name = abilities_by_id.get(b.get("abilityGameID"), "")
        if any(k in sp_name.lower() for k in coffin_keywords):
            entomb_related_buffs.append({
                "type": b["type"],
                "tsMs": b["timestamp"] - start_ts,
                "targetSpec": party[b["targetID"]]["spec"] if b.get("targetID") in party else str(b.get("targetID")),
                "spellID": b["abilityGameID"],
                "name": sp_name,
                "ref": b["_ref"],
            })

    # Infer who was entombed for each Entomb cast (check targetID first, then check cast silence gaps)
    entomb_rounds = []
    for idx, c in enumerate([e for e in entomb_events if e["type"] == "cast"], 1):
        c_ts = c["timestamp"]
        t_id = c.get("targetID")
        t_spec = party[t_id]["spec"] if t_id in party else None
        # Check each player's cast gap starting right around c_ts (within [c_ts-1000, c_ts+15000])
        cast_gaps = {}
        for aid, pinfo in party.items():
            pc = sorted([x["timestamp"] for x in friendly_casts if x["sourceID"] == aid])
            # find last cast <= c_ts + 1500 and next cast > c_ts + 1500
            before = [t for t in pc if t <= c_ts + 1500]
            after = [t for t in pc if t > c_ts + 1500]
            gap_ms = (after[0] - before[-1]) if (before and after) else None
            # Also check casts in [c_ts+500, c_ts+6000]
            in_win = [t - c_ts for t in pc if c_ts + 500 <= t <= c_ts + 6000]
            cast_gaps[pinfo["spec"]] = {
                "castsIn5_5sAfter": len(in_win),
                "maxGapSpanningEntombMs": gap_ms,
            }
        # Also check Struggle casts within 15s after Entomb
        struggles_near = [x for x in friendly_coffin_casts if 0 <= (x["tsMs"] - (c_ts - start_ts)) <= 20000]
        entomb_rounds.append({
            "round": idx,
            "castMs": c_ts - start_ts,
            "rawTargetID": t_id,
            "rawTargetSpec": t_spec,
            "castRef": c["_ref"],
            "castGaps": cast_gaps,
            "coffinCastsNearby": struggles_near,
        })

    # 6. WRETCHED DISCHARGE (267763) & INTERRUPTS
    wd_begins = [e for e in streams["casts-enemies"] if e["type"] == "begincast" and e["abilityGameID"] == 267763]
    wd_casts = [e for e in streams["casts-enemies"] if e["type"] == "cast" and e["abilityGameID"] == 267763]
    wd_hits = [e for e in streams["damage-taken"] if e["type"] == "damage" and e["abilityGameID"] == 267763 and e["targetID"] in party_ids]

    INTERRUPT_SPELLS = {
        57994: ("Elemental", "Wind Shear"),
        47528: ("Blood", "Mind Freeze"),
        6552: ("Arms", "Pummel"),
        1766: ("Subtlety", "Kick"),
        96231: ("Holy", "Rebuke"),
    }
    interrupt_casts = defaultdict(list)
    for c in friendly_casts:
        if c["abilityGameID"] in INTERRUPT_SPELLS:
            sp, sname = INTERRUPT_SPELLS[c["abilityGameID"]]
            interrupt_casts[f"{sp}:{sname}({c['abilityGameID']})"].append({
                "tsMs": c["timestamp"] - start_ts,
                "targetID": c.get("targetID"),
                "targetName": actors_by_id.get(c.get("targetID"), {}).get("name"),
                "targetInstance": c.get("targetInstance"),
                "ref": c["_ref"],
            })

    # Check if any interrupt casts match within [0, 3500ms] after a WD begincast on same targetID/instance
    wd_details = []
    for b in wd_begins:
        b_ts = b["timestamp"]
        near_ints = []
        for k, ilist in interrupt_casts.items():
            for ic in ilist:
                delta = (start_ts + ic["tsMs"]) - b_ts
                if 0 <= delta <= 3500:
                    same_target = (ic["targetID"] == b["sourceID"])
                    near_ints.append({"caster": k, "deltaMs": delta, "sameActorID": same_target, "ref": ic["ref"]})
        wd_details.append({
            "begincastMs": b_ts - start_ts,
            "sourceID": b["sourceID"],
            "sourceInstance": b.get("sourceInstance"),
            "ref": b["_ref"],
            "nearbyInterrupts": near_ints,
        })

    # 7. CO-PULLED MOBS (Embalming Fluid / Putrid Seekers 1298104 & any other non-Mchimba/non-Mummy damage)
    non_mchimba_dmg = []
    for ev in streams["damage-taken"]:
        if ev["type"] == "damage" and ev["targetID"] in party_ids:
            src_game_id = actors_by_id.get(ev["sourceID"], {}).get("gameID")
            if src_game_id not in {134993, 273050} and ev["abilityGameID"] != 1:
                non_mchimba_dmg.append({
                    "tsMs": ev["timestamp"] - start_ts,
                    "sourceID": ev["sourceID"],
                    "sourceGameID": src_game_id,
                    "sourceName": actors_by_id.get(ev["sourceID"], {}).get("name", "Env"),
                    "spellID": ev["abilityGameID"],
                    "spellName": abilities_by_id.get(ev["abilityGameID"]),
                    "target": party[ev["targetID"]]["spec"],
                    "raw": hit_raw_dmg(ev),
                    "ref": ev["_ref"],
                })

    # 8. BDK DEEP DIVE ON MCHIMBA (Melee vs Mechanics, Blood Shield, Bone Shield, Runic Power, HitTypes)
    bdk_aid = spec_to_aid["Blood"]
    bdk_dmg_events = [e for e in streams["damage-taken"] if e["type"] == "damage" and e["targetID"] == bdk_aid]
    bdk_melee = [e for e in bdk_dmg_events if e["abilityGameID"] == 1]
    bdk_non_melee = [e for e in bdk_dmg_events if e["abilityGameID"] != 1]
    bdk_melee_raw = sum(hit_raw_dmg(e) for e in bdk_melee)
    bdk_non_melee_raw = sum(hit_raw_dmg(e) for e in bdk_non_melee)
    bdk_total_raw = bdk_melee_raw + bdk_non_melee_raw
    bdk_melee_hittypes = Counter(e.get("hitType") for e in bdk_melee)

    # Blood Shield (77535) absorbs on melee vs non-melee
    bdk_blood_shield_abs = [e for e in absorbs_all if e["targetID"] == bdk_aid and e["abilityGameID"] == 77535]
    bs_on_melee = sum(e.get("amount", 0) for e in bdk_blood_shield_abs if e.get("extraAbilityGameID") == 1)
    bs_on_non_melee = sum(e.get("amount", 0) for e in bdk_blood_shield_abs if e.get("extraAbilityGameID") != 1)

    # Check Bone Shield (195181) stack events and classResources on BDK damage events
    bone_shield_stacks = [
        {"tsMs": e["timestamp"] - start_ts, "type": e["type"], "stack": e.get("stack"), "ref": e["_ref"]}
        for e in streams["buffs"]
        if e["targetID"] == bdk_aid and e["abilityGameID"] == 195181 and "stack" in e
    ]
    bdk_rp_samples = [
        {"tsMs": e["timestamp"] - start_ts, "spellID": e["abilityGameID"], "classResources": e.get("classResources"), "hp": e.get("hitPoints"), "maxHp": e.get("maxHitPoints"), "ref": e["_ref"]}
        for e in bdk_dmg_events[:5] if "classResources" in e
    ]
    # Check other teammates' melee hits on Mchimba
    other_melee_hits = {
        party[aid]["spec"]: sum(1 for e in streams["damage-taken"] if e["type"] == "damage" and e["targetID"] == aid and e["abilityGameID"] == 1)
        for aid in party_ids if aid != bdk_aid
    }

    # 9. DEFENSIVE STANCE (386208) ABSORB INVESTIGATION
    war_aid = spec_to_aid["Arms"]
    ds386_absorbs = [e for e in absorbs_all if e["targetID"] == war_aid and e["abilityGameID"] == 386208]
    ds386_by_extra = defaultdict(lambda: {"count": 0, "amount": 0, "sampleRefs": []})
    for ab in ds386_absorbs:
        ex = ab.get("extraAbilityGameID")
        ds386_by_extra[ex]["count"] += 1
        ds386_by_extra[ex]["amount"] += ab.get("amount", 0)
        if len(ds386_by_extra[ex]["sampleRefs"]) < 3:
            ds386_by_extra[ex]["sampleRefs"].append(ab["_ref"])

    # Also check Warrior total Defensive Stance uptime during Mchimba fight
    ds_intervals = [iv for iv in intervals if iv["targetID"] == war_aid and iv["abilityID"] == 386208]
    ds_uptime_ms = 0
    for iv in ds_intervals:
        s = iv["start"] if iv["start"] is not None else start_ts
        e = iv["end"] if iv["end"] is not None else end_ts
        ds_uptime_ms += max(0, min(e, end_ts) - max(s, start_ts))

    # 10. HOLY PALADIN & ALL KEY COOLDOWN CAST TIMELINES ON MCHIMBA
    holy_aid = spec_to_aid["Holy"]
    KEY_CASTS_TIMELINE = {
        31884: "Avenging Wrath", 31821: "Aura Mastery", 1291894: "Soulcoil Barrier",
        432459: "Holy Bulwark", 432472: "Sacred Weapon", 6940: "Blessing of Sacrifice",
        1022: "Blessing of Protection", 633: "Lay on Hands", 642: "Divine Shield",
        498: "Divine Protection", 4987: "Cleanse", 853: "Hammer of Justice", 190784: "Divine Steed",
        1966: "Feint", 31224: "Cloak of Shadows", 5277: "Evasion", 185311: "Crimson Vial", 1856: "Vanish",
        23920: "Spell Reflection", 386208: "Defensive Stance", 118038: "Die by the Sword", 97462: "Rallying Cry",
        202168: "Impending Victory", 6544: "Heroic Leap", 107570: "Storm Bolt", 46968: "Shockwave",
        108271: "Astral Shift", 198103: "Earth Elemental", 8004: "Healing Surge", 51886: "Cleanse Spirit",
        383013: "Poison Cleansing Totem", 370: "Purge", 108270: "Stone Bulwark Totem",
        192058: "Capacitor Totem", 51490: "Thunderstorm", 51485: "Earthgrab Totem",
        79206: "Spiritwalker's Grace", 2645: "Ghost Wolf", 192063: "Gust of Wind", 58875: "Spirit Walk",
        48707: "Anti-Magic Shell", 55233: "Vampiric Blood", 48792: "Icebound Fortitude",
        49039: "Lichborne", 49028: "Dancing Rune Weapon", 51052: "Anti-Magic Zone",
        48743: "Death Pact", 48265: "Death's Advance", 49576: "Death Grip", 108199: "Gorefiend's Grasp",
        207167: "Blinding Sleet", 61999: "Raise Ally",
        1295247: "Healing Potion",
    }
    key_timeline = defaultdict(list)
    for c in friendly_casts:
        sid = c["abilityGameID"]
        if sid in KEY_CASTS_TIMELINE:
            sp = party[c["sourceID"]]["spec"]
            t_spec = party[c["targetID"]]["spec"] if c.get("targetID") in party else None
            key_timeline[f"{sp}:{KEY_CASTS_TIMELINE[sid]}({sid})"].append({
                "tsMs": c["timestamp"] - start_ts,
                "targetSpec": t_spec,
                "ref": c["_ref"],
            })

    # Check Aura Mastery (31821) buff targets across entire buffs stream
    am_buff_targets = Counter(
        party[e["targetID"]]["spec"] if e.get("targetID") in party else str(e.get("targetID"))
        for e in streams["buffs"] if e.get("abilityGameID") == 31821
    )
    # Also check if 31821 appears in hit['buffs'] snapshots for non-paladins
    am_in_dmg_snap = Counter(
        party[e["targetID"]]["spec"]
        for e in streams["damage-taken"]
        if e["type"] == "damage" and e["targetID"] in party_ids and "31821" in str(e.get("buffs", "")).split(".")
    )

    # Check Blessing of Sacrifice (6940) cast targets, buff targets, and transfer damage
    bos_casts = [
        {"tsMs": c["timestamp"] - start_ts, "targetSpec": party[c["targetID"]]["spec"] if c.get("targetID") in party else str(c.get("targetID")), "ref": c["_ref"]}
        for c in friendly_casts if c["abilityGameID"] == 6940
    ]
    bos_buffs = [
        {"tsMs": b["timestamp"] - start_ts, "type": b["type"], "targetSpec": party[b["targetID"]]["spec"] if b.get("targetID") in party else str(b.get("targetID")), "ref": b["_ref"]}
        for b in streams["buffs"] if b.get("abilityGameID") == 6940 and b.get("targetID") in party_ids
    ]
    bos_transfer_dmg = [
        {"tsMs": d["timestamp"] - start_ts, "targetSpec": party[d["targetID"]]["spec"], "sourceSpec": party[d["sourceID"]]["spec"] if d.get("sourceID") in party else str(d.get("sourceID")), "amount": d.get("amount", 0), "absorbed": d.get("absorbed", 0), "ref": d["_ref"]}
        for d in streams["damage-taken"] if d["type"] == "damage" and d.get("abilityGameID") == 6940 and d.get("targetID") in party_ids
    ]

    # Check Soulcoil Barrier (1307578) absorbs across entire fight
    soulcoil_abs = defaultdict(lambda: {"count": 0, "amount": 0, "byExtra": Counter()})
    for ab in absorbs_all:
        if ab["abilityGameID"] == 1307578:
            t_sp = party[ab["targetID"]]["spec"]
            soulcoil_abs[t_sp]["count"] += 1
            soulcoil_abs[t_sp]["amount"] += ab.get("amount", 0)
            soulcoil_abs[t_sp]["byExtra"][abilities_by_id.get(ab.get("extraAbilityGameID"), str(ab.get("extraAbilityGameID")))] += ab.get("amount", 0)

    # Check Holy Bulwark (432607) absorbs across entire fight
    bulwark_abs = defaultdict(lambda: {"count": 0, "amount": 0, "byExtra": Counter()})
    for ab in absorbs_all:
        if ab["abilityGameID"] == 432607:
            t_sp = party[ab["targetID"]]["spec"]
            bulwark_abs[t_sp]["count"] += 1
            bulwark_abs[t_sp]["amount"] += ab.get("amount", 0)
            bulwark_abs[t_sp]["byExtra"][abilities_by_id.get(ab.get("extraAbilityGameID"), str(ab.get("extraAbilityGameID")))] += ab.get("amount", 0)

    # Check Drain -> Slam intervals
    drain_to_slam_gaps = []
    for dr in drain_rounds:
        dr_end = dr["lastHitMs"] if dr["lastHitMs"] is not None else dr["castMs"]
        future_slams = [sl for sl in slam_rounds if sl["castMs"] > dr["castMs"]]
        if future_slams:
            nxt = future_slams[0]
            drain_to_slam_gaps.append({
                "drainRound": dr["round"],
                "drainCastMs": dr["castMs"],
                "drainLastHitMs": dr_end,
                "nextSlamRound": nxt["round"],
                "nextSlamCastMs": nxt["castMs"],
                "gapFromCastMs": nxt["castMs"] - dr["castMs"],
                "gapFromLastHitMs": nxt["castMs"] - dr_end,
            })

    # 11. 1-TICK DRAIN FLUIDS CANCELLATION PROOF (Vanish, Cloak, Shadowmeld, Divine Shield, Truncation, >90% HP)
    drain_one_tick_analysis = []
    for dr in drain_rounds:
        if dr["hitBySpell"].get("267618", 0) == 1:
            # Find the single 267618 hit
            c_ts = start_ts + dr["castMs"]
            h_list = [h for h in drain_hits_all if h["abilityGameID"] == 267618 and -50 <= h["timestamp"] - c_ts <= 6900]
            if len(h_list) == 1:
                h = h_list[0]
                tgt = h["targetID"]
                t0 = h["timestamp"]
                t_casts = [
                    {"relMs": c["timestamp"] - t0, "spellID": c["abilityGameID"], "name": abilities_by_id.get(c["abilityGameID"]), "ref": c["_ref"]}
                    for c in friendly_casts
                    if c["sourceID"] == tgt and -1000 <= c["timestamp"] - t0 <= 3000
                    and c["abilityGameID"] in {31224, 642, 1856, 58984, 65116, 1022, 1966, 185311, 386208, 633, 23920, 118038, 108271}
                ]
                t_heals = [
                    {"relMs": he["timestamp"] - t0, "spellID": he["abilityGameID"], "name": abilities_by_id.get(he["abilityGameID"]),
                     "amount": he.get("amount", 0),
                     "hpPct": round(100.0 * he["hitPoints"] / he["maxHitPoints"], 1) if he.get("maxHitPoints") else None,
                     "ref": he["_ref"]}
                    for he in heals_all
                    if he["targetID"] == tgt and 0 <= he["timestamp"] - t0 <= 2500
                ]
                max_hp_after = max((x["hpPct"] for x in t_heals if x["hpPct"] is not None), default=None)
                cancel_spells = [c for c in t_casts if c["spellID"] in {31224, 642, 1856, 58984}]
                drain_one_tick_analysis.append({
                    "round": dr["round"],
                    "castMs": dr["castMs"],
                    "timeUntilFightEndMs": dr["timeUntilFightEndMs"],
                    "targetSpec": party[tgt]["spec"],
                    "hpAtHitPct": round(100.0 * h["hitPoints"] / h["maxHitPoints"], 1) if h.get("maxHitPoints") else None,
                    "maxHpWithin2_5sPct": max_hp_after,
                    "hitRef": h["_ref"],
                    "cancelCasts": cancel_spells,
                    "allDefensiveCasts": t_casts,
                    "truncatedByFightEnd": dr["timeUntilFightEndMs"] < 2000,
                })

    # 12. BDK DEATH STRIKE OVERLAP CHECK (Slam vs Drain/Explosive Acids)
    bdk_drain_windows = [(r["firstHitMs"], r["lastHitMs"]) for r in drain_rounds if "Blood" in r["players"] and r["firstHitMs"] is not None]
    bdk_ds_overlap_count = 0
    for sr in slam_rounds:
        for ph in ("before", "during", "after"):
            for ds in sr["bdkDeathStrike"][ph]:
                if any(a - 10000 <= ds["tsMs"] <= b + 5000 for a, b in bdk_drain_windows):
                    bdk_ds_overlap_count += 1

    # 13. OPEN COFFIN (271290) & TRUNCATED ENEMY CASTS
    open_coffin_events = [
        {"type": e["type"], "tsMs": e["timestamp"] - start_ts, "sourceName": actors_by_id.get(e["sourceID"], {}).get("name"), "ref": e["_ref"]}
        for e in streams["casts-enemies"] if e["abilityGameID"] == 271290
    ]
    slam_begincast_times = [{"tsMs": e["timestamp"] - start_ts, "timeUntilFightEndMs": end_ts - e["timestamp"], "ref": e["_ref"]} for e in slam_begins]

    return {
        "teamId": tid,
        "code": code,
        "fightId": fight_id,
        "pullId": pull_id,
        "keystoneLevel": fight.get("keystoneLevel"),
        "fightKill": fight.get("kill"),
        "pullKill": pull.get("kill"),
        "gameVersion": md.get("gameVersion"),
        "logVersion": md.get("logVersion"),
        "durationMs": duration_ms,
        "durationSec": round(duration_ms / 1000.0, 2),
        "pagination": pagination,
        "party": list(party.values()),
        "streamSchemas": stream_schemas,
        "enemyNPCs": enemy_npc_info,
        "enemyCasts": enemy_casts_out,
        "damageTakenBySpell": dmg_summary_out,
        "slam": {
            "begincastCount": len(slam_begins),
            "begincasts": slam_begincast_times,
            "castCount": len(slam_casts),
            "hitCount": len(slam_hits_all),
            "rounds": slam_rounds,
        },
        "drain": {
            "begincastCount": len(drain_begins),
            "castCount": len(drain_casts),
            "hitCount": len(drain_hits_all),
            "unmatchedHits": unmatched_drain_hits,
            "oneTickAnalysis": drain_one_tick_analysis,
            "rounds": drain_rounds,
        },
        "burn": {
            "castCount": len(burn_casts),
            "hitCount": len(burn_hits_all),
            "rounds": burn_rounds,
        },
        "burningGround": {
            "hitCount": len(burning_ground_hits),
            "totalRawDamage": sum(x["raw"] for x in burning_ground_hits),
            "hits": burning_ground_hits,
        },
        "commandConstructs": {
            "castEventsCount": len(cmd_casts),
            "hitCount": len(cmd_hits),
            "rounds": cmd_rounds,
        },
        "entomb": {
            "castCount": len(entomb_rounds),
            "rounds": entomb_rounds,
            "openCoffinEnemyEvents": open_coffin_events,
            "friendlyCoffinCasts": friendly_coffin_casts,
            "entombRelatedBuffs": entomb_related_buffs,
        },
        "wretchedDischarge": {
            "begincastCount": len(wd_begins),
            "castCount": len(wd_casts),
            "hitCount": len(wd_hits),
            "details": wd_details,
            "interruptCasts": dict(interrupt_casts),
        },
        "nonMchimbaDamage": non_mchimba_dmg,
        "bdkAudit": {
            "meleeCount": len(bdk_melee),
            "meleeRaw": bdk_melee_raw,
            "meleeRawM": fmt_m(bdk_melee_raw),
            "nonMeleeCount": len(bdk_non_melee),
            "nonMeleeRaw": bdk_non_melee_raw,
            "nonMeleeRawM": fmt_m(bdk_non_melee_raw),
            "totalRaw": bdk_total_raw,
            "meleeSharePct": round(100.0 * bdk_melee_raw / bdk_total_raw, 2) if bdk_total_raw else 0,
            "meleeHitTypes": {str(k): v for k, v in bdk_melee_hittypes.items()},
            "bloodShieldAbsorbOnMelee": bs_on_melee,
            "bloodShieldAbsorbOnNonMelee": bs_on_non_melee,
            "boneShieldStackEventCount": len(bone_shield_stacks),
            "boneShieldStackSamples": bone_shield_stacks[:5],
            "runicPowerSamples": bdk_rp_samples,
            "otherTeammatesMeleeHits": other_melee_hits,
            "deathStrikeOverlappingDrainCount": bdk_ds_overlap_count,
        },
        "defensiveStanceAudit": {
            "absorbEventCount": len(ds386_absorbs),
            "totalAbsorbAmount": sum(e.get("amount", 0) for e in ds386_absorbs),
            "byExtraAbility": {
                f"{abilities_by_id.get(k, k)}({k})": v for k, v in ds386_by_extra.items()
            },
            "uptimeMs": ds_uptime_ms,
            "uptimePct": round(100.0 * ds_uptime_ms / duration_ms, 2) if duration_ms else 0,
            "intervalCount": len(ds_intervals),
        },
        "auraMasteryAudit": {
            "buffTargets": dict(am_buff_targets),
            "inDamageSnapshotsBySpec": dict(am_in_dmg_snap),
        },
        "blessingOfSacrificeAudit": {
            "casts": bos_casts,
            "buffs": bos_buffs,
            "transferDamage": bos_transfer_dmg,
        },
        "soulcoilAbsorbs": {k: {"count": v["count"], "amount": v["amount"], "byExtra": dict(v["byExtra"])} for k, v in soulcoil_abs.items()},
        "bulwarkAbsorbs": {k: {"count": v["count"], "amount": v["amount"], "byExtra": dict(v["byExtra"])} for k, v in bulwark_abs.items()},
        "keyTimeline": dict(key_timeline),
        "drainToSlamGaps": drain_to_slam_gaps,
    }


def aggregate_cohort(teams: list[dict]) -> dict:
    # Duplicate player check
    seen_players = {}
    duplicates = []
    for t in teams:
        for p in t["party"]:
            key = f"{p['name']}@{p.get('server') or ''}"
            if key in seen_players:
                duplicates.append({"player": key, "spec": p["spec"], "teams": [seen_players[key], t["teamId"]]})
            else:
                seen_players[key] = t["teamId"]

    # Awakening Slam cross-team aggregation
    total_slam_rounds = sum(t["slam"]["castCount"] for t in teams)
    slam_round_times = defaultdict(list)
    slam_max_by_spec = defaultdict(int)
    slam_total_by_spec = defaultdict(int)
    slam_cov_counts = defaultdict(Counter)  # spec -> abilityName -> rounds covered
    slam_relms = defaultdict(list)  # (spec, abilityID) -> [relMs]
    slam_abs_by_spec_spell = defaultdict(lambda: defaultdict(int))
    slam_abs_rounds = defaultdict(lambda: defaultdict(int))
    slam_healer_buffs_by_round = defaultdict(Counter)
    slam_bdk_ds = {"before": {"n": 0, "eff": 0, "oh": 0}, "during": {"n": 0, "eff": 0, "oh": 0}, "after": {"n": 0, "eff": 0, "oh": 0}}
    slam_ng_triggers = 0
    slam_pulse_diff_80_vs_100 = 0

    for t in teams:
        for r in t["slam"]["rounds"]:
            slam_round_times[r["round"]].append({"team": t["teamId"], "castMs": r["castMs"], "firstHitMs": r["firstHitMs"], "timeUntilFightEndMs": r["timeUntilFightEndMs"]})
            if r["pulses80ms"] != r["pulses100ms"]:
                slam_pulse_diff_80_vs_100 += 1
            for hb in r["healerBuffs"]:
                slam_healer_buffs_by_round[r["round"]][hb["name"]] += 1
            for sp, pdata in r["players"].items():
                slam_max_by_spec[sp] = max(slam_max_by_spec[sp], pdata["maxRaw"])
                slam_total_by_spec[sp] += pdata["rawDamage"]
                seen_ab = set()
                for c in pdata["coverage"]:
                    slam_cov_counts[sp][f"{c['name']}({c['abilityID']})"] += 1
                    if c["castRelMs"] is not None:
                        slam_relms[f"{sp}:{c['name']}({c['abilityID']})"].append(c["castRelMs"])
                for ab in pdata["absorbs"]:
                    k = f"{ab['name']}({ab['abilityID']})"
                    slam_abs_by_spec_spell[sp][k] += ab["amount"]
                    seen_ab.add(k)
                for k in seen_ab:
                    slam_abs_rounds[sp][k] += 1
                if sp == "Elemental":
                    for nh in pdata["notableHeals"]:
                        if nh["abilityID"] == 31616:
                            slam_ng_triggers += 1
            for ph in ("before", "during", "after"):
                for ds in r["bdkDeathStrike"][ph]:
                    slam_bdk_ds[ph]["n"] += 1
                    slam_bdk_ds[ph]["eff"] += ds["amount"]
                    slam_bdk_ds[ph]["oh"] += ds["overheal"]

    for ph in ("before", "during", "after"):
        d = slam_bdk_ds[ph]
        tot = d["eff"] + d["oh"]
        d["effM"] = fmt_m(d["eff"])
        d["ohM"] = fmt_m(d["oh"])
        d["effPct"] = round(100.0 * d["eff"] / tot, 1) if tot else None

    # Drain Fluids cross-team aggregation
    total_drain_rounds = sum(t["drain"]["castCount"] for t in teams)
    drain_rounds_hit_by_spec = Counter()
    drain_total_by_spec = Counter()
    drain_max_by_spec = Counter()
    drain_cov_counts = defaultdict(Counter)
    drain_relms = defaultdict(list)
    drain_abs_by_spec_spell = defaultdict(lambda: defaultdict(int))
    drain_pulse_diff_80_vs_100 = 0
    drain_unmatched_total = sum(len(t["drain"]["unmatchedHits"]) for t in teams)
    drain_spell_breakdown = Counter()

    for t in teams:
        for r in t["drain"]["rounds"]:
            if r["pulses80ms"] != r["pulses100ms"]:
                drain_pulse_diff_80_vs_100 += 1
            for sp_id, cnt in r["hitBySpell"].items():
                drain_spell_breakdown[sp_id] += cnt
            for sp, pdata in r["players"].items():
                drain_rounds_hit_by_spec[sp] += 1
                drain_total_by_spec[sp] += pdata["rawDamage"]
                drain_max_by_spec[sp] = max(drain_max_by_spec[sp], pdata["maxRaw"])
                for c in pdata["coverage"]:
                    drain_cov_counts[sp][f"{c['name']}({c['abilityID']})"] += 1
                    if c["castRelMs"] is not None:
                        drain_relms[f"{sp}:{c['name']}({c['abilityID']})"].append(c["castRelMs"])
                for ab in pdata["absorbs"]:
                    k = f"{ab['name']}({ab['abilityID']})"
                    drain_abs_by_spec_spell[sp][k] += ab["amount"]

    # Burn Corruption cross-team aggregation
    total_burn_rounds = sum(t["burn"]["castCount"] for t in teams)
    burn_rounds_hit_by_spec = Counter()
    burn_max_by_spec = Counter()
    burn_total_by_spec = Counter()
    burn_cov_counts = defaultdict(Counter)
    burn_relms = defaultdict(list)
    burn_abs_by_spec_spell = defaultdict(lambda: defaultdict(int))

    for t in teams:
        for r in t["burn"]["rounds"]:
            for sp, pdata in r["players"].items():
                burn_rounds_hit_by_spec[sp] += 1
                burn_total_by_spec[sp] += pdata["rawDamage"]
                burn_max_by_spec[sp] = max(burn_max_by_spec[sp], pdata["maxRaw"])
                for c in pdata["coverage"]:
                    burn_cov_counts[sp][f"{c['name']}({c['abilityID']})"] += 1
                    if c["castRelMs"] is not None:
                        burn_relms[f"{sp}:{c['name']}({c['abilityID']})"].append(c["castRelMs"])
                for ab in pdata["absorbs"]:
                    k = f"{ab['name']}({ab['abilityID']})"
                    burn_abs_by_spec_spell[sp][k] += ab["amount"]

    # Interrupt casts totals across 5 Mchimba fights
    int_totals = Counter()
    wd_begins_per_team = {}
    wd_casts_per_team = {}
    wd_hits_per_team = {}
    for t in teams:
        tid = t["teamId"]
        wd_begins_per_team[tid] = t["wretchedDischarge"]["begincastCount"]
        wd_casts_per_team[tid] = t["wretchedDischarge"]["castCount"]
        wd_hits_per_team[tid] = t["wretchedDischarge"]["hitCount"]
        for k, v in t["wretchedDischarge"]["interruptCasts"].items():
            int_totals[k] += len(v)

    # Command Constructs summary across 5 fights
    cmd_per_team = {
        t["teamId"]: {
            "casts": len(t["commandConstructs"]["rounds"]),
            "hits": t["commandConstructs"]["hitCount"],
            "totalRawDamage": sum(r["totalRawDamage"] for r in t["commandConstructs"]["rounds"]),
            "maxSingleRaw": max((r["maxSingleRaw"] for r in t["commandConstructs"]["rounds"]), default=0),
            "castTimesMs": [r["castMs"] for r in t["commandConstructs"]["rounds"]],
        }
        for t in teams
    }

    # Burning Ground summary across 5 fights
    bg_per_team = {
        t["teamId"]: {
            "hits": t["burningGround"]["hitCount"],
            "totalRawDamage": t["burningGround"]["totalRawDamage"],
        }
        for t in teams
    }

    # BDK melee totals on Mchimba
    bdk_m_count = sum(t["bdkAudit"]["meleeCount"] for t in teams)
    bdk_m_raw = sum(t["bdkAudit"]["meleeRaw"] for t in teams)
    bdk_nm_raw = sum(t["bdkAudit"]["nonMeleeRaw"] for t in teams)
    bdk_tot_raw = bdk_m_raw + bdk_nm_raw

    # Compute cast intervals on Mchimba for key CDs
    cd_intervals = defaultdict(list)
    for t in teams:
        for k, evs in t["keyTimeline"].items():
            ts_list = sorted(e["tsMs"] for e in evs)
            for a, b in zip(ts_list, ts_list[1:]):
                cd_intervals[k].append(b - a)
    cd_interval_stats = {}
    for k, vals in sorted(cd_intervals.items()):
        cd_interval_stats[k] = {
            "n": len(vals),
            "minSec": round(min(vals) / 1000.0, 2),
            "medianSec": round(median(vals) / 1000.0, 2),
            "maxSec": round(max(vals) / 1000.0, 2),
            "allSec": [round(v / 1000.0, 1) for v in sorted(vals)],
        }

    # Summarize relMs stats
    def summarize_rel(d):
        out = {}
        for k, vals in sorted(d.items()):
            out[k] = {
                "n": len(vals),
                "minMs": min(vals),
                "medianMs": round(median(vals), 1),
                "maxMs": max(vals),
                "values": sorted(vals),
            }
        return out

    # Aura Mastery mitigation comparison on Awakening Slam (no personal DR)
    am_mitigation = {}
    for sp in ("Elemental", "Blood", "Arms", "Subtlety", "Holy"):
        am_vals, no_am_vals = [], []
        for t in teams:
            for r in t["slam"]["rounds"]:
                has_am = any(h["abilityID"] == 31821 for h in r["healerBuffs"])
                pd = r["players"].get(sp)
                if not pd:
                    continue
                hd = pd["hitDetails"][0]
                pers = [c["abilityID"] for c in pd["coverage"] if c["abilityID"] in {108271, 145629, 118038, 386208, 498, 48792, 49039, 55233}]
                if pers or not hd["unmitigated"]:
                    continue
                pct = round(100.0 * hd["mitigated"] / hd["unmitigated"], 2)
                (am_vals if has_am else no_am_vals).append({"team": t["teamId"], "round": r["round"], "mitPct": pct, "raw": hd["raw"], "ref": hd["ref"]})
        am_mitigation[sp] = {
            "withAuraMastery": {"n": len(am_vals), "avgMitPct": round(sum(x["mitPct"] for x in am_vals) / len(am_vals), 2) if am_vals else None, "rounds": am_vals},
            "withoutAuraMastery": {"n": len(no_am_vals), "avgMitPct": round(sum(x["mitPct"] for x in no_am_vals) / len(no_am_vals), 2) if no_am_vals else None},
        }

    # Entomb target summary
    entomb_targets = Counter()
    for t in teams:
        for r in t["entomb"]["rounds"]:
            entomb_targets[r["rawTargetSpec"] or "Unknown"] += 1

    # 1-tick Drain Fluids summary
    one_tick_drains = []
    for t in teams:
        for x in t["drain"]["oneTickAnalysis"]:
            one_tick_drains.append({"team": t["teamId"], **x})

    return {
        "duplicatePlayers": duplicates,
        "durationsSec": {t["teamId"]: t["durationSec"] for t in teams},
        "entombTargetSummary": dict(entomb_targets),
        "auraMasterySlamMitigationProof": am_mitigation,
        "oneTickDrainAnalysis": one_tick_drains,
        "slam": {
            "totalRounds": total_slam_rounds,
            "roundsPerTeam": {t["teamId"]: t["slam"]["castCount"] for t in teams},
            "roundTimes": {str(k): v for k, v in sorted(slam_round_times.items())},
            "maxSingleRawBySpec": dict(slam_max_by_spec),
            "totalRawBySpecM": {k: fmt_m(v) for k, v in slam_total_by_spec.items()},
            "coverageBySpec": {k: dict(v) for k, v in slam_cov_counts.items()},
            "castRelMsStats": summarize_rel(slam_relms),
            "absorbsBySpecM": {sp: {k: fmt_m(v) for k, v in d.items()} for sp, d in slam_abs_by_spec_spell.items()},
            "absorbRoundsBySpec": {sp: dict(d) for sp, d in slam_abs_rounds.items()},
            "healerBuffsByRound": {str(k): dict(v) for k, v in sorted(slam_healer_buffs_by_round.items())},
            "bdkDeathStrike": slam_bdk_ds,
            "elementalNaturesGuardianTriggers": slam_ng_triggers,
            "pulseDiff80vs100Rounds": slam_pulse_diff_80_vs_100,
        },
        "drain": {
            "totalRounds": total_drain_rounds,
            "roundsPerTeam": {t["teamId"]: t["drain"]["castCount"] for t in teams},
            "roundsHitBySpec": dict(drain_rounds_hit_by_spec),
            "totalRawBySpecM": {k: fmt_m(v) for k, v in drain_total_by_spec.items()},
            "maxSingleRawBySpec": dict(drain_max_by_spec),
            "coverageBySpec": {k: dict(v) for k, v in drain_cov_counts.items()},
            "castRelMsStats": summarize_rel(drain_relms),
            "absorbsBySpecM": {sp: {k: fmt_m(v) for k, v in d.items()} for sp, d in drain_abs_by_spec_spell.items()},
            "hitSpellBreakdown": dict(drain_spell_breakdown),
            "pulseDiff80vs100Rounds": drain_pulse_diff_80_vs_100,
            "unmatchedHitsTotal": drain_unmatched_total,
        },
        "burn": {
            "totalRounds": total_burn_rounds,
            "roundsPerTeam": {t["teamId"]: t["burn"]["castCount"] for t in teams},
            "roundsHitBySpec": dict(burn_rounds_hit_by_spec),
            "totalRawBySpecM": {k: fmt_m(v) for k, v in burn_total_by_spec.items()},
            "maxSingleRawBySpec": dict(burn_max_by_spec),
            "coverageBySpec": {k: dict(v) for k, v in burn_cov_counts.items()},
            "castRelMsStats": summarize_rel(burn_relms),
            "absorbsBySpecM": {sp: {k: fmt_m(v) for k, v in d.items()} for sp, d in burn_abs_by_spec_spell.items()},
        },
        "wretchedDischarge": {
            "begincastsPerTeam": wd_begins_per_team,
            "castsPerTeam": wd_casts_per_team,
            "hitsPerTeam": wd_hits_per_team,
            "interruptCastTotals": dict(int_totals),
        },
        "commandConstructs": cmd_per_team,
        "burningGround": bg_per_team,
        "bdkMeleeOnMchimba": {
            "meleeCount": bdk_m_count,
            "meleeRawM": fmt_m(bdk_m_raw),
            "nonMeleeRawM": fmt_m(bdk_nm_raw),
            "totalRawM": fmt_m(bdk_tot_raw),
            "meleeSharePct": round(100.0 * bdk_m_raw / bdk_tot_raw, 2) if bdk_tot_raw else 0,
            "bloodShieldAbsorbOnMeleeM": fmt_m(sum(t["bdkAudit"]["bloodShieldAbsorbOnMelee"] for t in teams)),
            "bloodShieldAbsorbOnNonMeleeM": fmt_m(sum(t["bdkAudit"]["bloodShieldAbsorbOnNonMelee"] for t in teams)),
        },
        "cdIntervalsWithinMchimba": cd_interval_stats,
    }


def main():
    samples = load_json(SAMPLES_PATH)
    teams = [analyze_team(s) for s in samples]
    agg = aggregate_cohort(teams)
    output = {
        "encounterId": ENCOUNTER_ID,
        "bossName": "Mchimba the Embalmer",
        "sampleCount": len(teams),
        "cohortAggregate": agg,
        "teams": teams,
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    OUT_STATS.write_text(json.dumps(output, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote {OUT_STATS} ({OUT_STATS.stat().st_size:,} bytes)")
    print("Durations:", agg["durationsSec"])
    print("Slam rounds:", agg["slam"]["roundsPerTeam"], "total:", agg["slam"]["totalRounds"])
    print("Drain rounds:", agg["drain"]["roundsPerTeam"], "total:", agg["drain"]["totalRounds"], "unmatched:", agg["drain"]["unmatchedHitsTotal"])
    print("Burn rounds:", agg["burn"]["roundsPerTeam"], "total:", agg["burn"]["totalRounds"])
    print("Command Constructs:", agg["commandConstructs"])
    print("Burning Ground:", agg["burningGround"])
    print("Wretched Discharge:", agg["wretchedDischarge"])
    print("BDK Melee on Mchimba:", agg["bdkMeleeOnMchimba"])
    print("BDK DS on Slam:", agg["slam"]["bdkDeathStrike"])
    print("Pulse diffs 80vs100 (Slam/Drain):", agg["slam"]["pulseDiff80vs100Rounds"], agg["drain"]["pulseDiff80vs100Rounds"])


if __name__ == "__main__":
    main()
