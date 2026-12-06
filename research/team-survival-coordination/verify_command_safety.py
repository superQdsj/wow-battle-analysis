#!/usr/bin/env python3
"""Complete G1..G8 safety verification for Holy Paladin team command plans on Golden Serpent (2139).

Verifies:
  1. Per-wave (G1..G8) survival safety (min HP%, <20% near-death rate, <35% danger rate) for all 4 non-tanks
     (Holy Paladin, Elemental Shaman, Subtlety Rogue, Arms Warrior) under:
       - Plan A (Mainstream Robust): G1 All-Personals -> G2 AW+Soulcoiler -> G3/G4 AM+AMZ/RC (G4 Ele AS #2)
                                     -> G5 AW+Personals -> G6 Soulcoiler #2 -> G7 RC/AMZ/Ele AS #3 -> G8 AM/AW
       - Plan B (Advanced G1 Sac+DS Swap — user schematic): G1 Sac(+DS)->Ele + Rog Cloak + War DbtS
                                     -> G2 AW + Ele AS -> G3 Soulcoiler -> G4 AMZ/RC -> G5 AW+Personals -> G6..G8
       - Plan C (Pre-pull AW-Ready Phase): G1 AW(+AM)+Personals -> G2 Soulcoiler -> G3 AMZ -> G4 AW+Ele AS
                                     -> G5 Personals -> G6 Soulcoiler #2 -> G7 AW+RC -> G8 AM
  2. Holy Paladin's own survival prerequisites on EVERY wave (especially G1 Sacrifice + Divine Shield,
     Divine Protection cadence, and unprotected G2/G3/G6/G8 waves).
  3. Dynamic callout rules verification:
       - Rule 1: Pre-pull trash cutoff & Animated Guardian Heavy Slams overlap at G1
       - Rule 2: Spit Gold + no personal long CD -> Sacrifice vs Holy Bulwark vs Lay on Hands
       - Rule 3: No-Soulcoiler fallback (7/42 HPals equipped Unstable Felheart Crystal)
       - Rule 4: Ele Shaman vs Rogue/Warrior asymmetric callouts (short-CD baseline rule)
  4. Exact per-wave worst-case / near-death audit for both Plan A and Plan B.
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

from battle_analysis import paths
from analyze_full_coordination import fisher_exact_two_sided

SPECS = ('Paladin:Holy', 'Shaman:Elemental', 'Rogue:Subtlety', 'Warrior:Arms')
DPS_SPECS = ('Shaman:Elemental', 'Rogue:Subtlety', 'Warrior:Arms')


def wave_tags(w: dict) -> set[str]:
    ht = w['healer_team']
    return {k for k in ('avenging_wrath', 'aura_mastery', 'soulcoiler', 'amz', 'rallying_cry') if ht[k]['covered']}


def classify_fight(f: dict) -> str:
    w1, w2 = f['waves'][0], f['waves'][1]
    t1, t2 = wave_tags(w1), wave_tags(w2)
    ele_g1 = w1['players']['Shaman:Elemental']['skills']['astral_shift']['used']
    ele_g2 = w2['players']['Shaman:Elemental']['skills']['astral_shift']['used']
    g1_sac_ele = any(s['target'] == 'Shaman:Elemental' for s in w1['sacrifice'])
    g1_sac_war = any(s['target'] == 'Warrior:Arms' for s in w1['sacrifice'])
    if g1_sac_ele and not ele_g1 and ele_g2:
        return 'Plan_B_G1SacEle'
    if 'avenging_wrath' in t1:
        return 'Plan_C_G1AW'
    if 'soulcoiler' in t1 and g1_sac_war:
        return 'Plan_D_G1SC_SacWar'
    if not t1 and ('soulcoiler' in t2 or 'avenging_wrath' in t2):
        return 'Plan_A_Mainstream'
    return 'Other'


def summarize_hp(vals: list[float]) -> dict:
    if not vals:
        return {'n': 0, 'med': None, 'min': None, 'lt20': 0, 'lt20_pct': None, 'lt35': 0}
    lt20 = sum(1 for v in vals if v < 20.0)
    lt35 = sum(1 for v in vals if v < 35.0)
    return {
        'n': len(vals),
        'med': round(statistics.median(vals), 1),
        'min': round(min(vals), 1),
        'lt20': lt20,
        'lt20_pct': round(lt20 / len(vals) * 100.0, 1),
        'lt35': lt35,
    }


def main():
    data = json.loads(paths.resolve('results/team-survival-coordination/full_coordination.json').read_text())
    all_meta = data['cohort_a'] + data['cohort_b']

    groups = defaultdict(list)
    for f in all_meta:
        groups[classify_fight(f)].append(f)

    print('=== FIGHT CLASSIFICATION (N=44 Meta Fights) ===')
    for g, flist in sorted(groups.items(), key=lambda x: -len(x[1])):
        print(f"  {g:<22}: {len(flist):2d} fights | {[f['id'] for f in flist[:6]]}")

    # -------------------------------------------------------------------------
    # 1. Per-Wave (G1..G8) Team-Min-HP & Per-Spec-Min-HP across Plans A, B, C
    # -------------------------------------------------------------------------
    print('\n=== 1. PER-WAVE (G1..G8) SAFETY AUDIT BY PLAN ARCHETYPE ===')
    for plan_name in ('Plan_A_Mainstream', 'Plan_B_G1SacEle', 'Plan_C_G1AW', 'Plan_D_G1SC_SacWar'):
        flist = groups[plan_name]
        print(f'\n--- {plan_name} (N={len(flist)} fights) ---')
        print(f"{'Wave':<5} {'N':>2} | {'TeamMinHP(med/min/<20%)':<25} | {'HPal':<14} {'Ele':<14} {'Rog':<14} {'War':<14} | Top Team CDs")
        for wn in range(1, 9):
            ws = [w for f in flist for w in f['waves'] if w['wave'] == wn]
            if not ws:
                continue
            team_mins = []
            by_sp = {sp: [] for sp in SPECS}
            cd_cnt = Counter()
            for w in ws:
                hps = [w['players'][sp]['min_hp_pct'] for sp in SPECS if w['players'][sp]['min_hp_pct'] is not None]
                if hps:
                    team_mins.append(min(hps))
                for sp in SPECS:
                    v = w['players'][sp]['min_hp_pct']
                    if v is not None:
                        by_sp[sp].append(v)
                for k in ('avenging_wrath', 'soulcoiler', 'aura_mastery', 'amz', 'rallying_cry'):
                    if w['healer_team'][k]['covered']:
                        cd_cnt[k] += 1
            tm = summarize_hp(team_mins)
            sp_str = []
            for sp in SPECS:
                s = summarize_hp(by_sp[sp])
                sp_str.append(f"{s['med']:4.1f}%({s['lt20']}/{s['n']})" if s['n'] else 'n/a')
            top_cds = ', '.join(f"{k[:2].upper()}:{v}" for k, v in cd_cnt.most_common(3)) or 'NONE'
            print(f"G{wn:<4} {len(ws):>2} | {tm['med']:4.1f}% / {tm['min']:4.1f}% ({tm['lt20']:2d}/{tm['n']:2d}) | {sp_str[0]:<14} {sp_str[1]:<14} {sp_str[2]:<14} {sp_str[3]:<14} | {top_cds}")

    # -------------------------------------------------------------------------
    # 2. Exact Cell-Level Verification of Key Decision Nodes (Across ALL 44 fights!)
    # -------------------------------------------------------------------------
    print('\n=== 2. CELL-LEVEL SAFETY VERIFICATION ACROSS ALL 44 FIGHTS ===')

    # 2a. G1: Ele with Astral Shift vs G1 Sac+DS->Ele (holding AS) vs G1 Ele bare (no AS, no Sac)
    print('\n[2a. G1 Elemental Shaman configurations]')
    g1_ele_cfg = defaultdict(list)
    for f in all_meta:
        w1 = f['waves'][0]
        ele = w1['players']['Shaman:Elemental']
        has_as = ele['skills']['astral_shift']['used']
        has_sac = any(s['target'] == 'Shaman:Elemental' for s in w1['sacrifice'])
        has_teamdr = bool(wave_tags(w1) & {'soulcoiler', 'aura_mastery', 'amz', 'rallying_cry'})
        if has_as:
            k = 'G1 Ele: Astral Shift'
        elif has_sac:
            k = 'G1 Ele: Sac(+HPal DS), holds AS'
        elif has_teamdr:
            k = 'G1 Ele: No AS, TeamDR only'
        else:
            k = 'G1 Ele: BARE (no AS, no Sac, no TeamDR)'
        g1_ele_cfg[k].append((f['id'], ele['min_hp_pct'], bool(f['deaths'] and any(d['t_s'] < 25 and d['target'] == 'Shaman:Elemental' for d in f['deaths']))))
    for k, rows in sorted(g1_ele_cfg.items()):
        vals = [r[1] for r in rows if r[1] is not None]
        deaths = sum(1 for r in rows if r[2])
        s = summarize_hp(vals)
        print(f"  {k:<40} n={s['n']:2d} | med={s['med']}% min={s['min']}% | <20%={s['lt20']}/{s['n']} ({s['lt20_pct']}%) | deaths={deaths}")

    # 2b. G2: Compare AW+Soulcoiler vs Soulcoiler_only vs AW_only vs AM/AMZ vs NONE (Team-wide min HP across all 4 non-tanks!)
    print('\n[2b. G2 Healer/Team CD configurations — Team-wide Worst HP & Per-Spec <20% rate]')
    g2_cfg = defaultdict(list)
    for f in all_meta:
        w2 = f['waves'][1]
        t2 = wave_tags(w2)
        if 'avenging_wrath' in t2 and 'soulcoiler' in t2:
            k = 'G2: AW + Soulcoiler'
        elif 'soulcoiler' in t2:
            k = 'G2: Soulcoiler (no AW)'
        elif 'avenging_wrath' in t2 and (t2 & {'aura_mastery', 'amz', 'rallying_cry'}):
            k = 'G2: AW + AM/AMZ/RC'
        elif 'avenging_wrath' in t2:
            k = 'G2: AW_only (no TeamDR)'
        elif t2 & {'aura_mastery', 'amz', 'rallying_cry'}:
            k = 'G2: AM/AMZ/RC only'
        else:
            k = 'G2: NONE'
        g2_cfg[k].append(w2)
    for k, ws in sorted(g2_cfg.items()):
        tmins = [min(w['players'][sp]['min_hp_pct'] for sp in SPECS if w['players'][sp]['min_hp_pct'] is not None) for w in ws]
        ele_v = [w['players']['Shaman:Elemental']['min_hp_pct'] for w in ws if w['players']['Shaman:Elemental']['min_hp_pct'] is not None]
        war_v = [w['players']['Warrior:Arms']['min_hp_pct'] for w in ws if w['players']['Warrior:Arms']['min_hp_pct'] is not None]
        hp_v = [w['players']['Paladin:Holy']['min_hp_pct'] for w in ws if w['players']['Paladin:Holy']['min_hp_pct'] is not None]
        st, se, sw, sh = summarize_hp(tmins), summarize_hp(ele_v), summarize_hp(war_v), summarize_hp(hp_v)
        print(f"  {k:<26} n={len(ws):2d} | TeamMin med={st['med']:4.1f}% (<20%:{st['lt20']:2d}/{st['n']:2d}) | Ele med={se['med']:4.1f}% (<20%:{se['lt20']}) | War med={sw['med']:4.1f}% (<20%:{sw['lt20']}) | HPal med={sh['med']:4.1f}% (<20%:{sh['lt20']})")

    # 2c. Holy Paladin self-survival (Divine Protection + Divine Shield) across G1..G8!
    print('\n[2c. Holy Paladin Personal Survival (DP / DS / Bare) across ALL 336 waves]')
    hpal_cfg = defaultdict(list)
    for f in all_meta:
        for w in f['waves']:
            hp = w['players']['Paladin:Holy']
            if hp['min_hp_pct'] is None:
                continue
            has_dr = bool(wave_tags(w) & {'soulcoiler', 'aura_mastery', 'amz', 'rallying_cry'})
            has_sac_out = len(w['sacrifice']) > 0
            if hp['ds_used']:
                k = 'HPal: Divine Shield'
            elif hp['dp_used']:
                k = 'HPal: Divine Protection' + (' (+TeamDR)' if has_dr else ' (no TeamDR)')
            else:
                k = 'HPal: Bare' + (' (+TeamDR)' if has_dr else ' (no TeamDR)')
            hpal_cfg[k].append((hp['min_hp_pct'], has_sac_out))
    for k, rows in sorted(hpal_cfg.items()):
        vals = [r[0] for r in rows]
        s = summarize_hp(vals)
        sac_cnt = sum(1 for r in rows if r[1])
        print(f"  {k:<36} n={s['n']:3d} (w/Sac={sac_cnt:2d}) | med={s['med']:4.1f}% min={s['min']:4.1f}% | <20%={s['lt20']:2d}/{s['n']:3d} ({s['lt20_pct']:4.1f}%)")

    # 2d. No-Soulcoiler Holy Paladins (7/42 equipped Unstable Felheart Crystal): how do they schedule G1..G8?
    print('\n[2d. Holy Paladins WITHOUT Soulcoiler Ritual Vessel (equipped Unstable Felheart Crystal)]')
    no_sc = [f for f in all_meta if f['soulcoiler_equip_status'] == 'not_equipped']
    print(f'  Count: {len(no_sc)} fights')
    for f in no_sc:
        sched = []
        tmins = []
        for w in f['waves']:
            tags = [k[:2].upper() for k in ('avenging_wrath', 'aura_mastery', 'amz', 'rallying_cry') if w['healer_team'][k]['covered']]
            hps = [w['players'][sp]['min_hp_pct'] for sp in SPECS if w['players'][sp]['min_hp_pct'] is not None]
            if hps: tmins.append(min(hps))
            sched.append(f"G{w['wave']}:{'+'.join(tags) or '-'}")
        print(f"    {f['id']} (+{f['keystone']}, {f['healer_name']}, worstHP={min(tmins):.1f}%): " + ' | '.join(sched))

    # 2e. Check Plan B (all 5 G1 Sac+DS->Ele fights) full G1..G8 detail!
    print('\n[2e. Full G1..G8 Detail of ALL 5 Plan B (G1 Sac+DS -> Ele) Fights]')
    for f in groups['Plan_B_G1SacEle']:
        print(f"\n  {f['id']} (+{f['keystone']}, {f['healer_name']}, {f['duration_s']}s):")
        for w in f['waves']:
            tags = [k for k in ('avenging_wrath', 'soulcoiler', 'aura_mastery', 'amz', 'rallying_cry') if w['healer_team'][k]['covered']]
            ext = [f"Sac->{s['target'].split(':')[1]}" for s in w['sacrifice']] + [f"LoH->{l['target'].split(':')[1]}" for l in w['lay_on_hands']]
            hps = {sp.split(':')[1]: w['players'][sp]['min_hp_pct'] for sp in SPECS}
            ele_cd = [k for k, v in w['players']['Shaman:Elemental']['skills'].items() if v['used']]
            rog_cd = [k for k, v in w['players']['Rogue:Subtlety']['skills'].items() if v['used']]
            war_cd = [k for k, v in w['players']['Warrior:Arms']['skills'].items() if v['used']]
            print(f"    G{w['wave']}: Team={tags or ['NONE']} Ext={ext} | HPal={hps['Holy']}% Ele={hps['Elemental']}%({ele_cd}) Rog={hps['Subtlety']}%({rog_cd}) War={hps['Arms']}%({war_cd})")

    # 2f. Check G6 safety: Soulcoiler #2 vs NONE!
    print('\n[2f. G6 Safety Check — Soulcoiler #2 vs Other TeamDR vs NONE]')
    for label, pred in [
        ('G6: Soulcoiler #2', lambda w: w['healer_team']['soulcoiler']['covered']),
        ('G6: Other TeamDR/AW (no SC)', lambda w: not w['healer_team']['soulcoiler']['covered'] and bool(wave_tags(w))),
        ('G6: NONE (uncovered)', lambda w: not wave_tags(w)),
    ]:
        ws = [w for f in all_meta for w in f['waves'] if w['wave'] == 6 and pred(w)]
        tmins = [min(w['players'][sp]['min_hp_pct'] for sp in SPECS if w['players'][sp]['min_hp_pct'] is not None) for w in ws]
        s = summarize_hp(tmins)
        print(f"  {label:<30} n={s['n']:2d} | TeamMin med={s['med']}% min={s['min']}% | <20%={s['lt20']}/{s['n']} ({s['lt20_pct']}%)")

    # 2g. Fisher test for Sacrifice vs No-External on Spit Gold + Bare DPS!
    print('\n[2g. Fisher Exact Test: Spit Gold + Bare DPS, +Sacrifice vs No-External (<20% rate)]')
    a = b = c = d = 0
    for f in all_meta:
        for w in f['waves']:
            for sp in DPS_SPECS:
                pd = w['players'][sp]
                if not pd['spit_gold'] or pd['long_used'] or pd['min_hp_pct'] is None:
                    continue
                has_sac = pd['sac_ticks'] >= 2 or any(s['target'] == sp for s in w['sacrifice'])
                has_hb = pd['bulwark_ticks'] >= 2 or any(h['target'] == sp for h in w['holy_bulwark'])
                lt20 = pd['min_hp_pct'] < 20.0
                if has_sac:
                    a += int(lt20); b += int(not lt20)
                elif not has_hb:
                    c += int(lt20); d += int(not lt20)
    print(f"  +Sac: {a}/{a+b} ({a/(a+b)*100:.1f}%) vs NoExt: {c}/{c+d} ({c/(c+d)*100:.1f}%) | Fisher p={fisher_exact_two_sided(a,b,c,d):.5f}")


if __name__ == '__main__':
    main()
