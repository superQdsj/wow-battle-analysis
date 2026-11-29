"""Verify event provenance, accounting and the frozen phase-nine comparison."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path


PHASE9_BASELINE = Path(__file__).with_name('phase9_baseline.json')


def canonical(data):
    # Normalize integer object keys in exactly the same way as the written JSON.
    return json.loads(json.dumps(data, ensure_ascii=False))


def digest(data):
    body = json.dumps(canonical(data), sort_keys=True, separators=(',', ':'), ensure_ascii=False)
    return sha256(body.encode()).hexdigest()


def verify_references(documents, streams):
    index = {event['ref']:event for events in streams.values() for event in events}
    refs = set()

    def resolve(ref):
        if ref not in index:
            raise ValueError(f'Broken raw evidence reference: {ref}')
        refs.add(ref)
        return index[ref]

    def walk(node):
        if isinstance(node, list):
            for value in node:
                walk(value)
        elif isinstance(node, dict):
            if 'ref' in node and 'timestamp' in node and node != resolve(node['ref']):
                raise ValueError(f"Evidence event does not match raw data: {node['ref']}")
            for key, value in node.items():
                if isinstance(value, str) and (key == 'ref' or key.endswith('Ref')):
                    resolve(value)
                elif isinstance(value, list) and (key == 'refs' or key.endswith('Refs')):
                    for ref in value:
                        resolve(ref)
                else:
                    walk(value)

    walk(documents)
    return len(refs)


def verify_review_sources(reviews, metadata, fight, streams):
    index = {event['ref']:event for events in streams.values() for event in events}
    for aid, record in reviews.items():
        for source in record['sources']:
            if (source['code'], source['fight']) != (metadata['code'], fight['id']):
                continue
            if index.get(source['ref'], {}).get('abilityGameID') != aid:
                raise ValueError(f"Invalid review source for {aid}: {source['ref']}")


def verify_accounting(evidence, streams, rule):
    boss_ids = evidence['bossActorID']
    bosses = {boss_ids} if isinstance(boss_ids, int) else set(boss_ids)
    party = set(evidence['party'])
    damage_ids = set(rule['damageSpellIds'])
    waves = evidence['rounds']
    hits = [hit for wave in waves for pulse in wave['pulses'] for hit in pulse['hits']]
    absorbs = [row['event'] for wave in waves for player in wave['players'].values() for row in player['absorbs']]
    expected = [
        ('boss casts', [wave['cast'] for wave in waves], [
            e for e in streams['casts-enemies'] if e['type'] == 'cast'
            and e['sourceID'] in bosses and e['abilityGameID'] in rule['castSpellIds']]),
        ('damage', hits + evidence['unmatchedDamage'], [
            e for e in streams['damage-taken'] if e['type'] == 'damage' and e['sourceID'] in bosses
            and e['targetID'] in party and e['abilityGameID'] in damage_ids]),
        ('absorbs', absorbs + evidence['unmatchedAbsorbs'], [
            e for e in streams['healing'] if e['type'] == 'absorbed' and e.get('attackerID') in bosses
            and e['targetID'] in party and e.get('extraAbilityGameID') in damage_ids]),
    ]
    for name, actual, raw in expected:
        if Counter(e['ref'] for e in actual) != Counter(e['ref'] for e in raw):
            raise ValueError(f'Dropped or duplicated {name}')
    return {'rounds':len(waves), 'damageRecords':len(hits), 'matchedAbsorbs':len(absorbs)}


def comparison(samples, rates, timing):
    return {'samples':samples, 'byRound':rates, 'timing':timing}


def baseline_hashes(document):
    return {
        'samples':{str(sample['team']):digest(sample) for sample in document['samples']},
        'byRound':digest(document['byRound']),
        'timing':digest(document['timing']),
    }


def differences(old, new, path=''):
    if old == new:
        return []
    if isinstance(old, dict) and isinstance(new, dict):
        fields = sorted(old.keys() | new.keys())
        return [change for field in fields
                for change in differences(old.get(field), new.get(field),
                                          path+'/'+field.replace('~', '~0').replace('/', '~1'))]
    if isinstance(old, list) and isinstance(new, list) and len(old) == len(new):
        return [change for i, (before, after) in enumerate(zip(old, new))
                for change in differences(before, after, f'{path}/{i}')]
    return [{'path':path, 'phase9':old, 'current':new}]


def regression(legacy, current, metrics):
    expected = json.loads(PHASE9_BASELINE.read_bytes())
    if baseline_hashes(legacy) != expected:
        mismatched = differences(expected, baseline_hashes(legacy))
        raise ValueError(f'80 ms replay diverged from phase nine: {mismatched}')
    changes = differences(canonical(legacy), canonical(current))
    return {'baselineVerified':True,
            'scope':'Frozen phase-nine samples, per-round aggregates and per-cast timing',
            'changeReason':'Damage grouping and absorb association switched independently from 80 ms to 100 ms.',
            'changedRounds':metrics, 'changes':changes,
            'additionalOutputs':['cast timing roles and distributions', 'skill review queue', 'anomaly report']}
