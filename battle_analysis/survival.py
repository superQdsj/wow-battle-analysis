"""Offline analysis of lethal damage, cheat-death triggers, and battle rez events."""
from collections import defaultdict

from . import analyzer, skills

BATTLE_REZ_SPELLS = {
    61999: 'Raise Ally',
    20484: 'Rebirth',
    391054: 'Intercession',
    20707: 'Soulstone',
}

CHEAT_DEATH_ABSORB_SPELLS = {
    114556: 'Purgatory',
    45181: 'Cheat Death',
    66235: 'Ardent Defender',
}

CHEAT_DEATH_AURA_SPELLS = {
    116888: 'Shroud of Purgatory',
    45182: 'Cheating Death',
}

MISSING_DATA_NOTES = [
    'No WCL Deaths stream cached; player death is inferred from lethal damage / overkill / HP==0 and/or battle rez casts.',
    'No WCL Debuffs stream cached; player debuff state is only partially observable via DamageTaken and Healing streams.',
]

DEATH_STRIP_BOUNDARY_MS = 10
ABSORB_MATCH_WINDOW_MS = 50
REZ_MATCH_WINDOW_MS = 30000
CHEAT_DEATH_FOLLOWUP_LETHAL_MS = 10000


def has_target_hp(event):
    """Return True only when the event carries valid target hitPoints and maxHitPoints."""
    expected_actor = 1 if event.get('sourceID') == event.get('targetID') else 2
    max_hp = event.get('maxHitPoints')
    return (
        event.get('resourceActor') == expected_actor
        and 'hitPoints' in event
        and 'maxHitPoints' in event
        and event['hitPoints'] is not None
        and max_hp is not None
        and max_hp > 0
    )


def _hp_pct(event):
    if not has_target_hp(event):
        return None
    return round(event['hitPoints'] / event['maxHitPoints'] * 100, 2)


def _mitigation_pct(hit):
    mitigated = hit.get('mitigated', 0) or 0
    unmit = hit.get('unmitigatedAmount')
    if unmit is not None and unmit > 0:
        return round(mitigated / unmit * 100, 2)
    denom = (
        (hit.get('amount', 0) or 0)
        + (hit.get('absorbed', 0) or 0)
        + mitigated
        + (hit.get('overkill', 0) or 0)
    )
    if denom > 0:
        return round(mitigated / denom * 100, 2)
    return None


def _is_lethal_damage(event):
    if (event.get('overkill') or 0) > 0:
        return True
    return has_target_hp(event) and event['hitPoints'] == 0 and (event.get('amount') or 0) > 0


def _matching_absorbs(hit, healing_absorbs_by_target, tolerance_ms=ABSORB_MATCH_WINDOW_MS):
    pid = hit['targetID']
    ts = hit['timestamp']
    out = []
    for ev in healing_absorbs_by_target.get(pid, ()):
        if abs(ev['timestamp'] - ts) > tolerance_ms:
            continue
        if ev.get('attackerID') is not None and ev['attackerID'] != hit.get('sourceID'):
            continue
        if ev.get('extraAbilityGameID') is not None and ev['extraAbilityGameID'] != hit.get('abilityGameID'):
            continue
        out.append(ev)
    return out


def _is_cheat_death_trigger(event, matching_absorbs):
    if not (
        has_target_hp(event)
        and event['hitPoints'] == 1
        and (event.get('absorbed') or 0) > 0
        and (event.get('overkill') or 0) == 0
    ):
        return False
    return any(ab['abilityGameID'] in CHEAT_DEATH_ABSORB_SPELLS for ab in matching_absorbs)


def _active_defensives_for_hit(hit, intervals_by_target, casts_by_source, party, actors, names):
    pid = hit['targetID']
    buff_tokens = {tok for tok in (hit.get('buffs') or '').split('.') if tok}
    watched = skills.AURAS.keys() | skills.SUPPORT
    results = []
    for interval in intervals_by_target.get(pid, ()):
        aid = interval['abilityID']
        if aid not in watched:
            continue
        cov = analyzer.covers(interval, hit)
        if cov == 'outside':
            end = interval['end']
            if str(aid) in buff_tokens and end is not None and 0 < hit['timestamp'] - end <= DEATH_STRIP_BOUNDARY_MS:
                cov = 'snapshot_and_death_strip_boundary'
        if cov in {'outside', 'unknown'}:
            continue
        cast = analyzer.link_cast_to_interval(interval, casts_by_source, skills.CAST_TO_AURA)
        is_def = aid in skills.AURAS
        src_id = interval['sourceID']
        results.append({
            'category': 'defensive' if is_def else 'support',
            'abilityID': aid,
            'label': skills.AURAS[aid][0] if is_def else names.get(aid, str(aid)),
            'role': skills.AURAS[aid][1] if is_def else 'support',
            'sourceID': src_id,
            'sourceName': actors.get(src_id, {}).get('name'),
            'sourceSpec': party[src_id]['spec'] if src_id in party else None,
            'coverageEvidence': cov,
            'castRef': cast['ref'] if cast else None,
            'buffRefs': [e['ref'] for e in interval['events']],
        })
    results.sort(key=lambda row: (0 if row['category'] == 'defensive' else 1, row['abilityID'], row['sourceID']))
    return results


def _collect_mechanic_context(ts, start, lo_ms, hi_ms, mechanic_results, enemy_casts, actors, names):
    """Collect configured mechanic windows and enemy casts within [ts + lo_ms, ts + hi_ms] (or half-open)."""
    rel_lo = (ts - start) + lo_ms
    rel_hi = (ts - start) + hi_ms
    win_rows = []
    if mechanic_results:
        for item in mechanic_results:
            result = item[0] if isinstance(item, tuple) else item
            mkey = result.get('key')
            for win in result.get('windows', ()):
                w_start = win['firstMs'] if win.get('firstMs') is not None else win.get('anchorMs')
                w_end = win['lastMs'] if win.get('lastMs') is not None else win.get('anchorMs')
                if w_start is None or w_end is None:
                    continue
                if w_start <= rel_hi and w_end >= rel_lo:
                    row = {
                        'mechanic': win.get('mechanic', mkey),
                        'occurrence': win.get('occurrence'),
                        'priority': win.get('priority'),
                        'firstMs': win.get('firstMs'),
                        'lastMs': win.get('lastMs'),
                        'anchorMs': win.get('anchorMs'),
                    }
                    if win.get('anchorRef'):
                        row['anchorRef'] = win['anchorRef']
                    win_rows.append(row)
    cast_rows = []
    for cast in enemy_casts:
        delta = cast['timestamp'] - ts
        if lo_ms <= delta <= hi_ms:
            cast_rows.append({
                'ref': cast['ref'],
                'msFromBossStart': cast['timestamp'] - start,
                'deltaMs': delta,
                'sourceID': cast['sourceID'],
                'sourceName': actors.get(cast['sourceID'], {}).get('name'),
                'abilityID': cast['abilityGameID'],
                'abilityName': names.get(cast['abilityGameID'], str(cast['abilityGameID'])),
            })
    return {'mechanicWindows': win_rows, 'enemyCasts': cast_rows}


def _last_hp_before(pid, ts, trigger_ref, hp_timeline_by_target, start):
    """Find the latest event with valid target HP strictly prior to the trigger event."""
    candidates = hp_timeline_by_target.get(pid, ())
    best = None
    for ev in candidates:
        if ev['ref'] == trigger_ref:
            break
        if ev['timestamp'] > ts:
            break
        if ev['timestamp'] == ts and trigger_ref is None:
            break
        best = ev
    if best is None:
        return None
    return {
        'ref': best['ref'],
        'type': best['type'],
        'msFromBossStart': best['timestamp'] - start,
        'deltaMs': best['timestamp'] - ts,
        'hitPoints': best['hitPoints'],
        'maxHitPoints': best['maxHitPoints'],
        'hpPct': _hp_pct(best),
    }


def analyze_survival(
    loaded,
    mechanic_results=None,
    *,
    pre_window_ms=5000,
    post_window_ms=5000,
    context_window_ms=15000,
):
    """Analyze lethal damage, cheat-death triggers, and battle rez events offline."""
    _, fight, pull, master, streams = loaded
    start, end = pull['startTime'], pull['endTime']
    names = {ability['gameID']: ability['name'] for ability in master['abilities']}
    actors = {actor['id']: actor for actor in master['actors']}
    party = {
        actor_id: {**actors[actor_id], 'spec': spec}
        for actor_id, spec in zip(fight['friendlyPlayers'], fight['friendlySpecs'], strict=True)
    }

    def actor_name(aid):
        if aid is None:
            return None
        return actors.get(aid, {}).get('name')

    def ability_name(aid):
        if aid is None:
            return None
        return (
            BATTLE_REZ_SPELLS.get(aid)
            or CHEAT_DEATH_ABSORB_SPELLS.get(aid)
            or CHEAT_DEATH_AURA_SPELLS.get(aid)
            or names.get(aid, str(aid))
        )

    # Index friendly casts, enemy casts, buffs, damage-taken, healing
    friendly_casts = [
        e for e in streams['casts-friendlies']
        if e['type'] == 'cast' and e['sourceID'] in party
    ]
    casts_by_source = defaultdict(list)
    for cast in friendly_casts:
        casts_by_source[cast['sourceID']].append(cast)

    enemy_casts = [e for e in streams['casts-enemies'] if e['type'] == 'cast']

    buff_rows = [e for e in streams['buffs'] if e['targetID'] in party]
    intervals = analyzer.buff_intervals(buff_rows, skills.STACK_AURAS)
    intervals_by_target = defaultdict(list)
    for interval in intervals:
        intervals_by_target[interval['targetID']].append(interval)

    damage_by_target = defaultdict(list)
    hp_missing_count = 0
    hp_missing_positive_count = 0
    for ev in streams['damage-taken']:
        if ev['type'] != 'damage' or ev['targetID'] not in party:
            continue
        damage_by_target[ev['targetID']].append(ev)
        if not has_target_hp(ev):
            hp_missing_count += 1
            if (ev.get('amount') or 0) > 0:
                hp_missing_positive_count += 1

    heals_by_target = defaultdict(list)
    absorbs_by_target = defaultdict(list)
    aura_removals_by_target = defaultdict(list)
    for ev in streams['healing']:
        tid = ev.get('targetID')
        if tid not in party:
            continue
        kind = ev['type']
        if kind == 'heal':
            heals_by_target[tid].append(ev)
        elif kind == 'absorbed':
            absorbs_by_target[tid].append(ev)
        elif kind in {'removedebuff', 'removebuff'} and ev.get('abilityGameID') in CHEAT_DEATH_AURA_SPELLS:
            aura_removals_by_target[tid].append(ev)
    for ev in streams['buffs']:
        tid = ev.get('targetID')
        if tid in party and ev['type'] in {'removedebuff', 'removebuff'} and ev.get('abilityGameID') in CHEAT_DEATH_AURA_SPELLS:
            aura_removals_by_target[tid].append(ev)
    for tid in aura_removals_by_target:
        aura_removals_by_target[tid].sort(key=lambda e: e['timestamp'])

    # Combined HP timeline per target (damage + heal events with valid target HP)
    hp_timeline_by_target = {}
    for pid in party:
        combined = [
            ev for ev in (*damage_by_target[pid], *heals_by_target[pid])
            if has_target_hp(ev)
        ]
        combined.sort(key=lambda e: e['timestamp'])
        hp_timeline_by_target[pid] = combined

    # Battle rez casts targeting party members
    battle_rez_casts = [
        c for c in friendly_casts
        if c['abilityGameID'] in BATTLE_REZ_SPELLS and c.get('targetID') in party
    ]
    rez_by_target = defaultdict(list)
    for rez in battle_rez_casts:
        rez_by_target[rez['targetID']].append(rez)

    # First pass: detect lethal_damage and cheat_death_trigger from damage-taken
    raw_triggers = []
    lethal_by_target = defaultdict(list)
    for pid in party:
        for ev in damage_by_target[pid]:
            if _is_lethal_damage(ev):
                raw_triggers.append(('lethal_damage', pid, ev, _matching_absorbs(ev, absorbs_by_target)))
                lethal_by_target[pid].append(ev)
            else:
                matched_abs = _matching_absorbs(ev, absorbs_by_target)
                if _is_cheat_death_trigger(ev, matched_abs):
                    raw_triggers.append(('cheat_death_trigger', pid, ev, matched_abs))

    # Cross-check battle rez casts without a prior lethal_damage within [0, 30000ms]
    unmatched_rez_casts = []
    for rez in battle_rez_casts:
        tid = rez['targetID']
        rez_ts = rez['timestamp']
        has_prior_lethal = any(
            0 <= rez_ts - lethal_ev['timestamp'] <= REZ_MATCH_WINDOW_MS
            for lethal_ev in lethal_by_target.get(tid, ())
        )
        if not has_prior_lethal:
            unmatched_rez_casts.append(rez)
            raw_triggers.append(('suspected_death_rez_only', tid, rez, []))

    raw_triggers.sort(key=lambda item: (item[2]['timestamp'], item[1]))

    events = []
    for event_type, pid, anchor, matched_abs in raw_triggers:
        ts = anchor['timestamp']
        is_hit = event_type in {'lethal_damage', 'cheat_death_trigger'}
        trigger_ref = anchor['ref'] if is_hit else None

        if is_hit:
            trigger_hit = {
                'ref': anchor['ref'],
                'sourceID': anchor['sourceID'],
                'sourceName': actor_name(anchor['sourceID']),
                'abilityID': anchor['abilityGameID'],
                'abilityName': ability_name(anchor['abilityGameID']),
                'amount': anchor.get('amount', 0) or 0,
                'absorbed': anchor.get('absorbed', 0) or 0,
                'mitigated': anchor.get('mitigated', 0) or 0,
                'unmitigatedAmount': anchor.get('unmitigatedAmount'),
                'mitigationPct': _mitigation_pct(anchor),
                'overkill': anchor.get('overkill', 0) or 0,
                'hitPoints': anchor['hitPoints'] if has_target_hp(anchor) else None,
                'maxHitPoints': anchor['maxHitPoints'] if has_target_hp(anchor) else None,
                'hpPct': _hp_pct(anchor),
                'buffsRaw': anchor.get('buffs', ''),
            }
            trigger_absorbs = [
                {
                    'ref': ab['ref'],
                    'sourceID': ab.get('sourceID'),
                    'sourceName': actor_name(ab.get('sourceID')),
                    'abilityID': ab['abilityGameID'],
                    'abilityName': ability_name(ab['abilityGameID']),
                    'amount': ab.get('amount', 0) or 0,
                    'deltaMs': ab['timestamp'] - ts,
                }
                for ab in matched_abs
            ]
            active_defensives = _active_defensives_for_hit(
                anchor, intervals_by_target, casts_by_source, party, actors, names
            )
        else:
            trigger_hit = None
            trigger_absorbs = []
            active_defensives = []

        # Pre-window [-pre_window_ms, 0]
        pre_dmg = [
            {
                'ref': ev['ref'],
                'msFromBossStart': ev['timestamp'] - start,
                'deltaMs': ev['timestamp'] - ts,
                'sourceID': ev['sourceID'],
                'sourceName': actor_name(ev['sourceID']),
                'abilityID': ev['abilityGameID'],
                'abilityName': ability_name(ev['abilityGameID']),
                'amount': ev.get('amount', 0) or 0,
                'absorbed': ev.get('absorbed', 0) or 0,
                'mitigated': ev.get('mitigated', 0) or 0,
                'overkill': ev.get('overkill', 0) or 0,
                'hitPoints': ev['hitPoints'] if has_target_hp(ev) else None,
                'maxHitPoints': ev['maxHitPoints'] if has_target_hp(ev) else None,
                'hpPct': _hp_pct(ev),
            }
            for ev in damage_by_target[pid]
            if ts - pre_window_ms <= ev['timestamp'] <= ts
        ]
        distinct_sources = {d['sourceID'] for d in pre_dmg}
        distinct_abilities = {d['abilityID'] for d in pre_dmg}
        pre_heals = [
            {
                'ref': ev['ref'],
                'msFromBossStart': ev['timestamp'] - start,
                'deltaMs': ev['timestamp'] - ts,
                'sourceID': ev['sourceID'],
                'sourceName': actor_name(ev['sourceID']),
                'abilityID': ev['abilityGameID'],
                'abilityName': ability_name(ev['abilityGameID']),
                'amount': ev.get('amount', 0) or 0,
                'overheal': ev.get('overheal', 0) or 0,
                'absorbed': ev.get('absorbed', 0) or 0,
            }
            for ev in heals_by_target[pid]
            if ts - pre_window_ms <= ev['timestamp'] <= ts
        ]
        pre_window = {
            'windowMs': pre_window_ms,
            'damageEvents': pre_dmg,
            'distinctSourceCount': len(distinct_sources),
            'distinctAbilityCount': len(distinct_abilities),
            'totalActualDamage': sum(d['amount'] for d in pre_dmg),
            'totalAbsorbedDamage': sum(d['absorbed'] for d in pre_dmg),
            'multiSourceStacked': len(pre_dmg) >= 2 and (len(distinct_sources) >= 2 or len(distinct_abilities) >= 2),
            'healingSummary': {
                'healCount': len(pre_heals),
                'totalEffectiveHeal': sum(h['amount'] for h in pre_heals),
                'totalOverheal': sum(h['overheal'] for h in pre_heals),
                'totalHealingAbsorbed': sum(h['absorbed'] for h in pre_heals),
            },
            'healingEvents': pre_heals,
            'lastHpBeforeTrigger': _last_hp_before(pid, ts, trigger_ref, hp_timeline_by_target, start),
        }

        # Post-window (0, +post_window_ms] + battle rez / next cast / subsequent lethal
        if event_type == 'suspected_death_rez_only':
            rez_matches = [anchor]
        else:
            rez_matches = [
                r for r in rez_by_target.get(pid, ())
                if ts <= r['timestamp'] <= ts + REZ_MATCH_WINDOW_MS
            ]
        post_rez = [
            {
                'ref': r['ref'],
                'msFromBossStart': r['timestamp'] - start,
                'deltaMs': r['timestamp'] - ts,
                'sourceID': r['sourceID'],
                'sourceName': actor_name(r['sourceID']),
                'sourceSpec': party[r['sourceID']]['spec'] if r['sourceID'] in party else None,
                'abilityID': r['abilityGameID'],
                'abilityName': ability_name(r['abilityGameID']),
            }
            for r in rez_matches
        ]
        next_cast_ev = next((c for c in casts_by_source.get(pid, ()) if c['timestamp'] > ts), None)
        next_player_cast = (
            {
                'ref': next_cast_ev['ref'],
                'msFromBossStart': next_cast_ev['timestamp'] - start,
                'deltaMs': next_cast_ev['timestamp'] - ts,
                'abilityID': next_cast_ev['abilityGameID'],
                'abilityName': ability_name(next_cast_ev['abilityGameID']),
            }
            if next_cast_ev is not None
            else None
        )
        post_heals = [
            ev for ev in heals_by_target[pid]
            if ts < ev['timestamp'] <= ts + post_window_ms
        ]
        post_hp_values = [
            _hp_pct(ev)
            for ev in (*post_heals, *(d for d in damage_by_target[pid] if ts < d['timestamp'] <= ts + post_window_ms))
            if has_target_hp(ev)
        ]
        post_aura_removals = [
            {
                'ref': ev['ref'],
                'type': ev['type'],
                'msFromBossStart': ev['timestamp'] - start,
                'deltaMs': ev['timestamp'] - ts,
                'abilityID': ev['abilityGameID'],
                'abilityName': ability_name(ev['abilityGameID']),
            }
            for ev in aura_removals_by_target.get(pid, ())
            if ts < ev['timestamp'] <= ts + post_window_ms
        ]
        subsequent_lethal_ev = None
        if event_type == 'cheat_death_trigger':
            subsequent_lethal_ev = next(
                (
                    lev for lev in lethal_by_target.get(pid, ())
                    if ts < lev['timestamp'] <= ts + CHEAT_DEATH_FOLLOWUP_LETHAL_MS
                ),
                None,
            )
        subsequent_lethal = (
            {
                'ref': subsequent_lethal_ev['ref'],
                'msFromBossStart': subsequent_lethal_ev['timestamp'] - start,
                'deltaMs': subsequent_lethal_ev['timestamp'] - ts,
                'abilityID': subsequent_lethal_ev['abilityGameID'],
                'abilityName': ability_name(subsequent_lethal_ev['abilityGameID']),
            }
            if subsequent_lethal_ev is not None
            else None
        )
        post_window = {
            'windowMs': post_window_ms,
            'battleRezCasts': post_rez,
            'nextPlayerCast': next_player_cast,
            'healingSummary': {
                'healCount': len(post_heals),
                'totalEffectiveHeal': sum(ev.get('amount', 0) or 0 for ev in post_heals),
                'totalOverheal': sum(ev.get('overheal', 0) or 0 for ev in post_heals),
                'totalHealingAbsorbed': sum(ev.get('absorbed', 0) or 0 for ev in post_heals),
                'maxHpPctObserved': max(post_hp_values) if post_hp_values else None,
            },
            'auraRemovals': post_aura_removals,
            'subsequentLethalEvent': subsequent_lethal,
        }

        # Mechanic context
        overlapping_mechanics = _collect_mechanic_context(
            ts, start, -pre_window_ms, 0, mechanic_results, enemy_casts, actors, names
        )
        preceding_mechanics = _collect_mechanic_context(
            ts, start, -context_window_ms, -(pre_window_ms + 1), mechanic_results, enemy_casts, actors, names
        )

        # Evidence classification (strictly separating observed facts vs inferences vs missing data)
        confirmed_facts = []
        inferred_points = []
        if event_type == 'lethal_damage':
            classification = 'confirmed_lethal_damage_and_inferred_death'
            level = 'confirmed_damage_inferred_death'
            confirmed_facts.append(
                f"DamageTaken {trigger_hit['abilityName']}({trigger_hit['abilityID']}) dealt "
                f"{trigger_hit['amount']:,} (overkill={trigger_hit['overkill']:,}, hp={trigger_hit['hitPoints']}/{trigger_hit['maxHitPoints']})."
            )
            if active_defensives:
                def_summary = ', '.join(
                    f"{d['label']}({d['abilityID']}:{d['coverageEvidence']})"
                    for d in active_defensives if d['category'] == 'defensive'
                )
                if def_summary:
                    confirmed_facts.append(f"Active defensive buffs at lethal hit: {def_summary}.")
            if post_rez:
                confirmed_facts.append(
                    f"Battle rez cast observed +{post_rez[0]['deltaMs']}ms later: "
                    f"{post_rez[0]['sourceName']} -> {post_rez[0]['abilityName']}({post_rez[0]['abilityID']})."
                )
                inferred_points.append(
                    'Player death is inferred from lethal damage (overkill/HP==0) corroborated by subsequent battle rez cast.'
                )
            else:
                inferred_points.append(
                    'Player death is inferred from lethal damage (overkill/HP==0); no battle rez cast observed within 30s.'
                )
        elif event_type == 'cheat_death_trigger':
            cd_names = ', '.join(
                f"{ab['abilityName']}({ab['abilityID']}={ab['amount']:,})"
                for ab in trigger_absorbs if ab['abilityID'] in CHEAT_DEATH_ABSORB_SPELLS
            )
            confirmed_facts.append(
                f"DamageTaken {trigger_hit['abilityName']}({trigger_hit['abilityID']}) left target at HP=1/{trigger_hit['maxHitPoints']} "
                f"with absorbed={trigger_hit['absorbed']:,} and overkill=0; matched cheat-death absorb: {cd_names}."
            )
            if post_aura_removals:
                rem = post_aura_removals[0]
                confirmed_facts.append(
                    f"Cheat-death aura removal observed +{rem['deltaMs']}ms later: {rem['abilityName']}({rem['abilityID']})."
                )
            if subsequent_lethal is None:
                classification = 'cheat_death_triggered_survived'
                level = 'confirmed_cheat_death'
                inferred_points.append(
                    'Player survival after cheat-death trigger is inferred from absence of subsequent lethal damage within 10s'
                    + (f" and post-window max HP {post_window['healingSummary']['maxHpPctObserved']}%."
                       if post_window['healingSummary']['maxHpPctObserved'] is not None else '.')
                )
            else:
                classification = 'cheat_death_triggered_then_lethal'
                level = 'confirmed_cheat_death'
                inferred_points.append(
                    f"Cheat-death trigger was followed by lethal damage +{subsequent_lethal['deltaMs']}ms later."
                )
        else:
            classification = 'suspected_death_rez_only'
            level = 'inferred_rez_only'
            confirmed_facts.append(
                f"Battle rez cast observed: {post_rez[0]['sourceName']} cast {post_rez[0]['abilityName']}({post_rez[0]['abilityID']}) "
                f"on {party[pid]['name']}."
            )
            inferred_points.append(
                'No matching lethal DamageTaken event was observed in the preceding 30s; death is inferred solely from battle rez cast.'
            )

        events.append({
            'eventType': event_type,
            'player': {'actorID': pid, 'name': party[pid]['name'], 'spec': party[pid]['spec']},
            'timestamp': ts,
            'msFromBossStart': ts - start,
            'msToBossEnd': end - ts,
            'triggerHit': trigger_hit,
            'triggerAbsorbs': trigger_absorbs,
            'activeDefensives': active_defensives,
            'preWindow': pre_window,
            'postWindow': post_window,
            'overlappingMechanics': overlapping_mechanics,
            'precedingMechanics': preceding_mechanics,
            'evidence': {
                'classification': classification,
                'level': level,
                'confirmedFacts': confirmed_facts,
                'inferredPoints': inferred_points,
                'missingData': list(MISSING_DATA_NOTES),
            },
        })

    summary = {
        'lethalEventCount': sum(1 for e in events if e['eventType'] == 'lethal_damage'),
        'cheatDeathCount': sum(1 for e in events if e['eventType'] == 'cheat_death_trigger'),
        'battleRezCount': len(battle_rez_casts),
        'unmatchedBattleRezCount': len(unmatched_rez_casts),
        'hpMissingDamageCount': hp_missing_count,
        'hpMissingPositiveDamageCount': hp_missing_positive_count,
    }
    return {
        'summary': summary,
        'missingData': list(MISSING_DATA_NOTES),
        'events': events,
    }


def summarize_event(ev):
    """Build a compact guide-oriented summary of a survival event."""
    pre = ev['preWindow']
    post = ev['postWindow']
    return {
        'eventType': ev['eventType'],
        'player': ev['player'],
        'msFromBossStart': ev['msFromBossStart'],
        'msToBossEnd': ev['msToBossEnd'],
        'triggerHit': (
            {
                'ref': ev['triggerHit']['ref'],
                'sourceName': ev['triggerHit']['sourceName'],
                'abilityID': ev['triggerHit']['abilityID'],
                'abilityName': ev['triggerHit']['abilityName'],
                'amount': ev['triggerHit']['amount'],
                'absorbed': ev['triggerHit']['absorbed'],
                'mitigated': ev['triggerHit']['mitigated'],
                'unmitigatedAmount': ev['triggerHit']['unmitigatedAmount'],
                'mitigationPct': ev['triggerHit']['mitigationPct'],
                'overkill': ev['triggerHit']['overkill'],
                'hitPoints': ev['triggerHit']['hitPoints'],
                'maxHitPoints': ev['triggerHit']['maxHitPoints'],
                'hpPct': ev['triggerHit']['hpPct'],
            }
            if ev['triggerHit'] is not None
            else None
        ),
        'triggerAbsorbs': ev['triggerAbsorbs'],
        'activeDefensives': [
            {
                'category': d['category'],
                'abilityID': d['abilityID'],
                'label': d['label'],
                'sourceSpec': d['sourceSpec'],
                'coverageEvidence': d['coverageEvidence'],
                'castRef': d['castRef'],
            }
            for d in ev['activeDefensives']
        ],
        'preWindowSummary': {
            'windowMs': pre['windowMs'],
            'damageEventCount': len(pre['damageEvents']),
            'distinctSourceCount': pre['distinctSourceCount'],
            'distinctAbilityCount': pre['distinctAbilityCount'],
            'totalActualDamage': pre['totalActualDamage'],
            'totalAbsorbedDamage': pre['totalAbsorbedDamage'],
            'multiSourceStacked': pre['multiSourceStacked'],
            'lastHpBeforeTrigger': pre['lastHpBeforeTrigger'],
            'healingSummary': pre['healingSummary'],
        },
        'overlappingMechanics': ev['overlappingMechanics'],
        'precedingMechanics': ev['precedingMechanics'],
        'postWindow': post,
        'evidence': ev['evidence'],
    }
