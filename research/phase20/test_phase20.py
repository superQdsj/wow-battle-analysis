"""Reproducibility and invariant tests for Phase 20 Subtlety Rogue micro-operation study."""
from __future__ import annotations

import json
import unittest

from battle_analysis import paths
from research.phase20.loader import EXPLORATION_2139_CODES, HOLDOUT_2139_CODES
from research.phase20.run_analysis import (
    EVIDENCE_PATH,
    build_buff_intervals,
    run_all,
)


class TestBuffIntervalHelper(unittest.TestCase):
    def test_closes_open_buff_at_end_ms(self) -> None:
        events = [
            {"timestamp": 1000, "abilityGameID": 1966, "targetID": 7, "type": "applybuff"},
            {"timestamp": 5000, "abilityGameID": 1966, "targetID": 7, "type": "removebuff"},
            {"timestamp": 8000, "abilityGameID": 1966, "targetID": 7, "type": "applybuff"},
        ]
        ivs = build_buff_intervals(events, 1966, target_id=7, end_ms=10000)
        self.assertEqual(ivs, [(1000, 5000), (8000, 10000)])

    def test_party_wide_buff_tracking(self) -> None:
        events = [
            {"timestamp": 2000, "abilityGameID": 31821, "targetID": 3, "type": "applybuff"},
            {"timestamp": 9000, "abilityGameID": 31821, "targetID": 3, "type": "removebuff"},
        ]
        ivs = build_buff_intervals(events, 31821, target_id=None, end_ms=12000)
        self.assertEqual(ivs, [(2000, 9000)])


class TestPhase20Findings(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not (paths.wcl_cache() / "1fPnAdcbGTBJk28C-11-2139-auto" / "fights.json").is_file():
            raise unittest.SkipTest("Requires the offline WCL caches under data/wcl")
        cls.res = run_all()

    def test_dataset_split_integrity(self) -> None:
        ds = self.res["dataset"]
        self.assertEqual(ds["total_unique_pulls"], 34)
        self.assertEqual(ds["exploration_2139_pulls"], 11)
        self.assertEqual(ds["holdout_2139_pulls"], 8)
        self.assertEqual(ds["other_3boss_pulls"], 15)
        self.assertEqual(ds["unique_rogues_all_34"], 17)
        self.assertEqual(ds["unseen_new_rogues_in_holdout_2139"], 6)
        self.assertEqual(len(EXPLORATION_2139_CODES & HOLDOUT_2139_CODES), 0)

    def test_finding_1_evasion_magic_dr(self) -> None:
        f1 = self.res["finding_1_evasion_magic_dr"]
        self.assertEqual(f1["paired_comparisons"], 35)
        self.assertEqual(f1["positive_pairs"], 35)
        self.assertAlmostEqual(f1["median_implied_dr_pct"], 20.0, delta=0.5)
        # Holdout replication
        hold = f1["by_split_2139"]["holdout"]
        self.assertGreaterEqual(hold["pairs"], 5)
        self.assertGreaterEqual(hold["median_implied_dr_pct"], 18.0)

    def test_finding_2_drain_fluids_cancel(self) -> None:
        f2 = self.res["finding_2_drain_fluids_cancel"]
        self.assertEqual(f2["rogue_total_instances"], 11)
        self.assertEqual(f2["non_boss_death_instances"], 10)
        self.assertEqual(f2["vanish_1tick"], 5)
        self.assertEqual(f2["cloak_1tick"], 3)
        self.assertEqual(f2["no_cancel_4tick"], 2)
        four_tick = [x for x in f2["instances"] if x["ticks"] == 4]
        self.assertEqual(len(four_tick), 2)
        for inst in four_tick:
            self.assertIn("cache_dir", inst)
            self.assertIsNotNone(inst["first_100pct_heal_event"])
            self.assertLess(inst["time_to_100pct_hp_ms"], 2000)

    def test_finding_3_shuriken_toss_weave(self) -> None:
        f3 = self.res["finding_3_shuriken_toss_weave"]
        self.assertEqual(f3["total_shuriken_toss_casts"], 54)
        self.assertEqual(f3["after_sectech_count"], 53)
        self.assertEqual(f3["before_cdg_count"], 54)
        self.assertEqual(f3["sectech_x_cdg_slot_total"], 219)
        self.assertEqual(f3["sectech_x_cdg_top3_total"], 207)
        self.assertEqual(len(f3["no_sd_counterexamples"]), 4)
        st_slot = f3["slot_comparison"]["Shuriken Toss"]
        ss_slot = f3["slot_comparison"]["Shadowstrike"]
        self.assertEqual(ss_slot["ss_later_in_sd_pct"], 90.0)
        self.assertEqual(ss_slot["avg_distinct_spells_in_sd"], 4.45)
        self.assertGreater(st_slot["in_sb_pct"], 45.0)
        self.assertLess(ss_slot["in_sb_pct"], 15.0)
        self.assertEqual(st_slot["app_aa_within_400ms_pct"], 100.0)
        self.assertEqual(st_slot["rem_silst_pct"], 0.0)
        # Holdout replication
        self.assertGreaterEqual(f3["by_split_2139"]["holdout"]["casts"], 3)

    def test_finding_4_gilded_cloak_immune(self) -> None:
        f4 = self.res["finding_4_gilded_cloak_immune"]
        self.assertEqual(f4["cloak_rounds_total"], 8)
        self.assertEqual(f4["pre_cast_count"], 8)
        self.assertEqual(f4["zero_damage_immune_count"], 8)
        self.assertEqual(f4["non_truncated_immune_count"], 7)
        self.assertEqual(f4["truncated_immune_count"], 1)

    def test_finding_5_shadow_blades_sync(self) -> None:
        sb = self.res["finding_5_cd_and_shadowstep"]["shadow_blades"]
        self.assertEqual(sb["total_casts"], 85)
        self.assertEqual(sb["voracious_heart_synced_2s"], 85)
        self.assertEqual(sb["potion_synced_5s"], 18)
        self.assertEqual(sb["potion_total_casts"], 22)
        long_holds = sb["golden_serpent_long_hold_gt105s"]
        self.assertEqual(len(long_holds), 6)
        self.assertTrue(all(x["synced_with_pot"] for x in long_holds))

    def test_negative_finding_feint_vs_sd(self) -> None:
        nf = self.res["negative_finding_feint_vs_sd"]
        self.assertEqual(nf["total_feints"], 372)
        self.assertEqual(nf["feints_in_sd"], 154)
        self.assertLess(abs(nf["z_score"]), 1.0)

    def test_evidence_json_matches_live_run(self) -> None:
        with open(EVIDENCE_PATH, "r", encoding="utf-8") as fh:
            saved = json.load(fh)
        self.assertEqual(saved["dataset"], self.res["dataset"])
        self.assertEqual(
            saved["finding_1_evasion_magic_dr"]["median_implied_dr_pct"],
            self.res["finding_1_evasion_magic_dr"]["median_implied_dr_pct"],
        )


if __name__ == "__main__":
    unittest.main()
