#!/usr/bin/env python3
"""Independent WCL raw-log auditor for Boss 3: The Council of Tribes (Encounter ID 2140).

Reads raw WCL JSON cache files directly (paths resolved from phase14/samples.json)
without importing or calling battle_analysis, phase13, or phase14 computation modules.
Persists all independently verified statistics and exact raw event references into
results/phase15/audit/council/computed-stats.json.
"""

from collections import Counter, defaultdict
import json
import math
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[4]
SAMPLES_PATH = ROOT / "phase14" / "samples.json"
OUT_DIR = Path(__file__).resolve().parent
OUT_JSON = OUT_DIR / "computed-stats.json"

ENCOUNTER_ID = 2140

# Known Council NPC game IDs (verified dynamically against masterData + pull enemyNPCs)
COUNCIL_NPCS = {
    269811: "Kula the Butcher",
    269808: "Aka'ali the Conqueror",
    269810: "Zanazal the Wise",
    135764: "Explosive Totem",
    135765: "Torrent Totem",
    135761: "Thundering Totem",
    135759: "Earth Totem",
}

KEY_SPELLS = {
    # Boss spells
    266231: "Severing Axe",
    266206: "Whirling Axes",
    266191: "Whirling Axes (missile/proj)",
    266237: "Debilitating Backhand",
    267494: "Barrel Through (telegraph/cast)",
    266951: "Barrel Through (charge/impact)",
    1310761: "Barrel Through (damage)",
    1305810: "Arc Lightning",
    267273: "Poison Nova",
    267060: "Call of the Elements",
    267077: "Explode (Explosive Totem)",
    267105: "Torrent (Torrent Totem)",
    267257: "Disruption (Thundering Totem)",
    # Friendly defensives / externals / utility
    1022: "Blessing of Protection",
    642: "Divine Shield",
    6940: "Blessing of Sacrifice",
    432459: "Holy Bulwark (cast)",
    432496: "Holy Bulwark (buff)",
    432607: "Holy Bulwark (absorb)",
    31884: "Avenging Wrath",
    31821: "Aura Mastery",
    633: "Lay on Hands",
    498: "Divine Protection",
    1291894: "Soulcoil Barrier (cast)",
    1307578: "Soulcoil Barrier (buff/absorb)",
    1254339: "Unstable Felheart Crystal (cast)",
    1255200: "Unstable Felheart Crystal (buff/absorb)",
    51052: "Anti-Magic Zone (cast)",
    145629: "Anti-Magic Zone (buff)",
    97462: "Rallying Cry (cast)",
    97463: "Rallying Cry (buff)",
    386208: "Defensive Stance",
    118038: "Die by the Sword",
    23920: "Spell Reflection",
    202168: "Impending Victory (cast)",
    202166: "Impending Victory (heal)",
    202147: "Second Wind (202147)",
    458245: "Second Wind (458245)",
    1966: "Feint",
    31224: "Cloak of Shadows",
    5277: "Evasion",
    185311: "Crimson Vial",
    1856: "Vanish",
    108271: "Astral Shift",
    198103: "Earth Elemental",
    381755: "Primordial Bond",
    31616: "Nature's Guardian",
    8004: "Healing Surge",
    383013: "Poison Cleansing Totem",
    51886: "Cleanse Spirit",
    370: "Purge",
    108270: "Stone Bulwark Totem",
    55233: "Vampiric Blood",
    49028: "Dancing Rune Weapon (cast)",
    81256: "Dancing Rune Weapon (buff)",
    48707: "Anti-Magic Shell",
    48792: "Icebound Fortitude",
    49039: "Lichborne",
    48743: "Death Pact",
    49998: "Death Strike (cast)",
    45470: "Death Strike (heal)",
    77535: "Blood Shield",
    391527: "Umbilicus Eternus",
    195181: "Bone Shield",
    434034: "Sanguine Ground",
    206967: "Will of the Necropolis",
    116888: "Shroud of Purgatory",
    114556: "Purgatory (talent)",
    48265: "Death's Advance",
    61999: "Raise Ally",
    1295247: "Health Potion",
    # Interrupts
    6552: "Pummel",
    47528: "Mind Freeze",
    57994: "Wind Shear",
    1766: "Kick",
    96231: "Rebuke",
    # Utility / CC / Mobility
    6544: "Heroic Leap",
    107570: "Storm Bolt",
    46968: "Shockwave",
    49576: "Death Grip",
    108199: "Gorefiend's Grasp",
    207167: "Blinding Sleet",
    2645: "Ghost Wolf",
    79206: "Spiritwalker's Grace",
    192063: "Gust of Wind",
    58875: "Spirit Walk",
    192058: "Capacitor Totem",
    51490: "Thunderstorm",
    51485: "Earthgrab Totem",
    192077: "Wind Rush Totem",
    36554: "Shadowstep",
    2983: "Sprint",
    408: "Kidney Shot",
    1833: "Cheap Shot",
    4987: "Cleanse",
    213644: "Cleanse Toxins",
}

INTERRUPT_SPELLS = {6552, 47528, 57994, 1766, 96231}


def load_json(path: Path):
    return json.loads(path.read_bytes())


def load_raw_pull(sample_dir: Path, report_code: str, fight_id: int):
    """Load all raw WCL JSON files for a pull and attach exact rawEventRef strings."""
    fights_doc = load_json(sample_dir / "fights.json")
    master_doc = load_json(sample_dir / "master-data.json")
    report_f = fights_doc["data"]["reportData"]["report"]
    report_m = master_doc["data"]["reportData"]["report"]
    master = report_m["masterData"]

    fight = next(f for f in report_f["fights"] if f["id"] == fight_id)
    pull = next(p for p in fight["dungeonPulls"] if p["encounterID"] == ENCOUNTER_ID)
    pull_id = pull["id"]

    streams = {}
    pagination = {}
    for stem in ("casts-enemies", "casts-friendlies", "damage-taken", "buffs", "healing"):
        pages = sorted(sample_dir.glob(f"{stem}-*.json"), key=lambda p: int(p.stem.rsplit("-", 1)[1]))
        rows = []
        page_meta = []
        for page in pages:
            doc = load_json(page)
            ev_obj = doc["data"]["reportData"]["report"]["events"]
            data = ev_obj["data"]
            nxt = ev_obj.get("nextPageTimestamp")
            page_meta.append({"file": page.name, "count": len(data), "nextPageTimestamp": nxt})
            for idx, ev in enumerate(data):
                rec = dict(ev)
                rec["_ref"] = f"{report_code}/{fight_id}/{pull_id}/{page.name}#/data/reportData/report/events/data/{idx}"
                rows.append(rec)
        streams[stem] = rows
        pagination[stem] = {
            "pages": len(pages),
            "totalEvents": len(rows),
            "complete": bool(page_meta) and page_meta[-1]["nextPageTimestamp"] is None,
            "pageDetails": page_meta,
        }

    return fight, pull, master, streams, pagination


def build_buff_intervals(buff_events, party_ids):
    """Reconstruct buff intervals for party targets from raw buffs events."""
    current = {}
    intervals = []
    for ev in buff_events:
        tid = ev.get("targetID")
        if tid not in party_ids:
            continue
        etype = ev.get("type")
        if etype not in {"applybuff", "refreshbuff", "removebuff", "applybuffstack", "removebuffstack"}:
            continue
        key = (ev.get("sourceID"), tid, ev.get("abilityGameID"))
        iv = current.get(key)
        if iv is None:
            iv = {
                "sourceID": key[0],
                "targetID": key[1],
                "abilityID": key[2],
                "start": ev["timestamp"] if etype == "applybuff" else None,
                "end": None,
                "startRef": ev["_ref"],
                "endRef": None,
                "stackHistory": [],
            }
            intervals.append(iv)
            current[key] = iv
        if "stack" in ev:
            iv["stackHistory"].append({"ts": ev["timestamp"], "type": etype, "stack": ev["stack"], "ref": ev["_ref"]})
        if etype == "removebuff":
            iv["end"] = ev["timestamp"]
            iv["endRef"] = ev["_ref"]
            del current[key]
    return intervals


def active_buffs_at(intervals, target_id, ts, hit_buffs_str=""):
    """Return dict of abilityID -> info for buffs active on target_id at timestamp ts."""
    tokens = set(hit_buffs_str.split(".")) if hit_buffs_str else set()
    active = {}
    for iv in intervals:
        if iv["targetID"] != target_id:
            continue
        s, e = iv["start"], iv["end"]
        in_iv = (s is None or ts >= s) and (e is None or ts <= e)
        if not in_iv:
            continue
        aid = iv["abilityID"]
        in_snap = str(aid) in tokens
        active[aid] = {
            "sourceID": iv["sourceID"],
            "start": s,
            "end": e,
            "inSnapshot": in_snap,
            "startRef": iv["startRef"],
        }
    return active


def build_position_index(streams, party_ids):
    """Collect all (timestamp, x, y, hitPoints, maxHitPoints, classResources) per player."""
    pos = defaultdict(list)
    for stem in ("damage-taken", "healing", "casts-friendlies"):
        for ev in streams[stem]:
            # In WCL, x/y on damage-taken and healing typically belong to targetID (when friendly)
            # Check both targetID and sourceID carefully: in damage-taken/healing, WCL attaches resource/position to targetID.
            tid = ev.get("targetID")
            if tid in party_ids and "x" in ev and "y" in ev:
                pos[tid].append((ev["timestamp"], ev["x"], ev["y"], ev.get("hitPoints"), ev.get("maxHitPoints"), ev["_ref"]))
    for tid in pos:
        pos[tid].sort(key=lambda r: r[0])
    return pos


def nearest_pos(pos_list, ts, max_delta_ms=3000):
    """Binary search nearest position record within max_delta_ms."""
    if not pos_list:
        return None
    lo, hi = 0, len(pos_list) - 1
    while lo < hi:
        mid = (lo + hi) // 2
        if pos_list[mid][0] < ts:
            lo = mid + 1
        else:
            hi = mid
    best = None
    for idx in (lo - 1, lo, lo + 1):
        if 0 <= idx < len(pos_list):
            rec = pos_list[idx]
            d = abs(rec[0] - ts)
            if d <= max_delta_ms and (best is None or d < best[0]):
                best = (d, rec)
    if best is None:
        return None
    d, rec = best
    return {"deltaMs": rec[0] - ts, "absDeltaMs": d, "x": rec[1], "y": rec[2], "hp": rec[3], "maxHp": rec[4], "ref": rec[5]}


def analyze_team(sample):
    team_id = sample["id"]
    code = sample["code"]
    fight_id = sample["fight"]
    sample_dir = ROOT / sample["pulls"][str(ENCOUNTER_ID)]

    fight, pull, master, streams, pagination = load_raw_pull(sample_dir, code, fight_id)
    start = pull["startTime"]
    end = pull["endTime"]
    duration_ms = end - start

    abilities = {a["gameID"]: a["name"] for a in master["abilities"]}
    actors = {a["id"]: a for a in master["actors"]}

    party = {}
    spec_to_aid = {}
    for aid, spec in zip(fight["friendlyPlayers"], fight["friendlySpecs"]):
        a = actors[aid]
        party[aid] = {
            "id": aid,
            "name": a["name"],
            "server": a.get("server"),
            "class": a.get("subType"),
            "spec": spec,
        }
        spec_to_aid[spec] = aid
    party_ids = set(party.keys())

    # Enemy actors in pull + master
    enemy_actors = {}
    for npc in pull.get("enemyNPCs", []):
        aid = npc["id"]
        gid = npc["gameID"]
        enemy_actors[aid] = {
            "id": aid,
            "gameID": gid,
            "name": actors.get(aid, {}).get("name", COUNCIL_NPCS.get(gid, f"NPC_{gid}")),
            "instanceCount": npc.get("instanceCount"),
        }
    for aid, a in actors.items():
        if a.get("type") == "NPC" and aid not in enemy_actors:
            enemy_actors[aid] = {
                "id": aid,
                "gameID": a.get("gameID"),
                "name": a.get("name"),
            }

    # Check event types present in each stream
    stream_event_types = {
        stem: dict(Counter(ev.get("type") for ev in rows))
        for stem, rows in streams.items()
    }

    # All enemy casts and enemy damage catalog
    enemy_casts_catalog = defaultdict(lambda: {"begincast": 0, "cast": 0, "firstMs": None, "lastMs": None, "sampleRefs": []})
    for ev in streams["casts-enemies"]:
        et = ev.get("type")
        if et not in {"begincast", "cast"}:
            continue
        sid = ev.get("sourceID")
        gid = enemy_actors.get(sid, {}).get("gameID", sid)
        sname = enemy_actors.get(sid, {}).get("name", str(sid))
        ab = ev.get("abilityGameID")
        abname = abilities.get(ab, KEY_SPELLS.get(ab, str(ab)))
        k = f"{gid}|{sname}|{ab}|{abname}"
        rec = enemy_casts_catalog[k]
        rec[et] += 1
        rel = ev["timestamp"] - start
        if rec["firstMs"] is None or rel < rec["firstMs"]:
            rec["firstMs"] = rel
        if rec["lastMs"] is None or rel > rec["lastMs"]:
            rec["lastMs"] = rel
        if len(rec["sampleRefs"]) < 3:
            rec["sampleRefs"].append(ev["_ref"])

    enemy_dmg_catalog = defaultdict(lambda: {
        "hits": 0, "totalAmount": 0, "totalAbsorbed": 0, "totalRaw": 0, "maxRaw": 0,
        "firstMs": None, "lastMs": None, "bySpec": Counter(), "hitTypes": Counter(), "sampleRefs": []
    })
    for ev in streams["damage-taken"]:
        if ev.get("type") != "damage":
            continue
        tid = ev.get("targetID")
        if tid not in party_ids:
            continue
        sid = ev.get("sourceID")
        gid = enemy_actors.get(sid, {}).get("gameID", sid)
        sname = enemy_actors.get(sid, {}).get("name", "Environment" if sid == -1 else str(sid))
        ab = ev.get("abilityGameID")
        abname = abilities.get(ab, KEY_SPELLS.get(ab, str(ab)))
        k = f"{gid}|{sname}|{ab}|{abname}"
        rec = enemy_dmg_catalog[k]
        amt = ev.get("amount", 0)
        absb = ev.get("absorbed", 0)
        raw = amt + absb
        rec["hits"] += 1
        rec["totalAmount"] += amt
        rec["totalAbsorbed"] += absb
        rec["totalRaw"] += raw
        if raw > rec["maxRaw"]:
            rec["maxRaw"] = raw
        rel = ev["timestamp"] - start
        if rec["firstMs"] is None or rel < rec["firstMs"]:
            rec["firstMs"] = rel
        if rec["lastMs"] is None or rel > rec["lastMs"]:
            rec["lastMs"] = rel
        rec["bySpec"][party[tid]["spec"]] += 1
        rec["hitTypes"][str(ev.get("hitType"))] += 1
        if len(rec["sampleRefs"]) < 3:
            rec["sampleRefs"].append(ev["_ref"])

    # Convert Counters in enemy_dmg_catalog
    enemy_dmg_summary = {}
    for k, v in sorted(enemy_dmg_catalog.items()):
        enemy_dmg_summary[k] = {
            **v,
            "bySpec": dict(v["bySpec"]),
            "hitTypes": dict(v["hitTypes"]),
        }

    # Phase transitions: track melee & active casts per boss NPC (269811 Kula, 269808 Aka'ali, 269810 Zanazal)
    boss_activity = {}
    for gid, bname in [(269811, "Kula the Butcher"), (269808, "Aka'ali the Conqueror"), (269810, "Zanazal the Wise")]:
        aids = {aid for aid, info in enemy_actors.items() if info["gameID"] == gid}
        melee = [ev for ev in streams["damage-taken"] if ev.get("type") == "damage" and ev.get("sourceID") in aids and ev.get("abilityGameID") == 1]
        casts = [ev for ev in streams["casts-enemies"] if ev.get("sourceID") in aids and ev.get("type") in {"begincast", "cast"}]
        # Distinguish active-boss spells vs ghost spells
        # Kula: Severing Axe (266231) is active only; Whirling Axes (266206) can be ghost too.
        # Aka'ali: Debilitating Backhand (266237) is active only; Barrel Through (267494) is both active and ghost.
        # Zanazal: Poison Nova (267273), Arc Lightning (1305810), Call of the Elements (267060)
        boss_activity[bname] = {
            "gameID": gid,
            "actorIDs": sorted(aids),
            "meleeCount": len(melee),
            "firstMeleeMs": (melee[0]["timestamp"] - start) if melee else None,
            "lastMeleeMs": (melee[-1]["timestamp"] - start) if melee else None,
            "firstCastMs": (casts[0]["timestamp"] - start) if casts else None,
            "lastCastMs": (casts[-1]["timestamp"] - start) if casts else None,
            "castTypes": dict(Counter(ev["abilityGameID"] for ev in casts if ev["type"] == "cast")),
        }

    # Buff intervals and position index
    intervals = build_buff_intervals(streams["buffs"], party_ids)
    pos_index = build_position_index(streams, party_ids)

    # Friendly casts index
    friendly_casts = [ev for ev in streams["casts-friendlies"] if ev.get("type") == "cast" and ev.get("sourceID") in party_ids]

    # Index absorbs by (targetID, attackerID, extraAbilityGameID)
    absorbs_all = [ev for ev in streams["healing"] if ev.get("type") == "absorbed" and ev.get("targetID") in party_ids]

    def match_absorbs(hit, tol=100):
        res = []
        for ab in absorbs_all:
            if (
                ab.get("targetID") == hit["targetID"]
                and ab.get("attackerID") == hit["sourceID"]
                and ab.get("extraAbilityGameID") == hit["abilityGameID"]
                and abs(ab["timestamp"] - hit["timestamp"]) <= tol
            ):
                res.append({
                    "abilityID": ab["abilityGameID"],
                    "abilityName": abilities.get(ab["abilityGameID"], KEY_SPELLS.get(ab["abilityGameID"], str(ab["abilityGameID"]))),
                    "sourceID": ab["sourceID"],
                    "sourceSpec": party[ab["sourceID"]]["spec"] if ab["sourceID"] in party else str(ab["sourceID"]),
                    "amount": ab.get("amount", 0),
                    "deltaMs": ab["timestamp"] - hit["timestamp"],
                    "ref": ab["_ref"],
                })
        return res

    # ============================================================
    # 1. BARREL THROUGH (267494 cast -> 1310761 / 266951 damage)
    # ============================================================
    aka_aids = {aid for aid, info in enemy_actors.items() if info["gameID"] == 269808}
    barrel_begincasts = [ev for ev in streams["casts-enemies"] if ev.get("sourceID") in aka_aids and ev.get("type") == "begincast" and ev.get("abilityGameID") in {267494, 266951}]
    barrel_casts_267494 = [ev for ev in streams["casts-enemies"] if ev.get("sourceID") in aka_aids and ev.get("type") == "cast" and ev.get("abilityGameID") == 267494]
    barrel_casts_266951 = [ev for ev in streams["casts-enemies"] if ev.get("sourceID") in aka_aids and ev.get("type") == "cast" and ev.get("abilityGameID") == 266951]
    barrel_hits_all = [ev for ev in streams["damage-taken"] if ev.get("type") == "damage" and ev.get("sourceID") in aka_aids and ev.get("abilityGameID") in {1310761, 266951} and ev.get("targetID") in party_ids]

    # Also check BoP (1022) and Divine Shield (642) casts across the ENTIRE fight
    bop_casts = [
        {
            "castMs": ev["timestamp"] - start,
            "sourceSpec": party[ev["sourceID"]]["spec"],
            "targetID": ev.get("targetID"),
            "targetSpec": party[ev["targetID"]]["spec"] if ev.get("targetID") in party else None,
            "ref": ev["_ref"],
        }
        for ev in friendly_casts if ev.get("abilityGameID") == 1022
    ]
    ds_casts = [
        {
            "castMs": ev["timestamp"] - start,
            "sourceSpec": party[ev["sourceID"]]["spec"],
            "targetID": ev.get("targetID"),
            "targetSpec": party[ev["targetID"]]["spec"] if ev.get("targetID") in party else None,
            "ref": ev["_ref"],
        }
        for ev in friendly_casts if ev.get("abilityGameID") == 642
    ]

    # Check BoP and DS buff intervals
    bop_ivs = [
        {
            "targetID": iv["targetID"],
            "targetSpec": party[iv["targetID"]]["spec"],
            "startMs": (iv["start"] - start) if iv["start"] else None,
            "endMs": (iv["end"] - start) if iv["end"] else None,
            "startRef": iv["startRef"],
            "endRef": iv["endRef"],
        }
        for iv in intervals if iv["abilityID"] == 1022
    ]
    ds_ivs = [
        {
            "targetID": iv["targetID"],
            "targetSpec": party[iv["targetID"]]["spec"],
            "startMs": (iv["start"] - start) if iv["start"] else None,
            "endMs": (iv["end"] - start) if iv["end"] else None,
            "startRef": iv["startRef"],
            "endRef": iv["endRef"],
        }
        for iv in intervals if iv["abilityID"] == 642
    ]

    barrel_rounds = []
    matched_barrel_refs = set()
    p2_last_melee = boss_activity["Aka'ali the Conqueror"]["lastMeleeMs"]
    for idx, c in enumerate(barrel_casts_267494, 1):
        cts = c["timestamp"]
        rel = cts - start
        # Match hits in [-50, +10000] ms
        rhits = [h for h in barrel_hits_all if -50 <= h["timestamp"] - cts <= 10000]
        for h in rhits:
            matched_barrel_refs.add(h["_ref"])
        # Match 266951 casts in [-50, +10000] ms
        rc266951 = [
            {
                "castMs": x["timestamp"] - start,
                "deltaFrom267494Ms": x["timestamp"] - cts,
                "targetID": x.get("targetID"),
                "targetSpec": party[x["targetID"]]["spec"] if x.get("targetID") in party else None,
                "ref": x["_ref"],
            }
            for x in barrel_casts_266951 if -50 <= x["timestamp"] - cts <= 10000
        ]
        # Nearby BoP / DS / AMZ / Rally / Soulcoil / AW / AM / Feint / Cloak / Astral / DefStance / DBTS / EarthEle casts within [-8000, +8000]
        nearby_cds = []
        watch_cd_ids = {1022, 642, 51052, 97462, 1291894, 31884, 31821, 6940, 432459, 633, 1966, 31224, 5277, 108271, 198103, 386208, 118038, 55233, 49028, 48707, 48792, 49039}
        for fc in friendly_casts:
            if fc["abilityGameID"] in watch_cd_ids and -8000 <= fc["timestamp"] - cts <= 8000:
                nearby_cds.append({
                    "spec": party[fc["sourceID"]]["spec"],
                    "abilityID": fc["abilityGameID"],
                    "name": KEY_SPELLS.get(fc["abilityGameID"], abilities.get(fc["abilityGameID"])),
                    "castMs": fc["timestamp"] - start,
                    "deltaFromCastMs": fc["timestamp"] - cts,
                    "targetSpec": party[fc["targetID"]]["spec"] if fc.get("targetID") in party else None,
                    "ref": fc["_ref"],
                })

        # Determine active BoP / DS during cast..cast+6000
        active_immunities = []
        for iv in intervals:
            if iv["abilityID"] in {1022, 642}:
                s = iv["start"] if iv["start"] is not None else start
                e = iv["end"] if iv["end"] is not None else end
                if s <= cts + 7000 and e >= cts - 500:
                    active_immunities.append({
                        "abilityID": iv["abilityID"],
                        "name": KEY_SPELLS[iv["abilityID"]],
                        "targetSpec": party[iv["targetID"]]["spec"],
                        "startMs": s - start,
                        "endMs": e - start,
                        "ref": iv["startRef"],
                    })

        hit_details = []
        for h in rhits:
            tid = h["targetID"]
            ab_list = match_absorbs(h)
            act_b = active_buffs_at(intervals, tid, h["timestamp"], h.get("buffs", ""))
            key_act = {
                KEY_SPELLS.get(aid, str(aid)): {
                    "id": aid, "startMs": (info["start"] - start) if info["start"] else None, "inSnapshot": info["inSnapshot"]
                }
                for aid, info in act_b.items()
                if aid in {1022, 642, 6940, 432496, 1307578, 145629, 97463, 386208, 118038, 1966, 31224, 5277, 108271, 381755, 55233, 81256, 48707, 48792, 49039, 77535, 195181, 434034, 498, 31821, 31884}
            }
            hit_details.append({
                "spec": party[tid]["spec"],
                "hitMs": h["timestamp"] - start,
                "deltaFromCastMs": h["timestamp"] - cts,
                "abilityID": h["abilityGameID"],
                "hitType": h.get("hitType"),
                "amount": h.get("amount", 0),
                "absorbed": h.get("absorbed", 0),
                "raw": h.get("amount", 0) + h.get("absorbed", 0),
                "mitigated": h.get("mitigated", 0),
                "unmitigatedAmount": h.get("unmitigatedAmount"),
                "overkill": h.get("overkill", 0),
                "hp": h.get("hitPoints"),
                "maxHp": h.get("maxHitPoints"),
                "absorbs": ab_list,
                "activeKeyBuffs": key_act,
                "ref": h["_ref"],
            })

        phase_label = "P2_active" if (p2_last_melee is not None and rel <= p2_last_melee + 2000) else "P3_ghost"
        barrel_rounds.append({
            "round": idx,
            "phase": phase_label,
            "castMs": rel,
            "castTargetID": c.get("targetID"),
            "castTargetSpec": party[c["targetID"]]["spec"] if c.get("targetID") in party else None,
            "castRef": c["_ref"],
            "chargeCasts266951": rc266951,
            "hitCount": len(rhits),
            "totalRaw": sum(x["raw"] for x in hit_details),
            "maxRaw": max((x["raw"] for x in hit_details), default=0),
            "firstHitMs": hit_details[0]["hitMs"] if hit_details else None,
            "lastHitMs": hit_details[-1]["hitMs"] if hit_details else None,
            "activeImmunities": active_immunities,
            "nearbyCds": nearby_cds,
            "hits": hit_details,
        })

    unmatched_barrel_hits = [h["_ref"] for h in barrel_hits_all if h["_ref"] not in matched_barrel_refs]

    # ============================================================
    # 2. DEBILITATING BACKHAND (266237)
    # ============================================================
    bh_casts = [ev for ev in streams["casts-enemies"] if ev.get("sourceID") in aka_aids and ev.get("type") == "cast" and ev.get("abilityGameID") == 266237]
    bh_hits = [ev for ev in streams["damage-taken"] if ev.get("type") == "damage" and ev.get("sourceID") in aka_aids and ev.get("abilityGameID") == 266237 and ev.get("targetID") in party_ids]

    backhand_rounds = []
    for idx, c in enumerate(bh_casts, 1):
        cts = c["timestamp"]
        rel = cts - start
        rhits = [h for h in bh_hits if -50 <= h["timestamp"] - cts <= 1000]
        # Nearest Barrel Through after Backhand (and before)
        barrel_after = [b["firstHitMs"] - rel for b in barrel_rounds if b["firstHitMs"] is not None and b["firstHitMs"] >= rel]
        barrel_cast_after = [b["castMs"] - rel for b in barrel_rounds if b["castMs"] >= rel]
        # Death's Advance casts near Backhand
        da_casts = [
            {"castMs": fc["timestamp"] - start, "deltaMs": fc["timestamp"] - cts, "ref": fc["_ref"]}
            for fc in friendly_casts if fc["abilityGameID"] == 48265 and -5000 <= fc["timestamp"] - cts <= 3000
        ]
        hlist = []
        for h in rhits:
            tid = h["targetID"]
            act_b = active_buffs_at(intervals, tid, h["timestamp"], h.get("buffs", ""))
            ab_list = match_absorbs(h)
            # Extract Runic Power from classResources if present
            rp = None
            for cr in h.get("classResources", []):
                if cr.get("type") == 6:  # Runic Power
                    rp = {"amount": cr.get("amount"), "max": cr.get("max")}
            hlist.append({
                "spec": party[tid]["spec"],
                "hitMs": h["timestamp"] - start,
                "hitType": h.get("hitType"),
                "amount": h.get("amount", 0),
                "absorbed": h.get("absorbed", 0),
                "raw": h.get("amount", 0) + h.get("absorbed", 0),
                "mitigated": h.get("mitigated", 0),
                "unmitigatedAmount": h.get("unmitigatedAmount"),
                "hp": h.get("hitPoints"),
                "maxHp": h.get("maxHitPoints"),
                "runicPower": rp,
                "hasDRW_81256": 81256 in act_b,
                "hasVB_55233": 55233 in act_b,
                "hasIBF_48792": 48792 in act_b,
                "hasBoneShield_195181": 195181 in act_b,
                "hasSanguineGround_434034": 434034 in act_b,
                "hasDBTS_118038": 118038 in act_b,
                "hasDefStance_386208": 386208 in act_b,
                "hasBloodShield_77535": 77535 in act_b,
                "hasHolyBulwark_432496": 432496 in act_b,
                "hasSacrifice_6940": 6940 in act_b,
                "absorbs": ab_list,
                "ref": h["_ref"],
            })
        backhand_rounds.append({
            "round": idx,
            "castMs": rel,
            "castTargetSpec": party[c["targetID"]]["spec"] if c.get("targetID") in party else None,
            "castRef": c["_ref"],
            "gapToNextBarrelHitMs": min(barrel_after) if barrel_after else None,
            "gapToNextBarrelCastMs": min(barrel_cast_after) if barrel_cast_after else None,
            "deathsAdvanceNearby": da_casts,
            "hits": hlist,
        })

    # ============================================================
    # 3. ARC LIGHTNING (1305810) + SPATIAL (x, y) + 80ms/100ms PULSE CHECK
    # ============================================================
    zan_aids = {aid for aid, info in enemy_actors.items() if info["gameID"] == 269810}
    arc_casts = [ev for ev in streams["casts-enemies"] if ev.get("sourceID") in zan_aids and ev.get("type") == "cast" and ev.get("abilityGameID") == 1305810]
    arc_hits = [ev for ev in streams["damage-taken"] if ev.get("type") == "damage" and ev.get("sourceID") in zan_aids and ev.get("abilityGameID") == 1305810 and ev.get("targetID") in party_ids]

    arc_rounds = []
    arc_cast_intervals = []
    bdk_aid = spec_to_aid["Blood"]
    ele_aid = spec_to_aid["Elemental"]
    arms_aid = spec_to_aid["Arms"]
    sub_aid = spec_to_aid["Subtlety"]
    hpal_aid = spec_to_aid["Holy"]

    for idx, c in enumerate(arc_casts, 1):
        cts = c["timestamp"]
        rel = cts - start
        if idx > 1:
            arc_cast_intervals.append(cts - arc_casts[idx - 2]["timestamp"])
        rhits = [h for h in arc_hits if -50 <= h["timestamp"] - cts <= 500]
        spread_ms = (rhits[-1]["timestamp"] - rhits[0]["timestamp"]) if len(rhits) >= 2 else 0
        # Pulse count under 80ms vs 100ms tolerance
        def count_pulses(hits_list, tol):
            pulses = []
            for h in hits_list:
                if not pulses or h["timestamp"] - pulses[-1][0]["timestamp"] > tol:
                    pulses.append([h])
                else:
                    pulses[-1].append(h)
            return len(pulses)

        p80 = count_pulses(rhits, 80)
        p100 = count_pulses(rhits, 100)

        # Spatial analysis relative to Blood DK at this timestamp
        ref_ts = rhits[0]["timestamp"] if rhits else cts
        bdk_pos = nearest_pos(pos_index[bdk_aid], ref_ts, 3000)
        spec_distances = {}
        hit_specs = {party[h["targetID"]]["spec"] for h in rhits}
        for spec_name, aid in spec_to_aid.items():
            ppos = nearest_pos(pos_index[aid], ref_ts, 3000)
            dist = None
            if bdk_pos and ppos:
                # WCL x,y are in 100ths of a yard (centi-yards) -> divide by 100 for yards
                dist = round(math.hypot(ppos["x"] - bdk_pos["x"], ppos["y"] - bdk_pos["y"]) / 100.0, 2)
            spec_distances[spec_name] = {
                "hit": spec_name in hit_specs,
                "distFromBDKYards": dist,
                "posDeltaMs": ppos["deltaMs"] if ppos else None,
            }

        hdetails = []
        for h in rhits:
            tid = h["targetID"]
            act_b = active_buffs_at(intervals, tid, h["timestamp"], h.get("buffs", ""))
            ab_list = match_absorbs(h)
            key_act = [
                KEY_SPELLS.get(aid, str(aid))
                for aid in act_b
                if aid in {386208, 118038, 23920, 1966, 31224, 5277, 108271, 381755, 55233, 48707, 48792, 49039, 145629, 97463, 432496, 1307578, 6940, 1022, 642, 498, 31821}
            ]
            hdetails.append({
                "spec": party[tid]["spec"],
                "hitMs": h["timestamp"] - start,
                "hitType": h.get("hitType"),
                "amount": h.get("amount", 0),
                "absorbed": h.get("absorbed", 0),
                "raw": h.get("amount", 0) + h.get("absorbed", 0),
                "mitigated": h.get("mitigated", 0),
                "unmitigatedAmount": h.get("unmitigatedAmount"),
                "overkill": h.get("overkill", 0),
                "hp": h.get("hitPoints"),
                "maxHp": h.get("maxHitPoints"),
                "keyBuffs": sorted(set(key_act)),
                "absorbs": ab_list,
                "ref": h["_ref"],
            })

        arc_rounds.append({
            "round": idx,
            "castMs": rel,
            "castTargetSpec": party[c["targetID"]]["spec"] if c.get("targetID") in party else None,
            "castRef": c["_ref"],
            "hitCount": len(rhits),
            "spreadMs": spread_ms,
            "pulses80ms": p80,
            "pulses100ms": p100,
            "totalRaw": sum(x["raw"] for x in hdetails),
            "maxRaw": max((x["raw"] for x in hdetails), default=0),
            "specDistances": spec_distances,
            "hits": hdetails,
        })

    # Min gap between P3 Barrel Through and Arc Lightning (using actual hit timestamps)
    p3_barrel_arc_gaps = []
    for b in barrel_rounds:
        if b["phase"] != "P3_ghost" or b["firstHitMs"] is None:
            continue
        for a in arc_rounds:
            if not a["hits"]:
                continue
            a_first = a["hits"][0]["hitMs"]
            a_last = a["hits"][-1]["hitMs"]
            # signed gap: positive if Arc after Barrel, negative if Arc before Barrel
            if a_first >= b["lastHitMs"]:
                gap = a_first - b["lastHitMs"]
                order = "barrel_then_arc"
            elif b["firstHitMs"] >= a_last:
                gap = b["firstHitMs"] - a_last
                order = "arc_then_barrel"
            else:
                gap = 0
                order = "overlap"
            if gap <= 10000:
                p3_barrel_arc_gaps.append({
                    "barrelRound": b["round"],
                    "barrelMs": b["firstHitMs"],
                    "arcRound": a["round"],
                    "arcMs": a_first,
                    "order": order,
                    "gapMs": gap,
                })

    # ============================================================
    # 4. SEVERING AXE (266231) & WHIRLING AXES (266206 / 266191)
    # ============================================================
    kula_aids = {aid for aid, info in enemy_actors.items() if info["gameID"] == 269811}
    sev_casts = [ev for ev in streams["casts-enemies"] if ev.get("sourceID") in kula_aids and ev.get("type") == "cast" and ev.get("abilityGameID") == 266231]
    sev_hits = [ev for ev in streams["damage-taken"] if ev.get("type") == "damage" and ev.get("sourceID") in kula_aids and ev.get("abilityGameID") == 266231 and ev.get("targetID") in party_ids]
    sever_rounds = []
    for idx, c in enumerate(sev_casts, 1):
        cts = c["timestamp"]
        rhits = [h for h in sev_hits if -50 <= h["timestamp"] - cts <= 12000]
        target_specs = sorted({party[h["targetID"]]["spec"] for h in rhits})
        # Active buffs on target during hits
        t_buffs = set()
        for h in rhits:
            act_b = active_buffs_at(intervals, h["targetID"], h["timestamp"], h.get("buffs", ""))
            for aid in act_b:
                if aid in {386208, 118038, 108271, 381755, 1966, 31224, 6940, 1022, 642, 432496, 1307578, 31884, 31821, 55233}:
                    t_buffs.add(KEY_SPELLS.get(aid, str(aid)))
        # Lay on hands / Crimson Vial / Impending Victory near sever
        nearby_heals = [
            {
                "spec": party[fc["sourceID"]]["spec"],
                "ability": KEY_SPELLS.get(fc["abilityGameID"]),
                "castMs": fc["timestamp"] - start,
                "targetSpec": party[fc["targetID"]]["spec"] if fc.get("targetID") in party else None,
                "ref": fc["_ref"],
            }
            for fc in friendly_casts
            if fc["abilityGameID"] in {633, 185311, 202168, 1022, 6940} and -2000 <= fc["timestamp"] - cts <= 10000
        ]
        sever_rounds.append({
            "round": idx,
            "castMs": cts - start,
            "castTargetSpec": party[c["targetID"]]["spec"] if c.get("targetID") in party else None,
            "hitCount": len(rhits),
            "targetSpecs": target_specs,
            "totalRaw": sum(h.get("amount", 0) + h.get("absorbed", 0) for h in rhits),
            "maxRaw": max((h.get("amount", 0) + h.get("absorbed", 0) for h in rhits), default=0),
            "targetActiveBuffs": sorted(t_buffs),
            "nearbySupportCasts": nearby_heals,
            "castRef": c["_ref"],
        })

    whirl_casts = [
        {
            "castMs": ev["timestamp"] - start,
            "type": ev["type"],
            "abilityID": ev["abilityGameID"],
            "phase": "P1_active" if (boss_activity["Kula the Butcher"]["lastMeleeMs"] is not None and (ev["timestamp"] - start) <= boss_activity["Kula the Butcher"]["lastMeleeMs"] + 2000) else "P2_or_P3_ghost",
            "ref": ev["_ref"],
        }
        for ev in streams["casts-enemies"] if ev.get("sourceID") in kula_aids and ev.get("abilityGameID") in {266206, 266191}
    ]
    whirl_hits = [
        {
            "hitMs": h["timestamp"] - start,
            "spec": party[h["targetID"]]["spec"],
            "abilityID": h["abilityGameID"],
            "raw": h.get("amount", 0) + h.get("absorbed", 0),
            "ref": h["_ref"],
        }
        for h in streams["damage-taken"] if h.get("type") == "damage" and h.get("sourceID") in kula_aids and h.get("abilityGameID") in {266206, 266191} and h.get("targetID") in party_ids
    ]

    # ============================================================
    # 5. POISON NOVA (267273), INTERRUPTS, CALL OF THE ELEMENTS & TOTEMS
    # ============================================================
    pn_begins = [ev for ev in streams["casts-enemies"] if ev.get("sourceID") in zan_aids and ev.get("type") == "begincast" and ev.get("abilityGameID") == 267273]
    pn_casts = [ev for ev in streams["casts-enemies"] if ev.get("sourceID") in zan_aids and ev.get("type") == "cast" and ev.get("abilityGameID") == 267273]
    pn_hits = [ev for ev in streams["damage-taken"] if ev.get("type") == "damage" and ev.get("sourceID") in zan_aids and ev.get("abilityGameID") == 267273 and ev.get("targetID") in party_ids]

    interrupt_casts = [
        {
            "spec": party[fc["sourceID"]]["spec"],
            "abilityID": fc["abilityGameID"],
            "name": KEY_SPELLS.get(fc["abilityGameID"]),
            "castMs": fc["timestamp"] - start,
            "targetName": enemy_actors.get(fc.get("targetID"), {}).get("name", str(fc.get("targetID"))),
            "targetGameID": enemy_actors.get(fc.get("targetID"), {}).get("gameID"),
            "ref": fc["_ref"],
        }
        for fc in friendly_casts if fc["abilityGameID"] in INTERRUPT_SPELLS
    ]
    interrupt_counts = dict(Counter(f"{x['spec']}:{x['name']}" for x in interrupt_casts))

    # Map each Poison Nova begincast to any completed cast and nearby interrupt casts within [0, +3500ms]
    pn_events = []
    for idx, b in enumerate(pn_begins, 1):
        bts = b["timestamp"]
        comp = [c for c in pn_casts if 0 <= c["timestamp"] - bts <= 4000]
        near_int = [
            x for x in interrupt_casts
            if x["targetGameID"] == 269810 and 0 <= (x["castMs"] - (bts - start)) <= 3500
        ]
        pn_events.append({
            "attempt": idx,
            "beginMs": bts - start,
            "completed": bool(comp),
            "completedMs": (comp[0]["timestamp"] - start) if comp else None,
            "nearbyZanazalInterrupts": near_int,
            "beginRef": b["_ref"],
        })

    # Call of the Elements & ALL totems
    totem_casts = []
    for ev in streams["casts-enemies"]:
        sid = ev.get("sourceID")
        gid = enemy_actors.get(sid, {}).get("gameID")
        ab = ev.get("abilityGameID")
        if ab == 267060 or gid in {135764, 135765, 135761, 135759} or "Totem" in str(enemy_actors.get(sid, {}).get("name", "")):
            totem_casts.append({
                "type": ev["type"],
                "npcGameID": gid,
                "npcName": enemy_actors.get(sid, {}).get("name"),
                "abilityID": ab,
                "abilityName": abilities.get(ab, KEY_SPELLS.get(ab, str(ab))),
                "ms": ev["timestamp"] - start,
                "ref": ev["_ref"],
            })

    # ============================================================
    # 6. DEFENSIVE STANCE (386208) ABSORB & UPTIME AUDIT
    # ============================================================
    def_stance_absorbs = []
    for ab in absorbs_all:
        if ab["abilityGameID"] == 386208 and ab["targetID"] == arms_aid:
            # Find matching damage event
            dhits = [
                h for h in streams["damage-taken"]
                if h.get("type") == "damage"
                and h["targetID"] == arms_aid
                and h["sourceID"] == ab.get("attackerID")
                and h["abilityGameID"] == ab.get("extraAbilityGameID")
                and abs(h["timestamp"] - ab["timestamp"]) <= 100
            ]
            ratio = None
            dmg_info = None
            if dhits:
                h = dhits[0]
                tot = h.get("amount", 0) + h.get("absorbed", 0)
                ratio = round(ab["amount"] / tot, 4) if tot > 0 else None
                dmg_info = {
                    "amount": h.get("amount", 0),
                    "absorbed": h.get("absorbed", 0),
                    "mitigated": h.get("mitigated", 0),
                    "unmitigatedAmount": h.get("unmitigatedAmount"),
                    "ref": h["_ref"],
                }
            def_stance_absorbs.append({
                "ms": ab["timestamp"] - start,
                "extraAbilityID": ab.get("extraAbilityGameID"),
                "extraAbilityName": abilities.get(ab.get("extraAbilityGameID"), str(ab.get("extraAbilityGameID"))),
                "absorbAmount": ab["amount"],
                "ratioOfRaw": ratio,
                "dmgEvent": dmg_info,
                "ref": ab["_ref"],
            })

    # Defensive Stance total uptime across fight
    ds_intervals_arms = [iv for iv in intervals if iv["targetID"] == arms_aid and iv["abilityID"] == 386208]
    def_stance_uptime_ms = 0
    for iv in ds_intervals_arms:
        s = iv["start"] if iv["start"] is not None else start
        e = iv["end"] if iv["end"] is not None else end
        def_stance_uptime_ms += max(0, min(e, end) - max(s, start))

    # ============================================================
    # 7. TEAM CDS: RALLYING CRY (97462), AMZ (51052), HPAL MAJOR CDS
    # ============================================================
    team_cd_ids = {97462, 51052, 31884, 31821, 1291894, 1022, 642, 6940, 432459, 633, 61999}
    team_cd_log = []
    for fc in friendly_casts:
        if fc["abilityGameID"] in team_cd_ids:
            team_cd_log.append({
                "spec": party[fc["sourceID"]]["spec"],
                "abilityID": fc["abilityGameID"],
                "name": KEY_SPELLS.get(fc["abilityGameID"], abilities.get(fc["abilityGameID"])),
                "castMs": fc["timestamp"] - start,
                "targetSpec": party[fc["targetID"]]["spec"] if fc.get("targetID") in party else None,
                "ref": fc["_ref"],
            })

    # ============================================================
    # 8. DEATHS, OVERKILLS, PURGATORY (116888), RAISE ALLY (61999)
    # ============================================================
    overkills = []
    for ev in streams["damage-taken"]:
        if ev.get("type") == "damage" and ev.get("targetID") in party_ids and ev.get("overkill", 0) > 0:
            tid = ev["targetID"]
            act_b = active_buffs_at(intervals, tid, ev["timestamp"], ev.get("buffs", ""))
            overkills.append({
                "spec": party[tid]["spec"],
                "playerName": party[tid]["name"],
                "ms": ev["timestamp"] - start,
                "sourceName": enemy_actors.get(ev.get("sourceID"), {}).get("name", str(ev.get("sourceID"))),
                "abilityID": ev.get("abilityGameID"),
                "abilityName": abilities.get(ev.get("abilityGameID"), KEY_SPELLS.get(ev.get("abilityGameID"))),
                "amount": ev.get("amount", 0),
                "absorbed": ev.get("absorbed", 0),
                "overkill": ev.get("overkill", 0),
                "mitigated": ev.get("mitigated", 0),
                "unmitigatedAmount": ev.get("unmitigatedAmount"),
                "hp": ev.get("hitPoints"),
                "maxHp": ev.get("maxHitPoints"),
                "buffsRaw": ev.get("buffs", ""),
                "activeDefBuffs": sorted(
                    KEY_SPELLS.get(aid, str(aid))
                    for aid in act_b
                    if aid in {386208, 118038, 23920, 1966, 31224, 5277, 108271, 381755, 55233, 81256, 48707, 48792, 49039, 145629, 97463, 432496, 1307578, 6940, 1022, 642, 498, 31821}
                ),
                "ref": ev["_ref"],
            })

    purgatory_events = [
        {
            "stream": stem,
            "type": ev["type"],
            "spec": party[ev["targetID"]]["spec"],
            "ms": ev["timestamp"] - start,
            "abilityID": ev["abilityGameID"],
            "amount": ev.get("amount"),
            "extraAbilityID": ev.get("extraAbilityGameID"),
            "ref": ev["_ref"],
        }
        for stem in ("buffs", "healing", "damage-taken")
        for ev in streams[stem]
        if ev.get("targetID") in party_ids and ev.get("abilityGameID") in {116888, 114556, 114557}
    ]

    # Spell Reflection (23920) early-consumption audit on P3 Arc Lightning
    sr_intervals_arms = [iv for iv in intervals if iv["targetID"] == arms_aid and iv["abilityID"] == 23920]
    arc_cast_ts = [c["timestamp"] for c in arc_casts]
    sr_audit = []
    for iv in sr_intervals_arms:
        if iv["start"] is None or iv["end"] is None:
            continue
        dur = iv["end"] - iv["start"]
        rel_s = iv["start"] - start
        nearest_arc = min(arc_cast_ts, key=lambda a: abs(a - iv["end"])) if arc_cast_ts else None
        delta_arc = (iv["end"] - nearest_arc) if nearest_arc is not None else None
        arms_hit = any(
            h["targetID"] == arms_aid and abs(h["timestamp"] - nearest_arc) <= 300
            for h in arc_hits
        ) if nearest_arc is not None else False
        reflected = (rel_s > 155000 and dur < 4800 and delta_arc is not None and abs(delta_arc) <= 250 and not arms_hit)
        sr_audit.append({
            "applyMs": rel_s,
            "removeMs": iv["end"] - start,
            "durationMs": dur,
            "phase": "P3" if rel_s > 155000 else "P1_or_P2",
            "removeMinusNearestArcMs": delta_arc,
            "armsTookArcDmg": arms_hit,
            "reflectedArcLikely": reflected,
            "startRef": iv["startRef"],
            "endRef": iv["endRef"],
        })

    # Zero-hit Barrel cancel audit (Shadowmeld 58984, Vanish 1856, Boss death)
    barrel_cancels = []
    for r in barrel_rounds:
        if r["hitCount"] == 0:
            cms = r["castMs"]
            ev_cancels = [
                {
                    "spec": party[fc["sourceID"]]["spec"],
                    "abilityID": fc["abilityGameID"],
                    "abilityName": abilities.get(fc["abilityGameID"], KEY_SPELLS.get(fc["abilityGameID"])),
                    "castMs": fc["timestamp"] - start,
                    "deltaAfterBarrelCastMs": (fc["timestamp"] - start) - cms,
                    "ref": fc["_ref"],
                }
                for fc in friendly_casts
                if fc["abilityGameID"] in {58984, 1856} and -500 <= (fc["timestamp"] - start) - cms <= 6500
            ]
            reason = "friendly_drop_target" if ev_cancels else "akaali_death_during_cast"
            barrel_cancels.append({
                "round": r["round"],
                "castMs": cms,
                "reason": reason,
                "cancellingCasts": ev_cancels,
                "castRef": r["castRef"],
            })

    # Bidirectional Barrel <-> Backhand gaps
    bh_barrel_pairs = []
    for b in barrel_rounds:
        if b["firstHitMs"] is None or b["phase"] != "P2_active":
            continue
        for bh in backhand_rounds:
            diff = bh["castMs"] - b["firstHitMs"]
            if 0 <= diff <= 18000:
                bh_barrel_pairs.append({"direction": "barrel_to_backhand", "barrelRound": b["round"], "backhandRound": bh["round"], "gapMs": diff})
            elif -18000 <= diff < 0:
                bh_barrel_pairs.append({"direction": "backhand_to_barrel", "backhandRound": bh["round"], "barrelRound": b["round"], "gapMs": -diff})

    # Arms Warrior self-heals (exact non-double-counted)
    arms_iv_heals = [ev for ev in streams["healing"] if ev.get("type") == "heal" and ev.get("targetID") == arms_aid and ev.get("abilityGameID") == 202166]
    arms_sw_heals = [ev for ev in streams["healing"] if ev.get("type") == "heal" and ev.get("targetID") == arms_aid and ev.get("abilityGameID") in {202147, 458245}]
    arms_pot_heals = [ev for ev in streams["healing"] if ev.get("type") == "heal" and ev.get("targetID") == arms_aid and ev.get("abilityGameID") == 1295247]
    arms_self_heals = {
        "impendingVictoryCount": len(arms_iv_heals),
        "impendingVictoryEff": sum(e.get("amount", 0) for e in arms_iv_heals),
        "secondWindCount": len(arms_sw_heals),
        "secondWindEff": sum(e.get("amount", 0) for e in arms_sw_heals),
        "healthPotionCount": len(arms_pot_heals),
        "healthPotionMs": [e["timestamp"] - start for e in arms_pot_heals],
    }

    # Cleanse (4987) and Taunt (355) casts
    special_utility_casts = [
        {
            "spec": party[fc["sourceID"]]["spec"],
            "abilityID": fc["abilityGameID"],
            "abilityName": abilities.get(fc["abilityGameID"], KEY_SPELLS.get(fc["abilityGameID"])),
            "castMs": fc["timestamp"] - start,
            "targetSpec": party[fc["targetID"]]["spec"] if fc.get("targetID") in party else None,
            "targetName": enemy_actors.get(fc.get("targetID"), {}).get("name"),
            "ref": fc["_ref"],
        }
        for fc in friendly_casts if fc["abilityGameID"] in {4987, 355, 58984, 1856}
    ]

    # Also check any death events in damage-taken or buffs (e.g. type == 'death')
    explicit_deaths = [
        {"stream": stem, "ms": ev["timestamp"] - start, "targetSpec": party[ev["targetID"]]["spec"], "ref": ev["_ref"]}
        for stem in ("damage-taken", "buffs", "healing")
        for ev in streams[stem]
        if ev.get("type") == "death" and ev.get("targetID") in party_ids
    ]

    # Special deep-dive window for team-02 around 145s-175s (Purgatory + Arms one-shot)
    team02_crisis_window = []
    if team_id == "team-02":
        for ev in streams["damage-taken"]:
            rel = ev["timestamp"] - start
            if ev.get("type") == "damage" and ev.get("targetID") in {arms_aid, bdk_aid} and 148000 <= rel <= 165000:
                team02_crisis_window.append({
                    "stream": "damage-taken",
                    "ms": rel,
                    "targetSpec": party[ev["targetID"]]["spec"],
                    "sourceName": enemy_actors.get(ev.get("sourceID"), {}).get("name", str(ev.get("sourceID"))),
                    "abilityID": ev.get("abilityGameID"),
                    "abilityName": abilities.get(ev.get("abilityGameID"), str(ev.get("abilityGameID"))),
                    "amount": ev.get("amount", 0),
                    "absorbed": ev.get("absorbed", 0),
                    "overkill": ev.get("overkill", 0),
                    "hp": ev.get("hitPoints"),
                    "maxHp": ev.get("maxHitPoints"),
                    "hitType": ev.get("hitType"),
                    "ref": ev["_ref"],
                })
        # Also include Raise Ally / Purgatory / key casts in 148s-180s
        for fc in friendly_casts:
            rel = fc["timestamp"] - start
            if 148000 <= rel <= 185000 and fc["abilityGameID"] in {61999, 633, 55233, 49028, 48707, 48792, 48743, 49998, 386208, 118038, 23920, 97462, 6940, 432459, 1022, 642}:
                team02_crisis_window.append({
                    "stream": "casts-friendlies",
                    "ms": rel,
                    "sourceSpec": party[fc["sourceID"]]["spec"],
                    "abilityID": fc["abilityGameID"],
                    "abilityName": KEY_SPELLS.get(fc["abilityGameID"], abilities.get(fc["abilityGameID"])),
                    "targetSpec": party[fc["targetID"]]["spec"] if fc.get("targetID") in party else None,
                    "ref": fc["_ref"],
                })
        team02_crisis_window.sort(key=lambda x: x["ms"])

    # ============================================================
    # 9. BLOOD DK TANK BREAKDOWN ON 2140 (MELEE vs SKILLS, BLOOD SHIELD, BONE SHIELD, DEATH STRIKE)
    # ============================================================
    bdk_melee = [h for h in streams["damage-taken"] if h.get("type") == "damage" and h.get("targetID") == bdk_aid and h.get("abilityGameID") == 1]
    bdk_non_melee = [h for h in streams["damage-taken"] if h.get("type") == "damage" and h.get("targetID") == bdk_aid and h.get("abilityGameID") != 1]
    bdk_bs_absorbs = defaultdict(lambda: {"count": 0, "amount": 0})
    for ab in absorbs_all:
        if ab["targetID"] == bdk_aid and ab["abilityGameID"] == 77535:
            ex = ab.get("extraAbilityGameID")
            ex_name = abilities.get(ex, "Melee" if ex == 1 else str(ex))
            k = f"{ex}:{ex_name}"
            bdk_bs_absorbs[k]["count"] += 1
            bdk_bs_absorbs[k]["amount"] += ab.get("amount", 0)

    # Death Strike healing total
    bdk_ds_heals = [ev for ev in streams["healing"] if ev.get("type") == "heal" and ev.get("targetID") == bdk_aid and ev.get("abilityGameID") == 45470]
    bdk_ds_total_eff = sum(ev.get("amount", 0) for ev in bdk_ds_heals)
    bdk_ds_total_over = sum(ev.get("overheal", 0) for ev in bdk_ds_heals)

    # Bone Shield stack events count
    bdk_bone_events = [ev for ev in streams["buffs"] if ev.get("targetID") == bdk_aid and ev.get("abilityGameID") == 195181]
    bdk_bone_stacks = [ev.get("stack") for ev in bdk_bone_events if "stack" in ev]

    # ============================================================
    # 10. SPEC UTILITY & DEFENSIVE CAST COUNTS ON 2140
    # ============================================================
    friendly_cast_counts = defaultdict(Counter)
    for fc in friendly_casts:
        sp = party[fc["sourceID"]]["spec"]
        ab = fc["abilityGameID"]
        if ab in KEY_SPELLS:
            friendly_cast_counts[sp][f"{ab}:{KEY_SPELLS[ab]}"] += 1

    # Check Evasion (5277) casts & whether any Arc/Barrel hits occurred during Evasion
    evasion_audit = []
    for iv in intervals:
        if iv["targetID"] == sub_aid and iv["abilityID"] == 5277:
            s = iv["start"] if iv["start"] is not None else start
            e = iv["end"] if iv["end"] is not None else end
            ev_hits = [
                {
                    "ms": h["timestamp"] - start,
                    "abilityID": h["abilityGameID"],
                    "abilityName": abilities.get(h["abilityGameID"]),
                    "hitType": h.get("hitType"),
                    "amount": h.get("amount", 0),
                    "absorbed": h.get("absorbed", 0),
                    "ref": h["_ref"],
                }
                for h in streams["damage-taken"]
                if h.get("type") == "damage" and h.get("targetID") == sub_aid and s <= h["timestamp"] <= e
            ]
            evasion_audit.append({
                "startMs": s - start,
                "endMs": e - start,
                "hitsDuringEvasion": ev_hits,
                "ref": iv["startRef"],
            })

    # Check co-pulled adds damage total
    council_gids = {269811, 269808, 269810, 135764, 135765, 135761, 135759}
    adds_damage = defaultdict(lambda: {"hits": 0, "raw": 0, "amount": 0, "absorbed": 0, "lastHitMs": 0})
    for h in streams["damage-taken"]:
        if h.get("type") != "damage" or h.get("targetID") not in party_ids:
            continue
        sid = h.get("sourceID")
        gid = enemy_actors.get(sid, {}).get("gameID")
        if gid not in council_gids and sid != -1:
            nm = enemy_actors.get(sid, {}).get("name", str(sid))
            ab = h.get("abilityGameID")
            abnm = abilities.get(ab, str(ab))
            k = f"{gid}:{nm}|{ab}:{abnm}"
            raw = h.get("amount", 0) + h.get("absorbed", 0)
            adds_damage[k]["hits"] += 1
            adds_damage[k]["raw"] += raw
            adds_damage[k]["amount"] += h.get("amount", 0)
            adds_damage[k]["absorbed"] += h.get("absorbed", 0)
            adds_damage[k]["lastHitMs"] = max(adds_damage[k]["lastHitMs"], h["timestamp"] - start)

    # Check Holy Bulwark casts on BDK in P1 (and entire fight)
    hb_casts_bdk = [
        {"castMs": fc["timestamp"] - start, "ref": fc["_ref"]}
        for fc in friendly_casts if fc["abilityGameID"] == 432459 and fc.get("targetID") == bdk_aid
    ]
    hb_buffs_bdk = [
        {"startMs": (iv["start"] - start) if iv["start"] else None, "endMs": (iv["end"] - start) if iv["end"] else None, "ref": iv["startRef"]}
        for iv in intervals if iv["targetID"] == bdk_aid and iv["abilityID"] == 432496
    ]

    # End-of-fight last 10s check
    eof_events = [
        {
            "stream": "casts-enemies",
            "type": ev["type"],
            "ms": ev["timestamp"] - start,
            "beforeEndMs": end - ev["timestamp"],
            "npcName": enemy_actors.get(ev.get("sourceID"), {}).get("name"),
            "abilityID": ev.get("abilityGameID"),
            "abilityName": abilities.get(ev.get("abilityGameID")),
            "ref": ev["_ref"],
        }
        for ev in streams["casts-enemies"]
        if end - ev["timestamp"] <= 10000 and ev.get("type") in {"begincast", "cast"}
    ]

    # Per-spec totals for Barrel, Arc, Sever, Backhand
    spec_mech_totals = {}
    for spec_name, aid in spec_to_aid.items():
        def summarize_spell(spell_ids):
            hs = [h for h in streams["damage-taken"] if h.get("type") == "damage" and h.get("targetID") == aid and h.get("abilityGameID") in spell_ids]
            return {
                "hits": len(hs),
                "totalRaw": sum(h.get("amount", 0) + h.get("absorbed", 0) for h in hs),
                "totalAmount": sum(h.get("amount", 0) for h in hs),
                "totalAbsorbed": sum(h.get("absorbed", 0) for h in hs),
                "maxRaw": max((h.get("amount", 0) + h.get("absorbed", 0) for h in hs), default=0),
                "maxAmount": max((h.get("amount", 0) for h in hs), default=0),
            }
        spec_mech_totals[spec_name] = {
            "barrel": summarize_spell({1310761, 266951}),
            "arc": summarize_spell({1305810}),
            "sever": summarize_spell({266231}),
            "backhand": summarize_spell({266237}),
            "poison_nova": summarize_spell({267273}),
            "whirling_axes": summarize_spell({266206, 266191}),
            "torrent": summarize_spell({267105}),
        }

    # Check Nature's Guardian (31616) heals on Ele Shaman
    ng_heals = [
        {
            "ms": ev["timestamp"] - start,
            "amount": ev.get("amount", 0),
            "overheal": ev.get("overheal", 0),
            "hp": ev.get("hitPoints"),
            "maxHp": ev.get("maxHitPoints"),
            "ref": ev["_ref"],
        }
        for ev in streams["healing"] if ev.get("type") == "heal" and ev.get("targetID") == ele_aid and ev.get("abilityGameID") == 31616
    ]

    # Check Aura Mastery (31821) buff targets
    am_buff_targets = [
        {"targetSpec": party[iv["targetID"]]["spec"], "startMs": (iv["start"] - start) if iv["start"] else None, "endMs": (iv["end"] - start) if iv["end"] else None, "ref": iv["startRef"]}
        for iv in intervals if iv["abilityID"] == 31821
    ]

    # Check Blessing of Sacrifice (6940) redirect damage events on Holy Paladin
    sac_redirects = [
        {
            "ms": ev["timestamp"] - start,
            "amount": ev.get("amount", 0),
            "absorbed": ev.get("absorbed", 0),
            "ref": ev["_ref"],
        }
        for ev in streams["damage-taken"] if ev.get("type") == "damage" and ev.get("targetID") == hpal_aid and ev.get("abilityGameID") == 6940
    ]

    # Check Blessing of Protection (1022) and Divine Shield (642) immune hits (if any hitType == 7 or 10 or 0-damage)
    all_zero_dmg_hits = [
        {
            "ms": ev["timestamp"] - start,
            "spec": party[ev["targetID"]]["spec"],
            "sourceName": enemy_actors.get(ev.get("sourceID"), {}).get("name"),
            "abilityID": ev.get("abilityGameID"),
            "abilityName": abilities.get(ev.get("abilityGameID")),
            "hitType": ev.get("hitType"),
            "amount": ev.get("amount", 0),
            "absorbed": ev.get("absorbed", 0),
            "mitigated": ev.get("mitigated", 0),
            "ref": ev["_ref"],
        }
        for ev in streams["damage-taken"]
        if ev.get("type") == "damage" and ev.get("targetID") in party_ids
        and ev.get("amount", 0) == 0 and ev.get("absorbed", 0) == 0
        and ev.get("abilityGameID") != 1
    ]

    return {
        "teamId": team_id,
        "code": code,
        "fightId": fight_id,
        "pullId": pull["id"],
        "keystoneLevel": fight.get("keystoneLevel"),
        "kill": fight.get("kill") and pull.get("kill"),
        "gameVersion": master.get("gameVersion"),
        "logVersion": master.get("logVersion"),
        "durationMs": duration_ms,
        "durationSec": round(duration_ms / 1000.0, 2),
        "pagination": pagination,
        "streamEventTypes": stream_event_types,
        "party": {info["spec"]: info for info in party.values()},
        "bossActivity": boss_activity,
        "enemyCastsCatalog": dict(sorted(enemy_casts_catalog.items())),
        "enemyDamageCatalog": enemy_dmg_summary,
        "barrelThrough": {
            "castCount267494": len(barrel_casts_267494),
            "castCount266951": len(barrel_casts_266951),
            "begincastCount": len(barrel_begincasts),
            "totalHits": len(barrel_hits_all),
            "unmatchedHits": unmatched_barrel_hits,
            "totalRawAllPlayers": sum(h.get("amount", 0) + h.get("absorbed", 0) for h in barrel_hits_all),
            "maxRawHit": max((h.get("amount", 0) + h.get("absorbed", 0) for h in barrel_hits_all), default=0),
            "bopCasts": bop_casts,
            "bopIntervals": bop_ivs,
            "dsCasts": ds_casts,
            "dsIntervals": ds_ivs,
            "rounds": barrel_rounds,
        },
        "debilitatingBackhand": {
            "castCount": len(bh_casts),
            "hitCount": len(bh_hits),
            "rounds": backhand_rounds,
        },
        "arcLightning": {
            "castCount": len(arc_casts),
            "hitCount": len(arc_hits),
            "totalRawAllPlayers": sum(h.get("amount", 0) + h.get("absorbed", 0) for h in arc_hits),
            "maxRawHit": max((h.get("amount", 0) + h.get("absorbed", 0) for h in arc_hits), default=0),
            "castIntervalsMs": arc_cast_intervals,
            "medianCastIntervalMs": round(median(arc_cast_intervals), 1) if arc_cast_intervals else None,
            "p3BarrelArcGaps": p3_barrel_arc_gaps,
            "rounds": arc_rounds,
        },
        "severingAxe": {
            "castCount": len(sev_casts),
            "hitCount": len(sev_hits),
            "totalRaw": sum(h.get("amount", 0) + h.get("absorbed", 0) for h in sev_hits),
            "rounds": sever_rounds,
        },
        "whirlingAxes": {
            "casts": whirl_casts,
            "hits": whirl_hits,
        },
        "poisonNova": {
            "begincastCount": len(pn_begins),
            "completedCastCount": len(pn_casts),
            "hitCount": len(pn_hits),
            "totalRaw": sum(h.get("amount", 0) + h.get("absorbed", 0) for h in pn_hits),
            "attempts": pn_events,
            "interruptCounts": interrupt_counts,
            "interruptCasts": interrupt_casts,
        },
        "totems": totem_casts,
        "defensiveStanceAudit": {
            "absorbEventCount": len(def_stance_absorbs),
            "totalAbsorbAmount": sum(x["absorbAmount"] for x in def_stance_absorbs),
            "barrelAbsorbAmount": sum(x["absorbAmount"] for x in def_stance_absorbs if x["extraAbilityID"] in {1310761, 266951}),
            "uptimeMs": def_stance_uptime_ms,
            "uptimePct": round(100.0 * def_stance_uptime_ms / duration_ms, 2) if duration_ms else 0,
            "sampleAbsorbs": def_stance_absorbs[:10],
            "allAbsorbRatios": [x["ratioOfRaw"] for x in def_stance_absorbs if x["ratioOfRaw"] is not None],
        },
        "teamCdLog": team_cd_log,
        "deathsAndPurgatory": {
            "overkills": overkills,
            "purgatoryEvents": purgatory_events,
            "explicitDeaths": explicit_deaths,
            "team02CrisisWindow": team02_crisis_window,
        },
        "bloodDkTank": {
            "meleeHits": len(bdk_melee),
            "meleeRaw": sum(h.get("amount", 0) + h.get("absorbed", 0) for h in bdk_melee),
            "nonMeleeHits": len(bdk_non_melee),
            "nonMeleeRaw": sum(h.get("amount", 0) + h.get("absorbed", 0) for h in bdk_non_melee),
            "meleeSharePct": round(
                100.0 * sum(h.get("amount", 0) + h.get("absorbed", 0) for h in bdk_melee)
                / max(1, sum(h.get("amount", 0) + h.get("absorbed", 0) for h in bdk_melee) + sum(h.get("amount", 0) + h.get("absorbed", 0) for h in bdk_non_melee)),
                2,
            ),
            "bloodShieldAbsorbsBySkill": dict(bdk_bs_absorbs),
            "deathStrikeCount": len(bdk_ds_heals),
            "deathStrikeEffective": bdk_ds_total_eff,
            "deathStrikeOverheal": bdk_ds_total_over,
            "deathStrikeEffPct": round(100.0 * bdk_ds_total_eff / max(1, bdk_ds_total_eff + bdk_ds_total_over), 2),
            "boneShieldEventCount": len(bdk_bone_events),
            "boneShieldMinStack": min(bdk_bone_stacks) if bdk_bone_stacks else None,
            "boneShieldMaxStack": max(bdk_bone_stacks) if bdk_bone_stacks else None,
            "holyBulwarkCastsOnBDK": hb_casts_bdk,
            "holyBulwarkBuffsOnBDK": hb_buffs_bdk,
        },
        "friendlyCastCounts": {sp: dict(c) for sp, c in friendly_cast_counts.items()},
        "evasionAudit": evasion_audit,
        "addsDamage": dict(adds_damage),
        "specMechTotals": spec_mech_totals,
        "naturesGuardianHeals": ng_heals,
        "auraMasteryBuffTargets": am_buff_targets,
        "sacrificeRedirectHits": sac_redirects,
        "zeroDamageNonMeleeHits": all_zero_dmg_hits,
        "endOfFightLast10sCasts": eof_events,
        "spellReflectionAudit": sr_audit,
        "barrelCancels": barrel_cancels,
        "barrelBackhandPairs": bh_barrel_pairs,
        "armsSelfHeals": arms_self_heals,
        "specialUtilityCasts": special_utility_casts,
    }


def build_cohort_aggregates(teams_data):
    """Aggregate cross-team statistics for Council of Tribes (2140)."""
    # 1. Durations & duplicate players
    durations = [t["durationSec"] for t in teams_data]
    player_teams = defaultdict(list)
    for t in teams_data:
        for sp, info in t["party"].items():
            key = f"{info['name']}@{info.get('server') or ''} ({sp})"
            player_teams[key].append(t["teamId"])
    duplicates = {k: v for k, v in player_teams.items() if len(v) > 1}

    # 2. Barrel Through summary across 5 teams
    barrel_total_casts = sum(t["barrelThrough"]["castCount267494"] for t in teams_data)
    barrel_rounds_with_hits = sum(1 for t in teams_data for r in t["barrelThrough"]["rounds"] if r["hitCount"] > 0)
    barrel_rounds_zero_hits = [
        {"team": t["teamId"], "round": r["round"], "phase": r["phase"], "castMs": r["castMs"], "target": r["castTargetSpec"], "immunities": r["activeImmunities"], "castRef": r["castRef"]}
        for t in teams_data for r in t["barrelThrough"]["rounds"] if r["hitCount"] == 0
    ]
    bop_summary = []
    ds_summary = []
    for t in teams_data:
        for b in t["barrelThrough"]["bopCasts"]:
            bop_summary.append({"team": t["teamId"], **b})
        for d in t["barrelThrough"]["dsCasts"]:
            ds_summary.append({"team": t["teamId"], **d})

    # 3. Backhand parry & DRW analysis
    bh_total_casts = 0
    bh_bdk_hits = 0
    bh_bdk_parries = 0
    bh_bdk_parries_with_drw = 0
    bh_bdk_parries_without_drw = 0
    bh_bdk_nonparries_with_drw = 0
    bh_bdk_nonparries_without_drw = 0
    bh_non_bdk_hits = []
    bh_to_barrel_hit_gaps = []
    for t in teams_data:
        for r in t["debilitatingBackhand"]["rounds"]:
            bh_total_casts += 1
            if r["gapToNextBarrelHitMs"] is not None and r["gapToNextBarrelHitMs"] < 15000:
                bh_to_barrel_hit_gaps.append({"team": t["teamId"], "round": r["round"], "gapMs": r["gapToNextBarrelHitMs"]})
            for h in r["hits"]:
                if h["spec"] == "Blood":
                    bh_bdk_hits += 1
                    is_parry = (h["hitType"] == 8)
                    if is_parry:
                        bh_bdk_parries += 1
                        if h["hasDRW_81256"]:
                            bh_bdk_parries_with_drw += 1
                        else:
                            bh_bdk_parries_without_drw += 1
                    else:
                        if h["hasDRW_81256"]:
                            bh_bdk_nonparries_with_drw += 1
                        else:
                            bh_bdk_nonparries_without_drw += 1
                else:
                    bh_non_bdk_hits.append({"team": t["teamId"], "round": r["round"], **h})

    # 4. Arc Lightning spatial analysis & 80ms vs 100ms split check
    arc_total_casts = sum(t["arcLightning"]["castCount"] for t in teams_data)
    arc_all_intervals = [iv for t in teams_data for iv in t["arcLightning"]["castIntervalsMs"]]
    arc_split_by_80ms = []
    spec_hit_dist = defaultdict(lambda: {"hitDists": [], "missDists": []})
    for t in teams_data:
        for r in t["arcLightning"]["rounds"]:
            if r["pulses80ms"] != r["pulses100ms"] or r["spreadMs"] > 80:
                arc_split_by_80ms.append({
                    "team": t["teamId"], "round": r["round"], "castMs": r["castMs"],
                    "spreadMs": r["spreadMs"], "pulses80ms": r["pulses80ms"], "pulses100ms": r["pulses100ms"],
                    "castRef": r["castRef"],
                })
            for sp, dinfo in r["specDistances"].items():
                if dinfo["distFromBDKYards"] is not None:
                    if dinfo["hit"]:
                        spec_hit_dist[sp]["hitDists"].append(dinfo["distFromBDKYards"])
                    else:
                        spec_hit_dist[sp]["missDists"].append(dinfo["distFromBDKYards"])

    spatial_summary = {}
    for sp, d in spec_hit_dist.items():
        hd, md = d["hitDists"], d["missDists"]
        spatial_summary[sp] = {
            "hitCountWithPos": len(hd),
            "hitDistMin": min(hd) if hd else None,
            "hitDistMedian": round(median(hd), 2) if hd else None,
            "hitDistMax": max(hd) if hd else None,
            "missCountWithPos": len(md),
            "missDistMin": min(md) if md else None,
            "missDistMedian": round(median(md), 2) if md else None,
            "missDistMax": max(md) if md else None,
        }

    # 5. Per-spec cumulative totals across 5 fights
    specs = ["Blood", "Arms", "Elemental", "Subtlety", "Holy"]
    cum_spec_mech = {}
    for sp in specs:
        cum_spec_mech[sp] = {}
        for m in ("barrel", "arc", "sever", "backhand", "poison_nova", "whirling_axes", "torrent"):
            cum_spec_mech[sp][m] = {
                "hits5Fights": sum(t["specMechTotals"][sp][m]["hits"] for t in teams_data),
                "raw5Fights": sum(t["specMechTotals"][sp][m]["totalRaw"] for t in teams_data),
                "amount5Fights": sum(t["specMechTotals"][sp][m]["totalAmount"] for t in teams_data),
                "absorbed5Fights": sum(t["specMechTotals"][sp][m]["totalAbsorbed"] for t in teams_data),
                "maxRawSingleHit": max(t["specMechTotals"][sp][m]["maxRaw"] for t in teams_data),
                "perFightRaw": [t["specMechTotals"][sp][m]["totalRaw"] for t in teams_data],
            }

    # 6. Interrupt counts across 5 teams
    total_interrupts = Counter()
    for t in teams_data:
        for k, v in t["poisonNova"]["interruptCounts"].items():
            total_interrupts[k] += v

    # 7. Rallying Cry and AMZ casts across 5 teams
    rally_casts = [
        {"team": t["teamId"], **x}
        for t in teams_data for x in t["teamCdLog"] if x["abilityID"] == 97462
    ]
    amz_casts = [
        {"team": t["teamId"], **x}
        for t in teams_data for x in t["teamCdLog"] if x["abilityID"] == 51052
    ]

    # 8. Defensive Stance absorb aggregate
    def_stance_total_abs = sum(t["defensiveStanceAudit"]["totalAbsorbAmount"] for t in teams_data)
    def_stance_barrel_abs = sum(t["defensiveStanceAudit"]["barrelAbsorbAmount"] for t in teams_data)
    def_stance_ratios = [r for t in teams_data for r in t["defensiveStanceAudit"]["allAbsorbRatios"]]

    # 9. Blood Shield absorb aggregate on 2140
    bs_by_skill_5 = defaultdict(lambda: {"count": 0, "amount": 0})
    for t in teams_data:
        for k, v in t["bloodDkTank"]["bloodShieldAbsorbsBySkill"].items():
            bs_by_skill_5[k]["count"] += v["count"]
            bs_by_skill_5[k]["amount"] += v["amount"]

    # 10. BDK melee share on 2140 across 5 fights
    bdk_melee_5 = sum(t["bloodDkTank"]["meleeRaw"] for t in teams_data)
    bdk_nonmelee_5 = sum(t["bloodDkTank"]["nonMeleeRaw"] for t in teams_data)

    # 11. P3 Barrel-Arc min gap per team
    p3_min_gaps = {}
    for t in teams_data:
        gaps = t["arcLightning"]["p3BarrelArcGaps"]
        p3_min_gaps[t["teamId"]] = min(gaps, key=lambda g: g["gapMs"]) if gaps else None

    # 12. Co-pulled Royal Berserker damage per team
    berserker_per_team = {}
    for t in teams_data:
        b_raw = sum(v["raw"] for k, v in t["addsDamage"].items() if "135167:" in k)
        b_bleed = sum(v["raw"] for k, v in t["addsDamage"].items() if "135167:" in k and "|1301851:" in k)
        all_adds_raw = sum(v["raw"] for v in t["addsDamage"].values())
        berserker_per_team[t["teamId"]] = {"berserkerAllRaw": b_raw, "bloodthirstyAxeRaw": b_bleed, "allAddsRaw": all_adds_raw}

    return {
        "encounterId": ENCOUNTER_ID,
        "sampleCount": len(teams_data),
        "durationsSec": durations,
        "durationMinSec": min(durations),
        "durationMaxSec": max(durations),
        "duplicatePlayers": duplicates,
        "barrelThrough": {
            "totalCasts267494": barrel_total_casts,
            "roundsWithHits": barrel_rounds_with_hits,
            "roundsZeroHits": barrel_rounds_zero_hits,
            "perTeamTotalRaw": [t["barrelThrough"]["totalRawAllPlayers"] for t in teams_data],
            "perTeamMaxHit": [t["barrelThrough"]["maxRawHit"] for t in teams_data],
            "bopCastsAllTeams": bop_summary,
            "dsCastsAllTeams": ds_summary,
        },
        "debilitatingBackhand": {
            "totalCasts": bh_total_casts,
            "bdkHits": bh_bdk_hits,
            "bdkParries": bh_bdk_parries,
            "bdkParriesWithDRW": bh_bdk_parries_with_drw,
            "bdkParriesWithoutDRW": bh_bdk_parries_without_drw,
            "bdkNonParriesWithDRW": bh_bdk_nonparries_with_drw,
            "bdkNonParriesWithoutDRW": bh_bdk_nonparries_without_drw,
            "nonBdkHits": bh_non_bdk_hits,
            "gapsToNextBarrelHitMs": bh_to_barrel_hit_gaps,
        },
        "arcLightning": {
            "totalCasts": arc_total_casts,
            "perTeamCasts": [t["arcLightning"]["castCount"] for t in teams_data],
            "perTeamTotalRaw": [t["arcLightning"]["totalRawAllPlayers"] for t in teams_data],
            "perTeamMaxHit": [t["arcLightning"]["maxRawHit"] for t in teams_data],
            "medianCastIntervalMs": round(median(arc_all_intervals), 1) if arc_all_intervals else None,
            "minCastIntervalMs": min(arc_all_intervals) if arc_all_intervals else None,
            "maxCastIntervalMs": max(arc_all_intervals) if arc_all_intervals else None,
            "roundsSplitBy80ms": arc_split_by_80ms,
            "spatialDistanceFromBDK": spatial_summary,
            "p3MinGapToBarrelPerTeam": p3_min_gaps,
        },
        "cumulativeSpecMechanics5Fights": cum_spec_mech,
        "interrupts5Fights": dict(total_interrupts),
        "rallyingCry5Fights": rally_casts,
        "amz5Fights": amz_casts,
        "defensiveStance5Fights": {
            "totalAbsorbAllSkills": def_stance_total_abs,
            "barrelAbsorb": def_stance_barrel_abs,
            "ratioMin": min(def_stance_ratios) if def_stance_ratios else None,
            "ratioMedian": round(median(def_stance_ratios), 4) if def_stance_ratios else None,
            "ratioMax": max(def_stance_ratios) if def_stance_ratios else None,
            "perTeamUptimePct": {t["teamId"]: t["defensiveStanceAudit"]["uptimePct"] for t in teams_data},
        },
        "bloodDk5FightsOn2140": {
            "meleeRaw5Fights": bdk_melee_5,
            "nonMeleeRaw5Fights": bdk_nonmelee_5,
            "meleeSharePct2140": round(100.0 * bdk_melee_5 / max(1, bdk_melee_5 + bdk_nonmelee_5), 2),
            "bloodShieldAbsorbsBySkill5Fights": dict(bs_by_skill_5),
            "holyBulwarkCastsOnBDKPerTeam": {t["teamId"]: len(t["bloodDkTank"]["holyBulwarkCastsOnBDK"]) for t in teams_data},
            "holyBulwarkBuffsOnBDKPerTeam": {t["teamId"]: len(t["bloodDkTank"]["holyBulwarkBuffsOnBDK"]) for t in teams_data},
        },
        "coPulledAddsPerTeam": berserker_per_team,
        "spellReflectionOnArc5Fights": {
            "totalCasts": sum(len(t["spellReflectionAudit"]) for t in teams_data),
            "p3Casts": sum(1 for t in teams_data for x in t["spellReflectionAudit"] if x["phase"] == "P3"),
            "reflectedArcCount": sum(1 for t in teams_data for x in t["spellReflectionAudit"] if x["reflectedArcLikely"]),
        },
        "barrelCancels5Fights": [
            {"team": t["teamId"], **x} for t in teams_data for x in t["barrelCancels"]
        ],
        "armsSelfHeals5Fights": {
            "impendingVictoryCount": sum(t["armsSelfHeals"]["impendingVictoryCount"] for t in teams_data),
            "impendingVictoryEff": sum(t["armsSelfHeals"]["impendingVictoryEff"] for t in teams_data),
            "secondWindCount": sum(t["armsSelfHeals"]["secondWindCount"] for t in teams_data),
            "healthPotionCount": sum(t["armsSelfHeals"]["healthPotionCount"] for t in teams_data),
        },
        "naturesGuardian5Fights": {
            "totalTriggers": sum(len(t["naturesGuardianHeals"]) for t in teams_data),
            "totalEffective": sum(h["amount"] for t in teams_data for h in t["naturesGuardianHeals"]),
            "totalOverheal": sum(h["overheal"] for t in teams_data for h in t["naturesGuardianHeals"]),
        },
        "purgatory5Fights": [
            {"team": t["teamId"], **x} for t in teams_data for x in t["deathsAndPurgatory"]["purgatoryEvents"]
        ],
    }


def main():
    samples = load_json(SAMPLES_PATH)
    teams_data = [analyze_team(s) for s in samples]
    agg = build_cohort_aggregates(teams_data)
    output = {
        "meta": {
            "script": "results/phase15/audit/council/verify_council.py",
            "encounterId": ENCOUNTER_ID,
            "encounterName": "The Council of Tribes",
            "note": "Independently computed directly from raw WCL JSON caches without calling battle_analysis/phase13/phase14 engine functions.",
        },
        "cohort": agg,
        "teams": teams_data,
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(output, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote {OUT_JSON} ({OUT_JSON.stat().st_size:,} bytes)")
    # Print concise executive summary to stdout
    print("\n=== COHORT SUMMARY ===")
    print("Durations (s):", agg["durationsSec"])
    print("Duplicate players:", agg["duplicatePlayers"])
    print("Barrel casts:", agg["barrelThrough"]["totalCasts267494"], "with hits:", agg["barrelThrough"]["roundsWithHits"], "zero-hit rounds:", len(agg["barrelThrough"]["roundsZeroHits"]))
    print("BoP casts:", len(agg["barrelThrough"]["bopCastsAllTeams"]), [(x["team"], round(x["castMs"]/1000, 1), x["targetSpec"]) for x in agg["barrelThrough"]["bopCastsAllTeams"]])
    print("DS casts:", len(agg["barrelThrough"]["dsCastsAllTeams"]), [(x["team"], round(x["castMs"]/1000, 1), x["targetSpec"]) for x in agg["barrelThrough"]["dsCastsAllTeams"]])
    print("Backhand:", agg["debilitatingBackhand"]["totalCasts"], "BDK parries:", agg["debilitatingBackhand"]["bdkParries"], "with DRW:", agg["debilitatingBackhand"]["bdkParriesWithDRW"], "without DRW:", agg["debilitatingBackhand"]["bdkParriesWithoutDRW"])
    print("Non-BDK Backhand hits:", len(agg["debilitatingBackhand"]["nonBdkHits"]))
    print("Arc casts:", agg["arcLightning"]["totalCasts"], "per team:", agg["arcLightning"]["perTeamCasts"], "median interval ms:", agg["arcLightning"]["medianCastIntervalMs"])
    print("Arc split by 80ms:", agg["arcLightning"]["roundsSplitBy80ms"])
    print("Arc spatial dist from BDK (yards):", json.dumps(agg["arcLightning"]["spatialDistanceFromBDK"], indent=2))
    print("Interrupts 5 fights:", agg["interrupts5Fights"])
    print("Rallying Cry:", [(x["team"], round(x["castMs"]/1000, 1)) for x in agg["rallyingCry5Fights"]])
    print("AMZ:", [(x["team"], round(x["castMs"]/1000, 1)) for x in agg["amz5Fights"]])
    print("Def Stance absorb:", agg["defensiveStance5Fights"])
    print("Overkills across 5 teams:", [(t["teamId"], len(t["deathsAndPurgatory"]["overkills"]), len(t["deathsAndPurgatory"]["purgatoryEvents"])) for t in teams_data])


if __name__ == "__main__":
    main()
