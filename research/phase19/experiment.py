"""Replay the five cached Dazar pulls and compare Cloak casts with Gilded rounds."""

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from battle_analysis import analyzer, mechanics, responses, validator
from battle_analysis import paths
from battle_analysis.collector import EVIDENCE_ROOT, read_report, read_sample
from battle_analysis.dungeon import engine_rule


DAZAR = 2143
COUNCIL = 2140
CLOAK = 31224
SCREENING_COOLDOWN_MS = 120_000


def cloak_casts(events, actor_id):
    return [event for event in events if event['type'] == 'cast'
            and event['sourceID'] == actor_id and event['abilityGameID'] == CLOAK
            and not event.get('fake')]


def event_location(event, directory, pull_start):
    return {'msFromDazarStart': event['timestamp'] - pull_start,
            'timestamp': event['timestamp'], 'rawDirectory': directory, 'eventRef': event['ref']}


def transition_events(archive, directory, report_revision, fight_id, start, stop):
    records = []
    cursor = start
    pages = sorted(paths.resolve(directory, archive).glob('casts-friendlies-*.json'))
    if not pages:
        raise ValueError(f'Missing transition pages: {directory}')
    for page_number, page in enumerate(pages, 1):
        report = read_report(page)
        if (cursor is None or page.name != f'casts-friendlies-{page_number:02}.json'
                or report['revision'] != report_revision):
            raise ValueError(f'Unexpected transition page: {page}')
        for index, event in enumerate(report['events']['data']):
            if event['fight'] != fight_id or not cursor <= event['timestamp'] <= stop:
                raise ValueError(f'Out-of-window transition row: {page.name}:{index}')
            ref = f'{page.name}#{EVIDENCE_ROOT}/events/data/{index}'
            records.append({**event, 'ref': ref})
        next_cursor = report['events']['nextPageTimestamp']
        if next_cursor is not None and not cursor < next_cursor <= stop:
            raise ValueError(f'Invalid transition pagination: {page}')
        cursor = next_cursor
    if cursor is not None:
        raise ValueError(f'Incomplete transition pages: {directory}')
    return records


def prepull_context(archive, sample, dazar_meta, dazar, rogue):
    dazar_start = dazar['startTime']
    council_directory = sample['pulls'][str(COUNCIL)]
    meta, fight, council, _, streams = read_sample(paths.resolve(council_directory, archive), sample, COUNCIL)
    council_roster = dict(zip(fight['friendlyPlayers'], fight['friendlySpecs'], strict=True))
    if meta['revision'] != dazar_meta['revision'] or council_roster.get(rogue) != 'Subtlety':
        raise ValueError(f'Council identity mismatch: {sample["id"]}')
    if council['endTime'] >= dazar_start:
        raise ValueError(f'Expected Council before Dazar: {sample["id"]}')
    council_casts = [event_location(event, council_directory, dazar_start)
                     for event in cloak_casts(streams['casts-friendlies'], rogue)]
    transition = {'status': 'missing', 'casts': []}
    if sample['id'] == 'team-01':
        directory = 'results/phase13/cache/plus24-between-2140-2143'
        events = transition_events(archive, directory, meta['revision'], fight['id'],
                                   council['endTime'], dazar_start)
        transition = {'status': 'cached', 'rawDirectory': directory, 'eventCount': len(events),
                      'reportRevision': meta['revision'],
                      'casts': [event_location(event, directory, dazar_start)
                                for event in cloak_casts(events, rogue)
                                if council['endTime'] < event['timestamp'] < dazar_start]}
    return {'actualStateAtDazarStart': 'unknown',
            'council': {'rawDirectory': council_directory, 'casts': council_casts,
                        'pullEndMsFromDazarStart': council['endTime'] - dazar_start},
            'councilToDazar': transition}


def nominal_screening(previous, checkpoint_ms, coverage_start_ms):
    if previous is None:
        return {'status': 'unknown_no_prior_cast'}
    elapsed = checkpoint_ms - previous['msFromDazarStart']
    evidence = {'elapsedSincePriorObservedCastMs': elapsed, 'priorObservedCast': previous}
    if previous['msFromDazarStart'] < coverage_start_ms:
        return {**evidence, 'status': 'unknown_cast_history_gap'}
    status = ('cooldown_not_elapsed_under_assumptions' if elapsed < SCREENING_COOLDOWN_MS
              else 'possibly_ready_under_assumptions')
    return {**evidence, 'status': status,
            'hypotheticalReadyMsFromDazarStart': previous['msFromDazarStart'] + SCREENING_COOLDOWN_MS}


def analyze_team(archive, sample, encounter, rule):
    directory = sample['pulls'][str(DAZAR)]
    loaded = read_sample(paths.resolve(directory, archive), sample, DAZAR)
    metadata, fight, pull, master, streams = loaded
    if fight['keystoneLevel'] != 24 or not fight['kill'] or not pull['kill']:
        raise ValueError(f'Invalid sample: {sample["id"]}')
    rogue, = [aid for aid, spec in zip(fight['friendlyPlayers'], fight['friendlySpecs'], strict=True)
             if spec == 'Subtlety']
    start = pull['startTime']
    prepull = prepull_context(archive, sample, metadata, pull, rogue)
    coverage_start = (prepull['council']['pullEndMsFromDazarStart']
                      if prepull['councilToDazar']['status'] == 'cached' else 0)
    prepull['continuousCastCoverageStartMsFromDazar'] = coverage_start
    casts = [event_location(event, directory, start)
             for event in cloak_casts(streams['casts-friendlies'], rogue)]
    history = sorted(prepull['council']['casts'] + prepull['councilToDazar']['casts'] + casts,
                     key=lambda cast: cast['timestamp'])
    prepull_casts = [cast for cast in history if cast['msFromDazarStart'] < 0]
    prepull['nominalScreeningAtDazarStart'] = nominal_screening(
        prepull_casts[-1] if prepull_casts else None, 0, coverage_start
    )
    for cast in casts:
        earlier = [previous for previous in history if previous['timestamp'] < cast['timestamp']]
        if earlier:
            previous = earlier[-1]
            cast['intervalFromPriorObservedMs'] = cast['timestamp'] - previous['timestamp']
            cast['priorObservedCastRef'] = previous['eventRef']
            cast['priorObservedRawDirectory'] = previous['rawDirectory']
            cast['continuousCastCoverageSincePriorObserved'] = previous['msFromDazarStart'] >= coverage_start
    evidence = analyzer.analyze(loaded, encounter, rule)
    validator.verify_accounting(evidence, streams, rule)
    validator.verify_references(evidence, streams)
    begins = responses.cast_begins(evidence['rounds'], streams['casts-enemies'])
    rounds = []
    observed_cast_refs = set()
    for row in evidence['rounds']:
        first_ms = row['firstMs']
        mechanic_cast = row['cast']
        begin = begins.get(mechanic_cast['ref'])
        player = row['players'][str(rogue)]
        hit_rows = [hit for pulse in row['pulses'] for hit in pulse['hits'] if hit['targetID'] == rogue]
        first_rogue_hit = min(hit_rows, key=lambda hit: hit['timestamp'], default=None)
        coverage = [item for item in player['incoming'] if item['abilityID'] == CLOAK]
        linked_refs = {item['cast']['ref'] for item in coverage if item['cast']}
        observations = [cast for cast in casts if cast['eventRef'] in linked_refs]
        observed_cast_refs.update(cast['eventRef'] for cast in observations)
        observation_timing = [
            {**cast, 'msFromFirstDamage': None if first_ms is None else cast['msFromDazarStart'] - first_ms}
            for cast in observations
        ]
        # Compare the scenario at the instant of the actual Cloak when it exists,
        # and at first raid damage otherwise. The successful cast overrides a scenario.
        checkpoint = (observations[0]['msFromDazarStart'] if observations
                      else mechanic_cast['timestamp'] - start if first_ms is None else first_ms)
        earlier = [cast for cast in history if cast['msFromDazarStart'] < checkpoint]
        previous = earlier[-1] if earlier else None
        screening = nominal_screening(previous, checkpoint, coverage_start)
        screening['checkpointMsFromDazarStart'] = checkpoint
        screening['checkpoint'] = ('observed_cloak_cast' if observations else
                                    'boss_cast_completion' if first_ms is None else 'first_raid_damage')
        screening['observedCastConflictsWithScenario'] = bool(
            observations and screening['status'] == 'cooldown_not_elapsed_under_assumptions'
        )
        rounds.append({
            'round': row['round'], 'bossCast': event_location(mechanic_cast, directory, start),
            'bossBeginCast': event_location(begin, directory, start) if begin else None,
            'firstRaidDamageMs': first_ms, 'lastRaidDamageMs': row['lastMs'],
            'firstRaidDamageRef': row['pulses'][0]['hits'][0]['ref'] if row['pulses'] else None,
            'firstRogueDamageMs': first_rogue_hit['timestamp'] - start if first_rogue_hit else None,
            'firstRogueDamageRef': first_rogue_hit['ref'] if first_rogue_hit else None,
            'lifecycle': row['lifecycle'],
            'actualCloakState': 'observed_cast_for_round' if observations else 'unknown',
            'observedCloakCasts': observation_timing,
            'cloakBuffRefs': sorted({event['ref'] for item in coverage for event in item['events']}),
            'rogueHitSummary': player['hitSummary'],
            'rogueDamageAmount': sum(hit['amount'] for hit in hit_rows),
            'nominalScreening': screening,
        })
    return {'team': sample['id'], 'reportCode': metadata['code'], 'fightId': fight['id'],
            'pullId': pull['id'], 'pullStartReportMs': start, 'pullDurationMs': pull['endTime'] - start,
            'keystoneLevel': fight['keystoneLevel'], 'rogueActorId': rogue, 'reportTitle': metadata['title'],
            'reportStartUtc': datetime.fromtimestamp(metadata['startTime'] / 1000, timezone.utc).isoformat(),
            'reportRevision': metadata['revision'], 'gameVersion': master['gameVersion'],
            'logVersion': master['logVersion'], 'rawDirectory': directory, 'prepull': prepull,
            'allInPullCloakCasts': casts, 'rounds': rounds,
            'unassociatedInPullCastRefs': [cast['eventRef'] for cast in casts
                                           if cast['eventRef'] not in observed_cast_refs],
            'unmatchedGildedDamageRefs': [event['ref'] for event in evidence['unmatchedDamage']]}


def run(archive):
    _, encounter = mechanics.encounter(mechanics.read_config(), DAZAR)
    catalog = json.loads(paths.DUNGEON_MECHANICS.read_bytes())
    spec, = [row for row in catalog[str(DAZAR)] if row['key'] == 'gilded']
    rule = engine_rule(spec, encounter)
    samples = json.loads(paths.KINGS_REST_COHORT.read_bytes())
    teams = [analyze_team(archive, sample, encounter, rule) for sample in samples]
    rounds = [row for team in teams for row in team['rounds']]
    return {'encounterId': DAZAR, 'mechanic': rule['name'], 'mechanicSpellId': rule['castSpellIds'][0],
            'playerSpec': 'Subtlety', 'skillSpellId': CLOAK, 'skill': 'Cloak of Shadows',
            'wclRequests': 0,
            'evidenceLimits': [
                'Casts and matching aura evidence show successful observed use; an absent cast leaves actual state unknown.',
                'WCL gameVersion and logVersion do not establish a client build or spell cooldown.',
                'Tables and event pages contain no authoritative cooldown, talent or full gear loadout snapshots.',
                'Only team-01 has a cached Council-to-Dazar cast window. Initial actual state is unknown for every team.',
            ],
            'nominalScreeningAssumptions': {
                'cooldownMs': SCREENING_COOLDOWN_MS,
                'source': '120-second baseline for client build 12.1.5.70961. See skill configuration evidence.',
                'versionLimit': 'Exact client build and loadout are unverified for the WCL reports.',
                'conditions': ['one charge', 'timer begins at the previous observed cast',
                               'no intervening cast, reset, charge change or cooldown modifier',
                               'cast capture complete since that cast'],
                'meaning': 'Illustrative scenario only; true remaining cooldown and overall usability are unobserved.',
            },
            'roundCounts': dict(Counter(row['lifecycle']['completeness'] for row in rounds)),
            'actualStateCounts': dict(Counter(row['actualCloakState'] for row in rounds)),
            'nominalScreeningCounts': dict(Counter(row['nominalScreening']['status'] for row in rounds)),
            'teams': teams}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path, default=ROOT, help='historical repository root; defaults to this checkout, whose caches resolve through knowledge/data-layout.json')
    parser.add_argument('--output', type=Path, default=Path(__file__).with_name('experiment.json'))
    args = parser.parse_args()
    archive, output = args.archive.resolve(), args.output.resolve()
    if output.is_relative_to(paths.data_root()) or (archive != ROOT and output.is_relative_to(archive)):
        parser.error('experiment output must be outside the read-only caches')
    result = run(archive)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
