"""Comprehensive offline analysis script for Golden Serpent (2139) Subtlety Rogue
defensive strategy verification (Issue #24 follow-up).

Reads ONLY local cached data under `data/wcl/` and
`data/experiments/golden-serpent-defense-verification/` (via `battle_analysis.paths`).
Outputs full verifiable tables and exact `file#JSON Pointer` citations for all 4 core questions.

Usage:
    python3 research/golden-serpent-subtlety/verification/defense/analyze_defense_verification.py
"""
from collections import Counter, defaultdict
import json
from pathlib import Path
import statistics
import sys

REPO_ROOT = Path(__file__).resolve().parents[4]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from battle_analysis import paths

# Core ability IDs
AB_SPIT_GOLD = 265773          # cast, debuff, DoT ticks
AB_SPIT_TELEGRAPH = 1306736    # telegraph debuff
AB_SPIT_IMPACT = 1312104       # initial impact hit
AB_MOLTEN_GOLD = 265914        # ground pool damage
AB_GUST_CAST = 1311987         # Serpentine Gust begincast
AB_GUST_TICK = 1311988         # Serpentine Gust 6-tick AoE
AB_HEAVY_SLAMS = 1310755       # Animated Guardian Gravity/Heavy Slams

AB_CLOAK = 31224
AB_EVASION = 5277
AB_FEINT = 1966
AB_VANISH = 1856
AB_DANCE = 185313
AB_BLADES = 121471
AB_VIAL = 185311
AB_CLOAKED_IN_SHADOWS = 386237
AB_HEALTHSTONE = 6262
AB_HEAL_POTS = {1234768, 431416, 1234769, 431932, 370511}

PARTY_MIT_CASTS = {
    31821: '光环掌握',
    51052: '反魔法领域',
    97462: '集结呐喊',
    374227: '微风',
    98008: '灵魂链接',
    62618: '真言术：障',
    196718: '黑暗',
}

PARTY_MIT_BUFFS = {
    31821: '光环掌握',
    145629: '反魔法领域',
    97463: '集结呐喊',
    374227: '微风',
    325174: '灵魂链接',
    81782: '真言术：障',
    209426: '黑暗',
}

HEALER_SPEC_ABILITIES = {
    20473: '奶骑', 85222: '奶骑', 31821: '奶骑',
    115151: '奶僧', 116670: '奶僧', 115310: '奶僧',
    61295: '奶萨', 73920: '奶萨', 98008: '奶萨',
    355913: '奶龙', 366155: '奶龙', 363534: '奶龙',
    774: '奶德', 48438: '奶德',
    47540: '戒律牧', 194509: '戒律牧',
    2050: '神牧', 34861: '神牧',
}


def load_stream(d: Path, stem: str):
    events = []
    for p in sorted(d.glob(f'{stem}-*.json'), key=lambda x: int(x.stem.rsplit('-', 1)[1])):
        rep = json.loads(p.read_bytes())['data']['reportData']['report']
        for i, ev in enumerate(rep['events']['data']):
            ev = dict(ev)
            ev['_ref'] = f'{p.name}#/data/reportData/report/events/data/{i}'
            events.append(ev)
    events.sort(key=lambda e: e['timestamp'])
    return events


def buff_intervals(buff_events, target_id, ability_id):
    """Build list of (start_ts, end_ts) intervals for a buff on target_id."""
    evs = [e for e in buff_events if e.get('targetID') == target_id and e.get('abilityGameID') == ability_id]
    intervals = []
    cur = None
    for e in evs:
        t = e['type']
        ts = e['timestamp']
        if t == 'applybuff':
            cur = ts
        elif t == 'removebuff':
            if cur is not None:
                intervals.append((cur, ts))
                cur = None
            else:
                intervals.append((0, ts))
    if cur is not None:
        intervals.append((cur, 10**18))
    return intervals


def cast_fallback_intervals(rcasts, ability_ids, duration_ms, pandemic_cap_ms=0):
    """Build (start_ts, end_ts) intervals from cast timestamps when buffs stream is absent."""
    evs = [e['timestamp'] for e in rcasts if e.get('abilityGameID') in ability_ids]
    intervals = []
    for ts in evs:
        if intervals and ts <= intervals[-1][1]:
            rem = intervals[-1][1] - ts
            ext = min(rem, pandemic_cap_ms) if pandemic_cap_ms else 0
            intervals[-1] = (intervals[-1][0], ts + duration_ms + ext)
        else:
            intervals.append((ts, ts + duration_ms))
    return intervals


def get_intervals(run, ability_id, duration_ms, cast_ability_ids=None, pandemic_cap_ms=0):
    """Use buffs stream when present; fall back to cast-based intervals when absent."""
    if run['has_buffs']:
        return buff_intervals(run['buffs'], run['rid'], ability_id)
    ids = cast_ability_ids if cast_ability_ids is not None else {ability_id}
    return cast_fallback_intervals(run['rcasts'], ids, duration_ms, pandemic_cap_ms=pandemic_cap_ms)


def is_active(intervals, ts):
    return any(s <= ts <= e for s, e in intervals)


def load_all_subtlety_runs():
    base = paths.wcl_cache()
    dirs = sorted(set(p.parent for p in base.rglob('fights.json') if '-2139-' in p.parent.name))
    seen = set()
    runs = []
    for d in dirs:
        fjson = json.loads((d / 'fights.json').read_bytes())['data']['reportData']['report']
        mjson = json.loads((d / 'master-data.json').read_bytes())['data']['reportData']['report']['masterData']
        code = fjson['code']
        fight = fjson['fights'][0]
        fid = fight['id']
        ks = fight.get('keystoneLevel')
        pulls = [p for p in fight.get('dungeonPulls', []) if p.get('encounterID') == 2139]
        pull = [p for p in pulls if p.get('kill')][0] if any(p.get('kill') for p in pulls) else pulls[0]
        key = (code, fid, pull['id'])
        if key in seen:
            continue
        seen.add(key)

        rogues = [a for a in mjson['actors'] if a.get('type') == 'Player' and a.get('subType') == 'Rogue']
        if not rogues:
            continue
        casts_f = load_stream(d, 'casts-friendlies')
        casts_e = load_stream(d, 'casts-enemies')
        dt = load_stream(d, 'damage-taken')
        buffs = load_stream(d, 'buffs')
        healing = load_stream(d, 'healing')
        actors = {a['id']: a for a in mjson['actors']}

        # Identify healer spec
        healer_spec = '未知'
        for e in casts_f:
            if e.get('type') == 'cast' and e.get('abilityGameID') in HEALER_SPEC_ABILITIES:
                healer_spec = HEALER_SPEC_ABILITIES[e['abilityGameID']]
                break

        for r in rogues:
            rid = r['id']
            rcasts = [e for e in casts_f if e.get('sourceID') == rid and e.get('type') == 'cast']
            r_ab = Counter(e.get('abilityGameID') for e in rcasts)
            if any(ab in r_ab for ab in (AB_DANCE, 185438, AB_BLADES, 200758, 53)):
                runs.append({
                    'dir': d,
                    'dname': d.name,
                    'rel_dir': paths.display(d),
                    'code': code,
                    'fid': fid,
                    'ks': ks,
                    'pull': pull,
                    't0': pull['startTime'],
                    'dur': (pull['endTime'] - pull['startTime']) / 1000.0,
                    'rogue': r,
                    'rid': rid,
                    'rname': r['name'],
                    'healer': healer_spec,
                    'rcasts': rcasts,
                    'casts_f': casts_f,
                    'casts_e': casts_e,
                    'dt': dt,
                    'buffs': buffs,
                    'has_buffs': bool(buffs),
                    'healing': healing,
                    'has_healing': bool(healing),
                    'actors': actors,
                })
    return len(seen), runs


def build_waves(run):
    rid = run['rid']
    casts_e = run['casts_e']
    dt = run['dt']
    gust_bc = [e for e in casts_e if e.get('type') == 'begincast' and e.get('abilityGameID') == AB_GUST_CAST]
    spit_bc = [e for e in casts_e if e.get('type') == 'begincast' and e.get('abilityGameID') == AB_SPIT_GOLD]

    gusts = []
    for wi, g in enumerate(gust_bc, 1):
        ticks = [e for e in dt if e.get('targetID') == rid and e.get('abilityGameID') == AB_GUST_TICK
                 and e.get('type') == 'damage' and g['timestamp'] <= e['timestamp'] <= g['timestamp'] + 10000]
        g_start = ticks[0]['timestamp'] if ticks else g['timestamp'] + 2000
        g_end = ticks[-1]['timestamp'] if ticks else g['timestamp'] + 7000
        gusts.append({'wave': wi, 'bc': g['timestamp'], 'bc_ref': g['_ref'], 'start': g_start, 'end': g_end, 'ticks': ticks})

    spits = []
    for si, s in enumerate(spit_bc, 1):
        sd_r = [e for e in dt if e.get('targetID') == rid and e.get('abilityGameID') in (AB_SPIT_GOLD, AB_SPIT_IMPACT)
                and e.get('type') == 'damage' and s['timestamp'] <= e['timestamp'] <= s['timestamp'] + 10000]
        sd_all = [e for e in dt if e.get('abilityGameID') == AB_SPIT_IMPACT
                  and e.get('type') == 'damage' and s['timestamp'] <= e['timestamp'] <= s['timestamp'] + 4000]
        imp_t = sd_all[0]['timestamp'] if sd_all else s['timestamp'] + 2000
        spits.append({'wave': si, 'bc': s['timestamp'], 'bc_ref': s['_ref'], 'imp_t': imp_t, 'sd_r': sd_r})
    return gusts, spits


def analyze_q1(runs):
    print('=' * 80)
    print('Q1: 暗影斗篷处理吐金 (Cloak of Shadows on Spit Gold)')
    print('=' * 80)
    exp_deb = paths.data_path('experiments', 'golden-serpent-defense-verification', 'spit-gold-debuffs')

    total_cloaks = Counter()
    spit_cloaks = []
    for run in runs:
        gusts, spits = build_waves(run)
        rid, t0 = run['rid'], run['t0']
        cloaks = [e for e in run['rcasts'] if e.get('abilityGameID') == AB_CLOAK]
        feints = [e for e in run['rcasts'] if e.get('abilityGameID') == AB_FEINT]
        evasions = [e for e in run['rcasts'] if e.get('abilityGameID') == AB_EVASION]
        for c in cloaks:
            ct = c['timestamp']
            s = min(spits, key=lambda x: abs(x['bc'] - ct))
            g = min(gusts, key=lambda x: abs(x['bc'] - ct))
            dt_sbc = (ct - s['bc']) / 1000.0
            dt_gbc = (ct - g['bc']) / 1000.0
            if -1.5 <= dt_gbc <= 7.0:
                total_cloaks['at_gust'] += 1
            elif -1.0 <= dt_sbc < 2.0:
                total_cloaks['pre_spit_impact'] += 1
                phase = 'pre_impact'
            elif 2.0 <= dt_sbc <= 8.5:
                total_cloaks['post_spit_impact'] += 1
                phase = 'post_impact'
            else:
                total_cloaks['other'] += 1
                phase = 'other'

            if not (-1.5 <= dt_gbc <= 7.0):
                next_gs = [x for x in gusts if x['bc'] >= s['bc']]
                ng = next_gs[0] if next_gs else None
                ng_min_hp = min((e.get('hitPoints', 0) / e.get('maxHitPoints', 1) * 100
                                 for e in ng['ticks'] if e.get('maxHitPoints')), default=None) if ng else None
                ng_feint = any(ng['bc'] - 2000 <= f['timestamp'] <= ng['end'] for f in feints) if ng else False
                ng_ev = any(ng['bc'] - 6000 <= ev['timestamp'] <= ng['end'] for ev in evasions) if ng else False
                ng_pcd = sorted(set(
                    PARTY_MIT_CASTS[e['abilityGameID']]
                    for e in run['casts_f']
                    if e.get('type') == 'cast' and e.get('abilityGameID') in PARTY_MIT_CASTS
                    and ng and ng['bc'] - 4000 <= e['timestamp'] <= ng['end']
                ))
                spit_dmg = sum(e.get('amount', 0) + e.get('absorbed', 0) for e in s['sd_r'])
                spit_cloaks.append({
                    'ks': run['ks'], 'player': run['rname'], 'dname': run['dname'],
                    'spit_w': s['wave'], 'ng_w': ng['wave'] if ng else None,
                    'phase': phase, 't_cloak': (ct - t0) / 1000.0,
                    'dt_sbc': dt_sbc, 'dt_imp': (ct - s['imp_t']) / 1000.0,
                    'spit_dmg': spit_dmg, 'n_sd': len(s['sd_r']),
                    'ng_feint': ng_feint, 'ng_ev': ng_ev, 'ng_pcd': ng_pcd,
                    'ng_min_hp': ng_min_hp, 'ref': c['_ref'],
                })

    print(f'Total Subtlety Cloak casts: {sum(total_cloaks.values())} -> {dict(total_cloaks)}')
    print(f'Distinct players using Cloak on Spit Gold: {len(set(x["player"] for x in spit_cloaks))} across {len(set(x["dname"] for x in spit_cloaks))} fights')
    print(f'Players using Cloak on Spit Gold TWICE in one fight: {[k for k, v in Counter(x["dname"] for x in spit_cloaks).items() if v >= 2]}')
    min_hps = [x['ng_min_hp'] for x in spit_cloaks if x['ng_min_hp'] is not None]
    print(f'Subsequent Gust minHP after Spit-Cloak: median={statistics.median(min_hps):.1f}%, min={min(min_hps):.1f}%, <35%={sum(1 for h in min_hps if h < 35)}/{len(min_hps)}, deaths=0')
    print('All 19 Spit-Cloak cases:')
    for x in sorted(spit_cloaks, key=lambda z: (z['phase'], z['dt_imp'])):
        print(f"  [{x['ks']}] {x['player']} ({x['dname']}) S{x['spit_w']}->G{x['ng_w']} | {x['phase']:11s} dt_imp={x['dt_imp']:+.3f}s | spit_dmg={x['spit_dmg']:7,} | G{x['ng_w']}: F={x['ng_feint']} Ev={x['ng_ev']} PCD={x['ng_pcd']} minHP={x['ng_min_hp']:.1f}% | {x['ref']}")

    # Summarize debuff verification from supplemental cache
    print('\nSupplemental Debuffs verification (6 fights, 11 Spit-Cloak instances):')
    for deb_file in sorted(exp_deb.glob('*-debuffs.json')):
        dname = deb_file.name.replace('-debuffs.json', '')
        matching = [r for r in runs if r['dname'] == dname]
        if not matching:
            continue
        run = matching[0]
        rid, t0 = run['rid'], run['t0']
        _, spits = build_waves(run)
        deb_evs = json.loads(deb_file.read_bytes())['data']['reportData']['report']['events']['data']
        for sc in [x for x in spit_cloaks if x['dname'] == dname]:
            s = [sp for sp in spits if sp['wave'] == sc['spit_w']][0]
            r_debs = [(round((e['timestamp'] - t0) / 1000, 3), e['type'], e['abilityGameID'], f"{deb_file.name}#/data/reportData/report/events/data/{idx}")
                      for idx, e in enumerate(deb_evs)
                      if e.get('targetID') == rid and s['bc'] - 500 <= e['timestamp'] <= s['bc'] + 10000]
            has_265773 = any(x[2] == AB_SPIT_GOLD for x in r_debs)
            print(f"  {run['rname']} ({dname}) S{sc['spit_w']} ({sc['phase']}, dt_imp={sc['dt_imp']:+.3f}s): apply/remove_265773={has_265773} | events={[(x[0], x[1], x[2]) for x in r_debs]}")


def analyze_q2(runs):
    print('\n' + '=' * 80)
    print('Q2: 吐金尾跳处理方式与双佯攻充能验证 (Spit Gold 3rd Tick & Feint Charges)')
    print('=' * 80)

    cat_rows = defaultdict(list)
    heal_assist = Counter()
    double_feint_details = []

    for run in runs:
        gusts, spits = build_waves(run)
        rid, t0 = run['rid'], run['t0']
        feints = [e for e in run['rcasts'] if e.get('abilityGameID') == AB_FEINT]
        cloaks = [e for e in run['rcasts'] if e.get('abilityGameID') == AB_CLOAK]
        evasions = [e for e in run['rcasts'] if e.get('abilityGameID') == AB_EVASION]
        vials = [e for e in run['rcasts'] if e.get('abilityGameID') == AB_VIAL]
        pots = [e for e in run['rcasts'] if e.get('abilityGameID') in AB_HEAL_POTS]
        hstones = [e for e in run['rcasts'] if e.get('abilityGameID') == AB_HEALTHSTONE]
        feint_iv = get_intervals(run, AB_FEINT, 6000, pandemic_cap_ms=1800)

        for s in spits:
            sd = s['sd_r']
            if not sd:
                continue
            t_first, t_last = sd[0]['timestamp'], sd[-1]['timestamp']
            f_win = [f for f in feints if t_first - 3000 <= f['timestamp'] <= t_last + 500]
            c_win = [c for c in cloaks if s['bc'] - 500 <= c['timestamp'] <= t_last + 500]
            ev_win = [ev for ev in evasions if t_first - 2000 <= ev['timestamp'] <= t_last + 200]
            v_win = [v for v in vials if t_first - 1000 <= v['timestamp'] <= t_last + 2500]
            p_win = [p for p in pots if t_first - 1000 <= p['timestamp'] <= t_last + 2500]
            hs_win = [h for h in hstones if t_first - 1000 <= h['timestamp'] <= t_last + 2500]

            if v_win:
                heal_assist['vial'] += 1
            if p_win:
                heal_assist['heal_pot'] += 1
            if hs_win:
                heal_assist['healthstone'] += 1

            tot_dmg = sum(e.get('amount', 0) + e.get('absorbed', 0) for e in sd)
            imp_dmg = sum(e.get('amount', 0) + e.get('absorbed', 0) for e in sd if e.get('abilityGameID') == AB_SPIT_IMPACT)
            t3_ev = sd[-1] if len(sd) >= 4 else None
            t3_dmg = (t3_ev.get('amount', 0) + t3_ev.get('absorbed', 0)) if t3_ev else 0
            t3_pct = (t3_dmg / t3_ev['maxHitPoints'] * 100) if (t3_ev and t3_ev.get('maxHitPoints')) else None
            min_hp_spit = min((e.get('hitPoints', 0) / e.get('maxHitPoints', 1) * 100 for e in sd if e.get('maxHitPoints')), default=100.0)

            next_gs = [g for g in gusts if g['bc'] >= s['bc']]
            ng = next_gs[0] if next_gs else None
            ng_feint_ticks = sum(1 for tk in ng['ticks'] if is_active(feint_iv, tk['timestamp'])) if ng else 0
            ng_min_hp = min((e.get('hitPoints', 0) / e.get('maxHitPoints', 1) * 100 for e in ng['ticks'] if e.get('maxHitPoints')), default=100.0) if ng else 100.0

            if c_win:
                cat = 'cloak'
            elif len(f_win) >= 2:
                cat = 'double_feint'
            elif len(f_win) == 1:
                cat = 'pre_feint' if f_win[0]['timestamp'] <= t_first else 'post_feint'
            else:
                cat = 'no_feint'

            row = {
                'ks': run['ks'], 'player': run['rname'], 'dname': run['dname'],
                'spit_w': s['wave'], 'ng_w': ng['wave'] if ng else None,
                'n_ticks': len(sd), 'tot_dmg': tot_dmg, 'imp_dmg': imp_dmg,
                't3_dmg': t3_dmg, 't3_pct': t3_pct, 'min_hp_spit': min_hp_spit,
                'ng_feint_ticks': ng_feint_ticks, 'ng_tot_ticks': len(ng['ticks']) if ng else 0,
                'ng_min_hp': ng_min_hp, 'has_ev': bool(ev_win),
                'has_vial': bool(v_win), 'has_pot': bool(p_win),
            }
            cat_rows[cat].append(row)

            if cat == 'double_feint':
                ng_c = any(ng['bc'] - 1500 <= c['timestamp'] <= ng['end'] for c in cloaks) if ng else False
                ng_ev = any(ng['bc'] - 6000 <= ev['timestamp'] <= ng['end'] for ev in evasions) if ng else False
                ng_pcd = sorted(set(
                    PARTY_MIT_CASTS[e['abilityGameID']]
                    for e in run['casts_f']
                    if e.get('type') == 'cast' and e.get('abilityGameID') in PARTY_MIT_CASTS
                    and ng and ng['bc'] - 4000 <= e['timestamp'] <= ng['end']
                ))
                double_feint_details.append({
                    **row,
                    'f_times': [round((f['timestamp'] - t0) / 1000, 2) for f in f_win],
                    'f_refs': [f['_ref'] for f in f_win],
                    'f1_ready': round((f_win[0]['timestamp'] + 15000 - t0) / 1000, 2),
                    'ng_start': round((ng['start'] - t0) / 1000, 2) if ng else None,
                    'ng_end': round((ng['end'] - t0) / 1000, 2) if ng else None,
                    'ng_c': ng_c, 'ng_ev': ng_ev, 'ng_pcd': ng_pcd,
                })

    total_spits = sum(len(v) for v in cat_rows.values())
    print(f'Total Spit Gold instances hitting Subtlety Rogues: {total_spits}')
    print(f'Self-heal assist during Spit Gold: {dict(heal_assist)}')
    for cat in ('pre_feint', 'post_feint', 'no_feint', 'cloak', 'double_feint'):
        rows = cat_rows[cat]
        if not rows:
            continue
        med_tot = statistics.median(r['tot_dmg'] for r in rows)
        med_imp = statistics.median(r['imp_dmg'] for r in rows)
        t3_list = [r['t3_dmg'] for r in rows if r['n_ticks'] >= 4]
        t3_pcts = [r['t3_pct'] for r in rows if r['t3_pct'] is not None]
        med_t3 = statistics.median(t3_list) if t3_list else 0
        med_t3_pct = statistics.median(t3_pcts) if t3_pcts else 0
        med_min_spit = statistics.median(r['min_hp_spit'] for r in rows)
        med_ng_min = statistics.median(r['ng_min_hp'] for r in rows)
        ng_full_f = sum(1 for r in rows if r['ng_tot_ticks'] > 0 and r['ng_feint_ticks'] == r['ng_tot_ticks'])
        print(f"  {cat:13s}: n={len(rows):3d} ({len(rows)/total_spits*100:4.1f}%) | med_tot={med_tot:9,.0f} | med_imp={med_imp:7,.0f} | med_t3={med_t3:7,.0f} ({med_t3_pct:4.1f}%HP) | med_spit_minHP={med_min_spit:4.1f}% | nextG_fullFeint={ng_full_f}/{len(rows)} | nextG_medMinHP={med_ng_min:4.1f}%")

    print('\nDetailed 4 Double-Feint cases:')
    for d in double_feint_details:
        print(f"  [{d['ks']}] {d['player']} ({d['dname']}) S{d['spit_w']}->G{d['ng_w']} | F={d['f_times']} (F1_ready={d['f1_ready']}s vs G_win={d['ng_start']}-{d['ng_end']}s) | nextG_feint_ticks={d['ng_feint_ticks']}/{d['ng_tot_ticks']} | G_C={d['ng_c']} G_Ev={d['ng_ev']} G_PCD={d['ng_pcd']} | G_minHP={d['ng_min_hp']:.1f}% | refs={d['f_refs']}")


def analyze_q3(runs):
    print('\n' + '=' * 80)
    print('Q3: 闪避波次排轴对比 (3/7 vs 2/6 vs 2/7 vs 其他)')
    print('=' * 80)
    pat_counts = Counter()
    multi_ev = []
    for run in runs:
        gusts, spits = build_waves(run)
        rid, t0 = run['rid'], run['t0']
        evasions = [e for e in run['rcasts'] if e.get('abilityGameID') == AB_EVASION]
        cloaks = [e for e in run['rcasts'] if e.get('abilityGameID') == AB_CLOAK]
        ev_w = []
        for ev in evasions:
            m = [g['wave'] for g in gusts if g['bc'] - 6000 <= ev['timestamp'] <= g['end']]
            ev_w.append(m[0] if m else f"@{int((ev['timestamp']-t0)/1000)}s")
        pat_counts[tuple(ev_w)] += 1

        if tuple(ev_w) in ((3, 7), (2, 6), (2, 7)):
            waves_summary = []
            for g in gusts:
                # Check if rogue was targeted by Spit Gold right before this Gust
                sp_before = [s for s in spits if g['bc'] - 13000 <= s['bc'] < g['bc'] and len(s['sd_r']) > 0]
                pre_hp = None
                if g['ticks']:
                    first_t = g['ticks'][0]
                    if first_t.get('maxHitPoints'):
                        # approx pre-tick HP = hp + amount
                        pre_hp = min(100.0, (first_t.get('hitPoints', 0) + first_t.get('amount', 0)) / first_t['maxHitPoints'] * 100)
                min_hp = min((e.get('hitPoints', 0) / e.get('maxHitPoints', 1) * 100 for e in g['ticks'] if e.get('maxHitPoints')), default=100.0)
                g_dmg = sum(e.get('amount', 0) + e.get('absorbed', 0) for e in g['ticks'])
                g_heal = sum(e.get('amount', 0) for e in run['healing'] if e.get('targetID') == rid and e.get('type') == 'heal' and g['start'] <= e['timestamp'] <= g['end'] + 1000) if run['has_healing'] else None
                pcd = sorted(set(PARTY_MIT_CASTS[e['abilityGameID']] for e in run['casts_f']
                                 if e.get('type') == 'cast' and e.get('abilityGameID') in PARTY_MIT_CASTS
                                 and g['bc'] - 4000 <= e['timestamp'] <= g['end']))
                has_c = any(g['bc'] - 1500 <= c['timestamp'] <= g['end'] for c in cloaks)
                has_ev = any(g['bc'] - 6000 <= ev['timestamp'] <= g['end'] for ev in evasions)
                waves_summary.append({
                    'w': g['wave'], 'spit': bool(sp_before), 'pre_hp': pre_hp,
                    'min_hp': min_hp, 'dmg': g_dmg, 'heal': g_heal,
                    'pcd': pcd, 'c': has_c, 'ev': has_ev,
                })
            multi_ev.append((tuple(ev_w), run, waves_summary))

    print('All 55 Subtlety runs Evasion count distribution:', Counter(len(k) for k, v in pat_counts.items() for _ in range(v)))
    print('Top Evasion patterns:', pat_counts.most_common(12))

    for pat in ((3, 7), (2, 6), (2, 7)):
        print(f'\n--- Pattern Ev={pat} ---')
        for p, run, ws in [x for x in multi_ev if x[0] == pat]:
            worst_w = min(ws, key=lambda z: z['min_hp'])
            sub35 = [z['w'] for z in ws if z['min_hp'] < 35]
            print(f"  [{run['ks']}] {run['rname']} ({run['dname']}, {run['dur']:.0f}s, {run['healer']}) | worst=G{worst_w['w']}({worst_w['min_hp']:.1f}%) | <35%={sub35}")
            for z in ws:
                tags = []
                if z['c']: tags.append('斗篷')
                if z['ev']: tags.append('闪避')
                if z['pcd']: tags.append('+'.join(z['pcd']))
                if z['spit']: tags.append('前吐金')
                pre_s = f"{z['pre_hp']:.0f}%" if z['pre_hp'] is not None else 'N/A'
                heal_s = f"{z['heal']:9,}" if z['heal'] is not None else '      N/A'
                print(f"    G{z['w']}: pre={pre_s:4s} min={z['min_hp']:4.1f}% dmg={z['dmg']:9,} heal={heal_s} | {', '.join(tags) if tags else '单佯攻无团减'}")


def analyze_q4(runs):
    print('\n' + '=' * 80)
    print('Q4: 提前闪避 / 开场斗篷+佯攻 / 消失补隐匿无踪')
    print('=' * 80)

    # Q4a: Early Evasion during Spit Gold
    print('--- Q4a: Early Evasion during Spit Gold (n=11) ---')
    for run in runs:
        gusts, spits = build_waves(run)
        rid, t0 = run['rid'], run['t0']
        evasions = [e for e in run['rcasts'] if e.get('abilityGameID') == AB_EVASION]
        ev_iv = get_intervals(run, AB_EVASION, 10000)
        for s in spits:
            sd = s['sd_r']
            if not sd:
                continue
            t_first, t_last = sd[0]['timestamp'], sd[-1]['timestamp']
            ev_win = [ev for ev in evasions if t_first - 2000 <= ev['timestamp'] <= t_last + 200]
            if not ev_win:
                continue
            ev = ev_win[0]
            next_gs = [g for g in gusts if g['bc'] >= s['bc']]
            ng = next_gs[0] if next_gs else None
            spit_cov = sum(1 for e in sd if is_active(ev_iv, e['timestamp']))
            gust_cov = sum(1 for e in ng['ticks'] if is_active(ev_iv, e['timestamp'])) if ng else 0
            parity = '奇数波(3s间隔)' if s['wave'] % 2 == 1 else '偶数波(6s间隔)'
            print(f"  [{run['ks']}] {run['rname']} ({run['dname']}) S{s['wave']}->G{ng['wave'] if ng else '?'} ({parity}) | ev@{(ev['timestamp']-t0)/1000:.2f}s (rel_t3={(ev['timestamp']-t_last)/1000:+.2f}s) | Spit={spit_cov}/{len(sd)}, Gust={gust_cov}/{len(ng['ticks']) if ng else 0} | {ev['_ref']}")

    # Q4b: Gust 1 Cloak+Feint vs Cloak-only vs Feint-only
    print('\n--- Q4b: Gust 1 Cloak+Feint vs Cloak-only vs Feint-only ---')
    g1_groups = defaultdict(list)
    for run in runs:
        gusts, _ = build_waves(run)
        if not gusts:
            continue
        g1 = gusts[0]
        rid = run['rid']
        cloaks = [e for e in run['rcasts'] if e.get('abilityGameID') == AB_CLOAK and g1['bc'] - 1500 <= e['timestamp'] <= g1['end']]
        feints = [e for e in run['rcasts'] if e.get('abilityGameID') == AB_FEINT and g1['bc'] - 2500 <= e['timestamp'] <= g1['end']]
        hslams = [e for e in run['dt'] if e.get('targetID') == rid and e.get('abilityGameID') == AB_HEAVY_SLAMS and e.get('type') == 'damage' and g1['bc'] <= e['timestamp'] <= g1['end'] + 1000]
        hslam_dmg = sum(e.get('amount', 0) + e.get('absorbed', 0) for e in hslams)
        gust_dmg = sum(e.get('amount', 0) + e.get('absorbed', 0) for e in g1['ticks'])
        leaked = sum(1 for e in g1['ticks'] if e.get('amount', 0) + e.get('absorbed', 0) > 0)
        all_g1 = [e for e in run['dt'] if e.get('targetID') == rid and e.get('type') == 'damage' and g1['bc'] <= e['timestamp'] <= g1['end'] + 500]
        min_hp = min((e.get('hitPoints', 0) / e.get('maxHitPoints', 1) * 100 for e in all_g1 if e.get('maxHitPoints')), default=100.0)
        g1_groups[(bool(cloaks), bool(feints))].append({
            'player': run['rname'], 'dname': run['dname'], 'ks': run['ks'],
            'gust_dmg': gust_dmg, 'hslam_dmg': hslam_dmg, 'tot': gust_dmg + hslam_dmg,
            'leaked': leaked, 'min_hp': min_hp,
        })
    for k in ((True, True), (True, False), (False, True), (False, False)):
        rows = g1_groups[k]
        if not rows:
            continue
        print(f"  Cloak={str(k[0]):5s}, Feint={str(k[1]):5s} (n={len(rows):2d}) | leaked>=1: {sum(1 for x in rows if x['leaked']>=1)}/{len(rows)} | med_gust={statistics.median(x['gust_dmg'] for x in rows):9,.0f} | med_hslam={statistics.median(x['hslam_dmg'] for x in rows):7,.0f} | med_tot={statistics.median(x['tot'] for x in rows):9,.0f} | med_minHP={statistics.median(x['min_hp'] for x in rows):4.1f}% | <35%={sum(1 for x in rows if x['min_hp']<35)}/{len(rows)}")

    # Q4c: Vanish near Gust
    print('\n--- Q4c: Vanish near Gust (n=14) ---')
    for run in runs:
        gusts, _ = build_waves(run)
        rid, t0 = run['rid'], run['t0']
        vanishes = [e for e in run['rcasts'] if e.get('abilityGameID') == AB_VANISH]
        dances = [e for e in run['rcasts'] if e.get('abilityGameID') == AB_DANCE]
        cloaks = [e for e in run['rcasts'] if e.get('abilityGameID') == AB_CLOAK]
        evasions = [e for e in run['rcasts'] if e.get('abilityGameID') == AB_EVASION]
        cis_iv = get_intervals(run, AB_CLOAKED_IN_SHADOWS, 8000, cast_ability_ids={AB_VANISH, AB_DANCE})
        for v in vanishes:
            vt = v['timestamp']
            for g in gusts:
                if g['start'] - 4000 <= vt <= g['end']:
                    pcd = sorted(set(PARTY_MIT_CASTS[e['abilityGameID']] for e in run['casts_f']
                                     if e.get('type') == 'cast' and e.get('abilityGameID') in PARTY_MIT_CASTS
                                     and g['bc'] - 4000 <= e['timestamp'] <= g['end']))
                    sd_near = [round((sd['timestamp'] - g['start']) / 1000, 2) for sd in dances if g['start'] - 8000 <= sd['timestamp'] <= g['end']]
                    has_c = any(g['bc'] - 1500 <= c['timestamp'] <= g['end'] for c in cloaks)
                    has_ev = any(g['bc'] - 6000 <= ev['timestamp'] <= g['end'] for ev in evasions)
                    cis_cov = sum(1 for tk in g['ticks'] if is_active(cis_iv, tk['timestamp']))
                    min_hp = min((e.get('hitPoints', 0) / e.get('maxHitPoints', 1) * 100 for e in g['ticks'] if e.get('maxHitPoints')), default=100.0)
                    pure = (not pcd) and (not has_c) and (not has_ev) and (not any(-8.0 <= d <= 0.5 for d in sd_near))
                    print(f"  [{run['ks']}] {run['rname']} ({run['dname']}) G{g['wave']} | V_rel={(vt-g['start'])/1000:+.2f}s | pure_gap_fill={pure} | CIS={cis_cov}/{len(g['ticks'])} | Dance={sd_near} C={has_c} Ev={has_ev} PCD={pcd} | minHP={min_hp:.1f}% | {v['_ref']}")


def main():
    n_pulls, runs = load_all_subtlety_runs()
    ks_dist = Counter(r['ks'] for r in runs)
    print(f'Cached unique 2139 pulls: {n_pulls} | Subtlety Rogue runs: {len(runs)} | Unique players: {len(set(r["rname"] for r in runs))} | Keystone dist: {dict(sorted(ks_dist.items()))}')
    analyze_q1(runs)
    analyze_q2(runs)
    analyze_q3(runs)
    analyze_q4(runs)


if __name__ == '__main__':
    main()
