"""Cache targeted WCL DamageDone windows and associate positive effect evidence."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from . import paths
from .collector import EVIDENCE_ROOT, WCL, next_event_cursor, read_report


def atomic_write(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as staging:
        pending = Path(staging) / path.name
        pending.write_bytes(body)
        pending.replace(path)


def query_for(code, fight, cursors):
    variables = {'code': code, 'fight': fight}
    arguments = ['$code: String!', '$fight: Int!']
    fields = []
    for alias, ((source, _, end), start) in cursors.items():
        variables.update({f'{alias}Source': source, f'{alias}Start': start, f'{alias}End': end})
        arguments.extend((f'${alias}Source: Int!', f'${alias}Start: Float!', f'${alias}End: Float!'))
        fields.append(f'''
            {alias}: events(fightIDs: [$fight], startTime: ${alias}Start, endTime: ${alias}End,
                sourceID: ${alias}Source, dataType: DamageDone, hostilityType: Friendlies,
                useActorIDs: true, useAbilityIDs: true, limit: 1000) {{ data nextPageTimestamp }}
        ''')
    query = f"query TargetedDamageDone({', '.join(arguments)}) {{ reportData {{ report(code: $code) {{ revision {''.join(fields)} }} }} }}"
    return query, variables


def validate_page(page, fight, source, start, end):
    if any(event['sourceID'] != source or event['fight'] != fight
           or not start <= event['timestamp'] <= end for event in page['data']):
        raise ValueError('DamageDone event outside queried scope')
    return next_event_cursor(page, start, end)


class DamageDoneCache:
    def __init__(self, cache, client=None):
        self.root = Path(cache).resolve() / 'damage-done'
        self.client = client

    def index_path(self, scope, window):
        key = json.dumps([*scope, *window], separators=(',', ':')).encode()
        return self.root / 'windows' / f'{sha256(key).hexdigest()}.json'

    def raw_path(self, digest):
        return self.root / 'raw' / f'{digest}.json'

    def save_raw(self, body):
        digest = sha256(body).hexdigest()
        path = self.raw_path(digest)
        if not path.exists():
            atomic_write(path, body)
        return digest

    def publish(self, scope, window, pages):
        atomic_write(self.index_path(scope, window), json.dumps(pages).encode())

    def read_window(self, scope, window):
        pages = json.loads(self.index_path(scope, window).read_bytes())
        source, cursor, stop = window
        rows = []
        for digest, alias in pages:
            if cursor is None or not re.fullmatch(r'[0-9a-f]{64}', digest):
                raise ValueError('Invalid DamageDone page index')
            path = self.raw_path(digest)
            report = read_report(path)
            if report['revision'] != scope[2]:
                raise ValueError('DamageDone revision mismatch')
            page = report[alias]
            cursor = validate_page(page, scope[1], source, cursor, stop)
            for index, event in enumerate(page['data']):
                rows.append({
                    'event': event, 'rawFile': str(path),
                    'jsonPointer': f'{EVIDENCE_ROOT}/{alias}/data/{index}',
                })
        if cursor is not None:
            raise ValueError('Incomplete DamageDone stream')
        return rows

    def collect_batch(self, scope, windows):
        pending = {f'w{i}': (window, window[1]) for i, window in enumerate(windows)}
        pages = {window: [] for window in windows}
        while pending:
            query, variables = query_for(scope[0], scope[1], pending)
            data, raw = self.client.query(query, variables)
            report = data['reportData']['report']
            if not report or report['revision'] != scope[2]:
                raise ValueError('DamageDone report unavailable or revision mismatch')
            digest = self.save_raw(raw)
            next_pages = {}
            for alias, (window, cursor) in pending.items():
                page = report[alias]
                following = validate_page(page, scope[1], window[0], cursor, window[2])
                pages[window].append([digest, alias])
                if following is None:
                    self.publish(scope, window, pages[window])
                else:
                    next_pages[alias] = (window, following)
            pending = next_pages

    def load(self, scope, windows):
        result = {}
        missing = []
        for window in sorted(set(windows)):
            if self.index_path(scope, window).exists():
                result[window] = self.lookup(scope, window)
            else:
                missing.append(window)
                result[window] = ('not_collected', [])
        if self.client is not None:
            for start in range(0, len(missing), 16):
                batch = missing[start:start + 16]
                try:
                    self.collect_batch(scope, batch)
                except (OSError, ValueError, KeyError, TypeError):
                    for window in batch:
                        if not self.index_path(scope, window).exists():
                            result[window] = ('collection_failed', [])
                for window in batch:
                    if self.index_path(scope, window).exists():
                        result[window] = self.lookup(scope, window)
        return result

    def lookup(self, scope, window):
        try:
            return 'collected', self.read_window(scope, window)
        except (OSError, ValueError, KeyError, TypeError):
            return 'collection_failed', []

    def import_response(self, request, body):
        """Import complete aliased DamageDone pages from an earlier targeted query."""
        variables = request['variables']
        statement = request['query']
        if not all(flag in statement for flag in ('useActorIDs: true', 'useAbilityIDs: true', 'fightIDs: [$fight]')):
            raise ValueError('Expected actor IDs, ability IDs and a single fight')
        document = json.loads(body)
        if document.get('errors'):
            raise ValueError('Cannot import a response with GraphQL errors')
        report = document['data']['reportData']['report']
        scope = variables['code'], variables['fight'], report['revision']
        selections = dict(re.findall(r'(\w+)\s*:\s*events\(([^)]+)\)', statement))
        if not selections or set(report) != {'revision', *selections}:
            raise ValueError('DamageDone request and response windows differ')
        windows = {}
        for alias, page in report.items():
            if alias == 'revision':
                continue
            args = dict(re.findall(r'(\w+)\s*:\s*(\$?\w+)', selections[alias]))

            def argument(name):
                value = args[name]
                return variables[value[1:]] if value.startswith('$') else value

            if argument('dataType') != 'DamageDone' or argument('hostilityType') != 'Friendlies':
                raise ValueError('Expected a friendly DamageDone response')
            window = argument('sourceID'), argument('startTime'), argument('endTime')
            if any(type(value) is not int for value in window) or window[1] > window[2]:
                raise ValueError('Invalid DamageDone window')
            if validate_page(page, scope[1], *window) is not None:
                raise ValueError('Cannot import an incomplete response')
            windows[alias] = window
        digest = self.save_raw(body)
        for alias, window in windows.items():
            if not self.index_path(scope, window).exists():
                self.publish(scope, window, [[digest, alias]])
        return len(windows)


def matches(event, candidate, boss_cast, effect):
    delta = event['timestamp'] - boss_cast['timestamp']
    lo, hi = effect['matchWindowMs']
    return (event['type'] == 'damage' and event['abilityGameID'] in effect['damageSpellIds']
            and event.get('amount', 0) > 0 and lo <= delta <= hi
            and event['sourceID'] == candidate['playerCast']['sourceID']
            and event['timestamp'] >= candidate['playerCast']['timestamp']
            and (effect['target'] != 'mechanicCaster' or event['targetID'] == boss_cast['sourceID']))


def enrich(rounds, meta, fight, pull, effect, cache):
    lo, hi = effect['queryWindowMs']
    candidates = []
    for wave in rounds:
        boss_cast = wave['cast']
        anchor = boss_cast['timestamp']
        for candidate in wave['responseAnalysis']['candidates']:
            window = (candidate['playerCast']['sourceID'], max(pull['startTime'], anchor + lo),
                      min(pull['endTime'], anchor + hi))
            evidence = {'status': 'not_collected', 'queryStartReportMs': window[1],
                        'queryEndReportMs': window[2], 'events': [], 'ambiguousEvents': []}
            candidate['damageDoneEvidence'] = evidence
            if window[1] <= window[2]:
                candidates.append((candidate, boss_cast, window, evidence))
    if cache is None or not candidates:
        return
    scope = meta['code'], fight['id'], meta['revision']
    windows = cache.load(scope, (row[2] for row in candidates))
    events = {}
    for candidate, boss_cast, window, evidence in candidates:
        status, rows = windows[window]
        evidence['status'] = 'no_evidence' if status == 'collected' else status
        for row in rows:
            event = row['event']
            if matches(event, candidate, boss_cast, effect):
                # Alias and page boundaries can expose the same raw row more than once.
                key = json.dumps(event, sort_keys=True, separators=(',', ':'))
                events.setdefault(key, row)
    for row in events.values():
        event = row['event']
        owning = [(boss_cast, evidence) for candidate, boss_cast, _, evidence in candidates
                  if matches(event, candidate, boss_cast, effect)]
        for boss_cast, evidence in owning:
            if evidence['status'] not in {'no_evidence', 'evidence_found'}:
                continue
            hit = {**row, 'msFromMechanicCompletion': event['timestamp'] - boss_cast['timestamp']}
            if len(owning) == 1:
                evidence['events'].append(hit)
                evidence['status'] = 'evidence_found'
            else:
                evidence['ambiguousEvents'].append(hit)


def add_options(parser):
    parser.add_argument('--damage-done-cache', type=Path, default=paths.wcl_cache(),
                        help='cache root for targeted DamageDone data')
    parser.add_argument('--collect-damage-done', action='store_true',
                        help='fetch missing DamageDone windows online')


def from_options(options):
    return DamageDoneCache(options.damage_done_cache, WCL() if options.collect_damage_done else None)


def main():
    parser = argparse.ArgumentParser(description='Import a complete targeted DamageDone response')
    parser.add_argument('--cache', type=Path, default=paths.wcl_cache())
    parser.add_argument('request', type=Path)
    parser.add_argument('response', type=Path)
    args = parser.parse_args()
    count = DamageDoneCache(args.cache).import_response(json.loads(args.request.read_bytes()), args.response.read_bytes())
    print(f'Imported {count} DamageDone windows')


if __name__ == '__main__':
    main()
