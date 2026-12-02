#!/usr/bin/env python3
"""Skill-to-Mechanic Reverse Tech Radar across all 11 cached Bosses (74 pulls).

Two-layer output design (written to `results/tech-radar/`, gitignored):
- `results/tech-radar/tech-radar-11bosses.json`: Full raw counts, pull coverage, spec-present
  pull counts, durations, party-hit distributions, and canonical Spell IDs for auditing & querying.
- `results/tech-radar/tech-radar-11bosses.md`: Clean semantic brief for downstream guide-writing
  agents — 100% Chinese + canonical `spell:ID` anchors, zero raw stats or durations, only
  discrete prevalence tiers ([主流] / [常见]), verified bypass outcomes, hard-soak pressure waves,
  phase shifts, combos, and stance dances.

CLI usage:
- `python3 prototype/tech_radar.py`                  # scan all 11 bosses -> JSON + MD
- `python3 prototype/tech_radar.py --query 23920`    # reverse-lookup any Spell ID / skill / spec
- `python3 prototype/tech_radar.py --query 法术反射` # reverse-lookup by Chinese or English name
- `python3 prototype/tech_radar.py --boss 2139`      # print clean single-boss slice to stdout
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "results" / "tech-radar"

BOSS_DIRS = [
    ("诸王之眠", "results/boss-2139-all25"),
    ("诸王之眠", "results/boss-2142"),
    ("诸王之眠", "results/boss-2140"),
    ("诸王之眠", "results/boss-2143"),
    ("红玉新生法池", "results/boss-2609"),
    ("红玉新生法池", "results/boss-2606"),
    ("红玉新生法池", "results/boss-2623"),
    ("塞塔里斯神庙", "results/boss-2124"),
    ("塞塔里斯神庙", "results/boss-2125"),
    ("塞塔里斯神庙", "results/boss-2126"),
    ("塞塔里斯神庙", "results/boss-2127"),
]

SPEC_ZH: dict[str, str] = {
    "Warrior:Arms": "武器战",
    "Warrior:Protection": "防战",
    "Shaman:Elemental": "元素萨",
    "Shaman:Restoration": "奶萨",
    "Rogue:Subtlety": "敏锐贼",
    "Rogue:Assassination": "奇袭贼",
    "Rogue:Outlaw": "狂徒贼",
    "Paladin:Holy": "奶骑",
    "Paladin:Retribution": "惩戒骑",
    "Paladin:Protection": "防骑",
    "DeathKnight:Frost": "冰DK",
    "DeathKnight:Blood": "血DK",
    "Mage:Arcane": "奥法",
    "Druid:Restoration": "奶德",
    "Druid:Feral": "野德",
    "Druid:Guardian": "熊德",
    "Hunter:Survival": "生存猎",
    "Hunter:BeastMastery": "兽王猎",
    "Monk:Mistweaver": "奶僧",
    "Monk:Brewmaster": "酒仙",
    "Evoker:Preservation": "奶龙",
    "DemonHunter:Devourer": "噬灭DH",
}

BYPASS_PROBES: dict[int, dict[str, Any]] = {
    23920:  {"key": "spell_reflection", "zh": "法术反射", "kind": "reflect", "nominalDur": 5.0, "mode": "cast", "buffIds": {23920}},
    642:    {"key": "divine_shield", "zh": "圣盾术", "kind": "immunity", "nominalDur": 8.0, "mode": "cast", "buffIds": {642}},
    1022:   {"key": "blessing_of_protection", "zh": "保护祝福", "kind": "external_immunity", "nominalDur": 10.0, "mode": "cast", "buffIds": {1022}},
    31224:  {"key": "cloak_of_shadows", "zh": "暗影斗篷", "kind": "magic_immunity", "nominalDur": 5.0, "mode": "cast", "buffIds": {31224}},
    186265: {"key": "aspect_of_the_turtle", "zh": "灵龟守护", "kind": "immunity", "nominalDur": 8.0, "mode": "cast", "buffIds": {186265}},
    5277:   {"key": "evasion", "zh": "闪避", "kind": "physical_dodge", "nominalDur": 10.0, "mode": "cast", "buffIds": {5277}},
    48707:  {"key": "anti_magic_shell", "zh": "反魔法护罩", "kind": "magic_absorb", "nominalDur": 5.0, "mode": "cast", "buffIds": {48707}},
    58984:  {"key": "shadowmeld", "zh": "影遁", "kind": "drop_target", "nominalDur": 1.0, "mode": "cast", "buffIds": {58984}},
    1856:   {"key": "vanish", "zh": "消失", "kind": "drop_target", "nominalDur": 3.0, "mode": "cast", "buffIds": {11327, 1856}},
    110959: {"key": "greater_invisibility", "zh": "强化隐形术", "kind": "drop_target", "nominalDur": 3.0, "mode": "cast", "buffIds": {110960}},
    65116:  {"key": "stoneform", "zh": "石像形态", "kind": "cleanse_dr", "nominalDur": 8.0, "mode": "buff", "buffIds": {65116}},
    265221: {"key": "fireblood", "zh": "火血", "kind": "cleanse_dr", "nominalDur": 8.0, "mode": "buff", "buffIds": {265221}},
    1044:   {"key": "blessing_of_freedom", "zh": "自由祝福", "kind": "freedom", "nominalDur": 8.0, "mode": "cast", "buffIds": {1044}},
    342245: {"key": "alter_time", "zh": "操控时间", "kind": "hp_snapshot", "nominalDur": 10.0, "mode": "cast", "buffIds": {342246}},
    115310: {"key": "revival", "zh": "还魂术", "kind": "mass_dispel", "nominalDur": 0.0, "mode": "cast", "buffIds": set()},
}

HARD_SOAK_SUBCATS = {
    "active_dr",
    "active_dr_absorb",
    "percent_dr_stance",
    "team_dr",
    "team_max_hp",
    "team_absorb",
    "team_heal",
    "throughput",
    "external_dr",
    "external_absorb",
    "max_hp",
}

OUTCOME_ZH: dict[str, str] = {
    "early_reflect": "瞬耗弹反归零",
    "party_zero_cancel": "单消整波免分摊",
    "target_zero_immune": "个人零伤免疫",
    "magic_absorb": "魔法盾硬吸",
    "mitigate_cover": "覆盖减伤",
    "cleanse_utility": "消状态/解控/回溯",
}


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def spell_anchor(name_zh: str, spell_id: int | None) -> str:
    return f"{name_zh} (spell:{spell_id})" if spell_id else name_zh


def primary_skill_spell_id(skill: dict[str, Any]) -> int | None:
    m = re.search(r"spell=(\d+)", skill.get("wowheadUrl") or "")
    if m:
        return int(m.group(1))
    for field in ("castSpellIds", "auraSpellIds", "healSpellIds", "absorbSpellIds"):
        vals = skill.get(field) or []
        if vals:
            return int(vals[0])
    return None


def phase_of(phases: list[dict[str, Any]], off_ms: float) -> int:
    for ph in phases:
        if ph["startOffsetMs"] <= off_ms <= ph["endOffsetMs"] + 500:
            return ph["phaseIndex"]
    return phases[-1]["phaseIndex"] if phases else 1


def zh_spec(spec_key: str) -> str:
    return SPEC_ZH.get(spec_key, spec_key)


def pressure_tier_from_hp(min_hp_med: float) -> str:
    if min_hp_med <= 10.0:
        return "极高压"
    if min_hp_med <= 20.0:
        return "高压"
    return "常规压力"


def scan_all_bosses() -> dict[str, Any]:
    kb = load_json(ROOT / "knowledge" / "boss-abilities.json")["encounters"]
    def_events_all = load_json(ROOT / "results" / "defensives-all11-reviewed" / "events.json")["events"]
    def_summary = load_json(ROOT / "results" / "defensives-all11-reviewed" / "summary.json")
    def_skills_kb = {
        s["key"]: s
        for s in load_json(ROOT / "knowledge" / "defensive-skills.json")["skills"]
    }
    def_skill_id_by_key: dict[str, int | None] = {
        k: primary_skill_spell_id(s) for k, s in def_skills_kb.items()
    }
    def_skill_zh_by_key: dict[str, str] = {
        k: s.get("nameZh") or s.get("name") or k for k, s in def_skills_kb.items()
    }
    probe_id_by_key: dict[str, int] = {
        pr["key"]: sid for sid, pr in BYPASS_PROBES.items()
    }

    # Spec pull counts per encounter (for accurate spec-adjusted prevalence!)
    spec_pulls_by_enc: dict[int, dict[str, int]] = defaultdict(dict)
    for enc in def_summary["encounters"]:
        for sp in enc["specProfiles"]:
            spec_pulls_by_enc[enc["encounterId"]][sp["classSpec"]] = sp["pullCount"]

    evs_by_enc: dict[int, list[dict[str, Any]]] = defaultdict(list)
    actor_spec_by_pull: dict[str, dict[int, tuple[str, str]]] = defaultdict(dict)
    for e in def_events_all:
        evs_by_enc[e["encounterId"]].append(e)
        c = e["caster"]
        actor_spec_by_pull[e["pullId"]][c["id"]] = (f"{c['class']}:{c['spec']}", c.get("role", "dps"))
        for r in e.get("recipients") or []:
            if r.get("id") and r.get("class") and r.get("spec"):
                actor_spec_by_pull[e["pullId"]][r["id"]] = (f"{r['class']}:{r['spec']}", r.get("role", "dps"))

    boss_reports = []

    for dungeon_zh, rel_dir in BOSS_DIRS:
        t = load_json(ROOT / rel_dir / "timelines.json")
        enc_id = t["encounterId"]
        enc_name = t["encounterName"]
        pulls = t["pulls"]
        enc_kb = kb.get(str(enc_id), {})
        enc_name_zh = enc_kb.get("nameZh") or enc_name
        dungeon_zh_resolved = enc_kb.get("dungeonZh") or dungeon_zh
        ab_kb = enc_kb.get("abilities", {})
        spec_pull_counts = spec_pulls_by_enc.get(enc_id, {})

        spell_to_ab: dict[int, str] = {}
        ab_names_en: dict[str, str] = {}
        ab_names_zh: dict[str, str] = {}
        ab_spell_ids: dict[str, int | None] = {}
        trash_by_name_lower: dict[str, tuple[int, str, str]] = {}

        for ab_key, ab_info in ab_kb.items():
            ab_names_en[ab_key] = ab_info.get("canonicalName", ab_key)
            ab_names_zh[ab_key] = ab_info.get("nameZh") or ab_info.get("canonicalName", ab_key)
            prim_id = ab_info.get("primarySpellId")
            if prim_id is None:
                ids = ab_info.get("anchorSpellIds") or ab_info.get("spellIds") or []
                prim_id = ids[0] if ids else None
            ab_spell_ids[ab_key] = prim_id
            for sid in ab_info.get("spellIds", []):
                spell_to_ab[sid] = ab_key

        for sid_str, tr in enc_kb.get("knownTrashAbilities", {}).items():
            sid = int(sid_str)
            tr_en = tr["name"]
            tr_zh = tr.get("nameZh") or tr_en
            k = f"trash:{tr_en}"
            spell_to_ab[sid] = k
            ab_names_en[k] = f"[同拉小怪] {tr_en}"
            ab_names_zh[k] = f"[同拉小怪] {tr_zh}"
            ab_spell_ids[k] = sid
            trash_by_name_lower.setdefault(tr_en.casefold(), (sid, tr_en, tr_zh))

        def resolve_ability(ab_k: str) -> tuple[str, str, int | None]:
            if ab_k in ab_names_zh:
                return ab_names_zh[ab_k], ab_names_en.get(ab_k, ab_k), ab_spell_ids.get(ab_k)
            if ab_k.startswith("npc:"):
                parts = ab_k.split(":", 2)
                if len(parts) == 3:
                    raw_nm = parts[2].casefold()
                    if raw_nm in trash_by_name_lower:
                        sid, tr_en, tr_zh = trash_by_name_lower[raw_nm]
                        return f"[同拉小怪] {tr_zh}", f"[同拉小怪] {tr_en}", sid
                    return f"[同拉小怪] {parts[2]}", ab_k, None
            return ab_k, ab_k, None

        # Pass 1: Load pull streams & compute baseline party-hit distribution per ability
        # (so we NEVER mislabel a 100%-dodged frontal or 100%-interrupted cast as a "0-hit cancel"!)
        pull_cache = []
        ab_all_hits: dict[str, list[int]] = defaultdict(list)
        cast_party_hits: dict[tuple[int, str], list[int]] = defaultdict(list)
        phase_min_hp: dict[int, list[float]] = defaultdict(list)

        for p in pulls:
            pid = p["pullId"]
            start = p["startTime"]
            raw_dir = ROOT / p["rawDir"]
            phases = p.get("phases") or [{"phaseIndex": 1, "startOffsetMs": 0, "endOffsetMs": p["durationMs"]}]
            md = load_json(raw_dir / "master-data.json")
            actors = {a["id"]: a for a in md["data"]["reportData"]["report"]["masterData"]["actors"]}
            spec_map = actor_spec_by_pull.get(pid, {})

            def is_non_tank(aid: int) -> bool:
                return aid in spec_map and spec_map[aid][1] in ("dps", "healer")

            casts_f = []
            for fp in sorted(raw_dir.glob("casts-friendlies-*.json")):
                casts_f.extend(load_json(fp)["data"]["reportData"]["report"]["events"]["data"])
            buffs = []
            for fp in sorted(raw_dir.glob("buffs-*.json")):
                buffs.extend(load_json(fp)["data"]["reportData"]["report"]["events"]["data"])
            dmg_taken = []
            for fp in sorted(raw_dir.glob("damage-taken-*.json")):
                dmg_taken.extend(load_json(fp)["data"]["reportData"]["report"]["events"]["data"])

            dmg_rows = []
            pull_ph_hp: dict[int, list[float]] = defaultdict(list)
            for ev in dmg_taken:
                if ev.get("type") != "damage":
                    continue
                off_s = (ev["timestamp"] - start) / 1000.0
                if off_s < -1 or off_s > p["durationMs"] / 1000.0 + 2:
                    continue
                sid = ev.get("abilityGameID")
                ab_k = spell_to_ab.get(sid)
                amt = ev.get("amount", 0)
                absb = ev.get("absorbed", 0)
                dmg_rows.append((off_s, ev.get("targetID"), sid, ab_k, amt, absb))
                if is_non_tank(ev.get("targetID")) and ev.get("maxHitPoints") and amt > 0:
                    hp_pct = ev.get("hitPoints", ev["maxHitPoints"]) / ev["maxHitPoints"] * 100.0
                    # Exclude exact 0% death frames from typical phase pressure baseline
                    if hp_pct > 0:
                        ph = phase_of(phases, off_s * 1000.0)
                        pull_ph_hp[ph].append(hp_pct)

            for ph, hps in pull_ph_hp.items():
                if hps:
                    phase_min_hp[ph].append(min(hps))

            boss_occs = []
            for occ in p.get("occurrences", []):
                ab_k = occ["canonicalKey"]
                o_s = occ["offsetMs"] / 1000.0
                end_s = (occ.get("endOffsetMs") or occ["offsetMs"]) / 1000.0
                ph = phase_of(phases, occ["offsetMs"])
                win_end = max(end_s + 2.5, o_s + 7.5)
                hit_pls = {
                    tid for t_s, tid, _sid, ak, amt, absb in dmg_rows
                    if ak == ab_k and o_s - 0.2 <= t_s <= win_end and (amt + absb) > 0
                }
                ab_all_hits[ab_k].append(len(hit_pls))
                cast_party_hits[(ph, ab_k)].append(len(hit_pls))
                boss_occs.append(
                    {
                        "abKey": ab_k,
                        "startS": o_s,
                        "endS": max(end_s, o_s + 2.0),
                        "phase": ph,
                        "hitPlayers": hit_pls,
                        "status": occ.get("status"),
                    }
                )

            pull_cache.append((p, phases, actors, spec_map, casts_f, buffs, dmg_rows, boss_occs))

        # Abilities that genuinely deal damage to players across casts (nonzero cast share >= 20%)
        damaging_abilities = {
            ab_k
            for ab_k, hits in ab_all_hits.items()
            if hits and (sum(1 for h in hits if h >= 1) / len(hits)) >= 0.20
        }

        # Pass 2: Reverse-infer bypass findings cleanly
        bypass_hits: dict[tuple[int, str, str, str], list[dict[str, Any]]] = defaultdict(list)

        for p, phases, actors, spec_map, casts_f, buffs, dmg_rows, boss_occs in pull_cache:
            pid = p["pullId"]

            def actor_label(aid: int) -> str:
                if aid in spec_map:
                    return spec_map[aid][0]
                a = actors.get(aid, {})
                return str(a.get("subType", a.get("name", aid)))

            def is_non_tank(aid: int) -> bool:
                return aid in spec_map and spec_map[aid][1] in ("dps", "healer")

            open_buff: dict[tuple[int, int], float] = {}
            buff_intervals: dict[tuple[int, int], list[tuple[float, float]]] = defaultdict(list)
            for ev in buffs:
                et = ev.get("type")
                sid = ev.get("abilityGameID")
                tid = ev.get("targetID")
                off_s = (ev["timestamp"] - p["startTime"]) / 1000.0
                if et == "applybuff":
                    open_buff[(tid, sid)] = off_s
                elif et == "removebuff":
                    st = open_buff.pop((tid, sid), None)
                    if st is not None:
                        buff_intervals[(tid, sid)].append((st, off_s))
            for (tid, sid), st in open_buff.items():
                buff_intervals[(tid, sid)].append((st, p["durationMs"] / 1000.0))

            triggers = []
            for ev in casts_f:
                if ev.get("type") == "cast" and ev.get("abilityGameID") in BYPASS_PROBES:
                    pr = BYPASS_PROBES[ev["abilityGameID"]]
                    if pr["mode"] == "cast":
                        off_s = (ev["timestamp"] - p["startTime"]) / 1000.0
                        caster_id = ev.get("sourceID")
                        tgt_id = ev.get("targetID")
                        if not tgt_id or tgt_id < 0:
                            tgt_id = caster_id
                        dur_s = None
                        for bsid in pr["buffIds"]:
                            for bst, bend in buff_intervals.get((tgt_id, bsid), []):
                                if abs(bst - off_s) <= 0.8:
                                    dur_s = bend - bst
                                    break
                            if dur_s is not None:
                                break
                        triggers.append((off_s, caster_id, tgt_id, pr, dur_s))
            for ev in buffs:
                if ev.get("type") == "applybuff" and ev.get("abilityGameID") in BYPASS_PROBES:
                    pr = BYPASS_PROBES[ev["abilityGameID"]]
                    if pr["mode"] == "buff":
                        off_s = (ev["timestamp"] - p["startTime"]) / 1000.0
                        tgt_id = ev.get("targetID")
                        dur_s = None
                        for bst, bend in buff_intervals.get((tgt_id, ev["abilityGameID"]), []):
                            if abs(bst - off_s) <= 0.2:
                                dur_s = bend - bst
                                break
                        triggers.append((off_s, tgt_id, tgt_id, pr, dur_s))

            for t_use, caster_id, tgt_id, pr, dur_s in triggers:
                if not is_non_tank(caster_id) and not is_non_tank(tgt_id):
                    continue
                ph = phase_of(phases, t_use * 1000.0)
                eff_end = t_use + (dur_s if dur_s is not None else max(pr["nominalDur"], 2.5))

                cands = []
                for bo in boss_occs:
                    if bo["status"] == "interrupted":
                        continue
                    ab_cat = ab_kb.get(bo["abKey"], {}).get("category", "")
                    if ab_cat == "tank_buster" and pr["kind"] not in ("external_immunity", "immunity"):
                        continue
                    if not (bo["startS"] - 2.5 <= t_use <= bo["endS"] + 4.5 or (t_use <= bo["startS"] <= eff_end + 0.5)):
                        continue

                    tgt_dmg_hits = [
                        (amt, absb) for ts, tid, _sid, ak, amt, absb in dmg_rows
                        if ak == bo["abKey"] and tid == tgt_id and t_use - 0.3 <= ts <= eff_end + 1.5
                    ]
                    tgt_zero = any(amt == 0 for amt, _a in tgt_dmg_hits)
                    tgt_absorbed = sum(absb for _m, absb in tgt_dmg_hits)
                    party_zero_real = (
                        len(bo["hitPlayers"]) == 0
                        and bo["abKey"] in damaging_abilities
                        and bo["startS"] - 0.5 <= t_use <= bo["endS"] + 1.0
                    )
                    early_reflect = (
                        pr["kind"] == "reflect"
                        and dur_s is not None
                        and dur_s < 4.5
                        and (tgt_zero or abs(t_use + dur_s - bo["endS"]) <= 1.2 or bo["startS"] <= t_use + dur_s <= bo["endS"] + 1.5)
                    )

                    outcome = None
                    priority = 0
                    if early_reflect:
                        outcome = "early_reflect"
                        priority = 100
                    elif pr["kind"] in ("drop_target", "immunity", "external_immunity", "magic_immunity") and party_zero_real:
                        outcome = "party_zero_cancel"
                        priority = 95
                    elif tgt_zero and pr["kind"] in ("reflect", "immunity", "external_immunity", "magic_immunity", "physical_dodge", "drop_target"):
                        outcome = "target_zero_immune"
                        priority = 90
                    elif pr["kind"] == "magic_absorb" and (tgt_absorbed > 0 or len(tgt_dmg_hits) > 0):
                        outcome = "magic_absorb"
                        priority = 70
                    elif pr["kind"] in ("immunity", "magic_immunity", "reflect", "external_immunity", "physical_dodge") and len(tgt_dmg_hits) > 0:
                        outcome = "mitigate_cover"
                        priority = 65
                    elif pr["kind"] in ("cleanse_dr", "freedom", "mass_dispel", "hp_snapshot") and (len(tgt_dmg_hits) > 0 or ab_cat in ("targeted_dot", "group_aoe", "heal_check_debuff", "targeted_aoe")):
                        outcome = "cleanse_utility"
                        priority = 60

                    if outcome:
                        cands.append((priority, -abs(t_use - bo["startS"]), bo["abKey"], outcome, dur_s))

                if cands:
                    cands.sort(reverse=True)
                    _prio, _negd, best_ab, outcome, d_s = cands[0]
                    bypass_hits[(ph, best_ab, pr["key"], outcome)].append(
                        {
                            "pullId": pid,
                            "tUse": round(t_use, 1),
                            "caster": actor_label(caster_id),
                            "target": actor_label(tgt_id),
                            "durS": round(d_s, 2) if d_s is not None else None,
                            "probeZh": pr["zh"],
                        }
                    )

        # Hard-soak clusters, externals, combos, stance dances
        hard_soak_by_ab: dict[tuple[int, str], Counter[str]] = defaultdict(Counter)
        ext_targets_by_ab: dict[tuple[int, str], Counter[tuple[str, str]]] = defaultdict(Counter)
        co_cast_combos: dict[tuple[int, str], Counter[tuple[str, str]]] = defaultdict(Counter)
        stance_dances: dict[tuple[int, str], list[float]] = defaultdict(list)
        by_pull_actor_ab: dict[tuple[str, int, int, str], list[tuple[float, str]]] = defaultdict(list)

        for e in evs_by_enc.get(enc_id, []):
            prim = (e.get("boss") or {}).get("primary")
            if not prim or not prim.get("effectiveCoverage"):
                continue
            ph = prim.get("phaseIndex") or 1
            ab_k = prim.get("abilityKey")
            sk_key = e["skillKey"]
            subcat = def_skills_kb.get(sk_key, {}).get("subCategory", "")
            if subcat in HARD_SOAK_SUBCATS or e.get("category") in ("healer_cd", "external"):
                hard_soak_by_ab[(ph, ab_k)][sk_key] += 1
            if e.get("category") == "external":
                for r in e.get("recipients") or []:
                    r_spec = zh_spec(f"{r['class']}:{r['spec']}")
                    ext_targets_by_ab[(ph, ab_k)][(sk_key, r_spec)] += 1
            if sk_key == "defensive_stance":
                dur_ms = (e.get("aura") or {}).get("durationMs")
                if dur_ms and dur_ms <= 5000:
                    stance_dances[(ph, ab_k)].append(dur_ms / 1000.0)
            by_pull_actor_ab[(e["pullId"], e["caster"]["id"], ph, ab_k)].append((e["useOffsetMs"] / 1000.0, sk_key))

        for (_pid, _aid, ph, ab_k), uses in by_pull_actor_ab.items():
            if len(uses) < 2:
                continue
            uses.sort()
            seen_pairs = set()
            for i in range(len(uses)):
                for j in range(i + 1, len(uses)):
                    if uses[j][0] - uses[i][0] <= 3.0 and uses[i][1] != uses[j][1]:
                        pair = tuple(sorted((uses[i][1], uses[j][1])))
                        if pair not in seen_pairs:
                            seen_pairs.add(pair)
                            co_cast_combos[(ph, ab_k)][pair] += 1

        # Build bypass findings with spec-adjusted prevalence tier ([主流] / [常见] / [偶发])
        bypass_findings = []
        for (ph, ab_k, pr_key, outcome), recs in sorted(
            bypass_hits.items(), key=lambda kv: (-len(kv[1]), kv[0][0], kv[0][1])
        ):
            unique_pulls = len({r["pullId"] for r in recs})
            casters = Counter(r["caster"] for r in recs)
            targets = Counter(r["target"] for r in recs)
            top_caster_spec = casters.most_common(1)[0][0]
            # Denominator: pulls where the primary caster spec was actually present (or total pulls for shared racial like Stoneform)
            if pr_key in ("stoneform", "fireblood", "shadowmeld"):
                denom = len(pulls)
            else:
                denom = max(unique_pulls, spec_pull_counts.get(top_caster_spec, len(pulls)))
            rate = unique_pulls / denom if denom else 0.0

            if unique_pulls >= 2 and rate >= 0.65:
                tier = "主流"
            elif unique_pulls >= 2 and rate >= 0.30:
                tier = "常见"
            else:
                tier = "偶发"

            durs = [r["durS"] for r in recs if r["durS"] is not None]
            ab_zh, ab_en, ab_sid = resolve_ability(ab_k)
            bypass_findings.append(
                {
                    "phase": ph,
                    "abilityKey": ab_k,
                    "abilityName": ab_en,
                    "abilityNameZh": ab_zh,
                    "abilitySpellId": ab_sid,
                    "probeKey": pr_key,
                    "probeZh": recs[0]["probeZh"],
                    "probeSpellId": probe_id_by_key.get(pr_key),
                    "outcomeKey": outcome,
                    "outcomeZh": OUTCOME_ZH[outcome],
                    "tier": tier,
                    "count": len(recs),
                    "pulls": unique_pulls,
                    "specPulls": denom,
                    "specRate": round(rate, 2),
                    "topCasters": [[c, n] for c, n in casters.most_common(3)],
                    "topTargets": [[tg, n] for tg, n in targets.most_common(3)],
                    "medianDurS": round(median(durs), 2) if durs else None,
                    "partyHitsDist": dict(Counter(cast_party_hits.get((ph, ab_k), []))),
                }
            )

        # Hard-soak findings with discrete intensity tier
        hard_soak_findings = []
        for (ph, ab_k), sk_cnt in sorted(
            hard_soak_by_ab.items(), key=lambda kv: -sum(kv[1].values())
        ):
            total_uses = sum(sk_cnt.values())
            avg_per_pull = total_uses / len(pulls)
            if total_uses < max(3, len(pulls)):
                continue
            intensity = "核心高压" if avg_per_pull >= 6.0 else "常规高压"
            ab_zh, ab_en, ab_sid = resolve_ability(ab_k)
            hard_soak_findings.append(
                {
                    "phase": ph,
                    "abilityKey": ab_k,
                    "abilityName": ab_en,
                    "abilityNameZh": ab_zh,
                    "abilitySpellId": ab_sid,
                    "intensity": intensity,
                    "totalHardSoakUses": total_uses,
                    "avgPerPull": round(avg_per_pull, 1),
                    "topSkills": [
                        {
                            "skillKey": sk,
                            "nameZh": def_skill_zh_by_key.get(sk, sk),
                            "spellId": def_skill_id_by_key.get(sk),
                            "count": v,
                        }
                        for sk, v in sk_cnt.most_common(5)
                    ],
                    "topExternals": [
                        {
                            "skillKey": sk,
                            "nameZh": def_skill_zh_by_key.get(sk, sk),
                            "spellId": def_skill_id_by_key.get(sk),
                            "targetSpecZh": r_sp,
                            "count": v,
                        }
                        for (sk, r_sp), v in ext_targets_by_ab[(ph, ab_k)].most_common(3)
                    ],
                }
            )

        # Detect cross-phase strategy shifts (same ability: hard-soak in one phase, cancel/bypass in another)
        phase_shifts = []
        ab_phases_hard = defaultdict(set)
        ab_phases_cancel = defaultdict(set)
        for h in hard_soak_findings:
            if h["avgPerPull"] >= 5.0:
                ab_phases_hard[h["abilityKey"]].add(h["phase"])
        for f in bypass_findings:
            if f["tier"] in ("主流", "常见") and f["outcomeKey"] == "party_zero_cancel":
                ab_phases_cancel[f["abilityKey"]].add(f["phase"])
        for ab_k in set(ab_phases_hard) & set(ab_phases_cancel):
            hard_phs = sorted(ab_phases_hard[ab_k] - ab_phases_cancel[ab_k])
            cancel_phs = sorted(ab_phases_cancel[ab_k])
            if hard_phs and cancel_phs:
                ab_zh, ab_en, ab_sid = resolve_ability(ab_k)
                phase_shifts.append(
                    {
                        "abilityKey": ab_k,
                        "abilityName": ab_en,
                        "abilityNameZh": ab_zh,
                        "abilitySpellId": ab_sid,
                        "hardPhases": hard_phs,
                        "cancelPhases": cancel_phs,
                    }
                )

        # Co-cast combos (require >= 3 occurrences & >= 40% of pulls to avoid 1-off noise)
        combos_out = []
        for (ph, ab_k), pcnt in co_cast_combos.items():
            ab_zh, ab_en, ab_sid = resolve_ability(ab_k)
            for pair, cnt in pcnt.most_common(3):
                if cnt >= max(3, round(len(pulls) * 0.4)):
                    combos_out.append(
                        {
                            "phase": ph,
                            "abilityKey": ab_k,
                            "abilityName": ab_en,
                            "abilityNameZh": ab_zh,
                            "abilitySpellId": ab_sid,
                            "pair": [
                                {
                                    "skillKey": sk,
                                    "nameZh": def_skill_zh_by_key.get(sk, sk),
                                    "spellId": def_skill_id_by_key.get(sk),
                                }
                                for sk in pair
                            ],
                            "count": cnt,
                        }
                    )
        combos_out.sort(key=lambda x: -x["count"])

        # Short stance dances (require >= 4 occurrences)
        dances_out = []
        for (ph, ab_k), durs in stance_dances.items():
            if len(durs) >= 4:
                ab_zh, ab_en, ab_sid = resolve_ability(ab_k)
                dances_out.append(
                    {
                        "phase": ph,
                        "abilityKey": ab_k,
                        "abilityName": ab_en,
                        "abilityNameZh": ab_zh,
                        "abilitySpellId": ab_sid,
                        "skillKey": "defensive_stance",
                        "skillSpellId": def_skill_id_by_key.get("defensive_stance"),
                        "count": len(durs),
                        "medianDurS": round(median(durs), 2),
                    }
                )
        dances_out.sort(key=lambda x: -x["count"])

        boss_reports.append(
            {
                "dungeon": dungeon_zh_resolved,
                "encounterId": enc_id,
                "encounterName": enc_name,
                "encounterNameZh": enc_name_zh,
                "pullCount": len(pulls),
                "phaseMinHpMedian": {
                    str(ph): round(median(vals), 1)
                    for ph, vals in sorted(phase_min_hp.items())
                    if vals
                },
                "phasePressureTier": {
                    str(ph): pressure_tier_from_hp(median(vals))
                    for ph, vals in sorted(phase_min_hp.items())
                    if vals
                },
                "bypassFindings": bypass_findings,
                "hardSoakFindings": hard_soak_findings[:5],
                "phaseShifts": phase_shifts,
                "coCastCombos": combos_out[:4],
                "stanceDances": dances_out[:3],
            }
        )

    return {"totalBosses": len(boss_reports), "bosses": boss_reports}


def render_boss_section_md(b: dict[str, Any]) -> list[str]:
    """Render one Boss into clean zero-number semantic markdown with Spell ID anchors."""
    lines: list[str] = []
    all_phases = set(int(k) for k in b["phasePressureTier"])
    all_phases.update(f["phase"] for f in b["bypassFindings"] if f["tier"] in ("主流", "常见"))
    all_phases.update(h["phase"] for h in b["hardSoakFindings"])
    multi_phase = len(all_phases) > 1

    ph_str = " / ".join(f"P{ph} {tier}" for ph, tier in b["phasePressureTier"].items())
    lines.append(f"### {b['encounterNameZh']}（ID:{b['encounterId']} · {ph_str}）")
    lines.append("")

    # Bypass clues (only 主流 / 常见, zero raw stats!)
    main_bypass = [f for f in b["bypassFindings"] if f["tier"] in ("主流", "常见")]
    lines.append("**逃课 / 规避门道**")
    if main_bypass:
        seen = set()
        for f in main_bypass:
            dk = (f["phase"], f["probeKey"], f["abilityKey"])
            if dk in seen:
                continue
            seen.add(dk)
            casters_zh = "、".join(zh_spec(c) for c, _n in f["topCasters"])
            tgt_note = ""
            if f["probeKey"] == "blessing_of_protection":
                tgts_zh = "、".join(zh_spec(t) for t, _n in f["topTargets"])
                tgt_note = f"（主要给：{tgts_zh}）"
            ph_prefix = f"P{f['phase']} " if multi_phase else ""
            probe_ref = spell_anchor(f["probeZh"], f.get("probeSpellId"))
            ab_ref = spell_anchor(f["abilityNameZh"], f.get("abilitySpellId"))
            lines.append(
                f"- `[{f['tier']}]` {ph_prefix}{casters_zh}「{probe_ref}」→「{ab_ref}」：{f['outcomeZh']}{tgt_note}"
            )
    else:
        lines.append("- 无明显逃课技，以常规减伤与治疗抬血为主")
    lines.append("")

    # Hard-soak waves (zero raw counts!)
    lines.append("**硬吃高压波次**")
    if b["hardSoakFindings"]:
        for h in b["hardSoakFindings"][:4]:
            ph_prefix = f"P{h['phase']} " if multi_phase else ""
            ab_ref = spell_anchor(h["abilityNameZh"], h.get("abilitySpellId"))
            sks = "、".join(spell_anchor(s["nameZh"], s.get("spellId")) for s in h["topSkills"][:4])
            ext_list = [
                f"{spell_anchor(x['nameZh'], x.get('spellId'))}→{x['targetSpecZh']}"
                for x in h["topExternals"][:2]
            ]
            ext_note = f"｜外置倾斜：{'、'.join(ext_list)}" if ext_list else ""
            lines.append(
                f"- `[{h['intensity']}]` {ph_prefix}「{ab_ref}」：主交 {sks}{ext_note}"
            )
    else:
        lines.append("- 无明显扎堆硬吃波次")
    lines.append("")

    # Extra verified tech (phase shifts, co-cast combos, 3s stance dances)
    extras = []
    for ps in b["phaseShifts"]:
        hp = "/".join(f"P{x}" for x in ps["hardPhases"])
        cp = "/".join(f"P{x}" for x in ps["cancelPhases"])
        ab_ref = spell_anchor(ps["abilityNameZh"], ps.get("abilitySpellId"))
        extras.append(f"跨阶段换打法：「{ab_ref}」在 {hp} 为硬吃，到 {cp} 改为免疫单消")
    for c in b["coCastCombos"][:3]:
        ph_prefix = f"P{c['phase']} " if multi_phase else ""
        ab_ref = spell_anchor(c["abilityNameZh"], c.get("abilitySpellId"))
        p0 = spell_anchor(c["pair"][0]["nameZh"], c["pair"][0].get("spellId"))
        p1 = spell_anchor(c["pair"][1]["nameZh"], c["pair"][1].get("spellId"))
        extras.append(f"双牌绑定：{ph_prefix}{p0} + {p1} @「{ab_ref}」")
    for d in b["stanceDances"][:2]:
        ph_prefix = f"P{d['phase']} " if multi_phase else ""
        ab_ref = spell_anchor(d["abilityNameZh"], d.get("abilitySpellId"))
        st_ref = spell_anchor("防御姿态", d.get("skillSpellId"))
        extras.append(f"3 秒短切防姿舞（{st_ref}）：{ph_prefix}「{ab_ref}」")
    if extras:
        lines.append("**连招与打法切换**")
        for ex in extras:
            lines.append(f"- {ex}")
        lines.append("")

    return lines


def render_writer_brief_md(data: dict[str, Any]) -> str:
    """Clean, zero-number semantic brief for downstream guide-writing agents."""
    lines = [
        "# 11 Boss 高层门道线索单（供攻略写作使用）",
        "",
        "> 全中文 + 主 `spell:ID` 锚点，仅保留经实证的主流与常见门道（偶发单次噪音已滤除，原始统计留存于同名 JSON）。",
        "",
    ]
    cur_dungeon = None
    for b in data["bosses"]:
        if b["dungeon"] != cur_dungeon:
            cur_dungeon = b["dungeon"]
            lines.append(f"## {cur_dungeon}")
            lines.append("")
        lines.extend(render_boss_section_md(b))
    return "\n".join(lines) + "\n"


def query_radar(data: dict[str, Any], term: str) -> str:
    """Reverse-lookup any Spell ID, Chinese/English skill name, or spec across all bosses."""
    q = term.strip()
    q_low = q.casefold()
    q_int = int(q) if q.isdigit() else None

    def match_spell(sid: int | None, *names: str | None) -> bool:
        if q_int is not None and sid == q_int:
            return True
        return any(n and q_low in n.casefold() for n in names)

    hits: list[str] = []
    for b in data["bosses"]:
        boss_tag = f"{b['dungeon']} · {b['encounterNameZh']} ({b['encounterId']})"
        boss_lines: list[str] = []
        multi_phase = len(set(int(k) for k in b["phasePressureTier"]) | {f["phase"] for f in b["bypassFindings"]} | {h["phase"] for h in b["hardSoakFindings"]}) > 1

        seen = set()
        for f in b["bypassFindings"]:
            if f["tier"] not in ("主流", "常见"):
                continue
            dk = (f["phase"], f["probeKey"], f["abilityKey"])
            if dk in seen:
                continue
            casters_zh = [zh_spec(c) for c, _n in f["topCasters"]]
            casters_en = [c for c, _n in f["topCasters"]]
            if (
                match_spell(f.get("probeSpellId"), f.get("probeZh"), f.get("probeKey"))
                or match_spell(f.get("abilitySpellId"), f.get("abilityNameZh"), f.get("abilityName"), f.get("abilityKey"))
                or any(q_low in s.casefold() for s in casters_zh + casters_en)
            ):
                seen.add(dk)
                ph_prefix = f"P{f['phase']} " if multi_phase else ""
                p_ref = spell_anchor(f["probeZh"], f.get("probeSpellId"))
                a_ref = spell_anchor(f["abilityNameZh"], f.get("abilitySpellId"))
                boss_lines.append(f"  - `[逃课/{f['tier']}]` {ph_prefix}{'、'.join(casters_zh)}「{p_ref}」→「{a_ref}」：{f['outcomeZh']}")

        for h in b["hardSoakFindings"]:
            ab_hit = match_spell(h.get("abilitySpellId"), h.get("abilityNameZh"), h.get("abilityName"), h.get("abilityKey"))
            sk_hit = any(match_spell(s.get("spellId"), s.get("nameZh"), s.get("skillKey")) for s in h["topSkills"])
            ext_hit = any(
                match_spell(x.get("spellId"), x.get("nameZh"), x.get("skillKey"), x.get("targetSpecZh"))
                for x in h["topExternals"]
            )
            if ab_hit or sk_hit or ext_hit:
                ph_prefix = f"P{h['phase']} " if multi_phase else ""
                a_ref = spell_anchor(h["abilityNameZh"], h.get("abilitySpellId"))
                sks = "、".join(spell_anchor(s["nameZh"], s.get("spellId")) for s in h["topSkills"][:4])
                boss_lines.append(f"  - `[硬吃/{h['intensity']}]` {ph_prefix}「{a_ref}」：主交 {sks}")

        for c in b["coCastCombos"]:
            if (
                match_spell(c.get("abilitySpellId"), c.get("abilityNameZh"), c.get("abilityName"))
                or any(match_spell(p.get("spellId"), p.get("nameZh"), p.get("skillKey")) for p in c["pair"])
            ):
                ph_prefix = f"P{c['phase']} " if multi_phase else ""
                p0 = spell_anchor(c["pair"][0]["nameZh"], c["pair"][0].get("spellId"))
                p1 = spell_anchor(c["pair"][1]["nameZh"], c["pair"][1].get("spellId"))
                a_ref = spell_anchor(c["abilityNameZh"], c.get("abilitySpellId"))
                boss_lines.append(f"  - `[双牌绑定]` {ph_prefix}{p0} + {p1} @「{a_ref}」")

        for d in b["stanceDances"]:
            if (
                match_spell(d.get("abilitySpellId"), d.get("abilityNameZh"), d.get("abilityName"))
                or match_spell(d.get("skillSpellId"), "防御姿态", "defensive_stance", "防姿")
            ):
                ph_prefix = f"P{d['phase']} " if multi_phase else ""
                a_ref = spell_anchor(d["abilityNameZh"], d.get("abilitySpellId"))
                boss_lines.append(f"  - `[防姿舞]` {ph_prefix}「{a_ref}」")

        if boss_lines:
            hits.append(f"**{boss_tag}**")
            hits.extend(boss_lines)

    if not hits:
        return f"未找到与 `{term}` 匹配的已实证门道。\n"
    return f"# 反查结果：`{term}`\n\n" + "\n".join(hits) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Skill-to-Mechanic Tech Radar & Reverse Lookup")
    parser.add_argument("--query", help="按 Spell ID、中文/英文技能名或专精反查全部 Boss 门道")
    parser.add_argument("--boss", help="按 Encounter ID 或中文/英文名只输出单个 Boss 的纯净线索单")
    parser.add_argument("--rescan", action="store_true", help="强制重扫全部 11 Boss 缓存")
    args = parser.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    jp = OUT_DIR / "tech-radar-11bosses.json"
    mp = OUT_DIR / "tech-radar-11bosses.md"

    need_scan = args.rescan or (not args.query and not args.boss) or not jp.exists()
    if need_scan:
        res = scan_all_bosses()
        jp.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        mp.write_text(render_writer_brief_md(res), encoding="utf-8")
        if not args.query and not args.boss:
            print(f"Wrote {jp.relative_to(ROOT)} ({jp.stat().st_size:,} bytes)")
            print(f"Wrote {mp.relative_to(ROOT)} ({mp.stat().st_size:,} bytes)")
            return
    else:
        res = load_json(jp)

    if args.boss:
        bq = args.boss.strip().casefold()
        matched = [
            b for b in res["bosses"]
            if str(b["encounterId"]) == bq
            or bq in b["encounterNameZh"].casefold()
            or bq in b["encounterName"].casefold()
        ]
        if not matched:
            print(f"未找到 Boss: {args.boss}")
            return
        for b in matched:
            print("\n".join(render_boss_section_md(b)))
        return

    if args.query:
        print(query_radar(res, args.query), end="")


if __name__ == "__main__":
    main()
