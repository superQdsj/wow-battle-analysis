"""Lightweight, decoupled decision policy adapter for Stage 5A and Stage 5B.

Stage 5A explicitly avoids building a parallel rotation rule system. Instead,
this module defines:
- A minimal Decision contract separating `cast`, explicit `wait`, `abstain`
  (insufficient/unobservable state), and `unresolved` (theory has no rule).
- Action granularity (`exact_spell`, `candidate_set`, `action_category`) and
  action channels (`gcd_core` vs `off_gcd_burst`) so metrics never mix
  difficulty tiers or conflate GCD casts with off-GCD bursts.
- A thin CallablePolicyAdapter for plugging in Phase 4's frozen engine in Stage 5B.
- Tiny Stage 5A mock and anti-leakage fingerprint policies.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from hashlib import sha256
import json
from typing import Any, Callable, Protocol

# Core Subtlety Rogue spell IDs (constants for typing/mock/metrics only)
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

SPELL_CATEGORIES = {
    BACKSTAB: "builder",
    SHADOWSTRIKE: "builder",
    SHURIKEN_STORM: "builder",
    GOREMAW: "builder",
    SHURIKEN_TOSS: "builder",
    SHIV: "builder",
    GLOOMBLADE: "builder",
    EVISCERATE: "finisher",
    SECRET_TECHNIQUE: "finisher",
    BLACK_POWDER: "finisher",
    COUP_DE_GRACE: "finisher",
    SHADOW_DANCE: "burst_opener",
    SHADOW_BLADES: "burst_opener",
    TRINKET_ACTIVE: "burst_opener",
    VANISH: "stealth_utility",
}

# Nominal static spell properties (12.1.5.70961 client tables / round3-findings.md)
# Used ONLY for Mode B cast-legality / observability boundary classification.
SPELL_CHANNEL = {
    BACKSTAB: "gcd_core",
    SHADOWSTRIKE: "gcd_core",
    SHURIKEN_STORM: "gcd_core",
    GOREMAW: "gcd_core",
    SHURIKEN_TOSS: "gcd_core",
    SHIV: "gcd_core",
    GLOOMBLADE: "gcd_core",
    EVISCERATE: "gcd_core",
    SECRET_TECHNIQUE: "gcd_core",
    BLACK_POWDER: "gcd_core",
    COUP_DE_GRACE: "gcd_core",
    SHADOW_DANCE: "off_gcd_burst",
    SHADOW_BLADES: "off_gcd_burst",
    TRINKET_ACTIVE: "off_gcd_burst",
    VANISH: "off_gcd_burst",
}

NOMINAL_ENERGY_COST = {
    BACKSTAB: 40,
    SHADOWSTRIKE: 50,
    SHURIKEN_STORM: 50,
    GOREMAW: 0,
    SHURIKEN_TOSS: 40,
    SHIV: 30,
    GLOOMBLADE: 40,
    EVISCERATE: 35,
    SECRET_TECHNIQUE: 30,
    BLACK_POWDER: 35,
    COUP_DE_GRACE: 35,
    SHADOW_DANCE: 0,
    SHADOW_BLADES: 0,
    TRINKET_ACTIVE: 0,
    VANISH: 0,
}

# Cooldown observability class in raw WCL logs:
# - "no_cd": zero-cooldown spammable ability (though may have aura/CP preconditions)
# - "unobservable_charge_or_cdr": charges or haste/finisher CDR cannot be reconstructed exactly from WCL
# - "nominal_cd_partial": fixed nominal CD (e.g., 90s) where conservative elapsed time is only a partial bound
SPELL_COOLDOWN_CLASS = {
    BACKSTAB: "no_cd",
    SHADOWSTRIKE: "no_cd",
    SHURIKEN_STORM: "no_cd",
    SHURIKEN_TOSS: "no_cd",
    GLOOMBLADE: "no_cd",
    EVISCERATE: "no_cd",
    BLACK_POWDER: "no_cd",
    COUP_DE_GRACE: "no_cd",
    GOREMAW: "unobservable_charge_or_cdr",
    SHIV: "unobservable_charge_or_cdr",
    SECRET_TECHNIQUE: "unobservable_charge_or_cdr",
    SHADOW_DANCE: "unobservable_charge_or_cdr",
    VANISH: "unobservable_charge_or_cdr",
    SHADOW_BLADES: "nominal_cd_partial",
    TRINKET_ACTIVE: "nominal_cd_partial",
}

SELF_TARGETED_SPELLS = frozenset({SHADOW_DANCE, SHADOW_BLADES, TRINKET_ACTIVE, VANISH})

VALID_DECISION_KINDS = frozenset({"cast", "wait", "abstain", "unresolved"})
VALID_GRANULARITIES = frozenset({"exact_spell", "candidate_set", "action_category", "wait", "none"})


def spell_category(spell_id: int | None) -> str | None:
    return SPELL_CATEGORIES.get(spell_id) if spell_id is not None else None


def spell_channel(spell_id: int | None) -> str | None:
    return SPELL_CHANNEL.get(spell_id) if spell_id is not None else None


@dataclass(frozen=True)
class Decision:
    """Normalized prediction returned by any Stage 5A mock or Stage 5B Phase 4 policy.

    Semantic contract:
    - `cast`: recommends casting an exact spell (`action`), a candidate set
      (`candidate_actions` / `alternatives`), or an `action_category`
      (`"builder"` / `"finisher"` / `"burst_opener"`).
    - `wait`: explicit theoretical wait / pool / hold-resource decision.
      MUST NEVER be emitted as a fallback for missing state or missing rules.
    - `abstain`: policy abstains because required state is missing/unobservable.
    - `unresolved`: theory has no rule defining this state or timing decision.
    """

    decision_kind: str  # "cast" | "wait" | "abstain" | "unresolved"
    action: int | None = None
    rule_id: str | None = None
    rule_source: str = "unresolved"
    reason: str = ""
    alternatives: tuple[int, ...] = ()
    candidate_actions: tuple[int, ...] = ()
    action_category: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.decision_kind not in VALID_DECISION_KINDS:
            raise ValueError(f"Invalid decision_kind: {self.decision_kind!r}")

        # Merge `action` + `alternatives` + `candidate_actions` into normalized candidate tuple.
        merged_candidates: list[int] = []
        if self.action is not None:
            merged_candidates.append(self.action)
        for spell in (*self.candidate_actions, *self.alternatives):
            if spell not in merged_candidates:
                merged_candidates.append(spell)
        object.__setattr__(self, "candidate_actions", tuple(merged_candidates))

        if self.decision_kind == "cast":
            if self.action is None and not self.candidate_actions and self.action_category is None:
                raise ValueError(
                    "Decision with decision_kind='cast' must specify `action`, `candidate_actions`, or `action_category`"
                )
            if self.action_category is None:
                cats = {spell_category(s) for s in self.candidate_actions if spell_category(s) is not None}
                if len(cats) == 1:
                    object.__setattr__(self, "action_category", next(iter(cats)))
        else:
            if self.action is not None or self.candidate_actions:
                raise ValueError(f"Decision with decision_kind={self.decision_kind!r} must not carry spell actions")

    @property
    def granularity(self) -> str:
        if self.decision_kind == "wait":
            return "wait"
        if self.decision_kind != "cast":
            return "none"
        if self.action is not None:
            return "exact_spell"
        if self.candidate_actions:
            return "candidate_set"
        return "action_category"

    @property
    def channel(self) -> str | None:
        if self.decision_kind != "cast":
            return None
        if self.action is not None:
            return spell_channel(self.action)
        channels = {spell_channel(s) for s in self.candidate_actions if spell_channel(s) is not None}
        if len(channels) == 1:
            return next(iter(channels))
        if self.action_category in ("builder", "finisher"):
            return "gcd_core"
        if self.action_category in ("burst_opener", "stealth_utility"):
            return "off_gcd_burst"
        return None

    def to_dict(self) -> dict[str, Any]:
        return {
            "decision_kind": self.decision_kind,
            "granularity": self.granularity,
            "channel": self.channel,
            "action": self.action,
            "action_name": SPELL_NAMES.get(self.action) if self.action is not None else None,
            "candidate_actions": list(self.candidate_actions),
            "alternatives": list(self.alternatives),
            "action_category": self.action_category,
            "rule_id": self.rule_id,
            "rule_source": self.rule_source,
            "reason": self.reason,
            "metadata": dict(self.metadata),
        }


class PolicyProtocol(Protocol):
    """Minimal protocol required by the replay engine."""

    name: str
    supports_timing_decisions: bool

    def decide_action(self, state: dict[str, Any]) -> Decision:
        """Mode A: predict the spell / candidate set / category given causal pre-cast state."""
        ...

    def decide_timing(self, state: dict[str, Any]) -> Decision:
        """Mode B: decide whether to cast (core or burst opener), explicitly wait, abstain, or unresolved."""
        ...


def coerce_decision(raw: Decision | dict[str, Any] | None) -> Decision:
    """Normalize dict/None/Decision outputs from an external policy callback."""
    if raw is None:
        return Decision(decision_kind="unresolved", rule_id=None, rule_source="unresolved", reason="no_rule_matched")
    if isinstance(raw, Decision):
        return raw
    if isinstance(raw, dict):
        kind = raw.get("decision_kind")
        action = raw.get("action")
        candidates = tuple(raw.get("candidate_actions") or ())
        alts = tuple(raw.get("alternatives") or ())
        category = raw.get("action_category")
        if kind == "uncovered":
            kind = "unresolved"
        if kind is None:
            kind = "cast" if (action is not None or candidates or category is not None) else "unresolved"
        return Decision(
            decision_kind=kind,
            action=action,
            rule_id=raw.get("rule_id"),
            rule_source=raw.get("rule_source", "external"),
            reason=raw.get("reason", ""),
            alternatives=alts,
            candidate_actions=candidates,
            action_category=category,
            metadata=dict(raw.get("metadata") or {}),
        )
    raise TypeError(f"Unsupported policy output type: {type(raw).__name__}")


class CallablePolicyAdapter:
    """Thin adapter wrapping plain callables (e.g., Phase 4 frozen engine in Stage 5B).

    When `timing_fn` is omitted, Mode B explicitly marks `supports_timing_decisions=False`
    and returns `unresolved` (theory_timing_undefined) for timing-only questions rather
    than pretending an action-selection rule defines wait/timing behavior.
    """

    def __init__(
        self,
        name: str,
        action_fn: Callable[[dict[str, Any]], Decision | dict[str, Any] | None],
        timing_fn: Callable[[dict[str, Any]], Decision | dict[str, Any] | None] | None = None,
    ) -> None:
        self.name = name
        self._action_fn = action_fn
        self._timing_fn = timing_fn
        self.supports_timing_decisions = timing_fn is not None

    def decide_action(self, state: dict[str, Any]) -> Decision:
        return coerce_decision(self._action_fn(state))

    def decide_timing(self, state: dict[str, Any]) -> Decision:
        if self._timing_fn is not None:
            return coerce_decision(self._timing_fn(state))
        obs = state.get("observability") or {}
        if obs.get("downtime_unobservable"):
            return Decision(
                decision_kind="abstain",
                rule_id=None,
                rule_source="observability_boundary",
                reason="downtime_unobservable",
            )
        # Delegate only to inspect whether action-selection has a rule; never fabricate a `wait`.
        decision = self.decide_action(state)
        if decision.decision_kind == "unresolved":
            return Decision(
                decision_kind="unresolved",
                rule_id=None,
                rule_source=decision.rule_source,
                reason="theory_timing_undefined",
            )
        return decision


class MockStage5APolicy:
    """Minimal placeholder mock policy for Stage 5A harness smoke tests ONLY.

    Intentionally tiny (not a replacement for Phase 4's structured policy).
    Respects tri-state auras (`None` = unobserved -> abstain, NEVER treated as inactive).
    """

    name = "mock-stage5a-placeholder"
    supports_timing_decisions = False

    def decide_action(self, state: dict[str, Any]) -> Decision:
        cp = state["cp"]
        cap = state["cp_cap"]
        if cp is None or cap is None:
            return Decision(
                decision_kind="abstain",
                rule_id=None,
                rule_source="mock_stage5a",
                reason="missing_cp_anchor",
            )
        dance = state["dance"]
        art = state["art"]
        edge = state["edge"]
        vanish = state["vanish"]
        target_ctx = state["target_context"]
        full_cp = cp == cap

        # Never silently coerce unobserved (`None`) buffs to inactive!
        if dance is None:
            return Decision(
                decision_kind="abstain",
                rule_id=None,
                rule_source="mock_stage5a",
                reason="unobserved_dance_aura",
            )

        in_dance = dance > 0
        out_of_dance = dance == 0

        if full_cp and in_dance and art == 1 and state["dance_age_ms"] is not None and state["dance_age_ms"] <= 2700:
            if state["secret_age_ms"] is None or state["secret_age_ms"] >= 18000:
                return Decision(
                    decision_kind="cast",
                    action=SECRET_TECHNIQUE,
                    rule_id="mock.early_dance_secret",
                    rule_source="mock_stage5a",
                    reason="mock placeholder: early dance full CP with art",
                )
        if full_cp and in_dance and art == 1 and edge == 4:
            return Decision(
                decision_kind="cast",
                action=COUP_DE_GRACE,
                rule_id="mock.dance_coup",
                rule_source="mock_stage5a",
                reason="mock placeholder: dance full CP with 4 edge",
            )
        if cp < cap:
            if target_ctx == "boss" and (in_dance or vanish is True):
                return Decision(
                    decision_kind="cast",
                    action=SHADOWSTRIKE,
                    rule_id="mock.stealth_builder",
                    rule_source="mock_stage5a",
                    reason="mock placeholder: stealth boss builder",
                )
            if target_ctx == "boss" and out_of_dance and vanish is not True:
                return Decision(
                    decision_kind="cast",
                    action=BACKSTAB,
                    rule_id="mock.single_builder",
                    rule_source="mock_stage5a",
                    reason="mock placeholder: single-target builder",
                    alternatives=(GOREMAW,),
                )
            if target_ctx == "multiple" and out_of_dance and vanish is not True:
                return Decision(
                    decision_kind="cast",
                    action=SHURIKEN_STORM,
                    rule_id="mock.cleave_builder",
                    rule_source="mock_stage5a",
                    reason="mock placeholder: multi-target builder",
                )
        if full_cp and in_dance and target_ctx == "boss":
            return Decision(
                decision_kind="cast",
                action=EVISCERATE,
                rule_id="mock.dance_evis",
                rule_source="mock_stage5a",
                reason="mock placeholder: default dance finisher",
                alternatives=(COUP_DE_GRACE,) if edge == 4 else (),
            )
        return Decision(
            decision_kind="unresolved",
            rule_id=None,
            rule_source="mock_stage5a",
            reason="mock_rule_uncovered",
        )

    def decide_timing(self, state: dict[str, Any]) -> Decision:
        obs = state.get("observability") or {}
        if obs.get("downtime_unobservable"):
            return Decision(
                decision_kind="abstain",
                rule_id=None,
                rule_source="mock_stage5a",
                reason="downtime_unobservable",
            )
        cp = state["cp"]
        cap = state["cp_cap"]
        if cp is None or cap is None:
            return Decision(
                decision_kind="abstain",
                rule_id=None,
                rule_source="mock_stage5a",
                reason="missing_cp_anchor",
            )
        if state["dance"] is None:
            return Decision(
                decision_kind="abstain",
                rule_id=None,
                rule_source="mock_stage5a",
                reason="unobserved_dance_aura",
            )
        # Mock burst opener placeholder (explicitly only when dance is OBSERVED inactive `== 0`)
        if (
            state["dance"] == 0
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
        # Mock does not fabricate wait decisions; delegate to action or return unresolved.
        decision = self.decide_action(state)
        if decision.decision_kind == "unresolved":
            return Decision(
                decision_kind="unresolved",
                rule_id=None,
                rule_source="mock_stage5a",
                reason="theory_timing_undefined",
            )
        return decision


class StateFingerprintPolicy:
    """Anti-leakage test policy whose output depends on EVERY field of CausalState."""

    name = "state-fingerprint-audit"
    supports_timing_decisions = True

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
