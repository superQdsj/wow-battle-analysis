"""battle_analysis.mitigation: Buff-signature damage reduction inference."""
import json
import unittest

from battle_analysis import buffs, mitigation, paths, skills
from battle_analysis.collector import read_sample
from battle_analysis.events import Pull


def hit(timestamp, unmitigated, taken, absorbed=0, hit_type=1):
    return {'timestamp': timestamp, 'hitType': hit_type, 'unmitigatedAmount': unmitigated,
            'amount': taken - absorbed, 'absorbed': absorbed, 'ref': f'damage-taken-01.json#/{timestamp}'}


class SyntheticTests(unittest.TestCase):
    def test_recovers_a_known_multiplicative_reduction(self):
        # Base mitigation 40%; the focal Buff reduces by 25% on top; a second Buff (labelled) by 50%.
        spans = {'focal': [(100, 199)], 'other': [(150, 400)]}
        hits = [hit(50, 1000, 600), hit(60, 1000, 600),            # baseline ()
                hit(120, 1000, 450), hit(130, 1000, 450),          # (focal,)
                hit(160, 1000, 225),                               # (focal, other)
                hit(300, 1000, 300),                               # (other,)
                hit(310, 1000, 300, absorbed=300),                 # absorbs count as taken
                hit(70, 1000, 0, hit_type=0), hit(80, 0, 0)]       # immunity and missing unmitigated ignored
        groups = mitigation.group_by_signature(hits, spans)
        self.assertEqual(sorted(groups), [(), ('focal',), ('focal', 'other'), ('other',)])
        estimates = mitigation.paired_estimates(groups, 'focal')
        self.assertEqual([row['baseline'] for row in estimates], [(), ('other',)])
        for row in estimates:
            self.assertAlmostEqual(row['impliedReduction'], 0.25)
        summary = mitigation.summarize(estimates)
        self.assertEqual((summary['pairs'], summary['positive']), (2, 2))
        self.assertAlmostEqual(summary['median'], 0.25)
        self.assertEqual(mitigation.summarize([])['median'], None)

    def test_hit_type_filter_is_explicit(self):
        hits = [hit(10, 1000, 500, hit_type=2)]
        self.assertEqual(mitigation.group_by_signature(hits, {}), {})
        self.assertEqual(len(mitigation.group_by_signature(hits, {}, hit_types=None)[()]), 1)

    def test_unestimable_and_zero_residual_baselines_do_not_divide_by_zero(self):
        # Baseline fully mitigated (100%, residual damage = 0) cannot identify additional reduction.
        self.assertIsNone(mitigation.implied_reduction(1.0, 1.0))
        self.assertIsNone(mitigation.implied_reduction(0.5, 1.0))
        self.assertIsNone(mitigation.implied_reduction(0.5, 1.2))
        self.assertIsNone(mitigation.implied_reduction(float('nan'), 0.4))
        self.assertIsNone(mitigation.implied_reduction(0.4, float('inf')))
        self.assertIsNone(mitigation.observed_mitigation(hit(10, float('nan'), 100)))
        self.assertIsNone(mitigation.observed_mitigation(hit(10, -50, 10)))

        spans = {'focal': [(100, 200)], 'immune': [(0, 250)]}
        hits = [hit(50, 1000, 0),    # baseline ('immune',) -> 100% mitigated, unestimable
                hit(150, 1000, 0),   # ('focal', 'immune') -> 100% mitigated
                hit(300, 1000, 600), # baseline () -> 40% mitigated
                hit(350, 1000, 450)] # only if focal were active; here no focal pair for ()
        groups = mitigation.group_by_signature(hits, spans)
        self.assertEqual(mitigation.paired_estimates(groups, 'focal'), [])
        # summarize ignores None impliedReduction entries if passed manually
        summary = mitigation.summarize([{'impliedReduction': None}, {'impliedReduction': 0.2}])
        self.assertEqual(summary['pairs'], 1)
        self.assertAlmostEqual(summary['median'], 0.2)


MAGIC_AOE = {2139: 1311988, 2143: 1303267}   # Serpentine Gust, Gilded Destruction
CASTER_ONLY = {31821}                         # Aura Mastery is logged on the paladin only


class RealLogTests(unittest.TestCase):
    """Real +24 cohort pulls; reviewed auras are labelled, every other Buff is an unlabelled modifier."""

    def estimates(self, spec, focal):
        rows = []
        for sample in json.loads(paths.KINGS_REST_COHORT.read_bytes()):
            for boss, mechanic in MAGIC_AOE.items():
                directory = paths.resolve(sample['pulls'][str(boss)])
                if not (directory / 'fights.json').is_file():
                    self.skipTest('Requires the cached +24 cohort pulls')
                view = Pull(read_sample(directory, sample, boss))
                player = next(actor for actor, info in view.party.items() if info['spec'] == spec)
                spans = {}
                for interval in buffs.buff_intervals(
                        [e for e in view.party_buffs() if e['abilityGameID'] in skills.AURAS
                         and (e['targetID'] == player or e['abilityGameID'] in CASTER_ONLY)],
                        key=('targetID', 'abilityGameID')):
                    spans.setdefault(str(interval['abilityID']), []).extend(
                        buffs.active_spans([interval], window_end=view.end))
                hits = [e for e in view.streams['damage-taken'] if e['type'] == 'damage'
                        and e['targetID'] == player and e['abilityGameID'] == mechanic]
                rows += mitigation.paired_estimates(mitigation.group_by_signature(hits, spans), str(focal))
        return mitigation.summarize(rows)

    def test_absorb_shield_has_no_median_reduction(self):
        """Anti-Magic Shell only absorbs and absorbed damage counts as taken: median near zero."""
        summary = self.estimates('Blood', 48707)
        self.assertGreaterEqual(summary['pairs'], 10)
        self.assertLess(abs(summary['median']), 0.05)

    def test_personal_reduction_is_detected_for_a_non_rogue(self):
        """Astral Shift (Elemental Shaman): every pair positive and far above the absorb control."""
        summary = self.estimates('Elemental', 108271)
        self.assertGreaterEqual(summary['pairs'], 5)
        self.assertEqual(summary['positive'], summary['pairs'])
        self.assertGreater(summary['median'], 0.3)


if __name__ == '__main__':
    unittest.main()
