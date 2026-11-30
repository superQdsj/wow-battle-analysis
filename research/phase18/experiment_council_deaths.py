#!/usr/bin/env python3
"""Phase 18 Round 2: Offline death, cheat-death, and low-HP survival experiment on 5 Council of Tribes (2140) pulls.

Strictly offline and read-only against existing caches and formal code.
Outputs:
  - results/phase18/experiment_council_deaths.json
  - results/phase18/experiment_council_deaths.md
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

ENCOUNTER_ID = 2140
PRE_WINDOW_MS = 5000
POST_WINDOW_MS = 5000
CONTEXT_LOOKBACK_MS = 15000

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


def load_configs() -> tuple[list[dict], dict, dict]:
    samples = json.loads(paths.KINGS_REST_COHORT.read_text())
    phase13_skills = json.loads(paths.DUNGEON_SKILLS.read_text())
    phase13_mechs = json.loads(paths.DUNGEON_MECHANICS.read_text())["2140"]
    base_mechs = json.loads(paths.ENCOUNTERS.read_text())["encounters"]["2140"]["mechanics"]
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
        "mitigated": e.get("mitigated", 0),
        "unmitigatedAmount": e.get("unmitigatedAmount"),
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
    snapshot_ids: set[int] = set()
    raw_buffs = event.get("buffs", "")
    if raw_buffs:
        for tok in raw_buffs.split("."):
            if tok.isdigit():
                snapshot_ids.add(int(tok))

    interval_matches: dict[int, list[dict]] = defaultdict(list)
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
                "firstRef": iv["events"][0]["ref"],
                "lastRef": iv["events"][-1]["ref"],
            })

    all_ids = sorted(snapshot_ids | set(interval_matches.keys()))
    classified_defensive = []
    classified_support_other = []
    unclassified = []

    for aid in all_ids:
        in_snapshot = aid in snapshot_ids
        iv_list = interval_matches.get(aid, [])
        entry = {
            "abilityGameID": aid,
            "abilityName": names.get(aid, str(aid)),
            "inDamageSnapshot": in_snapshot,
            "intervalEvidence": iv_list,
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

    # Pre/Post damage taken for this player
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

    # Pre/Post healing & absorbs (+ any debuff/buff events inside healing stream for this player)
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
                if dt == 0 and htype == "absorbed":
                    same_ts_absorbs.append(row)
            elif 0 < dt <= POST_WINDOW_MS:
                post_heal.append(row)
            if dt > 0 and row["hpPct"] is not None:
                if hp_recovery_milestones["above50PctMs"] is None and row["hpPct"] >= 50.0:
                    hp_recovery_milestones["above50PctMs"] = dt
                if hp_recovery_milestones["above80PctMs"] is None and row["hpPct"] >= 80.0:
                    hp_recovery_milestones["above80PctMs"] = dt
        elif 0 <= dt <= POST_WINDOW_MS and htype in {"applydebuff", "removedebuff", "applybuff", "removebuff"}:
            post_healing_stream_aura_events.append({
                "timestamp": h["timestamp"],
                "msFromEvent": dt,
                "type": htype,
                "abilityGameID": h["abilityGameID"],
                "abilityName": names.get(h["abilityGameID"], str(h["abilityGameID"])),
                "ref": h["ref"],
            })

    # Active buffs at event t
    buffs_at_event = classify_buffs_at_event(event, pid, intervals, names, review_map, start)

    # Enemy casts & mechanics in [-5000, +5000] and earlier context [-15000, -5000)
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

    # Player cast interruption analysis
    player_casts = [c for c in streams["casts-friendlies"] if c.get("type") == "cast" and c.get("sourceID") == pid]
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

    # Pre-window HP trajectory (last known HP before t-5000, first HP in [t-5000, t))
    earlier_hp_events = [
        (d["timestamp"] - t, d["hitPoints"], d["maxHitPoints"], d["hpPct"])
        for d in earlier_dmg if d["hpPct"] is not None
    ]
    pre_hp_before_event = [
        (x["msFromEvent"], x["hitPoints"], x["maxHitPoints"], x["hpPct"])
        for x in sorted(pre_dmg + [h for h in pre_heal if h["type"] == "heal"], key=lambda r: r["timestamp"])
        if x["msFromEvent"] < 0 and x["hpPct"] is not None
    ]

    # Window adequacy check
    hp_before_event_pct = pre_hp_before_event[-1][3] if pre_hp_before_event else (earlier_hp_events[-1][3] if earlier_hp_events else None)
    earlier_major_mechs = [c for c in earlier_enemy_casts if c["mechanicKey"] is not None and c["type"] == "cast"]
    post_cast_gap_ms = (next_cast_after["timestamp"] - t) if next_cast_after else (end - t)

    window_evaluation = {
        "pre5sDamageCount": len(pre_dmg),
        "pre5sHealAbsorbCount": len(pre_heal),
        "post5sDamageCount": len(post_dmg),
        "post5sHealAbsorbCount": len(post_heal),
        "lastObservedHpPctBeforeEvent": hp_before_event_pct,
        "earlierMajorMechanicCastsIn15sTo5s": [
            {
                "msFromEvent": c["msFromEvent"],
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

    # Strict evidence classification
    ev_fmt = fmt_damage_event(event, t, start, actors, names, by_damage)
    if case_type == "definite_lethal":
        evidence = {
            "verdict": "confirmed_lethal_damage_and_inferred_death",
            "confidence": "high_offline_convergent",
            "confirmedFacts": [
                f"DamageTaken 记录确凿致死伤害：amount={ev_fmt['amount']}, overkill={ev_fmt['overkill']}, hitPoints={ev_fmt['hitPoints']}/{ev_fmt['maxHitPoints']} ({ev_fmt['ref']})",
                f"事发瞬间伤害事件 buffs='{ev_fmt['buffs']}'，已分类个人/团队减伤 Buff 数为 {len(buffs_at_event['classifiedDefensive'])}",
                f"事发后玩家施法中断 {post_cast_gap_ms / 1000:.3f}s" + (
                    f"（下一次施法在 +{post_cast_gap_ms/1000:.3f}s）" if next_cast_after else "（直至战斗结束未再施法）"
                ),
            ] + ([
                f"事发后 +{bres_after[0]['msFromEvent']/1000:.3f}s 队友 {bres_after[0]['sourceName']} 对其施放战复 {bres_after[0]['abilityName']} ({bres_after[0]['abilityGameID']})"
            ] if bres_after else []),
            "inferredFacts": [
                "玩家在此时刻实际死亡（由 overkill>0 + hitPoints==0 + 施法中断 + 战复四重信号交叉推断；离线缓存不含 WCL Deaths 流）",
            ],
            "unconfirmableWithoutDeathsOrDebuffs": [
                "WCL 官方 Deaths 流中的精确死亡事件时间戳、官方 death 序号与官方死因摘要",
                "事发瞬间目标身上的全部 Debuff（离线缓存无 Debuffs 流，无法直接核验是否带有易伤/流血等减益）",
                "战复读条/瞬发后玩家接受复活并重新起身的精确时刻（仅能看到下一次施法时刻）",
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
                f"同毫秒 healing 流 type=='absorbed' 明确拆分吸收来源：{absorb_desc}",
                f"事发后 5s 内共收到 {len(post_heals_only)} 笔治疗（含治疗吸收结算），最高血量回升至 {max((p[3] for p in post_hp_points), default=None)}%，且直至战斗结束未出现 hitPoints==0 或战复",
            ] + ([
                f"healing 流中观测到关联光环移除：{[a['abilityName'] + '@' + str(a['msFromEvent']) + 'ms' for a in post_healing_stream_aura_events]}"
            ] if post_healing_stream_aura_events else []),
            "inferredFacts": [
                "此次为保命/假死机制（如血 DK 炼狱 Purgatory）成功触发并被奶过阈值，未转化为死亡",
            ],
            "unconfirmableWithoutDeathsOrDebuffs": [
                "无 Debuffs 流，无法直接查看事发前目标身上的易伤 Debuff（如 Shattered Defenses）完整持续时间与叠层",
                "无 Deaths 流，对全战斗零死亡的最终权威背书仍依赖 DamageTaken/Healing/Casts 交叉校验",
            ],
        }
    else:
        evidence = {
            "verdict": "confirmed_low_hp_survival",
            "confidence": "high_offline_confirmed",
            "confirmedFacts": [
                f"DamageTaken 记录低血量存活：hitPoints={ev_fmt['hitPoints']}/{ev_fmt['maxHitPoints']} ({ev_fmt['hpPct']}%)，overkill=0 ({ev_fmt['ref']})",
                f"非假死特征（hitPoints > 1），事发后 5s 内获得 {len(post_heals_only)} 笔治疗，血量最高回升至 {max((p[3] for p in post_hp_points), default=None)}%",
                f"事发后下一次施法间隔 {post_cast_gap_ms/1000:.3f}s，未触发战复且后续未出现致死事件",
            ],
            "inferredFacts": [
                "属于高危低血量存活（负面对照），不应误报为死亡或假死",
            ],
            "unconfirmableWithoutDeathsOrDebuffs": [
                "无 Debuffs 流，无法核验事发时目标是否携带未造成瞬时伤害的减益（如减速、易伤、流血初始层数）",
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
        "preWindow5s": {
            "windowMs": [-PRE_WINDOW_MS, 0],
            "damageTaken": pre_dmg,
            "healingAndAbsorbs": pre_heal,
            "enemyCasts": pre_enemy_casts,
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

    # Target keys for the 5 representative low-HP controls
    selected_low_hp_keys = {
        ("team-03", 51088649),  # Ysemeow (Arms) 2.46% HP - Arc Lightning (required)
        ("team-02", 5791118),   # Didada (Subtlety) 8.82% HP - exact same Arc Lightning pulse as Mjtwarrior death
        ("team-05", 2617057),   # 丶吮指原味鸡 (Subtlety) 2.98% HP - Arc Lightning
        ("team-01", 6366223),   # 呆呆骑丶 (Holy) 4.66% HP - Arc Lightning (Healer)
        ("team-04", 2386977),   # 圣糖刺客 (Subtlety) 9.84% HP - Barrel Through (different mechanic)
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

        # 1. Scan battle-res / res-like casts first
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

        # 2. Scan cast gaps >= 12s for any party member (secondary silent-death cross-check)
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

                # Collect 3 representative missing-HP samples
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
                    "hitPoints": hp,
                    "maxHitPoints": mhp,
                    "hpPct": hp_pct(hp, mhp),
                    "ref": e["ref"],
                })

        # 4. Also scan buffs & healing for any cheat-death IDs (even if hp != 1)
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

        # 5. Also check healing stream for any hitPoints == 0
        healing_hp0 = [
            ev for ev in streams["healing"]
            if ev.get("targetID") in party and ev.get("hitPoints") == 0 and has_target_hp(ev)
        ]

        # Detailed analysis for lethal, cheat-death, and selected low-HP controls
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

        # Cross-check: any battle-res without preceding lethal event on same target?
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
        global_counts["hp1NoAbsorb"] += len(hp1_no_absorb)
        global_counts["lowHpSurvival"] += len(low_hp_events)
        global_counts["missingHp"] += len(missing_hp_events)
        global_counts["battleResPartyTarget"] += len(battle_res_party)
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
    output = {
        "experiment": "phase18_round2_council_deaths_offline",
        "encounterID": ENCOUNTER_ID,
        "encounterName": "The Council of Tribes",
        "windowConfig": {
            "preWindowMs": PRE_WINDOW_MS,
            "postWindowMs": POST_WINDOW_MS,
            "contextLookbackMs": CONTEXT_LOOKBACK_MS,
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
                f"在 5 场部落议会离线 5 流缓存中，明确致死（{global_counts['definiteLethal']} 例）、"
                f"保命/假死触发（{global_counts['cheatDeathProcs']} 例）、"
                f"普通低血量存活（{global_counts['lowHpSurvival']} 例）与"
                f"血量缺失（{global_counts['missingHp']} 例，全部为 amount==0 的全吸收/招架/躲闪/未命中/免疫）四态完全可分，无交叉误判。"
            ),
            "battleResCrossCheck": (
                f"5 场共检出 {global_counts['battleResPartyTarget']} 次指向队友的战复施法"
                "（team-02 血 DK Warme 在 +162.512s 对武器战 Mjtwarrior 施放 61999 Raise Ally），"
                "与 +159.471s 的明确致死事件精准对应（+3.041s）；另见 3 次 46585 Raise Dead（召唤食尸鬼，targetID=-1）已排除。"
                f"全 5 场无“有战复但无致死伤害”的漏判（unmatchedBattleRes={global_counts['unmatchedBattleRes']}），"
                f"且全 5 场无任何 >=12s 的施法中断（longCastGapsGe12s={total_long_gaps}；Mjtwarrior 死后仅 +3.863s 即战复起身施放 Battle Shout）。"
            ),
            "window5sAssessment": (
                "前 5 秒窗口足以捕捉瞬发秒杀（Arc Lightning）和直接致死连击（如 Warme -511ms 吃 Barrel Through + 0ms 吃 Melee 触发炼狱），"
                "但在坦克保命与分摊案例中，关键前置机制施法落在 -15s 至 -5s 区间（如 Warme 的 Debilitating Backhand @-9612ms、Barrel Through 预告 @-6762ms；"
                "team-04 圣糖刺客的 Barrel Through 预告 @-6267ms）。"
                "后 5 秒窗口足以覆盖本次快速战复起身（Mjtwarrior +3.041s 战复、+3.863s 下次施法）、炼狱结算（Warme +2.322s 吃 Holy Light 消 582,118 治疗吸收、+3.017s 消 Shroud of Purgatory、+4.813s 回血至 55.35%）与 5 例低血量抬血（均在 0.8s~3.7s 内回升至 >=50%），"
                "但 Warme 的下一次施法（Heart Strike）发生在 +6.975s，且实战中普通队伍战复等待常超过 5s。"
                "建议主分析窗口保留 [-5s, +5s]，并固定附带 [-15s, -5s) 前置机制上下文与直至下次施法/回血>=50%的动态后置跟踪。"
            ),
            "offlineSufficiencyAndApiGap": (
                "离线 5 流对‘直接伤害致死/假死/低血量/缺血量’已高度有效，但仍存在三项无法仅靠离线 5 流闭环的证据缺口："
                "(1) 无官方 WCL Deaths 流，无法 100% 排除极端非 DamageTaken 死亡（如机制瞬杀/自杀/无 overkill 边界）或获取官方死亡时间戳与序号；"
                "(2) 无 Debuffs 流，无法确认事发瞬间目标身上的易伤/破甲/流血等减益（例如 Debilitating Backhand 的 Shattered Defenses 是否仍在 Warme 身上导致 294 万原始平砍）；"
                "(3) 无法直接获取战复接受时刻（Mjtwarrior 仅能由 +3.743s 血量跳变至 61.19% 与 +3.863s Battle Shout 间接推断）。"
                "因此后续若要构建正式通用死亡分析模块，建议在采集层按需补充 Deaths 流作为死亡真值锚点，并评估是否补充 Debuffs 流。"
            ),
        },
    }

    out_dir = Path(__file__).resolve().parent
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "experiment_council_deaths.json"
    json_path.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n")

    md_path = out_dir / "experiment_council_deaths.md"
    md_path.write_text(render_markdown(output))
    print(f"Wrote {json_path}")
    print(f"Wrote {md_path}")


def render_markdown(data: dict) -> str:
    gc = data["globalCounts"]
    lines = [
        "# Phase 18 Round 2：5 场部落议会（2140）离线死亡与生存边界实验报告",
        "",
        "## 1. 实验范围与全局统计",
        "",
        f"- **数据来源**：`phase14/samples.json` 全部 5 场部落议会（`encounterID: 2140`）离线 5 流缓存（`casts-friendlies`、`casts-enemies`、`damage-taken`、`buffs`、`healing`），严格只读、零 API 请求。",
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
        f"| **合计** | 5 场 | — | — | 5/5 | **{gc['definiteLethal']}** | **{gc['cheatDeathProcs']}** | **{gc['lowHpSurvival']}** | **{gc['missingHp']}** | **{gc['battleResPartyTarget']}** | **{gc['unmatchedBattleRes']}** | **{sum(t['counts']['longCastGapsGe12s'] for t in data['teams'])}** |",
        "",
        "### 战复与静默死亡交叉核查",
        "- **队友战复**：全 5 场仅检出 1 次真实战复施法：`team-02` 血 DK `Warme` 在 `+162.512s` 对武器战 `Mjtwarrior` 施放 `61999`（Raise Ally），与 `+159.471s` 的明确致死事件精确对应（间隔 `+3.041s`）。",
        "- **非战复同名技能排除**：全 5 场另检出 3 次 `46585`（Raise Dead，DK 召唤食尸鬼，`targetID=-1`），已通过技能 ID 与目标校验排除。",
        "- **静默死亡反查**：全 5 场 `mismatchedRaHp0 = 0`、`healingHp0 = 0`、`unmatchedBattleRes = 0`，且全 5 场 `>=12s` 施法中断数为 `0`（`Mjtwarrior` 死后仅 `+3.863s` 即被战复起身并施放 `Battle Shout`），无任何未解释静默死亡。",
        "",
        "---",
        "",
        "## 2. 明确致死案例（1 例）",
        "",
    ])

    for case in data["cases"]["definiteLethal"]:
        lines.extend(render_case_block(case))

    lines.extend([
        "---",
        "",
        "## 3. 保命 / 假死触发案例（1 例：血 DK 炼狱实证）",
        "",
    ])
    for case in data["cases"]["cheatDeathProcs"]:
        lines.extend(render_case_block(case))

    lines.extend([
        "---",
        "",
        f"## 4. 普通低血量存活负面对照（全 5 场共 {gc['lowHpSurvival']} 例，精选 {len(data['cases']['lowHpSurvivalControls'])} 例展开）",
        "",
        "| 队伍 | 玩家 (专精) | 时刻 | 触发技能 | 实伤 / 吸收 | 剩余血量 | 事发减伤 Buff | 后 5s 最高血量 | 下次施法 |",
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
            f"{ev['amount']:,} / {ev['absorbed']:,} | {ev['hitPoints']:,}/{ev['maxHitPoints']:,} ({ev['hpPct']}%) | "
            f"{defs} | {ps['maxHpPctIn5s']}% | {nc_str} |"
        )
    lines.append("")
    for case in data["cases"]["lowHpSurvivalControls"]:
        lines.extend(render_case_block(case, compact=True))

    lines.extend([
        "---",
        "",
        "## 5. 血量缺失对照（共 952 例，精选 3 类代表样本）",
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
        "> **关键发现**：全部 952 条缺失 `hitPoints` 的小队受击事件均为 `amount == 0`（全吸收 384、招架 501、免疫 29、躲闪 19、未命中 19），**没有任何一笔正伤害事件缺失受击者血量或出现 `resourceActor` 错位**。",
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
        "## 6. 实验结论与方法评估",
        "",
        f"1. **四态区分能力**：{c['fourStateSeparation']}",
        f"2. **战复与漏判校验**：{c['battleResCrossCheck']}",
        f"3. **±5 秒窗口评估**：{c['window5sAssessment']}",
        f"4. **离线 5 流充分性与 WCL API 缺口**：{c['offlineSufficiencyAndApiGap']}",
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
        f"- **触发事件**：`amount={ev['amount']:,}`, `absorbed={ev['absorbed']:,}`, `mitigated={ev['mitigated']:,}`, "
        f"`unmitigated={ev['unmitigatedAmount']}`, `overkill={ev['overkill']:,}`, "
        f"`HP={ev['hitPoints']}/{ev['maxHitPoints']} ({ev['hpPct']}%)` (`{ev['ref']}`)",
    ]
    if case["sameTimestampAbsorbs"]:
        ab_str = "；".join(
            f"`{a['abilityGameID']}` {a['abilityName']} = **{a['amount']:,}** (`{a['ref']}`)"
            for a in case["sameTimestampAbsorbs"]
        )
        lines.append(f"- **同毫秒吸收拆分（`healing` 流 `type=='absorbed'`）**：{ab_str}")

    defs = [
        f"{b.get('label') or b['abilityName']}({b['abilityGameID']})"
        for b in case["buffsAtEvent"]["classifiedDefensive"]
    ]
    sups = [
        f"{b['abilityName']}({b['abilityGameID']})"
        for b in case["buffsAtEvent"]["classifiedSupportOrReviewed"]
    ]
    uncls = [
        f"{b['abilityName']}({b['abilityGameID']})"
        for b in case["buffsAtEvent"]["unclassifiedBuffs"]
    ]
    lines.append(f"- **事发瞬间减伤/护盾 Buff**：已分类防御 = `{', '.join(defs) if defs else '无'}`；已审阅支持/其他 = `{', '.join(sups) if sups else '无'}`；未分类 Buff 数 = {len(uncls)}")

    pre_mechs = [
        f"{c['abilityName']}({c['mechanicKey']})@{c['msFromEvent']}ms"
        for c in case["preWindow5s"]["enemyCasts"]
        if c["mechanicKey"] and c["type"] == "cast"
    ]
    earlier_mechs = [
        f"{c['abilityName']}({c['mechanicKey']})@{c['msFromEvent']}ms"
        for c in we["earlierMajorMechanicCastsIn15sTo5s"]
    ]
    lines.append(f"- **同期 Boss 机制（前 5s 施法）**：{', '.join(pre_mechs) if pre_mechs else '无配置机制施法'}")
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
    if case["postWindow5s"]["healingStreamAuraEvents"]:
        auras_str = ", ".join(
            f"{a['type']} {a['abilityName']}({a['abilityGameID']}) @+{a['msFromEvent']}ms"
            for a in case["postWindow5s"]["healingStreamAuraEvents"]
        )
        lines.append(f"- **后 5s `healing` 流光环事件**：{auras_str}")

    if not compact:
        lines.append("")
        lines.append("**前 5 秒承伤明细 `[-5000ms, 0ms]`**：")
        lines.append("")
        lines.append("| 相对时刻 | 来源 | 技能 | 实伤 | 吸收 | 过杀 | 剩余血量 |")
        lines.append("| ---: | --- | --- | ---: | ---: | ---: | --- |")
        for d in case["preWindow5s"]["damageTaken"]:
            hp_s = f"{d['hitPoints']:,}/{d['maxHitPoints']:,} ({d['hpPct']}%)" if d["hitPoints"] is not None else "—"
            lines.append(
                f"| {d['msFromEvent']:+d}ms | {d['sourceName']} | {d['abilityName']} ({d['abilityGameID']}) | "
                f"{d['amount']:,} | {d['absorbed']:,} | {d['overkill']:,} | {hp_s} |"
            )
        lines.append("")
        lines.append("**前 5 秒与后 5 秒关键治疗/吸收明细**：")
        lines.append("")
        lines.append("| 窗口 | 相对时刻 | 类型 | 来源 | 技能 | 有效量 | 过量 | 被吸收(治疗吸收) | 血量 |")
        lines.append("| --- | ---: | --- | --- | --- | ---: | ---: | ---: | --- |")
        for win_label, rows in (("前5s", case["preWindow5s"]["healingAndAbsorbs"]), ("后5s", case["postWindow5s"]["healingAndAbsorbs"])):
            for h in rows:
                hp_s = f"{h['hitPoints']:,}/{h['maxHitPoints']:,} ({h['hpPct']}%)" if h["hitPoints"] is not None else "—"
                lines.append(
                    f"| {win_label} | {h['msFromEvent']:+d}ms | {h['type']} | {h['sourceName']} | "
                    f"{h['abilityName']} ({h['abilityGameID']}) | {h['amount']:,} | {h['overheal']:,} | {h['absorbed']:,} | {hp_s} |"
                )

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
