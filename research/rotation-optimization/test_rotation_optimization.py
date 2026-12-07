"""Automated integrity, fairness, isolation, and smoke verification tests for Phase 8.5."""

from __future__ import annotations

import hashlib
import json
import sys
import unittest
from pathlib import Path

OPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = OPT_DIR.parent.parent
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(OPT_DIR))

from sim_harness import SIMC_BIN, Scenario, run_sim, welch_test

APL_IND = OPT_DIR / "apls" / "opt_independent_v1.simc"
APL_PRAC = OPT_DIR / "apls" / "opt_practical_mplus_v1.simc"
RESULTS_JSON = OPT_DIR / "verification-results.json"

APL_V2_IND = OPT_DIR / "apls" / "opt_independent_v2.simc"
APL_V2_PRAC = OPT_DIR / "apls" / "opt_practical_mplus_v2.simc"
V2_RESULTS_JSON = OPT_DIR / "v2-verification-results.json"
V2_OPT_LOG_JSON = OPT_DIR / "v2-optimizer-log.json"
V2_WCL_JSON = OPT_DIR / "wcl-v2-crosscheck.json"

PHASE4_POLICY = REPO_ROOT / "research" / "rotation-policy" / "policy.json"
PHASE4_POLICY_SHA256 = "4f34c60a5e35208be3360fb9242fa7bd69d8da7f9d53e08f74602b7e58d2ffab"
PHASE5_MANIFEST = REPO_ROOT / "research" / "rotation-replay" / "holdout-manifest.json"
PHASE5_MANIFEST_SHA256 = "3408ce022c12e7356229d587f0192a7913556be4e6fb8a9a72bd97da70f27fc2"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class TestPhase85RotationOptimization(unittest.TestCase):
    def test_historical_frozen_artifacts_untouched(self) -> None:
        self.assertEqual(_sha256(PHASE4_POLICY), PHASE4_POLICY_SHA256)
        self.assertEqual(_sha256(PHASE5_MANIFEST), PHASE5_MANIFEST_SHA256)

    def test_frozen_apls_independence_and_marker_budget(self) -> None:
        data = json.loads(RESULTS_JSON.read_text(encoding="utf-8"))
        meta = data["metadata"]
        self.assertEqual(_sha256(APL_IND), meta["opt_independent_v1_sha256"])
        self.assertEqual(_sha256(APL_PRAC), meta["opt_practical_mplus_v1_sha256"])

        for path in (APL_IND, APL_PRAC):
            text = path.read_text(encoding="utf-8")
            exec_lines = [l.strip() for l in text.splitlines() if l.strip() and not l.strip().startswith("#")]
            # Must stay well below SimC's 86-line single-character marker folding limit
            self.assertLess(len(exec_lines), 80, f"{path.name} has {len(exec_lines)} executable lines")
            # Zero community fallback sublists allowed
            lowered = text.lower()
            self.assertNotIn("z_comm", lowered)
            self.assertNotIn("fallback_community", lowered)
            self.assertNotIn("community_fallback", lowered)

    def test_verification_results_completeness_and_invariants(self) -> None:
        data = json.loads(RESULTS_JSON.read_text(encoding="utf-8"))
        # Suite 1: Official Phase 8 sync
        for sc_name in ("fixed_240s", "fixed_100m_hp"):
            s1 = data["suite1_phase8_sync"][sc_name]
            self.assertEqual(s1["pooled"]["B0_community"]["n_total"], 3000)
            self.assertEqual(s1["pooled"]["OPT_independent_v1"]["n_total"], 3000)
            self.assertEqual(s1["pooled"]["OPT_practical_mplus_v1"]["n_total"], 3000)
            self.assertGreater(s1["welch_ind_vs_comm"]["diff_dps"], 7000.0)
            self.assertGreater(s1["welch_prac_vs_comm"]["diff_dps"], 7000.0)
            self.assertLess(s1["welch_ind_vs_comm"]["p_value"], 1e-100)
            if sc_name == "fixed_100m_hp":
                for arm in ("B0_community", "OPT_independent_v1", "OPT_practical_mplus_v1"):
                    self.assertGreaterEqual(s1["pooled"][arm]["dmg_min"], 100_000_000)
            for arm_rows in s1["per_seed"].values():
                for row in arm_rows:
                    self.assertEqual(row["non_item_warnings"], [])
                    self.assertEqual(row["folded_markers"], 0)

        # Suite 2: 7 unseen durations/HP all positive
        self.assertEqual(len(data["suite2_unseen_durations_hp"]), 7)
        for name, row in data["suite2_unseen_durations_hp"].items():
            self.assertGreater(row["welch_ind_vs_comm"]["diff_dps"], 5000.0, name)
            self.assertLess(row["welch_ind_vs_comm"]["p_value"], 1e-50, name)

        # Suite 3: 4 unseen builds x 2 scenarios all positive
        self.assertEqual(len(data["suite3_unseen_builds"]), 4)
        for bname, modes in data["suite3_unseen_builds"].items():
            for mode, row in modes.items():
                self.assertGreater(row["welch_ind_vs_comm"]["diff_dps"], 3000.0, f"{bname}/{mode}")
                self.assertLess(row["welch_ind_vs_comm"]["p_value"], 1e-20, f"{bname}/{mode}")

        # Suite 5: bugs=0 fairness check must remain strongly positive
        for sc_name, row in data["suite5_fairness_bugs0"].items():
            self.assertGreater(row["welch_ind_vs_comm"]["diff_dps"], 7000.0, sc_name)
            self.assertLess(row["welch_ind_vs_comm"]["p_value"], 1e-100, sc_name)

        # Suite 6: 12 leave-one-out ablations recorded
        self.assertEqual(len(data["suite6_holdout_ablation"]["ablations"]), 12)

    def test_live_simc_deterministic_smoke_repro(self) -> None:
        self.assertTrue(SIMC_BIN.is_file(), f"Missing SimC binary at {SIMC_BIN}")
        sc = Scenario(name="smoke_240s", fixed_time=1, max_time=240)
        apl_ind = APL_IND.read_text(encoding="utf-8")
        r_comm = run_sim("B0_smoke", None, sc, seed=20270101, effective_iterations=100)
        r_ind = run_sim("IND_smoke", apl_ind, sc, seed=20270101, effective_iterations=100)
        self.assertEqual(r_comm.non_item_warnings, [])
        self.assertEqual(r_ind.non_item_warnings, [])
        self.assertEqual(r_ind.folded_markers, 0)
        w = welch_test(r_ind, r_comm)
        self.assertGreater(w["diff_dps"], 4000.0)

    def test_v2_frozen_apls_independence_and_marker_budget(self) -> None:
        v1_data = json.loads(RESULTS_JSON.read_text(encoding="utf-8"))
        v2_data = json.loads(V2_RESULTS_JSON.read_text(encoding="utf-8"))
        meta = v2_data["metadata"]
        # V1 preserved untouched
        self.assertEqual(meta["opt_independent_v1_sha256"], v1_data["metadata"]["opt_independent_v1_sha256"])
        self.assertTrue(meta["v1_preserved_untouched"])
        # V2 SHA-256 matches frozen files
        self.assertEqual(_sha256(APL_V2_IND), meta["opt_independent_v2_sha256"])
        self.assertEqual(_sha256(APL_V2_PRAC), meta["opt_practical_mplus_v2_sha256"])
        self.assertFalse(meta["community_fallback_used"])

        for path in (APL_V2_IND, APL_V2_PRAC):
            text = path.read_text(encoding="utf-8")
            exec_lines = [l.strip() for l in text.splitlines() if l.strip() and not l.strip().startswith("#")]
            self.assertLess(len(exec_lines), 80, f"{path.name} has {len(exec_lines)} executable lines")
            lowered = text.lower()
            self.assertNotIn("z_comm", lowered)
            self.assertNotIn("fallback_community", lowered)
            self.assertNotIn("community_fallback", lowered)

    def test_v2_verification_results_and_invariants(self) -> None:
        data = json.loads(V2_RESULTS_JSON.read_text(encoding="utf-8"))
        # Suite 1: Official Phase 8 sync (B0 vs v1 vs v2 vs v2_prac)
        for sc_name in ("fixed_240s", "fixed_100m_hp"):
            s1 = data["suite1_official_benchmark_sync"][sc_name]
            self.assertFalse(s1["is_unseen_holdout"])
            for arm in ("B0", "v1_ind", "v2_ind", "v2_prac"):
                self.assertEqual(s1["pooled"][arm]["n_total"], 3000)
                if sc_name == "fixed_100m_hp":
                    self.assertGreaterEqual(s1["pooled"][arm]["dmg_min"], 100_000_000)
            self.assertGreater(s1["v2_vs_B0"]["diff_dps"], 8500.0)
            self.assertGreater(s1["v2_vs_v1"]["diff_dps"], 1500.0)
            self.assertGreater(s1["v2_prac_vs_v1"]["diff_dps"], 1000.0)
            self.assertLess(s1["v2_vs_B0"]["p_value"], 1e-100)
            for arm_rows in s1["per_seed"].values():
                for row in arm_rows:
                    self.assertEqual(row["non_item_warnings"], [])
                    self.assertEqual(row["folded_markers"], 0)

        # Suite 2: 7 brand-new unseen durations/HP all beat both B0 and v1
        s2 = data["suite2_unseen_durations_and_hp"]
        self.assertEqual(len(s2), 7)
        for name, row in s2.items():
            self.assertTrue(row["is_unseen_holdout"])
            self.assertGreater(row["v2_vs_B0"]["diff_dps"], 7000.0, name)
            self.assertGreater(row["v2_vs_v1"]["diff_dps"], 800.0, name)
            self.assertLess(row["v2_vs_B0"]["p_value"], 1e-40, name)

        # Suite 3: 6 unseen builds x 2 durations = 12 unseen cells all positive
        s3 = data["suite3_unseen_builds"]
        self.assertEqual(len(s3), 12)
        for name, row in s3.items():
            self.assertTrue(row["is_unseen_holdout"])
            self.assertGreater(row["v2_vs_B0"]["diff_dps"], 3500.0, name)
            self.assertLess(row["v2_vs_B0"]["p_value"], 1e-20, name)

        # Suite 4: 8 unseen combat styles & multi-target all non-negative vs B0
        s4 = data["suite4_unseen_combat_styles_and_multitarget"]
        self.assertEqual(len(s4), 8)
        for name, row in s4.items():
            self.assertTrue(row["is_unseen_holdout"])
            self.assertGreater(row["v2_vs_B0"]["diff_dps"], 0.0, name)
        # HecticAddCleave 300s fixed from Round 1 negative boundary
        self.assertGreater(s4["v2_hectic_add_cleave_300s"]["v2_vs_B0"]["diff_pct"], 1.0)

        # Suite 5: bugs=0 fairness check strongly positive
        s5 = data["suite5_bugs0_fairness"]
        self.assertEqual(len(s5), 2)
        for name, row in s5.items():
            self.assertGreater(row["v2_vs_B0"]["diff_dps"], 8000.0, name)
            self.assertLess(row["v2_vs_B0"]["p_value"], 1e-100, name)

        # Suite 6: 11 ST ablations + AoE BP adaptive ablation recorded
        s6 = data["suite6_v2_ablation"]
        self.assertEqual(len(s6["st_rules"]), 11)
        self.assertGreater(s6["st_rules"]["NO_ood_apex"]["v2_270s_contribution"]["diff_dps"], 1000.0)
        self.assertGreater(s6["st_rules"]["NO_ood_apex"]["v2_120m_contribution"]["diff_dps"], 800.0)
        self.assertIn("aoe_bp_adaptive", s6)

        # Optimizer & WCL artifacts present and traceable
        opt_log = json.loads(V2_OPT_LOG_JSON.read_text(encoding="utf-8"))
        self.assertGreater(opt_log["sim_jobs"], 400)
        wcl = json.loads(V2_WCL_JSON.read_text(encoding="utf-8"))
        self.assertEqual(len(wcl["encounters"]), 4)
        self.assertGreaterEqual(wcl["combined"]["sub_logs"], 30)

    def test_v2_live_simc_deterministic_smoke_repro(self) -> None:
        self.assertTrue(SIMC_BIN.is_file(), f"Missing SimC binary at {SIMC_BIN}")
        sc = Scenario(name="smoke_v2_240s", fixed_time=1, max_time=240)
        apl_v2 = APL_V2_IND.read_text(encoding="utf-8")
        r_comm = run_sim("B0_v2_smoke", None, sc, seed=20270201, effective_iterations=100)
        r_v2 = run_sim("V2_smoke", apl_v2, sc, seed=20270201, effective_iterations=100)
        self.assertEqual(r_comm.non_item_warnings, [])
        self.assertEqual(r_v2.non_item_warnings, [])
        self.assertEqual(r_v2.folded_markers, 0)
        w = welch_test(r_v2, r_comm)
        self.assertGreater(w["diff_dps"], 6000.0)


if __name__ == "__main__":
    unittest.main()
