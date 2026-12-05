"""Targeted WCL v2 supplementary collector for Golden Serpent Subtlety defense verification.

Fetches ONLY:
1. Friendly `Debuffs` stream (filtered to Spit Gold / Molten Gold spell IDs 265773, 1306736,
   1312104, 265914) for 6 representative Cloak-on-Spit-Gold fights (5 pre-impact + 1 post-impact).
2. Pre-pull friendly `Casts` (pull.startTime - 150s .. pull.startTime, filtered to the Rogue's
   sourceID) for 6 representative multi-Evasion fights (Ev=[2,6], Ev=[3,7], Ev=[2,7]) to verify
   pre-pull Evasion/Cloak cooldown state.

All raw GraphQL responses are cached under:
    data/experiments/golden-serpent-defense-verification/
so subsequent runs are 100% offline and reproducible.
"""
import json
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from battle_analysis import collector, paths

OUT_DIR = paths.data_path('experiments', 'golden-serpent-defense-verification')

DEBUFF_QUERY = '''query($code:String!,$fight:Int!,$start:Float!,$end:Float!,$filter:String){
  reportData{report(code:$code){
    code revision
    events(fightIDs:[$fight],startTime:$start,endTime:$end,dataType:Debuffs,
           hostilityType:Friendlies,filterExpression:$filter,
           useActorIDs:true,useAbilityIDs:true,limit:10000){
      data nextPageTimestamp
    }
  }}
}'''

PREPULL_CASTS_QUERY = '''query($code:String!,$fight:Int!,$start:Float!,$end:Float!,$sourceID:Int!){
  reportData{report(code:$code){
    code revision
    events(fightIDs:[$fight],startTime:$start,endTime:$end,dataType:Casts,
           hostilityType:Friendlies,sourceID:$sourceID,
           useActorIDs:true,useAbilityIDs:true,limit:10000){
      data nextPageTimestamp
    }
  }}
}'''

DEBUFF_TARGETS = [
    '3RqCaFm7fhDWQjcK-6-2139-auto',
    'PDgqncz2jhyaLHpW-44-2139-2',
    'JNkarzYMmDxAw3Wh-8-2139-auto',
    'HGBvLD7nwQhVrjcT-17-2139-2',
    '1b9v7Z4FqkCwxpdX-7-2139-auto',
    'nVG82kQTgPaDXbvh-31-2139-2',
]

PREPULL_TARGETS = [
    'qPA7pCNtzcwF29YM-9-2139-auto',
    'vNHF8mLjBPwn16ah-12-2139-auto',
    'fAvBRtjbKxGqdMWL-289-2139-auto',
    'v8RwTaQVj6D4xYqz-9-2139-2',
    'hLDXVWNBCwaR3j6r-39-2139-auto',
    'ZjgCNa2kAH7GLvrw-1-2139-auto',
]


def find_cache_dir(dirname: str) -> Path:
    base = paths.wcl_cache()
    matches = [p.parent for p in base.rglob('fights.json') if p.parent.name == dirname]
    if not matches:
        raise FileNotFoundError(f'Cannot find cached fight directory: {dirname}')
    return matches[0]


def load_fight_meta(cache_dir: Path):
    fjson = json.loads((cache_dir / 'fights.json').read_bytes())['data']['reportData']['report']
    mjson = json.loads((cache_dir / 'master-data.json').read_bytes())['data']['reportData']['report']['masterData']
    code = fjson['code']
    fight = fjson['fights'][0]
    fid = fight['id']
    pulls = [p for p in fight.get('dungeonPulls', []) if p.get('encounterID') == 2139]
    pull = [p for p in pulls if p.get('kill')][0] if any(p.get('kill') for p in pulls) else pulls[0]
    rogues = [a for a in mjson['actors'] if a.get('type') == 'Player' and a.get('subType') == 'Rogue']
    return code, fid, pull, rogues


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    wcl = collector.WCL()

    # 1. Fetch Spit Gold / Molten Gold friendly Debuffs
    debuff_dir = OUT_DIR / 'spit-gold-debuffs'
    debuff_dir.mkdir(parents=True, exist_ok=True)
    spit_filter = 'ability.id IN (265773, 1306736, 1312104, 265914)'

    for dirname in DEBUFF_TARGETS:
        out_path = debuff_dir / f'{dirname}-debuffs.json'
        if out_path.exists():
            print(f'[cached] {out_path}')
            continue
        cdir = find_cache_dir(dirname)
        code, fid, pull, _ = load_fight_meta(cdir)
        data, body = wcl.query(DEBUFF_QUERY, {
            'code': code,
            'fight': fid,
            'start': pull['startTime'],
            'end': pull['endTime'],
            'filter': spit_filter,
        })
        out_path.write_bytes(body)
        n = len(data['reportData']['report']['events']['data'])
        nxt = data['reportData']['report']['events']['nextPageTimestamp']
        print(f'[fetched] {out_path.name}: {n} events (next={nxt})')

    # 2. Fetch pre-pull Rogue casts (-150s .. pull.startTime)
    prepull_dir = OUT_DIR / 'prepull-rogue-casts'
    prepull_dir.mkdir(parents=True, exist_ok=True)

    for dirname in PREPULL_TARGETS:
        out_path = prepull_dir / f'{dirname}-prepull.json'
        if out_path.exists():
            print(f'[cached] {out_path}')
            continue
        cdir = find_cache_dir(dirname)
        code, fid, pull, rogues = load_fight_meta(cdir)
        # Pick Subtlety rogue (if multiple rogues, check casts-friendlies-01.json)
        casts_f = json.loads((cdir / 'casts-friendlies-01.json').read_bytes())['data']['reportData']['report']['events']['data']
        sub_rogue = None
        for r in rogues:
            if any(e.get('sourceID') == r['id'] and e.get('abilityGameID') in (185313, 185438, 121471) for e in casts_f):
                sub_rogue = r
                break
        if sub_rogue is None:
            raise ValueError(f'No Subtlety Rogue found in {dirname}')
        start_t = max(0, pull['startTime'] - 150000)
        end_t = pull['startTime']
        data, body = wcl.query(PREPULL_CASTS_QUERY, {
            'code': code,
            'fight': fid,
            'start': start_t,
            'end': end_t,
            'sourceID': sub_rogue['id'],
        })
        out_path.write_bytes(body)
        n = len(data['reportData']['report']['events']['data'])
        nxt = data['reportData']['report']['events']['nextPageTimestamp']
        print(f'[fetched] {out_path.name} ({sub_rogue["name"]}): {n} events (next={nxt})')


if __name__ == '__main__':
    main()
