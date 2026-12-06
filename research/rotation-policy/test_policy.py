"""Automated test suite for research/rotation-policy (Phase 4, v1.0.0 frozen).

Covers:
  - policy.json schema, provenance tags, observed_burst_structures, and isolation invariants
  - All 15 empirical_log core_gcd rules across auto / realtime / log_proxy modes
  - Cooldown launch hypotheses (CD-010/020/030/035, HYP-040): disabled by default, opt-in executable
  - Realtime vs log-proxy semantic boundaries (variable dance duration, haste-scaled CD, refinement warnings)
  - Independent rule toggles (enable_rules / disable_rules, including GCD-060 ablation)
  - Priority conflict resolution and non-silent blocking on missing/unknown state
  - Mechanical guards, constraints, and non-blocking low-energy warnings
  - Evolution and branch-by-branch comparison against round3_score.py wider_rule
  - Batch API and CLI smoke checks
"""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

POLICY_DIR = Path(__file__).resolve().parent
REPO_ROOT = POLICY_DIR.parent.parent
DISCOVERY_DIR = REPO_ROOT / "research" / "rotation-discovery"

if str(POLICY_DIR) not in sys.path:
    sys.path.insert(0, str(POLICY_DIR))

from engine import (  # noqa: E402
    DEFAULT_POLICY_PATH,
    PolicyEngine,
    state_from_round3_row,
    validate_policy,
)


def _base_realtime_state(**overrides):
    state = {
        "cp": 7,
        "cp_cap": 7,
        "energy": 80,
        "energy_cap": 100,
        "dance_active": False,
        "blades_active": False,
        "art_active": False,
        "shadow_techniques_stacks": 10,
        "escalating_blade_stacks": 2,
        "silent_storm_active": False,
        "premeditation_active": False,
        "vanish_active": False,
        "dance_elapsed_ms": None,
        "dance_remaining_ms": None,
        "blades_remaining_ms": None,
        "secret_ready": False,
        "secret_since_last_ms": 10000,
        "secret_cooldown_remaining_ms": 9000,
        "dance_charges": 1,
        "blades_ready": False,
        "trinket_ready": False,
        "goremaw_ready": False,
        "next_dance_imminent": False,
        "in_major_bridge": False,
        "dance_index_in_blades": None,
        "active_targets": 1,
        "prior_action": "none",
        "prior_action_gap_ms": None,
        "build_matched": True,
    }
    state.update(overrides)
    return state


def _base_log_row(**overrides):
    row = {
        "cp": 7,
        "cap": 7,
        "energy": 85,
        "energy_cap": 100,
        "dance": 0,
        "blades": 0,
        "art": 0,
        "stacks": 10,
        "edge": 2,
        "silent": 0,
        "pre": 0,
        "vanish": False,
        "dance_age": None,
        "secret_age": 10000,
        "gore_age": 20000,
        "target_context": "boss",
        "prior": 53,
        "prior_gap": 1000,
        "prior_refill": 0,
    }
    row.update(overrides)
    return row


class PolicySchemaAndProvenanceTests(unittest.TestCase):
    def setUp(self):
        self.raw_policy = json.loads(DEFAULT_POLICY_PATH.read_text(encoding="utf-8"))
        self.engine = PolicyEngine(self.raw_policy)

    def test_policy_validates_cleanly(self):
        self.assertEqual(validate_policy(self.raw_policy), [])

    def test_rule_counts_and_three_source_categories(self):
        counts = self.engine.rule_counts()
        self.assertEqual(counts["by_source_type"], {
            "empirical_log": 15,
            "known_mechanic": 4,
            "unverified_hypothesis": 8,
        })
        self.assertEqual(counts["enabled_by_default"], {"enabled": 19, "disabled": 8})
        self.assertEqual(counts["by_hypothesis_kind"], {
            "derived_launch_policy": 4,
            "unverified_timing_hypothesis": 2,
            "unverified_variant_hypothesis": 2,
        })
        self.assertEqual(counts["total"]["rules"], 27)
        self.assertEqual(len(self.raw_policy["observed_burst_structures"]), 3)
        self.assertEqual(len(self.raw_policy["uncovered_scenarios"]), 11)

    def test_all_hypotheses_including_cd_launch_disabled_by_default(self):
        hypotheses = self.engine.list_rules(source_type="unverified_hypothesis")
        self.assertEqual(len(hypotheses), 8)
        for rule in hypotheses:
            self.assertFalse(rule["enabled_by_default"], rule["rule_id"])
        cd_rules = self.engine.list_rules(scope="cooldown_launch", rule_kind="decision")
        self.assertEqual(len(cd_rules), 5)
        for rule in cd_rules:
            self.assertEqual(rule["source_type"], "unverified_hypothesis", rule["rule_id"])
            self.assertFalse(rule["enabled_by_default"], rule["rule_id"])

    def test_freeze_metadata_and_isolation(self):
        self.assertEqual(self.raw_policy["policy_version"], "1.0.0")
        self.assertEqual(self.raw_policy["freeze_status"], "frozen")
        self.assertEqual(self.raw_policy["frozen_from_commit"], "730e85327f5be4f40093e2e6d65e7faea38d70ed")
        self.assertEqual(self.raw_policy["base_commit"], "dbb7823")
        self.assertIn("未参考", self.raw_policy["isolation_statement"])


class CoreGcdDecisionTests(unittest.TestCase):
    def setUp(self):
        self.engine = PolicyEngine.from_file()

    def test_early_dance_secret_beats_4_stack_coup(self):
        state = _base_realtime_state(
            dance_active=True,
            art_active=True,
            escalating_blade_stacks=4,
            dance_elapsed_ms=1200,
            secret_ready=True,
        )
        res = self.engine.decide(state, scope="core_gcd", mode="realtime")
        self.assertEqual(res.status, "decided")
        self.assertEqual(res.rule_id, "GCD-010-EARLY-DANCE-SECRET")
        self.assertEqual(res.action, "secret_technique")
        self.assertEqual(res.spell_id, 280719)
        self.assertEqual(res.used_proxies, [])
        self.assertIn("realtime_semantic_refinement_used", res.warnings)

    def test_late_dance_secret_ready_fires_in_second_dance_tail(self):
        # Realtime mode: haste-shortened 17.1s cooldown (e.g. 芝士水果) still works via secret_ready=True
        rt = _base_realtime_state(
            dance_active=True,
            art_active=True,
            escalating_blade_stacks=2,
            dance_elapsed_ms=6800,
            dance_remaining_ms=1400,
            secret_ready=True,
            secret_since_last_ms=17100,
        )
        res_rt = self.engine.decide(rt, scope="core_gcd", mode="realtime")
        self.assertEqual(res_rt.rule_id, "GCD-015-ANY-DANCE-SECRET-READY")
        self.assertEqual(res_rt.action, "secret_technique")
        self.assertIn("realtime_semantic_refinement_used", res_rt.warnings)

        # Log proxy mode (>= 25s nominal charge recovery)
        row = _base_log_row(dance=1, art=1, edge=2, dance_age=6800, secret_age=25500)
        res_log = self.engine.decide(state_from_round3_row(row), scope="core_gcd", mode="log_proxy")
        self.assertEqual(res_log.rule_id, "GCD-015-ANY-DANCE-SECRET-READY")
        self.assertEqual(res_log.action, "secret_technique")
        self.assertIn("secret_since_last_ms", res_log.used_proxies)

    def test_dance_coup_with_art_when_secret_not_competing(self):
        state = _base_realtime_state(
            dance_active=True,
            art_active=True,
            escalating_blade_stacks=4,
            dance_elapsed_ms=3800,
            secret_ready=False,
        )
        res = self.engine.decide(state, scope="core_gcd", mode="realtime")
        self.assertEqual(res.status, "decided")
        self.assertEqual(res.rule_id, "GCD-020-DANCE-COUP-WITH-ART")
        self.assertEqual(res.action, "coup_de_grace")
        self.assertEqual(res.spell_id, 441776)

    def test_full_cp_prep_divergence_across_all_dance_stages(self):
        # 1) Immediately after Secret Technique with enough remaining dance time -> prep builder candidate_set
        after_secret = _base_realtime_state(
            dance_active=True,
            art_active=False,
            shadow_techniques_stacks=10,
            dance_elapsed_ms=1200,
            dance_remaining_ms=5800,
            prior_action="secret_technique",
            prior_action_gap_ms=1000,
        )
        res_after = self.engine.decide(after_secret, scope="core_gcd", mode="realtime")
        self.assertEqual(res_after.status, "decided")
        self.assertEqual(res_after.rule_id, "GCD-030-DANCE-FULL-CP-PREP-AFTER-SECRET")
        self.assertEqual(res_after.decision_type, "candidate_set")
        self.assertIsNone(res_after.action)
        self.assertEqual(res_after.action_family, "builder")
        self.assertEqual([c["action"] for c in res_after.candidates], ["shadowstrike", "shuriken_storm"])
        self.assertIn("realtime_semantic_refinement_hypothesis_used", res_after.warnings)

        # 2) After Secret Technique at very end of dance (<2000ms remaining, e.g. Dance #2 tail) -> does NOT blindly prep
        after_secret_tail = _base_realtime_state(
            dance_active=True,
            art_active=False,
            shadow_techniques_stacks=10,
            dance_elapsed_ms=6000,
            dance_remaining_ms=1100,
            prior_action="secret_technique",
            prior_action_gap_ms=1000,
        )
        res_tail = self.engine.decide(after_secret_tail, scope="core_gcd", mode="realtime")
        self.assertEqual(res_tail.status, "abstain")
        self.assertEqual(res_tail.abstain_reason, "uncovered_state")

        # 3) Other early dance (<3s elapsed, even if remaining duration is extended to 7500ms) -> prep builder
        early = _base_realtime_state(
            dance_active=True,
            art_active=False,
            shadow_techniques_stacks=8,
            dance_elapsed_ms=2500,
            dance_remaining_ms=7500,
            prior_action="eviscerate",
            prior_action_gap_ms=1000,
        )
        res_early = self.engine.decide(early, scope="core_gcd", mode="realtime")
        self.assertEqual(res_early.status, "decided")
        self.assertEqual(res_early.rule_id, "GCD-035-DANCE-FULL-CP-PREP-EARLY")
        self.assertEqual(res_early.confidence, "medium")
        self.assertEqual(res_early.action_family, "builder")

        # 4) Mid-dance single target (>=3s elapsed, even if extended dance still has >5s remaining!) -> direct Eviscerate
        mid_extended = _base_realtime_state(
            dance_active=True,
            art_active=False,
            shadow_techniques_stacks=10,
            escalating_blade_stacks=2,
            dance_elapsed_ms=3500,
            dance_remaining_ms=6500,
            prior_action="eviscerate",
            prior_action_gap_ms=1000,
        )
        res_mid = self.engine.decide(mid_extended, scope="core_gcd", mode="realtime")
        self.assertEqual(res_mid.status, "decided")
        self.assertEqual(res_mid.rule_id, "GCD-042-DANCE-SINGLE-EVIS-MID-LATE")
        self.assertEqual(res_mid.action, "eviscerate")

        # 5) Late-dance multi-target (>=6.5s elapsed) -> candidate_set [eviscerate, black_powder]
        late_multi = _base_realtime_state(
            dance_active=True,
            art_active=False,
            shadow_techniques_stacks=10,
            escalating_blade_stacks=1,
            dance_elapsed_ms=6800,
            dance_remaining_ms=2200,
            active_targets=3,
            prior_action="eviscerate",
            prior_action_gap_ms=1000,
        )
        res_late_multi = self.engine.decide(late_multi, scope="core_gcd", mode="realtime")
        self.assertEqual(res_late_multi.status, "decided")
        self.assertEqual(res_late_multi.rule_id, "GCD-045-DANCE-LATE-MULTI-FINISHER")
        self.assertEqual(res_late_multi.decision_type, "candidate_set")
        self.assertEqual([c["action"] for c in res_late_multi.candidates], ["eviscerate", "black_powder"])

        # 6) Early dance with <5 Shadow Techniques stacks cannot prep Art -> explicitly uncovered
        low_stacks = _base_realtime_state(
            dance_active=True,
            art_active=False,
            shadow_techniques_stacks=3,
            dance_elapsed_ms=1500,
            dance_remaining_ms=6200,
            prior_action="secret_technique",
            prior_action_gap_ms=1000,
        )
        res_low_stacks = self.engine.decide(low_stacks, scope="core_gcd", mode="realtime")
        self.assertEqual(res_low_stacks.status, "abstain")
        self.assertEqual(res_low_stacks.abstain_reason, "uncovered_state")

    def test_low_cp_builders_and_uncovered_dance_multi_builder(self):
        s1 = _base_realtime_state(cp=2, dance_active=True, active_targets=1)
        self.assertEqual(self.engine.decide(s1, mode="realtime").action, "shadowstrike")

        s2 = _base_realtime_state(cp=3, dance_active=False, vanish_active=True, active_targets=1)
        self.assertEqual(self.engine.decide(s2, mode="realtime").action, "shadowstrike")

        s3 = _base_realtime_state(cp=4, dance_active=False, vanish_active=False, active_targets=1)
        self.assertEqual(self.engine.decide(s3, mode="realtime").action, "backstab")

        s4 = _base_realtime_state(cp=4, dance_active=False, vanish_active=False, active_targets=3)
        r4 = self.engine.decide(s4, mode="realtime")
        self.assertEqual(r4.rule_id, "GCD-056-ORDINARY-MULTI-SHURIKEN-STORM")
        self.assertEqual(r4.action, "shuriken_storm")

        s5 = _base_realtime_state(cp=2, dance_active=True, active_targets=3)
        r5 = self.engine.decide(s5, mode="realtime")
        self.assertEqual(r5.status, "abstain")
        self.assertEqual(r5.abstain_reason, "uncovered_state")

    def test_ordinary_full_cp_branches_and_haste_independent_recent_secret(self):
        p = _base_realtime_state(art_active=False, escalating_blade_stacks=4)
        rp = self.engine.decide(p, mode="realtime")
        self.assertEqual(rp.rule_id, "GCD-060-ORDINARY-FULL-CP-PRIME-EDGE4")
        self.assertEqual(rp.action, "backstab")
        self.assertEqual(rp.confidence, "low")

        c = _base_realtime_state(
            art_active=False,
            escalating_blade_stacks=2,
            prior_action="eviscerate",
            prior_action_gap_ms=1000,
        )
        rc = self.engine.decide(c, mode="realtime")
        self.assertEqual(rc.rule_id, "GCD-062-ORDINARY-FULL-CP-CHAIN-EVIS")
        self.assertEqual(rc.action, "eviscerate")

        # High haste boundary: 10s since last Secret (<12s), remaining CD is only 9s (<13s!).
        # Must STILL fire GCD-064/065 because rule uses secret_since_last_ms < 12000, not fixed 25-12=13s!
        r_coup = self.engine.decide(
            _base_realtime_state(
                art_active=True,
                escalating_blade_stacks=4,
                secret_since_last_ms=10000,
                secret_cooldown_remaining_ms=9000,
            ),
            mode="realtime",
        )
        self.assertEqual(r_coup.rule_id, "GCD-064-ORDINARY-FULL-CP-COUP-RECENT-SECRET")
        self.assertEqual(r_coup.action, "coup_de_grace")

        r_evis = self.engine.decide(
            _base_realtime_state(
                art_active=True,
                escalating_blade_stacks=1,
                secret_since_last_ms=10000,
                secret_cooldown_remaining_ms=9000,
            ),
            mode="realtime",
        )
        self.assertEqual(r_evis.rule_id, "GCD-065-ORDINARY-FULL-CP-EVIS-RECENT-SECRET")
        self.assertEqual(r_evis.action, "eviscerate")

        # >= 12s since last Secret -> uncovered by default
        r_hold = self.engine.decide(
            _base_realtime_state(
                art_active=True,
                escalating_blade_stacks=2,
                secret_since_last_ms=14000,
                secret_cooldown_remaining_ms=5000,
            ),
            mode="realtime",
        )
        self.assertEqual(r_hold.status, "abstain")
        self.assertEqual(r_hold.abstain_reason, "uncovered_state")


class CooldownLaunchHypothesisTests(unittest.TestCase):
    """Verify cooldown_launch derived launch policies are disabled by default and opt-in executable."""

    def setUp(self):
        self.engine = PolicyEngine.from_file()

    def test_cooldown_launch_abstains_by_default_without_opt_in(self):
        state = _base_realtime_state(
            cp=7,
            energy=75,
            blades_active=False,
            dance_active=False,
            blades_ready=True,
            trinket_ready=True,
            secret_ready=True,
            dance_charges=2,
            art_active=True,
        )
        default_res = self.engine.decide(state, scope="cooldown_launch", mode="realtime")
        self.assertEqual(default_res.status, "abstain")
        self.assertEqual(default_res.abstain_reason, "uncovered_state")

    def test_major_burst_sync_launch_bundle_when_explicitly_enabled(self):
        state = _base_realtime_state(
            cp=7,
            energy=25,
            blades_active=False,
            dance_active=False,
            blades_ready=True,
            trinket_ready=True,
            secret_ready=True,
            dance_charges=2,
            art_active=True,
        )
        res = self.engine.decide(
            state,
            scope="cooldown_launch",
            mode="realtime",
            include_hypotheses=True,
        )
        self.assertEqual(res.status, "decided")
        self.assertEqual(res.rule_id, "CD-010-MAJOR-BURST-SYNC-LAUNCH")
        self.assertEqual(res.source_type, "unverified_hypothesis")
        self.assertEqual(res.confidence, "low")
        self.assertEqual(res.decision_type, "launch_bundle")
        self.assertEqual(res.actions, ["shadow_blades", "trinket_heart_of_ulatrek", "shadow_dance"])
        self.assertEqual(res.spell_ids, [121471, 1297761, 185313])
        self.assertIn("hypothesis_rule_used", res.warnings)
        self.assertTrue(any(w.startswith("low_burst_entry_energy:") for w in res.warnings))

    def test_major_second_dance_bridge_and_solo_dance_when_enabled(self):
        bridge_state = _base_realtime_state(
            cp=0,
            blades_active=True,
            dance_active=False,
            dance_charges=1,
            in_major_bridge=True,
        )
        self.assertEqual(
            self.engine.decide(bridge_state, scope="cooldown_launch", mode="realtime").status,
            "abstain",
        )
        res_bridge = self.engine.decide(
            bridge_state,
            scope="cooldown_launch",
            mode="realtime",
            enable_rules=["CD-020-MAJOR-SECOND-DANCE-BRIDGE"],
        )
        self.assertEqual(res_bridge.status, "decided")
        self.assertEqual(res_bridge.rule_id, "CD-020-MAJOR-SECOND-DANCE-BRIDGE")
        self.assertEqual(res_bridge.source_type, "unverified_hypothesis")
        self.assertEqual(res_bridge.action, "shadow_dance")

        prepared = _base_realtime_state(
            cp=7,
            art_active=True,
            blades_ready=False,
            secret_ready=True,
            dance_charges=1,
        )
        r1 = self.engine.decide(prepared, scope="cooldown_launch", mode="realtime", include_hypotheses=True)
        self.assertEqual(r1.rule_id, "CD-030-SOLO-DANCE-SECRET-PREPARED")
        self.assertEqual(r1.source_type, "unverified_hypothesis")

        low_cp = _base_realtime_state(
            cp=0,
            art_active=False,
            blades_ready=False,
            secret_ready=True,
            dance_charges=1,
        )
        r2 = self.engine.decide(low_cp, scope="cooldown_launch", mode="realtime", include_hypotheses=True)
        self.assertEqual(r2.rule_id, "CD-035-SOLO-DANCE-SECRET-LOW-CP-PREMED")
        self.assertEqual(r2.source_type, "unverified_hypothesis")

    def test_blades_ready_without_trinket_uncovered_even_with_hypotheses(self):
        state = _base_realtime_state(
            cp=7,
            art_active=True,
            blades_ready=True,
            trinket_ready=False,
            secret_ready=True,
            dance_charges=2,
        )
        res = self.engine.decide(state, scope="cooldown_launch", mode="realtime", include_hypotheses=True)
        self.assertEqual(res.status, "abstain")
        self.assertEqual(res.abstain_reason, "uncovered_state")


class RealtimeVsProxyBoundaryAndToggleTests(unittest.TestCase):
    def setUp(self):
        self.engine = PolicyEngine.from_file()

    def test_realtime_requires_dance_elapsed_ms_without_guessing_from_remaining(self):
        # Providing only dance_remaining_ms without dance_elapsed_ms must NOT silently infer <3s / >=3s
        state = _base_realtime_state(
            dance_active=True,
            art_active=False,
            shadow_techniques_stacks=10,
            escalating_blade_stacks=2,
            dance_elapsed_ms=None,
            dance_remaining_ms=6000,
            prior_action="eviscerate",
            prior_action_gap_ms=1000,
        )
        res = self.engine.decide(state, scope="core_gcd", mode="realtime")
        self.assertEqual(res.status, "unresolved")
        self.assertEqual(res.abstain_reason, "missing_required_state")
        self.assertIn("dance_elapsed_ms", res.missing_fields)

    def test_realtime_mode_never_falls_back_to_log_proxies(self):
        state = {
            "cp": 3,
            "cp_cap": 7,
            "dance_active": False,
            "vanish_active": False,
            "active_targets": None,
            "target_context": "single_boss",
        }
        res_rt = self.engine.decide(state, scope="core_gcd", mode="realtime")
        self.assertEqual(res_rt.status, "unresolved")
        self.assertIn("active_targets", res_rt.missing_fields)

        res_auto = self.engine.decide(state, scope="core_gcd", mode="auto")
        self.assertEqual(res_auto.status, "decided")
        self.assertEqual(res_auto.action, "backstab")
        self.assertEqual(res_auto.used_proxies, ["target_context"])

    def test_log_proxy_mode_ignores_realtime_secret_ready(self):
        # Even if realtime secret_ready=True leaks into input, log_proxy mode MUST evaluate only the proxy (17s gray zone)
        state = {
            "cp": 7,
            "cp_cap": 7,
            "dance_active": True,
            "art_active": True,
            "escalating_blade_stacks": 4,
            "dance_elapsed_ms": 600,
            "secret_ready": True,
            "secret_since_last_ms": 17000,
            "target_context": "single_boss",
        }
        res_proxy = self.engine.decide(state, scope="core_gcd", mode="log_proxy")
        self.assertEqual(res_proxy.status, "abstain")
        self.assertEqual(res_proxy.abstain_reason, "uncovered_state")

        res_rt = self.engine.decide(state, scope="core_gcd", mode="realtime")
        self.assertEqual(res_rt.status, "decided")
        self.assertEqual(res_rt.rule_id, "GCD-010-EARLY-DANCE-SECRET")
        self.assertIn("realtime_semantic_refinement_used", res_rt.warnings)

    def test_gcd_060_independent_disable_toggle_and_validation(self):
        state = _base_realtime_state(art_active=False, escalating_blade_stacks=4)
        res_on = self.engine.decide(state, scope="core_gcd", mode="realtime")
        self.assertEqual(res_on.status, "decided")
        self.assertEqual(res_on.rule_id, "GCD-060-ORDINARY-FULL-CP-PRIME-EDGE4")

        res_off = self.engine.decide(
            state,
            scope="core_gcd",
            mode="realtime",
            disable_rules=["GCD-060-ORDINARY-FULL-CP-PRIME-EDGE4"],
        )
        self.assertEqual(res_off.status, "abstain")
        self.assertEqual(res_off.abstain_reason, "uncovered_state")

        # Unknown rule_id or conflicting toggle raises ValueError
        with self.assertRaises(ValueError):
            self.engine.decide(state, disable_rules=["NON-EXISTENT-RULE"])
        with self.assertRaises(ValueError):
            self.engine.decide(
                state,
                enable_rules=["GCD-060-ORDINARY-FULL-CP-PRIME-EDGE4"],
                disable_rules=["GCD-060-ORDINARY-FULL-CP-PRIME-EDGE4"],
            )


class SafetyGuardMissingAndConflictTests(unittest.TestCase):
    def setUp(self):
        self.engine = PolicyEngine.from_file()

    def test_out_of_scope_build_guard(self):
        r1 = self.engine.decide(_base_realtime_state(build_matched=False), scope="core_gcd")
        self.assertEqual(r1.status, "abstain")
        self.assertEqual(r1.abstain_reason, "out_of_scope_build")
        self.assertEqual(r1.rule_id, "MECH-010-BUILD-SCOPE-GUARD")

        r2 = self.engine.decide(_base_realtime_state(build_matched=None, cp=5, cp_cap=5), scope="core_gcd")
        self.assertEqual(r2.status, "abstain")
        self.assertEqual(r2.abstain_reason, "out_of_scope_build")

    def test_missing_core_cp_returns_unresolved(self):
        res = self.engine.decide({"cp": None, "cp_cap": 7, "dance_active": True}, scope="core_gcd")
        self.assertEqual(res.status, "unresolved")
        self.assertEqual(res.abstain_reason, "missing_core_state")
        self.assertEqual(res.missing_fields, ["cp"])

    def test_higher_priority_unknown_blocks_conflicting_lower_rule(self):
        state = {
            "cp": 7,
            "cp_cap": 7,
            "dance_active": True,
            "art_active": True,
            "escalating_blade_stacks": 4,
            "dance_elapsed_ms": 500,
            "secret_ready": None,
            "secret_since_last_ms": None,
            "target_context": "single_boss",
        }
        res = self.engine.decide(state, scope="core_gcd", mode="auto")
        self.assertEqual(res.status, "unresolved")
        self.assertEqual(res.abstain_reason, "missing_required_state")
        self.assertIn("GCD-010-EARLY-DANCE-SECRET", res.blocked_rules)
        self.assertIn("secret_ready", res.missing_fields)
        self.assertIn("secret_since_last_ms", res.missing_fields)

    def test_missing_vanish_and_unknown_target_return_unresolved(self):
        s_van = {"cp": 3, "cp_cap": 7, "dance_active": False, "vanish_active": None, "active_targets": 1}
        r_van = self.engine.decide(s_van, scope="core_gcd", mode="realtime")
        self.assertEqual(r_van.status, "unresolved")
        self.assertIn("vanish_active", r_van.missing_fields)

        row_tgt = _base_log_row(cp=3, dance=0, vanish=False, target_context="unknown")
        r_tgt = self.engine.decide(state_from_round3_row(row_tgt), scope="core_gcd", mode="log_proxy")
        self.assertEqual(r_tgt.status, "unresolved")
        self.assertIn("target_context", r_tgt.missing_fields)

    def test_low_energy_snapshot_warns_without_blocking(self):
        row = _base_log_row(cp=2, energy=25, dance=1, target_context="boss")
        res = self.engine.decide(state_from_round3_row(row), scope="core_gcd", mode="log_proxy")
        self.assertEqual(res.status, "decided")
        self.assertEqual(res.action, "shadowstrike")
        self.assertIn("energy_below_nominal_cost:shadowstrike(25<50)", res.warnings)
        self.assertIn("log_proxy_used", res.warnings)


class HypothesisIsolationTests(unittest.TestCase):
    def setUp(self):
        self.engine = PolicyEngine.from_file()

    def test_core_and_launch_hypotheses_opt_in_behavior(self):
        s_flex = _base_realtime_state(
            dance_active=True,
            art_active=False,
            shadow_techniques_stacks=10,
            escalating_blade_stacks=4,
            dance_elapsed_ms=1200,
            dance_remaining_ms=6000,
            prior_action="secret_technique",
            prior_action_gap_ms=1000,
        )
        r_default = self.engine.decide(s_flex, mode="realtime", include_hypotheses=False)
        self.assertEqual(r_default.rule_id, "GCD-030-DANCE-FULL-CP-PREP-AFTER-SECRET")

        r_hyp = self.engine.decide(s_flex, mode="realtime", include_hypotheses=True)
        self.assertEqual(r_hyp.rule_id, "HYP-010-AFTER-SECRET-EDGE4-FLEX-BUILDER")
        self.assertIn("shuriken_toss", [c["action"] for c in r_hyp.candidates])
        self.assertIn("hypothesis_rule_used", r_hyp.warnings)

        s_ss_unknown = _base_realtime_state(cp=3, dance_active=True, silent_storm_active=None)
        r_ss_unknown = self.engine.decide(s_ss_unknown, mode="realtime", include_hypotheses=True)
        self.assertEqual(r_ss_unknown.rule_id, "GCD-050-STEALTH-SINGLE-SHADOWSTRIKE")

        s_ss_on = _base_realtime_state(cp=3, dance_active=True, silent_storm_active=True)
        r_ss_on = self.engine.decide(s_ss_on, mode="realtime", include_hypotheses=True)
        self.assertEqual(r_ss_on.rule_id, "HYP-020-DANCE-SINGLE-SILENT-STORM-CANDIDATE")

        s_hold = _base_realtime_state(art_active=True, secret_since_last_ms=15000, next_dance_imminent=True)
        self.assertEqual(self.engine.decide(s_hold, mode="realtime").status, "abstain")
        r_hold = self.engine.decide(s_hold, mode="realtime", include_hypotheses=True)
        self.assertEqual(r_hold.rule_id, "HYP-030-ORDINARY-HOLD-ART-BEFORE-DANCE")

        s_cap = _base_realtime_state(blades_ready=False, secret_ready=False, dance_charges=2)
        self.assertEqual(self.engine.decide(s_cap, scope="cooldown_launch", mode="realtime").status, "abstain")
        r_cap = self.engine.decide(s_cap, scope="cooldown_launch", mode="realtime", include_hypotheses=True)
        self.assertEqual(r_cap.rule_id, "HYP-040-SOLO-DANCE-NO-SECRET-CHARGE-CAP")


class Round3WiderRuleComparisonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if str(REPO_ROOT) not in sys.path:
            sys.path.insert(0, str(REPO_ROOT))
        if str(DISCOVERY_DIR) not in sys.path:
            sys.path.insert(0, str(DISCOVERY_DIR))
        import round3_score  # type: ignore

        cls.wider_rule = staticmethod(round3_score.wider_rule)
        cls.engine = PolicyEngine.from_file()

    def test_parity_on_all_shared_wider_rule_branches(self):
        cases = [
            ("secret", _base_log_row(dance=1, art=1, edge=4, dance_age=500, secret_age=20000), 280719, "GCD-010-EARLY-DANCE-SECRET"),
            ("coup", _base_log_row(dance=1, art=1, edge=4, dance_age=3500, secret_age=10000), 441776, "GCD-020-DANCE-COUP-WITH-ART"),
            ("stealth-builder", _base_log_row(cp=2, dance=1, target_context="boss"), 185438, "GCD-050-STEALTH-SINGLE-SHADOWSTRIKE"),
            ("single-builder", _base_log_row(cp=4, dance=0, vanish=False, target_context="boss"), 53, "GCD-055-ORDINARY-SINGLE-BACKSTAB"),
            ("cleave-builder", _base_log_row(cp=4, dance=0, vanish=False, target_context="multiple"), 197835, "GCD-056-ORDINARY-MULTI-SHURIKEN-STORM"),
            ("dance-evis-art", _base_log_row(dance=1, art=1, edge=2, dance_age=4000, secret_age=8000, target_context="boss"), 196819, "GCD-040-DANCE-SINGLE-EVIS-WITH-ART"),
            ("dance-evis-mid", _base_log_row(dance=1, art=0, edge=2, dance_age=4000, secret_age=8000, target_context="boss"), 196819, "GCD-042-DANCE-SINGLE-EVIS-MID-LATE"),
            ("ordinary-prime", _base_log_row(dance=0, blades=0, vanish=False, art=0, edge=4, target_context="boss"), 53, "GCD-060-ORDINARY-FULL-CP-PRIME-EDGE4"),
            ("ordinary-chain-evis", _base_log_row(dance=0, blades=0, vanish=False, art=0, edge=2, prior=196819, prior_gap=1000, target_context="boss"), 196819, "GCD-062-ORDINARY-FULL-CP-CHAIN-EVIS"),
            ("ordinary-recent-coup", _base_log_row(dance=0, blades=0, vanish=False, art=1, edge=4, secret_age=9000, target_context="boss"), 441776, "GCD-064-ORDINARY-FULL-CP-COUP-RECENT-SECRET"),
            ("ordinary-recent-evis", _base_log_row(dance=0, blades=0, vanish=False, art=1, edge=1, secret_age=9000, target_context="boss"), 196819, "GCD-065-ORDINARY-FULL-CP-EVIS-RECENT-SECRET"),
        ]
        for label, row, expected_spell, expected_rule in cases:
            with self.subTest(label=label):
                w = self.wider_rule(row)
                self.assertIsNotNone(w)
                self.assertEqual(w[1], expected_spell)

                dec = self.engine.decide(state_from_round3_row(row), scope="core_gcd", mode="log_proxy")
                self.assertEqual(dec.status, "decided")
                self.assertEqual(dec.spell_id, expected_spell)
                self.assertEqual(dec.rule_id, expected_rule)

    def test_documented_evolutions_over_wider_rule(self):
        row_prep = _base_log_row(
            dance=1, art=0, stacks=10, edge=2, dance_age=1100, secret_age=1000,
            prior=280719, prior_gap=1000, target_context="boss",
        )
        self.assertIsNone(self.wider_rule(row_prep))
        dec_prep = self.engine.decide(state_from_round3_row(row_prep), scope="core_gcd", mode="log_proxy")
        self.assertEqual(dec_prep.rule_id, "GCD-030-DANCE-FULL-CP-PREP-AFTER-SECRET")

        row_late_sec = _base_log_row(dance=1, art=1, edge=2, dance_age=6800, secret_age=26000, target_context="boss")
        self.assertEqual(self.wider_rule(row_late_sec), ("dance-evis", 196819))
        dec_late_sec = self.engine.decide(state_from_round3_row(row_late_sec), scope="core_gcd", mode="log_proxy")
        self.assertEqual(dec_late_sec.rule_id, "GCD-015-ANY-DANCE-SECRET-READY")

        row_missing_sec = _base_log_row(dance=1, art=1, edge=4, dance_age=500, secret_age=None, target_context="boss")
        self.assertEqual(self.wider_rule(row_missing_sec), ("coup", 441776))
        dec_missing_sec = self.engine.decide(state_from_round3_row(row_missing_sec), scope="core_gcd", mode="log_proxy")
        self.assertEqual(dec_missing_sec.status, "unresolved")


class BatchAndCliTests(unittest.TestCase):
    def test_batch_api_and_cli_commands_with_rule_toggles(self):
        engine = PolicyEngine.from_file()
        states = [
            _base_realtime_state(cp=2, dance_active=True),
            _base_realtime_state(art_active=False, escalating_blade_stacks=4),
        ]
        results = engine.decide_batch(
            states,
            scope="core_gcd",
            mode="realtime",
            disable_rules=["GCD-060-ORDINARY-FULL-CP-PRIME-EDGE4"],
        )
        self.assertEqual([r.status for r in results], ["decided", "abstain"])

        cli = [sys.executable, str(POLICY_DIR / "engine.py")]

        val_proc = subprocess.run(cli + ["--validate"], capture_output=True, text=True, check=True)
        val_json = json.loads(val_proc.stdout)
        self.assertTrue(val_json["valid"])
        self.assertEqual(val_json["policy_version"], "1.0.0")
        self.assertEqual(val_json["freeze_status"], "frozen")
        self.assertEqual(val_json["counts"]["by_source_type"]["empirical_log"], 15)
        self.assertEqual(val_json["counts"]["by_source_type"]["unverified_hypothesis"], 8)

        toggle_proc = subprocess.run(
            cli + [
                "--scope", "core_gcd", "--mode", "realtime",
                "--disable-rule", "GCD-060-ORDINARY-FULL-CP-PRIME-EDGE4",
                "--state", json.dumps(_base_realtime_state(art_active=False, escalating_blade_stacks=4)),
            ],
            capture_output=True, text=True, check=True,
        )
        self.assertEqual(json.loads(toggle_proc.stdout)["abstain_reason"], "uncovered_state")

        cd_proc = subprocess.run(
            cli + [
                "--scope", "cooldown_launch", "--mode", "realtime",
                "--enable-rule", "CD-010-MAJOR-BURST-SYNC-LAUNCH",
                "--state", json.dumps(_base_realtime_state(
                    blades_ready=True, trinket_ready=True, secret_ready=True, dance_charges=2, art_active=True
                )),
            ],
            capture_output=True, text=True, check=True,
        )
        self.assertEqual(json.loads(cd_proc.stdout)["rule_id"], "CD-010-MAJOR-BURST-SYNC-LAUNCH")

        with tempfile.TemporaryDirectory() as tmp:
            batch_file = Path(tmp) / "batch.jsonl"
            batch_file.write_text("\n".join(json.dumps(s) for s in states) + "\n", encoding="utf-8")
            batch_proc = subprocess.run(
                cli + ["--scope", "core_gcd", "--mode", "realtime", "--batch", str(batch_file)],
                capture_output=True, text=True, check=True,
            )
            batch_json = json.loads(batch_proc.stdout)
            self.assertEqual(len(batch_json), 2)
            self.assertEqual(batch_json[0]["action"], "shadowstrike")
            self.assertEqual(batch_json[1]["rule_id"], "GCD-060-ORDINARY-FULL-CP-PRIME-EDGE4")


if __name__ == "__main__":
    unittest.main()
