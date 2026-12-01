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


def _synthetic_pull(streams, *, enemy_ids=(2, 3, 4), bosses=()):
    names = {1: 'Friendly', 2: 'Ancient Hydra', 3: 'Distracting Trash', 4: 'Summoned Drake',
             5: 'Unrelated NPC in master data', 6: 'Second Councilor', 7: 'Target-only Totem', -1: 'Environment'}
    actors = [{'id': actor, 'gameID': max(10 * actor, 0), 'name': name,
               'type': 'Player' if actor == 1 else 'NPC', 'subType': 'Boss' if actor in bosses else None}
              for actor, name in names.items()]
    abilities = [{'gameID': spell, 'name': name, 'type': '4'} for spell, name in {
        1: 'Melee', 10: 'Rend', 11: 'Rend', 12: 'Rend', 13: 'Meteor', 14: 'Mend',
        15: 'Kick', 16: 'Summon Drake', 17: 'Ground Fire', 145629: 'Anti-Magic Zone',
    }.items()]
    pull = {'id': 9, 'name': 'Encounter NPC Group', 'startTime': 1000, 'endTime': 100000, 'kill': True,
            'enemyNPCs': [{'id': actor, 'gameID': actor * 10, 'minimumInstanceID': 1, 'maximumInstanceID': 1}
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


class DiscoveryTests(unittest.TestCase):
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
        self.assertGreaterEqual(detected['matchRate'], 0.98)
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
