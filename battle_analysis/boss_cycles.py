"""Reconstruct cast occurrences and compare their timing across cached pulls."""
from bisect import bisect_right
from collections import Counter, defaultdict
from itertools import groupby
from statistics import median, pstdev, quantiles

from .boss_discovery import matches_ability_source

DEFAULT_CAST_WINDOW_MS = 15000
DEFAULT_EFFECT_WINDOW_MS = 15000
DEFAULT_ACTIVITY_GAP_MS = 25000
MIN_CYCLE_MATCH = 0.8


def _event_order(event):
    order = {'begincast': 0, 'cast': 1, 'interrupt': 2}
    return event['offsetMs'], order.get(event['type'], 3), event['ref']


def _is_npc_interrupt(event):
    return (event['type'] == 'interrupt' and event.get('extraAbilityGameID') == event['spellId']
            and event.get('targetID') == event['ownerId'])


def _pending_cast(candidates, marker):
    # WCL can collapse simultaneous creatures into the same actor instance.
    # Prefer an exact marker pairing when the log distinguishes them.
    for cast in reversed(candidates):
        if marker is not None and cast['events'][0].get('ownerMarker') == marker:
            return cast
    return next((cast for cast in reversed(candidates)
                 if marker is None or cast['events'][0].get('ownerMarker') is None), None)


def _occurrences(events, mechanic, scheduled):
    """Pair begins with exact spell completions and interruptions on one actor instance."""
    occurrences, linked = [], set()
    anchor_ids = mechanic['anchorSpellIds']
    preferred = mechanic.get('anchorEventType', 'begincast')
    fallback = mechanic.get('fallbackEventType', 'cast')
    cast_window = mechanic.get('castWindowMs', DEFAULT_CAST_WINDOW_MS)
    effect_window = mechanic.get('effectWindowMs', DEFAULT_EFFECT_WINDOW_MS)
    pending = defaultdict(list)

    for event in events:
        kind, stamp, spell = event['type'], event['offsetMs'], event['spellId']
        if spell not in anchor_ids or kind not in {preferred, fallback, 'cast', 'interrupt'}:
            continue
        if kind == 'interrupt' and not _is_npc_interrupt(event):
            continue
        candidates = pending[spell]
        candidates[:] = [cast for cast in candidates if stamp - cast['offsetMs'] <= cast_window]
        previous = _pending_cast(candidates, event.get('ownerMarker')) if kind in {'cast', 'interrupt'} else None
        if previous is None and kind == 'cast' and event['sourceClass'] == 'boss' and len(candidates) == 1:
            # A raid marker can change mid-cast. The unique start on the same
            # boss actor and instance still corroborates the completion.
            previous = candidates[0]
        if previous is not None:
            previous['endOffsetMs'] = stamp
            previous['status'] = 'interrupted' if kind == 'interrupt' else 'completed'
            previous['events'].append({**event, 'interruptLinkBasis': 'actor_instance'} if kind == 'interrupt' else event)
            candidates.remove(previous)
        elif kind in {preferred, fallback}:
            status = {'begincast': 'unresolved', 'cast': 'cast_only'}.get(kind, 'event_only')
            current = {
                'canonicalKey': mechanic['canonicalKey'], 'canonicalName': mechanic['canonicalName'],
                'offsetMs': stamp, 'endOffsetMs': None if kind == 'begincast' else stamp,
                'sourceNpcGameId': event['sourceNpcGameId'], 'sourceId': event['ownerId'],
                'sourceInstance': event['ownerInstance'], 'sourceClass': event['sourceClass'],
                'anchorSpellId': spell, 'anchorEventType': kind, 'ref': event['ref'],
                'status': status, 'scheduled': scheduled, 'events': [event],
            }
            occurrences.append(current)
            if kind == 'begincast':
                candidates.append(current)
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


def segment_phases(occurrences, duration_ms, rules=None):
    """Use spell markers when configured, or the first scheduled cast of each boss."""
    rules = rules or {}
    first_casts = {}
    for cast in occurrences:
        npc = cast.get('sourceNpcGameId')
        if cast['scheduled'] and npc is not None:
            first_casts.setdefault(npc, cast)
    opening = set(rules.get('openingNpcIds', [])) & first_casts.keys()
    persistent = set(rules.get('persistentNpcIds', []))
    if not opening and first_casts:
        first_offset = next(iter(first_casts.values()))['offsetMs']
        opening = {npc for npc, cast in first_casts.items() if cast['offsetMs'] == first_offset}
    opening_cast = next((cast for npc, cast in first_casts.items() if npc in opening), None)

    starts = [(0, opening, opening_cast, rules.get('openingPhaseKey'))]
    if 'transitions' in rules:
        for rule in rules['transitions']:
            cast = next((cast for cast in occurrences if cast['canonicalKey'] == rule['ability']
                         and ('anchorSpellId' not in rule or cast['anchorSpellId'] == rule['anchorSpellId'])
                         and cast['offsetMs'] > starts[-1][0]), None)
            if cast is None:
                break
            active = ({cast['sourceNpcGameId']} if rule.get('activeFromSource')
                      else set(rule.get('activeNpcIds', starts[-1][1])))
            starts.append((cast['offsetMs'], active, cast, rule['phaseKey']))
    else:
        transitions = (cast for npc, cast in first_casts.items() if npc not in opening)
        for stamp, casts in groupby(transitions, key=lambda cast: cast['offsetMs']):
            newcomers = list(casts)
            active = {cast['sourceNpcGameId'] for cast in newcomers} | (starts[-1][1] & persistent)
            if stamp == starts[-1][0]:
                starts[-1] = stamp, active | starts[-1][1], starts[-1][2] or newcomers[0], None
            else:
                starts.append((stamp, active, newcomers[0], None))

    phases, previously_active = [], set()
    ends = [row[0] for row in starts[1:]] + [duration_ms]
    for index, ((stamp, active, cast, label), end) in enumerate(zip(starts, ends), 1):
        phases.append({
            'phaseIndex': index, 'startOffsetMs': stamp, 'endOffsetMs': end,
            'activeNpcGameIds': sorted(active), 'backgroundNpcGameIds': sorted(previously_active - active),
            'activationNpcGameId': cast['sourceNpcGameId'] if cast else None,
            'activationOffsetMs': cast['offsetMs'] if cast else None, 'activationRef': cast['ref'] if cast else None,
            'endReason': 'phase_transition' if index < len(starts) else 'pull_end',
        })
        if label:
            phases[-1]['phaseKey'] = label
        previously_active.update(active)
    return phases


def segment_combat(occurrences, duration_ms, rule):
    """Split on observed intermission markers and retain both boundary refs."""
    combat, intermissions = [], []
    start, start_ref = 0, None
    pending = None
    for cast in occurrences:
        key, stamp = cast['canonicalKey'], cast['offsetMs']
        if pending is not None and key in rule['resumeAbilities']:
            pending.update(endOffsetMs=stamp, durationMs=stamp - pending['startOffsetMs'], resumeRef=cast['ref'])
            start, start_ref = stamp, cast['ref']
            pending = None
        if pending is not None:
            cast['intermissionIndex'] = len(intermissions)
        elif key == rule['startAbility']:
            combat.append({'segmentIndex': len(combat) + 1, 'startOffsetMs': start, 'endOffsetMs': stamp,
                           'startRef': start_ref, 'endRef': cast['ref'], 'endReason': 'intermission'})
            pending = {'startOffsetMs': stamp, 'startRef': cast['ref'], 'endOffsetMs': None, 'resumeRef': None}
            intermissions.append(pending)
            if rule.get('includeStartInRotation'):
                cast['combatSegmentIndex'] = len(combat)
            else:
                cast['intermissionIndex'] = len(intermissions)
        else:
            cast['combatSegmentIndex'] = len(combat) + 1
    if pending is None:
        combat.append({'segmentIndex': len(combat) + 1, 'startOffsetMs': start, 'endOffsetMs': duration_ms,
                       'startRef': start_ref, 'endRef': None, 'endReason': 'pull_end'})
    return combat, intermissions


def _group_markers(casts, window_ms):
    groups = []
    for cast in casts:
        if not groups or cast['offsetMs'] - groups[-1][0]['offsetMs'] > window_ms:
            groups.append([])
        groups[-1].append(cast)
    return groups


def _wave_markers(occurrences, rules):
    first = {}
    for cast in occurrences:
        if cast['canonicalKey'] in rules['openingAbilities']:
            actor = cast['sourceId'], cast['sourceInstance']
            first.setdefault(actor, cast)
    groups = _group_markers(first.values(), rules['groupWithinMs'])
    starts = [group[0]['offsetMs'] for group in groups]
    counts = [Counter() for _ in groups]
    for cast in occurrences:
        index = bisect_right(starts, cast['offsetMs']) - 1
        if index >= 0 and cast['sourceClass'] == 'encounter_add':
            counts[index][cast['canonicalKey']] += 1
    return [{'waveIndex': i, 'startOffsetMs': group[0]['offsetMs'], 'startRef': group[0]['ref'],
             'firstCastMarkers': [_point(cast) for cast in group], 'addCastCounts': dict(count)}
            for i, (group, count) in enumerate(zip(groups, counts), 1)]


def _ability_bursts(occurrences, rules):
    return {
        key: [{'startOffsetMs': group[0]['offsetMs'], 'endOffsetMs': group[-1]['offsetMs'],
               'eventCount': len(group), 'refs': [cast['ref'] for cast in group]}
              for group in _group_markers((cast for cast in occurrences if cast['canonicalKey'] == key), window)]
        for key, window in rules.items()
    }


def _link_marked_interrupts(occurrences, unanchored, abilities):
    """Recover uniquely corroborated links when WCL changes the unit's actor ID."""
    unresolved = defaultdict(list)
    for cast in occurrences:
        marker = cast['events'][0].get('ownerMarker')
        if cast['status'] == 'unresolved' and marker is not None and cast['sourceNpcGameId'] is not None:
            unresolved[cast['sourceNpcGameId'], cast['anchorSpellId'], marker].append(cast)
    remaining = []
    for event in sorted(unanchored, key=_event_order):
        key = event['sourceNpcGameId'], event['spellId'], event.get('ownerMarker')
        if _is_npc_interrupt(event) and key in unresolved:
            stamp = event['offsetMs']
            window = abilities.get(event['canonicalKey'], {}).get('castWindowMs', DEFAULT_CAST_WINDOW_MS)
            matches = [cast for cast in unresolved[key]
                       if 0 <= stamp - cast['offsetMs'] <= window
                       and (cast['sourceId'], cast['sourceInstance']) != (event['ownerId'], event['ownerInstance'])]
            if len(matches) == 1:
                cast, = matches
                cast.update(endOffsetMs=stamp, status='interrupted')
                cast['events'].append({**event, 'interruptLinkBasis': 'npc_and_marker'})
                cast['events'].sort(key=_event_order)
                unresolved[key].remove(cast)
                continue
        remaining.append(event)
    return remaining


def reconstruct(sample, encounter):
    """Group explicit journal aliases, or equal spell names from the same NPC."""
    known = defaultdict(list)
    abilities = encounter.get('abilities', {})
    for key, ability in abilities.items():
        for spell in ability['spellIds']:
            known[spell].append({**ability, 'canonicalKey': key})
    ignored = set(encounter.get('cycleExcludedAbilities', []))
    grouped, mechanics = defaultdict(list), {}
    for event in sample.spell_events:
        spell = event['spellId']
        mechanic = next((ability for ability in known[spell] if matches_ability_source(event, ability)), None)
        if mechanic is None:
            name = sample.pull.names.get(spell, str(spell))
            npc = event['sourceNpcGameId']
            owner_key = npc if npc is not None else sample.npcs.get(event['ownerId'], {}).get('name', event['ownerId'])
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
        if mechanic.get('cyclePerturbation', False):
            for cast in casts:
                cast['cyclePerturbation'] = True
        if mechanic.get('intervalByActor', False):
            for cast in casts:
                cast['intervalByActor'] = True
        occurrences.extend(casts)
        unanchored.extend(effects)

    unanchored = _link_marked_interrupts(occurrences, unanchored, abilities)
    occurrences.sort(key=lambda item: (item['offsetMs'], item['canonicalKey'], item['ref']))
    indices = Counter()
    for item in occurrences:
        key = item['canonicalKey']
        indices[key] += 1
        item['occurrenceIndex'] = indices[key]

    pull = sample.pull
    gap = encounter.get('activityGapMs', DEFAULT_ACTIVITY_GAP_MS)
    phases = segment_phases(occurrences, pull.duration, encounter.get('phaseRules'))
    starts = [phase['startOffsetMs'] for phase in phases]
    for cast in occurrences:
        phase = phases[bisect_right(starts, cast['offsetMs']) - 1]
        background = cast['sourceClass'] == 'boss' and cast['sourceNpcGameId'] in phase['backgroundNpcGameIds']
        cast.update(phaseIndex=phase['phaseIndex'], phaseOffsetMs=cast['offsetMs'] - phase['startOffsetMs'],
                    phaseRole='background' if background else cast['sourceClass'])
    timeline = {
        'pullId': sample.pull_id, 'rawDir': sample.raw_dir, 'reportCode': pull.meta['code'],
        'fightId': pull.fight['id'], 'dungeonPullId': pull.pull['id'],
        'startTime': pull.start, 'endTime': pull.end, 'durationMs': pull.duration,
        'kill': pull.pull['kill'], 'keystoneLevel': pull.fight.get('keystoneLevel'),
        'npcs': list(sample.npcs.values()), 'supplementaryDirs': sample.supplementary,
        'phases': phases,
        'occurrences': occurrences, 'unanchoredEvents': unanchored,
        'activityGapMs': gap, 'activeNpcSegments': _active_segments(sample.activity, gap),
    }
    if segment_rule := encounter.get('intermissionRules'):
        timeline['combatSegments'], timeline['intermissions'] = segment_combat(occurrences, pull.duration, segment_rule)
    if wave_rules := encounter.get('waveRules'):
        timeline['waves'] = _wave_markers(occurrences, wave_rules)
    if burst_rules := encounter.get('burstRules'):
        timeline['abilityBursts'] = _ability_bursts(occurrences, burst_rules)
    if encounter.get('healingTargetNpcIds'):
        timeline['healthProgression'] = sample.health_snapshots
    if encounter.get('analyzeBossesSeparately'):
        timeline['analyzeBossesSeparately'] = True
        if continuous := encounter.get('phaseRules', {}).get('persistentNpcIds'):
            timeline['continuousBossNpcIds'] = continuous
    timeline['interruptSummary'] = summarize_interrupts([timeline])
    return timeline


def summarize_interrupts(timelines):
    """Count observed enemy-cast interrupts and retain evidence for the links."""
    by_spell = {}

    def count(event, cast_ref=None):
        spell = event['spellId']
        row = by_spell.setdefault(spell, {
            'spellId': spell, 'observedCount': 0, 'linkedCount': 0, 'unlinkedCount': 0, 'sampleEvidence': [],
        })
        row['observedCount'] += 1
        row['linkedCount' if cast_ref is not None else 'unlinkedCount'] += 1
        if len(row['sampleEvidence']) < 3:
            row['sampleEvidence'].append({'interruptRef': event['ref'], 'castRef': cast_ref,
                                          'linkBasis': event.get('interruptLinkBasis')})

    for timeline in timelines:
        for cast in timeline['occurrences']:
            for event in cast['events']:
                if _is_npc_interrupt(event):
                    count(event, cast['ref'])
        for event in timeline['unanchoredEvents']:
            if _is_npc_interrupt(event):
                count(event)
    return {**{key: sum(row[key] for row in by_spell.values())
               for key in ('observedCount', 'linkedCount', 'unlinkedCount')},
            'bySpell': [by_spell[spell] for spell in sorted(by_spell)]}


def _range(values):
    return {'median': median(values), 'min': min(values), 'max': max(values)} if values else None


def _point(item):
    """Evidence point: ``offsetMs`` is always pull-relative; a phase or combat-segment view adds its own offset."""
    point = {key: item[key] for key in ('canonicalKey', 'canonicalName') if key in item}
    if 'pullOffsetMs' in item:
        point['offsetMs'] = item['pullOffsetMs']
        point[item['viewOffsetKey']] = item['offsetMs']
    elif 'offsetMs' in item:
        point['offsetMs'] = item['offsetMs']
    point.update((key, item[key]) for key in ('ref', 'occurrenceIndex') if key in item)
    return point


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
        within_window = defaultdict(list)
        for pull_id, item in records:
            by_pull[pull_id].append(item)
            actor = (item['sourceId'], item['sourceInstance']) if item.get('intervalByActor') else None
            window = pull_id, item.get('combatSegmentIndex'), item.get('intermissionIndex'), actor
            within_window[window].append(item)
        opening = _range([items[0]['offsetMs'] for items in by_pull.values()])
        intervals = [_delta(window[0], left, right)
                     for window, items in within_window.items() for left, right in zip(items, items[1:])]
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
    if best is None:
        return None
    _, prefix, pattern, _, _, matched, _, _ = best
    # A longer token pattern can average out timing jitter. If the shorter
    # repeat itself passes the timing thresholds on those pulls, use it.
    for width in range(2, len(pattern)):
        if len(pattern) % width or pattern != pattern[:width] * (len(pattern) // width):
            continue
        shorter = _candidate(sequences, width, prefix)
        if shorter is not None and shorter[2] == pattern[:width] and set(matched).issubset(shorter[5]):
            return shorter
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
                if timeline.get('endReason') == 'phase_transition':
                    status = 'phase_truncated'
                elif timeline.get('endReason') == 'intermission':
                    status = 'intermission_truncated'
                else:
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


def _fit_cycle(timelines, sequences):
    candidate = _best_candidate(sequences)
    if candidate is None:
        return None, [], defaultdict(list)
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
    return detected, instances, aligned


def _perturbations(encounter_sequences, sequences, detected):
    """Compare same-slot repeats crossing a conditional cast with other repeats."""
    events = {pull_id: [cast for cast in casts if cast.get('cyclePerturbation')]
              for pull_id, casts in encounter_sequences.items()}
    if not any(events.values()):
        return []
    usual, affected = defaultdict(list), defaultdict(list)
    if detected:
        pattern, prefix = detected['pattern'], detected['openingPrefixCasts']
        width = len(pattern)
        for pull_id, sequence in sequences.items():
            tail = sequence[prefix:]
            for index, (left, right) in enumerate(zip(tail, tail[width:])):
                slot = index % width
                if left['canonicalKey'] != pattern[slot] or right['canonicalKey'] != pattern[slot]:
                    continue
                interval = _delta(pull_id, left, right)
                between = [event for event in events[pull_id] if left['offsetMs'] < event['offsetMs'] < right['offsetMs']]
                if between:
                    for event in between:
                        affected[event['ref']].append((slot, interval))
                else:
                    usual[slot].append(interval['intervalMs'])

    typical = {slot: median(intervals) for slot, intervals in usual.items()}
    result = []
    for pull_id, casts in events.items():
        for cast in casts:
            evidence = [
                {**interval, 'slotIndex': slot, 'usualIntervalMs': typical[slot],
                 'driftMs': interval['intervalMs'] - typical[slot]}
                for slot, interval in affected[cast['ref']] if slot in typical
            ]
            result.append({'pullId': pull_id, **_point(cast),
                           'driftMs': _range([pair['driftMs'] for pair in evidence]), 'intervalEvidence': evidence})
    return result


def _analyze_sequences(timelines, encounter_sequences, *, scheduled_intervals_only=False, fit=True):
    sequences = {pull_id: [cast for cast in casts if cast['scheduled']]
                 for pull_id, casts in encounter_sequences.items()}
    durations = {timeline['pullId']: timeline['durationMs'] for timeline in timelines}
    detected, instances, aligned = _fit_cycle(timelines, sequences) if fit else (None, [], defaultdict(list))
    for pull_id, sequence in encounter_sequences.items():
        for item in sequence:
            if detected is None or not item['scheduled']:
                aligned[('ability', item['occurrenceIndex'], item['canonicalKey'])].append((pull_id, item))
    return {
        'totalPulls': len(sequences), 'detectedCycle': detected, 'cycleInstances': instances,
        'abilityIntervals': ability_intervals(sequences if scheduled_intervals_only else encounter_sequences),
        'alignedTimeline': _aligned_rows(aligned, durations),
        'perturbations': _perturbations(encounter_sequences, sequences, detected),
    }


def _encounter_casts(timeline):
    return [cast for cast in timeline['occurrences'] if cast['sourceClass'] in {'boss', 'encounter_add'}]


def _phase_views(timelines):
    views = defaultdict(list)
    for timeline in timelines:
        occurrences = defaultdict(list)
        for cast in _encounter_casts(timeline):
            occurrences[cast['phaseIndex']].append(cast)
        for phase in timeline['phases']:
            indices = Counter()
            casts = []
            for cast in occurrences[phase['phaseIndex']]:
                key = cast['canonicalKey']
                indices[key] += 1
                casts.append({**cast, 'occurrenceIndex': indices[key],
                              'pullOffsetMs': cast['offsetMs'], 'offsetMs': cast['phaseOffsetMs'],
                              'viewOffsetKey': 'phaseOffsetMs'})
            signature = phase.get('phaseKey'), tuple(phase['activeNpcGameIds'])
            views[signature].append({
                'pullId': timeline['pullId'], 'kill': timeline['kill'], 'occurrences': casts,
                'durationMs': phase['endOffsetMs'] - phase['startOffsetMs'],
                **phase,
            })
            if timeline.get('analyzeBossesSeparately'):
                views[signature][-1]['analyzeBossesSeparately'] = True
            if 'combatSegments' in timeline:
                views[signature][-1]['hasCombatSegments'] = True
    return sorted(views.values(), key=lambda group: (min(view['phaseIndex'] for view in group),
                                                      group[0]['activeNpcGameIds']))


def _background_cycle(timelines, sequences):
    # A background loop can start on different slots after the phase changes.
    # Align to a common observed opener while retaining all casts for intervals.
    scheduled = {pull_id: [cast for cast in sequence if cast['scheduled']]
                 for pull_id, sequence in sequences.items()}
    openers = Counter(sequence[0]['canonicalKey'] for sequence in scheduled.values() if sequence)
    if not openers:
        return None
    first = openers.most_common(1)[0][0]
    aligned = {
        pull_id: sequence[next((i for i, cast in enumerate(sequence) if cast['canonicalKey'] == first), len(sequence)):]
        for pull_id, sequence in scheduled.items()
    }
    detected, _, _ = _fit_cycle(timelines, aligned)
    return detected


def _analyze_phase(timelines):
    active, background = {}, {}
    for timeline in timelines:
        pull_id = timeline['pullId']
        active[pull_id] = [cast for cast in timeline['occurrences'] if cast['phaseRole'] != 'background']
        background[pull_id] = [cast for cast in timeline['occurrences'] if cast['phaseRole'] == 'background']
    result = _analyze_sequences(timelines, active, scheduled_intervals_only=True,
                                fit=not any(timeline.get('hasCombatSegments') for timeline in timelines))
    # Keep active boss cadence distinct from conditional boss and add casts.
    result['supportAbilityIntervals'] = ability_intervals({
        pull_id: [cast for cast in sequence if not cast['scheduled']] for pull_id, sequence in active.items()
    })
    evidence_keys = ('pullId', 'phaseIndex', 'startOffsetMs', 'endOffsetMs', 'activationNpcGameId',
                     'activationOffsetMs', 'activationRef', 'backgroundNpcGameIds', 'endReason')
    phase_key = timelines[0].get('phaseKey')
    if phase_key:
        result['phaseKey'] = phase_key
    if any(timeline.get('analyzeBossesSeparately') for timeline in timelines):
        result['byBoss'] = _analyze_bosses(timelines, active)
    return {
        'activeNpcGameIds': timelines[0]['activeNpcGameIds'],
        'startOffsetMs': _range([timeline['startOffsetMs'] for timeline in timelines]),
        'phaseEvidence': [{key: timeline[key] for key in evidence_keys} for timeline in timelines],
        **result,
        'backgroundAbilityIntervals': ability_intervals(background),
        'backgroundCycle': _background_cycle(timelines, background),
    }


def _analyze_bosses(timelines, sequences, npc_filter=None):
    npc_ids = {cast['sourceNpcGameId'] for casts in sequences.values()
               for cast in casts if cast['sourceClass'] == 'boss' and cast['sourceNpcGameId'] is not None}
    if npc_filter is not None:
        npc_ids &= npc_filter
    return [
        {'npcGameId': npc, **_analyze_sequences(timelines, {
            pull_id: [cast for cast in casts if cast['sourceClass'] == 'boss' and cast['sourceNpcGameId'] == npc]
            for pull_id, casts in sequences.items()
        })}
        for npc in sorted(npc_ids)
    ]


def _combat_views(timelines):
    groups = defaultdict(list)
    for timeline in timelines:
        sequences = defaultdict(list)
        for cast in _encounter_casts(timeline):
            if 'combatSegmentIndex' in cast:
                sequences[cast['combatSegmentIndex']].append(cast)
        for segment in timeline.get('combatSegments', ()):
            index, start = segment['segmentIndex'], segment['startOffsetMs']
            indices = Counter()
            casts = []
            for cast in sequences[index]:
                key = cast['canonicalKey']
                indices[key] += 1
                casts.append({**cast, 'occurrenceIndex': indices[key], 'pullOffsetMs': cast['offsetMs'],
                              'offsetMs': cast['offsetMs'] - start, 'viewOffsetKey': 'segmentOffsetMs'})
            groups[index].append({**segment, 'pullId': timeline['pullId'], 'kill': timeline['kill'],
                                  'durationMs': segment['endOffsetMs'] - start, 'occurrences': casts})
    return groups


def _reset_rotation(views):
    """Detect a repeated cast template when the boundary cast ends each full rotation."""
    full = [(view, [cast for cast in view['occurrences'] if cast['scheduled']]) for view in views
            if view['endReason'] == 'intermission']
    # A reset can occur at arbitrary positions in a fixed cadence. Only fit a
    # full rotation when that boundary was itself part of the scheduled casts.
    sequences = [tuple(_tokens(casts)) for view, casts in full if casts and casts[-1]['ref'] == view['endRef']]
    if len(sequences) < 2:
        return None
    pattern, count = Counter(sequences).most_common(1)[0]
    if len(set(pattern)) < 2 or count < 2 or count / len(full) < MIN_CYCLE_MATCH:
        return None

    slots = defaultdict(list)
    matches = []
    for view in views:
        casts = [cast for cast in view['occurrences'] if cast['scheduled']]
        tokens = tuple(_tokens(casts))
        if not tokens or tokens != pattern[:len(tokens)]:
            continue
        complete = tokens == pattern and view['endReason'] == 'intermission'
        if not complete and view['endReason'] != 'pull_end':
            continue
        matches.append({'pullId': view['pullId'], 'segmentIndex': view['segmentIndex'],
                        'status': 'complete' if complete else 'pull_end',
                        'startRef': casts[0]['ref'], 'endRef': casts[-1]['ref']})
        for index, cast in enumerate(casts):
            slots[index].append(_delta(view['pullId'], casts[0], cast))

    names = {cast['canonicalKey']: cast['canonicalName'] for _, casts in full for cast in casts}
    offsets = [{
        'slotIndex': index, 'abilityKey': key, 'abilityName': names[key],
        'offsetInCycleMs': _range([pair['intervalMs'] for pair in slots[index]]),
        'supportCount': len(slots[index]), 'sampleEvidence': slots[index][:3],
    } for index, key in enumerate(pattern)]
    return {'pattern': list(pattern), 'completedSegments': count, 'totalIntermissionBoundaries': len(full),
            'slots': offsets, 'matches': matches}


def analyze(timelines):
    """Fit scheduled casts within phases and retain a single-phase summary."""
    phases = [_analyze_phase(group) for group in _phase_views(timelines)] if all(
        'phases' in timeline for timeline in timelines) else []
    single_phase = all(len(timeline.get('phases', ())) <= 1 for timeline in timelines)
    combat = _combat_views(timelines)
    result = _analyze_sequences(timelines, {timeline['pullId']: _encounter_casts(timeline) if single_phase else []
                                           for timeline in timelines}, fit=not combat)
    if combat:
        result['combatSegments'] = [
            {'segmentIndex': index, **_analyze_sequences(views, {view['pullId']: view['occurrences'] for view in views},
                                                        scheduled_intervals_only=True)}
            for index, views in sorted(combat.items())
        ]
        result['resetRotation'] = _reset_rotation([view for views in combat.values() for view in views])
    continuous = {npc for timeline in timelines for npc in timeline.get('continuousBossNpcIds', ())}
    if continuous and any(timeline.get('analyzeBossesSeparately') for timeline in timelines):
        result['byBoss'] = _analyze_bosses(timelines, {timeline['pullId']: _encounter_casts(timeline)
                                                      for timeline in timelines}, continuous)
    return {**result, 'phases': phases}
