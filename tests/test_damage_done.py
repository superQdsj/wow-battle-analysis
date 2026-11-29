from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from battle_analysis import damage_done, skills
from phase13 import run as p13
from phase14 import analyze_cohort as p14

ROOT = p13.ROOT
SCOPE = ('test', 11, 1)
EFFECT = {'damageSpellIds': [321], 'queryWindowMs': [-100, 300],
          'matchWindowMs': [0, 100], 'target': 'mechanicCaster'}
EXPERIMENTS = ROOT / 'results/experiments'


def event(timestamp, **fields):
    return {'type': 'damage', 'timestamp': timestamp, 'sourceID': 2, 'targetID': 10,
            'abilityGameID': 321, 'amount': 50, 'fight': 11, **fields}


class Client:
    def __init__(self, pages):
        self.pages = iter(pages)
        self.calls = []

    def query(self, statement, variables):
        self.calls.append((statement, variables))
        page = next(self.pages)
        if isinstance(page, Exception):
            raise page
        data = {'reportData': {'report': {'revision': 1, **page}}}
        return data, json.dumps({'data': data}).encode()


def section(rows=(), cursor=None):
    return {'data': list(rows), 'nextPageTimestamp': cursor}


def wave(anchor, *timestamps):
    return {'cast': {'timestamp': anchor, 'sourceID': 10}, 'responseAnalysis': {
        'candidates': [{'playerCast': {'sourceID': 2, 'timestamp': t}} for t in timestamps],
    }}


def evaluate(cache, *rounds):
    damage_done.enrich(rounds, {'code': 'test', 'revision': 1}, {'id': 11},
                       {'startTime': 0, 'endTime': 2000}, EFFECT, cache)
    return [row['damageDoneEvidence'] for wave in rounds for row in wave['responseAnalysis']['candidates']]


class DamageDoneTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)

    def test_match_checks_source_skill_target_damage_and_time(self):
        client = Client([{'w0': section([event(1000, amount=0), event(1001, targetID=9),
                                       event(1002, abilityGameID=322), event(1015),
                                       event(1101), event(999)])}])
        cache = damage_done.DamageDoneCache(self.directory, client)
        row, = evaluate(cache, wave(1000, 1010))
        self.assertEqual(row['status'], 'evidence_found')
        hit, = row['events']
        self.assertEqual(hit['event'], event(1015))
        self.assertEqual(hit['msFromMechanicCompletion'], 15)
        self.assertEqual(hit['jsonPointer'], '/data/reportData/report/w0/data/3')
        self.assertFalse(damage_done.matches(event(1015, sourceID=8), {'playerCast': {'sourceID': 2, 'timestamp': 1010}},
                                           {'sourceID': 10, 'timestamp': 1000}, EFFECT))

    def test_overlap_leaves_single_event_unassigned_to_either_candidate(self):
        hit = event(1050)
        client = Client([{'w0': section([hit]), 'w1': section([hit])}])
        cache = damage_done.DamageDoneCache(self.directory, client)
        rows = evaluate(cache, wave(1000, 975), wave(1020, 1010))
        self.assertEqual([r['status'] for r in rows], ['no_evidence', 'no_evidence'])
        self.assertEqual([len(r['ambiguousEvents']) for r in rows], [1, 1])
        self.assertEqual([r['events'] for r in rows], [[], []])

    def test_missing_cache_failed_query_and_then_empty_result(self):
        offline = damage_done.DamageDoneCache(self.directory)
        self.assertEqual(evaluate(offline, wave(1000, 975))[0]['status'], 'not_collected')
        client = Client([ValueError('query failed'), {'w0': section()}])
        online = damage_done.DamageDoneCache(self.directory, client)
        self.assertEqual(evaluate(online, wave(1000, 975))[0]['status'], 'collection_failed')
        self.assertEqual(evaluate(offline, wave(1000, 975))[0]['status'], 'not_collected')
        self.assertEqual(evaluate(online, wave(1000, 975))[0]['status'], 'no_evidence')
        self.assertEqual(evaluate(online, wave(1000, 975))[0]['status'], 'no_evidence')
        self.assertEqual(len(client.calls), 2)

    def test_pagination_resumes_only_unfinished_window_and_deduplicates(self):
        hit = event(1050)
        client = Client([{'w0': section([hit], 1050), 'w1': section()}, {'w0': section([hit])}])
        cache = damage_done.DamageDoneCache(self.directory, client)
        left, right = evaluate(cache, wave(1000, 975), wave(1500, 1475))
        self.assertEqual([left['status'], right['status']], ['evidence_found', 'no_evidence'])
        self.assertEqual(len(left['events']), 1)
        self.assertEqual(client.calls[1][1], {'code': 'test', 'fight': 11, 'w0Source': 2,
                                              'w0Start': 1050, 'w0End': 1300})
        self.assertEqual(evaluate(cache, wave(1000, 975), wave(1500, 1475)), [left, right])
        self.assertEqual(len(client.calls), 2)

    def test_failed_later_page_does_not_publish_partial_window(self):
        client = Client([{'w0': section([event(1050)], 1050), 'w1': section()}, OSError('offline')])
        cache = damage_done.DamageDoneCache(self.directory, client)
        rows = evaluate(cache, wave(1000, 975), wave(1500, 1475))
        self.assertEqual([r['status'] for r in rows], ['collection_failed', 'no_evidence'])
        self.assertFalse(cache.index_path(SCOPE, (2, 900, 1300)).exists())

    def test_cached_window_is_scoped_to_report_revision(self):
        client = Client([{'w0': section()}])
        cache = damage_done.DamageDoneCache(self.directory, client)
        evaluate(cache, wave(1000, 975))
        offline = damage_done.DamageDoneCache(self.directory)
        self.assertEqual(offline.load(('test', 11, 2), [(2, 900, 1300)])[(2, 900, 1300)][0], 'not_collected')


def import_cohort(cache):
    combined = EXPERIMENTS / 'arc-lightning-reflection-cohort'
    previous = EXPERIMENTS / 'arc-lightning-wcl-v2'
    pairs = [(previous / 'damage-done-request.json', previous / 'damage-done-response.json')]
    pairs.extend((path, path.with_name(path.name.replace('-request', '-response')))
                 for path in sorted(combined.glob('team-*-request.json')))
    if len(pairs) != 6 or not all(path.is_file() for pair in pairs for path in pair):
        return False
    for request, response in pairs:
        cache.import_response(p13.read_json(request), response.read_bytes())
    return True


def replay_cohort(output, cache):
    read_json = p13.read_json
    samples = read_json(ROOT / 'phase14/samples.json')
    spec = next(spec for spec in read_json(ROOT / 'phase13/mechanics.json')['2140'] if spec['key'] == 'arc')

    def scoped_json(path):
        if path == ROOT / 'phase13/mechanics.json':
            return {'2140': [spec]}
        if path == ROOT / 'phase13/samples.json':
            return samples
        return read_json(path)

    for phase, run, kwargs in (('phase13', p13.run, {'write_guide': False}), ('phase14', p14.run, {})):
        destination = output / phase
        destination.mkdir(parents=True)
        with (patch.object(p13, 'read_json', scoped_json),
              patch.object(skills, 'AURAS', skills.AURAS.copy()),
              patch.object(skills, 'CAST_TO_AURA', skills.CAST_TO_AURA.copy()),
              patch.object(skills, 'RECOVERY', skills.RECOVERY.copy()),
              patch('urllib.request.OpenerDirector.open', side_effect=AssertionError('Offline replay'))):
            run(destination, effect_cache=cache, **kwargs)


class DamageDoneReplayTests(unittest.TestCase):
    def test_five_cached_reports_reach_both_structured_outputs(self):
        samples = p13.read_json(ROOT / 'phase14/samples.json')
        if not all((ROOT / sample['pulls']['2140'] / 'fights.json').is_file() for sample in samples):
            self.skipTest('Requires the five offline Arc Lightning reports')
        with TemporaryDirectory() as directory:
            output = Path(directory)
            client = Client([])
            cache = damage_done.DamageDoneCache(output / 'cache', client)
            if not import_cohort(cache):
                self.skipTest('Requires existing independent DamageDone responses')
            replay_cohort(output, cache)
            self.assertEqual(client.calls, [])
            expected = p13.read_json(EXPERIMENTS / 'arc-lightning-reflection-cohort/verification.json')
            prior = {(case['team'], case['round']): case for case in expected['cases']}
            phase13 = p13.read_json(output / 'phase13/dungeon-input.json')['samples']
            phase14 = p13.read_json(output / 'phase14/cohort-summary.json')['teams']
            counts = Counter()
            for left, right in zip(phase13, phase14, strict=True):
                rounds13 = left['bosses']['2140']['mechanics']['arc']['responseRounds']
                rounds14 = right['bosses']['2140']['mechanics']['arc']['rounds']
                for wave13, wave14 in zip(rounds13, rounds14, strict=True):
                    self.assertEqual(wave13, {'round': wave14['round'], **wave14['responseAnalysis']})
                    counts['rounds'] += 1
                    counts['incomingDamage'] += len(wave13['damageRefs'])
                    for candidate in wave13['candidates']:
                        case = prior.pop((left['id'], wave13['round']))
                        evidence = candidate['damageDoneEvidence']
                        self.assertEqual([hit['event'] for hit in evidence['events']],
                                         [hit['rawEvent'] for hit in case['reflectionDamage']])
                        self.assertFalse(evidence['ambiguousEvents'])
                        counts[evidence['status']] += 1
                        for hit in evidence['events']:
                            raw = p13.read_json(Path(hit['rawFile']))
                            for part in hit['jsonPointer'].strip('/').split('/'):
                                raw = raw[int(part)] if isinstance(raw, list) else raw[part]
                            self.assertEqual(raw, hit['event'])
            self.assertFalse(prior)
            self.assertEqual(counts, {'rounds': 73, 'incomingDamage': 202, 'evidence_found': 17, 'no_evidence': 4})
