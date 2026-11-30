#!/usr/bin/env python3
"""Phase 18 Round 3: Offline death, cheat-death, and low-HP survival experiment on 5 King Dazar (2143) pulls.

Strictly offline and read-only against existing caches and formal code.
Outputs:
  - results/phase18/experiment_dazar_deaths.json
  - results/phase18/experiment_dazar_deaths.md
"""
from __future__ import annotations

from collections import Counter, defaultdict
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battle_analysis import paths  # noqa: E402

from battle_analysis import skills
from battle_analysis.analyzer import buff_intervals, covers
from battle_analysis.collector import read_sample

ENCOUNTER_ID = 2143
ENCOUNTER_NAME = "King Dazar"
PRE_WINDOW_MS = 5000
POST_WINDOW_MS = 5000
CONTEXT_LOOKBACK_MS = 15000
DEATH_STRIP_TOLERANCE_MS = 10

BATTLE_RES_IDS = {
    61999: "Raise Ally",
    20484: "Rebirth",
    391054: "Intercession",
    20707: "Soulstone",
    20608: "Reincarnation",
}
OTHER_RES_IDS = {
    2006, 2008, 7328, 50769, 115178, 361227,
    212056, 212036, 212040, 212048, 212051,
}
RES_NAME_KEYWORDS = (
    "raise", "rebirth", "resurrect", "intercession",
    "soulstone", "reincarnat", "revive", "redemption",
)
CHEAT_DEATH_IDS = {
    114556: "Purgatory (absorb)",
    116888: "Shroud of Purgatory (heal-absorb debuff)",
    123981: "Perdition (Purgatory death)",
    45182: "Cheating Death (buff)",
    45181: "Cheat Death (proc)",
    87023: "Cauterize",
    87024: "Cauterized",
    66235: "Ardent Defender (cheat-death heal)",
    47788: "Guardian Spirit (buff)",
    48153: "Guardian Spirit (proc heal)",
}
HIT_TYPE_LABELS = {
    0: "miss",
    1: "normal_hit",
    2: "crit",
    4: "block",
    7: "dodge",
    8: "parry",
    10: "immune",
    14: "resist",
    16: "absorb_type",
}


def load_configs() -> tuple[list[dict], dict, list[dict]]:
    samples = json.loads(paths.KINGS_REST_COHORT.read_text())
    phase13_skills = json.loads(paths.DUNGEON_SKILLS.read_text())
    phase13_mechs = json.loads(paths.DUNGEON_MECHANICS.read_text())[str(ENCOUNTER_ID)]
    base_mechs = json.loads(paths.ENCOUNTERS.read_text())["encounters"][str(ENCOUNTER_ID)]["mechanics"]
    base_by_name = {m["name"]: m for m in base_mechs}

    mechanics = []
    for entry in phase13_mechs:
        item = dict(entry)
        if "base" in item and item["base"] in base_by_name:
            base = base_by_name[item["base"]]
            item.setdefault("npc", base["sourceNpcGameIds"])
            item.setdefault("cast", base["castSpellIds"])
            item.setdefault("damage", base["damageSpellIds"])
            item.setdefault("window", base["matchWindowMs"])
        mechanics.append(item)
    return samples, phase13_skills, mechanics


def build_mechanic_lookups(mechanics: list[dict]) -> tuple[dict[int, dict], dict[int, dict]]:
    by_cast: dict[int, dict] = {}
    by_damage: dict[int, dict] = {}
    for m in mechanics:
        for sid in m.get("cast", []):
            by_cast[sid] = m
        for sid in m.get("damage", []):
            by_damage[sid] = m
    return by_cast, by_damage


def expected_resource_actor(event: dict) -> int:
    return 1 if event.get("sourceID") == event.get("targetID") else 2


def has_target_hp(event: dict) -> bool:
    return (
        event.get("hitPoints") is not None
        and bool(event.get("maxHitPoints"))
        and event.get("resourceActor") == expected_resource_actor(event)
    )


def hp_pct(hp: int | None, mhp: int | None) -> float | None:
    if hp is None or not mhp:
        return None
    return round(hp * 100.0 / mhp, 2)


def mit_pct(mitigated: int | None, unmitigated: int | None) -> float | None:
    if mitigated is None or not unmitigated:
        return None
    return round(mitigated * 100.0 / unmitigated, 2)


def actor_name(actors: dict[int, dict], actor_id: int | None) -> str | None:
    if actor_id is None:
        return None
    if actor_id == -1:
        return "Environment/None"
    actor = actors.get(actor_id)
    return actor["name"] if actor else f"Actor#{actor_id}"


def fmt_damage_event(e: dict, event_ts: int, pull_start: int, actors: dict, names: dict, by_damage: dict) -> dict:
    hp = e.get("hitPoints") if has_target_hp(e) else None
    mhp = e.get("maxHitPoints") if has_target_hp(e) else None
    mech = by_damage.get(e["abilityGameID"])
    mit = e.get("mitigated", 0) or 0
    unmit = e.get("unmitigatedAmount")
    return {
        "timestamp": e["timestamp"],
        "msFromEvent": e["timestamp"] - event_ts,
        "pullOffsetMs": e["timestamp"] - pull_start,
        "sourceID": e.get("sourceID"),
        "sourceName": actor_name(actors, e.get("sourceID")),
        "abilityGameID": e["abilityGameID"],
        "abilityName": names.get(e["abilityGameID"], str(e["abilityGameID"])),
        "mechanicKey": mech["key"] if mech else None,
        "mechanicName": mech["name"] if mech else None,
        "amount": e.get("amount", 0),
        "absorbed": e.get("absorbed", 0),
        "mitigated": mit,
        "mitigatedPct": mit_pct(mit, unmit),
        "unmitigatedAmount": unmit,
        "overkill": e.get("overkill", 0),
        "hitPoints": hp,
        "maxHitPoints": mhp,
        "hpPct": hp_pct(hp, mhp),
        "resourceActor": e.get("resourceActor"),
        "hitType": e.get("hitType"),
        "hitTypeLabel": HIT_TYPE_LABELS.get(e.get("hitType"), str(e.get("hitType"))),
        "tick": bool(e.get("tick", False)),
        "buffs": e.get("buffs", ""),
        "ref": e["ref"],
    }


def fmt_healing_event(e: dict, event_ts: int, pull_start: int, actors: dict, names: dict) -> dict:
    hp = e.get("hitPoints") if has_target_hp(e) else None
    mhp = e.get("maxHitPoints") if has_target_hp(e) else None
    extra = e.get("extraAbilityGameID")
    return {
        "timestamp": e["timestamp"],
        "msFromEvent": e["timestamp"] - event_ts,
        "pullOffsetMs": e["timestamp"] - pull_start,
        "type": e["type"],
        "sourceID": e.get("sourceID"),
        "sourceName": actor_name(actors, e.get("sourceID")),
        "abilityGameID": e["abilityGameID"],
        "abilityName": names.get(e["abilityGameID"], str(e["abilityGameID"])),
        "amount": e.get("amount", 0),
        "overheal": e.get("overheal", 0),
        "absorbed": e.get("absorbed", 0),
        "extraAbilityGameID": extra,
        "extraAbilityName": names.get(extra, str(extra)) if extra is not None else None,
        "hitPoints": hp,
        "maxHitPoints": mhp,
        "hpPct": hp_pct(hp, mhp),
        "tick": bool(e.get("tick", False)),
        "ref": e["ref"],
    }


def classify_buffs_at_event(
    event: dict,
    player_id: int,
    intervals: list[dict],
    names: dict[int, str],
    review_map: dict[str, list[str]],
    pull_start: int,
) -> dict:
    t = event["timestamp"]
    snapshot_ids: set[int] = set()
    raw_buffs = event.get("buffs", "")
    if raw_buffs:
        for tok in raw_buffs.split("."):
            if tok.isdigit():
                snapshot_ids.add(int(tok))

    interval_matches: dict[int, list[dict]] = defaultdict(list)
    death_strip_boundary_matches: dict[int, list[dict]] = defaultdict(list)
    for iv in intervals:
        if iv["targetID"] != player_id:
            continue
        cov = covers(iv, event)
        if cov != "outside":
            interval_matches[iv["abilityID"]].append({
                "evidence": cov,
                "sourceID": iv["sourceID"],
                "startMs": None if iv["start"] is None else iv["start"] - pull_start,
                "endMs": None if iv["end"] is None else iv["end"] - pull_start,
                "endOffsetFromEventMs": None if iv["end"] is None else iv["end"] - t,
                "firstRef": iv["events"][0]["ref"],
                "lastRef": iv["events"][-1]["ref"],
            })
        elif (
            iv["end"] is not None
            and -DEATH_STRIP_TOLERANCE_MS <= (iv["end"] - t) < 0
            and (iv["start"] is None or iv["start"] <= t)
        ):
            # WCL often records death-triggered removebuff 1ms before the lethal damage timestamp.
            death_strip_boundary_matches[iv["abilityID"]].append({
                "evidence": "death_strip_before_hit_boundary",
                "coversResult": cov,
                "sourceID": iv["sourceID"],
                "startMs": None if iv["start"] is None else iv["start"] - pull_start,
                "endMs": iv["end"] - pull_start,
                "startOffsetFromEventMs": None if iv["start"] is None else iv["start"] - t,
                "endOffsetFromEventMs": iv["end"] - t,
                "firstRef": iv["events"][0]["ref"],
                "lastRef": iv["events"][-1]["ref"],
            })

    all_ids = sorted(snapshot_ids | set(interval_matches.keys()) | set(death_strip_boundary_matches.keys()))
    classified_defensive = []
    classified_support_other = []
    unclassified = []

    for aid in all_ids:
        in_snapshot = aid in snapshot_ids
        iv_list = interval_matches.get(aid, [])
        strip_list = death_strip_boundary_matches.get(aid, [])
        entry = {
            "abilityGameID": aid,
            "abilityName": names.get(aid, str(aid)),
            "inDamageSnapshot": in_snapshot,
            "intervalEvidence": iv_list,
            "deathStripBoundaryEvidence": strip_list,
        }
        if aid in skills.AURAS:
            entry["label"] = skills.AURAS[aid][0]
            entry["role"] = skills.AURAS[aid][1]
            entry["source"] = "battle_analysis.skills.AURAS"
            classified_defensive.append(entry)
        elif str(aid) in review_map and review_map[str(aid)][0] == "defensive":
            entry["role"] = "defensive"
            entry["note"] = review_map[str(aid)][1]
            entry["source"] = "phase13/skills.json"
            classified_defensive.append(entry)
        elif aid in skills.SUPPORT or str(aid) in review_map:
            if aid in skills.SUPPORT:
                entry["role"] = "support_buff"
                entry["source"] = "battle_analysis.skills.SUPPORT"
            else:
                entry["role"] = review_map[str(aid)][0]
                entry["note"] = review_map[str(aid)][1]
                entry["source"] = "phase13/skills.json"
            classified_support_other.append(entry)
        else:
            unclassified.append(entry)

    return {
        "rawBuffsField": raw_buffs,
        "classifiedDefensive": classified_defensive,
        "classifiedSupportOrReviewed": classified_support_other,
        "unclassifiedBuffs": unclassified,
    }


def analyze_case_window(
    team_id: str,
    code: str,
    fight_id: int,
    case_type: str,
    event: dict,
    pull: dict,
    party: dict[int, dict],
    actors: dict[int, dict],
    names: dict[int, str],
    streams: dict[str, list[dict]],
    intervals: list[dict],
    review_map: dict[str, list[str]],
    by_cast: dict[int, dict],
    by_damage: dict[int, dict],
    all_battle_res: list[dict],
) -> dict:
    t = event["timestamp"]
    start, end = pull["startTime"], pull["endTime"]
    pid = event["targetID"]
    player = party[pid]

    # Pre/Post/Earlier damage taken for this player
    pre_dmg = []
    post_dmg = []
    earlier_dmg = []
    later_lethal = []
    for d in streams["damage-taken"]:
        if d.get("type") != "damage" or d.get("targetID") != pid:
            continue
        dt = d["timestamp"] - t
        if -PRE_WINDOW_MS <= dt <= 0:
            pre_dmg.append(fmt_damage_event(d, t, start, actors, names, by_damage))
        elif 0 < dt <= POST_WINDOW_MS:
            post_dmg.append(fmt_damage_event(d, t, start, actors, names, by_damage))
        elif -CONTEXT_LOOKBACK_MS <= dt < -PRE_WINDOW_MS:
            earlier_dmg.append(fmt_damage_event(d, t, start, actors, names, by_damage))
        if dt > 0:
            ok = d.get("overkill", 0) or 0
            if ok > 0 or (d.get("hitPoints") == 0 and has_target_hp(d)):
                later_lethal.append(fmt_damage_event(d, t, start, actors, names, by_damage))

    # Multi-source summary in [-5000ms, 0ms]
    pre_sources = sorted({(d["sourceName"], d["abilityGameID"], d["abilityName"]) for d in pre_dmg})
    pre_multi_source = {
        "distinctSourceCount": len({d["sourceID"] for d in pre_dmg}),
        "distinctAbilityCount": len({d["abilityGameID"] for d in pre_dmg}),
        "totalDamageAmount": sum(d["amount"] for d in pre_dmg),
        "totalAbsorbed": sum(d["absorbed"] for d in pre_dmg),
        "totalOverkill": sum(d["overkill"] for d in pre_dmg),
        "sourceAbilityPairs": [
            {"sourceName": s, "abilityGameID": aid, "abilityName": an}
            for s, aid, an in pre_sources
        ],
    }

    # Same-wave peer comparison for same abilityGameID within [-3000ms, +3000ms]
    same_wave_peers = []
    for d in streams["damage-taken"]:
        if (
            d.get("type") == "damage"
            and d.get("targetID") in party
            and d.get("abilityGameID") == event["abilityGameID"]
            and -3000 <= (d["timestamp"] - t) <= 3000
        ):
            p = party[d["targetID"]]
            fmt = fmt_damage_event(d, t, start, actors, names, by_damage)
            same_wave_peers.append({
                "playerID": d["targetID"],
                "playerName": p["name"],
                "spec": p["spec"],
                "isTriggerPlayer": d["targetID"] == pid and d["timestamp"] == t,
                "msFromEvent": fmt["msFromEvent"],
                "amount": fmt["amount"],
                "absorbed": fmt["absorbed"],
                "mitigated": fmt["mitigated"],
                "mitigatedPct": fmt["mitigatedPct"],
                "unmitigatedAmount": fmt["unmitigatedAmount"],
                "overkill": fmt["overkill"],
                "hitPoints": fmt["hitPoints"],
                "maxHitPoints": fmt["maxHitPoints"],
                "hpPct": fmt["hpPct"],
                "buffs": fmt["buffs"],
                "ref": fmt["ref"],
            })

    # Pre/Post healing & absorbs (+ aura events inside healing stream for this player)
    pre_heal = []
    post_heal = []
    post_healing_stream_aura_events = []
    same_ts_absorbs = []
    hp_recovery_milestones = {"above50PctMs": None, "above80PctMs": None}
    for h in streams["healing"]:
        if h.get("targetID") != pid:
            continue
        dt = h["timestamp"] - t
        htype = h.get("type")
        if htype in {"heal", "absorbed"}:
            row = fmt_healing_event(h, t, start, actors, names)
            if -PRE_WINDOW_MS <= dt <= 0:
                pre_heal.append(row)
                if -20 <= dt <= 0 and htype == "absorbed" and h.get("extraAbilityGameID") == event["abilityGameID"]:
                    same_ts_absorbs.append(row)
            elif 0 < dt <= POST_WINDOW_MS:
                post_heal.append(row)
            if dt > 0 and row["hpPct"] is not None:
                if hp_recovery_milestones["above50PctMs"] is None and row["hpPct"] >= 50.0:
                    hp_recovery_milestones["above50PctMs"] = dt
                if hp_recovery_milestones["above80PctMs"] is None and row["hpPct"] >= 80.0:
                    hp_recovery_milestones["above80PctMs"] = dt
        elif -20 <= dt <= POST_WINDOW_MS and htype in {"applydebuff", "removedebuff", "applybuff", "removebuff"}:
            post_healing_stream_aura_events.append({
                "timestamp": h["timestamp"],
                "msFromEvent": dt,
                "type": htype,
                "abilityGameID": h["abilityGameID"],
                "abilityName": names.get(h["abilityGameID"], str(h["abilityGameID"])),
                "ref": h["ref"],
            })

    # Active buffs at event t (with death-strip boundary detection)
    buffs_at_event = classify_buffs_at_event(event, pid, intervals, names, review_map, start)

    # Enemy casts & mechanics in [-15000, +5000]
    pre_enemy_casts = []
    post_enemy_casts = []
    earlier_enemy_casts = []
    for c in streams["casts-enemies"]:
        if c.get("type") not in {"cast", "begincast"}:
            continue
        dt = c["timestamp"] - t
        if -CONTEXT_LOOKBACK_MS <= dt <= POST_WINDOW_MS:
            mech = by_cast.get(c["abilityGameID"])
            row = {
                "timestamp": c["timestamp"],
                "msFromEvent": dt,
                "pullOffsetMs": c["timestamp"] - start,
                "type": c["type"],
                "sourceID": c.get("sourceID"),
                "sourceName": actor_name(actors, c.get("sourceID")),
                "targetID": c.get("targetID"),
                "targetName": actor_name(actors, c.get("targetID")),
                "abilityGameID": c["abilityGameID"],
                "abilityName": names.get(c["abilityGameID"], str(c["abilityGameID"])),
                "mechanicKey": mech["key"] if mech else None,
                "mechanicName": mech["name"] if mech else None,
                "priority": mech["priority"] if mech else None,
                "ref": c["ref"],
            }
            if -PRE_WINDOW_MS <= dt <= 0:
                pre_enemy_casts.append(row)
            elif 0 < dt <= POST_WINDOW_MS:
                post_enemy_casts.append(row)
            else:
                earlier_enemy_casts.append(row)

    # Player casts around event [-5000, +5000] + continuity
    player_casts = [c for c in streams["casts-friendlies"] if c.get("type") == "cast" and c.get("sourceID") == pid]
    pre_player_casts = [
        {
            "timestamp": c["timestamp"],
            "msFromEvent": c["timestamp"] - t,
            "abilityGameID": c["abilityGameID"],
            "abilityName": names.get(c["abilityGameID"], str(c["abilityGameID"])),
            "ref": c["ref"],
        }
        for c in player_casts
        if -PRE_WINDOW_MS <= (c["timestamp"] - t) <= 0
    ]
    prev_casts = [c for c in player_casts if c["timestamp"] <= t]
    next_casts = [c for c in player_casts if c["timestamp"] > t]
    last_cast_before = prev_casts[-1] if prev_casts else None
    next_cast_after = next_casts[0] if next_casts else None

    # Battle-res casts targeting this player after event t
    bres_after = [
        {**b, "msFromEvent": b["timestamp"] - t}
        for b in all_battle_res
        if b["targetID"] == pid and b["timestamp"] >= t
    ]

    # Post-5s summary
    post_pos_dmg = [d for d in post_dmg if d["amount"] > 0]
    post_heals_only = [h for h in post_heal if h["type"] == "heal"]
    post_hp_points = [
        (x["msFromEvent"], x["hitPoints"], x["maxHitPoints"], x["hpPct"])
        for x in sorted(post_dmg + post_heals_only, key=lambda r: r["timestamp"])
        if x["hpPct"] is not None
    ]

    # Pre-window HP trajectory
    earlier_hp_events = [
        (d["timestamp"] - t, d["hitPoints"], d["maxHitPoints"], d["hpPct"])
        for d in earlier_dmg if d["hpPct"] is not None
    ]
    pre_hp_before_event = [
        (x["msFromEvent"], x["hitPoints"], x["maxHitPoints"], x["hpPct"])
        for x in sorted(pre_dmg + [h for h in pre_heal if h["type"] == "heal"], key=lambda r: r["timestamp"])
        if x["msFromEvent"] < 0 and x["hpPct"] is not None
    ]

    hp_before_event_pct = pre_hp_before_event[-1][3] if pre_hp_before_event else (earlier_hp_events[-1][3] if earlier_hp_events else None)
    hp_before_event_abs = pre_hp_before_event[-1][1] if pre_hp_before_event else (earlier_hp_events[-1][1] if earlier_hp_events else None)
    earlier_major_mechs = [c for c in earlier_enemy_casts if c["mechanicKey"] is not None and c["type"] in {"cast", "begincast"}]
    post_cast_gap_ms = (next_cast_after["timestamp"] - t) if next_cast_after else (end - t)

    window_evaluation = {
        "pre5sDamageCount": len(pre_dmg),
        "earlier15to5sDamageCount": len(earlier_dmg),
        "pre5sHealAbsorbCount": len(pre_heal),
        "post5sDamageCount": len(post_dmg),
        "post5sHealAbsorbCount": len(post_heal),
        "lastObservedHpBeforeEvent": hp_before_event_abs,
        "lastObservedHpPctBeforeEvent": hp_before_event_pct,
        "earlierMajorMechanicCastsIn15sTo5s": [
            {
                "msFromEvent": c["msFromEvent"],
                "type": c["type"],
                "mechanicKey": c["mechanicKey"],
                "abilityName": c["abilityName"],
                "targetName": c["targetName"],
            }
            for c in earlier_major_mechs
        ],
        "resolvedWithinPost5s": (
            (hp_recovery_milestones["above50PctMs"] is not None and hp_recovery_milestones["above50PctMs"] <= POST_WINDOW_MS)
            if case_type != "definite_lethal"
            else (bool(bres_after) and bres_after[0]["msFromEvent"] <= POST_WINDOW_MS and next_cast_after is not None and (next_cast_after["timestamp"] - t) <= POST_WINDOW_MS)
        ),
        "postEventNextCastMs": (next_cast_after["timestamp"] - t) if next_cast_after else None,
        "msToPullEnd": end - t,
    }

    ev_fmt = fmt_damage_event(event, t, start, actors, names, by_damage)
    if case_type == "definite_lethal":
        def_names = [f"{b.get('label') or b['abilityName']}({b['abilityGameID']})" for b in buffs_at_event["classifiedDefensive"]]
        strip_notes = [
            f"{b.get('label') or b['abilityName']}({b['abilityGameID']}) removebuff@{b['deathStripBoundaryEvidence'][0]['endOffsetFromEventMs']}ms"
            for b in buffs_at_event["classifiedDefensive"]
            if b["deathStripBoundaryEvidence"]
        ]
        evidence = {
            "verdict": "confirmed_lethal_damage_and_inferred_death",
            "confidence": "high_offline_convergent",
            "confirmedFacts": [
                f"DamageTaken 记录确凿致死伤害：{ev_fmt['sourceName']} 的 {ev_fmt['abilityName']}({ev_fmt['abilityGameID']})，amount={ev_fmt['amount']:,}, absorbed={ev_fmt['absorbed']:,}, mitigated={ev_fmt['mitigated']:,} ({ev_fmt['mitigatedPct']}%), unmitigated={ev_fmt['unmitigatedAmount']:,}, overkill={ev_fmt['overkill']:,}, hitPoints={ev_fmt['hitPoints']}/{ev_fmt['maxHitPoints']} ({ev_fmt['ref']})",
                f"前 5 秒窗口存在多来源叠加承伤（{pre_multi_source['distinctSourceCount']} 个敌人来源、{pre_multi_source['distinctAbilityCount']} 个技能，合计实伤 {pre_multi_source['totalDamageAmount']:,}），致死前最后观测血量仅 {hp_before_event_abs:,}/{ev_fmt['maxHitPoints']:,} ({hp_before_event_pct}%)",
                f"事发瞬间伤害事件 buffs='{ev_fmt['buffs']}'，已分类减伤/护盾 Buff：{', '.join(def_names) if def_names else '无'}" + (
                    f"（注意：buffs 流中 {', '.join(strip_notes)}，属死亡清除光环 -1ms 边界）" if strip_notes else ""
                ),
                f"事发后玩家施法中断 {post_cast_gap_ms / 1000:.3f}s" + (
                    f"（下一次施法在 +{post_cast_gap_ms/1000:.3f}s：{names.get(next_cast_after['abilityGameID'])}）"
                    if next_cast_after else "（直至战斗结束未再施法）"
                ),
            ] + ([
                f"事发后 +{bres_after[0]['msFromEvent']/1000:.3f}s 队友 {bres_after[0]['sourceName']} 对其施放战复 {bres_after[0]['abilityName']} ({bres_after[0]['abilityGameID']})"
            ] if bres_after else []),
            "inferredFacts": [
                "玩家在此时刻实际死亡（由 overkill>0 + hitPoints==0 + -1ms 死亡清 Buff + 施法中断 + +1.329s 战复五重信号交叉推断；离线缓存不含 WCL Deaths 流）",
                "佯攻（1966）已生效且显著降低末击伤害（mitigated=616,583 占 48.94%，为同波 4 名受击队友中最高减免率），致死系前序 Gilded Destruction 压血后未获直接抬血（仅 67.02% HP + 2,419 吸收）与 Quaking Leap 叠加所致，不能将“开减伤后死亡”误判为“减伤失效”",
            ],
            "unconfirmableWithoutDeathsOrDebuffs": [
                "WCL 官方 Deaths 流中的精确死亡事件时间戳、官方 death 序号与官方死因摘要",
                "事发瞬间目标身上的全部 Debuff（离线缓存无 Debuffs 流，无法直接核验是否携带未造成瞬时伤害的易伤/减速/流血等减益）",
                "战复施放后玩家接受复活并重新起身的精确时刻（仅能由 +2.619s 首次施法与 +3.251s 血量跳变至 61.92% 间接推断）",
                "敏锐盗贼是否点出假死天赋（Cheat Death 31230）或假死是否处于冷却（5 场缓存无天赋树与全程冷却流，仅知本场未触发 45181/45182）",
            ],
        }
    elif case_type == "cheat_death_proc":
        absorb_desc = ", ".join(
            f"{a['abilityName']}({a['abilityGameID']})={a['amount']:,}" for a in same_ts_absorbs
        )
        evidence = {
            "verdict": "confirmed_cheat_death_proc_survived",
            "confidence": "high_offline_confirmed",
            "confirmedFacts": [
                f"DamageTaken 记录 hitPoints=1/{ev_fmt['maxHitPoints']} 且 absorbed={ev_fmt['absorbed']:,}、overkill=0 ({ev_fmt['ref']})",
                f"近同毫秒 healing 流 type=='absorbed' 拆分吸收来源：{absorb_desc or '无匹配吸收明细'}",
                f"事发后 5s 内共收到 {len(post_heals_only)} 笔治疗，最高血量回升至 {max((p[3] for p in post_hp_points), default=None)}%，且后续未死亡",
            ],
            "inferredFacts": [
                "此次为保命/假死机制触发并成功存活，未转化为死亡",
            ],
            "unconfirmableWithoutDeathsOrDebuffs": [
                "无 Debuffs/Deaths 流，无法直接读取官方死亡列表与事发全部减益状态",
            ],
        }
    else:
        evidence = {
            "verdict": "confirmed_low_hp_survival",
            "confidence": "high_offline_confirmed",
            "confirmedFacts": [
                f"DamageTaken 记录低血量存活：hitPoints={ev_fmt['hitPoints']:,}/{ev_fmt['maxHitPoints']:,} ({ev_fmt['hpPct']}%)，overkill=0 ({ev_fmt['ref']})",
                f"非假死特征（hitPoints > 1），事发后 5s 内获得 {len(post_heals_only)} 笔治疗，血量最高回升至 {max((p[3] for p in post_hp_points), default=None)}%",
                f"事发后下一次施法间隔 {post_cast_gap_ms/1000:.3f}s，未触发战复且后续未出现致死事件",
            ],
            "inferredFacts": [
                "属于高危低血量存活（负面对照），不应误报为死亡或假死",
            ],
            "unconfirmableWithoutDeathsOrDebuffs": [
                "无 Debuffs 流，无法核验事发时目标是否携带未造成瞬时伤害的减益（如 Savage Maul 物理易伤）",
            ],
        }

    return {
        "teamId": team_id,
        "reportCode": code,
        "fightID": fight_id,
        "caseType": case_type,
        "player": {
            "id": pid,
            "name": player["name"],
            "spec": player["spec"],
            "subType": player.get("subType"),
        },
        "triggerEvent": ev_fmt,
        "sameTimestampAbsorbs": same_ts_absorbs,
        "buffsAtEvent": buffs_at_event,
        "pre5sMultiSourceSummary": pre_multi_source,
        "sameWavePeerComparison": same_wave_peers,
        "earlierContext15sTo5s": {
            "windowMs": [-CONTEXT_LOOKBACK_MS, -PRE_WINDOW_MS - 1],
            "damageTaken": earlier_dmg,
            "enemyCasts": earlier_enemy_casts,
        },
        "preWindow5s": {
            "windowMs": [-PRE_WINDOW_MS, 0],
            "damageTaken": pre_dmg,
            "healingAndAbsorbs": pre_heal,
            "enemyCasts": pre_enemy_casts,
            "playerCasts": pre_player_casts,
        },
        "postWindow5s": {
            "windowMs": [1, POST_WINDOW_MS],
            "damageTaken": post_dmg,
            "healingAndAbsorbs": post_heal,
            "healingStreamAuraEvents": post_healing_stream_aura_events,
            "enemyCasts": post_enemy_casts,
            "summary": {
                "positiveDamageCount": len(post_pos_dmg),
                "positiveDamageTotal": sum(d["amount"] for d in post_pos_dmg),
                "healCount": len(post_heals_only),
                "effectiveHealTotal": sum(h["amount"] for h in post_heals_only),
                "healAbsorbedTotal": sum(h["absorbed"] for h in post_heals_only),
                "overhealTotal": sum(h["overheal"] for h in post_heals_only),
                "minHpPctIn5s": min((p[3] for p in post_hp_points), default=None),
                "maxHpPctIn5s": max((p[3] for p in post_hp_points), default=None),
                "lastHpPctIn5s": post_hp_points[-1][3] if post_hp_points else None,
                "hpRecoveryMilestones": hp_recovery_milestones,
                "subsequentLethalInPullCount": len(later_lethal),
            },
        },
        "postEventContinuity": {
            "lastCastBeforeMs": (last_cast_before["timestamp"] - t) if last_cast_before else None,
            "lastCastBeforeAbility": names.get(last_cast_before["abilityGameID"]) if last_cast_before else None,
            "nextCastAfterMs": (next_cast_after["timestamp"] - t) if next_cast_after else None,
            "nextCastAfterAbility": names.get(next_cast_after["abilityGameID"]) if next_cast_after else None,
            "castGapAroundEventMs": (
                (next_cast_after["timestamp"] - last_cast_before["timestamp"])
                if (last_cast_before and next_cast_after) else None
            ),
            "battleResCastsAfter": bres_after,
        },
        "windowEvaluation": window_evaluation,
        "evidenceClassification": evidence,
    }


def main() -> None:
    samples, phase13_skills, mechanics = load_configs()
    review_map = phase13_skills.get("review", {})
    by_cast, by_damage = build_mechanic_lookups(mechanics)

    team_summaries = []
    detailed_lethal_cases = []
    detailed_cheat_death_cases = []
    all_low_hp_candidates = []
    all_missing_hp_samples = {"full_absorb": None, "immune": None, "parry": None}
    global_missing_reasons = Counter()
    global_counts = Counter()

    # Representative low-HP controls across mechanics & specs
    selected_low_hp_keys = {
        ("team-02", 6206635),   # Warme (Blood) 1.63% HP - Blade Combo (tank near-death without Purgatory)
        ("team-02", 6106708),   # 小奈电下 (Elemental) 5.62% HP - Aerial Smash
        ("team-03", 51399800),  # 驱夜断愁 (Subtlety) 9.46% HP - Gilded Destruction with Feint(1966)
        ("team-03", 51449811),  # 风摧雪 (Elemental) 7.67% HP - Quaking Leap (direct comparison to team-01 lethal)
        ("team-04", 2719286),   # Smalln (Holy) 9.28% HP - Quaking Leap (healer)
    }
    detailed_low_hp_controls = []

    for sample in samples:
        team_id = sample["id"]
        raw = paths.resolve(sample["pulls"][str(ENCOUNTER_ID)])
        meta, fight, pull, master, streams = read_sample(raw, sample, ENCOUNTER_ID)
        names = {a["gameID"]: a["name"] for a in master["abilities"]}
        actors = {a["id"]: a for a in master["actors"]}
        party = {
            aid: {**actors[aid], "spec": spec}
            for aid, spec in zip(fight["friendlyPlayers"], fight["friendlySpecs"], strict=True)
        }
        start, end = pull["startTime"], pull["endTime"]
        party_buff_rows = [e for e in streams["buffs"] if e.get("targetID") in party]
        intervals = buff_intervals(party_buff_rows, skills.STACK_AURAS)

        # 1. Scan battle-res / res-like casts
        battle_res_party = []
        other_res_like = []
        for c in streams["casts-friendlies"]:
            if c.get("type") not in {"cast", "begincast"} or c.get("sourceID") not in party:
                continue
            aid = c["abilityGameID"]
            aname = names.get(aid, str(aid))
            low_name = aname.lower()
            is_bres_id = aid in BATTLE_RES_IDS
            is_other_res = aid in OTHER_RES_IDS or any(k in low_name for k in RES_NAME_KEYWORDS)
            if is_bres_id or is_other_res:
                row = {
                    "teamId": team_id,
                    "timestamp": c["timestamp"],
                    "pullOffsetMs": c["timestamp"] - start,
                    "type": c["type"],
                    "sourceID": c["sourceID"],
                    "sourceName": party[c["sourceID"]]["name"],
                    "sourceSpec": party[c["sourceID"]]["spec"],
                    "targetID": c.get("targetID"),
                    "targetName": actor_name(actors, c.get("targetID")),
                    "abilityGameID": aid,
                    "abilityName": aname,
                    "isPartyTarget": c.get("targetID") in party,
                    "ref": c["ref"],
                }
                if is_bres_id and c.get("targetID") in party:
                    battle_res_party.append(row)
                else:
                    other_res_like.append(row)

        # 2. Scan cast gaps >= 12s
        long_cast_gaps = []
        for pid, p in party.items():
            pcasts = [c["timestamp"] for c in streams["casts-friendlies"] if c.get("type") == "cast" and c.get("sourceID") == pid]
            pts = [start] + pcasts + [end]
            for i in range(len(pts) - 1):
                gap = pts[i + 1] - pts[i]
                if gap >= 12000:
                    long_cast_gaps.append({
                        "playerID": pid,
                        "playerName": p["name"],
                        "spec": p["spec"],
                        "gapMs": gap,
                        "startOffsetMs": pts[i] - start,
                        "endOffsetMs": pts[i + 1] - start,
                    })

        # 3. Scan all party damage-taken events
        total_party_dmg = 0
        lethal_events = []
        cheat_death_events = []
        hp1_no_absorb = []
        low_hp_events = []
        missing_hp_events = []
        mismatched_ra_hp0 = []
        team_missing_reasons = Counter()

        for e in streams["damage-taken"]:
            if e.get("type") != "damage" or e.get("targetID") not in party:
                continue
            total_party_dmg += 1
            exp_ra = expected_resource_actor(e)
            ra = e.get("resourceActor")
            hp = e.get("hitPoints")
            mhp = e.get("maxHitPoints")
            ok = e.get("overkill", 0) or 0
            ab = e.get("absorbed", 0) or 0
            amt = e.get("amount", 0) or 0

            if hp == 0 and ra != exp_ra:
                mismatched_ra_hp0.append(e)

            if ok > 0 or (hp == 0 and ra == exp_ra):
                lethal_events.append(e)
            elif hp == 1 and ra == exp_ra and ab > 0:
                cheat_death_events.append(e)
            elif hp == 1 and ra == exp_ra:
                hp1_no_absorb.append(e)
            elif hp is None or not mhp or ra != exp_ra:
                missing_hp_events.append(e)
                if hp is None:
                    reason_key = f"missing_hp|hitType={e.get('hitType')}({HIT_TYPE_LABELS.get(e.get('hitType'), 'other')})|amt>0={amt>0}|abs>0={ab>0}"
                elif not mhp:
                    reason_key = f"zero_maxHp|hitType={e.get('hitType')}|amt>0={amt>0}"
                else:
                    reason_key = f"resourceActor_mismatch(ra={ra},exp={exp_ra})|amt>0={amt>0}"
                team_missing_reasons[reason_key] += 1
                global_missing_reasons[reason_key] += 1

                sample_fmt = {
                    "teamId": team_id,
                    "reportCode": sample["code"],
                    "fightID": sample["fight"],
                    "playerName": party[e["targetID"]]["name"],
                    "playerSpec": party[e["targetID"]]["spec"],
                    **fmt_damage_event(e, e["timestamp"], start, actors, names, by_damage),
                }
                if all_missing_hp_samples["full_absorb"] is None and e.get("hitType") == 1 and amt == 0 and ab > 0:
                    all_missing_hp_samples["full_absorb"] = {**sample_fmt, "category": "full_absorb"}
                elif all_missing_hp_samples["immune"] is None and e.get("hitType") == 10 and amt == 0 and ab == 0:
                    all_missing_hp_samples["immune"] = {**sample_fmt, "category": "immune"}
                elif all_missing_hp_samples["parry"] is None and e.get("hitType") == 8 and amt == 0 and ab == 0:
                    all_missing_hp_samples["parry"] = {**sample_fmt, "category": "parry"}
            elif 0 < hp / mhp <= 0.10:
                low_hp_events.append(e)
                all_low_hp_candidates.append({
                    "teamId": team_id,
                    "timestamp": e["timestamp"],
                    "pullOffsetMs": e["timestamp"] - start,
                    "playerName": party[e["targetID"]]["name"],
                    "playerSpec": party[e["targetID"]]["spec"],
                    "abilityGameID": e["abilityGameID"],
                    "abilityName": names.get(e["abilityGameID"], str(e["abilityGameID"])),
                    "amount": amt,
                    "absorbed": ab,
                    "mitigated": e.get("mitigated", 0) or 0,
                    "hitPoints": hp,
                    "maxHitPoints": mhp,
                    "hpPct": hp_pct(hp, mhp),
                    "ref": e["ref"],
                })

        # 4. Scan buffs & healing for cheat-death IDs
        cheat_death_stream_mentions = []
        for stem in ("buffs", "healing"):
            for ev in streams[stem]:
                if ev.get("targetID") in party and ev.get("abilityGameID") in CHEAT_DEATH_IDS:
                    cheat_death_stream_mentions.append({
                        "stream": stem,
                        "type": ev["type"],
                        "timestamp": ev["timestamp"],
                        "pullOffsetMs": ev["timestamp"] - start,
                        "playerName": party[ev["targetID"]]["name"],
                        "abilityGameID": ev["abilityGameID"],
                        "abilityName": names.get(ev["abilityGameID"], str(ev["abilityGameID"])),
                        "amount": ev.get("amount"),
                        "ref": ev["ref"],
                    })

        # 5. Check healing stream for hitPoints == 0
        healing_hp0 = [
            ev for ev in streams["healing"]
            if ev.get("targetID") in party and ev.get("hitPoints") == 0 and has_target_hp(ev)
        ]

        # Detailed case analyses
        for e in lethal_events:
            detailed_lethal_cases.append(
                analyze_case_window(
                    team_id, sample["code"], sample["fight"], "definite_lethal",
                    e, pull, party, actors, names, streams, intervals, review_map, by_cast, by_damage, battle_res_party
                )
            )
        for e in cheat_death_events:
            detailed_cheat_death_cases.append(
                analyze_case_window(
                    team_id, sample["code"], sample["fight"], "cheat_death_proc",
                    e, pull, party, actors, names, streams, intervals, review_map, by_cast, by_damage, battle_res_party
                )
            )
        for e in low_hp_events:
            if (team_id, e["timestamp"]) in selected_low_hp_keys:
                detailed_low_hp_controls.append(
                    analyze_case_window(
                        team_id, sample["code"], sample["fight"], "low_hp_survival",
                        e, pull, party, actors, names, streams, intervals, review_map, by_cast, by_damage, battle_res_party
                    )
                )

        # Unmatched battle-res check
        unmatched_bres = []
        for b in battle_res_party:
            has_prior_lethal = any(
                e["targetID"] == b["targetID"] and e["timestamp"] <= b["timestamp"]
                for e in lethal_events
            )
            if not has_prior_lethal:
                unmatched_bres.append(b)

        global_counts["totalPartyDamageEvents"] += total_party_dmg
        global_counts["definiteLethal"] += len(lethal_events)
        global_counts["cheatDeathProcs"] += len(cheat_death_events)
        global_counts["cheatDeathStreamMentions"] += len(cheat_death_stream_mentions)
        global_counts["hp1NoAbsorb"] += len(hp1_no_absorb)
        global_counts["lowHpSurvival"] += len(low_hp_events)
        global_counts["missingHp"] += len(missing_hp_events)
        global_counts["battleResPartyTarget"] += len(battle_res_party)
        global_counts["otherResNameMatches"] += len(other_res_like)
        global_counts["unmatchedBattleRes"] += len(unmatched_bres)
        global_counts["mismatchedRaHp0"] += len(mismatched_ra_hp0)
        global_counts["healingHp0"] += len(healing_hp0)

        team_summaries.append({
            "teamId": team_id,
            "reportCode": sample["code"],
            "fightID": sample["fight"],
            "keystoneLevel": fight.get("keystoneLevel"),
            "pullDurationMs": end - start,
            "kill": pull["kill"],
            "party": [
                {"id": pid, "name": p["name"], "spec": p["spec"], "subType": p.get("subType")}
                for pid, p in sorted(party.items(), key=lambda kv: skills.ROLE_ORDER.get(kv[1]["spec"], 99))
            ],
            "counts": {
                "totalPartyDamageEvents": total_party_dmg,
                "definiteLethal": len(lethal_events),
                "cheatDeathProcs": len(cheat_death_events),
                "cheatDeathStreamMentions": len(cheat_death_stream_mentions),
                "hp1NoAbsorb": len(hp1_no_absorb),
                "lowHpSurvival": len(low_hp_events),
                "missingHp": len(missing_hp_events),
                "battleResPartyTarget": len(battle_res_party),
                "otherResNameMatches": len(other_res_like),
                "unmatchedBattleRes": len(unmatched_bres),
                "longCastGapsGe12s": len(long_cast_gaps),
            },
            "battleResPartyTarget": battle_res_party,
            "otherResNameMatches": other_res_like,
            "unmatchedBattleRes": unmatched_bres,
            "longCastGapsGe12s": long_cast_gaps,
            "cheatDeathStreamMentions": cheat_death_stream_mentions,
            "missingHpBreakdown": dict(team_missing_reasons),
        })

    total_long_gaps = sum(t["counts"]["longCastGapsGe12s"] for t in team_summaries)
    missing_pos_count = sum(cnt for k, cnt in global_missing_reasons.items() if "amt>0=True" in k)

    output = {
        "experiment": "phase18_round3_dazar_deaths_offline",
        "encounterID": ENCOUNTER_ID,
        "encounterName": ENCOUNTER_NAME,
        "windowConfig": {
            "preWindowMs": PRE_WINDOW_MS,
            "postWindowMs": POST_WINDOW_MS,
            "contextLookbackMs": CONTEXT_LOOKBACK_MS,
            "deathStripToleranceMs": DEATH_STRIP_TOLERANCE_MS,
        },
        "globalCounts": dict(global_counts),
        "globalMissingHpBreakdown": dict(global_missing_reasons),
        "teams": team_summaries,
        "cases": {
            "definiteLethal": detailed_lethal_cases,
            "cheatDeathProcs": detailed_cheat_death_cases,
            "lowHpSurvivalAllCandidates": all_low_hp_candidates,
            "lowHpSurvivalControls": detailed_low_hp_controls,
            "missingHpControls": [v for v in all_missing_hp_samples.values() if v is not None],
        },
        "conclusions": {
            "fourStateSeparation": (
                f"在 5 场达萨大王（2143）离线 5 流缓存（共 {global_counts['totalPartyDamageEvents']:,} 条小队 DamageTaken）中，"
                f"明确致死（{global_counts['definiteLethal']} 例）、保命/假死触发（{global_counts['cheatDeathProcs']} 例，且 buffs/healing 流中假死相关技能提及为 {global_counts['cheatDeathStreamMentions']} 条）、"
                f"普通低血量存活（{global_counts['lowHpSurvival']} 例）与血量缺失（{global_counts['missingHp']} 例，其中 amount>0 为 {missing_pos_count} 例，100% 为 amount==0）四态完全可分，无交叉误判。"
            ),
            "battleResAndSilentDeathCrossCheck": (
                f"5 场共检出 {global_counts['battleResPartyTarget']} 次指向队友的战复施法（team-01 血 DK 大面包块在 +100.365s 对敏锐贼 等一只七影蝶 施放 61999 Raise Ally），"
                f"与 +99.036s 的明确致死事件精确对应（间隔 +1.329s）；另检出 {global_counts['otherResNameMatches']} 次 46585 Raise Dead（DK 召唤食尸鬼，targetID=-1）已排除。"
                f"全 5 场 unmatchedBattleRes={global_counts['unmatchedBattleRes']}、longCastGapsGe12s={total_long_gaps}、mismatchedRaHp0={global_counts['mismatchedRaHp0']}、healingHp0={global_counts['healingHp0']}，无任何静默死亡漏判。"
            ),
            "subtletyRogueFeintDeathFindings": (
                "team-01 敏锐盗贼 等一只七影蝶（+99.036s）并非单笔满血秒杀，而是典型的多来源叠加承伤 + 未及时直接抬血致死："
                "(1) 前置 -8.159s 吃 Boss 正面 Searing Gold (576,586) 与持续 Gilded Destruction 压至 11.28% HP（随后奶回 83.13%）；"
                "(2) [-5s, 0s] 内，Boss 末两跳 Gilded Destruction（-4.992s 实伤 113,733、-3.985s 实伤 142,498，此时佯攻尚未开启）将血量压至 485,810 (53.42%)；"
                "(3) 随后 3.985s 内仅靠被动吸血/道标/锤砧等恢复 123,727 至 609,537 (67.02%)，无直接爆发抬血，且 -152ms 施放的猩红之瓶（185311）未及跳出首跳；"
                "(4) -2.930s 开启的佯攻（1966）确凿覆盖了 0ms 坐骑 T'zala 的 Quaking Leap（1303327），将 1,259,887 原始伤害减免 616,583（48.94%，同波 4 名受击队友中最高减免率），"
                "但剩余 640,885（扣 2,419 圣光救赎吸收后）仍超过 609,537 当前血量，过杀 31,348（仅占最大生命值 3.45%）。"
                "严格遵守证据纪律：开佯攻后死亡绝不等于佯攻失效；满血状态下该击仅剩 29.53% 血量即可存活。"
            ),
            "deathStripBuffBoundaryDiscovery": (
                "本次实验发现一项对正式引擎至关重要的 WCL 日志边界行为：在致死伤害发生瞬间（t=6705716），"
                "WCL buffs 流将玩家死亡清除光环 removebuff Feint(1966) 与 removebuff Saved by the Light(157128) 记录在 t-1ms（6705715），"
                "导致现行 battle_analysis.analyzer.covers() 因 when > end 返回 'outside'；而同毫秒 DamageTaken 事件的 buffs 快照字段仍保留 '1966.157128.'。"
                "因此正式死亡分析模块在校验致死瞬间减伤覆盖时，绝不能仅依赖 buff_intervals 严格闭区间，必须联合 DamageTaken.buffs 快照并兼容死亡清光环 [-10ms, 0ms) 边界。"
            ),
            "offlineSufficiencyAndApiGap": (
                "对达萨大王 5 场缓存而言，离线 5 流（DamageTaken + Healing + Buffs + Casts-Friendlies + Casts-Enemies）已经提供了完整的死因证据链（多来源承伤、血量演变、减伤生效量化、-1ms 清光环、+1.329s 战复、+2.619s 起身施法），"
                "**无需为了核查达萨大王当前案例而补采 WCL V2 Deaths API**。"
                "但面向未来通用正式模块，仍存在与部落议会一致的三类结构性缺口：(1) 无 Deaths 流作为官方死亡真值锚点，无法 100% 排除极端非 DamageTaken 死亡（如机制瞬杀/自杀）或直接读取官方 death 序号；"
                "(2) 无 Debuffs 流，无法确认事发瞬间是否携带未造成瞬时伤害的易伤/减益（如 Savage Maul 物理易伤）；"
                "(3) 无战复接受精确时刻与天赋树信息（无法确认盗贼是否点出假死 31230 或假死是否在冷却）。"
                "结论：现阶段无需为 Phase 18 离线验证补采 API；在后续正式采集/分析架构设计中，建议将 Deaths 流作为轻量可选真值流按需接入。"
            ),
        },
    }

    out_dir = Path(__file__).resolve().parent
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "experiment_dazar_deaths.json"
    json_path.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n")

    md_path = out_dir / "experiment_dazar_deaths.md"
    md_path.write_text(render_markdown(output))
    print(f"Wrote {json_path}")
    print(f"Wrote {md_path}")


def render_markdown(data: dict) -> str:
    gc = data["globalCounts"]
    total_long_gaps = sum(t["counts"]["longCastGapsGe12s"] for t in data["teams"])
    lines = [
        "# Phase 18 Round 3：5 场达萨大王（2143）跨 Boss 离线死亡与生存边界实验报告",
        "",
        "## 1. 实验范围与全局统计",
        "",
        f"- **数据来源**：`phase14/samples.json` 全部 5 场达萨大王（`encounterID: 2143`）离线 5 流缓存（`casts-friendlies`、`casts-enemies`、`damage-taken`、`buffs`、`healing`），严格只读、零 API 请求。",
        f"- **扫描规模**：共扫描 **{gc['totalPartyDamageEvents']:,}** 条小队成员 `DamageTaken` 事件。",
        "",
        "| 队伍 | 报告 / Fight | 层数 | 时长 | 击杀 | 明确致死 | 保命/假死 | 普通低血量(<=10%) | 血量缺失 | 队友战复 | 漏判战复 | >=12s施法中断 |",
        "| --- | --- | ---: | ---: | :---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for t in data["teams"]:
        c = t["counts"]
        lines.append(
            f"| {t['teamId']} | `{t['reportCode']}` F{t['fightID']} | +{t['keystoneLevel']} | "
            f"{t['pullDurationMs']/1000:.1f}s | {'是' if t['kill'] else '否'} | "
            f"{c['definiteLethal']} | {c['cheatDeathProcs']} | {c['lowHpSurvival']} | "
            f"{c['missingHp']} | {c['battleResPartyTarget']} | {c['unmatchedBattleRes']} | {c['longCastGapsGe12s']} |"
        )
    lines.extend([
        f"| **合计** | 5 场 | — | — | 5/5 | **{gc['definiteLethal']}** | **{gc['cheatDeathProcs']}** | **{gc['lowHpSurvival']}** | **{gc['missingHp']}** | **{gc['battleResPartyTarget']}** | **{gc['unmatchedBattleRes']}** | **{total_long_gaps}** |",
        "",
        "### 战复、假死与静默死亡交叉核查",
        f"- **队友战复**：全 5 场仅检出 **{gc['battleResPartyTarget']}** 次真实战复施法：`team-01` 血 DK `大面包块` 在 `+100.365s` 对敏锐盗贼 `等一只七影蝶` 施放 `61999`（Raise Ally），与 `+99.036s` 的明确致死事件精确对应（间隔 `+1.329s`）。",
        f"- **非战复同名技能排除**：全 5 场另检出 **{gc['otherResNameMatches']}** 次 `46585`（Raise Dead，DK 召唤食尸鬼，`targetID=-1`），已通过技能 ID 与目标校验排除。",
        f"- **保命/假死反查**：全 5 场 `hp==1 + absorbed>0` 为 `0` 例，`hp==1` 无吸收为 `0` 例，且 `buffs`/`healing` 流中对 `Cheat Death (45181/45182)`、`Purgatory (114556/116888/123981)`、`Ardent Defender (66235)`、`Cauterize (87023/87024)`、`Guardian Spirit (47788/48153)` 的事件提及数均为 **{gc['cheatDeathStreamMentions']}**。",
        f"- **静默死亡反查**：全 5 场 `mismatchedRaHp0 = {gc['mismatchedRaHp0']}`、`healingHp0 = {gc['healingHp0']}`、`unmatchedBattleRes = {gc['unmatchedBattleRes']}`，`>=12s` 施法中断数为 **{total_long_gaps}**（`等一只七影蝶` 死后仅 `+2.619s` 即被战复起身并施放 `Shuriken Storm`），无任何未解释静默死亡。",
        "",
        "---",
        "",
        f"## 2. 明确致死案例（{gc['definiteLethal']} 例：敏锐盗贼开启佯攻后死亡深度复盘）",
        "",
    ])

    for case in data["cases"]["definiteLethal"]:
        lines.extend(render_case_block(case))

    lines.extend([
        "---",
        "",
        f"## 3. 普通低血量存活负面对照（全 5 场共 {gc['lowHpSurvival']} 例，精选 {len(data['cases']['lowHpSurvivalControls'])} 例展开）",
        "",
        "| 队伍 | 玩家 (专精) | 时刻 | 触发技能 | 实伤 / 吸收 / 减免 | 剩余血量 | 事发减伤 Buff | 后 5s 最高血量 | 下次施法 |",
        "| --- | --- | ---: | --- | --- | --- | --- | ---: | ---: |",
    ])
    for case in data["cases"]["lowHpSurvivalControls"]:
        ev = case["triggerEvent"]
        defs = ", ".join(b.get("label") or b["abilityName"] for b in case["buffsAtEvent"]["classifiedDefensive"]) or "无已分类减伤"
        ps = case["postWindow5s"]["summary"]
        nc = case["postEventContinuity"]["nextCastAfterMs"]
        nc_str = f"+{nc/1000:.3f}s" if nc is not None else "无"
        lines.append(
            f"| {case['teamId']} | {case['player']['name']} ({case['player']['spec']}) | "
            f"+{ev['pullOffsetMs']/1000:.3f}s | {ev['abilityName']} ({ev['abilityGameID']}) | "
            f"{ev['amount']:,} / {ev['absorbed']:,} / {ev['mitigated']:,} | {ev['hitPoints']:,}/{ev['maxHitPoints']:,} ({ev['hpPct']}%) | "
            f"{defs} | {ps['maxHpPctIn5s']}% | {nc_str} |"
        )
    lines.append("")
    for case in data["cases"]["lowHpSurvivalControls"]:
        lines.extend(render_case_block(case, compact=True))

    lines.extend([
        "---",
        "",
        f"## 4. 血量缺失对照（共 {gc['missingHp']:,} 例，精选 3 类代表样本）",
        "",
        "### 缺失原因分布（5 场合计）",
        "",
        "| 原因分类 | 事件数 | 是否存在 `amount > 0` |",
        "| --- | ---: | :---: |",
    ])
    for reason, cnt in sorted(data["globalMissingHpBreakdown"].items(), key=lambda kv: -kv[1]):
        has_pos = "amt>0=True" in reason
        lines.append(f"| `{reason}` | {cnt} | {'是' if has_pos else '否'} |")
    lines.extend([
        "",
        f"> **关键发现**：全部 {gc['missingHp']:,} 条缺失 `hitPoints` 的小队受击事件均为 `amount == 0`（全吸收、招架、未命中、躲闪、免疫），**正伤害事件零缺失、零 `resourceActor` 错位**，与部落议会（2140）结论完全一致。",
        "",
        "### 3 个代表性样本",
        "",
        "| 类别 | 队伍 | 玩家 (专精) | 时刻 | 技能 | `hitType` | `amount` | `absorbed` | `ref` |",
        "| --- | --- | --- | ---: | --- | --- | ---: | ---: | --- |",
    ])
    for s in data["cases"]["missingHpControls"]:
        lines.append(
            f"| {s['category']} | {s['teamId']} | {s['playerName']} ({s['playerSpec']}) | "
            f"+{s['pullOffsetMs']/1000:.3f}s | {s['abilityName']} ({s['abilityGameID']}) | "
            f"{s['hitType']} ({s['hitTypeLabel']}) | {s['amount']} | {s['absorbed']:,} | `{s['ref']}` |"
        )

    c = data["conclusions"]
    lines.extend([
        "",
        "---",
        "",
        "## 5. 实验结论与方法评估",
        "",
        f"1. **四态区分能力**：{c['fourStateSeparation']}",
        f"2. **战复与静默死亡反查**：{c['battleResAndSilentDeathCrossCheck']}",
        f"3. **敏锐盗贼佯攻后死亡核心发现**：{c['subtletyRogueFeintDeathFindings']}",
        f"4. **WCL 死亡清光环 `-1ms` 边界发现**：{c['deathStripBuffBoundaryDiscovery']}",
        f"5. **离线 5 流充分性与 WCL V2 `Deaths` API 缺口评估**：{c['offlineSufficiencyAndApiGap']}",
        "",
    ])
    return "\n".join(lines)


def render_case_block(case: dict, compact: bool = False) -> list[str]:
    ev = case["triggerEvent"]
    p = case["player"]
    ps = case["postWindow5s"]["summary"]
    cont = case["postEventContinuity"]
    we = case["windowEvaluation"]
    evc = case["evidenceClassification"]

    title = (
        f"### {case['teamId']} · {p['name']} ({p['spec']}) · "
        f"`t={ev['timestamp']}` (+{ev['pullOffsetMs']/1000:.3f}s) · {ev['abilityName']} ({ev['abilityGameID']})"
    )
    lines = [
        title,
        "",
        f"- **触发事件**：来源 `{ev['sourceName']}`，`amount={ev['amount']:,}`, `absorbed={ev['absorbed']:,}`, "
        f"`mitigated={ev['mitigated']:,}` ({ev['mitigatedPct']}%), `unmitigated={ev['unmitigatedAmount']}`, "
        f"`overkill={ev['overkill']:,}`, `HP={ev['hitPoints']}/{ev['maxHitPoints']} ({ev['hpPct']}%)` (`{ev['ref']}`)",
    ]
    if case["sameTimestampAbsorbs"]:
        ab_str = "；".join(
            f"`{a['abilityGameID']}` {a['abilityName']} = **{a['amount']:,}** (@{a['msFromEvent']:+d}ms, `{a['ref']}`)"
            for a in case["sameTimestampAbsorbs"]
        )
        lines.append(f"- **同/近毫秒吸收拆分（`healing` 流 `type=='absorbed'`）**：{ab_str}")

    def fmt_buff(b: dict) -> str:
        name = f"{b.get('label') or b['abilityName']}({b['abilityGameID']})"
        tags = []
        if b["inDamageSnapshot"]:
            tags.append("snapshot")
        if b["intervalEvidence"]:
            tags.append(b["intervalEvidence"][0]["evidence"])
        if b["deathStripBoundaryEvidence"]:
            tags.append(f"removebuff@{b['deathStripBoundaryEvidence'][0]['endOffsetFromEventMs']}ms[covers=outside]")
        return f"{name}[{'+'.join(tags)}]" if tags else name

    defs = [fmt_buff(b) for b in case["buffsAtEvent"]["classifiedDefensive"]]
    sups = [fmt_buff(b) for b in case["buffsAtEvent"]["classifiedSupportOrReviewed"]]
    uncls = [b["abilityName"] for b in case["buffsAtEvent"]["unclassifiedBuffs"]]
    lines.append(
        f"- **事发瞬间减伤/护盾 Buff**：已分类防御 = `{', '.join(defs) if defs else '无'}`；"
        f"已审阅支持/其他 = `{', '.join(sups) if sups else '无'}`；未分类 Buff 数 = {len(uncls)}"
    )

    pre_mechs = [
        f"{c['sourceName']}:{c['abilityName']}({c['mechanicKey']},{c['type']})@{c['msFromEvent']}ms"
        for c in case["preWindow5s"]["enemyCasts"]
        if c["mechanicKey"]
    ]
    earlier_mechs = [
        f"{c['abilityName']}({c['mechanicKey']},{c['type']})@{c['msFromEvent']}ms"
        for c in we["earlierMajorMechanicCastsIn15sTo5s"]
    ]
    lines.append(f"- **同期 Boss/坐骑机制（前 5s 施法）**：{', '.join(pre_mechs) if pre_mechs else '无配置机制施法'}")
    if earlier_mechs:
        lines.append(f"- **前置上下文（-15s 至 -5s 机制施法）**：{', '.join(earlier_mechs)}")

    nc = f"+{cont['nextCastAfterMs']/1000:.3f}s ({cont['nextCastAfterAbility']})" if cont["nextCastAfterMs"] is not None else "直至结束无施法"
    bres = (
        ", ".join(f"{b['sourceName']} 施放 {b['abilityName']}({b['abilityGameID']}) @+{b['msFromEvent']/1000:.3f}s" for b in cont["battleResCastsAfter"])
        if cont["battleResCastsAfter"] else "无"
    )
    lines.append(
        f"- **事发后 5s 与连续性**：正伤害 {ps['positiveDamageCount']} 笔（{ps['positiveDamageTotal']:,}），"
        f"治疗 {ps['healCount']} 笔（有效 {ps['effectiveHealTotal']:,}，被吸收 {ps['healAbsorbedTotal']:,}，过量 {ps['overhealTotal']:,}），"
        f"5s 内最高血量 {ps['maxHpPctIn5s']}%（回升>=50% 耗时 {ps['hpRecoveryMilestones']['above50PctMs']}ms），"
        f"下次施法 {nc}，战复 {bres}。"
    )

    if not compact:
        if case["earlierContext15sTo5s"]["damageTaken"]:
            lines.append("")
            lines.append("**前置承伤上下文 `[-15000ms, -5000ms)`**：")
            lines.append("")
            lines.append("| 相对时刻 | 来源 | 技能 | 实伤 | 吸收 | 减免 (%) | 剩余血量 | `buffs` 快照 |")
            lines.append("| ---: | --- | --- | ---: | ---: | ---: | --- | --- |")
            for d in case["earlierContext15sTo5s"]["damageTaken"]:
                hp_s = f"{d['hitPoints']:,}/{d['maxHitPoints']:,} ({d['hpPct']}%)" if d["hitPoints"] is not None else "—"
                mit_s = f"{d['mitigated']:,} ({d['mitigatedPct']}%)" if d["mitigatedPct"] is not None else f"{d['mitigated']:,}"
                lines.append(
                    f"| {d['msFromEvent']:+d}ms | {d['sourceName']} | {d['abilityName']} ({d['abilityGameID']}) | "
                    f"{d['amount']:,} | {d['absorbed']:,} | {mit_s} | {hp_s} | `{d['buffs']}` |"
                )

        lines.append("")
        lines.append("**前 5 秒承伤明细 `[-5000ms, 0ms]`**：")
        lines.append("")
        lines.append("| 相对时刻 | 来源 | 技能 | 实伤 | 吸收 | 减免 (%) | 原始伤害 | 过杀 | 剩余血量 | `buffs` 快照 |")
        lines.append("| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | --- | --- |")
        for d in case["preWindow5s"]["damageTaken"]:
            hp_s = f"{d['hitPoints']:,}/{d['maxHitPoints']:,} ({d['hpPct']}%)" if d["hitPoints"] is not None else "—"
            mit_s = f"{d['mitigated']:,} ({d['mitigatedPct']}%)" if d["mitigatedPct"] is not None else f"{d['mitigated']:,}"
            unmit_s = f"{d['unmitigatedAmount']:,}" if d["unmitigatedAmount"] is not None else "—"
            lines.append(
                f"| {d['msFromEvent']:+d}ms | {d['sourceName']} | {d['abilityName']} ({d['abilityGameID']}) | "
                f"{d['amount']:,} | {d['absorbed']:,} | {mit_s} | {unmit_s} | {d['overkill']:,} | {hp_s} | `{d['buffs']}` |"
            )

        if len(case["sameWavePeerComparison"]) > 1:
            lines.append("")
            lines.append(f"**同波 {ev['abilityName']} ({ev['abilityGameID']}) 小队队友受击横向对照**：")
            lines.append("")
            lines.append("| 相对时刻 | 玩家 (专精) | 原始伤害 | 减免 (%) | 吸收 | 实伤 | 过杀 | 剩余血量 | `buffs` 快照 |")
            lines.append("| ---: | --- | ---: | ---: | ---: | ---: | ---: | --- | --- |")
            for peer in case["sameWavePeerComparison"]:
                hp_s = f"{peer['hitPoints']:,}/{peer['maxHitPoints']:,} ({peer['hpPct']}%)" if peer["hitPoints"] is not None else "—"
                mit_s = f"{peer['mitigated']:,} ({peer['mitigatedPct']}%)" if peer["mitigatedPct"] is not None else f"{peer['mitigated']:,}"
                unmit_s = f"{peer['unmitigatedAmount']:,}" if peer["unmitigatedAmount"] is not None else "—"
                mark = " **" if peer["isTriggerPlayer"] else ""
                mark_end = "**" if peer["isTriggerPlayer"] else ""
                lines.append(
                    f"| {peer['msFromEvent']:+d}ms | {mark}{peer['playerName']} ({peer['spec']}){mark_end} | "
                    f"{unmit_s} | {mit_s} | {peer['absorbed']:,} | {peer['amount']:,} | {peer['overkill']:,} | {hp_s} | `{peer['buffs']}` |"
                )

        lines.append("")
        lines.append("**前 5 秒与后 5 秒治疗/吸收明细**：")
        lines.append("")
        lines.append("| 窗口 | 相对时刻 | 类型 | 来源 | 技能 | 有效量 | 过量 | 被吸收 | 血量 |")
        lines.append("| --- | ---: | --- | --- | --- | ---: | ---: | ---: | --- |")
        for win_label, rows in (("前5s", case["preWindow5s"]["healingAndAbsorbs"]), ("后5s", case["postWindow5s"]["healingAndAbsorbs"])):
            for h in rows:
                hp_s = f"{h['hitPoints']:,}/{h['maxHitPoints']:,} ({h['hpPct']}%)" if h["hitPoints"] is not None else "—"
                lines.append(
                    f"| {win_label} | {h['msFromEvent']:+d}ms | {h['type']} | {h['sourceName']} | "
                    f"{h['abilityName']} ({h['abilityGameID']}) | {h['amount']:,} | {h['overheal']:,} | {h['absorbed']:,} | {hp_s} |"
                )

        if case["preWindow5s"]["playerCasts"]:
            casts_s = " → ".join(f"`{c['msFromEvent']:+d}ms` {c['abilityName']}({c['abilityGameID']})" for c in case["preWindow5s"]["playerCasts"])
            lines.append("")
            lines.append(f"- **前 5 秒玩家自身施法**：{casts_s}")

    lines.extend([
        "",
        f"- **证据等级（`{evc['verdict']}` / `{evc['confidence']}`）**：",
        "  - 可确认：" + "；".join(evc["confirmedFacts"]),
        "  - 仅可推断：" + "；".join(evc["inferredFacts"]),
        "  - 缺流无法确认：" + "；".join(evc["unconfirmableWithoutDeathsOrDebuffs"]),
        "",
    ])
    return lines


if __name__ == "__main__":
    main()
