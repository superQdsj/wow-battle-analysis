import json
from pathlib import Path
from subprocess import run
import sys
from tempfile import TemporaryDirectory
import unittest

from battle_analysis.aggregator import classify_casts
from battle_analysis.analyzer import closest_absorb, waves_from_events
from battle_analysis.cohort import ranked_candidates
from battle_analysis.collector import STREAMS, WCL, cached_sample, choose_pull
from battle_analysis import paths
from battle_analysis.pipeline import FROZEN, ROOT


class MechanicTests(unittest.TestCase):
    def test_grouping_and_absorption_use_inclusive_independent_windows(self):
        casts = [{'sourceID':1, 'timestamp':0}]
        first = {'sourceID':1, 'targetID':2, 'abilityGameID':4, 'timestamp':100}
        second = {**first, 'targetID':3, 'timestamp':200}
        absorb = {'attackerID':1, 'targetID':3, 'extraAbilityGameID':4, 'timestamp':300}
        old, _ = waves_from_events(casts, [first, second], [0, 1000], 80)
        new, _ = waves_from_events(casts, [first, second], [0, 1000], 100)
        self.assertEqual(len(old[0]['pulses']), 2)
        self.assertEqual(len(new[0]['pulses']), 1)
        self.assertIsNone(closest_absorb(absorb, new, 99))
        self.assertEqual(closest_absorb(absorb, new, 100), (new[0], 1, second))
        ambiguous, _ = waves_from_events(casts, [first, second, {**second, 'timestamp':201}], [0, 1000], 100)
        self.assertIsNone(closest_absorb(absorb, ambiguous, 100))

    def test_later_cast_requires_evidence_of_later_coverage(self):
        casts = [{'castRef':'a', 'coveredPulses':[1, 2]},
                 {'castRef':'b', 'coveredPulses':None},
                 {'castRef':'c', 'coveredPulses':[2, 3]}]
        classify_casts({'skills':{'Feint':{'casts':casts}}})
        self.assertEqual([cast['role'] for cast in casts], ['first', 'uncertain', 'followUp'])
        self.assertEqual(casts[2]['priorCastRefs'], ['a'])


class FixtureWCL(WCL):
    def __init__(self, *, broken=False):
        self.calls = []
        self.broken = broken

    def query(self, statement, variables):
        self.calls.append(variables)
        record = {'revision':1}
        if 'resources' in variables:
            start = variables['start']
            paginated = variables['type']=='Buffs'
            cursor = (start if self.broken else 200) if paginated and start == 100 else None
            record['events'] = {'data':[{'timestamp':start, 'fight':1}], 'nextPageTimestamp':cursor}
        elif 'fight' in variables:
            record.update(code='TestCode', fights=[
                {'id':1, 'dungeonPulls':[{'id':2, 'encounterID':2139, 'startTime':100, 'endTime':300}]}])
        else:
            record['masterData'] = {}
        data = {'reportData':{'report':record}}
        return data, json.dumps({'data':data}).encode()


class CollectorTests(unittest.TestCase):
    def test_partial_retries_and_offline_cache(self):
        sample = {'code':'TestCode', 'fight':1}
        with TemporaryDirectory() as directory:
            cache = Path(directory)
            broken = FixtureWCL(broken=True)
            with self.assertRaisesRegex(ValueError, 'Invalid pagination cursor'):
                cached_sample(broken, sample, 2139, cache, ROOT, False)
            self.assertEqual(list(cache.iterdir()), [])
            client = FixtureWCL()
            raw, loaded = cached_sample(client, sample, 2139, cache, ROOT, False)
            self.assertEqual(len(client.calls), len(STREAMS)+3)
            self.assertEqual([event['timestamp'] for event in loaded[-1]['buffs']], [100, 200])
            offline = FixtureWCL()
            self.assertEqual(cached_sample(offline, sample, 2139, cache, ROOT, True)[0], raw)
            self.assertFalse(offline.calls)


    def test_discovery_filters_level_and_spec_and_reuses_ranking_pages(self):
        class RankingFixture(WCL):
            def query(self, statement, variables):
                page = variables['page']
                team = [{'class':'Paladin', 'spec':'Holy'}, {'class':'Rogue', 'spec':'Subtlety'}]
                rows = [{'report':{'code':'wrongLevel','fightID':1}, 'bracketData':23, 'team':team},
                        {'report':{'code':'wrongSpec','fightID':1}, 'bracketData':24, 'team':team[:1]}]
                if page == 2:
                    rows.append({'report':{'code':'eligible','fightID':3}, 'bracketData':24, 'team':team})
                return {'worldData':{'encounter':{'id':61762, 'fightRankings':{
                    'page':page, 'hasMorePages':page == 1, 'rankings':rows}}}}, b''

        with TemporaryDirectory() as directory:
            cache = Path(directory)
            rule = {'rankingEncounterId':61762}
            discovered = list(ranked_candidates(RankingFixture(), rule, 24, cache, 2))
            self.assertEqual([(row['code'], row['fight']) for row in discovered], [('eligible', 3)])
            self.assertEqual(list(ranked_candidates(WCL(), rule, 24, cache, 2)), discovered)

    def test_only_kill_is_selected_when_a_roster_has_multiple_attempts(self):
        wipe = {'id':2, 'encounterID':2139, 'kill':False}
        success = {**wipe, 'id':3, 'kill':True}
        report = {'fights':[{'id':1, 'dungeonPulls':[wipe, success]}]}
        self.assertEqual(choose_pull(report, 1, None, 2139)[1], success)
        self.assertEqual(choose_pull(report, 1, 2, 2139)[1], wipe)


class FrozenCohortTests(unittest.TestCase):
    def test_replay_matches_phase_nine_and_repairs_team_seven(self):
        samples = json.loads(FROZEN.read_bytes())
        if not all((paths.resolve(sample['raw'])/'fights.json').is_file() for sample in samples):
            self.skipTest('The frozen cohort raw pages are not checked in')
        with TemporaryDirectory() as directory:
            output = Path(directory)/'results'
            run([sys.executable, str(ROOT/'main.py'), '--offline', '--mechanic', '1311987',
                 '--output', str(output)], cwd=ROOT, check=True, capture_output=True)
            regression = json.loads((output/'regression.json').read_bytes())
            self.assertTrue(regression['baselineVerified'])
            team, = regression['changedRounds']
            self.assertEqual(team['team'], 7)
            self.assertEqual(team['pulseCountChanges'], [{'round':5, 'at80ms':7, 'at100ms':6}])
            absorb, = team['rematchedAbsorbs']
            self.assertTrue(absorb['absorbRef'].endswith('/2017'))
            self.assertTrue(80 < absorb['distanceMs'] <= 100)
            self.assertTrue(all(not row['path'].startswith('/byRound') for row in regression['changes']))
            stats = json.loads((output/'statistics.json').read_bytes())
            self.assertEqual(len(stats['samples']), 10)
            self.assertEqual([sample['rounds'][-1]['teamPulseCount'] for sample in stats['samples']],
                             [4, 6, 6, 6, 6, 5, 6, 6, 6, 6])
            distribution = {row['role']:(row['count'], row.get('medianMs')) for row in stats['timingByRole']
                            if row['skill']=='佯攻' and row['round'] is None}
            self.assertEqual(distribution, {'first':(70, -262.5), 'followUp':(3, 3931), 'uncertain':(0, None)})
            queue = json.loads((output/'skill-review.json').read_bytes())
            candidate, = (row for row in queue if row['abilityID']==428488)
            self.assertEqual(candidate['status'], 'observed_only')
            self.assertEqual(candidate['signalCounts']['matched_mechanic_absorb'], 10)
            self.assertEqual(len(list(output.glob('team-*/matrix.md'))), 10)
            self.assertTrue((output/'guide-input.md').is_file())
