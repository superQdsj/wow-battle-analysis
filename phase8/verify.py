"""Verify phase-eight outputs, their raw references, and conservative associations."""
from collections import Counter
import json
from pathlib import Path

from analyze import waves_from_events
from mechanics import targets_for

ROOT = Path(__file__).resolve().parent.parent
PHASE = ROOT / 'phase8'


def verify_references(document, raw):
    pages = {}
    refs = set()

    def resolve(ref):
        name, pointer = ref.split('#', 1)
        if name not in pages:
            pages[name] = json.loads((raw/name).read_bytes())
        node = pages[name]
        for key in pointer.strip('/').split('/'):
            node = node[int(key)] if isinstance(node,list) else node[key]
        refs.add(ref)
        return node

    def walk(node):
        if isinstance(node, list):
            for item in node:
                walk(item)
        elif isinstance(node, dict):
            if 'ref' in node:
                assert {k:v for k,v in node.items() if k!='ref'} == resolve(node['ref'])
            for key,value in node.items():
                if key in {'hitRef','applicationRef','lastSeenRef'}:
                    resolve(value)
                else:
                    walk(value)

    walk(document)
    return len(refs)


def main():
    baselines = ('phase6/sample-1-replay','phase6/sample-2/reviewed','phase7/sample-3/reviewed')
    for i,previous in enumerate(baselines,1):
        for filename in ('matrix.md','evidence.json'):
            assert (ROOT/previous/filename).read_bytes() == (PHASE/'regression'/f'sample-{i}'/filename).read_bytes()
        print(f'Golden Serpent {i}: matrix and evidence byte-identical')

    for boss, expected_pulses, damage_count in [('mchimba',[1]*3,15),('council',[1]*4,4),('dazar',[4]*5,20)]:
        folder = PHASE/boss
        doc = json.loads((folder/'result/evidence.json').read_bytes())
        assert [r['pulseCount'] for r in doc['rounds']] == expected_pulses
        assert not doc['unmatchedDamage'] and not doc['unmatchedAbsorbs']
        hits = [e for r in doc['rounds'] for pulse in r['pulses'] for e in pulse['hits']]
        assert len(hits)==damage_count
        count = verify_references(doc, folder/'raw')
        print(boss, expected_pulses, len(hits), f'{count} unique raw references')
        if boss=='council':
            assert all(r['targeting']['basis']=='cast_target' for r in doc['rounds'])
        elif boss=='dazar':
            assert all(r['targeting']['basis']=='unique_damage_target' for r in doc['rounds'])
            immune_hits = [e for pulse in doc['rounds'][2]['pulses'] for e in pulse['hits']]
            assert len(immune_hits)==4 and all(e['amount']==0 and e['hitType']==10 for e in immune_hits)
            assert Counter(e['abilityGameID'] for e in hits)=={268587:5,268589:5,268590:5,268591:5}
        if boss!='mchimba':
            assert all(r['targeting']['primaryTargetID']==473 for r in doc['rounds'])
            assert all(not p['missingPulses'] for r in doc['rounds'] for p in r['players'].values())

    casts = [{'sourceID':15, 'timestamp':100}, {'sourceID':15, 'timestamp':140}]
    hit = {'sourceID':15, 'targetID':2, 'timestamp':150, 'amount':0}
    _, unmatched = waves_from_events(casts, [hit], [0,100], 10)
    assert unmatched==[hit]
    assert targets_for({'targetID':-1}, [hit, {**hit,'targetID':3}], {2,3})['primaryTargetID'] is None
    assert targets_for({'targetID':3}, [hit], {2,3})['otherObservedTargetIDs']==[2]
    print('Ambiguous overlap and unknown/collateral target checks passed')


if __name__=='__main__':
    main()
