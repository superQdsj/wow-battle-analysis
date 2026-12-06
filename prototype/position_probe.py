#!/usr/bin/env python3
"""Player-position probe for issue #6 (research prototype, not part of ``make blueprint``).

WCL damage-taken and healing events carry the position of one actor: the
target when ``resourceActor == 2`` and the source when ``resourceActor == 1``.
This script reads those positions from the offline cache (read-only) and prints
the tables used in ``research/coordinates/notes.md``.

    python3 prototype/position_probe.py coverage            # all 11 bosses
    python3 prototype/position_probe.py serpent             # 2139 Golden Serpent
    python3 prototype/position_probe.py serpent --json out.json

Units: WCL stores world coordinates in 1/100 yard; this script divides by 100.
Every row keeps the ``<pull dir>/<file>#<JSON Pointer>`` of its evidence.
Standard library only, plus the repository's ``battle_analysis`` readers.
"""
from __future__ import annotations

import argparse
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battle_analysis import collector, paths  # noqa: E402

PULL_DIRECTORY = re.compile(r'(?P<code>[^-]+)-(?P<fight>\d+)-(?P<encounter>\d+)-(?P<pull>\d+|auto)$')
SCALE = 100.0  # WCL coordinate units per yard

# Cache roots per boss, mirroring the Makefile ``blueprint`` target.
R = 'data/wcl/research-v1'
BOSS_CACHES = {
    2139: ('data/wcl', f'{R}/kings-rest-extra-2139'),
    **{boss: ('data/wcl',) for boss in (2142, 2140, 2143)},
    **{boss: (f'{R}/ruby-life-pools',) for boss in (2609, 2606, 2623)},
    **{boss: (f'{R}/temple-of-sethraliss',) for boss in (2124, 2125, 2126, 2127)},
}
POSITION_STREAMS = ('damage-taken', 'healing')

# 2139 Golden Serpent spell IDs (knowledge/boss-abilities.json).
# Observed in this cache (see notes): 1312104 lands once per target at the cast
# (impact, 5 yd splash) and 265773 ticks every 2 s on the afflicted players.
SPIT_GOLD_CAST = 265773      # begincast id; also the DoT tick id
SPIT_GOLD_IMPACT = 1312104
SPIT_GOLD_DOT = 265773
MOLTEN_GOLD = 265914         # pool damage (environment)
TAIL_THRASH = 265910
GUST_CAST = 1311987          # 5 s channel, pushes players back
GUST_TICK = 1311988
LUCRES_CALL = 265923


# ---------------------------------------------------------------- loading

def pull_directories(encounter):
    found = []
    for root in BOSS_CACHES[encounter]:
        base = paths.resolve(root)
        found.extend(sorted(p for p in base.glob(f'*-{encounter}-*') if p.is_dir()))
    return found


def load_pull(directory, encounter):
    match = PULL_DIRECTORY.fullmatch(directory.name)
    sample = {'code': match['code'], 'fight': int(match['fight'])}
    if match['pull'] != 'auto':
        sample['pull'] = int(match['pull'])
    meta, fight, pull, master, streams = collector.read_sample(directory, sample, encounter)
    party = dict(zip(fight['friendlyPlayers'], fight['friendlySpecs'], strict=True))
    actors = {actor['id']: actor for actor in master['actors']}
    return {
        'dir': directory.name, 'start': pull['startTime'], 'end': pull['endTime'],
        'party': {pid: {'spec': spec, 'class': actors[pid].get('subType'), 'name': actors[pid].get('name')}
                  for pid, spec in party.items()},
        'actors': actors, 'streams': streams,
    }


def position_owner(event):
    """Actor whose position the event carries, or ``None``."""
    if 'x' not in event or 'y' not in event:
        return None
    kind = event.get('resourceActor')
    if kind == 2:
        return event.get('targetID')
    if kind == 1:
        return event.get('sourceID')
    return None


def samples(pull):
    """Player ID -> time-ordered list of (t_ms_from_pull, x_yd, y_yd, facing, hp_frac, ref)."""
    by_player = defaultdict(list)
    for stem in POSITION_STREAMS:
        for event in pull['streams'][stem]:
            owner = position_owner(event)
            if owner not in pull['party']:
                continue
            hp = event.get('hitPoints'), event.get('maxHitPoints')
            by_player[owner].append((
                event['timestamp'] - pull['start'], event['x']/SCALE, event['y']/SCALE, event.get('facing'),
                hp[0]/hp[1] if hp[0] is not None and hp[1] else None,
                f"{pull['dir']}/{event['ref']}"))
    for rows in by_player.values():
        rows.sort(key=lambda row: row[0])
    return by_player


def position_at(rows, t, tolerance):
    """Nearest sample to ``t`` within ``tolerance`` ms (bisection on sorted rows)."""
    lo, hi = 0, len(rows)
    while lo < hi:
        mid = (lo + hi)//2
        if rows[mid][0] < t:
            lo = mid + 1
        else:
            hi = mid
    best = None
    for index in (lo - 1, lo):
        if 0 <= index < len(rows) and abs(rows[index][0] - t) <= tolerance:
            if best is None or abs(rows[index][0] - t) < abs(best[0] - t):
                best = rows[index]
    return best


def dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def quantiles(values, qs=(0.1, 0.5, 0.9)):
    values = sorted(values)
    if not values:
        return [None for _ in qs]
    return [values[min(len(values) - 1, int(q*len(values)))] for q in qs]


def fmt(value, digits=1):
    return '—' if value is None else f'{value:.{digits}f}'


# ---------------------------------------------------------------- coverage

def coverage_row(encounter):
    counts = Counter()
    rates, gaps, speeds = [], [], []
    xs, ys, facings, maps = [], [], [], Counter()
    first_ref = None
    pulls = pull_directories(encounter)
    for directory in pulls:
        pull = load_pull(directory, encounter)
        seconds = (pull['end'] - pull['start'])/1000
        for stem in POSITION_STREAMS:
            for event in pull['streams'][stem]:
                kind = event['type']
                counts[stem, kind, 'all'] += 1
                if 'x' in event:
                    counts[stem, kind, 'xy'] += 1
                    maps[event.get('mapID')] += 1
                    first_ref = first_ref or f"{pull['dir']}/{event['ref']}"
        for pid, rows in samples(pull).items():
            stamps = sorted({row[0] for row in rows})
            rates.append(len(stamps)/seconds)
            gaps.extend(b - a for a, b in zip(stamps, stamps[1:]))
            for a, b in zip(rows, rows[1:]):
                dt = (b[0] - a[0])/1000
                if 0.2 <= dt <= 1.0:
                    speeds.append(dist(a[1:3], b[1:3])/dt)
            xs.extend(row[1] for row in rows)
            ys.extend(row[2] for row in rows)
            facings.extend(row[3] for row in rows if row[3] is not None)
    share = lambda stem, kind: (counts[stem, kind, 'xy'], counts[stem, kind, 'all'])
    moving = [s for s in speeds if s > 1]
    return {
        'encounter': encounter, 'pulls': len(pulls),
        'damage': share('damage-taken', 'damage'), 'heal': share('healing', 'heal'),
        'absorbed': share('healing', 'absorbed'), 'removebuff': share('healing', 'removebuff'),
        'rate_median': median(rates) if rates else None, 'rate_q': quantiles(rates),
        'gap_q': quantiles(gaps, (0.5, 0.9, 0.99)),
        'speed_moving_q': quantiles(moving, (0.5, 0.9)),
        'x_span': (max(xs) - min(xs)) if xs else None, 'y_span': (max(ys) - min(ys)) if ys else None,
        'x_range': (min(xs), max(xs)) if xs else None, 'y_range': (min(ys), max(ys)) if ys else None,
        'facing': (min(facings), max(facings)) if facings else None, 'maps': dict(maps), 'example': first_ref,
    }


def print_coverage(rows):
    print('| Boss | 拉怪 | damage 带坐标 | heal 带坐标 | 每人每秒采样（中位 / P10–P90） | 采样间隔 P50/P90/P99 ms | 移动速度 P50/P90 yd/s | x 跨度 yd | y 跨度 yd | mapID |')
    print('| ---: | ---: | ---: | ---: | --- | --- | --- | ---: | ---: | --- |')
    for r in rows:
        pct = lambda pair: f'{pair[0]}/{pair[1]} ({100*pair[0]/pair[1]:.0f}%)' if pair[1] else '—'
        q = r['rate_q']
        print(f"| {r['encounter']} | {r['pulls']} | {pct(r['damage'])} | {pct(r['heal'])} | "
              f"{fmt(r['rate_median'], 2)} / {fmt(q[0], 2)}–{fmt(q[2], 2)} | "
              f"{'/'.join(str(g) for g in r['gap_q'])} | "
              f"{'/'.join(fmt(s) for s in r['speed_moving_q'])} | {fmt(r['x_span'])} | {fmt(r['y_span'])} | "
              f"{', '.join(str(m) for m in r['maps'])} |")
    print()
    for r in rows:
        print(f"- {r['encounter']}: absorbed 带坐标 {r['absorbed'][0]}/{r['absorbed'][1]}, removebuff 带坐标 "
              f"{r['removebuff'][0]}/{r['removebuff'][1]}, facing 范围 {r['facing']}, 示例 `{r['example']}`")


# ---------------------------------------------------------------- 2139 Golden Serpent

def enemy_casts(pull, spell, kind='begincast'):
    return [e for e in pull['streams']['casts-enemies'] if e['abilityGameID'] == spell and e['type'] == kind]


def hits(pull, spell, *, with_xy=None):
    rows = [e for e in pull['streams']['damage-taken'] if e['abilityGameID'] == spell and e['targetID'] in pull['party']]
    if with_xy is not None:
        rows = [e for e in rows if ('x' in e) == with_xy]
    return rows


def xy(event):
    return event['x']/SCALE, event['y']/SCALE


def ref(pull, event):
    return f"{pull['dir']}/{event['ref']}"


def spit_gold(pull, pos, out):
    """Impact splash: players hit by the impact without the DoT were within 5 yd of an afflicted player."""
    impacts = hits(pull, SPIT_GOLD_IMPACT)
    dots = hits(pull, SPIT_GOLD_DOT)
    for cast in enemy_casts(pull, SPIT_GOLD_CAST, 'cast'):
        t0 = cast['timestamp']
        wave = [e for e in impacts if 0 <= e['timestamp'] - t0 <= 1500]
        afflicted = {e['targetID'] for e in dots if 1000 <= e['timestamp'] - t0 <= 8000}
        if not wave:
            continue
        land = min(e['timestamp'] for e in wave) - pull['start']
        anchors = {}
        for pid in afflicted:
            sample = position_at(pos.get(pid, []), land, 300)
            if sample:
                anchors[pid] = sample
        hit_ids = {e['targetID'] for e in wave}
        for pid in pull['party']:
            if pid in afflicted:
                continue
            sample = position_at(pos.get(pid, []), land, 1000)
            others = [dist(sample[1:3], a[1:3]) for q, a in anchors.items() if q != pid] if sample else []
            out.append({
                'pull': pull['dir'], 'cast_ms': t0 - pull['start'], 'player': pid,
                'spec': pull['party'][pid]['spec'], 'hit': pid in hit_ids,
                'nearest_afflicted_yd': min(others) if others else None,
                'sample_lag_ms': abs(sample[0] - land) if sample else None,
                'afflicted': len(afflicted), 'ref': sample[5] if sample else None,
                'cast_ref': ref(pull, cast),
                'hit_ref': next((ref(pull, e) for e in wave if e['targetID'] == pid), None),
            })


def molten_gold(pull, pos, out):
    """Pool hits vs estimated pool centres (last DoT tick position of each afflicted player)."""
    pools = []
    for event in hits(pull, SPIT_GOLD_DOT, with_xy=True):
        pools.append((event['timestamp'], event['targetID'], xy(event), ref(pull, event)))
    # keep the last tick per (player, cast): ticks of one debuff are <= 2.5 s apart
    last = {}
    for stamp, pid, point, where in pools:
        key = pid
        prev = last.get(key)
        if prev and stamp - prev[-1][0] <= 2500:
            prev[-1] = (stamp, point, where)
        else:
            last.setdefault(key, []).append((stamp, point, where))
    centres = [(stamp, point, where) for rows in last.values() for stamp, point, where in rows]
    for event in hits(pull, MOLTEN_GOLD):
        active = [(stamp, point, where) for stamp, point, where in centres if stamp <= event['timestamp']]
        row = {'pull': pull['dir'], 't_ms': event['timestamp'] - pull['start'], 'player': event['targetID'],
               'spec': pull['party'][event['targetID']]['spec'], 'hitType': event.get('hitType'),
               'amount': event.get('amount'), 'ref': ref(pull, event), 'has_xy': 'x' in event,
               'nearest_pool_yd': None, 'pool_ref': None, 'pools_before': len(active)}
        if 'x' in event and active:
            stamp, point, where = min(active, key=lambda c: dist(xy(event), c[1]))
            row.update(nearest_pool_yd=dist(xy(event), point), pool_ref=where)
        out.append(row)


def coherence(moves):
    """Mean resultant length of the unit movement vectors (1 = everyone moves the same way)."""
    units = [(m[0]/math.hypot(*m), m[1]/math.hypot(*m)) for m in moves if math.hypot(*m) > 1]
    if len(units) < 3:
        return None
    return math.hypot(sum(u[0] for u in units), sum(u[1] for u in units))/len(units)


def gust(pull, pos, out):
    """Per channel: player displacement over the 5 s channel vs a 5 s baseline window before the cast.

    Positions come from the nearest sample (<= 400 ms) to each window edge, so the
    gust window mostly uses the players' own Serpentine Gust tick events.
    """
    tank = next((pid for pid, p in pull['party'].items() if p['spec'] in TANK_SPECS), None)
    for cast in enemy_casts(pull, GUST_CAST):
        t0 = cast['timestamp'] - pull['start']
        row = {'pull': pull['dir'], 'cast_ms': t0, 'cast_ref': ref(pull, cast)}
        for label, a, b in (('gust', t0 + 300, t0 + 5300), ('baseline', t0 - 6500, t0 - 1500)):
            players = []
            tank_a = position_at(pos.get(tank, []), a, 400)
            for pid, rows in pos.items():
                s1, s2 = position_at(rows, a, 400), position_at(rows, b, 400)
                if not (s1 and s2):
                    continue
                move = (s2[1] - s1[1], s2[2] - s1[2])
                players.append({
                    'player': pid, 'spec': pull['party'][pid]['spec'], 'tank': pid == tank, 'move': move,
                    'displacement_yd': math.hypot(*move),
                    # > 0: moved away from where the tank stood at the window start (boss proxy)
                    'away_from_tank_yd': (dist(s2[1:3], tank_a[1:3]) - dist(s1[1:3], tank_a[1:3])
                                          if tank_a and pid != tank else None),
                    'refs': [s1[5], s2[5]]})
            row[label] = {'players': players,
                          'coherence': coherence([p['move'] for p in players if not p['tank']])}
        out.append(row)


TANK_SPECS = {'Blood', 'Protection', 'Guardian', 'Brewmaster', 'Vengeance'}


def spread(pull, pos, out, *, step=1000, tolerance=1000):
    """Mean distance to the party centroid each second (players with a sample within ``tolerance``)."""
    anchors = {name: [c['timestamp'] - pull['start'] for c in enemy_casts(pull, spell)]
               for name, spell in (('spit_gold', SPIT_GOLD_CAST), ('gust', GUST_CAST),
                                   ('tail_thrash', TAIL_THRASH), ('lucres_call', LUCRES_CALL))}
    duration = pull['end'] - pull['start']
    tank = next((pid for pid, p in pull['party'].items() if p['spec'] in TANK_SPECS), None)
    for t in range(0, duration, step):
        points = {pid: position_at(rows, t, tolerance) for pid, rows in pos.items()}
        points = {pid: s for pid, s in points.items() if s}
        if len(points) < 4:
            continue
        cx = sum(s[1] for s in points.values())/len(points)
        cy = sum(s[2] for s in points.values())/len(points)
        radius = sum(math.hypot(s[1] - cx, s[2] - cy) for s in points.values())/len(points)
        non_tank = [s for pid, s in points.items() if pid != tank]
        out.append({'pull': pull['dir'], 't_ms': t, 'players': len(points), 'radius_yd': radius,
                    'refs': [sample[5] for sample in points.values()],
                    'tank_gap_yd': (median(dist(s[1:3], points[tank][1:3]) for s in non_tank)
                                    if tank in points and non_tank else None),
                    'since': {name: min((t - a for a in stamps if a <= t), default=None)
                              for name, stamps in anchors.items()}})


def serpent(json_path=None):
    detail = {'spit_gold': [], 'molten_gold': [], 'gust': [], 'spread': []}
    for directory in pull_directories(2139):
        pull = load_pull(directory, 2139)
        pos = samples(pull)
        spit_gold(pull, pos, detail['spit_gold'])
        molten_gold(pull, pos, detail['molten_gold'])
        gust(pull, pos, detail['gust'])
        spread(pull, pos, detail['spread'])
    report_serpent(detail)
    if json_path:
        paths.write_json(json_path, detail)


def _deciles(values):
    values = [v for v in values if v is not None]
    return quantiles(values, (0.1, 0.25, 0.5, 0.75, 0.9)), len(values)


def _qrow(label, values):
    q, n = _deciles(values)
    return f"| {label} | {n} | {' / '.join(fmt(v) for v in q)} |"


def report_serpent(detail):
    spit = [r for r in detail['spit_gold'] if r['nearest_afflicted_yd'] is not None]
    print('## Spit Gold 溅射：非点名玩家到最近点名玩家的距离（yd）\n')
    print('| 组 | n | P10 / P25 / P50 / P75 / P90 |\n| --- | ---: | --- |')
    print(_qrow('被溅射（吃到 1312104 但无 DoT）', [r['nearest_afflicted_yd'] for r in spit if r['hit']]))
    print(_qrow('未被溅射', [r['nearest_afflicted_yd'] for r in spit if not r['hit']]))
    print('\n| 阈值 yd | 被溅射 ≤ 阈值 | 未被溅射 ≤ 阈值 |\n| ---: | ---: | ---: |')
    hit = [r['nearest_afflicted_yd'] for r in spit if r['hit']]
    miss = [r['nearest_afflicted_yd'] for r in spit if not r['hit']]
    for limit in (3, 4, 5, 6, 8):
        print(f'| {limit} | {sum(v <= limit for v in hit)}/{len(hit)} | {sum(v <= limit for v in miss)}/{len(miss)} |')
    print('\n## Molten Gold 水池命中\n')
    pools = detail['molten_gold']
    print(f"命中 {len(pools)} 次；hitType 分布 {dict(Counter(r['hitType'] for r in pools))}；"
          f"带坐标 {sum(r['has_xy'] for r in pools)}；专精 {dict(Counter(r['spec'] for r in pools))}")
    print('\n| 组 | n | P10 / P25 / P50 / P75 / P90 |\n| --- | ---: | --- |')
    print(_qrow('受击点到最近推算水池中心', [r['nearest_pool_yd'] for r in pools]))
    print('\n## Serpentine Gust：5 s 引导期 vs 施法前 5 s 基线\n')
    print('| 指标 | n | P10 / P25 / P50 / P75 / P90 |\n| --- | ---: | --- |')
    for label in ('gust', 'baseline'):
        rows = [p for r in detail['gust'] for p in r[label]['players']]
        print(_qrow(f'{label} 非坦克位移 yd', [p['displacement_yd'] for p in rows if not p['tank']]))
        print(_qrow(f'{label} 坦克位移 yd', [p['displacement_yd'] for p in rows if p['tank']]))
        print(_qrow(f'{label} 非坦克远离坦克 yd', [p['away_from_tank_yd'] for p in rows if not p['tank']]))
        print(_qrow(f'{label} 方向一致性（每次施法）', [r[label]['coherence'] for r in detail['gust']]))
    print('\n## 队伍分散度随循环变化（中位，yd）\n')
    print('| 距最近一次施法 s | ' + ' | '.join(ANCHOR_LABELS.values()) + ' |')
    print('| ---: | ' + ' | '.join('---' for _ in ANCHOR_LABELS) + ' |')
    for second in range(0, 20):
        cells = []
        for name in ANCHOR_LABELS:
            rows = [r for r in detail['spread'] if r['since'][name] is not None and r['since'][name]//1000 == second]
            radius = [r['radius_yd'] for r in rows]
            gap = [r['tank_gap_yd'] for r in rows if r['tank_gap_yd'] is not None]
            cells.append(f"{fmt(median(radius))} / {fmt(median(gap))} ({len(rows)})" if rows else '—')
        print(f'| {second} | ' + ' | '.join(cells) + ' |')


ANCHOR_LABELS = {'spit_gold': 'Spit Gold', 'tail_thrash': 'Tail Thrash', 'gust': 'Serpentine Gust',
                 'lucres_call': "Lucre's Call"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    cov = sub.add_parser('coverage', help='coordinate coverage per boss')
    cov.add_argument('--encounter', type=int, action='append', help='limit to these encounters')
    ser = sub.add_parser('serpent', help='2139 Golden Serpent positioning probes')
    ser.add_argument('--json', help='also write the detail rows to this JSON file')
    args = parser.parse_args(argv)
    if args.command == 'coverage':
        print_coverage([coverage_row(boss) for boss in (args.encounter or BOSS_CACHES)])
    else:
        serpent(args.json)


if __name__ == '__main__':
    main()
