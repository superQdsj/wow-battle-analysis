"""Offline regression tests for the fair comparison and freeze boundaries."""
from dataclasses import asdict
import json
import unittest

from experiment import DEV, HOLDOUT, HOLDOUT_SEEDS, PROJECT, compare, digest, render
from qualification import two_targets
from refine import DEFAULT as REFINE_DEFAULT, mutate
from search import DEFAULT as SEARCH_DEFAULT, build
from targeted import DEFAULT as TARGETED_DEFAULT, modify


class ResearchTests(unittest.TestCase):
    def setUp(self):
        self.apl = (PROJECT / "apls/independent.simc").read_text()
        self.control = (PROJECT / "apls/community.simc").read_text()

    def test_same_environment_inputs(self):
        for case in (DEV["single"], HOLDOUT["health"], HOLDOUT["waves"]):
            a = render(case, self.apl, 192, 100)
            b = render(case, self.control, 192, 100)
            self.assertEqual(a.removesuffix(self.apl), b.removesuffix(self.control))
            self.assertNotIn("\nactions=", b)

    def test_apl_cannot_change_character_or_simulation_options(self):
        for invalid in ("race=orc", "input=foreign.simc", "raid_events=adds", "override.target_health=1"):
            with self.assertRaises(ValueError):
                render(DEV["single"], invalid, 1, 100)

    def test_frozen_bytes_and_protocol(self):
        data = json.loads((PROJECT / "freeze.json").read_text())
        self.assertEqual(data["candidate_sha256"], digest(self.apl.encode()))
        self.assertEqual(data["community_sha256"], digest(self.control.encode()))
        self.assertEqual(data["holdout"], {key: asdict(s) for key, s in HOLDOUT.items()})
        self.assertEqual(data["holdout_seeds"], list(HOLDOUT_SEEDS))
        self.assertNotIn("fight_remains", self.apl)
        self.assertNotIn("raid_event.", self.apl)
        self.assertNotIn("target.time_to_die", self.apl)

    def test_development_suites_default_is_identity(self):
        start = (PROJECT / "apls/exploration-start.simc").read_text()
        self.assertNotEqual(start, self.apl)
        initial = build(SEARCH_DEFAULT)
        self.assertEqual(mutate(initial, REFINE_DEFAULT), initial)
        self.assertEqual(modify(initial, TARGETED_DEFAULT), initial)

    def test_two_target_factor_identity_and_changes(self):
        self.assertEqual(two_targets(self.apl, 1, 1, 1), self.apl)
        self.assertNotEqual(two_targets(self.apl, 0, 1, 1), self.apl)
        self.assertNotEqual(two_targets(self.apl, 1, 0, 1), self.apl)
        self.assertNotEqual(two_targets(self.apl, 1, 1, 0), self.apl)

    def test_compare_rejects_a_b_stat_divergence(self):
        row = {
            "seed": 3, "scenario": "test", "settings": {}, "iterations": 100, "stats": {},
            "combatant_sha256": "same", "binary_sha256": "same", "environment_sha256": "same",
            "dps": {"mean": 100, "se": 1},
        }
        with self.assertRaises(ValueError):
            compare([row], [row | {"combatant_sha256": "changed"}])
        self.assertEqual(compare([row], [row])["delta"], 0)


if __name__ == "__main__":
    unittest.main()
