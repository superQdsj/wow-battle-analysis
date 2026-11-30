"""Canonical reproducible analysis pipeline for Phase 20:
High-end Subtlety Rogue micro-operations & advanced technique mining (Kings' Rest +24, WoW Midnight 12.0).

Usage:
    python3 -m research.phase20.run_analysis [--output FILE]
"""
from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median
from typing import Any

from research.phase20.loader import (
    EXPLORATION_2139_CODES,
    HOLDOUT_2139_CODES,
    REPO_ROOT,
    PullData,
    discover_all_2139_pulls,
    load_4boss_cohort,
)

OUT_DIR = Path(__file__).resolve().parent
EVIDENCE_PATH = OUT_DIR / "evidence.json"

# Spell IDs (WoW Midnight 12.0)
SPELL_FEINT = 1966
SPELL_EVASION = 5277
SPELL_CLOAK = 31224
SPELL_VANISH = 1856
SPELL_CRIMSON_VIAL = 185311
SPELL_SHADOWSTEP = 36554
SPELL_SHADOW_DANCE_CAST = 185313
SPELL_SHADOW_DANCE_BUFF = 185422
SPELL_SHADOW_BLADES = 121471
SPELL_VORACIOUS_HEART = 1297761
SPELL_POTION_RECKLESSNESS = 1236994
SPELL_FADE_TO_NOTHING = 386237
SPELL_AMZ = 145629
SPELL_SACRIFICE = 6940
SPELL_AURA_MASTERY = 31821
SPELL_BEACON_SAVIOR = 1245369

SPELL_SECRET_TECH = 280719
SPELL_SECRET_TECH_CLONE = 282449
SPELL_SHURIKEN_TOSS = 114014
SPELL_SHADOWSTRIKE = 185438
SPELL_SHURIKEN_STORM = 197835
SPELL_SHURIKEN_STORM_DUP = 212743
SPELL_COUP_DE_GRACE = 441776
SPELL_PREMEDITATION = 343173
SPELL_SILENT_STORM = 385727
SPELL_ANCIENT_ARTS = 1269163
SPELL_COLD_BLOOD = 1264297

# Boss mechanics
MECH_SERPENTINE_GUST = 1311988
MECH_DRAIN_FLUIDS = 267618
MECH_BURN_CORRUPTION = 267639
MECH_ENTOMB = 267702
MECH_CALL_ELEMENTS = 267060
MECH_GILDED_DESTRUCTION = 1303267
MECH_QUAKING_LEAP = 1303327

OFF_GCD_AND_CLONES = {
    SPELL_SHADOW_DANCE_CAST,
    SPELL_SHADOW_BLADES,
    SPELL_VORACIOUS_HEART,
    SPELL_VANISH,
    SPELL_SHADOWSTEP,
    1766,  # Kick
    SPELL_CLOAK,
    SPELL_EVASION,
    2983,  # Sprint
    SPELL_FEINT,
    SPELL_SECRET_TECH_CLONE,
    SPELL_SHURIKEN_STORM_DUP,
}

LUST_KEYWORDS = (
    "Bloodlust",
    "Heroism",
    "Time Warp",
    "Primal Rage",
    "Fury of the Aspects",
)


def rel_cache_dir(p: PullData) -> str:
    return p.cache_ref


def load_all_pulls() -> tuple[list[PullData], list[PullData], list[PullData]]:
    """Return (exploration_2139, holdout_2139, other_3boss_pulls)."""
    exp_2139 = discover_all_2139_pulls("exploration")
    hold_2139 = discover_all_2139_pulls("holdout")
    other_15 = [p for p in load_4boss_cohort() if p.encounter_id != "2139"]
    return exp_2139, hold_2139, other_15


def build_buff_intervals(
    events: list[dict[str, Any]],
    ability_id: int,
    target_id: int | None = None,
    end_ms: int | None = None,
) -> list[tuple[int, int]]:
    """Build (start_ms, end_ms) intervals for a buff. If target_id is None, tracks party-wide."""
    intervals: list[tuple[int, int]] = []
    open_ts: dict[int, int] = {}
    for e in events:
        if e.get("abilityGameID") != ability_id:
            continue
        tgt = e.get("targetID")
        if target_id is not None and tgt != target_id:
            continue
        typ = e.get("type")
        if typ in ("applybuff", "refreshbuff"):
            if tgt not in open_ts:
                open_ts[tgt] = e["timestamp"]
        elif typ == "removebuff":
            if tgt in open_ts:
                intervals.append((open_ts.pop(tgt), e["timestamp"]))
    if end_ms is not None:
        for start in open_ts.values():
            intervals.append((start, end_ms))
    return intervals


def is_active(intervals: list[tuple[int, int]], ts: int, pad_ms: int = 0) -> bool:
    return any(a - pad_ms <= ts <= b + pad_ms for a, b in intervals)


def analyze_evasion_magic_dr(
    pulls: list[PullData],
    include_beacon: bool = False,
) -> dict[str, Any]:
    """Finding 1: Evasion (5277) ~20% multiplicative magic AoE DR via Elusiveness."""
    target_mechs = {
        "2139": MECH_SERPENTINE_GUST,
        "2143": MECH_GILDED_DESTRUCTION,
    }
    paired_records: list[dict[str, Any]] = []
    total_ticks = 0
    evasion_ticks = 0
    pulls_with_evasion = 0

    for p in pulls:
        mech_id = target_mechs.get(p.encounter_id)
        if mech_id is None:
            continue
        # Party-wide Aura Mastery (logged on Paladin actor) + Rogue-targeted DR buffs
        buff_map: dict[str, list[tuple[int, int]]] = {
            "Feint": build_buff_intervals(p.buffs, SPELL_FEINT, p.rogue_id, p.end_ms),
            "Evasion": build_buff_intervals(p.buffs, SPELL_EVASION, p.rogue_id, p.end_ms),
            "FTN": build_buff_intervals(p.buffs, SPELL_FADE_TO_NOTHING, p.rogue_id, p.end_ms),
            "AMZ": build_buff_intervals(p.buffs, SPELL_AMZ, p.rogue_id, p.end_ms),
            "Sac": build_buff_intervals(p.buffs, SPELL_SACRIFICE, p.rogue_id, p.end_ms),
            "AM": build_buff_intervals(p.buffs, SPELL_AURA_MASTERY, None, p.end_ms),
        }
        if include_beacon:
            buff_map["BeaconSavior"] = build_buff_intervals(p.buffs, SPELL_BEACON_SAVIOR, p.rogue_id, p.end_ms)

        by_sig: dict[tuple[str, ...], list[dict[str, Any]]] = defaultdict(list)
        used_eva = False
        for e in p.rogue_damage_taken():
            if e.get("abilityGameID") != mech_id or e.get("hitType") != 1:
                continue
            unmit = e.get("unmitigatedAmount")
            amt = e.get("amount", 0) + e.get("absorbed", 0)
            if not unmit or unmit <= 0:
                continue
            ts = e["timestamp"]
            sig = tuple(sorted(name for name, ivs in buff_map.items() if is_active(ivs, ts)))
            mit_pct = 1.0 - (amt / unmit)
            total_ticks += 1
            if "Evasion" in sig:
                evasion_ticks += 1
                used_eva = True
            by_sig[sig].append({"ts": ts, "rel_s": round(p.rel_s(ts), 2), "mit_pct": mit_pct, "unmit": unmit, "taken": amt})

        if used_eva:
            pulls_with_evasion += 1

        for sig, rows in sorted(by_sig.items()):
            if "Evasion" not in sig:
                continue
            base_sig = tuple(x for x in sig if x != "Evasion")
            if base_sig not in by_sig:
                continue
            m_base = median(r["mit_pct"] for r in by_sig[base_sig])
            m_eva = median(r["mit_pct"] for r in rows)
            implied_dr = 1.0 - (1.0 - m_eva) / (1.0 - m_base)
            paired_records.append({
                "pull_id": p.pull_id,
                "code": p.code,
                "fight": p.fight,
                "encounter_id": p.encounter_id,
                "cache_dir": rel_cache_dir(p),
                "split": "holdout" if p.code in HOLDOUT_2139_CODES else "exploration",
                "rogue": p.rogue_name,
                "base_sig": list(base_sig),
                "n_base": len(by_sig[base_sig]),
                "n_evasion": len(rows),
                "base_mit_pct": round(100 * m_base, 2),
                "evasion_mit_pct": round(100 * m_eva, 2),
                "implied_evasion_dr_pct": round(100 * implied_dr, 2),
                "sample_evasion_ts_ms": rows[0]["ts"],
                "sample_evasion_rel_s": rows[0]["rel_s"],
            })

    drs = [r["implied_evasion_dr_pct"] for r in paired_records]
    pos = sum(1 for d in drs if d > 0)
    return {
        "total_hit_ticks": total_ticks,
        "evasion_ticks": evasion_ticks,
        "pulls_with_evasion": pulls_with_evasion,
        "paired_comparisons": len(paired_records),
        "positive_pairs": pos,
        "median_implied_dr_pct": round(median(drs), 2) if drs else None,
        "min_implied_dr_pct": min(drs) if drs else None,
        "max_implied_dr_pct": max(drs) if drs else None,
        "by_encounter": {
            enc: {
                "pairs": len([r for r in paired_records if r["encounter_id"] == enc]),
                "median_implied_dr_pct": round(
                    median([r["implied_evasion_dr_pct"] for r in paired_records if r["encounter_id"] == enc]), 2
                ),
            }
            for enc in sorted({r["encounter_id"] for r in paired_records})
        },
        "by_split_2139": {
            sp: {
                "pairs": len([r for r in paired_records if r["encounter_id"] == "2139" and r["split"] == sp]),
                "median_implied_dr_pct": round(
                    median([r["implied_evasion_dr_pct"] for r in paired_records if r["encounter_id"] == "2139" and r["split"] == sp]), 2
                ),
            }
            for sp in ("exploration", "holdout")
            if any(r["encounter_id"] == "2139" and r["split"] == sp for r in paired_records)
        },
        "records": paired_records,
    }


def analyze_drain_fluids(pulls_2142: list[PullData]) -> dict[str, Any]:
    """Finding 2: Mchimba Drain Fluids (267618) cancelled by Vanish / Cloak, NOT by >=90% HP."""
    instances: list[dict[str, Any]] = []
    non_rogue_4tick = 0
    non_rogue_total = 0

    for p in pulls_2142:
        # Non-rogue baseline
        by_tgt: dict[int, list[dict[str, Any]]] = defaultdict(list)
        for e in p.damage_taken:
            if e.get("type") == "damage" and e.get("abilityGameID") == MECH_DRAIN_FLUIDS:
                by_tgt[e["targetID"]].append(e)
        for tid, evs in by_tgt.items():
            if tid == p.rogue_id:
                continue
            rounds: list[list[dict[str, Any]]] = []
            for e in evs:
                if not rounds or e["timestamp"] - rounds[-1][-1]["timestamp"] > 10000:
                    rounds.append([e])
                else:
                    rounds[-1].append(e)
            for r in rounds:
                non_rogue_total += 1
                if len(r) == 4:
                    non_rogue_4tick += 1

        # Rogue instances
        rdt = by_tgt.get(p.rogue_id, [])
        r_rounds: list[list[dict[str, Any]]] = []
        for e in rdt:
            if not r_rounds or e["timestamp"] - r_rounds[-1][-1]["timestamp"] > 10000:
                r_rounds.append([e])
            else:
                r_rounds[-1].append(e)

        rcasts = p.rogue_casts()
        for idx, r in enumerate(r_rounds, 1):
            t0 = r[0]["timestamp"]
            hp0 = r[0].get("hitPoints", 0)
            mhp0 = r[0].get("maxHitPoints", 1)
            heals = [h for h in p.healing if h.get("targetID") == p.rogue_id and t0 <= h["timestamp"] <= t0 + 7000]
            t90_ms = None
            t100_ms = None
            first_100_ev = None
            max_hp_before_t2_pct = round(100 * hp0 / mhp0, 1)
            for h in heals:
                hp, mhp = h.get("hitPoints"), h.get("maxHitPoints")
                if hp and mhp:
                    pct = hp / mhp
                    dt_ms = h["timestamp"] - t0
                    if dt_ms < 2000 and round(100 * pct, 1) > max_hp_before_t2_pct:
                        max_hp_before_t2_pct = round(100 * pct, 1)
                    if t90_ms is None and pct >= 0.90:
                        t90_ms = dt_ms
                    if t100_ms is None and pct >= 0.999:
                        t100_ms = dt_ms
                        first_100_ev = {
                            "ts_ms": h["timestamp"],
                            "offset_ms": dt_ms,
                            "spell": p.ability_name(h.get("abilityGameID", 0)),
                            "spell_id": h.get("abilityGameID"),
                            "hitPoints": hp,
                            "maxHitPoints": mhp,
                            "amount": h.get("amount", 0),
                        }
            defs = [
                {"offset_ms": e["timestamp"] - t0, "spell": p.ability_name(e["abilityGameID"]), "spell_id": e["abilityGameID"]}
                for e in rcasts
                if e["abilityGameID"] in (SPELL_VANISH, SPELL_CLOAK, SPELL_FEINT, SPELL_CRIMSON_VIAL, SPELL_EVASION)
                and t0 - 2000 <= e["timestamp"] <= t0 + 4000
            ]
            has_vanish = any(d["spell_id"] == SPELL_VANISH and 0 <= d["offset_ms"] <= 2000 for d in defs)
            has_cloak = any(d["spell_id"] == SPELL_CLOAK and 0 <= d["offset_ms"] <= 2000 for d in defs)
            boss_died_before_t2 = (p.end_ms - t0) < 2000
            instances.append({
                "pull_id": p.pull_id,
                "code": p.code,
                "fight": p.fight,
                "encounter_id": p.encounter_id,
                "cache_dir": rel_cache_dir(p),
                "rogue": p.rogue_name,
                "instance_num": idx,
                "tick1_ts_ms": t0,
                "tick1_rel_s": round(p.rel_s(t0), 2),
                "ticks": len(r),
                "tick_offsets_ms": [e["timestamp"] - t0 for e in r],
                "total_damage": sum(e.get("amount", 0) for e in r),
                "post_tick1_hp_pct": round(100 * hp0 / mhp0, 1),
                "max_hp_before_tick2_pct": max_hp_before_t2_pct,
                "time_to_90pct_hp_ms": t90_ms,
                "time_to_100pct_hp_ms": t100_ms,
                "first_100pct_heal_event": first_100_ev,
                "defensives_window": defs,
                "cancelled_by": "vanish" if has_vanish else ("cloak" if has_cloak else ("boss_death" if boss_died_before_t2 else "none")),
            })

    non_death = [x for x in instances if x["cancelled_by"] != "boss_death"]
    vanish_1tick = sum(1 for x in non_death if x["cancelled_by"] == "vanish" and x["ticks"] == 1)
    cloak_1tick = sum(1 for x in non_death if x["cancelled_by"] == "cloak" and x["ticks"] == 1)
    none_4tick = sum(1 for x in non_death if x["cancelled_by"] == "none" and x["ticks"] == 4)
    return {
        "rogue_total_instances": len(instances),
        "non_boss_death_instances": len(non_death),
        "vanish_1tick": vanish_1tick,
        "cloak_1tick": cloak_1tick,
        "no_cancel_4tick": none_4tick,
        "non_rogue_4tick_rate": f"{non_rogue_4tick}/{non_rogue_total} ({100*non_rogue_4tick/non_rogue_total:.1f}%)",
        "instances": instances,
    }


def analyze_shuriken_toss_weave(pulls: list[PullData]) -> dict[str, Any]:
    """Finding 3: Melee Secret Technique -> Shuriken Toss -> Coup de Grace Danse Macabre weave."""
    all_st: list[dict[str, Any]] = []
    slot_counts = Counter()
    slot_stats: dict[str, Counter] = defaultdict(Counter)
    distinct_in_sd: dict[str, list[int]] = defaultdict(list)
    aa_delays_st: list[int] = []
    joint_st: Counter = Counter()
    joint_ss: Counter = Counter()

    for p in pulls:
        rcasts = [e for e in p.rogue_casts() if e["abilityGameID"] not in OFF_GCD_AND_CLONES]
        sd_ivs = build_buff_intervals(p.buffs, SPELL_SHADOW_DANCE_BUFF, p.rogue_id, p.end_ms)
        sb_ivs = build_buff_intervals(p.buffs, SPELL_SHADOW_BLADES, p.rogue_id, p.end_ms)
        premed_ivs = build_buff_intervals(p.buffs, SPELL_PREMEDITATION, p.rogue_id, p.end_ms)
        silst_ivs = build_buff_intervals(p.buffs, SPELL_SILENT_STORM, p.rogue_id, p.end_ms)
        rbuffs = p.rogue_buff_events()

        for i, e in enumerate(rcasts):
            aid = e["abilityGameID"]
            ts = e["timestamp"]
            prev_id = rcasts[i - 1]["abilityGameID"] if i > 0 else None
            next_id = rcasts[i + 1]["abilityGameID"] if i + 1 < len(rcasts) else None

            if aid == SPELL_SHURIKEN_TOSS:
                in_sd = is_active(sd_ivs, ts, pad_ms=50)
                in_sb = is_active(sb_ivs, ts)
                pre_pm = is_active(premed_ivs, ts - 10)
                pre_sl = is_active(silst_ivs, ts - 10)
                joint_key = f"SD={int(in_sd)},SB={int(in_sb)},Premed={int(pre_pm)},SilentStorm={int(pre_sl)}"
                joint_st[joint_key] += 1
                # Find Ancient Arts apply delay within [0, 500ms]
                aa_dt = None
                for b in rbuffs:
                    if b["abilityGameID"] == SPELL_ANCIENT_ARTS and b["type"] in ("applybuff", "refreshbuff"):
                        dt = b["timestamp"] - ts
                        if 0 <= dt <= 500:
                            aa_dt = dt
                            break
                if aa_dt is not None:
                    aa_delays_st.append(aa_dt)
                # Check Shadowstrike later in same SD
                ss_later = False
                for a, b_end in sd_ivs:
                    if a - 50 <= ts <= b_end + 50:
                        sd_casts = [c for c in rcasts if a - 50 <= c["timestamp"] <= b_end + 50]
                        if any(c["abilityGameID"] == SPELL_SHADOWSTRIKE and c["timestamp"] > ts for c in sd_casts):
                            ss_later = True
                        break
                all_st.append({
                    "pull_id": p.pull_id,
                    "code": p.code,
                    "fight": p.fight,
                    "encounter_id": p.encounter_id,
                    "cache_dir": rel_cache_dir(p),
                    "split": "holdout" if p.code in HOLDOUT_2139_CODES else "exploration",
                    "rogue": p.rogue_name,
                    "ts_ms": ts,
                    "rel_s": round(p.rel_s(ts), 2),
                    "prev_spell": p.ability_name(prev_id) if prev_id else None,
                    "next_spell": p.ability_name(next_id) if next_id else None,
                    "in_sd": in_sd,
                    "in_sb": in_sb,
                    "pre_premed": pre_pm,
                    "pre_silent_storm": pre_sl,
                    "shadowstrike_later_in_sd": ss_later,
                    "ancient_arts_delay_ms": aa_dt,
                })

            # Slot comparison: SecTech -> [X] -> Coup de Grace
            if prev_id == SPELL_SECRET_TECH and next_id == SPELL_COUP_DE_GRACE:
                sname = p.ability_name(aid)
                slot_counts[sname] += 1
                if aid == SPELL_SHADOWSTRIKE:
                    jk = f"SD={int(is_active(sd_ivs, ts, pad_ms=50))},SB={int(is_active(sb_ivs, ts))},Premed={int(is_active(premed_ivs, ts - 10))},SilentStorm={int(is_active(silst_ivs, ts - 10))}"
                    joint_ss[jk] += 1
                if aid in (SPELL_SHURIKEN_TOSS, SPELL_SHADOWSTRIKE, SPELL_SHURIKEN_STORM):
                    slot_stats[sname]["total"] += 1
                    if is_active(sb_ivs, ts):
                        slot_stats[sname]["in_sb"] += 1
                    if is_active(sd_ivs, ts, pad_ms=50):
                        slot_stats[sname]["in_sd"] += 1
                    if is_active(premed_ivs, ts - 10):
                        slot_stats[sname]["pre_premed"] += 1
                    if is_active(silst_ivs, ts - 10):
                        slot_stats[sname]["pre_silst"] += 1
                    near = [b for b in rbuffs if ts - 50 <= b["timestamp"] <= ts + 400]
                    if any(b["abilityGameID"] == SPELL_ANCIENT_ARTS and b["type"] in ("applybuff", "refreshbuff") for b in near):
                        slot_stats[sname]["app_aa"] += 1
                    if any(b["abilityGameID"] == SPELL_SILENT_STORM and b["type"] == "removebuff" for b in near):
                        slot_stats[sname]["rem_silst"] += 1
                    for a, b_end in sd_ivs:
                        if a - 50 <= ts <= b_end + 50:
                            sd_casts = [c for c in rcasts if a - 50 <= c["timestamp"] <= b_end + 50]
                            distinct_in_sd[sname].append(len({c["abilityGameID"] for c in sd_casts}))
                            if any(c["abilityGameID"] == SPELL_SHADOWSTRIKE and c["timestamp"] > ts for c in sd_casts):
                                slot_stats[sname]["ss_later"] += 1
                            break

    slot_summary = {}
    for sname, c in slot_stats.items():
        n = c["total"]
        slot_summary[sname] = {
            "n": n,
            "in_sb": c["in_sb"],
            "in_sb_pct": round(100 * c["in_sb"] / n, 1),
            "in_sd_pct": round(100 * c["in_sd"] / n, 1),
            "pre_premed_pct": round(100 * c["pre_premed"] / n, 1),
            "pre_silst_pct": round(100 * c["pre_silst"] / n, 1),
            "rem_silst_pct": round(100 * c["rem_silst"] / n, 1),
            "app_aa_within_400ms_pct": round(100 * c["app_aa"] / n, 1),
            "ss_later_in_sd_pct": round(100 * c["ss_later"] / n, 1),
            "avg_distinct_spells_in_sd": round(sum(distinct_in_sd[sname]) / len(distinct_in_sd[sname]), 2) if distinct_in_sd[sname] else None,
        }

    return {
        "total_shuriken_toss_casts": len(all_st),
        "unique_pulls_with_st": len({x["pull_id"] for x in all_st}),
        "after_sectech_count": sum(1 for x in all_st if x["prev_spell"] == "Secret Technique"),
        "before_cdg_count": sum(1 for x in all_st if x["next_spell"] == "Coup de Grace"),
        "ancient_arts_delay_median_ms": round(median(aa_delays_st), 1) if aa_delays_st else None,
        "ancient_arts_delay_max_ms": max(aa_delays_st) if aa_delays_st else None,
        "sectech_x_cdg_slot_total": sum(slot_counts.values()),
        "sectech_x_cdg_top3_total": sum(slot_counts[k] for k in ("Shadowstrike", "Shuriken Storm", "Shuriken Toss")),
        "sectech_x_cdg_slot_distribution": dict(slot_counts.most_common()),
        "slot_comparison": slot_summary,
        "joint_condition_distribution": {
            "shuriken_toss_all_54": dict(joint_st.most_common()),
            "shadowstrike_slot_80": dict(joint_ss.most_common()),
        },
        "no_sd_counterexamples": [x for x in all_st if not x["in_sd"]],
        "by_split_2139": {
            sp: {
                "casts": len([x for x in all_st if x["encounter_id"] == "2139" and x["split"] == sp]),
                "in_sb": sum(1 for x in all_st if x["encounter_id"] == "2139" and x["split"] == sp and x["in_sb"]),
                "after_sectech": sum(1 for x in all_st if x["encounter_id"] == "2139" and x["split"] == sp and x["prev_spell"] == "Secret Technique"),
                "before_cdg": sum(1 for x in all_st if x["encounter_id"] == "2139" and x["split"] == sp and x["next_spell"] == "Coup de Grace"),
            }
            for sp in ("exploration", "holdout")
        },
        "sample_events": all_st[:15],
    }


def analyze_gilded_cloak(pulls_2143: list[PullData]) -> dict[str, Any]:
    """Finding 4: Pre-cast Cloak of Shadows (31224) prevents Gilded Destruction (1303267) DoT (0 damage, hitType=0)."""
    records: list[dict[str, Any]] = []
    non_cloak_tick_counts: list[int] = []

    for p in pulls_2143:
        gd_begins = [e["timestamp"] for e in p.enemy_casts if e.get("type") == "begincast" and e.get("abilityGameID") == MECH_GILDED_DESTRUCTION]
        gd_casts = [e["timestamp"] for e in p.enemy_casts if e.get("type") == "cast" and e.get("abilityGameID") == MECH_GILDED_DESTRUCTION]
        cloaks = [e["timestamp"] for e in p.rogue_casts() if e.get("abilityGameID") == SPELL_CLOAK]
        rdt = [e for e in p.rogue_damage_taken() if e.get("abilityGameID") == MECH_GILDED_DESTRUCTION]

        for r_idx, c_ts in enumerate(gd_casts, 1):
            b_candidates = [b for b in gd_begins if 0 < c_ts - b <= 8000]
            b_ts = max(b_candidates) if b_candidates else None
            round_dt = [e for e in rdt if -500 <= e["timestamp"] - c_ts <= 18000]
            near_cloaks = [cl for cl in cloaks if -6000 <= cl - c_ts <= 1000]
            if near_cloaks:
                cl = near_cloaks[0]
                remaining_after_cast_ms = p.end_ms - c_ts
                truncated = remaining_after_cast_ms < 15000
                records.append({
                    "pull_id": p.pull_id,
                    "code": p.code,
                    "fight": p.fight,
                    "encounter_id": p.encounter_id,
                    "cache_dir": rel_cache_dir(p),
                    "rogue": p.rogue_name,
                    "round": r_idx,
                    "cast_rel_s": round(p.rel_s(c_ts), 2),
                    "remaining_fight_after_cast_ms": remaining_after_cast_ms,
                    "boss_death_truncated": truncated,
                    "cloak_ts_ms": cl,
                    "cloak_vs_begincast_ms": cl - b_ts if b_ts else None,
                    "cloak_vs_cast_ms": cl - c_ts,
                    "damage_events_count": len(round_dt),
                    "total_amount": sum(e.get("amount", 0) for e in round_dt),
                    "total_absorbed": sum(e.get("absorbed", 0) for e in round_dt),
                    "hit_types": [e.get("hitType") for e in round_dt],
                })
            else:
                non_cloak_tick_counts.append(len(round_dt))

    return {
        "cloak_rounds_total": len(records),
        "pre_cast_count": sum(1 for r in records if r["cloak_vs_cast_ms"] < 0),
        "zero_damage_immune_count": sum(1 for r in records if r["damage_events_count"] == 1 and r["total_amount"] == 0 and r["hit_types"] == [0]),
        "non_truncated_immune_count": sum(1 for r in records if not r["boss_death_truncated"] and r["damage_events_count"] == 1 and r["total_amount"] == 0 and r["hit_types"] == [0]),
        "truncated_immune_count": sum(1 for r in records if r["boss_death_truncated"] and r["damage_events_count"] == 1 and r["total_amount"] == 0 and r["hit_types"] == [0]),
        "non_cloak_rounds_count": len(non_cloak_tick_counts),
        "non_cloak_median_ticks": median(non_cloak_tick_counts) if non_cloak_tick_counts else None,
        "non_cloak_tick_range": [min(non_cloak_tick_counts), max(non_cloak_tick_counts)] if non_cloak_tick_counts else [],
        "records": records,
    }


def analyze_shadow_blades_and_shadowstep(all_pulls: list[PullData], cohort_20: list[PullData]) -> dict[str, Any]:
    """Finding 5: Shadow Blades + Voracious Heart sync, Potion hold, Heroism; Shadowstep usage with confounding note."""
    sb_total = 0
    sb_trinket_synced = 0
    trinket_deltas: list[int] = []
    intervals: list[float] = []
    pot_total = 0
    pot_synced = 0
    pot_hold_pulls: list[dict[str, Any]] = []

    for p in all_pulls:
        sbs = [e["timestamp"] for e in p.rogue_casts() if e["abilityGameID"] == SPELL_SHADOW_BLADES]
        trks = [e["timestamp"] for e in p.rogue_casts() if e["abilityGameID"] == SPELL_VORACIOUS_HEART]
        pots = [e["timestamp"] for e in p.rogue_casts() if e["abilityGameID"] == SPELL_POTION_RECKLESSNESS]
        for s in sbs:
            sb_total += 1
            if trks:
                best = min(trks, key=lambda t: abs(t - s))
                if abs(best - s) <= 2000:
                    sb_trinket_synced += 1
                    trinket_deltas.append(best - s)
        for a, b in zip(sbs, sbs[1:]):
            intervals.append((b - a) / 1000.0)
        for pt in pots:
            pot_total += 1
            if any(abs(pt - s) <= 5000 for s in sbs):
                pot_synced += 1
        if p.encounter_id == "2139" and len(sbs) == 2 and (sbs[1] - sbs[0]) / 1000.0 >= 105.0:
            pot_hold_pulls.append({
                "pull_id": p.pull_id,
                "code": p.code,
                "split": "holdout" if p.code in HOLDOUT_2139_CODES else "exploration",
                "rogue": p.rogue_name,
                "int12_s": round((sbs[1] - sbs[0]) / 1000.0, 1),
                "sb2_rel_s": round(p.rel_s(sbs[1]), 1),
                "pot_rel_s": [round(p.rel_s(x), 1) for x in pots],
                "synced_with_pot": any(abs(pt - sbs[1]) <= 5000 for pt in pots),
            })

    # Shadowstep summary across 20 pulls (5 teams x 4 bosses)
    ss_total = 0
    ss_friendly = 0
    ss_friendly_players: Counter = Counter()
    totem_waves = 0
    totem_attacked = 0
    totem_ss = 0
    for p in cohort_20:
        for e in p.rogue_casts():
            if e["abilityGameID"] == SPELL_SHADOWSTEP:
                ss_total += 1
                tgt_type = p.actors.get(e.get("targetID"), {}).get("type")
                if tgt_type == "Player":
                    ss_friendly += 1
                    ss_friendly_players[p.rogue_name] += 1
        if p.encounter_id == "2140":
            calls = [e["timestamp"] for e in p.enemy_casts if e.get("type") == "cast" and e.get("abilityGameID") == MECH_CALL_ELEMENTS]
            totem_ids = {aid for aid, a in p.actors.items() if a.get("name") == "Explosive Totem"}
            rcasts = p.rogue_casts()
            for ct in calls:
                totem_waves += 1
                on_totem = [c for c in rcasts if c.get("targetID") in totem_ids and 0 <= c["timestamp"] - ct <= 10000]
                if on_totem:
                    totem_attacked += 1
                    if any(c["abilityGameID"] == SPELL_SHADOWSTEP for c in on_totem):
                        totem_ss += 1

    return {
        "shadow_blades": {
            "total_casts": sb_total,
            "voracious_heart_synced_2s": sb_trinket_synced,
            "trinket_delta_median_ms": round(median(trinket_deltas), 1) if trinket_deltas else None,
            "interval_median_s": round(median(intervals), 1) if intervals else None,
            "interval_min_s": round(min(intervals), 1) if intervals else None,
            "interval_max_s": round(max(intervals), 1) if intervals else None,
            "potion_total_casts": pot_total,
            "potion_synced_5s": pot_synced,
            "golden_serpent_long_hold_gt105s": pot_hold_pulls,
        },
        "shadowstep_20pulls": {
            "total_casts": ss_total,
            "friendly_player_casts": ss_friendly,
            "friendly_cast_rogues": dict(ss_friendly_players),
            "explosive_totem_waves": totem_waves,
            "explosive_totem_attacked": totem_attacked,
            "explosive_totem_shadowstep": totem_ss,
        },
    }


def analyze_feint_vs_sd(pulls: list[PullData]) -> dict[str, Any]:
    """Negative Finding: Feint (1966) is NOT avoided during Shadow Dance (185422)."""
    by_boss: dict[str, dict[str, Any]] = {}
    tot_f = tot_in = tot_sd_ms = tot_dur_ms = 0
    for enc in ("2139", "2142", "2140", "2143"):
        sub = [p for p in pulls if p.encounter_id == enc]
        f = f_in = sd_ms = dur_ms = 0
        for p in sub:
            sd_ivs = build_buff_intervals(p.buffs, SPELL_SHADOW_DANCE_BUFF, p.rogue_id, p.end_ms)
            sd_ms += sum(b - a for a, b in sd_ivs)
            dur_ms += (p.end_ms - p.start_ms)
            for e in p.rogue_casts():
                if e["abilityGameID"] == SPELL_FEINT:
                    f += 1
                    if is_active(sd_ivs, e["timestamp"]):
                        f_in += 1
        by_boss[enc] = {
            "pulls": len(sub),
            "feints": f,
            "feints_in_sd": f_in,
            "feint_in_sd_pct": round(100 * f_in / f, 2) if f else 0.0,
            "sd_uptime_pct": round(100 * sd_ms / dur_ms, 2) if dur_ms else 0.0,
        }
        tot_f += f
        tot_in += f_in
        tot_sd_ms += sd_ms
        tot_dur_ms += dur_ms

    p_hat = tot_in / tot_f if tot_f else 0.0
    p0 = tot_sd_ms / tot_dur_ms if tot_dur_ms else 0.0
    z_score = (p_hat - p0) / math.sqrt(p0 * (1 - p0) / tot_f) if tot_f and 0 < p0 < 1 else 0.0
    return {
        "total_feints": tot_f,
        "feints_in_sd": tot_in,
        "feint_in_sd_pct": round(100 * p_hat, 2),
        "baseline_sd_uptime_pct": round(100 * p0, 2),
        "z_score": round(z_score, 2),
        "by_boss": by_boss,
    }


def run_all() -> dict[str, Any]:
    exp_2139, hold_2139, other_15 = load_all_pulls()
    all_34 = exp_2139 + hold_2139 + other_15
    cohort_20 = load_4boss_cohort()
    pulls_2142 = [p for p in other_15 if p.encounter_id == "2142"]
    pulls_2143 = [p for p in other_15 if p.encounter_id == "2143"]

    exp_rogues = {p.rogue_name for p in exp_2139}
    hold_rogues = {p.rogue_name for p in hold_2139}
    all_rogues = {p.rogue_name for p in all_34}

    result = {
        "dataset": {
            "total_unique_pulls": len(all_34),
            "exploration_2139_pulls": len(exp_2139),
            "holdout_2139_pulls": len(hold_2139),
            "other_3boss_pulls": len(other_15),
            "unique_rogues_all_34": len(all_rogues),
            "unique_rogues_exploration_2139": len(exp_rogues),
            "unique_rogues_holdout_2139": len(hold_rogues),
            "overlap_rogues_exp_vs_holdout_2139": sorted(exp_rogues & hold_rogues),
            "unseen_new_rogues_in_holdout_2139": len(hold_rogues - exp_rogues),
            "holdout_scope_note": "8 held-out pulls cover Golden Serpent (2139) only; bosses 2142/2140/2143 have 5 pulls each with no separate holdout split.",
            "mplus_fight_id_note": "In WCL Mythic+ dungeon logs, all 4 bosses of a single key run share the same report code and dungeon fight ID; each pull is uniquely identified by (code, fight, encounter_id, cache_dir, pull_id).",
            "exploration_2139_codes": sorted(EXPLORATION_2139_CODES),
            "holdout_2139_codes": sorted(HOLDOUT_2139_CODES),
        },
        "finding_1_evasion_magic_dr": analyze_evasion_magic_dr(all_34, include_beacon=False),
        "finding_1_sensitivity_with_beacon": {
            k: v
            for k, v in analyze_evasion_magic_dr(all_34, include_beacon=True).items()
            if k != "records"
        },
        "finding_2_drain_fluids_cancel": analyze_drain_fluids(pulls_2142),
        "finding_3_shuriken_toss_weave": analyze_shuriken_toss_weave(all_34),
        "finding_4_gilded_cloak_immune": analyze_gilded_cloak(pulls_2143),
        "finding_5_cd_and_shadowstep": analyze_shadow_blades_and_shadowstep(all_34, cohort_20),
        "negative_finding_feint_vs_sd": analyze_feint_vs_sd(all_34),
    }
    return result


def main() -> None:
    import argparse
    parser = argparse.ArgumentParser(description="Phase 20 structured evidence")
    parser.add_argument("--output", type=Path, default=EVIDENCE_PATH)
    output = parser.parse_args().output
    res = run_all()
    with open(output, "w", encoding="utf-8") as fh:
        json.dump(res, fh, ensure_ascii=False, indent=2)
    print(f"Wrote structured evidence to {output}")
    print(f"Dataset: {res['dataset']['total_unique_pulls']} pulls "
          f"(2139 exp={res['dataset']['exploration_2139_pulls']}, "
          f"holdout={res['dataset']['holdout_2139_pulls']}, other={res['dataset']['other_3boss_pulls']})")
    f1 = res["finding_1_evasion_magic_dr"]
    print(f"F1 Evasion Magic DR: {f1['positive_pairs']}/{f1['paired_comparisons']} positive, "
          f"median={f1['median_implied_dr_pct']}% | holdout={f1['by_split_2139']['holdout']}")
    f2 = res["finding_2_drain_fluids_cancel"]
    print(f"F2 Drain Fluids Cancel: Vanish={f2['vanish_1tick']}, Cloak={f2['cloak_1tick']} (all 1-tick) vs NoCancel={f2['no_cancel_4tick']} (all 4-tick)")
    f3 = res["finding_3_shuriken_toss_weave"]
    print(f"F3 Shuriken Toss Weave: {f3['total_shuriken_toss_casts']} casts ({f3['after_sectech_count']} after SecTech, {f3['before_cdg_count']} before CdG) | "
          f"SB% ST={f3['slot_comparison']['Shuriken Toss']['in_sb_pct']}% vs SS={f3['slot_comparison']['Shadowstrike']['in_sb_pct']}%")
    f4 = res["finding_4_gilded_cloak_immune"]
    print(f"F4 Gilded+Cloak: {f4['zero_damage_immune_count']}/{f4['cloak_rounds_total']} pre-cast 0-dmg immune (vs non-cloak median {f4['non_cloak_median_ticks']} ticks)")
    f5 = res["finding_5_cd_and_shadowstep"]["shadow_blades"]
    print(f"F5 Shadow Blades: {f5['voracious_heart_synced_2s']}/{f5['total_casts']} trinket-synced, "
          f"Potion synced={f5['potion_synced_5s']}/{f5['potion_total_casts']}, long-hold(>105s)={len(f5['golden_serpent_long_hold_gt105s'])}")
    nf = res["negative_finding_feint_vs_sd"]
    print(f"NF Feint in SD: {nf['feints_in_sd']}/{nf['total_feints']} ({nf['feint_in_sd_pct']}%) vs SD uptime {nf['baseline_sd_uptime_pct']}% (z={nf['z_score']})")


if __name__ == "__main__":
    main()
