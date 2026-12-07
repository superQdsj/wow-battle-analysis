"""Tests for continuation isolation, causal dispatch and experiment plumbing."""
from dataclasses import asdict
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from experiment import DEV, HOLDOUT, PROJECT, compare, digest, render
from policy import ARCHIVE, DEFAULT, GENES, make
from priming import context
from protocol import CONFIRM, FINAL, SEEDS
from robust import EXTRA
from validate import APL, FREEZE, compare_batch, frozen_scenes
from waves import WAVES, reactive


class ContinuationTests(unittest.TestCase):
    def test_old_research_and_v2_bytes_are_frozen(self):
        v1 = json.loads((PROJECT / "freeze.json").read_text())
        v2 = json.loads(FREEZE.read_text())
        self.assertEqual(v1["candidate_sha256"], digest(ARCHIVE.encode()))
        self.assertEqual(v2["archive_v1_sha256"], v1["candidate_sha256"])
        self.assertEqual(v2["candidate_sha256"], digest(APL.read_bytes()))
        self.assertEqual(v2["holdout"], frozen_scenes())
        self.assertEqual(v2["seeds"], list(SEEDS))

    def test_held_out_environments_differ_from_used_environments(self):
        for probe in FINAL.values():
            self.assertNotIn(probe, list((CONFIRM | EXTRA | WAVES | DEV | HOLDOUT).values()))
        self.assertEqual(len(FINAL), len({str(asdict(v)) for v in FINAL.values()}))

    def test_grammar_and_render_contain_only_rotational_actions(self):
        for group, choices in GENES.items():
            for choice in choices:
                apl = make(DEFAULT | {group: choice})
                self.assertNotIn("fight_remains", apl)
                self.assertNotIn("raid_event.", apl)
                self.assertTrue(render(FINAL["s144"], apl, SEEDS[0], 100))

    def test_context_dispatch_does_not_import_default_behavior(self):
        apl = context(ARCHIVE, ARCHIVE, ARCHIVE)
        self.assertEqual(apl.count("actions=auto_attack"), 1)
        self.assertIn("name=single_policy,if=active_enemies<=1", apl)
        self.assertIn("name=duo_policy,if=active_enemies=2", apl)
        self.assertIn("name=pack_policy,if=active_enemies>=3", apl)
        self.assertIn("name=single_prime,if=", apl)

    def test_wave_state_only_responds_to_observed_events(self):
        apl = reactive(context(ARCHIVE, ARCHIVE, ARCHIVE), 7, 3, 0)
        self.assertIn("active_enemies>variable.prev_enemies&variable.prev_enemies>0", apl)
        self.assertIn("time-variable.blade_recharging_at>7", apl)
        self.assertNotIn("raid_event.", apl)
        self.assertNotIn("target.time_to_die", apl)
        self.assertNotIn("fight_remains", apl)
        first_history = apl.index("name=prev_enemies,value=active_enemies")
        self.assertGreater(first_history, apl.index("name=fresh_pack,value="))

    def test_comparison_keeps_fixed_health_timing(self):
        common = {
            "seed": 3, "scenario": "h116", "settings": {}, "iterations": 100,
            "stats": {}, "combatant_sha256": "same", "binary_sha256": "same",
            "environment_sha256": "same", "dps": {"mean": 100, "se": 1.0},
            "duration": {"mean": 800, "se": 8.0},
        }
        a = common | {"strategy": "v2"}
        b = common | {"strategy": "community", "duration": {"mean": 790, "se": 9.0}}
        self.assertEqual(compare([a], [b])["delta"], 0)
        self.assertEqual(compare_batch([a, b], ["h116"], 2.4)["h116"]["v2"]["ttk"]["delta"], 10)


if __name__ == "__main__":
    unittest.main()
