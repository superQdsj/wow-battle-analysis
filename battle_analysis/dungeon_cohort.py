"""Analyze five complete +24 Kings' Rest runs for practical guide generation.

Introduced in Phase 14 (formerly ``phase14/analyze_cohort.py``)::

    python3 -m battle_analysis.dungeon_cohort [--output DIR]
"""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from battle_analysis import damage_done, dungeon as p13, mechanics, paths, skills, survival, validator
from battle_analysis.collector import read_sample
from battle_analysis.pipeline import write_json

ROOT = paths.REPO_ROOT
SAMPLES_PATH = paths.KINGS_REST_COHORT

KEY_TEAM_CDS = {
    31821: '光环掌握',
    31884: '复仇之怒',
    51052: '反魔法领域',
    97462: '集结呐喊',
    6940: '牺牲祝福',
    1022: '保护祝福',
    432459: '神圣壁垒',
    633: '圣疗术',
    1291894: 'Soulcoil Barrier',
    1254339: 'Unstable Felheart Crystal',
}
KEY_ROGUE_CDS = {
    1966: '佯攻',
    31224: '暗影斗篷',
    5277: '闪避',
    185311: '猩红之瓶',
    1264407: 'Dance of Midnight',
    386237: 'Fade to Nothing',
}
KEY_PERSONAL_CDS = {
    **KEY_ROGUE_CDS,
    108271: '星界转移',
    198103: '土元素',
    118038: '剑在人在',
    23920: '法术反射',
    386208: '防御姿态',
    48792: '冰封之韧',
    48707: '反魔法护罩',
    55233: '吸血鬼之血',
    48743: '死亡契约',
    498: '圣佑术',
    642: '圣盾术',
}


def hit_damage(hit):
    return hit.get('amount', 0) + hit.get('absorbed', 0)


def summarize_boss_round_data(loaded, results, alloc_data):
    """Extract per-mechanic damage stats, rogue usage, paladin usage, and team usage."""
    _, fight, pull, master, streams = loaded
    start = pull['startTime']
    party = alloc_data['party']
    spec_to_aid = {info['spec']: aid for aid, info in party.items()}
    rogue_aid = spec_to_aid.get('Subtlety')
    holy_aid = spec_to_aid.get('Holy')
    damage_by_ref = {e['ref']: e for e in streams['damage-taken']}

    # Index casts by (mechanic, occurrence) from alloc_data['casts']
    casts_by_window = defaultdict(list)
    for row in alloc_data['casts']:
        seen_keys = set()
        for link in row['links']:
            key = (link['mechanic'], link['occurrence'])
            if key in seen_keys:
                continue
            seen_keys.add(key)
            casts_by_window[key].append({
                'actorID': row['actorID'],
                'spec': party[row['actorID']]['spec'],
                'skillID': row['skillID'],
                'name': KEY_TEAM_CDS.get(row['skillID']) or KEY_PERSONAL_CDS.get(row['skillID']) or row['name'],
                'castMs': row['castMs'],
                'scope': link['scope'],
                'targetID': link.get('targetID'),
                'targetSpec': party[link['targetID']]['spec'] if link.get('targetID') in party else None,
            })

    mech_summary = {}
    for result, engine in results:
        mkey = result['key']
        hits = [damage_by_ref[ref] for ref in result['damageRefs']]
        total_raw = sum(hit_damage(h) for h in hits)
        max_hit = max((hit_damage(h) for h in hits), default=0)
        rounds_info = []
        if engine:
            for wave in engine['rounds']:
                rnum = wave['round']
                w_hits = [damage_by_ref[h['ref']] for pulse in wave['pulses'] for h in pulse['hits']]
                first_ms = (w_hits[0]['timestamp'] - start) if w_hits else (wave['cast']['timestamp'] - start)
                last_ms = (w_hits[-1]['timestamp'] - start) if w_hits else first_ms
                w_total = sum(hit_damage(h) for h in w_hits)
                w_max = max((hit_damage(h) for h in w_hits), default=0)
                targets = sorted({party[h['targetID']]['spec'] for h in w_hits if h['targetID'] in party})

                # Subtlety Rogue details for this round
                rogue_entry = None
                if rogue_aid is not None:
                    p = wave['players'].get(str(rogue_aid)) or wave['players'].get(rogue_aid)
                    if p:
                        r_hits = [h for h in w_hits if h['targetID'] == rogue_aid]
                        r_first_ms = (r_hits[0]['timestamp'] - start) if r_hits else None
                        used = []
                        for inc in p['incoming']:
                            aid_spell = inc['abilityID']
                            cast_ev = inc.get('cast')
                            rel_ms = None
                            if cast_ev and r_first_ms is not None:
                                rel_ms = (cast_ev['timestamp'] - start) - r_first_ms
                            cov_hits = len(inc['hitCoverage'])
                            used.append({
                                'abilityID': aid_spell,
                                'label': inc.get('label'),
                                'sourceSpec': party[inc['sourceID']]['spec'] if inc['sourceID'] in party else str(inc['sourceID']),
                                'castRelMs': rel_ms,
                                'coveredHits': cov_hits,
                                'totalHits': len(r_hits),
                            })
                        rogue_entry = {
                            'hits': len(r_hits),
                            'rawDamage': sum(hit_damage(h) for h in r_hits),
                            'incoming': used,
                        }
                        if 'hitSummary' in p:
                            hs = p['hitSummary']
                            rogue_entry.update({
                                'positiveHits': hs['positiveHits'],
                                'absorbedOnlyHits': hs['absorbedOnlyHits'],
                                'zeroUnabsorbedHits': hs['zeroUnabsorbedHits'],
                                'missingObservedPulses': hs['missingObservedPulses'],
                            })

                # Holy Paladin & Team details for this round
                w_casts = casts_by_window.get((mkey, rnum), [])
                # Also inspect direct player incoming for externals/trinkets/absorbs
                holy_externals = []
                for aid_k, p in wave['players'].items():
                    t_spec = party[int(aid_k)]['spec']
                    for inc in p['incoming']:
                        if inc['sourceID'] == holy_aid and inc['abilityID'] in {6940, 1022, 432496, 1307578, 1255200}:
                            cov = len(inc['hitCoverage'])
                            t_hits = sum(1 for h in w_hits if h['targetID'] == int(aid_k))
                            holy_externals.append({
                                'abilityID': inc['abilityID'],
                                'label': inc.get('label'),
                                'targetSpec': t_spec,
                                'coveredHits': cov,
                                'totalHits': t_hits,
                            })
                round_info = {
                    'round': rnum,
                    'firstMs': first_ms,
                    'lastMs': last_ms,
                    'pulses': len(wave['pulses']),
                    'hits': len(w_hits),
                    'rawDamage': w_total,
                    'maxHit': w_max,
                    'targets': targets,
                    'rogue': rogue_entry,
                    'casts': w_casts,
                    'holyExternals': holy_externals,
                }
                if 'lifecycle' in wave:
                    round_info['lifecycle'] = wave['lifecycle']
                if 'responseAnalysis' in wave:
                    round_info['responseAnalysis'] = wave['responseAnalysis']
                rounds_info.append(round_info)
        mech_summary[mkey] = {
            'count': result['count'],
            'mode': result['mode'],
            'hitCount': result['hitCount'],
            'totalRawDamage': total_raw,
            'maxSingleHit': max_hit,
            'engineRun': result['engineRun'],
            'rounds': rounds_info,
        }

    # Check actual cast intervals for monitored CDs in this boss fight
    cd_intervals = defaultdict(list)
    by_actor_spell = defaultdict(list)
    for row in alloc_data['casts']:
        by_actor_spell[(row['actorID'], row['skillID'])].append(row['castMs'])
    for (aid, sid), times in by_actor_spell.items():
        if len(times) >= 2:
            times = sorted(times)
            spec = party[aid]['spec']
            for a, b in zip(times, times[1:]):
                cd_intervals[f'{spec}:{sid}'].append(b - a)

    return mech_summary, dict(cd_intervals)


def run(output, *, effect_cache=None):
    catalog = {int(k): v for k, v in p13.read_json(p13.MECHANICS_PATH).items()}
    settings = p13.read_json(p13.SKILLS_PATH)
    cooldowns = {int(k): v for k, v in settings['cooldowns'].items()}

    # Apply the same Phase 13 reviewed skill additions
    skills.AURAS.update({1022: ('保护祝福', '物理免疫'), 185311: ('猩红之瓶', '主动自疗 Buff')})
    skills.CAST_TO_AURA.update({1022: 1022, 185311: 185311})
    skills.RECOVERY.update({185311: '猩红之瓶', 326808: 'Rune of Sanguination', 458245: 'Second Wind'})

    config = mechanics.read_config()
    samples = p13.read_json(SAMPLES_PATH)

    cohort = {
        'bossNames': {str(bid): mechanics.encounter(config, bid)[1]['title'] for bid in catalog},
        'teams': [],
    }
    all_player_names = defaultdict(set)

    for sample in samples:
        team_rec = {
            'id': sample['id'],
            'code': sample['code'],
            'fight': sample['fight'],
            'bosses': {},
        }
        for bid, specs in catalog.items():
            key = str(bid)
            path = paths.resolve(sample['pulls'][key])
            meta, fight, pull, master, streams = loaded = read_sample(path, sample, bid)
            if not fight['kill'] or not pull['kill']:
                raise ValueError(f"Incomplete pull: {sample['id']}/{bid}")
            _, encounter = mechanics.encounter(config, bid)
            team_rec['level'] = fight['keystoneLevel']
            team_rec['specs'] = fight['friendlySpecs']
            actors = {a['id']: a for a in master['actors']}
            team_rec['roster'] = {
                spec: actors[aid]['name']
                for aid, spec in zip(fight['friendlyPlayers'], fight['friendlySpecs'], strict=True)
            }
            for aid in fight['friendlyPlayers']:
                all_player_names[sample['id']].add(actors[aid]['name'])

            folder = output / sample['id'] / key
            covered = set()
            results = []
            for spec in specs:
                target = folder / spec['key']
                target.mkdir(parents=True)
                results.append(p13.analyze_mechanic(spec, loaded, encounter, target, covered, effect_cache=effect_cache))

            alloc_data = p13.allocation(loaded, results, cooldowns)
            write_json(folder / 'allocation.json', alloc_data)

            enemy_ids = {actor['id'] for actor in pull['enemyNPCs']} | {-1}
            unmapped = [
                row for row in streams['damage-taken']
                if row['type'] == 'damage' and row['sourceID'] in enemy_ids
                and row['targetID'] in fight['friendlyPlayers']
                and row['abilityGameID'] != 1 and row['ref'] not in covered
            ]
            issues = {
                'unmappedEnemyDamage': unmapped,
                'bySkill': dict(Counter(e['abilityGameID'] for e in unmapped)),
                'association': {
                    r['key']: {'damageRefs': r['unmatchedDamageRefs'], 'absorbRefs': r['unmatchedAbsorbRefs']}
                    for r, _ in results if r['unmatchedDamageRefs'] or r['unmatchedAbsorbRefs']
                },
            }
            validator.verify_references(issues, streams)
            write_json(folder / 'anomalies.json', issues)

            survival_data = survival.analyze_survival(loaded, results)
            validator.verify_references(survival_data, streams)
            write_json(folder / 'survival.json', survival_data)

            mech_summary, cd_intervals = summarize_boss_round_data(loaded, results, alloc_data)
            team_rec['bosses'][key] = {
                'pull': pull['id'],
                'lengthMs': pull['endTime'] - pull['startTime'],
                'unmappedDamage': len(unmapped),
                'unmatchedDamage': sum(len(v['damageRefs']) for v in issues['association'].values()),
                'unmatchedAbsorbs': sum(len(v['absorbRefs']) for v in issues['association'].values()),
                'nearOrOverlapping': len(alloc_data['nearOrOverlapping']),
                'sharedCasts': len(alloc_data['sharedCasts']),
                'nominalReuseRisks': len(alloc_data['nominalReuseRisks']),
                'survivalSummary': survival_data['summary'],
                'survivalEvents': [survival.summarize_event(ev) for ev in survival_data['events']],
                'overlapsDetail': [
                    {
                        'left': o['left']['mechanic'],
                        'right': o['right']['mechanic'],
                        'gapMs': o['gapMs'],
                        'rightFirstMs': o['right']['firstMs'],
                    }
                    for o in alloc_data['nearOrOverlapping']
                ],
                'risksDetail': [
                    {
                        'spec': alloc_data['party'][r['actorID']]['spec'],
                        'skill': r['skill'],
                        'skillID': r['skillID'],
                        'earlier': r['earlierMechanics'],
                        'next': r['nextWindow']['mechanic'],
                        'nextOcc': r['nextWindow']['occurrence'],
                        'elapsedMs': r['elapsedMs'],
                        'nominalMs': r['nominalMs'],
                    }
                    for r in alloc_data['nominalReuseRisks']
                ],
                'mechanics': mech_summary,
                'observedCdIntervals': cd_intervals,
            }
            print(f"{sample['id']} {bid} len={(pull['endTime']-pull['startTime'])/1000:.1f}s "
                  f"unmapped={len(unmapped)} overlaps={len(alloc_data['nearOrOverlapping'])} "
                  f"risks={len(alloc_data['nominalReuseRisks'])}", flush=True)
        cohort['teams'].append(team_rec)

    # Check player uniqueness across teams
    seen = {}
    duplicates = []
    for tid, names in all_player_names.items():
        for n in names:
            if n in seen:
                duplicates.append((n, seen[n], tid))
            seen[n] = tid
    cohort['duplicatePlayers'] = duplicates
    write_json(output / 'cohort-summary.json', cohort)
    print(f"Done. Teams={len(cohort['teams'])}, duplicatePlayers={len(duplicates)}", flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=paths.RESULTS / 'phase14/analysis')
    damage_done.add_options(parser)
    args = parser.parse_args()
    out = args.output.resolve()
    if out.exists():
        parser.error(f'Output already exists: {out}')
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as staging:
        dest = Path(staging) / 'analysis'
        dest.mkdir()
        run(dest, effect_cache=damage_done.from_options(args))
        dest.rename(out)
