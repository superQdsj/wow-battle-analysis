"""Collect and verify the small, frozen WCL sample for the party timeline pilot."""
import argparse
from collections import Counter
from datetime import date, datetime, timezone
from itertools import combinations
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from . import collector, paths
from .events import Pull

RANKINGS = 'query($id:Int!,$page:Int!){worldData{encounter(id:$id){id name fightRankings(page:$page)}}}'
STREAMS = tuple(row for row in collector.STREAMS if row[0] in
                {'casts-friendlies', 'casts-enemies', 'damage-taken'})
BOSSES = (2139, 2142, 2140, 2143)
RANKING_ID = 61762
CACHE = 'data/wcl/issue-18-party-timelines'


class RejectedRun(ValueError):
    """A ranking entry does not have a usable WCL run."""


def recorded_query(client, directory, name, statement, variables):
    response = directory/f'{name}.json'
    request = directory/f'{name}.request.json'
    if response.exists():
        if json.loads(request.read_bytes()) != {'query': statement, 'variables': variables}:
            raise ValueError(f'Cached request changed: {request}')
        return json.loads(response.read_bytes())['data']
    data, body = client.query(statement, variables)
    with TemporaryDirectory(dir=directory) as staging:
        ready = Path(staging)
        paths.write_json(ready/request.name, {'query': statement, 'variables': variables})
        (ready/response.name).write_bytes(body)
        (ready/request.name).replace(request)
        (ready/response.name).replace(response)
    return data


def candidates(client, source, ranking_id, pages, levels, since):
    directory = source/'rankings'
    directory.mkdir(parents=True, exist_ok=True)
    rows = []
    for page in range(1, pages + 1):
        data = recorded_query(client, directory, f'page-{page:04}', RANKINGS, {'id': ranking_id, 'page': page})
        ranked = data['worldData']['encounter']['fightRankings']
        for index, rank in enumerate(ranked['rankings']):
            report = rank['report']
            team = rank['team']
            if (not report['code'] or not report['fightID'] or rank['bracketData'] not in levels
                    or datetime.fromtimestamp(rank['startTime']/1000, timezone.utc).date().isoformat() < since
                    or not isinstance(team, list) or len(team) != 5
                    or not all(member.get('id') and member.get('name') for member in team)):
                continue
            rows.append({'code': report['code'], 'fight': report['fightID'], 'level': rank['bracketData'],
                         'epochMs': rank['startTime'], 'team': team,
                         'rankingRef': (f'{paths.display(directory/f"page-{page:04}.json")}#'
                                        f'/data/worldData/encounter/fightRankings/rankings/{index}')})
        if not ranked['hasMorePages']:
            break
    return rows


def roster(entry):
    return tuple(sorted(player['id'] for player in entry['team']))


def select_order(entries, levels, target):
    """Alternate key levels and greedily diversify player/roster overlap."""
    pending = {level: [row for row in entries if row['level'] == level] for level in levels}
    player_counts, core_counts = Counter(), Counter()
    seen_reports, starts_by_roster = set(), {}
    accepted = Counter()
    while any(pending.values()) and sum(accepted.values()) < target:
        possible = [level for level in levels if pending[level]]
        level = min(possible, key=lambda value: (accepted[value], value))
        chosen = min(pending[level], key=lambda row: (
            sum(core_counts[triple] for triple in combinations(roster(row), 3)),
            sum(player_counts[member] for member in roster(row)),
            -row['epochMs'], row['code'], row['fight']))
        pending[level].remove(chosen)
        key = chosen['code'], chosen['fight']
        players = roster(chosen)
        starts = starts_by_roster.setdefault(players, [])
        if key in seen_reports or any(abs(chosen['epochMs'] - stamp) <= 60000 for stamp in starts):
            continue
        seen_reports.add(key)
        if (yield chosen):
            accepted[level] += 1
            starts.append(chosen['epochMs'])
            player_counts.update(players)
            core_counts.update(combinations(players, 3))


def read_pull(directory, code, fight_id, encounter, pull_id=None):
    """Read a legacy cache or the same three evidence streams in a pilot cache."""
    metadata = collector.read_report(directory/'fights.json')
    master = collector.read_report(directory/'master-data.json')
    if metadata['code'] != code or master.get('revision') != metadata.get('revision'):
        raise ValueError(f'Wrong report or revision: {directory}')
    fight, pull = collector.choose_pull(metadata, fight_id, pull_id, encounter)
    streams = {}
    for stem, *_ in STREAMS:
        streams[stem], revision = collector.read_window_pages(
            directory, stem, fight_id, pull['startTime'], pull['endTime'], revision=metadata.get('revision'))
        if revision != metadata.get('revision'):
            raise ValueError(f'Mixed stream revision: {directory}/{stem}')
    return Pull((metadata, fight, pull, master['masterData'], streams))


def selected_pulls(metadata, entry, bosses):
    if not metadata or metadata['code'] != entry['code']:
        raise RejectedRun('report unavailable')
    fight_id = entry['fight']
    fights = [fight for fight in metadata['fights'] if fight['id'] == fight_id]
    if len(fights) != 1 or not fights[0]['kill'] or fights[0]['keystoneLevel'] != entry['level']:
        raise RejectedRun('missing completed fight at expected level')
    result = {}
    for boss in bosses:
        kills = [pull for pull in fights[0]['dungeonPulls'] if pull['encounterID'] == boss and pull['kill']]
        if len(kills) != 1:
            raise RejectedRun(f'expected one kill for Boss {boss}; found {len(kills)}')
        result[boss] = kills[0]
    return result


def legacy_directories(entry, bosses, cache_roots):
    code, fight = entry['code'], entry['fight']
    found = {}
    for boss in bosses:
        for root in cache_roots:
            for directory in sorted(root.glob(f'{code}-{fight}-{boss}-*')):
                suffix = directory.name.rsplit('-', 1)[-1]
                if suffix != 'auto' and not suffix.isdecimal():
                    continue
                try:
                    pull = read_pull(directory, code, fight, boss, None if suffix == 'auto' else int(suffix))
                except (OSError, ValueError):
                    continue
                if pull.pull['kill'] and pull.fight['keystoneLevel'] == entry['level']:
                    found[boss] = directory, pull.pull['id']
                    break
            if boss in found:
                break
    return found


def event_query(pending, code, fight_id):
    variables = {'code': code, 'fight': fight_id}
    declarations = ['$code:String!', '$fight:Int!']
    selections = []
    for alias, (_, (_, kind, side, resources), cursor, stop, _) in pending.items():
        variables[f'{alias}s'], variables[f'{alias}e'] = cursor, stop
        declarations.extend((f'${alias}s:Float!', f'${alias}e:Float!'))
        selections.append(f'{alias}:events(fightIDs:[$fight],startTime:${alias}s,endTime:${alias}e,'
                          f'dataType:{kind},hostilityType:{side},includeResources:{str(resources).lower()},'
                          'useActorIDs:true,useAbilityIDs:true,limit:10000){data nextPageTimestamp}')
    subtree = ' '.join(selections)
    statement = f'query({",".join(declarations)}){{reportData{{report(code:$code){{revision {subtree}}}}}}}'
    return statement, variables


def collect_missing(client, destination, entry, bosses, cached):
    code, fight_id = entry['code'], entry['fight']
    with TemporaryDirectory(dir=destination.parent) as staging:
        root = Path(staging)/'run'
        root.mkdir()
        request_dir = root/'requests'
        request_dir.mkdir()
        metadata = recorded_query(client, request_dir, 'fights', collector.FIGHTS, {'code': code, 'fight': fight_id})
        metadata = metadata['reportData']['report']
        kills = selected_pulls(metadata, entry, bosses)
        master = recorded_query(client, request_dir, 'master-data', collector.MASTER, {'code': code})
        if not master['reportData']['report'] or master['reportData']['report']['revision'] != metadata['revision']:
            raise RejectedRun('report revision changed during metadata collection')
        pending = {}
        for boss, pull in kills.items():
            if boss in cached and cached[boss][1] == pull['id']:
                continue
            directory = root/f'{code}-{fight_id}-{boss}-{pull["id"]}'
            directory.mkdir()
            for name in ('fights.json', 'master-data.json'):
                (directory/name).write_bytes((request_dir/name).read_bytes())
            for stream in STREAMS:
                pending[f'e{len(pending)}'] = directory, stream, pull['startTime'], pull['endTime'], 1
        round_number = 0
        while pending:
            round_number += 1
            statement, variables = event_query(pending, code, fight_id)
            name = f'events-{round_number:02}'
            data = recorded_query(client, request_dir, name, statement, variables)
            report = data['reportData']['report']
            if not report or report['revision'] != metadata['revision']:
                raise RejectedRun('report revision changed during event collection')
            next_pages = {}
            for alias, (directory, stream, cursor, stop, page) in pending.items():
                events = report[alias]
                following = collector.next_event_cursor(events, cursor, stop)
                if following is not None:
                    next_pages[alias] = directory, stream, following, stop, page + 1
                filename = f'{stream[0]}-{page:02}.json'
                paths.write_json(directory/filename, {
                    'source': f'../requests/{name}.json#{collector.EVIDENCE_ROOT}/{alias}',
                    'data': {'reportData': {'report': {'revision': report['revision'], 'events': events}}},
                })
            pending = next_pages
        for boss, pull in kills.items():
            folder = root/f'{code}-{fight_id}-{boss}-{pull["id"]}'
            if folder.exists():
                read_pull(folder, code, fight_id, boss, pull['id'])
        try:
            root.rename(destination)
        except OSError:
            if not destination.is_dir():
                raise


def adopt_run(client, source, entry, bosses, cache_roots):
    cached = legacy_directories(entry, bosses, cache_roots)
    destination = source/'runs'/f"{entry['code']}-{entry['fight']}"
    if len(cached) != len(bosses) and not destination.exists():
        collect_missing(client, destination, entry, bosses, cached)
    paths_by_boss = {}
    for boss in bosses:
        acquired = sorted(destination.glob(f'*-{boss}-*'))
        if acquired:
            directory, pull_id = acquired[0], int(acquired[0].name.rsplit('-', 1)[-1])
        elif boss in cached:
            directory, pull_id = cached[boss]
        else:
            raise RejectedRun(f'missing cached Boss {boss}')
        paths_by_boss[str(boss)] = {'rawDir': paths.display(directory), 'pullId': pull_id}
    return {**entry, 'bosses': paths_by_boss}


def collect(source, target, since, pages, levels, cache_roots):
    if (source/'cohort.json').exists():
        raise ValueError(f'Frozen cohort already exists: {source/"cohort.json"}')
    (source/'runs').mkdir(parents=True, exist_ok=True)
    client = collector.WCL()
    entries = candidates(client, source, RANKING_ID, pages, levels, since)
    order = select_order(entries, levels, target)
    results, rejected = [], []
    entry = next(order, None)
    while entry is not None:
        try:
            run = adopt_run(client, source, entry, BOSSES, cache_roots)
        except RejectedRun as error:
            rejected.append({'code': entry['code'], 'fight': entry['fight'], 'reason': str(error)})
            print(f"Rejected {entry['code']} fight {entry['fight']}: {error}", flush=True)
            run = None
        if run is not None:
            results.append(run)
            print(f"{len(results)}/{target}: +{entry['level']} {entry['code']} fight {entry['fight']}", flush=True)
        try:
            entry = order.send(run is not None)
        except StopIteration:
            break
    data = {'schemaVersion': 1, 'rankingId': RANKING_ID, 'encounters': list(BOSSES),
            'levels': list(levels), 'sinceUtc': since, 'rankingPages': pages, 'targetRuns': target,
            'eligibleRankings': len(entries), 'rejected': rejected, 'runs': results}
    output = source/('cohort.json' if len(results) == target else 'cohort-partial.json')
    with TemporaryDirectory(dir=source) as staging:
        pending = Path(staging)/output.name
        paths.write_json(pending, data)
        if len(results) == target:
            output.hardlink_to(pending)
        else:
            pending.replace(output)
    print(f'{len(results)} completed runs: {output}', flush=True)
    if len(results) != target:
        raise SystemExit('Eligible rankings exhausted before reaching the target')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', default=CACHE)
    parser.add_argument('--target', type=int, default=40)
    parser.add_argument('--pages', type=int, default=6)
    parser.add_argument('--since', default='2026-11-23')
    parser.add_argument('--level', type=int, action='append')
    args = parser.parse_args()
    if args.target < 1 or args.pages < 1:
        parser.error('--target and --pages must be positive')
    since = date.fromisoformat(args.since).isoformat()
    collect(paths.resolve(args.cache), args.target, since, args.pages, sorted(set(args.level or (23, 24))),
            (paths.wcl_cache(), paths.wcl_cache()/'research-v1'/'kings-rest-extra-2139'))


if __name__ == '__main__':
    main()
