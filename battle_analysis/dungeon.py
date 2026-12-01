"""Replay cached Kings' Rest pulls and write structured combat evidence."""
import argparse
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from battle_analysis import damage_done, mechanics, paths, replay, skills, validator
from battle_analysis.collector import load_events, read_sample, read_window_pages
from battle_analysis.pipeline import write_json

SAMPLES_PATH = paths.KINGS_REST_PILOT
SKILL_REVIEW_INPUT = 'phase12-cold'
JOURNAL = 'https://www.wowhead.com/ptr/guide/midnight/kings-rest-dungeon-overview-mythic-plus'


def review_queue(path, settings):
    queue = replay.read_json(path/'skill-review.json')
    index = {row['team']:row for row in replay.read_json(path/'sample-index.json')}
    streams = {team:load_events(paths.resolve(sample['raw'])) for team,sample in index.items()}
    wanted = {int(aid) for aid in settings['review']}
    decisions = []
    for item in queue:
        aid = item['abilityID']
        known = settings['review'].get(str(aid))
        if known:
            status, note = known
        elif aid in settings['knownOffensive']:
            status, note = 'offensive_deferred','已识别为输出施法或输出增益，本阶段不加入防御排班。'
        else:
            status, note = 'unresolved','尚未证实对排班有直接用途，保留原队列以便复查。'
        samples = []
        additional = Counter()
        for sample in item['samples']:
            team = sample['team']
            row = sample['observations'][0]
            validator.verify_references(row, streams[team])
            samples.append({'team':team,'code':index[team]['code'], 'fight':index[team]['fight'],
                            'ref':row['event']['ref'], 'signal':row['signal']})
        if aid in wanted:
            for group in streams.values():
                for key in ('healing','casts-friendlies','buffs'):
                    additional.update(event['type'] for event in group[key] if event['abilityGameID']==aid)
        decisions.append({'id':aid,'names':item['names'],'status':status,'note':note,
                          'signals':item['signalCounts'],'examples':samples,
                          'sameIDEventsAcrossFiveFights':dict(additional),
                          'knowledgeSource':settings['reviewSources'].get(str(aid))})
    return decisions


def transition(sample, previous, current, pull, fight, cooldowns, output):
    previous_boss, start = previous
    end = pull['startTime']
    name = f"{sample['id']}-between-{previous_boss}-{current}"
    raw = paths.supplementary_cache()/name
    events, _ = read_window_pages(raw, 'casts-friendlies', fight['id'], start, end)
    party = set(fight['friendlyPlayers'])
    observed = [event for event in events
                if event['type']=='cast' and event['sourceID'] in party
                and event['abilityGameID'] in cooldowns and start<event['timestamp']<end]
    casts = [{'event':event, 'beforeNextBossMs':end-event['timestamp'],
              'withinNominalCooldown':end-event['timestamp']<cooldowns[event['abilityGameID']]['nominalMs']}
             for event in observed]
    last = {}
    for row in sorted(casts, key=lambda row:row['event']['timestamp']):
        event = row['event']
        last[event['sourceID'],event['abilityGameID']] = row
    data = {'from':previous_boss, 'to':current, 'gapMs':end-start, 'file':f'{name}.json',
            'raw':paths.display(raw), 'watchedCasts':len(casts),
            'nominallyRecent':sum(row['withinNominalCooldown'] for row in last.values())}
    validator.verify_references(casts, {'transition':events})
    write_json(output/data['file'], {**data,'casts':casts})
    return data


def run(output, *, effect_cache=None):
    catalog = replay.load_catalog()
    settings = replay.load_settings()
    cooldowns = replay.cooldowns(settings)
    config = replay.skill_config(settings)
    reviews = review_queue(paths.derived_data(SKILL_REVIEW_INPUT), settings)
    assert len(reviews)==190 and len({row['id'] for row in reviews})==190
    write_json(output/'skill-audit.json', reviews)

    encounters = mechanics.read_config()
    samples = []
    for sample in replay.read_json(SAMPLES_PATH):
        record = {**sample,'bosses':{}, 'betweenBosses':[]}
        previous = None
        for bid, specs in catalog.items():
            key = str(bid)
            path = paths.resolve(sample['pulls'][key])
            meta, fight, pull, master, streams = loaded = read_sample(path, sample, bid)
            if not fight['kill'] or not pull['kill']:
                raise ValueError(f"Incomplete cached sample {sample['id']}/{bid}")
            _, encounter = mechanics.encounter(encounters, bid)
            record['level'] = fight['keystoneLevel']
            record['specs'] = fight['friendlySpecs']
            record['healer'] = next(spec for spec in fight['friendlySpecs'] if spec in skills.HEALER_SPECS)
            if previous:
                record['betweenBosses'].append(
                    transition(sample, previous, key, pull, fight, cooldowns, output))
            previous = key, pull['endTime']
            folder = output/sample['id']/key
            results, allocation_data, issues = replay.replay_boss(
                loaded, encounter, specs, folder, settings=settings, config=config, effect_cache=effect_cache)
            by_mechanic = {result['key']:{k:v for k,v in result.items() if k not in {'windows','damageRefs','absorbRefs'}}
                           for result, _ in results}
            overlaps = allocation_data['nearOrOverlapping']
            nominal = allocation_data['nominalReuseRisks']
            examples = {}
            for case in sorted(overlaps,key=lambda item:item['gapMs']):
                pair = frozenset({case['left']['mechanic'], case['right']['mechanic']})
                examples.setdefault(pair, case)
            risk_examples = {}
            for risk in sorted(nominal,key=lambda item:item['elapsedMs']):
                risk_examples.setdefault(risk['skillID'],risk)
            record['bosses'][key] = {
                'pull':pull['id'],'lengthMs':pull['endTime']-pull['startTime'],'mechanics':by_mechanic,
                'allocation':{'party':allocation_data['party'], 'file':f"{sample['id']}/{bid}/allocation.json"},
                'allocationExamples':list(examples.values())[:3],
                'cooldownExamples':list(risk_examples.values())[:3],
                'nearOrOverlapping':len(overlaps),'sharedCasts':len(allocation_data['sharedCasts']),
                'nominalReuseRisks':len(nominal),
                **replay.association_counts(issues),
            }
            print(sample['id'], bid, sum(result['engineRun'] for result, _ in results), flush=True)
        samples.append(record)

    data = {'samples':samples, 'bosses':catalog,
            'bossNames':{str(bid):mechanics.encounter(encounters,bid)[1]['title'] for bid in catalog},
            'journal':JOURNAL,'cooldowns':cooldowns,
            'skillAuditCounts':dict(Counter(row['status'] for row in reviews))}
    write_json(output/'dungeon-input.json', data)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=paths.RESULTS/'phase13/analysis')
    damage_done.add_options(parser)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists():
        parser.error(f'Output already exists: {output}')
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as staging:
        destination = Path(staging)/'analysis'
        destination.mkdir()
        run(destination, effect_cache=damage_done.from_options(args))
        destination.rename(output)
