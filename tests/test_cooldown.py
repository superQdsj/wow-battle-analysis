import unittest

from battle_analysis.cooldown import assess_timeline


class CooldownTests(unittest.TestCase):
    def assess(self, casts, *checks, **overrides):
        options = {'fixed_interval_ms': 120_000, 'coverage_ms': (0, 250_000)}
        return assess_timeline(casts, checks, **(options | overrides))

    def test_fixed_interval_before_at_and_after_boundary(self):
        cast = {'castMs': 20_000, 'eventRef': 'cast-a'}
        result = self.assess([cast], 139_999, 140_000, 140_001)
        self.assertEqual([check['status'] for check in result['checks']], [
            'cooldown_not_elapsed_under_assumptions',
            'possibly_ready_under_assumptions',
            'possibly_ready_under_assumptions',
        ])
        self.assertEqual([check['hypotheticalReadyMs'] for check in result['checks']], [140_000] * 3)
        self.assertEqual(result['checks'][0]['priorObservedCast'], cast)
        self.assertEqual(result['checks'][1]['elapsedSincePriorObservedCastMs'], 120_000)
        self.assertEqual(result['conflicts'], [])

    def test_no_anchor_at_pull_start_or_before_first_cast(self):
        first_cast = {'castMs': 30_000, 'eventRef': 'cast-a'}
        rows = self.assess([first_cast], 0, 10_000)['checks']
        self.assertTrue(all(row['status'] == 'unknown' for row in rows))
        self.assertTrue(all(row['reason'] == 'no_prior_cast_in_continuous_history' for row in rows))
        row, = self.assess([], 240_000)['checks']
        self.assertEqual(row['status'], 'unknown')

    def test_captured_prepull_cast_anchors_initial_scenario_but_disjoint_cast_does_not(self):
        cast = {'castMs': -95_345, 'eventRef': 'transition-cast'}
        covered, = self.assess([cast], 0, coverage_ms=(-130_448, 250_000))['checks']
        self.assertEqual(covered['status'], 'cooldown_not_elapsed_under_assumptions')
        self.assertEqual(covered['hypotheticalReadyMs'], 24_655)
        uncovered, = self.assess([cast], 0)['checks']
        self.assertEqual(uncovered['reason'], 'no_prior_cast_in_continuous_history')

    def test_short_gap_disables_scenario_and_preserves_conflicting_events(self):
        earlier = {'castMs': 30_000, 'eventRef': 'cast-a'}
        earlier_outside_coverage = {'castMs': -400, 'eventRef': 'old-cast'}
        later = {'castMs': 149_999, 'eventRef': 'cast-b'}
        result = self.assess([later, earlier_outside_coverage, earlier], 100_000, 149_999, 240_000)
        self.assertEqual(result['conflicts'], [
            {'earlierCast': earlier, 'laterCast': later, 'observedGapMs': 119_999},
        ])
        for check in result['checks']:
            self.assertEqual(check['status'], 'unknown')
            self.assertEqual(check['reason'], 'observed_cast_conflicts_with_fixed_interval')
            self.assertNotIn('hypotheticalReadyMs', check)

    def test_exact_gap_between_two_casts_is_consistent(self):
        earlier = {'castMs': 30_000, 'eventRef': 'cast-a'}
        later = {'castMs': 150_000, 'eventRef': 'cast-b'}
        result = self.assess([earlier, later], 150_000, 166_000)
        self.assertEqual(result['conflicts'], [])
        same_timestamp, next_hit = result['checks']
        self.assertEqual(same_timestamp['reason'], 'same_timestamp_order_unknown')
        self.assertEqual(next_hit['priorObservedCast'], later)

    def test_missing_conditions_or_unmodeled_modifier_leave_scenario_unknown(self):
        casts = [{'castMs': 30_000, 'eventRef': 'cast-a'}]
        for options, reason in [
            ({'fixed_interval_ms': None}, 'no_fixed_interval'),
            ({'unmodeled_modifier': True}, 'unmodeled_modifier'),
            ({'coverage_ms': None}, 'missing_cast_coverage'),
        ]:
            with self.subTest(reason=reason):
                row, = self.assess(casts, 165_000, **options)['checks']
                self.assertEqual(row, {'checkpointMs': 165_000, 'status': 'unknown', 'reason': reason})

    def test_missing_cache_checkpoint_or_cast_rows(self):
        missing_rows, = self.assess(None, 165_000)['checks']
        self.assertEqual(missing_rows['reason'], 'missing_cast_coverage')
        casts = [{'castMs': 30_000, 'eventRef': 'cast-a'}]
        no_checkpoint, outside = self.assess(casts, None, 250_001)['checks']
        self.assertEqual(no_checkpoint['reason'], 'missing_checkpoint')
        self.assertEqual(outside['reason'], 'outside_cast_coverage')


if __name__ == '__main__':
    unittest.main()
