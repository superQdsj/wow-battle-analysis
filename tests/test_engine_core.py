"""Phase 22 shared engine modules: skill configuration, Buff intervals, pull view, page reading, replay."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from battle_analysis import buffs, paths, replay, skills, validator
from battle_analysis.collector import EVIDENCE_ROOT, read_sample, read_window_pages
from battle_analysis.events import Pull, hit_batches, select

# Arbitrary IDs: the generic modules must work for any class, boss or spell.
AURA, OTHER, PLAYER, HEALER, BOSS, SPELL = 990001, 990002, 11, 12, 50, 990003


def ev(timestamp, kind, ability=AURA, source=HEALER, target=PLAYER, **fields):
    return {'timestamp': timestamp, 'type': kind, 'sourceID': source, 'targetID': target,
            'abilityGameID': ability, 'ref': f'buffs-01.json#{EVIDENCE_ROOT}/events/data/{timestamp}', **fields}


def hit(timestamp, buff_ids=(), **fields):
    return {'timestamp': timestamp, 'type': 'damage', 'sourceID': BOSS, 'targetID': PLAYER,
            'abilityGameID': SPELL, 'buffs': ''.join(f'{aid}.' for aid in buff_ids), **fields}


def cohort_pull(team, boss):
    sample = next(row for row in json.loads(paths.KINGS_REST_COHORT.read_bytes()) if row['id'] == team)
    directory = paths.resolve(sample['pulls'][str(boss)])
    if not (directory / 'fights.json').is_file():
        raise unittest.SkipTest(f'Requires the cached {team}/{boss} pull')
    return sample, read_sample(directory, sample, boss)


class SkillConfigTests(unittest.TestCase):
    def test_base_tables_are_read_only(self):
        with self.assertRaises(TypeError):
            skills.AURAS[AURA] = ('x', 'y')
        with self.assertRaises(TypeError):
            skills.BASE.cast_to_aura[AURA] = AURA
        with self.assertRaises(AttributeError):
            skills.SUPPORT.add(AURA)
        with self.assertRaises(Exception):
            skills.BASE.auras = {}

    def test_extend_returns_a_new_config(self):
        extended = skills.BASE.extend(auras={AURA: ('测试', '个人减伤')}, cast_to_aura={SPELL: AURA}, support={OTHER})
        self.assertIn(AURA, extended.auras)
        self.assertIn(OTHER, extended.watched_auras)
        self.assertNotIn(AURA, skills.BASE.auras)
        self.assertNotIn(SPELL, skills.BASE.cast_to_aura)
        self.assertNotIn(OTHER, skills.BASE.support)
        self.assertEqual(list(extended.auras)[:len(skills.BASE.auras)], list(skills.BASE.auras))

    def test_dungeon_additions_come_from_knowledge(self):
        settings = replay.load_settings()
        config = replay.skill_config(settings)
        additions = settings['attributionAdditions']
        for aid, (label, role) in additions['auras'].items():
            self.assertEqual(config.auras[int(aid)], (label, role))
            self.assertNotIn(int(aid), skills.BASE.auras)
        self.assertEqual(config.recovery.keys() - skills.BASE.recovery.keys(),
                         {int(aid) for aid in additions['recovery']})

    def test_cast_link_policy_extend_from_json_and_linking(self):
        from battle_analysis import analyzer
        from collections import defaultdict

        extended = skills.BASE.extend(cast_to_aura={SPELL: AURA, OTHER: OTHER},
                                      cast_link_ms={AURA: 1500}, any_source_auras={OTHER})
        self.assertEqual(extended.cast_link_ms[AURA], 1500)
        self.assertIn(OTHER, extended.any_source_auras)
        self.assertNotIn(AURA, skills.BASE.cast_link_ms)
        self.assertNotIn(OTHER, skills.BASE.any_source_auras)

        from_json = skills.SkillConfig.from_json(
            skills.BASE, {'castToAura': {str(SPELL): AURA, str(OTHER): OTHER},
                          'castLinkMs': {str(AURA): 1500}, 'anySourceAuras': [OTHER]})
        self.assertEqual(from_json.cast_link_ms[AURA], 1500)
        self.assertIn(OTHER, from_json.any_source_auras)

        cast_slow = {'timestamp': 1000, 'sourceID': HEALER, 'abilityGameID': SPELL, 'ref': 'c1'}
        cast_env = {'timestamp': 2000, 'sourceID': HEALER, 'abilityGameID': OTHER, 'ref': 'c2'}
        by_source = defaultdict(list, {HEALER: [cast_slow, cast_env]})
        interval_slow = {'abilityID': AURA, 'sourceID': HEALER, 'start': 2200}  # 1200 ms after cast (> default 500)
        interval_env = {'abilityID': OTHER, 'sourceID': -1, 'start': 2100}      # environment source (-1)

        self.assertIsNone(analyzer.link_cast_to_interval(interval_slow, by_source, from_json.cast_to_aura))
        self.assertEqual(analyzer.link_cast_to_interval(interval_slow, by_source, from_json.cast_to_aura,
                                                        policy=from_json), cast_slow)
        self.assertIsNone(analyzer.link_cast_to_interval(interval_env, by_source, from_json.cast_to_aura))
        self.assertEqual(analyzer.link_cast_to_interval(interval_env, by_source, from_json.cast_to_aura,
                                                        policy=from_json), cast_env)


class SchoolLimitTests(unittest.TestCase):
    PHYSICAL, FIRE, TRANSFER = 1, 4, 990010

    def config(self):
        return skills.BASE.extend(auras={AURA: ('测试', '物理免疫')}, school_limits={AURA: self.PHYSICAL},
                                  inherited_school_abilities={self.TRANSFER})

    def test_mismatch_rules(self):
        config = self.config()
        schools = {SPELL: self.FIRE, OTHER: self.PHYSICAL | self.FIRE, self.TRANSFER: 2}
        self.assertTrue(config.school_mismatch(AURA, SPELL, schools))
        self.assertFalse(config.school_mismatch(AURA, OTHER, schools))          # shares the physical bit
        self.assertFalse(config.school_mismatch(AURA, self.TRANSFER, schools))  # school inherited from the source
        self.assertFalse(config.school_mismatch(AURA, 990099, schools))         # school unknown
        self.assertFalse(config.school_mismatch(OTHER, SPELL, schools))         # aura not school-limited
        self.assertFalse(skills.BASE.school_mismatch(AURA, SPELL, schools))

    def test_blessing_of_protection_on_magic_hits_is_not_coverage(self):
        """team-02 Golden Serpent: BoP at 6.42 s covers physical Heavy Slams, not Gust or Spit Gold (ISS-005)."""
        sample, loaded = cohort_pull('team-02', 2139)
        from battle_analysis import analyzer, mechanics
        _, encounter = mechanics.encounter(mechanics.read_config(), 2139)
        config = replay.skill_config(replay.load_settings())
        view = Pull(loaded)
        for key in ('gust', 'spit'):
            spec = next(spec for spec in replay.load_catalog()[2139] if spec['key'] == key)
            evidence = analyzer.analyze(loaded, encounter, replay.engine_rule(spec, encounter), skill_config=config)
            first = evidence['rounds'][0]['players']
            target = next(pid for pid, player in first.items()
                          if any(row['abilityID'] == 1022 for row in player.get('schoolMismatch', [])))
            self.assertFalse(any(row['abilityID'] == 1022 for row in first[target]['incoming']))
            mismatch = next(row for row in first[target]['schoolMismatch'] if row['abilityID'] == 1022)
            self.assertTrue(all(not hit['hitSchool'] & 1 for hit in mismatch['hits']))
            validator.verify_references(mismatch, view.streams)
        with TemporaryDirectory() as name:
            guardian = [spec for spec in replay.load_catalog()[2139] if spec['key'] == 'guardian']
            _, allocation, _ = replay.replay_boss(loaded, encounter, guardian, Path(name),
                                                  settings=replay.load_settings(), config=config)
        bop = next(row for row in allocation['casts'] if row['skillID'] == 1022)
        self.assertEqual({link['mechanic'] for link in bop['links']}, {'guardian'})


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
        self.assertTrue(buffs.snapshot_after_removal(known, hit(503, [AURA]), 5))
        self.assertFalse(buffs.snapshot_after_removal(known, hit(503), 5))
        self.assertFalse(buffs.snapshot_after_removal(known, hit(510, [AURA]), 5))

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
        rows = view.party_buffs()
        intervals = buffs.buff_intervals(rows, skills.BASE.stack_auras)
        validator.verify_references(intervals, view.streams)
        counted = sum(len(interval['events']) for interval in intervals)
        kept = [row for row in rows if row['type'] in buffs.AURA_EVENTS
                or (row['type'] in buffs.STACK_EVENTS and row['abilityGameID'] in skills.BASE.stack_auras)]
        self.assertEqual(counted, len(kept))
        states = {(state['start'], state['end']) for state in map(buffs.boundaries, intervals)}
        # Real logs contain every boundary state: prepull auras and auras alive at the kill.
        self.assertIn((buffs.ACTIVE_BEFORE_OBSERVATION, buffs.REMOVED), states)
        self.assertIn((buffs.APPLIED, buffs.NO_REMOVAL_OBSERVED), states)
        for interval in intervals:
            if interval['start'] is not None and interval['end'] is not None:
                self.assertLessEqual(interval['start'], interval['end'])


class BoundaryOutputTests(unittest.TestCase):
    def test_engine_coverage_states_its_boundaries(self):
        sample, loaded = cohort_pull('team-01', 2143)
        from battle_analysis import analyzer, mechanics
        _, encounter = mechanics.encounter(mechanics.read_config(), 2143)
        spec = next(spec for spec in replay.load_catalog()[2143] if spec['key'] == 'gilded')
        evidence = analyzer.analyze(loaded, encounter, replay.engine_rule(spec, encounter))
        seen = set()
        for round_data in evidence['rounds']:
            for player in round_data['players'].values():
                for entry in player['incoming'] + player['uncertainAuras']:
                    boundary = entry['boundary']
                    seen.add((boundary['start'], boundary['end']))
                    if 'start' in entry:
                        self.assertEqual(entry['start'] is None, boundary['start'] == buffs.ACTIVE_BEFORE_OBSERVATION)
                        self.assertEqual(entry['end'] is None, boundary['end'] == buffs.NO_REMOVAL_OBSERVED)
        self.assertIn((buffs.APPLIED, buffs.REMOVED), seen)
        self.assertGreater(len(seen), 1)

    def test_legacy_output_has_no_boundary(self):
        sample = json.loads(paths.GOLDEN_SERPENT_COHORT.read_bytes())[0]
        directory = paths.resolve(sample['raw'])
        if not (directory / 'fights.json').is_file():
            self.skipTest('Requires the Phase 9 cohort cache')
        from battle_analysis import analyzer, mechanics
        _, encounter = mechanics.encounter(mechanics.read_config(), 2139)
        evidence = analyzer.analyze(read_sample(directory, sample, 2139), encounter,
                                    mechanics.select_mechanic(encounter, 'Serpentine Gust'))
        entries = [entry for r in evidence['rounds'] for p in r['players'].values() for entry in p['incoming']]
        self.assertTrue(entries)
        self.assertTrue(all('boundary' not in entry for entry in entries))


class BarrelResponseTests(unittest.TestCase):
    def test_zero_hit_barrel_rounds_keep_drop_threat_casts(self):
        """ISS-003: the response module records Vanish/Shadowmeld in zero-hit Barrel Through windows."""
        from battle_analysis import analyzer, mechanics
        _, encounter = mechanics.encounter(mechanics.read_config(), 2140)
        spec = next(spec for spec in replay.load_catalog()[2140] if spec['key'] == 'barrel')
        rule = replay.engine_rule(spec, encounter)
        expected = {('team-01', 7): 58984, ('team-02', 8): 1856}
        for team in ('team-01', 'team-02'):
            _, loaded = cohort_pull(team, 2140)
            evidence = analyzer.analyze(loaded, encounter, rule)
            for round_data in evidence['rounds']:
                spells = {row['playerCast']['abilityGameID'] for row in round_data['responseAnalysis']['candidates']}
                if (team, round_data['round']) in expected:
                    self.assertEqual(round_data['pulseCount'], 0)
                    self.assertIn(expected[team, round_data['round']], spells)
                elif round_data['pulseCount']:
                    self.assertFalse(spells & {1856, 58984})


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
        boss = {actor['id'] for actor in pull['enemyNPCs']}
        hits = select(streams['damage-taken'], 'damage', boss, {1311988}, view.party)
        self.assertTrue(hits)
        batches = hit_batches(hits, 80)
        self.assertEqual(sum(map(len, batches)), len(hits))
        for batch in batches:
            self.assertLessEqual(batch[-1]['timestamp'] - batch[0]['timestamp'], 80)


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
        directory = paths.supplementary_cache() / 'plus24-between-2140-2143'
        if not directory.is_dir():
            self.skipTest('Requires the Council → Dazar transition cache')
        _, council = read_sample(paths.resolve(sample['pulls']['2140']), sample, 2140)[1:3]
        meta, fight, dazar = loaded[:3]
        events, revision = read_window_pages(directory, 'casts-friendlies', fight['id'],
                                             council['endTime'], dazar['startTime'], revision=meta['revision'])
        self.assertTrue(events)
        self.assertEqual(revision, meta['revision'])
        self.assertTrue(all(council['endTime'] <= event['timestamp'] <= dazar['startTime'] for event in events))


class ReplayTests(unittest.TestCase):
    def test_replay_uses_explicit_config_and_leaves_skills_untouched(self):
        sample, loaded = cohort_pull('team-04', 2143)
        before = (dict(skills.BASE.auras), dict(skills.BASE.cast_to_aura), dict(skills.BASE.recovery))
        settings = replay.load_settings()
        config = replay.skill_config(settings)
        from battle_analysis import mechanics
        _, encounter = mechanics.encounter(mechanics.read_config(), 2143)
        specs = [spec for spec in replay.load_catalog()[2143] if spec['key'] == 'gilded']
        with TemporaryDirectory() as name:
            results, allocation, issues = replay.replay_boss(loaded, encounter, specs, Path(name),
                                                            settings=settings, config=config)
            self.assertTrue((Path(name) / 'allocation.json').is_file())
            self.assertTrue((Path(name) / 'gilded' / 'evidence.json').is_file())
        self.assertEqual(before, (dict(skills.BASE.auras), dict(skills.BASE.cast_to_aura), dict(skills.BASE.recovery)))
        # The reviewed Blessing of Protection addition is visible only through this config.
        self.assertTrue(any(row['skillID'] == 1022 for row in allocation['casts']))
        self.assertIn('association', issues)
        _, evidence = results[0]
        self.assertTrue(all(round_data['lifecycle']['completeness'] for round_data in evidence['rounds']))


class Phase23CleanupTests(unittest.TestCase):
    def test_covers_damage_applies_death_strip_grace_only_to_lethal_with_snapshot(self):
        from battle_analysis.events import is_lethal_damage

        known, = buffs.buff_intervals([ev(100, 'applybuff'), ev(500, 'removebuff')])
        lethal_hit = hit(501, [AURA], amount=600000, overkill=30000, hitPoints=0, maxHitPoints=900000, resourceActor=2)
        non_lethal_hit = hit(501, [AURA], amount=100000, overkill=0, hitPoints=500000, maxHitPoints=900000, resourceActor=2)
        lethal_no_snap = hit(501, (), amount=600000, overkill=30000, hitPoints=0, maxHitPoints=900000, resourceActor=2)

        self.assertTrue(is_lethal_damage(lethal_hit))
        self.assertFalse(is_lethal_damage(non_lethal_hit))
        self.assertEqual(buffs.covers_damage(known, lethal_hit, lethal=True), buffs.DEATH_STRIP_EVIDENCE)
        self.assertEqual(buffs.covers_damage(known, non_lethal_hit, lethal=False), buffs.OUTSIDE)
        self.assertEqual(buffs.covers_damage(known, lethal_no_snap, lethal=True), buffs.OUTSIDE)

    def test_iss001_analyzer_and_survival_agree_on_team01_quaking_leap_death(self):
        from battle_analysis import analyzer, mechanics

        _, loaded = cohort_pull('team-01', 2143)
        _, encounter = mechanics.encounter(mechanics.read_config(), 2143)
        spec = next(spec for spec in replay.load_catalog()[2143] if spec['key'] == 'quake')
        config = replay.skill_config(replay.load_settings())
        evidence = analyzer.analyze(loaded, encounter, replay.engine_rule(spec, encounter), skill_config=config)
        rogue_id = str(next(aid for aid, info in evidence['party'].items() if info['spec'] == 'Subtlety'))
        incoming = {row['abilityID']: row['hitCoverage'] for row in evidence['rounds'][0]['players'][rogue_id]['incoming']}
        self.assertEqual(incoming[1966][0]['evidence'], buffs.DEATH_STRIP_EVIDENCE)
        self.assertEqual(incoming[157128][0]['evidence'], buffs.DEATH_STRIP_EVIDENCE)

    def test_iss007_unhit_player_recovery_suppressed_in_matrix_and_rules_marked(self):
        from battle_analysis import analyzer, mechanics

        _, loaded = cohort_pull('team-01', 2140)
        _, encounter = mechanics.encounter(mechanics.read_config(), 2140)
        spec = next(spec for spec in replay.load_catalog()[2140] if spec['key'] == 'sever')
        config = replay.skill_config(replay.load_settings())
        evidence = analyzer.analyze(loaded, encounter, replay.engine_rule(spec, encounter), skill_config=config)
        self.assertEqual(evidence['rules']['healWindowMs'], [-10000, 5000])
        self.assertIn('overlapping_across_mechanics', evidence['rules']['healWindowPolicy'])
        names = {row['gameID']: row['name'] for row in loaded[3]['abilities']}
        rendered = analyzer.matrix(evidence, names, spec['name'], config)
        table_lines = [line for line in rendered.splitlines() if line.startswith('|')]
        self.assertTrue(all('自然守护者' not in line for line in table_lines))
        self.assertIn('不能防止单发秒杀', rendered)

    def test_iss010_evasion_knowledge_synced_with_provenance_boundary(self):
        settings = replay.load_settings()
        self.assertNotEqual(skills.BASE.auras[5277][1], '仅时间重叠')
        note = settings['verifiedSkillNotes']['5277']
        self.assertIn('20.0%', note['observedMitigation'])
        self.assertIn('CombatantInfo', note['unconfirmedProvenance'])

    def test_iss012_percent_dr_absorbs_classified_and_labeled(self):
        from battle_analysis import analyzer, mechanics

        self.assertEqual(skills.absorb_kind(386208), 'percent_damage_reduction')
        self.assertEqual(skills.absorb_kind(206967), 'percent_damage_reduction')
        self.assertEqual(skills.absorb_kind(1309497), 'deferred_damage')
        self.assertEqual(skills.absorb_kind(48707), 'shield_absorb')

        _, loaded = cohort_pull('team-01', 2140)
        _, encounter = mechanics.encounter(mechanics.read_config(), 2140)
        spec = next(spec for spec in replay.load_catalog()[2140] if spec['key'] == 'sever')
        config = replay.skill_config(replay.load_settings())
        evidence = analyzer.analyze(loaded, encounter, replay.engine_rule(spec, encounter), skill_config=config)
        names = {row['gameID']: row['name'] for row in loaded[3]['abilities']}
        rendered = analyzer.matrix(evidence, names, spec['name'], config)
        self.assertIn('百分比减伤(日志记为吸收)', rendered)
        self.assertNotIn('Defensive Stance 实吸', rendered)
        absorbs = [row for r in evidence['rounds'] for p in r['players'].values() for row in p['absorbs']]
        self.assertTrue(any(row['event']['abilityGameID'] == 386208 and row['absorbKind'] == 'percent_damage_reduction'
                            for row in absorbs))


if __name__ == '__main__':
    unittest.main()
