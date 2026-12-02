import unittest

from battle_analysis import analyzer, paths, validator
from tests.fixtures import KR_PLUS24_SAMPLES, kr_pull_dir, load_kr_pull, read_json, rule_drain

EXPERIMENT = paths.experiments_data() / 'drain-fluids/candidates.json'


def event(ref, timestamp, kind, source, target, ability, **fields):
    return {'ref': ref, 'timestamp': timestamp, 'type': kind, 'sourceID': source,
            'targetID': target, 'abilityGameID': ability, **fields}


class ResponseTests(unittest.TestCase):
    def make_waves(self, hits, *, target=-1, end=10000, kill=True, has_begin=True,
                   begin_at=1000, next_begin=None, lookback=None, early_casts=()):
        begin = event('begin', begin_at, 'begincast', 10, target, 101)
        boss_cast = event('boss-cast', 3000, 'cast', 10, target, 101)
        streams = {
            'casts-enemies': [begin, boss_cast] if has_begin else [boss_cast],
            'casts-friendlies': [event('unwatched', 3100, 'cast', 1, -1, 103),
                                 event('response', 3400, 'cast', 1, -1, 102),
                                 event('pet', 3410, 'cast', 3, -1, 102)],
            'damage-taken': hits,
            'healing': [event('heal', 3500, 'heal', 2, 1, 104, amount=40, overheal=2,
                              hitPoints=70, maxHitPoints=100, resourceActor=2)],
            'buffs': [],
        }
        streams['casts-friendlies'][:0] = [event(f'cast-{t}', t, 'cast', 1, -1, 102) for t in early_casts]
        if next_begin is not None:
            streams['casts-enemies'].extend([
                event('next-begin', next_begin, 'begincast', 10, -1, 101),
                event('next-cast', 5300, 'cast', 10, -1, 101),
            ])
            streams['casts-enemies'].sort(key=lambda row: row['timestamp'])
        fight = {'id': 5, 'friendlyPlayers': [1, 2], 'friendlySpecs': ['A', 'B'], 'endTime': 20000}
        pull = {'startTime': 0, 'endTime': end, 'kill': kill, 'enemyNPCs': [{'id': 10, 'gameID': 999}]}
        master = {'actors': [{'id': actor, 'name': f'actor {actor}'} for actor in (1, 2, 10)],
                  'abilities': [], 'logVersion': 17, 'gameVersion': 1}
        rule = {
            'name': 'fixture mechanic', 'sourceNpcGameIds': [999], 'castSpellIds': [101],
            'damageSpellIds': [101], 'matchWindowMs': [-50, 6900], 'pulseToleranceMs': 80,
            'absorbMatchMs': 80, 'targetPolicy': 'group',
            'responseAnalysis': {'castSpellIds': [102], 'expectedDamageOffsetsMs': [0, 2000, 4000, 6000]},
        }
        if lookback is not None:
            rule['responseAnalysis']['preCastLookbackMs'] = lookback
        loaded = ({'code': 'fixture'}, fight, pull, master, streams)
        rule = analyzer.validate_rule(rule)
        evidence = analyzer.analyze(loaded, {}, rule)
        validator.verify_accounting(evidence, streams, rule)
        validator.verify_references(evidence, streams)
        return evidence['rounds']

    def make_evidence(self, hits, **kwargs):
        wave = self.make_waves(hits, **kwargs)[0]
        response = wave['responseAnalysis']
        self.assertEqual([row['playerCast']['ref'] for row in response['candidates']], ['response'])
        self.assertEqual(wave['players']['1']['incoming'], [])
        return response, response['candidates'][0]

    def hit(self, timestamp, target=1, *, ability=101, amount=30):
        return event(f'hit-{timestamp}-{ability}', timestamp, 'damage', 10, target, ability,
                     amount=amount, hitPoints=30, maxHitPoints=100, resourceActor=2)

    def test_cast_before_first_damage(self):
        _, row = self.make_evidence([self.hit(5000)])
        self.assertEqual(row['classification'], 'cast_before_first_damage')
        self.assertEqual(row['damageCounts'], {'before': 0, 'sameTimestamp': 0, 'after': 1})

    def test_no_damage_still_keeps_candidate_and_explicit_target(self):
        for target in (1, -1):
            with self.subTest(target=target):
                response, row = self.make_evidence([], target=target)
                self.assertEqual(response['damageRefs'], [])
                self.assertEqual(row['damageCounts'], {'before': 0, 'sameTimestamp': 0, 'after': 0})
                self.assertEqual(row['classification'], 'window_only_relationship_unproven')
                self.assertEqual(row['targetEvidence'], 'boss_cast_target' if target == 1 else 'none')
                self.assertEqual(row['bossCastTargetRefs'], ['begin', 'boss-cast'] if target == 1 else [])
                self.assertEqual(row['healthAndHealing']['firstAfter'][0]['hitPoints'], 70)

    def test_unrelated_player_remains_window_only(self):
        response, row = self.make_evidence([self.hit(3000, target=2)], target=2)
        self.assertEqual(response['bossCastTargetIDs'], [2])
        self.assertEqual(row['targetEvidence'], 'none')
        self.assertEqual(row['otherDamageTargetIDs'], [2])
        self.assertEqual(row['playerDamageRefs'], [])
        self.assertEqual(row['classification'], 'window_only_relationship_unproven')

    def test_later_damage_and_same_timestamp_are_separate(self):
        _, row = self.make_evidence([self.hit(t) for t in (3000, 3400, 5000)])
        self.assertEqual(row['classification'], 'damage_after_cast')
        self.assertEqual(row['damageCounts'], {'before': 1, 'sameTimestamp': 1, 'after': 1})

    def test_same_timestamp_alone_keeps_order_unknown(self):
        _, row = self.make_evidence([self.hit(3400)])
        self.assertEqual(row['classification'], 'same_timestamp_order_unknown')

    def test_truncation_and_hp_context_keep_other_damage_out_of_counts(self):
        hits = [self.hit(3000), self.hit(3450, ability=9999)]
        response, row = self.make_evidence(hits, end=3635)
        self.assertTrue(response['singleTickTruncatedByBossDeath'])
        self.assertEqual(response['expectedDamageOffsetsAfterBossEndMs'], [2000, 4000, 6000])
        self.assertEqual(response['endReportMs'], 3635)
        self.assertEqual(row['damageCounts'], {'before': 1, 'sameTimestamp': 0, 'after': 0})
        self.assertEqual(row['healthAndHealing']['firstAfter'][0]['abilityID'], 9999)
        self.assertEqual(row['healthAndHealing']['healingEvents'][0]['eventRef'], 'heal')
        self.assertFalse(self.make_evidence(hits, end=3635, kill=False)[0]['singleTickTruncatedByBossDeath'])
        self.assertFalse(self.make_evidence(hits)[0]['singleTickTruncatedByBossDeath'])

    def test_missing_begincast_falls_back_to_completion_window(self):
        response, _ = self.make_evidence([], has_begin=False)
        self.assertIsNone(response['bossBeginCastRef'])
        self.assertEqual(response['startReportMs'], 2950)

    def test_overlapping_windows_preserve_ambiguous_round(self):
        _, row = self.make_evidence([], next_begin=3300)
        self.assertEqual(row['otherOverlappingRounds'], [2])

    def test_lookback_boundary_is_inclusive_and_damage_assignment_is_independent(self):
        hits = [self.hit(2000), self.hit(3000)]
        timestamps = (499, 500, 2499, 2500)
        original, = self.make_waves(hits, begin_at=2500, early_casts=timestamps)
        extended, = self.make_waves(hits, begin_at=2500, early_casts=timestamps, lookback=2000)
        response = extended['responseAnalysis']
        self.assertEqual(response['startReportMs'], 2500)
        self.assertEqual(response['candidateStartReportMs'], 500)
        self.assertEqual([row['msFromBossBeginCast'] for row in response['candidates']], [-2000, -1, 0, 900])
        self.assertEqual(response['damageRefs'], ['hit-3000-101'])
        self.assertEqual({key:value for key,value in extended.items() if key != 'responseAnalysis'},
                         {key:value for key,value in original.items() if key != 'responseAnalysis'})

    def test_lookback_clips_to_pull_start_and_requires_begincast(self):
        early_casts = (-1, 0)
        clipped, = self.make_waves([], early_casts=early_casts, lookback=2000)
        response = clipped['responseAnalysis']
        self.assertEqual(response['candidateStartReportMs'], 0)
        self.assertEqual([row['playerCast']['ref'] for row in response['candidates']], ['cast-0', 'response'])
        fallback, _ = self.make_evidence([], has_begin=False, early_casts=early_casts, lookback=2000)
        self.assertEqual(fallback['candidateStartReportMs'], 2950)

    def test_lookback_overlap_keeps_existing_round_only(self):
        waves = self.make_waves([], next_begin=3300, early_casts=(2500,), lookback=2000)
        matches = [(wave['round'], row['otherOverlappingRounds']) for wave in waves
                   for row in wave['responseAnalysis']['candidates'] if row['playerCast']['ref'] == 'cast-2500']
        self.assertEqual(matches, [(1, [2])])

    def test_overlapping_lookbacks_keep_nearest_upcoming_round_only(self):
        waves = self.make_waves([], begin_at=2000, next_begin=3300, early_casts=(1500,), lookback=2000)
        matches = [(wave['round'], row['otherOverlappingRounds']) for wave in waves
                   for row in wave['responseAnalysis']['candidates'] if row['playerCast']['ref'] == 'cast-1500']
        self.assertEqual(matches, [(1, [2])])

    def test_invalid_lookback_is_rejected(self):
        for value in (-1, 0.5, True):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, 'Invalid response settings'):
                self.make_waves([], lookback=value)


class CachedResponseTests(unittest.TestCase):
    def test_experiment_parity_with_analyzer_output(self):
        if not EXPERIMENT.is_file() or not all(
            (kr_pull_dir(sample, 2142) / 'fights.json').is_file() for sample in KR_PLUS24_SAMPLES
        ):
            self.skipTest('Requires the five offline caches and the independent experiment artifact')
        original = read_json(EXPERIMENT)
        encounter = {'title': 'Mchimba the Embalmer'}
        rule = rule_drain()
        self.assertEqual(rule['damageSpellIds'], [267618])
        rounds = candidates = damage_count = 0
        clipped = []
        for sample, old in zip(KR_PLUS24_SAMPLES, original['teams'], strict=True):
            with self.subTest(team=sample['id']):
                self.assertEqual(sample['id'], old['team'])
                _, loaded = load_kr_pull(sample['id'], 2142)
                evidence = analyzer.analyze(loaded, encounter, rule)
                validator.verify_accounting(evidence, loaded[-1], rule)
                validator.verify_references(evidence, loaded[-1])

                disabled = {key: value for key, value in rule.items() if key != 'responseAnalysis'}
                if 'expectedDamageOffsetsMs' in rule.get('responseAnalysis', {}):
                    disabled['expectedDamageOffsetsMs'] = rule['responseAnalysis']['expectedDamageOffsetsMs']
                stripped = analyzer.analyze(loaded, encounter, rule)
                stripped['mechanic'] = disabled
                for wave in stripped['rounds']:
                    wave.pop('responseAnalysis')
                self.assertEqual(stripped, analyzer.analyze(loaded, encounter, disabled))

                for expected, wave in zip(old['windows'], evidence['rounds'], strict=True):
                    actual = wave['responseAnalysis']
                    rounds += 1
                    candidates += len(actual['candidates'])
                    damage_count += sum(len(pulse['hits']) for pulse in wave['pulses'])
                    self.assertEqual(actual['bossBeginCastRef'], expected['beginCast']['ref'])
                    self.assertEqual(actual['bossCastRef'], expected['cast']['ref'])
                    for key in ('startReportMs', 'endReportMs', 'truncatedByBossEndMs'):
                        self.assertEqual(actual[key], expected[key])
                    self.assertEqual(actual['damageRefs'], [hit['ref'] for hit in expected['damageEvents']])
                    if actual['singleTickTruncatedByBossDeath']:
                        clipped.append((sample['id'], wave['round'], actual['expectedDamageOffsetsAfterBossEndMs']))
                    for old_cast, new_cast in zip(expected['candidates'], actual['candidates'], strict=True):
                        for key in ('player', 'playerCast', 'msFromBossStart', 'msToBossEnd',
                                    'msToDungeonFightEnd', 'nearBossEnd', 'bossCastTargetRefs',
                                    'damageCounts', 'classification', 'healthAndHealing'):
                            self.assertEqual(new_cast[key], old_cast[key])
                        self.assertEqual(new_cast['msFromMechanicCompletion'], old_cast['msFromDrainCompletion'])
                        self.assertEqual(new_cast['playerDamageRefs'], old_cast['playerDrainEventRefs'])
                        self.assertEqual(new_cast['otherDamageTargetIDs'], old_cast['otherDrainTargetIDs'])
                        self.assertEqual((new_cast['targetEvidence'], old_cast['targetEvidence']),
                                         ('damage_event', '267618_damage_event'))
        self.assertEqual((rounds, candidates, damage_count), (37, 12, 109))
        self.assertEqual(clipped, [('team-03', 8, [2000, 4000, 6000])])


if __name__ == '__main__':
    unittest.main()
