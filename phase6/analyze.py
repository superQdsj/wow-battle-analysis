"""Produce an evidence-linked Golden Serpent matrix from saved WCL raw pages."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from collect import STREAMS, choose_pull
import skills

CAST_ID = 1311987
DAMAGE_ID = 1311988
MAX_EARLY_MS = 50
MAX_LATE_MS = 6500
PULSE_SPREAD_MS = 80
ROLES = ('Blood', 'Arms', 'Elemental', 'Subtlety', 'Holy')
EVIDENCE_ROOT = '/data/reportData/report'


def read_report(path):
    return json.loads(path.read_bytes())['data']['reportData']['report']


def load_events(raw):
    streams = {}
    for stem, *_ in STREAMS:
        records = []
        pages = sorted(raw.glob(f'{stem}-*.json'))
        if not pages:
            raise ValueError(f'Missing stream {stem}')
        cursor = None
        for page, path in enumerate(pages, 1):
            if path.name != f'{stem}-{page:02}.json' or (page > 1 and cursor is None):
                raise ValueError(f'Unexpected page {path}')
            event_page = read_report(path)['events']
            for row, event in enumerate(event_page['data']):
                if page > 1 and event['timestamp'] < cursor:
                    raise ValueError(f'Event before cursor: {path} row {row}')
                records.append({**event, 'ref':f'{path.name}#{EVIDENCE_ROOT}/events/data/{row}'})
            cursor = event_page['nextPageTimestamp']
        if cursor is not None:
            raise ValueError(f'Incomplete stream {stem}')
        streams[stem] = sorted(records, key=lambda event: event['timestamp'])
    return streams


def waves_from_events(casts, damage):
    waves = [{'cast': cast, 'pulses': [], 'absorbs': []} for cast in casts]
    residual = []
    for hit in damage:
        candidates = [wave for wave in waves
                      if -MAX_EARLY_MS <= hit['timestamp'] - wave['cast']['timestamp'] <= MAX_LATE_MS]
        if len(candidates) != 1:
            residual.append(hit)
            continue
        pulses = candidates[0]['pulses']
        if not pulses or hit['timestamp'] - pulses[-1][0]['timestamp'] > PULSE_SPREAD_MS:
            pulses.append([])
        pulses[-1].append(hit)
    return waves, residual


def buff_intervals(events):
    current = {}
    intervals = []
    for event in events:
        key = tuple(event[field] for field in ('sourceID','targetID','abilityGameID'))
        kind = event['type']
        if kind not in {'applybuff','refreshbuff','removebuff'}:
            continue
        interval = current.get(key)
        if interval is None:
            interval = {'sourceID':key[0], 'targetID':key[1], 'abilityID':key[2],
                        'start':event['timestamp'] if kind=='applybuff' else None,
                        'end':None, 'events':[]}
            intervals.append(interval)
            current[key] = interval
        interval['events'].append(event)
        if kind == 'removebuff':
            interval['end'] = event['timestamp']
            del current[key]
    return intervals


def covers(interval, hit):
    when = hit['timestamp']
    start, end = interval['start'], interval['end']
    if (start is not None and when < start) or (end is not None and when > end):
        return 'outside'
    tokens = hit.get('buffs', '').split('.')
    if str(interval['abilityID']) in tokens:
        return 'snapshot_and_interval' if start is not None else 'snapshot_only'
    if start is None or when in (start, end):
        return 'unknown'
    return 'interval'


def events_for_ability(events, ability):
    return [ev for ev in events if ev['abilityGameID']==ability]


def closest_absorb(absorb, waves):
    hits = [(wave, i, hit) for wave in waves for i, pulse in enumerate(wave['pulses'], 1)
            for hit in pulse if hit['targetID']==absorb['targetID'] and
            abs(hit['timestamp']-absorb['timestamp'])<=PULSE_SPREAD_MS]
    return hits[0][:2] if len(hits)==1 else None


def link_cast_to_interval(interval, casts_by_source, cast_to_aura):
    ability = interval['abilityID']
    if interval['start'] is None:
        return None
    # AMZ applications may have environment as source, and external auras may apply to multiple players.
    source = interval['sourceID']
    if ability == 145629 and source == -1:
        candidates = [cast for events in casts_by_source.values() for cast in events]
    else:
        candidates = casts_by_source[source]
    matching = [cast for cast in candidates if cast_to_aura.get(cast['abilityGameID'])==ability
                and -50 <= interval['start'] - cast['timestamp'] <= (2200 if ability == 1307578 else 500)]
    return matching[0] if len(matching)==1 else None


def link_cast_to_heal(heal, casts_by_source, cast_to_heal):
    same_target = {19750, 82326, 85673, 20473, 633}
    matches = [cast for cast in casts_by_source[heal['sourceID']]
               if cast_to_heal.get(cast['abilityGameID'])==heal['abilityGameID']
               and abs(heal['timestamp'] - cast['timestamp'])<=50
               and (cast['abilityGameID'] not in same_target or cast['targetID']==heal['targetID'])]
    return matches[0] if len(matches)==1 else None


def analyze(raw, fight_id, output, pull_id=None, reviewed=False, baseline=None):
    meta = read_report(raw/'fights.json')
    fight, pull, boss = choose_pull({**meta, 'fights':[f for f in meta['fights'] if f['id']==fight_id]}, pull_id)
    master = read_report(raw/'master-data.json')['masterData']
    names = {ability['gameID']:ability['name'] for ability in master['abilities']}
    party = {actor_id:{**next(a for a in master['actors'] if a['id']==actor_id), 'spec':spec}
             for actor_id,spec in zip(fight['friendlyPlayers'],fight['friendlySpecs'],strict=True)}
    start, end = pull['startTime'], pull['endTime']
    streams = load_events(raw)
    if any(event['fight']!=fight_id or not start<=event['timestamp']<=end
           for events in streams.values() for event in events):
        raise ValueError('Event stream does not match the selected pull window')
    auras = skills.AURAS | (skills.REVIEWED_AURAS if reviewed else {})
    cast_to_aura = skills.CAST_TO_AURA | (skills.REVIEWED_CAST_TO_AURA if reviewed else {})
    cast_to_heal = skills.CAST_TO_HEAL | (skills.REVIEWED_CAST_TO_HEAL if reviewed else {})
    recovery = skills.RECOVERY | (skills.REVIEWED_RECOVERY if reviewed else {})
    casts = [c for c in streams['casts-friendlies'] if c['type']=='cast' and c['sourceID'] in party]
    casts_by_source = defaultdict(list)
    for cast in casts:
        casts_by_source[cast['sourceID']].append(cast)
    boss_casts = [event for event in events_for_ability(streams['casts-enemies'],CAST_ID)
                  if event['sourceID']==boss and event['type']=='cast']
    damage = [event for event in events_for_ability(streams['damage-taken'],DAMAGE_ID)
              if event['sourceID']==boss and event['targetID'] in party and event['type']=='damage']
    waves, unmatched_damage = waves_from_events(boss_casts, damage)
    if not waves:
        raise ValueError(f'No spell {CAST_ID} casts by boss actor {boss}')
    unmatched_absorbs = []
    for event in streams['healing']:
        if event['type']!='absorbed' or event.get('attackerID')!=boss or event.get('extraAbilityGameID')!=DAMAGE_ID or event['targetID'] not in party:
            continue
        match = closest_absorb(event, waves)
        if match:
            wave, pulse = match
            wave['absorbs'].append({'pulse':pulse,'event':event})
        else:
            unmatched_absorbs.append(event)
    buff_rows = [e for e in streams['buffs'] if e['targetID'] in party]
    active = buff_intervals(buff_rows)
    offset = lambda stamp: None if stamp is None else stamp-start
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
        for player in party:
            player_hits = [(i,e) for i,p in enumerate(pulses,1) for e in p if e['targetID']==player]
            player_first = player_hits[0][1]['timestamp'] if player_hits else None
            coverage, uncertain_auras = [], []
            for interval in active:
                if interval['targetID']!=player or interval['abilityID'] not in auras.keys() | skills.SUPPORT:
                    continue
                states = [{'pulse':i,'evidence':covers(interval,e),'hitRef':e['ref']} for i,e in player_hits]
                confirmed = [row for row in states if row['evidence'] not in {'outside','unknown'}]
                uncertain = [row for row in states if row['evidence']=='unknown']
                if not confirmed:
                    if uncertain:
                        uncertain_auras.append({'abilityID':interval['abilityID'], 'events':interval['events'],
                                                'uncertainHits':uncertain})
                    continue
                cast = link_cast_to_interval(interval, casts_by_source, cast_to_aura)
                coverage.append({**interval,'cast':cast,'hitCoverage':confirmed,
                                 'uncertainPulses':[row['pulse'] for row in uncertain],
                                 'startMs':offset(interval['start']), 'endMs':offset(interval['end']),
                                 'name':names.get(interval['abilityID'])})
            categories = {'before':[], 'during':[], 'after':[]}
            if positive:
                heal_first,heal_last = positive[0],positive[-1]
                for event in streams['healing']:
                    if event['type']!='heal' or event['targetID']!=player:
                        continue
                    when = event['timestamp']
                    if not heal_first-10000<=when<=min(end,heal_last+5000):
                        continue
                    phase = 'before' if when<heal_first else 'after' if when>heal_last else 'during'
                    categories[phase].append({'event':event,'cast':link_cast_to_heal(event,casts_by_source,cast_to_heal)})
            result['players'][str(player)] = {'incoming':coverage,'uncertainAuras':uncertain_auras,
                   'firstHitMs':offset(player_first),
                   'missingPulses':sorted(set(range(1,len(pulses)+1))-{i for i,_ in player_hits}),
                   'absorbs':[row for row in wave['absorbs'] if row['event']['targetID']==player],
                   'heals':categories}
        result['nearbyProtectionCasts'] = [cast for cast in casts if cast['abilityGameID'] in cast_to_aura.keys() | cast_to_heal.keys()
                                           and first-10000<=cast['timestamp']<=min(end,last+5000)]
        results.append(result)
    output.mkdir(parents=True,exist_ok=True)
    unknown = audit_unknown(streams, party, names, baseline, auras, cast_to_aura, cast_to_heal)
    data = {'reportCode':meta['code'],'fightID':fight_id,'pull':pull,'bossActorID':boss,'party':party,
            'startReportMs':start,'durationMs':end-start,'logVersion':master['logVersion'],'gameVersion':master['gameVersion'],
            'rules':{'castAbilityID':CAST_ID,'damageAbilityID':DAMAGE_ID,'associationMs':[-MAX_EARLY_MS,MAX_LATE_MS],
                     'pulseSpreadMs':PULSE_SPREAD_MS,'reviewedAdditions':reviewed},'rounds':results,
            'unmatchedDamage':unmatched_damage,'unmatchedAbsorbs':unmatched_absorbs,'unknown':unknown}
    (output/'evidence.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')
    (output/'matrix.md').write_text(matrix(data, auras, recovery, names))
    print(meta['code'], len(boss_casts), [r['pulseCount'] for r in results], len(damage),
          'unmatched',len(unmatched_damage),len(unmatched_absorbs),'new_casts',len(unknown['newCastIDs']))
    return data


def audit_unknown(streams, party, names, baseline, auras, cast_to_aura, cast_to_heal):
    reference = load_events(baseline) if baseline else streams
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
    for event in streams['healing']:
        if event['type']=='absorbed' and event.get('extraAbilityGameID')==DAMAGE_ID and event['abilityGameID'] not in auras.keys() | skills.SUPPORT and event['targetID'] in party:
            audit['unclassifiedMechanismAbsorbs'].append(event)
    return audit


def matrix(data, auras, recovery, names):
    party = data['party']
    ids = sorted(party, key=lambda i: ROLES.index(party[i]['spec']) if party[i]['spec'] in ROLES else len(ROLES))
    start = data['startReportMs']
    def describe(round_data, actor):
        player = round_data['players'][str(actor)]
        first = player['firstHitMs']
        total = round_data['pulseCount']
        grouped = {}
        for aura in player['incoming']:
            ability = aura['abilityID']
            if ability not in auras or ability in (432496,1307578,1255200,1295132,49039):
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
        absorbs = defaultdict(lambda: [set(),0])
        for item in player['absorbs']:
            event = item['event']
            if event['abilityGameID'] in {48707,432607,1307578,1255200,386208}:
                group = absorbs[event['abilityGameID']]
                group[0].add(item['pulse'])
                group[1]+=event['amount']
        for ability,(pulses,amount) in absorbs.items():
            label = names[ability] if ability in auras or ability in skills.SUPPORT else f'待确认 {names.get(ability,ability)}'
            parts.append(f'{label} 实吸 {len(pulses)}/{total} · {amount:,}')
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
        if party[actor]['spec']=='Holy':
            for cast in round_data['nearbyProtectionCasts']:
                if cast['sourceID']!=actor or cast['abilityGameID'] not in (6940,432459,1291894,1254339,633):
                    continue
                target=party.get(cast['targetID'],{}).get('name','')
                parts.append(f'{names[cast["abilityGameID"]]} {(cast["timestamp"]-start)/1000:.3f}s'+(f' → {target}' if target else ''))
            effective_heal=sum(row['event']['amount'] for person in round_data['players'].values()
                               for row in person['heals']['during'] if row['event']['sourceID']==actor)
            parts.append(f'伤害窗回血 {effective_heal:,}')
        return '；'.join(parts) or '无已分类技能覆盖'
    header=['轮次·首至末段']+[f'{party[i]["spec"]} · {party[i]["name"]}' for i in ids]
    lines=[f'# 黄金巨蛇 · {data["reportCode"]}（Fight {data["fightID"]}）','',
           '秒数以 Boss 开战为零点。“前／后”相对该玩家首笔记录，表中覆盖代表时序。',
           '伤害窗回血以该轮首末正伤害为界。详见同目录 evidence.json。','',
           '| '+' | '.join(header)+' |','| '+' | '.join(['---']*len(header))+' |']
    for r in data['rounds']:
        label = f'{r["round"]} · {r["firstMs"]/1000:.3f}–{r["lastMs"]/1000:.3f}s' if r['firstMs'] is not None else f'{r["round"]} · 无匹配伤害'
        lines.append('| '+' | '.join([label]+[describe(r,a) for a in ids])+' |')
    return '\n'.join(lines)+'\n'

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('raw',type=Path)
    parser.add_argument('fight',type=int)
    parser.add_argument('output',type=Path)
    parser.add_argument('--pull',type=int)
    parser.add_argument('--baseline',type=Path)
    parser.add_argument('--reviewed',action='store_true')
    args=parser.parse_args()
    analyze(args.raw,args.fight,args.output,args.pull,args.reviewed,args.baseline)
