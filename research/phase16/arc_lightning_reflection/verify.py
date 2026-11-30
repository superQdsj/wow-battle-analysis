"""Targeted DamageDone check for the 21 existing Arc Lightning candidates."""
from collections import Counter
from hashlib import sha256
import base64
import json
from pathlib import Path
import re
import shlex
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from battle_analysis.collector import read_sample

ROOT = Path.cwd()
EXPERIMENTS = ROOT / 'results/experiments'
OUT = Path(__file__).resolve().parent
PREVIOUS = EXPERIMENTS / 'arc-lightning-wcl-v2'
HOST = 'https://www.warcraftlogs.com'


def read(path):
    return json.loads(path.read_bytes())


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def credentials():
    keys = {}
    path = Path('~/.config/wcl-raider/credentials.env').expanduser()
    for line in path.read_text().splitlines():
        entry = re.match(r'^\s*(?:export\s+)?(WCL_CLIENT_ID|WCL_CLIENT_SECRET)\s*=\s*(.*)$', line)
        if entry:
            args = shlex.split(entry[2], comments=True)
            if len(args) == 1:
                keys[entry[1]] = args[0]
    return keys['WCL_CLIENT_ID'], keys['WCL_CLIENT_SECRET']


def post(endpoint, payload, headers):
    try:
        with urlopen(Request(HOST + endpoint, payload, headers), timeout=30) as response:
            return response.read()
    except HTTPError as error:
        raise SystemExit(f'{endpoint} HTTP {error.code}') from None


def get_token():
    basic = base64.b64encode(':'.join(credentials()).encode()).decode()
    raw = post('/oauth/token', urlencode({'grant_type': 'client_credentials'}).encode(),
               {'Authorization': 'Basic ' + basic, 'Accept': 'application/json'})
    return json.loads(raw)['access_token']


def report_payload(sample, source, windows):
    variables = {'code': sample['code'], 'fight': sample['fight'], 'source': source}
    arguments = ['$code: String!', '$fight: Int!', '$source: Int!']
    fields = []
    for alias, (start, end) in windows.items():
        for name, time in ((f'{alias}Start', start), (f'{alias}End', end)):
            arguments.append(f'${name}: Float!')
            variables[name] = time
        fields.append(f'''
          {alias}: events(fightIDs: [$fight], startTime: ${alias}Start, endTime: ${alias}End,
              dataType: DamageDone, hostilityType: Friendlies, sourceID: $source,
              useActorIDs: true, useAbilityIDs: true, limit: 1000) {{
            data nextPageTimestamp
          }}''')
    query = f"query ReflectionCohort({', '.join(arguments)}) {{ reportData {{ report(code: $code) {{ revision {''.join(fields)} }} }} }}"
    return {'query': query, 'variables': variables}


def result_report(raw):
    data = json.loads(raw)
    if data.get('errors'):
        raise SystemExit(f"WCL GraphQL error: {data['errors']}")
    report = data['data']['reportData']['report']
    if report is None:
        raise SystemExit('Report unavailable')
    return report


def collect(sample, source, windows, token, ledger):
    team = sample['id']
    request_path = OUT / f'{team}-request.json'
    response_path = OUT / f'{team}-response.json'
    payload = report_payload(sample, source, windows)
    save(request_path, payload)
    request_bytes = json.dumps(payload).encode()
    raw = post('/api/v2/client', request_bytes, {'Authorization': 'Bearer ' + token,
                                               'Accept': 'application/json', 'Content-Type': 'application/json'})
    response_path.write_bytes(raw)
    report = result_report(raw)
    if set(report) != {'revision', *windows}:
        raise ValueError(f'Sections missing for {team}')
    ledger.append({
        'team': team, 'requestFile': request_path.name, 'responseFile': response_path.name,
        'requestBodyBytes': len(request_bytes), 'responseBodyBytes': len(raw),
        'sections': {key: {'rows': len(report[key]['data']), 'nextPageTimestamp': report[key]['nextPageTimestamp']}
                     for key in windows},
    })
    if any(report[key]['nextPageTimestamp'] is not None for key in windows):
        raise ValueError(f'Unexpected pagination for {team}; retained first pages')
    print(team, len(windows), sum(len(report[key]['data']) for key in windows), len(raw), flush=True)
    return report, response_path


def checked_section(report, alias, limits, source, fight):
    section = report[alias]
    assert section['nextPageTimestamp'] is None
    for event in section['data']:
        assert limits[0] <= event['timestamp'] <= limits[1]
        assert event['sourceID'] == source and event['fight'] == fight
    return section['data']


def arc_bounds(anchor):
    return anchor - 100, anchor + 300


def main():
    samples = read(ROOT / 'phase14/samples.json')
    local_pages = [path for s in samples for path in (ROOT / s['pulls']['2140']).glob('*.json')]
    original_hashes = {path: sha256(path.read_bytes()).digest() for path in local_pages}
    base = read(EXPERIMENTS / 'arc-lightning-response/verification.json')['teams']
    expanded = read(EXPERIMENTS / 'arc-lightning-precast/verification.json')['teams']
    prior_path = PREVIOUS / 'damage-done-response.json'
    prior_raw = prior_path.read_bytes()
    prior = result_report(prior_raw)
    prior_vars = read(PREVIOUS / 'damage-done-request.json')['variables']
    token = get_token()
    ledger, evidence = [], []
    for sample, original, extension in zip(samples, base, expanded, strict=True):
        team = sample['id']
        assert team == original['team'] == extension['team']
        additions = {row['candidate']['playerCast']['ref'] for row in extension['newCandidates']}
        cases = [row for row in original['reflectionChecks']
                 if row['engineCandidate'] or row['rawCast']['ref'] in additions]
        source, = {c['rawCast']['sourceID'] for c in cases}
        meta, _, _, master, streams = read_sample(ROOT / sample['pulls']['2140'], sample, 2140)
        rounds = {row['round']: row for row in original['rounds']}
        windows, reused_aliases = {}, {}
        for case in cases:
            number = case['arcRound']
            anchor = rounds[number]['enemyCast']['timestamp']
            if team == 'team-01' and number in (1, 11):
                alias = 'early' if number == 1 else 'control'
                assert (sample['code'], sample['fight'], source) == (prior_vars['code'], prior_vars['fight'], prior_vars['source'])
                assert arc_bounds(anchor) == (prior_vars[f'{alias}Start'], prior_vars[f'{alias}End'])
                reused_aliases[number] = alias
            else:
                windows[f'r{number}'] = arc_bounds(anchor)
            # Separate short expiry checks for controls whose removal is outside the Arc query.
            if not case['auditLikelyReflection']:
                end = case['buffRemove']['timestamp']
                windows[f'expiry{number}'] = (end - 100, end + 100)
        report, response_path = collect(sample, source, windows, token, ledger)
        assert report['revision'] == meta['revision']
        for case in cases:
            number = case['arcRound']
            wave = rounds[number]
            arc = wave['enemyCast']
            anchor = arc['timestamp']
            removal = case['buffRemove']['timestamp']
            alias = f'r{number}'
            raw_path = response_path
            arc_report = report
            if number in reused_aliases:
                alias, raw_path, arc_report = reused_aliases[number], prior_path, prior
                assert prior['revision'] == meta['revision']
            arc_rows = checked_section(arc_report, alias, arc_bounds(anchor), source, sample['fight'])
            expiry_alias = f'expiry{number}'
            expiry_rows = (checked_section(report, expiry_alias, windows[expiry_alias], source, sample['fight'])
                           if expiry_alias in windows else [])
            reflected = []
            for path, name, events in ((raw_path, alias, arc_rows), (response_path, expiry_alias, expiry_rows)):
                for index, event in enumerate(events):
                    if event['type'] != 'damage' or event['abilityGameID'] != 23920:
                        continue
                    timestamp = event['timestamp']
                    other_enemy = [e['ref'] for e in streams['casts-enemies'] if e['type'] == 'cast'
                                   and e['abilityGameID'] != 1305810 and abs(e['timestamp'] - timestamp) <= 100]
                    other_incoming = [e['ref'] for e in streams['damage-taken'] if e['targetID'] == source
                                      and e['abilityGameID'] != 1305810 and abs(e['timestamp'] - timestamp) <= 100]
                    reflected.append({
                        'rawEvent': event, 'file': str(path.relative_to(ROOT)),
                        'jsonPointer': f'/data/reportData/report/{name}/data/{index}',
                        'msFromArcCompletion': timestamp - anchor, 'msFromBuffRemoval': timestamp - removal,
                        'targetIsArcCaster': event['targetID'] == arc['sourceID'],
                        'otherNearbyEnemyCastRefs': other_enemy, 'otherNearbyIncomingDamageRefs': other_incoming,
                    })
            actors = {row['id']: row['name'] for row in master['actors']}
            evidence.append({
                'team': team, 'reportCode': sample['code'], 'fightID': sample['fight'], 'round': number,
                'rawDirectory': sample['pulls']['2140'], 'warrior': actors[source], 'arcCaster': actors[arc['sourceID']],
                'previousAssessment': case['assessment'], 'previouslySuspected': case['auditLikelyReflection'],
                'arcCast': arc, 'playerCast': case['rawCast'], 'buffApply': case['buffApply'], 'buffRemove': case['buffRemove'],
                'arcDamageToWarrior': case['playerArcDamageEvents'],
                'arcDamageDoneRows': len(arc_rows), 'expiryDamageDoneRows': len(expiry_rows),
                'reusedArcWindow': number in reused_aliases, 'reflectionDamage': reflected,
            })
    assert len(evidence) == 21
    assert original_hashes == {path: sha256(path.read_bytes()).digest() for path in local_pages}
    assert prior_raw == prior_path.read_bytes()
    by_group = {}
    identities = []
    for key in ('suspected', 'naturalExpiryPattern'):
        cases = [row for row in evidence if row['previouslySuspected'] == (key == 'suspected')]
        by_group[key] = {'cases': len(cases), 'casesWithReflectionDamage': sum(bool(row['reflectionDamage']) for row in cases),
                         'reflectionEvents': sum(len(row['reflectionDamage']) for row in cases)}
        for case in cases:
            for item in case['reflectionDamage']:
                e = item['rawEvent']
                identities.append((case['reportCode'], e['timestamp'], e['sourceID'], e['targetID'], e['abilityGameID'], e['amount']))
    totals = {
        'cohort': by_group, 'duplicateReflectionAssociations': len(identities)-len(set(identities)),
        'newOAuthRequests': 1, 'newGraphQLRequests': len(ledger), 'newArcWindows': 19,
        'newExpiryWindows': 4, 'reusedArcWindows': 2,
        'newEventRows': sum(section['rows'] for row in ledger for section in row['sections'].values()),
        'newResponseBodyBytes': sum(row['responseBodyBytes'] for row in ledger),
        'reusedResponseBodyBytes': len(prior_raw),
        'additionalPages': 0, 'unchangedOriginalCacheFiles': len(local_pages),
    }
    save(OUT / 'verification.json', {'totals': totals, 'requests': ledger, 'cases': evidence})
    print(json.dumps(totals, ensure_ascii=False), flush=True)
    for case in evidence:
        print(case['team'], case['round'], case['previouslySuspected'],
              [(r['rawEvent']['amount'], r['msFromArcCompletion'], r['msFromBuffRemoval'], r['targetIsArcCaster'],
                len(r['otherNearbyEnemyCastRefs']), len(r['otherNearbyIncomingDamageRefs']))
               for r in case['reflectionDamage']])
    print('duplicate identities:', [key for key, count in Counter(identities).items() if count > 1])


if __name__ == '__main__':
    main()
