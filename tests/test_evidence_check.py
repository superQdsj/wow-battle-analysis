import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tools import evidence_check

EVENTS = '/data/reportData/report/events/data/'


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding='utf-8')


class EvidenceCheckTest(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.root = Path(self.directory.name)
        raw = self.root/'raw'/'pull-1'
        write(raw/'casts-enemies-01.json', {'data': {'reportData': {'report': {'events': {'data': [
            {'timestamp': 1500, 'type': 'cast', 'sourceID': 7, 'targetID': -1, 'abilityGameID': 42},
        ]}}}}})
        self.boss = self.root/'out'/'boss-1'
        write(self.boss/'discovery.json', {'rawDirectories': {'pull-1': str(raw)}})
        write(self.boss/'timelines.json', {'pulls': [{'pullId': 'pull-1', 'startTime': 1000}]})
        write(self.boss/'wowhead-crosswalk.json', {'abilities': []})

    def tearDown(self):
        self.directory.cleanup()

    def cycles(self, record, refs=()):
        write(self.boss/'cycles.json', {'phases': [{'slots': [record]}], 'sampleRefs': list(refs)})
        return evidence_check.check(self.root/'out')

    def test_resolved_record_with_matching_fields_passes(self):
        stats, problems = self.cycles({'ref': f'pull-1/casts-enemies-01.json#{EVENTS}0', 'offsetMs': 500,
                                       'phaseOffsetMs': 100, 'abilityGameID': 42, 'type': 'cast'},
                                      [f'pull-1/casts-enemies-01.json#{EVENTS}0'])
        self.assertEqual(problems, [])
        self.assertEqual((stats['refs'], stats['offsets'], stats['fields']), (2, 1, 2))

    def test_broken_pointers_and_field_mismatches_fail(self):
        _, problems = self.cycles({'ref': f'pull-1/casts-enemies-01.json#{EVENTS}0', 'offsetMs': 100,
                                   'sourceID': 8},
                                  [f'pull-1/casts-enemies-01.json#{EVENTS}9', f'other/casts-enemies-01.json#{EVENTS}0',
                                   'pull-1/missing.json#/data'])
        reasons = sorted(problem.split(':')[0] for problem in problems)
        self.assertEqual(reasons, ['missing or unreadable file', 'offsetMs 100 != pull offset 500',
                                   'pointer does not resolve', 'sourceID 8 != raw 7', 'unknown prefix'])

    def test_summary_event_ids_must_exist_in_events(self):
        defensive = self.root/'out'/'defensives'
        write(defensive/'events.json', {'rawDirectories': {}, 'events': [{'eventId': 'a'}]})
        write(defensive/'summary.json', {'rows': [{'eventIds': ['a', 'b']}]})
        self.cycles({'ref': f'pull-1/casts-enemies-01.json#{EVENTS}0'})
        stats, problems = evidence_check.check(self.root/'out')
        self.assertEqual(stats['eventIds'], 2)
        self.assertEqual(problems, ['summary.json eventId not in events.json: b'])


if __name__ == '__main__':
    unittest.main()
