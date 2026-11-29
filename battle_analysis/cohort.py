"""Select a frozen manifest or discover eligible distinct WCL rosters."""
import json
import re

HEALER_SPECS = {'holy-paladin': {('Paladin', 'Holy')}}
TRACKED = HEALER_SPECS['holy-paladin'] | {('Rogue', 'Subtlety')}


def load_manifest(path, count):
    entries = json.loads(path.read_bytes())
    if not isinstance(entries, list) or len(entries) < count:
        raise ValueError(f'{path} contains fewer than {count} samples')
    selected = entries[:count]
    if len({(row['code'], row['fight'], row.get('pull')) for row in selected}) != len(selected):
        raise ValueError('The sample manifest repeats a report/fight/pull')
    for number, sample in enumerate(selected, 1):
        if not re.fullmatch(r'[A-Za-z0-9]+', sample['code']) or type(sample['fight']) is not int or sample['fight'] <= 0:
            raise ValueError(f'Invalid report or fight in sample {number}')
        if sample.get('pull') is not None and (type(sample['pull']) is not int or sample['pull'] <= 0):
            raise ValueError(f'Invalid pull in sample {number}')
        if sample.get('team', number) != number:
            raise ValueError('Manifest teams must be consecutive and start at 1')
        sample['team'] = number
    return selected


def ranked_candidates(client, rule, level, cache, max_pages):
    encounter = rule.get('rankingEncounterId')
    if encounter is None:
        raise ValueError('This encounter requires a sample manifest')
    seen = set()
    for number in range(1, max_pages+1):
        page = client.ranking_page(encounter, number, cache)
        for ranking in page['rankings']:
            if ranking['bracketData'] != level:
                continue
            team = [(actor['class'], actor['spec']) for actor in ranking['team']]
            if any(team.count(spec) != 1 for spec in TRACKED):
                continue
            report = ranking['report']
            code, fight = report['code'], report['fightID']
            if not code or fight is None or code in seen or not re.fullmatch(r'[A-Za-z0-9]+', code):
                continue
            seen.add(code)
            yield {'code':code, 'fight':fight, 'ranking':ranking}
        if not page['hasMorePages']:
            return


def validate_roster(loaded, level, used_names, version, required):
    _, fight, pull, master, _ = loaded
    if fight['keystoneLevel'] != level or not fight['kill'] or not pull['kill']:
        return f'Expected a successful dungeon and boss kill at +{level}'
    actors = {actor['id']:actor for actor in master['actors']}
    party = [(actors[actor]['name'].casefold(), actors[actor]['subType'], spec)
             for actor, spec in zip(fight['friendlyPlayers'], fight['friendlySpecs'], strict=True)]
    names = {name for name, _, _ in party}
    if len(party) != 5 or len(names) != 5 or names & used_names:
        return 'Expected a distinct five-player roster'
    classes = [(class_name, spec) for _, class_name, spec in party]
    if any(classes.count(spec) != 1 for spec in required):
        return 'Expected exactly one player of each requested spec'
    versions = (master['gameVersion'], master['logVersion'])
    if version is not None and versions != version:
        return f'Log/game version {versions} differs from {version}'
    used_names.update(names)
    return None
