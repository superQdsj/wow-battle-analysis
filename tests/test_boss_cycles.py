import json
import unittest
from collections import Counter
from copy import deepcopy
from tempfile import TemporaryDirectory

from battle_analysis import boss_cycles, boss_discovery, boss_timeline, paths
from battle_analysis.events import Pull
from battle_analysis.pipeline import write_json

EVENT_ROOT = '/data/reportData/report/events/data/'


def _sequence(pull_id, keys, offsets, duration=None, kill=True):
    indices = Counter()
    casts = []
    for index, (key, stamp) in enumerate(zip(keys, offsets, strict=True)):
        indices[key] += 1
        casts.append({
            'canonicalKey': key, 'canonicalName': key.upper(), 'sourceClass': 'boss', 'scheduled': True,
            'offsetMs': stamp, 'occurrenceIndex': indices[key], 'ref': f'{pull_id}/casts-enemies-01.json#{EVENT_ROOT}{index}',
        })
    return {
        'pullId': pull_id, 'kill': kill, 'occurrences': casts,
        'durationMs': duration if duration is not None else offsets[-1] + 1000,
    }


def _event(timestamp, kind, source, spell, target=1, **extra):
    return {'timestamp': timestamp, 'type': kind, 'sourceID': source, 'targetID': target,
            'abilityGameID': spell, 'fight': 3, **extra}


def _synthetic_pull(streams, *, enemy_ids=(2, 3, 4), bosses=(), game_ids=None):
    names = {1: 'Friendly', 2: 'Ancient Hydra', 3: 'Distracting Trash', 4: 'Summoned Drake',
             5: 'Unrelated NPC in master data', 6: 'Second Councilor', 7: 'Target-only Totem', -1: 'Environment'}
    game_ids = {**{actor: max(10 * actor, 0) for actor in names}, **(game_ids or {})}
    actors = [{'id': actor, 'gameID': game_ids[actor], 'name': name,
               'type': 'Player' if actor == 1 else 'NPC', 'subType': 'Boss' if actor in bosses else None}
              for actor, name in names.items()]
    abilities = [{'gameID': spell, 'name': name, 'type': '4'} for spell, name in {
        1: 'Melee', 10: 'Rend', 11: 'Rend', 12: 'Rend', 13: 'Meteor', 14: 'Mend',
        15: 'Kick', 16: 'Summon Drake', 17: 'Ground Fire', 145629: 'Anti-Magic Zone',
    }.items()]
    pull = {'id': 9, 'name': 'Encounter NPC Group', 'startTime': 1000, 'endTime': 100000, 'kill': True,
            'enemyNPCs': [{'id': actor, 'gameID': game_ids[actor], 'minimumInstanceID': 1, 'maximumInstanceID': 1}
                          for actor in enemy_ids]}
    fight = {'id': 3, 'startTime': 0, 'endTime': 150000, 'friendlyPlayers': [1],
             'friendlySpecs': ['Test'], 'dungeonPulls': [pull]}
    metadata = {'code': 'synthetic', 'fights': [fight]}
    normalized = {stream: [{**event, 'ref': f'{stream}-01.json#{EVENT_ROOT}{index}'}
                           for index, event in enumerate(events)] for stream, events in streams.items()}
    return Pull((metadata, fight, pull, {'actors': actors, 'abilities': abilities}, normalized))


class CycleTests(unittest.TestCase):
    def test_repeating_sequence_and_kill_truncation(self):
        timelines = [
            _sequence('full', 'abcabcabc', [1000, 4000, 8000, 21000, 24000, 28000, 41000, 44000, 48000]),
            _sequence('short', 'abcabcab', [1100, 4100, 8100, 21100, 24100, 28100, 41100, 44100], 46000),
            _sequence('wipe', 'abcabca', [900, 3900, 7900, 20900, 23900, 27900, 40900], 43000, kill=False),
        ]
        result = boss_cycles.analyze(timelines)
        cycle = result['detectedCycle']
        self.assertEqual(cycle['pattern'], ['a', 'b', 'c'])
        self.assertEqual(cycle['periodMs']['median'], 20000)
        self.assertEqual(cycle['matchRate'], 1)
        self.assertEqual(cycle['pullsMatched'], 3)
        self.assertEqual([instance['cycles'][-1]['status'] for instance in result['cycleInstances']],
                         ['complete', 'kill_truncated', 'pull_truncated'])
        last = result['alignedTimeline'][-1]
        self.assertEqual((last['cycleIndex'], last['slotIndex'], last['observedPulls'], last['activePullsAtThatTime']),
                         (3, 2, 1, 1))
        self.assertEqual(last['observations'][0]['ref'], timelines[0]['occurrences'][-1]['ref'])

    def test_opening_prefix_and_steady_cycle(self):
        timelines = [
            _sequence('first', 'xabcabcabc', [1000, 7000, 9000, 12000, 27000, 29000, 32000, 47000, 49000, 52000]),
            _sequence('second', 'xabcabcab', [900, 6900, 8900, 11900, 26900, 28900, 31900, 46900, 48900]),
        ]
        result = boss_cycles.analyze(timelines)
        cycle = result['detectedCycle']
        self.assertEqual((cycle['pattern'], cycle['openingPrefixCasts']), (['a', 'b', 'c'], 1))
        self.assertEqual(cycle['periodMs']['median'], 20000)
        self.assertEqual(result['cycleInstances'][0]['opening'][0]['canonicalKey'], 'x')
        self.assertEqual(result['alignedTimeline'][0]['alignment'], 'opening')
        self.assertEqual(result['alignedTimeline'][0]['observedPulls'], 2)

    def test_identical_tokens_with_irregular_timing_use_occurrence_alignment(self):
        result = boss_cycles.analyze([_sequence('one', 'abab', [1000, 2000, 11000, 32000])])
        self.assertIsNone(result['detectedCycle'])
        self.assertEqual([row['alignment'] for row in result['alignedTimeline']], ['ability'] * 4)
        self.assertEqual(result['abilityIntervals'][0]['intervalMs']['median'], 10000)

    def test_conditional_cast_remains_visible_and_quantifies_drift(self):
        ordinary = _sequence('ordinary', 'ababab', [1000, 15000, 66000, 80000, 131000, 145000])
        delayed = _sequence('delayed', 'ababab', [1000, 15000, 70000, 84000, 135000, 149000])
        conditional = _sequence('conditional', 'x', [30000])['occurrences'][0]
        conditional.update(scheduled=False, cyclePerturbation=True)
        delayed['occurrences'].insert(2, conditional)
        result = boss_cycles.analyze([ordinary, delayed])
        self.assertEqual(result['detectedCycle']['pattern'], ['a', 'b'])
        self.assertEqual(result['detectedCycle']['periodMs']['median'], 65000)
        event, = result['perturbations']
        self.assertEqual(event['ref'], conditional['ref'])
        self.assertEqual(event['driftMs'], {'median': 4000.0, 'min': 4000, 'max': 4000})
        self.assertEqual([interval['usualIntervalMs'] for interval in event['intervalEvidence']], [65000, 65000])
        self.assertIn('x', {row['abilityKey'] for row in result['alignedTimeline']})


class DiscoveryTests(unittest.TestCase):
    def test_enemy_pet_sources_and_friendly_owner_filter(self):
        pull = _synthetic_pull({'damage-taken': [
            _event(2000, 'damage', 4, 13),
            _event(3000, 'damage', 6, 13),
            _event(4000, 'damage', 7, 13),
        ]}, enemy_ids=(2, 7), bosses=(2,))
        for actor, owner in {4: None, 6: 2, 7: 1}.items():
            pull.actors[actor].update(type='Pet', petOwner=owner)

        sample = boss_discovery.discover_pull(pull, paths.resolve('pet-evidence'),
                                              {'encounterAddNpcIds': [40, 60]})
        self.assertEqual({event['sourceNpcGameId'] for event in sample.spell_events}, {40, 60})
        self.assertEqual({actor: unit['classification'] for actor, unit in sample.npcs.items()},
                         {2: 'boss', 4: 'encounter_add', 6: 'encounter_add'})
        self.assertEqual(sample.player_excluded['damage'], 1)

    def test_healing_progression_uses_target_resource_evidence(self):
        pull = _synthetic_pull({'healing': [
            _event(2000, 'heal', 1, 14, target=2, resourceActor=2, hitPoints=25, maxHitPoints=100),
            _event(3000, 'heal', 1, 14, target=2, resourceActor=1, hitPoints=900, maxHitPoints=1000),
            _event(4000, 'heal', 1, 14, target=3, resourceActor=2, hitPoints=60, maxHitPoints=100),
            _event(5000, 'heal', 1, 14, target=2, resourceActor=2, hitPoints=75, maxHitPoints=100),
            _event(9000, 'heal', 2, 14, target=2, resourceActor=1, hitPoints=120, maxHitPoints=120),
        ]}, bosses=(2,))
        config = {'healingTargetNpcIds': [20]}
        sample = boss_discovery.discover_pull(pull, paths.resolve('healing-objective'), config)
        timeline = boss_cycles.reconstruct(sample, config)
        self.assertEqual([(point['offsetMs'], point['healthPercent'], point['maxHitPoints'])
                          for point in timeline['healthProgression']], [(1000, 25, 100), (4000, 75, 100), (8000, 100, 120)])
        self.assertEqual(timeline['healthProgression'][-1]['ref'], f'healing-objective/healing-01.json#{EVENT_ROOT}4')

    def test_intermission_splits_repeating_cast_intervals(self):
        timeline = _sequence('split', 'ababxababx', [1000, 3000, 11000, 13000, 17000, 46000, 48000, 56000, 58000, 63000])
        for cast in timeline['occurrences']:
            if cast['canonicalKey'] == 'x':
                cast['scheduled'] = False
        segments, windows = boss_cycles.segment_combat(timeline['occurrences'], timeline['durationMs'],
                                                       {'startAbility': 'x', 'resumeAbilities': ['a']})
        timeline['combatSegments'] = segments
        result = boss_cycles.analyze([timeline])
        self.assertEqual([row['detectedCycle']['pattern'] for row in result['combatSegments']], [['a', 'b']] * 2)
        self.assertEqual([row['intervalMs']['median'] for row in result['abilityIntervals'] if row['abilityKey'] != 'x'],
                         [10000, 10000])
        self.assertEqual((windows[0]['durationMs'], windows[1]['endOffsetMs']), (29000, None))
        self.assertEqual(windows[0]['resumeRef'], timeline['occurrences'][5]['ref'])

    def test_boss_raid_marker_change_preserves_unique_cast_start(self):
        pull = _synthetic_pull({'casts-enemies': [
            _event(2000, 'begincast', 2, 13, sourceInstance=1, sourceMarker=6),
            _event(5000, 'cast', 2, 13, sourceInstance=1, sourceMarker=7),
        ]}, bosses=(2,))
        sample = boss_discovery.discover_pull(pull, paths.resolve('marker-change'), {})
        cast, = boss_cycles.reconstruct(sample, {})['occurrences']
        self.assertEqual((cast['offsetMs'], cast['endOffsetMs'], cast['status']), (1000, 4000, 'completed'))

    def test_zero_config_discovery_and_event_linking(self):
        pull = _synthetic_pull({
            'casts-enemies': [
                _event(3000, 'begincast', 2, 10),
                _event(3000, 'cast', 2, 11),
                _event(3300, 'cast', 3, 13),
                _event(5000, 'cast', 2, 10),
                _event(26000, 'cast', 2, 16),
                _event(27000, 'summon', 2, 16, target=4),
                _event(29000, 'cast', 4, 13),
                _event(30000, 'cast', -1, 145629),
                _event(33000, 'cast', 2, 13),
                _event(48000, 'begincast', 2, 10),
            ],
            'damage-taken': [
                _event(2000, 'damage', 3, 1),
                _event(6500, 'damage', 2, 12),
                _event(8000, 'damage', -1, 17),
                _event(88000, 'damage', 2, 12),
            ],
            'buffs': [_event(31000, 'applybuff', -1, 145629)],
            'healing': [_event(35000, 'heal', 2, 14, target=2)],
            'casts-friendlies': [_event(2100, 'cast', 1, 15, target=7)],
        })
        raw = paths.resolve('synthetic')
        supplementary = [(paths.resolve('auxiliary-debuffs'), 'debuffs', [
            _event(5060, 'applydebuff', 2, 11, ref=f'debuffs-01.json#{EVENT_ROOT}0'),
        ]), (paths.resolve('auxiliary-interrupts'), 'interrupts', [
            _event(49000, 'interrupt', 1, 15, target=2, extraAbilityGameID=10, ref=f'interrupts-01.json#{EVENT_ROOT}0'),
        ])]
        before = deepcopy((pull.streams, supplementary))
        discovered = boss_discovery.discover_pull(pull, raw, {}, supplementary)
        summary, crosswalk = boss_discovery.summarize([discovered], {})
        classification = {npc['npcGameId']: npc['classification'] for npc in summary['npcs']}
        self.assertEqual(classification, {20: 'boss', 30: 'co_pulled_trash', 40: 'encounter_add', 70: 'co_pulled_trash'})
        self.assertEqual(discovered.npcs[2]['classificationBasis'], 'highest_cast_activity')
        self.assertEqual(discovered.npcs[4]['classificationBasis'], 'boss_summon')
        self.assertFalse(discovered.npcs[7]['inEnemyNPCs'])
        self.assertEqual(summary['melee']['eventCount'], 1)
        self.assertEqual(summary['playerExcluded']['eventCount'], 3)
        environment_exclusion, = summary['playerExcluded']['environmentSpells']
        self.assertEqual(environment_exclusion['abilityGameID'], 145629)
        self.assertEqual(environment_exclusion['eventTypeCounts'], {'applybuff': 1, 'cast': 1})
        spells = {row['abilityGameID']: row for row in summary['spells']}
        self.assertFalse({1, 15, 145629} & spells.keys())
        self.assertEqual(spells[10]['eventTypeCounts'], {'begincast': 2, 'cast': 1, 'interrupt': 1})
        self.assertEqual(spells[17]['sourceClasses'], ['environment'])
        self.assertTrue(all(row['status'] == 'unmapped_discovered' for row in crosswalk))

        timeline = boss_cycles.reconstruct(discovered, {})
        rend = [row for row in timeline['occurrences'] if row['canonicalName'] == 'Rend']
        self.assertEqual([row['canonicalKey'] for row in rend], ['npc:20:rend', 'npc:20:rend'])
        self.assertEqual([row['occurrenceIndex'] for row in rend], [1, 2])
        self.assertEqual((rend[0]['offsetMs'], rend[0]['endOffsetMs'], rend[0]['status']), (2000, 4000, 'completed'))
        self.assertEqual([event['type'] for event in rend[0]['events']],
                         ['begincast', 'cast', 'cast', 'applydebuff', 'damage'])
        self.assertEqual(rend[1]['endOffsetMs'], 48000)
        self.assertEqual(rend[1]['status'], 'interrupted')
        self.assertEqual(rend[1]['events'][-1]['ref'], f'auxiliary-interrupts/interrupts-01.json#{EVENT_ROOT}0')
        meteors = [row for row in timeline['occurrences'] if row['canonicalName'] == 'Meteor']
        self.assertEqual([row['scheduled'] for row in meteors], [False, False, True])
        self.assertTrue(all(row['anchorEventType'] == 'cast' for row in meteors))
        self.assertIn(87000, [event['offsetMs'] for event in timeline['unanchoredEvents']])
        self.assertIn(30, {segment['sourceNpcGameId'] for segment in timeline['activeNpcSegments']})
        self.assertEqual((pull.streams, supplementary), before)

    def test_council_activity_segments_split_reentry(self):
        pull = _synthetic_pull({
            'casts-enemies': [
                _event(2000, 'cast', 2, 13), _event(6000, 'cast', 2, 13),
                _event(29000, 'cast', 6, 13), _event(34000, 'cast', 6, 13),
                _event(63000, 'cast', 2, 13),
            ],
            'damage-taken': [_event(9000, 'damage', 2, 1), _event(43000, 'damage', 6, 1)],
        }, enemy_ids=(2, 6), bosses=(2, 6))
        sample = boss_discovery.discover_pull(pull, paths.resolve('council'), {})
        timeline = boss_cycles.reconstruct(sample, {})
        actual = [(row['sourceNpcGameId'], row['firstOffsetMs'], row['lastOffsetMs'], row['eventCount'])
                  for row in timeline['activeNpcSegments']]
        self.assertEqual(actual, [(20, 1000, 8000, 3), (60, 28000, 42000, 3), (20, 62000, 62000, 1)])
        self.assertTrue(all(row['firstRef'].startswith('council/') for row in timeline['activeNpcSegments']))
        self.assertEqual({row['canonicalKey'] for row in timeline['occurrences']}, {'npc:20:meteor', 'npc:60:meteor'})
        self.assertEqual([(phase['activeNpcGameIds'], phase['startOffsetMs']) for phase in timeline['phases']],
                         [([20], 0), ([60], 28000)])
        before, after = boss_cycles.analyze([timeline])['phases']
        self.assertEqual(before['phaseEvidence'][0]['endReason'], 'phase_transition')
        self.assertEqual(after['abilityIntervals'][0]['openingOffsetMs']['median'], 0)
        self.assertEqual(after['backgroundAbilityIntervals'][0]['openingOffsetMs']['median'], 34000)
        activation = timeline['occurrences'][2]
        self.assertEqual(after['phaseEvidence'][0]['activationRef'], activation['ref'])

    def test_opening_group_and_persistent_boss_share_phases(self):
        pull = _synthetic_pull({
            'casts-enemies': [
                _event(3000, 'cast', 6, 13), _event(5000, 'cast', 2, 13),
                _event(19000, 'cast', 7, 13), _event(22000, 'cast', 2, 13),
                _event(24000, 'cast', 6, 13),
            ],
        }, enemy_ids=(2, 6, 7), bosses=(2, 6, 7))
        sample = boss_discovery.discover_pull(pull, paths.resolve('companions'), {})
        config = {'phaseRules': {'openingNpcIds': [20, 60], 'persistentNpcIds': [20]}}
        timeline = boss_cycles.reconstruct(sample, config)
        opening, second = timeline['phases']
        self.assertEqual(opening['activeNpcGameIds'], [20, 60])
        self.assertEqual(second['activeNpcGameIds'], [20, 70])
        self.assertEqual(second['backgroundNpcGameIds'], [60])
        self.assertEqual(second['activationNpcGameId'], 70)
        self.assertEqual([(row['phaseRole'], row['phaseOffsetMs']) for row in timeline['occurrences'][2:]],
                         [('boss', 0), ('boss', 3000), ('background', 5000)])

    def test_interrupt_pairing_with_shared_instances_and_actor_aliases(self):
        pull = _synthetic_pull({
            'casts-enemies': [
                _event(3000, 'begincast', 4, 13, sourceMarker=4),
                _event(3001, 'begincast', 4, 13, sourceMarker=6),
                _event(3002, 'begincast', 6, 13, sourceMarker=5),
                _event(4000, 'interrupt', 1, 15, target=4, targetMarker=4, extraAbilityGameID=13),
            ],
        }, enemy_ids=(4, 6), game_ids={6: 40})
        supplementary = [(paths.resolve('alternate-interrupts'), 'interrupts', [
            {**event, 'ref': f'interrupts-01.json#{EVENT_ROOT}{index}'}
            for index, event in enumerate([
                _event(4000, 'interrupt', 1, 15, target=4, targetMarker=4, extraAbilityGameID=13),
                _event(4100, 'interrupt', 1, 15, target=4, targetMarker=6, extraAbilityGameID=13),
                _event(4200, 'interrupt', 1, 15, target=4, targetMarker=5, extraAbilityGameID=13),
                _event(4300, 'interrupt', 1, 15, target=4, targetMarker=3, extraAbilityGameID=13),
            ])
        ])]
        config = {'encounterAddNpcIds': [40]}
        sample = boss_discovery.discover_pull(pull, paths.resolve('shared-instance'), config, supplementary)
        timeline = boss_cycles.reconstruct(sample, config)
        self.assertEqual([cast['endOffsetMs'] for cast in timeline['occurrences']], [3000, 3100, 3200])
        self.assertEqual([cast['events'][-1]['interruptLinkBasis'] for cast in timeline['occurrences']],
                         ['actor_instance', 'actor_instance', 'npc_and_marker'])
        self.assertEqual(timeline['interruptSummary']['observedCount'], 4)
        self.assertEqual(timeline['interruptSummary']['linkedCount'], 3)
        self.assertEqual(timeline['interruptSummary']['unlinkedCount'], 1)
        self.assertEqual(timeline['unanchoredEvents'][0]['ownerMarker'], 3)

    def test_config_can_exclude_reactive_cast_from_cycle(self):
        pull = _synthetic_pull({'casts-enemies': [_event(2000, 'cast', 2, 13)]}, bosses=(2,))
        sample = boss_discovery.discover_pull(pull, paths.resolve('reactive'), {})
        config = {'cycleExcludedAbilities': ['npc:20:meteor']}
        timeline = boss_cycles.reconstruct(sample, config)
        self.assertFalse(timeline['occurrences'][0]['scheduled'])
        self.assertEqual(boss_cycles.analyze([timeline])['alignedTimeline'][0]['abilityKey'], 'npc:20:meteor')

    def test_supplementary_window_and_report_identity(self):
        def page(directory, number, rows, cursor):
            report = {'revision': 1, 'events': {'data': rows, 'nextPageTimestamp': cursor}}
            write_json(directory/f'debuffs-{number:02}.json', {'data': {'reportData': {'report': report}}})

        with TemporaryDirectory() as temporary:
            root = paths.resolve(temporary)
            raw, wider, other = (root/name for name in ('raw', 'wider', 'elsewhere-3-99-debuffs'))
            wider.mkdir()
            other.mkdir()
            page(wider, 1, [_event(500, 'applydebuff', 2, 10)], 900)
            page(wider, 2, [_event(1100, 'applydebuff', 2, 10), _event(120000, 'removedebuff', 2, 10)], None)
            page(other, 1, [_event(1160, 'applydebuff', 2, 10)], None)
            pull = _synthetic_pull({})
            matches = boss_discovery._supplementary_matches({raw: pull}, [wider, other])
            directory, kind, rows = matches[raw][0]
            self.assertEqual(len(matches[raw]), 1)
            self.assertEqual((directory, kind), (wider, 'debuffs'))
            self.assertEqual([row['timestamp'] for row in rows], [1100])
            self.assertEqual(rows[0]['ref'], f'debuffs-02.json#{EVENT_ROOT}0')


class GoldenSerpentIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not boss_discovery.pull_directories(2139, paths.wcl_cache()):
            raise unittest.SkipTest(f'Missing cached encounter 2139 pulls: {paths.wcl_cache()}')
        folder = TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.output = paths.resolve(folder.name)/'boss-2139'
        boss_timeline.run(2139, cls.output, include_supplementary=True)
        cls.documents = {name: json.loads((cls.output/f'{name}.json').read_bytes())
                         for name in ('discovery', 'wowhead-crosswalk', 'timelines', 'cycles')}

    def test_all_pulls_and_seven_cast_cycle(self):
        timelines = self.documents['timelines']['pulls']
        self.assertEqual(len(timelines), 20)
        self.assertTrue(all(pull['kill'] for pull in timelines))
        detected = self.documents['cycles']['detectedCycle']
        self.assertEqual(detected['cycleLengthCasts'], 7)
        self.assertEqual(detected['pattern'], ['spit_gold', 'tail_thrash', 'serpentine_gust', 'spit_gold',
                                               'tail_thrash', 'serpentine_gust', 'lucres_call'])
        self.assertAlmostEqual(detected['periodMs']['median'], 65000, delta=200)
        self.assertEqual(detected['matchRate'], 1)
        self.assertEqual(detected['pullsMatched'], 20)
        self.assertEqual(detected['openingPrefixCasts'], 0)
        self.assertEqual(Counter(cycle['status'] for row in self.documents['cycles']['cycleInstances']
                                 for cycle in row['cycles']), {'complete': 66, 'kill_truncated': 14})
        intervals = {row['abilityKey']: row for row in self.documents['cycles']['abilityIntervals']}
        spit_clusters = [row['median'] for row in intervals['spit_gold']['intervalClustersMs']]
        self.assertEqual(len(spit_clusters), 2)
        self.assertAlmostEqual(spit_clusters[0], 25000, delta=200)
        self.assertAlmostEqual(spit_clusters[1], 40000, delta=200)
        self.assertTrue((self.output/'report.md').is_file())

    def test_crosswalk_accounts_for_journal_and_trash(self):
        rows = self.documents['wowhead-crosswalk']['abilities']
        self.assertEqual(Counter(row['status'] for row in rows),
                         {'matched_observed': 5, 'matched_unit_only': 1, 'not_observed_in_sample': 1,
                          'unmapped_discovered': 2})
        journal = {row['canonicalKey']: row for row in rows if row['canonicalKey']}
        self.assertEqual(journal['animated_gold']['npcIds'], [135406])
        self.assertEqual(journal['animated_gold']['pullsObserved'], 20)
        self.assertEqual(journal['animated_gold']['status'], 'matched_unit_only')
        self.assertEqual(journal['luster']['status'], 'not_observed_in_sample')
        self.assertEqual(journal['luster']['spellIds'], [265991])
        self.assertEqual(journal['luster']['pullsObserved'], 0)
        self.assertIn('Animated Gold', journal['luster']['reason'])
        self.assertEqual(journal['molten_gold']['pullsObserved'], 7)
        self.assertEqual({row['spellIds'][0] for row in rows if row['status'] == 'unmapped_discovered'},
                         {270003, 1310755})
        guardian = next(row for row in self.documents['discovery']['npcs'] if row['npcGameId'] == 133935)
        self.assertEqual(guardian['classification'], 'co_pulled_trash')
        self.assertFalse(any(row['abilityGameID'] == 145629 for row in self.documents['discovery']['spells']))

    def test_supplementary_matching_and_raw_evidence(self):
        pulls = self.documents['timelines']['pulls']
        self.assertEqual(self.documents['timelines']['interruptSummary']['observedCount'], 0)
        self.assertTrue(all(len(pull['phases']) == 1 for pull in pulls))
        matched = {pull['reportCode']: (pull['fightId'], pull['supplementaryDirs']['debuffs'][0].rsplit('/', 1)[-1])
                   for pull in pulls if pull['supplementaryDirs']}
        self.assertEqual(matched, {'1fPnAdcbGTBJk28C': (11, 'plus24-2139-debuffs'),
                                   'm4xcJpVKkYvfwbrZ': (27, 'plus22-2139-debuffs')})
        directories = self.documents['discovery']['rawDirectories']
        pages = {}

        def resolve_ref(ref):
            filename, pointer = ref.split('#')
            directory, basename = filename.split('/')
            if filename not in pages:
                pages[filename] = json.loads((paths.resolve(directories[directory])/basename).read_bytes())
            node = pages[filename]
            for part in pointer.strip('/').split('/'):
                node = node[int(part)] if isinstance(node, list) else node[part]
            return node

        def refs(value):
            if isinstance(value, str) and '#/' in value:
                yield value
            elif isinstance(value, list):
                for item in value:
                    yield from refs(item)
            elif isinstance(value, dict):
                yield from refs(list(value.values()))

        all_refs = set(refs(self.documents))
        self.assertGreater(len(all_refs), 5000)
        for ref in sorted(all_refs):
            self.assertIsInstance(resolve_ref(ref), dict, ref)
        for pull in pulls:
            for occurrence in pull['occurrences']:
                anchor = resolve_ref(occurrence['ref'])
                self.assertEqual(anchor['timestamp'], pull['startTime'] + occurrence['offsetMs'])
                self.assertEqual(anchor['abilityGameID'], occurrence['anchorSpellId'])
                for event in occurrence['events']:
                    raw = resolve_ref(event['ref'])
                    self.assertEqual(raw['type'], event['type'])
                    self.assertEqual(raw['timestamp'], pull['startTime'] + event['offsetMs'])
        gold = next(row for row in self.documents['wowhead-crosswalk']['abilities'] if row['canonicalKey'] == 'animated_gold')
        self.assertTrue(all(resolve_ref(ref)['gameID'] == 135406 for ref in gold['unitSampleRefs']))


class KingsRestIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.encounters = (2142, 2140, 2143)
        missing = [encounter for encounter in cls.encounters
                   if not boss_discovery.pull_directories(encounter, paths.wcl_cache())]
        if missing:
            raise unittest.SkipTest(f'Missing cached encounters {missing}: {paths.wcl_cache()}')
        folder = TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.output = paths.resolve(folder.name)
        cls.documents = {}
        for encounter in cls.encounters:
            output = cls.output/f'boss-{encounter}'
            boss_timeline.run(encounter, output, include_supplementary=True)
            cls.documents[encounter] = {name: json.loads((output/f'{name}.json').read_bytes())
                                       for name in ('discovery', 'wowhead-crosswalk', 'timelines', 'cycles')}

    def test_mchimba_super_cycle_and_open_coffin_drift(self):
        documents = self.documents[2142]
        phase, = documents['cycles']['phases']
        detected = phase['detectedCycle']
        self.assertEqual(detected['pattern'], ['drain_fluids', 'burn_corruption', 'awakening_slam',
                                               'drain_fluids', 'burn_corruption', 'entomb'])
        self.assertEqual(detected['periodMs']['median'], 65608.5)
        self.assertEqual((detected['pullsMatched'], detected['matchRate']), (6, 1))
        self.assertEqual([event['offsetMs'] for event in phase['perturbations']], [68049, 205287])
        self.assertEqual([event['driftMs']['median'] for event in phase['perturbations']], [4580, 2373])
        for event in phase['perturbations']:
            self.assertTrue(event['pullId'].startswith('kbFvg'))
            self.assertEqual(event['canonicalKey'], 'open_coffin')
        self.assertEqual({row['abilityKey'] for row in phase['supportAbilityIntervals']},
                         {'open_coffin', 'command_constructs', 'wretched_discharge'})
        casts = [cast for pull in documents['timelines']['pulls'] for cast in pull['occurrences']
                 if cast['canonicalKey'] in {'command_constructs', 'open_coffin'}]
        self.assertEqual(len(casts), 3)
        self.assertTrue(all(not cast['scheduled'] for cast in casts))

    def test_council_phases_and_spirit_cadence(self):
        first, second, third = self.documents[2140]['cycles']['phases']
        self.assertEqual([phase['activeNpcGameIds'] for phase in (first, second, third)],
                         [[269811], [269808], [269810]])
        self.assertEqual([phase['totalPulls'] for phase in (first, second, third)], [6, 6, 6])
        self.assertEqual([phase['startOffsetMs']['median'] for phase in (first, second, third)], [0, 72927, 169197.5])
        expected = [
            {'severing_axe': 16993.5, 'whirling_axes': 15781},
            {'barrel_through': 20648.5, 'debilitating_backhand': 23070},
            {'arc_lightning': 7289, 'call_of_the_elements': 53399, 'poison_nova': 21871},
        ]
        for phase, medians in zip((first, second, third), expected, strict=True):
            self.assertEqual({row['abilityKey']: row['intervalMs']['median'] for row in phase['abilityIntervals']},
                             medians)
        whirling, = second['backgroundAbilityIntervals']
        self.assertEqual((whirling['abilityKey'], whirling['intervalMs']['median']), ('whirling_axes', 20233))
        spirits = {row['abilityKey']: row['intervalMs']['median'] for row in third['backgroundAbilityIntervals']}
        self.assertEqual(spirits, {'barrel_through': 40062.5, 'whirling_axes': 40063})
        background = third['backgroundCycle']
        self.assertEqual((background['pattern'], background['pullsMatched']), (['barrel_through', 'whirling_axes'], 6))
        self.assertIsNone(third['detectedCycle'])

    def test_dazar_companions_and_phase_relative_cycles(self):
        documents = self.documents[2143]
        first, second = documents['cycles']['phases']
        opening, mounted = first['detectedCycle'], second['detectedCycle']
        self.assertEqual(first['activeNpcGameIds'], [136160, 136984])
        self.assertEqual(second['activeNpcGameIds'], [136160, 136976])
        self.assertEqual(opening['pattern'], ['hunting_leap', 'deathly_roar', 'aerial_smash', 'hunting_leap',
                                             'blade_combo', 'deathly_roar', 'gilded_destruction'])
        self.assertEqual(mounted['pattern'], ['quaking_leap', 'gilded_destruction', 'savage_maul', 'blade_combo'])
        self.assertEqual([cycle['periodMs']['median'] for cycle in (opening, mounted)], [44011, 47018])
        self.assertEqual([cycle['pullsMatched'] for cycle in (opening, mounted)], [6, 6])
        for timeline in documents['timelines']['pulls']:
            phase = timeline['phases'][1]
            anchor = next(cast for cast in timeline['occurrences'] if cast['ref'] == phase['activationRef'])
            self.assertEqual((anchor['canonicalKey'], anchor['phaseOffsetMs']), ('quaking_leap', 0))
            self.assertEqual(phase['startOffsetMs'], anchor['offsetMs'])
        self.assertEqual(mounted['slots'][2]['offsetInCycleMs']['median'], 27004)
        self.assertIn('deathly_roar', {row['abilityKey'] for row in second['backgroundAbilityIntervals']})

    def test_crosswalk_coverage_and_interrupt_evidence(self):
        expected = {2142: (10, 1, 1, 267763, 29), 2140: (11, 0, 10, 267273, 10), 2143: (9, 1, 0, 269369, 9)}
        for encounter, (matched, unobserved, trash, spell, count) in expected.items():
            with self.subTest(encounter=encounter):
                documents = self.documents[encounter]
                crosswalk = documents['wowhead-crosswalk']['abilities']
                statuses = Counter(row['status'] for row in crosswalk)
                self.assertEqual(statuses, Counter(matched_observed=matched, not_observed_in_sample=unobserved,
                                                   unmapped_discovered=trash))
                self.assertTrue(all(row['reason'] == 'Known co-pulled trash ability.'
                                    for row in crosswalk if row['status'] == 'unmapped_discovered'))
                self.assertTrue(all(row['wowheadUrl'] for row in crosswalk if row['canonicalKey']))
                timelines = documents['timelines']['pulls']
                self.assertEqual(len(timelines), 6)
                for stream in ('debuffs', 'interrupts'):
                    covered = {pull['supplementaryDirs'][stream][0].rsplit('/', 1)[-1]
                               for pull in timelines if stream in pull['supplementaryDirs']}
                    self.assertEqual(covered, {f'plus{level}-{encounter}-{stream}' for level in (22, 24)})
                summary = documents['discovery']['interruptSummary']
                self.assertEqual(summary, documents['timelines']['interruptSummary'])
                row, = summary['bySpell']
                self.assertEqual((row['spellId'], row['observedCount'], row['linkedCount'], row['unlinkedCount']),
                                 (spell, count, count, 0))
                evidence = [(cast, event) for pull in timelines for cast in pull['occurrences']
                            for event in cast['events'] if event['type'] == 'interrupt']
                self.assertEqual(len({event['ref'] for _, event in evidence}), count)
                self.assertEqual(len({cast['ref'] for cast, _ in evidence}), count)
                for cast, event in evidence:
                    self.assertEqual(cast['anchorSpellId'], event['extraAbilityGameID'])
                    self.assertEqual(cast['anchorEventType'], 'begincast')
                    self.assertEqual(cast['endOffsetMs'], event['offsetMs'])
                    self.assertIn(f'{encounter}-interrupts/', event['ref'])
                report = (self.output/f'boss-{encounter}'/'report.md').read_text()
                self.assertIn(f'{count} link to cast starts', report)


RESEARCH_CACHE = paths.wcl_cache()/'research-v1'


# These integration cases are registered only when the optional research bundle is installed.
if RESEARCH_CACHE.is_dir():
    class ResearchCacheIntegrationTests(unittest.TestCase):
        @classmethod
        def setUpClass(cls):
            temporary = TemporaryDirectory()
            cls.addClassCleanup(temporary.cleanup)
            cls.output = paths.resolve(temporary.name)
            cls.documents = {}
            ruby = RESEARCH_CACHE/'ruby-life-pools'
            temple = RESEARCH_CACHE/'temple-of-sethraliss'
            main_cache = paths.wcl_cache()
            caches = {
                2609: ruby, 2606: ruby, 2623: ruby, 2124: temple, 2125: temple, 2126: temple, 2127: temple,
                2139: [main_cache, RESEARCH_CACHE/'kings-rest-extra-2139', main_cache],
            }
            for encounter, cache in caches.items():
                output = cls.output/f'boss-{encounter}'
                boss_timeline.run(encounter, output, cache=cache, include_supplementary=True)
                cls.documents[encounter] = {
                    name: json.loads((output/f'{name}.json').read_bytes())
                    for name in ('discovery', 'wowhead-crosswalk', 'timelines', 'cycles')
                }

        def test_research_pull_counts_and_crosswalk_coverage(self):
            for encounter, pulls, matches, absent in (
                (2609, 5, 7, 1), (2606, 5, 8, 0), (2623, 5, 6, 0), (2124, 4, 7, 0),
                (2125, 4, 10, 0), (2126, 4, 2, 5), (2127, 4, 13, 2),
            ):
                with self.subTest(encounter=encounter):
                    data = self.documents[encounter]
                    timelines = data['timelines']['pulls']
                    self.assertEqual(len(timelines), pulls)
                    self.assertTrue(all(pull['kill'] and pull['keystoneLevel'] == 24 for pull in timelines))
                    crosswalk = data['wowhead-crosswalk']['abilities']
                    statuses = Counter(row['status'] for row in crosswalk)
                    self.assertEqual(statuses['matched_observed'], matches)
                    self.assertEqual(statuses['not_observed_in_sample'], absent)
                    known_trash = [row for row in crosswalk if row['status'] == 'unmapped_discovered']
                    self.assertTrue(all(row['reason'] == 'Known co-pulled trash ability.' for row in known_trash))
                    self.assertTrue(all(row['wowheadUrl'] for row in crosswalk))

        def test_multi_cache_golden_serpent_preserves_cycle_and_supplementary(self):
            data = self.documents[2139]
            pulls = data['timelines']['pulls']
            self.assertEqual(len(pulls), 25)
            self.assertEqual(len({pull['pullId'] for pull in pulls}), 25)
            self.assertEqual(sum('kings-rest-extra-2139' in pull['rawDir'] for pull in pulls), 5)
            self.assertEqual(sum(bool(pull['supplementaryDirs']) for pull in pulls), 2)
            cycle = data['cycles']['detectedCycle']
            self.assertEqual((cycle['cycleLengthCasts'], cycle['pullsMatched'], cycle['matchRate']), (7, 25, 1))
            self.assertAlmostEqual(cycle['periodMs']['median'], 65000, delta=100)

        def test_kokia_fixed_cycle_and_firestorm_intervals(self):
            cycles = self.documents[2606]['cycles']
            cycle = cycles['detectedCycle']
            self.assertEqual(cycle['pattern'],
                             ['ritual_of_blazebinding', 'molten_boulder', 'searing_blows', 'molten_boulder'])
            self.assertEqual(cycle['pullsMatched'], 5)
            self.assertAlmostEqual(cycle['periodMs']['median'], 40200, delta=200)
            support = {row['abilityKey']: row for row in cycles['phases'][0]['supportAbilityIntervals']}
            self.assertEqual(set(support), {'inferno', 'blaze_volley', 'burnout'})
            self.assertAlmostEqual(support['inferno']['intervalMs']['median'], 14000, delta=1000)

        def test_melidrussa_resets_and_merektha_repeats_after_burrow(self):
            for encounter in (2609, 2125):
                with self.subTest(encounter=encounter):
                    data = self.documents[encounter]
                    for pull in data['timelines']['pulls']:
                        self.assertEqual(len(pull['intermissions']), 2)
                        self.assertEqual(len(pull['combatSegments']), 3)
                        self.assertTrue(all(window['resumeRef'] is not None for window in pull['intermissions']))
                    self.assertIsNone(data['cycles']['detectedCycle'])
            cycles = self.documents[2609]['cycles']
            for segment in cycles['combatSegments']:
                cycle = segment['detectedCycle']
                self.assertEqual(cycle['pattern'], ['hailburst', 'chillstorm'])
                self.assertAlmostEqual(cycle['periodMs']['median'], 24300, delta=100)
            cycles = self.documents[2125]['cycles']
            rotation = cycles['resetRotation']
            self.assertEqual(rotation['pattern'], ['lightning_bite', 'a_knot_of_snakes', 'thunder_spit',
                                                  'serpentstorm', 'hatch', 'burrow'])
            self.assertEqual(Counter(match['status'] for match in rotation['matches']),
                             {'complete': 8, 'pull_end': 4})
            self.assertAlmostEqual(rotation['slots'][-1]['offsetInCycleMs']['median'], 44000, delta=100)
            for pull in self.documents[2125]['timelines']['pulls']:
                self.assertTrue(all(51000 <= window['durationMs'] <= 63000 for window in pull['intermissions']))

        def test_dual_boss_transitions_and_independent_cycles(self):
            kyrakka = self.documents[2623]
            airborne, grounded = kyrakka['cycles']['phases']
            self.assertEqual(airborne['activeNpcGameIds'], grounded['activeNpcGameIds'])
            self.assertEqual([phase['phaseKey'] for phase in (airborne, grounded)], ['Airborne', 'Grounded'])
            for phase, period in ((airborne, 22700), (grounded, 17000)):
                self.assertAlmostEqual(phase['byBoss'][0]['detectedCycle']['periodMs']['median'], period, delta=250)
            continuous, = kyrakka['cycles']['byBoss']
            self.assertEqual(continuous['npcGameId'], 190485)
            cloudburst = next(row for row in continuous['abilityIntervals']
                              if row['abilityKey'] == 'interrupting_cloudburst')
            self.assertAlmostEqual(cloudburst['intervalMs']['median'], 25500, delta=100)
            for pull in kyrakka['timelines']['pulls']:
                marker = pull['phases'][1]['activationRef']
                cast = next(cast for cast in pull['occurrences'] if cast['ref'] == marker)
                self.assertEqual((cast['anchorSpellId'], cast['phaseOffsetMs']), (381605, 0))
            adderis = self.documents[2124]
            opening, frenzy = adderis['cycles']['phases']
            self.assertEqual(frenzy['activeNpcGameIds'], [262822])
            self.assertEqual({row['npcGameId'] for row in opening['byBoss']}, {262530, 262822})
            self.assertEqual(opening['byBoss'][0]['detectedCycle']['pattern'], ['thunder_and_lightning', 'overload'])
            self.assertEqual(frenzy['detectedCycle']['pattern'], ['gale_force', 'tempest_winds'])
            for pull in adderis['timelines']['pulls']:
                self.assertEqual(sum(cast['canonicalKey'] == 'storm_blessed' for cast in pull['occurrences']), 2)

        def test_galvazzt_fixed_induction_and_spire_beam_evidence(self):
            data = self.documents[2126]
            induction, = data['cycles']['phases'][0]['abilityIntervals']
            self.assertEqual(induction['abilityKey'], 'induction')
            self.assertAlmostEqual(induction['intervalMs']['median'], 23100, delta=100)
            crosswalk = {row['canonicalKey']: row for row in data['wowhead-crosswalk']['abilities']}
            self.assertEqual(crosswalk['galvanized']['sourceNpcGameIds'], [135445])
            self.assertEqual(crosswalk['galvanized']['eventTypeCounts'], {'damage': 1890})
            self.assertEqual(crosswalk['consume_charge']['status'], 'not_observed_in_sample')

        def test_avatar_waves_and_observed_hp_trace(self):
            data = self.documents[2127]
            pulls = data['timelines']['pulls']
            self.assertEqual(Counter(len(pull['waves']) for pull in pulls), {2: 1, 3: 3})
            for pull in pulls:
                self.assertEqual([wave['waveIndex'] for wave in pull['waves']], list(range(1, len(pull['waves']) + 1)))
                self.assertTrue({'tainted_strike', 'defiling_taint', 'latent_hex'} <= pull['waves'][0]['addCastCounts'].keys())
                self.assertEqual([burst['eventCount'] for burst in pull['abilityBursts']['fixate']], [6] * 6)
                self.assertEqual([burst['eventCount'] for burst in pull['abilityBursts']['consume_lifeforce']], [3, 3])
                health = pull['healthProgression']
                self.assertEqual({point['targetNpcGameId'] for point in health}, {133392})
                self.assertAlmostEqual(health[0]['healthPercent'], 25, delta=1)
                self.assertTrue(92 <= health[-1]['healthPercent'] < 100)
                prefix, pointer = health[-1]['ref'].split('#')
                path = paths.resolve(pull['rawDir'])/prefix.split('/')[-1]
                self.assertTrue(path.name.startswith('healing-'))
                node = json.loads(path.read_bytes())
                for part in pointer.strip('/').split('/'):
                    node = node[int(part)] if isinstance(node, list) else node[part]
                self.assertEqual((node['hitPoints'], node['maxHitPoints']),
                                 (health[-1]['hitPoints'], health[-1]['maxHitPoints']))
            report = (self.output/'boss-2127'/'report.md').read_text()
            self.assertIn('Add waves and healing progression', report)
            self.assertIn('99.58%', report)
