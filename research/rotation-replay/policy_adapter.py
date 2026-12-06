"""Lightweight, decoupled decision policy adapter for Stage 5A and Stage 5B.

Stage 5A explicitly avoids building a parallel rotation rule system. Instead,
this module defines a minimal Decision contract, a callable adapter so Phase 4's
frozen `research/rotation-policy/engine.py` can plug straight in during Stage 5B,
and tiny mock policies for Stage 5A harness verification and anti-leakage tests.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from hashlib import sha256
import json
from typing import Any, Callable, Protocol

# Core Subtlety Rogue spell IDs (referenced for mock/constants only)
BACKSTAB = 53
SHADOWSTRIKE = 185438
SHURIKEN_STORM = 197835
GOREMAW = 426591
SHURIKEN_TOSS = 114014
SHIV = 5938
GLOOMBLADE = 200758

EVISCERATE = 196819
SECRET_TECHNIQUE = 280719
BLACK_POWDER = 319175
COUP_DE_GRACE = 441776

SHADOW_DANCE = 185313
SHADOW_BLADES = 121471
TRINKET_ACTIVE = 1297761
VANISH = 1856

SPELL_NAMES = {
    BACKSTAB: "背刺",
    SHADOWSTRIKE: "暗影打击",
    SHURIKEN_STORM: "袖剑风暴",
    GOREMAW: "赤喉之咬",
    SHURIKEN_TOSS: "飞镖投掷",
    SHIV: "毒刃",
    GLOOMBLADE: "幽暗之刃",
    EVISCERATE: "刺骨",
    SECRET_TECHNIQUE: "影分身",
    BLACK_POWDER: "黑火药",
    COUP_DE_GRACE: "致命一击",
    SHADOW_DANCE: "暗影之舞",
    SHADOW_BLADES: "暗影之刃",
    TRINKET_ACTIVE: "主动饰品",
    VANISH: "消失",
}


@dataclass(frozen=True)
class Decision:
    """Normalized prediction returned by any Stage 5A mock or Stage 5B Phase 4 policy."""

    decision_kind: str  # "cast" | "wait" | "uncovered"
    action: int | None = None
    rule_id: str | None = None
    rule_source: str = "uncovered"
    reason: str = ""
    alternatives: tuple[int, ...] = ()
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.decision_kind not in ("cast", "wait", "uncovered"):
            raise ValueError(f"Invalid decision_kind: {self.decision_kind!r}")
        if self.decision_kind == "cast" and self.action is None:
            raise ValueError("Decision with decision_kind='cast' must specify an action spell ID")
        if self.decision_kind != "cast" and self.action is not None:
            raise ValueError(f"Decision with decision_kind={self.decision_kind!r} must have action=None")

    def to_dict(self) -> dict[str, Any]:
        return {
            "decision_kind": self.decision_kind,
            "action": self.action,
            "action_name": SPELL_NAMES.get(self.action) if self.action is not None else None,
            "rule_id": self.rule_id,
            "rule_source": self.rule_source,
            "reason": self.reason,
            "alternatives": list(self.alternatives),
            "metadata": dict(self.metadata),
        }


class PolicyProtocol(Protocol):
    """Minimal protocol required by the replay engine."""

    name: str

    def decide_action(self, state: dict[str, Any]) -> Decision:
        """Mode A: predict the spell to cast given causal pre-cast state."""
        ...

    def decide_timing(self, state: dict[str, Any]) -> Decision:
        """Mode B: decide whether to cast (core or burst opener), wait, or abstain."""
        ...


def coerce_decision(raw: Decision | dict[str, Any] | None) -> Decision:
    """Normalize dict/None/Decision outputs from an external policy callback."""
    if raw is None:
        return Decision(decision_kind="uncovered", rule_id=None, rule_source="uncovered", reason="no rule matched")
    if isinstance(raw, Decision):
        return raw
    if isinstance(raw, dict):
        kind = raw.get("decision_kind")
        action = raw.get("action")
        if kind is None:
            kind = "cast" if action is not None else "uncovered"
        alts = tuple(raw.get("alternatives") or ())
        return Decision(
            decision_kind=kind,
            action=action,
            rule_id=raw.get("rule_id"),
            rule_source=raw.get("rule_source", "external"),
            reason=raw.get("reason", ""),
            alternatives=alts,
            metadata=dict(raw.get("metadata") or {}),
        )
    raise TypeError(f"Unsupported policy output type: {type(raw).__name__}")


class CallablePolicyAdapter:
    """Thin adapter wrapping plain callables (e.g., Phase 4 frozen engine in Stage 5B)."""

    def __init__(
        self,
        name: str,
        action_fn: Callable[[dict[str, Any]], Decision | dict[str, Any] | None],
        timing_fn: Callable[[dict[str, Any]], Decision | dict[str, Any] | None] | None = None,
    ) -> None:
        self.name = name
        self._action_fn = action_fn
        self._timing_fn = timing_fn

    def decide_action(self, state: dict[str, Any]) -> Decision:
        return coerce_decision(self._action_fn(state))

    def decide_timing(self, state: dict[str, Any]) -> Decision:
        if self._timing_fn is not None:
            return coerce_decision(self._timing_fn(state))
        # Default fallback when a policy only defines action selection:
        # abstain if not actively in combat / missing core observability.
        obs = state.get("observability") or {}
        if obs.get("downtime_unobservable"):
            return Decision(
                decision_kind="uncovered",
                rule_id=None,
                rule_source="observability_boundary",
                reason="combat downtime unobservable in WCL",
            )
        return self.decide_action(state)


class MockStage5APolicy:
    """Minimal placeholder mock policy for Stage 5A harness smoke tests ONLY.

    Intentionally tiny (not a replacement for Phase 4's structured policy).
    Exercises all four classification outcomes (hit, acceptable_variant, miss,
    unpredictable) as well as Mode B cast / wait / burst-launch / uncovered paths.
    """

    name = "mock-stage5a-placeholder"

    def decide_action(self, state: dict[str, Any]) -> Decision:
        cp = state["cp"]
        cap = state["cp_cap"]
        if cp is None or cap is None:
            return Decision(
                decision_kind="uncovered",
                rule_id=None,
                rule_source="mock_stage5a",
                reason="missing_cp_anchor",
            )
        full_cp = cp == cap
        dance = bool(state["dance"])
        art = state["art"]
        edge = state["edge"]
        target_ctx = state["target_context"]

        if full_cp and dance and art == 1 and state["dance_age_ms"] is not None and state["dance_age_ms"] <= 2700:
            if state["secret_age_ms"] is None or state["secret_age_ms"] >= 18000:
                return Decision(
                    decision_kind="cast",
                    action=SECRET_TECHNIQUE,
                    rule_id="mock.early_dance_secret",
                    rule_source="mock_stage5a",
                    reason="mock placeholder: early dance full CP with art",
                )
        if full_cp and dance and art == 1 and edge == 4:
            return Decision(
                decision_kind="cast",
                action=COUP_DE_GRACE,
                rule_id="mock.dance_coup",
                rule_source="mock_stage5a",
                reason="mock placeholder: dance full CP with 4 edge",
            )
        if cp < cap:
            if target_ctx == "boss" and (dance or state["vanish"]):
                return Decision(
                    decision_kind="cast",
                    action=SHADOWSTRIKE,
                    rule_id="mock.stealth_builder",
                    rule_source="mock_stage5a",
                    reason="mock placeholder: stealth boss builder",
                )
            if target_ctx == "boss" and not dance and not state["vanish"]:
                return Decision(
                    decision_kind="cast",
                    action=BACKSTAB,
                    rule_id="mock.single_builder",
                    rule_source="mock_stage5a",
                    reason="mock placeholder: single-target builder",
                    alternatives=(GOREMAW,),
                )
            if target_ctx == "multiple" and not dance and not state["vanish"]:
                return Decision(
                    decision_kind="cast",
                    action=SHURIKEN_STORM,
                    rule_id="mock.cleave_builder",
                    rule_source="mock_stage5a",
                    reason="mock placeholder: multi-target builder",
                )
        if full_cp and dance and target_ctx == "boss":
            return Decision(
                decision_kind="cast",
                action=EVISCERATE,
                rule_id="mock.dance_evis",
                rule_source="mock_stage5a",
                reason="mock placeholder: default dance finisher",
                alternatives=(COUP_DE_GRACE,) if edge == 4 else (),
            )
        return Decision(
            decision_kind="uncovered",
            rule_id=None,
            rule_source="mock_stage5a",
            reason="mock_uncovered_state",
        )

    def decide_timing(self, state: dict[str, Any]) -> Decision:
        obs = state.get("observability") or {}
        if obs.get("downtime_unobservable"):
            return Decision(
                decision_kind="uncovered",
                rule_id=None,
                rule_source="mock_stage5a",
                reason="downtime_unobservable",
            )
        cp = state["cp"]
        cap = state["cp_cap"]
        if cp is None or cap is None:
            return Decision(
                decision_kind="uncovered",
                rule_id=None,
                rule_source="mock_stage5a",
                reason="missing_cp_anchor",
            )
        # Mock burst opener check: if out of dance, full CP, art ready, and dance age >= 20s
        if (
            not state["dance"]
            and cp == cap
            and state["art"] == 1
            and state["target_context"] in ("boss", "multiple")
            and (state["dance_age_ms"] is None or state["dance_age_ms"] >= 20000)
        ):
            return Decision(
                decision_kind="cast",
                action=SHADOW_DANCE,
                rule_id="mock.timing.open_dance",
                rule_source="mock_stage5a",
                reason="mock placeholder: full CP with art ready and conservative dance recharge elapsed",
                metadata={"burst_opener": True},
            )
        # Mock pooling/wait check: out of dance, low energy observed very recently, no finisher ready
        last_e = state.get("last_observed_energy")
        last_e_age = state.get("last_energy_age_ms")
        if not state["dance"] and cp < cap and last_e is not None and last_e < 35 and (last_e_age or 0) <= 500:
            return Decision(
                decision_kind="wait",
                action=None,
                rule_id="mock.timing.pool_energy",
                rule_source="mock_stage5a",
                reason="mock placeholder: wait for energy regen",
            )
        return self.decide_action(state)


class StateFingerprintPolicy:
    """Anti-leakage test policy whose output depends on EVERY field of CausalState."""

    name = "state-fingerprint-audit"

    def _decide(self, state: dict[str, Any]) -> Decision:
        encoded = json.dumps(state, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        digest = sha256(encoded).hexdigest()[:16]
        spell_pool = (BACKSTAB, SHADOWSTRIKE, EVISCERATE, SECRET_TECHNIQUE, COUP_DE_GRACE, SHURIKEN_STORM)
        chosen = spell_pool[int(digest, 16) % len(spell_pool)]
        return Decision(
            decision_kind="cast",
            action=chosen,
            rule_id=f"fingerprint.{digest}",
            rule_source="leakage_test",
            reason=f"sha256={digest}",
        )

    def decide_action(self, state: dict[str, Any]) -> Decision:
        return self._decide(state)

    def decide_timing(self, state: dict[str, Any]) -> Decision:
        return self._decide(state)
