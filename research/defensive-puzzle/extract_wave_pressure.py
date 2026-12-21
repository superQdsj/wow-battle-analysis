"""Per-wave pressure table for the defensive-puzzle prototypes (Issue #41).

Reads only the local Golden Serpent (encounter 2139) caches and writes one small
JSON that the prototypes embed:

* boss schedule: median Serpentine Gust / Spit Gold / Lucre's Call offsets;
* per Gust wave: non-tank lowest-HP distribution, how often a party mitigation
  aura was up, whether the Animated Guardian was still slamming;
* Subtlety Rogue calibration: lowest HP per wave grouped by which layers were
  up on the Gust ticks (Feint / Cloak / Evasion / the 10% stealth-exit DR /
  party aura), used to tune the prototype risk model.

Every aggregate keeps a few ``file#JSON Pointer`` refs for spot checks.

    python3 research/defensive-puzzle/extract_wave_pressure.py
    python3 research/defensive-puzzle/extract_wave_pressure.py --bundle research/defensive-puzzle/prototypes/puzzle-data.js
"""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import statistics
import sys

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from battle_analysis import paths  # noqa: E402
from battle_analysis.collector import EVIDENCE_ROOT, choose_pull, read_report  # noqa: E402
from battle_analysis.events import Pull, has_target_hp  # noqa: E402

ENCOUNTER = 2139
GUST_CAST, GUST_TICK = 1311987, 1311988
SPIT_CAST = 265773
LUCRE = 265923
HEAVY_SLAMS = 1310755

TANK_SPECS = {'Blood', 'Protection', 'Guardian', 'Brewmaster', 'Vengeance'}

# Party mitigation auras as they show up in the target's ``buffs`` string.
PARTY_AURAS = {
    145629: '反魔法领域', 97463: '集结呐喊', 374227: '微风', 31821: '光环掌握',
    211210: '光环掌握', 325174: '灵魂链接图腾', 1307578: '盘魂壁障', 81782: '真言术：障',
}
FEINT, CLOAK, EVASION, STEALTH_DR = 1966, 31224, 5277, 386237

REF_LIMIT = 3
# Only the streams this table reads, so the issue-18 party-timeline caches (no buffs/healing) count too.
STREAMS = ('casts-enemies', 'damage-taken')
REQUIRED = ('fights.json', 'master-data.json') + tuple(f'{stem}-01.json' for stem in STREAMS)


def find_pull_dirs():
    wcl = paths.wcl_cache()
    by_key = {}
    for pattern in ('*-2139-*', 'research-v1/kings-rest-extra-2139/*-2139-*', 'issue-18-party-timelines/runs/*/*-2139-*'):
        for raw in sorted(wcl.glob(pattern)):
            if not all((raw/name).exists() for name in REQUIRED):
                continue
            meta = read_report(raw/'fights.json')
            parts = raw.name.split('-')
            fight, pull = choose_pull(meta, int(parts[1]), None if parts[3] == 'auto' else int(parts[3]), ENCOUNTER)
            by_key.setdefault((meta['code'], fight['id'], pull['id']), raw)
    return sorted(by_key.values(), key=lambda p: p.name)


def load(raw):
    """Pull view with just ``STREAMS``; same paging and ref format as ``collector.load_events``."""
    meta = read_report(raw/'fights.json')
    parts = raw.name.split('-')
    fight, pull = choose_pull(meta, int(parts[1]), None if parts[3] == 'auto' else int(parts[3]), ENCOUNTER)
    master = read_report(raw/'master-data.json')['masterData']
    streams = {}
    for stem in STREAMS:
        records = []
        for path in sorted(raw.glob(f'{stem}-*.json'), key=lambda p: int(p.stem.rsplit('-', 1)[1])):
            for row, event in enumerate(read_report(path)['events']['data']):
                if event['fight'] == fight['id'] and pull['startTime'] <= event['timestamp'] <= pull['endTime']:
                    records.append({**event, 'ref': f'{path.name}#{EVIDENCE_ROOT}/events/data/{row}'})
        streams[stem] = sorted(records, key=lambda event: event['timestamp'])
    return Pull((meta, fight, pull, master, streams))


def buff_ids(event):
    return {int(token) for token in (event.get('buffs') or '').split('.') if token}


def pct(values, q):
    values = sorted(values)
    if not values:
        return None
    k = (len(values) - 1)*q
    lo, hi = int(k), min(int(k) + 1, len(values) - 1)
    return round(values[lo] + (values[hi] - values[lo])*(k - lo), 1)


def summarize(values):
    return {
        'n': len(values),
        'median': round(statistics.median(values), 1) if values else None,
        'p10': pct(values, 0.10),
        'below35': sum(v < 35 for v in values),
        'below20': sum(v < 20 for v in values),
    }


def analyze_pull(raw, pull):
    rel = lambda event: event['timestamp'] - pull.start  # noqa: E731
    prefix = f'{raw.relative_to(paths.wcl_cache()).as_posix()}/'
    enemy = pull.streams['casts-enemies']
    taken = pull.streams['damage-taken']
    schedule = defaultdict(list)
    for event in enemy:
        if event['type'] == 'begincast' and event['abilityGameID'] in (GUST_CAST, SPIT_CAST, LUCRE):
            schedule[event['abilityGameID']].append((rel(event), prefix + event['ref']))
    ticks = sorted((e for e in taken if e['abilityGameID'] == GUST_TICK), key=lambda e: e['timestamp'])
    party = {pid: info for pid, info in pull.party.items() if info['spec'] not in TANK_SPECS}
    rogues = {pid for pid, info in pull.party.items() if info.get('subType') == 'Rogue' and info['spec'] == 'Subtlety'}
    waves = []
    for index, (start, ref) in enumerate(schedule[GUST_CAST], 1):
        stop = schedule[GUST_CAST][index][0] if index < len(schedule[GUST_CAST]) else pull.duration + 1
        wave_ticks = [e for e in ticks if start <= rel(e) < min(stop, start + 12000)]
        if not wave_ticks:
            continue
        first, last = rel(wave_ticks[0]), rel(wave_ticks[-1])
        lo, hi = first - 200, last + 800
        window = [e for e in taken if lo <= rel(e) <= hi]
        players = []
        for pid in party:
            hp = [100*e['hitPoints']/e['maxHitPoints'] for e in window if e['targetID'] == pid and has_target_hp(e)]
            own_ticks = [e for e in wave_ticks if e['targetID'] == pid]
            if not hp or not own_ticks:
                continue
            auras = set().union(*(buff_ids(e) for e in own_ticks))
            covered = lambda aura: sum(aura in buff_ids(e) for e in own_ticks)  # noqa: E731
            players.append({
                'id': pid, 'spec': f"{party[pid].get('subType')}-{party[pid]['spec']}", 'minHp': round(min(hp), 1),
                'party': sorted({PARTY_AURAS[a] for a in auras if a in PARTY_AURAS}),
                'rogue': pid in rogues,
                'layers': {'feint': covered(FEINT), 'cloak': covered(CLOAK), 'evasion': covered(EVASION),
                           'stealthDr': covered(STEALTH_DR), 'ticks': len(own_ticks)},
                'ref': prefix + own_ticks[0]['ref'],
            })
        guardian = any(e['abilityGameID'] == HEAVY_SLAMS for e in window)
        waves.append({'wave': index, 'castMs': start, 'firstTickMs': first, 'lastTickMs': last,
                      'guardian': guardian, 'ref': ref, 'players': players})
    return {'pull': raw.name, 'durationMs': pull.duration, 'kill': pull.pull['kill'],
            'keystoneLevel': pull.fight.get('keystoneLevel'), 'schedule': schedule, 'waves': waves}


def rogue_bucket(player):
    layers = player['layers']
    if layers['cloak']:
        return 'cloak'
    has_party = bool(player['party'])
    if layers['evasion'] >= 4:
        core = 'feint+evasion'
    elif layers['stealthDr'] >= 5:
        core = 'feint+stealthDr'
    elif layers['stealthDr']:
        core = 'feint+partialStealthDr'
    elif layers['feint'] >= 5:
        core = 'feint'
    else:
        core = 'noFeint'
    return core + ('+party' if has_party else '')


def build(pull_dirs):
    pulls = [analyze_pull(raw, load(raw)) for raw in pull_dirs]
    by_wave = defaultdict(list)
    for pull in pulls:
        for wave in pull['waves']:
            by_wave[wave['wave']].append(wave)

    waves = []
    for index in sorted(by_wave):
        group = by_wave[index]
        hp = [p['minHp'] for w in group for p in w['players']]
        party_cover = [w for w in group if w['players'] and sum(bool(p['party']) for p in w['players']) * 2 >= len(w['players'])]
        waves.append({
            'wave': index,
            'pulls': len(group),
            'castMs': int(statistics.median(w['castMs'] for w in group)),
            'firstTickMs': int(statistics.median(w['firstTickMs'] for w in group)),
            'lastTickMs': int(statistics.median(w['lastTickMs'] for w in group)),
            'guardianPulls': sum(w['guardian'] for w in group),
            'partyAuraPulls': len(party_cover),
            'nonTankMinHp': summarize(hp),
            'refs': [w['ref'] for w in group[:REF_LIMIT]],
        })

    schedule = {}
    for key, spell in (('gust', GUST_CAST), ('spitGold', SPIT_CAST), ('lucresCall', LUCRE)):
        columns = defaultdict(list)
        for pull in pulls:
            for i, (offset, _) in enumerate(pull['schedule'][spell]):
                columns[i].append(offset)
        schedule[key] = [{'index': i + 1, 'castMs': int(statistics.median(v)), 'pulls': len(v)}
                         for i, v in sorted(columns.items()) if len(v) >= 3]

    buckets = defaultdict(list)
    refs = defaultdict(list)
    for pull in pulls:
        for wave in pull['waves']:
            for player in wave['players']:
                if player['rogue']:
                    key = rogue_bucket(player)
                    buckets[key].append(player['minHp'])
                    if len(refs[key]) < REF_LIMIT:
                        refs[key].append(player['ref'])
    calibration = {key: {**summarize(values), 'refs': refs[key]} for key, values in sorted(buckets.items())}

    durations = sorted(p['durationMs'] for p in pulls)
    return {
        'schemaVersion': 1,
        'encounterId': ENCOUNTER,
        'source': 'research/defensive-puzzle/extract_wave_pressure.py (offline, data/wcl only)',
        'pulls': len(pulls),
        'pullIds': [p['pull'] for p in pulls],
        'kills': sum(bool(p['kill']) for p in pulls),
        'keystoneLevels': {str(k): sum(p['keystoneLevel'] == k for p in pulls) for k in sorted({p['keystoneLevel'] for p in pulls})},
        'durationMs': {'median': int(statistics.median(durations)), 'min': durations[0], 'max': durations[-1]},
        'schedule': schedule,
        'waves': waves,
        'rogueCalibration': calibration,
        'notes': [
            'minHp = lowest target hitPoints/maxHitPoints on any damage-taken event from first Gust tick -0.2s to last tick +0.8s.',
            'partyAuraPulls = pulls where at least half of the non-tanks carried a party mitigation aura on a Gust tick.',
            'Rogue buckets read the auras on the rogue\'s own Gust ticks; stealthDr = 386237.',
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--output', default=str(REPO_ROOT/'results'/'defensive-puzzle'/'wave-pressure.json'))
    parser.add_argument('--bundle', help='also write a `window.PUZZLE_PRESSURE = …` JS file for the prototypes')
    options = parser.parse_args()
    dirs = find_pull_dirs()
    if not dirs:
        sys.exit('no cached 2139 pulls under ' + str(paths.wcl_cache()))
    result = build(dirs)
    output = Path(options.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    paths.write_json(output, result)
    print(f'{result["pulls"]} pulls -> {paths.display(output)}')
    if options.bundle:
        Path(options.bundle).write_text(
            '// Generated by research/defensive-puzzle/extract_wave_pressure.py; do not edit by hand.\n'
            'window.PUZZLE_PRESSURE = ' + json.dumps(result, ensure_ascii=False, indent=1) + ';\n', encoding='utf-8')
        print('bundle ->', options.bundle)
    for wave in result['waves']:
        hp = wave['nonTankMinHp']
        print(f"G{wave['wave']} cast {wave['castMs']/1000:6.1f}s pulls {wave['pulls']:2} guardian {wave['guardianPulls']:2} "
              f"partyAura {wave['partyAuraPulls']:2}  minHp med {hp['median']} p10 {hp['p10']} <35 {hp['below35']}/{hp['n']} <20 {hp['below20']}")
    for key, row in result['rogueCalibration'].items():
        print(f"{key:28} n={row['n']:3} med {row['median']} p10 {row['p10']} <35 {row['below35']} <20 {row['below20']}")


if __name__ == '__main__':
    main()
