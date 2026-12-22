"""Golden Serpent group-pressure exploration for the Holy Paladin guide prototype.

Reads boss_timeline output (timelines.json) plus raw WCL caches; writes pressure.json.
Usage (repo root, after boss_timeline wrote results/boss-2139-all25):
    python3 prototypes/holy-paladin-serpent/pressure.py
"""
import json, statistics, sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from battle_analysis import paths, collector  # noqa: E402
from battle_analysis.events import Pull, hit_amount, is_lethal_damage, has_target_hp  # noqa: E402

TIMELINES = ROOT/'results/boss-2139-all25/timelines.json'
OUT = ROOT/'results/proto-holy-paladin-serpent/pressure.json'
BIN = 1000
WINDOWS = {'serpentine_gust': 8000, 'spit_gold': 9000, 'tail_thrash': 3000}


def main():
    tl = json.loads(TIMELINES.read_text())
    curve = defaultdict(list)           # second -> list of group dmg % of total max HP
    rounds = defaultdict(lambda: defaultdict(list))
    deaths = []
    by_ability = defaultdict(float)
    names = {}
    pulls_meta = []
    for p in tl['pulls']:
        raw = paths.resolve(p['rawDir'], ROOT)
        pull = Pull(collector.read_sample(raw, {'code': p['reportCode'], 'fight': p['fightId'], 'pull': p['dungeonPullId']}, 2139))
        names.update(pull.names)
        party = pull.party
        maxhp = {}
        hits = [e for e in pull.streams['damage-taken'] if e['type'] == 'damage' and e['targetID'] in party and e['sourceID'] not in party]
        for e in hits:
            if has_target_hp(e):
                maxhp[e['targetID']] = max(maxhp.get(e['targetID'], 0), e['maxHitPoints'])
        total_max = sum(maxhp.values()) or 1
        per_sec = defaultdict(float)
        hp_track = {}
        for e in sorted(hits, key=lambda e: e['timestamp']):
            off = e['timestamp'] - pull.start
            amt = hit_amount(e)
            per_sec[off // BIN] += amt
            by_ability[e['abilityGameID']] += amt / total_max
            if is_lethal_damage(e):
                deaths.append({'pull': p['pullId'], 'offsetMs': off, 'spec': party[e['targetID']]['spec'],
                               'ability': pull.names.get(e['abilityGameID']), 'abilityId': e['abilityGameID']})
        for s in range(int(pull.duration // BIN) + 1):
            curve[s].append(per_sec.get(s, 0) / total_max * 100)
        # HP samples for min-HP per window
        hp_events = sorted([e for e in pull.streams['damage-taken'] + pull.streams['healing'] if e.get('targetID') in party and has_target_hp(e)], key=lambda e: e['timestamp'])
        idx = defaultdict(int)
        for key, win in WINDOWS.items():
            occ = [o for o in p['occurrences'] if o['canonicalKey'] == key and o.get('scheduled')]
            occ.sort(key=lambda o: o['offsetMs'])
            for n, o in enumerate(occ, 1):
                lo, hi = pull.start + o['offsetMs'], pull.start + o['offsetMs'] + win
                dmg = sum(hit_amount(e) for e in hits if lo <= e['timestamp'] <= hi)
                lows = [e['hitPoints'] / e['maxHitPoints'] for e in hp_events if lo <= e['timestamp'] <= hi]
                below50 = len({e['targetID'] for e in hp_events if lo <= e['timestamp'] <= hi and e['hitPoints'] / e['maxHitPoints'] < 0.5})
                rounds[key][n].append({'dmgPct': dmg / total_max * 100, 'minHp': min(lows) * 100 if lows else None, 'playersBelow50': below50, 'pull': p['pullId']})
        pulls_meta.append({'pull': p['pullId'], 'key': p['keystoneLevel'], 'durationMs': p['durationMs'],
                           'specs': [v['spec'] + ' ' + v.get('subType', '') for v in party.values()]})
    med = lambda xs: round(statistics.median(xs), 1) if xs else None
    out = {
        'pulls': pulls_meta,
        'curve': [{'s': s, 'median': med(v), 'p75': round(sorted(v)[int(len(v) * .75)], 1), 'n': len(v)} for s, v in sorted(curve.items())],
        'rounds': {k: {n: {'n': len(v), 'dmgPctMedian': med([x['dmgPct'] for x in v]),
                           'minHpMedian': med([x['minHp'] for x in v if x['minHp'] is not None]),
                           'below50Median': med([x['playersBelow50'] for x in v])} for n, v in sorted(r.items())} for k, r in rounds.items()},
        'deaths': deaths,
        'damageShareByAbility': sorted(({'ability': names.get(a, a), 'id': a, 'groupHpPctPerPull': round(v / len(tl['pulls']) * 100, 1)} for a, v in by_ability.items()), key=lambda x: -x['groupHpPctPerPull'])[:15],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print(json.dumps({k: out[k] for k in ('rounds', 'deaths', 'damageShareByAbility')}, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
