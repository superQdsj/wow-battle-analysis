"""Causal anti-leakage, dual-mode replay, 1-to-1 timing, verifiability, and holdout tests."""
from __future__ import annotations

import copy
from hashlib import sha256
import json
import sys
import unittest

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
    PREMED,
    REFILL,
    SECRET,
    SHADOW_STACK,
    SILENT,
    VANISH_AURA,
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
    SHADOW_BLADES,
    SHADOW_DANCE,
    SHADOWSTRIKE,
    SHURIKEN_STORM,
    CallablePolicyAdapter,
    Decision,
    MockStage5APolicy,
    StateFingerprintPolicy,
    build_phase4_policy_adapter,
    causal_state_to_phase4_state,
)
from replay import (  # noqa: E402
    _classify_mode_a,
    evaluate_cast_aligned,
    evaluate_time_stepped,
)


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
        # Long 7s downtime gap from 16000 to 23000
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
        ev("resources", 0, 9_020, sourceID=actor, targetID=actor, resourceChangeType=4, resourceChange=7, waste=0, maxResourceAmount=7, abilityGameID=BACKSTAB),
        ev("resources", 1, 10_540, sourceID=actor, targetID=actor, resourceChangeType=4, resourceChange=7, waste=0, maxResourceAmount=7, abilityGameID=REFILL),
        ev("resources", 2, 12_640, sourceID=actor, targetID=actor, resourceChangeType=4, resourceChange=7, waste=0, maxResourceAmount=7, abilityGameID=REFILL),
        ev("resources", 3, 16_020, sourceID=actor, targetID=actor, resourceChangeType=4, resourceChange=2, waste=0, maxResourceAmount=7, abilityGameID=BACKSTAB),
    ]

    buffs = [
        ev("buffs", 0, 9_010, type="applybuff", sourceID=actor, targetID=actor, abilityGameID=ARTS),
        ev("buffs", 1, 9_010, type="applybuffstack", sourceID=actor, targetID=actor, abilityGameID=SHADOW_STACK, stack=8),
        ev("buffs", 2, 9_010, type="applybuffstack", sourceID=actor, targetID=actor, abilityGameID=ESCALATING, stack=3),
        ev("buffs", 3, 9_010, type="removebuff", sourceID=actor, targetID=actor, abilityGameID=DANCE_AURA),
        ev("buffs", 4, 10_500, type="applybuff", sourceID=actor, targetID=actor, abilityGameID=BLADES),
        ev("buffs", 5, 10_500, type="applybuff", sourceID=actor, targetID=actor, abilityGameID=DANCE_AURA),
        ev("buffs", 6, 10_520, type="removebuff", sourceID=actor, targetID=actor, abilityGameID=ARTS),
        ev("buffs", 7, 11_520, type="applybuff", sourceID=actor, targetID=actor, abilityGameID=ARTS),
        ev("buffs", 8, 11_520, type="applybuffstack", sourceID=actor, targetID=actor, abilityGameID=ESCALATING, stack=4),
        ev("buffs", 9, 12_620, type="removebuff", sourceID=actor, targetID=actor, abilityGameID=ARTS),
        ev("buffs", 10, 12_620, type="removebuff", sourceID=actor, targetID=actor, abilityGameID=ESCALATING),
        ev("buffs", 11, 15_500, type="removebuff", sourceID=actor, targetID=actor, abilityGameID=DANCE_AURA),
        ev("buffs", 12, 25_000, type="removebuff", sourceID=actor, targetID=actor, abilityGameID=BLADES),
    ]

    damage = [
        ev("damage", 0, 9_500, sourceID=actor, targetID=boss, targetInstance=1, abilityGameID=1, amount=1000),
        ev("damage", 1, 10_600, sourceID=actor, targetID=boss, targetInstance=1, abilityGameID=SECRET, amount=5000),
        ev("damage", 2, 11_600, sourceID=actor, targetID=boss, targetInstance=1, abilityGameID=SHADOWSTRIKE, amount=3000),
        ev("damage", 3, 12_700, sourceID=actor, targetID=boss, targetInstance=1, abilityGameID=COUP_DE_GRACE, amount=7000),
        ev("damage", 4, 14_500, sourceID=actor, targetID=boss, targetInstance=1, abilityGameID=1, amount=1000),
        ev("damage", 5, 15_800, sourceID=actor, targetID=boss, targetInstance=1, abilityGameID=1, amount=1000),
        ev("damage", 6, 22_900, sourceID=actor, targetID=boss, targetInstance=1, abilityGameID=1, amount=1000),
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
            self.assertEqual(len(base_prefix), len(mut_prefix))
            for b, m in zip(base_prefix, mut_prefix, strict=True):
                self.assertEqual(b["input_state"], m["input_state"])
                self.assertEqual(b["state_refs"], m["state_refs"])
                self.assertEqual(b["prediction"], m["prediction"])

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
                self.assertEqual([r["timestamp"] for r in base_prefix], [r["timestamp"] for r in mut_prefix])
                for b, m in zip(base_prefix, mut_prefix, strict=True):
                    self.assertEqual(b["input_state"], m["input_state"])
                    self.assertEqual(b["state_refs"], m["state_refs"])
                    self.assertEqual(b["prediction"], m["prediction"])

    def test_mode_a_current_action_outcome_mutation_invariance(self) -> None:
        """Mutating the current cast's spell, target, cost, actual_cp, or refill must NOT alter state(t)."""
        sample, streams = _synthetic_pull()
        policy = StateFingerprintPolicy()
        target_t = 12_600

        base_target = next(
            r for r in evaluate_cast_aligned(CausalTimeline(sample, streams), policy)["records"] if r["timestamp"] == target_t
        )

        mutated = copy.deepcopy(streams)
        for cast in mutated["casts"]:
            if cast["timestamp"] == target_t:
                cast["abilityGameID"] = EVISCERATE
                cast["targetID"] = 999
                cast["targetInstance"] = 7
                cast["classResources"] = [
                    {"type": 3, "amount": 60, "max": 100, "cost": 99},
                    {"type": 4, "amount": 1, "max": 7, "cost": 1},
                ]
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

        mut_target = next(
            r for r in evaluate_cast_aligned(CausalTimeline(sample, mutated), policy)["records"] if r["timestamp"] == target_t
        )
        self.assertEqual(base_target["input_state"], mut_target["input_state"])
        self.assertEqual(base_target["state_refs"], mut_target["state_refs"])
        self.assertEqual(base_target["prediction"], mut_target["prediction"])

    def test_strict_no_current_cast_energy_and_disclosures(self) -> None:
        """With include_current_cast_energy=False, mutating even current cast's energy amount has 0 effect."""
        sample, streams = _synthetic_pull()
        policy = StateFingerprintPolicy()
        target_t = 12_600

        base_target = next(
            r
            for r in evaluate_cast_aligned(
                CausalTimeline(sample, streams), policy, include_current_cast_energy=False
            )["records"]
            if r["timestamp"] == target_t
        )
        self.assertIsNone(base_target["input_state"]["energy"])
        self.assertEqual(base_target["input_state"]["energy_source"], "excluded_by_strict_mode")

        mutated = copy.deepcopy(streams)
        for cast in mutated["casts"]:
            if cast["timestamp"] == target_t:
                cast["classResources"][0]["amount"] = 5

        mut_target = next(
            r
            for r in evaluate_cast_aligned(
                CausalTimeline(sample, mutated), policy, include_current_cast_energy=False
            )["records"]
            if r["timestamp"] == target_t
        )
        self.assertEqual(base_target["input_state"], mut_target["input_state"])
        self.assertEqual(base_target["prediction"], mut_target["prediction"])

        # Open-loop & player-timing disclosures on Mode B
        tl = CausalTimeline(sample, streams)
        res_gcd = evaluate_time_stepped(tl, MockStage5APolicy(), step_strategy="gcd-aligned")
        res_fix = evaluate_time_stepped(tl, MockStage5APolicy(), step_strategy="fixed-grid")
        self.assertTrue(res_gcd["methodology_disclosures"]["open_loop_historical_state"])
        self.assertTrue(res_gcd["methodology_disclosures"]["tick_schedule_depends_on_past_player_casts"])
        self.assertTrue(res_fix["methodology_disclosures"]["open_loop_historical_state"])
        self.assertFalse(res_fix["methodology_disclosures"]["tick_schedule_depends_on_past_player_casts"])

    def test_same_ms_non_preceding_events_do_not_leak(self) -> None:
        sample, streams = _synthetic_pull()
        policy = StateFingerprintPolicy()
        target_t = 11_500

        base_rec = next(
            r for r in evaluate_cast_aligned(CausalTimeline(sample, streams), policy)["records"] if r["timestamp"] == target_t
        )
        mutated = copy.deepcopy(streams)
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
        self.assertTrue(mut_rec["audit_meta"]["same_ms_cross_stream_ambiguous"])
        self.assertGreaterEqual(mut_rec["audit_meta"]["same_ms_cp_gains"], 1)
        self.assertIn(ARTS, mut_rec["audit_meta"]["same_ms_aura_ties"])

    def test_unobserved_buffs_never_silently_inactive(self) -> None:
        """Unobserved buffs MUST remain `None` (never coerced to `0` or `False`)."""
        sample, streams = _synthetic_pull()
        # Strip all buff events before 12000; add removebuffs at 12000.
        actor, fight = sample["actor"], sample["fight"]
        streams["buffs"] = [
            {"timestamp": 12_000, "fight": fight, "type": "removebuff", "sourceID": actor, "targetID": actor, "abilityGameID": DANCE_AURA, "ref": "b/0"},
            {"timestamp": 12_000, "fight": fight, "type": "removebuff", "sourceID": actor, "targetID": actor, "abilityGameID": VANISH_AURA, "ref": "b/1"},
        ]
        tl = CausalTimeline(sample, streams)
        state_before, _, _ = tl.state_at(11_500, mode="time_stepped")
        for field in ("dance", "blades", "art", "stacks", "edge", "silent", "pre", "vanish"):
            self.assertIsNone(state_before[field], f"Unobserved aura {field!r} was silently coerced to {state_before[field]!r}")
        self.assertEqual(
            state_before["observability"]["unobserved_auras"],
            ["art", "blades", "dance", "edge", "pre", "silent", "stacks", "vanish"],
        )

        # Mock policy must abstain (NOT treat dance=None as out-of-dance!)
        dec = MockStage5APolicy().decide_action(state_before)
        self.assertEqual(dec.decision_kind, "abstain")
        self.assertEqual(dec.reason, "unobserved_dance_aura")

        # After removebuff at 12000, dance == 0 and vanish is False (observed inactive!)
        state_after, _, _ = tl.state_at(12_100, mode="time_stepped")
        self.assertEqual(state_after["dance"], 0)
        self.assertIs(state_after["vanish"], False)
        self.assertNotIn("dance", state_after["observability"]["unobserved_auras"])
        self.assertNotIn("vanish", state_after["observability"]["unobserved_auras"])
        # Other buffs still unobserved
        self.assertIsNone(state_after["blades"])
        self.assertIsNone(state_after["art"])

    def test_validate_causal_state_rejects_forbidden_and_future_inputs(self) -> None:
        sample, streams = _synthetic_pull()
        tl = CausalTimeline(sample, streams)
        valid_state, valid_refs, _ = tl.state_at(11_500, mode="cast_aligned")

        for bad_key in ("action", "actual_cp", "cost", "refill", "dance_remaining_ms", "next_dance_in_ms", "future_target"):
            with self.assertRaises(LeakageError):
                validate_causal_state({**valid_state, bad_key: 1}, 11_500)

        with self.assertRaises(LeakageError):
            validate_causal_state({**valid_state, "unknown_extra_field": 42}, 11_500)

        with self.assertRaises(LeakageError):
            validate_causal_state({**valid_state, "dance_age_ms": -5}, 11_500)

        bad_refs = {**valid_refs, "prior": "fake/future.json#/0"}
        with self.assertRaises(LeakageError):
            validate_causal_state(valid_state, 11_500, state_refs=bad_refs, event_timestamps={**tl.event_timestamps, "fake/future.json#/0": 11_501})

        same_ms_refs = {**valid_refs, "prior": "fake/same.json#/0"}
        with self.assertRaises(LeakageError):
            validate_causal_state(valid_state, 11_500, state_refs=same_ms_refs, event_timestamps={**tl.event_timestamps, "fake/same.json#/0": 11_500})

        step_state, _, _ = tl.state_at(11_500, mode="time_stepped")
        self.assertIsNone(step_state["energy"])
        with self.assertRaises(LeakageError):
            validate_causal_state({**step_state, "energy": 80}, 11_500)

    def test_mode_b_overlapping_windows_and_one_to_one_deduplication(self) -> None:
        """Overlapping windows must be audited at window-level and deduplicated 1-to-1 at event-level."""
        sample, streams = _synthetic_pull()
        actor, boss, fight = sample["actor"], sample["boss"], sample["fight"]
        # Create a clean 2-second pull with ONE actual BACKSTAB at t=10700.
        sample["start"], sample["end"] = 10_000, 11_600
        streams["casts"] = [
            {
                "timestamp": 8_000,
                "fight": fight,
                "type": "cast",
                "sourceID": actor,
                "targetID": boss,
                "abilityGameID": EVISCERATE,
                "resourceActor": 1,
                "classResources": [{"type": 3, "amount": 90, "max": 100, "cost": 35}, {"type": 4, "amount": 7, "max": 7, "cost": 7}],
                "ref": "ov/casts/0",
            },
            {
                "timestamp": 10_700,
                "fight": fight,
                "type": "cast",
                "sourceID": actor,
                "targetID": boss,
                "abilityGameID": BACKSTAB,
                "resourceActor": 1,
                "classResources": [{"type": 3, "amount": 80, "max": 100, "cost": 40}],
                "ref": "ov/casts/1",
            },
        ]
        streams["resources"] = []
        streams["damage"] = [
            {"timestamp": 9_800, "fight": fight, "sourceID": actor, "targetID": boss, "targetInstance": 1, "abilityGameID": 1, "amount": 500, "ref": "ov/dmg/0"},
            {"timestamp": 10_400, "fight": fight, "sourceID": actor, "targetID": boss, "targetInstance": 1, "abilityGameID": 1, "amount": 500, "ref": "ov/dmg/1"},
        ]
        tl = CausalTimeline(sample, streams)

        # Predict BACKSTAB on every tick at t=10000 and t=10500 (both windows cover 10700!).
        def timing_fn(state: dict) -> Decision:
            if state["timestamp"] in (10_000, 10_500):
                return Decision(decision_kind="cast", action=BACKSTAB, rule_id="test.dup", rule_source="test")
            return Decision(decision_kind="unresolved", rule_id=None, rule_source="test")

        policy = CallablePolicyAdapter("overlap-test", timing_fn, timing_fn)
        res = evaluate_time_stepped(tl, policy, step_strategy="fixed-grid", gcd_ms=500, match_window_ms=1000)

        # Window level: BOTH tick 10000 [10000,11000) and tick 10500 [10500,11500) see cast 10700!
        w_audit = res["window_level"]["all_ticks"]["window_overlap_audit"]
        self.assertEqual(w_audit["window_positive_matches"], 2)
        self.assertEqual(w_audit["unique_actual_casts_matched"], 1)
        self.assertEqual(w_audit["duplicate_actual_cast_matches"], 1)

        # Event-level 1-to-1: actual cast 10700 can ONLY be matched ONCE (by closer tick 10500, delta=+200ms)!
        ev1 = res["event_level_one_to_one"]["gcd_core"]
        self.assertEqual(ev1["actual_events"], 1)
        self.assertEqual(ev1["predicted_cast_ticks"], 2)
        self.assertEqual(ev1["exact_matched_1to1"], 1)
        self.assertEqual(ev1["unmatched_predictions_fp"], 1)
        self.assertEqual(ev1["duplicate_prediction_on_already_claimed_event"], 1)
        self.assertEqual(ev1["exact_precision"], 0.5)
        self.assertEqual(ev1["exact_recall"], 1.0)
        self.assertEqual(ev1["timing_delta_ms"]["median"], 200)

    def test_mode_b_same_ms_gcd_and_off_gcd_channels_do_not_conflict(self) -> None:
        """Simultaneous GCD + off-GCD burst casts at same millisecond must never falsely collide."""
        sample, streams = _synthetic_pull()
        sample["start"], sample["end"] = 10_500, 11_000
        tl = CausalTimeline(sample, streams)
        # At t=10500: BLADES (off-GCD), DANCE (off-GCD), SECRET (GCD) all occur simultaneously!

        # 1. Predict GCD SECRET at 10500 -> exact hit in gcd_core channel
        pol_gcd = CallablePolicyAdapter(
            "gcd-only",
            lambda s: Decision(decision_kind="cast", action=SECRET, rule_id="t.gcd", rule_source="test"),
            lambda s: Decision(decision_kind="cast", action=SECRET, rule_id="t.gcd", rule_source="test"),
        )
        res_gcd = evaluate_time_stepped(tl, pol_gcd, step_strategy="fixed-grid", gcd_ms=1000, match_window_ms=1000)
        self.assertEqual(res_gcd["records"][0]["outcome"], "pred_cast_exact_hit")
        self.assertEqual(res_gcd["event_level_one_to_one"]["gcd_core"]["exact_matched_1to1"], 1)

        # 2. Predict off-GCD DANCE at 10500 -> exact hit in off_gcd_burst channel (zero conflict with SECRET)
        pol_off = CallablePolicyAdapter(
            "off-gcd",
            lambda s: Decision(decision_kind="cast", action=SHADOW_DANCE, rule_id="t.dance", rule_source="test"),
            lambda s: Decision(decision_kind="cast", action=SHADOW_DANCE, rule_id="t.dance", rule_source="test"),
        )
        res_off = evaluate_time_stepped(tl, pol_off, step_strategy="fixed-grid", gcd_ms=1000, match_window_ms=1000)
        self.assertEqual(res_off["records"][0]["outcome"], "pred_cast_exact_hit")
        self.assertEqual(res_off["event_level_one_to_one"]["off_gcd_burst"]["exact_matched_1to1"], 1)

        # 3. Remove SECRET so ONLY off-GCD DANCE+BLADES occur at 10500; predicting GCD EVISCERATE must be
        #    `pred_cast_actual_wait` (no GCD cast), NOT `pred_cast_wrong_spell` against DANCE!
        streams_no_gcd = copy.deepcopy(streams)
        streams_no_gcd["casts"] = [c for c in streams_no_gcd["casts"] if not (c["timestamp"] == 10_500 and c["abilityGameID"] == SECRET)]
        tl_no_gcd = CausalTimeline(sample, streams_no_gcd)
        pol_evis = CallablePolicyAdapter(
            "evis-vs-dance",
            lambda s: Decision(decision_kind="cast", action=EVISCERATE, rule_id="t.evis", rule_source="test"),
            lambda s: Decision(decision_kind="cast", action=EVISCERATE, rule_id="t.evis", rule_source="test"),
        )
        res_no_gcd = evaluate_time_stepped(tl_no_gcd, pol_evis, step_strategy="fixed-grid", gcd_ms=1000, match_window_ms=1000)
        self.assertEqual(res_no_gcd["records"][0]["outcome"], "pred_cast_actual_wait")

    def test_mode_b_window_boundary_timestamps(self) -> None:
        """Window [t, t + match_window_ms) must include t and t+w-1, and exclude t-1 and t+w."""
        sample, streams = _synthetic_pull()
        actor, boss, fight = sample["actor"], sample["boss"], sample["fight"]
        sample["start"], sample["end"] = 11_000, 11_500  # single tick at t=11000

        def run_with_cast_at(cast_ts: int) -> str:
            st = copy.deepcopy(streams)
            st["casts"] = [
                {
                    "timestamp": cast_ts,
                    "fight": fight,
                    "type": "cast",
                    "sourceID": actor,
                    "targetID": boss,
                    "abilityGameID": BACKSTAB,
                    "ref": f"bnd/cast/{cast_ts}",
                }
            ]
            tl = CausalTimeline(sample, st)
            pol = CallablePolicyAdapter(
                "bnd",
                lambda s: Decision(decision_kind="cast", action=BACKSTAB, rule_id="b", rule_source="test"),
                lambda s: Decision(decision_kind="cast", action=BACKSTAB, rule_id="b", rule_source="test"),
            )
            return evaluate_time_stepped(tl, pol, step_strategy="fixed-grid", gcd_ms=1000, match_window_ms=1000)["records"][0]["outcome"]

        self.assertEqual(run_with_cast_at(10_999), "pred_cast_actual_wait")  # t - 1 -> excluded
        self.assertEqual(run_with_cast_at(11_000), "pred_cast_exact_hit")    # t -> included
        self.assertEqual(run_with_cast_at(11_999), "pred_cast_exact_hit")    # t + w - 1 -> included
        self.assertEqual(run_with_cast_at(12_000), "pred_cast_actual_wait")  # t + w -> excluded

    def test_mode_b_four_tier_verifiability_and_abstain_never_wait(self) -> None:
        """Tight verifiability tiers: abstain/unresolved NEVER counted as wait; energy/proxy spells are partial."""
        sample, streams = _synthetic_pull()
        tl = CausalTimeline(sample, streams)

        def timing_fn(state: dict) -> Decision:
            t = state["timestamp"]
            if t == 10_000:
                return Decision(decision_kind="unresolved", rule_id=None, rule_source="test", reason="no_timing_rule")
            if t == 11_000:
                return Decision(decision_kind="abstain", rule_id=None, rule_source="test", reason="missing_info")
            if t == 12_000:
                # Only 500ms after 11500 GCD cast -> predicted_while_on_gcd -> unverifiable_state
                return Decision(decision_kind="cast", action=BACKSTAB, rule_id="t.ongcd", rule_source="test")
            if t == 13_000:
                # Charge/CDR unobservable burst -> unverifiable_state
                return Decision(decision_kind="cast", action=SHADOW_DANCE, rule_id="t.dance", rule_source="test")
            if t == 14_000:
                # Explicit theoretical wait -> partially_verifiable (and enters explicit_wait!)
                return Decision(decision_kind="wait", rule_id="t.wait", rule_source="test", reason="pool_for_dance")
            if t == 15_000:
                # 1300ms after 13700 GCD cast (GCD inferred_ready), energy-costing no-CD spell in Mode B -> partially_verifiable
                return Decision(decision_kind="cast", action=BACKSTAB, rule_id="t.partial", rule_source="test")
            if t == 17_000:
                # Nominal-CD self-targeted burst (1000ms after 16000) -> partially_verifiable
                return Decision(decision_kind="cast", action=SHADOW_BLADES, rule_id="t.blades", rule_source="test")
            return Decision(decision_kind="unresolved", rule_id=None, rule_source="test")

        pol = CallablePolicyAdapter("tiers-test", timing_fn, timing_fn)
        res = evaluate_time_stepped(tl, pol, step_strategy="fixed-grid", gcd_ms=1000, match_window_ms=1000)
        by_t = {r["timestamp"]: r for r in res["records"]}

        self.assertEqual(by_t[10_000]["verifiability_tier"], "theory_timing_undefined")
        self.assertEqual(by_t[10_000]["outcome"], "unresolved_theory_undefined")

        self.assertEqual(by_t[11_000]["verifiability_tier"], "unverifiable_state")
        self.assertEqual(by_t[11_000]["outcome"], "abstain_insufficient_state")

        # Predicted GCD cast while still on GCD (500ms after 11500) -> unverifiable_state
        self.assertEqual(by_t[12_000]["verifiability_tier"], "unverifiable_state")
        self.assertEqual(by_t[12_000]["precondition_check"]["gcd"], "on_gcd")

        # Shadow Dance charge/CDR is unobservable in WCL -> unverifiable_state
        self.assertEqual(by_t[13_000]["verifiability_tier"], "unverifiable_state")
        self.assertEqual(by_t[13_000]["precondition_check"]["cooldown_charge"], "unobservable_charge_or_cdr")

        # Explicit wait enters explicit_wait metrics; abstain/unresolved NEVER do!
        self.assertEqual(by_t[14_000]["verifiability_tier"], "partially_verifiable")
        self.assertEqual(res["window_level"]["all_ticks"]["explicit_wait"]["predicted_waits"], 1)

        # Energy-costing BACKSTAB when GCD is ready in Mode B -> partially_verifiable (NEVER full verifiable_cast!)
        self.assertEqual(by_t[15_000]["verifiability_tier"], "partially_verifiable")
        self.assertEqual(by_t[15_000]["precondition_check"]["gcd"], "inferred_ready")
        self.assertEqual(by_t[15_000]["precondition_check"]["energy"], "unobservable_passive_regen")
        self.assertEqual(by_t[15_000]["precondition_check"]["target"], "recent_hit_proxy")

        self.assertEqual(by_t[17_000]["verifiability_tier"], "partially_verifiable")
        self.assertEqual(res["window_level"]["verifiable_cast"]["total_ticks"], 0)

        # Downtime ticks (e.g., t=20000 during 16000..23000 gap) must detect downtime_unobservable
        self.assertTrue(by_t[20_000]["input_state"]["observability"]["downtime_unobservable"])

    def test_mode_a_separated_prediction_metric_tiers(self) -> None:
        """Exact spell, candidate set, action category, insufficient state, and theory uncovered must NEVER be mixed."""
        sample, streams = _synthetic_pull()
        tl = CausalTimeline(sample, streams)
        # Synthetic pull has 6 in-pull core casts at offsets: 500(SECRET), 1500(SHADOWSTRIKE),
        # 2600(COUP_DE_GRACE), 3700(EVISCERATE), 6000(BACKSTAB), 13000(GOREMAW).

        def action_fn(state: dict) -> Decision:
            off = state["offset_ms"]
            if off == 500:  # exact hit
                return Decision(decision_kind="cast", action=SECRET, rule_id="m.exact", rule_source="test")
            if off == 1500:  # exact miss, alternative hit
                return Decision(
                    decision_kind="cast",
                    action=BACKSTAB,
                    alternatives=(SHADOWSTRIKE,),
                    rule_id="m.alt",
                    rule_source="test",
                )
            if off == 2600:  # pure candidate_set hit (no single exact spell)
                return Decision(
                    decision_kind="cast",
                    action=None,
                    candidate_actions=(EVISCERATE, COUP_DE_GRACE),
                    rule_id="m.candset",
                    rule_source="test",
                )
            if off == 3700:  # pure action_category hit (no exact spell, no candidate set)
                return Decision(
                    decision_kind="cast",
                    action=None,
                    action_category="finisher",
                    rule_id="m.catonly",
                    rule_source="test",
                )
            if off == 6000:  # explicit abstain (insufficient state)
                return Decision(decision_kind="abstain", rule_id=None, rule_source="test", reason="missing_state")
            # off == 13000: unresolved (theory uncovered)
            return Decision(decision_kind="unresolved", rule_id=None, rule_source="test", reason="rule_uncovered")

        res = evaluate_cast_aligned(tl, CallablePolicyAdapter("metric-tiers", action_fn))
        m = res["metrics"]
        self.assertEqual(m["total_actions"], 6)
        # Exact spell: ONLY off=500 (hit) and off=1500 (miss)
        self.assertEqual(m["exact_spell"]["covered"], 2)
        self.assertEqual(m["exact_spell"]["hits"], 1)
        # Candidate set: off=500, 1500, 2600 -> all 3 match; multi-candidate only = off=1500, 2600
        self.assertEqual(m["candidate_set"]["covered"], 3)
        self.assertEqual(m["candidate_set"]["hits"], 3)
        self.assertEqual(m["candidate_set"]["multi_candidate_only_covered"], 2)
        self.assertEqual(m["candidate_set"]["multi_candidate_only_hits"], 2)
        # Action category: off=500, 1500, 2600, 3700 -> all 4 match; category-only = off=3700
        self.assertEqual(m["action_category"]["covered"], 4)
        self.assertEqual(m["action_category"]["hits"], 4)
        self.assertEqual(m["action_category"]["category_only_covered"], 1)
        self.assertEqual(m["action_category"]["category_only_hits"], 1)
        # Coverage & gaps partition: 4 covered + 1 insufficient_state + 1 theory_uncovered = 6
        cg = m["coverage_and_gaps"]
        self.assertEqual(cg["any_prediction_covered"], 4)
        self.assertEqual(cg["insufficient_state_count"], 1)
        self.assertEqual(cg["theory_uncovered_count"], 1)

    def test_frozen_holdout_manifest_deduplication_and_stage5a_isolation(self) -> None:
        assert_metadata_only_query(METADATA_QUERY)
        assert_metadata_only_query(RANKING_PAGE_QUERY)
        for bad_query in ("query{events(dataType:Casts){data}}", "query{Buffs}", "query{DamageDone}"):
            with self.assertRaises(ValueError):
                assert_metadata_only_query(bad_query)

        self.assertTrue(HOLDOUT_MANIFEST.is_file())
        manifest_bytes = HOLDOUT_MANIFEST.read_bytes()
        self.assertEqual(
            sha256(manifest_bytes).hexdigest(),
            "3408ce022c12e7356229d587f0192a7913556be4e6fb8a9a72bd97da70f27fc2",
            "Frozen Stage 5A holdout-manifest.json was unexpectedly modified!",
        )
        manifest = json.loads(manifest_bytes)
        self.assertEqual(manifest["stage"], "5A-frozen-metadata-only")
        self.assertFalse(manifest["event_streams_read_during_freeze"])
        samples = manifest["samples"]
        self.assertEqual(len(samples), 16)

        prior, prior_counts = load_prior_samples()
        self.assertEqual(prior_counts["total_prior"], 59)
        dedup = verify_deduplication(samples, prior)
        self.assertTrue(dedup["zero_overlap_passed"], f"Holdout overlaps detected: {dedup['overlaps']}")

        policy_path = paths.REPO_ROOT / "research" / "rotation-policy" / "policy.json"
        phase4_frozen = (
            policy_path.is_file() and json.loads(policy_path.read_bytes()).get("freeze_status") == "frozen"
        )

        for row in samples:
            self.assertIn(row["key"], (23, 24))
            self.assertTrue("2026-11-15" <= row["date_utc"] <= "2026-12-06", row)
            self.assertEqual((row["game_version"], row["log_version"]), (1, 17))
            if not phase4_frozen:
                self.assertFalse(
                    stage5b_cache_dir(row, RAW_DIR).exists(),
                    f"Stage 5A anti-leakage violation: raw event cache exists before Phase 4 freeze for {row['code']}",
                )

    def test_phase4_freeze_metadata_and_sha256(self) -> None:
        """Verify Gate 1 frozen Phase 4 v1.0.0 metadata, hashes, and default rule counts."""
        adapter = build_phase4_policy_adapter()
        meta = adapter.policy_metadata
        self.assertEqual(meta["policy_id"], "trickster-subtlety-rogue-gold-serpent")
        self.assertEqual(meta["policy_version"], "1.0.0")
        self.assertEqual(meta["freeze_status"], "frozen")
        self.assertEqual(
            meta["policy_json_sha256"],
            "4f34c60a5e35208be3360fb9242fa7bd69d8da7f9d53e08f74602b7e58d2ffab",
        )
        self.assertEqual(
            meta["engine_py_sha256"],
            "5a7e205819752db6f36f5d6f0ba69dbba6feb83cf584888b4f0fbeb64262c6db",
        )
        self.assertTrue(meta["default_frozen_baseline"])
        self.assertEqual(meta["observation_mode"], "log_proxy")
        self.assertEqual(len(meta["enabled_core_gcd_rules"]), 15)
        self.assertEqual(meta["enabled_cooldown_launch_rules"], [])
        self.assertFalse(adapter.supports_timing_decisions)

    def test_phase4_abstain_unresolved_inversion_and_reason_preservation(self) -> None:
        """Gate 1 semantic mapping:
        - Phase 4 `unresolved` (missing state) -> Phase 5A `abstain` (insufficient_state)
        - Phase 4 `abstain` (theory uncovered / out-of-scope build) -> Phase 5A `unresolved` (theory_uncovered)
        - Preserve original `abstain_reason`; NEVER misclassify theory_uncovered as insufficient_state.
        """
        adapter = build_phase4_policy_adapter()

        # 1. Missing core CP -> Phase 4 unresolved(missing_core_state) -> Phase 5A abstain
        state_no_cp = {
            "cp": None,
            "cp_cap": 7,
            "dance": 0,
            "blades": 0,
            "art": 0,
            "edge": 2,
            "vanish": False,
            "target_context": "boss",
            "observability": {"build_matched": True, "prior_action_confirmed_none": True},
        }
        dec_no_cp = adapter.decide_action(state_no_cp)
        self.assertEqual(dec_no_cp.decision_kind, "abstain")
        self.assertEqual(dec_no_cp.reason, "missing_core_state")
        self.assertEqual(dec_no_cp.metadata["phase4_status"], "unresolved")
        self.assertEqual(dec_no_cp.metadata["phase4_abstain_reason"], "missing_core_state")
        ev_no_cp = _classify_mode_a(dec_no_cp, BACKSTAB, state_no_cp)
        self.assertEqual(ev_no_cp["unpredictable_kind"], "insufficient_state")
        self.assertEqual(ev_no_cp["subreason"], "missing_core_state")

        # 2. Missing required state blocking higher-priority rule -> Phase 4 unresolved(missing_required_state) -> abstain
        state_req = {
            "cp": 7,
            "cp_cap": 7,
            "dance": 1,
            "blades": 0,
            "art": 1,
            "edge": 4,
            "vanish": False,
            "dance_age_ms": 1000,
            "secret_age_ms": None,
            "target_context": "boss",
            "observability": {"build_matched": True, "prior_action_confirmed_none": True},
        }
        dec_req = adapter.decide_action(state_req)
        self.assertEqual(dec_req.decision_kind, "abstain")
        self.assertEqual(dec_req.reason, "missing_required_state")
        self.assertEqual(dec_req.metadata["phase4_status"], "unresolved")
        self.assertEqual(dec_req.metadata["phase4_abstain_reason"], "missing_required_state")
        self.assertIn("secret_since_last_ms", dec_req.metadata["phase4_missing_fields"])
        ev_req = _classify_mode_a(dec_req, SECRET, state_req)
        self.assertEqual(ev_req["unpredictable_kind"], "insufficient_state")
        self.assertEqual(ev_req["subreason"], "missing_required_state")

        # 3. Theory uncovered (UNCOV-04: ordinary full CP + art + secret_age>=12s), even when unrelated
        #    fields (edge=None, target_context="unknown", downtime_unobservable=True) are missing/unknown!
        #    MUST map to Phase 5A `unresolved` AND classify as `theory_uncovered` (NEVER `insufficient_state`!).
        state_uncov = {
            "cp": 7,
            "cp_cap": 7,
            "dance": 0,
            "blades": 0,
            "art": 1,
            "edge": None,
            "vanish": False,
            "secret_age_ms": 20_000,
            "target_context": "unknown",
            "observability": {
                "build_matched": True,
                "prior_action_confirmed_none": True,
                "downtime_unobservable": True,
            },
        }
        dec_uncov = adapter.decide_action(state_uncov)
        self.assertEqual(dec_uncov.decision_kind, "unresolved")
        self.assertEqual(dec_uncov.reason, "uncovered_state")
        self.assertEqual(dec_uncov.metadata["phase4_status"], "abstain")
        self.assertEqual(dec_uncov.metadata["phase4_abstain_reason"], "uncovered_state")
        ev_uncov = _classify_mode_a(dec_uncov, EVISCERATE, state_uncov)
        self.assertEqual(ev_uncov["unpredictable_kind"], "theory_uncovered")
        self.assertEqual(ev_uncov["subreason"], "uncovered_state")

        # 4. Out-of-scope build guard (MECH-010) -> Phase 4 abstain(out_of_scope_build) -> Phase 5A unresolved,
        #    preserving `out_of_scope_build` distinctly from `uncovered_state`!
        state_oob = {
            "cp": None,
            "cp_cap": 6,
            "dance": None,
            "art": None,
            "edge": None,
            "target_context": "unknown",
            "observability": {"build_matched": False, "prior_action_confirmed_none": False},
        }
        dec_oob = adapter.decide_action(state_oob)
        self.assertEqual(dec_oob.decision_kind, "unresolved")
        self.assertEqual(dec_oob.rule_id, "MECH-010-BUILD-SCOPE-GUARD")
        self.assertEqual(dec_oob.reason, "out_of_scope_build")
        self.assertEqual(dec_oob.metadata["phase4_abstain_reason"], "out_of_scope_build")
        ev_oob = _classify_mode_a(dec_oob, BACKSTAB, state_oob)
        self.assertEqual(ev_oob["unpredictable_kind"], "theory_uncovered")
        self.assertEqual(ev_oob["subreason"], "out_of_scope_build")

        # 5. Exact single_action (GCD-010) vs candidate_set (GCD-030) granularity separation
        state_secret = {
            "cp": 7,
            "cp_cap": 7,
            "dance": 1,
            "blades": 0,
            "art": 1,
            "edge": 4,
            "vanish": False,
            "dance_age_ms": 1200,
            "secret_age_ms": 20_000,
            "target_context": "boss",
            "observability": {"build_matched": True, "prior_action_confirmed_none": True},
        }
        dec_secret = adapter.decide_action(state_secret)
        self.assertEqual(dec_secret.decision_kind, "cast")
        self.assertEqual(dec_secret.granularity, "exact_spell")
        self.assertEqual(dec_secret.action, SECRET)
        self.assertEqual(dec_secret.rule_id, "GCD-010-EARLY-DANCE-SECRET")

        state_prep = {
            "cp": 7,
            "cp_cap": 7,
            "dance": 1,
            "blades": 1,
            "art": 0,
            "stacks": 8,
            "edge": 2,
            "vanish": False,
            "dance_age_ms": 1100,
            "secret_age_ms": 1000,
            "prior_action": SECRET,
            "prior_gap_ms": 1000,
            "target_context": "boss",
            "observability": {"build_matched": True, "prior_action_confirmed_none": False},
        }
        dec_prep = adapter.decide_action(state_prep)
        self.assertEqual(dec_prep.decision_kind, "cast")
        self.assertEqual(dec_prep.granularity, "candidate_set")
        self.assertIsNone(dec_prep.action)
        self.assertEqual(dec_prep.candidate_actions, (SHADOWSTRIKE, SHURIKEN_STORM))
        self.assertEqual(dec_prep.action_category, "builder")
        self.assertEqual(dec_prep.rule_id, "GCD-030-DANCE-FULL-CP-PREP-AFTER-SECRET")

    def test_phase4_prior_action_none_vs_unknown_semantics(self) -> None:
        """prior_action=None becomes 'none' ONLY when confirmed absent; missing log keeps None (unknown)."""
        adapter = build_phase4_policy_adapter()
        base_state = {
            "cp": 7,
            "cp_cap": 7,
            "dance": 1,
            "blades": 0,
            "art": 0,
            "stacks": 3,
            "edge": 2,
            "vanish": False,
            "dance_age_ms": 3500,
            "secret_age_ms": 5000,
            "target_context": "boss",
            "prior_action": None,
            "prior_gap_ms": None,
        }

        # Case 1: Confirmed no prior core action -> prior_action="none" -> GCD-042 fires Eviscerate
        confirmed_state = {**base_state, "observability": {"build_matched": True, "prior_action_confirmed_none": True}}
        p4_confirmed = causal_state_to_phase4_state(confirmed_state)
        self.assertEqual(p4_confirmed["prior_action"], "none")
        dec_confirmed = adapter.decide_action(confirmed_state)
        self.assertEqual(dec_confirmed.decision_kind, "cast")
        self.assertEqual(dec_confirmed.action, EVISCERATE)
        self.assertEqual(dec_confirmed.rule_id, "GCD-042-DANCE-SINGLE-EVIS-MID-LATE")

        # Case 2: Unknown prior action (missing/unverified casts log) -> prior_action=None -> blocked as abstain!
        unknown_state = {**base_state, "observability": {"build_matched": True, "prior_action_confirmed_none": False}}
        p4_unknown = causal_state_to_phase4_state(unknown_state)
        self.assertIsNone(p4_unknown["prior_action"])
        dec_unknown = adapter.decide_action(unknown_state)
        self.assertEqual(dec_unknown.decision_kind, "abstain")
        self.assertEqual(dec_unknown.reason, "missing_required_state")
        self.assertIn("prior_action", dec_unknown.metadata["phase4_missing_fields"])

        # Case 3: Omitted confirmation flag defaults safely to unknown (None)
        omitted_state = {**base_state, "observability": {"build_matched": True}}
        self.assertIsNone(causal_state_to_phase4_state(omitted_state)["prior_action"])

        # Case 4: Verify CausalTimeline sets prior_action_confirmed_none accurately
        sample, streams = _synthetic_pull()
        streams_empty_casts = {**streams, "casts": []}
        tl_complete = CausalTimeline(sample, streams_empty_casts)
        st_complete, _, _ = tl_complete.state_at(10_500, mode="time_stepped")
        self.assertIsNone(st_complete["prior_action"])
        self.assertTrue(st_complete["observability"]["prior_action_confirmed_none"])

        streams_missing_casts = {k: v for k, v in streams.items() if k != "casts"}
        tl_missing = CausalTimeline(sample, streams_missing_casts)
        st_missing, _, _ = tl_missing.state_at(10_500, mode="time_stepped")
        self.assertIsNone(st_missing["prior_action"])
        self.assertFalse(st_missing["observability"]["prior_action_confirmed_none"])

    def test_phase4_mode_b_default_timing_undefined_and_no_core_gcd_fallback(self) -> None:
        """Default frozen Phase 4 has NO active timing rules: Mode B must report theory_timing_undefined,
        never treat core_gcd action selection as timing casts, and never emit explicit wait."""
        sample, streams = _synthetic_pull()
        tl = CausalTimeline(sample, streams)
        adapter = build_phase4_policy_adapter()

        # Verify on a state where decide_action returns cast (GCD-010/055), decide_timing STILL returns unresolved!
        st_cast, _, _ = tl.state_at(11_500, mode="cast_aligned")
        st_cast["vanish"] = False
        self.assertEqual(adapter.decide_action(st_cast).decision_kind, "cast")
        timing_dec = adapter.decide_timing(st_cast)
        self.assertEqual(timing_dec.decision_kind, "unresolved")
        self.assertEqual(timing_dec.reason, "theory_timing_undefined")
        self.assertEqual(timing_dec.metadata["phase4_abstain_reason"], "uncovered_state")

        for strategy in ("gcd-aligned", "fixed-grid"):
            res = evaluate_time_stepped(tl, adapter, step_strategy=strategy, gcd_ms=1000, match_window_ms=1000)
            self.assertFalse(res["methodology_disclosures"]["policy_supports_timing_decisions"])
            wl = res["window_level"]
            total = wl["all_ticks"]["total_ticks"]
            self.assertGreater(total, 0)
            self.assertEqual(wl["theory_timing_undefined"]["total_ticks"], total)
            self.assertEqual(wl["all_ticks"]["explicit_wait"]["predicted_waits"], 0)
            self.assertEqual(res["event_level_one_to_one"]["gcd_core"]["predicted_cast_ticks"], 0)
            self.assertEqual(res["event_level_one_to_one"]["off_gcd_burst"]["predicted_cast_ticks"], 0)

        # Independent hypothesis probe (CD-010..HYP-040 enabled): in log_proxy mode, missing realtime
        # cooldown fields MUST cause `abstain` -> `unverifiable_state`, NEVER fabricated burst casts!
        hyp_adapter = build_phase4_policy_adapter(include_hypotheses=True)
        self.assertTrue(hyp_adapter.supports_timing_decisions)
        res_hyp = evaluate_time_stepped(tl, hyp_adapter, step_strategy="fixed-grid", gcd_ms=1000, match_window_ms=1000)
        self.assertEqual(res_hyp["event_level_one_to_one"]["off_gcd_burst"]["predicted_cast_ticks"], 0)
        self.assertGreater(res_hyp["window_level"]["unverifiable_state"]["total_ticks"], 0)

    def test_phase4_anti_leakage_future_mutation_invariance(self) -> None:
        """Frozen Phase 4 adapter must have 0 drift under aggressive future mutations in Mode A & Mode B."""
        sample, streams = _synthetic_pull()
        adapter = build_phase4_policy_adapter()

        base_a = evaluate_cast_aligned(CausalTimeline(sample, streams), adapter)["records"]
        for cutoff in (10_500, 12_600, 16_000):
            mutated = _mutate_future(streams, cutoff, sample["actor"], sample["boss"], sample["fight"])
            mut_a = evaluate_cast_aligned(CausalTimeline(sample, mutated), adapter)["records"]
            b_pre = [r for r in base_a if r["timestamp"] <= cutoff]
            m_pre = [r for r in mut_a if r["timestamp"] <= cutoff]
            self.assertEqual(len(b_pre), len(m_pre))
            for b, m in zip(b_pre, m_pre, strict=True):
                self.assertEqual(b["input_state"], m["input_state"])
                self.assertEqual(b["prediction"], m["prediction"])

        for strategy in ("gcd-aligned", "fixed-grid"):
            base_b = evaluate_time_stepped(CausalTimeline(sample, streams), adapter, step_strategy=strategy)["records"]
            for cutoff in (11_000, 14_000):
                mutated = _mutate_future(streams, cutoff, sample["actor"], sample["boss"], sample["fight"])
                mut_b = evaluate_time_stepped(CausalTimeline(sample, mutated), adapter, step_strategy=strategy)["records"]
                b_pre = [r for r in base_b if r["timestamp"] <= cutoff]
                m_pre = [r for r in mut_b if r["timestamp"] <= cutoff]
                self.assertEqual([r["timestamp"] for r in b_pre], [r["timestamp"] for r in m_pre])
                for b, m in zip(b_pre, m_pre, strict=True):
                    self.assertEqual(b["input_state"], m["input_state"])
                    self.assertEqual(b["prediction"], m["prediction"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
