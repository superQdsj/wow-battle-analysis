"""Summarize Serpentine Gust across the frozen phase-nine roster manifest."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
from statistics import median

from .analyzer import buff_intervals, covers
from .skills import HEALER_AURAS, ITEM_ABSORBS, ITEM_CASTS, ROGUE_DEFENSES

CAST_LOOKBACK_MS = 3000
ROGUE_CAST_BUFF_TOLERANCE_MS = 100


def party_hits(wave, actor):
    return [(pulse['number'],hit) for pulse in wave['pulses'] for hit in pulse['hits'] if hit['targetID']==actor]


def aura_rows(interval, hits):
    return [{'pulse':pulse,'hitRef':hit['ref'],'status':covers(interval,hit)} for pulse,hit in hits
            if covers(interval,hit) not in {'outside','unknown'}]


def singleton_cast(interval, casts):
    if interval['start'] is None:
        return None
    matches = [cast for cast in casts if cast['sourceID']==interval['sourceID']
               and cast['abilityGameID']==interval['abilityID'] and abs(cast['timestamp']-interval['start'])<=50]
    return matches[0] if len(matches)==1 else None


def rogue_observation(rogue, wave, casts, intervals):
    hits = party_hits(wave,rogue)
    if not hits:
        return {'eligible':False,'reason':'no_player_damage_record','actorID':rogue}
    first,last = hits[0][1]['timestamp'],hits[-1][1]['timestamp']
    defense = {}
    for aid,label in ROGUE_DEFENSES.items():
        related = [cast for cast in casts if cast['abilityGameID']==aid and cast['sourceID']==rogue]
        nearby = {cast['ref']:cast for cast in related if first-CAST_LOOKBACK_MS<=cast['timestamp']<=last}
        known_intervals = [interval for interval in intervals if interval['sourceID']==rogue
                           and interval['targetID']==rogue and interval['abilityID']==aid]
        cast_links = defaultdict(list)
        coverage = []
        for interval in known_intervals:
            evidence = aura_rows(interval,hits)
            transitions = set(event['timestamp'] for event in interval['events']
                              if event['type'] in ('applybuff','refreshbuff'))
            activations = {}
            for change in sorted(transitions):
                candidates = [cast for cast in related if abs(cast['timestamp']-change)<=ROGUE_CAST_BUFF_TOLERANCE_MS]
                if len(candidates)==1:
                    act_cast, = candidates
                    activations[act_cast['ref']] = (change,act_cast)
            pulse_times = {pulse:hit['timestamp'] for pulse,hit in hits}
            for cast_ref,(change,act_cast) in activations.items():
                later = [when for when,_ in activations.values() if when>change]
                cutoff = min(later) if later else None
                pulses = sorted({row['pulse'] for row in evidence if pulse_times[row['pulse']]>=change
                                 and (cutoff is None or pulse_times[row['pulse']]<cutoff)})
                cast_links[cast_ref].append((interval,pulses))
                if pulses:
                    nearby[cast_ref]=act_cast
            if evidence:
                coverage.append({'buffRefs':[event['ref'] for event in interval['events']],
                                 'start':interval['start'],'end':interval['end'],
                                 'linkedCastRefs':list(activations), 'covered':evidence})
        timing = []
        for cast in sorted(nearby.values(),key=lambda event:event['timestamp']):
            matching=cast_links[cast['ref']]
            linked,pulses=matching[0] if len(matching)==1 else (None,None)
            timing.append({'deltaMs':cast['timestamp']-first,'castRef':cast['ref'],
                           'coveredPulses':pulses,
                           'buffRefs':[event['ref'] for event in linked['events']] if linked else []})
        defense[label]={'observed':bool(coverage or timing),'coverage':coverage,'casts':timing,
                        'confirmedPulses':sorted({entry['pulse'] for group in coverage for entry in group['covered']})}
    return {'eligible':True,'actorID':rogue,'firstObservedHit':hits[0][1],
            'missingPulses':wave['players'][str(rogue)]['missingPulses'],
            'observedPulses':[i for i,_ in hits], 'damageRefs':[hit['ref'] for _,hit in hits], 'skills':defense}


def healer_observation(healer, wave, casts, intervals):
    team_hits = [(pulse['number'],hit) for pulse in wave['pulses'] for hit in pulse['hits']]
    if not team_hits:
        return {'eligible':False,'reason':'no_team_damage_record'}
    # For cooldown scheduling use the group window, even if the healer's own first pulse is absent.
    first,last=team_hits[0][1]['timestamp'],team_hits[-1][1]['timestamp']
    own_hits=party_hits(wave,healer)
    flags={}
    for aid,label in HEALER_AURAS.items():
        for interval in intervals:
            if (interval['sourceID'],interval['targetID'],interval['abilityID'])!=(healer,healer,aid):
                continue
            overlap = [hit for _,hit in team_hits if interval['start'] is not None
                       and interval['start']<hit['timestamp'] and (interval['end'] is None or hit['timestamp']<interval['end'])]
            self_coverage=aura_rows(interval,own_hits)
            if overlap or self_coverage:
                cast=singleton_cast(interval,casts)
                flags.setdefault(label,[]).append({'buffRefs':[event['ref'] for event in interval['events']],
                    'castRef':cast['ref'] if cast else None,'castDeltaMs':cast['timestamp']-first if cast else None,
                    'teamTimingEvidenceRefs':[hit['ref'] for hit in overlap],'healerCoverage':self_coverage})
    shield = [{'abilityID':item['event']['abilityGameID'],'ref':item['event']['ref'],
               'pulse':item['pulse'],'targetID':item['event']['targetID'],'amount':item['event']['amount']}
              for player in wave['players'].values() for item in player['absorbs']
              if item['event']['sourceID']==healer and item['event']['abilityGameID'] in ITEM_ABSORBS]
    if shield:
        flags['盾']=shield
    relevant_casts=[{'ref':cast['ref'],'abilityID':cast['abilityGameID'],'deltaMs':cast['timestamp']-first}
                    for cast in casts if cast['sourceID']==healer and cast['abilityGameID'] in ITEM_CASTS
                    and first-10000<=cast['timestamp']<=last]
    return {'eligible':True,'actorID':healer,'flags':flags,'nearbyItemCasts':relevant_casts,
            'firstTeamDamageRef':team_hits[0][1]['ref']}


def summarize_sample(sample, fight, metadata, evidence, streams, damage_ids):
    actors = evidence['party']
    casts = [event for event in streams['casts-friendlies'] if event['type']=='cast']
    intervals = buff_intervals([event for event in streams['buffs'] if event['targetID'] in actors], set())
    rogues = [aid for aid, actor in actors.items()
              if (actor['subType'], actor['spec']) == ('Rogue', 'Subtlety')]
    healers = [aid for aid, actor in actors.items()
               if (actor['subType'], actor['spec']) == ('Paladin', 'Holy')]
    boss_ids = evidence['bossActorID']
    if isinstance(boss_ids, int):
        boss_ids = [boss_ids]
    if len(rogues) > 1 or len(healers) > 1:
        raise ValueError('Sample has multiple players of a tracked spec')
    item_counts = Counter(event['abilityGameID'] for event in streams['healing'] if event['type']=='absorbed'
                          and event['sourceID'] in healers and event.get('attackerID') in boss_ids
                          and event.get('extraAbilityGameID') in damage_ids)
    rogue_cast_counts = Counter(event['abilityGameID'] for event in casts if event['sourceID'] in rogues)
    rows = []
    for wave in evidence['rounds']:
        missing = {'eligible':False, 'reason':'missing_spec'}
        rows.append({'round':wave['round'], 'teamPulseCount':wave['pulseCount'], 'bossCastRef':wave['cast']['ref'],
                     'rogue':rogue_observation(rogues[0],wave,casts,intervals) if rogues else missing,
                     'healer':healer_observation(healers[0],wave,casts,intervals) if healers else missing})
    day = datetime.fromtimestamp(metadata['startTime']/1000, timezone.utc).date().isoformat()
    return {**sample, 'level':fight['keystoneLevel'], 'dayUTC':day, 'party':actors,
            'rogueCastCounts':rogue_cast_counts, 'healerMechanicAbsorbCounts':item_counts,
            'rounds':rows, 'unmatchedDamage':evidence['unmatchedDamage'],
            'unmatchedAbsorbs':evidence['unmatchedAbsorbs'],
            'unclassifiedMechanicAbsorbs':evidence['unknown']['unclassifiedMechanismAbsorbs']}


def aggregate(samples):
    by_round=defaultdict(list)
    for sample in samples:
        for wave in sample['rounds']:
            by_round[wave['round']].append((sample['team'],wave))
    rates=[]
    timing=[]
    for number,rows in sorted(by_round.items()):
        eligible=[wave['rogue'] for _,wave in rows if wave['rogue']['eligible']]
        coverage={}
        for skill in ROGUE_DEFENSES.values():
            used=[row for row in eligible if row['skills'][skill]['observed']]
            coverage[skill]={'uses':len(used),'coveredPulses':sum(len(row['skills'][skill]['confirmedPulses']) for row in used),
                             'observedPulsesInUseRounds':sum(len(set(row['observedPulses'])) for row in used),
                             'positiveBuffOnly':sum(bool(row['skills'][skill]['coverage']) and not row['skills'][skill]['casts'] for row in used),
                             'unknownCastCoverage':sum(cast['coveredPulses'] is None for row in used for cast in row['skills'][skill]['casts'])}
        rates.append({'round':number,'denominator':len(eligible),'samplesWithRound':len(rows),'skills':coverage,
                      'noObservedDefense':sum(not any(v['observed'] for v in row['skills'].values()) for row in eligible),
                      'missingPlayerDamage':sum(not w['rogue']['eligible'] and w['rogue']['reason']=='no_player_damage_record' for _,w in rows),
                      'healerFlags':dict(Counter(key for _,w in rows if w['healer']['eligible'] for key in w['healer']['flags']))})
        for team,wave in rows:
            row=wave['rogue']
            if row['eligible']:
                timing.extend({'team':team,'round':number,'skill':skill,'missingTeamFirstPulse':1 in row['missingPulses'],
                               'firstObservedDamageRef':row['firstObservedHit']['ref'],**cast}
                              for skill,value in row['skills'].items() for cast in value['casts'])
    return rates,timing


def classify_casts(observation):
    """Classify per fight, round, actor and skill using confirmed prior coverage."""
    for value in observation.get('skills', {}).values():
        casts = value['casts']
        for index, cast in enumerate(casts):
            coverage = cast['coveredPulses']
            earlier = sorted({pulse for previous in casts[:index] for pulse in previous['coveredPulses'] or []})
            if coverage and earlier and max(coverage) > max(earlier):
                role = 'followUp'
            elif index == 0:
                role = 'first'
            else:
                role = 'uncertain'
            cast['role'] = role
            if role == 'followUp':
                cast['priorCastRefs'] = [previous['castRef'] for previous in casts[:index]
                                         if previous['coveredPulses']]


def distribution(values):
    return {'count':len(values), 'minMs':min(values), 'medianMs':median(values), 'maxMs':max(values),
            'before':sum(value < 0 for value in values), 'at':values.count(0),
            'after':sum(value > 0 for value in values)}


def timing_distribution(timing, by_round):
    groups = defaultdict(list)
    for row in timing:
        groups[row['skill'], row['role'], None].append(row['deltaMs'])
        groups[row['skill'], row['role'], row['round']].append(row['deltaMs'])
    return [
        {'skill':skill, 'role':role, 'round':number,
         **(distribution(values) if values else {'count':0})}
        for skill in ROGUE_DEFENSES.values()
        for role in ('first', 'followUp', 'uncertain')
        for number in [None, *(row['round'] for row in by_round)]
        for values in [groups[skill, role, number]]
    ]
