"""Shared engine modules: absorb classification, Buff intervals, pull view, page reading."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from battle_analysis import buffs, paths, skills
from battle_analysis.collector import EVIDENCE_ROOT, read_sample, read_window_pages
from battle_analysis.events import Pull
from tests.fixtures import kr_pull_dir, load_kr_pull

# Arbitrary IDs: the generic modules must work for any class, boss or spell.
AURA, OTHER, PLAYER, HEALER, BOSS, SPELL = 990001, 990002, 11, 12, 50, 990003


def ev(timestamp, kind, ability=AURA, source=HEALER, target=PLAYER, **fields):
    return {'timestamp': timestamp, 'type': kind, 'sourceID': source, 'targetID': target,
            'abilityGameID': ability, 'ref': f'buffs-01.json#{EVIDENCE_ROOT}/events/data/{timestamp}', **fields}


def hit(timestamp, buff_ids=(), **fields):
    return {'timestamp': timestamp, 'type': 'damage', 'sourceID': BOSS, 'targetID': PLAYER,
            'abilityGameID': SPELL, 'buffs': ''.join(f'{aid}.' for aid in buff_ids), **fields}


def cohort_pull(team, boss):
    return load_kr_pull(team, boss)


class AbsorbKindTests(unittest.TestCase):
    def test_iss012_percent_dr_absorbs_classified(self):
        self.assertEqual(skills.absorb_kind(386208), 'percent_damage_reduction')
        self.assertEqual(skills.absorb_kind(206967), 'percent_damage_reduction')
        self.assertEqual(skills.absorb_kind(1309497), 'deferred_damage')
        self.assertEqual(skills.absorb_kind(48707), 'shield_absorb')


class BuffIntervalTests(unittest.TestCase):
    def test_boundaries_are_explicit(self):
        events = [ev(100, 'removebuff'),                       # active before observation, removal seen
                  ev(200, 'applybuff'), ev(300, 'removebuff'),  # complete
                  ev(400, 'applybuff')]                         # never removed
        before, complete, open_end = buffs.buff_intervals(events)
        self.assertEqual(buffs.boundaries(before), {'start': buffs.ACTIVE_BEFORE_OBSERVATION, 'end': buffs.REMOVED})
        self.assertEqual(buffs.boundaries(complete), {'start': buffs.APPLIED, 'end': buffs.REMOVED})
        self.assertEqual(buffs.boundaries(open_end), {'start': buffs.APPLIED, 'end': buffs.NO_REMOVAL_OBSERVED})
        self.assertEqual([event['ref'] for event in complete['events']],
                         [events[1]['ref'], events[2]['ref']])

    def test_covers_states(self):
        known, = buffs.buff_intervals([ev(100, 'applybuff'), ev(500, 'removebuff')])
        unknown_start, = buffs.buff_intervals([ev(300, 'refreshbuff'), ev(900, 'removebuff')])
        self.assertEqual(buffs.covers(known, hit(50)), 'outside')
        self.assertEqual(buffs.covers(known, hit(600, [AURA])), 'outside')
        self.assertEqual(buffs.covers(known, hit(200)), 'interval')
        self.assertEqual(buffs.covers(known, hit(200, [AURA])), 'snapshot_and_interval')
        self.assertEqual(buffs.covers(known, hit(100)), 'unknown')
        self.assertEqual(buffs.covers(unknown_start, hit(200)), 'unknown')
        self.assertEqual(buffs.covers(unknown_start, hit(200, [AURA])), 'snapshot_only')

    def test_stack_events_only_for_stack_auras(self):
        events = [ev(100, 'applybuffstack'), ev(200, 'removebuff')]
        self.assertEqual(len(buffs.buff_intervals(events)[0]['events']), 1)
        self.assertEqual(len(buffs.buff_intervals(events, {AURA})[0]['events']), 2)

    def test_first_evidence_policy_and_source_merging(self):
        events = [ev(100, 'removebuff', target=PLAYER),
                  ev(150, 'refreshbuff', target=HEALER), ev(250, 'removebuff', target=HEALER),
                  ev(300, 'applybuff', source=HEALER), ev(350, 'applybuff', source=PLAYER),
                  ev(400, 'removebuff', source=HEALER)]
        per_source = buffs.buff_intervals(events)
        merged = buffs.buff_intervals(events, key=('targetID', 'abilityGameID'))
        self.assertEqual(len(per_source), 4)
        self.assertEqual(len(merged), 3)
        spans = buffs.active_spans(merged, window_end=1000)
        self.assertEqual(spans, [(150, 250), (300, 400)])
        self.assertEqual(buffs.active_spans(per_source, window_end=1000), [(150, 250), (300, 400), (350, 1000)])
        self.assertTrue(buffs.is_active(spans, 260, pad_ms=10))
        self.assertFalse(buffs.is_active(spans, 260))

    def test_ordering_contract_and_overlapping_sources_removal(self):
        # Out-of-order timestamps are rejected explicitly.
        with self.assertRaises(ValueError):
            buffs.buff_intervals([ev(300, 'applybuff'), ev(200, 'removebuff')])

        # Equal-timestamp events preserve input order (remove then re-apply opens a second interval).
        same_ts = [ev(100, 'applybuff'), ev(200, 'removebuff'), ev(200, 'applybuff'), ev(300, 'removebuff')]
        first, second = buffs.buff_intervals(same_ts)
        self.assertEqual((first['start'], first['end']), (100, 200))
        self.assertEqual((second['start'], second['end']), (200, 300))

        # Two sources overlap on the same target/aura and both emit removebuff:
        # DEFAULT_KEY keeps both spans intact; merging by (target, ability) closes on the first removal
        # and turns the second removal into a removal-only left-censored interval dropped by active_spans.
        overlap = [ev(100, 'applybuff', source=HEALER), ev(150, 'applybuff', source=PLAYER),
                   ev(200, 'removebuff', source=HEALER), ev(300, 'removebuff', source=PLAYER)]
        per_source = buffs.buff_intervals(overlap)
        self.assertEqual([(iv['sourceID'], iv['start'], iv['end']) for iv in per_source],
                         [(HEALER, 100, 200), (PLAYER, 150, 300)])
        self.assertEqual(buffs.active_spans(per_source, window_end=500), [(100, 200), (150, 300)])
        self.assertTrue(buffs.is_active(buffs.active_spans(per_source, window_end=500), 250))

        merged = buffs.buff_intervals(overlap, key=('targetID', 'abilityGameID'))
        self.assertEqual([(iv['start'], iv['end']) for iv in merged], [(100, 200), (None, 300)])
        self.assertEqual(buffs.active_spans(merged, window_end=500), [(100, 200)])
        self.assertFalse(buffs.is_active(buffs.active_spans(merged, window_end=500), 250))

    def test_real_pull_intervals_resolve_and_partition_events(self):
        _, loaded = cohort_pull('team-01', 2143)
        view = Pull(loaded)
        rows = [event for event in view.streams['buffs'] if event['targetID'] in view.party]
        intervals = buffs.buff_intervals(rows)
        counted = sum(len(interval['events']) for interval in intervals)
        kept = [row for row in rows if row['type'] in buffs.AURA_EVENTS
                ]
        self.assertEqual(counted, len(kept))
        states = {(state['start'], state['end']) for state in map(buffs.boundaries, intervals)}
        # Real logs contain every boundary state: prepull auras and auras alive at the kill.
        self.assertIn((buffs.ACTIVE_BEFORE_OBSERVATION, buffs.REMOVED), states)
        self.assertIn((buffs.APPLIED, buffs.NO_REMOVAL_OBSERVED), states)
        for interval in intervals:
            if interval['start'] is not None and interval['end'] is not None:
                self.assertLessEqual(interval['start'], interval['end'])


class PullViewTests(unittest.TestCase):
    def test_party_window_and_selection(self):
        sample, loaded = cohort_pull('team-02', 2139)
        meta, fight, pull, master, streams = loaded
        view = Pull(loaded)
        self.assertEqual(list(view.party), fight['friendlyPlayers'])
        self.assertEqual([info['spec'] for info in view.party.values()], fight['friendlySpecs'])
        self.assertEqual(view.duration, pull['endTime'] - pull['startTime'])
        self.assertEqual(view.offset(None), None)
        self.assertTrue(all(cast['sourceID'] in view.party for cast in view.player_casts()))


class WindowPageTests(unittest.TestCase):
    def page(self, directory, number, rows, following, revision=7):
        body = {'data': {'reportData': {'report': {'revision': revision, 'events': {
            'data': rows, 'nextPageTimestamp': following}}}}}
        (directory / f'casts-friendlies-{number:02}.json').write_text(json.dumps(body))

    def test_synthetic_pages(self):
        with TemporaryDirectory() as name:
            directory = Path(name)
            self.page(directory, 1, [{'fight': 3, 'timestamp': 10}], 20)
            self.page(directory, 2, [{'fight': 3, 'timestamp': 25}], None)
            events, revision = read_window_pages(directory, 'casts-friendlies', 3, 0, 30)
            self.assertEqual(revision, 7)
            self.assertEqual(events[1]['ref'], f'casts-friendlies-02.json#{EVIDENCE_ROOT}/events/data/0')
            for kwargs in ({'fight_id': 4}, {'stop': 20}, {'revision': 8}):
                arguments = {'fight_id': 3, 'start': 0, 'stop': 30, **kwargs}
                with self.subTest(**kwargs), self.assertRaises(ValueError):
                    read_window_pages(directory, 'casts-friendlies', arguments.pop('fight_id'),
                                      arguments.pop('start'), arguments.pop('stop'), **arguments)
            self.page(directory, 2, [{'fight': 3, 'timestamp': 25}], 28)
            with self.assertRaises(ValueError):
                read_window_pages(directory, 'casts-friendlies', 3, 0, 30)

    def test_real_transition_cache(self):
        sample, loaded = cohort_pull('team-01', 2143)
        directory = paths.data_path('wcl', 'supplementary', 'plus24-between-2140-2143')
        if not directory.is_dir():
            self.skipTest('Requires the Council → Dazar transition cache')
        _, council = read_sample(kr_pull_dir(sample, 2140), sample, 2140)[1:3]
        meta, fight, dazar = loaded[:3]
        events, revision = read_window_pages(directory, 'casts-friendlies', fight['id'],
                                             council['endTime'], dazar['startTime'], revision=meta['revision'])
        self.assertTrue(events)
        self.assertEqual(revision, meta['revision'])
        self.assertTrue(all(council['endTime'] <= event['timestamp'] <= dazar['startTime'] for event in events))


if __name__ == '__main__':
    unittest.main()
