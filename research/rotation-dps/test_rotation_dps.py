#!/usr/bin/env python3
"""Unit and integrity tests for Phase 8 DPS benchmark & ablation study."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys
import unittest

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

_PHASE8_DIR = Path(__file__).resolve().parent


def _load_mod(name: str, path: Path):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


cfg_mod = _load_mod("phase8_configs", _PHASE8_DIR / "configs.py")
run_mod = _load_mod("phase8_run_experiments", _PHASE8_DIR / "run_experiments.py")


class TestPhase8ConfigsAndFrozenIntegrity(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.gen, cls.vp = cfg_mod.load_phase7_modules()
        cls.policy, cls.policy_digest = cls.gen.load_and_verify_frozen_policy()

    def test_frozen_policy_and_holdout_hashes_intact(self) -> None:
        self.assertEqual(self.policy["policy_version"], "1.0.0")
        self.assertEqual(self.policy["freeze_status"], "frozen")
        self.assertEqual(self.policy_digest, self.gen.FROZEN_POLICY_SHA256)
        holdout_sha = self.gen.sha256_file(run_mod.HOLDOUT_MANIFEST_PATH)
        self.assertEqual(holdout_sha, run_mod.FROZEN_HOLDOUT_SHA256)

    def test_all_specs_render_cleanly_within_86_marker_cap(self) -> None:
        all_specs = cfg_mod.build_benchmark_specs() + cfg_mod.build_exploration_specs() + cfg_mod.build_ablation_specs()
        seen_ids = set()
        for spec in all_specs:
            self.assertNotIn(spec.exp_id, seen_ids, f"Duplicate exp_id: {spec.exp_id}")
            seen_ids.add(spec.exp_id)
            prof_240, _, exec_lines, _ = cfg_mod.render_experiment_profile(
                self.gen,
                self.policy,
                self.policy_digest,
                spec,
                scenario=cfg_mod.SCENARIO_240S,
                iterations=1001,
                seed=cfg_mod.PRIMARY_SEED,
            )
            self.assertLessEqual(exec_lines, 85, f"{spec.exp_id} exceeds SimC 86-line marker cap ({exec_lines})")
            self.assertIn("vary_combat_length=0", prof_240)
            self.assertIn("deterministic=1", prof_240)
            self.assertIn("threads=1", prof_240)

            prof_100m, _, _, _ = cfg_mod.render_experiment_profile(
                self.gen,
                self.policy,
                self.policy_digest,
                spec,
                scenario=cfg_mod.SCENARIO_100M_HP,
                iterations=1001,
                seed=cfg_mod.PRIMARY_SEED,
            )
            self.assertIn("fixed_time=0", prof_100m)
            self.assertIn("override.target_health=100000000", prof_100m)
            self.assertIn("max_time=2400", prof_100m)

    def test_simulation_hypotheses_strictly_tagged_non_empirical(self) -> None:
        # Verify Phase 8 added rules (C2, C3, D4) are tagged simulation_experiment_hypothesis
        by_id = {s.exp_id: s for s in cfg_mod.build_ablation_specs()}
        for eid in ("C2_min_gcd060_sht5", "C3_min_gcd060_off_antideadlock_cd", "D4_res_blades_no_cd035_dyn"):
            _, strat_lines, _, _ = cfg_mod.render_experiment_profile(
                self.gen,
                self.policy,
                self.policy_digest,
                by_id[eid],
                scenario=cfg_mod.SCENARIO_240S,
                iterations=1001,
                seed=cfg_mod.PRIMARY_SEED,
            )
            sim_hyp_lines = [l for l in strat_lines if l["provenance"] == cfg_mod.SIM_HYP_PROVENANCE]
            self.assertGreaterEqual(len(sim_hyp_lines), 1, f"{eid} must tag added rule as simulation_experiment_hypothesis")

    def test_exploration_and_confirmation_seeds_disjoint(self) -> None:
        self.assertNotIn(cfg_mod.EXPLORATION_SEED, cfg_mod.BENCHMARK_SEEDS)
        self.assertNotIn(cfg_mod.EXPLORATION_SEED, cfg_mod.CONFIRMATION_SEEDS)


class TestPhase8StatisticalHelpers(unittest.TestCase):
    def test_percentile_and_summary(self) -> None:
        vals = [float(i) for i in range(1, 101)]
        s = run_mod.summarize_samples(vals)
        self.assertEqual(s["n"], 100)
        self.assertAlmostEqual(s["mean"], 50.5, places=2)
        self.assertAlmostEqual(s["p50"], 50.5, places=2)
        self.assertEqual(s["min"], 1.0)
        self.assertEqual(s["max"], 100.0)

    def test_welch_compare(self) -> None:
        cmp_res = run_mod.welch_compare(210000.0, 200.0, 200000.0, 200.0)
        self.assertAlmostEqual(cmp_res["delta_dps"], 10000.0, places=2)
        self.assertAlmostEqual(cmp_res["rel_pct"], 105.0, places=3)
        self.assertTrue(cmp_res["significant_p001"])


class TestPhase8CommittedScorecard(unittest.TestCase):
    def test_scorecard_meets_all_acceptance_criteria(self) -> None:
        sc_path = _PHASE8_DIR / "scorecard.json"
        if not sc_path.exists():
            self.fail(f"Missing committed scorecard: {sc_path}")
        sc = json.loads(sc_path.read_text(encoding="utf-8"))

        self.assertEqual(sc["frozen_policy_version"], "1.0.0")
        self.assertEqual(sc["frozen_policy_sha256"], cfg_mod.load_phase7_modules()[0].FROZEN_POLICY_SHA256)
        self.assertEqual(sc["frozen_holdout_manifest_sha256"], run_mod.FROZEN_HOLDOUT_SHA256)

        ic = sc["integrity_checks"]
        self.assertEqual(ic["max_folded_marker_rows"], 0)
        self.assertTrue(ic["all_100m_hp_iterations_killed_target"])
        self.assertEqual(ic["e5_factorial_equivalence_abs_diff_240s_dps"], 0.0)
        self.assertEqual(ic["e5_factorial_equivalence_abs_diff_100m_dps"], 0.0)

        # 5 standard benchmarks in both scenarios with >= 3,000 pooled iterations
        for sc_id in ("fixed_240s", "fixed_100m_hp"):
            bmap = sc["benchmarks"][sc_id]
            self.assertEqual(len(bmap), 5)
            for bid, bval in bmap.items():
                self.assertEqual(bval["primary_seed_run"]["dps"]["n"], 1000)
                self.assertEqual(bval["multi_seed_pooled"]["total_effective_iterations"], 3000)
                if sc_id == "fixed_100m_hp":
                    self.assertTrue(bval["primary_seed_run"]["ttk"]["all_iterations_killed_target"])
                    self.assertTrue(bval["multi_seed_pooled"]["all_seeds_zero_truncation"])

        # All 7 ablation groups A-G present
        for grp in ("exp_a", "exp_b", "exp_c", "exp_d", "exp_e", "exp_f", "exp_g"):
            self.assertIn(grp, sc["ablations"])
            self.assertGreaterEqual(len(sc["ablations"][grp]), 4)


if __name__ == "__main__":
    unittest.main()
