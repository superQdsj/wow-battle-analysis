"""Reconstruct cast occurrences and compare their timing across cached pulls."""
from bisect import bisect_right
from collections import Counter, defaultdict
from statistics import median, pstdev, quantiles

DEFAULT_CAST_WINDOW_MS = 15000
DEFAULT_EFFECT_WINDOW_MS = 15000
DEFAULT_ACTIVITY_GAP_MS = 25000
MIN_CYCLE_MATCH = 0.8


def _event_order(event):
    order = {'begincast': 0, 'cast': 1, 'interrupt': 2}
    return event['offsetMs'], order.get(event['type'], 3), event['ref']


def _occurrences(events, mechanic, scheduled):
    """Pair begins with exact spell completions and interruptions on one actor instance."""
    occurrences, linked = [], set()
    anchor_ids = mechanic['anchorSpellIds']
    preferred = mechanic.get('anchorEventType', 'begincast')
    fallback = mechanic.get('fallbackEventType', 'cast')
    cast_window = mechanic.get('castWindowMs', DEFAULT_CAST_WINDOW_MS)
    effect_window = mechanic.get('effectWindowMs', DEFAULT_EFFECT_WINDOW_MS)
    current = None

    for event in events:
        kind, stamp, spell = event['type'], event['offsetMs'], event['spellId']
        if spell not in anchor_ids or kind not in {preferred, fallback, 'interrupt'}:
            continue
        pending = (current is not None and current['endOffsetMs'] is None
                   and current['anchorSpellId'] == spell and stamp <= current['offsetMs'] + cast_window)
        if pending and kind in {'cast', 'interrupt'}:
            current['endOffsetMs'] = stamp
            current['status'] = 'interrupted' if kind == 'interrupt' else 'completed'
            current['events'].append(event)
        elif kind in {preferred, fallback}:
            instant = kind == 'cast'
            current = {
                'canonicalKey': mechanic['canonicalKey'], 'canonicalName': mechanic['canonicalName'],
                'offsetMs': stamp, 'endOffsetMs': stamp if instant else None,
                'sourceNpcGameId': event['sourceNpcGameId'], 'sourceId': event['ownerId'],
                'sourceInstance': event['ownerInstance'], 'sourceClass': event['sourceClass'],
                'anchorSpellId': spell, 'anchorEventType': kind, 'ref': event['ref'],
                'status': 'cast_only' if instant else 'unresolved', 'scheduled': scheduled,
                'events': [event],
            }
            occurrences.append(current)
        else:
            continue
        linked.add(event['ref'])

    starts = [item['offsetMs'] for item in occurrences]
    unanchored = []
    for event in events:
        if event['ref'] in linked:
            continue
        stamp = event['offsetMs']
        index = bisect_right(starts, stamp) - 1
        if index >= 0 and event['type'] != 'interrupt':
            occurrence = occurrences[index]
            end = occurrence['endOffsetMs']
            end = occurrence['offsetMs'] if end is None else end
            if stamp <= end + effect_window:
                occurrence['events'].append(event)
                continue
        unanchored.append({
            'canonicalKey': mechanic['canonicalKey'], 'canonicalName': mechanic['canonicalName'], **event,
        })
    for occurrence in occurrences:
        occurrence['events'].sort(key=_event_order)
    return occurrences, unanchored


def _active_segments(activity, gap_ms):
    """Observed outgoing activity intervals, split when the same NPC goes quiet."""
    by_actor = defaultdict(list)
    for event in activity:
        # Keep every active enemy here. NPC relationships inferred without
        # encounter knowledge are fallible and must not hide phase evidence.
        by_actor[event['ownerId'], event['ownerInstance']].append(event)
    segments = []
    for events in by_actor.values():
        start = last = events[0]
        count = 0
        for event in events:
            if event['offsetMs'] - last['offsetMs'] > gap_ms:
                segments.append(_activity_segment(start, last, count))
                start, count = event, 0
            last = event
            count += 1
        segments.append(_activity_segment(start, last, count))
    return sorted(segments, key=lambda segment: (segment['firstOffsetMs'], segment['firstRef']))


def _activity_segment(start, end, count):
    return {
        'sourceNpcGameId': start['sourceNpcGameId'], 'sourceClass': start['sourceClass'],
        'sourceId': start['ownerId'], 'sourceInstance': start['ownerInstance'],
        'firstOffsetMs': start['offsetMs'], 'lastOffsetMs': end['offsetMs'], 'eventCount': count,
        'firstRef': start['ref'], 'lastRef': end['ref'],
    }


def reconstruct(sample, encounter):
    """Group explicit journal aliases, or equal spell names from the same NPC."""
    known = {
        spell: {**ability, 'canonicalKey': key}
        for key, ability in encounter.get('abilities', {}).items() for spell in ability['spellIds']
    }
    ignored = set(encounter.get('cycleExcludedAbilities', []))
    grouped, mechanics = defaultdict(list), {}
    for event in sample.spell_events:
        spell = event['spellId']
        mechanic = known.get(spell)
        if mechanic is None:
            name = sample.pull.names.get(spell, str(spell))
            npc = event['sourceNpcGameId']
            owner_key = npc if npc is not None else sample.npcs[event['ownerId']]['name']
            mechanic = {'canonicalKey': f'npc:{owner_key}:{name.casefold()}', 'canonicalName': name}
        key = mechanic['canonicalKey'], event['ownerId'], event['ownerInstance']
        grouped[key].append(event)
        mechanics[key] = mechanic

    occurrences, unanchored = [], []
    for key, events in grouped.items():
        events.sort(key=_event_order)
        mechanic = mechanics[key]
        if 'anchorSpellIds' not in mechanic:
            starts = {event['spellId'] for event in events if event['type'] == 'begincast'}
            casts = {event['spellId'] for event in events if event['type'] == 'cast'}
            # A cast-only alias logged alongside begins normally reports an
            # effect or telegraph. A group with only casts can still be instant.
            mechanic = {**mechanic, 'anchorSpellIds': starts or casts}
        scheduled = (events[0]['sourceClass'] == 'boss' and mechanic.get('scheduled', True)
                     and mechanic['canonicalKey'] not in ignored)
        casts, effects = _occurrences(events, mechanic, scheduled)
        occurrences.extend(casts)
        unanchored.extend(effects)

    occurrences.sort(key=lambda item: (item['offsetMs'], item['canonicalKey'], item['ref']))
    indices = Counter()
    for item in occurrences:
        key = item['canonicalKey']
        indices[key] += 1
        item['occurrenceIndex'] = indices[key]

    pull = sample.pull
    gap = encounter.get('activityGapMs', DEFAULT_ACTIVITY_GAP_MS)
    return {
        'pullId': sample.pull_id, 'rawDir': sample.raw_dir, 'reportCode': pull.meta['code'],
        'fightId': pull.fight['id'], 'dungeonPullId': pull.pull['id'],
        'startTime': pull.start, 'endTime': pull.end, 'durationMs': pull.duration,
        'kill': pull.pull['kill'], 'keystoneLevel': pull.fight.get('keystoneLevel'),
        'npcs': list(sample.npcs.values()), 'supplementaryDirs': sample.supplementary,
        'occurrences': occurrences, 'unanchoredEvents': sorted(unanchored, key=_event_order),
        'activityGapMs': gap, 'activeNpcSegments': _active_segments(sample.activity, gap),
    }


def _range(values):
    return {'median': median(values), 'min': min(values), 'max': max(values)} if values else None


def _point(item):
    return {key: item[key] for key in ('canonicalKey', 'canonicalName', 'offsetMs', 'ref', 'occurrenceIndex')}


def _delta(pull_id, left, right):
    return {'pullId': pull_id, 'intervalMs': right['offsetMs'] - left['offsetMs'],
            'fromRef': left['ref'], 'toRef': right['ref']}


def _clusters(intervals):
    groups = []
    lower = None
    for item in sorted(intervals, key=lambda item: item['intervalMs']):
        value = item['intervalMs']
        if lower is None or value - lower > max(250, lower * 0.05):
            groups.append([])
            lower = value
        groups[-1].append(item)
    return [{**_range([item['intervalMs'] for item in group]),
             'supportCount': len(group), 'sampleEvidence': group[:3]} for group in groups]


def ability_intervals(sequences):
    by_key = defaultdict(list)
    for pull_id, sequence in sequences.items():
        for item in sequence:
            by_key[item['canonicalKey']].append((pull_id, item))

    result = []
    for key, records in sorted(by_key.items()):
        by_pull = defaultdict(list)
        for pull_id, item in records:
            by_pull[pull_id].append(item)
        opening = _range([items[0]['offsetMs'] for items in by_pull.values()])
        intervals = [_delta(pull_id, left, right)
                     for pull_id, items in by_pull.items() for left, right in zip(items, items[1:])]
        values = [item['intervalMs'] for item in intervals]
        interval_stats = _range(values)
        if interval_stats:
            q1, _, q3 = quantiles(values, method='inclusive') if len(values) > 1 else values * 3
            interval_stats.update(iqr=q3 - q1, firstQuartile=q1, thirdQuartile=q3, count=len(values))
        result.append({
            'abilityKey': key, 'abilityName': records[0][1]['canonicalName'],
            'pullsObserved': len(by_pull), 'totalPulls': len(sequences),
            'openingOffsetMs': {**opening, 'spread': opening['max'] - opening['min']},
            'openings': [{'pullId': pull_id, **_point(items[0])} for pull_id, items in by_pull.items()],
            'intervalMs': interval_stats, 'intervalClustersMs': _clusters(intervals), 'intervals': intervals,
        })
    return result


def _tokens(sequence):
    return [item['canonicalKey'] for item in sequence]


def _candidate(sequences, width, prefix):
    tails = {pull_id: sequence[prefix:] for pull_id, sequence in sequences.items()}
    votes = [Counter() for _ in range(width)]
    for sequence in tails.values():
        for index, token in enumerate(_tokens(sequence)):
            votes[index % width][token] += 1
    pattern = [tally.most_common(1)[0][0] for tally in votes]
    if len(set(pattern)) == 1:
        return None  # A single repeated ability is covered by interval analysis.
    agreed, compared = sum(tally[token] for tally, token in zip(votes, pattern)), sum(map(len, tails.values()))
    match_rate = agreed / compared
    if match_rate < MIN_CYCLE_MATCH:
        return None

    repetitions = defaultdict(list)
    for pull_id, sequence in tails.items():
        for index in range(len(sequence) - width):
            token = pattern[index % width]
            left, right = sequence[index], sequence[index + width]
            if left['canonicalKey'] == token == right['canonicalKey']:
                pair = _delta(pull_id, left, right)
                if pair['intervalMs'] > 0:
                    repetitions[pull_id].append((index % width, pair))
    deltas = [pair['intervalMs'] for pairs in repetitions.values() for _, pair in pairs]
    if not deltas:
        return None
    typical = median(deltas)
    tolerance = max(25, typical * 0.1)

    def stable(pair):
        return abs(pair['intervalMs'] - typical) <= tolerance

    consistency = sum(stable(pair) for pairs in repetitions.values() for _, pair in pairs) / len(deltas)
    if consistency < MIN_CYCLE_MATCH:
        return None

    eligible = [pull_id for pull_id, sequence in tails.items() if len(sequence) >= 2 * width]
    matched = []
    for pull_id in eligible:
        tokens = _tokens(tails[pull_id])
        rate = sum(token == pattern[i % width] for i, token in enumerate(tokens)) / len(tokens)
        pairs = repetitions[pull_id]
        if rate >= MIN_CYCLE_MATCH and sum(stable(pair) for _, pair in pairs) >= width * MIN_CYCLE_MATCH:
            matched.append(pull_id)
    if not matched:
        return None

    # Reward candidates that explain more samples and tokens, with a small
    # simplicity penalty for skipping an opener or choosing a longer harmonic.
    coverage = (len(matched) / len(eligible) + len(matched) / len(sequences)) / 2
    score = match_rate * consistency * coverage - 0.025 * prefix - 0.001 * width
    start_pairs = [pair for pairs in repetitions.values() for slot, pair in pairs if slot == 0]
    period_pairs = start_pairs or [pair for pairs in repetitions.values() for _, pair in pairs]
    return score, prefix, pattern, match_rate, consistency, matched, eligible, period_pairs


def _best_candidate(sequences):
    longest = max(map(len, sequences.values()), default=0)
    best = None
    for width in range(2, longest // 2 + 1):
        for prefix in range(longest - 2 * width + 1):
            candidate = _candidate(sequences, width, prefix)
            if candidate is not None and (best is None or candidate[0] > best[0]):
                best = candidate
    return best


def _cycle_rows(timelines, sequences, prefix, pattern):
    width = len(pattern)
    slots, instances, aligned = defaultdict(list), [], defaultdict(list)
    for timeline in timelines:
        pull_id = timeline['pullId']
        sequence = sequences[pull_id]
        opening, tail = sequence[:prefix], sequence[prefix:]
        for index, item in enumerate(opening, 1):
            aligned[('opening', index, item['canonicalKey'])].append((pull_id, item))
        cycles = []
        for start in range(0, len(tail), width):
            block = tail[start:start + width]
            cycle_index = start // width + 1
            slot_rows, unmatched = [], []
            for slot, item in enumerate(block):
                if item['canonicalKey'] != pattern[slot]:
                    unmatched.append({'slotIndex': slot, **_point(item)})
                    aligned[('unmatched', item['occurrenceIndex'], item['canonicalKey'])].append((pull_id, item))
                    continue
                slot_rows.append({'slotIndex': slot, **_point(item)})
                aligned[('cycle', cycle_index, slot)].append((pull_id, item))
                if block[0]['canonicalKey'] == pattern[0]:
                    slots[slot].append((pull_id, item, block[0]))
            status = 'complete'
            if len(block) < width:
                status = 'kill_truncated' if timeline['kill'] else 'pull_truncated'
            elif unmatched:
                status = 'sequence_mismatch'
            cycles.append({
                'cycleIndex': cycle_index, 'status': status, 'startOffsetMs': block[0]['offsetMs'],
                'startRef': block[0]['ref'], 'slots': slot_rows, 'unmatchedCasts': unmatched,
            })
        instances.append({'pullId': pull_id, 'opening': [_point(item) for item in opening], 'cycles': cycles})

    names = {item['canonicalKey']: item['canonicalName'] for sequence in sequences.values() for item in sequence}
    slot_summary = []
    for slot, key in enumerate(pattern):
        records = [_delta(pull_id, start, item) for pull_id, item, start in slots[slot]]
        slot_summary.append({
            'slotIndex': slot, 'abilityKey': key, 'abilityName': names[key],
            'offsetInCycleMs': _range([record['intervalMs'] for record in records]),
            'supportCount': len(records), 'sampleEvidence': records[:3],
        })
    return slot_summary, instances, aligned


def _aligned_rows(aligned, durations):
    rows = []
    for coordinate, records in aligned.items():
        kind, index, slot_or_key = coordinate
        item = records[0][1]
        offsets = _range([item['offsetMs'] for _, item in records])
        observed = {pull_id for pull_id, _ in records}
        active = {pull_id for pull_id, duration in durations.items() if duration >= offsets['median']} | observed
        location = {'cycleIndex': index, 'slotIndex': slot_or_key} if kind == 'cycle' else {'occurrenceIndex': index}
        rows.append({
            'alignment': kind, **location,
            'abilityKey': item['canonicalKey'], 'abilityName': item['canonicalName'], 'offsetMs': offsets,
            'observedPulls': len(observed), 'activePullsAtThatTime': len(active), 'totalPulls': len(durations),
            'observations': [{'pullId': pull_id, **_point(cast)} for pull_id, cast in records],
        })
    return sorted(rows, key=lambda row: (row['offsetMs']['median'], row['alignment'], row['abilityKey']))


def analyze(timelines):
    """Compare scheduled casts across pulls and retain the raw evidence for each fit."""
    sequences = {timeline['pullId']: [cast for cast in timeline['occurrences'] if cast['scheduled']]
                 for timeline in timelines}
    encounter_sequences = {
        timeline['pullId']: [cast for cast in timeline['occurrences']
                             if cast['sourceClass'] in {'boss', 'encounter_add'}]
        for timeline in timelines
    }
    durations = {timeline['pullId']: timeline['durationMs'] for timeline in timelines}
    candidate = _best_candidate(sequences)
    detected = None
    instances = []
    if candidate:
        _, prefix, pattern, match_rate, consistency, matched, eligible, period_pairs = candidate
        slots, instances, aligned = _cycle_rows(timelines, sequences, prefix, pattern)
        deltas = [pair['intervalMs'] for pair in period_pairs]
        detected = {
            'pattern': pattern, 'cycleLengthCasts': len(pattern), 'openingPrefixCasts': prefix,
            'periodMs': {**_range(deltas), 'std': pstdev(deltas), 'count': len(deltas)},
            'matchRate': match_rate, 'periodConsistency': consistency,
            'pullsMatched': len(matched), 'pullsWithTwoCycles': len(eligible), 'totalPulls': len(sequences),
            'matchedPullIds': matched, 'slots': slots, 'periodEvidence': period_pairs,
        }
    else:
        aligned = defaultdict(list)
    for pull_id, sequence in encounter_sequences.items():
        for item in sequence:
            if candidate is None or not item['scheduled']:
                aligned[('ability', item['occurrenceIndex'], item['canonicalKey'])].append((pull_id, item))
    return {
        'totalPulls': len(sequences), 'detectedCycle': detected, 'cycleInstances': instances,
        'abilityIntervals': ability_intervals(encounter_sequences), 'alignedTimeline': _aligned_rows(aligned, durations),
    }
