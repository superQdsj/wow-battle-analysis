#!/usr/bin/env python3
"""Comprehensive confounder-controlled analysis of team survival resource coordination
on The Golden Serpent (Encounter 2139).

Integrates:
  - Cohort A: 18 full-stream +24 meta-comp pulls (Blood DK / Holy Pal / Sub Rogue / Ele Sham / Arms War)
  - Cohort B: 26 issue-18 +23/+24 meta-comp pulls (casts + damage-taken with buffs & HP)
  - Cohort C: 4 full-stream +24 + 4 issue-18 +23/+24 Resto Shaman pulls (+ 1 Resto Druid +22)
  - Pre-pull survival CD casts & CombatantInfo (data/experiments/team-survival-coordination/)

All outputs are written to results/team-survival-coordination/ and traceable to raw
WCL files via file#JSON Pointer refs.
"""
from __future__ import annotations

import json
import math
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
HEAVY_SLAMS = 1310755

SOULCOILER_ITEM_ID = 270162
FELHEART_ITEM_ID = 250255

# Empirical cooldown bounds (ms) verified from 44 meta pulls & client mechanics.
# cd_min_ms = shortest observed / talented CD; cd_max_ms = untalented / upper bound CD.
CD_BOUNDS = {
    'avenging_wrath': (90000, 90000, 31884, 18000),
    'aura_mastery': (150000, 180000, 31821, 8000),
    'soulcoiler': (120000, 120000, 1291894, 20000),
    'amz': (240000, 240000, 51052, 6000),
    'rallying_cry': (180000, 180000, 97462, 10000),
    'sacrifice': (120000, 120000, 6940, 12000),
    'lay_on_hands': (130000, 420000, 633, 0),
    'divine_shield': (210000, 300000, 642, 8000),
    'astral_shift': (90000, 120000, 108271, 12000),
    'earth_elemental': (180000, 300000, 198103, 30000),
    'cloak_of_shadows': (120000, 120000, 31224, 5000),
    'evasion': (120000, 120000, 5277, 10000),
    'die_by_the_sword': (120000, 120000, 118038, 8000),
    'holy_bulwark': (24000, 60000, 432459, 20000),
    'divine_protection': (42000, 60000, 498, 8000),
}


def fisher_exact_two_sided(a: int, b: int, c: int, d: int) -> float:
    """Exact two-sided Fisher test p-value for 2x2 table [[a, b], [c, d]] using stdlib math.comb."""
    n = a + b + c + d
    r1 = a + b
    c1 = a + c
    if n == 0 or r1 == 0 or c1 == 0 or r1 == n or c1 == n:
        return 1.0

    def hyper(x):
        return math.comb(r1, x) * math.comb(n - r1, c1 - x) / math.comb(n, c1)

    p_obs = hyper(a)
    lo = max(0, r1 + c1 - n)
    hi = min(r1, c1)
    p = sum(hyper(x) for x in range(lo, hi + 1) if hyper(x) <= p_obs + 1e-12)
    return min(1.0, p)


def mantel_haenszel(strata: list[tuple[int, int, int, int]]) -> tuple[float | None, float | None]:
    """Compute Mantel-Haenszel pooled Odds Ratio and Cochran-Mantel-Haenszel chi2 p-value.
    Each stratum is (a, b, c, d): exposed_yes, exposed_no, unexposed_yes, unexposed_no.
    """
    num_or = 0.0
    den_or = 0.0
    num_chi = 0.0
    var_chi = 0.0
    for a, b, c, d in strata:
        n = a + b + c + d
        if n <= 1:
            continue
        r1, r2 = a + b, c + d
        c1, c2 = a + c, b + d
        if r1 == 0 or r2 == 0 or c1 == 0 or c2 == 0:
            continue
        num_or += (a * d) / n
        den_or += (b * c) / n
        e_a = r1 * c1 / n
        v_a = (r1 * r2 * c1 * c2) / (n * n * (n - 1))
        num_chi += (a - e_a)
        var_chi += v_a
    or_val = (num_or / den_or) if den_or > 0 else None
    if var_chi <= 0:
        return or_val, None
    z = (abs(num_chi) - 0.5) / math.sqrt(var_chi) if abs(num_chi) > 0.5 else 0.0
    p_val = math.erfc(z / math.sqrt(2.0))
    return or_val, p_val


def load_supplement() -> dict:
    supp_dir = paths.data_path('experiments', 'team-survival-coordination')
    supp = {}
    for bpath in sorted(supp_dir.glob('batch-*-response.json')):
        req = json.loads(bpath.with_name(bpath.name.replace('-response.json', '-request.json')).read_text())
        res = json.loads(bpath.read_text())['data']['reportData']
        bname = paths.display(bpath)
        for i, item in enumerate(req['batch']):
            r = res[f'r{i}']
            pp = [
                {**ev, 'ref': f'{bname}#/data/reportData/r{i}/prepull/data/{idx}'}
                for idx, ev in enumerate(r['prepull']['data'])
            ]
            ci = r['combatant']['data']
            supp[(item['code'], item['fight_id'])] = {'prepull': pp, 'combatant': ci}
    return supp


def load_pull(d: Path) -> dict:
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
                recs.append({**ev, 'ref': f'{paths.display(path)}#{collector.EVIDENCE_ROOT}/events/data/{row}'})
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


def analyze_meta_pull(p: dict, supp_entry: dict | None) -> dict:
    spec_to_id = {f"{v['subType']}:{v['spec']}": aid for aid, v in p['party'].items()}
    id_to_spec = {aid: sp for sp, aid in spec_to_id.items()}
    hpal_id = spec_to_id['Paladin:Holy']
    bdk_id = spec_to_id['DeathKnight:Blood']
    rogue_id = spec_to_id['Rogue:Subtlety']
    sham_id = spec_to_id['Shaman:Elemental']
    war_id = spec_to_id['Warrior:Arms']

    prepull_casts = supp_entry['prepull'] if supp_entry else []
    ci_list = supp_entry['combatant'] if supp_entry else []
    ci_by_id = {c['sourceID']: c for c in ci_list}

    # Check whether HPal equipped Soulcoiler Ritual Vessel or Unstable Felheart Crystal
    hpal_trinket_ids = set()
    if hpal_id in ci_by_id:
        gear = ci_by_id[hpal_id].get('gear', [])
        for idx in (12, 13):
            if len(gear) > idx and gear[idx].get('id'):
                hpal_trinket_ids.add(gear[idx]['id'])
    # Also fallback to observed casts in prepull + fight
    all_hpal_cast_ids = {
        e['abilityGameID'] for e in prepull_casts + p['streams']['casts-friendlies']
        if e['type'] == 'cast' and e.get('sourceID') == hpal_id
    }
    has_soulcoiler = (SOULCOILER_ITEM_ID in hpal_trinket_ids) or (1291894 in all_hpal_cast_ids)
    has_ci = hpal_id in ci_by_id
    soulcoiler_equip_status = 'equipped' if has_soulcoiler else ('not_equipped' if has_ci else 'unknown_equip')

    # Infer empirical per-fight CD for Astral Shift (90s vs 120s) and Aura Mastery (156s vs 180s) if observed twice
    def all_casts_of(src_id, spell_id):
        evs = [
            e for e in prepull_casts + p['streams']['casts-friendlies']
            if e['type'] == 'cast' and e.get('sourceID') == src_id and e['abilityGameID'] == spell_id
        ]
        evs.sort(key=lambda x: x['timestamp'])
        return evs

    # Check if Shaman showed <115s gap between any two Astral Shift casts (prepull+fight) -> confirms 90s Planes Traveler!
    as_all = all_casts_of(sham_id, 108271)
    as_min_gap = min(((b['timestamp'] - a['timestamp']) for a, b in zip(as_all, as_all[1:])), default=999999)
    sham_90s_confirmed = as_min_gap < 115000

    # Check if HPal showed <175s gap between any two Aura Mastery casts -> confirms ~156s AM CDR!
    am_all = all_casts_of(hpal_id, 31821)
    am_min_gap = min(((b['timestamp'] - a['timestamp']) for a, b in zip(am_all, am_all[1:])), default=999999)
    am_156s_confirmed = am_min_gap < 175000

    # Helper to build spans for fight casts
    def fight_spans(src_id, skill_key):
        _, _, spell_id, dur_ms = CD_BOUNDS[skill_key]
        casts = [
            e for e in p['streams']['casts-friendlies']
            if e['type'] == 'cast' and e.get('sourceID') == src_id and e['abilityGameID'] == spell_id
        ]
        spans = []
        if p['has_full_streams'] and skill_key in ('avenging_wrath', 'aura_mastery'):
            aura_evs = [
                e for e in p['streams']['buffs']
                if e.get('sourceID') == src_id and e.get('targetID') == src_id and e['abilityGameID'] == spell_id
            ]
            ivs = buffs.buff_intervals(aura_evs)
            for c in casts:
                matched = [iv for iv in ivs if iv['start'] is not None and abs(iv['start'] - c['timestamp']) <= 1500]
                if matched:
                    iv = matched[0]
                    spans.append({
                        'start': iv['start'], 'end': iv['end'] if iv['end'] is not None else p['end'],
                        'cast_ts': c['timestamp'], 'cast_ref': c['ref'], 'target_id': c.get('targetID'),
                    })
                    continue
                spans.append({
                    'start': c['timestamp'], 'end': c['timestamp'] + dur_ms,
                    'cast_ts': c['timestamp'], 'cast_ref': c['ref'], 'target_id': c.get('targetID'),
                })
        else:
            for c in casts:
                spans.append({
                    'start': c['timestamp'], 'end': c['timestamp'] + dur_ms,
                    'cast_ts': c['timestamp'], 'cast_ref': c['ref'], 'target_id': c.get('targetID'),
                })
        return spans

    # Helper to compute exact CD availability at timestamp t_ref (using prepull + fight casts!)
    def cd_state_at(src_id, skill_key, t_ref):
        if skill_key == 'soulcoiler' and soulcoiler_equip_status != 'equipped':
            return soulcoiler_equip_status
        cd_min, cd_max, spell_id, _ = CD_BOUNDS[skill_key]
        if skill_key == 'astral_shift' and sham_90s_confirmed:
            cd_max = 90000
        if skill_key == 'aura_mastery' and am_156s_confirmed:
            cd_max = 156000
        # Look for most recent cast strictly before this wave's decision window (t_ref - 3500ms)
        prior = [e for e in all_casts_of(src_id, spell_id) if e['timestamp'] < t_ref - 3500]
        if not prior:
            # No cast since fight_start! If elapsed since fight_start >= cd_max, definitely ready (keystones reset CDs at start)
            # In M+, all CDs reset when keystone starts (fight_start), so never cast since fight_start => KNOWN READY!
            if supp_entry is not None:
                return 'ready'
            return 'unknown_prepull'
        last = prior[-1]
        elapsed = t_ref - last['timestamp']
        if elapsed < cd_min - 1500:  # small 1.5s tolerance for ticks during cast
            return 'on_cooldown'
        if elapsed < cd_max - 1500:
            return 'uncertain_talent_cd'
        return 'ready'

    # Collect fight spans
    spans = {
        'avenging_wrath': fight_spans(hpal_id, 'avenging_wrath'),
        'aura_mastery': fight_spans(hpal_id, 'aura_mastery'),
        'soulcoiler': fight_spans(hpal_id, 'soulcoiler'),
        'holy_bulwark': fight_spans(hpal_id, 'holy_bulwark'),
        'sacrifice': fight_spans(hpal_id, 'sacrifice'),
        'lay_on_hands': fight_spans(hpal_id, 'lay_on_hands'),
        'divine_protection': fight_spans(hpal_id, 'divine_protection'),
        'divine_shield': fight_spans(hpal_id, 'divine_shield'),
        'amz': fight_spans(bdk_id, 'amz'),
        'rallying_cry': fight_spans(war_id, 'rallying_cry'),
        'astral_shift': fight_spans(sham_id, 'astral_shift'),
        'earth_elemental': fight_spans(sham_id, 'earth_elemental'),
        'cloak_of_shadows': fight_spans(rogue_id, 'cloak_of_shadows'),
        'evasion': fight_spans(rogue_id, 'evasion'),
        'die_by_the_sword': fight_spans(war_id, 'die_by_the_sword'),
    }

    # Check deaths (overkill > 0) across entire fight
    deaths = []
    for e in p['streams']['damage-taken']:
        if e.get('overkill', 0) > 0 and e.get('targetID') in id_to_spec:
            deaths.append({
                't_s': round((e['timestamp'] - p['start']) / 1000.0, 2),
                'target': id_to_spec[e['targetID']],
                'ability': p['names'].get(e['abilityGameID'], str(e['abilityGameID'])),
                'amount': e.get('amount', 0),
                'overkill': e.get('overkill', 0),
                'ref': e['ref'],
            })

    # Extract Gust waves
    ecasts = p['streams']['casts-enemies']
    begins = [e for e in ecasts if e['type'] == 'begincast' and e['abilityGameID'] == GUST_CAST]
    spits = [e for e in ecasts if e['type'] == 'begincast' and e['abilityGameID'] == SPIT_CAST]
    dt = p['streams']['damage-taken']
    gust_hits = [e for e in dt if e['abilityGameID'] == GUST_TICK and e.get('targetID') in p['party']]
    spit_hits = [e for e in dt if e['abilityGameID'] in (SPIT_CAST, SPIT_DOT) and e.get('targetID') in p['party']]
    healing_stream = p['streams'].get('healing', [])

    def cov_of(rep_ticks, sp_list):
        best, chosen = 0, None
        for sp in sp_list:
            c = sum(1 for ts in rep_ticks if sp['start'] <= ts <= sp['end'])
            if c > best:
                best, chosen = c, sp
        return best, chosen

    waves_out = []
    for idx, b in enumerate(begins, 1):
        t_begin = b['timestamp']
        w_hits = [e for e in gust_hits if t_begin + 1000 <= e['timestamp'] <= t_begin + 8500]
        if not w_hits:
            continue
        t_first = min(e['timestamp'] for e in w_hits)
        t_last = max(e['timestamp'] for e in w_hits)

        all_ts = sorted(e['timestamp'] for e in w_hits)
        rep_ticks = []
        for ts in all_ts:
            if not rep_ticks or ts - rep_ticks[-1] > 500:
                rep_ticks.append(ts)

        prev_spits = [s for s in spits if t_begin - 15000 <= s['timestamp'] < t_begin]
        spit_begin_ts = prev_spits[-1]['timestamp'] if prev_spits else None
        spit_targets = set()
        if spit_begin_ts is not None:
            for e in spit_hits:
                if spit_begin_ts <= e['timestamp'] <= t_first + 1000:
                    spit_targets.add(e['targetID'])

        # Healer & Team CD coverage and availability states at this wave
        ht = {}
        for k, src_id, snap_id in (
            ('avenging_wrath', hpal_id, None),
            ('aura_mastery', hpal_id, None),
            ('soulcoiler', hpal_id, '1307578'),
            ('amz', bdk_id, '145629'),
            ('rallying_cry', war_id, '97463'),
        ):
            cov, sp = cov_of(rep_ticks, spans[k])
            snap_cnt = sum(1 for h in w_hits if snap_id and snap_id in h.get('buffs', '').split('.'))
            covered = (cov >= 3) or (snap_cnt >= 10)
            state = 'used' if covered else cd_state_at(src_id, k, t_first)
            ht[k] = {
                'covered': covered,
                'ticks': cov,
                'snap_cnt': snap_cnt,
                'state': state,
                'cast_s': round((sp['cast_ts'] - p['start']) / 1000.0, 2) if sp else None,
                'cast_rel_tick1_s': round((sp['cast_ts'] - t_first) / 1000.0, 2) if sp else None,
                'cast_ref': sp['cast_ref'] if sp else None,
            }

        # Externals: Sacrifice, Lay on Hands, Holy Bulwark
        sac_list = []
        for sp in spans['sacrifice']:
            # Covers either preceding Spit Gold or Gust
            win_start = (spit_begin_ts if spit_begin_ts else t_first - 8000)
            if sp['start'] <= t_last and sp['end'] >= win_start:
                g_cov = sum(1 for ts in rep_ticks if sp['start'] <= ts <= sp['end'])
                sac_list.append({
                    'target': id_to_spec.get(sp['target_id'], '?'),
                    'cast_s': round((sp['cast_ts'] - p['start']) / 1000.0, 2),
                    'cast_ref': sp['cast_ref'],
                    'gust_ticks': g_cov,
                })
        loh_list = []
        for sp in spans['lay_on_hands']:
            win_start = (spit_begin_ts if spit_begin_ts else t_first - 8000)
            if win_start <= sp['cast_ts'] <= t_last + 2500:
                # Find target HP right before LoH if full streams
                pre_hp = None
                if p['has_full_streams']:
                    near = [
                        e for e in healing_stream + dt
                        if e.get('targetID') == sp['target_id']
                        and sp['cast_ts'] - 1500 <= e['timestamp'] <= sp['cast_ts']
                        and events.has_target_hp(e)
                    ]
                    if near:
                        last_e = max(near, key=lambda x: x['timestamp'])
                        pre_hp = round(last_e['hitPoints'] / last_e['maxHitPoints'] * 100.0, 1)
                loh_list.append({
                    'target': id_to_spec.get(sp['target_id'], '?'),
                    'cast_s': round((sp['cast_ts'] - p['start']) / 1000.0, 2),
                    'cast_ref': sp['cast_ref'],
                    'pre_hp_pct': pre_hp,
                })
        hb_list = []
        for sp in spans['holy_bulwark']:
            if sp['start'] <= t_last and sp['end'] >= t_first:
                hb_list.append({
                    'target': id_to_spec.get(sp['target_id'], '?'),
                    'cast_s': round((sp['cast_ts'] - p['start']) / 1000.0, 2),
                    'cast_ref': sp['cast_ref'],
                })

        # Per-player breakdown
        hits_by_p = defaultdict(list)
        for h in w_hits:
            hits_by_p[h['targetID']].append(h)

        players = {}
        for spec_name in ('Shaman:Elemental', 'Rogue:Subtlety', 'Warrior:Arms', 'Paladin:Holy'):
            pid = spec_to_id[spec_name]
            phits = sorted(hits_by_p[pid], key=lambda x: x['timestamp'])
            win_dt = [
                e for e in dt
                if e.get('targetID') == pid and t_first <= e['timestamp'] <= t_last + 1500 and events.has_target_hp(e)
            ]
            hp_pcts = [round(e['hitPoints'] / e['maxHitPoints'] * 100.0, 1) for e in win_dt]
            if p['has_full_streams']:
                win_hl = [
                    e for e in healing_stream
                    if e.get('targetID') == pid and t_first <= e['timestamp'] <= t_last + 1500 and events.has_target_hp(e)
                ]
                hp_pcts.extend(round(e['hitPoints'] / e['maxHitPoints'] * 100.0, 1) for e in win_hl)
            min_hp = min(hp_pcts) if hp_pcts else None

            def p_snap(aid_str):
                return sum(1 for e in phits if aid_str in e.get('buffs', '').split('.'))

            # Reactive self-heals & consumables in [t_begin - 2000, t_last + 2500]
            def cast_in_win(spell_id):
                return any(
                    e['type'] == 'cast' and e.get('sourceID') == pid and e['abilityGameID'] == spell_id
                    and t_begin - 2000 <= e['timestamp'] <= t_last + 2500
                    for e in p['streams']['casts-friendlies']
                )

            pdata = {
                'spit_gold': pid in spit_targets,
                'min_hp_pct': min_hp,
                'raw_dmg': sum(e.get('unmitigatedAmount', e.get('amount', 0) + e.get('absorbed', 0)) for e in phits),
                'actual_dmg': sum(e.get('amount', 0) for e in phits),
                'absorbed_dmg': sum(e.get('absorbed', 0) for e in phits),
                'amz_ticks': p_snap('145629'),
                'rc_ticks': p_snap('97463'),
                'soulcoil_ticks': p_snap('1307578'),
                'bulwark_ticks': p_snap('432496'),
                'sac_ticks': p_snap('6940'),
                'stoneform_ticks': p_snap('65116'),
                'liquid_luster_ticks': p_snap('1295147'),
                'health_pot': cast_in_win(1295247),
            }

            if spec_name == 'Shaman:Elemental':
                as_cov, as_sp = cov_of(rep_ticks, spans['astral_shift'])
                as_used = max(as_cov, p_snap('108271')) >= 3
                ee_cov, ee_sp = cov_of(rep_ticks, spans['earth_elemental'])
                ee_used = max(ee_cov, p_snap('381755')) >= 3
                as_state = 'used' if as_used else cd_state_at(pid, 'astral_shift', t_first)
                ee_state = 'used' if ee_used else cd_state_at(pid, 'earth_elemental', t_first)
                pdata['long_used'] = as_used or ee_used
                pdata['skills'] = {
                    'astral_shift': {'used': as_used, 'state': as_state, 'cast_ref': as_sp['cast_ref'] if as_sp else None},
                    'earth_elemental': {'used': ee_used, 'state': ee_state, 'cast_ref': ee_sp['cast_ref'] if ee_sp else None},
                }
                # Check Nature's Guardian proc in full streams
                if p['has_full_streams']:
                    pdata['natures_guardian'] = any(
                        e['type'] == 'heal' and e.get('targetID') == pid and e['abilityGameID'] == 31616
                        and t_first <= e['timestamp'] <= t_last + 2000
                        for e in healing_stream
                    )
            elif spec_name == 'Rogue:Subtlety':
                cl_cov, cl_sp = cov_of(rep_ticks, spans['cloak_of_shadows'])
                cl_used = cl_cov >= 3
                ev_cov, ev_sp = cov_of(rep_ticks, spans['evasion'])
                ev_used = max(ev_cov, p_snap('5277')) >= 3
                cl_state = 'used' if cl_used else cd_state_at(pid, 'cloak_of_shadows', t_first)
                ev_state = 'used' if ev_used else cd_state_at(pid, 'evasion', t_first)
                pdata['long_used'] = cl_used or ev_used
                pdata['feint_ticks'] = p_snap('1966')
                pdata['crimson_vial'] = cast_in_win(185311)
                pdata['skills'] = {
                    'cloak_of_shadows': {'used': cl_used, 'state': cl_state, 'cast_ref': cl_sp['cast_ref'] if cl_sp else None},
                    'evasion': {'used': ev_used, 'state': ev_state, 'cast_ref': ev_sp['cast_ref'] if ev_sp else None},
                }
            elif spec_name == 'Warrior:Arms':
                db_cov, db_sp = cov_of(rep_ticks, spans['die_by_the_sword'])
                db_used = max(db_cov, p_snap('118038')) >= 3
                db_state = 'used' if db_used else cd_state_at(pid, 'die_by_the_sword', t_first)
                pdata['long_used'] = db_used
                pdata['sr_ticks'] = p_snap('23920')
                pdata['ds_ticks'] = p_snap('386208')
                pdata['impending_victory'] = cast_in_win(202168)
                pdata['skills'] = {
                    'die_by_the_sword': {'used': db_used, 'state': db_state, 'cast_ref': db_sp['cast_ref'] if db_sp else None},
                }
            elif spec_name == 'Paladin:Holy':
                dp_cov, _ = cov_of(rep_ticks, spans['divine_protection'])
                ds_cov, _ = cov_of(rep_ticks, spans['divine_shield'])
                pdata['dp_used'] = max(dp_cov, p_snap('498')) >= 3
                pdata['ds_used'] = ds_cov >= 3
                pdata['long_used'] = pdata['ds_used']

            # Full-stream healing & absorb breakdown
            if p['has_full_streams']:
                h_hpal = h_self = a_sc = a_hb = a_oth = 0
                for e in healing_stream:
                    if e.get('targetID') != pid or not (t_first <= e['timestamp'] <= t_last + 2000):
                        continue
                    amt = e.get('amount', 0)
                    if e['type'] == 'heal':
                        if e.get('sourceID') == hpal_id:
                            h_hpal += amt
                        elif e.get('sourceID') == pid:
                            h_self += amt
                    elif e['type'] == 'absorbed':
                        aid = e['abilityGameID']
                        if aid == 1307578:
                            a_sc += amt
                        elif aid in (432607, 1239002):
                            a_hb += amt
                        elif aid != 386208:
                            a_oth += amt
                pdata['heal_hpal'] = h_hpal
                pdata['heal_self'] = h_self
                pdata['abs_soulcoil'] = a_sc
                pdata['abs_bulwark'] = a_hb
                pdata['abs_other'] = a_oth

            players[spec_name] = pdata

        waves_out.append({
            'wave': idx,
            'parity': 'odd' if idx % 2 == 1 else 'even',
            'begin_s': round((t_begin - p['start']) / 1000.0, 2),
            'begin_ref': b['ref'],
            'healer_team': ht,
            'sacrifice': sac_list,
            'lay_on_hands': loh_list,
            'holy_bulwark': hb_list,
            'players': players,
        })

    return {
        'id': f"{p['code']}-F{p['fight_id']}",
        'dir': p['dir'],
        'keystone': p['keystone'],
        'duration_s': p['duration_s'],
        'prepull_s': p['prepull_s'],
        'has_full_streams': p['has_full_streams'],
        'healer_name': p['party'][hpal_id]['name'],
        'soulcoiler_equip_status': soulcoiler_equip_status,
        'sham_90s_confirmed': sham_90s_confirmed,
        'am_156s_confirmed': am_156s_confirmed,
        'party': {f"{v['subType']}:{v['spec']}": v['name'] for v in p['party'].values()},
        'deaths': deaths,
        'waves': waves_out,
    }


def analyze_rsham_pull(p: dict) -> dict:
    """Analyze Resto Shaman pulls for cross-healer comparison."""
    spec_to_id = {f"{v['subType']}:{v['spec']}": aid for aid, v in p['party'].items()}
    rsham_id = spec_to_id['Shaman:Restoration']
    ecasts = p['streams']['casts-enemies']
    begins = [e for e in ecasts if e['type'] == 'begincast' and e['abilityGameID'] == GUST_CAST]
    dt = p['streams']['damage-taken']
    gust_hits = [e for e in dt if e['abilityGameID'] == GUST_TICK and e.get('targetID') in p['party']]
    fcasts = [e for e in p['streams']['casts-friendlies'] if e['type'] == 'cast']

    # Resto Shaman major CDs: HTT (108280, 10s), SLT (98008, 6s), Ascendance (114052, 15s), Soulcoiler (1291894, 20s)
    rsham_cds = [
        ('healing_tide', 108280, 10000),
        ('spirit_link', 98008, 6000),
        ('ascendance', 114052, 15000),
        ('soulcoiler', 1291894, 20000),
    ]
    # Non-healer DPS long CDs across diverse specs
    dps_long_ids = {
        31224: 'cloak', 5277: 'evasion', 118038: 'die_by_the_sword', 108271: 'astral_shift',
        198103: 'earth_ele', 642: 'divine_shield', 403876: 'divine_protection_ret', 184662: 'shield_of_vengeance',
        264735: 'sotf', 186265: 'turtle', 61336: 'survival_instincts', 22812: 'barkskin',
        48792: 'ibf', 48707: 'ams', 198589: 'blur',
    }
    team_other_ids = {51052: 'amz', 97462: 'rallying_cry', 196718: 'darkness'}

    waves = []
    for idx, b in enumerate(begins, 1):
        t_begin = b['timestamp']
        w_hits = [e for e in gust_hits if t_begin + 1000 <= e['timestamp'] <= t_begin + 8500]
        if not w_hits:
            continue
        t_first, t_last = min(e['timestamp'] for e in w_hits), max(e['timestamp'] for e in w_hits)
        h_active = []
        for cname, sid, dur in rsham_cds:
            if any(e.get('sourceID') == rsham_id and e['abilityGameID'] == sid and e['timestamp'] <= t_last and e['timestamp'] + dur >= t_first + 2000 for e in fcasts):
                h_active.append(cname)
        t_active = []
        for sid, cname in team_other_ids.items():
            if any(e['abilityGameID'] == sid and t_begin - 3000 <= e['timestamp'] <= t_last for e in fcasts):
                t_active.append(cname)
        dps_used = []
        for e in fcasts:
            sid = e['abilityGameID']
            if sid in dps_long_ids and e.get('sourceID') != rsham_id:
                src = p['party'].get(e.get('sourceID'), {})
                if src.get('spec') in ('Blood', 'Protection', 'Guardian', 'Vengeance', 'Brewmaster'):
                    continue
                if t_begin - 4000 <= e['timestamp'] <= t_last:
                    dps_used.append(f"{src.get('spec')}:{dps_long_ids[sid]}")
        waves.append({'wave': idx, 'healer_cds': h_active, 'team_cds': t_active, 'dps_long_cds': sorted(set(dps_used))})
    return {
        'id': f"{p['code']}-F{p['fight_id']}",
        'keystone': p['keystone'],
        'duration_s': p['duration_s'],
        'healer_name': p['party'][rsham_id]['name'],
        'party': sorted(f"{v['subType']}:{v['spec']}" for v in p['party'].values()),
        'waves': waves,
    }


def main():
    supp = load_supplement()
    wcl = paths.wcl_cache()
    full_dirs = sorted(
        p.parent for p in wcl.rglob('fights.json')
        if '2139' in p.parent.name and 'issue-18' not in str(p)
    )
    i18_dirs = sorted(
        p.parent for p in (wcl / 'issue-18-party-timelines' / 'runs').rglob('fights.json')
        if '2139' in p.parent.name
    )

    cohort_a, cohort_b, cohort_c_rsham = [], [], []
    seen = set()
    for tag, dirs in (('a', full_dirs), ('b', i18_dirs)):
        for d in dirs:
            p = load_pull(d)
            k = (p['code'], p['fight_id'], p['pull_id'])
            if k in seen:
                continue
            seen.add(k)
            specs = tuple(sorted(f"{v['subType']}:{v['spec']}" for v in p['party'].values()))
            if specs == META_COMP:
                res = analyze_meta_pull(p, supp.get((p['code'], p['fight_id'])))
                (cohort_a if tag == 'a' else cohort_b).append(res)
            elif 'Shaman:Restoration' in specs:
                cohort_c_rsham.append(analyze_rsham_pull(p))

    all_meta = cohort_a + cohort_b
    out_dir = REPO_ROOT / 'results' / 'team-survival-coordination'
    out_dir.mkdir(parents=True, exist_ok=True)
    paths.write_json(out_dir / 'full_coordination.json', {
        'cohort_a': cohort_a, 'cohort_b': cohort_b, 'cohort_c_rsham': cohort_c_rsham
    })

    print(f'Loaded Cohort A={len(cohort_a)}, Cohort B={len(cohort_b)}, Combined={len(all_meta)}, Cohort C (Resto Shaman)={len(cohort_c_rsham)}')

    # =========================================================================
    # Q1: Exact Pre-Pull Carryover vs Intentional Holding by Wave (G1..G8)
    # =========================================================================
    print('\n' + '=' * 80)
    print('Q1: HEALER & TEAM CD ALLOCATION — USED vs READY-HELD vs ON-COOLDOWN (N=44)')
    print('=' * 80)
    for k in ('avenging_wrath', 'soulcoiler', 'aura_mastery', 'amz', 'rallying_cry'):
        print(f'\n[{k}]')
        print(f"{'Wave':<5} {'N':>3} | {'Used':>6} {'ReadyHeld':>10} {'OnCD':>6} {'UncertCD':>9} {'NotEq':>6} | {'Use/(Use+Held)':>15}")
        for wn in range(1, 9):
            ws = [w for f in all_meta for w in f['waves'] if w['wave'] == wn]
            c = Counter(w['healer_team'][k]['state'] for w in ws)
            u, h = c['used'], c['ready']
            rate = f"{u}/{u+h} ({u/(u+h)*100:4.1f}%)" if (u + h) > 0 else 'n/a'
            print(f"G{wn:<4} {len(ws):>3} | {u:>6} {h:>10} {c['on_cooldown']:>6} {c['uncertain_talent_cd']:>9} {c['not_equipped']+c['unknown_equip']:>6} | {rate:>15}")

    # Check AW cast timing relative to Gust tick 1
    aw_rels = [w['healer_team']['avenging_wrath']['cast_rel_tick1_s'] for f in all_meta for w in f['waves'] if w['healer_team']['avenging_wrath']['covered'] and w['healer_team']['avenging_wrath']['cast_rel_tick1_s'] is not None]
    pre_aw = sum(1 for x in aw_rels if x <= 0)
    mid_aw = sum(1 for x in aw_rels if x > 0)
    print(f'\nAW cast timing relative to Gust Tick 1 (n={len(aw_rels)}): pre-tick1 (<=0s)={pre_aw} ({pre_aw/len(aw_rels)*100:.1f}%), mid-Gust (>0s)={mid_aw}, median={statistics.median(aw_rels):.2f}s, IQR=({sorted(aw_rels)[len(aw_rels)//4]:.2f}s .. {sorted(aw_rels)[3*len(aw_rels)//4]:.2f}s)')

    # Cohort A healing & absorb quantification
    print('\n--- Cohort A (N=18 full-stream) Healer Throughput & Shield Quantification per Wave ---')
    a_waves = [w for f in cohort_a for w in f['waves']]
    for label, pred in [
        ('AW covered (no Soulcoiler)', lambda w: w['healer_team']['avenging_wrath']['covered'] and not w['healer_team']['soulcoiler']['covered']),
        ('No AW (no Soulcoiler)', lambda w: not w['healer_team']['avenging_wrath']['covered'] and not w['healer_team']['soulcoiler']['covered']),
        ('Soulcoiler covered', lambda w: w['healer_team']['soulcoiler']['covered']),
        ('No Soulcoiler', lambda w: not w['healer_team']['soulcoiler']['covered']),
    ]:
        sub = [w for w in a_waves if pred(w)]
        hpal_heals = [sum(w['players'][sp]['heal_hpal'] for sp in ('Shaman:Elemental', 'Rogue:Subtlety', 'Warrior:Arms', 'Paladin:Holy')) / 1e6 for w in sub]
        sc_abs = [sum(w['players'][sp]['abs_soulcoil'] for sp in ('Shaman:Elemental', 'Rogue:Subtlety', 'Warrior:Arms', 'Paladin:Holy')) / 1e6 for w in sub]
        hb_abs = [sum(w['players'][sp]['abs_bulwark'] for sp in ('Shaman:Elemental', 'Rogue:Subtlety', 'Warrior:Arms', 'Paladin:Holy')) / 1e6 for w in sub]
        print(f"  {label:<28} n={len(sub):3d} | med HPal direct heal={statistics.median(hpal_heals):.2f}M | med Soulcoil abs={statistics.median(sc_abs):.2f}M | med Bulwark abs={statistics.median(hb_abs):.2f}M")

    # =========================================================================
    # Q2 & Q3: READY-ONLY & WITHIN-WAVE STRATIFIED SUBSTITUTION TESTS (N=44)
    # =========================================================================
    print('\n' + '=' * 80)
    print('Q2 & Q3: CONFOUNDER-CONTROLLED DPS LONG-CD USAGE (RESTRICTED TO KNOWN-READY CDs!)')
    print('=' * 80)

    def wave_team_cat(w):
        ht = w['healer_team']
        has_aw = ht['avenging_wrath']['covered']
        has_dr = any(ht[k]['covered'] for k in ('aura_mastery', 'soulcoiler', 'amz', 'rallying_cry'))
        if has_dr and has_aw:
            return 'AW+TeamDR'
        if has_dr:
            return 'TeamDR_only'
        if has_aw:
            return 'AW_only'
        return 'NONE'

    # Collect per-skill READY-OR-USED records: (wave_num, cat, has_aw, has_dr, has_any, used_bool, spit_gold)
    skill_specs = [
        ('Shaman:Elemental', 'astral_shift', 'Ele: Astral Shift (90s)'),
        ('Shaman:Elemental', 'earth_elemental', 'Ele: Earth Elemental (180s)'),
        ('Rogue:Subtlety', 'cloak_of_shadows', 'Rog: Cloak of Shadows (120s)'),
        ('Rogue:Subtlety', 'evasion', 'Rog: Evasion (120s)'),
        ('Warrior:Arms', 'die_by_the_sword', 'War: Die by the Sword (120s)'),
    ]

    for spec, sk, label in skill_specs:
        recs = []
        for f in all_meta:
            for w in f['waves']:
                st = w['players'][spec]['skills'][sk]['state']
                if st not in ('used', 'ready'):
                    continue
                ht = w['healer_team']
                recs.append({
                    'wave': w['wave'],
                    'cat': wave_team_cat(w),
                    'aw': ht['avenging_wrath']['covered'],
                    'dr': any(ht[k]['covered'] for k in ('aura_mastery', 'soulcoiler', 'amz', 'rallying_cry')),
                    'any': ht['avenging_wrath']['covered'] or any(ht[k]['covered'] for k in ('aura_mastery', 'soulcoiler', 'amz', 'rallying_cry')),
                    'used': st == 'used',
                    'spit': w['players'][spec]['spit_gold'],
                })
        print(f'\n--- {label} (total known-ready opportunities = {len(recs)}) ---')
        for cat in ('NONE', 'AW_only', 'TeamDR_only', 'AW+TeamDR'):
            sub = [r for r in recs if r['cat'] == cat]
            u = sum(1 for r in sub if r['used'])
            n = len(sub)
            print(f"  {cat:<12}: {u:3d}/{n:3d} ({u/n*100:5.1f}%)" if n else f"  {cat:<12}: 0/0")

        # Mantel-Haenszel controlling for wave index (G1..G8):
        # Test 1: AW_only vs NONE (pure throughput substitution!)
        strata_aw = []
        for wn in range(1, 9):
            a = sum(1 for r in recs if r['wave'] == wn and r['cat'] == 'AW_only' and r['used'])
            b = sum(1 for r in recs if r['wave'] == wn and r['cat'] == 'AW_only' and not r['used'])
            c = sum(1 for r in recs if r['wave'] == wn and r['cat'] == 'NONE' and r['used'])
            d = sum(1 for r in recs if r['wave'] == wn and r['cat'] == 'NONE' and not r['used'])
            strata_aw.append((a, b, c, d))
        or_aw, p_aw = mantel_haenszel(strata_aw)

        # Test 2: Any Team DR/Absorb (TeamDR_only + AW+TeamDR) vs NO Team DR/Absorb (NONE + AW_only)
        strata_dr = []
        for wn in range(1, 9):
            a = sum(1 for r in recs if r['wave'] == wn and r['dr'] and r['used'])
            b = sum(1 for r in recs if r['wave'] == wn and r['dr'] and not r['used'])
            c = sum(1 for r in recs if r['wave'] == wn and not r['dr'] and r['used'])
            d = sum(1 for r in recs if r['wave'] == wn and not r['dr'] and not r['used'])
            strata_dr.append((a, b, c, d))
        or_dr, p_dr = mantel_haenszel(strata_dr)

        # Test 3: Any Healer/Team CD vs NONE
        strata_any = []
        for wn in range(1, 9):
            a = sum(1 for r in recs if r['wave'] == wn and r['any'] and r['used'])
            b = sum(1 for r in recs if r['wave'] == wn and r['any'] and not r['used'])
            c = sum(1 for r in recs if r['wave'] == wn and not r['any'] and r['used'])
            d = sum(1 for r in recs if r['wave'] == wn and not r['any'] and not r['used'])
            strata_any.append((a, b, c, d))
        or_any, p_any = mantel_haenszel(strata_any)

        print(f"  Wave-stratified Mantel-Haenszel:")
        print(f"    AW_only vs NONE       : OR={or_aw:.2f} (p={p_aw:.4f})" if or_aw is not None and p_aw is not None else "    AW_only vs NONE       : n/a")
        print(f"    TeamDR vs No-TeamDR   : OR={or_dr:.2f} (p={p_dr:.4f})" if or_dr is not None and p_dr is not None else "    TeamDR vs No-TeamDR   : n/a")
        print(f"    AnyTeamCD vs NONE     : OR={or_any:.2f} (p={p_any:.4f})" if or_any is not None and p_any is not None else "    AnyTeamCD vs NONE     : n/a")

    # Within-wave breakdown for key diagnostic waves: G1, G2, G4, G5, G6, G7
    print('\n--- Key Within-Wave Stratified Tables (Ready-Only DPS Long CDs) ---')
    for wn in (1, 2, 3, 4, 5, 6, 7, 8):
        print(f'\n  [Wave G{wn}]')
        for cat in ('NONE', 'AW_only', 'TeamDR_only', 'AW+TeamDR'):
            ws = [w for f in all_meta for w in f['waves'] if w['wave'] == wn and wave_team_cat(w) == cat]
            if not ws:
                continue
            parts = []
            for spec, sk, short in (
                ('Shaman:Elemental', 'astral_shift', 'AS'),
                ('Shaman:Elemental', 'earth_elemental', 'EE'),
                ('Rogue:Subtlety', 'cloak_of_shadows', 'Clk'),
                ('Rogue:Subtlety', 'evasion', 'Eva'),
                ('Warrior:Arms', 'die_by_the_sword', 'DbtS'),
            ):
                elig = [w for w in ws if w['players'][spec]['skills'][sk]['state'] in ('used', 'ready')]
                used = sum(1 for w in elig if w['players'][spec]['skills'][sk]['state'] == 'used')
                if elig:
                    parts.append(f'{short}={used}/{len(elig)}({used/len(elig)*100:.0f}%)')
                else:
                    parts.append(f'{short}=0/0')
            print(f"    {cat:<12} (n={len(ws):2d}): " + ' | '.join(parts))

    # Pooled across ALL 5 DPS long CDs (wave-stratified MH test)
    print('\n--- POOLED ACROSS ALL 5 DPS LONG CDs (Known-Ready Opportunities, Controlling for Wave x Skill) ---')
    strata_aw_all, strata_dr_all, strata_any_all = [], [], []
    cat_tot = defaultdict(lambda: [0, 0])
    for spec, sk, _ in skill_specs:
        for wn in range(1, 9):
            a_aw = b_aw = c_aw = d_aw = 0
            a_dr = b_dr = c_dr = d_dr = 0
            a_an = b_an = c_an = d_an = 0
            for f in all_meta:
                for w in f['waves']:
                    if w['wave'] != wn:
                        continue
                    st = w['players'][spec]['skills'][sk]['state']
                    if st not in ('used', 'ready'):
                        continue
                    used = (st == 'used')
                    cat = wave_team_cat(w)
                    cat_tot[cat][0] += int(used)
                    cat_tot[cat][1] += 1
                    has_dr = cat in ('TeamDR_only', 'AW+TeamDR')
                    has_any = cat != 'NONE'
                    if cat == 'AW_only':
                        a_aw += int(used); b_aw += int(not used)
                    elif cat == 'NONE':
                        c_aw += int(used); d_aw += int(not used)
                    if has_dr:
                        a_dr += int(used); b_dr += int(not used)
                    else:
                        c_dr += int(used); d_dr += int(not used)
                    if has_any:
                        a_an += int(used); b_an += int(not used)
                    else:
                        c_an += int(used); d_an += int(not used)
            strata_aw_all.append((a_aw, b_aw, c_aw, d_aw))
            strata_dr_all.append((a_dr, b_dr, c_dr, d_dr))
            strata_any_all.append((a_an, b_an, c_an, d_an))
    for cat in ('NONE', 'AW_only', 'TeamDR_only', 'AW+TeamDR'):
        u, n = cat_tot[cat]
        print(f"  {cat:<12}: {u:3d}/{n:3d} ({u/n*100:5.1f}%)" if n else f"  {cat:<12}: 0/0")
    for lbl, st_list in (('AW_only vs NONE', strata_aw_all), ('TeamDR vs No-TeamDR', strata_dr_all), ('AnyTeamCD vs NONE', strata_any_all)):
        o, pval = mantel_haenszel(st_list)
        print(f"  Stratified MH ({lbl:<20}): OR={o:.3f}, p={pval:.5f}" if o and pval is not None else f"  {lbl}: n/a")

    # =========================================================================
    # Q4: SHORT-CD, REACTIVE SELF-HEAL, CONSUMABLE & PASSIVE PATTERNS
    # =========================================================================
    print('\n' + '=' * 80)
    print('Q4: SHORT-CD vs REACTIVE SELF-HEAL vs CONSUMABLE vs PASSIVE (N=44 & Cohort A)')
    print('=' * 80)
    all_ws = [w for f in all_meta for w in f['waves']]
    for cat in ('NONE', 'AW_only', 'TeamDR_only', 'AW+TeamDR'):
        sub = [w for w in all_ws if wave_team_cat(w) == cat]
        n = len(sub)
        fe_nc = [w for w in sub if not w['players']['Rogue:Subtlety']['skills']['cloak_of_shadows']['used']]
        fe_rate = sum(1 for w in fe_nc if w['players']['Rogue:Subtlety']['feint_ticks'] >= 4) / max(len(fe_nc), 1) * 100
        sr_rate = sum(1 for w in sub if w['players']['Warrior:Arms']['sr_ticks'] >= 4) / n * 100
        ds_rate = sum(1 for w in sub if w['players']['Warrior:Arms']['ds_ticks'] >= 4) / n * 100
        cv_rate = sum(1 for w in sub if w['players']['Rogue:Subtlety']['crimson_vial']) / n * 100
        iv_rate = sum(1 for w in sub if w['players']['Warrior:Arms']['impending_victory']) / n * 100
        hp_pot = sum(1 for w in sub if any(w['players'][sp]['health_pot'] for sp in ('Shaman:Elemental', 'Rogue:Subtlety', 'Warrior:Arms', 'Paladin:Holy'))) / n * 100
        print(f"  {cat:<12} n={n:3d} | Feint(nc)={fe_rate:5.1f}% | SR={sr_rate:5.1f}% | DefStance={ds_rate:4.1f}% | CrimVial={cv_rate:4.1f}% | ImpVic={iv_rate:4.1f}% | AnyHPot={hp_pot:4.1f}%")

    # Nature's Guardian proc rate in Cohort A by Ele personal CD & Team DR
    ng_yes_no = defaultdict(lambda: [0, 0])
    for w in a_waves:
        ele = w['players']['Shaman:Elemental']
        key = ('EleLong' if ele['long_used'] else 'NoEleLong', 'TeamDR' if wave_team_cat(w) in ('TeamDR_only', 'AW+TeamDR') else 'NoTeamDR')
        ng_yes_no[key][0] += int(ele.get('natures_guardian', False))
        ng_yes_no[key][1] += 1
    print('\n  Cohort A Ele Nature\'s Guardian (<35% passive proc) rate by layer:')
    for k, (u, n) in sorted(ng_yes_no.items()):
        print(f"    {str(k):<30}: {u:2d}/{n:2d} ({u/n*100:5.1f}%)")

    # =========================================================================
    # Q5: EXTERNAL COOLDOWN ALLOCATION (Sacrifice, Lay on Hands, Holy Bulwark)
    # =========================================================================
    print('\n' + '=' * 80)
    print('Q5: EXTERNAL COOLDOWN ALLOCATION (MATCHED WITHIN-WAVE COMPARISON, N=44)')
    print('=' * 80)
    dps_specs = ('Shaman:Elemental', 'Rogue:Subtlety', 'Warrior:Arms')

    def player_cd_bucket(pdata, spec):
        if pdata['long_used']:
            return 'active_long_cd'
        states = [v['state'] for v in pdata['skills'].values()]
        if 'ready' in states:
            return 'ready_unused'
        if 'uncertain_talent_cd' in states:
            return 'uncertain_cd'
        return 'all_on_cooldown'

    for ext_name, field in (('Blessing of Sacrifice', 'sacrifice'), ('Lay on Hands', 'lay_on_hands'), ('Holy Bulwark', 'holy_bulwark')):
        tgt_buckets = Counter()
        ctrl_buckets = Counter()
        tgt_spit = [0, 0]
        ctrl_spit = [0, 0]
        tgt_spec = Counter()
        wave_cat_cnt = Counter()
        loh_hps = []
        for f in all_meta:
            for w in f['waves']:
                for ev in w[field]:
                    tgt = ev['target']
                    if tgt not in dps_specs:
                        if ext_name == 'Lay on Hands' and ev.get('pre_hp_pct') is not None:
                            loh_hps.append((tgt, ev['pre_hp_pct']))
                        continue
                    tgt_spec[tgt] += 1
                    wave_cat_cnt[wave_team_cat(w)] += 1
                    if ext_name == 'Lay on Hands' and ev.get('pre_hp_pct') is not None:
                        loh_hps.append((tgt, ev['pre_hp_pct']))
                    tp = w['players'][tgt]
                    tgt_buckets[player_cd_bucket(tp, tgt)] += 1
                    tgt_spit[0] += int(tp['spit_gold']); tgt_spit[1] += 1
                    for other in dps_specs:
                        if other == tgt:
                            continue
                        op = w['players'][other]
                        ctrl_buckets[player_cd_bucket(op, other)] += 1
                        ctrl_spit[0] += int(op['spit_gold']); ctrl_spit[1] += 1
        print(f'\n--- {ext_name} on DPS targets (n={tgt_spit[1]}) ---')
        print(f"  Targets by spec: {dict(tgt_spec)} | Wave TeamCD: {dict(wave_cat_cnt)}")
        print(f"  Target Spit Gold rate: {tgt_spit[0]}/{tgt_spit[1]} ({tgt_spit[0]/max(tgt_spit[1],1)*100:.1f}%) vs Same-wave Other DPS: {ctrl_spit[0]}/{ctrl_spit[1]} ({ctrl_spit[0]/max(ctrl_spit[1],1)*100:.1f}%)  [Fisher p={fisher_exact_two_sided(tgt_spit[0], tgt_spit[1]-tgt_spit[0], ctrl_spit[0], ctrl_spit[1]-ctrl_spit[0]):.5f}]")
        n_t = sum(tgt_buckets.values())
        n_c = sum(ctrl_buckets.values())
        print(f"  Target personal CD state  : " + ', '.join(f"{k}={tgt_buckets[k]}({tgt_buckets[k]/max(n_t,1)*100:.1f}%)" for k in ('all_on_cooldown', 'ready_unused', 'active_long_cd', 'uncertain_cd')))
        print(f"  Same-wave other DPS state : " + ', '.join(f"{k}={ctrl_buckets[k]}({ctrl_buckets[k]/max(n_c,1)*100:.1f}%)" for k in ('all_on_cooldown', 'ready_unused', 'active_long_cd', 'uncertain_cd')))
        # Fisher test: all_on_cooldown vs not
        p_cd = fisher_exact_two_sided(tgt_buckets['all_on_cooldown'], n_t - tgt_buckets['all_on_cooldown'], ctrl_buckets['all_on_cooldown'], n_c - ctrl_buckets['all_on_cooldown'])
        p_noact = fisher_exact_two_sided(n_t - tgt_buckets['active_long_cd'], tgt_buckets['active_long_cd'], n_c - ctrl_buckets['active_long_cd'], ctrl_buckets['active_long_cd'])
        print(f"  Fisher p (target all_on_cooldown > control): {p_cd:.5f} | (target no active long CD > control): {p_noact:.5f}")
        if loh_hps:
            vals = [x[1] for x in loh_hps]
            print(f"  Cohort A LoH pre-cast HP% (n={len(vals)}): med={statistics.median(vals):.1f}%, range=({min(vals):.1f}%..{max(vals):.1f}%), vals={sorted(vals)}")

    # =========================================================================
    # Q6: SURVIVAL OUTCOMES, SCHEDULE CONSISTENCY, WITHIN-HEALER & RESTO SHAMAN
    # =========================================================================
    print('\n' + '=' * 80)
    print('Q6: SURVIVAL OUTCOMES, SCHEDULE PATTERNS, WITHIN-HEALER & RESTO SHAMAN')
    print('=' * 80)

    # 6a. Survival outcomes (min_hp_pct, <20%, <35%) by Spit Gold x TeamDR x PersonalLong x AW
    print('\n--- 6a. Per-DPS-Wave Min HP% by Defensive Layers (N=44 fights, 3 DPS x waves) ---')
    layer_stats = defaultdict(list)
    for f in all_meta:
        for w in f['waves']:
            cat = wave_team_cat(w)
            has_dr = cat in ('TeamDR_only', 'AW+TeamDR')
            has_aw = cat in ('AW_only', 'AW+TeamDR')
            for sp in dps_specs:
                pd = w['players'][sp]
                if pd['min_hp_pct'] is None:
                    continue
                layer_stats[(sp, pd['long_used'], has_dr, has_aw)].append(pd['min_hp_pct'])
    print(f"{'Spec':<17} {'PersLong':<8} {'TeamDR':<7} {'AW':<5} | {'N':>4} {'MedMinHP':>8} {'<20%':>10} {'<35%':>10}")
    for (sp, pl, dr, aw), vals in sorted(layer_stats.items()):
        if len(vals) < 5:
            continue
        lt20 = sum(1 for v in vals if v < 20.0)
        lt35 = sum(1 for v in vals if v < 35.0)
        print(f"{sp:<17} {str(pl):<8} {str(dr):<7} {str(aw):<5} | {len(vals):>4} {statistics.median(vals):7.1f}% {lt20:>3}({lt20/len(vals)*100:4.1f}%) {lt35:>3}({lt35/len(vals)*100:4.1f}%)")

    # Deaths across all 44 meta fights
    all_deaths = [(f['id'], f['keystone'], d) for f in all_meta for d in f['deaths']]
    print(f'\n--- Deaths across all 44 meta fights: {len(all_deaths)} ---')
    for fid, ks, d in all_deaths:
        print(f"  {fid} (+{ks}): t={d['t_s']}s {d['target']} killed by {d['ability']} (amt={d['amount']}, ok={d['overkill']}) [{d['ref']}]")

    # 6b. Within-healer repeated runs!
    print('\n--- 6b. Within-Healer Consistency (Same Holy Paladin across Multiple Runs) ---')
    by_healer = defaultdict(list)
    for f in all_meta:
        by_healer[f['healer_name']].append(f)
    for hname, flist in sorted(by_healer.items()):
        if len(flist) < 2:
            continue
        print(f'\n  Healer: {hname} ({len(flist)} fights)')
        for f in flist:
            sched = []
            for w in f['waves']:
                ht = w['healer_team']
                tags = []
                if ht['avenging_wrath']['covered']: tags.append('AW')
                if ht['aura_mastery']['covered']: tags.append('AM')
                if ht['soulcoiler']['covered']: tags.append('SC')
                if ht['amz']['covered']: tags.append('AMZ')
                if ht['rallying_cry']['covered']: tags.append('RC')
                dps_cnt = sum(1 for sp in dps_specs if w['players'][sp]['long_used'])
                sched.append(f"G{w['wave']}:{'+'.join(tags) or '-'}({dps_cnt}D)")
            print(f"    {f['id']} (+{f['keystone']}, {f['duration_s']}s): " + ' | '.join(sched))

    # 6c. Cross-healer comparison: Resto Shaman (Cohort C)
    print(f'\n--- 6c. Cross-Healer Comparison: Resto Shaman (N={len(cohort_c_rsham)}) ---')
    for f in cohort_c_rsham:
        sched = []
        for w in f['waves']:
            tags = [x[:3].upper() for x in w['healer_cds'] + w['team_cds']]
            sched.append(f"G{w['wave']}:{'+'.join(tags) or '-'}({len(w['dps_long_cds'])}D)")
        print(f"  {f['id']} (+{f['keystone']}, {f['healer_name']}): " + ' | '.join(sched))

    # 6d. Archetypes & Counterexamples across all 44 meta fights
    print('\n--- 6d. Schedule Archetypes across 44 Meta Fights ---')
    arch = Counter()
    g1_healer_fights = []
    for f in all_meta:
        w1 = f['waves'][0]
        w2 = f['waves'][1]
        g1_has_t = wave_team_cat(w1) != 'NONE'
        g2_has_t = wave_team_cat(w2) != 'NONE'
        g1_dps = sum(1 for sp in dps_specs if w1['players'][sp]['long_used'])
        arch[(g1_has_t, g2_has_t, g1_dps >= 2)] += 1
        if g1_has_t:
            g1_healer_fights.append((f['id'], f['keystone'], wave_team_cat(w1), g1_dps, [k for k in ('avenging_wrath', 'aura_mastery', 'soulcoiler', 'amz', 'rallying_cry') if w1['healer_team'][k]['covered']]))
    print('  (G1_HasTeamCD, G2_HasTeamCD, G1_DPS>=2):', dict(arch))
    print(f'  Counterexamples — Fights WITH Healer/Team CD on G1 ({len(g1_healer_fights)}):')
    for row in g1_healer_fights:
        print('   ', row)


if __name__ == '__main__':
    main()
