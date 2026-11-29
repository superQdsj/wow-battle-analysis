"""Evaluate a fixed reuse interval against a continuous observed cast history."""

from bisect import bisect_left
from itertools import pairwise


def assess_timeline(casts, checkpoints_ms, *, fixed_interval_ms, coverage_ms, unmodeled_modifier=False):
    """Return conditional checks for one actor and spell on the same millisecond clock.

    Casts contain a castMs field and optional provenance, or are None if unavailable.
    coverage_ms is the inclusive interval of continuous cast capture, when known.
    """
    if fixed_interval_ms is not None and (type(fixed_interval_ms) is not int or fixed_interval_ms <= 0):
        raise ValueError('The fixed interval must be a positive number of milliseconds')
    if casts is None:
        coverage_ms = None
    if coverage_ms is not None and coverage_ms[0] > coverage_ms[1]:
        raise ValueError('Cast coverage ends before it starts')

    covered_casts = []
    if coverage_ms is not None:
        start_ms, end_ms = coverage_ms
        covered_casts = sorted(
            (cast for cast in casts if start_ms <= cast['castMs'] <= end_ms),
            key=lambda cast: cast['castMs'],
        )
    cast_times = [cast['castMs'] for cast in covered_casts]
    conflicts = []
    if fixed_interval_ms is not None and not unmodeled_modifier:
        for earlier, later in pairwise(covered_casts):
            elapsed = later['castMs'] - earlier['castMs']
            if elapsed < fixed_interval_ms:
                conflicts.append({'earlierCast': earlier, 'laterCast': later, 'observedGapMs': elapsed})

    checks = []
    for time_ms in checkpoints_ms:
        check = {'checkpointMs': time_ms, 'status': 'unknown'}
        if time_ms is None:
            check['reason'] = 'missing_checkpoint'
        elif coverage_ms is None:
            check['reason'] = 'missing_cast_coverage'
        elif not start_ms <= time_ms <= end_ms:
            check['reason'] = 'outside_cast_coverage'
        elif unmodeled_modifier:
            check['reason'] = 'unmodeled_modifier'
        elif fixed_interval_ms is None:
            check['reason'] = 'no_fixed_interval'
        elif conflicts:
            check['reason'] = 'observed_cast_conflicts_with_fixed_interval'
        else:
            position = bisect_left(cast_times, time_ms)
            if position < len(cast_times) and cast_times[position] == time_ms:
                check['reason'] = 'same_timestamp_order_unknown'
            elif not position:
                check['reason'] = 'no_prior_cast_in_continuous_history'
            else:
                previous = covered_casts[position - 1]
                ready_ms = previous['castMs'] + fixed_interval_ms
                check.update(
                    status=('cooldown_not_elapsed_under_assumptions' if time_ms < ready_ms
                            else 'possibly_ready_under_assumptions'),
                    priorObservedCast=previous,
                    elapsedSincePriorObservedCastMs=time_ms - previous['castMs'],
                    hypotheticalReadyMs=ready_ms,
                )
        checks.append(check)
    return {'checks': checks, 'conflicts': conflicts}
