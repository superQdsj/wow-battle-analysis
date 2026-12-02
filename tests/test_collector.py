import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from battle_analysis.analyzer import closest_absorb, waves_from_events
from battle_analysis.collector import STREAMS, WCL, cached_sample, choose_pull
from battle_analysis import paths


class MechanicWindowTests(unittest.TestCase):
    def test_grouping_and_absorption_use_inclusive_independent_windows(self):
        casts = [{'sourceID': 1, 'timestamp': 0}]
        first = {'sourceID': 1, 'targetID': 2, 'abilityGameID': 4, 'timestamp': 100}
        second = {**first, 'targetID': 3, 'timestamp': 200}
        absorb = {'attackerID': 1, 'targetID': 3, 'extraAbilityGameID': 4, 'timestamp': 300}
        old, _ = waves_from_events(casts, [first, second], [0, 1000], 80)
        new, _ = waves_from_events(casts, [first, second], [0, 1000], 100)
        self.assertEqual(len(old[0]['pulses']), 2)
        self.assertEqual(len(new[0]['pulses']), 1)
        self.assertIsNone(closest_absorb(absorb, new, 99))
        self.assertEqual(closest_absorb(absorb, new, 100), (new[0], 1, second))
        ambiguous, _ = waves_from_events(casts, [first, second, {**second, 'timestamp': 201}], [0, 1000], 100)
        self.assertIsNone(closest_absorb(absorb, ambiguous, 100))


class FixtureWCL(WCL):
    def __init__(self, *, broken=False):
        self.calls = []
        self.broken = broken

    def query(self, statement, variables):
        self.calls.append(variables)
        record = {'revision': 1}
        if 'resources' in variables:
            start = variables['start']
            paginated = variables['type'] == 'Buffs'
            cursor = (start if self.broken else 200) if paginated and start == 100 else None
            record['events'] = {'data': [{'timestamp': start, 'fight': 1}], 'nextPageTimestamp': cursor}
        elif 'fight' in variables:
            record.update(code='TestCode', fights=[
                {'id': 1, 'dungeonPulls': [{'id': 2, 'encounterID': 2139, 'startTime': 100, 'endTime': 300}]}])
        else:
            record['masterData'] = {}
        data = {'reportData': {'report': record}}
        return data, json.dumps({'data': data}).encode()


class CollectorTests(unittest.TestCase):
    def test_partial_retries_and_offline_cache(self):
        sample = {'code': 'TestCode', 'fight': 1}
        with TemporaryDirectory() as directory:
            cache = Path(directory)
            broken = FixtureWCL(broken=True)
            with self.assertRaisesRegex(ValueError, 'Invalid pagination cursor'):
                cached_sample(broken, sample, 2139, cache, paths.REPO_ROOT, False)
            self.assertEqual(list(cache.iterdir()), [])
            client = FixtureWCL()
            raw, loaded = cached_sample(client, sample, 2139, cache, paths.REPO_ROOT, False)
            self.assertEqual(len(client.calls), len(STREAMS) + 3)
            self.assertEqual([event['timestamp'] for event in loaded[-1]['buffs']], [100, 200])
            offline = FixtureWCL()
            self.assertEqual(cached_sample(offline, sample, 2139, cache, paths.REPO_ROOT, True)[0], raw)
            self.assertFalse(offline.calls)

    def test_only_kill_is_selected_when_a_roster_has_multiple_attempts(self):
        wipe = {'id': 2, 'encounterID': 2139, 'kill': False}
        success = {**wipe, 'id': 3, 'kill': True}
        report = {'fights': [{'id': 1, 'dungeonPulls': [wipe, success]}]}
        self.assertEqual(choose_pull(report, 1, None, 2139)[1], success)
        self.assertEqual(choose_pull(report, 1, 2, 2139)[1], wipe)


if __name__ == '__main__':
    unittest.main()
