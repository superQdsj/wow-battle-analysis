import unittest

from battle_analysis import analyzer, mechanics, validator
from battle_analysis.collector import read_sample
from battle_analysis import dungeon as p13, paths, replay



def event(ref, timestamp, kind, source, target, ability, **fields):
    return {
        'ref': ref, 'timestamp': timestamp, 'type': kind, 'sourceID': source,
        'targetID': target, 'abilityGameID': ability, **fields,
    }


def make_loaded(hits, *, cast_ts=1000, start=0, end=20000, kill=True, party_ids=(1, 2)):
    specs = ['Subtlety', 'Holy'][:len(party_ids)]
    streams = {
        'casts-enemies': [event('boss-cast', cast_ts, 'cast', 10, -1, 101)],
        'casts-friendlies': [],
        'damage-taken': hits,
        'healing': [],
        'buffs': [],
    }
    fight = {
        'id': 5, 'friendlyPlayers': list(party_ids), 'friendlySpecs': specs,
        'endTime': max(end + 5000, 30000),
    }
    pull = {
        'startTime': start, 'endTime': end, 'kill': kill,
        'enemyNPCs': [{'id': 10, 'gameID': 999}],
    }
    master = {
        'actors': [{'id': aid, 'name': f'actor-{aid}'} for aid in (*party_ids, 10)],
        'abilities': [{'gameID': 101, 'name': 'Test Mechanic'}],
        'logVersion': 17, 'gameVersion': 1,
    }
    return ({'code': 'fixture'}, fight, pull, master, streams)


def base_rule(**overrides):
    rule = {
        'name': 'fixture mechanic',
        'sourceNpcGameIds': [999],
        'castSpellIds': [101],
        'damageSpellIds': [101],
        'matchWindowMs': [-50, 5200],
        'pulseToleranceMs': 250,
        'absorbMatchMs': 80,
        'targetPolicy': 'group',
        'expectedDamageOffsetsMs': [0, 1000, 2000, 3000, 4000],
    }
    rule.update(overrides)
    return mechanics.select_mechanic({'mechanics': [rule]}, rule['name'])


class MechanicsValidationTests(unittest.TestCase):
    def test_top_level_expected_offsets_validation(self):
        rule = base_rule(expectedDamageOffsetsMs=[0, 1000, 5200])
        self.assertEqual(rule['expectedDamageOffsetsMs'], [0, 1000, 5200])

        for bad in (
            [-1, 0],
            [0, 5201],
            [1000, 1000],
            [2000, 1000],
            [0, '1000'],
            [0, True],
            'not-a-list',
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    base_rule(expectedDamageOffsetsMs=bad)

    def test_responses_reuses_top_level_expected_offsets(self):
        loaded = make_loaded(
            [event('h1', 1000, 'damage', 10, 1, 101, amount=100)],
            cast_ts=1000, end=1500, kill=True,
        )
        rule = base_rule(
            expectedDamageOffsetsMs=[0, 1000, 2000],
            responseAnalysis={'castSpellIds': [102]},
        )
        evidence = analyzer.analyze(loaded, {}, rule)
        resp = evidence['rounds'][0]['responseAnalysis']
        self.assertEqual(resp['expectedDamageOffsetsAfterBossEndMs'], [1000, 2000])
        self.assertTrue(resp['singleTickTruncatedByBossDeath'])


class LifecycleAndHitSummaryTests(unittest.TestCase):
    def test_complete_round(self):
        hits = [
            event(f'h-{i}-{p}', 1000 + i * 1000, 'damage', 10, p, 101, amount=100)
            for i in range(5) for p in (1, 2)
        ]
        loaded = make_loaded(hits, cast_ts=1000, end=20000, kill=True)
        rule = base_rule()
        evidence = analyzer.analyze(loaded, {}, rule)
        validator.verify_accounting(evidence, loaded[-1], rule)
        validator.verify_references(evidence, loaded[-1])

        lc = evidence['rounds'][0]['lifecycle']
        self.assertEqual(lc['completeness'], 'complete')
        self.assertEqual(lc['observedPulses'], 5)
        self.assertEqual(lc['expectedPulses'], 5)
        self.assertEqual(lc['expectedPulsesBeforeBossEnd'], 5)
        self.assertEqual(lc['expectedPulsesAfterBossEnd'], 0)
        self.assertEqual(lc['expectedOffsetsAfterBossEndMs'], [])
        self.assertEqual(lc['truncatedByBossEndMs'], 0)
        self.assertEqual(lc['msCastToBossEnd'], 19000)
        self.assertEqual(lc['msLastHitToBossEnd'], 15000)
        self.assertTrue(lc['bossEndIsKill'])

    def test_single_tick_truncated_by_boss_kill(self):
        hits = [
            event('h-0-1', 1000, 'damage', 10, 1, 101, amount=0, absorbed=0, hitType=0),
            event('h-0-2', 1000, 'damage', 10, 2, 101, amount=100, hitType=1),
        ]
        loaded = make_loaded(hits, cast_ts=1000, end=1400, kill=True)
        rule = base_rule()
        evidence = analyzer.analyze(loaded, {}, rule)
        validator.verify_accounting(evidence, loaded[-1], rule)
        validator.verify_references(evidence, loaded[-1])

        lc = evidence['rounds'][0]['lifecycle']
        self.assertEqual(lc['completeness'], 'truncated_by_boss_kill')
        self.assertEqual(lc['observedPulses'], 1)
        self.assertEqual(lc['expectedPulses'], 5)
        self.assertEqual(lc['expectedPulsesBeforeBossEnd'], 1)
        self.assertEqual(lc['expectedPulsesAfterBossEnd'], 4)
        self.assertEqual(lc['expectedOffsetsAfterBossEndMs'], [1000, 2000, 3000, 4000])
        self.assertEqual(lc['truncatedByBossEndMs'], 4800)

        hs1 = evidence['rounds'][0]['players']['1']['hitSummary']
        self.assertEqual(hs1['totalHits'], 1)
        self.assertEqual(hs1['positiveHits'], 0)
        self.assertEqual(hs1['absorbedOnlyHits'], 0)
        self.assertEqual(hs1['zeroUnabsorbedHits'], [{'pulse': 1, 'hitType': 0, 'ref': 'h-0-1'}])
        self.assertEqual(hs1['observedHitPulses'], [1])
        self.assertEqual(hs1['missingObservedPulses'], [])

    def test_multi_tick_truncated_by_boss_kill(self):
        hits = [
            event('h-0-1', 1000, 'damage', 10, 1, 101, amount=100),
            event('h-0-2', 1000, 'damage', 10, 2, 101, amount=100),
            event('h-1-1', 2000, 'damage', 10, 1, 101, amount=100),
            event('h-2-1', 3000, 'damage', 10, 1, 101, amount=100),
        ]
        loaded = make_loaded(hits, cast_ts=1000, end=3500, kill=True)
        rule = base_rule()
        evidence = analyzer.analyze(loaded, {}, rule)

        lc = evidence['rounds'][0]['lifecycle']
        self.assertEqual(lc['completeness'], 'truncated_by_boss_kill')
        self.assertEqual(lc['observedPulses'], 3)
        self.assertEqual(lc['expectedPulsesBeforeBossEnd'], 3)
        self.assertEqual(lc['expectedPulsesAfterBossEnd'], 2)
        self.assertEqual(lc['expectedOffsetsAfterBossEndMs'], [3000, 4000])

        # Player 2 missed observed pulses 2 and 3, NOT the post-death pulses 4 and 5
        hs2 = evidence['rounds'][0]['players']['2']['hitSummary']
        self.assertEqual(hs2['observedHitPulses'], [1])
        self.assertEqual(hs2['missingObservedPulses'], [2, 3])

    def test_truncated_by_fight_end_wipe(self):
        hits = [event('h-0-1', 1000, 'damage', 10, 1, 101, amount=100)]
        loaded = make_loaded(hits, cast_ts=1000, end=2500, kill=False)
        rule = base_rule()
        evidence = analyzer.analyze(loaded, {}, rule)

        lc = evidence['rounds'][0]['lifecycle']
        self.assertEqual(lc['completeness'], 'truncated_by_fight_end')
        self.assertFalse(lc['bossEndIsKill'])
        self.assertEqual(lc['expectedPulsesBeforeBossEnd'], 2)
        self.assertEqual(lc['expectedPulsesAfterBossEnd'], 3)

    def test_boss_dies_in_tail_padding_after_last_expected_offset_is_complete(self):
        # Last expected offset is 4000 (ts=5000), window hi is 5200 (ts=6200), boss dies at 5500.
        hits = [
            event(f'h-{i}-1', 1000 + i * 1000, 'damage', 10, 1, 101, amount=100)
            for i in range(5)
        ]
        loaded = make_loaded(hits, cast_ts=1000, end=5500, kill=True)
        rule = base_rule()
        evidence = analyzer.analyze(loaded, {}, rule)

        lc = evidence['rounds'][0]['lifecycle']
        self.assertGreater(lc['truncatedByBossEndMs'], 0)
        self.assertEqual(lc['expectedPulsesBeforeBossEnd'], 5)
        self.assertEqual(lc['expectedPulsesAfterBossEnd'], 0)
        self.assertEqual(lc['completeness'], 'complete')

    def test_without_offsets_fallback_completeness(self):
        hits = [event('h-0-1', 1000, 'damage', 10, 1, 101, amount=100)]
        loaded = make_loaded(hits, cast_ts=1000, end=3000, kill=True)
        rule_no_offsets = {
            'name': 'no-offsets', 'sourceNpcGameIds': [999], 'castSpellIds': [101],
            'damageSpellIds': [101], 'matchWindowMs': [-50, 5200],
            'pulseToleranceMs': 80, 'absorbMatchMs': 80, 'targetPolicy': 'group',
        }
        rule_no_offsets = mechanics.select_mechanic({'mechanics': [rule_no_offsets]}, 'no-offsets')
        lc = analyzer.analyze(loaded, {}, rule_no_offsets)['rounds'][0]['lifecycle']
        self.assertIsNone(lc['expectedPulses'])
        self.assertIsNone(lc['expectedPulsesBeforeBossEnd'])
        self.assertIsNone(lc['expectedPulsesAfterBossEnd'])
        self.assertEqual(lc['expectedOffsetsAfterBossEndMs'], [])
        self.assertEqual(lc['completeness'], 'truncated_by_boss_kill')

    def test_hit_summary_distinguishes_positive_absorbed_and_zero_unabsorbed(self):
        hits = [
            event('h1', 1000, 'damage', 10, 1, 101, amount=500, hitType=1),
            event('h2', 2000, 'damage', 10, 1, 101, amount=0, absorbed=400, hitType=10),
            event('h3', 3000, 'damage', 10, 1, 101, amount=0, absorbed=0, hitType=0),
            event('h4', 4000, 'damage', 10, 1, 101, amount=0, absorbed=0, hitType=10),
            # Pulse 5 hits only player 2 so player 1 misses pulse 5
            event('h5-p2', 5000, 'damage', 10, 2, 101, amount=300, hitType=1),
        ]
        loaded = make_loaded(hits, cast_ts=1000, end=20000, kill=True)
        rule = base_rule()
        evidence = analyzer.analyze(loaded, {}, rule)
        validator.verify_references(evidence, loaded[-1])

        hs1 = evidence['rounds'][0]['players']['1']['hitSummary']
        self.assertEqual(hs1['totalHits'], 4)
        self.assertEqual(hs1['positiveHits'], 1)
        self.assertEqual(hs1['absorbedOnlyHits'], 1)
        self.assertEqual(hs1['zeroUnabsorbedHits'], [
            {'pulse': 3, 'hitType': 0, 'ref': 'h3'},
            {'pulse': 4, 'hitType': 10, 'ref': 'h4'},
        ])
        self.assertEqual(hs1['observedHitPulses'], [1, 2, 3, 4])
        self.assertEqual(hs1['missingObservedPulses'], [5])

    def test_legacy_output_omits_lifecycle_and_hit_summary(self):
        hits = [event('h1', 1000, 'damage', 10, 1, 101, amount=100)]
        loaded = make_loaded(hits, cast_ts=1000, end=20000, kill=True)
        rule = base_rule()
        evidence = analyzer.analyze(loaded, {'legacyOutput': True}, rule)
        r0 = evidence['rounds'][0]
        self.assertNotIn('lifecycle', r0)
        self.assertNotIn('hitSummary', r0['players']['1'])


class DazarGildedOfflineRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.samples = {s['id']: s for s in replay.read_json(paths.KINGS_REST_COHORT)}
        cls.spec = next(
            spec for spec in replay.read_json(replay.MECHANICS_PATH)['2143']
            if spec['key'] == 'gilded'
        )
        config = mechanics.read_config()
        _, cls.encounter = mechanics.encounter(config, 2143)
        cls.rule = replay.engine_rule(cls.spec, cls.encounter)

    def analyze_team(self, team_id):
        sample = self.samples[team_id]
        path = paths.resolve(sample['pulls']['2143'])
        if not (path / 'fights.json').is_file():
            self.skipTest(f'Cached raw pull missing: {path}')
        loaded = read_sample(path, sample, 2143)
        evidence = analyzer.analyze(loaded, self.encounter, self.rule)
        validator.verify_accounting(evidence, loaded[-1], self.rule)
        validator.verify_references(evidence, loaded[-1])
        return evidence

    def aid_for_spec(self, evidence, spec):
        return next(str(aid) for aid, info in evidence['party'].items() if info['spec'] == spec)

    def test_team04_gilded_regression(self):
        evidence = self.analyze_team('team-04')
        rogue_id = self.aid_for_spec(evidence, 'Subtlety')
        rounds = {r['round']: r for r in evidence['rounds']}

        # R1 and R4: 16 pulses with no spurious split under pulseToleranceMs=250
        for rnum in (1, 4):
            r = rounds[rnum]
            self.assertEqual(r['pulseCount'], 16)
            self.assertEqual(r['lifecycle']['observedPulses'], 16)
            self.assertEqual(r['lifecycle']['completeness'], 'complete')

        # R3: complete 16 pulses + Cloak of Shadows -> missingObservedPulses=[2..16]
        r3 = rounds[3]
        self.assertEqual(r3['pulseCount'], 16)
        self.assertEqual(r3['lifecycle']['completeness'], 'complete')
        r3_rogue = r3['players'][rogue_id]['hitSummary']
        self.assertEqual(r3_rogue['missingObservedPulses'], list(range(2, 17)))

        # R6: truncated_by_boss_kill, 1 before / 15 after, Cloak pulse 1 hitType=0, no missingObservedPulses
        r6 = rounds[6]
        lc6 = r6['lifecycle']
        self.assertEqual(lc6['completeness'], 'truncated_by_boss_kill')
        self.assertEqual(lc6['observedPulses'], 1)
        self.assertEqual(lc6['expectedPulses'], 16)
        self.assertEqual(lc6['expectedPulsesBeforeBossEnd'], 1)
        self.assertEqual(lc6['expectedPulsesAfterBossEnd'], 15)
        r6_rogue = r6['players'][rogue_id]['hitSummary']
        self.assertEqual(r6_rogue['totalHits'], 1)
        self.assertEqual(r6_rogue['positiveHits'], 0)
        self.assertEqual(r6_rogue['absorbedOnlyHits'], 0)
        self.assertEqual(len(r6_rogue['zeroUnabsorbedHits']), 1)
        self.assertEqual(r6_rogue['zeroUnabsorbedHits'][0]['pulse'], 1)
        self.assertEqual(r6_rogue['zeroUnabsorbedHits'][0]['hitType'], 0)
        self.assertEqual(r6_rogue['missingObservedPulses'], [])

    def test_team01_gilded_r6_regression(self):
        evidence = self.analyze_team('team-01')
        holy_id = self.aid_for_spec(evidence, 'Holy')
        rounds = {r['round']: r for r in evidence['rounds']}

        r6 = rounds[6]
        lc6 = r6['lifecycle']
        self.assertEqual(lc6['completeness'], 'truncated_by_boss_kill')
        self.assertEqual(lc6['observedPulses'], 3)
        self.assertEqual(lc6['expectedPulses'], 16)
        self.assertEqual(lc6['expectedPulsesBeforeBossEnd'], 3)
        self.assertEqual(lc6['expectedPulsesAfterBossEnd'], 13)
        r6_holy = r6['players'][holy_id]['hitSummary']
        self.assertEqual(r6_holy['missingObservedPulses'], [2, 3])


if __name__ == '__main__':
    unittest.main()
