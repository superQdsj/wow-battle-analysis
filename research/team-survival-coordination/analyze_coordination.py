#!/usr/bin/env python3
"""Exploratory analysis of healer & team survival resource coordination on Golden Serpent (2139).

Reads local offline WCL caches via battle_analysis.paths (read-only), reconstructs per-fight,
per-wave (G1..G8 Serpentine Gust + S1..S8 Spit Gold + opener Heavy Slams) timelines for:
  - Cohort A: 18 full-stream +24 meta-comp pulls (Blood DK / Holy Pal / Sub Rogue / Ele Sham / Arms War)
  - Cohort B: 26 issue-18 +23/+24 meta-comp pulls (casts + damage-taken with buffs & HP)
  - Cohort C: 7 full-stream alternate-comp / alternate-healer pulls (4 Resto Shaman, 1 Resto Druid, 2 other Holy Pal)

Outputs structured JSON + summary diagnostics to results/team-survival-coordination/.
"""
from __future__ import annotations

import json
import statistics
from collections import Counter, defaultdict
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from battle_analysis import buffs, collector, events, paths

META_COMP = (
    'DeathKnight:Blood',
    'Paladin:Holy',
    'Rogue:Subtlety',
    'Shaman:Elemental',
    'Warrior:Arms',
)

GUST_CAST = 1311987
GUST_TICK = 1311988
SPIT_CAST = 265773
SPIT_DOT = 1312104
LUCRE_CAST = 265923
HEAVY_SLAMS = 1310755

# Empirical durations (ms) verified from full-stream buff intervals & knowledge base.
SKILL_META = {
    # Healer throughput / team DR / team absorb
    'avenging_wrath': {'cast': 31884, 'aura': 31884, 'dur_ms': 18000, 'cd_min_ms': 90000, 'cd_max_ms': 90000, 'role': 'healer_throughput'},
    'aura_mastery': {'cast': 31821, 'aura': 31821, 'dur_ms': 8000, 'cd_min_ms': 150000, 'cd_max_ms': 180000, 'role': 'healer_team_dr'},
    'soulcoiler': {'cast': 1291894, 'aura': 1307578, 'dur_ms': 20000, 'cd_min_ms': 120000, 'cd_max_ms': 120000, 'role': 'healer_team_absorb'},
    'holy_bulwark': {'cast': 432459, 'aura': 432496, 'dur_ms': 20000, 'cd_min_ms': 24000, 'cd_max_ms': 60000, 'role': 'healer_external_absorb'},
    # Healer externals
    'sacrifice': {'cast': 6940, 'aura': 6940, 'dur_ms': 12000, 'cd_min_ms': 120000, 'cd_max_ms': 120000, 'role': 'healer_external_dr'},
    'lay_on_hands': {'cast': 633, 'aura': None, 'dur_ms': 0, 'cd_min_ms': 130000, 'cd_max_ms': 420000, 'role': 'healer_external_heal'},
    'bop': {'cast': 1022, 'aura': 1022, 'dur_ms': 10000, 'cd_min_ms': 210000, 'cd_max_ms': 300000, 'role': 'healer_external_phys_imm'},
    # Healer personal
    'divine_protection': {'cast': 498, 'aura': 498, 'dur_ms': 8000, 'cd_min_ms': 42000, 'cd_max_ms': 60000, 'role': 'healer_personal_dr'},
    'divine_shield': {'cast': 642, 'aura': 642, 'dur_ms': 8000, 'cd_min_ms': 210000, 'cd_max_ms': 300000, 'role': 'healer_personal_imm'},
    # Party team CDs (non-healer)
    'amz': {'cast': 51052, 'aura': 145629, 'dur_ms': 6000, 'cd_min_ms': 240000, 'cd_max_ms': 240000, 'role': 'party_team_dr'},
    'rallying_cry': {'cast': 97462, 'aura': 97463, 'dur_ms': 10000, 'cd_min_ms': 180000, 'cd_max_ms': 180000, 'role': 'party_team_maxhp'},
    # DPS long-CD personals
    'astral_shift': {'cast': 108271, 'aura': 108271, 'dur_ms': 12000, 'cd_min_ms': 90000, 'cd_max_ms': 120000, 'role': 'dps_long_dr'},
    'earth_elemental': {'cast': 198103, 'aura': 381755, 'dur_ms': 30000, 'cd_min_ms': 180000, 'cd_max_ms': 300000, 'role': 'dps_long_maxhp'},
    'cloak_of_shadows': {'cast': 31224, 'aura': 31224, 'dur_ms': 5000, 'cd_min_ms': 120000, 'cd_max_ms': 120000, 'role': 'dps_long_imm'},
    'evasion': {'cast': 5277, 'aura': 5277, 'dur_ms': 10000, 'cd_min_ms': 120000, 'cd_max_ms': 120000, 'role': 'dps_long_dr'},
    'die_by_the_sword': {'cast': 118038, 'aura': 118038, 'dur_ms': 8000, 'cd_min_ms': 120000, 'cd_max_ms': 120000, 'role': 'dps_long_dr'},
    # DPS short-CD personals
    'feint': {'cast': 1966, 'aura': 1966, 'dur_ms': 6000, 'cd_min_ms': 15000, 'cd_max_ms': 15000, 'role': 'dps_short_dr'},
    'spell_reflection': {'cast': 23920, 'aura': 23920, 'dur_ms': 5000, 'cd_min_ms': 25000, 'cd_max_ms': 25000, 'role': 'dps_short_dr'},
    'defensive_stance': {'cast': 386208, 'aura': 386208, 'dur_ms': None, 'cd_min_ms': 3000, 'cd_max_ms': 3000, 'role': 'dps_short_stance'},
    # Self-heals & consumables & racials
    'crimson_vial': {'cast': 185311, 'aura': 185311, 'dur_ms': 4000, 'cd_min_ms': 30000, 'cd_max_ms': 30000, 'role': 'dps_self_heal'},
    'impending_victory': {'cast': 202168, 'aura': None, 'dur_ms': 0, 'cd_min_ms': 25000, 'cd_max_ms': 25000, 'role': 'dps_self_heal'},
    'health_potion': {'cast': 1295247, 'aura': None, 'dur_ms': 0, 'cd_min_ms': 300000, 'cd_max_ms': 300000, 'role': 'consumable_heal'},
    'liquid_luster': {'cast': 1295132, 'aura': 1295147, 'dur_ms': 30000, 'cd_min_ms': 300000, 'cd_max_ms': 300000, 'role': 'consumable_vers'},
    'stoneform': {'cast': None, 'aura': 65116, 'dur_ms': 8000, 'cd_min_ms': 120000, 'cd_max_ms': 120000, 'role': 'racial_dr'},
}

RESTO_SHAMAN_SKILLS = {
    'healing_tide': {'cast': 108280, 'dur_ms': 10000, 'role': 'healer_throughput'},
    'spirit_link': {'cast': 98008, 'aura': 98008, 'dur_ms': 6000, 'role': 'healer_team_dr'},
    'ascendance': {'cast': 114052, 'aura': 114052, 'dur_ms': 15000, 'role': 'healer_throughput'},
    'soulcoiler': {'cast': 1291894, 'aura': 1307578, 'dur_ms': 20000, 'role': 'healer_team_absorb'},
}


def load_partial_pull(d: Path) -> dict:
    """Load either a full 5-stream pull or an issue-18 3-stream pull uniformly."""
    meta = collector.read_report(d / 'fights.json')
    master = collector.read_report(d / 'master-data.json')['masterData']
    parts = d.name.split('-')
    code, fight_id = parts[0], int(parts[1])
    pull_id = None if parts[3] == 'auto' else int(parts[3])
    fight, pull_rec = collector.choose_pull(meta, fight_id, pull_id, 2139)

    streams = {}
    for stem in ('casts-friendlies', 'casts-enemies', 'damage-taken', 'buffs', 'healing'):
        pages = sorted(d.glob(f'{stem}-*.json'), key=lambda p: int(p.stem.rsplit('-', 1)[1]))
        if not pages:
            continue
        recs = []
        for path in pages:
            ev_data = collector.read_report(path)['events']['data']
            for row, ev in enumerate(ev_data):
                recs.append({**ev, 'ref': f'{path.name}#{collector.EVIDENCE_ROOT}/events/data/{row}'})
        streams[stem] = sorted(recs, key=lambda e: e['timestamp'])

    actors = {a['id']: a for a in master['actors']}
    party = events.party(fight, actors)
    names = {a['gameID']: a['name'] for a in master['abilities']}
    return {
        'dir': paths.display(d),
        'code': code,
        'fight_id': fight_id,
        'pull_id': pull_rec['id'],
        'keystone': fight.get('keystoneLevel'),
        'kill': pull_rec.get('kill'),
        'fight_start': fight['startTime'],
        'start': pull_rec['startTime'],
        'end': pull_rec['endTime'],
        'duration_s': round((pull_rec['endTime'] - pull_rec['startTime']) / 1000.0, 2),
        'prepull_s': round((pull_rec['startTime'] - fight['startTime']) / 1000.0, 2),
        'party': party,
        'names': names,
        'streams': streams,
        'has_full_streams': 'buffs' in streams and 'healing' in streams,
    }


def extract_gust_waves(p: dict) -> list[dict]:
    """Identify each Serpentine Gust wave and its exact damage tick timestamps."""
    start = p['start']
    ecasts = p['streams']['casts-enemies']
    begins = [e for e in ecasts if e['type'] == 'begincast' and e['abilityGameID'] == GUST_CAST]
    spits = [e for e in ecasts if e['type'] == 'begincast' and e['abilityGameID'] == SPIT_CAST]
    dt = p['streams']['damage-taken']
    gust_hits = [e for e in dt if e['abilityGameID'] == GUST_TICK and e.get('targetID') in p['party']]
    spit_hits = [e for e in dt if e['abilityGameID'] in (SPIT_CAST, SPIT_DOT) and e.get('targetID') in p['party']]

    waves = []
    for idx, b in enumerate(begins, 1):
        t_begin = b['timestamp']
        # Gust ticks happen at [t_begin + 1500, t_begin + 8500]
        w_hits = [e for e in gust_hits if t_begin + 1000 <= e['timestamp'] <= t_begin + 8500]
        if not w_hits:
            # Boss died during begincast before first tick
            continue
        t_first = min(e['timestamp'] for e in w_hits)
        t_last = max(e['timestamp'] for e in w_hits)
        # Preceding Spit Gold begincast (within 15s before Gust begincast)
        prev_spits = [s for s in spits if t_begin - 15000 <= s['timestamp'] < t_begin]
        spit_targets = set()
        spit_begin_ts = prev_spits[-1]['timestamp'] if prev_spits else None
        if spit_begin_ts is not None:
            for e in spit_hits:
                if spit_begin_ts <= e['timestamp'] <= t_first + 1000:
                    spit_targets.add(e['targetID'])
        waves.append({
            'wave': idx,
            'parity': 'odd' if idx % 2 == 1 else 'even',
            'begin_ts': t_begin,
            'begin_s': round((t_begin - start) / 1000.0, 2),
            'begin_ref': b['ref'],
            'first_tick_ts': t_first,
            'last_tick_ts': t_last,
            'first_tick_s': round((t_first - start) / 1000.0, 2),
            'last_tick_s': round((t_last - start) / 1000.0, 2),
            'spit_begin_ts': spit_begin_ts,
            'spit_target_ids': sorted(spit_targets),
            'hits': w_hits,
        })
    return waves


def build_spans_from_buffs_or_casts(p: dict, source_id: int, skill_key: str) -> list[dict]:
    """Return list of {start, end, cast_ts, cast_ref, target_id, source} for a skill."""
    info = SKILL_META[skill_key]
    cast_id = info['cast']
    aura_id = info['aura']
    dur_ms = info['dur_ms']
    casts = [
        e for e in p['streams']['casts-friendlies']
        if e['type'] == 'cast' and e['sourceID'] == source_id and cast_id is not None and e['abilityGameID'] == cast_id
    ]
    spans = []
    if p['has_full_streams'] and aura_id is not None and skill_key in ('avenging_wrath', 'aura_mastery'):
        aura_evs = [
            e for e in p['streams']['buffs']
            if e.get('sourceID') == source_id and e.get('targetID') == source_id and e['abilityGameID'] == aura_id
        ]
        ivs = buffs.buff_intervals(aura_evs)
        for c in casts:
            matched = [iv for iv in ivs if iv['start'] is not None and abs(iv['start'] - c['timestamp']) <= 1500]
            if matched:
                iv = matched[0]
                end = iv['end'] if iv['end'] is not None else p['end']
                spans.append({
                    'start': iv['start'],
                    'end': end,
                    'cast_ts': c['timestamp'],
                    'cast_ref': c['ref'],
                    'target_id': c.get('targetID'),
                    'basis': 'buff_interval',
                })
            else:
                spans.append({
                    'start': c['timestamp'],
                    'end': c['timestamp'] + (dur_ms or 0),
                    'cast_ts': c['timestamp'],
                    'cast_ref': c['ref'],
                    'target_id': c.get('targetID'),
                    'basis': 'cast_plus_empirical_dur',
                })
    else:
        for c in casts:
            spans.append({
                'start': c['timestamp'],
                'end': c['timestamp'] + (dur_ms or 0),
                'cast_ts': c['timestamp'],
                'cast_ref': c['ref'],
                'target_id': c.get('targetID'),
                'basis': 'cast_plus_empirical_dur',
            })
    return spans


def analyze_meta_fight(p: dict) -> dict:
    """Build complete wave-by-wave survival coordination matrix for one meta-comp fight."""
    spec_to_id = {f"{info['subType']}:{info['spec']}": aid for aid, info in p['party'].items()}
    id_to_spec = {aid: sp for sp, aid in spec_to_id.items()}
    hpal_id = spec_to_id['Paladin:Holy']
    bdk_id = spec_to_id['DeathKnight:Blood']
    rogue_id = spec_to_id['Rogue:Subtlety']
    sham_id = spec_to_id['Shaman:Elemental']
    war_id = spec_to_id['Warrior:Arms']

    # Build spans for healer & team & personal cast-based skills
    aw_spans = build_spans_from_buffs_or_casts(p, hpal_id, 'avenging_wrath')
    am_spans = build_spans_from_buffs_or_casts(p, hpal_id, 'aura_mastery')
    sc_spans = build_spans_from_buffs_or_casts(p, hpal_id, 'soulcoiler')
    hb_spans = build_spans_from_buffs_or_casts(p, hpal_id, 'holy_bulwark')
    sac_spans = build_spans_from_buffs_or_casts(p, hpal_id, 'sacrifice')
    loh_spans = build_spans_from_buffs_or_casts(p, hpal_id, 'lay_on_hands')
    dp_spans = build_spans_from_buffs_or_casts(p, hpal_id, 'divine_protection')
    ds_spans = build_spans_from_buffs_or_casts(p, hpal_id, 'divine_shield')
    amz_spans = build_spans_from_buffs_or_casts(p, bdk_id, 'amz')
    rc_spans = build_spans_from_buffs_or_casts(p, war_id, 'rallying_cry')

    dps_casts = {
        'Shaman:Elemental': {
            'astral_shift': build_spans_from_buffs_or_casts(p, sham_id, 'astral_shift'),
            'earth_elemental': build_spans_from_buffs_or_casts(p, sham_id, 'earth_elemental'),
            'liquid_luster': build_spans_from_buffs_or_casts(p, sham_id, 'liquid_luster'),
            'health_potion': build_spans_from_buffs_or_casts(p, sham_id, 'health_potion'),
        },
        'Rogue:Subtlety': {
            'cloak_of_shadows': build_spans_from_buffs_or_casts(p, rogue_id, 'cloak_of_shadows'),
            'evasion': build_spans_from_buffs_or_casts(p, rogue_id, 'evasion'),
            'feint': build_spans_from_buffs_or_casts(p, rogue_id, 'feint'),
            'crimson_vial': build_spans_from_buffs_or_casts(p, rogue_id, 'crimson_vial'),
            'health_potion': build_spans_from_buffs_or_casts(p, rogue_id, 'health_potion'),
        },
        'Warrior:Arms': {
            'die_by_the_sword': build_spans_from_buffs_or_casts(p, war_id, 'die_by_the_sword'),
            'spell_reflection': build_spans_from_buffs_or_casts(p, war_id, 'spell_reflection'),
            'impending_victory': build_spans_from_buffs_or_casts(p, war_id, 'impending_victory'),
            'liquid_luster': build_spans_from_buffs_or_casts(p, war_id, 'liquid_luster'),
            'health_potion': build_spans_from_buffs_or_casts(p, war_id, 'health_potion'),
        },
    }

    waves = extract_gust_waves(p)
    wave_rows = []

    def ticks_covered_by_spans(tick_ts_list, spans):
        best = 0
        matched_span = None
        for sp in spans:
            cnt = sum(1 for ts in tick_ts_list if sp['start'] <= ts <= sp['end'])
            if cnt > best:
                best = cnt
                matched_span = sp
        return best, matched_span

    def cd_state(t_ref, spans, skill_key):
        """Determine CD state at t_ref using ONLY within-fight prior casts."""
        prev = [sp for sp in spans if sp['cast_ts'] < t_ref - 2500]
        if not prev:
            return 'unknown_prepull'
        last = max(prev, key=lambda x: x['cast_ts'])
        elapsed = t_ref - last['cast_ts']
        meta = SKILL_META[skill_key]
        if elapsed < meta['cd_min_ms']:
            return 'on_cooldown'
        if elapsed < meta['cd_max_ms']:
            return 'uncertain_talent_cd'
        return 'known_ready'

    # Check healing/absorb streams if available
    healing_stream = p['streams'].get('healing', [])

    for w in waves:
        # Collect unique tick times (approx 6 ticks)
        t_first, t_last = w['first_tick_ts'], w['last_tick_ts']
        # Group ticks per player
        hits_by_player = defaultdict(list)
        for h in w['hits']:
            hits_by_player[h['targetID']].append(h)

        # Representative 6 tick timestamps from all non-tank hits (cluster by 500ms)
        all_ts = sorted(h['timestamp'] for h in w['hits'])
        rep_ticks = []
        for ts in all_ts:
            if not rep_ticks or ts - rep_ticks[-1] > 500:
                rep_ticks.append(ts)

        # Healer & Team CDs covering this wave (require >=3 ticks covered or cast within wave for meaningful coverage)
        aw_cov, aw_sp = ticks_covered_by_spans(rep_ticks, aw_spans)
        am_cov, am_sp = ticks_covered_by_spans(rep_ticks, am_spans)
        sc_cov, sc_sp = ticks_covered_by_spans(rep_ticks, sc_spans)
        amz_cov_cast, amz_sp = ticks_covered_by_spans(rep_ticks, amz_spans)
        rc_cov_cast, rc_sp = ticks_covered_by_spans(rep_ticks, rc_spans)

        # Also check actual aura presence in damage-taken snapshots for Soulcoil Barrier (1307578), AMZ (145629), RC (97463), Bulwark (432496)
        def snap_count(aid_str, player_ids=None):
            c = 0
            for h in w['hits']:
                if player_ids is not None and h['targetID'] not in player_ids:
                    continue
                if aid_str in h.get('buffs', '').split('.'):
                    c += 1
            return c

        # Active Holy Bulwark primary target during wave
        hb_active = [sp for sp in hb_spans if sp['start'] <= t_last and sp['end'] >= t_first]
        hb_targets = [id_to_spec.get(sp['target_id'], '?') for sp in hb_active]

        # Active Sacrifice during wave (or Spit Gold right before wave)
        sac_active = [sp for sp in sac_spans if sp['start'] <= t_last and sp['end'] >= (w['spit_begin_ts'] or t_first - 5000)]
        sac_info = [
            {
                'target': id_to_spec.get(sp['target_id'], '?'),
                'cast_s': round((sp['cast_ts'] - p['start']) / 1000.0, 2),
                'cast_ref': sp['cast_ref'],
                'covers_gust_ticks': sum(1 for ts in rep_ticks if sp['start'] <= ts <= sp['end']),
            }
            for sp in sac_active
        ]

        # Lay on Hands during Spit->Gust window
        loh_win = [
            {
                'target': id_to_spec.get(sp['target_id'], '?'),
                'cast_s': round((sp['cast_ts'] - p['start']) / 1000.0, 2),
                'cast_ref': sp['cast_ref'],
            }
            for sp in loh_spans
            if (w['spit_begin_ts'] or t_first - 8000) <= sp['cast_ts'] <= t_last + 2500
        ]

        # Per-player survival breakdown (3 DPS + HPal)
        players_out = {}
        for spec_name in ('Shaman:Elemental', 'Rogue:Subtlety', 'Warrior:Arms', 'Paladin:Holy'):
            pid = spec_to_id[spec_name]
            phits = sorted(hits_by_player[pid], key=lambda x: x['timestamp'])
            # Min HP% during Gust ticks (and from any damage-taken event in [t_first, t_last + 1500])
            win_dt = [
                e for e in p['streams']['damage-taken']
                if e.get('targetID') == pid and t_first <= e['timestamp'] <= t_last + 1500 and events.has_target_hp(e)
            ]
            hp_pcts = [round(e['hitPoints'] / e['maxHitPoints'] * 100.0, 1) for e in win_dt]
            min_hp = min(hp_pcts) if hp_pcts else None
            # Also check healing stream for lowest HP during wave if full streams
            if p['has_full_streams']:
                win_hl = [
                    e for e in healing_stream
                    if e.get('targetID') == pid and t_first <= e['timestamp'] <= t_last + 1500 and events.has_target_hp(e)
                ]
                hl_pcts = [round(e['hitPoints'] / e['maxHitPoints'] * 100.0, 1) for e in win_hl]
                if hl_pcts:
                    min_hp = min([min_hp] + hl_pcts) if min_hp is not None else min(hl_pcts)

            raw_dmg = sum(e.get('unmitigatedAmount', e.get('amount', 0) + e.get('absorbed', 0)) for e in phits)
            actual_dmg = sum(e.get('amount', 0) for e in phits)
            abs_dmg = sum(e.get('absorbed', 0) for e in phits)
            n_ticks = len(phits)

            # Check snapshot aura ticks on this player's Gust hits
            def p_snap(aid_str):
                return sum(1 for e in phits if aid_str in e.get('buffs', '').split('.'))

            # Check Cloak of Shadows: immune hits may appear as hitType=10 or amount=0 or aura 31224
            # Better: check BOTH cast span overlap with rep_ticks AND snapshot
            pdata = {
                'spit_gold_target': pid in w['spit_target_ids'],
                'n_ticks': n_ticks,
                'min_hp_pct': min_hp,
                'raw_dmg': raw_dmg,
                'actual_dmg': actual_dmg,
                'absorbed_dmg': abs_dmg,
                'amz_ticks': p_snap('145629'),
                'rc_ticks': p_snap('97463'),
                'soulcoil_ticks': p_snap('1307578'),
                'bulwark_ticks': p_snap('432496'),
                'sac_ticks': p_snap('6940'),
                'stoneform_ticks': p_snap('65116'),
                'liquid_luster_ticks': p_snap('1295147'),
            }

            if spec_name == 'Shaman:Elemental':
                as_ticks = p_snap('108271')
                as_span_cov, as_sp = ticks_covered_by_spans(rep_ticks, dps_casts[spec_name]['astral_shift'])
                ee_ticks = p_snap('381755')
                ee_span_cov, ee_sp = ticks_covered_by_spans(rep_ticks, dps_casts[spec_name]['earth_elemental'])
                pdata['long_cd_used'] = (as_ticks >= 3 or as_span_cov >= 3 or ee_ticks >= 3 or ee_span_cov >= 3)
                pdata['long_cds'] = []
                if as_ticks >= 3 or as_span_cov >= 3:
                    pdata['long_cds'].append(f'astral_shift({max(as_ticks, as_span_cov)}/6)')
                if ee_ticks >= 3 or ee_span_cov >= 3:
                    pdata['long_cds'].append(f'earth_elemental({max(ee_ticks, ee_span_cov)}/6)')
                pdata['short_cds'] = []
                if p_snap('260881') >= 2:
                    pdata['short_cds'].append(f"spirit_wolf({p_snap('260881')}/6)")
                pdata['cd_states'] = {
                    'astral_shift': cd_state(t_first, dps_casts[spec_name]['astral_shift'], 'astral_shift'),
                    'earth_elemental': cd_state(t_first, dps_casts[spec_name]['earth_elemental'], 'earth_elemental'),
                }
            elif spec_name == 'Rogue:Subtlety':
                cl_span_cov, cl_sp = ticks_covered_by_spans(rep_ticks, dps_casts[spec_name]['cloak_of_shadows'])
                ev_ticks = p_snap('5277')
                ev_span_cov, ev_sp = ticks_covered_by_spans(rep_ticks, dps_casts[spec_name]['evasion'])
                fe_ticks = p_snap('1966')
                pdata['long_cd_used'] = (cl_span_cov >= 3 or ev_ticks >= 3 or ev_span_cov >= 3)
                pdata['long_cds'] = []
                if cl_span_cov >= 3:
                    pdata['long_cds'].append(f'cloak({cl_span_cov}/6)')
                if ev_ticks >= 3 or ev_span_cov >= 3:
                    pdata['long_cds'].append(f'evasion({max(ev_ticks, ev_span_cov)}/6)')
                pdata['short_cds'] = [f'feint({fe_ticks}/6)'] if fe_ticks >= 1 else []
                pdata['feint_ticks'] = fe_ticks
                pdata['cd_states'] = {
                    'cloak_of_shadows': cd_state(t_first, dps_casts[spec_name]['cloak_of_shadows'], 'cloak_of_shadows'),
                    'evasion': cd_state(t_first, dps_casts[spec_name]['evasion'], 'evasion'),
                }
            elif spec_name == 'Warrior:Arms':
                dbts_ticks = p_snap('118038')
                dbts_span_cov, dbts_sp = ticks_covered_by_spans(rep_ticks, dps_casts[spec_name]['die_by_the_sword'])
                sr_ticks = p_snap('23920')
                ds_ticks = p_snap('386208')
                pdata['long_cd_used'] = (dbts_ticks >= 3 or dbts_span_cov >= 3)
                pdata['long_cds'] = [f'die_by_the_sword({max(dbts_ticks, dbts_span_cov)}/6)'] if pdata['long_cd_used'] else []
                pdata['short_cds'] = []
                if sr_ticks >= 1:
                    pdata['short_cds'].append(f'spell_reflect({sr_ticks}/6)')
                if ds_ticks >= 1:
                    pdata['short_cds'].append(f'def_stance({ds_ticks}/6)')
                pdata['sr_ticks'] = sr_ticks
                pdata['ds_ticks'] = ds_ticks
                pdata['cd_states'] = {
                    'die_by_the_sword': cd_state(t_first, dps_casts[spec_name]['die_by_the_sword'], 'die_by_the_sword'),
                }
            elif spec_name == 'Paladin:Holy':
                dp_ticks = p_snap('498')
                ds_span_cov, _ = ticks_covered_by_spans(rep_ticks, ds_spans)
                pdata['long_cd_used'] = ds_span_cov >= 3
                pdata['long_cds'] = [f'divine_shield({ds_span_cov}/6)'] if ds_span_cov >= 3 else []
                pdata['short_cds'] = [f'divine_protection({dp_ticks}/6)'] if dp_ticks >= 1 else []

            # Healing / absorb totals in full-stream fights
            if p['has_full_streams']:
                h_healer = 0
                h_self = 0
                h_abs_soulcoil = 0
                h_abs_bulwark = 0
                h_abs_other = 0
                for e in healing_stream:
                    if e.get('targetID') != pid:
                        continue
                    if not (t_first <= e['timestamp'] <= t_last + 2000):
                        continue
                    amt = e.get('amount', 0)
                    if e['type'] == 'heal':
                        if e.get('sourceID') == hpal_id:
                            h_healer += amt
                        elif e.get('sourceID') == pid:
                            h_self += amt
                    elif e['type'] == 'absorbed':
                        aid = e['abilityGameID']
                        if aid == 1307578:
                            h_abs_soulcoil += amt
                        elif aid in (432607, 1239002):
                            h_abs_bulwark += amt
                        elif aid != 386208:  # exclude Warrior Defensive Stance percent-DR-as-absorb!
                            h_abs_other += amt
                pdata['heal_from_hpal'] = h_healer
                pdata['heal_self'] = h_self
                pdata['abs_soulcoil'] = h_abs_soulcoil
                pdata['abs_bulwark'] = h_abs_bulwark
                pdata['abs_other'] = h_abs_other

            players_out[spec_name] = pdata

        # Wave-level healer & team coverage summary
        # AW counts as covering if >=3/6 ticks covered; also track cast timing relative to tick 1
        aw_covered = aw_cov >= 3
        am_covered = am_cov >= 3
        sc_covered = (sc_cov >= 3) or (snap_count('1307578') >= 10)
        amz_covered = (amz_cov_cast >= 3) or (snap_count('145629') >= 10)
        rc_covered = (rc_cov_cast >= 3) or (snap_count('97463') >= 10)

        wave_rows.append({
            'wave': w['wave'],
            'parity': w['parity'],
            'begin_s': w['begin_s'],
            'begin_ref': w['begin_ref'],
            'first_tick_s': w['first_tick_s'],
            'last_tick_s': w['last_tick_s'],
            'healer_team': {
                'avenging_wrath': {
                    'covered': aw_covered,
                    'ticks': aw_cov,
                    'cast_s': round((aw_sp['cast_ts'] - p['start']) / 1000.0, 2) if aw_sp else None,
                    'cast_rel_tick1_s': round((aw_sp['cast_ts'] - t_first) / 1000.0, 2) if aw_sp else None,
                    'cast_ref': aw_sp['cast_ref'] if aw_sp else None,
                },
                'aura_mastery': {
                    'covered': am_covered,
                    'ticks': am_cov,
                    'cast_s': round((am_sp['cast_ts'] - p['start']) / 1000.0, 2) if am_sp else None,
                    'cast_ref': am_sp['cast_ref'] if am_sp else None,
                },
                'soulcoiler': {
                    'covered': sc_covered,
                    'ticks': sc_cov,
                    'snap_ticks_total': snap_count('1307578'),
                    'cast_s': round((sc_sp['cast_ts'] - p['start']) / 1000.0, 2) if sc_sp else None,
                    'cast_ref': sc_sp['cast_ref'] if sc_sp else None,
                },
                'amz': {
                    'covered': amz_covered,
                    'ticks': amz_cov_cast,
                    'snap_ticks_total': snap_count('145629'),
                    'cast_s': round((amz_sp['cast_ts'] - p['start']) / 1000.0, 2) if amz_sp else None,
                    'cast_ref': amz_sp['cast_ref'] if amz_sp else None,
                },
                'rallying_cry': {
                    'covered': rc_covered,
                    'ticks': rc_cov_cast,
                    'snap_ticks_total': snap_count('97463'),
                    'cast_s': round((rc_sp['cast_ts'] - p['start']) / 1000.0, 2) if rc_sp else None,
                    'cast_ref': rc_sp['cast_ref'] if rc_sp else None,
                },
                'holy_bulwark_targets': hb_targets,
                'sacrifice': sac_info,
                'lay_on_hands': loh_win,
            },
            'players': players_out,
        })

    return {
        'id': f"{p['code']}-F{p['fight_id']}",
        'dir': p['dir'],
        'keystone': p['keystone'],
        'duration_s': p['duration_s'],
        'prepull_s': p['prepull_s'],
        'has_full_streams': p['has_full_streams'],
        'healer_name': p['party'][hpal_id]['name'],
        'party': {f"{v['subType']}:{v['spec']}": v['name'] for v in p['party'].values()},
        'waves': wave_rows,
    }


def main():
    wcl = paths.wcl_cache()
    full_dirs = sorted(
        p.parent for p in wcl.rglob('fights.json')
        if '2139' in p.parent.name and 'issue-18' not in str(p)
    )
    i18_dirs = sorted(
        p.parent for p in (wcl / 'issue-18-party-timelines' / 'runs').rglob('fights.json')
        if '2139' in p.parent.name
    )

    cohort_a = []
    cohort_b = []
    seen = set()

    for d in full_dirs:
        p = load_partial_pull(d)
        k = (p['code'], p['fight_id'], p['pull_id'])
        if k in seen:
            continue
        seen.add(k)
        specs = tuple(sorted(f"{v['subType']}:{v['spec']}" for v in p['party'].values()))
        if specs == META_COMP:
            cohort_a.append(analyze_meta_fight(p))

    for d in i18_dirs:
        p = load_partial_pull(d)
        k = (p['code'], p['fight_id'], p['pull_id'])
        if k in seen:
            continue
        seen.add(k)
        specs = tuple(sorted(f"{v['subType']}:{v['spec']}" for v in p['party'].values()))
        if specs == META_COMP:
            cohort_b.append(analyze_meta_fight(p))

    out_dir = REPO_ROOT / 'results' / 'team-survival-coordination'
    out_dir.mkdir(parents=True, exist_ok=True)
    paths.write_json(out_dir / 'meta_timelines.json', {'cohort_a': cohort_a, 'cohort_b': cohort_b})

    def summarize_cohort(name, fights):
        print(f'\n==================== {name} (N={len(fights)} fights) ====================')
        # 1. Wave-by-wave healer & team CD distribution (G1..G8)
        print('\n--- 1. Healer & Team CD frequency by Wave (G1..G8) ---')
        print(f"{'Wave':<5} {'N':>3} | {'AW':>6} {'AM':>6} {'SoulC':>6} | {'AMZ':>6} {'RC':>6} | {'AnyTeam':>7} {'None':>6} | {'EleLong':>7} {'RogLong':>7} {'WarLong':>7} | {'AvgDPSLong':>10}")
        for wnum in range(1, 9):
            ws = [w for f in fights for w in f['waves'] if w['wave'] == wnum]
            n = len(ws)
            if not n:
                continue
            aw = sum(1 for w in ws if w['healer_team']['avenging_wrath']['covered'])
            am = sum(1 for w in ws if w['healer_team']['aura_mastery']['covered'])
            sc = sum(1 for w in ws if w['healer_team']['soulcoiler']['covered'])
            amz = sum(1 for w in ws if w['healer_team']['amz']['covered'])
            rc = sum(1 for w in ws if w['healer_team']['rallying_cry']['covered'])
            any_t = sum(1 for w in ws if any(w['healer_team'][k]['covered'] for k in ('avenging_wrath', 'aura_mastery', 'soulcoiler', 'amz', 'rallying_cry')))
            none_t = n - any_t
            ele_l = sum(1 for w in ws if w['players']['Shaman:Elemental']['long_cd_used'])
            rog_l = sum(1 for w in ws if w['players']['Rogue:Subtlety']['long_cd_used'])
            war_l = sum(1 for w in ws if w['players']['Warrior:Arms']['long_cd_used'])
            avg_dps_l = (ele_l + rog_l + war_l) / n
            print(f"G{wnum:<4} {n:>3} | {aw:>2}({aw/n*100:2.0f}%) {am:>2}({am/n*100:2.0f}%) {sc:>2}({sc/n*100:2.0f}%) | {amz:>2}({amz/n*100:2.0f}%) {rc:>2}({rc/n*100:2.0f}%) | {any_t:>3}({any_t/n*100:2.0f}%) {none_t:>2}({none_t/n*100:2.0f}%) | {ele_l:>2}({ele_l/n*100:2.0f}%) {rog_l:>2}({rog_l/n*100:2.0f}%) {war_l:>2}({war_l/n*100:2.0f}%) | {avg_dps_l:10.2f}")

        # 2. Core Hypothesis Test: DPS long-CD usage stratified by Healer/Team CD type!
        print('\n--- 2. DPS Long-CD Usage Rate by Healer/Team CD Coverage (ALL waves G1..G8) ---')
        all_ws = [w for f in fights for w in f['waves']]
        buckets = [
            ('ALL waves', lambda w: True),
            ('AW covered (any)', lambda w: w['healer_team']['avenging_wrath']['covered']),
            ('AW ONLY (no AM/SC/AMZ/RC)', lambda w: w['healer_team']['avenging_wrath']['covered'] and not any(w['healer_team'][k]['covered'] for k in ('aura_mastery', 'soulcoiler', 'amz', 'rallying_cry'))),
            ('No AW', lambda w: not w['healer_team']['avenging_wrath']['covered']),
            ('Aura Mastery covered', lambda w: w['healer_team']['aura_mastery']['covered']),
            ('Soulcoiler covered', lambda w: w['healer_team']['soulcoiler']['covered']),
            ('AMZ covered', lambda w: w['healer_team']['amz']['covered']),
            ('Rallying Cry covered', lambda w: w['healer_team']['rallying_cry']['covered']),
            ('ANY Healer/Team CD (AW/AM/SC/AMZ/RC)', lambda w: any(w['healer_team'][k]['covered'] for k in ('avenging_wrath', 'aura_mastery', 'soulcoiler', 'amz', 'rallying_cry'))),
            ('ANY Team DR/Absorb (AM/SC/AMZ/RC)', lambda w: any(w['healer_team'][k]['covered'] for k in ('aura_mastery', 'soulcoiler', 'amz', 'rallying_cry'))),
            ('NO Healer/Team CD at all', lambda w: not any(w['healer_team'][k]['covered'] for k in ('avenging_wrath', 'aura_mastery', 'soulcoiler', 'amz', 'rallying_cry'))),
        ]
        print(f"{'Condition':<38} {'Waves':>5} | {'EleLong':>8} {'RogLong':>8} {'WarLong':>8} | {'AvgDPSLong':>10} {'MedMinHP':>8}")
        for label, pred in buckets:
            sub = [w for w in all_ws if pred(w)]
            n = len(sub)
            if not n:
                continue
            ele_l = sum(1 for w in sub if w['players']['Shaman:Elemental']['long_cd_used'])
            rog_l = sum(1 for w in sub if w['players']['Rogue:Subtlety']['long_cd_used'])
            war_l = sum(1 for w in sub if w['players']['Warrior:Arms']['long_cd_used'])
            avg_l = (ele_l + rog_l + war_l) / n
            min_hps = [min(p['min_hp_pct'] for p in w['players'].values() if p['min_hp_pct'] is not None) for w in sub if any(p['min_hp_pct'] is not None for p in w['players'].values())]
            med_hp = statistics.median(min_hps) if min_hps else 0
            print(f"{label:<38} {n:>5} | {ele_l/n*100:6.1f}%  {rog_l/n*100:6.1f}%  {war_l/n*100:6.1f}%  | {avg_l:10.2f} {med_hp:7.1f}%")

        # 3. Short-CD usage vs Healer/Team CD coverage
        print('\n--- 3. DPS Short-CD Usage Rate (Feint >=4/6, SpellReflect >=4/6, DefStance >=4/6) ---')
        for label, pred in [
            ('ALL waves', lambda w: True),
            ('ANY Team DR/Absorb (AM/SC/AMZ/RC)', lambda w: any(w['healer_team'][k]['covered'] for k in ('aura_mastery', 'soulcoiler', 'amz', 'rallying_cry'))),
            ('AW covered', lambda w: w['healer_team']['avenging_wrath']['covered']),
            ('NO Healer/Team CD at all', lambda w: not any(w['healer_team'][k]['covered'] for k in ('avenging_wrath', 'aura_mastery', 'soulcoiler', 'amz', 'rallying_cry'))),
        ]:
            sub = [w for w in all_ws if pred(w)]
            n = len(sub)
            fe = sum(1 for w in sub if w['players']['Rogue:Subtlety']['feint_ticks'] >= 4)
            fe_excl_cloak = [w for w in sub if not any('cloak' in s for s in w['players']['Rogue:Subtlety']['long_cds'])]
            fe_nc = sum(1 for w in fe_excl_cloak if w['players']['Rogue:Subtlety']['feint_ticks'] >= 4)
            sr = sum(1 for w in sub if w['players']['Warrior:Arms']['sr_ticks'] >= 4)
            ds = sum(1 for w in sub if w['players']['Warrior:Arms']['ds_ticks'] >= 4)
            print(f"  {label:<38} n={n:3d} | Feint={fe/n*100:5.1f}% (non-cloak {fe_nc/max(len(fe_excl_cloak),1)*100:5.1f}%) | SR={sr/n*100:5.1f}% | DefStance={ds/n*100:5.1f}%")

        # 4. External Sacrifice target personal CD state!
        print('\n--- 4. Blessing of Sacrifice targets: had personal long CD active vs NOT active ---')
        sac_rows = []
        for f in fights:
            for w in f['waves']:
                for sc in w['healer_team']['sacrifice']:
                    tgt = sc['target']
                    if tgt in w['players']:
                        tp = w['players'][tgt]
                        sac_rows.append((f['id'], w['wave'], tgt, tp['long_cd_used'], tp['spit_gold_target'], tp['cd_states'], sc['covers_gust_ticks'], tp['min_hp_pct']))
        print(f"  Total wave-matched Sacrifices: {len(sac_rows)}")
        by_tgt = Counter(r[2] for r in sac_rows)
        no_long = sum(1 for r in sac_rows if not r[3])
        with_spit = sum(1 for r in sac_rows if r[4])
        print(f"  By target: {dict(by_tgt)} | Target had NO personal long CD: {no_long}/{len(sac_rows)} ({no_long/max(len(sac_rows),1)*100:.1f}%) | Target was Spit Gold target: {with_spit}/{len(sac_rows)} ({with_spit/max(len(sac_rows),1)*100:.1f}%)")

        # 5. Healer CD stacking patterns (how many major CDs on one wave?)
        print('\n--- 5. Co-occurrence of Healer & Team CDs on the same wave ---')
        combo_cnt = Counter()
        for w in all_ws:
            active = tuple(k for k in ('avenging_wrath', 'aura_mastery', 'soulcoiler', 'amz', 'rallying_cry') if w['healer_team'][k]['covered'])
            combo_cnt[active if active else ('NONE',)] += 1
        for combo, cnt in combo_cnt.most_common(15):
            print(f"  {cnt:3d} ({cnt/len(all_ws)*100:4.1f}%)  {' + '.join(combo)}")

    summarize_cohort('COHORT A: Full-Stream +24 Meta Comp', cohort_a)
    summarize_cohort('COHORT B: Extended issue-18 +23/+24 Meta Comp', cohort_b)
    summarize_cohort('COMBINED A+B: All +23/+24 Meta Comp', cohort_a + cohort_b)


if __name__ == '__main__':
    main()
