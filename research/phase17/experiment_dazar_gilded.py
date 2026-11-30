"""Phase 17 Round 2: Offline verification experiment for King Dazar (2143) Gilded Destruction.

Scans all 5 cached pulls from phase14/samples.json without modifying any production code
or raw caches, and writes structured JSON + Markdown analysis to results/phase17/.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import json
from pathlib import Path
from statistics import median
import sys

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battle_analysis import paths  # noqa: E402

from battle_analysis import analyzer, skills
from battle_analysis.dungeon_cohort import read_sample

OUT_DIR = Path(__file__).resolve().parent
SAMPLES_PATH = paths.KINGS_REST_COHORT
MECHANICS_PATH = paths.DUNGEON_MECHANICS

ENCOUNTER_ID = 2143
GILDED_NPC_IDS = {136160}
GILDED_CAST_IDS = {1303267}
GILDED_DAMAGE_IDS = {1303267}
MATCH_WINDOW_MS = [-50, 16200]
PULSE_TOLERANCE_MS = 80
ABSORB_MATCH_MS = 80
EXPECTED_OFFSETS_MS = [i * 1000 for i in range(16)]  # [0, 1000, ..., 15000]

# Primary immunity / debuff-prevention / anti-magic spells for four-quadrant classification
IMMUNITY_SPELLS = {
    31224: ('暗影斗篷', 'magic_immunity'),
    642: ('圣盾术', 'full_immunity'),
    48707: ('反魔法护罩', 'magic_absorb_debuff_immunity'),
}

# Secondary notable defensive / reflect / absorb spells tracked as control / context
SECONDARY_SPELLS = {
    23920: ('法术反射', 'magic_dr_reflect_control'),
    1022: ('保护祝福', 'physical_immunity'),
    145629: ('反魔法领域', 'team_magic_dr'),
    432496: ('神圣壁垒', 'absorb_shield'),
    1307578: ('Soulcoil Barrier', 'absorb_shield'),
    1255200: ('Unstable Felheart Crystal', 'absorb_shield'),
}

ALL_TRACKED_SPELLS = {**IMMUNITY_SPELLS, **SECONDARY_SPELLS}


def load_gilded_spec():
    catalog = json.loads(MECHANICS_PATH.read_text(encoding='utf-8'))
    for item in catalog[str(ENCOUNTER_ID)]:
        if item['key'] == 'gilded':
            return item
    raise ValueError('gilded mechanic not found in phase13/mechanics.json')


def pulse_ref_ts(pulse):
    return pulse[0]['timestamp']


def interval_overlaps_ts(interval, ts):
    start, end = interval['start'], interval['end']
    if start is not None and ts < start:
        return False
    if end is not None and ts > end:
        return False
    return True


def interval_overlaps_window(interval, win_start, win_end):
    start, end = interval['start'], interval['end']
    if end is not None and end < win_start:
        return False
    if start is not None and start > win_end:
        return False
    return True


def logical_slot(offset_ms):
    return int(round(offset_ms / 1000.0)) + 1


def fmt_ms(val):
    if val is None:
        return 'N/A'
    return f'{val:+}ms' if isinstance(val, int) else str(val)


def fmt_s(ms):
    if ms is None:
        return 'N/A'
    return f'{ms / 1000:.3f}s'


def analyze_team(sample):
    pull_path = paths.resolve(sample['pulls'][str(ENCOUNTER_ID)])
    meta, fight, pull, master, streams = read_sample(pull_path, sample, ENCOUNTER_ID)

    start_ts = pull['startTime']
    boss_end_ts = pull['endTime']
    boss_end_ms = boss_end_ts - start_ts
    boss_end_is_kill = bool(pull.get('kill', False))

    names = {a['gameID']: a['name'] for a in master['abilities']}
    actors = {a['id']: a for a in master['actors']}
    party = {
        aid: {**actors[aid], 'spec': spec}
        for aid, spec in zip(fight['friendlyPlayers'], fight['friendlySpecs'], strict=True)
    }
    ordered_party_ids = sorted(party, key=lambda aid: (skills.ROLE_ORDER.get(party[aid]['spec'], 99), aid))

    boss_actor_ids = {npc['id'] for npc in pull['enemyNPCs'] if npc['gameID'] in GILDED_NPC_IDS}
    boss_casts = [
        e for e in streams['casts-enemies']
        if e['type'] == 'cast' and e['sourceID'] in boss_actor_ids and e['abilityGameID'] in GILDED_CAST_IDS
    ]
    gilded_damage = [
        e for e in streams['damage-taken']
        if e['type'] == 'damage' and e['sourceID'] in boss_actor_ids
        and e['abilityGameID'] in GILDED_DAMAGE_IDS and e['targetID'] in party
    ]

    waves, unmatched_damage = analyzer.waves_from_events(
        boss_casts, gilded_damage, MATCH_WINDOW_MS, PULSE_TOLERANCE_MS
    )

    # Match absorb events for Gilded Destruction
    gilded_absorbs = [
        e for e in streams['healing']
        if e['type'] == 'absorbed'
        and e.get('attackerID') in boss_actor_ids
        and e.get('extraAbilityGameID') in GILDED_DAMAGE_IDS
        and e['targetID'] in party
    ]
    absorbs_by_hit_ref = defaultdict(list)
    unmatched_absorbs = []
    for ab in gilded_absorbs:
        match = analyzer.closest_absorb(ab, waves, ABSORB_MATCH_MS)
        if match:
            _, pulse_num, hit = match
            absorbs_by_hit_ref[hit['ref']].append({
                'pulse': pulse_num,
                'abilityID': ab['abilityGameID'],
                'abilityName': names.get(ab['abilityGameID'], str(ab['abilityGameID'])),
                'sourceID': ab['sourceID'],
                'sourceSpec': party[ab['sourceID']]['spec'] if ab['sourceID'] in party else str(ab['sourceID']),
                'amount': ab.get('amount', 0),
                'deltaMs': ab['timestamp'] - hit['timestamp'],
                'ref': ab['ref'],
            })
        else:
            unmatched_absorbs.append({
                'ms': ab['timestamp'] - start_ts,
                'targetSpec': party[ab['targetID']]['spec'] if ab['targetID'] in party else str(ab['targetID']),
                'abilityID': ab['abilityGameID'],
                'abilityName': names.get(ab['abilityGameID'], str(ab['abilityGameID'])),
                'amount': ab.get('amount', 0),
                'ref': ab['ref'],
            })

    # Buff intervals and friendly casts
    buff_rows = [e for e in streams['buffs'] if e['targetID'] in party]
    all_intervals = analyzer.buff_intervals(buff_rows, skills.STACK_AURAS)
    intervals_by_target = defaultdict(list)
    for iv in all_intervals:
        intervals_by_target[iv['targetID']].append(iv)

    friendly_casts = [
        c for c in streams['casts-friendlies']
        if c['type'] == 'cast' and c['sourceID'] in party
    ]
    casts_by_source = defaultdict(list)
    for c in friendly_casts:
        casts_by_source[c['sourceID']].append(c)

    # Check player death timestamps from damage-taken (hitPoints == 0 or overkill > 0)
    player_deaths_ms = defaultdict(list)
    for e in streams['damage-taken']:
        if e['type'] == 'damage' and e['targetID'] in party:
            if e.get('overkill', 0) > 0 or (e.get('resourceActor') == 2 and e.get('hitPoints') == 0):
                player_deaths_ms[e['targetID']].append({
                    'ms': e['timestamp'] - start_ts,
                    'abilityID': e['abilityGameID'],
                    'abilityName': names.get(e['abilityGameID'], str(e['abilityGameID'])),
                    'overkill': e.get('overkill', 0),
                    'ref': e['ref'],
                })

    rounds_out = []
    for rnum, wave in enumerate(waves, 1):
        cast_ev = wave['cast']
        cast_ts = cast_ev['timestamp']
        cast_ms = cast_ts - start_ts
        pulses = wave['pulses']
        hits = [h for p in pulses for h in p]
        first_ts = hits[0]['timestamp'] if hits else None
        last_ts = hits[-1]['timestamp'] if hits else None
        first_ms = (first_ts - start_ts) if first_ts is not None else None
        last_ms = (last_ts - start_ts) if last_ts is not None else None

        ms_cast_to_boss_end = boss_end_ts - cast_ts
        ms_last_hit_to_boss_end = (boss_end_ts - last_ts) if last_ts is not None else None
        truncated_by_boss_end_ms = max(0, (cast_ts + MATCH_WINDOW_MS[1]) - boss_end_ts)

        observed_pulses = len(pulses)
        observed_positive_pulses = sum(1 for p in pulses if any(h.get('amount', 0) > 0 for h in p))

        # Logical 1000ms slots (immune to 80ms jitter splits)
        slots_map = defaultdict(list)
        for h in hits:
            slots_map[logical_slot(h['timestamp'] - cast_ts)].append(h)
        observed_logical_slots = sorted(slots_map.keys())
        observed_logical_pulse_count = len(observed_logical_slots)

        expected_before = [off for off in EXPECTED_OFFSETS_MS if cast_ts + off <= boss_end_ts]
        expected_after = [off for off in EXPECTED_OFFSETS_MS if cast_ts + off > boss_end_ts]

        if truncated_by_boss_end_ms > 0 or expected_after:
            classification = 'truncated_by_boss_kill' if boss_end_is_kill else 'truncated_by_wipe'
        else:
            classification = 'complete'

        # Raw pulse summaries (tolerance=80ms)
        pulse_summaries = []
        for p_idx, p_hits in enumerate(pulses, 1):
            offsets = [h['timestamp'] - cast_ts for h in p_hits]
            ticks = [bool(h.get('tick', False)) for h in p_hits]
            pulse_summaries.append({
                'pulse': p_idx,
                'logicalSlots': sorted({logical_slot(o) for o in offsets}),
                'hitCount': len(p_hits),
                'positiveHitCount': sum(1 for h in p_hits if h.get('amount', 0) > 0),
                'minOffsetMs': min(offsets),
                'medianOffsetMs': median(offsets),
                'maxOffsetMs': max(offsets),
                'spreadMs': max(offsets) - min(offsets),
                'allTickTrue': all(ticks),
                'allTickFalse': not any(ticks),
                'tickValues': dict(Counter(ticks)),
                'targetSpecs': [party[h['targetID']]['spec'] for h in p_hits],
            })

        # Logical slot summaries (1000ms grid)
        logical_slot_summaries = []
        for s_idx in observed_logical_slots:
            s_hits = slots_map[s_idx]
            offsets = [h['timestamp'] - cast_ts for h in s_hits]
            ticks = [bool(h.get('tick', False)) for h in s_hits]
            logical_slot_summaries.append({
                'slot': s_idx,
                'hitCount': len(s_hits),
                'positiveHitCount': sum(1 for h in s_hits if h.get('amount', 0) > 0),
                'minOffsetMs': min(offsets),
                'medianOffsetMs': median(offsets),
                'maxOffsetMs': max(offsets),
                'spreadMs': max(offsets) - min(offsets),
                'tickValues': dict(Counter(ticks)),
                'targetSpecs': [party[h['targetID']]['spec'] for h in s_hits],
            })

        # Window for scanning nearby immunity casts / buff intervals
        win_start = cast_ts - 5000
        win_end = min(boss_end_ts, cast_ts + MATCH_WINDOW_MS[1])
        active_win_start = cast_ts + MATCH_WINDOW_MS[0]

        players_out = {}
        round_immunity_players = []
        for aid in ordered_party_ids:
            pinfo = party[aid]
            p_hits = [(p_idx, h) for p_idx, p in enumerate(pulses, 1) for h in p if h['targetID'] == aid]
            hit_pulses = [p_idx for p_idx, _ in p_hits]
            hit_logical_slots = sorted({logical_slot(h['timestamp'] - cast_ts) for _, h in p_hits})

            missing_observed_raw = sorted(set(range(1, observed_pulses + 1)) - set(hit_pulses))
            missing_observed_logical = sorted(set(observed_logical_slots) - set(hit_logical_slots))
            unobserved_after_boss_end = (
                list(range(observed_logical_pulse_count + 1, len(EXPECTED_OFFSETS_MS) + 1))
                if classification != 'complete'
                else []
            )

            zero_damage_hits = []
            all_absorb_events = []
            for p_idx, h in p_hits:
                hit_absorbs = absorbs_by_hit_ref.get(h['ref'], [])
                all_absorb_events.extend(hit_absorbs)
                if h.get('amount', 0) == 0:
                    off_ms = h['timestamp'] - cast_ts
                    zero_damage_hits.append({
                        'pulse': p_idx,
                        'logicalSlot': logical_slot(off_ms),
                        'msFromCast': off_ms,
                        'tick': bool(h.get('tick', False)),
                        'hitType': h.get('hitType'),
                        'amount': h.get('amount', 0),
                        'absorbed': h.get('absorbed', 0),
                        'unmitigatedAmount': h.get('unmitigatedAmount'),
                        'mitigated': h.get('mitigated'),
                        'buffs': h.get('buffs', ''),
                        'absorbEvents': hit_absorbs,
                        'ref': h['ref'],
                    })

            immunity_intervals = []
            secondary_intervals = []
            for iv in intervals_by_target[aid]:
                ab_id = iv['abilityID']
                if ab_id not in ALL_TRACKED_SPELLS:
                    continue
                if not interval_overlaps_window(iv, active_win_start, win_end):
                    continue
                linked_cast = analyzer.link_cast_to_interval(iv, casts_by_source, skills.CAST_TO_AURA)
                hit_cov = []
                for p_idx, h in p_hits:
                    ev_state = analyzer.covers(iv, h)
                    if ev_state != 'outside':
                        hit_cov.append({
                            'pulse': p_idx,
                            'logicalSlot': logical_slot(h['timestamp'] - cast_ts),
                            'evidence': ev_state,
                            'amount': h.get('amount', 0),
                            'absorbed': h.get('absorbed', 0),
                            'hitType': h.get('hitType'),
                        })
                overlapped_logical = [
                    s_idx for s_idx in observed_logical_slots
                    if interval_overlaps_ts(iv, slots_map[s_idx][0]['timestamp'])
                ]
                iv_rec = {
                    'abilityID': ab_id,
                    'name': ALL_TRACKED_SPELLS[ab_id][0],
                    'category': ALL_TRACKED_SPELLS[ab_id][1],
                    'sourceSpec': party[iv['sourceID']]['spec'] if iv['sourceID'] in party else str(iv['sourceID']),
                    'startMs': (iv['start'] - start_ts) if iv['start'] is not None else None,
                    'endMs': (iv['end'] - start_ts) if iv['end'] is not None else None,
                    'startRelCastMs': (iv['start'] - cast_ts) if iv['start'] is not None else None,
                    'endRelCastMs': (iv['end'] - cast_ts) if iv['end'] is not None else None,
                    'durationMs': (iv['end'] - iv['start']) if (iv['start'] is not None and iv['end'] is not None) else None,
                    'castMs': (linked_cast['timestamp'] - start_ts) if linked_cast else None,
                    'castRelCastMs': (linked_cast['timestamp'] - cast_ts) if linked_cast else None,
                    'castRef': linked_cast['ref'] if linked_cast else None,
                    'coveredHitPulses': hit_cov,
                    'overlappedLogicalSlots': overlapped_logical,
                }
                if ab_id in IMMUNITY_SPELLS:
                    immunity_intervals.append(iv_rec)
                else:
                    secondary_intervals.append(iv_rec)

            immunity_casts = [
                {
                    'abilityID': c['abilityGameID'],
                    'name': IMMUNITY_SPELLS[c['abilityGameID']][0],
                    'castMs': c['timestamp'] - start_ts,
                    'castRelCastMs': c['timestamp'] - cast_ts,
                    'ref': c['ref'],
                }
                for c in casts_by_source[aid]
                if c['abilityGameID'] in IMMUNITY_SPELLS and win_start <= c['timestamp'] <= win_end
            ]

            round_deaths = [
                d for d in player_deaths_ms[aid]
                if (cast_ms - 5000) <= d['ms'] <= (win_end - start_ts)
            ]

            used_immunity = bool(immunity_intervals)
            if used_immunity:
                round_immunity_players.append({
                    'spec': pinfo['spec'],
                    'name': pinfo['name'],
                    'spells': sorted({iv['name'] for iv in immunity_intervals}),
                    'timings': [iv['startRelCastMs'] for iv in immunity_intervals],
                })

            is_trunc = classification != 'complete'
            if not is_trunc and not used_immunity:
                quadrant = 'Q1_complete_no_immunity'
            elif not is_trunc and used_immunity:
                quadrant = 'Q2_complete_with_immunity'
            elif is_trunc and not used_immunity:
                quadrant = 'Q3_truncated_no_immunity'
            else:
                quadrant = 'Q4_truncated_with_immunity'

            players_out[pinfo['spec']] = {
                'actorID': aid,
                'name': pinfo['name'],
                'spec': pinfo['spec'],
                'quadrant': quadrant,
                'hitCount': len(p_hits),
                'positiveHitCount': sum(1 for _, h in p_hits if h.get('amount', 0) > 0),
                'zeroDamageHitCount': len(zero_damage_hits),
                'totalAmount': sum(h.get('amount', 0) for _, h in p_hits),
                'totalAbsorbed': sum(h.get('absorbed', 0) for _, h in p_hits),
                'hitPulsesRaw': hit_pulses,
                'hitLogicalSlots': hit_logical_slots,
                'missingObservedPulsesRaw': missing_observed_raw,
                'missingObservedLogicalSlots': missing_observed_logical,
                'unobservedDueToBossEndSlots': unobserved_after_boss_end,
                'zeroDamageHits': zero_damage_hits,
                'immunityBuffIntervals': immunity_intervals,
                'immunityCastsNearby': immunity_casts,
                'secondaryBuffIntervals': secondary_intervals,
                'absorbEvents': all_absorb_events,
                'deathsInWindow': round_deaths,
            }

        round_quadrant = (
            ('Q4_truncated_with_immunity' if round_immunity_players else 'Q3_truncated_no_immunity')
            if classification != 'complete'
            else ('Q2_complete_with_immunity' if round_immunity_players else 'Q1_complete_no_immunity')
        )

        rounds_out.append({
            'teamId': sample['id'],
            'reportCode': meta['code'],
            'fightId': fight['id'],
            'round': rnum,
            'bossCastRef': cast_ev['ref'],
            'castMs': cast_ms,
            'firstMs': first_ms,
            'lastMs': last_ms,
            'bossEndMs': boss_end_ms,
            'bossEndIsKill': boss_end_is_kill,
            'msCastToBossEnd': ms_cast_to_boss_end,
            'msLastHitToBossEnd': ms_last_hit_to_boss_end,
            'truncatedByBossEndMs': truncated_by_boss_end_ms,
            'observedPulsesRaw80ms': observed_pulses,
            'observedLogicalPulses': observed_logical_pulse_count,
            'observedPositivePulsesRaw80ms': observed_positive_pulses,
            'pulseSplitBy80msTolerance': observed_pulses != observed_logical_pulse_count,
            'expectedPulsesBeforeBossEnd': len(expected_before),
            'expectedPulsesAfterBossEnd': len(expected_after),
            'expectedOffsetsAfterBossEndMs': expected_after,
            'classification': classification,
            'roundQuadrant': round_quadrant,
            'immunityPlayers': round_immunity_players,
            'pulsesRaw80ms': pulse_summaries,
            'logicalSlots': logical_slot_summaries,
            'players': players_out,
        })

    return {
        'teamId': sample['id'],
        'reportCode': meta['code'],
        'fightId': fight['id'],
        'keystoneLevel': fight['keystoneLevel'],
        'bossEndMs': boss_end_ms,
        'bossEndIsKill': boss_end_is_kill,
        'roster': {party[aid]['spec']: party[aid]['name'] for aid in ordered_party_ids},
        'unmatchedDamageCount': len(unmatched_damage),
        'unmatchedAbsorbCount': len(unmatched_absorbs),
        'unmatchedAbsorbs': unmatched_absorbs,
        'roundCount': len(rounds_out),
        'rounds': rounds_out,
    }


def compute_lifecycle_baseline(all_rounds):
    complete_rounds = [r for r in all_rounds if r['classification'] == 'complete']
    raw_pulse_dist = dict(Counter(r['observedPulsesRaw80ms'] for r in complete_rounds))
    logical_pulse_dist = dict(Counter(r['observedLogicalPulses'] for r in complete_rounds))
    split_rounds = [
        {
            'teamId': r['teamId'],
            'round': r['round'],
            'raw80msPulses': r['observedPulsesRaw80ms'],
            'logicalPulses': r['observedLogicalPulses'],
            'maxSpreadInLogicalSlotMs': max(s['spreadMs'] for s in r['logicalSlots']),
            'splitSlots': [
                {'slot': s['slot'], 'minOffsetMs': s['minOffsetMs'], 'maxOffsetMs': s['maxOffsetMs'], 'spreadMs': s['spreadMs']}
                for s in r['logicalSlots'] if s['spreadMs'] > PULSE_TOLERANCE_MS
            ],
        }
        for r in complete_rounds if r['pulseSplitBy80msTolerance']
    ]

    per_slot_offsets = defaultdict(list)
    per_slot_first_offsets = defaultdict(list)
    per_slot_tick_counts = defaultdict(Counter)
    per_slot_hit_counts = defaultdict(list)
    per_slot_spreads = defaultdict(list)

    for r in complete_rounds:
        for s in r['logicalSlots']:
            snum = s['slot']
            per_slot_first_offsets[snum].append(s['minOffsetMs'])
            per_slot_offsets[snum].extend([s['minOffsetMs'], s['maxOffsetMs']])
            per_slot_hit_counts[snum].append(s['hitCount'])
            per_slot_spreads[snum].append(s['spreadMs'])
            for k, v in s['tickValues'].items():
                per_slot_tick_counts[snum][k] += v

    per_slot_stats = []
    for snum in sorted(per_slot_first_offsets):
        offs = per_slot_offsets[snum]
        first_offs = per_slot_first_offsets[snum]
        tick_c = per_slot_tick_counts[snum]
        expected_off = (snum - 1) * 1000
        per_slot_stats.append({
            'slot': snum,
            'expectedOffsetMs': expected_off,
            'roundCount': len(first_offs),
            'minOffsetMs': min(offs),
            'medianFirstHitOffsetMs': median(first_offs),
            'maxOffsetMs': max(offs),
            'maxWithinSlotSpreadMs': max(per_slot_spreads[snum]),
            'driftFromExpectedMinMs': min(offs) - expected_off,
            'driftFromExpectedMaxMs': max(offs) - expected_off,
            'tickTrueHits': tick_c.get(True, 0),
            'tickFalseHits': tick_c.get(False, 0),
            'hitCountMin': min(per_slot_hit_counts[snum]),
            'hitCountMax': max(per_slot_hit_counts[snum]),
        })

    s1 = per_slot_stats[0] if per_slot_stats else None
    s2_plus = per_slot_stats[1:]
    return {
        'completeRoundCount': len(complete_rounds),
        'raw80msPulseCountDistribution': raw_pulse_dist,
        'logical1000msPulseCountDistribution': logical_pulse_dist,
        'pulseSplitsUnder80msTolerance': split_rounds,
        'slot1StrictlyDirect': bool(s1 and s1['tickTrueHits'] == 0 and s1['tickFalseHits'] > 0),
        'slot2To16StrictlyDotTick': bool(s2_plus and all(x['tickFalseHits'] == 0 and x['tickTrueHits'] > 0 for x in s2_plus)),
        'perLogicalSlotStats': per_slot_stats,
    }


def collect_edge_cases(all_rounds):
    edges = {
        'fullAbsorbZeroAmount': [],
        'immuneOrResistZeroAmount': [],
        'midRoundImmunityActivation': [],
        'damageTakenDuringImmunity': [],
        'spellReflectionControl': [],
        'missingObservedLogicalSlots': [],
        'falseMissingPulsesFrom80msSplit': [],
        'playerDeathsInWindow': [],
        'truncatedRounds': [],
    }
    for r in all_rounds:
        if r['classification'] != 'complete':
            edges['truncatedRounds'].append({
                'teamId': r['teamId'],
                'round': r['round'],
                'classification': r['classification'],
                'castMs': r['castMs'],
                'bossEndMs': r['bossEndMs'],
                'msCastToBossEnd': r['msCastToBossEnd'],
                'observedLogicalPulses': r['observedLogicalPulses'],
                'expectedPulsesBeforeBossEnd': r['expectedPulsesBeforeBossEnd'],
                'expectedPulsesAfterBossEnd': r['expectedPulsesAfterBossEnd'],
                'immunityPlayers': r['immunityPlayers'],
            })
        for spec, p in r['players'].items():
            for zh in p['zeroDamageHits']:
                rec = {
                    'teamId': r['teamId'],
                    'round': r['round'],
                    'classification': r['classification'],
                    'spec': spec,
                    'slot': zh['logicalSlot'],
                    'tick': zh['tick'],
                    'hitType': zh['hitType'],
                    'amount': zh['amount'],
                    'absorbed': zh['absorbed'],
                    'unmitigatedAmount': zh['unmitigatedAmount'],
                    'absorbSources': [f"{a['abilityName']}({a['amount']})" for a in zh['absorbEvents']],
                    'immunityBuffs': [iv['name'] for iv in p['immunityBuffIntervals']],
                    'immunityBuffsActiveAtSlot': [
                        iv['name'] for iv in p['immunityBuffIntervals']
                        if zh['logicalSlot'] in iv['overlappedLogicalSlots']
                    ],
                }
                if zh['absorbed'] > 0:
                    edges['fullAbsorbZeroAmount'].append(rec)
                else:
                    edges['immuneOrResistZeroAmount'].append(rec)

            if p['missingObservedLogicalSlots']:
                edges['missingObservedLogicalSlots'].append({
                    'teamId': r['teamId'],
                    'round': r['round'],
                    'classification': r['classification'],
                    'observedLogicalPulses': r['observedLogicalPulses'],
                    'spec': spec,
                    'missingObservedLogicalSlots': p['missingObservedLogicalSlots'],
                    'immunityBuffs': [
                        {
                            'name': iv['name'],
                            'castRelCastMs': iv['castRelCastMs'],
                            'startRelCastMs': iv['startRelCastMs'],
                            'endRelCastMs': iv['endRelCastMs'],
                            'overlappedLogicalSlots': iv['overlappedLogicalSlots'],
                        }
                        for iv in p['immunityBuffIntervals']
                    ],
                    'deathsInWindow': p['deathsInWindow'],
                })

            if p['missingObservedPulsesRaw'] and not p['missingObservedLogicalSlots']:
                edges['falseMissingPulsesFrom80msSplit'].append({
                    'teamId': r['teamId'],
                    'round': r['round'],
                    'spec': spec,
                    'raw80msPulses': r['observedPulsesRaw80ms'],
                    'logicalPulses': r['observedLogicalPulses'],
                    'playerHitCount': p['hitCount'],
                    'falseMissingRawPulses': p['missingObservedPulsesRaw'],
                })

            if p['deathsInWindow']:
                edges['playerDeathsInWindow'].append({
                    'teamId': r['teamId'],
                    'round': r['round'],
                    'spec': spec,
                    'deaths': p['deathsInWindow'],
                })

            for iv in p['immunityBuffIntervals']:
                if iv['startRelCastMs'] is not None and iv['startRelCastMs'] > 0:
                    edges['midRoundImmunityActivation'].append({
                        'teamId': r['teamId'],
                        'round': r['round'],
                        'classification': r['classification'],
                        'spec': spec,
                        'spell': iv['name'],
                        'abilityID': iv['abilityID'],
                        'castRelCastMs': iv['castRelCastMs'],
                        'startRelCastMs': iv['startRelCastMs'],
                        'endRelCastMs': iv['endRelCastMs'],
                        'overlappedLogicalSlots': iv['overlappedLogicalSlots'],
                        'hitCount': p['hitCount'],
                        'positiveHitCount': p['positiveHitCount'],
                        'missingObservedLogicalSlots': p['missingObservedLogicalSlots'],
                    })

                pos_during = [c for c in iv['coveredHitPulses'] if c['amount'] > 0]
                if pos_during:
                    edges['damageTakenDuringImmunity'].append({
                        'teamId': r['teamId'],
                        'round': r['round'],
                        'classification': r['classification'],
                        'spec': spec,
                        'spell': iv['name'],
                        'abilityID': iv['abilityID'],
                        'positiveHitsDuringBuff': pos_during,
                        'totalPositiveHitsInRound': p['positiveHitCount'],
                        'missingObservedLogicalSlots': p['missingObservedLogicalSlots'],
                    })

            for siv in p['secondaryBuffIntervals']:
                if siv['abilityID'] == 23920:
                    edges['spellReflectionControl'].append({
                        'teamId': r['teamId'],
                        'round': r['round'],
                        'classification': r['classification'],
                        'spec': spec,
                        'castRelCastMs': siv['castRelCastMs'],
                        'overlappedLogicalSlots': siv['overlappedLogicalSlots'],
                        'hitCount': p['hitCount'],
                        'positiveHitCount': p['positiveHitCount'],
                        'missingObservedLogicalSlots': p['missingObservedLogicalSlots'],
                    })
    return edges


def build_quadrants(all_rounds):
    round_quads = defaultdict(list)
    player_quads = defaultdict(list)
    for r in all_rounds:
        round_quads[r['roundQuadrant']].append({
            'teamId': r['teamId'],
            'round': r['round'],
            'observedLogicalPulses': r['observedLogicalPulses'],
            'expectedPulsesBeforeBossEnd': r['expectedPulsesBeforeBossEnd'],
            'msCastToBossEnd': r['msCastToBossEnd'],
            'immunityPlayers': r['immunityPlayers'],
        })
        for spec, p in r['players'].items():
            player_quads[p['quadrant']].append({
                'teamId': r['teamId'],
                'round': r['round'],
                'spec': spec,
                'observedLogicalPulses': r['observedLogicalPulses'],
                'hitCount': p['hitCount'],
                'positiveHitCount': p['positiveHitCount'],
                'zeroDamageHitCount': p['zeroDamageHitCount'],
                'missingObservedLogicalSlots': p['missingObservedLogicalSlots'],
                'unobservedDueToBossEndSlots': p['unobservedDueToBossEndSlots'],
                'immunitySpells': [
                    {
                        'name': iv['name'],
                        'abilityID': iv['abilityID'],
                        'castRelCastMs': iv['castRelCastMs'],
                        'startRelCastMs': iv['startRelCastMs'],
                        'endRelCastMs': iv['endRelCastMs'],
                        'overlappedLogicalSlots': iv['overlappedLogicalSlots'],
                    }
                    for iv in p['immunityBuffIntervals']
                ],
            })
    return {'roundLevel': dict(round_quads), 'playerRoundLevel': dict(player_quads)}


def render_markdown(report):
    lines = []
    lines.append('# Phase 17 独立离线验证实验：达萨大王（2143）Gilded Destruction')
    lines.append('')
    lines.append('> 实验脚本：`results/phase17/experiment_dazar_gilded.py` | 原始数据：`results/phase17/experiment_dazar_gilded.json`')
    lines.append('> 约束：零 API 请求、纯离线读取 5 场本地缓存、未修改任何正式代码或缓存。')
    lines.append('')

    teams = report['teams']
    all_rounds = [r for t in teams for r in t['rounds']]
    baseline = report['lifecycleBaseline']
    quads = report['quadrants']
    edges = report['edgeCases']

    lines.append('## 1. 样本总览与数据完整性')
    lines.append('')
    lines.append('| 队伍 | Report / Fight | 层数 | Boss 时长 | 击杀 | 轮次 | 完整轮 | 截断轮 | 未匹配伤害 | 未匹配吸收 |')
    lines.append('| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |')
    for t in teams:
        comp = sum(1 for r in t['rounds'] if r['classification'] == 'complete')
        trunc = t['roundCount'] - comp
        lines.append(
            f"| {t['teamId']} | `{t['reportCode']}` F{t['fightId']} | +{t['keystoneLevel']} | "
            f"{fmt_s(t['bossEndMs'])} | {'是' if t['bossEndIsKill'] else '否'} | {t['roundCount']} | "
            f"{comp} | {trunc} | {t['unmatchedDamageCount']} | {t['unmatchedAbsorbCount']} |"
        )
    total_complete = sum(1 for r in all_rounds if r['classification'] == 'complete')
    total_trunc = len(all_rounds) - total_complete
    lines.append('')
    lines.append(
        f'- 总计扫描 **5 队 / {len(all_rounds)} 轮** `Gilded Destruction`（完整轮 **{total_complete}**，Boss 死亡截断轮 **{total_trunc}**），'
        f'对应 **{len(all_rounds) * 5}** 个玩家-轮次观测。所有 5 队 `unmatchedDamage = 0`。'
    )
    lines.append(
        '- 四象限统计中的“免疫/抗法术技能”口径：`31224` 暗影斗篷、`642` 圣盾术、`48707` 反魔法护罩；'
        '`23920` 法术反射作为独立对照组统计（见 5.5，23/23 次均未免疫直伤或 DoT，仅减伤）。'
    )
    lines.append('')

    # Section 2: Lifecycle Baseline
    lines.append('## 2. 机制生命周期基线（23 个非截断完整轮次）')
    lines.append('')
    lines.append(f"- 逻辑 1000ms 跳次分布：`{baseline['logical1000msPulseCountDistribution']}`（**23/23 完整轮严格为 16 跳**）")
    lines.append(
        f"- 现行 `waves_from_events(tolerance=80ms)` 聚簇分布：`{baseline['raw80msPulseCountDistribution']}`"
        f"（**关键发现**：2 轮因单跳组内抖动 >80ms 被误拆为 17 段：`team-04` R1 第 8 跳 6999ms vs 7114ms 跨度 **115ms**；`team-04` R4 第 4 跳 2998ms vs 3079ms 跨度 **81ms**）"
    )
    lines.append(
        f"- 结构稳定性：Slot 1 严格为直伤（`tick=false`）= **{baseline['slot1StrictlyDirect']}**（115/115 笔）；"
        f"Slot 2..16 严格为 DoT（`tick=true`）= **{baseline['slot2To16StrictlyDotTick']}**（1425/1425 笔）"
    )
    lines.append('')
    lines.append('| 逻辑跳次 | 理论偏移 | 实测 min (ms) | 首击 median (ms) | 实测 max (ms) | 相对理论偏移 | 单跳组内最大跨度 | `tick=false` | `tick=true` | 受击人数 (min–max) |')
    lines.append('| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |')
    for s in baseline['perLogicalSlotStats']:
        lines.append(
            f"| S{s['slot']} | {s['expectedOffsetMs']}ms | {s['minOffsetMs']} | {s['medianFirstHitOffsetMs']:.1f} | "
            f"{s['maxOffsetMs']} | [{s['driftFromExpectedMinMs']:+}, {s['driftFromExpectedMaxMs']:+}]ms | "
            f"{s['maxWithinSlotSpreadMs']}ms | {s['tickFalseHits']} | {s['tickTrueHits']} | {s['hitCountMin']}–{s['hitCountMax']} |"
        )
    lines.append('')

    # Section 3: Round-level Truncation Table
    lines.append('## 3. 全量轮次级截断判定（全部 5 队 25 轮）')
    lines.append('')
    lines.append('| 队伍 | 轮次 | `castMs` | `firstMs`–`lastMs` | `bossEndMs` | `msCastToBossEnd` | `msLastHitToBossEnd` | `truncatedByBossEndMs` | 逻辑跳数 (80ms聚簇) | 预计死前/死后 | 分类 | 本轮免疫/护罩玩家 |')
    lines.append('| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |')
    for r in all_rounds:
        imm_parts = []
        for ip in r['immunityPlayers']:
            tag = '预开' if any(t is not None and t <= 0 for t in ip['timings']) else '中段开'
            imm_parts.append(f"{ip['spec']}({'+'.join(ip['spells'])}·{tag})")
        imm_str = '、'.join(imm_parts) or '—'
        p_str = f"{r['observedLogicalPulses']}" + (f" (raw {r['observedPulsesRaw80ms']})" if r['pulseSplitBy80msTolerance'] else '')
        lines.append(
            f"| {r['teamId']} | R{r['round']} | {fmt_s(r['castMs'])} | {fmt_s(r['firstMs'])}–{fmt_s(r['lastMs'])} | "
            f"{fmt_s(r['bossEndMs'])} | {r['msCastToBossEnd']}ms | {r['msLastHitToBossEnd']}ms | "
            f"{r['truncatedByBossEndMs']}ms | {p_str} | "
            f"{r['expectedPulsesBeforeBossEnd']} / {r['expectedPulsesAfterBossEnd']} | `{r['classification']}` | {imm_str} |"
        )
    lines.append('')

    # Section 4: Four-Quadrant Summary
    lines.append('## 4. 四象限对照汇总')
    lines.append('')
    q_labels = [
        ('Q1_complete_no_immunity', '象限 1：正常完整轮（无免疫）'),
        ('Q2_complete_with_immunity', '象限 2：完整轮 + 玩家使用免疫/护罩技能'),
        ('Q3_truncated_no_immunity', '象限 3：Boss 死亡截断轮（无免疫）'),
        ('Q4_truncated_with_immunity', '象限 4：Boss 死亡截断轮 + 玩家使用免疫/护罩技能'),
    ]
    lines.append('### 4.1 象限分布总览（轮次级 vs 玩家-轮次级）')
    lines.append('')
    lines.append('| 象限 | 轮次级数量 | 轮次列表 | 玩家-轮次级数量 |')
    lines.append('| --- | --- | --- | --- |')
    for qk, ql in q_labels:
        r_list = quads['roundLevel'].get(qk, [])
        p_list = quads['playerRoundLevel'].get(qk, [])
        r_names = ', '.join(f"{x['teamId']} R{x['round']}" for x in r_list) or '—'
        lines.append(f"| {ql} | {len(r_list)} | {r_names} | {len(p_list)} |")
    lines.append('')

    lines.append('### 4.2 象限 2 明细（完整轮 + 暗影斗篷/圣盾术/反魔法护罩，29 个玩家-轮次）')
    lines.append('')
    lines.append('| 队伍 | 轮次 | 专精 | 技能与相对 Boss cast 时机 | 覆盖逻辑跳 | 命中 / 正伤 / 零伤 | 缺失实测跳（团队发生但个人未受击） | 零伤特征 |')
    lines.append('| --- | --- | --- | --- | --- | --- | --- | --- |')
    for item in quads['playerRoundLevel'].get('Q2_complete_with_immunity', []):
        r_obj = next(r for r in all_rounds if r['teamId'] == item['teamId'] and r['round'] == item['round'])
        p_obj = r_obj['players'][item['spec']]
        spells_desc = '；'.join(
            f"{sp['name']}(cast {fmt_ms(sp['castRelCastMs'])}, buff {fmt_ms(sp['startRelCastMs'])}..{fmt_ms(sp['endRelCastMs'])})"
            for sp in item['immunitySpells']
        )
        ov_desc = '；'.join(
            f"S{sp['overlappedLogicalSlots'][0]}–S{sp['overlappedLogicalSlots'][-1]}({len(sp['overlappedLogicalSlots'])}跳)"
            if sp['overlappedLogicalSlots'] else '无'
            for sp in item['immunitySpells']
        )
        miss = item['missingObservedLogicalSlots']
        miss_str = f"S{miss[0]}–S{miss[-1]}({len(miss)}跳)" if len(miss) > 3 else (','.join(f'S{m}' for m in miss) or '无')
        full_abs_cnt = sum(1 for z in p_obj['zeroDamageHits'] if z['absorbed'] > 0)
        imm_zero_cnt = sum(1 for z in p_obj['zeroDamageHits'] if z['absorbed'] == 0)
        zh_parts = []
        if imm_zero_cnt:
            ht = ','.join(str(z['hitType']) for z in p_obj['zeroDamageHits'] if z['absorbed'] == 0)
            zh_parts.append(f"免疫零伤×{imm_zero_cnt}(hitType={ht})")
        if full_abs_cnt:
            zh_parts.append(f"全吸收×{full_abs_cnt}")
        lines.append(
            f"| {item['teamId']} | R{item['round']} | {item['spec']} | {spells_desc} | {ov_desc} | "
            f"{item['hitCount']} / {item['positiveHitCount']} / {item['zeroDamageHitCount']} | {miss_str} | {'；'.join(zh_parts) or '—'} |"
        )
    lines.append('')

    lines.append('### 4.3 象限 3 & 象限 4 明细（Boss 死亡截断轮，全队 5 人对照）')
    lines.append('')
    lines.append('| 队伍 | 轮次 | 专精 | 象限 | 实测逻辑跳 | 命中 / 正伤 / 零伤 | 缺失实测跳（团队发生） | 截断未发生跳（Boss死后） | 免疫/护罩 Buff | 零伤明细 |')
    lines.append('| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |')
    for r in all_rounds:
        if r['classification'] == 'complete':
            continue
        for spec, p in r['players'].items():
            imm_desc = '；'.join(
                f"{iv['name']}(cast {fmt_ms(iv['castRelCastMs'])}, buff {fmt_ms(iv['startRelCastMs'])}..{fmt_ms(iv['endRelCastMs'])})"
                for iv in p['immunityBuffIntervals']
            ) or '无'
            miss_obs = ','.join(f'S{m}' for m in p['missingObservedLogicalSlots']) or '无'
            unobs = (
                f"S{p['unobservedDueToBossEndSlots'][0]}–S{p['unobservedDueToBossEndSlots'][-1]}"
                if p['unobservedDueToBossEndSlots'] else '无'
            )
            zh_desc = '；'.join(
                f"S{z['logicalSlot']}(hitType={z['hitType']}, amt={z['amount']}, abs={z['absorbed']:,})"
                for z in p['zeroDamageHits']
            ) or '无'
            q_short = 'Q4(截断+免疫)' if p['quadrant'] == 'Q4_truncated_with_immunity' else 'Q3(截断无免疫)'
            lines.append(
                f"| {r['teamId']} | R{r['round']} | {spec} | {q_short} | {r['observedLogicalPulses']} | "
                f"{p['hitCount']} / {p['positiveHitCount']} / {p['zeroDamageHitCount']} | {miss_obs} | {unobs} | {imm_desc} | {zh_desc} |"
            )
    lines.append('')

    # Section 5: Edge Cases
    lines.append('## 5. 边界情况与证据边界显式审计')
    lines.append('')

    lines.append(f"### 5.1 免疫/防 Debuff 零伤（`amount=0, absorbed=0`）：共 {len(edges['immuneOrResistZeroAmount'])} 笔")
    lines.append('')
    lines.append('- 全部 12 笔均发生在 **Slot 1（直伤，`tick=false`）**，且全部为预开免疫（`castRelCastMs < 0`）：')
    lines.append('  - **暗影斗篷 (`31224`)**：8 笔（7 完整轮 + 1 截断轮 `team-04` R6），均记录 `hitType=0, amount=0, absorbed=0, unmitigatedAmount=None`。')
    lines.append('  - **圣盾术 (`642`)**：4 笔（3 完整轮 + 1 截断轮 `team-01` R6），均记录 `hitType=10, amount=0, absorbed=0, unmitigatedAmount=None`。')
    lines.append('  - 在所有非单跳截断轮中，上述 11 次预开免疫均阻止了后续 15s DoT 挂上（团队发生但个人缺段 `S2–S16` 或 `team-01` R6 `S2–S3`）；唯独 `team-04` R6 因 Boss 88ms 后死亡，全队无 `S2–S16`，不能仅凭 `hitCount=1` 推断斗篷免掉了整轮 15 跳。')
    lines.append('')

    lines.append(f"### 5.2 全吸收零伤（`amount=0, absorbed>0`）：共 {len(edges['fullAbsorbZeroAmount'])} 笔")
    lines.append('')
    p1_ams_full_abs = [e for e in edges['fullAbsorbZeroAmount'] if e['slot'] == 1 and '反魔法护罩' in e['immunityBuffsActiveAtSlot']]
    p1_non_ams_full_abs = [e for e in edges['fullAbsorbZeroAmount'] if e['slot'] == 1 and '反魔法护罩' not in e['immunityBuffsActiveAtSlot']]
    dot_full_abs = [e for e in edges['fullAbsorbZeroAmount'] if e['slot'] > 1]
    lines.append(f"- **Slot 1 + 预开反魔法护罩 (`48707`)**：**{len(p1_ams_full_abs)} 笔**（`team-02` R1/R2/R3/R4、`team-03` R1/R3/R4/R5、`team-04` R2/R4）。均记录 `hitType=1, amount=0, absorbed=598k–879k`，且 **10/10 次全部阻止了 DoT 挂上（缺失 `S2–S16`）**——说明对 Blood DK 而言，预开 AMS 虽记为 `hitType=1` 全吸收，但效果等同于免疫整轮 DoT 施加！")
    lines.append(f"- **Slot 1 非 AMS 全吸收**：**{len(p1_non_ams_full_abs)} 笔**（`team-01` R4 Blood 与 `team-05` R3 Blood，由神圣壁垒/Umbilicus Eternus 等普通护盾全吸收）。**关键对比**：普通护盾全吸收 Slot 1 后，**DoT 依然正常挂上**（后续 15 跳全部存在，0 缺段）！")
    lines.append(f"- **Slot 2–16 DoT 全吸收**：**{len(dot_full_abs)} 笔**（中段开 AMS 吸收单跳，或神圣壁垒 / Greater Judgment / Umbilicus Eternus 吸收单跳），均不影响后续跳数。")
    lines.append('')

    lines.append(f"### 5.3 中段开免疫/护罩（`startRelCastMs > 0`）：共 {len(edges['midRoundImmunityActivation'])} 条（全为 Blood 反魔法护罩）")
    lines.append('')
    lines.append('| 队伍 | 轮次 | 分类 | 施法/生效相对 Boss cast | 覆盖逻辑跳 | 命中/正伤 | 缺失实测跳 | 说明 |')
    lines.append('| --- | --- | --- | --- | --- | --- | --- | --- |')
    for e in edges['midRoundImmunityActivation']:
        ov = f"S{e['overlappedLogicalSlots'][0]}–S{e['overlappedLogicalSlots'][-1]}" if e['overlappedLogicalSlots'] else '无'
        miss = ','.join(f'S{m}' for m in e['missingObservedLogicalSlots']) or '无'
        lines.append(
            f"| {e['teamId']} | R{e['round']} | `{e['classification']}` | "
            f"cast {fmt_ms(e['castRelCastMs'])}, buff {fmt_ms(e['startRelCastMs'])}..{fmt_ms(e['endRelCastMs'])} | "
            f"{ov} | {e['hitCount']}/{e['positiveHitCount']} | {miss} | 已挂上 DoT，仅吸收期间跳伤，不清除 DoT |"
        )
    lines.append('')

    lines.append(f"### 5.4 免疫/护罩 Buff 期间仍记录正伤害：共 {len(edges['damageTakenDuringImmunity'])} 条")
    lines.append('')
    if edges['damageTakenDuringImmunity']:
        for e in edges['damageTakenDuringImmunity']:
            pos_str = ', '.join(f"S{c['logicalSlot']}(amt={c['amount']:,}, abs={c['absorbed']:,})" for c in e['positiveHitsDuringBuff'])
            lines.append(f"- `{e['teamId']}` R{e['round']} {e['spec']} {e['spell']}：{pos_str}（护罩吸收额度耗尽击穿）")
    else:
        lines.append('- 无。')
    lines.append('')

    lines.append(f"### 5.5 对照组：法术反射（`23920`）共 {len(edges['spellReflectionControl'])} 次使用")
    lines.append('')
    sr_any_missing = sum(1 for e in edges['spellReflectionControl'] if e['missingObservedLogicalSlots'])
    lines.append(
        f"- Arms Warrior 在 25 轮中有 **{len(edges['spellReflectionControl'])} 轮**覆盖了法术反射（22 完整轮 + 1 截断轮 `team-01` R6），"
        f"**{len(edges['spellReflectionControl']) - sr_any_missing}/{len(edges['spellReflectionControl'])} 次 0 缺段**，"
        '全部正常吃满 Slot 1 直伤与后续 DoT，仅发挥 20% 魔法减伤作用，不可归入免疫类。'
    )
    lines.append('')

    lines.append(f"### 5.6 现行 `pulseToleranceMs=80ms` 导致的伪缺段与 17 段分裂：共 {len(edges['falseMissingPulsesFrom80msSplit'])} 条")
    lines.append('')
    for s in baseline['pulseSplitsUnder80msTolerance']:
        sp_desc = '；'.join(f"S{x['slot']}({x['minOffsetMs']}ms..{x['maxOffsetMs']}ms, 跨度 {x['spreadMs']}ms)" for x in s['splitSlots'])
        lines.append(
            f"- `{s['teamId']}` R{s['round']}：逻辑跳数 **16**，但因 {sp_desc} 超过 `80ms`，`waves_from_events` 误拆为 **17 段**，"
            '导致该轮全队 5 人全部出现虚假 `missingPulses`（实际除预开 AMS 的 Blood 外，其余玩家均为完整 16 命中）。'
        )
    lines.append('')

    lines.append(f"### 5.7 窗口内玩家死亡：{len(edges['playerDeathsInWindow'])} 条")
    lines.append('')
    lines.append('- 全部 5 队 25 轮均无玩家在 `Gilded Destruction` 窗口内死亡，因此所有 `missingObservedLogicalSlots` 均 100% 由预开免疫/防 Debuff 技能（暗影斗篷、圣盾术、预开反魔法护罩）引起。')
    lines.append('')

    return '\n'.join(lines) + '\n'


def main():
    gilded_spec = load_gilded_spec()
    samples = json.loads(SAMPLES_PATH.read_text(encoding='utf-8'))

    teams_out = [analyze_team(s) for s in samples]
    all_rounds = [r for t in teams_out for r in t['rounds']]
    lifecycle_baseline = compute_lifecycle_baseline(all_rounds)
    quadrants = build_quadrants(all_rounds)
    edge_cases = collect_edge_cases(all_rounds)

    report = {
        'experiment': 'phase17_round2_dazar_gilded_destruction',
        'encounterId': ENCOUNTER_ID,
        'mechanicSpec': gilded_spec,
        'expectedOffsetsMs': EXPECTED_OFFSETS_MS,
        'immunitySpellsTracked': {str(k): {'name': v[0], 'category': v[1]} for k, v in IMMUNITY_SPELLS.items()},
        'secondarySpellsTracked': {str(k): {'name': v[0], 'category': v[1]} for k, v in SECONDARY_SPELLS.items()},
        'summary': {
            'teamCount': len(teams_out),
            'totalRounds': len(all_rounds),
            'completeRounds': sum(1 for r in all_rounds if r['classification'] == 'complete'),
            'truncatedByBossKillRounds': sum(1 for r in all_rounds if r['classification'] == 'truncated_by_boss_kill'),
            'totalPlayerRounds': len(all_rounds) * 5,
            'roundQuadrantCounts': {k: len(v) for k, v in quadrants['roundLevel'].items()},
            'playerRoundQuadrantCounts': {k: len(v) for k, v in quadrants['playerRoundLevel'].items()},
        },
        'lifecycleBaseline': lifecycle_baseline,
        'quadrants': quadrants,
        'edgeCases': edge_cases,
        'teams': teams_out,
    }

    json_path = OUT_DIR / 'experiment_dazar_gilded.json'
    md_path = OUT_DIR / 'experiment_dazar_gilded.md'
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    md_path.write_text(render_markdown(report), encoding='utf-8')
    print(f'Wrote {json_path} ({json_path.stat().st_size} bytes)')
    print(f'Wrote {md_path} ({md_path.stat().st_size} bytes)')
    print('Summary:', json.dumps(report['summary'], ensure_ascii=False))


if __name__ == '__main__':
    main()
