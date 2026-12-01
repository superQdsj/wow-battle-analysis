"""Per-boss mechanic replay shared by ``dungeon`` and ``dungeon_cohort``.

For one cached boss pull and the mechanic catalog of ``knowledge/dungeon-mechanics.json``:

- ``analyze_mechanic`` runs the engine (``analyzer.analyze``) for catalogued
  mechanics with completed casts, or records cast, begincast and hit-batch
  windows for the others, and writes ``evidence.json``, ``matrix.md`` and
  ``observations.json``;
- ``allocation`` links player casts to mechanic windows (recipient Buffs,
  healer timing-only Buffs, nominal cooldown reuse) and writes nothing;
- ``replay_boss`` does both for every mechanic of a boss and writes
  ``allocation.json`` and ``anomalies.json``.

The skill configuration is explicit: ``skill_config(settings)`` extends
``skills.BASE`` with the reviewed additions in ``knowledge/dungeon-skills.json``
and never modifies ``skills``.
"""
from collections import Counter
from itertools import combinations
import json

from battle_analysis import analyzer, mechanics, paths, skills, validator
from battle_analysis.buffs import NOT_CONFIRMED, buff_intervals, covers_damage, index_by
from battle_analysis.events import Pull, by_field, hit_batches, is_lethal_damage, select
from battle_analysis.pipeline import write_json

MECHANICS_PATH = paths.DUNGEON_MECHANICS
SKILLS_PATH = paths.DUNGEON_SKILLS


def read_json(path):
    return json.loads(path.read_bytes())


def load_catalog():
    """Boss ID → mechanic specs, from ``knowledge/dungeon-mechanics.json``."""
    return {int(key): rows for key, rows in read_json(MECHANICS_PATH).items()}


def load_settings():
    return read_json(SKILLS_PATH)


def cooldowns(settings):
    return {int(key): value for key, value in settings['cooldowns'].items()}


def skill_config(settings):
    """``skills.BASE`` plus the reviewed attribution additions of the dungeon pipelines."""
    return skills.SkillConfig.from_json(skills.BASE, settings['attributionAdditions'])


def engine_rule(spec, encounter):
    if 'base' in spec:
        return mechanics.select_mechanic(encounter, spec['base'])
    rule = {'name':spec['name'], 'sourceNpcGameIds':spec['npc'], 'castSpellIds':spec['cast'],
            'damageSpellIds':spec['damage'], 'type':'observed', 'targetPolicy':spec.get('target','group'),
            'matchWindowMs':spec['window'], 'pulseToleranceMs':spec.get('pulseToleranceMs', 80), 'absorbMatchMs':80}
    if 'expectedDamageOffsetsMs' in spec:
        rule['expectedDamageOffsetsMs'] = spec['expectedDamageOffsetsMs']
    if 'responseAnalysis' in spec:
        rule['responseAnalysis'] = spec['responseAnalysis']
    return mechanics.select_mechanic({'mechanics':[rule]}, rule['name'])


def window(spec, number, anchor, hits, start):
    return {'mechanic':spec['key'], 'priority':spec['priority'], 'occurrence':number,
            'anchorRef':anchor['ref'], 'anchorMs':anchor['timestamp']-start,
            'firstMs':hits[0]['timestamp']-start if hits else None,
            'lastMs':hits[-1]['timestamp']-start if hits else None,
            'targets':sorted({hit['targetID'] for hit in hits}), 'hitRefs':[hit['ref'] for hit in hits]}


def analyze_mechanic(spec, loaded, encounter, folder, covered, *, effect_cache=None, config=skills.BASE):
    _, fight, pull, master, streams = loaded
    party = set(fight['friendlyPlayers'])
    rule = engine_rule(spec, encounter) if spec.get('mode','engine') == 'engine' else None
    npc_ids = rule['sourceNpcGameIds'] if rule else spec['npc']
    actors = {actor['id'] for actor in pull['enemyNPCs'] if actor['gameID'] in npc_ids}
    if rule is None:
        actors.update(actor['id'] for actor in master['actors'] if actor['gameID'] in npc_ids)
    if 0 in npc_ids:
        actors.add(-1)
    cast_ids = rule['castSpellIds'] if rule else spec.get('cast', [])
    damage_ids = rule['damageSpellIds'] if rule else spec.get('damage', [])
    enemy = streams['casts-enemies']
    casts = select(enemy, 'cast', actors, cast_ids)
    starts = select(enemy, 'begincast', actors, cast_ids)
    hits = select(streams['damage-taken'], 'damage', actors, damage_ids, party)
    absorbs = [event for event in streams['healing'] if event['type']=='absorbed'
               and event.get('attackerID') in actors and event.get('extraAbilityGameID') in damage_ids
               and event['targetID'] in party]
    covered.update(row['ref'] for row in hits)
    start = pull['startTime']
    batches = hit_batches(hits)
    engine = None
    if rule and casts:
        engine = analyzer.analyze(loaded, encounter, rule, effect_cache=effect_cache, skill_config=config)
        validator.verify_accounting(engine, streams, rule)
        validator.verify_references(engine, streams)
        names = {row['gameID']:row['name'] for row in master['abilities']}
        write_json(folder/'evidence.json', engine)
        (folder/'matrix.md').write_text(analyzer.matrix(engine, names, spec['name'], config), encoding='utf-8')
        windows = [window(spec, wave['round'], wave['cast'],
                          [hit for pulse in wave['pulses'] for hit in pulse['hits']], start)
                   for wave in engine['rounds']]
        windows.extend(window(spec, None, group[0], group, start)
                       for group in hit_batches(engine['unmatchedDamage']))
    else:
        marker = starts if spec.get('mode') == 'attempts' else casts
        windows = [window(spec, i, event, [], start) for i, event in enumerate(marker, 1)]
        windows.extend(window(spec, i, group[0], group, start) for i, group in enumerate(batches, 1))
    mode = spec.get('mode','engine')
    count = len(starts) if mode == 'attempts' else len(batches) if mode == 'hits' else len(casts)
    result = {
        'key':spec['key'], 'mode':mode, 'count':count, 'castsCompleted':len(casts), 'castStarts':len(starts),
        'hitCount':len(hits), 'hitBatches':len(batches), 'absorbRecords':len(absorbs),
        'damageByID':dict(Counter(hit['abilityGameID'] for hit in hits)),
        'earlyCastRefs':[row['ref'] for row in starts], 'completedCastRefs':[row['ref'] for row in casts],
        'windows':windows, 'damageRefs':[hit['ref'] for hit in hits],
        'absorbRefs':[event['ref'] for event in absorbs],
        'engineRun':engine is not None,
        'unmatchedDamageRefs':[hit['ref'] for hit in engine['unmatchedDamage']] if engine else [],
        'unmatchedAbsorbRefs':[event['ref'] for event in engine['unmatchedAbsorbs']] if engine else [],
    }
    if engine and 'responseAnalysis' in rule:
        result['responseRounds'] = [
            {'round':wave['round'], **wave['responseAnalysis']} for wave in engine['rounds']
        ]
    validator.verify_references(result, streams)
    write_json(folder/'observations.json', result)
    return result, engine


def allocation(loaded, results, cooldown_models, settings, config=skills.BASE):
    """Link player casts to mechanic windows; ``settings['allocation']`` holds the spec-specific rules."""
    view = Pull(loaded)
    streams, start = view.streams, view.start
    party = {actor:{'name':info['name'], 'spec':info['spec'], 'class':info['subType']}
             for actor, info in view.party.items()}
    names = view.names
    policy = settings['allocation']
    timing_auras = set(policy['healerTimingOnlyAuras'])
    watched = config.cast_to_aura.keys() | cooldown_models.keys() | set(policy['extraWatchedCasts'])
    by_actor = by_field((cast for cast in view.player_casts() if cast['abilityGameID'] in watched), 'sourceID')
    intervals = buff_intervals(view.party_buffs(), set())
    overlaps, usage, near = [], {}, []
    windows = sorted((row for result, _ in results for row in result['windows'] if row['firstMs'] is not None),
                     key=lambda row:row['firstMs'])
    important = [row for row in windows if row['priority'] in {'team','target','tank'}]
    for left, right in combinations(important, 2):
        if left['mechanic'] == right['mechanic'] or right['firstMs'] > left['lastMs']+5000:
            continue
        overlaps.append({'left':left, 'right':right, 'gapMs':right['firstMs']-left['lastMs'],
                         'overlapMs':max(0,min(left['lastMs'], right['lastMs'])-right['firstMs'])})

    # Links from the original analyzer are recipient-specific. Self-only healer Buffs
    # get a separate timing-only association with damage windows.
    damage_index = {row['ref']:row for row in streams['damage-taken']}
    intervals_by_target = index_by([interval for interval in intervals if interval['abilityID'] in config.auras],
                                   'targetID')
    for result, evidence in results:
        if not evidence:
            for row in result['windows']:
                for ref in row['hitRefs']:
                    hit = damage_index[ref]
                    for interval in intervals_by_target.get(hit['targetID'], ()):
                        if (covers_damage(interval, hit, lethal=is_lethal_damage(hit)) in NOT_CONFIRMED
                                or config.school_mismatch(interval['abilityID'], hit['abilityGameID'], view.schools)):
                            continue
                        cast = analyzer.link_cast_to_interval(interval, by_actor, config.cast_to_aura, policy=config)
                        if cast and cast['abilityGameID'] in watched:
                            entry = usage.setdefault(cast['ref'], {'cast':cast, 'links':[]})
                            entry['links'].append({'mechanic':result['key'],'occurrence':row['occurrence'],
                                                   'targetID':hit['targetID'],'scope':'recipient_buff',
                                                   'buffRefs':[e['ref'] for e in interval['events']],
                                                   'hitRefs':[ref]})
            continue
        for wave in evidence['rounds']:
            for aid, player in wave['players'].items():
                for incoming in player['incoming']:
                    cast = incoming['cast']
                    if cast and cast['abilityGameID'] in watched:
                        entry = usage.setdefault(cast['ref'], {'cast':cast, 'links':[]})
                        entry['links'].append({'mechanic':result['key'],'occurrence':wave['round'],
                                               'targetID':int(aid),'scope':'recipient_buff',
                                               'buffRefs':[event['ref'] for event in incoming['events']],
                                               'hitRefs':[hit['hitRef'] for hit in incoming['hitCoverage']]})
    for interval in intervals:
        if interval['abilityID'] not in timing_auras:
            continue
        cast = analyzer.link_cast_to_interval(interval, by_actor, config.cast_to_aura, policy=config)
        if not cast or interval['start'] is None:
            continue
        for row in important:
            onset = row['firstMs']+start
            end = row['lastMs']+start
            if interval['start'] > end or (interval['end'] is not None and interval['end'] < onset):
                continue
            entry = usage.setdefault(cast['ref'], {'cast':cast,'links':[]})
            entry['links'].append({'mechanic':row['mechanic'],'occurrence':row['occurrence'],
                                   'scope':'healer_buff_timing_only',
                                   'buffRefs':[event['ref'] for event in interval['events']],
                                   'hitRefs':row['hitRefs']})
    window_starts = {(row['mechanic'], row['occurrence']):row['firstMs'] for row in important}
    for aid, casts in by_actor.items():
        for row in important:
            for spell, model in cooldown_models.items():
                if 'mechanics' in model and row['mechanic'] not in model['mechanics']:
                    continue
                if model['use']=='personal' and aid not in row['targets']:
                    continue
                if model['use']=='healer' and (party[aid]['spec'] not in policy['healerSpecs'] or row['priority']!='team'):
                    continue
                if model['use']=='external' and row['priority'] not in {'tank','target'}:
                    continue
                onset = start + row['firstMs']
                previous = [cast for cast in casts if cast['abilityGameID']==spell
                            and onset-model['nominalMs'] < cast['timestamp'] < onset]
                if not previous:
                    continue
                cast = previous[-1]
                links = usage.get(cast['ref'], {}).get('links', [])
                if any(link['mechanic']==row['mechanic'] and link['occurrence']==row['occurrence'] for link in links):
                    continue
                prior = sorted({link['mechanic'] for link in links
                                if link['mechanic']!=row['mechanic']
                                and window_starts.get((link['mechanic'], link['occurrence']), float('inf'))<row['firstMs']})
                elapsed = onset-cast['timestamp']
                if prior and elapsed > model['durationMs']:
                    near.append({'actorID':aid,'skillID':spell,'skill':model['name'],
                                 'previousCastRef':cast['ref'],'earlierMechanics':prior,
                                 'nextWindow':row,'elapsedMs':elapsed,'nominalMs':model['nominalMs']})
    timeline = [
        {'actorID':aid, 'skillID':cast['abilityGameID'], 'name':names.get(cast['abilityGameID']),
         'castMs':cast['timestamp']-start, 'cast':cast,
         'links':usage.get(cast['ref'],{}).get('links',[])}
        for aid, casts in by_actor.items() for cast in casts
    ]
    timeline.sort(key=lambda row:row['castMs'])
    shared = [row for row in timeline if len({link['mechanic'] for link in row['links']})>1]
    output = {'party':party,'windows':windows,'casts':timeline,'nearOrOverlapping':overlaps,
              'sharedCasts':shared,'nominalReuseRisks':near}
    validator.verify_references(output, streams)
    return output


def anomalies(loaded, results, covered):
    """Enemy damage outside the catalog and engine association failures."""
    _, fight, pull, _, streams = loaded
    enemy_ids = {actor['id'] for actor in pull['enemyNPCs']} | {-1}
    unmapped = [row for row in streams['damage-taken'] if row['type']=='damage'
                and row['sourceID'] in enemy_ids and row['targetID'] in fight['friendlyPlayers']
                and row['abilityGameID']!=1 and row['ref'] not in covered]
    issues = {'unmappedEnemyDamage':unmapped,
              'bySkill':dict(Counter(event['abilityGameID'] for event in unmapped)),
              'association':{result['key']:{'damageRefs':result['unmatchedDamageRefs'],
                                           'absorbRefs':result['unmatchedAbsorbRefs']}
                             for result,_ in results
                             if result['unmatchedDamageRefs'] or result['unmatchedAbsorbRefs']}}
    validator.verify_references(issues, streams)
    return issues


def association_counts(issues):
    return {'unmatchedDamage':sum(len(row['damageRefs']) for row in issues['association'].values()),
            'unmatchedAbsorbs':sum(len(row['absorbRefs']) for row in issues['association'].values()),
            'unmappedDamage':len(issues['unmappedEnemyDamage'])}


def replay_boss(loaded, encounter, specs, folder, *, settings, config, effect_cache=None):
    """Replay every catalogued mechanic of one boss pull into ``folder``.

    Returns ``(results, allocation, issues)``; ``results`` pairs each mechanic's
    observations with its engine evidence (``None`` when the engine did not run).
    """
    covered = set()
    results = []
    for spec in specs:
        target = folder/spec['key']
        target.mkdir(parents=True)
        results.append(analyze_mechanic(spec, loaded, encounter, target, covered,
                                        effect_cache=effect_cache, config=config))
    allocation_data = allocation(loaded, results, cooldowns(settings), settings, config)
    write_json(folder/'allocation.json', allocation_data)
    issues = anomalies(loaded, results, covered)
    write_json(folder/'anomalies.json', issues)
    return results, allocation_data, issues
