#!/usr/bin/env python3
"""Master reproducible analysis script for Golden Serpent Subtlety Rogue burst & offense-defense verification.

Reads ONLY local cached data (zero network calls):
  - 59 cached Golden Serpent (2139) pull directories (55 Subtlety Rogue kills, 48 unique players)
  - data/experiments/golden-serpent-burst-supplement/ (18 +24 DamageDone tables, 10 +24 pre/post casts)
  - data/experiments/golden-serpent-1fPn-rogue-prepull/ & golden-serpent-1PYx-rogue-prepull/
  - data/wcl/supplementary/plus24-between-2139-2142/
  - data/experiments/kr-sub-rogue-talents/
"""
from collections import Counter, defaultdict
import json
from pathlib import Path
import statistics
import sys

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO_ROOT))

from battle_analysis import paths
from battle_analysis.collector import choose_pull, read_report

# Spell IDs
SB_ID = 121471          # Shadow Blades (暗影之刃)
SD_ID = 185313          # Shadow Dance (暗影之舞)
VANISH_ID = 1856        # Vanish (消失)
GOREMAW_ID = 426591     # Goremaw's Bite (赤喉之咬)
SECTECH_ID = 280719     # Secret Technique (秘技)
BLACK_POWDER_ID = 319175
SHURIKEN_STORM_ID = 197835
FEINT_ID = 1966         # Feint (佯攻)
CLOAK_ID = 31224        # Cloak of Shadows (暗影斗篷)
EVASION_ID = 5277       # Evasion (闪避)
VIAL_ID = 185311        # Crimson Vial (猩红之瓶)
SHROUD_ID = 114018      # Shroud of Concealment (潜伏帷幕)
FADE_AURA_ID = 386237   # Fade to Nothing (隐匿无踪)
HEALTH_POT_ID = 1295247 # Concentrated Silvermoon Health Potion
POT_IDS = {1236994, 1236616, 1295132}  # Recklessness, Light's Potential, Liquid Luster

PARTY_DR_CAST_IDS = {
    31821: 'AM',
    51052: 'AMZ',
    97462: 'Rally',
    374227: 'Zephyr',
    98008: 'SLT',
    196718: 'Darkness',
    1291894: 'Soulcoil',
    62618: 'Barrier',
    414660: 'MassBarrier',
}

GALE_DMG_ID = 1311988
SPIT_DOT_ID = 265773
GRAV_SLAM_ID = 1310755

SUPP_DIR = paths.data_path('experiments', 'golden-serpent-burst-supplement')


def find_2139_dirs():
    wcl = paths.wcl_cache()
    candidates = []
    for pattern in (
        '*-2139-*',
        'research-v1/kings-rest-extra-2139/*-2139-*',
        'issue-18-party-timelines/runs/*/*-2139-*',
    ):
        for p in sorted(wcl.glob(pattern)):
            if p.is_dir() and (p / 'fights.json').exists() and (p / 'casts-friendlies-01.json').exists():
                candidates.append(p)
    by_key = {}
    for p in candidates:
        meta = read_report(p / 'fights.json')
        code = meta['code']
        parts = p.name.split('-')
        fight_id = int(parts[1])
        pull_arg = None if parts[3] == 'auto' else int(parts[3])
        fight, pull = choose_pull(meta, fight_id, pull_arg, 2139)
        key = (code, fight['id'], pull['id'])
        has_buffs = (p / 'buffs-01.json').exists()
        if key not in by_key or (has_buffs and not (by_key[key] / 'buffs-01.json').exists()):
            by_key[key] = p
    return sorted(by_key.values(), key=lambda x: x.name)


def load_stream_pages(raw_dir, stem):
    pages = sorted(raw_dir.glob(f'{stem}-*.json'), key=lambda p: int(p.stem.rsplit('-', 1)[1]))
    out = []
    for p in pages:
        rep = read_report(p)
        for idx, ev in enumerate(rep['events']['data']):
            out.append({**ev, 'ref': f'{p.name}#/data/reportData/report/events/data/{idx}'})
    out.sort(key=lambda e: e['timestamp'])
    return out


def parse_buffs_field(ev):
    raw = ev.get('buffs', '')
    if not raw:
        return set()
    return {int(x) for x in str(raw).split('.') if x.isdigit()}


def detect_gale_waves(dt_events, start_ms):
    gale_evs = [e for e in dt_events if e.get('abilityGameID') == GALE_DMG_ID]
    if not gale_evs:
        return []
    waves, cur = [], [gale_evs[0]]
    for ev in gale_evs[1:]:
        if ev['timestamp'] - cur[-1]['timestamp'] > 10000:
            waves.append(cur)
            cur = [ev]
        else:
            cur.append(ev)
    waves.append(cur)
    return [
        {'wave': i, 't_start': (w[0]['timestamp'] - start_ms) / 1000.0,
         't_end': (w[-1]['timestamp'] - start_ms) / 1000.0, 'events': w}
        for i, w in enumerate(waves, 1)
    ]


def load_supplement_damage():
    """Return {code: {'total_entries': [...], 'boss_entries': [...], 'file': fname, 'alias': rX}}."""
    out = {}
    for b in (1, 2):
        fpath = SUPP_DIR / f'damage-tables-batch{b}-response.json'
        if not fpath.exists():
            continue
        doc = json.loads(fpath.read_text(encoding='utf-8'))
        rd = doc['data']['reportData']
        for alias, rep in rd.items():
            code = rep['code']
            tot = rep['totalDmg']['data']['entries']
            boss = rep['bossDmg']['data']['entries']
            out[code] = {
                'total_entries': tot,
                'boss_entries': boss,
                'file': paths.display(fpath),
                'alias': alias,
            }
    return out


def load_supplement_prepost():
    """Return {code: {'prepull': [...], 'postboss': [...], 'file': fname, 'alias': rX}}."""
    out = {}
    for b in (1, 2):
        fpath = SUPP_DIR / f'pre-post-casts-batch{b}-response.json'
        if not fpath.exists():
            continue
        doc = json.loads(fpath.read_text(encoding='utf-8'))
        rd = doc['data']['reportData']
        for alias, rep in rd.items():
            code = rep['code']
            out[code] = {
                'prepull': rep['prepull']['data'],
                'postboss': rep['postboss']['data'],
                'file': paths.display(fpath),
                'alias': alias,
            }
    # Also load existing 1fPn and 1PYx pre-pull + 1fPn post-boss
    for code, fname in (
        ('1fPnAdcbGTBJk28C', 'golden-serpent-1fPn-rogue-prepull/response.json'),
        ('1PYxd8KL36QpjXMH', 'golden-serpent-1PYx-rogue-prepull/response.json'),
    ):
        p = paths.data_path('experiments', fname)
        if p.exists():
            doc = json.loads(p.read_text(encoding='utf-8'))
            rep = doc['data']['reportData']['report']
            pre = rep['prepull']['data']
            post = []
            if code == '1fPnAdcbGTBJk28C':
                xp = paths.data_path('wcl', 'supplementary', 'plus24-between-2139-2142', 'casts-friendlies-01.json')
                if xp.exists():
                    post = read_report(xp)['events']['data']
            out[code] = {'prepull': pre, 'postboss': post, 'file': paths.display(p), 'alias': 'report'}
    return out


def analyze():
    dirs = find_2139_dirs()
    dmg_supp = load_supplement_damage()
    prepost_supp = load_supplement_prepost()

    runs = {}
    bursts = []
    g6_all = []
    no_pdr_waves = []
    pre_evasion_cases = []

    for d in dirs:
        meta = read_report(d / 'fights.json')
        master = read_report(d / 'master-data.json')['masterData']
        parts = d.name.split('-')
        fight_id = int(parts[1])
        pull_arg = None if parts[3] == 'auto' else int(parts[3])
        fight, pull = choose_pull(meta, fight_id, pull_arg, 2139)
        if not pull.get('kill'):
            continue

        actors = {a['id']: a for a in master['actors']}
        abilities = {a['gameID']: a['name'] for a in master['abilities']}
        cf = load_stream_pages(d, 'casts-friendlies')
        dt = load_stream_pages(d, 'damage-taken')

        rogue_ids = []
        for a in master['actors']:
            if a.get('subType') == 'Rogue':
                ab_ids = {e.get('abilityGameID') for e in cf if e.get('sourceID') == a['id'] and e.get('type') == 'cast'}
                if SD_ID in ab_ids or SB_ID in ab_ids:
                    rogue_ids.append(a['id'])
        if not rogue_ids:
            continue

        code = meta['code']
        ks = fight.get('keystoneLevel')
        start_ms = pull['startTime']
        end_ms = pull['endTime']
        dur_s = (end_ms - start_ms) / 1000.0
        gales = detect_gale_waves(dt, start_ms)
        grav_evs = [e for e in dt if e.get('abilityGameID') == GRAV_SLAM_ID]
        guard_end = round((grav_evs[-1]['timestamp'] - start_ms) / 1000.0, 1) if grav_evs else None

        # Next dungeon pull after Golden Serpent
        pulls_sorted = sorted(fight.get('dungeonPulls', []), key=lambda x: x['startTime'])
        next_pull = None
        for idx_p, pl in enumerate(pulls_sorted):
            if pl['id'] == pull['id'] and idx_p + 1 < len(pulls_sorted):
                next_pull = pulls_sorted[idx_p + 1]
                break
        prev_pull = None
        for idx_p, pl in enumerate(pulls_sorted):
            if pl['id'] == pull['id'] and idx_p > 0:
                prev_pull = pulls_sorted[idx_p - 1]
                break

        pdr_casts = [
            ((e['timestamp'] - start_ms) / 1000.0, PARTY_DR_CAST_IDS[e['abilityGameID']], e['ref'])
            for e in cf if e.get('type') == 'cast' and e.get('abilityGameID') in PARTY_DR_CAST_IDS
        ]

        for rid in rogue_ids:
            rname = actors[rid]['name']
            rc = [e for e in cf if e.get('sourceID') == rid and e.get('type') == 'cast']
            rdt = [e for e in dt if e.get('targetID') == rid and e.get('type') == 'damage']

            sb_c = [e for e in rc if e.get('abilityGameID') == SB_ID]
            sd_c = [e for e in rc if e.get('abilityGameID') == SD_ID]
            st_c = [e for e in rc if e.get('abilityGameID') == SECTECH_ID]
            gm_c = [e for e in rc if e.get('abilityGameID') == GOREMAW_ID]
            van_c = [e for e in rc if e.get('abilityGameID') == VANISH_ID]
            pot_c = [e for e in rc if e.get('abilityGameID') in POT_IDS]
            ev_c = [e for e in rc if e.get('abilityGameID') == EVASION_ID]
            cl_c = [e for e in rc if e.get('abilityGameID') == CLOAK_ID]
            vial_c = [e for e in rc if e.get('abilityGameID') == VIAL_ID]
            hp_c = [e for e in rc if e.get('abilityGameID') == HEALTH_POT_ID]
            ss_c = [e for e in rc if e.get('abilityGameID') == SHURIKEN_STORM_ID]

            sb_t = [(e['timestamp'] - start_ms) / 1000.0 for e in sb_c]
            sd_t = [(e['timestamp'] - start_ms) / 1000.0 for e in sd_c]
            st_t = [(e['timestamp'] - start_ms) / 1000.0 for e in st_c]
            van_t = [(e['timestamp'] - start_ms) / 1000.0 for e in van_c]
            pot_t = [(e['timestamp'] - start_ms) / 1000.0 for e in pot_c]
            ev_t = [(e['timestamp'] - start_ms) / 1000.0 for e in ev_c]

            # Strategy classification
            n_sb = len(sb_t)
            aligned = next((i for i, ts in enumerate(sb_t, 1) if any(abs(tp - ts) <= 6.0 for tp in pot_t)), None)
            if n_sb == 3:
                strat = '3-SB-opener' if sb_t[0] < 15 else '3-SB-delayed'
            elif n_sb == 2:
                gap12 = sb_t[1] - sb_t[0]
                if aligned == 2 and gap12 >= 100:
                    strat = '2-SB-hold-pot'
                elif aligned == 2:
                    strat = '2-SB-onCD-pot'
                elif pot_t:
                    strat = '2-SB-pot-unaligned'
                else:
                    strat = '2-SB-no-pot'
            else:
                strat = f'{n_sb}-SB'

            runs[code] = {
                'code': code, 'fight': fight['id'], 'ks': ks, 'dur': round(dur_s, 1),
                'rogue': rname, 'rid': rid, 'dir': paths.display(d),
                'strat': strat, 'n_sb': n_sb, 'sb_t': [round(x, 2) for x in sb_t],
                'pot_t': [round(x, 2) for x in pot_t], 'guard_end': guard_end,
                'start_ms': start_ms, 'end_ms': end_ms,
                'prev_pull': prev_pull, 'next_pull': next_pull,
                'n_vial': len(vial_c), 'n_hppot': len(hp_c),
            }

            # Q1 bursts
            for b_idx, sb_e in enumerate(sb_c, 1):
                t_sb = (sb_e['timestamp'] - start_ms) / 1000.0
                if dur_s - t_sb < 30.0:
                    continue
                rel_sds = [(t - t_sb, t) for t in sd_t if t >= t_sb - 1.5]
                if len(rel_sds) < 3:
                    continue
                sd1_r, sd1_a = rel_sds[0]
                sd2_r, sd2_a = rel_sds[1]
                sd3_r, sd3_a = rel_sds[2]
                if not (-1.5 <= sd1_r <= 2.0 and 6.0 <= sd2_r <= 12.5):
                    continue
                rel_sts = [t - t_sb for t in st_t if -1.0 <= t - t_sb <= sd3_r + 3.0]
                st_in_sd1 = [t for t in rel_sts if sd1_r - 0.5 <= t <= sd1_r + 8.0]
                st_in_sd2 = [t for t in rel_sts if sd2_r - 0.5 <= t <= sd2_r + 8.5]
                st_between_sd2_sd3 = [t for t in rel_sts if sd2_r + 8.5 < t < sd3_r - 2.5]
                st_at_sd3 = [t for t in rel_sts if abs(t - sd3_r) <= 2.5]
                if st_in_sd2:
                    st_mode = 'ST2_in_SD2'
                elif st_between_sd2_sd3:
                    st_mode = 'ST2_naked_before_SD3'
                elif st_at_sd3:
                    st_mode = 'ST2_paired_with_SD3'
                else:
                    st_mode = 'other'
                ss_in_window = sum(1 for e in ss_c if t_sb <= (e['timestamp'] - start_ms) / 1000.0 <= t_sb + 20.0)
                ctx = 'opener/guard' if t_sb < 42 else ('adds-spawn' if (52 <= t_sb <= 70 or 117 <= t_sb <= 136 or 182 <= t_sb <= 200) else 'ST/clean')
                bursts.append({
                    'code': code, 'rogue': rname, 'ks': ks, 'b_idx': b_idx,
                    't_sb': round(t_sb, 2), 'sd2': round(sd2_r, 2), 'sd3': round(sd3_r, 2),
                    'st_mode': st_mode, 'ss_20s': ss_in_window, 'ctx': ctx,
                    'ref': f"{paths.display(d)}/{sb_e['ref']}",
                })

            # Q1 G6 + Q3 No-PDR Gales
            spit_dots = [e for e in rdt if e.get('abilityGameID') == SPIT_DOT_ID]
            for ev_e in ev_c:
                tev = (ev_e['timestamp'] - start_ms) / 1000.0
                for w in gales:
                    if w['wave'] in (1, 3, 5, 7) and 1.5 <= w['t_start'] - tev <= 6.5:
                        spit_after = [round((e['timestamp'] - ev_e['timestamp']) / 1000.0, 2)
                                      for e in spit_dots if 0 <= (e['timestamp'] - ev_e['timestamp']) / 1000.0 <= 3.5]
                        if spit_after:
                            pre_evasion_cases.append({
                                'code': code, 'rogue': rname, 'ks': ks, 'wave': w['wave'],
                                't_ev': round(tev, 2), 'gale_t0': round(w['t_start'], 2),
                                'lead': round(w['t_start'] - tev, 2), 'spit_after': spit_after,
                                'ref': f"{paths.display(d)}/{ev_e['ref']}",
                            })

            for w in gales:
                w_num = w['wave']
                t0, t1 = w['t_start'], w['t_end']
                wave_pdrs = [
                    pname for tp, pname, _ in pdr_casts
                    if (t0 - 15.0 <= tp <= t1 if pname == 'Soulcoil' else t0 - 6.0 <= tp <= t1)
                ]
                r_ticks = [e for e in w['events'] if e.get('targetID') == rid]
                has_cloak = any(t0 - 3.0 <= (e['timestamp'] - start_ms) / 1000.0 <= t1 for e in cl_c)
                has_evasion = any(t0 - 9.0 <= (e['timestamp'] - start_ms) / 1000.0 <= t1 for e in ev_c)
                has_vial = any(t0 - 4.0 <= (e['timestamp'] - start_ms) / 1000.0 <= t1 + 1.0 for e in vial_c)
                has_hppot = any(t0 - 3.0 <= (e['timestamp'] - start_ms) / 1000.0 <= t1 + 1.0 for e in hp_c)
                fade_ticks = sum(1 for e in r_ticks if FADE_AURA_ID in parse_buffs_field(e))
                hp_pcts = [100.0 * e['hitPoints'] / e['maxHitPoints'] for e in r_ticks if e.get('hitPoints') is not None and e.get('maxHitPoints')]
                min_hp = round(min(hp_pcts), 1) if hp_pcts else None
                rel_sd = [round(t - t0, 2) for t in sd_t if t0 - 8.0 <= t <= t1]
                rel_van = [round(t - t0, 2) for t in van_t if t0 - 8.0 <= t <= t1]

                if w_num == 6:
                    prev_sbs = [ts for ts in sb_t if ts < t0]
                    sb2_t = prev_sbs[-1] if prev_sbs else None
                    sd2_abs, sd3_abs, sd3_mode = None, None, None
                    if sb2_t is not None:
                        sds_after = [t for t in sd_t if t >= sb2_t - 1.5]
                        if len(sds_after) >= 2:
                            sd2_abs = round(sds_after[1], 2)
                        if len(sds_after) >= 3:
                            sd3_abs = round(sds_after[2], 2)
                        # Match burst mode
                        mb = [b for b in bursts if b['code'] == code and abs(b['t_sb'] - sb2_t) < 0.2]
                        if mb:
                            sd3_mode = mb[0]['st_mode']
                    # Determine source of Fade on G6
                    fade_src = 'none'
                    if fade_ticks > 0:
                        if any(-8.0 <= tv <= 5.0 for tv in rel_van):
                            fade_src = 'Vanish'
                        elif sd3_abs is not None and t0 - 8.0 <= sd3_abs <= t1:
                            fade_src = 'SD3'
                        elif sd2_abs is not None and t0 - 8.0 <= sd2_abs <= t1:
                            fade_src = 'SD2'
                        else:
                            fade_src = 'SD_other'
                    g6_all.append({
                        'code': code, 'rogue': rname, 'ks': ks, 'strat': strat,
                        'sb2_t': round(sb2_t, 2) if sb2_t else None, 'g6_t0': round(t0, 2),
                        'sd2_abs': sd2_abs, 'sd3_abs': sd3_abs, 'sd3_mode': sd3_mode,
                        'fade_ticks': fade_ticks, 'n_ticks': len(r_ticks), 'fade_src': fade_src,
                        'evasion': has_evasion, 'cloak': has_cloak, 'pdr': wave_pdrs, 'min_hp': min_hp,
                        'rel_sd': rel_sd, 'rel_van': rel_van,
                    })

                if not wave_pdrs and not has_cloak:
                    no_pdr_waves.append({
                        'code': code, 'rogue': rname, 'ks': ks, 'wave': w_num, 't0': round(t0, 2),
                        'evasion': has_evasion, 'fade_ticks': fade_ticks, 'n_ticks': len(r_ticks),
                        'vial': has_vial, 'hppot': has_hppot, 'min_hp': min_hp,
                        'rel_sd': rel_sd, 'rel_van': rel_van,
                    })

    # ================= PRINT REPORT =================
    print('=================================================================')
    print('Q1: SHADOW BLADES -> SD3 RHYTHM BY SECRET TECHNIQUE (280719) MODE')
    print('=================================================================')
    print(f'Total double-dance bursts with >=30s remaining: {len(bursts)} across {len({b["rogue"] for b in bursts})} unique players')
    for mode in ('ST2_paired_with_SD3', 'ST2_in_SD2', 'ST2_naked_before_SD3', 'other'):
        sub = [b for b in bursts if b['st_mode'] == mode]
        if not sub:
            continue
        vals = [b['sd3'] for b in sub]
        ss = [b['ss_20s'] for b in sub]
        q25, q50, q75 = statistics.quantiles(vals, n=4) if len(vals) >= 4 else (min(vals), statistics.median(vals), max(vals))
        print(f'  {mode:22s}: n={len(sub):3d} ({100*len(sub)/len(bursts):4.1f}%) | SD3-SB: min={min(vals):5.2f} p25={q25:5.2f} med={q50:5.2f} p75={q75:5.2f} max={max(vals):5.2f} | med_SS_20s={statistics.median(ss):.1f}')

    # Check exact hit rate of #23's 21.6-22.9s and #24's G6 prediction
    all_sd3 = [b['sd3'] for b in bursts]
    print(f'\n  In #23 range [21.6, 22.9]s: {sum(1 for x in all_sd3 if 21.6 <= x <= 22.9)}/{len(all_sd3)} ({100*sum(1 for x in all_sd3 if 21.6 <= x <= 22.9)/len(all_sd3):.1f}%)')
    print(f'  In [20.0, 24.0]s:           {sum(1 for x in all_sd3 if 20.0 <= x <= 24.0)}/{len(all_sd3)} ({100*sum(1 for x in all_sd3 if 20.0 <= x <= 24.0)/len(all_sd3):.1f}%)')
    print(f'  In [32.0, 46.0]s (2nd peak):{sum(1 for x in all_sd3 if 32.0 <= x <= 46.0)}/{len(all_sd3)} ({100*sum(1 for x in all_sd3 if 32.0 <= x <= 46.0)/len(all_sd3):.1f}%)')

    # G6 prediction by SB2 time bin
    print('\n--- Q1: G6 FADE COVERAGE BY SB2 TIMING BIN ---')
    for label, lo, hi in (
        ('SB2 < 148s (early/3-SB)', 90, 148),
        ('SB2 148-152.5s (#24 window)', 148, 152.5),
        ('SB2 152.5-160s (danger gap)', 152.5, 160),
        ('SB2 160-170s (late SB2 -> SD2 covers G6)', 160, 170),
    ):
        sub = [g for g in g6_all if g['sb2_t'] is not None and lo <= g['sb2_t'] < hi and not g['cloak']]
        f5 = sum(1 for g in sub if g['fade_ticks'] >= 5)
        f4 = sum(1 for g in sub if g['fade_ticks'] >= 4)
        by_src = Counter(g['fade_src'] for g in sub)
        print(f'  {label:42s}: n={len(sub):2d} | Fade>=5/6: {f5:2d}/{len(sub):2d} ({100*f5/len(sub) if sub else 0:4.1f}%) | Fade>=4/6: {f4:2d}/{len(sub):2d} | sources={dict(by_src)}')
    print('\n  Detail for #24 window SB2 in [148, 152.5]s:')
    for g in sorted([x for x in g6_all if x['sb2_t'] and 148 <= x['sb2_t'] <= 152.5], key=lambda x: x['sb2_t']):
        print(f"    {g['code']} {g['rogue']:12s} +{g['ks']} SB2={g['sb2_t']:6.2f} SD3={str(g['sd3_abs']):>6s} mode={str(g['sd3_mode']):20s} Fade={g['fade_ticks']}/6 ({g['fade_src']}) minHP={g['min_hp']}% PDR={g['pdr']}")

    print('\n=================================================================')
    print('Q2: 18 +24 RUNS DAMAGE DONE COMPARISON (TOTAL & BOSS-ONLY)')
    print('=================================================================')
    by_strat_dmg = defaultdict(list)
    for code, drec in dmg_supp.items():
        r = runs[code]
        dur = r['dur']
        # Find rogue entry in total_entries & boss_entries
        r_tot = next((e for e in drec['total_entries'] if e.get('id') == r['rid'] or e.get('name') == r['rogue']), None)
        r_boss = next((e for e in drec['boss_entries'] if e.get('id') == r['rid'] or e.get('name') == r['rogue']), None)
        party_tot = sum(e.get('total', 0) for e in drec['total_entries'])
        party_boss = sum(e.get('total', 0) for e in drec['boss_entries'])
        r_tot_dps = r_tot['total'] / dur / 1000.0 if r_tot else 0
        r_boss_dps = r_boss['total'] / dur / 1000.0 if r_boss else 0
        r_boss_m = r_boss['total'] / 1e6 if r_boss else 0
        r_tot_m = r_tot['total'] / 1e6 if r_tot else 0
        boss_share = 100.0 * r_boss['total'] / party_boss if (r_boss and party_boss) else 0
        party_boss_dps = party_boss / dur / 1000.0 if party_boss else 0
        row = {
            'code': code, 'rogue': r['rogue'], 'strat': r['strat'], 'dur': dur,
            'sb_t': r['sb_t'], 'pot_t': r['pot_t'],
            'r_tot_dps': round(r_tot_dps, 1), 'r_boss_dps': round(r_boss_dps, 1),
            'r_tot_m': round(r_tot_m, 2), 'r_boss_m': round(r_boss_m, 2),
            'boss_share': round(boss_share, 1), 'party_boss_dps': round(party_boss_dps, 1),
        }
        by_strat_dmg[r['strat']].append(row)

    for strat in ('3-SB-opener', '3-SB-delayed', '2-SB-hold-pot', '2-SB-no-pot'):
        grp = by_strat_dmg.get(strat, [])
        if not grp:
            continue
        print(f'\n--- {strat} (n={len(grp)}) | med dur={statistics.median([x["dur"] for x in grp]):.1f}s | med Rogue Total DPS={statistics.median([x["r_tot_dps"] for x in grp]):.1f}k | med Rogue Boss DPS={statistics.median([x["r_boss_dps"] for x in grp]):.1f}k | med Boss Share={statistics.median([x["boss_share"] for x in grp]):.1f}% ---')
        for x in sorted(grp, key=lambda r: -r['r_boss_dps']):
            print(f"  {x['code']} {x['rogue']:12s} dur={x['dur']:5.1f}s TotDPS={x['r_tot_dps']:5.1f}k BossDPS={x['r_boss_dps']:5.1f}k ({x['r_boss_m']:5.2f}M, {x['boss_share']:4.1f}%) PartyBossDPS={x['party_boss_dps']:6.1f}k SB={x['sb_t']} Pot={x['pot_t']}")

    print('\n=================================================================')
    print('Q2: 12 +24 RUNS PRE-PULL & POST-BOSS TRANSITION AUDIT')
    print('=================================================================')
    for code in sorted(prepost_supp.keys(), key=lambda c: (runs[c]['strat'], c)):
        r = runs[code]
        pp = prepost_supp[code]
        pre_sbs = [round((e['timestamp'] - r['start_ms']) / 1000.0, 1) for e in pp['prepull'] if e.get('abilityGameID') == SB_ID and e.get('type') == 'cast']
        pre_pots = [round((e['timestamp'] - r['start_ms']) / 1000.0, 1) for e in pp['prepull'] if e.get('abilityGameID') in POT_IDS and e.get('type') == 'cast']
        pre_evs = [round((e['timestamp'] - r['start_ms']) / 1000.0, 1) for e in pp['prepull'] if e.get('abilityGameID') == EVASION_ID and e.get('type') == 'cast']
        post_sbs = [round((e['timestamp'] - r['end_ms']) / 1000.0, 1) for e in pp['postboss'] if e.get('abilityGameID') == SB_ID and e.get('type') == 'cast']
        post_pots = [round((e['timestamp'] - r['end_ms']) / 1000.0, 1) for e in pp['postboss'] if e.get('abilityGameID') in POT_IDS and e.get('type') == 'cast']
        post_shroud = [round((e['timestamp'] - r['end_ms']) / 1000.0, 1) for e in pp['postboss'] if e.get('abilityGameID') == SHROUD_ID and e.get('type') == 'cast']
        next_gap = round((r['next_pull']['startTime'] - r['end_ms']) / 1000.0, 1) if r['next_pull'] else None
        last_sb_to_post_sb = round(post_sbs[0] + (r['dur'] - r['sb_t'][-1]), 1) if (post_sbs and r['sb_t']) else None
        print(f"  [{r['strat']:13s}] {code} {r['rogue']:12s} dur={r['dur']:5.1f}s | preSB={pre_sbs} prePot={pre_pots} | bossSB={r['sb_t']} bossPot={r['pot_t']} | nextPull=+{next_gap}s postShroud={post_shroud} postSB={post_sbs} (sinceLastSB={last_sb_to_post_sb}s) postPot={post_pots}")

    print('\n=================================================================')
    print('Q3: NO-PARTY-DR, NO-CLOAK GALE WAVES SUMMARY (n={})'.format(len(no_pdr_waves)))
    print('=================================================================')
    groups = {
        'Evasion': [w for w in no_pdr_waves if w['evasion']],
        'NoEv + Fade>=5/6': [w for w in no_pdr_waves if not w['evasion'] and w['fade_ticks'] >= 5],
        'NoEv + Fade 1-4/6': [w for w in no_pdr_waves if not w['evasion'] and 1 <= w['fade_ticks'] <= 4],
        'NoEv + Bare Feint (Fade 0/6)': [w for w in no_pdr_waves if not w['evasion'] and w['fade_ticks'] == 0],
    }
    for label, sub in groups.items():
        hps = [w['min_hp'] for w in sub if w['min_hp'] is not None]
        lt30 = sum(1 for h in hps if h < 30)
        lt20 = sum(1 for h in hps if h < 20)
        vials = sum(1 for w in sub if w['vial'])
        hppots = sum(1 for w in sub if w['hppot'])
        print(f'  {label:30s}: n={len(sub):2d} | medMinHP={statistics.median(hps):4.1f}% | <30%={lt30:2d} ({100*lt30/len(hps):4.1f}%) | <20%={lt20:2d} ({100*lt20/len(hps):4.1f}%) | Vial={vials} HPPot={hppots}')

    # Check ALL Vanish on no-PDR Gale (including 弋江水!)
    print('\n  All Vanish [-5.0, +4.0]s around no-PDR, no-Cloak Gale:')
    for w in no_pdr_waves:
        if any(-5.0 <= tv <= 4.0 for tv in w['rel_van']):
            print(f"    {w['code']} {w['rogue']:12s} +{w['ks']} G{w['wave']} relVan={w['rel_van']} relSD={w['rel_sd']} Fade={w['fade_ticks']}/{w['n_ticks']} Ev={int(w['evasion'])} minHP={w['min_hp']}%")

    print(f'\n  Pre-Evasion on Spit Gold tick 3 into odd Gale (lead 1.5-6.5s): n={len(pre_evasion_cases)}')
    for x in pre_evasion_cases:
        print(f"    {x['code']} {x['rogue']:12s} +{x['ks']} G{x['wave']} Ev={x['t_ev']} Gale={x['gale_t0']} (lead={x['lead']}s) spit_after={x['spit_after']} | {x['ref']}")


if __name__ == '__main__':
    analyze()
