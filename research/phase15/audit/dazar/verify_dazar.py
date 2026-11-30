#!/usr/bin/env python3
"""
Standalone independent verification script for Phase 15 Audit:
Boss 4 - King Dazar (Encounter ID: 2143) in Kings' Rest (+24, Midnight Season 2).

STRICT INDEPENDENCE:
- Reads raw WCL JSON caches directly via paths in phase14/samples.json (key "2143").
- Does NOT import or call battle_analysis, phase13, or phase14 code.
- Persists complete recomputed statistics and exact raw event references to computed-stats.json.
"""

from collections import Counter, defaultdict
import json
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[4]
OUT_DIR = Path(__file__).resolve().parent
SAMPLES_PATH = ROOT / "phase14" / "samples.json"
ENCOUNTER_ID = 2143
EVIDENCE_ROOT = "/data/reportData/report"

# Known spell IDs for independent verification (verified against raw master-data.json at runtime)
DAZAR_SPELLS = {
    "blade_cast": {268586},
    "blade_dmg": {268587, 268589, 268590, 268591},
    "gilded_cast": {1303267},
    "gilded_dmg": {1303267},
    "searing_dmg": {1303374},
    "aerial_cast": {1303105},
    "aerial_dmg": {1303115},
    "quake_cast": {1303324},
    "quake_dmg": {1303327},
    "maul_cast": {1303488},
    "maul_dmg": {1303488, 1303490},
    "hunting_cast": {269231},
    "hunting_dmg": {1303039, 269230},
    "roar_cast": {269369},
    "spear_dmg": {1302945, 268796},
}

DAZAR_WINDOWS = {
    "blade":  {"npc": {136160}, "cast": {268586}, "dmg": {268587, 268589, 268590, 268591}, "win": (-50, 3000), "priority": "tank"},
    "gilded": {"npc": {136160}, "cast": {1303267}, "dmg": {1303267}, "win": (-50, 16200), "priority": "team"},
    "aerial": {"npc": {136160}, "cast": {1303105}, "dmg": {1303115}, "win": (-50, 2300), "priority": "target"},
    "quake":  {"npc": {136976}, "cast": {1303324}, "dmg": {1303327}, "win": (-50, 5500), "priority": "target"},
    "maul":   {"npc": {136976}, "cast": {1303488}, "dmg": {1303488, 1303490}, "win": (-50, 10500), "priority": "tank"},
    "hunting":{"npc": {136984}, "cast": {269231},  "dmg": {1303039, 269230}, "win": (-50, 5600), "priority": "target"},
}

PLAYER_SKILLS_WATCH = {
    # Subtlety Rogue
    1966: "Feint",
    31224: "Cloak of Shadows",
    5277: "Evasion",
    185311: "Crimson Vial",
    1856: "Vanish",
    1766: "Kick",
    36554: "Shadowstep",
    2983: "Sprint",
    408: "Kidney Shot",
    1833: "Cheap Shot",
    # Arms Warrior
    23920: "Spell Reflection",
    386208: "Defensive Stance",
    118038: "Die by the Sword",
    97462: "Rallying Cry",
    97463: "Rallying Cry (Buff)",
    202168: "Impending Victory",
    202166: "Impending Victory (Heal)",
    202147: "Second Wind",
    458245: "Second Wind (Heal)",
    6552: "Pummel",
    6544: "Heroic Leap",
    46968: "Shockwave",
    107570: "Storm Bolt",
    18499: "Berserker Rage",
    58984: "Shadowmeld",
    # Elemental Shaman
    108271: "Astral Shift",
    198103: "Earth Elemental",
    381755: "Primordial Bond",
    31616: "Nature's Guardian",
    8004: "Healing Surge",
    57994: "Wind Shear",
    2645: "Ghost Wolf",
    79206: "Spiritwalker's Grace",
    192063: "Gust of Wind",
    58875: "Spirit Walk",
    192077: "Wind Rush Totem",
    192058: "Capacitor Totem",
    51490: "Thunderstorm",
    51485: "Earthgrab Totem",
    51886: "Cleanse Spirit",
    383013: "Poison Cleansing Totem",
    370: "Purge",
    108270: "Stone Bulwark Totem",
    # Blood Death Knight
    55233: "Vampiric Blood",
    49028: "Dancing Rune Weapon (Cast)",
    81256: "Dancing Rune Weapon (Buff)",
    48792: "Icebound Fortitude",
    49039: "Lichborne",
    48707: "Anti-Magic Shell",
    51052: "Anti-Magic Zone (Cast)",
    145629: "Anti-Magic Zone (Buff)",
    49998: "Death Strike (Cast)",
    45470: "Death Strike (Heal)",
    48743: "Death Pact",
    195181: "Bone Shield",
    77535: "Blood Shield",
    391527: "Umbilicus Eternus",
    206967: "Will of the Necropolis",
    434034: "Sanguine Ground",
    207203: "Frost Shield / Permafrost",
    326808: "Rune of Sanguination",
    47528: "Mind Freeze",
    49576: "Death Grip",
    108199: "Gorefiend's Grasp",
    48265: "Death's Advance",
    207167: "Blinding Sleet",
    61999: "Raise Ally",
    # Holy Paladin
    31884: "Avenging Wrath",
    31821: "Aura Mastery",
    1291894: "Soulcoil Barrier (Cast)",
    1307578: "Soulcoil Barrier (Buff/Absorb)",
    6940: "Blessing of Sacrifice",
    1022: "Blessing of Protection",
    432459: "Holy Bulwark (Cast)",
    432496: "Holy Bulwark (Buff)",
    432607: "Holy Bulwark (Absorb)",
    432472: "Sacred Weapon",
    633: "Lay on Hands",
    642: "Divine Shield",
    498: "Divine Protection",
    4987: "Cleanse",
    96231: "Rebuke",
    1044: "Blessing of Freedom",
    190784: "Divine Steed",
    1295247: "Health Potion",
}


def read_json(path: Path):
    return json.loads(path.read_bytes())


def load_team_cache(sample: dict):
    code = sample["code"]
    fight_id = sample["fight"]
    cache_dir = ROOT / sample["pulls"][str(ENCOUNTER_ID)]

    fights_doc = read_json(cache_dir / "fights.json")
    rep_f = fights_doc["data"]["reportData"]["report"]
    fight = next(f for f in rep_f["fights"] if f["id"] == fight_id)
    pull = next(p for p in fight["dungeonPulls"] if p["encounterID"] == ENCOUNTER_ID)

    master_doc = read_json(cache_dir / "master-data.json")
    rep_m = master_doc["data"]["reportData"]["report"]
    master = rep_m["masterData"]

    revisions = {rep_f.get("revision"), rep_m.get("revision")}
    pagination_ok = True
    streams = {}

    for prefix in ("casts-enemies", "casts-friendlies", "damage-taken", "healing", "buffs"):
        pages = sorted(cache_dir.glob(f"{prefix}-*.json"), key=lambda p: int(p.stem.rsplit("-", 1)[1]))
        evs = []
        last_next = "UNSET"
        for p in pages:
            doc = read_json(p)
            rep = doc["data"]["reportData"]["report"]
            revisions.add(rep.get("revision"))
            ev_block = rep["events"]
            last_next = ev_block.get("nextPageTimestamp")
            for idx, e in enumerate(ev_block["data"]):
                e_copy = dict(e)
                e_copy["_ref"] = f"{code}/{fight_id}/{pull['id']}/{p.name}#{EVIDENCE_ROOT}/events/data/{idx}"
                evs.append(e_copy)
        if last_next is not None:
            pagination_ok = False
        streams[prefix] = evs

    actors_by_id = {a["id"]: a for a in master["actors"]}
    abilities_by_id = {a["gameID"]: a["name"] for a in master["abilities"]}
    party = {}
    for aid, spec in zip(fight["friendlyPlayers"], fight["friendlySpecs"]):
        a = actors_by_id[aid]
        party[aid] = {
            "id": aid,
            "name": a["name"],
            "server": a.get("server"),
            "class": a.get("subType"),
            "spec": spec,
        }
    spec_to_aid = {v["spec"]: k for k, v in party.items()}

    return {
        "team": sample["id"],
        "code": code,
        "fightId": fight_id,
        "pullId": pull["id"],
        "cacheDir": str(cache_dir.relative_to(ROOT)),
        "keystoneLevel": fight.get("keystoneLevel"),
        "kill": bool(fight.get("kill") and pull.get("kill")),
        "gameVersion": master.get("gameVersion"),
        "logVersion": master.get("logVersion"),
        "revisionsConsistent": len(revisions) == 1,
        "paginationComplete": pagination_ok,
        "startTime": pull["startTime"],
        "endTime": pull["endTime"],
        "durationMs": pull["endTime"] - pull["startTime"],
        "party": party,
        "specToAid": spec_to_aid,
        "enemyNPCs": pull.get("enemyNPCs", []),
        "actors": actors_by_id,
        "abilities": abilities_by_id,
        "streams": streams,
    }


def build_buff_intervals(buff_events, party_ids):
    """Independently reconstruct buff intervals (and stack timeline) from raw buff events."""
    active = {}
    intervals = []
    stack_events = defaultdict(list)  # (targetID, abilityGameID) -> list of (ts, type, stack, ref)

    for e in buff_events:
        tid = e.get("targetID")
        if tid not in party_ids:
            continue
        aid = e.get("abilityGameID")
        sid = e.get("sourceID")
        etype = e.get("type")
        ts = e["timestamp"]

        if etype in ("applybuff", "applybuffstack", "removebuffstack", "removebuff", "refreshbuff"):
            stack_events[(tid, aid)].append({
                "timestamp": ts,
                "type": etype,
                "stack": e.get("stack"),
                "absorb": e.get("absorb"),
                "ref": e["_ref"],
            })

        if etype not in ("applybuff", "refreshbuff", "removebuff"):
            continue

        key = (sid, tid, aid)
        iv = active.get(key)
        if etype == "applybuff":
            if iv is not None:
                # Close previous unclosed interval cleanly
                iv["end"] = ts
            iv = {"sourceID": sid, "targetID": tid, "abilityID": aid, "start": ts, "end": None, "events": [e]}
            intervals.append(iv)
            active[key] = iv
        elif etype == "refreshbuff":
            if iv is None:
                iv = {"sourceID": sid, "targetID": tid, "abilityID": aid, "start": None, "end": None, "events": [e]}
                intervals.append(iv)
                active[key] = iv
            else:
                iv["events"].append(e)
        elif etype == "removebuff":
            if iv is None:
                iv = {"sourceID": sid, "targetID": tid, "abilityID": aid, "start": None, "end": ts, "events": [e]}
                intervals.append(iv)
            else:
                iv["end"] = ts
                iv["events"].append(e)
                del active[key]

    return intervals, stack_events


def is_buff_active(intervals_by_ta, tid, aid, ts, snapshot_str=""):
    """Check both interval coverage and raw damage event buffs snapshot string."""
    in_snap = str(aid) in (snapshot_str.split(".") if snapshot_str else [])
    in_iv = False
    matched_iv = None
    for iv in intervals_by_ta.get((tid, aid), []):
        s, e = iv["start"], iv["end"]
        if (s is None or ts >= s) and (e is None or ts <= e):
            in_iv = True
            matched_iv = iv
            break
    return in_snap or in_iv, in_snap, in_iv, matched_iv


def cluster_pulses(hits, tol_ms):
    pulses = []
    for h in sorted(hits, key=lambda x: x["timestamp"]):
        if not pulses or h["timestamp"] - pulses[-1][0]["timestamp"] > tol_ms:
            pulses.append([h])
        else:
            pulses[-1].append(h)
    return pulses


def assign_waves(casts, hits, win_lo, win_hi, tol_ms=80):
    waves = [{"cast": c, "hits": []} for c in sorted(casts, key=lambda x: x["timestamp"])]
    unmatched = []
    for h in sorted(hits, key=lambda x: x["timestamp"]):
        cands = [
            w for w in waves
            if h["sourceID"] == w["cast"]["sourceID"]
            and win_lo <= h["timestamp"] - w["cast"]["timestamp"] <= win_hi
        ]
        if len(cands) == 1:
            cands[0]["hits"].append(h)
        else:
            unmatched.append(h)
    for idx, w in enumerate(waves, 1):
        w["round"] = idx
        w["pulses_80"] = cluster_pulses(w["hits"], 80)
        w["pulses_100"] = cluster_pulses(w["hits"], 100)
        w["pulses"] = w["pulses_80"] if tol_ms == 80 else w["pulses_100"]
    return waves, unmatched


def raw_dmg(h):
    return h.get("amount", 0) + h.get("absorbed", 0)


def get_bone_shield_stacks_at(stack_events, tid, ts):
    """Reconstruct Bone Shield (195181) stack count immediately prior to or at ts."""
    evs = stack_events.get((tid, 195181), [])
    stacks = None
    last_ev = None
    for e in evs:
        if e["timestamp"] <= ts:
            t = e["type"]
            if t == "applybuff":
                stacks = e.get("stack", 1) if e.get("stack") is not None else 1
            elif t in ("applybuffstack", "removebuffstack"):
                stacks = e.get("stack")
            elif t == "removebuff":
                stacks = 0
            last_ev = e
        else:
            break
    return stacks, last_ev


def extract_rp(event):
    """Extract Runic Power (type=6 in WCL classResources) from a raw event."""
    for cr in event.get("classResources", []):
        if cr.get("type") == 6:
            return {"amount": cr.get("amount"), "max": cr.get("max")}
    return None


def analyze_team(data):
    team = data["team"]
    start = data["startTime"]
    end = data["endTime"]
    party = data["party"]
    party_ids = set(party.keys())
    spec_to_aid = data["specToAid"]
    abilities = data["abilities"]
    actors = data["actors"]
    streams = data["streams"]

    enemy_npcs_by_gid = defaultdict(set)
    all_enemy_ids = {-1}
    enemy_npc_list = []
    for npc in data["enemyNPCs"]:
        enemy_npcs_by_gid[npc["gameID"]].add(npc["id"])
        all_enemy_ids.add(npc["id"])
        enemy_npc_list.append({
            "id": npc["id"],
            "gameID": npc["gameID"],
            "name": actors.get(npc["id"], {}).get("name"),
            "minInstance": npc.get("minimumInstanceID"),
            "maxInstance": npc.get("maximumInstanceID"),
        })

    # Inventory ALL enemy casts/begincasts and ALL enemy damage spells
    enemy_cast_inventory = Counter()
    enemy_begincast_inventory = Counter()
    enemy_cast_timeline = defaultdict(list)
    for e in streams["casts-enemies"]:
        sid = e.get("sourceID")
        aid = e.get("abilityGameID")
        sname = actors.get(sid, {}).get("name", str(sid))
        sgid = actors.get(sid, {}).get("gameID")
        aname = abilities.get(aid, str(aid))
        key = f"{sgid}:{sname}|{aid}:{aname}"
        if e["type"] == "cast":
            enemy_cast_inventory[key] += 1
        elif e["type"] == "begincast":
            enemy_begincast_inventory[key] += 1
        enemy_cast_timeline[key].append({
            "type": e["type"],
            "relMs": e["timestamp"] - start,
            "targetID": e.get("targetID"),
            "targetSpec": party.get(e.get("targetID"), {}).get("spec"),
            "ref": e["_ref"],
        })

    enemy_damage_inventory = defaultdict(lambda: {"hits": 0, "amount": 0, "absorbed": 0, "raw": 0, "maxRaw": 0, "targets": Counter()})
    all_party_damage = [e for e in streams["damage-taken"] if e["type"] == "damage" and e.get("targetID") in party_ids]
    for e in all_party_damage:
        sid = e.get("sourceID")
        aid = e.get("abilityGameID")
        sname = actors.get(sid, {}).get("name", "Environment" if sid == -1 else str(sid))
        sgid = actors.get(sid, {}).get("gameID", 0 if sid == -1 else None)
        aname = abilities.get(aid, str(aid))
        key = f"{sgid}:{sname}|{aid}:{aname}"
        rec = enemy_damage_inventory[key]
        r = raw_dmg(e)
        rec["hits"] += 1
        rec["amount"] += e.get("amount", 0)
        rec["absorbed"] += e.get("absorbed", 0)
        rec["raw"] += r
        if r > rec["maxRaw"]:
            rec["maxRaw"] = r
        rec["targets"][party[e["targetID"]]["spec"]] += 1

    # Buff intervals and stack events
    buff_intervals, stack_events = build_buff_intervals(streams["buffs"], party_ids)
    intervals_by_ta = defaultdict(list)
    for iv in buff_intervals:
        intervals_by_ta[(iv["targetID"], iv["abilityID"])].append(iv)

    # Friendly casts indexed
    friendly_casts = [e for e in streams["casts-friendlies"] if e["type"] == "cast" and e.get("sourceID") in party_ids]
    casts_by_actor_spell = defaultdict(list)
    for c in friendly_casts:
        casts_by_actor_spell[(c["sourceID"], c["abilityGameID"])].append(c)

    # Absorbs indexed
    all_absorbs = [e for e in streams["healing"] if e["type"] == "absorbed" and e.get("targetID") in party_ids]
    all_heals = [e for e in streams["healing"] if e["type"] == "heal" and e.get("targetID") in party_ids]

    # 1. Deaths and lethal/near-death events
    deaths = []
    for e in all_party_damage:
        if e.get("overkill", 0) > 0 or (e.get("hitPoints") == 0 and e.get("amount", 0) > 0):
            tid = e["targetID"]
            ts = e["timestamp"]
            # Gather 15s preceding damage and healing + active buffs
            recent_dmg = [
                {
                    "relMs": d["timestamp"] - start,
                    "abilityID": d["abilityGameID"],
                    "ability": abilities.get(d["abilityGameID"]),
                    "amount": d.get("amount", 0),
                    "absorbed": d.get("absorbed", 0),
                    "overkill": d.get("overkill", 0),
                    "hitPoints": d.get("hitPoints"),
                    "maxHitPoints": d.get("maxHitPoints"),
                    "buffs": d.get("buffs", ""),
                    "ref": d["_ref"],
                }
                for d in all_party_damage
                if d["targetID"] == tid and ts - 15000 <= d["timestamp"] <= ts + 2000
            ]
            recent_heals = [
                {
                    "relMs": h["timestamp"] - start,
                    "sourceSpec": party.get(h["sourceID"], {}).get("spec", actors.get(h["sourceID"], {}).get("name")),
                    "abilityID": h["abilityGameID"],
                    "ability": abilities.get(h["abilityGameID"]),
                    "amount": h.get("amount", 0),
                    "overheal": h.get("overheal", 0),
                    "ref": h["_ref"],
                }
                for h in all_heals
                if h["targetID"] == tid and ts - 10000 <= h["timestamp"] <= ts + 2000
            ]
            # Check battle rez (Raise Ally 61999)
            brez = [
                {"relMs": c["timestamp"] - start, "sourceSpec": party[c["sourceID"]]["spec"], "abilityID": c["abilityGameID"], "ref": c["_ref"]}
                for c in friendly_casts
                if c["abilityGameID"] in (61999, 20484, 391054) and c["timestamp"] >= ts
            ]
            deaths.append({
                "spec": party[tid]["spec"],
                "player": party[tid]["name"],
                "relMs": ts - start,
                "abilityID": e["abilityGameID"],
                "ability": abilities.get(e["abilityGameID"]),
                "amount": e.get("amount", 0),
                "absorbed": e.get("absorbed", 0),
                "overkill": e.get("overkill", 0),
                "hitPoints": e.get("hitPoints"),
                "maxHitPoints": e.get("maxHitPoints"),
                "buffs": e.get("buffs", ""),
                "ref": e["_ref"],
                "recentDamage": recent_dmg,
                "recentHeals": recent_heals,
                "battleRezAfter": brez,
            })

    # 2. Reconstruct all 6 windowed mechanics
    mech_waves = {}
    tolerance_diffs = []
    for mkey, cfg in DAZAR_WINDOWS.items():
        actor_ids = set()
        for gid in cfg["npc"]:
            actor_ids |= enemy_npcs_by_gid[gid]
        m_casts = [e for e in streams["casts-enemies"] if e["type"] == "cast" and e["sourceID"] in actor_ids and e["abilityGameID"] in cfg["cast"]]
        m_hits = [e for e in all_party_damage if e["sourceID"] in actor_ids and e["abilityGameID"] in cfg["dmg"]]
        waves, unmatched = assign_waves(m_casts, m_hits, cfg["win"][0], cfg["win"][1], tol_ms=80)
        mech_waves[mkey] = {"waves": waves, "unmatched": unmatched, "actorIds": sorted(actor_ids)}
        for w in waves:
            if len(w["pulses_80"]) != len(w["pulses_100"]):
                tolerance_diffs.append({
                    "mechanic": mkey,
                    "round": w["round"],
                    "pulses80": len(w["pulses_80"]),
                    "pulses100": len(w["pulses_100"]),
                    "castRelMs": w["cast"]["timestamp"] - start,
                    "castRef": w["cast"]["_ref"],
                    "hitCount": len(w["hits"]),
                })

    # 3. Deep-dive Gilded Destruction (1303267)
    gilded_rounds = []
    rogue_aid = spec_to_aid["Subtlety"]
    bdk_aid = spec_to_aid["Blood"]
    arms_aid = spec_to_aid["Arms"]
    ele_aid = spec_to_aid["Elemental"]
    holy_aid = spec_to_aid["Holy"]

    for w in mech_waves["gilded"]["waves"]:
        c_ts = w["cast"]["timestamp"]
        hits = w["hits"]
        first_ts = hits[0]["timestamp"] if hits else c_ts
        last_ts = hits[-1]["timestamp"] if hits else c_ts
        per_player = {}
        for aid, info in party.items():
            phits = [h for h in hits if h["targetID"] == aid]
            initial_hits = [h for h in phits if not h.get("tick")]
            tick_hits = [h for h in phits if h.get("tick")]
            p_first = phits[0]["timestamp"] if phits else None
            p_last = phits[-1]["timestamp"] if phits else None

            # Check key defensives
            def check_skill(cast_id, buff_id, source_aid=None):
                src = aid if source_aid is None else source_aid
                nearby_casts = [
                    c for c in casts_by_actor_spell.get((src, cast_id), [])
                    if c_ts - 10000 <= c["timestamp"] <= last_ts + 5000
                ]
                cov_hits = 0
                for h in phits:
                    act, _, _, _ = is_buff_active(intervals_by_ta, aid, buff_id, h["timestamp"], h.get("buffs", ""))
                    if act:
                        cov_hits += 1
                cast_rels = [
                    {"castRelMs": c["timestamp"] - start, "relToFirstHitMs": (c["timestamp"] - p_first) if p_first else None, "relToBossCastMs": c["timestamp"] - c_ts, "ref": c["_ref"]}
                    for c in nearby_casts
                ]
                return {"coveredHits": cov_hits, "totalHits": len(phits), "casts": cast_rels}

            # Absorbs matched to this player's gilded hits
            p_absorbs = Counter()
            for ab in all_absorbs:
                if ab["targetID"] == aid and ab.get("extraAbilityGameID") == 1303267:
                    if any(abs(ab["timestamp"] - h["timestamp"]) <= 80 for h in phits):
                        p_absorbs[ab["abilityGameID"]] += ab.get("amount", 0)

            hit_details = []
            if len(phits) <= 4 or w["round"] >= 5:
                for h in phits:
                    hit_details.append({
                        "relMs": h["timestamp"] - start,
                        "tick": bool(h.get("tick", False)),
                        "hitType": h.get("hitType"),
                        "amount": h.get("amount", 0),
                        "absorbed": h.get("absorbed", 0),
                        "unmitigatedAmount": h.get("unmitigatedAmount"),
                        "mitigated": h.get("mitigated"),
                        "hasCloak": "31224" in h.get("buffs", "").split("."),
                        "hasAMS": "48707" in h.get("buffs", "").split("."),
                        "hasSpellReflect": "23920" in h.get("buffs", "").split("."),
                        "ref": h["_ref"],
                    })

            per_player[info["spec"]] = {
                "hits": len(phits),
                "initialHits": len(initial_hits),
                "tickHits": len(tick_hits),
                "rawDamage": sum(raw_dmg(h) for h in phits),
                "amount": sum(h.get("amount", 0) for h in phits),
                "absorbed": sum(h.get("absorbed", 0) for h in phits),
                "maxHit": max((raw_dmg(h) for h in phits), default=0),
                "firstHitRelMs": (p_first - start) if p_first else None,
                "lastHitRelMs": (p_last - start) if p_last else None,
                "spanMs": (p_last - p_first) if (p_first and p_last) else 0,
                "remainingFightMsAfterCast": end - c_ts,
                "absorbsBySpell": {f"{k}:{abilities.get(k, k)}": v for k, v in p_absorbs.items()},
                "hitDetails": hit_details,
                "skills": {
                    "cloak": check_skill(31224, 31224) if info["spec"] == "Subtlety" else None,
                    "feint": check_skill(1966, 1966) if info["spec"] == "Subtlety" else None,
                    "crimsonVial": check_skill(185311, 185311) if info["spec"] == "Subtlety" else None,
                    "ams": check_skill(48707, 48707) if info["spec"] == "Blood" else None,
                    "vampBlood": check_skill(55233, 55233) if info["spec"] == "Blood" else None,
                    "spellReflect": check_skill(23920, 23920) if info["spec"] == "Arms" else None,
                    "defStance": check_skill(386208, 386208) if info["spec"] == "Arms" else None,
                    "dbts": check_skill(118038, 118038) if info["spec"] == "Arms" else None,
                    "astralShift": check_skill(108271, 108271) if info["spec"] == "Elemental" else None,
                    "earthEle": check_skill(198103, 381755) if info["spec"] == "Elemental" else None,
                    "holyBulwark": check_skill(432459, 432496, holy_aid),
                    "sac": check_skill(6940, 6940, holy_aid),
                    "soulcoil": check_skill(1291894, 1307578, holy_aid),
                    "amz": check_skill(51052, 145629, bdk_aid),
                    "rally": check_skill(97462, 97463, arms_aid),
                    "divineShield": check_skill(642, 642) if info["spec"] == "Holy" else None,
                },
            }

        # Check Holy Paladin healer CDs (Wings 31884, AM 31821, Soulcoil 1291894) overlapping this round
        healer_cds = {}
        for label, cid, bid in [("wings", 31884, 31884), ("auraMastery", 31821, 31821), ("soulcoil", 1291894, 1307578), ("divineShield", 642, 642)]:
            ivs = [
                iv for iv in intervals_by_ta.get((holy_aid, bid), [])
                if (iv["start"] is None or iv["start"] <= last_ts) and (iv["end"] is None or iv["end"] >= first_ts)
            ]
            casts_near = [
                {"castRelMs": c["timestamp"] - start, "ref": c["_ref"]}
                for c in casts_by_actor_spell.get((holy_aid, cid), [])
                if first_ts - 22000 <= c["timestamp"] <= last_ts + 2000
            ]
            # For Soulcoil, check across ALL targets
            if bid == 1307578:
                ivs = [
                    iv for tid in party_ids for iv in intervals_by_ta.get((tid, bid), [])
                    if (iv["start"] is None or iv["start"] <= last_ts) and (iv["end"] is None or iv["end"] >= first_ts)
                ]
            healer_cds[label] = {
                "overlapsWindow": len(ivs) > 0,
                "intervalCount": len(ivs),
                "nearbyCasts": casts_near,
            }

        gilded_rounds.append({
            "round": w["round"],
            "castRelMs": c_ts - start,
            "castRef": w["cast"]["_ref"],
            "firstHitRelMs": first_ts - start,
            "lastHitRelMs": last_ts - start,
            "spanMs": last_ts - first_ts,
            "remainingFightAfterCastMs": end - c_ts,
            "pulses80": len(w["pulses_80"]),
            "pulses100": len(w["pulses_100"]),
            "totalHits": len(hits),
            "totalRawDamage": sum(raw_dmg(h) for h in hits),
            "maxHit": max((raw_dmg(h) for h in hits), default=0),
            "healerCDs": healer_cds,
            "players": per_player,
        })

    # 4. Blade Combo + Savage Maul + Gilded overlap analysis (BDK deep dive)
    blade_rounds = []
    for w in mech_waves["blade"]["waves"]:
        hits = w["hits"]
        first_ts = hits[0]["timestamp"] if hits else w["cast"]["timestamp"]
        last_ts = hits[-1]["timestamp"] if hits else first_ts
        bdk_hits = [h for h in hits if h["targetID"] == bdk_aid]

        # Check which Maul and Gilded rounds overlap this Blade round
        ov_mauls = []
        for mw in mech_waves["maul"]["waves"]:
            if not mw["hits"]:
                continue
            mf, ml = mw["hits"][0]["timestamp"], mw["hits"][-1]["timestamp"]
            gap = max(mf, first_ts) - min(ml, last_ts)  # negative means overlap
            if gap <= 5000:
                ov_mauls.append({
                    "maulRound": mw["round"],
                    "maulFirstRelMs": mf - start,
                    "maulLastRelMs": ml - start,
                    "overlapMs": max(0, min(ml, last_ts) - max(mf, first_ts)),
                    "gapMs": first_ts - ml if first_ts > ml else (mf - last_ts if mf > last_ts else -(min(ml, last_ts) - max(mf, first_ts))),
                })
        ov_gildeds = []
        for gw in mech_waves["gilded"]["waves"]:
            if not gw["hits"]:
                continue
            gf, gl = gw["hits"][0]["timestamp"], gw["hits"][-1]["timestamp"]
            if max(gf, first_ts) - min(gl, last_ts) <= 5000:
                ov_gildeds.append({
                    "gildedRound": gw["round"],
                    "gildedFirstRelMs": gf - start,
                    "gildedLastRelMs": gl - start,
                    "overlapMs": max(0, min(gl, last_ts) - max(gf, first_ts)),
                })

        # Per-hit parry / DRW / buffs / resources / absorbs
        hit_rows = []
        parries_total = 0
        parries_with_drw = 0
        parries_without_drw = 0
        for h in bdk_hits:
            drw_act, drw_snap, drw_iv, _ = is_buff_active(intervals_by_ta, bdk_aid, 81256, h["timestamp"], h.get("buffs", ""))
            is_parry = h.get("hitType") == 8
            if is_parry:
                parries_total += 1
                if drw_act:
                    parries_with_drw += 1
                else:
                    parries_without_drw += 1
            bs_stacks, _ = get_bone_shield_stacks_at(stack_events, bdk_aid, h["timestamp"])
            hit_rows.append({
                "relMs": h["timestamp"] - start,
                "abilityID": h["abilityGameID"],
                "ability": abilities.get(h["abilityGameID"]),
                "hitType": h.get("hitType"),
                "isParry": is_parry,
                "drwActive": drw_act,
                "amount": h.get("amount", 0),
                "absorbed": h.get("absorbed", 0),
                "raw": raw_dmg(h),
                "unmitigatedAmount": h.get("unmitigatedAmount"),
                "mitigated": h.get("mitigated"),
                "hitPoints": h.get("hitPoints"),
                "maxHitPoints": h.get("maxHitPoints"),
                "hpPct": round(100.0 * h["hitPoints"] / h["maxHitPoints"], 1) if h.get("maxHitPoints") else None,
                "runicPower": extract_rp(h),
                "boneShieldStacks": bs_stacks,
                "ref": h["_ref"],
            })

        # Buff coverages on Blade Combo hits
        bdk_def_cov = {}
        for label, bid in [
            ("vampBlood", 55233), ("drw", 81256), ("ibf", 48792), ("lichborne", 49039),
            ("boneShield", 195181), ("sanguineGround", 434034), ("rally", 97463),
            ("sac", 6940), ("holyBulwark", 432496), ("soulcoil", 1307578),
        ]:
            cov = sum(1 for h in bdk_hits if is_buff_active(intervals_by_ta, bdk_aid, bid, h["timestamp"], h.get("buffs", ""))[0])
            bdk_def_cov[label] = cov

        # Absorbs on Blade hits
        blade_abs = defaultdict(lambda: {"count": 0, "amount": 0, "events": []})
        for ab in all_absorbs:
            if ab["targetID"] == bdk_aid and ab.get("extraAbilityGameID") in DAZAR_SPELLS["blade_dmg"]:
                matched_h = [h for h in bdk_hits if abs(ab["timestamp"] - h["timestamp"]) <= 80 and h["abilityGameID"] == ab["extraAbilityGameID"]]
                if matched_h:
                    h0 = matched_h[0]
                    rec = blade_abs[f"{ab['abilityGameID']}:{abilities.get(ab['abilityGameID'], ab['abilityGameID'])}"]
                    rec["count"] += 1
                    rec["amount"] += ab.get("amount", 0)
                    rec["events"].append({
                        "relMs": ab["timestamp"] - start,
                        "amount": ab.get("amount", 0),
                        "hitAmount": h0.get("amount", 0),
                        "hitAbsorbed": h0.get("absorbed", 0),
                        "hitUnmitigated": h0.get("unmitigatedAmount"),
                        "hpAtHit": h0.get("hitPoints"),
                        "maxHp": h0.get("maxHitPoints"),
                        "hpPct": round(100.0 * h0["hitPoints"] / h0["maxHitPoints"], 1) if h0.get("maxHitPoints") else None,
                        "ref": ab["_ref"],
                    })

        # Death Pact / Lay on Hands near Blade
        dp_near = [
            {"relMs": h["timestamp"] - start, "amount": h.get("amount", 0), "overheal": h.get("overheal", 0), "ref": h["_ref"]}
            for h in all_heals
            if h["targetID"] == bdk_aid and h["abilityGameID"] == 48743 and first_ts - 10000 <= h["timestamp"] <= last_ts + 5000
        ]
        loh_near = [
            {"relMs": h["timestamp"] - start, "amount": h.get("amount", 0), "overheal": h.get("overheal", 0), "ref": h["_ref"]}
            for h in all_heals
            if h["targetID"] == bdk_aid and h["abilityGameID"] == 633 and first_ts - 10000 <= h["timestamp"] <= last_ts + 5000
        ]

        # Death Strike before/during/after (using positive-damage bounds like analyzer)
        pos_ts = [h["timestamp"] for h in bdk_hits if h.get("amount", 0) > 0]
        h_first, h_last = (pos_ts[0], pos_ts[-1]) if pos_ts else (first_ts, last_ts)
        ds_phases = {"before": [], "during": [], "after": []}
        for h in all_heals:
            if h["targetID"] == bdk_aid and h["abilityGameID"] == 45470:
                t = h["timestamp"]
                if h_first - 10000 <= t <= min(end, h_last + 5000):
                    ph = "before" if t < h_first else "after" if t > h_last else "during"
                    ds_phases[ph].append({
                        "relMs": t - start,
                        "amount": h.get("amount", 0),
                        "overheal": h.get("overheal", 0),
                        "ref": h["_ref"],
                    })

        blade_rounds.append({
            "round": w["round"],
            "castRelMs": w["cast"]["timestamp"] - start,
            "castRef": w["cast"]["_ref"],
            "firstHitRelMs": first_ts - start,
            "lastHitRelMs": last_ts - start,
            "hitsCount": len(bdk_hits),
            "totalRawDamage": sum(raw_dmg(h) for h in bdk_hits),
            "totalAmount": sum(h.get("amount", 0) for h in bdk_hits),
            "totalAbsorbed": sum(h.get("absorbed", 0) for h in bdk_hits),
            "maxHitRaw": max((raw_dmg(h) for h in bdk_hits), default=0),
            "parriesTotal": parries_total,
            "parriesWithDRW": parries_with_drw,
            "parriesWithoutDRW": parries_without_drw,
            "overlappingMauls": ov_mauls,
            "overlappingGildeds": ov_gildeds,
            "defCoverage": bdk_def_cov,
            "absorbs": dict(blade_abs),
            "deathPactNear": dp_near,
            "layOnHandsNear": loh_near,
            "deathStrikes": ds_phases,
            "hits": hit_rows,
        })

    # Savage Maul rounds (BDK)
    maul_rounds = []
    for w in mech_waves["maul"]["waves"]:
        hits = w["hits"]
        first_ts = hits[0]["timestamp"] if hits else w["cast"]["timestamp"]
        last_ts = hits[-1]["timestamp"] if hits else first_ts
        bdk_hits = [h for h in hits if h["targetID"] == bdk_aid]
        pos_ts = [h["timestamp"] for h in bdk_hits if h.get("amount", 0) > 0]
        h_first, h_last = (pos_ts[0], pos_ts[-1]) if pos_ts else (first_ts, last_ts)
        ds_phases = {"before": [], "during": [], "after": []}
        for h in all_heals:
            if h["targetID"] == bdk_aid and h["abilityGameID"] == 45470:
                t = h["timestamp"]
                if h_first - 10000 <= t <= min(end, h_last + 5000):
                    ph = "before" if t < h_first else "after" if t > h_last else "during"
                    ds_phases[ph].append({
                        "relMs": t - start,
                        "amount": h.get("amount", 0),
                        "overheal": h.get("overheal", 0),
                        "ref": h["_ref"],
                    })
        maul_abs = Counter()
        for ab in all_absorbs:
            if ab["targetID"] == bdk_aid and ab.get("extraAbilityGameID") in DAZAR_SPELLS["maul_dmg"]:
                if any(abs(ab["timestamp"] - h["timestamp"]) <= 80 for h in bdk_hits):
                    maul_abs[f"{ab['abilityGameID']}:{abilities.get(ab['abilityGameID'], ab['abilityGameID'])}"] += ab.get("amount", 0)
        maul_def = {}
        for label, bid in [("vampBlood", 55233), ("drw", 81256), ("ibf", 48792), ("lichborne", 49039), ("boneShield", 195181), ("sac", 6940), ("holyBulwark", 432496), ("rally", 97463)]:
            maul_def[label] = sum(1 for h in bdk_hits if is_buff_active(intervals_by_ta, bdk_aid, bid, h["timestamp"], h.get("buffs", ""))[0])
        maul_rounds.append({
            "round": w["round"],
            "castRelMs": w["cast"]["timestamp"] - start,
            "firstHitRelMs": first_ts - start,
            "lastHitRelMs": last_ts - start,
            "spanMs": last_ts - first_ts,
            "hitsCount": len(bdk_hits),
            "totalRawDamage": sum(raw_dmg(h) for h in bdk_hits),
            "defCoverage": maul_def,
            "absorbs": dict(maul_abs),
            "deathStrikes": ds_phases,
        })

    # Check Death Strike double counting across Blade, Maul, and Gilded windows!
    ds_blade_refs = set()
    ds_maul_refs = set()
    ds_gilded_refs = set()
    for br in blade_rounds:
        for ph in ("before", "during", "after"):
            for x in br["deathStrikes"][ph]:
                ds_blade_refs.add(x["ref"])
    for mr in maul_rounds:
        for ph in ("before", "during", "after"):
            for x in mr["deathStrikes"][ph]:
                ds_maul_refs.add(x["ref"])
    for gw in mech_waves["gilded"]["waves"]:
        ghits = [h for h in gw["hits"] if h["targetID"] == bdk_aid]
        if not ghits:
            continue
        pos = [h["timestamp"] for h in ghits if h.get("amount", 0) > 0]
        hf, hl = (pos[0], pos[-1]) if pos else (ghits[0]["timestamp"], ghits[-1]["timestamp"])
        for h in all_heals:
            if h["targetID"] == bdk_aid and h["abilityGameID"] == 45470 and hf - 10000 <= h["timestamp"] <= min(end, hl + 5000):
                ds_gilded_refs.add(h["_ref"])

    total_bdk_ds_all = [h for h in all_heals if h["targetID"] == bdk_aid and h["abilityGameID"] == 45470]
    ds_double_count = {
        "totalUniqueDSInFight": len(total_bdk_ds_all),
        "uniqueInBladeWindows": len(ds_blade_refs),
        "uniqueInMaulWindows": len(ds_maul_refs),
        "uniqueInGildedWindows": len(ds_gilded_refs),
        "overlapBladeAndMaul": len(ds_blade_refs & ds_maul_refs),
        "overlapBladeAndGilded": len(ds_blade_refs & ds_gilded_refs),
        "overlapMaulAndGilded": len(ds_maul_refs & ds_gilded_refs),
        "overlapAllThree": len(ds_blade_refs & ds_maul_refs & ds_gilded_refs),
        "bladeSumAcrossRounds": sum(len(br["deathStrikes"][ph]) for br in blade_rounds for ph in ("before", "during", "after")),
        "maulSumAcrossRounds": sum(len(mr["deathStrikes"][ph]) for mr in maul_rounds for ph in ("before", "during", "after")),
    }

    # BDK Melee (abilityGameID=1) vs Mechanics on King Dazar
    bdk_all_dmg = [e for e in all_party_damage if e["targetID"] == bdk_aid]
    bdk_melee = [e for e in bdk_all_dmg if e["abilityGameID"] == 1]
    bdk_non_melee = [e for e in bdk_all_dmg if e["abilityGameID"] != 1]
    bdk_melee_abs = Counter()
    for ab in all_absorbs:
        if ab["targetID"] == bdk_aid and ab.get("extraAbilityGameID") == 1:
            bdk_melee_abs[f"{ab['abilityGameID']}:{abilities.get(ab['abilityGameID'], ab['abilityGameID'])}"] += ab.get("amount", 0)
    bdk_melee_parries = sum(1 for e in bdk_melee if e.get("hitType") == 8)
    bdk_melee_stats = {
        "meleeHits": len(bdk_melee),
        "meleeParries": bdk_melee_parries,
        "meleeRawDamage": sum(raw_dmg(e) for e in bdk_melee),
        "nonMeleeHits": len(bdk_non_melee),
        "nonMeleeRawDamage": sum(raw_dmg(e) for e in bdk_non_melee),
        "meleePct": round(100.0 * sum(raw_dmg(e) for e in bdk_melee) / max(1, sum(raw_dmg(e) for e in bdk_all_dmg)), 2),
        "meleeAbsorbs": dict(bdk_melee_abs),
    }

    # BDK Death Pact casts & healing absorb check
    bdk_death_pacts = []
    for c in casts_by_actor_spell.get((bdk_aid, 48743), []):
        ts = c["timestamp"]
        heals = [h for h in all_heals if h["targetID"] == bdk_aid and h["abilityGameID"] == 48743 and abs(h["timestamp"] - ts) <= 500]
        buffs_near = [
            {"type": b["type"], "relMs": b["timestamp"] - start, "absorb": b.get("absorb"), "ref": b["_ref"]}
            for b in streams["buffs"]
            if b.get("targetID") == bdk_aid and b.get("abilityGameID") == 48743 and ts - 500 <= b["timestamp"] <= ts + 20000
        ]
        bdk_death_pacts.append({
            "castRelMs": ts - start,
            "castRef": c["_ref"],
            "heals": [{"amount": h.get("amount", 0), "overheal": h.get("overheal", 0), "ref": h["_ref"]} for h in heals],
            "buffEvents": buffs_near,
        })

    # 5. Quaking Leap (1303324 / 1303327) deep dive across ALL 5 specs
    quake_rounds = []
    for w in mech_waves["quake"]["waves"]:
        hits = w["hits"]
        first_ts = hits[0]["timestamp"] if hits else w["cast"]["timestamp"]
        last_ts = hits[-1]["timestamp"] if hits else first_ts
        p_map = {}
        for aid, info in party.items():
            phits = [h for h in hits if h["targetID"] == aid]
            if not phits:
                continue
            h0 = phits[0]
            # Check key buffs/absorbs/NG
            feint_act = is_buff_active(intervals_by_ta, aid, 1966, h0["timestamp"], h0.get("buffs", ""))[0]
            def_act = is_buff_active(intervals_by_ta, aid, 386208, h0["timestamp"], h0.get("buffs", ""))[0]
            astral_act = is_buff_active(intervals_by_ta, aid, 108271, h0["timestamp"], h0.get("buffs", ""))[0]
            ee_act = is_buff_active(intervals_by_ta, aid, 381755, h0["timestamp"], h0.get("buffs", ""))[0]
            hb_act = is_buff_active(intervals_by_ta, aid, 432496, h0["timestamp"], h0.get("buffs", ""))[0]
            bop_act = is_buff_active(intervals_by_ta, aid, 1022, h0["timestamp"], h0.get("buffs", ""))[0]
            sac_act = is_buff_active(intervals_by_ta, aid, 6940, h0["timestamp"], h0.get("buffs", ""))[0]

            # Find absorbs on these hits
            abs_map = defaultdict(list)
            for ab in all_absorbs:
                if ab["targetID"] == aid and ab.get("extraAbilityGameID") == 1303327:
                    if any(abs(ab["timestamp"] - h["timestamp"]) <= 80 for h in phits):
                        abs_map[f"{ab['abilityGameID']}:{abilities.get(ab['abilityGameID'], ab['abilityGameID'])}"].append({
                            "amount": ab.get("amount", 0),
                            "ref": ab["_ref"],
                        })

            # Find Nature's Guardian (31616) triggers within [-500ms, +3000ms] of hit
            ng_heals = [
                {
                    "relMs": hl["timestamp"] - start,
                    "deltaFromHitMs": hl["timestamp"] - h0["timestamp"],
                    "amount": hl.get("amount", 0),
                    "overheal": hl.get("overheal", 0),
                    "hitPointsAtHeal": hl.get("hitPoints"),
                    "maxHitPoints": hl.get("maxHitPoints"),
                    "ref": hl["_ref"],
                }
                for hl in all_heals
                if hl["targetID"] == aid and hl["abilityGameID"] == 31616 and h0["timestamp"] - 500 <= hl["timestamp"] <= phits[-1]["timestamp"] + 3000
            ]

            # Cast relMs for Feint / Def Stance
            feint_casts = [c["timestamp"] - h0["timestamp"] for c in casts_by_actor_spell.get((aid, 1966), []) if h0["timestamp"] - 8000 <= c["timestamp"] <= h0["timestamp"] + 1000]
            def_casts = [c["timestamp"] - h0["timestamp"] for c in casts_by_actor_spell.get((aid, 386208), []) if h0["timestamp"] - 10000 <= c["timestamp"] <= h0["timestamp"] + 1000]

            p_map[info["spec"]] = {
                "hits": len(phits),
                "rawDamage": sum(raw_dmg(h) for h in phits),
                "amount": sum(h.get("amount", 0) for h in phits),
                "absorbed": sum(h.get("absorbed", 0) for h in phits),
                "unmitigatedAmount": h0.get("unmitigatedAmount"),
                "mitigated": h0.get("mitigated"),
                "overkill": sum(h.get("overkill", 0) for h in phits),
                "hitPointsAfterOrAt": h0.get("hitPoints"),
                "maxHitPoints": h0.get("maxHitPoints"),
                "hpPctAtHit": round(100.0 * h0["hitPoints"] / h0["maxHitPoints"], 1) if h0.get("maxHitPoints") else None,
                "hitRelMs": h0["timestamp"] - start,
                "hitRef": h0["_ref"],
                "feint": feint_act,
                "feintRelMs": feint_casts,
                "defStance": def_act,
                "defStanceRelMs": def_casts,
                "astralShift": astral_act,
                "earthEle": ee_act,
                "holyBulwark": hb_act,
                "bop": bop_act,
                "sac": sac_act,
                "absorbs": dict(abs_map),
                "naturesGuardian": ng_heals,
            }
        quake_rounds.append({
            "round": w["round"],
            "castRelMs": w["cast"]["timestamp"] - start,
            "firstHitRelMs": first_ts - start,
            "lastHitRelMs": last_ts - start,
            "pulses80": len(w["pulses_80"]),
            "pulses100": len(w["pulses_100"]),
            "totalHits": len(hits),
            "totalRawDamage": sum(raw_dmg(h) for h in hits),
            "players": p_map,
        })

    # 6. Aerial Smash (1303105 / 1303115)
    aerial_rounds = []
    for w in mech_waves["aerial"]["waves"]:
        hits = w["hits"]
        p_map = {}
        for aid, info in party.items():
            phits = [h for h in hits if h["targetID"] == aid]
            if not phits:
                continue
            h0 = phits[0]
            p_map[info["spec"]] = {
                "hits": len(phits),
                "rawDamage": sum(raw_dmg(h) for h in phits),
                "hitRelMs": h0["timestamp"] - start,
                "hitRef": h0["_ref"],
                "feint": is_buff_active(intervals_by_ta, aid, 1966, h0["timestamp"], h0.get("buffs", ""))[0],
                "defStance": is_buff_active(intervals_by_ta, aid, 386208, h0["timestamp"], h0.get("buffs", ""))[0],
                "dbts": is_buff_active(intervals_by_ta, aid, 118038, h0["timestamp"], h0.get("buffs", ""))[0],
                "astralShift": is_buff_active(intervals_by_ta, aid, 108271, h0["timestamp"], h0.get("buffs", ""))[0],
            }
        aerial_rounds.append({
            "round": w["round"],
            "castRelMs": w["cast"]["timestamp"] - start,
            "totalHits": len(hits),
            "totalRawDamage": sum(raw_dmg(h) for h in hits),
            "players": p_map,
        })

    # 7. Blessing of Protection (1022) deep dive!
    bop_events = []
    for c in casts_by_actor_spell.get((holy_aid, 1022), []):
        ts = c["timestamp"]
        tid = c.get("targetID")
        tspec = party.get(tid, {}).get("spec", str(tid))
        # Buff interval
        b_evs = [
            {"type": b["type"], "relMs": b["timestamp"] - start, "ref": b["_ref"]}
            for b in streams["buffs"]
            if b.get("targetID") == tid and b.get("abilityGameID") == 1022 and ts - 500 <= b["timestamp"] <= ts + 15000
        ]
        # All damage taken by target within [-10s, +15s]
        dmg_near = [
            {
                "relMs": d["timestamp"] - start,
                "deltaMs": d["timestamp"] - ts,
                "abilityID": d["abilityGameID"],
                "ability": abilities.get(d["abilityGameID"]),
                "amount": d.get("amount", 0),
                "absorbed": d.get("absorbed", 0),
                "hitType": d.get("hitType"),
                "tick": bool(d.get("tick", False)),
                "hp": d.get("hitPoints"),
                "maxHp": d.get("maxHitPoints"),
                "ref": d["_ref"],
            }
            for d in all_party_damage
            if d["targetID"] == tid and ts - 10000 <= d["timestamp"] <= ts + 15000
        ]
        # All enemy casts within [-5s, +12s]
        ecasts_near = [
            {
                "relMs": e["timestamp"] - start,
                "deltaMs": e["timestamp"] - ts,
                "type": e["type"],
                "abilityID": e["abilityGameID"],
                "ability": abilities.get(e["abilityGameID"]),
                "targetSpec": party.get(e.get("targetID"), {}).get("spec"),
                "ref": e["_ref"],
            }
            for e in streams["casts-enemies"]
            if ts - 5000 <= e["timestamp"] <= ts + 12000
        ]
        bop_events.append({
            "castRelMs": ts - start,
            "targetID": tid,
            "targetSpec": tspec,
            "castRef": c["_ref"],
            "buffEvents": b_evs,
            "targetDamageNear": dmg_near,
            "enemyCastsNear": ecasts_near,
        })

    # 8. Holy Paladin Aura Mastery (31821), Blessing of Sacrifice (6940), Soulcoil Barrier (1307578), Holy Bulwark (432459) audit
    am_casts = []
    for c in casts_by_actor_spell.get((holy_aid, 31821), []):
        ts = c["timestamp"]
        # Check WHICH players received buff 31821 in raw buffs stream!
        am_buff_targets = sorted({
            party[b["targetID"]]["spec"]
            for b in streams["buffs"]
            if b.get("abilityGameID") == 31821 and b.get("targetID") in party_ids and abs(b["timestamp"] - ts) <= 10000
        })
        am_casts.append({
            "castRelMs": ts - start,
            "castRef": c["_ref"],
            "buffTargetsObserved": am_buff_targets,
        })

    sac_casts = []
    for c in casts_by_actor_spell.get((holy_aid, 6940), []):
        ts = c["timestamp"]
        tid = c.get("targetID")
        buff_targets = sorted({
            party[b["targetID"]]["spec"]
            for b in streams["buffs"]
            if b.get("abilityGameID") == 6940 and b.get("targetID") in party_ids and ts - 500 <= b["timestamp"] <= ts + 15000
        })
        # Check redirected damage to Holy Paladin (abilityGameID == 6940 in damage-taken)
        redir = [
            {"relMs": d["timestamp"] - start, "amount": d.get("amount", 0), "absorbed": d.get("absorbed", 0), "ref": d["_ref"]}
            for d in all_party_damage
            if d["targetID"] == holy_aid and d["abilityGameID"] == 6940 and ts - 500 <= d["timestamp"] <= ts + 15000
        ]
        sac_casts.append({
            "castRelMs": ts - start,
            "castTargetSpec": party.get(tid, {}).get("spec"),
            "buffTargets": buff_targets,
            "redirectedDamageCount": len(redir),
            "redirectedDamageTotal": sum(r["amount"] + r["absorbed"] for r in redir),
            "castRef": c["_ref"],
        })

    # Soulcoil Barrier (1307578) per-target absorb verification
    soulcoil_abs = defaultdict(lambda: {"count": 0, "amount": 0})
    for ab in all_absorbs:
        if ab["abilityGameID"] == 1307578:
            spec = party[ab["targetID"]]["spec"]
            soulcoil_abs[spec]["count"] += 1
            soulcoil_abs[spec]["amount"] += ab.get("amount", 0)

    # 9. Arms Warrior full-fight Defensive Stance uptime & Spell Reflect DR check & Rallying Cry casts
    def_ivs = intervals_by_ta.get((arms_aid, 386208), [])
    def_total_ms = 0
    for iv in def_ivs:
        s = iv["start"] if iv["start"] is not None else start
        e = iv["end"] if iv["end"] is not None else end
        def_total_ms += max(0, min(end, e) - max(start, s))
    arms_def_uptime = {
        "intervalCount": len(def_ivs),
        "totalMs": def_total_ms,
        "durationMs": end - start,
        "uptimePct": round(100.0 * def_total_ms / max(1, end - start), 2),
    }

    # Check Defensive Stance absorbed events ratio (prove 15% DR logged as absorbed!)
    def_abs_ratios = []
    for ab in all_absorbs:
        if ab["targetID"] == arms_aid and ab["abilityGameID"] == 386208:
            # Find matching damage event
            mh = [
                d for d in all_party_damage
                if d["targetID"] == arms_aid and d["abilityGameID"] == ab.get("extraAbilityGameID")
                and abs(d["timestamp"] - ab["timestamp"]) <= 50
            ]
            if mh:
                h0 = mh[0]
                tot = h0.get("amount", 0) + h0.get("absorbed", 0)
                if tot > 0:
                    def_abs_ratios.append({
                        "abilityID": h0["abilityGameID"],
                        "ability": abilities.get(h0["abilityGameID"]),
                        "defAbsorb": ab["amount"],
                        "hitAmount": h0.get("amount", 0),
                        "hitAbsorbed": h0.get("absorbed", 0),
                        "ratioPct": round(100.0 * ab["amount"] / tot, 2),
                        "ref": ab["_ref"],
                    })

    # Spell Reflect on Gilded: compare unmitigated vs actual damage with/without SR
    sr_gilded_with = []
    sr_gilded_without = []
    for w in mech_waves["gilded"]["waves"]:
        for h in w["hits"]:
            if h["targetID"] != arms_aid:
                continue
            unmit = h.get("unmitigatedAmount")
            if not unmit:
                continue
            ratio = raw_dmg(h) / unmit
            has_sr = "23920" in h.get("buffs", "").split(".")
            has_dbts = "118038" in h.get("buffs", "").split(".")
            has_def = "386208" in h.get("buffs", "").split(".")
            if not has_dbts and not has_def:
                if has_sr:
                    sr_gilded_with.append(round(ratio, 4))
                else:
                    sr_gilded_without.append(round(ratio, 4))

    rally_casts = []
    for c in casts_by_actor_spell.get((arms_aid, 97462), []):
        ts = c["timestamp"]
        # Check overlap with Gilded, Quake, Blade, Maul
        ov = []
        for mkey in ("gilded", "quake", "blade", "maul"):
            for w in mech_waves[mkey]["waves"]:
                if not w["hits"]:
                    continue
                if w["hits"][0]["timestamp"] - 10000 <= ts <= w["hits"][-1]["timestamp"] + 2000:
                    cov_bdk = sum(1 for h in w["hits"] if h["targetID"] == bdk_aid and is_buff_active(intervals_by_ta, bdk_aid, 97463, h["timestamp"], h.get("buffs", ""))[0])
                    tot_bdk = sum(1 for h in w["hits"] if h["targetID"] == bdk_aid)
                    ov.append({"mechanic": mkey, "round": w["round"], "bdkCovered": cov_bdk, "bdkTotal": tot_bdk})
        rally_casts.append({"castRelMs": ts - start, "castRef": c["_ref"], "overlaps": ov})

    # 10. Reban Deathly Roar (269369) vs Player Interrupt Casts
    roar_begins = [
        {"relMs": e["timestamp"] - start, "ref": e["_ref"]}
        for e in streams["casts-enemies"]
        if e["type"] == "begincast" and e["abilityGameID"] == 269369
    ]
    roar_completes = [
        {"relMs": e["timestamp"] - start, "ref": e["_ref"]}
        for e in streams["casts-enemies"]
        if e["type"] == "cast" and e["abilityGameID"] == 269369
    ]
    roar_hits = [e for e in all_party_damage if e["abilityGameID"] == 269369]
    interrupt_spells = {57994: "Wind Shear", 47528: "Mind Freeze", 6552: "Pummel", 1766: "Kick", 96231: "Rebuke"}
    interrupt_casts = []
    for c in friendly_casts:
        if c["abilityGameID"] in interrupt_spells:
            # Find closest preceding roar begincast within 3500ms
            ts = c["timestamp"]
            matched_roar = [
                r["relMs"] for r in roar_begins
                if 0 <= (ts - start) - r["relMs"] <= 3500
            ]
            interrupt_casts.append({
                "spec": party[c["sourceID"]]["spec"],
                "spell": interrupt_spells[c["abilityGameID"]],
                "abilityID": c["abilityGameID"],
                "relMs": ts - start,
                "nearRoarBeginRelMs": matched_roar,
                "ref": c["_ref"],
            })

    # 11. Other mechanics: Searing Gold (1303374), Impaling Spear (1302945 / 268796), Reban Hunting Leap (269231 / 1303039 / 269230)
    searing_hits = [
        {
            "relMs": h["timestamp"] - start,
            "spec": party[h["targetID"]]["spec"],
            "raw": raw_dmg(h),
            "amount": h.get("amount", 0),
            "absorbed": h.get("absorbed", 0),
            "ref": h["_ref"],
        }
        for h in all_party_damage if h["abilityGameID"] == 1303374
    ]
    spear_hits = [
        {
            "relMs": h["timestamp"] - start,
            "spec": party[h["targetID"]]["spec"],
            "abilityID": h["abilityGameID"],
            "ability": abilities.get(h["abilityGameID"]),
            "tick": bool(h.get("tick", False)),
            "raw": raw_dmg(h),
            "amount": h.get("amount", 0),
            "absorbed": h.get("absorbed", 0),
            "ref": h["_ref"],
        }
        for h in all_party_damage if h["abilityGameID"] in (1302945, 268796)
    ]
    hunting_summary = []
    for w in mech_waves["hunting"]["waves"]:
        bdk_h = [h for h in w["hits"] if h["targetID"] == bdk_aid]
        other_h = [h for h in w["hits"] if h["targetID"] != bdk_aid]
        hunting_summary.append({
            "round": w["round"],
            "castRelMs": w["cast"]["timestamp"] - start,
            "pulses80": len(w["pulses_80"]),
            "pulses100": len(w["pulses_100"]),
            "totalHits": len(w["hits"]),
            "bdkHits": len(bdk_h),
            "bdkRaw": sum(raw_dmg(h) for h in bdk_h),
            "otherSpecs": sorted({party[h["targetID"]]["spec"] for h in other_h}),
            "otherRaw": sum(raw_dmg(h) for h in other_h),
        })

    # 12. Key cooldown cast counts & intervals on King Dazar
    skill_cast_counts = defaultdict(Counter)
    skill_cast_intervals = defaultdict(list)
    for (aid, sid), clist in casts_by_actor_spell.items():
        if sid in PLAYER_SKILLS_WATCH:
            spec = party[aid]["spec"]
            skill_cast_counts[spec][f"{sid}:{PLAYER_SKILLS_WATCH[sid]}"] = len(clist)
            times = sorted(c["timestamp"] - start for c in clist)
            if len(times) >= 2:
                skill_cast_intervals[f"{spec}:{sid}:{PLAYER_SKILLS_WATCH[sid]}"] = [b - a for a, b in zip(times, times[1:])]

    # 13. Check all Elemental Shaman Nature's Guardian triggers in entire King Dazar pull
    ele_ng_all = []
    for h in all_heals:
        if h["targetID"] == ele_aid and h["abilityGameID"] == 31616:
            ts = h["timestamp"]
            # Find triggering hit right before NG
            prev_hits = [
                d for d in all_party_damage
                if d["targetID"] == ele_aid and ts - 1500 <= d["timestamp"] <= ts + 100
            ]
            ele_ng_all.append({
                "relMs": ts - start,
                "amount": h.get("amount", 0),
                "overheal": h.get("overheal", 0),
                "hpAtHeal": h.get("hitPoints"),
                "maxHp": h.get("maxHitPoints"),
                "ref": h["_ref"],
                "nearbyHits": [
                    {
                        "relMs": d["timestamp"] - start,
                        "abilityID": d["abilityGameID"],
                        "ability": abilities.get(d["abilityGameID"]),
                        "amount": d.get("amount", 0),
                        "absorbed": d.get("absorbed", 0),
                        "hp": d.get("hitPoints"),
                        "maxHp": d.get("maxHitPoints"),
                        "hpPct": round(100.0 * d["hitPoints"] / d["maxHitPoints"], 1) if d.get("maxHitPoints") else None,
                        "ref": d["_ref"],
                    }
                    for d in prev_hits
                ],
            })

    # 14. Check <=5s overlaps between all important windows (blade, gilded, aerial, quake, maul, hunting)
    win_list = []
    for mkey, obj in mech_waves.items():
        for w in obj["waves"]:
            if not w["hits"]:
                continue
            win_list.append({
                "mechanic": mkey,
                "round": w["round"],
                "firstMs": w["hits"][0]["timestamp"] - start,
                "lastMs": w["hits"][-1]["timestamp"] - start,
            })
    win_list.sort(key=lambda x: x["firstMs"])
    near_overlaps = []
    for i in range(len(win_list)):
        for j in range(i + 1, len(win_list)):
            L, R = win_list[i], win_list[j]
            if L["mechanic"] == R["mechanic"]:
                continue
            if R["firstMs"] <= L["lastMs"] + 5000:
                near_overlaps.append({
                    "left": f"{L['mechanic']}_R{L['round']}",
                    "right": f"{R['mechanic']}_R{R['round']}",
                    "gapMs": R["firstMs"] - L["lastMs"],
                    "overlapMs": max(0, min(L["lastMs"], R["lastMs"]) - R["firstMs"]),
                })

    return {
        "team": team,
        "code": data["code"],
        "fightId": data["fightId"],
        "pullId": data["pullId"],
        "keystoneLevel": data["keystoneLevel"],
        "kill": data["kill"],
        "gameVersion": data["gameVersion"],
        "logVersion": data["logVersion"],
        "revisionsConsistent": data["revisionsConsistent"],
        "paginationComplete": data["paginationComplete"],
        "durationMs": data["durationMs"],
        "durationSec": round(data["durationMs"] / 1000.0, 2),
        "roster": {info["spec"]: f"{info['name']}@{info.get('server')}" for info in party.values()},
        "enemyNPCs": enemy_npc_list,
        "enemyCastInventory": dict(enemy_cast_inventory),
        "enemyBegincastInventory": dict(enemy_begincast_inventory),
        "enemyDamageInventory": {
            k: {**v, "targets": dict(v["targets"])} for k, v in enemy_damage_inventory.items()
        },
        "deaths": deaths,
        "toleranceDiffs": tolerance_diffs,
        "nearOverlapsCount": len(near_overlaps),
        "nearOverlaps": near_overlaps,
        "gildedRounds": gilded_rounds,
        "bladeRounds": blade_rounds,
        "maulRounds": maul_rounds,
        "dsDoubleCount": ds_double_count,
        "bdkMeleeStats": bdk_melee_stats,
        "bdkDeathPacts": bdk_death_pacts,
        "quakeRounds": quake_rounds,
        "aerialRounds": aerial_rounds,
        "bopEvents": bop_events,
        "auraMasteryCasts": am_casts,
        "sacCasts": sac_casts,
        "soulcoilAbsorbsBySpec": dict(soulcoil_abs),
        "armsDefUptime": arms_def_uptime,
        "armsDefAbsorbRatiosSample": def_abs_ratios[:12],
        "armsSpellReflectGildedRatio": {
            "withSR_n": len(sr_gilded_with),
            "withSR_median": round(median(sr_gilded_with), 4) if sr_gilded_with else None,
            "withoutSR_n": len(sr_gilded_without),
            "withoutSR_median": round(median(sr_gilded_without), 4) if sr_gilded_without else None,
        },
        "rallyCasts": rally_casts,
        "roarBegins": roar_begins,
        "roarCompletes": roar_completes,
        "roarHitsCount": len(roar_hits),
        "interruptCasts": interrupt_casts,
        "searingGoldHits": searing_hits,
        "impalingSpearHits": spear_hits,
        "huntingLeapSummary": hunting_summary,
        "eleNaturesGuardianAll": ele_ng_all,
        "skillCastCounts": {k: dict(v) for k, v in skill_cast_counts.items()},
        "skillCastIntervalsMs": dict(skill_cast_intervals),
    }


def build_cohort_aggregates(team_results):
    agg = {}

    # 1. Roster duplicates
    seen_players = {}
    duplicates = []
    for tr in team_results:
        for spec, pname in tr["roster"].items():
            if pname in seen_players:
                duplicates.append({"player": pname, "spec": spec, "teams": [seen_players[pname], tr["team"]]})
            else:
                seen_players[pname] = tr["team"]
    agg["duplicatePlayers"] = duplicates

    # 2. Duration summary
    agg["durationsSec"] = {tr["team"]: tr["durationSec"] for tr in team_results}

    # 3. Gilded Destruction cohort summary
    gilded_total_rounds = sum(len(tr["gildedRounds"]) for tr in team_results)
    rogue_cloak_rounds = []
    bdk_pre_ams_rounds = []
    bdk_post_ams_rounds = []
    arms_sr_rounds = 0
    arms_sr_cov_hits = 0
    arms_gilded_total_hits = 0
    arms_dbts_rounds = 0
    arms_dbts_cov_hits = 0
    arms_dbts_round_hits = 0
    ele_as_rounds = 0
    ele_as_cov_hits = 0
    ele_as_round_hits = 0
    ele_ee_rounds = 0
    ele_ee_cov_hits = 0
    ele_ee_round_hits = 0
    ele_hb_gilded_rounds = 0
    r6_truncation = []

    for tr in team_results:
        t = tr["team"]
        for gr in tr["gildedRounds"]:
            r = gr["round"]
            # Rogue Cloak
            rp = gr["players"]["Subtlety"]
            if rp["skills"]["cloak"]["casts"]:
                rogue_cloak_rounds.append({
                    "team": t, "round": r, "hits": rp["hits"], "initial": rp["initialHits"], "ticks": rp["tickHits"],
                    "rawDamage": rp["rawDamage"], "casts": rp["skills"]["cloak"]["casts"], "hitDetails": rp["hitDetails"],
                })
            # BDK AMS
            bp = gr["players"]["Blood"]
            if bp["skills"]["ams"]["casts"]:
                c0 = bp["skills"]["ams"]["casts"][0]
                entry = {
                    "team": t, "round": r, "hits": bp["hits"], "initial": bp["initialHits"], "ticks": bp["tickHits"],
                    "rawDamage": bp["rawDamage"], "absorbed": bp["absorbed"], "casts": bp["skills"]["ams"]["casts"], "hitDetails": bp["hitDetails"],
                }
                if c0["relToFirstHitMs"] is not None and c0["relToFirstHitMs"] < 0:
                    bdk_pre_ams_rounds.append(entry)
                else:
                    bdk_post_ams_rounds.append(entry)
            # Arms SR & DbtS
            ap = gr["players"]["Arms"]
            arms_gilded_total_hits += ap["hits"]
            if ap["skills"]["spellReflect"]["coveredHits"] > 0:
                arms_sr_rounds += 1
                arms_sr_cov_hits += ap["skills"]["spellReflect"]["coveredHits"]
            if ap["skills"]["dbts"]["coveredHits"] > 0:
                arms_dbts_rounds += 1
                arms_dbts_cov_hits += ap["skills"]["dbts"]["coveredHits"]
                arms_dbts_round_hits += ap["hits"]
            # Ele AS / EE / HB
            ep = gr["players"]["Elemental"]
            if ep["skills"]["astralShift"]["coveredHits"] > 0:
                ele_as_rounds += 1
                ele_as_cov_hits += ep["skills"]["astralShift"]["coveredHits"]
                ele_as_round_hits += ep["hits"]
            if ep["skills"]["earthEle"]["coveredHits"] > 0:
                ele_ee_rounds += 1
                ele_ee_cov_hits += ep["skills"]["earthEle"]["coveredHits"]
                ele_ee_round_hits += ep["hits"]
            if ep["skills"]["holyBulwark"]["coveredHits"] > 0:
                ele_hb_gilded_rounds += 1
            # R5/R6 truncation check
            if r >= 5 or gr["remainingFightAfterCastMs"] < 17000:
                r6_truncation.append({
                    "team": t, "round": r, "castRelMs": gr["castRelMs"], "fightDurMs": tr["durationMs"],
                    "remainingAfterCastMs": gr["remainingFightAfterCastMs"], "spanMs": gr["spanMs"],
                    "pulses80": gr["pulses80"], "totalRawDamage": gr["totalRawDamage"],
                    "hitsBySpec": {sp: gr["players"][sp]["hits"] for sp in gr["players"]},
                })

    agg["gildedCohort"] = {
        "totalRoundsAcross5Teams": gilded_total_rounds,
        "roundsPerTeam": {tr["team"]: len(tr["gildedRounds"]) for tr in team_results},
        "totalTeamRawDamageByTeam": {tr["team"]: sum(gr["totalRawDamage"] for gr in tr["gildedRounds"]) for tr in team_results},
        "totalPersonalRawBySpec": {
            spec: sum(gr["players"][spec]["rawDamage"] for tr in team_results for gr in tr["gildedRounds"])
            for spec in ("Blood", "Arms", "Elemental", "Subtlety", "Holy")
        },
        "rogueCloakRounds": rogue_cloak_rounds,
        "bdkPreAmsRounds": bdk_pre_ams_rounds,
        "bdkPostAmsRounds": bdk_post_ams_rounds,
        "armsSR": {"rounds": arms_sr_rounds, "totalRounds": gilded_total_rounds, "covHits": arms_sr_cov_hits, "totalHits": arms_gilded_total_hits},
        "armsDbtS": {"rounds": arms_dbts_rounds, "covHits": arms_dbts_cov_hits, "roundHits": arms_dbts_round_hits},
        "eleAstralShift": {"rounds": ele_as_rounds, "covHits": ele_as_cov_hits, "roundHits": ele_as_round_hits},
        "eleEarthEle": {"rounds": ele_ee_rounds, "covHits": ele_ee_cov_hits, "roundHits": ele_ee_round_hits},
        "eleHolyBulwarkRounds": ele_hb_gilded_rounds,
        "lateRoundTruncation": r6_truncation,
    }

    # 4. Blade Combo + Savage Maul + Gilded triple overlap & BDK stats
    blade_total_rounds = 0
    blade_total_hits = 0
    blade_parries_total = 0
    blade_parries_with_drw = 0
    blade_parries_without_drw = 0
    blade_raw_total = 0
    blade_max_hit = 0
    blade_maul_overlap_pairs = []
    triple_overlap_count = 0
    wotn_count = 0
    wotn_total = 0
    wotn_hp_pcts = []
    bdk_blood_shield_blade = 0
    bdk_blood_shield_maul = 0
    ds_blade_agg = {"before": [0, 0, 0], "during": [0, 0, 0], "after": [0, 0, 0]}  # count, eff, overheal
    ds_maul_agg = {"before": [0, 0, 0], "during": [0, 0, 0], "after": [0, 0, 0]}
    team03_blade_bulwark = []

    for tr in team_results:
        t = tr["team"]
        for br in tr["bladeRounds"]:
            blade_total_rounds += 1
            blade_total_hits += br["hitsCount"]
            blade_parries_total += br["parriesTotal"]
            blade_parries_with_drw += br["parriesWithDRW"]
            blade_parries_without_drw += br["parriesWithoutDRW"]
            blade_raw_total += br["totalRawDamage"]
            blade_max_hit = max(blade_max_hit, br["maxHitRaw"])
            if t == "team-03":
                team03_blade_bulwark.append({"round": br["round"], "hits": br["hitsCount"], "holyBulwarkCovered": br["defCoverage"]["holyBulwark"]})
            for om in br["overlappingMauls"]:
                if om["overlapMs"] > 0:
                    blade_maul_overlap_pairs.append({"team": t, "bladeRound": br["round"], "maulRound": om["maulRound"], "overlapMs": om["overlapMs"]})
                    for og in br["overlappingGildeds"]:
                        if og["overlapMs"] > 0:
                            triple_overlap_count += 1
            for k, v in br["absorbs"].items():
                if k.startswith("206967:"):
                    wotn_count += v["count"]
                    wotn_total += v["amount"]
                    for ev in v["events"]:
                        if ev["hpPct"] is not None:
                            wotn_hp_pcts.append(ev["hpPct"])
                if k.startswith("77535:"):
                    bdk_blood_shield_blade += v["amount"]
            for ph in ("before", "during", "after"):
                for ds in br["deathStrikes"][ph]:
                    ds_blade_agg[ph][0] += 1
                    ds_blade_agg[ph][1] += ds["amount"]
                    ds_blade_agg[ph][2] += ds["overheal"]
        for mr in tr["maulRounds"]:
            for k, v in mr["absorbs"].items():
                if k.startswith("77535:"):
                    bdk_blood_shield_maul += v
            for ph in ("before", "during", "after"):
                for ds in mr["deathStrikes"][ph]:
                    ds_maul_agg[ph][0] += 1
                    ds_maul_agg[ph][1] += ds["amount"]
                    ds_maul_agg[ph][2] += ds["overheal"]

    def fmt_ds(d):
        out = {}
        for ph, (cnt, eff, ov) in d.items():
            out[ph] = {
                "count": cnt, "effective": eff, "overheal": ov,
                "effectiveRatePct": round(100.0 * eff / max(1, eff + ov), 1),
            }
        return out

    agg["bladeMaulCohort"] = {
        "bladeTotalRounds": blade_total_rounds,
        "bladeTotalHits": blade_total_hits,
        "bladeTotalRawDamage": blade_raw_total,
        "bladeMaxSingleHit": blade_max_hit,
        "parriesTotal": blade_parries_total,
        "parriesWithDRW": blade_parries_with_drw,
        "parriesWithoutDRW": blade_parries_without_drw,
        "bladeMaulOverlapPairs": blade_maul_overlap_pairs,
        "bladeRoundsOverlappingMaulByRoundNum": dict(Counter(x["bladeRound"] for x in blade_maul_overlap_pairs)),
        "tripleOverlapCount": triple_overlap_count,
        "maulTotalRounds": sum(len(tr["maulRounds"]) for tr in team_results),
        "maulTotalRawDamage": sum(mr["totalRawDamage"] for tr in team_results for mr in tr["maulRounds"]),
        "wotnOnBlade": {"count": wotn_count, "totalAmount": wotn_total, "hpPctRange": [min(wotn_hp_pcts), max(wotn_hp_pcts)] if wotn_hp_pcts else []},
        "bloodShieldBlade": bdk_blood_shield_blade,
        "bloodShieldMaul": bdk_blood_shield_maul,
        "deathStrikeBlade": fmt_ds(ds_blade_agg),
        "deathStrikeMaul": fmt_ds(ds_maul_agg),
        "dsDoubleCountSummary": {
            "totalBladeWindowEntries": sum(tr["dsDoubleCount"]["bladeSumAcrossRounds"] for tr in team_results),
            "totalMaulWindowEntries": sum(tr["dsDoubleCount"]["maulSumAcrossRounds"] for tr in team_results),
            "overlapBladeAndMaulEvents": sum(tr["dsDoubleCount"]["overlapBladeAndMaul"] for tr in team_results),
            "overlapBladeAndGildedEvents": sum(tr["dsDoubleCount"]["overlapBladeAndGilded"] for tr in team_results),
            "overlapMaulAndGildedEvents": sum(tr["dsDoubleCount"]["overlapMaulAndGilded"] for tr in team_results),
            "overlapAllThreeEvents": sum(tr["dsDoubleCount"]["overlapAllThree"] for tr in team_results),
        },
        "team03BladeBulwark": team03_blade_bulwark,
    }

    # 5. Quaking Leap cohort summary
    quake_counts_by_spec = Counter()
    quake_rogue_feint = 0
    quake_arms_def = 0
    quake_arms_def_abs = 0
    quake_ele_as = 0
    quake_ele_ee = 0
    quake_ele_hb = 0
    quake_ele_hb_abs = 0
    quake_ele_ng_count = 0
    quake_ele_ng_eff = 0
    quake_ele_ng_ov = 0
    quake_raw_by_spec = Counter()
    quake_max_by_spec = Counter()

    for tr in team_results:
        for qr in tr["quakeRounds"]:
            for sp, p in qr["players"].items():
                quake_counts_by_spec[sp] += 1
                quake_raw_by_spec[sp] += p["rawDamage"]
                quake_max_by_spec[sp] = max(quake_max_by_spec[sp], p["rawDamage"])
                if sp == "Subtlety" and p["feint"]:
                    quake_rogue_feint += 1
                if sp == "Arms":
                    if p["defStance"]:
                        quake_arms_def += 1
                    for ak, alist in p["absorbs"].items():
                        if ak.startswith("386208:"):
                            quake_arms_def_abs += sum(x["amount"] for x in alist)
                if sp == "Elemental":
                    if p["astralShift"]:
                        quake_ele_as += 1
                    if p["earthEle"]:
                        quake_ele_ee += 1
                    if p["holyBulwark"]:
                        quake_ele_hb += 1
                    for ak, alist in p["absorbs"].items():
                        if ak.startswith("432607:"):
                            quake_ele_hb_abs += sum(x["amount"] for x in alist)
                    for ng in p["naturesGuardian"]:
                        quake_ele_ng_count += 1
                        quake_ele_ng_eff += ng["amount"]
                        quake_ele_ng_ov += ng["overheal"]

    agg["quakeCohort"] = {
        "totalRoundsAcross5Teams": sum(len(tr["quakeRounds"]) for tr in team_results),
        "roundsPerTeam": {tr["team"]: len(tr["quakeRounds"]) for tr in team_results},
        "hitsBySpec": dict(quake_counts_by_spec),
        "rawDamageBySpec": dict(quake_raw_by_spec),
        "maxSingleHitBySpec": dict(quake_max_by_spec),
        "rogueFeintCovered": quake_rogue_feint,
        "armsDefStanceCovered": quake_arms_def,
        "armsDefStanceAbsorbTotal": quake_arms_def_abs,
        "eleAstralShiftCovered": quake_ele_as,
        "eleEarthEleCovered": quake_ele_ee,
        "eleHolyBulwarkCovered": quake_ele_hb,
        "eleHolyBulwarkAbsorbTotal": quake_ele_hb_abs,
        "eleNaturesGuardianOnQuake": {"count": quake_ele_ng_count, "effective": quake_ele_ng_eff, "overheal": quake_ele_ng_ov},
    }

    # 6. Aerial Smash cohort summary
    aerial_by_spec = Counter()
    aerial_rogue_feint = 0
    aerial_arms_def = 0
    aerial_arms_dbts = 0
    aerial_raw_by_spec = Counter()
    aerial_max_by_spec = Counter()
    for tr in team_results:
        for ar in tr["aerialRounds"]:
            for sp, p in ar["players"].items():
                aerial_by_spec[sp] += 1
                aerial_raw_by_spec[sp] += p["rawDamage"]
                aerial_max_by_spec[sp] = max(aerial_max_by_spec[sp], p["rawDamage"])
                if sp == "Subtlety" and p["feint"]:
                    aerial_rogue_feint += 1
                if sp == "Arms":
                    if p["defStance"]:
                        aerial_arms_def += 1
                    if p["dbts"]:
                        aerial_arms_dbts += 1

    agg["aerialCohort"] = {
        "totalRoundsAcross5Teams": sum(len(tr["aerialRounds"]) for tr in team_results),
        "hitsBySpec": dict(aerial_by_spec),
        "rawDamageBySpec": dict(aerial_raw_by_spec),
        "maxSingleHitBySpec": dict(aerial_max_by_spec),
        "rogueFeintCovered": aerial_rogue_feint,
        "armsDefStanceCovered": aerial_arms_def,
        "armsDbtSCovered": aerial_arms_dbts,
    }

    # 7. Interrupts & Reban Deathly Roar
    int_by_spec = Counter()
    for tr in team_results:
        for ic in tr["interruptCasts"]:
            int_by_spec[f"{ic['spec']}:{ic['spell']}"] += 1
    agg["roarAndInterrupts"] = {
        "roarBeginsPerTeam": {tr["team"]: len(tr["roarBegins"]) for tr in team_results},
        "roarCompletesTotal": sum(len(tr["roarCompletes"]) for tr in team_results),
        "roarHitsTotal": sum(tr["roarHitsCount"] for tr in team_results),
        "interruptCastsBySpec": dict(int_by_spec),
    }

    # 8. BoP / Deaths / Tolerance Diffs / Searing Gold / Impaling Spear / BDK Melee
    agg["allDeaths"] = [
        {"team": tr["team"], **d} for tr in team_results for d in tr["deaths"]
    ]
    agg["allBoPEvents"] = [
        {"team": tr["team"], **b} for tr in team_results for b in tr["bopEvents"]
    ]
    agg["allToleranceDiffs"] = [
        {"team": tr["team"], **td} for tr in team_results for td in tr["toleranceDiffs"]
    ]
    agg["searingGoldTotalHits"] = sum(len(tr["searingGoldHits"]) for tr in team_results)
    agg["impalingSpearTotalHits"] = sum(len(tr["impalingSpearHits"]) for tr in team_results)
    agg["bdkMeleeAcross5Teams"] = {
        "totalMeleeHits": sum(tr["bdkMeleeStats"]["meleeHits"] for tr in team_results),
        "totalMeleeParries": sum(tr["bdkMeleeStats"]["meleeParries"] for tr in team_results),
        "totalMeleeRaw": sum(tr["bdkMeleeStats"]["meleeRawDamage"] for tr in team_results),
        "totalNonMeleeRaw": sum(tr["bdkMeleeStats"]["nonMeleeRawDamage"] for tr in team_results),
        "meleePctOnDazar": round(
            100.0 * sum(tr["bdkMeleeStats"]["meleeRawDamage"] for tr in team_results)
            / max(1, sum(tr["bdkMeleeStats"]["meleeRawDamage"] + tr["bdkMeleeStats"]["nonMeleeRawDamage"] for tr in team_results)),
            2,
        ),
    }

    return agg


def main():
    samples = read_json(SAMPLES_PATH)
    team_results = []
    for s in samples:
        data = load_team_cache(s)
        res = analyze_team(data)
        team_results.append(res)

    agg = build_cohort_aggregates(team_results)
    output = {
        "encounterId": ENCOUNTER_ID,
        "encounterName": "King Dazar",
        "teamsCount": len(team_results),
        "cohortAggregates": agg,
        "teams": team_results,
    }
    out_path = OUT_DIR / "computed-stats.json"
    out_path.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")

    # Print concise executive verification summary to stdout
    print(f"Wrote {out_path} ({out_path.stat().st_size:,} bytes)")
    print("Durations (s):", agg["durationsSec"])
    print("Duplicate players:", agg["duplicatePlayers"])
    print("Deaths:", [(d["team"], d["spec"], round(d["relMs"]/1000, 2), d["ability"], d["amount"], d["overkill"]) for d in agg["allDeaths"]])
    print("BoP casts:", [(b["team"], b["targetSpec"], round(b["castRelMs"]/1000, 2)) for b in agg["allBoPEvents"]])
    print("Tolerance diffs:", agg["allToleranceDiffs"])
    print("Gilded rounds/team:", agg["gildedCohort"]["roundsPerTeam"])
    print("Late Gilded truncation:", [(x["team"], x["round"], round(x["castRelMs"]/1000,1), round(x["remainingAfterCastMs"]/1000,1), x["hitsBySpec"]) for x in agg["gildedCohort"]["lateRoundTruncation"]])
    print("Blade+Maul overlap by Blade round#:", agg["bladeMaulCohort"]["bladeRoundsOverlappingMaulByRoundNum"], "triple:", agg["bladeMaulCohort"]["tripleOverlapCount"])
    print("Blade parries total/withDRW/withoutDRW:", agg["bladeMaulCohort"]["parriesTotal"], agg["bladeMaulCohort"]["parriesWithDRW"], agg["bladeMaulCohort"]["parriesWithoutDRW"])
    print("WotN on Blade:", agg["bladeMaulCohort"]["wotnOnBlade"])
    print("DS Blade:", agg["bladeMaulCohort"]["deathStrikeBlade"])
    print("DS Maul:", agg["bladeMaulCohort"]["deathStrikeMaul"])
    print("DS double-count:", agg["bladeMaulCohort"]["dsDoubleCountSummary"])
    print("Quake cohort:", agg["quakeCohort"])
    print("Aerial cohort:", agg["aerialCohort"])
    print("Searing Gold hits:", agg["searingGoldTotalHits"], "Impaling Spear hits:", agg["impalingSpearTotalHits"])
    print("BDK Melee on Dazar:", agg["bdkMeleeAcross5Teams"])


if __name__ == "__main__":
    main()
