"""Anti-leakage validation and causal audit guardrails for rotation replay.

Every causal state snapshot passed to a decision policy is validated against:
1. A strict allowlist of causal pre-decision state keys.
2. An explicit denylist of forbidden outcome / future keys.
3. Timestamp causality checks on every attached raw-event JSON Pointer ref.
4. Mode-specific snapshot rules (Mode B never receives cast-aligned energy).
"""
from __future__ import annotations

import copy
from typing import Any


class LeakageError(RuntimeError):
    """Raised when a forbidden future or outcome field enters a causal state."""


# Keys that are explicitly forbidden because they leak the current action's
# choice/outcome or post-decision future information.
FORBIDDEN_STATE_KEYS = frozenset(
    {
        "action",
        "abilityGameID",
        "actual_cp",
        "cost",
        "refill",
        "target",
        "target_instance",
        "dance_end",
        "dance_end_ms",
        "dance_remaining",
        "dance_remaining_ms",
        "blades_end",
        "blades_end_ms",
        "blades_remaining_ms",
        "next_dance_in_ms",
        "next_action",
        "next_cast_ms",
        "future_dance",
        "future_targets",
        "raw",
        "events",
    }
)

FORBIDDEN_KEY_PREFIXES = (
    "future_",
    "next_",
    "post_",
    "actual_",
)

# Exhaustive allowlist of strictly causal pre-decision state fields.
ALLOWED_STATE_KEYS = frozenset(
    {
        "mode",
        "timestamp",
        "offset_ms",
        "cp",
        "cp_cap",
        "energy",
        "energy_cap",
        "energy_source",
        "last_observed_energy",
        "last_observed_energy_cap",
        "last_energy_age_ms",
        "dance",
        "blades",
        "art",
        "stacks",
        "edge",
        "silent",
        "pre",
        "vanish",
        "dance_age_ms",
        "secret_age_ms",
        "blades_age_ms",
        "gore_age_ms",
        "vanish_age_ms",
        "trinket_age_ms",
        "target_context",
        "recent_target_count",
        "last_auto_target_is_boss",
        "prior_action",
        "prior_was_finisher",
        "prior_gap_ms",
        "prior_refill_observed",
        "time_since_last_cast_ms",
        "time_since_last_gcd_cast_ms",
        "same_ms_dance_applied",
        "observability",
    }
)

NON_NEGATIVE_AGE_KEYS = (
    "dance_age_ms",
    "secret_age_ms",
    "blades_age_ms",
    "gore_age_ms",
    "vanish_age_ms",
    "trinket_age_ms",
    "prior_gap_ms",
    "last_energy_age_ms",
    "time_since_last_cast_ms",
    "time_since_last_gcd_cast_ms",
)


def _iter_refs(refs: Any):
    if isinstance(refs, str):
        yield refs
    elif isinstance(refs, dict):
        for value in refs.values():
            yield from _iter_refs(value)
    elif isinstance(refs, (list, tuple, set)):
        for item in refs:
            yield from _iter_refs(item)


def validate_causal_state(
    state: dict[str, Any],
    decision_time_ms: int,
    state_refs: dict[str, Any] | None = None,
    event_timestamps: dict[str, int] | None = None,
    *,
    allow_same_ms_refs: set[str] | None = None,
) -> None:
    """Validate that `state` and `state_refs` contain zero future or outcome leakage."""
    if not isinstance(state, dict):
        raise LeakageError(f"Causal state must be a dict, got {type(state).__name__}")

    for key in state:
        if key in FORBIDDEN_STATE_KEYS or any(key.startswith(prefix) for prefix in FORBIDDEN_KEY_PREFIXES):
            raise LeakageError(f"Forbidden leakage field {key!r} found in causal state at t={decision_time_ms}")
        if key not in ALLOWED_STATE_KEYS:
            raise LeakageError(f"Unrecognized non-allowlisted state field {key!r} at t={decision_time_ms}")

    if state.get("timestamp") != decision_time_ms:
        raise LeakageError(
            f"State timestamp {state.get('timestamp')} does not match decision_time_ms {decision_time_ms}"
        )

    for age_key in NON_NEGATIVE_AGE_KEYS:
        val = state.get(age_key)
        if val is not None and val < 0:
            raise LeakageError(f"Negative causal age {age_key}={val} indicates future event at t={decision_time_ms}")

    # In time-stepped mode, exact pre-cast energy from a current cast does not exist.
    if state.get("mode") == "time_stepped" and state.get("energy") is not None:
        raise LeakageError(f"Mode B (time_stepped) must not expose cast-aligned energy snapshot at t={decision_time_ms}")

    if state_refs is not None and event_timestamps is not None:
        allowed_same = allow_same_ms_refs or set()
        for ref in _iter_refs(state_refs):
            if ref not in event_timestamps:
                raise LeakageError(f"Unindexed evidence ref {ref!r} at t={decision_time_ms}")
            ref_time = event_timestamps[ref]
            if ref_time > decision_time_ms:
                raise LeakageError(
                    f"Future evidence ref {ref!r} (t={ref_time}) leaked into decision at t={decision_time_ms}"
                )
            if ref_time == decision_time_ms and ref not in allowed_same:
                raise LeakageError(
                    f"Unapproved same-millisecond ref {ref!r} (t={ref_time}) leaked into decision at t={decision_time_ms}"
                )


def freeze_state(state: dict[str, Any]) -> dict[str, Any]:
    """Return an isolated deep copy of `state` before passing it to an external policy."""
    return copy.deepcopy(state)
