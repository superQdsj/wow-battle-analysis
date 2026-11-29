"""Collect cast-timed response candidates independently of damage coverage.

Counts use positive mechanic damage. Other damage can supply HP snapshots.
The evidence records timing and targeting without assigning a defensive outcome.
"""
from collections import defaultdict


def cast_begins(waves, enemy_casts):
    completed = {wave['cast']['ref'] for wave in waves}
    keys = {(wave['cast']['sourceID'], wave['cast'].get('sourceInstance', 1),
             wave['cast']['abilityGameID']) for wave in waves}
    pending, paired = {}, {}
    for event in enemy_casts:
        key = event['sourceID'], event.get('sourceInstance', 1), event['abilityGameID']
        if key not in keys:
            continue
        if event['type'] == 'begincast':
            pending[key] = event
        elif event['type'] == 'cast':
            begin = pending.pop(key, None)
            if begin is not None and event['ref'] in completed:
                paired[event['ref']] = begin
    return paired


def health_context(events, when, start, names, abilities):
    timeline, heals = [], []
    for event in events:
        self_event = event['sourceID'] == event['targetID']
        record = {
            'eventRef': event['ref'],
            'type': event['type'],
            'msFromBossStart': event['timestamp'] - start,
            'msFromPlayerCast': event['timestamp'] - when,
            'sourceID': event['sourceID'],
            'source': names.get(event['sourceID']),
            'abilityID': event['abilityGameID'],
            'ability': abilities.get(event['abilityGameID']),
            'amount': event.get('amount'),
        }
        if (event.get('resourceActor') == (1 if self_event else 2)
                and 'hitPoints' in event and 'maxHitPoints' in event):
            record.update(hitPoints=event['hitPoints'], maxHitPoints=event['maxHitPoints'])
            timeline.append(record)
        if event['type'] == 'heal':
            heals.append({**record, 'overheal': event.get('overheal', 0)})
    before = [row for row in timeline if row['msFromPlayerCast'] < 0]
    after = [row for row in timeline if row['msFromPlayerCast'] > 0]
    return {
        'lastBefore': [row for row in before if row['msFromPlayerCast'] == before[-1]['msFromPlayerCast']],
        'sameTimestamp': [row for row in timeline if row['msFromPlayerCast'] == 0],
        'firstAfter': [row for row in after if row['msFromPlayerCast'] == after[0]['msFromPlayerCast']],
        'timeline': timeline,
        'healingEvents': heals,
    }


def candidate(cast, boss_cast, begin, hits, context, names, abilities, pull, fight, tail_ms):
    actor, when = cast['sourceID'], cast['timestamp']
    own = [hit for hit in hits if hit['targetID'] == actor]
    positive = [hit for hit in own if hit.get('amount', 0) > 0]
    before = sum(hit['timestamp'] < when for hit in positive)
    simultaneous = sum(hit['timestamp'] == when for hit in positive)
    after = len(positive) - before - simultaneous
    declared = [event['ref'] for event in (begin, boss_cast) if event and event.get('targetID') == actor]
    if after and not (before or simultaneous):
        classification = 'cast_before_first_damage'
    elif after:
        classification = 'damage_after_cast'
    elif simultaneous:
        classification = 'same_timestamp_order_unknown'
    elif before:
        classification = 'damage_before_cast_no_damage_after'
    else:
        classification = 'window_only_relationship_unproven'
    time_to_end = pull['endTime'] - when
    return {
        'player': names[actor],
        'playerCast': cast,
        'abilityName': abilities.get(cast['abilityGameID']),
        'msFromBossStart': when - pull['startTime'],
        'msFromMechanicCompletion': when - boss_cast['timestamp'],
        'msToBossEnd': time_to_end,
        'msToDungeonFightEnd': fight['endTime'] - when,
        'nearBossEnd': time_to_end <= tail_ms,
        'targetEvidence': 'boss_cast_target' if declared else 'damage_event' if own else 'none',
        'bossCastTargetRefs': declared,
        'playerDamageRefs': [hit['ref'] for hit in own],
        'otherDamageTargetIDs': sorted({hit['targetID'] for hit in hits if hit['targetID'] != actor}),
        'damageCounts': {'before': before, 'sameTimestamp': simultaneous, 'after': after},
        'classification': classification,
        'healthAndHealing': health_context(context, when, pull['startTime'], names, abilities),
    }


def analyze(waves, casts, streams, party, actors, abilities, pull, fight, rule):
    settings = rule['responseAnalysis']
    cast_ids = set(settings['castSpellIds'])
    names = {actor_id: actor['name'] for actor_id, actor in actors.items()}
    early_ms, tail_ms = rule['matchWindowMs']
    boss_end = pull['endTime']
    boss_killed = pull.get('kill', False)
    offsets = settings.get('expectedDamageOffsetsMs') or rule.get('expectedDamageOffsetsMs', [])
    lookback = settings.get('preCastLookbackMs', 0)
    begins = cast_begins(waves, streams['casts-enemies'])
    response_casts = [cast for cast in casts if cast['abilityGameID'] in cast_ids]
    context_by_actor = defaultdict(list)
    if response_casts:
        for stream, kind in (('damage-taken', 'damage'), ('healing', 'heal')):
            for event in streams[stream]:
                if event['type'] == kind and event['targetID'] in party:
                    context_by_actor[event['targetID']].append(event)
        for events in context_by_actor.values():
            events.sort(key=lambda event: event['timestamp'])

    output = {}
    round_events = {}
    for number, wave in enumerate(waves, 1):
        boss_cast = wave['cast']
        anchor = boss_cast['timestamp']
        begin = begins.get(boss_cast['ref'])
        start = begin['timestamp'] if begin else max(pull['startTime'], anchor + min(0, early_ms))
        search_start = max(pull['startTime'], start - lookback) if begin else start
        end = min(boss_end, anchor + tail_ms)
        pulses = [[hit for hit in pulse if start <= hit['timestamp'] <= end] for pulse in wave['pulses']]
        hits = [hit for pulse in pulses for hit in pulse]
        positive_pulses = sum(any(hit.get('amount', 0) > 0 for hit in pulse) for pulse in pulses)
        past_end = [offset for offset in offsets if anchor + offset > boss_end]
        window = {
            'bossBeginCastRef': begin['ref'] if begin else None,
            'bossCastRef': boss_cast['ref'],
            'bossCastTargetIDs': sorted({event['targetID'] for event in (begin, boss_cast)
                                         if event and event.get('targetID') in party}),
            'startReportMs': start,
            'endReportMs': end,
            'bossEndReportMs': boss_end,
            'bossEndIsKill': boss_killed,
            'truncatedByBossEndMs': max(0, anchor + tail_ms - boss_end),
            'expectedDamageOffsetsAfterBossEndMs': past_end,
            'observedPositivePulses': positive_pulses,
            'singleTickTruncatedByBossDeath': (
                boss_killed and positive_pulses == 1 and bool(past_end) and len(offsets) - len(past_end) == 1
            ),
            'damageRefs': [hit['ref'] for hit in hits],
            'candidates': [],
        }
        if lookback:
            window['candidateStartReportMs'] = search_start
        output[number] = window
        round_events[number] = (boss_cast, begin, hits)

    for cast in response_casts:
        when = cast['timestamp']
        matching = {number: window for number, window in output.items()
                    if window.get('candidateStartReportMs', window['startReportMs']) <= when <= window['endReportMs']}
        active = [number for number, window in matching.items() if window['startReportMs'] <= when]
        # An existing match takes precedence. Otherwise retain the nearest upcoming
        # start and make any competing window memberships visible on the candidate.
        if not active and matching:
            active = [min(matching, key=lambda number: matching[number]['startReportMs'])]
        for number in active:
            window = matching[number]
            boss_cast, begin, hits = round_events[number]
            context_start = window['startReportMs']
            if when < context_start:
                context_start = window['candidateStartReportMs']
            context = [event for event in context_by_actor[cast['sourceID']]
                       if context_start <= event['timestamp'] <= window['endReportMs']]
            row = candidate(cast, boss_cast, begin, hits, context, names, abilities, pull, fight, tail_ms)
            if lookback and begin:
                row['msFromBossBeginCast'] = when - begin['timestamp']
            if len(matching) > 1:
                row['otherOverlappingRounds'] = [other for other in matching if other != number]
            window['candidates'].append(row)
    return output
