#!/usr/bin/env python3
"""Minimalist Single-Boss Playbook Card Builder & On-the-Fly Writer Brief Slicer.

Design principles (zero-waste, anti-context-pollution):
1. **1 Boss = 1 compact, self-contained JSON** (`results/playbook/<dungeon>/<id>-<slug>.json`,
   gitignored, typically 4-15 KB) containing ONLY whitelisted fields consumed by:
   - UI Chart 1: Boss rhythm / cycle / multi-phase & background return mechanics (`phases`, `context`)
   - UI Chart 2: Fight-wide pressure waves x personal defensive plan x healer tracks (`waves`, `healerTracks`, `specs`)
   - Writing Skill: On-the-fly ~30-line zero-number semantic brief (`--brief <boss> --spec <spec>`)
2. **No audit/statistical clutter**: raw counts, durations, IQR bounds, pull IDs, and 1-off noise
   stay in `results/boss-*` and `results/defensives-*` and are never propagated here.
3. **No fragmented `.brief.md` files on disk**: `--brief` slices 1 Boss x 1 Spec on demand to stdout.

CLI usage:
- `python3 prototype/build_playbook_cards.py`                        # build all 11 Boss JSON cards
- `python3 prototype/build_playbook_cards.py --brief 2139 --spec 武器战`  # ~30-line writer brief
- `python3 prototype/build_playbook_cards.py --brief 2140 --spec 奶骑`    # healer-perspective brief
- `python3 prototype/build_playbook_cards.py --list-specs 2139`      # list available specs for Boss
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "prototype") not in sys.path:
    sys.path.insert(0, str(ROOT / "prototype"))

import tech_radar  # noqa: E402
from battle_analysis import paths  # noqa: E402

PLAYBOOK_DIR = ROOT / "results" / "playbook"
RADAR_JSON = ROOT / "results" / "tech-radar" / "tech-radar-11bosses.json"

BOSS_META: list[dict[str, Any]] = [
    {"encounterId": 2139, "dungeonSlug": "kings-rest", "bossSlug": "golden-serpent", "bossDir": "results/boss-2139"},
    {"encounterId": 2142, "dungeonSlug": "kings-rest", "bossSlug": "mchimba", "bossDir": "results/boss-2142"},
    {"encounterId": 2140, "dungeonSlug": "kings-rest", "bossSlug": "council-of-tribes", "bossDir": "results/boss-2140"},
    {"encounterId": 2143, "dungeonSlug": "kings-rest", "bossSlug": "king-dazar", "bossDir": "results/boss-2143"},
    {"encounterId": 2609, "dungeonSlug": "ruby-life-pools", "bossSlug": "melidrussa", "bossDir": "results/boss-2609"},
    {"encounterId": 2606, "dungeonSlug": "ruby-life-pools", "bossSlug": "kokia-blazehoof", "bossDir": "results/boss-2606"},
    {"encounterId": 2623, "dungeonSlug": "ruby-life-pools", "bossSlug": "kyrakka-erkhart", "bossDir": "results/boss-2623"},
    {"encounterId": 2124, "dungeonSlug": "temple-of-sethraliss", "bossSlug": "adderis-aspix", "bossDir": "results/boss-2124"},
    {"encounterId": 2125, "dungeonSlug": "temple-of-sethraliss", "bossSlug": "merektha", "bossDir": "results/boss-2125"},
    {"encounterId": 2126, "dungeonSlug": "temple-of-sethraliss", "bossSlug": "galvazzt", "bossDir": "results/boss-2126"},
    {"encounterId": 2127, "dungeonSlug": "temple-of-sethraliss", "bossSlug": "avatar-of-sethraliss", "bossDir": "results/boss-2127"},
]

# Official zhCN fallback for Midnight S2 trinkets/potions still listed in English in defensive-skills.json
SKILL_ZH_OVERRIDE: dict[str, str] = {
    "soulcoiler_ritual_vessel": "盘魂者仪式容器",
    "unstable_felheart_crystal": "动荡的邪心水晶",
    "preternatural_antivenom": "超自然抗毒剂",
    "liquid_luster": "液态光泽",
}

# Known co-pulled trash NPC Chinese names (verified from Wowhead zhCN)
TRASH_NPC_ZH: dict[int, str] = {
    133935: "活化守卫",
    135167: "影裔勇士",
    135192: "影裔巫医",
    135231: "幽灵狂战士",
    135239: "幽灵巫医",
    187969: "拜荒地缚者",
    188011: "拜荒塑地者",
    188067: "拜荒寒冰法师",
    190206: "拜荒烈焰舞者",
    190207: "拜荒燃烬织法者",
    134600: "无信弓箭手",
    134602: "无信潜行者",
    134616: "无信狂热者",
    134990: "充能沙尘恶魔",
    134991: "无信骑兵",
}

# Ability categories that are non-survival noise for the DPS/Healer wave chart (still kept in cycleSlots!)
NON_SURVIVAL_CATEGORIES = {
    "tank_buster",
    "tank_buster_bleed",
    "tank_vulnerability_debuff",
    "add_summon",
    "add",
    "fail_buff",
    "fail_ritual",
    "player_interaction",
    "passive_link",
    "energy_gain",
    "self_buff",
    "conditional_buff",
    "phase_transition",
    "avoid_frontal",
    "avoid_projectile",
    "projectile",
    "frontal",
}

# Group-wide damage/soak categories (factual mechanic types from knowledge/boss-abilities.json)
GROUP_MECHANIC_CATEGORIES = {
    "group_aoe",
    "group_aoe_dot",
    "group_aoe_summon",
    "group_soak",
    "group_chain",
}


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def spell_ref(spells: dict[str, dict[str, Any]], sid: int | None, fallback: str = "") -> str:
    if sid is None:
        return fallback
    info = spells.get(str(sid))
    nm = info["nameZh"] if info else (fallback or str(sid))
    return f"{nm} (spell:{sid})"


def ensure_radar_data() -> dict[str, Any]:
    if not RADAR_JSON.exists():
        tech_radar.OUT_DIR.mkdir(parents=True, exist_ok=True)
        res = tech_radar.scan_all_bosses()
        RADAR_JSON.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return res
    return load_json(RADAR_JSON)


def extract_cycle_slots(
    cycle_obj: dict[str, Any] | None,
    ab_kb: dict[str, Any],
    register_spell: Any,
) -> tuple[int | None, list[dict[str, Any]]]:
    if not cycle_obj or not cycle_obj.get("periodMs"):
        return None, []
    period_s = round(cycle_obj["periodMs"]["median"] / 1000.0)
    slots_out = []
    for sl in cycle_obj.get("slots", []):
        ab_k = sl["abilityKey"]
        ab_info = ab_kb.get(ab_k, {})
        sid = ab_info.get("primarySpellId")
        if sid is None:
            ids = ab_info.get("anchorSpellIds") or ab_info.get("spellIds") or []
            sid = ids[0] if ids else None
        if sid is not None:
            register_spell(sid, ab_info.get("nameZh") or sl.get("abilityName", ab_k), ab_info.get("icon"))
        off_ms = sl.get("offsetInCycleMs", {})
        off_s = round(off_ms["median"] / 1000.0) if isinstance(off_ms, dict) and "median" in off_ms else 0
        slots_out.append(
            {
                "spellId": sid,
                "offsetS": off_s,
                "category": ab_info.get("category", "other"),
            }
        )
    return period_s, slots_out


def build_all_cards() -> list[tuple[Path, dict[str, Any]]]:
    kb_encounters = load_json(ROOT / "knowledge" / "boss-abilities.json")["encounters"]
    def_skills_list = load_json(ROOT / "knowledge" / "defensive-skills.json")["skills"]
    def_skills_kb = {s["key"]: s for s in def_skills_list}
    def_skill_sid = {k: tech_radar.primary_skill_spell_id(s) for k, s in def_skills_kb.items()}
    def_skill_zh = {
        k: SKILL_ZH_OVERRIDE.get(k) or s.get("nameZh") or s.get("name") or k
        for k, s in def_skills_kb.items()
    }
    def_skill_cat = {k: s.get("category", "") for k, s in def_skills_kb.items()}
    def_skill_subcat = {k: s.get("subCategory", "") for k, s in def_skills_kb.items()}

    def_summary = load_json(ROOT / "results" / "defensives" / "summary.json")
    def_enc_map = {e["encounterId"]: e for e in def_summary["encounters"]}

    def_events_all = load_json(ROOT / "results" / "defensives" / "events.json")["events"]
    actor_spec_by_pull: dict[str, dict[int, str]] = defaultdict(dict)
    for e in def_events_all:
        c = e["caster"]
        actor_spec_by_pull[e["pullId"]][c["id"]] = f"{c['class']}:{c['spec']}"
        for r in e.get("recipients") or []:
            if r.get("id") and r.get("class") and r.get("spec"):
                actor_spec_by_pull[e["pullId"]][r["id"]] = f"{r['class']}:{r['spec']}"

    radar_data = ensure_radar_data()
    radar_by_enc = {b["encounterId"]: b for b in radar_data["bosses"]}

    results: list[tuple[Path, dict[str, Any]]] = []

    for meta in BOSS_META:
        enc_id = meta["encounterId"]
        enc_kb = kb_encounters[str(enc_id)]
        ab_kb = enc_kb.get("abilities", {})
        trash_kb = enc_kb.get("knownTrashAbilities", {})
        cycles_doc = load_json(ROOT / meta["bossDir"] / "cycles.json")
        timelines_doc = load_json(ROOT / meta["bossDir"] / "timelines.json")
        def_enc = def_enc_map.get(enc_id, {"specProfiles": []})
        radar_boss = radar_by_enc.get(enc_id, {})

        pulls = timelines_doc["pulls"]
        total_pulls = len(pulls)
        typical_dur_s = round(median([p["durationMs"] / 1000.0 for p in pulls])) if pulls else 0

        # Local spell dictionary (only spells actually referenced in this Boss card)
        spells: dict[str, dict[str, Any]] = {}

        def register_spell(sid: int | None, name_zh: str, icon: str | None = None) -> None:
            if sid is None:
                return
            k = str(sid)
            if k not in spells:
                entry: dict[str, Any] = {"nameZh": name_zh}
                if icon:
                    entry["icon"] = icon
                spells[k] = entry
            elif icon and "icon" not in spells[k]:
                spells[k]["icon"] = icon

        def ab_meta(ab_k: str) -> tuple[int | None, str, str | None, str]:
            info = ab_kb.get(ab_k)
            if info:
                sid = info.get("primarySpellId")
                if sid is None:
                    ids = info.get("anchorSpellIds") or info.get("spellIds") or []
                    sid = ids[0] if ids else None
                nm = info.get("nameZh") or info.get("canonicalName", ab_k)
                ic = info.get("icon")
                cat = info.get("category", "other")
                register_spell(sid, nm, ic)
                return sid, nm, ic, cat
            return None, ab_k, None, "other"

        # 1. Phases & single-cycle rhythm (for UI Chart 1)
        phases_out = []
        for idx, ph in enumerate(cycles_doc.get("phases", []), 1):
            cycle_s, cycle_slots = extract_cycle_slots(ph.get("detectedCycle"), ab_kb, register_spell)
            bg_s, bg_slots = extract_cycle_slots(ph.get("backgroundCycle"), ab_kb, register_spell)
            # If no periodic cycle detected, summarize the phase's key abilities from abilityIntervals
            key_abilities = []
            if not cycle_slots:
                for iv in ph.get("abilityIntervals", []):
                    ab_k = iv.get("abilityKey")
                    if not ab_k or ab_k not in ab_kb:
                        continue
                    sid, _nm, _ic, cat = ab_meta(ab_k)
                    if sid is None or cat in ("fail_buff", "passive_link", "player_interaction"):
                        continue
                    med_ms = (iv.get("intervalMs") or {}).get("median")
                    key_abilities.append(
                        {
                            "spellId": sid,
                            "intervalS": round(med_ms / 1000.0) if med_ms else None,
                            "category": cat,
                        }
                    )
            ph_entry: dict[str, Any] = {
                "phase": idx,
            }
            if cycle_s is not None:
                ph_entry["cycleS"] = cycle_s
                ph_entry["cycleSlots"] = cycle_slots
            elif key_abilities:
                ph_entry["keyAbilities"] = key_abilities
            if bg_s is not None and bg_slots:
                ph_entry["backgroundCycleS"] = bg_s
                ph_entry["backgroundSlots"] = bg_slots
            phases_out.append(ph_entry)

        # 2. Context: co-pulled trash & interrupts (the 2 signals missing from tech_radar)
        trash_by_npc: dict[int, dict[str, Any]] = {}
        trash_pull_ids: dict[int, set[str]] = defaultdict(set)
        trash_windows: dict[int, list[float]] = defaultdict(list)
        trash_spell_lookup = {tr["name"].casefold(): (int(sid_s), tr) for sid_s, tr in trash_kb.items()}

        int_counts: dict[tuple[int, str], Counter[str]] = defaultdict(Counter)
        int_intervals: dict[tuple[int, str], list[float]] = defaultdict(list)
        ab_cast_totals: Counter[tuple[int, str]] = Counter()

        for p in pulls:
            pid = p["pullId"]
            md = load_json(paths.resolve(p["rawDir"]) / "master-data.json")
            actors = {a["id"]: a for a in md["data"]["reportData"]["report"]["masterData"]["actors"]}
            prev_int_off: dict[tuple[int, str], float] = {}
            for o in p.get("occurrences", []):
                ph_idx = o.get("phaseIndex") or 1
                ab_k = o["canonicalKey"]
                if o.get("sourceClass") != "co_pulled_trash" and o.get("status") in ("interrupted", "completed"):
                    ab_cast_totals[(ph_idx, ab_k)] += 1
                if o.get("status") == "interrupted":
                    off_s = o["offsetMs"] / 1000.0
                    if (ph_idx, ab_k) in prev_int_off:
                        gap = off_s - prev_int_off[(ph_idx, ab_k)]
                        if 5.0 <= gap <= 90.0:
                            int_intervals[(ph_idx, ab_k)].append(gap)
                    prev_int_off[(ph_idx, ab_k)] = off_s
                    for ev in o.get("events", []):
                        if ev.get("type") == "interrupt":
                            aid = ev.get("sourceID")
                            sp = actor_spec_by_pull[pid].get(aid)
                            if not sp:
                                st = actors.get(aid, {}).get("subType", "")
                                sp = st if st else None
                            if sp:
                                int_counts[(ph_idx, ab_k)][sp] += 1
                elif o.get("sourceClass") == "co_pulled_trash":
                    npc_id = o.get("sourceNpcGameId")
                    if not npc_id:
                        continue
                    trash_pull_ids[npc_id].add(pid)
                    trash_windows[npc_id].append(o["offsetMs"] / 1000.0)
                    ent = trash_by_npc.setdefault(npc_id, {"spellIds": set()})
                    raw_nm = (o.get("canonicalName") or "").casefold()
                    if raw_nm in trash_spell_lookup:
                        tsid, tr_info = trash_spell_lookup[raw_nm]
                        ent["spellIds"].add(tsid)
                        register_spell(tsid, tr_info.get("nameZh") or tr_info["name"], tr_info.get("icon"))
                    elif o.get("anchorSpellId"):
                        tsid = int(o["anchorSpellId"])
                        tr_info = trash_kb.get(str(tsid))
                        if tr_info:
                            ent["spellIds"].add(tsid)
                            register_spell(tsid, tr_info.get("nameZh") or tr_info["name"], tr_info.get("icon"))

        # Also add any knownTrashAbilities sharing the same sourceNpcGameId (e.g. Heavy Slams on 133935)
        for sid_s, tr_info in trash_kb.items():
            nid = tr_info.get("sourceNpcGameId")
            if nid and nid in trash_by_npc:
                tsid = int(sid_s)
                trash_by_npc[nid]["spellIds"].add(tsid)
                register_spell(tsid, tr_info.get("nameZh") or tr_info["name"], tr_info.get("icon"))

        co_pulled_trash = []
        for nid, ps in sorted(trash_pull_ids.items(), key=lambda kv: -len(kv[1])):
            if len(ps) / total_pulls < 0.50:
                continue
            offs = trash_windows[nid]
            # Deduplicate sub-spell IDs that share the same Chinese ability name
            dedup_sids: list[int] = []
            seen_zh: set[str] = set()
            for tsid in sorted(trash_by_npc[nid]["spellIds"]):
                nm = spells.get(str(tsid), {}).get("nameZh", str(tsid))
                if nm not in seen_zh:
                    seen_zh.add(nm)
                    dedup_sids.append(tsid)
            co_pulled_trash.append(
                {
                    "npcId": nid,
                    "nameZh": TRASH_NPC_ZH.get(nid, f"小怪:{nid}"),
                    "windowS": [round(min(offs)), round(max(offs))],
                    "spellIds": dedup_sids,
                }
            )

        interrupts_out = []
        spec_interrupts: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for (ph_idx, ab_k), cnt in sorted(int_counts.items(), key=lambda kv: -sum(kv[1].values())):
            total_int = sum(cnt.values())
            total_casts = ab_cast_totals.get((ph_idx, ab_k), total_int)
            if total_int < 3 or (total_casts and total_int / total_casts < 0.40):
                continue
            sid, _nm, _ic, _cat = ab_meta(ab_k)
            if sid is None:
                continue
            iv_s = round(median(int_intervals[(ph_idx, ab_k)])) if int_intervals[(ph_idx, ab_k)] else None
            prim_specs = []
            for sp, n in cnt.most_common(4):
                if n / total_int >= 0.15:
                    sp_zh = tech_radar.zh_spec(sp)
                    if sp_zh not in prim_specs:
                        prim_specs.append(sp_zh)
                    if ":" in sp:
                        spec_interrupts[sp].append({"phase": ph_idx, "spellId": sid, "intervalS": iv_s})
            interrupts_out.append(
                {
                    "phase": ph_idx,
                    "spellId": sid,
                    "intervalS": iv_s,
                    "primarySpecs": prim_specs,
                }
            )

        # 3. Build survival waves (UI Chart 2) from specProfiles' cycleSlotMatrix (factual, no pressure labels)
        hard_soak_keys: set[tuple[int, str]] = {
            (h["phase"], h["abilityKey"]) for h in radar_boss.get("hardSoakFindings", [])
        }

        wave_meta: dict[str, dict[str, Any]] = {}
        wave_cov_rates: dict[str, list[float]] = defaultdict(list)

        non_tank_profiles = [sp for sp in def_enc.get("specProfiles", []) if sp.get("role") in ("dps", "healer")]
        for sp in non_tank_profiles:
            for row in sp.get("cycleSlotMatrix", []):
                wid = row["label"]
                pulls_obs = row.get("pullsObserved", 0)
                if pulls_obs < max(2, round(total_pulls * 0.45)):
                    continue
                if wid not in wave_meta:
                    off_ms = (row.get("offsetMs") or {}).get("median", 0)
                    wave_meta[wid] = {
                        "id": wid,
                        "phase": row.get("phaseIndex") or 1,
                        "cycle": row.get("cycleIndex"),
                        "offsetS": round(off_ms / 1000.0),
                        "abilityKey": row["abilityKey"],
                    }
                wave_cov_rates[wid].append(row.get("coverageRate", 0.0))

        # Keep survival-relevant waves where players actually respond or mechanic is group-wide
        waves_out = []
        valid_wave_ids: set[str] = set()
        for wm in sorted(wave_meta.values(), key=lambda x: (x["phase"], x["offsetS"], x["id"])):
            ab_k = wm["abilityKey"]
            sid, _nm, _ic, cat = ab_meta(ab_k)
            if sid is None:
                continue
            avg_cov = sum(wave_cov_rates[wm["id"]]) / len(wave_cov_rates[wm["id"]]) if wave_cov_rates[wm["id"]] else 0.0
            in_hard_soak = (wm["phase"], ab_k) in hard_soak_keys

            if cat in NON_SURVIVAL_CATEGORIES and avg_cov < 0.30 and not in_hard_soak:
                continue
            if avg_cov < 0.15 and not in_hard_soak and cat not in GROUP_MECHANIC_CATEGORIES:
                continue

            valid_wave_ids.add(wm["id"])
            waves_out.append(
                {
                    "id": wm["id"],
                    "phase": wm["phase"],
                    "cycle": wm["cycle"],
                    "offsetS": wm["offsetS"],
                    "spellId": sid,
                    "category": cat,
                }
            )

        # 4. Build per-spec defensive wave plans, healer tracks, and spec-filtered tech clues
        # Index radar tech findings cleanly
        radar_bypass = [f for f in radar_boss.get("bypassFindings", []) if f["tier"] in ("主流", "常见")]
        radar_combos = radar_boss.get("coCastCombos", [])
        radar_dances = radar_boss.get("stanceDances", [])
        radar_shifts = radar_boss.get("phaseShifts", [])
        radar_hard_soak = radar_boss.get("hardSoakFindings", [])

        # External targets per (phase, abilitySpellId) from radar
        externals_by_phase_ab: list[dict[str, Any]] = []
        for h in radar_hard_soak:
            for ext in h.get("topExternals", []):
                if ext.get("spellId") and h.get("abilitySpellId"):
                    register_spell(ext["spellId"], ext["nameZh"])
                    externals_by_phase_ab.append(
                        {
                            "phase": h["phase"],
                            "abilitySpellId": h["abilitySpellId"],
                            "skillKey": ext["skillKey"],
                            "skillSpellId": ext["spellId"],
                            "targetSpecZh": ext["targetSpecZh"],
                        }
                    )

        healer_tracks: dict[str, dict[str, Any]] = {}
        specs_out: dict[str, dict[str, Any]] = {}

        # Sort specs: higher pullCount first so primary specs come first
        for sp in sorted(non_tank_profiles, key=lambda x: (-x["pullCount"], x["classSpec"])):
            sp_key = sp["classSpec"]
            sp_zh = tech_radar.zh_spec(sp_key)
            sp_role = sp["role"]
            sp_pulls = sp["pullCount"]
            thin = sp_pulls < 3

            # Select wave commits using clean threshold (eliminates 1-off noise)
            min_players = 2 if sp_pulls >= 3 else 1
            min_rate = 0.30 if sp_pulls >= 3 else 0.50

            wave_skills: dict[str, list[int]] = {}
            healer_major_wave_skills: dict[str, list[int]] = {}
            for row in sp.get("cycleSlotMatrix", []):
                wid = row["label"]
                if wid not in valid_wave_ids:
                    continue
                chosen: list[tuple[float, int]] = []
                chosen_major: list[tuple[float, int]] = []
                for sk_k, sk_stat in (row.get("skills") or {}).items():
                    if sk_stat.get("players", 0) < min_players or sk_stat.get("rate", 0.0) < min_rate:
                        continue
                    cat = def_skill_cat.get(sk_k, "")
                    # Skip passive/minor consumables unless >= 50% consensus
                    if cat in ("consumable", "trinket") and sk_stat["rate"] < 0.50:
                        continue
                    sk_sid = def_skill_sid.get(sk_k)
                    if sk_sid is None:
                        continue
                    register_spell(sk_sid, def_skill_zh.get(sk_k, sk_k))
                    chosen.append((sk_stat["rate"], sk_sid))
                    if cat in ("healer_cd", "external") or def_skill_subcat.get(sk_k) in ("immunity", "external_immunity"):
                        chosen_major.append((sk_stat["rate"], sk_sid))
                if chosen:
                    chosen.sort(reverse=True)
                    wave_skills[wid] = [sid for _r, sid in chosen[:3]]
                if chosen_major:
                    chosen_major.sort(reverse=True)
                    healer_major_wave_skills[wid] = [sid for _r, sid in chosen_major[:3]]

            # Filter tech clues relevant to THIS spec
            spec_tech: list[dict[str, Any]] = []
            seen_byp = set()
            for f in radar_bypass:
                caster_keys = [c for c, _n in f.get("topCasters", [])]
                target_keys = [t for t, _n in f.get("topTargets", [])]
                if sp_key in caster_keys:
                    dk = (f["phase"], f["probeKey"], f["abilityKey"])
                    if dk in seen_byp:
                        continue
                    seen_byp.add(dk)
                    register_spell(f.get("probeSpellId"), f["probeZh"])
                    register_spell(f.get("abilitySpellId"), f["abilityNameZh"])
                    item: dict[str, Any] = {
                        "kind": "bypass",
                        "tier": f["tier"],
                        "phase": f["phase"],
                        "skillSpellId": f.get("probeSpellId"),
                        "abilitySpellId": f.get("abilitySpellId"),
                        "effect": f["outcomeZh"],
                    }
                    if f["probeKey"] == "blessing_of_protection" and target_keys:
                        item["targets"] = [tech_radar.zh_spec(t) for t in target_keys[:2]]
                    spec_tech.append(item)
                elif f["probeKey"] == "blessing_of_protection" and sp_key in target_keys:
                    # Tell the DPS they commonly receive BoP on this wave!
                    register_spell(f.get("probeSpellId"), f["probeZh"])
                    register_spell(f.get("abilitySpellId"), f["abilityNameZh"])
                    spec_tech.append(
                        {
                            "kind": "external_received",
                            "tier": f["tier"],
                            "phase": f["phase"],
                            "skillSpellId": f.get("probeSpellId"),
                            "abilitySpellId": f.get("abilitySpellId"),
                            "effect": f"队友给保护实现{f['outcomeZh']}",
                        }
                    )

            # Combos where BOTH skills belong to this spec's class/spec
            sp_class = sp_key.split(":")[0]
            for c in radar_combos:
                pair_keys = [p["skillKey"] for p in c["pair"]]
                if all(
                    (not def_skills_kb.get(k, {}).get("specs") or sp_key in def_skills_kb[k]["specs"] or sp_class in def_skills_kb[k].get("classes", []))
                    for k in pair_keys
                ):
                    for p in c["pair"]:
                        register_spell(p.get("spellId"), p["nameZh"])
                    register_spell(c.get("abilitySpellId"), c["abilityNameZh"])
                    spec_tech.append(
                        {
                            "kind": "combo",
                            "phase": c["phase"],
                            "skills": [p.get("spellId") for p in c["pair"]],
                            "abilitySpellId": c.get("abilitySpellId"),
                        }
                    )

            # Stance dances for Warrior specs
            if sp_class == "Warrior":
                for d in radar_dances:
                    register_spell(d.get("skillSpellId"), "防御姿态")
                    register_spell(d.get("abilitySpellId"), d["abilityNameZh"])
                    spec_tech.append(
                        {
                            "kind": "stance_dance",
                            "phase": d["phase"],
                            "skillSpellId": d.get("skillSpellId"),
                            "abilitySpellId": d.get("abilitySpellId"),
                        }
                    )

            # Phase shifts (Boss-wide tactical truth relevant to every spec)
            for ps in radar_shifts:
                register_spell(ps.get("abilitySpellId"), ps["abilityNameZh"])
                spec_tech.append(
                    {
                        "kind": "phase_shift",
                        "abilitySpellId": ps.get("abilitySpellId"),
                        "hardPhases": ps["hardPhases"],
                        "cancelPhases": ps["cancelPhases"],
                    }
                )

            # Externals received by this DPS spec
            ext_received = []
            if sp_role == "dps":
                for ex in externals_by_phase_ab:
                    if ex["targetSpecZh"] == sp_zh:
                        ext_received.append(
                            {
                                "phase": ex["phase"],
                                "skillSpellId": ex["skillSpellId"],
                                "abilitySpellId": ex["abilitySpellId"],
                            }
                        )

            spec_entry: dict[str, Any] = {
                "specKey": sp_key,
                "role": sp_role,
                "pulls": sp_pulls,
                "waveSkills": wave_skills,
                "tech": spec_tech,
            }
            if thin:
                spec_entry["thinSample"] = True
            if spec_interrupts.get(sp_key):
                spec_entry["interrupts"] = spec_interrupts[sp_key]
            if ext_received:
                spec_entry["externalsReceived"] = ext_received
            specs_out[sp_zh] = spec_entry

            if sp_role == "healer":
                # Externals cast by this healer's class/spec
                h_exts = []
                for ex in externals_by_phase_ab:
                    sk_info = def_skills_kb.get(ex["skillKey"], {})
                    if sp_key in sk_info.get("specs", []) or sp_class in sk_info.get("classes", []):
                        h_exts.append(
                            {
                                "phase": ex["phase"],
                                "skillSpellId": ex["skillSpellId"],
                                "abilitySpellId": ex["abilitySpellId"],
                                "target": ex["targetSpecZh"],
                            }
                        )
                ht_entry: dict[str, Any] = {
                    "specKey": sp_key,
                    "pulls": sp_pulls,
                    "waveSkills": healer_major_wave_skills,
                }
                if thin:
                    ht_entry["thinSample"] = True
                if h_exts:
                    ht_entry["externals"] = h_exts
                healer_tracks[sp_zh] = ht_entry

        card: dict[str, Any] = {
            "encounterId": enc_id,
            "nameZh": enc_kb.get("nameZh") or cycles_doc["encounterName"],
            "nameEn": cycles_doc["encounterName"],
            "dungeonSlug": meta["dungeonSlug"],
            "dungeonZh": enc_kb.get("dungeonZh") or enc_kb.get("dungeon"),
            "sample": {
                "pulls": total_pulls,
                "typicalDurationS": typical_dur_s,
            },
            "spells": dict(sorted(spells.items(), key=lambda kv: int(kv[0]))),
            "phases": phases_out,
            "context": {
                "coPulledTrash": co_pulled_trash,
                "interrupts": interrupts_out,
            },
            "waves": waves_out,
            "healerTracks": healer_tracks,
            "specs": specs_out,
        }

        out_path = PLAYBOOK_DIR / meta["dungeonSlug"] / f"{enc_id}-{meta['bossSlug']}.json"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(card, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        results.append((out_path, card))

    return results


def find_boss_card(boss_query: str) -> dict[str, Any]:
    q = boss_query.strip().casefold()
    candidates = sorted(PLAYBOOK_DIR.glob("*/*.json"))
    if not candidates:
        build_all_cards()
        candidates = sorted(PLAYBOOK_DIR.glob("*/*.json"))
    for p in candidates:
        card = load_json(p)
        if (
            str(card["encounterId"]) == q
            or q in card["nameZh"].casefold()
            or q in card["nameEn"].casefold()
            or q in p.stem.casefold()
        ):
            return card
    raise SystemExit(f"未找到 Boss 卡片：{boss_query}")


def render_spec_brief(card: dict[str, Any], spec_query: str) -> str:
    """Slice 1 compact Boss JSON into a ~30-line, zero-number semantic brief for 1 Boss x 1 Spec."""
    sq = spec_query.strip().casefold()
    matched_name = None
    matched_spec = None
    for sp_zh, sp_data in card["specs"].items():
        if sq == sp_zh.casefold() or sq == sp_data["specKey"].casefold() or sq in sp_zh.casefold():
            matched_name = sp_zh
            matched_spec = sp_data
            break
    if not matched_spec or not matched_name:
        avail = "、".join(card["specs"].keys())
        raise SystemExit(f"{card['nameZh']} 无专精 `{spec_query}` 样本。可选：{avail}")

    spells = card["spells"]
    multi_phase = len(card["phases"]) > 1
    lines: list[str] = []

    sample_tag = "（薄样本，仅作参考）" if matched_spec.get("thinSample") else ""
    lines.append(f"# 写作线索卡：{card['dungeonZh']} · {card['nameZh']} × {matched_name}{sample_tag}")
    lines.append("")

    # 1. Rhythm & phases
    lines.append("## 战斗节奏骨架")
    approx_min = max(1, round(card["sample"]["typicalDurationS"] / 60.0))
    for ph in card["phases"]:
        ph_head = f"P{ph['phase']}" if multi_phase else f"单阶段（常规战斗约 {approx_min} 分钟）"
        if ph.get("cycleS") and ph.get("cycleSlots"):
            seq = " → ".join(spell_ref(spells, s["spellId"]) for s in ph["cycleSlots"])
            lines.append(f"- {ph_head}：约 {ph['cycleS']} 秒一轮｜{seq}")
        elif ph.get("keyAbilities"):
            ks = "、".join(
                f"{spell_ref(spells, a['spellId'])}" + (f"（约{a['intervalS']}秒）" if a.get("intervalS") else "")
                for a in ph["keyAbilities"][:6]
            )
            lines.append(f"- {ph_head}：非固定整轮，核心技能：{ks}")
        else:
            lines.append(f"- {ph_head}")
        if ph.get("backgroundCycleS") and ph.get("backgroundSlots"):
            bseq = " → ".join(spell_ref(spells, s["spellId"]) for s in ph["backgroundSlots"])
            lines.append(f"  - 退场返场循环（约 {ph['backgroundCycleS']} 秒一轮）：{bseq}")

    ctx = card.get("context", {})
    if ctx.get("coPulledTrash"):
        trash_notes = []
        for tr in ctx["coPulledTrash"][:3]:
            abs_str = "、".join(spell_ref(spells, sid) for sid in tr["spellIds"][:2])
            trash_notes.append(f"{tr['nameZh']}（{tr['windowS'][0]}~{tr['windowS'][1]}s，技能：{abs_str}）")
        lines.append(f"- 高层同拉小怪：{'；'.join(trash_notes)}")
    if ctx.get("interrupts"):
        int_notes = []
        for it in ctx["interrupts"]:
            ph_p = f"P{it['phase']} " if multi_phase else ""
            iv_p = f"（约{it['intervalS']}秒一轮）" if it.get("intervalS") else ""
            int_notes.append(f"{ph_p}{spell_ref(spells, it['spellId'])}{iv_p}，主断：{'/'.join(it['primarySpecs'][:3])}")
        lines.append(f"- 必断读条：{'；'.join(int_notes)}")
    lines.append("")

    # 2. Spec wave plan paired with pressure & primary healer CD track
    primary_healer_name = None
    primary_healer = None
    for h_zh, h_data in card.get("healerTracks", {}).items():
        if matched_spec["role"] == "healer" and h_zh == matched_name:
            primary_healer_name, primary_healer = h_zh, h_data
            break
    if not primary_healer and card.get("healerTracks"):
        primary_healer_name, primary_healer = next(iter(card["healerTracks"].items()))

    lines.append(f"## {matched_name}波次排轴与治疗协同")
    if primary_healer_name and matched_spec["role"] != "healer":
        lines.append(f"> 同期治疗参考：{primary_healer_name}")

    ws_map = matched_spec.get("waveSkills", {})
    h_ws_map = primary_healer.get("waveSkills", {}) if primary_healer else {}

    wave_lines = 0
    for w in card["waves"]:
        wid = w["id"]
        my_sks = ws_map.get(wid, [])
        h_sks = h_ws_map.get(wid, [])
        # Pure factual observations: show waves where THIS spec commits a skill,
        # or group-wide waves where the healer commits a major CD.
        if not my_sks and not (w.get("category") in GROUP_MECHANIC_CATEGORIES and h_sks) and not (not any(ws_map.values()) and h_sks):
            continue
        ph_p = f"P{w['phase']} " if multi_phase else ""
        ab_str = spell_ref(spells, w["spellId"])
        my_str = " + ".join(spell_ref(spells, sid) for sid in my_sks) if my_sks else "省牌 / 常规"
        if matched_spec["role"] == "healer":
            lines.append(f"- {wid}（{ph_p}{ab_str}）：交 {my_str}")
        else:
            h_note = f"｜{primary_healer_name}同期：{' + '.join(spell_ref(spells, sid) for sid in h_sks)}" if h_sks else ""
            lines.append(f"- {wid}（{ph_p}{ab_str}）：{my_str}{h_note}")
        wave_lines += 1
        if wave_lines >= 14 and not my_sks:
            break
    if wave_lines == 0:
        lines.append("- 本专精在该 Boss 无固定波次大减伤绑定，按临场压力应对")
    lines.append("")

    # 3. Spec-specific verified tech & details
    lines.append(f"## {matched_name}已实证高层细节")
    detail_count = 0
    for t in matched_spec.get("tech", []):
        kind = t["kind"]
        ph_p = f"P{t['phase']} " if (multi_phase and t.get("phase")) else ""
        if kind == "bypass":
            tgt = f"（主要给：{'、'.join(t['targets'])}）" if t.get("targets") else ""
            lines.append(
                f"- `[{t['tier']}]` {ph_p}「{spell_ref(spells, t['skillSpellId'])}」→「{spell_ref(spells, t['abilitySpellId'])}」：{t['effect']}{tgt}"
            )
            detail_count += 1
        elif kind == "external_received":
            lines.append(
                f"- `[{t['tier']}]` {ph_p}「{spell_ref(spells, t['abilitySpellId'])}」：{t['effect']}（{spell_ref(spells, t['skillSpellId'])}）"
            )
            detail_count += 1
        elif kind == "phase_shift":
            hp = "/".join(f"P{x}" for x in t["hardPhases"])
            cp = "/".join(f"P{x}" for x in t["cancelPhases"])
            lines.append(f"- 跨阶段换打法：「{spell_ref(spells, t['abilitySpellId'])}」在 {hp} 硬吃，到 {cp} 改为免疫单消")
            detail_count += 1
        elif kind == "combo":
            p_str = " + ".join(spell_ref(spells, sid) for sid in t["skills"])
            lines.append(f"- 双牌绑定：{ph_p}{p_str} @「{spell_ref(spells, t['abilitySpellId'])}」")
            detail_count += 1
        elif kind == "stance_dance":
            lines.append(
                f"- 3 秒短切防姿舞（{spell_ref(spells, t['skillSpellId'])}）：{ph_p}「{spell_ref(spells, t['abilitySpellId'])}」"
            )
            detail_count += 1

    for it in matched_spec.get("interrupts", []):
        ph_p = f"P{it['phase']} " if multi_phase else ""
        iv_p = f"（约{it['intervalS']}秒一轮）" if it.get("intervalS") else ""
        lines.append(f"- 承担主断：{ph_p}「{spell_ref(spells, it['spellId'])}」{iv_p}")
        detail_count += 1

    if matched_spec["role"] == "healer" and primary_healer and primary_healer.get("externals"):
        for ex in primary_healer["externals"][:4]:
            ph_p = f"P{ex['phase']} " if multi_phase else ""
            lines.append(
                f"- 外置倾斜：{ph_p}「{spell_ref(spells, ex['skillSpellId'])}」→ {ex['target']} @「{spell_ref(spells, ex['abilitySpellId'])}」"
            )
            detail_count += 1
    elif matched_spec.get("externalsReceived"):
        for ex in matched_spec["externalsReceived"][:3]:
            ph_p = f"P{ex['phase']} " if multi_phase else ""
            lines.append(
                f"- 常获队友外置：{ph_p}「{spell_ref(spells, ex['skillSpellId'])}」@「{spell_ref(spells, ex['abilitySpellId'])}」"
            )
            detail_count += 1

    if detail_count == 0:
        lines.append("- 无特殊逃课门道，聚焦高压波次减伤覆盖与走位")

    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Build compact per-Boss playbook JSON cards & slice Boss x Spec briefs")
    parser.add_argument("--brief", metavar="BOSS", help="输出单个 Boss 的写作线索卡（需配合 --spec）")
    parser.add_argument("--spec", metavar="SPEC", help="指定专精（如 武器战 / 奶骑 / 元素萨 / Warrior:Arms）")
    parser.add_argument("--list-specs", metavar="BOSS", help="列出指定 Boss 可切片的专精列表")
    parser.add_argument("--rebuild", action="store_true", help="强制重建全部 11 Boss 卡片")
    args = parser.parse_args()

    if args.rebuild or (not args.brief and not args.list_specs):
        cards = build_all_cards()
        if not args.brief and not args.list_specs:
            total_bytes = 0
            for path, card in cards:
                sz = path.stat().st_size
                total_bytes += sz
                print(
                    f"Wrote {path.relative_to(ROOT)} ({sz:,} bytes | "
                    f"{len(card['waves'])} waves | {len(card['specs'])} specs)"
                )
            print(f"Total: {len(cards)} Boss cards, {total_bytes:,} bytes (avg {total_bytes // len(cards):,} bytes/Boss)")
            return

    if args.list_specs:
        card = find_boss_card(args.list_specs)
        print(f"{card['dungeonZh']} · {card['nameZh']} ({card['encounterId']}) 可用专精：")
        for sp_zh, sp_data in card["specs"].items():
            tag = " [薄样本]" if sp_data.get("thinSample") else ""
            print(f"  - {sp_zh} ({sp_data['specKey']}, {sp_data['role']}){tag}")
        return

    if args.brief:
        if not args.spec:
            raise SystemExit("使用 --brief 时请同时指定 --spec（例如：--brief 2139 --spec 武器战）")
        card = find_boss_card(args.brief)
        print(render_spec_brief(card, args.spec), end="")


if __name__ == "__main__":
    main()
