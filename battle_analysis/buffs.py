"""Buff intervals reconstructed from WCL aura events, with explicit observation boundaries.

An interval is a dict ``{sourceID, targetID, abilityID, start, end, events}``:

- ``start`` is the ``applybuff`` timestamp, or ``None`` when the aura was already
  active before the first observed event (left-censored: the log starts at the
  pull, or the first event is a refresh, stack change or removal).
- ``end`` is the ``removebuff`` timestamp, or ``None`` when no removal was
  observed before the stream ends (right-censored: the aura outlived the pull,
  or the pull ended while it was active).
- ``events`` are the raw events with their ``ref``; every boundary is traceable.

``boundaries`` names these states; ``covers`` classifies one damage event
against an interval; ``active_spans`` turns intervals into closed (start, end)
pairs under an explicit policy for censored boundaries. No function here knows
any class, spec, boss or spell: callers pass the IDs.
"""

AURA_EVENTS = frozenset({'applybuff', 'refreshbuff', 'removebuff'})
STACK_EVENTS = frozenset({'applybuffstack', 'removebuffstack'})
DEFAULT_KEY = ('sourceID', 'targetID', 'abilityGameID')

# Interval boundary states (see ``boundaries``).
APPLIED = 'applied'                      # applybuff observed
ACTIVE_BEFORE_OBSERVATION = 'active_before_observation'
REMOVED = 'removed'                      # removebuff observed
NO_REMOVAL_OBSERVED = 'no_removal_observed'
# Coverage states returned by ``covers``.
OUTSIDE = 'outside'
UNKNOWN = 'unknown'
NOT_CONFIRMED = frozenset({OUTSIDE, UNKNOWN})
DEATH_STRIP_BOUNDARY_MS = 10
DEATH_STRIP_EVIDENCE = 'snapshot_and_death_strip_boundary'


def buff_intervals(events, stack_auras=frozenset(), *, key=DEFAULT_KEY):
    """Group aura events into intervals, one open interval per ``key``.

    Contract and limits:
    - ``events`` must be in non-decreasing ``timestamp`` order (equal timestamps
      preserve input order, e.g. ``removebuff`` before ``applybuff`` at the same
      millisecond). Out-of-order timestamps raise ``ValueError``.
    - Stack changes count only for ``stack_auras``.
    - ``key`` defaults to ``('sourceID', 'targetID', 'abilityGameID')``, tracking
      overlapping instances from different sources independently so one source's
      ``removebuff`` does not close another source's active Buff.
    - Passing ``key=('targetID', 'abilityGameID')`` merges sources into a single
      open slot: if two sources overlap, the first ``removebuff`` closes the
      merged interval and the second becomes a removal-only left-censored
      interval (which ``active_spans`` drops). Prefer ``DEFAULT_KEY`` unless
      apply/remove events for the same Buff carry inconsistent ``sourceID``s.
    - Output order is creation order, i.e. chronological.
    """
    current = {}
    intervals = []
    last_ts = None
    for event in events:
        ts = event['timestamp']
        if last_ts is not None and ts < last_ts:
            raise ValueError(f'buff_intervals requires chronologically ordered events ({ts} < {last_ts})')
        last_ts = ts
        ident = tuple(event[name] for name in key)
        kind = event['type']
        ability = event['abilityGameID']
        stack_change = kind in STACK_EVENTS and ability in stack_auras
        if kind not in AURA_EVENTS and not stack_change:
            continue
        interval = current.get(ident)
        if interval is None:
            # With a key that merges sources, sourceID is the first observed source (may be absent).
            interval = {'sourceID': event.get('sourceID'), 'targetID': event['targetID'], 'abilityID': ability,
                        'start': ts if kind == 'applybuff' else None,
                        'end': None, 'events': []}
            intervals.append(interval)
            current[ident] = interval
        interval['events'].append(event)
        if kind == 'removebuff':
            interval['end'] = ts
            del current[ident]
    return intervals


def boundaries(interval):
    """Name the observation state of both ends of an interval."""
    return {'start': APPLIED if interval['start'] is not None else ACTIVE_BEFORE_OBSERVATION,
            'end': REMOVED if interval['end'] is not None else NO_REMOVAL_OBSERVED}


def snapshot_names(hit, ability):
    """True when the damage event's own buff snapshot lists ``ability``."""
    return str(ability) in hit.get('buffs', '').split('.')


def covers(interval, hit):
    """Classify a damage event against an interval.

    ``outside``: the event is before the start or after the end.
    ``snapshot_and_interval`` / ``snapshot_only``: the event's buff snapshot lists
    the aura, inside an interval with a known or an unknown start.
    ``interval``: strictly inside a known interval, no snapshot.
    ``unknown``: unknown start without snapshot, or exactly on a boundary.
    """
    when = hit['timestamp']
    start, end = interval['start'], interval['end']
    if (start is not None and when < start) or (end is not None and when > end):
        return OUTSIDE
    if snapshot_names(hit, interval['abilityID']):
        return 'snapshot_and_interval' if start is not None else 'snapshot_only'
    if start is None or when in (start, end):
        return UNKNOWN
    return 'interval'


def snapshot_after_removal(interval, hit, grace_ms):
    """The event lists the aura in its snapshot but lands up to ``grace_ms`` after the removal.

    WCL can order a removal (e.g. auras stripped on death) a few milliseconds
    before the damage event whose snapshot still includes the aura.
    """
    end = interval['end']
    return (end is not None and snapshot_names(hit, interval['abilityID'])
            and 0 < hit['timestamp'] - end <= grace_ms)


def covers_damage(interval, hit, *, lethal=False, death_grace_ms=DEATH_STRIP_BOUNDARY_MS):
    """Classify a damage event against an interval, applying death-strip grace only to lethal hits."""
    state = covers(interval, hit)
    if state == OUTSIDE and lethal and snapshot_after_removal(interval, hit, death_grace_ms):
        return DEATH_STRIP_EVIDENCE
    return state


def active_spans(intervals, *, window_end):
    """Closed (start, end) spans under the ``first_evidence`` policy.

    - Unknown start: the span starts at the first non-removal event (the aura is
      known active from then); an interval observed only through its removal
      has no known extent and is dropped.
    - No removal observed: the span is closed at ``window_end``.
    """
    spans = []
    for interval in intervals:
        start = interval['start']
        if start is None:
            evidence = [event['timestamp'] for event in interval['events'] if event['type'] != 'removebuff']
            if not evidence:
                continue
            start = evidence[0]
        spans.append((start, interval['end'] if interval['end'] is not None else window_end))
    return spans


def is_active(spans, when, pad_ms=0):
    return any(start - pad_ms <= when <= end + pad_ms for start, end in spans)


def index_by(intervals, *fields):
    """Group intervals by the given interval fields, e.g. ('targetID',)."""
    grouped = {}
    for interval in intervals:
        grouped.setdefault(tuple(interval[name] for name in fields) if len(fields) > 1
                           else interval[fields[0]], []).append(interval)
    return grouped
