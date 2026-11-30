#!/usr/bin/env python3
"""Independent Phase 15 verification script for Boss 1: Golden Serpent (Encounter ID 2139).

Directly parses raw WCL JSON caches without importing any project analysis modules
(battle_analysis.*, phase13.*, phase14.*). Persists all computed statistics and exact
raw event references to computed-stats.json.
"""
from collections import Counter, defaultdict
import json
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[4]
OUT_DIR = Path(__file__).resolve().parent
SAMPLES_PATH = ROOT / "phase14" / "samples.json"

ENCOUNTER_ID = 2139
EVIDENCE_PREFIX = "/data/reportData/report/events/data/"

KEY_PLAYER_SPELLS = {
    # Subtlety Rogue
    1966: "Feint",
    31224: "Cloak of Shadows",
    5277: "Evasion",
    185311: "Crimson Vial",
    1264407: "Dance of Midnight",
    1264568: "Dance of Midnight (alt)",
    386237: "Fade to Nothing",
    1766: "Kick",
    1856: "Vanish",
    11327: "Vanish (buff)",
    2983: "Sprint",
    36554: "Shadowstep",
    408: "Kidney Shot",
    1833: "Cheap Shot",
    2094: "Blind",
    5938: "Shiv",
    58984: "Shadowmeld",
    20594: "Stoneform",
    65116: "Stoneform (buff)",
    # Arms Warrior
    23920: "Spell Reflection",
    386208: "Defensive Stance",
    118038: "Die by the Sword",
    97462: "Rallying Cry (cast)",
    97463: "Rallying Cry (buff)",
    202168: "Impending Victory (cast)",
    202166: "Impending Victory (heal)",
    202147: "Second Wind (heal1)",
    458245: "Second Wind (heal2)",
    6552: "Pummel",
    6544: "Heroic Leap",
    107570: "Storm Bolt",
    46968: "Shockwave",
    18499: "Berserker Rage",
    384100: "Berserker Shout",
    5246: "Intimidating Shout",
    100: "Charge",
    3411: "Intervene",
    # Elemental Shaman
    108271: "Astral Shift",
    198103: "Earth Elemental (cast)",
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
    2484: "Earthbind Totem",
    51886: "Cleanse Spirit",
    383013: "Poison Cleansing Totem",
    370: "Purge",
    108270: "Stone Bulwark Totem",
    443454: "Ancestral Swiftness",
    # Blood Death Knight
    55233: "Vampiric Blood",
    48707: "Anti-Magic Shell",
    49028: "Dancing Rune Weapon (cast)",
    81256: "Dancing Rune Weapon (buff)",
    48792: "Icebound Fortitude",
    49039: "Lichborne",
    51052: "Anti-Magic Zone (cast)",
    145629: "Anti-Magic Zone (buff)",
    49998: "Death Strike (cast)",
    45470: "Death Strike (heal)",
    48743: "Death Pact",
    195181: "Bone Shield",
    77535: "Blood Shield",
    391527: "Umbilicus Eternus",
    434034: "Blood-Soaked Ground",
    206967: "Will of the Necropolis",
    207203: "Permafrost",
    326808: "Rune of Sanguination",
    48265: "Death's Advance",
    49576: "Death Grip",
    108199: "Gorefiend's Grasp",
    47528: "Mind Freeze",
    207167: "Blinding Sleet",
    61999: "Raise Ally",
    221562: "Asphyxiate",
    43265: "Death and Decay",
    # Holy Paladin
    31884: "Avenging Wrath",
    31821: "Aura Mastery",
    465: "Devotion Aura",
    414193: "Awakening",
    6940: "Blessing of Sacrifice",
    1022: "Blessing of Protection",
    432459: "Holy Bulwark (cast)",
    432496: "Holy Bulwark (buff)",
    432607: "Holy Bulwark (absorb)",
    432472: "Sacred Weapon",
    633: "Lay on Hands",
    642: "Divine Shield",
    498: "Divine Protection",
    1291894: "Soulcoil Barrier (cast)",
    1307578: "Soulcoil Barrier (buff/absorb)",
    1254339: "Unstable Felheart Crystal (cast)",
    1255200: "Unstable Felheart Crystal (buff/absorb)",
    190784: "Divine Steed",
    853: "Hammer of Justice",
    115750: "Blinding Light",
    96231: "Rebuke",
    4987: "Cleanse",
    1044: "Blessing of Freedom",
    1295247: "Health Potion",
    1295132: "Liquid Luster",
}


def load_json(path: Path):
    return json.loads(path.read_bytes())


def load_paged_stream(raw_dir: Path, prefix: str, report_code: str, fight_id: int, pull_id: int, start: int, end: int):
    pages = sorted(raw_dir.glob(f"{prefix}-*.json"), key=lambda p: int(p.stem.rsplit("-", 1)[1]))
    events = []
    page_info = []
    cursor = start
    pagination_ok = True
    out_of_window = 0
    for idx_page, page in enumerate(pages, 1):
        doc = load_json(page)
        rep = doc["data"]["reportData"]["report"]
        ev_block = rep["events"]
        rows = ev_block["data"]
        nxt = ev_block.get("nextPageTimestamp")
        page_info.append({
            "file": page.name,
            "count": len(rows),
            "nextPageTimestamp": nxt,
        })
        if idx_page > 1 and cursor is None:
            pagination_ok = False
        for i, row in enumerate(rows):
            ts = row.get("timestamp", 0)
            if row.get("fight") != fight_id or not (start <= ts <= end):
                out_of_window += 1
            e = dict(row)
            e["_ref"] = f"{report_code}/{fight_id}/{pull_id}/{page.name}#{EVIDENCE_PREFIX}{i}"
            events.append(e)
        cursor = nxt
    if cursor is not None:
        pagination_ok = False
    return events, {
        "files": [p["file"] for p in page_info],
        "pageCount": len(page_info),
        "eventCount": len(events),
        "paginationComplete": pagination_ok,
        "outOfWindowCount": out_of_window,
    }


def build_buff_intervals(buff_events, party_ids):
    """Independently reconstruct buff intervals (including stack tracking) for party targets."""
    active = {}
    intervals = []
    for e in buff_events:
        if e.get("targetID") not in party_ids:
            continue
        t = e["type"]
        if t not in {"applybuff", "refreshbuff", "removebuff", "applybuffstack", "removebuffstack"}:
            continue
        key = (e.get("sourceID"), e["targetID"], e["abilityGameID"])
        iv = active.get(key)
        if iv is None:
            iv = {
                "sourceID": key[0],
                "targetID": key[1],
                "abilityID": key[2],
                "start": e["timestamp"] if t == "applybuff" else None,
                "end": None,
                "events": [],
                "stacks": [],
            }
            intervals.append(iv)
            active[key] = iv
        iv["events"].append(e)
        if "stack" in e:
            iv["stacks"].append({"ts": e["timestamp"], "stack": e["stack"], "type": t, "ref": e["_ref"]})
        if t == "removebuff":
            iv["end"] = e["timestamp"]
            del active[key]
    return intervals


def aura_covers_hit(iv, hit):
    ts = hit["timestamp"]
    s, e = iv["start"], iv["end"]
    if s is not None and ts < s:
        return "outside"
    if e is not None and ts > e:
        return "outside"
    snap = set(hit.get("buffs", "").split("."))
    if str(iv["abilityID"]) in snap:
        return "snapshot_and_interval" if s is not None else "snapshot_only"
    if s is None or ts == s or ts == e:
        return "boundary_unknown"
    return "interval_only"


def cluster_pulses(hits, tol_ms):
    pulses = []
    for h in sorted(hits, key=lambda x: x["timestamp"]):
        if not pulses or h["timestamp"] - pulses[-1][0]["timestamp"] > tol_ms:
            pulses.append([])
        pulses[-1].append(h)
    return pulses


def hit_raw(h):
    return h.get("amount", 0) + h.get("absorbed", 0)


def link_cast(iv, casts_by_source, all_casts, aura_to_cast_ids):
    if iv["start"] is None:
        return None
    aid = iv["abilityID"]
    cast_ids = aura_to_cast_ids.get(aid, {aid})
    src = iv["sourceID"]
    cands = all_casts if (aid == 145629 and src == -1) else casts_by_source.get(src, [])
    max_delay = 2200 if aid == 1307578 else 500
    matches = [
        c for c in cands
        if c["abilityGameID"] in cast_ids and -50 <= iv["start"] - c["timestamp"] <= max_delay
    ]
    return matches[0] if len(matches) == 1 else (matches[-1] if matches else None)


AURA_TO_CAST_IDS = {
    145629: {51052},
    97463: {97462},
    381755: {198103},
    432496: {432459},
    1307578: {1291894},
    1255200: {1254339},
    81256: {49028},
    11327: {1856},
}

MONITORED_AURAS = {
    1966, 31224, 5277, 185311, 1264407, 1264568, 386237, 11327,
    23920, 386208, 118038, 97463,
    108271, 381755, 2645, 79206,
    55233, 48707, 81256, 48792, 49039, 145629, 195181, 77535, 391527, 434034, 206967, 207203, 48265,
    31884, 31821, 465, 414193, 6940, 1022, 432496, 432472, 642, 498, 1307578, 1255200,
    1295132, 65116,
}


def analyze_team(sample):
    tid = sample["id"]
    code = sample["code"]
    fight_id = sample["fight"]
    raw_dir = ROOT / sample["pulls"][str(ENCOUNTER_ID)]

    fights_doc = load_json(raw_dir / "fights.json")
    master_doc = load_json(raw_dir / "master-data.json")
    rep_fights = fights_doc["data"]["reportData"]["report"]
    master = master_doc["data"]["reportData"]["report"]["masterData"]

    fight = next(f for f in rep_fights["fights"] if f["id"] == fight_id)
    pull = next(p for p in fight["dungeonPulls"] if p.get("encounterID") == ENCOUNTER_ID)
    pull_id = pull["id"]
    start, end = pull["startTime"], pull["endTime"]
    duration_ms = end - start

    actors = {a["id"]: a for a in master["actors"]}
    abilities = {a["gameID"]: a["name"] for a in master["abilities"]}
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

    # Load all raw streams
    files_present = sorted(p.name for p in raw_dir.glob("*.json"))
    streams = {}
    stream_meta = {}
    for prefix in ["casts-enemies", "casts-friendlies", "damage-taken", "buffs", "healing"]:
        evs, meta = load_paged_stream(raw_dir, prefix, code, fight_id, pull_id, start, end)
        streams[prefix] = evs
        stream_meta[prefix] = meta

    # Enemy actors
    enemy_npcs = []
    enemy_ids = set()
    boss_ids = set()
    guardian_ids = set()
    animated_gold_ids = set()
    for npc in pull.get("enemyNPCs", []):
        nid = npc["id"]
        gid = npc["gameID"]
        a = actors.get(nid, {})
        enemy_npcs.append({
            "id": nid,
            "gameID": gid,
            "name": a.get("name", f"NPC_{gid}"),
            "minInstance": npc.get("minimumInstanceID"),
            "maxInstance": npc.get("maximumInstanceID"),
        })
        enemy_ids.add(nid)
        if gid == 135322:
            boss_ids.add(nid)
        elif gid == 133935:
            guardian_ids.add(nid)
        elif gid == 135406:
            animated_gold_ids.add(nid)

    # All enemy casts & begincasts
    enemy_casts_summary = defaultdict(lambda: {"count": 0, "relMs": [], "targets": Counter(), "sampleRefs": []})
    for e in streams["casts-enemies"]:
        src = e.get("sourceID")
        gid = actors.get(src, {}).get("gameID", src)
        sname = actors.get(src, {}).get("name", str(src))
        ab = e["abilityGameID"]
        aname = abilities.get(ab, str(ab))
        key = f"{gid}|{sname}|{ab}|{aname}|{e['type']}"
        rec = enemy_casts_summary[key]
        rec["count"] += 1
        rec["relMs"].append(e["timestamp"] - start)
        t_id = e.get("targetID")
        t_label = party[t_id]["spec"] if t_id in party else str(t_id)
        rec["targets"][t_label] += 1
        if len(rec["sampleRefs"]) < 3:
            rec["sampleRefs"].append(e["_ref"])

    # All damage-taken events breakdown (including melee, enemy spells, friendly/Sacrifice, environment)
    dmg_summary = defaultdict(lambda: {
        "count": 0, "amount": 0, "absorbed": 0, "raw": 0, "unmitigated": 0,
        "maxAmount": 0, "maxRaw": 0, "hitTypes": Counter(), "bySpec": Counter(),
        "sampleRefs": [],
    })
    for e in streams["damage-taken"]:
        if e["type"] != "damage" or e.get("targetID") not in party_ids:
            continue
        src = e.get("sourceID")
        src_type = "party" if src in party_ids else ("env" if src == -1 else "enemy")
        src_gid = party[src]["spec"] if src in party_ids else (actors.get(src, {}).get("gameID", src))
        src_name = party[src]["name"] if src in party_ids else actors.get(src, {}).get("name", str(src))
        ab = e["abilityGameID"]
        aname = abilities.get(ab, str(ab))
        key = f"{src_type}|{src_gid}|{src_name}|{ab}|{aname}"
        rec = dmg_summary[key]
        amt = e.get("amount", 0)
        absb = e.get("absorbed", 0)
        raw = amt + absb
        rec["count"] += 1
        rec["amount"] += amt
        rec["absorbed"] += absb
        rec["raw"] += raw
        rec["unmitigated"] += e.get("unmitigatedAmount", 0)
        if amt > rec["maxAmount"]:
            rec["maxAmount"] = amt
        if raw > rec["maxRaw"]:
            rec["maxRaw"] = raw
        rec["hitTypes"][str(e.get("hitType"))] += 1
        rec["bySpec"][party[e["targetID"]]["spec"]] += 1
        if len(rec["sampleRefs"]) < 3:
            rec["sampleRefs"].append(e["_ref"])

    # Check enemy buffs in buffs stream
    enemy_buff_events = defaultdict(lambda: {"count": 0, "relMs": [], "sampleRefs": []})
    for e in streams["buffs"]:
        if e.get("targetID") not in party_ids:
            tid_e = e.get("targetID")
            tname = actors.get(tid_e, {}).get("name", str(tid_e))
            ab = e["abilityGameID"]
            aname = abilities.get(ab, str(ab))
            k = f"{tid_e}|{tname}|{ab}|{aname}|{e['type']}"
            enemy_buff_events[k]["count"] += 1
            enemy_buff_events[k]["relMs"].append(e["timestamp"] - start)
            if len(enemy_buff_events[k]["sampleRefs"]) < 3:
                enemy_buff_events[k]["sampleRefs"].append(e["_ref"])

    # Friendly casts & buff intervals
    friendly_casts = [c for c in streams["casts-friendlies"] if c["type"] == "cast" and c.get("sourceID") in party_ids]
    casts_by_source = defaultdict(list)
    for c in friendly_casts:
        casts_by_source[c["sourceID"]].append(c)

    intervals = build_buff_intervals(streams["buffs"], party_ids)
    intervals_by_target = defaultdict(list)
    for iv in intervals:
        intervals_by_target[iv["targetID"]].append(iv)

    # All party key skill casts & intervals
    key_casts_by_spec = defaultdict(lambda: defaultdict(list))
    for c in friendly_casts:
        sid = c["abilityGameID"]
        if sid in KEY_PLAYER_SPELLS:
            spec = party[c["sourceID"]]["spec"]
            t_id = c.get("targetID")
            t_spec = party[t_id]["spec"] if t_id in party else None
            key_casts_by_spec[spec][f"{sid}:{KEY_PLAYER_SPELLS[sid]}"].append({
                "relMs": c["timestamp"] - start,
                "targetID": t_id,
                "targetSpec": t_spec,
                "ref": c["_ref"],
            })

    # Absorb events index
    absorb_events = [e for e in streams["healing"] if e["type"] == "absorbed" and e.get("targetID") in party_ids]
    heal_events = [e for e in streams["healing"] if e["type"] == "heal" and e.get("targetID") in party_ids]

    def match_absorbs_to_hits(hits_list, tol_ms=100):
        matched = defaultdict(list)
        unmatched = []
        for ab in absorb_events:
            cands = [
                h for h in hits_list
                if h["targetID"] == ab["targetID"]
                and h["sourceID"] == ab.get("attackerID")
                and h["abilityGameID"] == ab.get("extraAbilityGameID")
                and abs(h["timestamp"] - ab["timestamp"]) <= tol_ms
            ]
            if len(cands) == 1:
                matched[cands[0]["_ref"]].append(ab)
            elif len(cands) > 1:
                # pick closest
                best = min(cands, key=lambda h: abs(h["timestamp"] - ab["timestamp"]))
                matched[best["_ref"]].append(ab)
            else:
                # only count as unmatched if it matches the spell ID of hits_list
                if hits_list and ab.get("extraAbilityGameID") in {h["abilityGameID"] for h in hits_list} and ab.get("attackerID") in {h["sourceID"] for h in hits_list}:
                    unmatched.append(ab["_ref"])
        return matched, unmatched

    # ------------------------------------------------------------
    # 1. SERPENTINE GUST (cast 1311987 -> damage 1311988)
    # ------------------------------------------------------------
    gust_casts = [e for e in streams["casts-enemies"] if e["type"] == "cast" and e["sourceID"] in boss_ids and e["abilityGameID"] == 1311987]
    gust_begins = [e for e in streams["casts-enemies"] if e["type"] == "begincast" and e["sourceID"] in boss_ids and e["abilityGameID"] == 1311987]
    gust_hits = [e for e in streams["damage-taken"] if e["type"] == "damage" and e["sourceID"] in boss_ids and e["abilityGameID"] == 1311988 and e["targetID"] in party_ids]

    gust_abs_map, gust_unmatched_abs = match_absorbs_to_hits(gust_hits, 100)
    gust_rounds = []
    gust_unmatched_hits = []
    assigned_gust = set()
    for rnum, cast in enumerate(gust_casts, 1):
        rhits = [h for h in gust_hits if -50 <= h["timestamp"] - cast["timestamp"] <= 6500]
        for h in rhits:
            assigned_gust.add(h["_ref"])
        pulses_100 = cluster_pulses(rhits, 100)
        pulses_80 = cluster_pulses(rhits, 80)
        first_ts = rhits[0]["timestamp"] if rhits else cast["timestamp"]
        last_ts = rhits[-1]["timestamp"] if rhits else cast["timestamp"]

        per_spec = {}
        for spec, aid in spec_to_aid.items():
            shits = [h for h in rhits if h["targetID"] == aid]
            sfirst = shits[0]["timestamp"] if shits else None
            # Check covering auras
            auras_cov = []
            for iv in intervals_by_target[aid]:
                if iv["abilityID"] not in MONITORED_AURAS:
                    continue
                cov_pulses = []
                cov_modes = Counter()
                for pi, p in enumerate(pulses_100, 1):
                    for h in p:
                        if h["targetID"] == aid:
                            m = aura_covers_hit(iv, h)
                            if m not in {"outside", "boundary_unknown"}:
                                cov_pulses.append(pi)
                                cov_modes[m] += 1
                if cov_pulses:
                    c = link_cast(iv, casts_by_source, friendly_casts, AURA_TO_CAST_IDS)
                    auras_cov.append({
                        "abilityID": iv["abilityID"],
                        "name": KEY_PLAYER_SPELLS.get(iv["abilityID"], abilities.get(iv["abilityID"], str(iv["abilityID"]))),
                        "sourceSpec": party[iv["sourceID"]]["spec"] if iv["sourceID"] in party else str(iv["sourceID"]),
                        "pulses": sorted(set(cov_pulses)),
                        "modes": dict(cov_modes),
                        "castRelToFirstHitMs": (c["timestamp"] - sfirst) if (c and sfirst is not None) else None,
                        "castRelMs": (c["timestamp"] - start) if c else None,
                        "castRef": c["_ref"] if c else None,
                        "buffStartRelMs": (iv["start"] - start) if iv["start"] is not None else None,
                        "buffEndRelMs": (iv["end"] - start) if iv["end"] is not None else None,
                        "buffRef": iv["events"][0]["_ref"],
                    })
            # Absorbs on this spec's hits
            abs_by_spell = defaultdict(lambda: {"amount": 0, "count": 0, "refs": []})
            for h in shits:
                for ab in gust_abs_map.get(h["_ref"], []):
                    ab_id = ab["abilityGameID"]
                    abs_by_spell[f"{ab_id}:{abilities.get(ab_id, ab_id)}"]["amount"] += ab.get("amount", 0)
                    abs_by_spell[f"{ab_id}:{abilities.get(ab_id, ab_id)}"]["count"] += 1
                    if len(abs_by_spell[f"{ab_id}:{abilities.get(ab_id, ab_id)}"]["refs"]) < 2:
                        abs_by_spell[f"{ab_id}:{abilities.get(ab_id, ab_id)}"]["refs"].append(ab["_ref"])
            # Key heals during [first_ts-1000, last_ts+5000]
            key_heals = defaultdict(lambda: {"amount": 0, "overheal": 0, "count": 0, "details": []})
            for he in heal_events:
                if he["targetID"] != aid:
                    continue
                if not (first_ts - 1000 <= he["timestamp"] <= last_ts + 5000):
                    continue
                hid = he["abilityGameID"]
                if hid in {31616, 185311, 202166, 202147, 458245, 1295247, 633, 45470, 48743, 8004, 326808}:
                    k = f"{hid}:{KEY_PLAYER_SPELLS.get(hid, abilities.get(hid, hid))}"
                    key_heals[k]["amount"] += he.get("amount", 0)
                    key_heals[k]["overheal"] += he.get("overheal", 0)
                    key_heals[k]["count"] += 1
                    if len(key_heals[k]["details"]) < 4:
                        key_heals[k]["details"].append({
                            "relMs": he["timestamp"] - start,
                            "amount": he.get("amount", 0),
                            "overheal": he.get("overheal", 0),
                            "hp": he.get("hitPoints"),
                            "maxHp": he.get("maxHitPoints"),
                            "ref": he["_ref"],
                        })
            per_spec[spec] = {
                "hitCount": len(shits),
                "zeroDamageHits": sum(1 for h in shits if h.get("amount", 0) == 0),
                "amount": sum(h.get("amount", 0) for h in shits),
                "absorbed": sum(h.get("absorbed", 0) for h in shits),
                "rawDamage": sum(hit_raw(h) for h in shits),
                "unmitigated": sum(h.get("unmitigatedAmount", 0) for h in shits),
                "maxRawHit": max((hit_raw(h) for h in shits), default=0),
                "maxNetHit": max((h.get("amount", 0) for h in shits), default=0),
                "hitTypes": dict(Counter(str(h.get("hitType")) for h in shits)),
                "auras": auras_cov,
                "absorbs": dict(abs_by_spell),
                "keyHeals": dict(key_heals),
                "xyFirst": [shits[0].get("x"), shits[0].get("y")] if shits else None,
                "xyLast": [shits[-1].get("x"), shits[-1].get("y")] if shits else None,
            }

        # Healer self-auras overlapping this round (Avenging Wrath 31884, Aura Mastery 31821)
        hpal_id = spec_to_aid["Holy"]
        healer_self_auras = []
        for iv in intervals_by_target[hpal_id]:
            if iv["abilityID"] not in {31884, 31821}:
                continue
            s_iv = iv["start"] if iv["start"] is not None else start
            e_iv = iv["end"] if iv["end"] is not None else end
            if s_iv <= last_ts and e_iv >= first_ts:
                c = link_cast(iv, casts_by_source, friendly_casts, AURA_TO_CAST_IDS)
                healer_self_auras.append({
                    "abilityID": iv["abilityID"],
                    "name": KEY_PLAYER_SPELLS.get(iv["abilityID"]),
                    "startRelMs": (iv["start"] - start) if iv["start"] is not None else None,
                    "endRelMs": (iv["end"] - start) if iv["end"] is not None else None,
                    "castRelMs": (c["timestamp"] - start) if c else None,
                    "castRef": c["_ref"] if c else None,
                    "buffRef": iv["events"][0]["_ref"],
                })

        # Nearby BoP/LoH/Sacrifice/AMZ/Rallying Cry casts
        team_casts_nearby = []
        for c in friendly_casts:
            if c["abilityGameID"] in {97462, 51052, 31884, 31821, 1291894, 6940, 1022, 633, 432459, 642, 498}:
                if first_ts - 8000 <= c["timestamp"] <= last_ts + 2000:
                    t_id = c.get("targetID")
                    team_casts_nearby.append({
                        "spec": party[c["sourceID"]]["spec"],
                        "skillID": c["abilityGameID"],
                        "skill": KEY_PLAYER_SPELLS.get(c["abilityGameID"]),
                        "relMs": c["timestamp"] - start,
                        "relToFirstHitMs": c["timestamp"] - first_ts,
                        "targetSpec": party[t_id]["spec"] if t_id in party else None,
                        "ref": c["_ref"],
                    })

        gust_rounds.append({
            "round": rnum,
            "castRelMs": cast["timestamp"] - start,
            "castRef": cast["_ref"],
            "firstHitRelMs": first_ts - start,
            "lastHitRelMs": last_ts - start,
            "spanMs": last_ts - first_ts,
            "pulses100ms": len(pulses_100),
            "pulses80ms": len(pulses_80),
            "pulseSizes100ms": [len(p) for p in pulses_100],
            "pulseRelMs100ms": [p[0]["timestamp"] - start for p in pulses_100],
            "hitCount": len(rhits),
            "totalAmount": sum(h.get("amount", 0) for h in rhits),
            "totalAbsorbed": sum(h.get("absorbed", 0) for h in rhits),
            "totalRawDamage": sum(hit_raw(h) for h in rhits),
            "maxRawHit": max((hit_raw(h) for h in rhits), default=0),
            "healerSelfAuras": healer_self_auras,
            "teamCastsNearby": team_casts_nearby,
            "perSpec": per_spec,
        })
    gust_unmatched_hits = [h["_ref"] for h in gust_hits if h["_ref"] not in assigned_gust]

    # ------------------------------------------------------------
    # 2. SPIT GOLD (cast 265773, telegraph 1306736, damage 1312104 & 265773)
    # ------------------------------------------------------------
    spit_casts = [e for e in streams["casts-enemies"] if e["type"] == "cast" and e["sourceID"] in boss_ids and e["abilityGameID"] == 265773]
    spit_telegraphs = [e for e in streams["casts-enemies"] if e["sourceID"] in boss_ids and e["abilityGameID"] == 1306736]
    spit_hits = [e for e in streams["damage-taken"] if e["type"] == "damage" and e["sourceID"] in boss_ids and e["abilityGameID"] in {1312104, 265773} and e["targetID"] in party_ids]
    spit_abs_map, spit_unmatched_abs = match_absorbs_to_hits(spit_hits, 100)

    spit_rounds = []
    assigned_spit = set()
    for rnum, cast in enumerate(spit_casts, 1):
        rhits = [h for h in spit_hits if -50 <= h["timestamp"] - cast["timestamp"] <= 6500]
        for h in rhits:
            assigned_spit.add(h["_ref"])
        pulses_80 = cluster_pulses(rhits, 80)
        pulses_100 = cluster_pulses(rhits, 100)
        first_ts = rhits[0]["timestamp"] if rhits else cast["timestamp"]
        last_ts = rhits[-1]["timestamp"] if rhits else cast["timestamp"]
        targets_hit = sorted({party[h["targetID"]]["spec"] for h in rhits})

        per_target = {}
        for spec in targets_hit:
            aid = spec_to_aid[spec]
            shits = [h for h in rhits if h["targetID"] == aid]
            sfirst = shits[0]["timestamp"]
            auras_cov = []
            for iv in intervals_by_target[aid]:
                if iv["abilityID"] not in MONITORED_AURAS:
                    continue
                cov_hits = []
                for idx_h, h in enumerate(shits, 1):
                    m = aura_covers_hit(iv, h)
                    if m not in {"outside", "boundary_unknown"}:
                        cov_hits.append(idx_h)
                if cov_hits:
                    c = link_cast(iv, casts_by_source, friendly_casts, AURA_TO_CAST_IDS)
                    auras_cov.append({
                        "abilityID": iv["abilityID"],
                        "name": KEY_PLAYER_SPELLS.get(iv["abilityID"], abilities.get(iv["abilityID"], str(iv["abilityID"]))),
                        "sourceSpec": party[iv["sourceID"]]["spec"] if iv["sourceID"] in party else str(iv["sourceID"]),
                        "coveredTicks": len(cov_hits),
                        "totalTicks": len(shits),
                        "castRelToFirstHitMs": (c["timestamp"] - sfirst) if c else None,
                        "castRelMs": (c["timestamp"] - start) if c else None,
                        "castRef": c["_ref"] if c else None,
                    })
            abs_by_spell = defaultdict(int)
            for h in shits:
                for ab in spit_abs_map.get(h["_ref"], []):
                    abs_by_spell[f"{ab['abilityGameID']}:{abilities.get(ab['abilityGameID'], ab['abilityGameID'])}"] += ab.get("amount", 0)
            # Impending Victory / Crimson Vial / Health Potion / Nature's Guardian / LoH heals
            heals_spit = defaultdict(lambda: {"amount": 0, "overheal": 0, "count": 0})
            for he in heal_events:
                if he["targetID"] == aid and first_ts - 1000 <= he["timestamp"] <= last_ts + 5000:
                    hid = he["abilityGameID"]
                    if hid in {31616, 185311, 202166, 1295247, 633, 8004}:
                        k = f"{hid}:{KEY_PLAYER_SPELLS.get(hid, abilities.get(hid, hid))}"
                        heals_spit[k]["amount"] += he.get("amount", 0)
                        heals_spit[k]["overheal"] += he.get("overheal", 0)
                        heals_spit[k]["count"] += 1
            per_target[spec] = {
                "ticks": len(shits),
                "tickSpellIDs": dict(Counter(h["abilityGameID"] for h in shits)),
                "tickRelMs": [h["timestamp"] - start for h in shits],
                "amount": sum(h.get("amount", 0) for h in shits),
                "absorbed": sum(h.get("absorbed", 0) for h in shits),
                "rawDamage": sum(hit_raw(h) for h in shits),
                "maxRawTick": max((hit_raw(h) for h in shits), default=0),
                "auras": auras_cov,
                "absorbs": dict(abs_by_spell),
                "heals": dict(heals_spit),
            }

        # Gap to next Gust
        next_gust = next((g for g in gust_rounds if g["firstHitRelMs"] > first_ts - start), None)
        gap_to_gust_ms = (next_gust["firstHitRelMs"] - (last_ts - start)) if next_gust else None

        spit_rounds.append({
            "round": rnum,
            "castRelMs": cast["timestamp"] - start,
            "castRef": cast["_ref"],
            "firstHitRelMs": first_ts - start,
            "lastHitRelMs": last_ts - start,
            "pulses80ms": len(pulses_80),
            "pulses100ms": len(pulses_100),
            "pulseDetails80ms": [[h["timestamp"] - start for h in p] for p in pulses_80],
            "pulseDetails100ms": [[h["timestamp"] - start for h in p] for p in pulses_100],
            "hitCount": len(rhits),
            "targets": targets_hit,
            "totalRawDamage": sum(hit_raw(h) for h in rhits),
            "totalAmount": sum(h.get("amount", 0) for h in rhits),
            "maxRawTick": max((hit_raw(h) for h in rhits), default=0),
            "gapToNextGustMs": gap_to_gust_ms,
            "perTarget": per_target,
        })
    spit_unmatched_hits = [h["_ref"] for h in spit_hits if h["_ref"] not in assigned_spit]

    # ------------------------------------------------------------
    # 3. TAIL THRASH (265910) + BDK DEATH STRIKE & MELEE AUDIT
    # ------------------------------------------------------------
    tail_casts = [e for e in streams["casts-enemies"] if e["type"] == "cast" and e["sourceID"] in boss_ids and e["abilityGameID"] == 265910]
    tail_hits = [e for e in streams["damage-taken"] if e["type"] == "damage" and e["sourceID"] in boss_ids and e["abilityGameID"] == 265910 and e["targetID"] in party_ids]
    tail_abs_map, tail_unmatched_abs = match_absorbs_to_hits(tail_hits, 100)

    bdk_id = spec_to_aid["Blood"]
    bdk_ds_heals = [e for e in heal_events if e["targetID"] == bdk_id and e["abilityGameID"] == 45470]
    bdk_melee_hits = [e for e in streams["damage-taken"] if e["type"] == "damage" and e["targetID"] == bdk_id and e["abilityGameID"] == 1]
    bdk_all_hits = [e for e in streams["damage-taken"] if e["type"] == "damage" and e["targetID"] == bdk_id and e.get("sourceID") not in party_ids]
    # Also check Blood Shield absorbs by extraAbilityGameID
    blood_shield_abs = [e for e in absorb_events if e["targetID"] == bdk_id and e["abilityGameID"] == 77535]
    bs_by_source_spell = defaultdict(lambda: {"count": 0, "amount": 0})
    for ab in blood_shield_abs:
        ex = ab.get("extraAbilityGameID")
        atk = ab.get("attackerID")
        atk_name = actors.get(atk, {}).get("name", str(atk))
        k = f"{atk_name}|{ex}:{abilities.get(ex, ex)}"
        bs_by_source_spell[k]["count"] += 1
        bs_by_source_spell[k]["amount"] += ab.get("amount", 0)

    # Check BDK Bone Shield stack events & classResources
    bone_shield_events = [e for e in streams["buffs"] if e.get("targetID") == bdk_id and e["abilityGameID"] == 195181]
    bone_stack_samples = [
        {"relMs": e["timestamp"] - start, "type": e["type"], "stack": e.get("stack"), "ref": e["_ref"]}
        for e in bone_shield_events[:10]
    ]

    tail_rounds = []
    ds_window_refs_tail = defaultdict(list)  # ref -> list of (round, phase)
    ds_stats_tail = {
        "before": {"count": 0, "amount": 0, "overheal": 0},
        "during": {"count": 0, "amount": 0, "overheal": 0},
        "after": {"count": 0, "amount": 0, "overheal": 0},
    }
    for rnum, cast in enumerate(tail_casts, 1):
        rhits = [h for h in tail_hits if -50 <= h["timestamp"] - cast["timestamp"] <= 250]
        h = rhits[0] if rhits else None
        hit_ts = h["timestamp"] if h else cast["timestamp"]
        t_id = h["targetID"] if h else bdk_id
        # Auras covering hit
        auras_cov = []
        if h:
            for iv in intervals_by_target[t_id]:
                if iv["abilityID"] not in MONITORED_AURAS:
                    continue
                m = aura_covers_hit(iv, h)
                if m not in {"outside", "boundary_unknown"}:
                    c = link_cast(iv, casts_by_source, friendly_casts, AURA_TO_CAST_IDS)
                    auras_cov.append({
                        "abilityID": iv["abilityID"],
                        "name": KEY_PLAYER_SPELLS.get(iv["abilityID"], abilities.get(iv["abilityID"], str(iv["abilityID"]))),
                        "sourceSpec": party[iv["sourceID"]]["spec"] if iv["sourceID"] in party else str(iv["sourceID"]),
                        "mode": m,
                        "castRelToHitMs": (c["timestamp"] - hit_ts) if c else None,
                    })
        abs_by_spell = defaultdict(int)
        if h:
            for ab in tail_abs_map.get(h["_ref"], []):
                abs_by_spell[f"{ab['abilityGameID']}:{abilities.get(ab['abilityGameID'], ab['abilityGameID'])}"] += ab.get("amount", 0)

        # Blood shield absorbed by melee in 5s before Tail Thrash
        bs_melee_pre5s = [
            ab for ab in blood_shield_abs
            if ab.get("extraAbilityGameID") == 1 and hit_ts - 5000 <= ab["timestamp"] < hit_ts
        ]
        # BDK Runic Power (classResources) at hit
        rp_at_hit = None
        if h and "classResources" in h:
            rp_at_hit = h["classResources"]
        # Bone shield stack at hit (last stack event <= hit_ts)
        bs_stack_at_hit = None
        for be in bone_shield_events:
            if be["timestamp"] <= hit_ts:
                if "stack" in be:
                    bs_stack_at_hit = be["stack"]
                elif be["type"] == "removebuff":
                    bs_stack_at_hit = 0
            else:
                break

        # Death Strike before/during/after (exact engine bounds: [hit_ts-10000, hit_ts), [hit_ts, hit_ts], (hit_ts, hit_ts+5000])
        ds_round = {"before": 0, "during": 0, "after": 0}
        if h:
            for he in bdk_ds_heals:
                ts_h = he["timestamp"]
                if hit_ts - 10000 <= ts_h <= min(end, hit_ts + 5000):
                    ph = "before" if ts_h < hit_ts else ("after" if ts_h > hit_ts else "during")
                    ds_round[ph] += 1
                    ds_stats_tail[ph]["count"] += 1
                    ds_stats_tail[ph]["amount"] += he.get("amount", 0)
                    ds_stats_tail[ph]["overheal"] += he.get("overheal", 0)
                    ds_window_refs_tail[he["_ref"]].append(f"tail_R{rnum}_{ph}")

        # Overlap with Spit Gold
        overlapping_spit = None
        for sr in spit_rounds:
            if sr["firstHitRelMs"] - 5000 <= hit_ts - start <= sr["lastHitRelMs"] + 5000:
                overlapping_spit = {
                    "spitRound": sr["round"],
                    "spitFirstRelMs": sr["firstHitRelMs"],
                    "spitLastRelMs": sr["lastHitRelMs"],
                    "tailRelToSpitFirstMs": (hit_ts - start) - sr["firstHitRelMs"],
                    "tailRelToSpitLastMs": (hit_ts - start) - sr["lastHitRelMs"],
                }

        tail_rounds.append({
            "round": rnum,
            "castRelMs": cast["timestamp"] - start,
            "castRef": cast["_ref"],
            "hitRelMs": (hit_ts - start) if h else None,
            "hitRef": h["_ref"] if h else None,
            "targetSpec": party[t_id]["spec"] if t_id in party else str(t_id),
            "hitType": h.get("hitType") if h else None,
            "amount": h.get("amount", 0) if h else 0,
            "absorbed": h.get("absorbed", 0) if h else 0,
            "rawDamage": hit_raw(h) if h else 0,
            "unmitigated": h.get("unmitigatedAmount", 0) if h else 0,
            "hp": h.get("hitPoints") if h else None,
            "maxHp": h.get("maxHitPoints") if h else None,
            "classResources": rp_at_hit,
            "boneShieldStack": bs_stack_at_hit,
            "xy": [h.get("x"), h.get("y")] if h else None,
            "auras": auras_cov,
            "absorbs": dict(abs_by_spell),
            "bloodShieldMeleeAbsorbedPre5s": sum(a.get("amount", 0) for a in bs_melee_pre5s),
            "bloodShieldMeleeHitsPre5s": len(bs_melee_pre5s),
            "deathStrikeCounts": ds_round,
            "spitOverlap": overlapping_spit,
        })

    # Check Death Strike double-counting between Tail Thrash and Gust/Spit windows
    ds_also_in_gust = 0
    for he in bdk_ds_heals:
        ts_h = he["timestamp"]
        in_tail = he["_ref"] in ds_window_refs_tail
        in_gust = any(
            (g["firstHitRelMs"] + start) - 10000 <= ts_h <= min(end, (g["lastHitRelMs"] + start) + 5000)
            for g in gust_rounds
        )
        if in_tail and in_gust:
            ds_also_in_gust += 1

    # BDK melee stats & parries with vs without DRW
    drw_intervals = [iv for iv in intervals_by_target[bdk_id] if iv["abilityID"] == 81256]
    def in_drw(ts):
        return any((iv["start"] is None or ts >= iv["start"]) and (iv["end"] is None or ts <= iv["end"]) for iv in drw_intervals)

    melee_parry_drw = sum(1 for h in bdk_melee_hits if h.get("hitType") == 8 and in_drw(h["timestamp"]))
    melee_total_drw = sum(1 for h in bdk_melee_hits if in_drw(h["timestamp"]))
    melee_parry_nodrw = sum(1 for h in bdk_melee_hits if h.get("hitType") == 8 and not in_drw(h["timestamp"]))
    melee_total_nodrw = sum(1 for h in bdk_melee_hits if not in_drw(h["timestamp"]))

    # ------------------------------------------------------------
    # 4. LUCRE'S CALL / MOLTEN GOLD / GUARDIAN / SPECIAL CHECKS
    # ------------------------------------------------------------
    lucre_casts = [e for e in streams["casts-enemies"] if e["type"] == "cast" and e["sourceID"] in boss_ids and e["abilityGameID"] == 265923]
    lucre_begins = [e for e in streams["casts-enemies"] if e["type"] == "begincast" and e["sourceID"] in boss_ids and e["abilityGameID"] == 265923]
    molten_hits = [e for e in streams["damage-taken"] if e["type"] == "damage" and e["abilityGameID"] == 265914 and e["targetID"] in party_ids]

    guardian_hits = [e for e in streams["damage-taken"] if e["type"] == "damage" and e["sourceID"] in guardian_ids and e["targetID"] in party_ids]
    guardian_casts = [e for e in streams["casts-enemies"] if e["sourceID"] in guardian_ids]
    guardian_heavy_slams = [h for h in guardian_hits if h["abilityGameID"] == 1310755]
    guardian_melee = [h for h in guardian_hits if h["abilityGameID"] == 1]

    # Holy Bulwark (432459 cast / 432496 buff / 432607 absorb) on BDK during Guardian vs whole fight
    guardian_end_ts = max((e["timestamp"] for e in guardian_hits + guardian_casts), default=None)
    hb_casts = [c for c in friendly_casts if c["abilityGameID"] == 432459]
    hb_buffs_bdk = [iv for iv in intervals_by_target[bdk_id] if iv["abilityID"] == 432496]
    hb_abs_bdk_guardian = [ab for ab in absorb_events if ab["targetID"] == bdk_id and ab["abilityGameID"] == 432607 and ab.get("attackerID") in guardian_ids]

    # Check Defensive Stance (386208) & Will of the Necropolis (206967) absorb events
    warr_id = spec_to_aid["Arms"]
    def_stance_abs = [ab for ab in absorb_events if ab["abilityGameID"] == 386208]
    def_stance_intervals = [iv for iv in intervals_by_target[warr_id] if iv["abilityID"] == 386208]
    def_stance_total_ms = sum(
        ((iv["end"] if iv["end"] is not None else end) - (iv["start"] if iv["start"] is not None else start))
        for iv in def_stance_intervals
    )
    wotn_abs = [ab for ab in absorb_events if ab["abilityGameID"] == 206967]

    # Check Aura Mastery (31821) buff targets across ENTIRE buff stream
    am_buff_targets = Counter(
        (party[e["targetID"]]["spec"] if e["targetID"] in party else str(e["targetID"]))
        for e in streams["buffs"] if e["abilityGameID"] == 31821
    )
    # Check Devotion Aura (465) buff targets
    devo_buff_targets = Counter(
        (party[e["targetID"]]["spec"] if e["targetID"] in party else str(e["targetID"]))
        for e in streams["buffs"] if e["abilityGameID"] == 465
    )

    # Check Blessing of Sacrifice (6940): casts, buff targets, AND Paladin self-damage 6940!
    sac_casts = [
        {
            "relMs": c["timestamp"] - start,
            "targetSpec": party[c["targetID"]]["spec"] if c.get("targetID") in party else str(c.get("targetID")),
            "ref": c["_ref"],
        }
        for c in friendly_casts if c["abilityGameID"] == 6940
    ]
    sac_buffs = [
        {
            "targetSpec": party[iv["targetID"]]["spec"],
            "startRelMs": (iv["start"] - start) if iv["start"] is not None else None,
            "endRelMs": (iv["end"] - start) if iv["end"] is not None else None,
            "ref": iv["events"][0]["_ref"],
        }
        for iv in intervals if iv["abilityID"] == 6940
    ]
    sac_transfer_dmg = [
        e for e in streams["damage-taken"]
        if e["type"] == "damage" and e["abilityGameID"] == 6940 and e["targetID"] in party_ids
    ]

    # Check Blessing of Protection (1022): casts, buffs, and surrounding context!
    bop_casts = [
        {
            "relMs": c["timestamp"] - start,
            "targetSpec": party[c["targetID"]]["spec"] if c.get("targetID") in party else str(c.get("targetID")),
            "ref": c["_ref"],
        }
        for c in friendly_casts if c["abilityGameID"] == 1022
    ]

    # Check Soulcoil Barrier (1291894 cast -> 1307578 buff & absorb) per target!
    soulcoil_casts = [
        {"relMs": c["timestamp"] - start, "ref": c["_ref"]}
        for c in friendly_casts if c["abilityGameID"] == 1291894
    ]
    soulcoil_abs_by_target = defaultdict(lambda: {"count": 0, "amount": 0, "byExtraSpell": Counter()})
    for ab in absorb_events:
        if ab["abilityGameID"] == 1307578:
            sp = party[ab["targetID"]]["spec"]
            soulcoil_abs_by_target[sp]["count"] += 1
            soulcoil_abs_by_target[sp]["amount"] += ab.get("amount", 0)
            ex = ab.get("extraAbilityGameID")
            soulcoil_abs_by_target[sp]["byExtraSpell"][f"{ex}:{abilities.get(ex, ex)}"] += ab.get("amount", 0)
    soulcoil_buffs_by_target = Counter(
        party[iv["targetID"]]["spec"] for iv in intervals if iv["abilityID"] == 1307578
    )

    # Check Rallying Cry (97462 cast -> 97463 buff) on all 5 players
    rc_casts = [{"relMs": c["timestamp"] - start, "ref": c["_ref"]} for c in friendly_casts if c["abilityGameID"] == 97462]
    rc_buffs = [
        {
            "targetSpec": party[iv["targetID"]]["spec"],
            "startRelMs": (iv["start"] - start) if iv["start"] is not None else None,
            "endRelMs": (iv["end"] - start) if iv["end"] is not None else None,
            "ref": iv["events"][0]["_ref"],
        }
        for iv in intervals if iv["abilityID"] == 97463
    ]

    # Check AMZ (51052 cast -> 145629 buff) on all 5 players
    amz_casts = [{"relMs": c["timestamp"] - start, "ref": c["_ref"]} for c in friendly_casts if c["abilityGameID"] == 51052]
    amz_buffs = [
        {
            "targetSpec": party[iv["targetID"]]["spec"],
            "startRelMs": (iv["start"] - start) if iv["start"] is not None else None,
            "endRelMs": (iv["end"] - start) if iv["end"] is not None else None,
            "ref": iv["events"][0]["_ref"],
        }
        for iv in intervals if iv["abilityID"] == 145629
    ]

    # Check Avenging Wrath (31884) casts, buff durations, and Awakening (414193) / Light's Protection / talent buffs on HPal!
    aw_casts = [{"relMs": c["timestamp"] - start, "ref": c["_ref"]} for c in friendly_casts if c["sourceID"] == hpal_id and c["abilityGameID"] == 31884]
    aw_intervals = [
        {
            "startRelMs": (iv["start"] - start) if iv["start"] is not None else None,
            "endRelMs": (iv["end"] - start) if iv["end"] is not None else None,
            "durMs": (iv["end"] - iv["start"]) if (iv["start"] is not None and iv["end"] is not None) else None,
            "castLinked": link_cast(iv, casts_by_source, friendly_casts, AURA_TO_CAST_IDS) is not None,
            "ref": iv["events"][0]["_ref"],
        }
        for iv in intervals_by_target[hpal_id] if iv["abilityID"] == 31884
    ]
    awakening_events = [e for e in streams["buffs"] if e["targetID"] == hpal_id and e["abilityGameID"] == 414193]

    # Check Rogue Cloak (31224) & Evasion (5277) detailed hits during active intervals
    rogue_id = spec_to_aid["Subtlety"]
    rogue_cloak_detail = []
    for iv in intervals_by_target[rogue_id]:
        if iv["abilityID"] == 31224:
            s_iv = iv["start"] if iv["start"] is not None else start
            e_iv = iv["end"] if iv["end"] is not None else end
            hits_during = [
                {
                    "relMs": h["timestamp"] - start,
                    "spell": f"{h['abilityGameID']}:{abilities.get(h['abilityGameID'], h['abilityGameID'])}",
                    "amount": h.get("amount", 0),
                    "absorbed": h.get("absorbed", 0),
                    "mitigated": h.get("mitigated", 0),
                    "unmitigated": h.get("unmitigatedAmount", 0),
                    "hitType": h.get("hitType"),
                    "ref": h["_ref"],
                }
                for h in streams["damage-taken"]
                if h["type"] == "damage" and h["targetID"] == rogue_id and s_iv <= h["timestamp"] <= e_iv
            ]
            rogue_cloak_detail.append({
                "startRelMs": s_iv - start,
                "endRelMs": e_iv - start,
                "durMs": e_iv - s_iv,
                "hitsDuring": hits_during,
            })

    rogue_evasion_detail = []
    for iv in intervals_by_target[rogue_id]:
        if iv["abilityID"] == 5277:
            s_iv = iv["start"] if iv["start"] is not None else start
            e_iv = iv["end"] if iv["end"] is not None else end
            hits_during = [
                {
                    "relMs": h["timestamp"] - start,
                    "spell": f"{h['abilityGameID']}:{abilities.get(h['abilityGameID'], h['abilityGameID'])}",
                    "amount": h.get("amount", 0),
                    "absorbed": h.get("absorbed", 0),
                    "unmitigated": h.get("unmitigatedAmount", 0),
                    "hitType": h.get("hitType"),
                    "ref": h["_ref"],
                }
                for h in streams["damage-taken"]
                if h["type"] == "damage" and h["targetID"] == rogue_id and s_iv <= h["timestamp"] <= e_iv
            ]
            rogue_evasion_detail.append({
                "startRelMs": s_iv - start,
                "endRelMs": e_iv - start,
                "durMs": e_iv - s_iv,
                "hitsDuring": hits_during,
            })

    # Check Elemental Shaman Nature's Guardian (31616) full details on 2139
    sham_id = spec_to_aid["Elemental"]
    ng_heals = [
        {
            "relMs": he["timestamp"] - start,
            "amount": he.get("amount", 0),
            "overheal": he.get("overheal", 0),
            "hp": he.get("hitPoints"),
            "maxHp": he.get("maxHitPoints"),
            "hpPct": round(100.0 * he["hitPoints"] / he["maxHitPoints"], 1) if he.get("maxHitPoints") else None,
            "ref": he["_ref"],
        }
        for he in heal_events if he["targetID"] == sham_id and he["abilityGameID"] == 31616
    ]

    # Check Spell Reflection (23920) hits during intervals (to check if Gust/Spit actually mitigated/reflected!)
    sr_details = []
    for iv in intervals_by_target[warr_id]:
        if iv["abilityID"] == 23920:
            s_iv = iv["start"] if iv["start"] is not None else start
            e_iv = iv["end"] if iv["end"] is not None else end
            hits_during = [
                {
                    "relMs": h["timestamp"] - start,
                    "spellID": h["abilityGameID"],
                    "amount": h.get("amount", 0),
                    "absorbed": h.get("absorbed", 0),
                    "mitigated": h.get("mitigated", 0),
                    "unmitigated": h.get("unmitigatedAmount", 0),
                    "ratioNetToUnmit": round((h.get("amount", 0) + h.get("absorbed", 0)) / h["unmitigatedAmount"], 3) if h.get("unmitigatedAmount") else None,
                    "ref": h["_ref"],
                }
                for h in streams["damage-taken"]
                if h["type"] == "damage" and h["targetID"] == warr_id and s_iv <= h["timestamp"] <= e_iv and h["abilityGameID"] in {1311988, 1312104, 265773}
            ]
            sr_details.append({
                "startRelMs": s_iv - start,
                "endRelMs": e_iv - start,
                "durMs": e_iv - s_iv,
                "hitsCount": len(hits_during),
                "sampleHits": hits_during[:3],
            })

    # Check Warrior Gust hits WITHOUT Spell Reflection/Die by the Sword/Defensive Stance for baseline unmitigated ratio
    warr_gust_baseline_ratios = []
    warr_gust_sr_ratios = []
    for h in gust_hits:
        if h["targetID"] == warr_id and h.get("unmitigatedAmount"):
            snap = set(h.get("buffs", "").split("."))
            ratio = hit_raw(h) / h["unmitigatedAmount"]
            if "23920" in snap and "118038" not in snap and "386208" not in snap and "145629" not in snap:
                warr_gust_sr_ratios.append(round(ratio, 4))
            elif "23920" not in snap and "118038" not in snap and "386208" not in snap and "145629" not in snap:
                warr_gust_baseline_ratios.append(round(ratio, 4))

    # Check Rogue Evasion (5277) raw/unmitigated ratio on Gust (Feint+Evasion vs Feint only)
    rogue_gust_evasion_ratios = []
    rogue_gust_feint_only_ratios = []
    for h in gust_hits:
        if h["targetID"] == rogue_id and h.get("unmitigatedAmount"):
            snap = set(h.get("buffs", "").split("."))
            if "1966" in snap and "31224" not in snap and "145629" not in snap and "6940" not in snap:
                ratio = round(hit_raw(h) / h["unmitigatedAmount"], 4)
                if "5277" in snap:
                    rogue_gust_evasion_ratios.append(ratio)
                else:
                    rogue_gust_feint_only_ratios.append(ratio)

    # Check Holy Bulwark (432459) cast targets across party
    hb_cast_targets = Counter(
        party[c["targetID"]]["spec"] if c.get("targetID") in party else str(c.get("targetID"))
        for c in friendly_casts if c["abilityGameID"] == 432459
    )

    # Check Spit Gold 1312104 double-hits in same second on same target
    spit_1312104_by_sec = Counter()
    for h in spit_hits:
        if h["abilityGameID"] == 1312104:
            spit_1312104_by_sec[(round((h["timestamp"] - start) / 1000.0), party[h["targetID"]]["spec"])] += 1
    spit_double_splash = [
        {"sec": sec, "spec": sp, "count": cnt}
        for (sec, sp), cnt in sorted(spit_1312104_by_sec.items()) if cnt > 1
    ]

    # Check Tail Thrash Blood Shield absorb deltas > 80ms (80ms vs 100ms tolerance impact)
    tail_bs_over_80ms = []
    for ab in blood_shield_abs:
        if ab.get("extraAbilityGameID") == 265910:
            deltas = [abs(ab["timestamp"] - h["timestamp"]) for h in tail_hits]
            if deltas:
                md = min(deltas)
                if md > 80:
                    tail_bs_over_80ms.append({
                        "relMs": ab["timestamp"] - start,
                        "deltaMs": md,
                        "amount": ab.get("amount", 0),
                        "ref": ab["_ref"],
                    })

    # Check Rallying Cry maxHitPoints ratio on Arms Warrior
    rc_max_hp_check = None
    if rc_casts:
        t_rc = rc_casts[0]["relMs"] + start
        pre = [e["maxHitPoints"] for e in streams["damage-taken"] if e["type"] == "damage" and e.get("targetID") == warr_id and t_rc - 15000 <= e["timestamp"] < t_rc and e.get("maxHitPoints")]
        dur = [e["maxHitPoints"] for e in streams["damage-taken"] if e["type"] == "damage" and e.get("targetID") == warr_id and t_rc <= e["timestamp"] <= t_rc + 15000 and e.get("maxHitPoints")]
        if pre and dur:
            rc_max_hp_check = {"before": pre[-1], "during": dur[0], "ratio": round(dur[0] / pre[-1], 4)}

    # Check Defensive Stance (386208) exact absorbed / raw ratio
    def_stance_ratios = []
    for ab in def_stance_abs[:5]:
        cands = [
            h for h in streams["damage-taken"]
            if h["type"] == "damage" and h["targetID"] == warr_id
            and h["abilityGameID"] == ab.get("extraAbilityGameID")
            and abs(h["timestamp"] - ab["timestamp"]) <= 50
        ]
        if cands:
            h0 = cands[0]
            raw_v = hit_raw(h0)
            def_stance_ratios.append({
                "relMs": ab["timestamp"] - start,
                "absorbedBy386208": ab.get("amount", 0),
                "hitRaw": raw_v,
                "ratio": round(ab.get("amount", 0) / raw_v, 4) if raw_v else None,
                "abRef": ab["_ref"],
                "hitRef": h0["_ref"],
            })

    # Check BoP (1022) hitType=10 immune hits during BoP window
    bop_immune_hits = []
    for iv in intervals:
        if iv["abilityID"] == 1022:
            s_iv = iv["start"] if iv["start"] is not None else start
            e_iv = iv["end"] if iv["end"] is not None else end
            for h in streams["damage-taken"]:
                if h["type"] == "damage" and h["targetID"] == iv["targetID"] and s_iv <= h["timestamp"] <= e_iv:
                    bop_immune_hits.append({
                        "relMs": h["timestamp"] - start,
                        "targetSpec": party[h["targetID"]]["spec"],
                        "spell": f"{h['abilityGameID']}:{abilities.get(h['abilityGameID'], h['abilityGameID'])}",
                        "amount": h.get("amount", 0),
                        "absorbed": h.get("absorbed", 0),
                        "hitType": h.get("hitType"),
                        "ref": h["_ref"],
                    })

    # Check Aura Mastery Gust DR comparison (ratio of raw/unmitigated with AM vs without AM on DPS without personals)
    am_intervals = [iv for iv in intervals_by_target[hpal_id] if iv["abilityID"] == 31821]
    def in_am(ts):
        return any((iv["start"] is None or ts >= iv["start"]) and (iv["end"] is None or ts <= iv["end"]) for iv in am_intervals)

    am_ratios = {"withAM": [], "withoutAM": []}
    for h in gust_hits:
        if h["targetID"] == sham_id and h.get("unmitigatedAmount"):
            snap = set(h.get("buffs", "").split("."))
            if "108271" not in snap and "145629" not in snap and "6940" not in snap:
                r = round(hit_raw(h) / h["unmitigatedAmount"], 4)
                if in_am(h["timestamp"]):
                    am_ratios["withAM"].append(r)
                else:
                    am_ratios["withoutAM"].append(r)

    return {
        "teamId": tid,
        "reportCode": code,
        "fightId": fight_id,
        "pullId": pull_id,
        "pullName": pull["name"],
        "keystoneLevel": fight.get("keystoneLevel"),
        "kill": bool(fight.get("kill") and pull.get("kill")),
        "gameVersion": master.get("gameVersion"),
        "logVersion": master.get("logVersion"),
        "durationMs": duration_ms,
        "durationSec": round(duration_ms / 1000.0, 3),
        "filesPresent": files_present,
        "streams": stream_meta,
        "party": list(party.values()),
        "enemyNPCs": enemy_npcs,
        "enemyCasts": {k: {**v, "targets": dict(v["targets"])} for k, v in sorted(enemy_casts_summary.items())},
        "enemyBuffEvents": dict(sorted(enemy_buff_events.items())),
        "damageSummary": {k: {**v, "hitTypes": dict(v["hitTypes"]), "bySpec": dict(v["bySpec"])} for k, v in sorted(dmg_summary.items())},
        "gust": {
            "castCount": len(gust_casts),
            "begincastCount": len(gust_begins),
            "totalHits": len(gust_hits),
            "unmatchedHits": gust_unmatched_hits,
            "unmatchedAbsorbs": gust_unmatched_abs,
            "totalAmount": sum(h.get("amount", 0) for h in gust_hits),
            "totalAbsorbed": sum(h.get("absorbed", 0) for h in gust_hits),
            "totalRawDamage": sum(hit_raw(h) for h in gust_hits),
            "rounds": gust_rounds,
        },
        "spit": {
            "castCount": len(spit_casts),
            "telegraphCount": len(spit_telegraphs),
            "totalHits": len(spit_hits),
            "unmatchedHits": spit_unmatched_hits,
            "unmatchedAbsorbs": spit_unmatched_abs,
            "totalAmount": sum(h.get("amount", 0) for h in spit_hits),
            "totalAbsorbed": sum(h.get("absorbed", 0) for h in spit_hits),
            "totalRawDamage": sum(hit_raw(h) for h in spit_hits),
            "maxRawTick": max((hit_raw(h) for h in spit_hits), default=0),
            "rounds": spit_rounds,
        },
        "tail": {
            "castCount": len(tail_casts),
            "hitCount": len(tail_hits),
            "totalAmount": sum(h.get("amount", 0) for h in tail_hits),
            "totalAbsorbed": sum(h.get("absorbed", 0) for h in tail_hits),
            "totalRawDamage": sum(hit_raw(h) for h in tail_hits),
            "maxRawHit": max((hit_raw(h) for h in tail_hits), default=0),
            "parryCount": sum(1 for h in tail_hits if h.get("hitType") == 8),
            "rounds": tail_rounds,
            "deathStrikeStats": ds_stats_tail,
            "deathStrikeDuplicateInTail": sum(1 for v in ds_window_refs_tail.values() if len(v) > 1),
            "deathStrikeAlsoInGust": ds_also_in_gust,
        },
        "bdkMeleeAudit": {
            "meleeHitCount": len(bdk_melee_hits),
            "meleeAmount": sum(h.get("amount", 0) for h in bdk_melee_hits),
            "meleeAbsorbed": sum(h.get("absorbed", 0) for h in bdk_melee_hits),
            "meleeRaw": sum(hit_raw(h) for h in bdk_melee_hits),
            "allEnemyHitCount": len(bdk_all_hits),
            "allEnemyAmount": sum(h.get("amount", 0) for h in bdk_all_hits),
            "allEnemyRaw": sum(hit_raw(h) for h in bdk_all_hits),
            "meleeShareRawPct": round(100.0 * sum(hit_raw(h) for h in bdk_melee_hits) / sum(hit_raw(h) for h in bdk_all_hits), 2) if bdk_all_hits else 0,
            "meleeShareAmountPct": round(100.0 * sum(h.get("amount", 0) for h in bdk_melee_hits) / sum(h.get("amount", 0) for h in bdk_all_hits), 2) if bdk_all_hits else 0,
            "meleeParriesWithDRW": melee_parry_drw,
            "meleeHitsWithDRW": melee_total_drw,
            "meleeParriesWithoutDRW": melee_parry_nodrw,
            "meleeHitsWithoutDRW": melee_total_nodrw,
            "nonTankMeleeCount": sum(1 for e in streams["damage-taken"] if e["type"] == "damage" and e["abilityGameID"] == 1 and e["targetID"] in party_ids and e["targetID"] != bdk_id),
            "bloodShieldAbsorbedBySourceSpell": dict(bs_by_source_spell),
            "boneShieldEventCount": len(bone_shield_events),
            "boneShieldStackSamples": bone_stack_samples,
        },
        "lucre": {
            "castCount": len(lucre_casts),
            "begincastCount": len(lucre_begins),
            "castRelMs": [c["timestamp"] - start for c in lucre_casts],
            "castRefs": [c["_ref"] for c in lucre_casts],
            "moltenGoldHits": [
                {
                    "relMs": h["timestamp"] - start,
                    "spec": party[h["targetID"]]["spec"],
                    "amount": h.get("amount", 0),
                    "raw": hit_raw(h),
                    "ref": h["_ref"],
                }
                for h in molten_hits
            ],
        },
        "guardian": {
            "present": bool(guardian_ids),
            "endRelMs": (guardian_end_ts - start) if guardian_end_ts else None,
            "casts": [
                {
                    "type": c["type"],
                    "abilityID": c["abilityGameID"],
                    "name": abilities.get(c["abilityGameID"], str(c["abilityGameID"])),
                    "relMs": c["timestamp"] - start,
                    "targetSpec": party[c["targetID"]]["spec"] if c.get("targetID") in party else str(c.get("targetID")),
                    "ref": c["_ref"],
                }
                for c in guardian_casts
            ],
            "heavySlamsHitCount": len(guardian_heavy_slams),
            "heavySlamsRaw": sum(hit_raw(h) for h in guardian_heavy_slams),
            "heavySlamsAmount": sum(h.get("amount", 0) for h in guardian_heavy_slams),
            "meleeHitCount": len(guardian_melee),
            "meleeRaw": sum(hit_raw(h) for h in guardian_melee),
            "holyBulwarkCastsTotal": len(hb_casts),
            "holyBulwarkCastsOnBdk": sum(1 for c in hb_casts if c.get("targetID") == bdk_id),
            "holyBulwarkBuffIntervalsBdk": len(hb_buffs_bdk),
            "holyBulwarkGuardianAbsorbCount": len(hb_abs_bdk_guardian),
            "holyBulwarkGuardianAbsorbAmount": sum(a.get("amount", 0) for a in hb_abs_bdk_guardian),
        },
        "specialChecks": {
            "defensiveStanceAbsorbCount": len(def_stance_abs),
            "defensiveStanceAbsorbTotal": sum(a.get("amount", 0) for a in def_stance_abs),
            "defensiveStanceAbsorbByExtra": dict(Counter(f"{a.get('extraAbilityGameID')}:{abilities.get(a.get('extraAbilityGameID'), a.get('extraAbilityGameID'))}" for a in def_stance_abs)),
            "defensiveStanceAbsorbSamples": [
                {"relMs": a["timestamp"] - start, "amount": a.get("amount", 0), "extra": a.get("extraAbilityGameID"), "ref": a["_ref"]}
                for a in def_stance_abs[:5]
            ],
            "defensiveStanceTotalUptimeMs": def_stance_total_ms,
            "defensiveStanceUptimePct": round(100.0 * def_stance_total_ms / duration_ms, 2),
            "defensiveStanceIntervalsCount": len(def_stance_intervals),
            "wotnAbsorbCount": len(wotn_abs),
            "wotnAbsorbTotal": sum(a.get("amount", 0) for a in wotn_abs),
            "wotnAbsorbByExtra": dict(Counter(f"{a.get('extraAbilityGameID')}:{abilities.get(a.get('extraAbilityGameID'), a.get('extraAbilityGameID'))}" for a in wotn_abs)),
            "auraMasteryBuffTargets": dict(am_buff_targets),
            "devotionAuraBuffTargets": dict(devo_buff_targets),
            "auraMasteryShamanGustRawToUnmit": am_ratios,
            "sacrificeCasts": sac_casts,
            "sacrificeBuffs": sac_buffs,
            "sacrificeTransferDmgCount": len(sac_transfer_dmg),
            "sacrificeTransferDmgTotal": sum(hit_raw(h) for h in sac_transfer_dmg),
            "sacrificeTransferSampleRefs": [h["_ref"] for h in sac_transfer_dmg[:3]],
            "bopCasts": bop_casts,
            "soulcoilCasts": soulcoil_casts,
            "soulcoilBuffsByTarget": dict(soulcoil_buffs_by_target),
            "soulcoilAbsorbsByTarget": {k: {**v, "byExtraSpell": dict(v["byExtraSpell"])} for k, v in soulcoil_abs_by_target.items()},
            "rallyingCryCasts": rc_casts,
            "rallyingCryBuffs": rc_buffs,
            "amzCasts": amz_casts,
            "amzBuffs": amz_buffs,
            "avengingWrathCasts": aw_casts,
            "avengingWrathIntervals": aw_intervals,
            "awakeningBuffEventCount": len(awakening_events),
            "rogueCloakDetail": rogue_cloak_detail,
            "rogueEvasionDetail": rogue_evasion_detail,
            "shamanNaturesGuardianHeals": ng_heals,
            "warriorSpellReflectDetails": sr_details,
            "warriorGustRatioWithSR": warr_gust_sr_ratios[:10],
            "warriorGustRatioBaseline": warr_gust_baseline_ratios[:10],
            "rogueGustRatioWithEvasionAndFeint": rogue_gust_evasion_ratios[:10],
            "rogueGustRatioFeintOnly": rogue_gust_feint_only_ratios[:10],
            "holyBulwarkCastTargets": dict(hb_cast_targets),
            "spitDoubleSplash1312104": spit_double_splash,
            "tailBloodShieldOver80ms": tail_bs_over_80ms,
            "rallyingCryMaxHpCheck": rc_max_hp_check,
            "defensiveStanceAbsorbRatios": def_stance_ratios,
            "bopHitsDuringWindow": bop_immune_hits,
        },
        "keyCastsBySpec": {sp: dict(d) for sp, d in key_casts_by_spec.items()},
    }


def main():
    samples = load_json(SAMPLES_PATH)
    teams = [analyze_team(s) for s in samples]

    # Cohort-level aggregates for 2139
    durations = [t["durationSec"] for t in teams]
    gust_team_raw = [t["gust"]["totalRawDamage"] for t in teams]
    gust_team_net = [t["gust"]["totalAmount"] for t in teams]
    spit_team_raw = [t["spit"]["totalRawDamage"] for t in teams]
    spit_team_net = [t["spit"]["totalAmount"] for t in teams]

    # Per-spec 5-fight cumulative totals for Gust, Spit, Tail
    spec_cum = defaultdict(lambda: {
        "gustRounds": 0, "gustRaw": 0, "gustNet": 0, "gustMaxRaw": 0,
        "spitRounds": 0, "spitRaw": 0, "spitNet": 0, "spitMaxRaw": 0,
    })
    for t in teams:
        for gr in t["gust"]["rounds"]:
            for sp, sd in gr["perSpec"].items():
                if sd["hitCount"] > 0:
                    spec_cum[sp]["gustRounds"] += 1
                    spec_cum[sp]["gustRaw"] += sd["rawDamage"]
                    spec_cum[sp]["gustNet"] += sd["amount"]
                    spec_cum[sp]["gustMaxRaw"] = max(spec_cum[sp]["gustMaxRaw"], sd["maxRawHit"])
        for sr in t["spit"]["rounds"]:
            for sp, sd in sr["perTarget"].items():
                spec_cum[sp]["spitRounds"] += 1
                spec_cum[sp]["spitRaw"] += sd["rawDamage"]
                spec_cum[sp]["spitNet"] += sd["amount"]
                spec_cum[sp]["spitMaxRaw"] = max(spec_cum[sp]["spitMaxRaw"], sd["maxRawTick"])

    # Duplicate players check
    player_teams = defaultdict(list)
    for t in teams:
        for p in t["party"]:
            player_teams[(p["name"], p.get("server"), p["spec"])].append(t["teamId"])
    duplicates = [
        {"name": k[0], "server": k[1], "spec": k[2], "teams": v}
        for k, v in player_teams.items() if len(v) > 1
    ]

    # BDK Tail Thrash DS aggregate across 5 teams
    ds_agg = {ph: {"count": 0, "amount": 0, "overheal": 0} for ph in ["before", "during", "after"]}
    for t in teams:
        for ph in ["before", "during", "after"]:
            for f in ["count", "amount", "overheal"]:
                ds_agg[ph][f] += t["tail"]["deathStrikeStats"][ph][f]
    for ph, d in ds_agg.items():
        tot = d["amount"] + d["overheal"]
        d["effectivePct"] = round(100.0 * d["amount"] / tot, 1) if tot else None

    # BDK Melee aggregate on 2139
    bdk_melee_agg = {
        "meleeHits": sum(t["bdkMeleeAudit"]["meleeHitCount"] for t in teams),
        "meleeRaw": sum(t["bdkMeleeAudit"]["meleeRaw"] for t in teams),
        "meleeAmount": sum(t["bdkMeleeAudit"]["meleeAmount"] for t in teams),
        "allEnemyRaw": sum(t["bdkMeleeAudit"]["allEnemyRaw"] for t in teams),
        "allEnemyAmount": sum(t["bdkMeleeAudit"]["allEnemyAmount"] for t in teams),
    }
    bdk_melee_agg["meleeShareRawPct"] = round(100.0 * bdk_melee_agg["meleeRaw"] / bdk_melee_agg["allEnemyRaw"], 2)
    bdk_melee_agg["meleeShareAmountPct"] = round(100.0 * bdk_melee_agg["meleeAmount"] / bdk_melee_agg["allEnemyAmount"], 2)

    # Observed cast intervals on 2139 specifically
    intervals_2139 = defaultdict(list)
    for t in teams:
        for sp, sp_map in t["keyCastsBySpec"].items():
            for sk, casts in sp_map.items():
                ts = sorted(c["relMs"] for c in casts)
                for a, b in zip(ts, ts[1:]):
                    intervals_2139[f"{sp}|{sk}"].append(round((b - a) / 1000.0, 2))
    intervals_2139_summary = {
        k: {"n": len(v), "minSec": min(v), "medianSec": round(median(v), 2), "maxSec": max(v), "values": v}
        for k, v in sorted(intervals_2139.items())
    }

    # Check 80ms vs 100ms pulse clustering differences across all 5 teams
    tol_diffs = []
    for t in teams:
        for gr in t["gust"]["rounds"]:
            if gr["pulses80ms"] != gr["pulses100ms"]:
                tol_diffs.append({"team": t["teamId"], "mech": "gust", "round": gr["round"], "p80": gr["pulses80ms"], "p100": gr["pulses100ms"]})
        for sr in t["spit"]["rounds"]:
            if sr["pulses80ms"] != sr["pulses100ms"]:
                tol_diffs.append({"team": t["teamId"], "mech": "spit", "round": sr["round"], "p80": sr["pulses80ms"], "p100": sr["pulses100ms"]})

    # Gust round timing summary (R1..R8)
    gust_round_times = defaultdict(list)
    for t in teams:
        for gr in t["gust"]["rounds"]:
            gust_round_times[gr["round"]].append(round(gr["firstHitRelMs"] / 1000.0, 2))

    # Spit-to-Gust gap summary
    spit_gust_gaps = [
        round(sr["gapToNextGustMs"] / 1000.0, 3)
        for t in teams for sr in t["spit"]["rounds"]
        if sr["gapToNextGustMs"] is not None
    ]

    output = {
        "encounterId": ENCOUNTER_ID,
        "sampleCount": len(teams),
        "duplicatePlayers": duplicates,
        "cohortSummary": {
            "durationsSec": durations,
            "minDurationSec": min(durations),
            "maxDurationSec": max(durations),
            "gustTeamRawRange": [min(gust_team_raw), max(gust_team_raw)],
            "gustTeamNetRange": [min(gust_team_net), max(gust_team_net)],
            "spitTeamRawRange": [min(spit_team_raw), max(spit_team_raw)],
            "spitTeamNetRange": [min(spit_team_net), max(spit_team_net)],
            "gustRoundFirstHitSec": {str(k): v for k, v in sorted(gust_round_times.items())},
            "spitToGustGapSec": {
                "n": len(spit_gust_gaps),
                "min": min(spit_gust_gaps),
                "median": round(median(spit_gust_gaps), 3),
                "max": max(spit_gust_gaps),
            },
            "specCumulative5Fights": dict(spec_cum),
            "tailTotalRaw5Fights": sum(t["tail"]["totalRawDamage"] for t in teams),
            "tailMaxHit": max(t["tail"]["maxRawHit"] for t in teams),
            "tailParriesTotal": sum(t["tail"]["parryCount"] for t in teams),
            "tailDeathStrikeAgg": ds_agg,
            "bdkMeleeAgg2139": bdk_melee_agg,
            "pulseToleranceDiffs80vs100ms": tol_diffs,
            "intervals2139": intervals_2139_summary,
        },
        "teams": teams,
    }

    out_path = OUT_DIR / "computed-stats.json"
    out_path.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {out_path} ({out_path.stat().st_size:,} bytes)")
    print("Durations:", durations)
    print("Duplicate players:", duplicates)
    print("Gust team raw (M):", [round(x / 1e6, 2) for x in gust_team_raw])
    print("Spit team raw (M):", [round(x / 1e6, 2) for x in spit_team_raw])
    print("Pulse tolerance 80 vs 100ms diffs:", tol_diffs)
    print("Tail DS agg:", ds_agg)
    print("BDK melee agg 2139:", bdk_melee_agg)


if __name__ == "__main__":
    main()
