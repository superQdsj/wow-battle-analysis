"""Select and analyze ten distinct Kings' Rest rosters from Warcraft Logs."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path

from discover import ROOT
from collect import collect

PHASE = ROOT/'phase9'
REQUIRED = {('Paladin','Holy'),('Rogue','Subtlety')}


def load(path):
    return json.loads(Path(path).read_bytes())


def report(path):
    return load(path)['data']['reportData']['report']


def collect_candidates():
    rows = [row for page in sorted((PHASE/'rankings').glob('page-*.json'))
            for row in load(page)['data']['worldData']['encounter']['fightRankings']['rankings']]
    chosen = [
        {'code':'1fPnAdcbGTBJk28C','fight':11,'raw':'raw','result':'phase8/regression/sample-1'},
        {'code':'1b9v7Z4FqkCwxpdX','fight':7,'raw':'phase6/sample-2/raw','result':'phase8/regression/sample-2'},
    ]
    used_names = set()
    for sample in chosen:
        evidence = load(ROOT/sample['result']/'evidence.json')
        used_names.update(a['name'].casefold() for a in evidence['party'].values())
    used_codes = {sample['code'] for sample in chosen}
    for row in rows:
        if len(chosen)==10:
            break
        code, fight = (row['report'][k] for k in ('code','fightID'))
        players = {a['name'].casefold() for a in row['team']}
        specs = {(a['class'],a['spec']) for a in row['team']}
        if not code or fight is None or code in used_codes or players & used_names:
            continue
        if row['bracketData'] not in (24,23) or not REQUIRED <= specs:
            continue
        sample_path = f'phase9/samples/team-{len(chosen)+1:02}'
        chosen.append({'code':code,'fight':fight,'raw':sample_path+'/raw','result':sample_path+'/result','ranking':row})
        used_names.update(players)
        used_codes.add(code)
    if len(chosen)!=10:
        raise ValueError(f'Only {len(chosen)} eligible rosters')
    for i,sample in enumerate(chosen,1):
        sample['team']=i
    return chosen


def download(sample):
    raw = ROOT/sample['raw']
    if not raw.exists():
        collect(sample['code'],sample['fight'],raw)
    return sample


if __name__=='__main__':
    candidates = collect_candidates()
    (PHASE/'cohort.json').write_text(json.dumps(candidates,ensure_ascii=False,indent=2)+'\n')
    with ThreadPoolExecutor(max_workers=3) as executor:
        list(executor.map(download,candidates[2:]))
    from analyze import analyze
    for sample in candidates[2:]:
        analyze(ROOT/sample['raw'],sample['fight'],ROOT/sample['result'],reviewed=True,baseline=ROOT/'raw')
