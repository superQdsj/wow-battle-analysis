"""Compare observed, ordered cooldown sequences without synthesizing a sequence."""
from collections import Counter, defaultdict
from itertools import combinations
from statistics import mean, median, quantiles

SIMILARITY = 0.65
SENSITIVITY = (0.55, 0.75)
ANCHOR_TOLERANCE_MS = 5000
CLOCK_TOLERANCE_MS = 12000
RESPONSE_BEFORE_MS = 6000
RESPONSE_AFTER_MS = 4000
OPENING_MS = 45000
BURST_MS = 15000
DURATION_BAND_MS = 45000
PULL_SLOT_MS = 15000


def group_members(observations):
    """Connect observations sharing a focal player or three of five ranked players."""
    parents = list(range(len(observations)))

    def root(index):
        while index != parents[index]:
            index = parents[index]
        return index

    for i, j in combinations(range(len(observations)), 2):
        left, right = observations[i], observations[j]
        if left['playerId'] == right['playerId'] or len(left['roster'] & right['roster']) >= 3:
            parents[root(j)] = root(i)
    return [root(i) for i in range(len(observations))]


def matching_action(left, right, clock_ms, anchor_ms):
    if left['skillKey'] != right['skillKey']:
        return False
    anchor = left.get('anchor')
    if anchor is None and right.get('anchor') is None:
        return abs(left.get('comparisonOffsetMs', left['offsetMs'])
                   - right.get('comparisonOffsetMs', right['offsetMs'])) <= clock_ms
    return (anchor is not None and anchor == right.get('anchor')
            and abs(left['anchorDeltaMs'] - right['anchorDeltaMs']) <= anchor_ms)


def sequence_similarity(left, right, *, clock_ms=CLOCK_TOLERANCE_MS, anchor_ms=ANCHOR_TOLERANCE_MS):
    """Sørensen similarity using the longest ordered, time-compatible subsequence."""
    if not left or not right:
        return 0.0
    previous = [0] * (len(right) + 1)
    for action in left:
        row = [0]
        for index, candidate in enumerate(right, 1):
            if matching_action(action, candidate, clock_ms, anchor_ms):
                row.append(previous[index - 1] + 1)
            else:
                row.append(max(row[-1], previous[index]))
        previous = row
    return 2 * previous[-1] / (len(left) + len(right))


def fit_clusters(indices, similarities, threshold):
    """Greedy threshold partition with a complete-link constraint on every merge."""
    members = {index: (index,) for index in indices}
    owner = {index: index for index in indices}
    scores = sorted(((-similarities[i][j], i, j) for i, j in combinations(indices, 2)
                     if similarities[i][j] >= threshold))
    for _, i, j in scores:
        a, b = owner[i], owner[j]
        if a == b or any(similarities[x][y] < threshold for x in members[a] for y in members[b]):
            continue
        for moved in members[b]:
            owner[moved] = a
        members[a] = tuple(sorted(members[a] + members.pop(b)))
    return list(members.values())


def ratio(n, d):
    return round(n/d, 4) if d else None


def group_shares(indices, groups, totals):
    hits = Counter(groups[index] for index in indices)
    return [hits[group]/total for group, total in sorted(totals.items())]


def mean_or_none(values):
    return round(mean(values), 4) if values else None


def support(cluster, eligible, groups, rows, similarities):
    totals = Counter(groups[index] for index in eligible)
    shares = group_shares(cluster, groups, totals)
    group_count = len({groups[index] for index in cluster})
    leave_one_out = [(sum(shares) - value)/(len(shares) - 1) for value in shares] if len(shares) > 1 else []
    medoid = max(cluster, key=lambda index: (sum(similarities[index][other] for other in cluster), -index))
    signature = [(row['skillKey'], row.get('anchor')) for row in rows[medoid]['actions']]
    exact_in_cohort = [index for index in eligible
                       if [(row['skillKey'], row.get('anchor')) for row in rows[index]['actions']] == signature]
    exact_count = len(set(exact_in_cohort).intersection(cluster))
    timing = timing_range([rows[index]['actions'][0]['offsetMs'] for index in cluster])
    levels = sorted({rows[i]['level'] for i in eligible})
    by_level = [{'level': level, 'members': sum(rows[i]['level'] == level for i in cluster),
                 'eligible': sum(rows[i]['level'] == level for i in eligible)} for level in levels]
    return {'memberCount': len(cluster), 'runShare': ratio(len(cluster), len(eligible)), 'groupCount': group_count,
            'groupWeightedShare': mean_or_none(shares),
            'fixedPatternLeaveGroupOutRange': [round(min(leave_one_out), 4), round(max(leave_one_out), 4)]
            if leave_one_out else None,
            'exactKeyAndAnchorMembers': exact_count, 'sameOrderedSequenceInCohort': len(exact_in_cohort),
            'firstCastOffsetMs': timing, 'supportByLevel': by_level,
            'representative': rows[medoid]['id'], 'actions': rows[medoid]['actions'],
            'members': [rows[index]['id'] for index in cluster]}


def held_out_match(eligible, active, groups, similarities, threshold):
    """Retest an unseen group using only patterns seen across two training groups."""
    result = []
    for group in sorted({groups[i] for i in eligible}):
        training = [i for i in active if groups[i] != group]
        test = [i for i in eligible if groups[i] == group]
        clusters = [cluster for cluster in fit_clusters(training, similarities, threshold)
                    if len({groups[i] for i in cluster}) >= 2]
        totals = Counter(groups[i] for i in eligible if groups[i] != group)
        clusters.sort(key=lambda cluster: (-sum(group_shares(cluster, groups, totals)), -len(cluster), cluster))
        matches = [next((rank for rank, cluster in enumerate(clusters)
                         if all(similarities[i][j] >= threshold for j in cluster)), None) for i in test]
        result.append({'group': group, 'matched': sum(rank is not None for rank in matches),
                       'matchedTrainingLeader': matches.count(0), 'observations': len(test)})
    n = sum(row['matched'] for row in result)
    d = sum(row['observations'] for row in result)
    return {'matched': n, 'eligible': d, 'observedShare': ratio(n, d),
            'groupWeightedShare': mean_or_none([row['matched']/row['observations'] for row in result]),
            'groupWeightedTrainingLeaderShare': mean_or_none(
                [row['matchedTrainingLeader']/row['observations'] for row in result]),
            'groups': result}


def action_slot(action):
    if action.get('anchor'):
        return action['anchor']
    start = action['offsetMs']//PULL_SLOT_MS * PULL_SLOT_MS
    return f'pull:{start}'


def timing_range(offsets):
    quartiles = quantiles(offsets, n=4, method='inclusive') if len(offsets) > 1 else None
    return {'min': min(offsets), 'median': median(offsets), 'max': max(offsets),
            'iqr': [quartiles[0], quartiles[2]] if quartiles else None}


def slots(rows, eligible, groups):
    """Count observed uses per comparable opportunity and test the joint majority."""
    opportunities, used = defaultdict(set), defaultdict(dict)
    for i in eligible:
        row = rows[i]
        limit = row['durationMs']
        for start in range(0, limit - PULL_SLOT_MS + 1, PULL_SLOT_MS):
            opportunities[f'pull:{start}'].add(i)
        for anchor in row['anchors']:
            if RESPONSE_BEFORE_MS <= anchor['offsetMs'] <= limit - RESPONSE_AFTER_MS:
                opportunities[anchor['id']].add(i)
        for action in row['actions']:
            slot = action_slot(action)
            if i in opportunities[slot]:
                key = slot, action['skillKey']
                delta = action['anchorDeltaMs'] if action.get('anchor') else action['offsetMs'] - int(slot[5:])
                if i not in used[key] or abs(delta) < abs(used[key][i]['deltaMs']):
                    used[key][i] = {'sampleId': row['id'], 'ref': action['ref'], 'deltaMs': delta}
    out = []
    joint = []
    for (slot, skill), hits in used.items():
        denominator = opportunities[slot]
        totals = Counter(groups[i] for i in denominator)
        weighted = mean(group_shares(hits, groups, totals))
        majority = weighted > 0.5 and len(totals) >= 5
        if majority:
            joint.append((slot, skill))
        out.append({'slot': slot, 'skillKey': skill, 'observed': len(hits), 'eligible': len(denominator),
                    'eligibleGroups': len(totals), 'groupWeightedShare': round(weighted, 4),
                    'timingWithinSlotMs': timing_range([event['deltaMs'] for event in hits.values()]),
                    'example': next(iter(hits.values())), 'isSlotMajority': majority})
    sample_order = lambda item: (-item['eligible'], -item['groupWeightedShare'], item['slot'], item['skillKey'])
    intersection = set.intersection(*(opportunities[slot] for slot, _ in joint)) if joint else set()
    joint_hits = set.intersection(*(set(used[key]) for key in joint)) if joint else set()
    return {'rows': sorted(out, key=sample_order),
            'jointOfSlotMajorities': {'slotCount': len(joint), 'eligible': len(intersection),
                                      'observed': len(joint_hits), 'share': ratio(len(joint_hits), len(intersection))}}


def similarity_matrix(rows, active, clock_ms, anchor_ms):
    similarities = [[0.0] * len(rows) for _ in rows]
    for i in active:
        similarities[i][i] = 1.0
    for i, j in combinations(active, 2):
        similarities[i][j] = similarities[j][i] = sequence_similarity(
            rows[i]['actions'], rows[j]['actions'], clock_ms=clock_ms, anchor_ms=anchor_ms)
    return similarities


def profile(rows, groups, *, clock_ms=CLOCK_TOLERANCE_MS, min_actions=1):
    # With no player casts in scope the opportunity to observe that player is unknown.
    eligible = [i for i, row in enumerate(rows) if row['observed']]
    active = [i for i in eligible if len(rows[i]['actions']) >= min_actions]
    similarities = similarity_matrix(rows, active, clock_ms, ANCHOR_TOLERANCE_MS)
    clusters = fit_clusters(active, similarities, SIMILARITY)
    patterns = [support(cluster, eligible, groups, rows, similarities) for cluster in clusters]
    patterns.sort(key=lambda row: (-row['groupWeightedShare'], -row['memberCount'], row['representative']))
    totals = Counter(groups[i] for i in eligible)
    sensitivity = []
    top_indices = next((set(cluster) for cluster in clusters
                        if patterns and rows[cluster[0]]['id'] in patterns[0]['members']), set())
    def leading_at(matrix, threshold):
        candidate_patterns = fit_clusters(active, matrix, threshold)
        top = max(candidate_patterns, key=lambda cluster: (mean(group_shares(cluster, groups, totals)),
                                                            len(cluster), -cluster[0]), default=())
        return {'topGroupWeightedShare': mean_or_none(group_shares(top, groups, totals)),
                'topMemberJaccard': ratio(len(top_indices.intersection(top)), len(top_indices.union(top)))}

    for threshold in SENSITIVITY:
        sensitivity.append({'minimumSimilarity': threshold, **leading_at(similarities, threshold)})
    strict_clock = clock_ms//2
    strict_anchor = ANCHOR_TOLERANCE_MS//2
    strict = similarity_matrix(rows, active, strict_clock, strict_anchor)
    timing = {'clockToleranceMs': strict_clock, 'anchorToleranceMs': strict_anchor, **leading_at(strict, SIMILARITY)}
    validation = held_out_match(eligible, active, groups, similarities, SIMILARITY)
    lead = patterns[0] if patterns else None
    majority = bool(lead and len(totals) >= 8 and lead['fixedPatternLeaveGroupOutRange'][0] > 0.5
                    and validation['groupWeightedTrainingLeaderShare'] > 0.5 and all(
                        row['topGroupWeightedShare'] > 0.5 and row['topMemberJaccard'] is not None
                        and row['topMemberJaccard'] >= 0.65 for row in [*sensitivity, timing]))
    return {'sampleCount': len(rows), 'eligibleCount': len(eligible), 'emptyModelCount': sum(not rows[i]['actions'] for i in eligible),
            'belowActionThresholdCount': len(eligible) - len(active), 'minimumActions': min_actions,
            'groupCount': len(totals), 'minSimilarity': SIMILARITY, 'patterns': patterns,
            'clockToleranceMs': clock_ms, 'anchorToleranceMs': ANCHOR_TOLERANCE_MS,
            'hasRobustMajorityPattern': majority,
            'thresholdSensitivity': sensitivity, 'timingSensitivity': timing, 'heldOutValidation': validation, 'slotStats': slots(rows, eligible, groups)}


def prefix_view(row, limit, category=None):
    actions = []
    for action in row['actions']:
        if action['offsetMs'] >= limit or (category and action['category'] != category):
            continue
        # Mechanics beyond the fixed prefix provide no response anchor in this view.
        if action.get('anchor') and action['anchorOffsetMs'] >= limit:
            action = {**action, 'anchor': None, 'anchorDeltaMs': None, 'anchorOffsetMs': None}
        actions.append(action)
    return {**row, 'durationMs': limit, 'actions': actions,
            'observed': row['firstCastMs'] is not None and row['firstCastMs'] < limit}


def first_action_relative(row):
    actions = row['actions']
    if not actions:
        return row
    start = actions[0]['offsetMs']
    return {**row, 'actions': [{**action, 'comparisonOffsetMs': action['offsetMs'] - start} for action in actions]}


def build_profiles(observations, *, has_offense=False):
    groups = group_members(observations)
    opening, bursts = [], []
    durations = defaultdict(list)
    for row, group in zip(observations, groups):
        duration = row['durationMs']
        durations[duration//DURATION_BAND_MS * DURATION_BAND_MS].append((row, group))
        if duration >= OPENING_MS:
            opening.append((prefix_view(row, OPENING_MS), group))
        if has_offense and duration >= BURST_MS:
            bursts.append((prefix_view(row, BURST_MS, 'offensive'), group))
    relative = [(first_action_relative(row), group) for row, group in bursts]
    views = [('opening', 0, OPENING_MS, opening, CLOCK_TOLERANCE_MS, 1),
             ('opening_burst', 0, BURST_MS, bursts, 6000, 1),
             ('opening_burst_relative', 0, BURST_MS, relative, 3500, 2)] + [
        ('whole_pull', start, start + DURATION_BAND_MS, entries, CLOCK_TOLERANCE_MS, 1)
        for start, entries in sorted(durations.items())]
    return [{'scope': scope, 'startMs': start, 'endMsExclusive': end,
             **profile([row for row, _ in data], [group for _, group in data], clock_ms=clock, min_actions=minimum)}
            for scope, start, end, data, clock, minimum in views if data]
