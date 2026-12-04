"""Multi-spec defensive strategy analysis aligned to reconstructed boss timelines.

Input: ``timelines.json`` / ``cycles.json`` of one or more ``boss_timeline`` output directories plus the cached
raw WCL pulls they reference (read only). Every defensive action of the sampled players is extracted from the
raw streams according to ``knowledge/defensive-skills.json``, linked to the effects it produced, aligned to the
scheduled boss occurrences (cycle round / slot) and aggregated per ``(encounter, class:spec)``.

Epistemic boundaries kept explicit in every output row:

- ``observed_*`` evidence types name which streams showed the use (cast, aura, absorb, heal, passive proc).
- Passive and reactive effects (``isPassive``) never count as intentional cooldown decisions; they are listed
  as ``passiveObservations`` and kept out of the active use counts.
- Percentage damage reductions that WCL logs as ``absorbed`` events are never counted as shield pools.
- Cooldown availability between uses is a ``conditional_estimate``: it only uses nominal cooldowns, because
  talent cooldown reduction, charges and resets are unknown without CombatantInfo.
- A use that overlaps no scheduled boss occurrence is flagged ``unmatchedToScheduledMechanic``, never forced
  onto the nearest mechanic.

Outputs (``summary.json``, ``events.json``, ``report.md``) are staged in a temporary directory and renamed, so
a failed run leaves nothing behind.
"""
import argparse
import json
import math
import statistics
from collections import Counter, defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

from . import buffs, collector, paths, skills
from .events import Pull
from .paths import write_json

SCHEMA_VERSION = 1
SKILLS_FILE = paths.DEFENSIVE_SKILLS

PASSIVE_MODES = frozenset({'passive_reactive', 'aura_or_heal'})
UNIVERSAL_CATEGORIES = frozenset({'consumable', 'racial', 'trinket'})   # castable by anyone who owns them
TIMING_CATEGORIES = frozenset({'external', 'healer_cd'})                # also matched by use time when an aura exists
ROTATIONAL_MAX_CD_MS = 5000      # nominal cooldown at or below this is rotation noise, not an assignment

CAST_PRE_MS = 50                 # absorb/heal events are never logged long before the cast
AURA_PRE_MS = 300                # WCL can log the aura up to ~100 ms before the cast event that produced it
CHAIN_CAST_MS = 3000             # casts of one skill with different spell IDs this close are one use (chained casts)
ORPHAN_MERGE_MS = 3000           # an unlinked aura this soon after a use of the same skill continues that use
EFFECT_MS = 2500                 # effect window of an aura-less instant effect
EFFECT_TAIL_MS = 500             # absorb/heal events landing shortly after the effect ended
DEDUP_AURA_MS = 1500             # aura-only re-applications closer than this are one use
PASSIVE_GAP_MS = 3000            # passive events closer than this belong to one proc episode
BOSS_BEFORE_MS = 4000            # use time window around a boss cast start: -4 s ...
BOSS_AFTER_MS = 8000             # ... to +8 s
MAX_EVIDENCE_REFS = 20
MAX_MATCHES = 12
TOP_PATTERNS = 5
RECURRING_RATE = 0.5
RECURRING_MIN_EXPOSURES = 3
MATRIX_SKILL_COLUMNS = 8

EVIDENCE_TYPES = ('observed_cast_and_effect', 'observed_cast_only', 'observed_aura_only', 'observed_passive_proc')
AVAILABILITY_BASIS = ('nominal cooldown only; talent cooldown reduction, extra charges and resets are unknown '
                      'without CombatantInfo')
EPISTEMIC_NOTES = (
    'Observed: casts, aura applications/removals, absorbed and heal events and boss damage hits come from raw WCL '
    'events; every row carries a `ref` of the form `<pull directory>/<file>#<JSON Pointer>`.',
    'Conditional: cooldown availability between uses is an estimate from nominal cooldowns '
    '(`conditional_estimate`). Talent cooldown reduction, charges and resets are unknown without CombatantInfo.',
    'Unknown: a skill that was never observed cast may still have been available; absence of a use is not '
    'evidence that the cooldown was unavailable, nor that it was held back on purpose.',
    'Exposures, not opportunities: matrix and coverage denominators count players × scheduled boss occurrences. '
    'Whether a cooldown was ready at an exposure is unknown, so a 0 or · cell means no use was observed, not that '
    'a ready skill was missed. Matrix cells and recurring assignments list their `eventIds` in `events.json`.',
    'Passive and reactive effects (isPassive) are listed as passive observations and never counted as active '
    'cooldown uses. Percentage damage reductions that WCL logs as `absorbed` events are not shield pools.',
    'Unattributed aura-only observations of cast-logged skills (`orphanAura`, such as proc-triggered Ascendance or '
    'Frenzied Regeneration) are listed separately under `orphanAuraObservations` and never counted in active use '
    'counts, reuse intervals, or coverage rates.',
    'School-restricted defensives whose `schoolLimitMask` misses the boss hit school (`schoolMismatch`) retain '
    'their timing alignment to the boss occurrence, but do not count toward effective hit coverage or slot '
    'coverage rates.',
    'Aura-backed coverage requires a school-compatible hit within the hit target’s own observed aura interval. '
    'Timing-only matches for aura-backed or school-restricted skills do not establish coverage.',
    'An event is flagged with schoolMismatch when any strong scheduled match has a known school mismatch.',
    'A use is matched to a scheduled boss occurrence only when its aura overlaps the cast-to-damage window and a '
    'relevant hit lands inside the effect window, or (instants, externals and healer cooldowns) when the use time '
    f'falls within -{BOSS_BEFORE_MS} to +{BOSS_AFTER_MS} ms of the boss cast start. Other uses are flagged '
    '`unmatchedToScheduledMechanic`.',
    'Consumables with an offensive-leaning effect (for example Liquid Luster, a Versatility potion) are listed '
    'under the consumable category with a caveat; their defensive value is not established.',
)


# ---------------------------------------------------------------------------------------------------------------
# Skill catalog
# ---------------------------------------------------------------------------------------------------------------

class Skill:
    """One reviewed defensive skill from ``defensive-skills.json``."""

    def __init__(self, raw):
        self.raw = raw
        self.key = raw['key']
        self.name = raw['name']
        self.name_zh = raw.get('nameZh')
        self.category = raw['category']
        self.sub_category = raw.get('subCategory')
        self.mode = raw['detectionMode']
        self.passive = bool(raw.get('isPassive')) or self.mode in PASSIVE_MODES
        self.cast_ids = tuple(raw.get('castSpellIds') or ())
        self.aura_ids = tuple(raw.get('auraSpellIds') or ())
        self.absorb_ids = tuple(raw.get('absorbSpellIds') or ())
        self.heal_ids = tuple(raw.get('healSpellIds') or ())
        self.nominal_ms = raw.get('nominalCooldownMs')
        self.duration_ms = raw.get('durationMs')
        self.target_policy = raw.get('targetPolicy') or 'self'
        self.school_mask = raw.get('schoolLimitMask')
        self.percent_dr = bool(raw.get('percentDrAsAbsorb'))
        self.specs = frozenset(raw.get('specs') or ())
        self.classes = frozenset(raw.get('classes') or ())
        notes = raw.get('notes') or ''
        self.caveat = notes if 'offensive' in notes.lower() else None
        self.link_ms = max((skills.CAST_LINK_MS.get(aura, skills.DEFAULT_CAST_LINK_MS) for aura in self.aura_ids),
                           default=skills.DEFAULT_CAST_LINK_MS)
        self.rotational = self.nominal_ms is None or self.nominal_ms <= ROTATIONAL_MAX_CD_MS

    def absorb_kind(self, ability):
        """``percent_damage_reduction`` for DRs logged as absorbs, ``deferred_damage``, or ``shield_absorb``."""
        return 'percent_damage_reduction' if self.percent_dr else skills.absorb_kind(ability)

    def descriptor(self):
        return {'skillKey': self.key, 'skillName': self.name, 'skillNameZh': self.name_zh,
                'category': self.category, 'subCategory': self.sub_category, 'detectionMode': self.mode,
                'isPassive': self.passive, 'nominalCooldownMs': self.nominal_ms, 'targetPolicy': self.target_policy}


class Catalog:
    """Validated skill table with per-spec applicability."""

    def __init__(self, document):
        self.document = document
        self.categories = tuple(document['categories'])
        self.spec_roles = dict(document['specRoles'])
        modes = set(document['detectionModes'])
        self.skills = []
        for raw in sorted(document['skills'], key=lambda row: row['key']):
            if raw['category'] not in self.categories:
                raise ValueError(f"Unknown defensive category {raw['category']!r} for {raw['key']}")
            if raw['detectionMode'] not in modes:
                raise ValueError(f"Unknown detection mode {raw['detectionMode']!r} for {raw['key']}")
            self.skills.append(Skill(raw))
        keys = [skill.key for skill in self.skills]
        if len(set(keys)) != len(keys):
            raise ValueError('Duplicate skill keys in the defensive skill table')
        self.by_key = {skill.key: skill for skill in self.skills}
        self._applicable = {}

    @classmethod
    def load(cls, path=SKILLS_FILE):
        return cls(json.loads(Path(path).read_bytes()))

    def role_of(self, player_class, spec):
        return self.spec_roles.get(f'{player_class}:{spec}')

    def applicable(self, player_class, spec):
        """Skills the player could use: spec/class match, plus consumables, racials and trinkets for anyone."""
        cache_key = player_class, spec
        if cache_key not in self._applicable:
            spec_key = f'{player_class}:{spec}'
            self._applicable[cache_key] = [
                skill for skill in self.skills
                if skill.category in UNIVERSAL_CATEGORIES or (not skill.specs and not skill.classes)
                or (spec_key in skill.specs if skill.specs else player_class in skill.classes)]
        return self._applicable[cache_key]


# ---------------------------------------------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------------------------------------------

def _number(value):
    if isinstance(value, float) and value == int(value):
        return int(value)
    return round(value, 3) if isinstance(value, float) else value


def stats(values):
    """Count, median, min and max; ``None`` for no values."""
    values = sorted(values)
    if not values:
        return None
    return {'count': len(values), 'median': _number(statistics.median(values)), 'min': values[0], 'max': values[-1]}


def rate(numerator, denominator):
    return round(numerator/denominator, 4) if denominator else None


def _cap_refs(refs):
    return sorted(refs)[:MAX_EVIDENCE_REFS]


def cooldown_alignment(nominal_ms, period_ms, observed_intervals_ms, median_pull_ms=None):
    """Relate a nominal cooldown and the observed reuse intervals to the boss cycle period.

    Example: a 120 s cooldown on a 65 s cycle needs ``ceil(1.846) = 2`` cycles between uses (130 s, 10 s slack).
    Availability between uses is only a ``conditional_estimate`` from the nominal cooldown.
    """
    result = {'nominalCooldownMs': nominal_ms, 'cyclePeriodMs': _number(period_ms),
              'observedReuseMs': stats(observed_intervals_ms),
              'availabilityBetweenUses': 'conditional_estimate', 'availabilityBasis': AVAILABILITY_BASIS}
    if nominal_ms and period_ms:
        cycles = max(1, math.ceil(nominal_ms/period_ms - 1e-9))
        result.update(cooldownCycles=round(nominal_ms/period_ms, 3), minCyclesBetweenUses=cycles,
                      cycleAlignedReuseMs=round(cycles*period_ms), slackMs=round(cycles*period_ms - nominal_ms),
                      nominalMaxUsesPerCycle=math.floor(period_ms/nominal_ms) if nominal_ms <= period_ms else 0)
    observed = result['observedReuseMs']
    if observed and period_ms:
        ratio = observed['median']/period_ms
        result.update(observedReuseCycles=round(ratio, 2), nearestWholeCycles=max(1, round(ratio)))
    if nominal_ms and median_pull_ms:
        result['nominalMaxUsesInMedianPull'] = math.floor(median_pull_ms/nominal_ms) + 1
    return result


# ---------------------------------------------------------------------------------------------------------------
# Boss timeline input
# ---------------------------------------------------------------------------------------------------------------

def _read_json(path):
    try:
        return json.loads(Path(path).read_bytes())
    except FileNotFoundError as error:
        raise ValueError(f'Missing boss timeline file: {path}') from error


def _collect_cycle_sources(sources):
    refs = defaultdict(dict)
    periods = {}
    slot_offsets = {}
    for group_index, group in sources:
        detected = group.get('detectedCycle')
        if detected:
            periods[group_index] = detected['periodMs']['median']
            slot_offsets[group_index] = {slot['slotIndex']: slot['offsetInCycleMs']['median']
                                         for slot in detected['slots']}
        for instance in group.get('cycleInstances') or ():
            target = refs[instance['pullId']]
            for item in instance.get('opening') or ():
                if item.get('ref'):
                    target[item['ref']] = None
            for cycle in instance['cycles']:
                for slot in cycle['slots']:
                    target[slot['ref']] = (cycle['cycleIndex'], slot['slotIndex'])
    return refs, periods, slot_offsets


def _reset_rotation_layout(rotation, timelines):
    refs = defaultdict(dict)
    periods = {}
    slot_offsets = {}
    slots = rotation.get('slots') or ()
    if slots:
        slot_offsets[1] = {slot['slotIndex']: slot['offsetInCycleMs']['median'] for slot in slots}
    pattern = tuple(rotation.get('pattern') or ())
    pulls_by_id = {}
    if isinstance(timelines, dict) and 'pulls' in timelines:
        pulls_by_id = {pull['pullId']: pull for pull in timelines['pulls']}
    elif timelines:
        pulls_by_id = {pull['pullId']: pull for pull in timelines}
    segment_starts = defaultdict(dict)
    for match in rotation.get('matches') or ():
        pull_id, seg_index = match['pullId'], match['segmentIndex']
        timeline = pulls_by_id.get(pull_id)
        if not timeline:
            continue
        casts = sorted(
            (occ for occ in timeline.get('occurrences', ())
             if occ.get('combatSegmentIndex') == seg_index and occ.get('scheduled')),
            key=lambda occ: (occ['offsetMs'], occ['ref']),
        )
        if not casts or casts[0]['ref'] != match['startRef']:
            continue
        if pattern and tuple(occ['canonicalKey'] for occ in casts) != pattern[:len(casts)]:
            continue
        target = refs[pull_id]
        for slot_index, occ in enumerate(casts):
            target[occ['ref']] = (seg_index, slot_index)
        segment_starts[pull_id][seg_index] = casts[0]['offsetMs']
    gaps = []
    for starts in segment_starts.values():
        gaps.extend(starts[index + 1] - start for index, start in starts.items() if index + 1 in starts)
    if gaps:
        periods[1] = _number(statistics.median(gaps))
    return refs, periods, slot_offsets


def _cycle_layout(cycles, timelines=None):
    """Extract ``(refs, periods, slot_offsets, scope)`` from phases, combatSegments, or resetRotation."""
    phases = cycles.get('phases') or []
    sources = [(index, phase) for index, phase in enumerate(phases, 1)] or [(1, cycles)]
    refs, periods, slot_offsets = _collect_cycle_sources(sources)
    if periods or refs:
        return refs, periods, slot_offsets, 'phase'
    segments = cycles.get('combatSegments') or []
    if segments:
        seg_sources = [(segment['segmentIndex'], segment) for segment in segments]
        refs, periods, slot_offsets = _collect_cycle_sources(seg_sources)
        if periods or refs:
            return refs, periods, slot_offsets, 'combat_segment'
    rotation = cycles.get('resetRotation')
    if rotation:
        refs, periods, slot_offsets = _reset_rotation_layout(rotation, timelines)
        if periods or refs or slot_offsets:
            return refs, periods, slot_offsets, 'reset_rotation'
    return refs, periods, slot_offsets, 'phase'


def build_boss(timeline, damage_events, party_ids, slots, multi_phase, *, segment_scope='phase'):
    """Occurrence records of one pull: window, slot position and the hits on party players."""
    occurrences = []
    for occurrence in timeline['occurrences']:
        start = occurrence['offsetMs']
        hits = []
        for event in occurrence.get('events', ()):
            if event['type'] != 'damage' or event['targetID'] not in party_ids:
                continue
            raw = damage_events.get(event['ref'].split('/', 1)[-1], {})
            hits.append({'offset': event['offsetMs'], 'target': event['targetID'], 'ability': event['abilityGameID'],
                         'amount': raw.get('amount', 0), 'absorbed': raw.get('absorbed', 0), 'ref': event['ref']})
        hits.sort(key=lambda hit: (hit['offset'], hit['target'], hit['ref']))
        end = max([occurrence.get('endOffsetMs') or start] + [hit['offset'] for hit in hits])
        placement = slots.get(occurrence['ref'], 'unslotted')
        phase = (occurrence.get('combatSegmentIndex') or occurrence.get('phaseIndex')
                 if segment_scope == 'combat_segment' else occurrence.get('phaseIndex'))
        if isinstance(placement, tuple):
            alignment, (cycle, slot) = 'cycle', placement
            label = f'C{cycle}S{slot}'
        elif placement is None:
            alignment, cycle, slot = 'opening', None, None
            label = f"{occurrence['canonicalKey']}#{occurrence['occurrenceIndex']}"
        else:
            alignment, cycle, slot = 'unslotted', None, None
            label = f"{occurrence['canonicalKey']}#{occurrence['occurrenceIndex']}"
        if multi_phase:
            prefix = 'Seg' if segment_scope == 'combat_segment' else 'P'
            label = f'{prefix}{phase}.{label}'
        occurrences.append({
            'key': occurrence['canonicalKey'], 'name': occurrence['canonicalName'], 'phaseIndex': phase,
            'occurrenceIndex': occurrence['occurrenceIndex'], 'ref': occurrence['ref'], 'start': start, 'end': end,
            'scheduled': bool(occurrence.get('scheduled')), 'sourceClass': occurrence.get('sourceClass'),
            'status': occurrence.get('status'), 'alignment': alignment, 'cycleIndex': cycle, 'slotIndex': slot,
            'label': label, 'hits': hits})
    occurrences.sort(key=lambda occ: (occ['start'], occ['ref']))
    return occurrences


def row_key(occurrence):
    """Matrix row identity of an occurrence, comparable across pulls."""
    if occurrence['alignment'] == 'cycle':
        return occurrence['phaseIndex'], 'cycle', occurrence['cycleIndex'], occurrence['slotIndex'], occurrence['key']
    return (occurrence['phaseIndex'], occurrence['alignment'], 0, occurrence['occurrenceIndex'], occurrence['key'])


# ---------------------------------------------------------------------------------------------------------------
# Per-pull context
# ---------------------------------------------------------------------------------------------------------------

class PullContext:
    """Indexes over one cached pull and its boss occurrences."""

    def __init__(self, pull, pull_id, boss, catalog):
        self.pull, self.id, self.boss, self.catalog = pull, pull_id, boss, catalog
        self.casts = pull.casts_by_source()
        self.intervals = defaultdict(list)
        for interval in buffs.buff_intervals(pull.streams['buffs']):
            self.intervals[interval['abilityID']].append(interval)
        self.absorbed = defaultdict(list)
        self.heals = defaultdict(list)
        for event in pull.streams['healing']:
            if event['type'] == 'absorbed':
                self.absorbed[event['abilityGameID']].append(event)
            elif event['type'] == 'heal':
                self.heals[event['abilityGameID']].append(event)

    def ref(self, event):
        return f"{self.id}/{event['ref']}"

    def offset(self, event):
        return self.pull.offset(event['timestamp'])

    def person(self, actor_id):
        actor = self.pull.party.get(actor_id)
        if actor is None:
            return None
        return {'id': actor_id, 'name': actor['name'], 'class': actor['subType'], 'spec': actor['spec'],
                'role': self.catalog.role_of(actor['subType'], actor['spec'])}


# ---------------------------------------------------------------------------------------------------------------
# Boss alignment
# ---------------------------------------------------------------------------------------------------------------

def _hit_matches_school(skill, hit, schools):
    """True for unrestricted skills or when the hit's school is known to be compatible."""
    if skill.school_mask is None:
        return True
    return bool((schools.get(hit['ability']) or 0) & skill.school_mask)


def _school_mismatch(skill, hits, schools):
    """True when every hit of known school misses ``schoolLimitMask``; None when not judgeable."""
    if skill.school_mask is None:
        return None
    known = {hit['ability']: schools[hit['ability']] for hit in hits if schools.get(hit['ability'])}
    if not known:
        return None
    return all(not school & skill.school_mask for school in known.values())


def align(ctx, skill, *, start, span, targets, window_end, aura_spans=None, absorbs=(), heals=()):
    """Match one defensive effect to the boss occurrences it overlaps.

    ``start``/``span``/``window_end`` are offsets in ms since the pull start; ``span`` is the observed aura
    ``(start, end)`` or ``None``; ``targets`` are the player IDs whose hits count. For active and orphan auras,
    ``aura_spans`` maps each target to its individual offset intervals. Passive episodes use their episode span.
    ``absorbs`` and ``heals`` are ``(offset, amount)`` pairs of the use's own effect events.

    Strong matches have a relevant hit inside the effect window or fall in the use-time window. School-mismatched
    hits still preserve the timing match, while effective hit coverage (``coveredHitCount``) counts only
    school-compatible hits. An aura that overlaps an occurrence without any relevant hit inside the effect window
    is a weak match and is reported separately; a use with no strong match is ``unmatchedToScheduledMechanic``.
    """
    if aura_spans is None:
        intervals = [span] if span else []
        hit_spans = dict.fromkeys(targets, (span or (start, window_end),))
    else:
        hit_spans = {target: aura_spans.get(target, ()) for target in targets}
        intervals = [interval for spans in hit_spans.values() for interval in spans]
    strong, weak, unscheduled = [], [], []
    for occurrence in ctx.boss:
        first, last = occurrence['start'], occurrence['end']
        kinds = []
        if any(end >= first and begin <= last for begin, end in intervals):
            kinds.append('aura_overlap')
        if (span is None or skill.category in TIMING_CATEGORIES) and -BOSS_BEFORE_MS <= start - first <= BOSS_AFTER_MS:
            kinds.append('use_window')
        if not kinds:
            continue
        relevant = [hit for hit in occurrence['hits'] if hit['target'] in targets]
        window_hits = [
            hit for hit in relevant
            if buffs.is_active(hit_spans[hit['target']], hit['offset'])
        ]
        covered = [hit for hit in window_hits if _hit_matches_school(skill, hit, ctx.pull.schools)]
        mismatch = _school_mismatch(skill, window_hits or relevant, ctx.pull.schools)
        if not occurrence['scheduled']:
            unscheduled.append({'abilityKey': occurrence['key'], 'abilityName': occurrence['name'],
                                'sourceClass': occurrence['sourceClass'], 'occurrenceIndex': occurrence['occurrenceIndex'],
                                'matchKinds': kinds, 'coveredHitCount': len(covered), 'windowHitCount': len(window_hits),
                                'schoolMismatch': mismatch, 'occurrenceRef': occurrence['ref']})
            continue
        match = {
            'matchedBossAbility': occurrence['name'], 'abilityKey': occurrence['key'],
            'phaseIndex': occurrence['phaseIndex'], 'cycleIndex': occurrence['cycleIndex'],
            'slotIndex': occurrence['slotIndex'], 'occurrenceIndex': occurrence['occurrenceIndex'],
            'slotLabel': occurrence['label'], 'alignment': occurrence['alignment'], 'matchKinds': kinds,
            'timingOffsetMs': {
                'fromBossStartMs': start - first,
                'fromFirstHitMs': start - relevant[0]['offset'] if relevant else None,
                'auraStartFromBossStartMs': span[0] - first if span else None},
            'damageTakenDuringWindow': sum(hit['amount'] for hit in covered),
            'damageAbsorbedOnCoveredHits': sum(hit['absorbed'] for hit in covered),
            'absorbedDuringWindow': sum(amount for offset, amount in absorbs if first <= offset <= last + EFFECT_TAIL_MS),
            'healedDuringWindow': sum(amount for offset, amount in heals if first <= offset <= last + EFFECT_TAIL_MS),
            'coveredHitCount': len(covered), 'windowHitCount': len(window_hits), 'totalHitCount': len(relevant),
            'schoolMismatch': mismatch,
            'effectiveCoverage': bool(covered) or (span is None and skill.school_mask is None and 'use_window' in kinds),
            'occurrenceRef': occurrence['ref'],
        }
        (strong if window_hits or 'use_window' in kinds else weak).append(match)
    strong.sort(key=lambda m: (-m['coveredHitCount'], -m['windowHitCount'],
                               abs(m['timingOffsetMs']['fromBossStartMs']), m['occurrenceRef']))
    school_results = {match['schoolMismatch'] for match in strong}
    return {'unmatchedToScheduledMechanic': not strong, 'primary': strong[0] if strong else None,
            'schoolMismatch': True if True in school_results else False if False in school_results else None,
            'matchCount': len(strong), 'matches': strong, 'weakOverlaps': weak[:MAX_MATCHES],
            'overlappingUnscheduled': unscheduled[:MAX_MATCHES]}


# ---------------------------------------------------------------------------------------------------------------
# Extraction of defensive uses
# ---------------------------------------------------------------------------------------------------------------

def _aura_candidates(ctx, skill, player_id):
    """Observed (non left-censored) aura intervals the player's skill can produce, chronological."""
    found = []
    for aura in skill.aura_ids:
        for interval in ctx.intervals.get(aura, ()):
            if interval['start'] is None:
                continue
            source = interval['sourceID']
            if source == player_id or (aura in skills.ANY_SOURCE_AURAS and source in (-1, None)):
                found.append(interval)
    return sorted(found, key=lambda iv: (iv['start'], iv['targetID'], iv['abilityID']))


def _aura_summary(ctx, intervals):
    """Aura block of an event plus the closed ``(start, end)`` offset span under the first_evidence policy."""
    intervals = sorted(intervals, key=lambda iv: (iv['start'], iv['targetID']))
    starts = [ctx.pull.offset(iv['start']) for iv in intervals]
    ends = [ctx.pull.offset(iv['end']) if iv['end'] is not None else ctx.pull.duration for iv in intervals]
    refs = [ctx.ref(event) for iv in intervals for event in iv['events'] if event['type'] != 'refreshbuff']
    states = [buffs.boundaries(iv) for iv in intervals]
    block = {'startOffsetMs': min(starts), 'endOffsetMs': max(ends), 'durationMs': max(ends) - min(starts),
             'startBoundary': 'applied',
             'endBoundary': 'removed' if all(s['end'] == buffs.REMOVED for s in states) else 'no_removal_observed',
             'intervalCount': len(intervals), 'targets': sorted({iv['targetID'] for iv in intervals}),
             'auraSpellIds': sorted({iv['abilityID'] for iv in intervals}), 'refCount': len(refs),
             'refs': _cap_refs(refs)}
    return block, (min(starts), max(ends))


def _dedupe_aura_uses(intervals):
    """Collapse rapid re-applications of an aura-only skill into one use."""
    uses = []
    for interval in intervals:
        if uses and interval['start'] - uses[-1][0]['start'] <= DEDUP_AURA_MS:
            uses[-1].append(interval)
        else:
            uses.append([interval])
    return uses


def _effect_end(ctx, use):
    skill = use['skill']
    if use['auras']:
        return max(iv['end'] if iv['end'] is not None else ctx.pull.end for iv in use['auras'])
    window = skill.duration_ms if (skill.absorb_ids or skill.heal_ids) and skill.duration_ms else EFFECT_MS
    return use['start'] + window


def _claim_effects(ctx, uses, player_id, attribute, store, pool):
    """Assign each effect once, preferring evidence of an aura on the recipient."""
    abilities = sorted({ability for use in uses for ability in getattr(use['skill'], attribute)})
    for ability in abilities:
        for event in pool.get(ability, ()):
            if event['sourceID'] != player_id:
                continue
            owners = []
            stamp, target = event['timestamp'], event['targetID']
            for use in uses:
                if ability not in getattr(use['skill'], attribute):
                    continue
                on_recipient = any(iv['targetID'] == target and iv['start'] <= stamp <= (
                    iv['end'] if iv['end'] is not None else ctx.pull.end) for iv in use['auras'])
                in_window = use['start'] - CAST_PRE_MS <= stamp <= use['effectEnd'] + EFFECT_TAIL_MS
                if on_recipient or (in_window and not use['orphanAura']):
                    owners.append((on_recipient, use))
            if owners:
                _, owner = max(owners, key=lambda item: (item[0], item[1]['start'], item[1]['skill'].key))
                owner[store].append(event)


def _cast_groups(casts):
    """Casts of one skill; chained casts with different spell IDs within ``CHAIN_CAST_MS`` form one use."""
    groups = []
    for cast in casts:
        if groups and cast['abilityGameID'] != groups[-1][-1]['abilityGameID'] \
                and cast['timestamp'] - groups[-1][0]['timestamp'] <= CHAIN_CAST_MS:
            groups[-1].append(cast)
        else:
            groups.append([cast])
    return groups


def extract_uses(ctx, player_id, applicable):
    """Chronological ``(active_uses, orphan_aura_uses)`` of one player, effects linked, not yet aligned.

    Unclaimed aura applications of cast-logged skills (``orphanAura=True``) are separated from active uses so
    proc-triggered or unattributed auras never inflate active cooldown counts or reuse intervals.
    """
    uses, orphans = [], []
    casts = ctx.casts.get(player_id, ())
    for skill in applicable:
        if skill.passive:
            continue
        claimed = set()
        mine = _cast_groups([event for event in casts if event['abilityGameID'] in skill.cast_ids])
        auras = _aura_candidates(ctx, skill, player_id) if skill.aura_ids else []
        skill_uses = []
        skill_orphans = []
        for index, group in enumerate(mine):
            cast = group[0]
            ceiling = cast['timestamp'] + skill.link_ms
            if index + 1 < len(mine):
                ceiling = min(ceiling, mine[index + 1][0]['timestamp'] - AURA_PRE_MS)
            linked = [iv for iv in auras if id(iv) not in claimed
                      and cast['timestamp'] - AURA_PRE_MS <= iv['start'] <= ceiling]
            claimed.update(id(iv) for iv in linked)
            skill_uses.append({'skill': skill, 'cast': cast, 'extraCasts': group[1:], 'start': cast['timestamp'],
                               'auras': linked, 'absorbs': [], 'heals': [], 'orphanAura': False})
        # Aura-only detection: skills without a logged cast (Stoneform) and unclaimed primary-aura applications.
        if skill.mode == 'aura_only' or (skill.aura_ids and skill.cast_ids and skill.mode != 'cast_or_heal'):
            leftovers = [iv for iv in auras if id(iv) not in claimed
                         and (skill.mode == 'aura_only' or iv['abilityID'] == skill.aura_ids[0])
                         and iv['sourceID'] == player_id]
            if skill.mode == 'aura_only':
                leftovers = [iv for iv in leftovers if iv['targetID'] == player_id]
            for group in _dedupe_aura_uses(leftovers):
                earlier = [use for use in skill_uses if use['start'] <= group[0]['start']] if skill.mode != 'aura_only' else []
                if earlier and group[0]['start'] - earlier[-1]['start'] <= ORPHAN_MERGE_MS:
                    earlier[-1]['auras'].extend(group)       # delayed or chained application of that use
                    continue
                record = {'skill': skill, 'cast': None, 'extraCasts': [], 'start': group[0]['start'],
                          'auras': group, 'absorbs': [], 'heals': [],
                          'orphanAura': skill.mode != 'aura_only'}
                if record['orphanAura']:
                    skill_orphans.append(record)
                else:
                    skill_uses.append(record)
                    skill_uses.sort(key=lambda use: use['start'])
        uses.extend(skill_uses)
        orphans.extend(skill_orphans)
    all_uses = uses + orphans
    for use in all_uses:
        use['effectEnd'] = _effect_end(ctx, use)
    _claim_effects(ctx, all_uses, player_id, 'absorb_ids', 'absorbs', ctx.absorbed)
    _claim_effects(ctx, all_uses, player_id, 'heal_ids', 'heals', ctx.heals)
    uses.sort(key=lambda use: (use['start'], use['skill'].key))
    orphans.sort(key=lambda use: (use['start'], use['skill'].key))
    return uses, orphans


def active_uses(ctx, player_id, applicable):
    """Chronological active (non passive, non orphan-aura) uses of one player."""
    return extract_uses(ctx, player_id, applicable)[0]


def _recipients(ctx, skill, player_id, use):
    """Who received the effect: ``(recipient ids, basis)`` for the event's caster/recipient attribution."""
    party = ctx.pull.party
    if skill.target_policy == 'self':
        return [player_id], 'self_policy'
    aura_targets = {iv['targetID'] for iv in use['auras'] if iv['targetID'] in party}
    cast_target = use['cast']['targetID'] if use['cast'] and use['cast']['targetID'] in party else None
    if skill.target_policy == 'party':
        return (sorted(aura_targets), 'aura_targets') if aura_targets else ([player_id], 'self_default')
    # Targeted externals: the cast target wins. Several of them also put an aura on the caster (for example
    # Blessing of Sacrifice), so the caster only counts when nobody else carries the aura.
    if cast_target is not None:
        return [cast_target], 'cast_target'
    others = aura_targets - {player_id}
    if others:
        return sorted(others), 'aura_targets'
    if aura_targets or skill.target_policy == 'ally_or_self':
        return [player_id], 'aura_targets' if aura_targets else 'self_default'
    return [], 'unknown'


def _effect_targets(ctx, skill, player_id, recipients):
    """Players whose damage hits count as covered by the effect."""
    if skill.target_policy == 'party':
        return set(ctx.pull.party)
    return set(recipients) | ({player_id} if skill.target_policy == 'self' else set())


def _evidence_type(use):
    if use['cast'] is None:
        return 'observed_aura_only'
    return 'observed_cast_and_effect' if (use['auras'] or use['absorbs'] or use['heals']) else 'observed_cast_only'


def build_event(ctx, player_id, use, ordinal):
    skill = use['skill']
    pull = ctx.pull
    anchor = use['cast'] if use['cast'] is not None else use['auras'][0]['events'][0]
    start = pull.offset(use['start'])
    recipients, basis = _recipients(ctx, skill, player_id, use)
    targets = _effect_targets(ctx, skill, player_id, recipients)
    aura_block, span = (_aura_summary(ctx, use['auras']) if use['auras'] else (None, None))
    aura_spans = {
        target: [(pull.offset(first), pull.offset(last)) for first, last in buffs.active_spans(intervals, window_end=pull.end)]
        for target, intervals in buffs.index_by(use['auras'], 'targetID').items()
    }
    absorbs = [(ctx.offset(event), event['amount']) for event in use['absorbs']]
    heals = [(ctx.offset(event), event['amount']) for event in use['heals']]
    kinds = Counter()
    for event in use['absorbs']:
        kinds[skill.absorb_kind(event['abilityGameID'])] += event['amount']
    absorb_block = {
        'eventCount': len(use['absorbs']), 'totalAbsorbed': sum(kinds.values()),
        'shieldAbsorbTotal': kinds.get('shield_absorb', 0),
        'percentDamageReductionTotal': kinds.get('percent_damage_reduction', 0),
        'deferredDamageTotal': kinds.get('deferred_damage', 0), 'absorbKinds': sorted(kinds),
        'refs': _cap_refs(ctx.ref(event) for event in use['absorbs'])}
    heal_block = {
        'eventCount': len(use['heals']), 'total': sum(event['amount'] for event in use['heals']),
        'overheal': sum(event.get('overheal', 0) for event in use['heals']),
        'refs': _cap_refs(ctx.ref(event) for event in use['heals'])}
    window_end = pull.offset(use['effectEnd'])
    boss = align(ctx, skill, start=start, span=span, targets=targets, window_end=window_end,
                 aura_spans=aura_spans if span else None, absorbs=absorbs, heals=heals)
    event_id = f'{ctx.id}:{player_id}:{skill.key}:{ordinal}'
    return {
        'eventId': f'{event_id}:orphan' if use['orphanAura'] else event_id,
        'pullId': ctx.id,
        **skill.descriptor(),
        'caster': ctx.person(player_id),
        'recipients': [ctx.person(rid) for rid in recipients], 'recipientsBasis': basis,
        'recipient': ctx.person(recipients[0]) if len(recipients) == 1 else None,
        'selfCast': recipients == [player_id],
        'evidenceType': _evidence_type(use), 'epistemic': 'observed',
        'orphanAura': use['orphanAura'], 'castLogged': use['cast'] is not None,
        'useOffsetMs': start, 'useTimestamp': use['start'], 'ref': ctx.ref(anchor),
        'chainedCastRefs': [ctx.ref(event) for event in use['extraCasts']],
        'aura': aura_block, 'absorb': absorb_block, 'heal': heal_block,
        'schoolLimitMask': skill.school_mask,
        'schoolMismatch': boss['schoolMismatch'],
        'percentDrAsAbsorb': skill.percent_dr, 'caveat': skill.caveat,
        'boss': boss,
    }


def passive_observations(ctx, player_id, applicable):
    """Proc episodes of passive/reactive skills: visible evidence that never counts as an active use."""
    pull = ctx.pull
    rows = []
    for skill in applicable:
        if not skill.passive:
            continue
        stream = []
        for aura in skill.aura_ids:
            for interval in ctx.intervals.get(aura, ()):
                if interval['start'] is not None and interval['targetID'] == player_id:
                    stream.append((interval['start'], 'aura', interval['events'][0], interval))
        for ability in skill.heal_ids:
            stream.extend((event['timestamp'], 'heal', event, None) for event in ctx.heals.get(ability, ())
                          if event['sourceID'] == player_id)
        for ability in skill.absorb_ids:
            stream.extend((event['timestamp'], 'absorb', event, None) for event in ctx.absorbed.get(ability, ())
                          if event['sourceID'] == player_id)
        stream.sort(key=lambda item: (item[0], item[2]['ref']))
        episodes = []
        for item in stream:
            if episodes and item[0] - episodes[-1][-1][0] <= PASSIVE_GAP_MS:
                episodes[-1].append(item)
            else:
                episodes.append([item])
        for number, episode in enumerate(episodes, 1):
            first, last = episode[0][0], max(item[0] for item in episode)
            end = max([last] + [item[3]['end'] for item in episode if item[3] and item[3]['end'] is not None])
            absorbed = Counter()
            for _, kind, event, _ in episode:
                if kind == 'absorb':
                    absorbed[skill.absorb_kind(event['abilityGameID'])] += event['amount']
            heals = [event for _, kind, event, _ in episode if kind == 'heal']
            refs = [ctx.ref(event) for _, _, event, _ in episode]
            boss = align(ctx, skill, start=pull.offset(first), span=(pull.offset(first), pull.offset(end)),
                         targets={player_id}, window_end=pull.offset(end),
                         absorbs=[(pull.offset(e['timestamp']), e['amount']) for _, k, e, _ in episode if k == 'absorb'],
                         heals=[(pull.offset(e['timestamp']), e['amount']) for e in heals])
            rows.append({
                'episodeId': f'{ctx.id}:{player_id}:{skill.key}:{number}', 'pullId': ctx.id, **skill.descriptor(),
                'player': ctx.person(player_id), 'evidenceType': 'observed_passive_proc', 'epistemic': 'observed',
                'startOffsetMs': pull.offset(first), 'endOffsetMs': pull.offset(end), 'ref': refs[0],
                'streams': dict(sorted(Counter(kind for _, kind, _, _ in episode).items())),
                'healTotal': sum(event['amount'] for event in heals),
                'absorbTotals': {kind: absorbed.get(kind, 0)
                                 for kind in ('shield_absorb', 'percent_damage_reduction', 'deferred_damage')},
                'refCount': len(refs), 'refs': _cap_refs(refs),
                'boss': {'unmatchedToScheduledMechanic': boss['unmatchedToScheduledMechanic'],
                         'primary': boss['primary'], 'matchCount': boss['matchCount']},
            })
    return rows


def analyze_pull(catalog, pull, pull_id, boss, *, include_tanks=False):
    """All active defensive events, unattributed orphan-aura observations, and passive observations of one pull."""
    ctx = PullContext(pull, pull_id, boss, catalog)
    events, orphan_auras, passive, players, skipped = [], [], [], [], []
    for player_id in sorted(pull.party):
        actor = pull.party[player_id]
        role = catalog.role_of(actor['subType'], actor['spec'])
        if role is None or (role == 'tank' and not include_tanks):
            skipped.append({'classSpec': f"{actor['subType']}:{actor['spec']}", 'role': role})
            continue
        players.append({'pullId': pull_id, 'id': player_id, 'class': actor['subType'], 'spec': actor['spec'],
                        'role': role, 'identity': (actor['name'], actor.get('server'))})
        applicable = catalog.applicable(actor['subType'], actor['spec'])
        active, orphans = extract_uses(ctx, player_id, applicable)
        ordinals = Counter()
        for use in active:
            ordinals[use['skill'].key] += 1
            events.append(build_event(ctx, player_id, use, ordinals[use['skill'].key]))
        orphan_ordinals = Counter()
        for use in orphans:
            orphan_ordinals[use['skill'].key] += 1
            orphan_auras.append(build_event(ctx, player_id, use, orphan_ordinals[use['skill'].key]))
        passive.extend(passive_observations(ctx, player_id, applicable))
    return {'events': events, 'orphanAuras': orphan_auras, 'passive': passive, 'players': players, 'skipped': skipped}


# ---------------------------------------------------------------------------------------------------------------
# Encounter loading
# ---------------------------------------------------------------------------------------------------------------

def new_encounter(encounter_id, name, boss_dir, periods, slot_offsets):
    return {'encounterId': encounter_id, 'encounterName': name, 'bossDir': str(boss_dir),
            'cyclePeriodsMs': periods, 'slotOffsetsMs': slot_offsets, 'pulls': [], 'events': [], 'orphanAuras': [],
            'passive': [], 'players': [], 'skipped': [],
            'rows': defaultdict(lambda: {'offsets': [], 'pulls': set(), 'name': None, 'label': None, 'alignment': None})}


def add_pull(encounter, timeline, analysis, boss):
    """Append one analyzed pull (``timeline`` supplies pullId, durationMs, kill, keystoneLevel)."""
    encounter['pulls'].append({'pullId': timeline['pullId'], 'durationMs': timeline['durationMs'],
                               'kill': timeline['kill'], 'keystoneLevel': timeline.get('keystoneLevel'),
                               'rawDir': timeline.get('rawDir'), 'supplementaryDirs': timeline.get('supplementaryDirs', {}),
                               'players': analysis['players'], 'boss': boss})
    for key in ('events', 'orphanAuras', 'passive', 'players', 'skipped'):
        encounter[key].extend(analysis.get(key, ()))
    for occurrence in boss:
        if occurrence['scheduled']:
            row = encounter['rows'][row_key(occurrence)]
            row['offsets'].append(occurrence['start'])
            row['pulls'].add(timeline['pullId'])
            row.update(name=occurrence['name'], label=occurrence['label'], alignment=occurrence['alignment'])


def load_encounter(spec, catalog, *, include_tanks=False):
    """Load one boss directory and analyze each of its cached pulls."""
    boss_dir = paths.resolve(spec['bossDir'])
    timelines = _read_json(boss_dir/'timelines.json')
    cycles = _read_json(boss_dir/'cycles.json')
    encounter_id = timelines['encounterId']
    if spec.get('encounterId') not in (None, encounter_id):
        raise ValueError(f"Manifest encounter {spec['encounterId']} does not match {boss_dir} ({encounter_id})")
    selected = {Path(name).name for name in spec.get('pullDirs') or ()}
    pulls = [pull for pull in timelines['pulls']
             if not selected or pull['pullId'] in selected or Path(pull['rawDir']).name in selected]
    if not pulls:
        raise ValueError(f'No pulls selected from {boss_dir}')
    refs, periods, slot_offsets, scope = _cycle_layout(cycles, timelines['pulls'])
    multi_phase = (len(cycles.get('combatSegments') or ()) > 1 if scope == 'combat_segment'
                   else len(cycles.get('phases') or ()) > 1)
    result = new_encounter(encounter_id, timelines['encounterName'], spec['bossDir'], periods, slot_offsets)
    for timeline in sorted(pulls, key=lambda row: row['pullId']):
        raw = paths.resolve(timeline['rawDir'])
        if not raw.is_dir():
            raise ValueError(f"Missing raw cache for {timeline['pullId']}: {raw}")
        sample = {'code': timeline['reportCode'], 'fight': timeline['fightId'], 'pull': timeline['dungeonPullId']}
        pull = Pull(collector.read_sample(raw, sample, encounter_id))
        damage = {event['ref']: event for event in pull.streams['damage-taken'] if event['type'] == 'damage'}
        boss = build_boss(timeline, damage, set(pull.party), refs.get(timeline['pullId'], {}), multi_phase,
                          segment_scope=scope)
        analysis = analyze_pull(catalog, pull, timeline['pullId'], boss, include_tanks=include_tanks)
        add_pull(result, {**timeline, 'rawDir': paths.display(raw)}, analysis, boss)
    return result


# ---------------------------------------------------------------------------------------------------------------
# Aggregation
# ---------------------------------------------------------------------------------------------------------------

def _primary_period(encounter):
    """Cycle period of the phase with the most scheduled occurrences (ms) and the per-phase periods."""
    counts = Counter(occ['phaseIndex'] for pull in encounter['pulls'] for occ in pull['boss'] if occ['scheduled'])
    periods = encounter['cyclePeriodsMs']
    for phase, _ in counts.most_common():
        if phase in periods:
            return phase, periods[phase]
    return None, None


def _tokens(events, field):
    """Ordered pattern tokens of a player-pull from non-rotational active events."""
    tokens = []
    for event in sorted(events, key=lambda row: (row['useOffsetMs'], row['skillKey'])):
        if event['nominalCooldownMs'] is None or event['nominalCooldownMs'] <= ROTATIONAL_MAX_CD_MS:
            continue
        primary = event['boss']['primary']
        where = primary[field] if primary else 'off-mechanic'
        tokens.append(f"{event['skillKey']}@{where}")
    return tokens


def _top(counter, total, signature):
    return [{'pattern': signature(pattern), 'supportPlayerPulls': count, 'shareOfPlayerPulls': rate(count, total)}
            for pattern, count in sorted(counter.items(), key=lambda item: (-item[1], str(item[0])))[:TOP_PATTERNS]]


def _multiset(tokens):
    return tuple(sorted(Counter(tokens).items()))


def _multiset_text(multiset):
    return ' + '.join(f'{token} ×{count}' if count > 1 else token for token, count in multiset) or '(none)'


def spec_profile(encounter, class_spec, catalog, period_phase, period_ms):
    role = catalog.spec_roles.get(class_spec)
    players = [p for p in encounter['players'] if f"{p['class']}:{p['spec']}" == class_spec]
    events = [e for e in encounter['events'] if f"{e['caster']['class']}:{e['caster']['spec']}" == class_spec]
    orphans = [e for e in encounter.get('orphanAuras', ())
               if f"{e['caster']['class']}:{e['caster']['spec']}" == class_spec]
    passive = [e for e in encounter['passive'] if f"{e['player']['class']}:{e['player']['spec']}" == class_spec]
    pulls_with = {p['pullId'] for p in players}
    player_pulls = len(players)
    by_pull = {pull['pullId']: pull for pull in encounter['pulls']}
    player_count_by_pull = Counter(p['pullId'] for p in players)

    # Exposures: every spec player faces every scheduled occurrence of every pull it was present in. An exposure is
    # not an opportunity: whether a cooldown was ready at that moment is unknown.
    mech_exposures, row_exposures = Counter(), Counter()
    mech_names, row_meta = {}, {}
    occurrence_counts = Counter()
    for pull_id in sorted(pulls_with):
        for occ in by_pull[pull_id]['boss']:
            if not occ['scheduled']:
                continue
            mech_exposures[occ['key']] += player_count_by_pull[pull_id]
            row_exposures[row_key(occ)] += player_count_by_pull[pull_id]
            occurrence_counts[occ['key']] += 1
            mech_names[occ['key']] = occ['name']
            row_meta[row_key(occ)] = occ
    scheduled_per_row = {key: encounter['rows'][key] for key in row_exposures}

    # (player, occurrence) -> skills that matched it effectively (excluding school-mismatched hits).
    covered = defaultdict(set)
    covered_category = defaultdict(set)
    for event in events:
        for match in event['boss']['matches']:
            if not match['effectiveCoverage']:
                continue
            slot = (event['pullId'], event['caster']['id'], match['occurrenceRef'])
            covered[slot].add(event['skillKey'])
            covered_category[slot].add(event['category'])

    # Category breakdown (active only) and passive episodes kept apart.
    categories = {}
    for category in catalog.categories:
        subset = [e for e in events if e['category'] == category]
        categories[category] = {
            'uses': len(subset), 'perPlayerPullAvg': round(len(subset)/player_pulls, 3) if player_pulls else None,
            'playerPullsWithUse': len({(e['pullId'], e['caster']['id']) for e in subset}),
            'matchedUses': sum(not e['boss']['unmatchedToScheduledMechanic'] for e in subset),
            'unmatchedUses': sum(e['boss']['unmatchedToScheduledMechanic'] for e in subset)}
        if category == 'consumable':
            categories[category]['offensiveLeaningUses'] = sum(1 for e in subset if e['caveat'])

    # Mechanic coverage and the cycle / slot matrix.
    mechanics = []
    for key in sorted(mech_exposures, key=lambda k: (mech_names[k], k)):
        slots = [slot for slot, skill_keys in covered.items() if skill_keys and _slot_key(by_pull, slot) == key]
        by_skill = Counter(skill for slot in slots for skill in covered[slot])
        by_category = Counter(cat for slot in slots for cat in covered_category[slot])
        mechanics.append({
            'abilityKey': key, 'abilityName': mech_names[key], 'bossOccurrenceCount': occurrence_counts[key],
            'totalExposures': mech_exposures[key], 'playerOccurrencesWithDefensive': len(slots),
            'coverageRate': rate(len(slots), mech_exposures[key]),
            'bySkill': {skill: {'used': n, 'usedOnMechanic': n, 'rate': rate(n, mech_exposures[key])}
                        for skill, n in sorted(by_skill.items())},
            'byCategory': {cat: {'used': n, 'rate': rate(n, mech_exposures[key])}
                           for cat, n in sorted(by_category.items())}})
    matrix = []
    for key in sorted(row_exposures, key=lambda k: (stats(scheduled_per_row[k]['offsets'])['median'], k)):
        meta = scheduled_per_row[key]
        players_any = set()
        used = defaultdict(set)
        used_ids = defaultdict(list)
        for event in events:
            if any(match['effectiveCoverage'] and row_key_of_match(match) == key for match in event['boss']['matches']):
                used[event['skillKey']].add((event['pullId'], event['caster']['id']))
                used_ids[event['skillKey']].append(event['eventId'])
                players_any.add((event['pullId'], event['caster']['id']))
        exposures = row_exposures[key]
        matrix.append({
            'phaseIndex': key[0], 'alignment': key[1], 'cycleIndex': key[2] if key[1] == 'cycle' else None,
            'slotIndex': key[3] if key[1] == 'cycle' else None, 'abilityKey': key[4], 'abilityName': meta['name'],
            'label': meta['label'], 'offsetMs': stats(meta['offsets']), 'pullsObserved': len(meta['pulls']),
            'exposures': exposures, 'playersWithAnyDefensive': len(players_any),
            'coverageRate': rate(len(players_any), exposures),
            'eventIds': sorted(event_id for ids in used_ids.values() for event_id in ids),
            'skills': {skill: {'players': len(users), 'rate': rate(len(users), exposures),
                               'eventIds': sorted(used_ids[skill])}
                       for skill, users in sorted(used.items())}})

    # Per-skill statistics and cooldown-cycle alignment.
    recurring = []
    for row in matrix:
        for skill, cell in row['skills'].items():
            if cell['rate'] >= RECURRING_RATE and row['exposures'] >= RECURRING_MIN_EXPOSURES:
                recurring.append({'label': row['label'], 'abilityName': row['abilityName'], 'skillKey': skill,
                                  'players': cell['players'], 'exposures': row['exposures'],
                                  'rate': cell['rate'], 'eventIds': cell['eventIds']})
    durations = [by_pull[pull_id]['durationMs'] for pull_id in sorted(pulls_with)]
    skill_rows = []
    by_skill_events = defaultdict(list)
    for event in events:
        by_skill_events[event['skillKey']].append(event)
    for key, rows in sorted(by_skill_events.items()):
        skill = catalog.by_key[key]
        gaps = []
        per_player = defaultdict(list)
        for event in rows:
            per_player[(event['pullId'], event['caster']['id'])].append(event['useOffsetMs'])
        for offsets in per_player.values():
            gaps.extend(b - a for a, b in zip(sorted(offsets), sorted(offsets)[1:]))
        alignment = cooldown_alignment(skill.nominal_ms, period_ms, gaps, statistics.median(durations) if durations else None)
        alignment['cyclePeriodPhase'] = period_phase
        alignment['slotGaps'] = _slot_gaps(encounter, recurring, key, skill.nominal_ms, period_phase, period_ms)
        skill_rows.append({
            **skill.descriptor(), 'uses': len(rows), 'playersUsing': len({(e['pullId'], e['caster']['id']) for e in rows}),
            'perPlayerPullAvg': round(len(rows)/player_pulls, 3) if player_pulls else None,
            'rotational': skill.rotational,
            'evidenceTypes': dict(sorted(Counter(e['evidenceType'] for e in rows).items())),
            'matchedUses': sum(not e['boss']['unmatchedToScheduledMechanic'] for e in rows),
            'unmatchedToScheduledMechanic': sum(e['boss']['unmatchedToScheduledMechanic'] for e in rows),
            'orphanAuraUses': sum(1 for e in rows if e['orphanAura']),
            'schoolMismatchUses': sum(1 for e in rows if e['schoolMismatch']),
            'shieldAbsorbTotal': sum(e['absorb']['shieldAbsorbTotal'] for e in rows),
            'percentDamageReductionTotal': sum(e['absorb']['percentDamageReductionTotal'] for e in rows),
            'healTotal': sum(e['heal']['total'] for e in rows),
            'caveat': skill.caveat, 'cooldownCycleAlignment': alignment})
    skill_rows.sort(key=lambda row: (-row['uses'], row['skillKey']))

    # Patterns: recurring per-player-pull sequences.
    by_player_pull = defaultdict(list)
    for event in events:
        by_player_pull[(event['pullId'], event['caster']['id'])].append(event)
    slot_sequences, mechanic_sets, skill_sets = Counter(), Counter(), Counter()
    for player in players:
        rows = by_player_pull.get((player['pullId'], player['id']), [])
        slot_sequences[tuple(_tokens(rows, 'slotLabel'))] += 1
        mechanic_sets[tuple(sorted(set(_tokens(rows, 'matchedBossAbility'))))] += 1
        skill_sets[_multiset(token.split('@')[0] for token in _tokens(rows, 'slotLabel'))] += 1
    passive_skills = defaultdict(list)
    for episode in passive:
        passive_skills[episode['skillKey']].append(episode)
    orphan_skills = defaultdict(list)
    for event in orphans:
        orphan_skills[event['skillKey']].append(event)
    return {
        'encounterId': encounter['encounterId'], 'classSpec': class_spec, 'role': role,
        'pullCount': len(pulls_with), 'uniquePlayerCount': len({p['identity'] for p in players}),
        'playerPullCount': player_pulls,
        'bossOccurrenceCount': dict(sorted(occurrence_counts.items())),
        'activeUses': len(events), 'categoryBreakdown': categories,
        'orphanAuraObservations': {key: {'observations': len(rows),
                                         'playerPullsObserved': len({(e['pullId'], e['caster']['id']) for e in rows}),
                                         'matchedToScheduledMechanic': sum(
                                             not e['boss']['unmatchedToScheduledMechanic'] for e in rows),
                                         'countedAsActiveUse': False,
                                         'category': rows[0]['category']}
                                   for key, rows in sorted(orphan_skills.items())},
        'passiveObservations': {key: {'episodes': len(rows), 'playerPullsObserved': len({e['pullId'] for e in rows}),
                                      'healTotal': sum(e['healTotal'] for e in rows),
                                      'isPassive': True, 'countedAsActiveUse': False,
                                      'category': rows[0]['category']}
                                for key, rows in sorted(passive_skills.items())},
        'skills': skill_rows, 'mechanicCoverage': mechanics, 'cycleSlotMatrix': matrix,
        'recurringAssignments': sorted(recurring, key=lambda r: (-r['rate'], r['label'], r['skillKey'])),
        'commonPatterns': {
            'slotSequences': _top(slot_sequences, player_pulls, lambda p: list(p)),
            'mechanicSets': _top(mechanic_sets, player_pulls, list),
            'skillSets': _top(skill_sets, player_pulls, _multiset_text)},
    }


def _slot_key(by_pull, slot):
    pull_id, _, ref = slot
    for occ in by_pull[pull_id]['boss']:
        if occ['ref'] == ref:
            return occ['key']
    return None


def row_key_of_match(match):
    if match['alignment'] == 'cycle':
        return match['phaseIndex'], 'cycle', match['cycleIndex'], match['slotIndex'], match['abilityKey']
    return match['phaseIndex'], match['alignment'], 0, match['occurrenceIndex'], match['abilityKey']


def _slot_gaps(encounter, recurring, skill_key, nominal_ms, phase, period_ms):
    """Estimate gaps between assigned slots on the numbered rounds of the primary cycle."""
    labels = {row['label'] for row in recurring if row['skillKey'] == skill_key}
    if not labels or not period_ms or phase not in encounter['slotOffsetsMs']:
        return None
    offsets = encounter['slotOffsetsMs'][phase]
    ordered = []
    for (group, kind, cycle, slot, _), row in encounter['rows'].items():
        if group == phase and kind == 'cycle' and row['label'] in labels and offsets.get(slot) is not None:
            ordered.append(((cycle - 1) * period_ms + offsets[slot], cycle, slot, row['label']))
    ordered.sort()
    if len(ordered) < 2:
        return None
    gaps = [right[0] - left[0] for left, right in zip(ordered, ordered[1:])]
    return {'recurringSlots': [row[3] for row in ordered], 'cycleIndexes': [row[1] for row in ordered],
            'slotIndexes': [row[2] for row in ordered], 'gapsMs': [_number(g) for g in gaps],
            'nominalFits': [None if nominal_ms is None else
                            ('could_be_ready_under_nominal_cd' if nominal_ms <= gap else 'not_ready_under_nominal_cd')
                            for gap in gaps],
            'availabilityBetweenUses': 'conditional_estimate'}


def role_comparison(encounters, catalog):
    """Pooled per-role strategy comparison across all encounters."""
    roles = defaultdict(lambda: {'playerPulls': 0, 'uses': Counter(), 'matched': 0, 'unmatched': 0,
                                 'exposures': 0, 'covered': 0, 'passiveEpisodes': 0})
    for encounter in encounters:
        by_pull = {pull['pullId']: pull for pull in encounter['pulls']}
        covered = set()
        for event in encounter['events']:
            role = event['caster']['role']
            roles[role]['uses'][event['category']] += 1
            roles[role]['unmatched' if event['boss']['unmatchedToScheduledMechanic'] else 'matched'] += 1
            for match in event['boss']['matches']:
                if match['effectiveCoverage']:
                    covered.add((event['pullId'], event['caster']['id'], match['occurrenceRef']))
        for player in encounter['players']:
            data = roles[player['role']]
            data['playerPulls'] += 1
            data['exposures'] += sum(occ['scheduled'] for occ in by_pull[player['pullId']]['boss'])
            data['covered'] += sum(1 for slot in covered if slot[:2] == (player['pullId'], player['id']))
        for episode in encounter['passive']:
            roles[episode['player']['role']]['passiveEpisodes'] += 1
    result = {}
    for role, data in sorted(roles.items(), key=lambda item: str(item[0])):
        pulls = data['playerPulls']
        result[role] = {
            'playerPulls': pulls, 'activeUses': sum(data['uses'].values()),
            'usesByCategory': {cat: data['uses'].get(cat, 0) for cat in catalog.categories},
            'usesPerPlayerPullByCategory': {cat: round(data['uses'].get(cat, 0)/pulls, 3) if pulls else None
                                            for cat in catalog.categories},
            'matchedUses': data['matched'], 'unmatchedToScheduledMechanic': data['unmatched'],
            'scheduledOccurrenceExposures': data['exposures'],
            'occurrencesWithDefensive': data['covered'],
            'coverageRate': rate(data['covered'], data['exposures']), 'passiveEpisodes': data['passiveEpisodes']}
    return result


def build_summary(encounters, catalog, skills_path, include_tanks):
    spec_coverage = {}
    profiles = []
    for encounter in encounters:
        phase, period = _primary_period(encounter)
        specs = sorted({f"{p['class']}:{p['spec']}" for p in encounter['players']})
        for class_spec in specs:
            profiles.append(spec_profile(encounter, class_spec, catalog, phase, period))
        for class_spec in specs:
            row = spec_coverage.setdefault(class_spec, {'classSpec': class_spec, 'role': catalog.spec_roles.get(class_spec),
                                                       'encounters': [], 'playerPulls': 0, 'players': set(),
                                                       'activeUses': Counter(), 'passiveEpisodes': 0})
            members = [p for p in encounter['players'] if f"{p['class']}:{p['spec']}" == class_spec]
            row['encounters'].append(encounter['encounterId'])
            row['playerPulls'] += len(members)
            row['players'].update(p['identity'] for p in members)
            for event in encounter['events']:
                if f"{event['caster']['class']}:{event['caster']['spec']}" == class_spec:
                    row['activeUses'][event['category']] += 1
            row['passiveEpisodes'] += sum(1 for e in encounter['passive']
                                          if f"{e['player']['class']}:{e['player']['spec']}" == class_spec)
    coverage = []
    for class_spec, row in sorted(spec_coverage.items()):
        coverage.append({'classSpec': class_spec, 'role': row['role'], 'encounters': sorted(row['encounters']),
                         'playerPulls': row['playerPulls'], 'uniquePlayerCount': len(row['players']),
                         'activeUsesByCategory': {cat: row['activeUses'].get(cat, 0) for cat in catalog.categories},
                         'passiveEpisodes': row['passiveEpisodes']})
    totals = Counter(event['category'] for encounter in encounters for event in encounter['events'])
    evidence = Counter(event['evidenceType'] for encounter in encounters for event in encounter['events'])
    skipped = Counter(row['classSpec'] for encounter in encounters for row in encounter['skipped'])
    roles = Counter(row['role'] for row in coverage)
    return {
        'schemaVersion': SCHEMA_VERSION, 'skillsFile': paths.display(skills_path), 'season': catalog.document.get('season'),
        'includeTanks': include_tanks,
        'overall': {
            'encounters': [{'encounterId': e['encounterId'], 'encounterName': e['encounterName'],
                            'pullCount': len(e['pulls']), 'playerPulls': len(e['players']),
                            'activeEvents': len(e['events']),
                            'orphanAuraObservations': len(e.get('orphanAuras', ())),
                            'passiveEpisodes': len(e['passive'])}
                           for e in encounters],
            'pullCount': sum(len(e['pulls']) for e in encounters),
            'specCount': len(coverage), 'specCountByRole': dict(sorted(roles.items(), key=lambda i: str(i[0]))),
            'activeEvents': sum(totals.values()),
            'activeEventsByCategory': {cat: totals.get(cat, 0) for cat in catalog.categories},
            'evidenceTypeCounts': {kind: evidence.get(kind, 0) for kind in EVIDENCE_TYPES if kind != 'observed_passive_proc'},
            'orphanAuraObservations': sum(len(e.get('orphanAuras', ())) for e in encounters),
            'passiveEpisodes': sum(len(e['passive']) for e in encounters),
            'unmatchedToScheduledMechanic': sum(event['boss']['unmatchedToScheduledMechanic']
                                                for e in encounters for event in e['events']),
            'skippedPlayersByClassSpec': dict(sorted(skipped.items()))},
        'specCoverage': coverage, 'roleComparison': role_comparison(encounters, catalog),
        'encounters': [{
            'encounterId': e['encounterId'], 'encounterName': e['encounterName'],
            'cyclePeriodMsByPhase': {str(k): _number(v) for k, v in sorted(e['cyclePeriodsMs'].items())},
            'primaryCyclePeriodMs': _number(_primary_period(e)[1]) if _primary_period(e)[1] else None,
            'specProfiles': [p for p in profiles if p['encounterId'] == e['encounterId']]} for e in encounters],
        'epistemicNotes': list(EPISTEMIC_NOTES)}


def build_events(encounters, skills_path):
    raw_dirs = {}
    for encounter in encounters:
        for pull in encounter['pulls']:
            directories = [
                (Path(directory).name, directory)
                for group in pull['supplementaryDirs'].values() for directory in group
            ]
            if pull['rawDir']:
                directories.append((pull['pullId'], pull['rawDir']))
            for prefix, directory in directories:
                if raw_dirs.setdefault(prefix, directory) != directory:
                    raise ValueError(f'Conflicting raw cache paths for evidence prefix {prefix}')
    return {
        'schemaVersion': SCHEMA_VERSION, 'skillsFile': paths.display(skills_path),
        'rawDirectories': dict(sorted(raw_dirs.items())),
        'events': [event for encounter in encounters for event in
                   ({'encounterId': encounter['encounterId'], **row} for row in encounter['events'])],
        'orphanAuraObservations': [event for encounter in encounters for event in
                                   ({'encounterId': encounter['encounterId'], **row}
                                    for row in encounter.get('orphanAuras', ()))],
        'passiveObservations': [row for encounter in encounters for row in
                                ({'encounterId': encounter['encounterId'], **ep} for ep in encounter['passive'])]}


# ---------------------------------------------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------------------------------------------

def _cell(value):
    return str(value).replace('|', r'\|').replace('\n', ' ')


def _line(*values):
    return '| ' + ' | '.join(_cell(value) for value in values) + ' |'


def _pct(value):
    return '—' if value is None else f'{value:.0%}'


def _ms(value):
    if value is None:
        return '—'
    return f'{int(value):,}' if float(value).is_integer() else f'{value:,}'


EVIDENCE_HEADER = 'Evidence (sample ref · full record)'


class _Evidence:
    """First matching active use per grouping, rendered as ``raw ref · events.json pointer``."""

    def __init__(self, events):
        self.first = {}
        self.by_id = {}
        for index, event in enumerate(events['events'] if events else ()):
            spec = f"{event['caster']['class']}:{event['caster']['spec']}"
            self.by_id[event['eventId']] = (index, event)
            for key in (('spec', spec), ('category', event['category']), ('role', event['caster']['role']),
                        ('profile-category', event['encounterId'], spec, event['category']),
                        ('profile-skill', event['encounterId'], spec, event['skillKey'])):
                self.first.setdefault(key, (index, event))

    @staticmethod
    def _cell(found, pointer=None):
        if found is None:
            return f'— · `{pointer}`' if pointer else '—'
        index, event = found
        return f"`{event['ref']}` · `{pointer or f'events.json#/events/{index}'}`"

    def group(self, *key):
        return self._cell(self.first.get(key))

    def ids(self, event_ids, pointer):
        return self._cell(self.by_id.get(event_ids[0]) if event_ids else None, pointer)


def render_report(summary, catalog, events=None):
    overall = summary['overall']
    evidence = _Evidence(events)
    lines = ['# Multi-spec defensive strategy', '',
             f"{overall['pullCount']} pulls across {len(overall['encounters'])} encounters; "
             f"{overall['specCount']} specs ({', '.join(f'{n} {r}' for r, n in overall['specCountByRole'].items())}); "
             f"{overall['activeEvents']:,} active defensive uses and {overall['passiveEpisodes']:,} passive proc episodes "
             f"({overall['unmatchedToScheduledMechanic']:,} active uses matched no scheduled boss mechanic).", '',
             '## Epistemic boundaries', '',
             '- **A skill that was not observed is not unavailable (未知).** Every matrix denominator counts exposures, '
             'not opportunities; whether a cooldown was ready is unknown.',
             '- Headings state the confidence of their values: 现场观察 (observed raw events), 条件推算 (inferred '
             'under stated rules, such as nominal cooldowns or scheduled-slot alignment), 未知 (not established).',
             '- Each table row ends with an evidence cell: the raw `ref` of one active use '
             '(`<pull directory>/<file>#<JSON Pointer>`, prefix mapped by `events.json#/rawDirectories`) and its '
             'record. The full list is every `events.json` `events[]` row of the same spec, category, role or skill '
             '(per encounter in spec sections); matrix rows point to their `eventIds` in `summary.json`.']
    lines.extend(f'- {note}' for note in summary['epistemicNotes'])
    lines.extend(['', '## Spec coverage (现场观察)', '',
                  _line('Spec', 'Role', 'Encounters', 'Player-pulls', 'Unique players', *catalog.categories,
                        'Passive episodes', EVIDENCE_HEADER),
                  _line(*(['---'] * 5 + ['---:'] * (len(catalog.categories) + 1) + ['---']))])
    for row in summary['specCoverage']:
        lines.append(_line(row['classSpec'], row['role'], ', '.join(map(str, row['encounters'])), row['playerPulls'],
                           row['uniquePlayerCount'], *(row['activeUsesByCategory'][c] for c in catalog.categories),
                           row['passiveEpisodes'], evidence.group('spec', row['classSpec'])))
    lines.extend(['', '## Six-category breakdown (active uses; 现场观察)', '',
                  _line('Category', 'Uses', EVIDENCE_HEADER), _line('---', '---:', '---')])
    for category, count in overall['activeEventsByCategory'].items():
        lines.append(_line(category, count, evidence.group('category', category)))
    lines.extend(['', '## Healer versus DPS (uses 现场观察; scheduled occurrences 条件推算：排程识别)', '',
                  _line('Role', 'Player-pulls', 'Active uses', *(f'{c} / pull' for c in catalog.categories),
                        'Exposures with a defensive', 'Passive episodes', EVIDENCE_HEADER),
                  _line(*(['---'] + ['---:'] * (len(catalog.categories) + 4) + ['---']))])
    for role, row in summary['roleComparison'].items():
        lines.append(_line(role, row['playerPulls'], row['activeUses'],
                           *(row['usesPerPlayerPullByCategory'][c] for c in catalog.categories),
                           f"{row['occurrencesWithDefensive']}/{row['scheduledOccurrenceExposures']} "
                           f"({_pct(row['coverageRate'])})", row['passiveEpisodes'], evidence.group('role', role)))
    for encounter_index, encounter in enumerate(summary['encounters']):
        lines.extend(['', f"## {encounter['encounterName']} ({encounter['encounterId']})", ''])
        period = encounter['primaryCyclePeriodMs']
        lines.append(f"Primary cycle period (条件推算：周期拟合): {_ms(period)} ms." if period
                     else 'No cycle period detected.')
        for profile_index, profile in enumerate(encounter['specProfiles']):
            pointer = f'summary.json#/encounters/{encounter_index}/specProfiles/{profile_index}'
            lines.extend(_render_profile(profile, evidence, pointer))
    lines.append('')
    return '\n'.join(lines)


def _render_profile(profile, evidence, pointer):
    encounter, spec = profile['encounterId'], profile['classSpec']
    lines = ['', f"### {spec} ({profile['role']})", '',
             f"{profile['pullCount']} pulls, {profile['uniquePlayerCount']} unique players, "
             f"{profile['playerPullCount']} player-pulls, {profile['activeUses']} active uses.", '',
             'Active uses by category (现场观察; matched/unmatched 条件推算：机制时间窗对齐):', '']
    lines.extend([_line('Category', 'Uses', 'Per player-pull', 'Matched', 'Unmatched', EVIDENCE_HEADER),
                  _line('---', '---:', '---:', '---:', '---:', '---')])
    for category, row in profile['categoryBreakdown'].items():
        if row['uses']:
            lines.append(_line(category, row['uses'], row['perPlayerPullAvg'], row['matchedUses'], row['unmatchedUses'],
                               evidence.group('profile-category', encounter, spec, category)))
    skills_used = [row for row in profile['skills']]
    if skills_used:
        lines.extend(['', 'Skills (uses and observed reuse 现场观察; cooldown cycles 条件推算：名义 CD):', '',
                      _line('Skill', 'Category', 'Uses', 'Nominal CD (ms)', 'Observed reuse median (ms)',
                            'Cycles per CD', 'Min cycles between uses', 'Matched', EVIDENCE_HEADER),
                      _line('---', '---', '---:', '---:', '---:', '---:', '---:', '---:', '---')])
        for row in skills_used:
            align_ = row['cooldownCycleAlignment']
            observed = align_['observedReuseMs']
            lines.append(_line(row['skillName'] + (' (rotation)' if row['rotational'] else ''), row['category'], row['uses'],
                               _ms(row['nominalCooldownMs']), _ms(observed['median']) if observed else '—',
                               align_.get('cooldownCycles', '—'), align_.get('minCyclesBetweenUses', '—'),
                               row['matchedUses'], evidence.group('profile-skill', encounter, spec, row['skillKey'])))
        lines.append('')
        lines.append('Cooldown availability between uses is a `conditional_estimate` (nominal cooldown only).')
    columns = [row['skillKey'] for row in profile['skills'] if not row['rotational']][:MATRIX_SKILL_COLUMNS]
    if columns and profile['cycleSlotMatrix']:
        lines.extend(['', 'Cycle / slot matrix (条件推算：排程槽位对齐). Cells: players observed using the skill on '
                      'that occurrence / exposures (players × scheduled occurrences). 0 or · means no use was '
                      'observed; whether the skill was ready is unknown (未知).', '',
                      _line('Slot', 'Mechanic', 'Median offset (ms)', 'Any defensive', *columns, EVIDENCE_HEADER),
                      _line(*(['---', '---', '---:', '---:'] + ['---:'] * len(columns) + ['---']))])
        for index, row in enumerate(profile['cycleSlotMatrix']):
            cells = [f"{row['skills'][c]['players']}/{row['exposures']}" if c in row['skills'] else '·'
                     for c in columns]
            lines.append(_line(row['label'], row['abilityName'], _ms(row['offsetMs']['median']),
                               f"{row['playersWithAnyDefensive']}/{row['exposures']}", *cells,
                               evidence.ids(row['eventIds'], f'{pointer}/cycleSlotMatrix/{index}/eventIds')))
    if profile['recurringAssignments']:
        lines.extend(['', 'Recurring assignments (observed on at least half of the exposures; 条件推算：排程槽位对齐):', ''])
        lines.extend(f"- {row['skillKey']} on {row['label']} {row['abilityName']}: {row['players']}/{row['exposures']} "
                     f"— {evidence.ids(row['eventIds'], f'{pointer}/recurringAssignments/{index}/eventIds')}"
                     for index, row in enumerate(profile['recurringAssignments'][:12]))
    patterns = profile['commonPatterns']['mechanicSets']
    if patterns:
        lines.extend(['', 'Common per-pull assignment sets (skill@mechanic, presence only; rotation skills excluded):', ''])
        lines.extend(f"- {', '.join(row['pattern']) or '(none)'}: {row['supportPlayerPulls']} player-pulls "
                     f"({_pct(row['shareOfPlayerPulls'])})" for row in patterns)
    if profile.get('orphanAuraObservations'):
        lines.extend(['', 'Unattributed aura observations (no logged cast; not counted as active uses):', ''])
        lines.extend(f"- {key}: {row['observations']} observations in {row['playerPullsObserved']} player-pulls"
                     for key, row in profile['orphanAuraObservations'].items())
    if profile['passiveObservations']:
        lines.extend(['', 'Passive observations (not counted as active uses):', ''])
        lines.extend(f"- {key}: {row['episodes']} episodes in {row['playerPullsObserved']} pulls"
                     for key, row in profile['passiveObservations'].items())
    return lines


# ---------------------------------------------------------------------------------------------------------------
# Entry points
# ---------------------------------------------------------------------------------------------------------------

def read_manifest(path):
    document = _read_json(path)
    entries = document['bosses'] if isinstance(document, dict) else document
    for entry in entries:
        if 'bossDir' not in entry:
            raise ValueError(f'Manifest entry without bossDir: {entry}')
    return entries


def run(boss_dirs, output, *, manifest=None, skills_path=SKILLS_FILE, include_tanks=False):
    """Analyze the boss directories (and manifest entries) and write the three outputs to ``output``."""
    specs = [{'bossDir': directory} for directory in boss_dirs]
    if manifest:
        specs.extend(read_manifest(manifest))
    if not specs:
        raise ValueError('Provide --boss-dir or --manifest')
    output = paths.resolve(output).resolve()
    if output.exists():
        raise ValueError(f'Output already exists: {output}')
    catalog = Catalog.load(skills_path)
    encounters = [load_encounter(spec, catalog, include_tanks=include_tanks) for spec in specs]
    ids = [encounter['encounterId'] for encounter in encounters]
    if len(set(ids)) != len(ids):
        raise ValueError(f'The same encounter was supplied more than once: {ids}')
    encounters.sort(key=lambda encounter: encounter['encounterId'])
    summary = build_summary(encounters, catalog, skills_path, include_tanks)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as staging:
        destination = Path(staging)/'analysis'
        destination.mkdir()
        events = build_events(encounters, skills_path)
        write_json(destination/'summary.json', summary)
        write_json(destination/'events.json', events)
        (destination/'report.md').write_text(render_report(summary, catalog, events), encoding='utf-8')
        destination.rename(output)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--boss-dir', nargs='+', default=(), help='boss_timeline output directories')
    parser.add_argument('--manifest', help='JSON list of {encounterId, bossDir, pullDirs}')
    parser.add_argument('--output', required=True, help='new directory for summary.json, events.json and report.md')
    parser.add_argument('--skills', default=SKILLS_FILE, help='defensive skill table (knowledge/defensive-skills.json)')
    parser.add_argument('--include-tanks', action='store_true', help='also analyze tank specs (default: DPS and healers)')
    args = parser.parse_args()
    try:
        run(args.boss_dir, args.output, manifest=args.manifest, skills_path=args.skills,
            include_tanks=args.include_tanks)
    except (ValueError, OSError) as error:
        parser.error(str(error))


if __name__ == '__main__':
    main()
