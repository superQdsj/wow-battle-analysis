"""Resolve every evidence pointer in pipeline outputs against the raw caches.

A ref has the form ``<prefix>/<file>#<JSON Pointer>``. The prefix maps to a raw
cache directory through the output's ``rawDirectories`` (``discovery.json`` for a
boss directory, ``events.json`` for a defensive directory); the pointer is then
resolved per RFC 6901. For a record whose ``ref`` names a raw event, the record's
``abilityGameID``/``sourceID``/``targetID``/``type``/``useTimestamp`` must equal
the raw event's, and a pull-relative ``offsetMs`` must equal the event timestamp
minus the pull start. Defensive ``summary.json`` ``eventIds`` must exist in
``events.json``.

    python3 tools/evidence_check.py results/          # every boss-* and defensives directory below
    python3 tools/evidence_check.py results/boss-2139

Exit status: 0 when every pointer resolves and every compared field matches.
"""
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from battle_analysis import paths  # noqa: E402

REF = re.compile(r'([^/#]+)/([^#]+)#(/.*)?$')
BOSS_FILES = ('discovery.json', 'timelines.json', 'cycles.json', 'wowhead-crosswalk.json')
EVENT_FIELDS = ('abilityGameID', 'sourceID', 'targetID', 'type')


class Checker:
    def __init__(self, raw_directories, pull_starts=None):
        self.raw = {prefix: paths.resolve(directory) for prefix, directory in raw_directories.items()}
        self.starts = pull_starts or {}
        self.documents = {}
        self.stats = Counter()
        self.problems = []

    def _document(self, path):
        if path not in self.documents:
            try:
                self.documents[path] = json.loads(path.read_bytes())
            except (OSError, ValueError) as error:
                self.documents[path] = error
        return self.documents[path]

    def resolve(self, ref, where):
        """Return the referenced value, or record a problem and return ``None``."""
        match = REF.match(ref)
        if not match:
            return self._fail('bad format', ref, where)
        prefix, name, pointer = match.groups()
        if prefix not in self.raw:
            return self._fail('unknown prefix', ref, where)
        document = self._document(self.raw[prefix]/name)
        if isinstance(document, Exception):
            return self._fail('missing or unreadable file', ref, where)
        value = document
        for token in (pointer or '').split('/')[1:]:
            token = token.replace('~1', '/').replace('~0', '~')
            try:
                value = value[int(token)] if isinstance(value, list) else value[token]
            except (KeyError, IndexError, ValueError, TypeError):
                return self._fail('pointer does not resolve', ref, where)
        self.stats['refs'] += 1
        return value

    def _fail(self, reason, ref, where):
        self.problems.append(f'{reason}: {ref} (at {where})')
        return None

    def _record(self, record, event, where):
        ref = record['ref']
        for field in EVENT_FIELDS:
            if field in record and field in event:
                self.stats['fields'] += 1
                if record[field] != event[field]:
                    self.problems.append(f'{field} {record[field]!r} != raw {event[field]!r}: {ref} (at {where})')
        if 'useTimestamp' in record:
            self.stats['fields'] += 1
            if record['useTimestamp'] != event['timestamp']:
                self.problems.append(f"useTimestamp {record['useTimestamp']} != raw {event['timestamp']}: {ref}")
        prefix = ref.split('/', 1)[0]
        if isinstance(record.get('offsetMs'), (int, float)) and prefix in self.starts:
            self.stats['offsets'] += 1
            expected = event['timestamp'] - self.starts[prefix]
            if record['offsetMs'] != expected:
                self.problems.append(f"offsetMs {record['offsetMs']} != pull offset {expected}: {ref} (at {where})")

    def walk(self, node, where):
        if isinstance(node, dict):
            ref = node.get('ref')
            for key, value in node.items():
                if isinstance(value, str) and '.json#' in value:
                    resolved = self.resolve(value, f'{where}/{key}')
                    if key == 'ref' and isinstance(resolved, dict) and 'timestamp' in resolved and value == ref:
                        self._record(node, resolved, where)
                else:
                    self.walk(value, f'{where}/{key}')
        elif isinstance(node, list):
            for index, value in enumerate(node):
                if isinstance(value, str) and '.json#' in value:
                    self.resolve(value, f'{where}/{index}')
                else:
                    self.walk(value, f'{where}/{index}')


def _read(path):
    return json.loads(Path(path).read_bytes())


def check_boss(directory):
    discovery = _read(directory/'discovery.json')
    timelines = _read(directory/'timelines.json')
    checker = Checker(discovery['rawDirectories'], {pull['pullId']: pull['startTime'] for pull in timelines['pulls']})
    for name in BOSS_FILES:
        checker.walk(timelines if name == 'timelines.json' else _read(directory/name), f'{directory.name}/{name}#')
    return checker


def _summary_event_ids(node):
    if isinstance(node, dict):
        for key, value in node.items():
            if key == 'eventIds':
                yield from value
            else:
                yield from _summary_event_ids(value)
    elif isinstance(node, list):
        for value in node:
            yield from _summary_event_ids(value)


def check_defensives(directory):
    events = _read(directory/'events.json')
    checker = Checker(events['rawDirectories'])
    checker.walk(events, f'{directory.name}/events.json#')
    known = {row['eventId'] for row in events['events']}
    summary = directory/'summary.json'
    if summary.is_file():
        for event_id in _summary_event_ids(_read(summary)):
            checker.stats['eventIds'] += 1
            if event_id not in known:
                checker.problems.append(f'summary.json eventId not in events.json: {event_id}')
    return checker


def output_directories(root):
    root = Path(root)
    candidates = [root, *sorted(path for path in root.iterdir() if path.is_dir())] if root.is_dir() else []
    return [path for path in candidates if (path/'discovery.json').is_file() or (path/'events.json').is_file()]


def check(root):
    """Check every analysis directory at or directly below ``root``; return ``(stats, problems)``."""
    stats, problems = Counter(), []
    for directory in output_directories(root):
        checker = check_boss(directory) if (directory/'discovery.json').is_file() else check_defensives(directory)
        stats.update(checker.stats)
        stats['directories'] += 1
        problems.extend(checker.problems)
    return stats, problems


def describe(stats):
    return ', '.join(f'{count:,} {name}' for name, count in sorted(stats.items()))


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    failed = False
    for root in argv:
        stats, problems = check(root)
        print(f'{root}: {describe(stats) or "no analysis directories"}; {len(problems)} problems')
        for line in problems[:20]:
            print(f'  {line}')
        failed |= bool(problems) or not stats['directories']
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
