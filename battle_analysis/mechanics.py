"""Read and validate encounter mechanics shared by collection and analysis."""
import json
from pathlib import Path

CONFIG = Path(__file__).with_name('mechanics.json')


def read_config(path=CONFIG):
    return json.loads(Path(path).read_text())


def encounter(config, encounter_id=None):
    key = config['defaultEncounterId'] if encounter_id is None else encounter_id
    entry = config['encounters'].get(str(key))
    if entry is None:
        raise ValueError(f'Encounter {key} is not configured')
    return key, entry


def select_mechanic(entry, name=None):
    matches = [m for m in entry['mechanics'] if name is None or m['name']==name or name in m['castSpellIds'] or name in m['damageSpellIds']]
    if len(matches)!=1:
        raise ValueError(f'Select one mechanism from {[m["name"] for m in entry["mechanics"]]}')
    rule, = matches
    for key in ('sourceNpcGameIds','castSpellIds','damageSpellIds'):
        if not rule[key] or any(type(i) is not int or i<=0 for i in rule[key]):
            raise ValueError(f'{rule["name"]}: expected positive game IDs for {key}')
    lo,hi = rule['matchWindowMs']
    if lo>hi or min(rule['pulseToleranceMs'], rule['absorbMatchMs'])<0 or rule['targetPolicy'] not in {'group','single'}:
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
    primary = declared if declared is not None else observed[0] if len(observed)==1 else None
    if declared is not None:
        basis = 'cast_target'
    elif primary is not None:
        basis = 'unique_damage_target'
    else:
        basis = 'unknown'
    return {'castTargetID':declared,'observedTargetIDs':observed,
            'primaryTargetID':primary,'basis':basis,
            'otherObservedTargetIDs':[i for i in observed if i!=primary] if primary is not None else []}
