"""Produce an evidence-linked boss mechanic matrix from saved WCL raw pages.

Skill attribution comes from an explicit ``skills.SkillConfig`` (default
``skills.BASE``). Buff intervals and coverage live in ``buffs``; the names
are re-exported here for existing callers.
"""
from collections import defaultdict
from . import damage_done, responses, skills
from .buffs import NOT_CONFIRMED, boundaries, buff_intervals, covers, covers_damage  # noqa: F401  (re-exported)
from .events import Pull, is_lethal_damage


def validate_rule(rule):
    for key in ('sourceNpcGameIds', 'castSpellIds', 'damageSpellIds'):
        if not rule[key] or any(type(i) is not int or i <= 0 for i in rule[key]):
            raise ValueError(f'{rule["name"]}: expected positive game IDs for {key}')
    lo, hi = rule['matchWindowMs']
    if lo > hi or min(rule['pulseToleranceMs'], rule['absorbMatchMs']) < 0 or rule['targetPolicy'] not in {'group', 'single'}:
        raise ValueError(f'Invalid association settings for {rule["name"]}')
    if 'expectedDamageOffsetsMs' in rule:
        offsets = rule['expectedDamageOffsetsMs']
        if (not isinstance(offsets, list) or hi < 0
                or any(type(i) is not int or not 0 <= i <= hi for i in offsets)
                or offsets != sorted(set(offsets))):
            raise ValueError(f'Invalid expectedDamageOffsetsMs for {rule["name"]}')
    if 'responseAnalysis' in rule:
        response = rule['responseAnalysis']
        cast_ids = response['castSpellIds']
        offsets = response.get('expectedDamageOffsetsMs', [])
        lookback = response.get('preCastLookbackMs', 0)
        if (hi < 0 or not cast_ids or any(type(i) is not int or i <= 0 for i in cast_ids)
                or type(lookback) is not int or lookback < 0
                or any(type(i) is not int or not 0 <= i <= hi for i in offsets)
                or offsets != sorted(set(offsets))):
            raise ValueError(f'Invalid response settings for {rule["name"]}')
        if 'damageDone' in response:
            effect = response['damageDone']
            ids = effect['damageSpellIds']
            query = effect['queryWindowMs']
            match = effect['matchWindowMs']
            if (not ids or any(type(i) is not int or i <= 0 for i in ids)
                    or len(query) != 2 or len(match) != 2
                    or any(type(i) is not int for i in [*query, *match])
                    or not query[0] <= match[0] <= match[1] <= query[1]
                    or effect['target'] not in {'mechanicCaster', 'any'}):
                raise ValueError(f'Invalid DamageDone settings for {rule["name"]}')
    return rule


def source_actors(pull, rule):
    actors = {e['id'] for e in pull['enemyNPCs'] if e['gameID'] in rule['sourceNpcGameIds']}
    if not actors:
        raise ValueError(f'No configured source NPC present for {rule["name"]}')
    return actors


def targets_for(cast, hits, party_ids):
    observed = sorted({h['targetID'] for h in hits})
    declared = cast['targetID'] if cast.get('targetID') in party_ids else None
    primary = declared if declared is not None else observed[0] if len(observed) == 1 else None
    if declared is not None:
        basis = 'cast_target'
    elif primary is not None:
        basis = 'unique_damage_target'
    else:
        basis = 'unknown'
    return {'castTargetID': declared, 'observedTargetIDs': observed,
            'primaryTargetID': primary, 'basis': basis,
            'otherObservedTargetIDs': [i for i in observed if i != primary] if primary is not None else []}

def waves_from_events(casts, damage, window, tolerance):
    lo, hi = window
    waves = [{'cast': cast, 'pulses': [], 'absorbs': []} for cast in casts]
    residual = []
    for hit in damage:
        candidates = [wave for wave in waves
                      if hit['sourceID']==wave['cast']['sourceID']
                      and lo <= hit['timestamp'] - wave['cast']['timestamp'] <= hi]
        if len(candidates) != 1:
            residual.append(hit)
            continue
        pulses = candidates[0]['pulses']
        if not pulses or hit['timestamp'] - pulses[-1][0]['timestamp'] > tolerance:
            pulses.append([])
        pulses[-1].append(hit)
    return waves, residual


def closest_absorb(absorb, waves, tolerance):
    hits = [(wave, i, hit) for wave in waves for i, pulse in enumerate(wave['pulses'], 1)
            for hit in pulse if hit['targetID']==absorb['targetID'] and
            hit['sourceID']==absorb['attackerID'] and hit['abilityGameID']==absorb['extraAbilityGameID'] and
            abs(hit['timestamp']-absorb['timestamp'])<=tolerance]
    return hits[0] if len(hits)==1 else None


def link_cast_to_interval(interval, casts_by_source, cast_to_aura, *, policy=skills.BASE):
    """The unique cast that applied an interval, or ``None``.

    ``policy`` supplies the link windows and the auras that may carry the
    environment as source (``SkillConfig.cast_link_ms``, ``any_source_auras``).
    """
    ability = interval['abilityID']
    if interval['start'] is None:
        return None
    # Such applications may have the environment as source; external auras may apply to multiple players.
    source = interval['sourceID']
    if ability in policy.any_source_auras and source == -1:
        candidates = [cast for events in casts_by_source.values() for cast in events]
    else:
        candidates = casts_by_source[source]
    limit = policy.cast_link_ms.get(ability, skills.DEFAULT_CAST_LINK_MS)
    matching = [cast for cast in candidates if cast_to_aura.get(cast['abilityGameID'])==ability
                and -50 <= interval['start'] - cast['timestamp'] <= limit]
    return matching[0] if len(matching)==1 else None


def link_cast_to_heal(heal, casts_by_source, cast_to_heal):
    if heal.get('tick') and heal['abilityGameID'] in skills.HEAL_CASTS_EXCLUDE_TICKS:
        return None
    matches = [cast for cast in casts_by_source[heal['sourceID']]
               if cast_to_heal.get(cast['abilityGameID'])==heal['abilityGameID']
               and abs(heal['timestamp'] - cast['timestamp'])<=50
               and (cast['abilityGameID'] not in skills.HEAL_CASTS_REQUIRE_TARGET or cast['targetID']==heal['targetID'])]
    return matches[0] if len(matches)==1 else None


def link_periodic_aura(heal, intervals_by_key):
    if not heal.get('tick') or heal['abilityGameID'] not in skills.PERIODIC_HEAL_AURAS:
        return None
    aura = skills.PERIODIC_HEAL_AURAS[heal['abilityGameID']]
    when = heal['timestamp']
    candidates = [interval for interval in intervals_by_key[heal['sourceID'],heal['targetID'],aura]
                  if interval['start'] is not None and interval['start']<=when
                  and (interval['end'] is None or when<=interval['end'])]
    if len(candidates)!=1:
        return None
    interval = candidates[0]
    return {'applicationRef':interval['events'][0]['ref'],
            'lastSeenRef':interval['events'][-1]['ref'],
            'start':interval['start'],'end':interval['end']}


def round_lifecycle(wave, pulses, hits, start, end, pull, rule):
    cast_ts = wave['cast']['timestamp']
    _, hi = rule['matchWindowMs']
    last = hits[-1]['timestamp'] if hits else None
    boss_end_is_kill = bool(pull.get('kill', False))
    truncated_ms = max(0, cast_ts + hi - end)
    offsets = rule.get('expectedDamageOffsetsMs') or rule.get('responseAnalysis', {}).get('expectedDamageOffsetsMs')
    if offsets:
        expected_pulses = len(offsets)
        before_end = sum(1 for o in offsets if cast_ts + o <= end)
        after_end = sum(1 for o in offsets if cast_ts + o > end)
        after_offsets = [o for o in offsets if cast_ts + o > end]
        if after_end > 0:
            completeness = 'truncated_by_boss_kill' if boss_end_is_kill else 'truncated_by_fight_end'
        else:
            completeness = 'complete'
    else:
        expected_pulses = rule.get('expectedPulses')
        before_end = None
        after_end = None
        after_offsets = []
        if truncated_ms > 0 and (expected_pulses is None or len(pulses) < expected_pulses):
            completeness = 'truncated_by_boss_kill' if boss_end_is_kill else 'truncated_by_fight_end'
        else:
            completeness = 'complete'
    return {
        'bossEndMs': end - start,
        'bossEndIsKill': boss_end_is_kill,
        'msCastToBossEnd': end - cast_ts,
        'msLastHitToBossEnd': (end - last) if hits else None,
        'truncatedByBossEndMs': truncated_ms,
        'observedPulses': len(pulses),
        'expectedPulses': expected_pulses,
        'expectedPulsesBeforeBossEnd': before_end,
        'expectedPulsesAfterBossEnd': after_end,
        'expectedOffsetsAfterBossEndMs': after_offsets,
        'completeness': completeness,
    }


def analyze(loaded, encounter_config, rule, *, baseline_streams=None, effect_cache=None, skill_config=skills.BASE):
    view = Pull(loaded)
    meta, fight, pull, master, streams = loaded
    fight_id = fight['id']
    legacy = bool(encounter_config.get('legacyOutput'))
    bosses = source_actors(pull, rule)
    cast_ids = set(rule['castSpellIds'])
    damage_ids = set(rule['damageSpellIds'])
    tolerance = rule['pulseToleranceMs']
    targeted = rule['targetPolicy']=='single'
    names, actors, party = view.names, view.actors, view.party
    start, end = view.start, view.end
    auras = skill_config.auras
    cast_to_aura = skill_config.cast_to_aura
    cast_to_heal = skill_config.cast_to_heal
    support = skill_config.support
    casts = view.player_casts()
    casts_by_source = view.casts_by_source()
    boss_casts = [event for event in streams['casts-enemies'] if event['abilityGameID'] in cast_ids
                  and event['sourceID'] in bosses and event['type']=='cast']
    damage = [event for event in streams['damage-taken'] if event['abilityGameID'] in damage_ids
              and event['sourceID'] in bosses and event['targetID'] in party and event['type']=='damage']
    waves, unmatched_damage = waves_from_events(boss_casts, damage, rule['matchWindowMs'], tolerance)
    if not waves:
        raise ValueError(f"No {rule['name']} casts by selected actors {sorted(bosses)}")
    response_rounds = {}
    if 'responseAnalysis' in rule:
        response_rounds = responses.analyze(waves, casts, streams, party, actors, names, pull, fight, rule)
    mechanic_absorbs = [event for event in streams['healing'] if event['type']=='absorbed'
                        and event.get('attackerID') in bosses and event.get('extraAbilityGameID') in damage_ids
                        and event['targetID'] in party]
    unmatched_absorbs = []
    for event in mechanic_absorbs:
        match = closest_absorb(event, waves, rule['absorbMatchMs'])
        if match:
            wave, pulse, hit = match
            row = {'pulse':pulse, 'event':event, 'hitRef':hit['ref'],
                   'deltaMs':event['timestamp']-hit['timestamp']}
            if not legacy:
                row['absorbKind'] = skills.absorb_kind(event['abilityGameID'])
            wave['absorbs'].append(row)
        else:
            unmatched_absorbs.append(event)
    active = buff_intervals(view.party_buffs(), skill_config.stack_auras)
    intervals_by_key = defaultdict(list)
    for interval in active:
        intervals_by_key[interval['sourceID'],interval['targetID'],interval['abilityID']].append(interval)
    offset = view.offset
    results = []
    for number, wave in enumerate(waves,1):
        pulses = wave['pulses']
        hits = [e for pulse in pulses for e in pulse]
        first = hits[0]['timestamp'] if hits else wave['cast']['timestamp']
        last = hits[-1]['timestamp'] if hits else first
        positive = [e['timestamp'] for e in hits if e.get('amount',0)>0]
        result = {'round':number, 'cast':wave['cast'], 'firstMs':offset(first) if hits else None,
                  'lastMs':offset(last) if hits else None, 'pulseCount':len(pulses),
                  'pulses':[{'number':i,'hits':p} for i,p in enumerate(pulses,1)], 'players':{}}
        if not encounter_config.get('legacyOutput'):
            result['damageSpanMs'] = last-first if hits else None
            result['castToFirstDamageMs'] = first-wave['cast']['timestamp'] if hits else None
            result['lifecycle'] = round_lifecycle(wave, pulses, hits, start, end, pull, rule)
        if targeted:
            result['targeting'] = targets_for(wave['cast'], hits, party)
        for player in party:
            player_hits = [(i,e) for i,p in enumerate(pulses,1) for e in p if e['targetID']==player]
            player_first = player_hits[0][1]['timestamp'] if player_hits else None
            expected = not targeted or result['targeting']['primaryTargetID']==player
            coverage, uncertain_auras, school_mismatch = [], [], []
            for interval in active:
                if interval['targetID']!=player or interval['abilityID'] not in auras.keys() | support:
                    continue
                states, mismatched = [], []
                for i, e in player_hits:
                    evidence = covers_damage(interval, e, lethal=is_lethal_damage(e))
                    if (evidence not in NOT_CONFIRMED
                            and skill_config.school_mismatch(interval['abilityID'], e['abilityGameID'], view.schools)):
                        mismatched.append({'pulse':i, 'evidence':evidence, 'hitRef':e['ref'],
                                           'hitSchool':view.schools[e['abilityGameID']]})
                        continue
                    states.append({'pulse':i,'evidence':evidence,'hitRef':e['ref']})
                if mismatched:
                    school_mismatch.append({'abilityID':interval['abilityID'], 'sourceID':interval['sourceID'],
                                            'protectedSchools':skill_config.school_limits[interval['abilityID']],
                                            'buffRefs':[event['ref'] for event in interval['events']],
                                            'hits':mismatched})
                confirmed = [row for row in states if row['evidence'] not in {'outside','unknown'}]
                uncertain = [row for row in states if row['evidence']=='unknown']
                if not confirmed:
                    if uncertain:
                        entry = {'abilityID':interval['abilityID'], 'events':interval['events'],
                                 'uncertainHits':uncertain}
                        if not legacy:
                            entry['boundary'] = boundaries(interval)
                        uncertain_auras.append(entry)
                    continue
                cast = link_cast_to_interval(interval, casts_by_source, cast_to_aura, policy=skill_config)
                entry = {**interval,'cast':cast,'hitCoverage':confirmed,
                         'uncertainPulses':[row['pulse'] for row in uncertain],
                         'startMs':offset(interval['start']), 'endMs':offset(interval['end']),
                         'name':names.get(interval['abilityID'])}
                if not legacy:
                    # start: applied | active_before_observation; end: removed | no_removal_observed
                    # (no removal before the pull ended: the aura outlived the boss window).
                    entry['boundary'] = boundaries(interval)
                coverage.append(entry)
            categories = {'before':[], 'during':[], 'after':[]}
            if hits:
                heal_first,heal_last = (positive[0],positive[-1]) if positive else (first,last)
                for event in streams['healing']:
                    if event['type']!='heal' or event['targetID']!=player:
                        continue
                    when = event['timestamp']
                    if not heal_first-10000<=when<=min(end,heal_last+5000):
                        continue
                    phase = 'before' if when<heal_first else 'after' if when>heal_last else 'during'
                    row = {'event':event,'cast':link_cast_to_heal(event,casts_by_source,cast_to_heal)}
                    periodic = link_periodic_aura(event, intervals_by_key)
                    if periodic:
                        row['periodicAura'] = periodic
                    if event['abilityGameID'] in skills.CROSS_SPEC_EFFECTS:
                        row['effect'] = skills.CROSS_SPEC_EFFECTS[event['abilityGameID']]
                    owner = actors.get(event['sourceID'],{}).get('petOwner')
                    if owner in party:
                        row['petOwnerID'] = owner
                    categories[phase].append(row)
            missing = sorted(set(range(1,len(pulses)+1))-{i for i,_ in player_hits}) if expected else []
            player_data = {'incoming':coverage,'uncertainAuras':uncertain_auras,
                   'firstHitMs':offset(player_first),
                   'missingPulses':missing,
                   'absorbs':[row for row in wave['absorbs'] if row['event']['targetID']==player],
                   'heals':categories}
            if school_mismatch:
                # Overlap in time only: the aura protects other schools than these hits.
                player_data['schoolMismatch'] = school_mismatch
            if not encounter_config.get('legacyOutput'):
                player_data['hitSummary'] = {
                    'totalHits': len(player_hits),
                    'positiveHits': sum(1 for _, e in player_hits if e.get('amount', 0) > 0),
                    'absorbedOnlyHits': sum(1 for _, e in player_hits if e.get('amount', 0) == 0 and e.get('absorbed', 0) > 0),
                    'zeroUnabsorbedHits': [
                        {'pulse': i, 'hitType': e.get('hitType'), 'ref': e['ref']}
                        for i, e in player_hits if e.get('amount', 0) == 0 and e.get('absorbed', 0) == 0
                    ],
                    'observedHitPulses': [i for i, _ in player_hits],
                    'missingObservedPulses': list(missing),
                }
            result['players'][str(player)] = player_data
        result['nearbyProtectionCasts'] = [cast for cast in casts if cast['abilityGameID'] in cast_to_aura.keys() | cast_to_heal.keys()
                                           and first-10000<=cast['timestamp']<=min(end,last+5000)]
        if number in response_rounds:
            result['responseAnalysis'] = response_rounds[number]
        results.append(result)
    effect = rule.get('responseAnalysis', {}).get('damageDone')
    if effect is not None:
        damage_done.enrich(results, meta, fight, pull, effect, effect_cache)
    unknown = audit_unknown(streams, party, names, baseline_streams, auras, cast_to_aura, cast_to_heal, support, mechanic_absorbs)
    rules = {'castAbilityID':rule['castSpellIds'][0] if len(cast_ids)==1 else rule['castSpellIds'],
             'damageAbilityID':rule['damageSpellIds'][0] if len(damage_ids)==1 else rule['damageSpellIds'],
             'associationMs':rule['matchWindowMs'],'pulseSpreadMs':tolerance,
             'reviewedAdditions':True,'absorbMatchMs':rule['absorbMatchMs']}
    if not legacy:
        rules['healWindowMs'] = [-10000, 5000]
        rules['healWindowPolicy'] = 'unattributed_time_context_overlapping_across_mechanics'
    data = {'reportCode':meta['code'],'fightID':fight_id,'pull':pull,
            'bossActorID':next(iter(bosses)) if len(bosses)==1 else sorted(bosses),'party':party,
            'startReportMs':start,'durationMs':end-start,'logVersion':master['logVersion'],'gameVersion':master['gameVersion'],
            'rules':rules,'rounds':results,
            'unmatchedDamage':unmatched_damage,'unmatchedAbsorbs':unmatched_absorbs,'unknown':unknown}
    deferred = [event for event in streams['damage-taken']
                if event['abilityGameID'] in skills.DEFERRED_DAMAGE_EFFECTS
                and event['sourceID']==event['targetID'] and event['targetID'] in party]
    if deferred:
        data['deferredDamage'] = [{'event':event, 'deferralAbilityID':skills.DEFERRED_DAMAGE_EFFECTS[event['abilityGameID']]}
                                  for event in deferred]
    if not encounter_config.get('legacyOutput'):
        data['mechanic'] = rule
    return data


def audit_unknown(streams, party, names, baseline_streams, auras, cast_to_aura, cast_to_heal, support, mechanic_absorbs):
    reference = baseline_streams if baseline_streams is not None else streams
    aids = lambda rows: {e['abilityGameID'] for e in rows if e['type']=='cast'}
    new_casts = aids(streams['casts-friendlies']) - aids(reference['casts-friendlies'])
    cast_examples = defaultdict(list)
    for e in streams['casts-friendlies']:
        if e['type']=='cast' and e['sourceID'] in party and e['abilityGameID'] in new_casts:
            cast_examples[e['abilityGameID']].append(e)
    audit = {'newCastIDs':[{'id':i,'name':names.get(i),'count':len(events),'examples':events[:2],
                          'status':'reviewed' if i in cast_to_aura or i in cast_to_heal else 'unclassified'}
                         for i,events in sorted(cast_examples.items())], 'streamDifferences':{},
             'unclassifiedMechanismAbsorbs':[]}
    for stem, rows in streams.items():
        old = reference[stem]
        new_types = sorted({r['type'] for r in rows}-{r['type'] for r in old})
        new_fields = sorted({k for r in rows for k in r}-{k for r in old for k in r})
        audit['streamDifferences'][stem] = {'newEventTypes':new_types,'newFields':new_fields,
                'examples':[r for r in rows if r['type'] in new_types or any(k in r for k in new_fields)][:10]}
    for event in mechanic_absorbs:
        if event['abilityGameID'] not in auras.keys() | support:
            audit['unclassifiedMechanismAbsorbs'].append(event)
    return audit


def matrix(data, names, title, skill_config=skills.BASE):
    auras, recovery, support = skill_config.auras, skill_config.recovery, skill_config.support
    party = data['party']
    ids = sorted(party, key=lambda i: skills.ROLE_ORDER.get(party[i]['spec'], 99))
    start = data['startReportMs']
    def describe(round_data, actor):
        player = round_data['players'][str(actor)]
        first = player['firstHitMs']
        total = round_data['pulseCount']
        grouped = {}
        for aura in player['incoming']:
            ability = aura['abilityID']
            if ability not in auras or ability in skills.DETAIL_ONLY_AURAS:
                continue
            source = aura['sourceID']
            if actor==source and ability==6940:
                continue
            entry = grouped.setdefault((ability,source), [set(),[]])
            entry[0].update(item['pulse'] for item in aura['hitCoverage'])
            if aura['cast']:
                entry[1].append(aura['cast']['timestamp']-start)
        parts = []
        for (ability,source),(pulses,casts) in grouped.items():
            name = auras[ability][0]
            if casts and first is not None:
                at = min(casts)
                relative = '前' if at<first else '同毫秒' if at==first else '后'
                parts.append(f'{name} {at/1000:.3f}s（{relative}，{len(pulses)}/{total}）')
            else:
                parts.append(f'{name} {len(pulses)}/{total}')
        if player['missingPulses']:
            parts.append('缺段 '+','.join(map(str,player['missingPulses'])))
        if 'targeting' in round_data and first is None:
            parts.append('施法目标，无命中记录' if round_data['targeting']['castTargetID']==actor else '未记录命中')
        absorbs = defaultdict(lambda: [set(),0])
        for item in player['absorbs']:
            event = item['event']
            if event['abilityGameID'] in skills.SPOTLIGHT_ABSORBS:
                group = absorbs[event['abilityGameID']]
                group[0].add(item['pulse'])
                group[1]+=event['amount']
        for ability,(pulses,amount) in absorbs.items():
            label = names.get(ability, str(ability)) if ability in auras or ability in support else f'待确认 {names.get(ability,ability)}'
            metric = skills.ABSORB_LABELS.get(ability, '实吸')
            parts.append(f'{label} {metric} {len(pulses)}/{total} · {amount:,}')
        if first is not None:
            healed=defaultdict(int)
            for row in player['heals']['during']:
                event=row['event']
                ability=event['abilityGameID']
                if ability in recovery and (event['sourceID']==actor or ability==633):
                    healed[ability]+=event.get('amount',0)
            parts.extend(f'{recovery[ability]} {amount:,}' for ability,amount in healed.items() if amount)
            for phase, label in (('before','前'), ('after','后')):
                for row in player['heals'][phase]:
                    event = row['event']
                    ability = event['abilityGameID']
                    if row['cast'] and ability != 45470 and ability in recovery and event['amount']:
                        parts.append(f'{label}{recovery[ability]} {(event["timestamp"]-start)/1000:.3f}s · {event["amount"]:,}')
        is_healer = party[actor]['spec'] in skills.HEALER_SPECS
        callouts = (skills.HEALER_SPOTLIGHT_CASTS if is_healer else skills.SUPPORT_CASTS) | skills.ADDITIONAL_SUPPORT_CASTS
        for cast in round_data['nearbyProtectionCasts']:
            if cast['sourceID']!=actor or cast['abilityGameID'] not in callouts:
                continue
            target=party.get(cast['targetID'],{}).get('name','')
            parts.append(f'{names.get(cast["abilityGameID"], cast["abilityGameID"])} {(cast["timestamp"]-start)/1000:.3f}s'+(f' → {target}' if target else ''))
        if is_healer:
            effective_heal=sum(row['event']['amount'] for person in round_data['players'].values()
                               for row in person['heals']['during'] if row['event']['sourceID']==actor)
            parts.append(f'伤害窗回血 {effective_heal:,}')
            if 'mechanic' in data:
                recovery_heal = sum(row['event']['amount'] for person in round_data['players'].values()
                                    for row in person['heals']['after'] if row['event']['sourceID']==actor)
                parts.append(f'末段后 5 秒窗回血 {recovery_heal:,}')
            pet_heal = sum(row['event']['amount'] for person in round_data['players'].values()
                           for row in person['heals']['during'] if row.get('petOwnerID')==actor)
            if pet_heal:
                parts.append(f'另有所属召唤物回血 {pet_heal:,}')
        return '；'.join(parts) or '无已分类技能覆盖'
    header=['轮次·首至末段']+[f'{party[i]["spec"]} · {party[i]["name"]}' for i in ids]
    lines=[f'# {title} · {data["reportCode"]}（Fight {data["fightID"]}）','',
           '秒数以 Boss 开战为零点。“前／后”相对该玩家首笔记录，表中覆盖代表时序。',
           '伤害窗回血以该轮首末正伤害为界。详见同目录 evidence.json。']
    if 'mechanic' in data:
        lines.append('注：evidence.json 的 heals 为 [-10s, +5s] 宽时序上下文窗，跨机制重叠且未去重；被动反应治疗（如自然守护者）仅在受击存活后触发，不能防止单发秒杀。')
    lines.extend(['', '| '+' | '.join(header)+' |','| '+' | '.join(['---']*len(header))+' |'])
    for r in data['rounds']:
        label = f'{r["round"]} · {r["firstMs"]/1000:.3f}–{r["lastMs"]/1000:.3f}s' if r['firstMs'] is not None else f'{r["round"]} · 无匹配伤害'
        if 'targeting' in r:
            targeting = r['targeting']
            target = party.get(targeting['primaryTargetID'],{}).get('name','未知')
            label += f' · {target}'
        lines.append('| '+' | '.join([label]+[describe(r,a) for a in ids])+' |')
    return '\n'.join(lines)+'\n'
