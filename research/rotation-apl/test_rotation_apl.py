"""Unit and integration tests for Phase 7 rotation theory -> SimC APL translation."""
from __future__ import annotations

from dataclasses import asdict
import json
from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]
PHASE7_DIR = Path(__file__).resolve().parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(PHASE7_DIR) not in sys.path:
    sys.path.insert(0, str(PHASE7_DIR))

import generate_apl as gen  # noqa: E402
import verify_parity as vp  # noqa: E402


class TestFrozenPolicyAndBuildGuard(unittest.TestCase):
    def test_frozen_policy_integrity(self) -> None:
        policy, digest = gen.load_and_verify_frozen_policy()
        self.assertEqual(policy["policy_version"], "1.0.0")
        self.assertEqual(policy["freeze_status"], "frozen")
        self.assertEqual(digest, gen.FROZEN_POLICY_SHA256)
        self.assertEqual(len(policy["rules"]), 27)

    def test_mech010_build_guard_passes_on_didada_base(self) -> None:
        policy, _ = gen.load_and_verify_frozen_policy()
        res = gen.verify_mech010_build_guard(policy)
        self.assertTrue(res["all_required_talents_matched"])
        self.assertEqual(res["expected_cp_cap"], 7)
        self.assertEqual(len(res["talent_checks"]), 5)


class TestAplGenerationAndProvenance(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.policy, cls.digest = gen.load_and_verify_frozen_policy()
        cls.mapping = json.loads((PHASE7_DIR / "mapping.json").read_text(encoding="utf-8"))

    def test_committed_apls_match_deterministic_generation(self) -> None:
        for name, cfg in gen.PRESET_CONFIGS.items():
            lines, active = gen.build_apl_lines(self.policy, cfg)
            rendered = gen.render_simc_profile(cfg, lines, policy_digest=self.digest, active_rules=active)
            committed = (PHASE7_DIR / "apls" / f"{name}.simc").read_text(encoding="utf-8")
            self.assertEqual(rendered, committed, f"Drift detected in apls/{name}.simc")

    def test_minimal_fallback_line_budget_and_no_folding(self) -> None:
        for name in ("research_minimal_fallback", "research_empirical_only_minimal"):
            meta = self.mapping["strategies"][name]
            self.assertLess(meta["executable_apl_lines"], 80)
            self.assertEqual(meta["predicted_folded_lines_separate_stats"], 0)
            # Zero community fallback lines in minimal fallback strategies
            self.assertNotIn("community_fallback", meta["line_counts_by_provenance"])

    def test_community_fallback_preserves_all_53_upstream_lines_verbatim(self) -> None:
        # 6 precombat + 5 vars + 1 stealth + 9 entry + 5 build + 7 cds + 4 fill + 7 finish + 4 item + 5 race = 53
        comm_total = (
            len(gen.COMMUNITY_PRECOMBAT_LINES)
            + len(gen.COMMUNITY_DEFAULT_VAR_LINES)
            + 1  # stealth in default
            + sum(len(v) for v in gen.COMMUNITY_SUBLISTS.values())
        )
        self.assertEqual(comm_total, gen.UPSTREAM_COMMUNITY_EXECUTABLE_LINES)

        # If upstream SimC source checkout exists locally, verify 1:1 exact match against rogue_subtlety.simc!
        upstream = Path.home() / ".local" / "src" / "simc" / "ActionPriorityLists" / "default" / "rogue_subtlety.simc"
        if upstream.is_file():
            raw_exec = [
                line.strip()
                for line in upstream.read_text(encoding="utf-8").splitlines()
                if line.strip().startswith("actions")
            ]
            self.assertEqual(len(raw_exec), gen.UPSTREAM_COMMUNITY_EXECUTABLE_LINES)
            # Normalize upstream actions.<sublist> -> z_comm_<sublist> and verify exact set equality
            def _norm_expr(raw_line: str) -> tuple[str, str]:
                lhs, rhs = raw_line.split("=", 1)
                lhs = lhs.rstrip("+")
                expr = rhs.lstrip("/")
                sub = lhs.split(".", 1)[1] if "." in lhs else "default"
                for s in ("race", "item", "cds", "finish", "build", "fill"):
                    expr = expr.replace(f"call_action_list,name={s}", f"call_action_list,name=z_comm_{s}")
                return sub, expr

            up_by_sub: dict[str, list[str]] = {}
            for line in raw_exec:
                sub, expr = _norm_expr(line)
                up_by_sub.setdefault(sub, []).append(expr)

            self.assertEqual(tuple(up_by_sub["precombat"]), gen.COMMUNITY_PRECOMBAT_LINES)
            self.assertEqual(tuple(up_by_sub["default"][:5]), gen.COMMUNITY_DEFAULT_VAR_LINES)
            self.assertEqual(up_by_sub["default"][5], "stealth")
            self.assertEqual(tuple(up_by_sub["default"][6:]), gen.COMMUNITY_SUBLISTS["z_comm_entry"])
            for s in ("build", "cds", "fill", "finish", "item", "race"):
                self.assertEqual(tuple(up_by_sub[s]), gen.COMMUNITY_SUBLISTS[f"z_comm_{s}"])

        for name in ("research_community_fallback", "research_empirical_community_fallback"):
            meta = self.mapping["strategies"][name]
            self.assertLess(meta["executable_apl_lines"], 86)
            self.assertEqual(meta["predicted_folded_lines_separate_stats"], 0)
            # Verify alphabetical ordering puts all p1_/p2_ lines strictly before z_comm_ lines
            research_idxs = [m["global_index"] for m in meta["lines"] if m["action_list"].startswith(("p1_", "p2_"))]
            comm_idxs = [m["global_index"] for m in meta["lines"] if m["action_list"].startswith("z_comm_")]
            self.assertTrue(research_idxs and comm_idxs)
            self.assertLess(max(research_idxs), min(comm_idxs))

    def test_empirical_only_strategies_have_zero_launch_hypotheses(self) -> None:
        for name in ("research_empirical_only_minimal", "research_empirical_community_fallback"):
            meta = self.mapping["strategies"][name]
            self.assertNotIn("derived_launch_policy", meta["line_counts_by_provenance"])
            self.assertFalse(any(r.startswith("CD-") for r in meta["active_phase4_rules"]))

    def test_candidate_resolution_explicitly_labeled(self) -> None:
        catalog = {r["rule_id"]: r for r in self.mapping["rule_catalog"]}
        for rid in (
            "GCD-030-DANCE-FULL-CP-PREP-AFTER-SECRET",
            "GCD-035-DANCE-FULL-CP-PREP-EARLY",
            "GCD-045-DANCE-LATE-MULTI-FINISHER",
        ):
            self.assertIsNotNone(catalog[rid]["candidate_resolution"])
            self.assertTrue(len(catalog[rid]["candidate_resolution"]) >= 1)

    def test_ablation_switches_mutate_expected_rules(self) -> None:
        base = asdict(gen.PRESET_CONFIGS["research_minimal_fallback"])

        # 1. full_cp_prep=off removes GCD-030 & GCD-035
        cfg_no_prep = gen.AplConfig(**{**base, "full_cp_prep": "off"})
        lines_no_prep, active_no_prep = gen.build_apl_lines(self.policy, cfg_no_prep)
        self.assertNotIn("GCD-030-DANCE-FULL-CP-PREP-AFTER-SECRET", active_no_prep)
        self.assertNotIn("GCD-035-DANCE-FULL-CP-PREP-EARLY", active_no_prep)
        self.assertFalse(any(l.rule_id in ("GCD-030-DANCE-FULL-CP-PREP-AFTER-SECRET", "GCD-035-DANCE-FULL-CP-PREP-EARLY") for l in lines_no_prep))

        # 2. secret_priority=below_coup places GCD-020 before GCD-010
        cfg_below = gen.AplConfig(**{**base, "secret_priority": "below_coup"})
        lines_below, _ = gen.build_apl_lines(self.policy, cfg_below)
        gcd_ids = [l.rule_id for l in lines_below if l.action_list == "p2_research_gcd"]
        self.assertLess(gcd_ids.index("GCD-020-DANCE-COUP-WITH-ART"), gcd_ids.index("GCD-010-EARLY-DANCE-SECRET"))

        # 3. secret_priority=off removes action.secret_technique.last_used references cleanly
        cfg_no_sec = gen.AplConfig(**{**base, "secret_priority": "off"})
        lines_no_sec, _ = gen.build_apl_lines(self.policy, cfg_no_sec)
        self.assertFalse(any("action.secret_technique.last_used" in l.expr for l in lines_no_sec))

        # 4. gcd060=off removes GCD-060
        cfg_no_060 = gen.AplConfig(**{**base, "gcd060": "off"})
        _, active_060 = gen.build_apl_lines(self.policy, cfg_no_060)
        self.assertNotIn("GCD-060-ORDINARY-FULL-CP-PRIME-EDGE4", active_060)

        # 5. realtime refinements off reverts to log-proxy intervals
        cfg_proxy = gen.AplConfig(**{**base, "realtime_secret_ready": False, "realtime_gcd030_remains": False})
        lines_proxy, _ = gen.build_apl_lines(self.policy, cfg_proxy)
        gcd010 = next(l for l in lines_proxy if l.rule_id == "GCD-010-EARLY-DANCE-SECRET")
        gcd030 = next(l for l in lines_proxy if l.rule_id == "GCD-030-DANCE-FULL-CP-PREP-AFTER-SECRET")
        self.assertIn(">=18", gcd010.expr)
        self.assertNotIn("cooldown.secret_technique.ready", gcd010.expr)
        self.assertIn("buff.shadow_dance.elapsed<6.5", gcd030.expr)
        self.assertNotIn("buff.shadow_dance.remains>=2", gcd030.expr)

        # 6. double_dance=wait_full_cp adds full-CP/remains guard to CD-020
        cfg_dd = gen.AplConfig(**{**base, "double_dance": "wait_full_cp"})
        lines_dd, _ = gen.build_apl_lines(self.policy, cfg_dd)
        cd020 = next(l for l in lines_dd if l.rule_id == "CD-020-MAJOR-SECOND-DANCE-BRIDGE")
        self.assertIn("buff.shadow_blades.remains<=6", cd020.expr)

        # 7. guard_fallback=False omits variable.research_gcd_covered
        cfg_ug = gen.AplConfig(**{**base, "guard_fallback": False})
        lines_ug, _ = gen.build_apl_lines(self.policy, cfg_ug)
        self.assertFalse(any("research_gcd_covered" in l.expr for l in lines_ug))


class TestHtmlParserAndParitySummary(unittest.TestCase):
    def test_html_apl_parser_handles_unescaped_lt_marker(self) -> None:
        # SimC outputs literal '<' at marker index j=81 (':' + 2)
        sample_html = (
            '<h3 class="toggle">Action Priority List</h3>'
            '<table class="sc even"><thead><tr><th></th><th></th><th class="left">actions.z_comm_item</th></tr></thead>'
            '<tr><td class="right"><</td><td class="left">1.00</td><td class="left">potion,if=buff.shadow_blades.up</td></tr>'
            '<tr><td class="right">.</td><td class="left">2.50</td><td class="left">eviscerate</td></tr>'
            '</table>Sample Sequence Table'
        )
        rows = vp.parse_html_apl_tables(sample_html)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["marker"], "<")
        self.assertEqual(rows[0]["action"], "potion")
        self.assertEqual(rows[0]["mean_executions"], 1.0)
        self.assertEqual(rows[1]["marker"], ".")
        self.assertEqual(rows[1]["mean_executions"], 2.5)

    def test_committed_attribution_summary_meets_acceptance_criteria(self) -> None:
        summary = json.loads((PHASE7_DIR / "attribution-summary.json").read_text(encoding="utf-8"))
        self.assertEqual(summary["frozen_policy_version"], "1.0.0")
        self.assertEqual(summary["frozen_policy_sha256"], gen.FROZEN_POLICY_SHA256)

        for name in (
            "research_minimal_fallback",
            "research_empirical_only_minimal",
            "research_community_fallback",
            "research_empirical_community_fallback",
        ):
            s = summary["strategies"][name]
            self.assertEqual(s["warnings_non_item"], [])
            self.assertEqual(s["smoke_240s"]["attribution"]["folded_marker_rows_total"], 0)
            p = s["parity_1iter_240s"]
            self.assertEqual(p["core_gcd"]["overall_decided_parity_pct"], 100.0)
            self.assertEqual(p["core_gcd"]["mismatch_count"], 0)
            self.assertEqual(p["cooldown_launch"]["derived_launch_parity_pct"], 100.0)

        # Stress test >86 lines confirms 0 research folding, 0 sep0 folding, exact HTML count & DPS match
        mc = summary["marker_cap_86_audit"]
        self.assertGreater(mc["total_executable_lines"], 86)
        self.assertGreater(mc["observed_folded_rows_sep1"], 0)
        self.assertEqual(mc["observed_folded_research_rows_sep1"], 0)
        self.assertEqual(mc["observed_folded_rows_sep0"], 0)
        self.assertTrue(mc["html_per_line_counts_identical_sep1_vs_sep0"])
        self.assertTrue(mc["dps_exact_bit_match_sep1_vs_sep0"])

        # Unguarded check confirms legal energy degradation only (0 translation errors)
        ug = summary["unguarded_fallback_energy_degradation_check"]["core_gcd"]
        self.assertEqual(list(ug["mismatch_categories"].keys()), ["legal_degradation:insufficient_energy"])

        # All 15 Phase 8 toggle smoke tests had 0 warnings
        self.assertEqual(len(summary["phase8_ablation_toggle_smoke"]), 15)
        for t in summary["phase8_ablation_toggle_smoke"]:
            self.assertEqual(t["runtime_warnings"], [])

    def test_cli_custom_generation_writes_valid_file(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "custom_ablation.simc"
            rc = gen.main([
                "--strategy", "research_minimal_fallback",
                "--gcd060", "off",
                "--full-cp-prep", "after_secret_only",
                "--iterations", "11",
                "--output", str(out),
            ])
            self.assertEqual(rc, 0)
            text = out.read_text(encoding="utf-8")
            self.assertNotIn("GCD-060", text)
            self.assertNotIn("GCD-035", text)
            self.assertIn("GCD-030", text)


if __name__ == "__main__":
    unittest.main()
