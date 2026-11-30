"""Validate the fixed-interval assessor on cached Council Arms Spell Reflection."""

import argparse
from collections import Counter
from itertools import pairwise
import json
from pathlib import Path

from battle_analysis import analyzer, cooldown, damage_done, mechanics, paths, validator
from battle_analysis.collector import read_sample
from battle_analysis.dungeon import engine_rule


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
COUNCIL = 2140
REFLECTION = 23920
HONED_REFLEXES_TRIGGER = 1271964


def read_json(path):
    return json.loads(path.read_bytes())


def resolve(archive, path, pointer):
    value = read_json(paths.resolve(path, archive))
    for part in pointer.strip('/').split('/'):
        value = value[int(part)] if isinstance(value, list) else value[part]
    return value


def signals(events, actor, ids):
    for event in events:
        if actor not in (event['sourceID'], event['targetID']):
            continue
        buffs = event.get('buffs', '').split('.')
        if (event['abilityGameID'] in ids or event.get('extraAbilityGameID') in ids
                or any(str(spell) in buffs for spell in ids)):
            yield event['ref']


def replay(archive, sample, encounter, rule, model, cache, prior_cases):
    raw = sample['pulls'][str(COUNCIL)]
    loaded = read_sample(paths.resolve(raw, archive), sample, COUNCIL)
    meta, fight, pull, master, streams = loaded
    actor, = [actor for actor, spec in zip(fight['friendlyPlayers'], fight['friendlySpecs'], strict=True)
              if spec == 'Arms']
    if fight['keystoneLevel'] != 24 or not pull['kill']:
        raise ValueError(f"Expected a successful +24 pull for {sample['id']}")
    start = pull['startTime']
    potential, = model['knownPotentialModifiers']
    modifier_ids = {potential['spellId'], HONED_REFLEXES_TRIGGER}
    modifier_signals = [ref for events in streams.values() for ref in signals(events, actor, modifier_ids)]
    self_auras = [event for event in streams['buffs']
                  if event['abilityGameID'] == REFLECTION
                  and event['sourceID'] == event['targetID'] == actor]
    casts = []
    for event in streams['casts-friendlies']:
        if (event['type'] != 'cast' or event['sourceID'] != actor
                or event['abilityGameID'] != REFLECTION or event.get('fake')):
            continue
        applications = [row['ref'] for row in self_auras
                        if row['type'] == 'applybuff' and abs(row['timestamp'] - event['timestamp']) <= 50]
        casts.append({'castMs': event['timestamp'] - start, 'castRef': event['ref'],
                      'selfAuraApplyRefsWithin50Ms': applications})

    analyzed = analyzer.analyze(loaded, encounter, rule, effect_cache=cache)
    validator.verify_accounting(analyzed, streams, rule)
    validator.verify_references(analyzed, streams)
    rounds = []
    cast_refs = {cast['castRef'] for cast in casts}
    for wave in analyzed['rounds']:
        window = wave['responseAnalysis']
        boss_cast = wave['cast']
        candidates = []
        for case in window['candidates']:
            action = case['playerCast']
            if action['sourceID'] != actor or action['ref'] not in cast_refs:
                continue
            effect = case['damageDoneEvidence']
            prior = prior_cases.pop((sample['id'], wave['round'], action['ref']))
            hits = []
            for hit in effect['events']:
                raw_file = paths.display(hit['rawFile'])
                if resolve(archive, raw_file, hit['jsonPointer']) != hit['event']:
                    raise ValueError(f"Unresolved cached reflection evidence for {action['ref']}")
                hits.append({'rawFile': raw_file, 'jsonPointer': hit['jsonPointer'],
                             'msFromMechanicCompletion': hit['msFromMechanicCompletion'],
                             'amount': hit['event']['amount']})
            if (effect['ambiguousEvents'] or effect['status'] not in {'evidence_found', 'no_evidence'}
                    or [hit['event'] for hit in effect['events']] != prior):
                raise ValueError(f"Phase 16 reference evidence mismatch for {action['ref']}")
            candidates.append({'castRef': action['ref'], 'castMs': action['timestamp'] - start,
                               'msFromMechanicCompletion': case['msFromMechanicCompletion'],
                               'targetEvidence': case['targetEvidence'],
                               'reflectionStatus': effect['status'], 'reflectionEvents': hits})
        rounds.append({'round': wave['round'], 'mechanicCompletionMs': boss_cast['timestamp'] - start,
                       'mechanicCastRef': boss_cast['ref'], 'mechanicBeginRef': window['bossBeginCastRef'],
                       'incomingDamageRefs': window['damageRefs'],
                       'warriorDeclaredTarget': actor in window['bossCastTargetIDs'],
                       'actual': 'observed_cast_in_response_window' if candidates else 'unknown',
                       'candidates': candidates})
    boss_actors = mechanics.source_actors(pull, rule)
    beginnings = {event['ref'] for event in streams['casts-enemies'] if event['type'] == 'begincast'
                  and event['abilityGameID'] in rule['castSpellIds']
                  and event['sourceID'] in boss_actors}

    scenarios = {}
    checkpoints = [row['mechanicCompletionMs'] for row in rounds]
    for name, interval in (('unmodified', model['fixedIntervalMs']),
                           ('honed_reflexes_if_active', potential['fixedIntervalMsIfActive'])):
        assessed = cooldown.assess_timeline(casts, checkpoints, fixed_interval_ms=interval,
                                            coverage_ms=(0, pull['endTime'] - start))
        no_candidate = [check for row, check in zip(rounds, assessed['checks'], strict=True)
                        if not row['candidates']]
        scenarios[name] = {
            'fixedIntervalMs': interval, 'conflicts': assessed['conflicts'],
            'noCandidateCheckCounts': dict(Counter(check['status'] for check in no_candidate)),
            'noCandidateUnknownReasons': dict(Counter(check['reason'] for check in no_candidate
                                                     if check['status'] == 'unknown')),
        }

    return {
        'team': sample['id'], 'reportCode': meta['code'], 'revision': meta['revision'],
        'fightId': fight['id'], 'rawDirectory': raw, 'actorId': actor, 'pullStartReportMs': start,
        'actualStateAtPullStart': 'unknown',
        'casts': casts,
        'adjacentCastGapsMs': [second['castMs'] - first['castMs'] for first, second in pairwise(casts)],
        'unpairedArcBeginRefs': sorted(beginnings - {row['mechanicBeginRef'] for row in rounds}),
        'honedReflexes': {
            'masterCatalogSpellIds': [row['gameID'] for row in master['abilities'] if row['gameID'] in modifier_ids],
            'actorLinkedEventOrSnapshotRefs': modifier_signals,
        },
        'rounds': rounds, 'scenarios': scenarios,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path, default=ROOT, help='historical repository root; defaults to this checkout, whose caches resolve through knowledge/data-layout.json')
    parser.add_argument('--output', type=Path, default=HERE / 'spell-reflection-verification.json')
    args = parser.parse_args()
    archive = args.archive.resolve()
    output = args.output.resolve()
    if output.is_relative_to(paths.data_root()) or (archive != ROOT and output.is_relative_to(archive)):
        parser.error('--output must be outside the read-only caches')
    config = read_json(HERE / 'skill-config.json')
    model = config['skills'][str(REFLECTION)]
    spec = next(row for row in read_json(paths.DUNGEON_MECHANICS)[str(COUNCIL)] if row['key'] == 'arc')
    _, encounter = mechanics.encounter(mechanics.read_config(), COUNCIL)
    rule = engine_rule(spec, encounter)
    prior = read_json(paths.resolve('results/experiments/arc-lightning-reflection-cohort/verification.json', archive))
    prior_cases = {(row['team'], row['round'], row['playerCast']['ref']):
                   [hit['rawEvent'] for hit in row['reflectionDamage']] for row in prior['cases']}
    effect_cache = damage_done.DamageDoneCache(paths.resolve('results/phase16/damage-done/cache', archive))
    teams = [replay(archive, sample, encounter, rule, model, effect_cache, prior_cases)
             for sample in read_json(paths.KINGS_REST_COHORT)]
    if prior_cases:
        raise ValueError(f'Unreplayed Phase 16 reference cases: {sorted(prior_cases)}')

    rounds = [row for team in teams for row in team['rounds']]
    candidates = [case for row in rounds for case in row['candidates']]
    totals = {
        'arcCompletions': len(rounds),
        'unpairedArcBegins': sum(len(team['unpairedArcBeginRefs']) for team in teams),
        'casts': sum(len(team['casts']) for team in teams),
        'castsWithUniqueSelfAura': sum(len(cast['selfAuraApplyRefsWithin50Ms']) == 1
                                      for team in teams for cast in team['casts']),
        'adjacentCastGaps': sum(len(team['adjacentCastGapsMs']) for team in teams),
        'arcRoundsWithoutCastCandidate': sum(not row['candidates'] for row in rounds),
        'arcRoundsWithWarriorDeclaredTarget': sum(row['warriorDeclaredTarget'] for row in rounds),
        'reflectionStatuses': dict(Counter(case['reflectionStatus'] for case in candidates)),
        'conflictingGapsMs': {name: [conflict['observedGapMs'] for team in teams
                                    for conflict in team['scenarios'][name]['conflicts']]
                              for name in teams[0]['scenarios']},
    }
    result = {
        'encounterId': COUNCIL, 'mechanic': 'Arc Lightning', 'spellId': REFLECTION, 'spec': 'Arms',
        'patch': config['patch'], 'referenceBuild': config['referenceBuild'], 'configuration': model,
        'wclRequests': 0,
        'limitations': [
            'Actual availability at nonobserved checkpoints is unknown. The cast can be observed while the reflection effect remains unconfirmed.',
            'The two fixed-interval checks are hypothetical. A shorter observed pair disables its scenario for that pull; compatibility cannot establish a loadout.',
            'Actor-linked observations check the five cached Council streams only. A master catalog entry and the absence of sampled talent events cannot confirm the active loadout.',
            'The build number, full talents and gear, charge recovery changes and reset provenance are unavailable for these players.',
        ],
        'totals': totals, 'teams': teams,
    }
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(totals))


if __name__ == '__main__':
    main()
