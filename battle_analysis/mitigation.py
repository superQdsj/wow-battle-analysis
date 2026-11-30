"""Infer the damage reduction of one Buff from hits taken under different Buff combinations.

For each damage event with a positive ``unmitigatedAmount`` the observed
mitigation is ``1 - (amount + absorbed) / unmitigatedAmount``: armor, resistance,
versatility and every active reduction, but not absorbs (absorbed damage counts
as taken). Hits are grouped by the exact set of labelled Buffs active at the hit
("signature"). A focal Buff's implied reduction is estimated by pairing each
signature that contains it with the same signature without it, within one pull:

    implied = 1 - (1 - median_with) / (1 - median_without)

which is the multiplicative reduction that explains the change. The result is a
conditional estimate (条件推算), not an observation of the spell's tooltip value:
it assumes the unlabelled modifiers are the same in both groups. Callers choose
the hits (target, mechanic, hit type) and the labelled spans; this module has no
class, spec, boss or spell knowledge.
"""
from math import isfinite
from statistics import median

from .buffs import is_active
from .events import hit_amount

NORMAL_HIT = 1


def observed_mitigation(hit):
    """Mitigated fraction of one hit, or ``None`` without a finite positive unmitigated amount."""
    unmitigated = hit.get('unmitigatedAmount')
    if unmitigated is None or not isfinite(unmitigated) or unmitigated <= 0:
        return None
    taken = hit_amount(hit)
    if not isfinite(taken):
        return None
    return 1.0 - taken / unmitigated


def signature(spans_by_label, when):
    """Sorted tuple of the labels whose spans contain ``when``."""
    return tuple(sorted(label for label, spans in spans_by_label.items() if is_active(spans, when)))


def group_by_signature(hits, spans_by_label, *, hit_types=(NORMAL_HIT,)):
    """Signature → list of ``{'hit', 'mitigation'}`` in hit order.

    Only hits whose ``hitType`` is in ``hit_types`` count (default: normal hits, so
    critical strikes and immunities do not mix with ordinary ticks).
    """
    groups = {}
    for hit in hits:
        if hit_types is not None and hit.get('hitType') not in hit_types:
            continue
        value = observed_mitigation(hit)
        if value is None:
            continue
        groups.setdefault(signature(spans_by_label, hit['timestamp']), []).append({'hit': hit, 'mitigation': value})
    return groups


def implied_reduction(with_focal, without_focal):
    """Multiplicative reduction explaining ``with_focal`` relative to ``without_focal``.

    Returns ``None`` when ``without_focal >= 1.0`` (baseline already 100% mitigated,
    leaving zero residual damage so an additional multiplicative reduction is
    unidentifiable) or when either input is non-finite.
    """
    if not (isfinite(with_focal) and isfinite(without_focal)):
        return None
    residual = 1.0 - without_focal
    if residual <= 0.0:
        return None
    return 1.0 - (1.0 - with_focal) / residual


def paired_estimates(groups, focal):
    """Pair every signature containing ``focal`` with the same signature without it.

    Returns one row per estimable pair, in sorted signature order, with the hit rows
    of both sides so callers can cite the raw events. Pairs whose baseline median is
    already >= 1.0 (unestimable / zero residual damage) are omitted.
    """
    rows = []
    for sig, focal_rows in sorted(groups.items()):
        if focal not in sig:
            continue
        base = tuple(label for label in sig if label != focal)
        if base not in groups:
            continue
        base_median = median(row['mitigation'] for row in groups[base])
        focal_median = median(row['mitigation'] for row in focal_rows)
        implied = implied_reduction(focal_median, base_median)
        if implied is None:
            continue
        rows.append({'signature': sig, 'baseline': base,
                     'baselineRows': groups[base], 'focalRows': focal_rows,
                     'baselineMedian': base_median, 'focalMedian': focal_median,
                     'impliedReduction': implied})
    return rows


def summarize(estimates):
    """Median, range and sign count of implied reductions; ``None`` fields when empty."""
    values = [row['impliedReduction'] for row in estimates if row.get('impliedReduction') is not None]
    return {'pairs': len(values), 'positive': sum(value > 0 for value in values),
            'median': median(values) if values else None,
            'min': min(values) if values else None, 'max': max(values) if values else None}
