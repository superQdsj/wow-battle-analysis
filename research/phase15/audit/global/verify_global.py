"""Standalone Phase 15 Master Agent independent verification script for global,
cross-boss, cooldown, tank melee/resource, tolerance, and role-comparison audits.

Does NOT call battle_analysis.analyzer, phase13.run, or phase14.analyze_cohort.
Reads raw WCL JSON pages directly from phase14/samples.json paths.
"""
from collections import Counter, defaultdict
import json
from pathlib import Path
from statistics import median

ROOT = Path('/Users/xialiqun/Desktop/wow-battle-analysis')
OUT_DIR = ROOT / 'results/phase15/audit/global'


def load_raw_pull(pull_dir: Path, fight_id: int, encounter_id: int):
    fights_doc = json.loads((pull_dir / 'fights.json').read_text())['data']['reportData']['report']
    master_doc = json.loads((pull_dir / 'master-data.json').read_text())['data']['reportData']['report']
    fight = [f for f in fights_doc['fights'] if f['id'] == fight_id][0]
    pulls = [p for p in fight['dungeonPulls'] if p['encounterID'] == encounter_id]
    kills = [p for p in pulls if p['kill']]
    pull = kills[0] if len(kills) == 1 else pulls[0]
    md = master_doc['masterData']
    actors = {a['id']: a for a in md['actors']}
    abilities = {a['gameID']: a['name'] for a in md['abilities']}
    party = {
        aid: {
            'id': aid,
            'name': actors[aid]['name'],
            'server': actors[aid].get('server'),
            'class': actors[aid].get('subType'),
            'spec': spec,
        }
        for aid, spec in zip(fight['friendlyPlayers'], fight['friendlySpecs'])
    }

    streams = {}
    for stem in ('casts-friendlies', 'casts-enemies', 'damage-taken', 'buffs', 'healing'):
        pages = sorted(pull_dir.glob(f'{stem}-*.json'), key=lambda p: int(p.stem.rsplit('-', 1)[1]))
        evs = []
        for pg in pages:
            data = json.loads(pg.read_text())['data']['reportData']['report']['events']['data']
            for idx, e in enumerate(data):
                e['_ref'] = f"{fights_doc['code']}/fight{fight_id}/pull{pull['id']}/{pg.name}#/data/reportData/report/events/data/{idx}"
                evs.append(e)
        evs.sort(key=lambda x: x['timestamp'])
        streams[stem] = evs
    return fights_doc, fight, pull, actors, abilities, party, streams


def stats_intervals(vals_ms):
    if not vals_ms:
        return {'n': 0, 'min_s': None, 'median_s': None, 'max_s': None}
    s = sorted(v / 1000.0 for v in vals_ms)
    return {
        'n': len(s),
        'min_s': round(s[0], 2),
        'median_s': round(median(s), 2),
        'max_s': round(s[-1], 2),
    }


def main():
    samples = json.loads((ROOT / 'phase14/samples.json').read_text())

    # 1. Global spell cast counts & within-boss cast intervals per spec
    monitored_casts = {
        'Subtlety': {
            1966: 'Feint', 31224: 'Cloak of Shadows', 5277: 'Evasion',
            185311: 'Crimson Vial', 1766: 'Kick', 1856: 'Vanish',
            408: 'Kidney Shot', 1833: 'Cheap Shot', 36554: 'Shadowstep', 2983: 'Sprint',
            1295247: 'Health Potion',
        },
        'Arms': {
            23920: 'Spell Reflection', 386208: 'Defensive Stance', 118038: 'Die by the Sword',
            97462: 'Rallying Cry', 202168: 'Impending Victory', 6552: 'Pummel',
            6544: 'Heroic Leap', 107570: 'Storm Bolt', 46968: 'Shockwave',
            58984: 'Shadowmeld', 18499: 'Berserker Rage', 1295247: 'Health Potion',
        },
        'Elemental': {
            108271: 'Astral Shift', 198103: 'Earth Elemental', 8004: 'Healing Surge',
            1295247: 'Health Potion', 57994: 'Wind Shear', 2645: 'Ghost Wolf',
            79206: "Spiritwalker's Grace", 192063: 'Gust of Wind', 58875: 'Spirit Walk',
            192077: 'Wind Rush Totem', 192058: 'Capacitor Totem', 51490: 'Thunderstorm',
            51485: 'Earthgrab Totem', 51886: 'Cleanse Spirit', 383013: 'Poison Cleansing Totem',
            370: 'Purge', 108270: 'Stone Bulwark Totem', 192249: 'Storm Elemental',
        },
        'Blood': {
            55233: 'Vampiric Blood', 48707: 'Anti-Magic Shell', 49039: 'Lichborne',
            48792: 'Icebound Fortitude', 51052: 'Anti-Magic Zone', 49028: 'Dancing Rune Weapon',
            48743: 'Death Pact', 49998: 'Death Strike', 1295247: 'Health Potion',
            48265: "Death's Advance", 49576: 'Death Grip', 108199: "Gorefiend's Grasp",
            47528: 'Mind Freeze', 207167: 'Blinding Sleet', 61999: 'Raise Ally',
        },
        'Holy': {
            31884: 'Avenging Wrath', 31821: 'Aura Mastery', 432459: 'Holy Bulwark',
            432472: 'Sacred Weapon', 1291894: 'Soulcoil Barrier', 6940: 'Blessing of Sacrifice',
            1022: 'Blessing of Protection', 633: 'Lay on Hands', 498: 'Divine Protection',
            642: 'Divine Shield', 4987: 'Cleanse', 96231: 'Rebuke', 853: 'Hammer of Justice',
            190784: 'Divine Steed', 1254339: 'Unstable Felheart Crystal',
        },
    }

    cast_counts = defaultdict(Counter)           # spec -> abilityID -> count
    cast_counts_by_boss = defaultdict(lambda: defaultdict(Counter))  # spec -> bid -> abilityID -> count
    cast_intervals = defaultdict(lambda: defaultdict(list))  # spec -> abilityID -> [dt_ms]
    cast_events_sample = defaultdict(list)

    # 2. Tank melee & damage breakdown (all 5 specs, all 20 fights)
    melee_by_spec = defaultdict(lambda: {'hits': 0, 'raw_dmg': 0, 'amount': 0, 'absorbed': 0, 'parried': 0, 'blocked': 0, 'zero_hits': 0, 'by_boss': defaultdict(lambda: {'hits': 0, 'raw_dmg': 0})})
    nonmelee_by_spec = defaultdict(lambda: {'hits': 0, 'raw_dmg': 0, 'amount': 0, 'absorbed': 0, 'by_boss': defaultdict(lambda: {'hits': 0, 'raw_dmg': 0})})
    bdk_blood_shield_absorbs = {'melee': {'count': 0, 'amount': 0}, 'non_melee': {'count': 0, 'amount': 0}, 'by_spell': Counter()}
    bdk_all_absorbs_by_spell = defaultdict(lambda: {'count': 0, 'amount': 0, 'vs_melee': 0, 'vs_non_melee': 0})

    # 3. Special absorb investigation: 386208 (Defensive Stance) & 206967 (Will of the Necropolis)
    special_absorbs = defaultdict(lambda: {'count': 0, 'total_amount': 0, 'samples': [], 'by_extra_spell': Counter()})

    # 4. Resource & Bone Shield stack & Spatial coordinate availability in raw data
    bdk_resource_check = {'damage_events_with_rp': 0, 'damage_events_total': 0, 'heal_events_with_rp': 0, 'heal_events_total': 0, 'bone_shield_stack_events': Counter(), 'sample_rp_event': None, 'sample_bs_stack_events': []}
    spatial_check = {'damage_with_xy': 0, 'damage_total': 0, 'heal_with_xy': 0, 'heal_total': 0}

    # 5. Friendly casts on non-monitored spells & deaths/removedebuffs/aura mastery buffs
    removedebuff_events = []
    aura_mastery_buff_targets = Counter()
    sac_casts_vs_buffs = []

    # 6. Check 80ms vs 100ms pulse clustering difference across ALL 20 fights for ALL boss mechanics
    p13_mechs = json.loads((ROOT / 'phase13/mechanics.json').read_text())
    core_mechs = json.loads((ROOT / 'battle_analysis/mechanics.json').read_text())['encounters']
    tolerance_diffs = []

    # 7. Check all deaths or near-deaths (hitPoints == 0 in damage-taken)
    zero_hp_damage_events = []

    # 8. Check fight durations and boss intervals (within-fight timestamps)
    fight_summary = []

    for s in samples:
        tid = s['id']
        boss_times = {}
        for bid_str, rel in s['pulls'].items():
            bid = int(bid_str)
            fights_doc, fight, pull, actors, abilities, party, streams = load_raw_pull(ROOT / rel, s['fight'], bid)
            spec_by_aid = {aid: info['spec'] for aid, info in party.items()}
            aid_by_spec = {info['spec']: aid for aid, info in party.items()}
            enemy_ids = {a['id'] for a in pull['enemyNPCs']} | {-1}
            boss_times[bid_str] = (pull['startTime'], pull['endTime'])
            fight_summary.append({
                'team': tid, 'code': s['code'], 'fight': s['fight'], 'boss': bid,
                'pull_id': pull['id'], 'duration_s': round((pull['endTime'] - pull['startTime']) / 1000.0, 2),
                'startTime': pull['startTime'], 'endTime': pull['endTime'],
            })

            # Friendly casts
            per_actor_spell_ts = defaultdict(list)
            for ev in streams['casts-friendlies']:
                if ev['type'] != 'cast' or ev['sourceID'] not in party:
                    continue
                spec = spec_by_aid[ev['sourceID']]
                aid_spell = ev['abilityGameID']
                if aid_spell in monitored_casts.get(spec, {}):
                    cast_counts[spec][aid_spell] += 1
                    cast_counts_by_boss[spec][bid_str][aid_spell] += 1
                    per_actor_spell_ts[(spec, aid_spell)].append(ev['timestamp'])
                if spec == 'Holy' and aid_spell == 6940:
                    sac_casts_vs_buffs.append({
                        'team': tid, 'boss': bid, 'ts': ev['timestamp'] - pull['startTime'],
                        'targetSpec': spec_by_aid.get(ev.get('targetID'), str(ev.get('targetID'))),
                        'ref': ev['_ref'],
                    })
            for (spec, spell_id), ts_list in per_actor_spell_ts.items():
                ts_list.sort()
                for a, b in zip(ts_list, ts_list[1:]):
                    cast_intervals[spec][spell_id].append(b - a)

            # Damage taken
            bdk_aid = aid_by_spec['Blood']
            for ev in streams['damage-taken']:
                if ev['type'] != 'damage' or ev['targetID'] not in party:
                    continue
                spatial_check['damage_total'] += 1
                if 'x' in ev and 'y' in ev:
                    spatial_check['damage_with_xy'] += 1
                spec = spec_by_aid[ev['targetID']]
                raw_dmg = ev.get('amount', 0) + ev.get('absorbed', 0)
                if ev.get('hitPoints') == 0:
                    zero_hp_damage_events.append({
                        'team': tid, 'boss': bid, 'spec': spec,
                        'rel_s': round((ev['timestamp'] - pull['startTime']) / 1000.0, 2),
                        'spell': abilities.get(ev['abilityGameID'], str(ev['abilityGameID'])),
                        'abilityID': ev['abilityGameID'], 'amount': ev.get('amount', 0),
                        'overkill': ev.get('overkill', 0), 'ref': ev['_ref'],
                    })
                # Enemy damage only (sourceID in enemy_ids or not friendly)
                if ev['sourceID'] not in party:
                    if ev['abilityGameID'] == 1:
                        m = melee_by_spec[spec]
                        m['hits'] += 1
                        m['raw_dmg'] += raw_dmg
                        m['amount'] += ev.get('amount', 0)
                        m['absorbed'] += ev.get('absorbed', 0)
                        if ev.get('hitType') == 8:
                            m['parried'] += 1
                        if raw_dmg == 0:
                            m['zero_hits'] += 1
                        m['by_boss'][bid_str]['hits'] += 1
                        m['by_boss'][bid_str]['raw_dmg'] += raw_dmg
                    else:
                        nm = nonmelee_by_spec[spec]
                        nm['hits'] += 1
                        nm['raw_dmg'] += raw_dmg
                        nm['amount'] += ev.get('amount', 0)
                        nm['absorbed'] += ev.get('absorbed', 0)
                        nm['by_boss'][bid_str]['hits'] += 1
                        nm['by_boss'][bid_str]['raw_dmg'] += raw_dmg

                if ev['targetID'] == bdk_aid:
                    bdk_resource_check['damage_events_total'] += 1
                    cr = ev.get('classResources') or []
                    if any(r.get('type') == 6 for r in cr):  # Runic Power is type 6
                        bdk_resource_check['damage_events_with_rp'] += 1
                        if bdk_resource_check['sample_rp_event'] is None:
                            bdk_resource_check['sample_rp_event'] = {
                                'ref': ev['_ref'], 'hitPoints': ev.get('hitPoints'),
                                'maxHitPoints': ev.get('maxHitPoints'),
                                'absorb': ev.get('absorb'), 'classResources': cr,
                                'x': ev.get('x'), 'y': ev.get('y'),
                            }

            # Healing & absorbs
            for ev in streams['healing']:
                if ev['type'] == 'removedebuff':
                    removedebuff_events.append({
                        'team': tid, 'boss': bid,
                        'abilityID': ev['abilityGameID'],
                        'ability': abilities.get(ev['abilityGameID'], str(ev['abilityGameID'])),
                        'source': spec_by_aid.get(ev['sourceID'], str(ev['sourceID'])),
                        'target': spec_by_aid.get(ev['targetID'], str(ev['targetID'])),
                        'rel_s': round((ev['timestamp'] - pull['startTime']) / 1000.0, 2),
                        'ref': ev['_ref'],
                    })
                if ev['type'] == 'heal':
                    spatial_check['heal_total'] += 1
                    if 'x' in ev and 'y' in ev:
                        spatial_check['heal_with_xy'] += 1
                    if ev['targetID'] == bdk_aid:
                        bdk_resource_check['heal_events_total'] += 1
                        cr = ev.get('classResources') or []
                        if any(r.get('type') == 6 for r in cr):
                            bdk_resource_check['heal_events_with_rp'] += 1
                elif ev['type'] == 'absorbed':
                    aid_spell = ev['abilityGameID']
                    extra = ev.get('extraAbilityGameID')
                    amt = ev.get('amount', 0)
                    if ev['targetID'] == bdk_aid:
                        rec = bdk_all_absorbs_by_spell[f"{aid_spell}:{abilities.get(aid_spell, '?')}"]
                        rec['count'] += 1
                        rec['amount'] += amt
                        if extra == 1:
                            rec['vs_melee'] += amt
                        else:
                            rec['vs_non_melee'] += amt
                        if aid_spell == 77535:
                            if extra == 1:
                                bdk_blood_shield_absorbs['melee']['count'] += 1
                                bdk_blood_shield_absorbs['melee']['amount'] += amt
                            else:
                                bdk_blood_shield_absorbs['non_melee']['count'] += 1
                                bdk_blood_shield_absorbs['non_melee']['amount'] += amt
                            bdk_blood_shield_absorbs['by_spell'][f"{extra}:{abilities.get(extra, '?')}"] += amt
                    if aid_spell in (386208, 206967):
                        sa = special_absorbs[str(aid_spell)]
                        sa['count'] += 1
                        sa['total_amount'] += amt
                        sa['by_extra_spell'][f"{extra}:{abilities.get(extra, '?')}"] += amt
                        if len(sa['samples']) < 5:
                            sa['samples'].append({
                                'team': tid, 'boss': bid,
                                'targetSpec': spec_by_aid.get(ev['targetID']),
                                'sourceSpec': spec_by_aid.get(ev['sourceID']),
                                'extraAbilityID': extra,
                                'extraAbility': abilities.get(extra, str(extra)),
                                'amount': amt, 'rel_s': round((ev['timestamp'] - pull['startTime']) / 1000.0, 2),
                                'ref': ev['_ref'],
                            })

            # Buffs: Bone Shield stacks (195181) and Aura Mastery (31821)
            for ev in streams['buffs']:
                if ev['abilityGameID'] == 195181 and ev['targetID'] == bdk_aid:
                    bdk_resource_check['bone_shield_stack_events'][ev['type']] += 1
                    if len(bdk_resource_check['sample_bs_stack_events']) < 8 and 'stack' in ev:
                        bdk_resource_check['sample_bs_stack_events'].append({
                            'team': tid, 'boss': bid, 'type': ev['type'], 'stack': ev['stack'],
                            'rel_s': round((ev['timestamp'] - pull['startTime']) / 1000.0, 2),
                            'ref': ev['_ref'],
                        })
                if ev['abilityGameID'] == 31821 and ev['targetID'] in party:
                    aura_mastery_buff_targets[(ev['type'], spec_by_aid[ev['targetID']])] += 1

            # 80ms vs 100ms pulse grouping check on ALL engine mechanics
            for spec_m in p13_mechs[bid_str]:
                if spec_m.get('mode', 'engine') != 'engine':
                    continue
                if 'base' in spec_m:
                    base_rule = [m for m in core_mechs[bid_str]['mechanics'] if m['name'] == spec_m['base']][0]
                    npc_ids = set(base_rule['sourceNpcGameIds'])
                    cast_ids = set(base_rule['castSpellIds'])
                    dmg_ids = set(base_rule['damageSpellIds'])
                    lo, hi = base_rule['matchWindowMs']
                    configured_tol = base_rule['pulseToleranceMs']
                else:
                    npc_ids = set(spec_m['npc'])
                    cast_ids = set(spec_m['cast'])
                    dmg_ids = set(spec_m['damage'])
                    lo, hi = spec_m['window']
                    configured_tol = 80
                src_actors = {a['id'] for a in pull['enemyNPCs'] if a['gameID'] in npc_ids}
                b_casts = [e for e in streams['casts-enemies'] if e['type'] == 'cast' and e['sourceID'] in src_actors and e['abilityGameID'] in cast_ids]
                b_dmgs = [e for e in streams['damage-taken'] if e['type'] == 'damage' and e['sourceID'] in src_actors and e['targetID'] in party and e['abilityGameID'] in dmg_ids]
                for w_idx, c in enumerate(b_casts, 1):
                    w_hits = [h for h in b_dmgs if h['sourceID'] == c['sourceID'] and lo <= h['timestamp'] - c['timestamp'] <= hi]
                    if not w_hits:
                        continue
                    def count_pulses(hits, tol):
                        pulses = []
                        for h in hits:
                            if not pulses or h['timestamp'] - pulses[-1][0]['timestamp'] > tol:
                                pulses.append([h])
                            else:
                                pulses[-1].append(h)
                        return len(pulses), [p[-1]['timestamp'] - p[0]['timestamp'] for p in pulses]
                    p80, sp80 = count_pulses(w_hits, 80)
                    p100, sp100 = count_pulses(w_hits, 100)
                    if p80 != p100:
                        tolerance_diffs.append({
                            'team': tid, 'boss': bid, 'mechanic': spec_m['key'], 'round': w_idx,
                            'configured_tol': configured_tol, 'pulses_at_80ms': p80, 'pulses_at_100ms': p100,
                            'hits': len(w_hits), 'cast_ref': c['_ref'],
                        })

        # Also check inter-boss gaps for ALL 5 phase14 teams using pull start/end timestamps!
        inter_gaps = []
        order = ['2139', '2142', '2140', '2143']
        for a, b in zip(order, order[1:]):
            gap_ms = boss_times[b][0] - boss_times[a][1]
            inter_gaps.append({'from': a, 'to': b, 'gap_s': round(gap_ms / 1000.0, 2)})
        fight_summary.append({'team': tid, 'inter_boss_gaps': inter_gaps})

    # Format output
    cast_summary = {}
    for spec, spells in monitored_casts.items():
        cast_summary[spec] = {}
        for sid, sname in spells.items():
            cast_summary[spec][f"{sid}:{sname}"] = {
                'total_casts': cast_counts[spec][sid],
                'by_boss': {b: cast_counts_by_boss[spec][b][sid] for b in ('2139', '2142', '2140', '2143')},
                'intervals': stats_intervals(cast_intervals[spec][sid]),
            }

    # Melee summary
    melee_summary = {}
    for spec in ('Blood', 'Arms', 'Elemental', 'Subtlety', 'Holy'):
        m = melee_by_spec[spec]
        nm = nonmelee_by_spec[spec]
        tot_raw = m['raw_dmg'] + nm['raw_dmg']
        melee_summary[spec] = {
            'melee_hits': m['hits'],
            'melee_raw_dmg': m['raw_dmg'],
            'melee_raw_M': round(m['raw_dmg'] / 1e6, 2),
            'melee_amount_M': round(m['amount'] / 1e6, 2),
            'melee_absorbed_M': round(m['absorbed'] / 1e6, 2),
            'melee_parried': m['parried'],
            'nonmelee_hits': nm['hits'],
            'nonmelee_raw_dmg': nm['raw_dmg'],
            'nonmelee_raw_M': round(nm['raw_dmg'] / 1e6, 2),
            'total_raw_M': round(tot_raw / 1e6, 2),
            'melee_pct_of_raw': round(100.0 * m['raw_dmg'] / tot_raw, 2) if tot_raw else 0.0,
            'melee_by_boss': {b: {'hits': v['hits'], 'raw_M': round(v['raw_dmg'] / 1e6, 2)} for b, v in m['by_boss'].items()},
            'nonmelee_by_boss': {b: {'hits': v['hits'], 'raw_M': round(v['raw_dmg'] / 1e6, 2)} for b, v in nm['by_boss'].items()},
        }

    # Check phase13 transition details
    p13_trans_details = []
    for p in sorted((ROOT / 'results/phase13/analysis').glob('*between*.json')):
        d = json.loads(p.read_text())
        p13_trans_details.append({
            'file': p.name, 'from': d['from'], 'to': d['to'],
            'gap_s': round(d['gapMs'] / 1000.0, 2),
            'watchedCasts': d['watchedCasts'], 'nominallyRecent': d['nominallyRecent'],
            'recentSkills': [
                {'abilityID': c['event']['abilityGameID'], 'beforeNextBoss_s': round(c['beforeNextBossMs'] / 1000.0, 2)}
                for c in d['casts'] if c['withinNominalCooldown']
            ]
        })

    # Check team-01..05 nominal reuse risks in phase14 cohort-summary.json vs raw
    cohort = json.loads((ROOT / 'results/phase14/analysis/cohort-summary.json').read_text())
    risk_counts_by_spec_boss = defaultdict(Counter)
    for t in cohort['teams']:
        for bid_str, bdata in t['bosses'].items():
            for r in bdata['risksDetail']:
                risk_counts_by_spec_boss[r['spec']][bid_str] += 1
    risk_totals = {sp: {'total': sum(c.values()), 'by_boss': dict(c)} for sp, c in risk_counts_by_spec_boss.items()}

    out_data = {
        'cast_summary': cast_summary,
        'melee_summary': melee_summary,
        'bdk_blood_shield_absorbs': {
            'melee': {**bdk_blood_shield_absorbs['melee'], 'M': round(bdk_blood_shield_absorbs['melee']['amount'] / 1e6, 2)},
            'non_melee': {**bdk_blood_shield_absorbs['non_melee'], 'M': round(bdk_blood_shield_absorbs['non_melee']['amount'] / 1e6, 2)},
            'top_spells': bdk_blood_shield_absorbs['by_spell'].most_common(15),
        },
        'bdk_all_absorbs_by_spell': {
            k: {
                'count': v['count'],
                'total_M': round(v['amount'] / 1e6, 2),
                'vs_melee_M': round(v['vs_melee'] / 1e6, 2),
                'vs_non_melee_M': round(v['vs_non_melee'] / 1e6, 2),
            }
            for k, v in sorted(bdk_all_absorbs_by_spell.items(), key=lambda x: -x[1]['amount'])
        },
        'special_absorbs': {
            k: {
                'count': v['count'],
                'total_M': round(v['total_amount'] / 1e6, 2),
                'top_extra_spells': v['by_extra_spell'].most_common(10),
                'samples': v['samples'],
            }
            for k, v in special_absorbs.items()
        },
        'bdk_resource_check': {
            **{k: v for k, v in bdk_resource_check.items() if k != 'bone_shield_stack_events'},
            'bone_shield_stack_events': dict(bdk_resource_check['bone_shield_stack_events']),
        },
        'spatial_check': spatial_check,
        'aura_mastery_buff_targets': {f"{k[0]}:{k[1]}": v for k, v in aura_mastery_buff_targets.items()},
        'removedebuff_events': removedebuff_events,
        'zero_hp_damage_events': zero_hp_damage_events,
        'tolerance_diffs_80_vs_100': tolerance_diffs,
        'fight_summary_and_inter_boss_gaps': fight_summary,
        'phase13_transitions': p13_trans_details,
        'cohort_nominal_reuse_risks': risk_totals,
    }

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / 'computed-global-stats.json').write_text(json.dumps(out_data, indent=2, ensure_ascii=False))
    print(json.dumps({
        'melee_summary': {k: {kk: vv for kk, vv in v.items() if kk not in ('melee_by_boss', 'nonmelee_by_boss')} for k, v in melee_summary.items()},
        'bdk_blood_shield_absorbs_split': {'melee': out_data['bdk_blood_shield_absorbs']['melee'], 'non_melee': out_data['bdk_blood_shield_absorbs']['non_melee']},
        'special_absorbs_totals': {k: {'count': v['count'], 'total_M': v['total_M']} for k, v in out_data['special_absorbs'].items()},
        'bdk_resource_check_counts': {k: v for k, v in out_data['bdk_resource_check'].items() if k not in ('sample_rp_event', 'sample_bs_stack_events')},
        'spatial_check': spatial_check,
        'aura_mastery_buff_targets': out_data['aura_mastery_buff_targets'],
        'zero_hp_damage_events_count': len(zero_hp_damage_events),
        'zero_hp_damage_events': zero_hp_damage_events,
        'tolerance_diffs_count': len(tolerance_diffs),
        'tolerance_diffs': tolerance_diffs,
        'inter_boss_gaps': [x for x in fight_summary if 'inter_boss_gaps' in x],
        'phase13_transitions': p13_trans_details,
        'cohort_nominal_reuse_risks': risk_totals,
    }, indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
