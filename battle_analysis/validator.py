"""Verify event provenance and accounting against raw WCL streams."""
from collections import Counter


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
