#!/usr/bin/env python3
"""Targeted verification checks, exact p-values, death/counterexample audits,
and full traceable timeline extraction for the Golden Serpent team survival coordination report.

Reads results/team-survival-coordination/full_coordination.json and raw WCL caches (read-only).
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

from battle_analysis import collector, events, paths
from analyze_full_coordination import (
    fisher_exact_two_sided,
    load_pull,
    load_supplement,
    mantel_haenszel,
)


def main():
    res_path = REPO_ROOT / 'results' / 'team-survival-coordination' / 'full_coordination.json'
    data = json.loads(res_path.read_text(encoding='utf-8'))
    cohort_a = data['cohort_a']
    cohort_b = data['cohort_b']
    all_meta = cohort_a + cohort_b
    supp = load_supplement()

    def wave_cat(w):
        ht = w['healer_team']
        aw = ht['avenging_wrath']['covered']
        dr = any(ht[k]['covered'] for k in ('aura_mastery', 'soulcoiler', 'amz', 'rallying_cry'))
        if dr and aw:
            return 'AW+TeamDR'
        if dr:
            return 'TeamDR_only'
        if aw:
            return 'AW_only'
        return 'NONE'

    # -------------------------------------------------------------------------
    # CHECK 1: Audit the 2 deaths in 44 meta fights + check deaths in Cohort C
    # -------------------------------------------------------------------------
    print('=' * 80)
    print('CHECK 1: DETAILED AUDIT OF DEATHS IN META COHORT (N=44)')
    print('=' * 80)
    for f in all_meta:
        if not f['deaths']:
            continue
        print(f"\nFight {f['id']} (+{f['keystone']}, healer={f['healer_name']}, dir={f['dir']}):")
        for d in f['deaths']:
            print('  DEATH:', d)
        # Load raw pull to inspect 12s window before death
        p = load_pull(paths.resolve(f['dir']))
        sp = supp.get((p['code'], p['fight_id']), {'prepull': []})
        for d in f['deaths']:
            # find death timestamp
            dt_ev = [e for e in p['streams']['damage-taken'] if e['ref'] == d['ref']][0]
            ts = dt_ev['timestamp']
            tid = dt_ev['targetID']
            print(f"  Damage taken by {d['target']} in [death-10s, death]:")
            for e in p['streams']['damage-taken']:
                if e.get('targetID') == tid and ts - 10000 <= e['timestamp'] <= ts:
                    hp = f"{e['hitPoints']}/{e['maxHitPoints']} ({e['hitPoints']/e['maxHitPoints']*100:.1f}%)" if events.has_target_hp(e) else 'n/a'
                    print(f"    t={(e['timestamp']-p['start'])/1000:6.2f}s | {p['names'].get(e['abilityGameID'], e['abilityGameID']):18s} amt={e.get('amount',0):7d} abs={e.get('absorbed',0):6d} ok={e.get('overkill',0):6d} hp={hp} buffs={e.get('buffs','')}")
            print(f"  Pre-pull & fight casts by {d['target']} (defensives):")
            for e in sp['prepull'] + p['streams']['casts-friendlies']:
                if e['type'] == 'cast' and e.get('sourceID') == tid and e['abilityGameID'] in (108271, 198103, 31224, 5277, 1966, 185311, 1295247, 1295132):
                    if e['timestamp'] <= ts + 2000:
                        print(f"    t={(e['timestamp']-p['start'])/1000:+7.2f}s | {p['names'].get(e['abilityGameID'], e['abilityGameID'])} [{e['ref']}]")
            print(f"  Healer/Team CD casts around death [death-15s, death+2s]:")
            for e in p['streams']['casts-friendlies']:
                if e['type'] == 'cast' and e['abilityGameID'] in (31884, 31821, 1291894, 432459, 6940, 633, 51052, 97462) and ts - 15000 <= e['timestamp'] <= ts + 2000:
                    src = p['party'].get(e['sourceID'], {}).get('spec')
                    tgt = p['party'].get(e.get('targetID'), {}).get('spec')
                    print(f"    t={(e['timestamp']-p['start'])/1000:6.2f}s | {src} -> {tgt} | {p['names'].get(e['abilityGameID'], e['abilityGameID'])} [{e['ref']}]")

    # -------------------------------------------------------------------------
    # CHECK 2: Fix Lay on Hands pre-cast HP% + Deep-dive on Blessing of Sacrifice
    # -------------------------------------------------------------------------
    print('\n' + '=' * 80)
    print('CHECK 2: LAY ON HANDS PRE-CAST HP% (FIXED) & BLESSING OF SACRIFICE BY WAVE')
    print('=' * 80)
    loh_pre_hps = []
    for f in cohort_a:
        p = load_pull(paths.resolve(f['dir']))
        id_to_spec = {aid: f"{v['subType']}:{v['spec']}" for aid, v in p['party'].items()}
        hpal_id = [aid for aid, sp in id_to_spec.items() if sp == 'Paladin:Holy'][0]
        all_hp_evs = sorted(
            [e for e in p['streams']['damage-taken'] + p['streams']['healing'] if events.has_target_hp(e)],
            key=lambda x: x['timestamp'],
        )
        for c in p['streams']['casts-friendlies']:
            if c['type'] == 'cast' and c['sourceID'] == hpal_id and c['abilityGameID'] == 633:
                tid = c.get('targetID')
                # strictly BEFORE cast timestamp (within 3000ms)
                prior = [e for e in all_hp_evs if e.get('targetID') == tid and c['timestamp'] - 3000 <= e['timestamp'] < c['timestamp']]
                pre_hp = round(prior[-1]['hitPoints'] / prior[-1]['maxHitPoints'] * 100.0, 1) if prior else None
                # Also find actual LoH heal amount
                hl = [e for e in p['streams']['healing'] if e['type'] == 'heal' and e['abilityGameID'] == 633 and e.get('targetID') == tid and abs(e['timestamp'] - c['timestamp']) <= 500]
                amt = hl[0].get('amount', 0) if hl else 0
                oh = hl[0].get('overheal', 0) if hl else 0
                loh_pre_hps.append((f['id'], round((c['timestamp'] - p['start'])/1000, 1), id_to_spec.get(tid, '?'), pre_hp, amt, oh, c['ref']))
    print(f'Cohort A Lay on Hands casts (n={len(loh_pre_hps)}):')
    valid_hps = [x[3] for x in loh_pre_hps if x[3] is not None]
    print(f'  Pre-cast HP% median={statistics.median(valid_hps):.1f}%, IQR=({sorted(valid_hps)[len(valid_hps)//4]:.1f}% .. {sorted(valid_hps)[3*len(valid_hps)//4]:.1f}%), range=({min(valid_hps):.1f}% .. {max(valid_hps):.1f}%)')
    for x in sorted(loh_pre_hps, key=lambda r: r[3] if r[3] is not None else 999):
        print(f'    {x[0]} t={x[1]:5.1f}s -> {x[2]:17s} preHP={x[3]}% heal={x[4]/1e6:.2f}M (overheal={x[5]/1e6:.2f}M)')

    # Blessing of Sacrifice deep-dive by wave and target CD state
    print('\nBlessing of Sacrifice (N=44, n=43 wave-matched DPS casts) by wave:')
    sac_by_wave = Counter()
    sac_ready_unused = []
    for f in all_meta:
        for w in f['waves']:
            for sc in w['sacrifice']:
                tgt = sc['target']
                if tgt not in ('Shaman:Elemental', 'Rogue:Subtlety', 'Warrior:Arms'):
                    continue
                sac_by_wave[w['wave']] += 1
                tp = w['players'][tgt]
                states = {k: v['state'] for k, v in tp['skills'].items()}
                if not tp['long_used'] and 'ready' in states.values():
                    sac_ready_unused.append((f['id'], w['wave'], tgt, wave_cat(w), tp['spit_gold'], states, sc['cast_s'], sc['cast_ref']))
    print('  Sacrifice counts by wave:', dict(sorted(sac_by_wave.items())))
    print(f'  Cases where Sacrifice target had READY-UNUSED personal long CD ({len(sac_ready_unused)}/43):')
    for row in sac_ready_unused:
        print('   ', row)

    # -------------------------------------------------------------------------
    # CHECK 3: Heavy Slams (0-13s) overlap with G1 Healer/Team CDs!
    # -------------------------------------------------------------------------
    print('\n' + '=' * 80)
    print('CHECK 3: G1 HEALER/TEAM CD CAST TIMING (HEAVY SLAMS CARRYOVER vs G1-SPECIFIC)')
    print('=' * 80)
    for f in all_meta:
        w1 = f['waves'][0]
        ht = w1['healer_team']
        used = [(k, ht[k]['cast_s'], ht[k]['ticks'], ht[k]['cast_ref']) for k in ('avenging_wrath', 'aura_mastery', 'soulcoiler', 'amz', 'rallying_cry') if ht[k]['covered']]
        if used:
            dps_used = [sp.split(':')[1] for sp in ('Shaman:Elemental', 'Rogue:Subtlety', 'Warrior:Arms') if w1['players'][sp]['long_used']]
            print(f"  {f['id']} (+{f['keystone']}): {[(k, f't={t}s', f'{tk}/6') for k, t, tk, _ in used]} | DPS_long={dps_used}")

    # -------------------------------------------------------------------------
    # CHECK 4: Spit Gold effect on DPS long-CD usage & Min HP% + Cohort A vs B
    # -------------------------------------------------------------------------
    print('\n' + '=' * 80)
    print('CHECK 4: SPIT GOLD TARGETING EFFECT ON READY LONG-CD USAGE & MIN HP%')
    print('=' * 80)
    for spec, sk in (
        ('Shaman:Elemental', 'astral_shift'),
        ('Shaman:Elemental', 'earth_elemental'),
        ('Rogue:Subtlety', 'cloak_of_shadows'),
        ('Rogue:Subtlety', 'evasion'),
        ('Warrior:Arms', 'die_by_the_sword'),
    ):
        strata = []
        sp_yes = [0, 0]
        sp_no = [0, 0]
        for wn in range(1, 9):
            a = b = c = d = 0
            for f in all_meta:
                for w in f['waves']:
                    if w['wave'] != wn:
                        continue
                    pd = w['players'][spec]
                    st = pd['skills'][sk]['state']
                    if st not in ('used', 'ready'):
                        continue
                    used = (st == 'used')
                    if pd['spit_gold']:
                        a += int(used); b += int(not used)
                        sp_yes[0] += int(used); sp_yes[1] += 1
                    else:
                        c += int(used); d += int(not used)
                        sp_no[0] += int(used); sp_no[1] += 1
            strata.append((a, b, c, d))
        or_v, pv = mantel_haenszel(strata)
        print(f"  {spec:<17} {sk:<18}: SpitGold=YES {sp_yes[0]:3d}/{sp_yes[1]:3d} ({sp_yes[0]/max(sp_yes[1],1)*100:5.1f}%) vs NO {sp_no[0]:3d}/{sp_no[1]:3d} ({sp_no[0]/max(sp_no[1],1)*100:5.1f}%) | MH OR={or_v:.2f} p={pv:.4f}" if or_v and pv is not None else f"  {spec} {sk}: n/a")

    # Min HP% by Spit Gold x Personal Long CD (across all 3 DPS)
    print('\n  Min HP% by Spec x SpitGold x PersonalLong (N=44):')
    for spec in ('Shaman:Elemental', 'Warrior:Arms', 'Rogue:Subtlety'):
        for sg in (True, False):
            for pl in (False, True):
                vals = [
                    w['players'][spec]['min_hp_pct']
                    for f in all_meta for w in f['waves']
                    if w['players'][spec]['spit_gold'] == sg and w['players'][spec]['long_used'] == pl and w['players'][spec]['min_hp_pct'] is not None
                ]
                lt20 = sum(1 for v in vals if v < 20.0)
                lt35 = sum(1 for v in vals if v < 35.0)
                print(f"    {spec:<17} Spit={str(sg):<5} PersLong={str(pl):<5} n={len(vals):3d} | med={statistics.median(vals):5.1f}% | <20%={lt20:2d}({lt20/len(vals)*100:4.1f}%) | <35%={lt35:3d}({lt35/len(vals)*100:4.1f}%)")

    # Reactive self-heals & potions Fisher exact tests (NONE vs AnyTeamCD, NONE vs TeamDR)
    print('\n  Reactive Self-Heals & Health Potions Fisher Exact Tests (NONE vs TeamDR_only+AW+TeamDR):')
    all_ws = [w for f in all_meta for w in f['waves']]
    for label, fn in [
        ('Rogue Crimson Vial', lambda w: w['players']['Rogue:Subtlety']['crimson_vial']),
        ('Warrior Impending Victory', lambda w: w['players']['Warrior:Arms']['impending_victory']),
        ('Any Health Potion', lambda w: any(w['players'][sp]['health_pot'] for sp in ('Shaman:Elemental', 'Rogue:Subtlety', 'Warrior:Arms', 'Paladin:Holy'))),
        ('Any Reactive Heal/Pot (CV/IV/HPot)', lambda w: w['players']['Rogue:Subtlety']['crimson_vial'] or w['players']['Warrior:Arms']['impending_victory'] or any(w['players'][sp]['health_pot'] for sp in ('Shaman:Elemental', 'Rogue:Subtlety', 'Warrior:Arms', 'Paladin:Holy'))),
    ]:
        w_none = [w for w in all_ws if wave_cat(w) == 'NONE']
        w_dr = [w for w in all_ws if wave_cat(w) in ('TeamDR_only', 'AW+TeamDR')]
        a = sum(1 for w in w_none if fn(w))
        b = len(w_none) - a
        c = sum(1 for w in w_dr if fn(w))
        d = len(w_dr) - c
        p = fisher_exact_two_sided(a, b, c, d)
        print(f"    {label:<36}: NONE={a}/{len(w_none)} ({a/len(w_none)*100:4.1f}%) vs TeamDR={c}/{len(w_dr)} ({c/len(w_dr)*100:4.1f}%) | Fisher p={p:.5f}")

    # Cohort A (+24) vs Cohort B (+23/+24) consistency check for key MH ORs
    print('\n  Cohort A (N=18, +24) vs Cohort B (N=26, +23/+24) consistency on War DbtS & Rog Cloak & Ele AS:')
    for cname, flist in (('Cohort A (+24, n=18)', cohort_a), ('Cohort B (+23/+24, n=26)', cohort_b)):
        print(f'  [{cname}]')
        for spec, sk in (('Warrior:Arms', 'die_by_the_sword'), ('Rogue:Subtlety', 'cloak_of_shadows'), ('Shaman:Elemental', 'astral_shift')):
            st_dr = []
            st_aw = []
            for wn in range(1, 9):
                a1=b1=c1=d1=0
                a2=b2=c2=d2=0
                for f in flist:
                    for w in f['waves']:
                        if w['wave'] != wn: continue
                        s = w['players'][spec]['skills'][sk]['state']
                        if s not in ('used', 'ready'): continue
                        u = (s == 'used')
                        cat = wave_cat(w)
                        if cat in ('TeamDR_only', 'AW+TeamDR'): a1 += int(u); b1 += int(not u)
                        else: c1 += int(u); d1 += int(not u)
                        if cat == 'AW_only': a2 += int(u); b2 += int(not u)
                        elif cat == 'NONE': c2 += int(u); d2 += int(not u)
                st_dr.append((a1,b1,c1,d1)); st_aw.append((a2,b2,c2,d2))
            o1, p1 = mantel_haenszel(st_dr)
            o2, p2 = mantel_haenszel(st_aw)
            print(f'    {sk:<18}: TeamDR OR={o1:.2f} (p={p1:.4f}) | AW_only OR={o2:.2f} (p={p2:.4f})' if o1 and p1 is not None and o2 and p2 is not None else f'    {sk:<18}: TeamDR OR={o1} (p={p1}) | AW_only OR={o2} (p={p2})')

    # -------------------------------------------------------------------------
    # CHECK 5: Extract full traceable timelines for 4 exemplar/counterexample fights!
    # -------------------------------------------------------------------------
    print('\n' + '=' * 80)
    print('CHECK 5: FULL TRACEABLE TIMELINES FOR EXEMPLAR & COUNTEREXAMPLE FIGHTS')
    print('=' * 80)
    exemplar_ids = [
        'N4Zq8TgJhBajdDAy-F7',   # Textbook mainstream template (冷冷如秋, +24, full 5-stream)
        '1fPnAdcbGTBJk28C-F11',  # Early Soulcoiler + G1 Sac->Arms saving DbtS (呆呆骑丶, +24, full 5-stream)
        'hLDXVWNBCwaR3j6r-F39',  # Alternate template: G1 AW+AM + 3D overlap (Telespal, +24, full 5-stream)
        '6Fvn7bLgTdaGpyD1-F14',  # Uncovered G6 + pre-pull carryover (Bbpaladin, +24, full 5-stream)
    ]
    exemplars = {}
    for fid in exemplar_ids:
        f = [x for x in all_meta if x['id'] == fid][0]
        p = load_pull(paths.resolve(f['dir']))
        sp_entry = supp.get((p['code'], p['fight_id']), {'prepull': []})
        # Extract pre-pull last casts for key CDs
        pp_last = {}
        id_to_spec = {aid: f"{v['subType']}:{v['spec']}" for aid, v in p['party'].items()}
        for e in sorted(sp_entry['prepull'], key=lambda x: x['timestamp']):
            if e['type'] != 'cast':
                continue
            aid = e['abilityGameID']
            if aid in (31884, 31821, 1291894, 51052, 97462, 108271, 198103, 31224, 5277, 118038, 6940):
                pp_last[(id_to_spec.get(e['sourceID'], '?'), p['names'].get(aid, str(aid)))] = (
                    round((e['timestamp'] - p['start']) / 1000.0, 1), e['ref']
                )
        exemplars[fid] = {'fight': f, 'prepull_last': {f'{k[0]}|{k[1]}': v for k, v in pp_last.items()}}
        print(f"\n>>> EXEMPLAR: {fid} (+{f['keystone']}, dur={f['duration_s']}s, healer={f['healer_name']}, dir={f['dir']})")
        print('  Pre-pull last CD casts (relative to Boss pull start):')
        for k, (ts_s, ref) in sorted(pp_last.items(), key=lambda x: x[1][0]):
            print(f'    {ts_s:+7.1f}s | {k[0]:17s} {k[1]:24s} [{ref}]')
        print('  Wave-by-wave timeline:')
        for w in f['waves']:
            ht = w['healer_team']
            t_list = []
            for k in ('avenging_wrath', 'aura_mastery', 'soulcoiler', 'amz', 'rallying_cry'):
                if ht[k]['covered']:
                    t_list.append(f"{k}(@{ht[k]['cast_s']}s,{ht[k]['ticks']}/6)")
            ext_list = [f"Sac->{s['target'].split(':')[1]}(@{s['cast_s']}s)" for s in w['sacrifice']]
            ext_list += [f"LoH->{s['target'].split(':')[1]}(@{s['cast_s']}s)" for s in w['lay_on_hands']]
            ext_list += [f"HB->{s['target'].split(':')[1]}(@{s['cast_s']}s)" for s in w['holy_bulwark']]
            dps_parts = []
            for sp_name, short in (('Shaman:Elemental', 'Ele'), ('Rogue:Subtlety', 'Rog'), ('Warrior:Arms', 'War')):
                pd = w['players'][sp_name]
                used_sk = [k for k, v in pd['skills'].items() if v['used']]
                st_sk = [f"{k}:{v['state']}" for k, v in pd['skills'].items() if not v['used']]
                sg = '*' if pd['spit_gold'] else ''
                dps_parts.append(f"{short}{sg}(hp={pd['min_hp_pct']}%|u={','.join(used_sk) or '-'}|s={','.join(st_sk)})")
            print(f"    G{w['wave']} ({w['begin_s']:5.1f}s): Team=[{', '.join(t_list) or 'NONE'}] Ext=[{', '.join(ext_list) or '-'}]")
            print(f"       {' ; '.join(dps_parts)}")

    paths.write_json(REPO_ROOT / 'results' / 'team-survival-coordination' / 'exemplars_traceable.json', exemplars)


if __name__ == '__main__':
    main()
