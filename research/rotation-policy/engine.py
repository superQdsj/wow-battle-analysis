"""Executable decision engine for the independent Trickster Subtlety Rogue rotation policy.

Pure Python 3.10+ standard library implementation designed for direct reuse by:
  - Phase 5: real WCL combat log replay (single-step and batch evaluation)
  - Phase 7: rule-by-rule SimC APL translation and consistency verification

No community APL logic is referenced or embedded here; all decisions are driven
strictly by the declarative rules in ``policy.json``.
"""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass, field
import json
from pathlib import Path
import sys
from typing import Any, Iterable, Mapping

POLICY_DIR = Path(__file__).resolve().parent
DEFAULT_POLICY_PATH = POLICY_DIR / "policy.json"

VALID_SCOPES = frozenset({"core_gcd", "cooldown_launch"})
VALID_MODES = frozenset({"auto", "realtime", "log_proxy"})
VALID_SOURCE_TYPES = frozenset({"empirical_log", "known_mechanic", "unverified_hypothesis"})
VALID_RULE_KINDS = frozenset({"guard", "constraint", "decision"})
VALID_CONFIDENCES = frozenset({"high", "medium", "low"})
VALID_DECISION_TYPES = frozenset({"single_action", "candidate_set", "launch_bundle", "abstain", "none"})
VALID_MAPPING_RELATIONS = frozenset({
    "exact_equivalent",
    "observability_upgrade",
    "semantic_refinement",
    "semantic_refinement_hypothesis",
})

KNOWN_STATE_FIELDS = frozenset({
    # Resources
    "cp",
    "cp_cap",
    "energy",
    "energy_cap",
    # Buffs & stacks
    "dance_active",
    "blades_active",
    "art_active",
    "shadow_techniques_stacks",
    "escalating_blade_stacks",
    "silent_storm_active",
    "premeditation_active",
    "vanish_active",
    # Real-time / SimC exact timers & cooldowns
    "dance_remaining_ms",
    "blades_remaining_ms",
    "secret_ready",
    "secret_cooldown_remaining_ms",
    "dance_charges",
    "blades_ready",
    "trinket_ready",
    "goremaw_ready",
    "next_dance_imminent",
    # WCL log-observable timers & proxy fields
    "dance_elapsed_ms",
    "secret_since_last_ms",
    "dance_since_last_ms",
    "blades_since_last_ms",
    "goremaw_since_last_ms",
    "in_major_bridge",
    "dance_index_in_blades",
    # Target context
    "target_context",
    "active_targets",
    "target_time_to_die_ms",
    "priority_target_single",
    # Prior action context
    "prior_action",
    "prior_action_gap_ms",
    "prior_refill_cp",
    # Scope / observation metadata
    "build_matched",
    "observation_mode",
})

SPELL_ID_TO_ACTION: dict[int, str] = {
    280719: "secret_technique",
    441776: "coup_de_grace",
    196819: "eviscerate",
    319175: "black_powder",
    185438: "shadowstrike",
    53: "backstab",
    197835: "shuriken_storm",
    426591: "goremaws_bite",
    114014: "shuriken_toss",
    5938: "shiv",
    121471: "shadow_blades",
    185313: "shadow_dance",
    1297761: "trinket_heart_of_ulatrek",
}

TARGET_CONTEXT_ALIASES: dict[str, str] = {
    "boss": "single_boss",
    "single": "single_boss",
    "single_boss": "single_boss",
    "multiple": "multiple",
    "multi": "multiple",
    "unknown": "unknown",
}


@dataclass(frozen=True)
class EvalResult:
    """Three-valued predicate evaluation result (True / False / None=Unknown)."""

    value: bool | None
    missing_fields: frozenset[str] = frozenset()
    used_proxies: frozenset[str] = frozenset()
    used_refinements: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Decision:
    """Structured output returned by PolicyEngine.decide()."""

    status: str  # "decided" | "unresolved" | "abstain"
    scope: str
    decision_type: str  # "single_action" | "candidate_set" | "launch_bundle" | "abstain" | "none"
    action: str | None = None
    spell_id: int | None = None
    action_name_zh: str | None = None
    actions: list[str] = field(default_factory=list)
    spell_ids: list[int] = field(default_factory=list)
    action_family: str | None = None
    candidates: list[dict[str, Any]] = field(default_factory=list)
    rule_id: str | None = None
    source_type: str | None = None
    confidence: str | None = None
    reason: str = ""
    abstain_reason: str | None = None
    missing_fields: list[str] = field(default_factory=list)
    used_proxies: list[str] = field(default_factory=list)
    blocked_rules: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    observation_mode: str = "auto"
    policy_version: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "scope": self.scope,
            "decision_type": self.decision_type,
            "action": self.action,
            "spell_id": self.spell_id,
            "action_name_zh": self.action_name_zh,
            "actions": list(self.actions),
            "spell_ids": list(self.spell_ids),
            "action_family": self.action_family,
            "candidates": list(self.candidates),
            "rule_id": self.rule_id,
            "source_type": self.source_type,
            "confidence": self.confidence,
            "reason": self.reason,
            "abstain_reason": self.abstain_reason,
            "missing_fields": list(self.missing_fields),
            "used_proxies": list(self.used_proxies),
            "blocked_rules": list(self.blocked_rules),
            "warnings": list(self.warnings),
            "observation_mode": self.observation_mode,
            "policy_version": self.policy_version,
        }


def _to_optional_bool(value: Any) -> bool | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    return None


def _normalize_action_ref(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, int):
        return SPELL_ID_TO_ACTION.get(value, f"spell_{value}")
    if isinstance(value, str):
        return value.strip() or None
    return None


def normalize_state(raw: Mapping[str, Any]) -> dict[str, Any]:
    """Normalize a state mapping without inventing defaults for unknown fields."""
    state: dict[str, Any] = {field_name: None for field_name in KNOWN_STATE_FIELDS}
    for key, value in raw.items():
        if key not in KNOWN_STATE_FIELDS:
            continue
        state[key] = value

    for bool_field in (
        "dance_active",
        "blades_active",
        "art_active",
        "silent_storm_active",
        "premeditation_active",
        "vanish_active",
        "secret_ready",
        "blades_ready",
        "trinket_ready",
        "goremaw_ready",
        "next_dance_imminent",
        "in_major_bridge",
        "priority_target_single",
        "build_matched",
    ):
        state[bool_field] = _to_optional_bool(state[bool_field])

    if state["target_context"] is not None:
        tc = str(state["target_context"]).strip().lower()
        state["target_context"] = TARGET_CONTEXT_ALIASES.get(tc, "unknown")

    if state["prior_action"] is not None:
        state["prior_action"] = _normalize_action_ref(state["prior_action"])

    return state


def state_from_round3_row(row: Mapping[str, Any], *, build_matched: bool | None = None) -> dict[str, Any]:
    """Adapt a row produced by ``research/rotation-discovery/round3_states.py`` into CombatState."""
    prior = row.get("prior")
    # In round3_states.py, ``prior`` is None only when no core action occurred earlier in the window.
    prior_action = _normalize_action_ref(prior) if prior is not None else "none"
    return normalize_state({
        "cp": row.get("cp"),
        "cp_cap": row.get("cap"),
        "energy": row.get("energy"),
        "energy_cap": row.get("energy_cap"),
        "dance_active": _to_optional_bool(row.get("dance")),
        "blades_active": _to_optional_bool(row.get("blades")),
        "art_active": _to_optional_bool(row.get("art")),
        "shadow_techniques_stacks": row.get("stacks"),
        "escalating_blade_stacks": row.get("edge"),
        "silent_storm_active": _to_optional_bool(row.get("silent")),
        "premeditation_active": _to_optional_bool(row.get("pre")),
        "vanish_active": _to_optional_bool(row.get("vanish")),
        "dance_elapsed_ms": row.get("dance_age"),
        "secret_since_last_ms": row.get("secret_age"),
        "goremaw_since_last_ms": row.get("gore_age"),
        "target_context": row.get("target_context"),
        "prior_action": prior_action,
        "prior_action_gap_ms": row.get("prior_gap"),
        "prior_refill_cp": row.get("prior_refill"),
        "build_matched": build_matched,
        "observation_mode": "log_proxy",
    })


def _collect_condition_fields(expr: Mapping[str, Any]) -> set[str]:
    op = expr.get("op")
    fields: set[str] = set()
    if op in ("eq", "ne", "lt", "le", "gt", "ge", "in"):
        if "field" in expr:
            fields.add(expr["field"])
    elif op in ("field_eq", "field_lt"):
        for key in ("field", "other_field"):
            if key in expr:
                fields.add(expr[key])
    elif op in ("all_of", "any_of"):
        for item in expr.get("items", ()):
            fields.update(_collect_condition_fields(item))
    elif op == "not":
        fields.update(_collect_condition_fields(expr["item"]))
    elif op == "prefer_exact":
        fields.update(_collect_condition_fields(expr["exact"]))
        fields.update(_collect_condition_fields(expr["proxy"]))
        fields.update(expr.get("proxy_fields", ()))
    return fields


def _validate_condition_mappings(expr: Mapping[str, Any], rule_id: str, errors: list[str]) -> None:
    op = expr.get("op")
    if op in ("all_of", "any_of"):
        for item in expr.get("items", ()):
            _validate_condition_mappings(item, rule_id, errors)
    elif op == "not":
        _validate_condition_mappings(expr["item"], rule_id, errors)
    elif op == "prefer_exact":
        rel = expr.get("mapping_relation")
        if rel not in VALID_MAPPING_RELATIONS:
            errors.append(f"{rule_id}: prefer_exact missing valid mapping_relation ({rel!r})")
        _validate_condition_mappings(expr["exact"], rule_id, errors)
        _validate_condition_mappings(expr["proxy"], rule_id, errors)


def validate_policy(policy: Mapping[str, Any]) -> list[str]:
    """Validate policy.json structure, references, enums, and provenance completeness."""
    errors: list[str] = []
    for required_top in (
        "schema_version",
        "policy_id",
        "policy_version",
        "freeze_status",
        "isolation_statement",
        "observed_burst_structures",
        "actions",
        "rules",
        "uncovered_scenarios",
    ):
        if required_top not in policy:
            errors.append(f"missing top-level key: {required_top}")

    actions = policy.get("actions", {})
    if not isinstance(actions, Mapping) or not actions:
        errors.append("actions must be a non-empty object")

    seen_ids: set[str] = set()
    rules = policy.get("rules", [])
    if not isinstance(rules, list) or not rules:
        errors.append("rules must be a non-empty list")
        return errors

    for idx, rule in enumerate(rules):
        prefix = f"rules[{idx}]"
        rule_id = rule.get("rule_id")
        if not rule_id or not isinstance(rule_id, str):
            errors.append(f"{prefix}: missing string rule_id")
            continue
        if rule_id in seen_ids:
            errors.append(f"{prefix}: duplicate rule_id {rule_id}")
        seen_ids.add(rule_id)

        scope = rule.get("scope")
        if scope not in VALID_SCOPES and scope != "all":
            errors.append(f"{rule_id}: invalid scope {scope!r}")

        rule_kind = rule.get("rule_kind")
        if rule_kind not in VALID_RULE_KINDS:
            errors.append(f"{rule_id}: invalid rule_kind {rule_kind!r}")

        source_type = rule.get("source_type")
        if source_type not in VALID_SOURCE_TYPES:
            errors.append(f"{rule_id}: invalid source_type {source_type!r}")

        confidence = rule.get("confidence")
        if confidence not in VALID_CONFIDENCES:
            errors.append(f"{rule_id}: invalid confidence {confidence!r}")

        decision_type = rule.get("decision_type")
        if decision_type not in VALID_DECISION_TYPES:
            errors.append(f"{rule_id}: invalid decision_type {decision_type!r}")

        if not isinstance(rule.get("priority"), int):
            errors.append(f"{rule_id}: priority must be int")

        if not rule.get("rationale"):
            errors.append(f"{rule_id}: missing rationale")

        evidence = rule.get("evidence")
        if not isinstance(evidence, list) or not evidence:
            errors.append(f"{rule_id}: evidence must be a non-empty list")

        if not isinstance(rule.get("applicability"), Mapping):
            errors.append(f"{rule_id}: applicability must be an object")

        if source_type == "unverified_hypothesis" and rule.get("enabled_by_default", False):
            errors.append(f"{rule_id}: unverified_hypothesis must have enabled_by_default=false")

        action = rule.get("action")
        if action is not None and action not in actions:
            errors.append(f"{rule_id}: unknown action {action!r}")

        for act in rule.get("actions", ()):
            if act not in actions:
                errors.append(f"{rule_id}: unknown bundle action {act!r}")

        for cand in rule.get("candidates", ()):
            if cand.get("action") not in actions:
                errors.append(f"{rule_id}: unknown candidate action {cand.get('action')!r}")

        constrained_action = rule.get("constrained_action")
        if constrained_action is not None and constrained_action not in actions:
            errors.append(f"{rule_id}: unknown constrained_action {constrained_action!r}")

        cond = rule.get("condition")
        if not isinstance(cond, Mapping):
            errors.append(f"{rule_id}: missing condition object")
        else:
            unknown_fields = _collect_condition_fields(cond) - KNOWN_STATE_FIELDS
            if unknown_fields:
                errors.append(f"{rule_id}: unknown state fields {sorted(unknown_fields)}")
            _validate_condition_mappings(cond, rule_id, errors)

    return errors


def eval_condition(
    expr: Mapping[str, Any],
    state: Mapping[str, Any],
    *,
    mode: str = "auto",
) -> EvalResult:
    """Evaluate a declarative predicate expression with strict three-valued logic."""
    op = expr["op"]

    if op in ("eq", "ne", "lt", "le", "gt", "ge", "in"):
        field_name = expr["field"]
        actual = state.get(field_name)
        if actual is None or (field_name == "target_context" and actual == "unknown"):
            return EvalResult(None, missing_fields=frozenset({field_name}))
        expected = expr["value"]
        if op == "eq":
            return EvalResult(actual == expected)
        if op == "ne":
            return EvalResult(actual != expected)
        if op == "lt":
            return EvalResult(actual < expected)
        if op == "le":
            return EvalResult(actual <= expected)
        if op == "gt":
            return EvalResult(actual > expected)
        if op == "ge":
            return EvalResult(actual >= expected)
        if op == "in":
            return EvalResult(actual in expected)

    if op in ("field_eq", "field_lt"):
        left_name, right_name = expr["field"], expr["other_field"]
        left, right = state.get(left_name), state.get(right_name)
        missing = frozenset(name for name, val in ((left_name, left), (right_name, right)) if val is None)
        if missing:
            return EvalResult(None, missing_fields=missing)
        return EvalResult(left == right if op == "field_eq" else left < right)

    if op == "not":
        inner = eval_condition(expr["item"], state, mode=mode)
        if inner.value is None:
            return inner
        return EvalResult(
            not inner.value,
            missing_fields=inner.missing_fields,
            used_proxies=inner.used_proxies,
            used_refinements=inner.used_refinements,
        )

    if op == "all_of":
        missing_acc: set[str] = set()
        proxies_acc: set[str] = set()
        refinements_acc: set[str] = set()
        saw_unknown = False
        for item in expr["items"]:
            res = eval_condition(item, state, mode=mode)
            if res.value is False:
                return EvalResult(False, used_proxies=res.used_proxies, used_refinements=res.used_refinements)
            if res.value is None:
                saw_unknown = True
                missing_acc.update(res.missing_fields)
            proxies_acc.update(res.used_proxies)
            refinements_acc.update(res.used_refinements)
        if saw_unknown:
            return EvalResult(
                None,
                missing_fields=frozenset(missing_acc),
                used_proxies=frozenset(proxies_acc),
                used_refinements=frozenset(refinements_acc),
            )
        return EvalResult(True, used_proxies=frozenset(proxies_acc), used_refinements=frozenset(refinements_acc))

    if op == "any_of":
        missing_acc = set()
        proxies_acc = set()
        refinements_acc = set()
        saw_unknown = False
        for item in expr["items"]:
            res = eval_condition(item, state, mode=mode)
            if res.value is True:
                return EvalResult(True, used_proxies=res.used_proxies, used_refinements=res.used_refinements)
            if res.value is None:
                saw_unknown = True
                missing_acc.update(res.missing_fields)
            proxies_acc.update(res.used_proxies)
            refinements_acc.update(res.used_refinements)
        if saw_unknown:
            return EvalResult(
                None,
                missing_fields=frozenset(missing_acc),
                used_proxies=frozenset(proxies_acc),
                used_refinements=frozenset(refinements_acc),
            )
        return EvalResult(False, used_proxies=frozenset(proxies_acc), used_refinements=frozenset(refinements_acc))

    if op == "prefer_exact":
        proxy_fields = frozenset(expr.get("proxy_fields", ()))
        mapping_rel = expr.get("mapping_relation", "exact_equivalent")
        refinement_tag = (
            frozenset({mapping_rel})
            if mapping_rel in ("semantic_refinement", "semantic_refinement_hypothesis")
            else frozenset()
        )
        if mode == "realtime":
            res = eval_condition(expr["exact"], state, mode="realtime")
            if res.value is not None and refinement_tag:
                return EvalResult(
                    res.value,
                    missing_fields=res.missing_fields,
                    used_proxies=res.used_proxies,
                    used_refinements=res.used_refinements | refinement_tag,
                )
            return res
        if mode == "log_proxy":
            res = eval_condition(expr["proxy"], state, mode="log_proxy")
            if res.value is not None:
                return EvalResult(
                    res.value,
                    used_proxies=res.used_proxies | proxy_fields,
                    used_refinements=res.used_refinements,
                )
            return res
        # mode == "auto"
        exact_res = eval_condition(expr["exact"], state, mode="auto")
        if exact_res.value is not None:
            if refinement_tag:
                return EvalResult(
                    exact_res.value,
                    missing_fields=exact_res.missing_fields,
                    used_proxies=exact_res.used_proxies,
                    used_refinements=exact_res.used_refinements | refinement_tag,
                )
            return exact_res
        proxy_res = eval_condition(expr["proxy"], state, mode="auto")
        if proxy_res.value is not None:
            return EvalResult(
                proxy_res.value,
                used_proxies=proxy_res.used_proxies | proxy_fields,
                used_refinements=proxy_res.used_refinements,
            )
        return EvalResult(
            None,
            missing_fields=exact_res.missing_fields | proxy_res.missing_fields,
            used_proxies=exact_res.used_proxies | proxy_res.used_proxies,
            used_refinements=exact_res.used_refinements | proxy_res.used_refinements,
        )

    raise ValueError(f"Unsupported predicate op: {op!r}")


def _rule_action_signature(rule: Mapping[str, Any]) -> tuple[str | None, frozenset[str]]:
    primary = rule.get("action")
    candidates = frozenset(c["action"] for c in rule.get("candidates", ()))
    if not candidates and primary:
        candidates = frozenset({primary})
    return primary, candidates


def _actions_conflict(higher_rule: Mapping[str, Any], lower_rule: Mapping[str, Any]) -> bool:
    h_primary, h_cands = _rule_action_signature(higher_rule)
    l_primary, l_cands = _rule_action_signature(lower_rule)
    if h_primary is not None and l_primary is not None:
        return h_primary != l_primary
    return h_cands != l_cands


class PolicyEngine:
    """Declarative, pure-stdlib decision engine loaded from ``policy.json``."""

    def __init__(self, policy: Mapping[str, Any]):
        errors = validate_policy(policy)
        if errors:
            raise ValueError("Invalid policy.json: " + "; ".join(errors))
        self.policy: dict[str, Any] = dict(policy)
        self.actions: dict[str, dict[str, Any]] = dict(policy["actions"])
        self.rules: list[dict[str, Any]] = sorted(
            policy["rules"],
            key=lambda r: (-int(r["priority"]), r["rule_id"]),
        )
        self.version: str = policy["policy_version"]
        self._rule_by_id: dict[str, dict[str, Any]] = {r["rule_id"]: r for r in self.rules}
        self._guards = [r for r in self.rules if r["rule_kind"] == "guard"]
        self._constraints = [r for r in self.rules if r["rule_kind"] == "constraint"]
        self._decisions = [r for r in self.rules if r["rule_kind"] == "decision"]

    @classmethod
    def from_file(cls, path: str | Path | None = None) -> "PolicyEngine":
        target = Path(path) if path is not None else DEFAULT_POLICY_PATH
        data = json.loads(target.read_text(encoding="utf-8"))
        return cls(data)

    def list_rules(
        self,
        *,
        scope: str | None = None,
        source_type: str | None = None,
        rule_kind: str | None = None,
        include_disabled: bool = True,
    ) -> list[dict[str, Any]]:
        result = []
        for rule in self.rules:
            if scope is not None and rule["scope"] not in (scope, "all"):
                continue
            if source_type is not None and rule["source_type"] != source_type:
                continue
            if rule_kind is not None and rule["rule_kind"] != rule_kind:
                continue
            if not include_disabled and not rule.get("enabled_by_default", True):
                continue
            result.append(rule)
        return result

    def rule_counts(self) -> dict[str, dict[str, int]]:
        return {
            "by_source_type": dict(sorted(Counter(r["source_type"] for r in self.rules).items())),
            "by_rule_kind": dict(sorted(Counter(r["rule_kind"] for r in self.rules).items())),
            "by_scope": dict(sorted(Counter(r["scope"] for r in self.rules).items())),
            "by_hypothesis_kind": dict(
                sorted(Counter(r["hypothesis_kind"] for r in self.rules if r.get("hypothesis_kind")).items())
            ),
            "enabled_by_default": {
                "enabled": sum(1 for r in self.rules if r.get("enabled_by_default", True)),
                "disabled": sum(1 for r in self.rules if not r.get("enabled_by_default", True)),
            },
            "total": {"rules": len(self.rules)},
        }

    def _check_constraints(
        self,
        rule: Mapping[str, Any],
        state: Mapping[str, Any],
        mode: str,
    ) -> tuple[list[str], list[str]]:
        """Check known_mechanic constraints against a matched decision rule.

        Returns (violations, advisories).
        """
        violations: list[str] = []
        advisories: list[str] = []

        chosen_actions: list[str] = []
        if rule.get("action"):
            chosen_actions.append(rule["action"])
        elif rule.get("actions"):
            chosen_actions.extend(rule["actions"])

        candidate_actions = [c["action"] for c in rule.get("candidates", ())]
        checked_for_constraints = chosen_actions or candidate_actions

        family = rule.get("action_family")
        for constraint in self._constraints:
            if constraint["scope"] not in (rule["scope"], "all"):
                continue
            c_action = constraint.get("constrained_action")
            c_family = constraint.get("constrained_family")
            applies = (c_action is not None and c_action in checked_for_constraints) or (
                c_family is not None and c_family == family
            )
            if not applies:
                continue
            res = eval_condition(constraint["condition"], state, mode=mode)
            if res.value is False:
                violations.append(f"constraint_violated:{constraint['rule_id']}")

        energy = state.get("energy")
        if energy is not None:
            if chosen_actions:
                for act in chosen_actions:
                    cost = self.actions[act].get("nominal_energy_cost")
                    if cost is not None and energy < cost:
                        advisories.append(f"energy_below_nominal_cost:{act}({energy}<{cost})")
            elif candidate_actions:
                costs = [
                    self.actions[act]["nominal_energy_cost"]
                    for act in candidate_actions
                    if self.actions[act].get("nominal_energy_cost") is not None
                ]
                if costs and energy < min(costs):
                    advisories.append(f"energy_below_all_candidates_nominal_cost:({energy}<{min(costs)})")
            if rule["rule_id"] == "CD-010-MAJOR-BURST-SYNC-LAUNCH" and energy < 30:
                advisories.append(f"low_burst_entry_energy:{energy}<30")

        return violations, advisories

    def _resolve_rule_toggles(
        self,
        enable_rules: Iterable[str] | None,
        disable_rules: Iterable[str] | None,
    ) -> tuple[frozenset[str], frozenset[str]]:
        enabled = frozenset(enable_rules or ())
        disabled = frozenset(disable_rules or ())
        unknown = (enabled | disabled) - self._rule_by_id.keys()
        if unknown:
            raise ValueError(f"Unknown rule_id(s) in toggles: {sorted(unknown)}")
        overlap = enabled & disabled
        if overlap:
            raise ValueError(f"Rule_id(s) cannot be both enabled and disabled: {sorted(overlap)}")
        return enabled, disabled

    def decide(
        self,
        raw_state: Mapping[str, Any],
        *,
        scope: str = "core_gcd",
        mode: str | None = None,
        include_hypotheses: bool = False,
        enable_rules: Iterable[str] | None = None,
        disable_rules: Iterable[str] | None = None,
    ) -> Decision:
        """Evaluate a combat state and return an explicit, traceable Decision."""
        if scope not in VALID_SCOPES:
            raise ValueError(f"Unsupported scope {scope!r}; expected one of {sorted(VALID_SCOPES)}")
        enable_set, disable_set = self._resolve_rule_toggles(enable_rules, disable_rules)

        state = normalize_state(raw_state)
        resolved_mode = mode if mode is not None else (state.get("observation_mode") or "auto")
        if resolved_mode not in VALID_MODES:
            raise ValueError(f"Unsupported mode {resolved_mode!r}; expected one of {sorted(VALID_MODES)}")

        # 1. Execute guard rules (e.g., build compatibility).
        for guard in self._guards:
            if guard["scope"] not in (scope, "all"):
                continue
            res = eval_condition(guard["condition"], state, mode=resolved_mode)
            if res.value is True:
                return Decision(
                    status="abstain",
                    scope=scope,
                    decision_type="abstain",
                    rule_id=guard["rule_id"],
                    source_type=guard["source_type"],
                    confidence=guard["confidence"],
                    reason=guard["rationale"],
                    abstain_reason=guard.get("abstain_reason", "guard_rejected"),
                    observation_mode=resolved_mode,
                    policy_version=self.version,
                )

        # 2. Core resource availability check for core_gcd scope.
        if scope == "core_gcd":
            core_missing = [f for f in ("cp", "cp_cap") if state.get(f) is None]
            if core_missing:
                return Decision(
                    status="unresolved",
                    scope=scope,
                    decision_type="none",
                    reason="缺少核心连击点状态（cp 或 cp_cap 为未知），拒绝猜测技能选择。",
                    abstain_reason="missing_core_state",
                    missing_fields=core_missing,
                    observation_mode=resolved_mode,
                    policy_version=self.version,
                )

        # 3. Evaluate scope decision rules in strict priority order.
        blocked_higher: list[tuple[dict[str, Any], EvalResult]] = []
        advisory_missing: set[str] = set()

        for rule in self._decisions:
            if rule["scope"] != scope:
                continue
            rule_id = rule["rule_id"]
            if rule_id in disable_set:
                continue
            if rule_id not in enable_set:
                if not rule.get("enabled_by_default", True):
                    if not (include_hypotheses and rule["source_type"] == "unverified_hypothesis"):
                        continue

            res = eval_condition(rule["condition"], state, mode=resolved_mode)
            if res.value is False:
                continue

            if res.value is None:
                if rule.get("blocking_on_unknown", True):
                    blocked_higher.append((rule, res))
                else:
                    advisory_missing.update(res.missing_fields)
                continue

            # Rule matched (res.value is True). Check if any higher-priority unknown rule conflicts.
            conflicting = [
                (higher_rule, higher_res)
                for higher_rule, higher_res in blocked_higher
                if _actions_conflict(higher_rule, rule)
            ]
            if conflicting:
                missing_fields = sorted({f for _, r in conflicting for f in r.missing_fields})
                blocked_ids = [hr["rule_id"] for hr, _ in conflicting]
                return Decision(
                    status="unresolved",
                    scope=scope,
                    decision_type="none",
                    reason=(
                        f"高优先级规则 {', '.join(blocked_ids)} 因关键状态缺失无法判定，"
                        f"且与低优先级匹配规则 {rule['rule_id']} 存在动作冲突，禁止静默降级。"
                    ),
                    abstain_reason="missing_required_state",
                    missing_fields=missing_fields,
                    blocked_rules=blocked_ids,
                    warnings=[f"suppressed_lower_rule:{rule['rule_id']}"],
                    observation_mode=resolved_mode,
                    policy_version=self.version,
                )

            violations, warnings = self._check_constraints(rule, state, resolved_mode)
            if violations:
                return Decision(
                    status="unresolved",
                    scope=scope,
                    decision_type="none",
                    rule_id=rule["rule_id"],
                    source_type=rule["source_type"],
                    confidence=rule["confidence"],
                    reason=f"命中规则 {rule['rule_id']} 但违反已知职业机制约束，拒绝输出非法动作。",
                    abstain_reason="mechanic_constraint_violation",
                    warnings=violations + warnings,
                    observation_mode=resolved_mode,
                    policy_version=self.version,
                )

            if res.used_proxies:
                warnings.append("log_proxy_used")
            for rel in sorted(res.used_refinements):
                warnings.append(f"realtime_{rel}_used")
            if rule["source_type"] == "unverified_hypothesis":
                warnings.append("hypothesis_rule_used")

            action = rule.get("action")
            action_meta = self.actions.get(action) if action else None
            bundle_actions = list(rule.get("actions", ()))
            if not bundle_actions and action:
                bundle_actions = [action]
            bundle_spell_ids = [self.actions[a]["spell_id"] for a in bundle_actions]

            enriched_candidates = []
            for cand in rule.get("candidates", ()):
                meta = self.actions[cand["action"]]
                enriched_candidates.append({
                    "action": cand["action"],
                    "spell_id": meta["spell_id"],
                    "name_zh": meta["name_zh"],
                    "role": cand.get("role", "candidate"),
                    "note": cand.get("note", ""),
                })

            return Decision(
                status="decided",
                scope=scope,
                decision_type=rule["decision_type"],
                action=action,
                spell_id=action_meta["spell_id"] if action_meta else None,
                action_name_zh=action_meta["name_zh"] if action_meta else None,
                actions=bundle_actions,
                spell_ids=bundle_spell_ids,
                action_family=rule.get("action_family"),
                candidates=enriched_candidates,
                rule_id=rule["rule_id"],
                source_type=rule["source_type"],
                confidence=rule["confidence"],
                reason=rule["rationale"],
                abstain_reason=None,
                missing_fields=sorted(advisory_missing),
                used_proxies=sorted(res.used_proxies),
                blocked_rules=[hr["rule_id"] for hr, _ in blocked_higher],
                warnings=warnings,
                observation_mode=resolved_mode,
                policy_version=self.version,
            )

        # 4. No rule matched. Distinguish missing required fields from genuinely uncovered states.
        if blocked_higher:
            missing_fields = sorted({f for _, r in blocked_higher for f in r.missing_fields})
            blocked_ids = [hr["rule_id"] for hr, _ in blocked_higher]
            return Decision(
                status="unresolved",
                scope=scope,
                decision_type="none",
                reason=f"未能确定决策：规则 {', '.join(blocked_ids)} 因缺失字段 {', '.join(missing_fields)} 阻塞。",
                abstain_reason="missing_required_state",
                missing_fields=missing_fields,
                blocked_rules=blocked_ids,
                observation_mode=resolved_mode,
                policy_version=self.version,
            )

        return Decision(
            status="abstain",
            scope=scope,
            decision_type="abstain",
            reason="当前状态属于独立研究理论显式未覆盖边界，诚实放弃决策而非补造规则。",
            abstain_reason="uncovered_state",
            missing_fields=sorted(advisory_missing),
            observation_mode=resolved_mode,
            policy_version=self.version,
        )

    def decide_batch(
        self,
        states: Iterable[Mapping[str, Any]],
        *,
        scope: str = "core_gcd",
        mode: str | None = None,
        include_hypotheses: bool = False,
        enable_rules: Iterable[str] | None = None,
        disable_rules: Iterable[str] | None = None,
    ) -> list[Decision]:
        return [
            self.decide(
                state,
                scope=scope,
                mode=mode,
                include_hypotheses=include_hypotheses,
                enable_rules=enable_rules,
                disable_rules=disable_rules,
            )
            for state in states
        ]


def _load_json_arg(raw: str) -> Any:
    path = Path(raw)
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    return json.loads(raw)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Trickster Subtlety Rogue independent rotation policy CLI.")
    parser.add_argument("--policy", default=str(DEFAULT_POLICY_PATH), help="Path to policy.json")
    parser.add_argument("--scope", choices=sorted(VALID_SCOPES), default="core_gcd")
    parser.add_argument("--mode", choices=sorted(VALID_MODES), default=None)
    parser.add_argument("--include-hypotheses", action="store_true", help="Enable unverified_hypothesis rules")
    parser.add_argument("--enable-rule", action="append", default=[], help="Explicitly enable a rule_id (repeatable)")
    parser.add_argument("--disable-rule", action="append", default=[], help="Explicitly disable a rule_id (repeatable)")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--state", help="JSON object string or path to a JSON state file")
    group.add_argument("--round3-row", help="JSON object string or file in round3_states.py row format")
    group.add_argument("--batch", help="Path to JSON array or JSONL file of states")
    group.add_argument("--list-rules", action="store_true", help="List rules in evaluation order")
    group.add_argument("--validate", action="store_true", help="Validate policy.json and print counts")
    args = parser.parse_args(argv)

    engine = PolicyEngine.from_file(args.policy)

    if args.validate:
        payload = {
            "valid": True,
            "policy_id": engine.policy["policy_id"],
            "policy_version": engine.version,
            "freeze_status": engine.policy["freeze_status"],
            "counts": engine.rule_counts(),
            "uncovered_scenarios": len(engine.policy["uncovered_scenarios"]),
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    if args.list_rules:
        listing = [
            {
                "rule_id": r["rule_id"],
                "scope": r["scope"],
                "rule_kind": r["rule_kind"],
                "priority": r["priority"],
                "source_type": r["source_type"],
                "confidence": r["confidence"],
                "enabled_by_default": r.get("enabled_by_default", True),
                "decision_type": r["decision_type"],
                "action": r.get("action"),
                "candidates": [c["action"] for c in r.get("candidates", ())],
            }
            for r in engine.list_rules()
        ]
        print(json.dumps(listing, ensure_ascii=False, indent=2))
        return 0

    if args.state:
        raw = _load_json_arg(args.state)
        decision = engine.decide(
            raw,
            scope=args.scope,
            mode=args.mode,
            include_hypotheses=args.include_hypotheses,
            enable_rules=args.enable_rule,
            disable_rules=args.disable_rule,
        )
        print(json.dumps(decision.to_dict(), ensure_ascii=False, indent=2))
        return 0

    if args.round3_row:
        raw = _load_json_arg(args.round3_row)
        state = state_from_round3_row(raw)
        decision = engine.decide(
            state,
            scope=args.scope,
            mode=args.mode,
            include_hypotheses=args.include_hypotheses,
            enable_rules=args.enable_rule,
            disable_rules=args.disable_rule,
        )
        print(json.dumps(decision.to_dict(), ensure_ascii=False, indent=2))
        return 0

    if args.batch:
        batch_path = Path(args.batch)
        text = batch_path.read_text(encoding="utf-8").strip()
        if text.startswith("["):
            items = json.loads(text)
        else:
            items = [json.loads(line) for line in text.splitlines() if line.strip()]
        decisions = engine.decide_batch(
            items,
            scope=args.scope,
            mode=args.mode,
            include_hypotheses=args.include_hypotheses,
            enable_rules=args.enable_rule,
            disable_rules=args.disable_rule,
        )
        print(json.dumps([d.to_dict() for d in decisions], ensure_ascii=False, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
