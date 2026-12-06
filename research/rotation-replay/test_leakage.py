"""Causal anti-leakage, dual-mode replay, and holdout deduplication tests."""
from __future__ import annotations

import copy
import json
import sys
import unittest
from pathlib import Path

from battle_analysis import paths

REPLAY_DIR = paths.REPO_ROOT / "research" / "rotation-replay"
if str(REPLAY_DIR) not in sys.path:
    sys.path.insert(0, str(REPLAY_DIR))

from causal_state import (  # noqa: E402
    ARTS,
    BLADES,
    DANCE,
    DANCE_AURA,
    ESCALATING,
    REFILL,
    SECRET,
    SHADOW_STACK,
    CausalTimeline,
)
from holdout import (  # noqa: E402
    HOLDOUT_MANIFEST,
    METADATA_QUERY,
    RANKING_PAGE_QUERY,
    RAW_DIR,
    assert_metadata_only_query,
    load_prior_samples,
    stage5b_cache_dir,
    verify_deduplication,
)
from leakage import LeakageError, validate_causal_state  # noqa: E402
from policy_adapter import (  # noqa: E402
    BACKSTAB,
    COUP_DE_GRACE,
    EVISCERATE,
    GOREMAW,
    SHADOWSTRIKE,
    CallablePolicyAdapter,
    Decision,
    MockStage5APolicy,
    StateFingerprintPolicy,
)
from replay import evaluate_cast_aligned, evaluate_time_stepped  # noqa: E402


def _synthetic_pull() -> tuple[dict, dict[str, list[dict]]]:
    """Build a realistic synthetic Subtlety Rogue pull for deterministic leakage testing."""
    sample = {
        "code": "SYNTH00000000001",
        "fight": 1,
        "pull": 2,
        "player": "SyntheticRogue",
        "realm": "TestRealm",
        "character": 9990001,
        "actor": 10,
        "boss": 200,
        "key": 23,
        "fight_start": 0,
        "start": 10_000,
        "end": 26_000,
        "revision": 1,
    }
    actor, boss, fight = sample["actor"], sample["boss"], sample["fight"]

    def ev(stream: str, idx: int, ts: int, **kwargs) -> dict:
        return {
            "timestamp": ts,
            "fight": fight,
            "ref": f"synthetic/{stream}.json#/data/{idx}",
            **kwargs,
        }

    casts = [
        # Pre-pull finisher anchor at t=8000 (7 CP spent -> 0 bank)
        ev(
            "casts",
            0,
            8_000,
            type="cast",
            sourceID=actor,
            targetID=boss,
            abilityGameID=EVISCERATE,
            resourceActor=1,
            classResources=[
                {"type": 3, "amount": 90, "max": 100, "cost": 35},
                {"type": 4, "amount": 7, "max": 7, "cost": 7},
            ],
        ),
        # Pre-pull builder at t=9000
        ev(
            "casts",
            1,
            9_000,
            type="cast",
            sourceID=actor,
            targetID=boss,
            abilityGameID=BACKSTAB,
            resourceActor=1,
            classResources=[{"type": 3, "amount": 70, "max": 100, "cost": 40}],
        ),
        # In-pull opener: Shadow Blades + Shadow Dance at t=10500
        ev(
            "casts",
            2,
            10_500,
            type="cast",
            sourceID=actor,
            targetID=actor,
            abilityGameID=BLADES,
            resourceActor=1,
            classResources=[{"type": 3, "amount": 85, "max": 100, "cost": 0}],
        ),
        ev(
            "casts",
            3,
            10_500,
            type="cast",
            sourceID=actor,
            targetID=actor,
            abilityGameID=DANCE,
            resourceActor=1,
            classResources=[{"type": 3, "amount": 85, "max": 100, "cost": 0}],
        ),
        # Core cast 0: Secret Technique at same ms t=10500 (after Dance in cast stream)
        ev(
            "casts",
            4,
            10_500,
            type="cast",
            sourceID=actor,
            targetID=boss,
            abilityGameID=SECRET,
            resourceActor=1,
            classResources=[
                {"type": 3, "amount": 85, "max": 100, "cost": 30},
                {"type": 4, "amount": 7, "max": 7, "cost": 7},
            ],
        ),
        # Core cast 1: Shadowstrike at t=11500
        ev(
            "casts",
            5,
            11_500,
            type="cast",
            sourceID=actor,
            targetID=boss,
            abilityGameID=SHADOWSTRIKE,
            resourceActor=1,
            classResources=[{"type": 3, "amount": 80, "max": 100, "cost": 50}],
        ),
        # Core cast 2: Coup de Grace at t=12600 (7 CP spent)
        ev(
            "casts",
            6,
            12_600,
            type="cast",
            sourceID=actor,
            targetID=boss,
            abilityGameID=COUP_DE_GRACE,
            resourceActor=1,
            classResources=[
                {"type": 3, "amount": 60, "max": 100, "cost": 35},
                {"type": 4, "amount": 7, "max": 7, "cost": 7},
            ],
        ),
        # Core cast 3: Eviscerate at t=13700 (after refill -> 7 CP)
        ev(
            "casts",
            7,
            13_700,
            type="cast",
            sourceID=actor,
            targetID=boss,
            abilityGameID=EVISCERATE,
            resourceActor=1,
            classResources=[
                {"type": 3, "amount": 55, "max": 100, "cost": 35},
                {"type": 4, "amount": 7, "max": 7, "cost": 7},
            ],
        ),
        # Core cast 4: Backstab at t=16000 (after dance ends)
        ev(
            "casts",
            8,
            16_000,
            type="cast",
            sourceID=actor,
            targetID=boss,
            abilityGameID=BACKSTAB,
            resourceActor=1,
            classResources=[{"type": 3, "amount": 75, "max": 100, "cost": 40}],
        ),
        # Long idle/downtime gap from 16000 to 23000 (7 seconds, no casts/damage)
        # Core cast 5: Goremaw at t=23000
        ev(
            "casts",
            9,
            23_000,
            type="cast",
            sourceID=actor,
            targetID=boss,
            abilityGameID=GOREMAW,
            resourceActor=1,
            classResources=[{"type": 3, "amount": 100, "max": 100, "cost": 0}],
        ),
    ]

    resources = [
        # Pre-pull CP gain -> 7 CP before 10500
        ev("resources", 0, 9_020, sourceID=actor, targetID=actor, resourceChangeType=4, resourceChange=7, waste=0, maxResourceAmount=7, abilityGameID=BACKSTAB),
        # Refill after Secret Technique (t=10540 -> 7 CP)
        ev("resources", 1, 10_540, sourceID=actor, targetID=actor, resourceChangeType=4, resourceChange=7, waste=0, maxResourceAmount=7, abilityGameID=REFILL),
        # Refill after Coup de Grace (t=12640 -> 7 CP)
        ev("resources", 2, 12_640, sourceID=actor, targetID=actor, resourceChangeType=4, resourceChange=7, waste=0, maxResourceAmount=7, abilityGameID=REFILL),
        # Backstab gain at 16020 -> 2 CP
        ev("resources", 3, 16_020, sourceID=actor, targetID=actor, resourceChangeType=4, resourceChange=2, waste=0, maxResourceAmount=7, abilityGameID=BACKSTAB),
    ]

    buffs = [
        ev("buffs", 0, 9_010, type="applybuff", sourceID=actor, targetID=actor, abilityGameID=ARTS),
        ev("buffs", 1, 9_010, type="applybuffstack", sourceID=actor, targetID=actor, abilityGameID=SHADOW_STACK, stack=8),
        ev("buffs", 2, 9_010, type="applybuffstack", sourceID=actor, targetID=actor, abilityGameID=ESCALATING, stack=3),
        ev("buffs", 3, 10_500, type="applybuff", sourceID=actor, targetID=actor, abilityGameID=BLADES),
        ev("buffs", 4, 10_500, type="applybuff", sourceID=actor, targetID=actor, abilityGameID=DANCE_AURA),
        ev("buffs", 5, 10_520, type="removebuff", sourceID=actor, targetID=actor, abilityGameID=ARTS),
        ev("buffs", 6, 11_520, type="applybuff", sourceID=actor, targetID=actor, abilityGameID=ARTS),
        ev("buffs", 7, 11_520, type="applybuffstack", sourceID=actor, targetID=actor, abilityGameID=ESCALATING, stack=4),
        ev("buffs", 8, 12_620, type="removebuff", sourceID=actor, targetID=actor, abilityGameID=ARTS),
        ev("buffs", 9, 12_620, type="removebuff", sourceID=actor, targetID=actor, abilityGameID=ESCALATING),
        ev("buffs", 10, 15_500, type="removebuff", sourceID=actor, targetID=actor, abilityGameID=DANCE_AURA),
        ev("buffs", 11, 25_000, type="removebuff", sourceID=actor, targetID=actor, abilityGameID=BLADES),
    ]

    damage = [
        ev("damage", 0, 9_500, sourceID=actor, targetID=boss, targetInstance=1, abilityGameID=1, amount=1000),
        ev("damage", 1, 10_600, sourceID=actor, targetID=boss, targetInstance=1, abilityGameID=SECRET, amount=5000),
        ev("damage", 2, 11_600, sourceID=actor, targetID=boss, targetInstance=1, abilityGameID=SHADOWSTRIKE, amount=3000),
        ev("damage", 3, 12_700, sourceID=actor, targetID=boss, targetInstance=1, abilityGameID=COUP_DE_GRACE, amount=7000),
        ev("damage", 4, 15_800, sourceID=actor, targetID=boss, targetInstance=1, abilityGameID=1, amount=1000),
        ev("damage", 5, 22_900, sourceID=actor, targetID=boss, targetInstance=1, abilityGameID=1, amount=1000),
    ]

    streams = {
        "casts": casts,
        "resources": resources,
        "buffs": buffs,
        "damage": damage,
        "debuffs": [],
        "deaths": [],
        "combatant": [],
    }
    return sample, streams


def _mutate_future(streams: dict[str, list[dict]], cutoff_ms: int, actor: int, boss: int, fight: int) -> dict[str, list[dict]]:
    """Aggressively delete, alter, and inject fake events strictly AFTER `cutoff_ms`."""
    mutated = {k: [copy.deepcopy(e) for e in v if e["timestamp"] <= cutoff_ms] for k, v in streams.items()}
    t1 = cutoff_ms + 1
    t2 = cutoff_ms + 250
    mutated["casts"].extend(
        [
            {
                "timestamp": t1,
                "fight": fight,
                "type": "cast",
                "sourceID": actor,
                "targetID": actor,
                "abilityGameID": DANCE,
                "ref": f"injected/casts.json#/future/{t1}/0",
            },
            {
                "timestamp": t2,
                "fight": fight,
                "type": "cast",
                "sourceID": actor,
                "targetID": boss,
                "abilityGameID": SECRET,
                "resourceActor": 1,
                "classResources": [
                    {"type": 3, "amount": 10, "max": 100, "cost": 30},
                    {"type": 4, "amount": 7, "max": 7, "cost": 7},
                ],
                "ref": f"injected/casts.json#/future/{t2}/1",
            },
        ]
    )
    mutated["buffs"].extend(
        [
            {
                "timestamp": t1,
                "fight": fight,
                "type": "removebuff",
                "sourceID": actor,
                "targetID": actor,
                "abilityGameID": DANCE_AURA,
                "ref": f"injected/buffs.json#/future/{t1}/0",
            },
            {
                "timestamp": t1,
                "fight": fight,
                "type": "applybuffstack",
                "sourceID": actor,
                "targetID": actor,
                "abilityGameID": ESCALATING,
                "stack": 4,
                "ref": f"injected/buffs.json#/future/{t1}/1",
            },
        ]
    )
    mutated["resources"].append(
        {
            "timestamp": t1,
            "fight": fight,
            "sourceID": actor,
            "targetID": actor,
            "resourceChangeType": 4,
            "resourceChange": 7,
            "waste": 0,
            "maxResourceAmount": 7,
            "abilityGameID": REFILL,
            "ref": f"injected/resources.json#/future/{t1}/0",
        }
    )
    mutated["damage"].append(
        {
            "timestamp": t1,
            "fight": fight,
            "sourceID": actor,
            "targetID": boss + 99,
            "targetInstance": 2,
            "abilityGameID": 1,
            "amount": 9999,
            "ref": f"injected/damage.json#/future/{t1}/0",
        }
    )
    return mutated


class AntiLeakageTests(unittest.TestCase):
    def test_mode_a_future_event_mutation_invariance(self) -> None:
        sample, streams = _synthetic_pull()
        policy = StateFingerprintPolicy()
        baseline = evaluate_cast_aligned(CausalTimeline(sample, streams), policy)["records"]
        self.assertGreaterEqual(len(baseline), 5)

        for cutoff in (10_500, 11_500, 12_600, 13_700, 16_000):
            mutated = _mutate_future(streams, cutoff, sample["actor"], sample["boss"], sample["fight"])
            replay_mut = evaluate_cast_aligned(CausalTimeline(sample, mutated), policy)["records"]
            base_prefix = [r for r in baseline if r["timestamp"] <= cutoff]
            mut_prefix = [r for r in replay_mut if r["timestamp"] <= cutoff]
            self.assertEqual(len(base_prefix), len(mut_prefix), f"Record count drifted at cutoff={cutoff}")
            for b, m in zip(base_prefix, mut_prefix, strict=True):
                self.assertEqual(b["input_state"], m["input_state"], f"State leaked future at cutoff={cutoff}")
                self.assertEqual(b["state_refs"], m["state_refs"], f"Refs leaked future at cutoff={cutoff}")
                self.assertEqual(b["prediction"], m["prediction"], f"Prediction leaked future at cutoff={cutoff}")

    def test_mode_b_future_event_mutation_invariance_both_strategies(self) -> None:
        sample, streams = _synthetic_pull()
        policy = StateFingerprintPolicy()

        for strategy in ("gcd-aligned", "fixed-grid"):
            baseline = evaluate_time_stepped(
                CausalTimeline(sample, streams), policy, step_strategy=strategy, gcd_ms=1000, idle_step_ms=1000
            )["records"]
            self.assertGreater(len(baseline), 8)

            for cutoff in (11_000, 12_500, 14_000, 17_000):
                mutated = _mutate_future(streams, cutoff, sample["actor"], sample["boss"], sample["fight"])
                replay_mut = evaluate_time_stepped(
                    CausalTimeline(sample, mutated), policy, step_strategy=strategy, gcd_ms=1000, idle_step_ms=1000
                )["records"]
                base_prefix = [r for r in baseline if r["timestamp"] <= cutoff]
                mut_prefix = [r for r in replay_mut if r["timestamp"] <= cutoff]
                self.assertEqual(
                    [r["timestamp"] for r in base_prefix],
                    [r["timestamp"] for r in mut_prefix],
                    f"Tick schedule leaked future for strategy={strategy} cutoff={cutoff}",
                )
                for b, m in zip(base_prefix, mut_prefix, strict=True):
                    self.assertEqual(b["input_state"], m["input_state"], f"Mode B state leaked at {strategy}/{cutoff}")
                    self.assertEqual(b["state_refs"], m["state_refs"], f"Mode B refs leaked at {strategy}/{cutoff}")
                    self.assertEqual(b["prediction"], m["prediction"], f"Mode B prediction leaked at {strategy}/{cutoff}")

    def test_mode_a_current_action_outcome_mutation_invariance(self) -> None:
        """Mutating the current cast's spell, target, cost, actual_cp, or refill must NOT alter state(t)."""
        sample, streams = _synthetic_pull()
        policy = StateFingerprintPolicy()
        target_t = 12_600  # Coup de Grace spender with CP=7, cost=35, followed by refill at 12640

        base_records = evaluate_cast_aligned(CausalTimeline(sample, streams), policy)["records"]
        base_target = next(r for r in base_records if r["timestamp"] == target_t)

        mutated = copy.deepcopy(streams)
        for cast in mutated["casts"]:
            if cast["timestamp"] == target_t:
                cast["abilityGameID"] = EVISCERATE  # different core spell
                cast["targetID"] = 999
                cast["targetInstance"] = 7
                # Mutate cost and remove/alter type=4 actual_cp completely; keep pre-action energy amount/max.
                cast["classResources"] = [
                    {"type": 3, "amount": 60, "max": 100, "cost": 99},
                    {"type": 4, "amount": 1, "max": 7, "cost": 1},
                ]
        # Delete the refill at 12640 and inject a fake refill at 12600 (same ms)
        mutated["resources"] = [r for r in mutated["resources"] if r["timestamp"] != 12_640]
        mutated["resources"].append(
            {
                "timestamp": target_t,
                "fight": sample["fight"],
                "sourceID": sample["actor"],
                "targetID": sample["actor"],
                "resourceChangeType": 4,
                "resourceChange": 5,
                "waste": 0,
                "maxResourceAmount": 7,
                "abilityGameID": REFILL,
                "ref": "injected/resources.json#/same-ms-refill",
            }
        )

        mut_records = evaluate_cast_aligned(CausalTimeline(sample, mutated), policy)["records"]
        mut_target = next(r for r in mut_records if r["timestamp"] == target_t)
        self.assertEqual(base_target["input_state"], mut_target["input_state"])
        self.assertEqual(base_target["state_refs"], mut_target["state_refs"])
        self.assertEqual(base_target["prediction"], mut_target["prediction"])

    def test_same_ms_non_preceding_events_do_not_leak(self) -> None:
        sample, streams = _synthetic_pull()
        policy = StateFingerprintPolicy()
        target_t = 11_500  # Shadowstrike

        base_rec = next(
            r for r in evaluate_cast_aligned(CausalTimeline(sample, streams), policy)["records"] if r["timestamp"] == target_t
        )
        mutated = copy.deepcopy(streams)
        # Inject same-ms CP gain, buff removal, stack change, second target hit, and a LATER cast on same ms
        mutated["resources"].append(
            {
                "timestamp": target_t,
                "fight": sample["fight"],
                "sourceID": sample["actor"],
                "targetID": sample["actor"],
                "resourceChangeType": 4,
                "resourceChange": 2,
                "waste": 0,
                "maxResourceAmount": 7,
                "abilityGameID": SHADOWSTRIKE,
                "ref": "injected/same-ms-cp",
            }
        )
        mutated["buffs"].append(
            {
                "timestamp": target_t,
                "fight": sample["fight"],
                "type": "applybuff",
                "sourceID": sample["actor"],
                "targetID": sample["actor"],
                "abilityGameID": ARTS,
                "ref": "injected/same-ms-art",
            }
        )
        mutated["damage"].append(
            {
                "timestamp": target_t,
                "fight": sample["fight"],
                "sourceID": sample["actor"],
                "targetID": sample["boss"] + 5,
                "targetInstance": 2,
                "abilityGameID": 1,
                "amount": 500,
                "ref": "injected/same-ms-dmg",
            }
        )
        # Append a Dance cast AFTER the 11500 Shadowstrike cast in the same millisecond
        insert_idx = next(i for i, c in enumerate(mutated["casts"]) if c["timestamp"] == target_t) + 1
        mutated["casts"].insert(
            insert_idx,
            {
                "timestamp": target_t,
                "fight": sample["fight"],
                "type": "cast",
                "sourceID": sample["actor"],
                "targetID": sample["actor"],
                "abilityGameID": DANCE,
                "ref": "injected/same-ms-later-dance",
            },
        )

        mut_rec = next(
            r for r in evaluate_cast_aligned(CausalTimeline(sample, mutated), policy)["records"] if r["timestamp"] == target_t
        )
        self.assertEqual(base_rec["input_state"], mut_rec["input_state"])
        self.assertEqual(base_rec["prediction"], mut_rec["prediction"])
        # Ties must still be visible in audit_meta (outside input_state)
        self.assertGreaterEqual(mut_rec["audit_meta"]["same_ms_cp_gains"], 1)
        self.assertIn(ARTS, mut_rec["audit_meta"]["same_ms_aura_ties"])

    def test_validate_causal_state_rejects_forbidden_and_future_inputs(self) -> None:
        sample, streams = _synthetic_pull()
        tl = CausalTimeline(sample, streams)
        valid_state, valid_refs, _ = tl.state_at(11_500, mode="cast_aligned")

        for bad_key in ("action", "actual_cp", "cost", "refill", "dance_remaining_ms", "next_dance_in_ms", "future_target"):
            tampered = {**valid_state, bad_key: 1}
            with self.assertRaises(LeakageError, msg=f"Failed to reject forbidden key {bad_key}"):
                validate_causal_state(tampered, 11_500)

        with self.assertRaises(LeakageError):
            validate_causal_state({**valid_state, "unknown_extra_field": 42}, 11_500)

        with self.assertRaises(LeakageError):
            validate_causal_state({**valid_state, "dance_age_ms": -5}, 11_500)

        # Future ref rejection
        bad_refs = {**valid_refs, "prior": "fake/future.json#/0"}
        with self.assertRaises(LeakageError):
            validate_causal_state(valid_state, 11_500, state_refs=bad_refs, event_timestamps={**tl.event_timestamps, "fake/future.json#/0": 11_501})

        # Unapproved same-ms ref rejection
        same_ms_refs = {**valid_refs, "prior": "fake/same.json#/0"}
        with self.assertRaises(LeakageError):
            validate_causal_state(valid_state, 11_500, state_refs=same_ms_refs, event_timestamps={**tl.event_timestamps, "fake/same.json#/0": 11_500})

        # Mode B must not expose cast-aligned energy
        step_state, _, _ = tl.state_at(11_500, mode="time_stepped")
        self.assertIsNone(step_state["energy"])
        with self.assertRaises(LeakageError):
            validate_causal_state({**step_state, "energy": 80}, 11_500)

    def test_dual_mode_classification_and_observability_boundaries(self) -> None:
        sample, streams = _synthetic_pull()
        tl = CausalTimeline(sample, streams)

        # Custom callable adapter exercising hit, acceptable_variant, miss, and unpredictable
        def action_fn(state: dict) -> Decision:
            off = state["offset_ms"]
            if off == 500:  # actual SECRET
                return Decision(decision_kind="cast", action=SECRET, rule_id="test.hit", rule_source="test")
            if off == 1500:  # actual SHADOWSTRIKE -> predict BACKSTAB with SHADOWSTRIKE as alternative
                return Decision(
                    decision_kind="cast",
                    action=BACKSTAB,
                    alternatives=(SHADOWSTRIKE,),
                    rule_id="test.variant",
                    rule_source="test",
                )
            if off == 2600:  # actual COUP_DE_GRACE -> predict EVISCERATE (miss)
                return Decision(decision_kind="cast", action=EVISCERATE, rule_id="test.miss", rule_source="test")
            return Decision(decision_kind="uncovered", rule_id=None, rule_source="test", reason="test_uncovered")

        adapter = CallablePolicyAdapter("test-callable", action_fn)
        res_a = evaluate_cast_aligned(tl, adapter)
        ec = res_a["metrics"]["error_classification"]
        self.assertEqual(ec["hit"], 1)
        self.assertEqual(ec["acceptable_variant"], 1)
        self.assertEqual(ec["miss"], 1)
        self.assertEqual(ec["unpredictable"], 3)

        # Mode B on mock policy must distinguish verifiable vs observability-bounded ticks (16s-23s downtime gap!)
        res_b = evaluate_time_stepped(tl, MockStage5APolicy(), step_strategy="gcd-aligned")
        all_t = res_b["metrics"]["all_ticks"]["total_ticks"]
        ver_t = res_b["metrics"]["verifiable_subset"]["total_ticks"]
        bnd_t = res_b["metrics"]["observability_bounded_subset"]["total_ticks"]
        self.assertEqual(all_t, ver_t + bnd_t)
        self.assertGreater(ver_t, 0)
        self.assertGreater(bnd_t, 0)
        self.assertGreater(res_b["observability_boundary_counts"].get("downtime_unobservable", 0), 0)

    def test_frozen_holdout_manifest_deduplication_and_stage5a_isolation(self) -> None:
        # 1. Stage 5A query guardrails
        assert_metadata_only_query(METADATA_QUERY)
        assert_metadata_only_query(RANKING_PAGE_QUERY)
        for bad_query in ("query{events(dataType:Casts){data}}", "query{Buffs}", "query{DamageDone}"):
            with self.assertRaises(ValueError):
                assert_metadata_only_query(bad_query)

        # 2. Frozen manifest exists and is strictly metadata-only
        self.assertTrue(HOLDOUT_MANIFEST.is_file(), f"Missing frozen holdout manifest: {HOLDOUT_MANIFEST}")
        manifest = json.loads(HOLDOUT_MANIFEST.read_bytes())
        self.assertEqual(manifest["stage"], "5A-frozen-metadata-only")
        self.assertFalse(manifest["event_streams_read_during_freeze"])
        samples = manifest["samples"]
        self.assertGreaterEqual(len(samples), 12)

        # 3. Strict zero overlap with all 59 prior samples
        prior, prior_counts = load_prior_samples()
        self.assertEqual(prior_counts["total_prior"], 59)
        dedup = verify_deduplication(samples, prior)
        self.assertTrue(dedup["zero_overlap_passed"], f"Holdout overlaps detected: {dedup['overlaps']}")

        # 4. Every sample matches frozen selection criteria and has NO Stage 5B event cache on disk in Stage 5A
        for row in samples:
            self.assertIn(row["key"], (23, 24))
            self.assertTrue("2026-11-15" <= row["date_utc"] <= "2026-12-06", row)
            self.assertEqual((row["game_version"], row["log_version"]), (1, 17))
            self.assertFalse(
                stage5b_cache_dir(row, RAW_DIR).exists(),
                f"Stage 5A anti-leakage violation: raw event cache exists for holdout sample {row['code']}",
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
