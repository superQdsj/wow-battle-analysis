import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from battle_analysis import party_timeline_model as model
from battle_analysis.party_pilot_data import recorded_query
from battle_analysis.party_timeline import nearest_anchor
from battle_analysis.party_timeline_view import render_html


def action(skill, offset, anchor=None, delta=None):
    return {'skillKey': skill, 'offsetMs': offset, 'anchor': anchor, 'anchorDeltaMs': delta,
            'category': 'offensive', 'ref': f'cast:{offset}'}


def observation(index, actions, *, duration=45000, anchors=()):
    return {'id': str(index), 'actions': actions, 'roster': frozenset(range(5*index, 5*index + 5)),
            'playerId': 5*index, 'durationMs': duration, 'anchors': anchors, 'level': 24,
            'observed': True, 'firstCastMs': 1000}


class PilotCacheTests(unittest.TestCase):
    def test_frozen_wcl_response_is_reused_and_query_mismatch_is_detected(self):
        document = {'data': {'reportData': {'report': {'revision': 3}}}}
        client = Mock()
        client.query.return_value = (document['data'], json.dumps(document).encode())
        with TemporaryDirectory() as directory:
            path = Path(directory)
            first = recorded_query(client, path, 'events-01', 'events', {'start': 1})
            second = recorded_query(client, path, 'events-01', 'events', {'start': 1})
            self.assertEqual(first, second)
            client.query.assert_called_once_with('events', {'start': 1})
            with self.assertRaisesRegex(ValueError, 'Cached request changed'):
                recorded_query(client, path, 'events-01', 'events', {'start': 2})


class PartyModelTests(unittest.TestCase):
    def test_marginal_majorities_do_not_imply_joint_schedule(self):
        casts = (action('cooldown', 5000), action('cooldown', 20000), action('cooldown', 35000))
        sequences = ((0, 1), (0, 2), (1, 2))
        rows = [observation(i, [casts[pos] for pos in sequences[i//4]]) for i in range(12)]
        report = model.profile(rows, model.group_members(rows))
        self.assertEqual([row['observed'] for row in report['slotStats']['rows']], [8, 8, 8])
        self.assertEqual(report['slotStats']['jointOfSlotMajorities'],
                         {'slotCount': 3, 'eligible': 12, 'observed': 0, 'share': 0.0})
        self.assertEqual(sorted(profile['memberCount'] for profile in report['patterns']), [4, 4, 4])
        for pattern in report['patterns']:
            self.assertEqual(pattern['actions'], rows[int(pattern['representative'])]['actions'])
        self.assertFalse(report['hasRobustMajorityPattern'])

    def test_mechanic_alignment_does_not_reorder_or_mix_anchor_types(self):
        actual = [action('a', 1000), action('b', 54800, 'hit#1:damage', -200)]
        similar = [action('a', 2500), action('b', 69900, 'hit#1:damage', -100)]
        other_basis = [action('a', 2500), action('b', 69900, 'hit#1:cast', -100)]
        self.assertEqual(model.sequence_similarity(actual, similar), 1)
        self.assertEqual(model.sequence_similarity(actual, other_basis), 0.5)
        self.assertEqual(model.sequence_similarity(actual, list(reversed(similar))), 0.5)

    def test_group_holdout_prevents_one_repeated_player_from_validating_itself(self):
        rows = [observation(i, [action('a', 1000)]) for i in range(6)]
        for row in rows[:5]:
            row['playerId'] = 0
        groups = model.group_members(rows)
        self.assertEqual(groups[:5], [0] * 5)
        report = model.profile(rows, groups)
        self.assertEqual(report['patterns'][0]['memberCount'], 6)
        self.assertEqual(report['heldOutValidation']['matched'], 0)
        self.assertFalse(report['hasRobustMajorityPattern'])

    def test_incomplete_mechanic_opportunity_is_not_in_slot_denominator(self):
        hit = {'id': 'hit#2:damage', 'offsetMs': 30000}
        rows = [observation(0, [action('a', 29000, hit['id'], -1000)], anchors=[hit]),
                observation(1, [], duration=32000, anchors=[hit]),
                observation(2, [], duration=45000, anchors=[])]
        slot, = model.slots(rows, [0, 1, 2], model.group_members(rows))['rows']
        self.assertEqual((slot['observed'], slot['eligible']), (1, 1))

    def test_short_prefight_scope_ignores_future_anchors(self):
        row = observation(1, [{**action('a', 42000, 'hit#2:damage', -4000), 'anchorOffsetMs': 46000}],
                          duration=65000)
        cast, = model.prefix_view(row, 45000)['actions']
        self.assertIsNone(cast['anchor'])
        self.assertIsNone(cast['anchorOffsetMs'])
        self.assertIsNone(cast['anchorDeltaMs'])

    def test_first_action_alignment_keeps_observed_opening_times(self):
        one = observation(0, [action('start', 3000), action('follow', 4500)])
        two = observation(1, [action('start', 10000), action('follow', 11500)])
        self.assertEqual(model.sequence_similarity(one['actions'], two['actions'], clock_ms=3000), 0)
        relative = [model.first_action_relative(row)['actions'] for row in (one, two)]
        self.assertEqual(model.sequence_similarity(*relative, clock_ms=3000), 1)
        self.assertEqual([row['offsetMs'] for row in relative[1]], [10000, 11500])

    def test_ambiguous_anchors_are_not_forced(self):
        anchors = [{'id': 'a', 'offsetMs': 10000}, {'id': 'b', 'offsetMs': 10900}]
        self.assertEqual(nearest_anchor(10500, anchors), (None, True))
        self.assertEqual(nearest_anchor(10000, anchors), (anchors[0], False))
        self.assertEqual(nearest_anchor(45000, anchors), (None, False))

    def test_html_escapes_untrusted_wcl_names_and_compacts_casts(self):
        source = 'data/wcl/raw/casts-friendlies-01.json#/data/reportData/report/events/data/27'
        fight = {'players': [{'casts': [{'spellId': 9, 'name': '</script><tag>', 'ref': source, 'offsetMs': 14500}]}]}
        html = render_html({'encounters': [{'fights': [fight]}], 'specProfiles': []})
        self.assertNotIn('</script><tag>', html)
        self.assertIn('\\u003c/script>', html)
        self.assertIn('[14500,9,0,27]', html)
        self.assertIn(source.rsplit('/', 1)[0], html)


if __name__ == '__main__':
    unittest.main()
