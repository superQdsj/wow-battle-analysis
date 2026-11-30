"""Offline experiment for the five Phase 14 Mchimba pulls.

Run from the repository root: python3 -m research.phase16.drain_fluids.run [--output FILE]

The frozen result that tests compare against is
data/experiments/drain-fluids/candidates.json. The default output is under
results/, so a rerun never replaces it; pass that path to --output only to
refresh the reference deliberately.
"""

import argparse
from collections import Counter
import json
from pathlib import Path

from battle_analysis import analyzer, mechanics, paths, validator
from battle_analysis.collector import read_sample

REFERENCE = paths.experiments_data() / 'drain-fluids/candidates.json'
OUTPUT = paths.RESULTS / 'phase16/drain-fluids/candidates.json'
ENCOUNTER = 2142
BOSS = 134993
DRAIN = 267618
TAIL_MS = 6900
SKILLS = {31224: '暗影斗篷', 1856: '消失', 58984: '影遁', 642: '圣盾术'}


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def cast_windows(enemy_casts, end):
    windows = []
    pending = None
    for event in enemy_casts:
        if event['type'] == 'begincast' and pending is None:
            pending = event
        elif event['type'] == 'cast' and pending is not None:
            if windows and pending['timestamp'] <= windows[-1]['endReportMs']:
                raise ValueError('Drain Fluids windows overlap')
            nominal_end = event['timestamp'] + TAIL_MS
            windows.append({
                'round': len(windows) + 1,
                'beginCast': pending,
                'cast': event,
                'startReportMs': pending['timestamp'],
                'endReportMs': min(end, nominal_end),
                'truncatedByBossEndMs': max(0, nominal_end - end),
            })
            pending = None
        else:
            raise ValueError(f"Unexpected Drain Fluids cast sequence: {event['ref']}")
    if pending is not None or not windows:
        raise ValueError('Expected paired Drain Fluids begin and completion events')
    return windows


def inside(event, window):
    return window['startReportMs'] <= event['timestamp'] <= window['endReportMs']


def evidence_fields(wave, actor, cast_ref):
    coverage = [hit['hitRef'] for row in wave['players'][str(actor)]['incoming']
                if row['cast'] and row['cast']['ref'] == cast_ref
                for hit in row['hitCoverage']]
    nearby = any(cast['ref'] == cast_ref for cast in wave['nearbyProtectionCasts'])
    return {'nearbyProtectionCast': nearby, 'coverageHitRefs': coverage}


def actor_context(events, when, start, names, spells):
    heals = []
    snapshots = []
    for event in events:
        timestamp = event['timestamp']
        self_event = event['sourceID'] == event['targetID']
        fields = {
            'eventRef': event['ref'],
            'type': event['type'],
            'msFromBossStart': timestamp - start,
            'msFromPlayerCast': timestamp - when,
            'sourceID': event['sourceID'],
            'source': names.get(event['sourceID']),
            'abilityID': event['abilityGameID'],
            'ability': spells.get(event['abilityGameID']),
            'amount': event.get('amount'),
        }
        if event.get('resourceActor') == (1 if self_event else 2) and 'hitPoints' in event:
            fields.update(hitPoints=event['hitPoints'], maxHitPoints=event['maxHitPoints'])
            snapshots.append(fields)
        if event['type'] == 'heal':
            heals.append({**fields, 'overheal': event.get('overheal', 0)})

    # Preserve all tied snapshots and avoid assuming an order across raw streams.
    before = [row for row in snapshots if row['msFromPlayerCast'] < 0]
    after = [row for row in snapshots if row['msFromPlayerCast'] > 0]
    return {
        'lastBefore': [row for row in before
                       if row['msFromPlayerCast'] == before[-1]['msFromPlayerCast']],
        'sameTimestamp': [row for row in snapshots if row['msFromPlayerCast'] == 0],
        'firstAfter': [row for row in after
                       if row['msFromPlayerCast'] == after[0]['msFromPlayerCast']],
        'timeline': snapshots,
        'healingEvents': heals,
    }


def candidate(cast, window, context, names, spells, pull, fight):
    actor, when = cast['sourceID'], cast['timestamp']
    own = [hit for hit in window['damageEvents'] if hit['targetID'] == actor]
    declared = [event['ref'] for event in (window['beginCast'], window['cast'])
                if event.get('targetID') == actor]
    hits = [hit for hit in own if hit['amount'] > 0]
    counts = {
        'before': sum(hit['timestamp'] < when for hit in hits),
        'sameTimestamp': sum(hit['timestamp'] == when for hit in hits),
        'after': sum(hit['timestamp'] > when for hit in hits),
    }
    if counts['after'] and not (counts['before'] or counts['sameTimestamp']):
        classification = 'cast_before_first_damage'
    elif counts['after']:
        classification = 'damage_after_cast'
    elif counts['sameTimestamp']:
        classification = 'same_timestamp_order_unknown'
    elif counts['before']:
        classification = 'damage_before_cast_no_damage_after'
    else:
        classification = 'window_only_relationship_unproven'
    start, end = pull['startTime'], pull['endTime']
    return {
        'round': window['round'],
        'player': names[actor],
        'skill': SKILLS[cast['abilityGameID']],
        'playerCast': cast,
        'msFromBossStart': when - start,
        'msFromDrainCompletion': when - window['cast']['timestamp'],
        'msToBossEnd': end - when,
        'msToDungeonFightEnd': fight['endTime'] - when,
        'nearBossEnd': end - when <= TAIL_MS,
        'bossCastTargetRefs': declared,
        'playerDrainEventRefs': [hit['ref'] for hit in own],
        'otherDrainTargetIDs': sorted({hit['targetID'] for hit in window['damageEvents']
                                       if hit['targetID'] != actor}),
        'targetEvidence': 'boss_cast_target' if declared else '267618_damage_event' if own else 'none',
        'damageCounts': counts,
        'classification': classification,
        'healthAndHealing': actor_context(context, when, start, names, spells),
    }


def run_team(sample, encounter):
    raw = paths.resolve(sample['pulls'][str(ENCOUNTER)])
    loaded = read_sample(raw, sample, ENCOUNTER)
    _, fight, pull, master, streams = loaded
    if fight['keystoneLevel'] != 24 or not (fight['kill'] and pull['kill']):
        raise ValueError(f"Expected a successful +24 run for {sample['id']}")
    names = {actor['id']: actor['name'] for actor in master['actors']}
    spells = {spell['gameID']: spell['name'] for spell in master['abilities']}
    party = set(fight['friendlyPlayers'])
    bosses = {actor['id'] for actor in pull['enemyNPCs'] if actor['gameID'] == BOSS}
    enemy_casts = [event for event in streams['casts-enemies']
                   if event['sourceID'] in bosses and event['abilityGameID'] == DRAIN]
    friendly_casts = [event for event in streams['casts-friendlies']
                      if event['type'] == 'cast' and event['sourceID'] in party
                      and event['abilityGameID'] in SKILLS]
    windows = cast_windows(enemy_casts, pull['endTime'])
    # Select independently before looking at damage, healing, buffs or engine output.
    selected = [[cast for cast in friendly_casts if inside(cast, window)] for window in windows]
    context = sorted(
        [event for event in streams['damage-taken'] if event['type'] == 'damage']
        + [event for event in streams['healing'] if event['type'] == 'heal'],
        key=lambda event: event['timestamp'],
    )
    drain_hits = [hit for hit in context if hit['type'] == 'damage' and hit['abilityGameID'] == DRAIN
                  and hit['sourceID'] in bosses and hit['targetID'] in party]
    for window, casts in zip(windows, selected, strict=True):
        window['damageEvents'] = [hit for hit in drain_hits if inside(hit, window)]
        window['candidates'] = [
            candidate(cast, window, [event for event in context if inside(event, window)
                                     and event['targetID'] == cast['sourceID']],
                      names, spells, pull, fight)
            for cast in casts
        ]
    matched_hits = {hit['ref'] for window in windows for hit in window['damageEvents']}
    matched_casts = {cast['ref'] for casts in selected for cast in casts}

    # Recorded by its Phase 14 location; resolves to data/derived/phase14-replay.
    baseline_ref = f"results/phase14/replay/{sample['id']}/{ENCOUNTER}"
    baseline_path = paths.resolve(baseline_ref)
    saved = read_json(baseline_path / 'drain/evidence.json')
    # Keep the pre-integration comparison rule fixed to the archived replay.
    rule = saved['mechanic']
    allocation = read_json(baseline_path / 'allocation.json')
    allocations = {row['cast']['ref']: row for row in allocation['casts']}
    current = analyzer.analyze(loaded, encounter, rule)
    validator.verify_accounting(current, streams, rule)
    by_spell = Counter()
    for window, live, archived in zip(windows, current['rounds'], saved['rounds'], strict=True):
        if window['cast'] != live['cast'] or live['cast'] != archived['cast']:
            raise ValueError('Independent and engine round anchors differ')
        by_spell.update(hit['abilityGameID'] for pulse in live['pulses'] for hit in pulse['hits'])
        for row in window['candidates']:
            cast = row['playerCast']
            fields = evidence_fields(live, cast['sourceID'], cast['ref'])
            if fields != evidence_fields(archived, cast['sourceID'], cast['ref']):
                raise ValueError(f"Live and archived engine evidence differs: {cast['ref']}")
            allocation_row = allocations.get(cast['ref'])
            row['engine'] = {
                **fields,
                'inAllocationTimeline': allocation_row is not None,
                'drainAllocationLinks': [link for link in (allocation_row or {}).get('links', [])
                                         if link['mechanic'] == 'drain'],
            }
    result = {
        'team': sample['id'],
        'reportCode': sample['code'],
        'fightID': fight['id'],
        'rawDirectory': sample['pulls'][str(ENCOUNTER)],
        'baselineDirectory': baseline_ref,
        'pull': pull,
        'engineMatchedDamageBySpell': dict(by_spell),
        'engineUnmatchedDamageBySpell': dict(Counter(hit['abilityGameID'] for hit in current['unmatchedDamage'])),
        'unmatched267618Damage': [hit for hit in drain_hits if hit['ref'] not in matched_hits],
        'friendlyCastsOutsideWindows': [cast for cast in friendly_casts if cast['ref'] not in matched_casts],
        'windows': windows,
    }
    result['verifiedUniqueRawRefs'] = validator.verify_references(result, streams)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--output', type=Path, default=OUTPUT)
    output = parser.parse_args().output
    samples = read_json(paths.KINGS_REST_COHORT)
    if len(samples) != 5 or len({(row['code'], row['fight']) for row in samples}) != 5:
        raise ValueError('Expected five distinct +24 samples')
    _, encounter = mechanics.encounter(mechanics.read_config(), ENCOUNTER)
    teams = [run_team(sample, encounter) for sample in samples]
    windows = [window for team in teams for window in team['windows']]
    rows = [row for window in windows for row in window['candidates']]
    result = {
        'encounterID': ENCOUNTER,
        'damageAbilityID': DRAIN,
        'windowRule': 'Boss begincast through cast completion + 6900 ms, clipped at Boss pull end.',
        'healthRule': 'Observed target HP snapshots and incoming heals within the same window; no HP interpolation. Other damage can appear solely as HP context.',
        'countRule': 'Only positive 267618 damage counts; exact timestamp ties are separate. All 267618 damage events remain in the raw evidence.',
        'endRule': 'Near Boss end means no more than 6900 ms to Boss pull end.',
        'summary': {
            'windows': len(windows),
            'damage267618Events': sum(len(window['damageEvents']) for window in windows),
            'candidates': len(rows),
            'friendlyCastsOutsideWindows': sum(len(team['friendlyCastsOutsideWindows']) for team in teams),
            'classified': dict(Counter(row['classification'] for row in rows)),
            'engineNearby': sum(row['engine']['nearbyProtectionCast'] for row in rows),
            'engineCoverage': sum(bool(row['engine']['coverageHitRefs']) for row in rows),
            'engineAllocationTimeline': sum(row['engine']['inAllocationTimeline'] for row in rows),
            'engineDrainAllocationLinks': sum(bool(row['engine']['drainAllocationLinks']) for row in rows),
            'nearBossEnd': sum(row['nearBossEnd'] for row in rows),
            'windowsWithoutCandidateBy267618DamageEvents': dict(Counter(
                len(window['damageEvents']) for window in windows if not window['candidates']
            )),
        },
        'teams': teams,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(result['summary'], ensure_ascii=False))
    print(output)


if __name__ == '__main__':
    main()
