"""Strictly causal state reconstruction and post-hoc window extraction for WCL pulls.

Separates two responsibilities with a hard architectural boundary:
1. `CausalTimeline.state_at(t, ...)`: builds ONLY strictly pre-decision causal
   state from events `< t` (with explicit, audited, toggleable same-ms preceding
   Dance handling in Mode A only), preserves tri-state auras (`None` = unobserved,
   `0` = observed inactive, `>=1` = active), and validates every field and
   evidence ref via `leakage.py`.
2. `extract_posthoc_windows(timeline)`: reconstructs complete Shadow Dance and
   Shadow Blades windows ONLY for post-hoc evaluation/scoring (never visible to
   any policy during prediction).
"""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import pairwise
import json
from pathlib import Path
from typing import Any

from battle_analysis import collector, paths
from battle_analysis.buffs import buff_intervals

from leakage import validate_causal_state

# Spell IDs (Subtlety Rogue, 12.1.5.70961)
BUILDERS = frozenset({53, 185438, 197835, 426591, 114014, 5938})
FINISHERS = frozenset({196819, 280719, 319175, 441776})
GLOOMBLADE = 200758
CORE_ACTIONS = BUILDERS | FINISHERS | {GLOOMBLADE}

DANCE = 185313
DANCE_AURA = 185422
SECRET = 280719
BLADES = 121471
TRINKET = 1297761
VANISH = 1856
VANISH_AURA = 11327
GOREMAW = 426591

SHADOW_STACK = 196911
REFILL = 426595
SILENT = 385727
ESCALATING = 441786
ARTS = 1269163
PREMED = 343173

STACK_AURAS = frozenset({ESCALATING, SHADOW_STACK})
TRACKED_AURAS = frozenset({DANCE_AURA, BLADES, SILENT, ESCALATING, SHADOW_STACK, ARTS, PREMED, VANISH_AURA})
AURA_FIELD_NAMES = {
    DANCE_AURA: "dance",
    BLADES: "blades",
    ARTS: "art",
    SHADOW_STACK: "stacks",
    ESCALATING: "edge",
    SILENT: "silent",
    PREMED: "pre",
    VANISH_AURA: "vanish",
}
CLOCK_SPELLS = frozenset({DANCE, SECRET, BLADES, GOREMAW, VANISH, TRINKET})
BURST_OPENERS = frozenset({DANCE, BLADES, TRINKET})
OFF_GCD_SPELLS = frozenset({DANCE, BLADES, TRINKET, VANISH})
# Known Rogue spells that consume the 1.0s Global Cooldown (avoid treating off-GCD
# utilities like Kick/Shadowstep/Sprint/Cloak/Potion as triggering a 1.0s GCD).
KNOWN_GCD_UTILITIES = frozenset({1966, 185311, 408, 1833, 2094, 1943, 315496, 57934})
KNOWN_GCD_SPELLS = CORE_ACTIONS | KNOWN_GCD_UTILITIES

REQUIRED_TALENTS = {112642: 1, 112610: 1, 125619: 1, 137062: 1, 117712: 1}

STAGE5B_STREAMS_SPEC = {
    "casts": ("Casts", "sourceID", True),
    "damage": ("DamageDone", "sourceID", False),
    "buffs": ("Buffs", "targetID", False),
    "debuffs": ("Debuffs", "targetID", False),
    "resources": ("Resources", "targetID", True),
    "deaths": ("Deaths", "targetID", False),
    "combatant": ("CombatantInfo", "sourceID", False),
}


def resource_of_type(event: dict[str, Any], resource_type: int) -> dict[str, Any] | None:
    return next((item for item in event.get("classResources", ()) if item.get("type") == resource_type), None)


def pre_cast_energy_snapshot(event: dict[str, Any]) -> tuple[int | None, int | None]:
    """Read ONLY pre-action energy amount and cap (NEVER cost, NEVER combo points)."""
    if event.get("resourceActor") != 1:
        return None, None
    power = resource_of_type(event, 3)
    if not power:
        return None, None
    return power.get("amount"), power.get("max")


def posthoc_energy_snapshot_audit(event: dict[str, Any]) -> dict[str, bool]:
    """Post-hoc ONLY audit of whether WCL's cast energy snapshot is >= listed cost.

    Never called to construct CausalState; used solely to audit pre-action snapshot
    semantics (matching round3-findings.md's `energy_below_listed_cost` check).
    """
    if event.get("resourceActor") != 1:
        return {"present": False, "ge_cost": False, "below_cost": False}
    power = resource_of_type(event, 3)
    if not power or power.get("amount") is None:
        return {"present": False, "ge_cost": False, "below_cost": False}
    cost = power.get("cost")
    if cost is None:
        return {"present": True, "ge_cost": True, "below_cost": False}
    return {
        "present": True,
        "ge_cost": power["amount"] >= cost,
        "below_cost": power["amount"] < cost,
    }


class EventSeries:
    """Timestamp-indexed sorted event series supporting strictly causal slicing."""

    def __init__(self, events: list[dict[str, Any]]) -> None:
        self.events = events
        self.timestamps = [e["timestamp"] for e in events]

    def between(self, start: int, end: int) -> list[dict[str, Any]]:
        """Half-open interval [start, end) in WCL report milliseconds."""
        if end <= start:
            return []
        return self.events[bisect_left(self.timestamps, start) : bisect_left(self.timestamps, end)]

    def previous(self, timestamp: int, *, inclusive: bool = False) -> dict[str, Any] | None:
        search = bisect_right if inclusive else bisect_left
        idx = search(self.timestamps, timestamp) - 1
        return self.events[idx] if idx >= 0 else None


def _stream_windows(sample: dict[str, Any]) -> dict[str, tuple[str, str, bool, int, int]]:
    start = max(sample["fight_start"], sample["start"] - 60_000)
    return {
        alias: (
            kind,
            side,
            snapshot,
            sample["fight_start"] if alias == "combatant" else start,
            min(sample["end"], sample["fight_start"] + 15_000) if alias == "combatant" else sample["end"],
        )
        for alias, (kind, side, snapshot) in STAGE5B_STREAMS_SPEC.items()
    }


def read_raw_bundle(sample: dict[str, Any], raw_root: Path, probes_root: Path | None = None) -> tuple[dict[str, list[dict]], int, dict[str, str]]:
    """Read and validate raw paginated WCL responses with SHA-256 receipts and JSON Pointer refs."""
    directory = raw_root / f"{sample['code']}-{sample['fight']}-{sample['pull']}-{sample['actor']}"
    if not directory.is_dir():
        raise FileNotFoundError(f"Raw cache directory missing: {directory}")
    selected = _stream_windows(sample)
    revisions: set[int] = set()
    result: dict[str, list[dict]] = {alias: [] for alias in selected}
    cursor = {alias: spec[3] for alias, spec in selected.items()}
    receipts: dict[str, str] = {}
    for number, file_path in enumerate(sorted(directory.glob("page-*.json")), 1):
        if file_path.name != f"page-{number:02d}.json":
            raise ValueError(f"Missing page before {file_path}")
        body = file_path.read_bytes()
        receipts[paths.display(file_path)] = sha256(body).hexdigest()
        report = json.loads(body)["data"]["reportData"]["report"]
        if report["code"] != sample["code"]:
            raise ValueError(f"Unexpected report code in {file_path}")
        revisions.add(report["revision"])
        if set(report) - {"code", "revision"} != set(cursor):
            raise ValueError(f"Unexpected stream aliases in {file_path}")
        for alias in tuple(cursor):
            page = report[alias]
            stop = selected[alias][4]
            for index, event in enumerate(page["data"]):
                if event["fight"] != sample["fight"] or not (cursor[alias] <= event["timestamp"] <= stop):
                    raise ValueError(f"Out-of-bounds event at {file_path}/{alias}/{index}")
                ref = f"{paths.display(file_path)}#{collector.EVIDENCE_ROOT}/{alias}/data/{index}"
                result[alias].append({**event, "ref": ref})
            following = collector.next_event_cursor(page, cursor[alias], stop)
            if following is None:
                del cursor[alias]
            else:
                cursor[alias] = following
    if cursor or len(revisions) != 1:
        raise ValueError(f"Incomplete or inconsistent WCL bundle at {directory}")
    revision = revisions.pop()
    for series in result.values():
        series.sort(key=lambda event: event["timestamp"])

    if not result["combatant"] and probes_root is not None:
        probe = probes_root / f"{sample['code']}.json"
        if probe.is_file():
            body = probe.read_bytes()
            raw_probe = collector.read_report(probe)
            if raw_probe["revision"] == revision and raw_probe["code"] == sample["code"]:
                receipts[paths.display(probe)] = sha256(body).hexdigest()
                for index, event in enumerate(raw_probe.get("allSource", {}).get("data", [])):
                    if event.get("type") == "combatantinfo" and event.get("sourceID") == sample["actor"]:
                        ref = f"{paths.display(probe)}#{collector.EVIDENCE_ROOT}/allSource/data/{index}"
                        result["combatant"].append({**event, "ref": ref})

    return result, revision, receipts


def extract_talents(sample: dict[str, Any], streams: dict[str, list[dict]]) -> dict[str, Any] | None:
    candidates = [e for e in streams.get("combatant", []) if e.get("sourceID") == sample["actor"]]
    if len(candidates) != 1:
        return None
    event = candidates[0]
    entries = sorted([item["id"], item["rank"]] for item in event.get("talentTree", []))
    entry_map = dict(entries)
    matched_build = all(entry_map.get(tid) == rank for tid, rank in REQUIRED_TALENTS.items())
    return {
        "ref": event.get("ref"),
        "spec_id": event.get("specID"),
        "matched_build": matched_build,
        "required_entries": [[tid, entry_map.get(tid)] for tid in sorted(REQUIRED_TALENTS)],
        "trinkets": sorted(item["id"] for item in event.get("gear", [])[12:14]),
        "haste_rating": event.get("hasteMelee"),
    }


class CausalTimeline:
    """Indexed single-pull event streams exposing strictly causal pre-decision states."""

    def __init__(
        self,
        sample: dict[str, Any],
        streams: dict[str, list[dict[str, Any]]],
        receipts: dict[str, str] | None = None,
        *,
        revision: int | None = None,
    ) -> None:
        self.sample = sample
        self.actor: int = sample["actor"]
        self.boss: int = sample["boss"]
        self.start: int = sample["start"]
        self.end: int = sample["end"]
        self.receipts: dict[str, str] = dict(receipts or {})
        self.revision = revision if revision is not None else sample.get("revision")
        self.talents = extract_talents(sample, streams)
        self.casts_stream_complete: bool = isinstance(streams.get("casts"), list)
        self._combatant_events: list[dict[str, Any]] = sorted(
            [e for e in streams.get("combatant", []) if e.get("sourceID") == self.actor],
            key=lambda e: e["timestamp"],
        )

        # Build ref -> timestamp index across all streams for strict anti-leakage audits.
        self.event_timestamps: dict[str, int] = {}
        for series in streams.values():
            for event in series:
                ref = event.get("ref")
                if ref is not None:
                    self.event_timestamps[ref] = event["timestamp"]

        raw_casts = [
            e
            for e in streams.get("casts", [])
            if e.get("sourceID") == self.actor and e.get("type") == "cast" and not e.get("fake")
        ]
        raw_casts.sort(key=lambda e: e["timestamp"])
        self.casts: list[dict[str, Any]] = [{**e, "_order": idx} for idx, e in enumerate(raw_casts)]
        self.cast_series = EventSeries(self.casts)

        self.core_casts = EventSeries([c for c in self.casts if c["abilityGameID"] in CORE_ACTIONS])
        self.gcd_casts = EventSeries([c for c in self.casts if c["abilityGameID"] in KNOWN_GCD_SPELLS])
        self.off_gcd_casts = EventSeries([c for c in self.casts if c["abilityGameID"] in OFF_GCD_SPELLS])

        # Spenders with observed CP cost > 0 serve as causal CP ledger anchors.
        anchors = []
        for cast in self.casts:
            cp_res = resource_of_type(cast, 4)
            if cp_res is not None and cp_res.get("cost", 0) > 0:
                anchors.append(
                    {
                        "timestamp": cast["timestamp"],
                        "ref": cast["ref"],
                        "bank": cp_res["amount"] - cp_res["cost"],
                        "max_cp": cp_res["max"],
                    }
                )
        self.cp_anchors = EventSeries(anchors)

        self.cp_gains = EventSeries(
            sorted(
                [
                    e
                    for e in streams.get("resources", [])
                    if e.get("resourceChangeType") == 4
                    and e.get("sourceID") == self.actor
                    and e.get("targetID") == self.actor
                ],
                key=lambda e: e["timestamp"],
            )
        )

        energy_obs = []
        for cast in self.casts:
            amount, cap = pre_cast_energy_snapshot(cast)
            if amount is not None:
                energy_obs.append({"timestamp": cast["timestamp"], "ref": cast["ref"], "amount": amount, "max": cap})
        self.energy_series = EventSeries(energy_obs)

        self.buff_lists: dict[int, list[dict[str, Any]]] = defaultdict(list)
        for event in streams.get("buffs", []):
            if (
                event.get("sourceID") == self.actor
                and event.get("targetID") == self.actor
                and event.get("abilityGameID") in TRACKED_AURAS
            ):
                self.buff_lists[event["abilityGameID"]].append(event)
        for ability in self.buff_lists:
            self.buff_lists[ability].sort(key=lambda e: e["timestamp"])
        self.aura_series: dict[int, EventSeries] = {
            ability: EventSeries(self.buff_lists.get(ability, [])) for ability in TRACKED_AURAS
        }

        self.clock_series: dict[int, EventSeries] = {
            spell: EventSeries([c for c in self.casts if c["abilityGameID"] == spell]) for spell in CLOCK_SPELLS
        }

        self.damage = EventSeries(
            sorted(
                [e for e in streams.get("damage", []) if e.get("sourceID") == self.actor and e.get("amount", 0) > 0],
                key=lambda e: e["timestamp"],
            )
        )

    @classmethod
    def from_cache(
        cls,
        sample: dict[str, Any],
        raw_root: Path,
        probes_root: Path | None = None,
    ) -> "CausalTimeline":
        streams, revision, receipts = read_raw_bundle(sample, raw_root, probes_root=probes_root)
        return cls(sample, streams, receipts=receipts, revision=revision)

    def _aura_state(self, ability: int, timestamp: int, *, inclusive: bool = False) -> tuple[int | None, str | None]:
        """Return tri-state aura observation: `None` (unobserved), `0` (observed removed), `>=1` (active)."""
        series = self.aura_series[ability]
        latest = series.previous(timestamp, inclusive=inclusive)
        if latest is None:
            return None, None
        if latest["type"] == "removebuff":
            return 0, latest["ref"]
        if ability in STACK_AURAS and latest["type"] == "refreshbuff" and "stack" not in latest:
            upper = timestamp + 1 if inclusive else timestamp
            for prior in reversed(series.between(0, upper)):
                if prior["type"] != "refreshbuff" or "stack" in prior:
                    if prior["type"] == "removebuff":
                        return 0, prior["ref"]
                    return prior.get("stack", 1), prior["ref"]
        return latest.get("stack", 1), latest["ref"]

    def _prior_cast_in_series(
        self,
        series: EventSeries,
        timestamp: int,
        *,
        cast_order_limit: int | None = None,
        allow_same_ms: bool = False,
    ) -> dict[str, Any] | None:
        if not allow_same_ms or cast_order_limit is None:
            return series.previous(timestamp, inclusive=False)
        idx = bisect_right(series.timestamps, timestamp) - 1
        while idx >= 0:
            candidate = series.events[idx]
            if candidate["timestamp"] < timestamp or candidate["_order"] < cast_order_limit:
                return candidate
            idx -= 1
        return None

    def state_at(
        self,
        timestamp: int,
        *,
        mode: str = "cast_aligned",
        cast_order_limit: int | None = None,
        cast_pre_energy: int | None = None,
        cast_pre_energy_cap: int | None = None,
        include_current_cast_energy: bool = True,
        allow_same_ms_dance: bool = True,
        downtime_threshold_ms: int = 2500,
    ) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
        """Reconstruct strictly causal pre-decision state at `timestamp`.

        Returns `(state, state_refs, audit_meta)` where `state` has already passed
        `validate_causal_state(...)`.
        """
        if mode not in ("cast_aligned", "time_stepped"):
            raise ValueError(f"Unsupported replay mode: {mode!r}")

        allowed_same_ms_refs: set[str] = set()
        state_refs: dict[str, Any] = {
            "cp": [],
            "auras": {},
            "clocks": {},
            "targets": [],
            "energy": None,
            "prior": None,
            "combatant": None,
        }

        prior_combatants = [e for e in self._combatant_events if e["timestamp"] < timestamp]
        if len(prior_combatants) == 1:
            combatant_ev = prior_combatants[0]
            entry_map = {item["id"]: item["rank"] for item in combatant_ev.get("talentTree", [])}
            build_matched: bool | None = all(entry_map.get(tid) == rank for tid, rank in REQUIRED_TALENTS.items())
            state_refs["combatant"] = combatant_ev.get("ref")
        else:
            build_matched = None

        # 1. Combo points: strictly from prior spender anchor (< timestamp) + gains in (anchor, timestamp).
        cp_val: int | None = None
        cp_cap: int | None = None
        anchor = self.cp_anchors.previous(timestamp, inclusive=False)
        if anchor is not None:
            prev_t = anchor["timestamp"]
            gains = self.cp_gains.between(prev_t, timestamp)
            if (
                timestamp > prev_t
                and all(g["timestamp"] > prev_t for g in gains)
                and all(g.get("maxResourceAmount") == anchor["max_cp"] for g in gains)
            ):
                estimated = anchor["bank"] + sum(g["resourceChange"] - g["waste"] for g in gains)
                if 0 <= estimated <= anchor["max_cp"]:
                    cp_val = estimated
                    cp_cap = anchor["max_cp"]
                    state_refs["cp"] = [anchor["ref"], *(g["ref"] for g in gains)]

        # 2. Clocks: strictly prior casts (< timestamp), plus audited same-ms Dance in Mode A only.
        use_same_ms_dance = mode == "cast_aligned" and allow_same_ms_dance
        last_dance = self._prior_cast_in_series(
            self.clock_series[DANCE],
            timestamp,
            cast_order_limit=cast_order_limit,
            allow_same_ms=use_same_ms_dance,
        )
        same_ms_dance = (
            use_same_ms_dance
            and last_dance is not None
            and last_dance["timestamp"] == timestamp
        )
        if same_ms_dance:
            allowed_same_ms_refs.add(last_dance["ref"])

        clocks: dict[int, dict[str, Any] | None] = {
            DANCE: last_dance,
            SECRET: self.clock_series[SECRET].previous(timestamp, inclusive=False),
            BLADES: self.clock_series[BLADES].previous(timestamp, inclusive=False),
            GOREMAW: self.clock_series[GOREMAW].previous(timestamp, inclusive=False),
            VANISH: self.clock_series[VANISH].previous(timestamp, inclusive=False),
            TRINKET: self.clock_series[TRINKET].previous(timestamp, inclusive=False),
        }
        for spell, ev in clocks.items():
            if ev is not None:
                state_refs["clocks"][str(spell)] = ev["ref"]

        # 3. Auras: strictly `< timestamp`, preserving `None` for unobserved buffs.
        aura_values: dict[int, int | None] = {}
        for ability in TRACKED_AURAS:
            inclusive = ability == DANCE_AURA and same_ms_dance
            val, ref = self._aura_state(ability, timestamp, inclusive=inclusive)
            aura_values[ability] = val
            if ref is not None:
                state_refs["auras"][str(ability)] = ref
                if inclusive and self.event_timestamps.get(ref) == timestamp:
                    allowed_same_ms_refs.add(ref)

        # 4. Prior casts & GCD readiness (strictly before current decision).
        prior_core = self._prior_cast_in_series(
            self.core_casts,
            timestamp,
            cast_order_limit=cast_order_limit,
            allow_same_ms=(mode == "cast_aligned"),
        )
        if prior_core is not None and prior_core["timestamp"] == timestamp:
            allowed_same_ms_refs.add(prior_core["ref"])
        if prior_core is not None:
            state_refs["prior"] = prior_core["ref"]

        prior_refill_observed: int | None = None
        if prior_core is not None and prior_core["abilityGameID"] in FINISHERS:
            refill_end = min(prior_core["timestamp"] + 250, timestamp)
            refills = [
                g
                for g in self.cp_gains.between(prior_core["timestamp"], refill_end)
                if g.get("abilityGameID") == REFILL and g["resourceChange"] > g["waste"]
            ]
            prior_refill_observed = sum(g["resourceChange"] - g["waste"] for g in refills)

        last_any_cast = self._prior_cast_in_series(
            self.cast_series,
            timestamp,
            cast_order_limit=cast_order_limit,
            allow_same_ms=(mode == "cast_aligned"),
        )
        time_since_last_cast = (timestamp - last_any_cast["timestamp"]) if last_any_cast is not None else None

        last_gcd_cast = self._prior_cast_in_series(
            self.gcd_casts,
            timestamp,
            cast_order_limit=cast_order_limit,
            allow_same_ms=(mode == "cast_aligned"),
        )
        time_since_last_gcd = (timestamp - last_gcd_cast["timestamp"]) if last_gcd_cast is not None else None

        # Tri-state Vanish: True (active / fresh cast), False (observed removed), None (unobserved).
        last_vanish = clocks[VANISH]
        fresh_vanish = (
            last_vanish is not None
            and timestamp - last_vanish["timestamp"] <= 1300
            and (prior_core is None or prior_core["timestamp"] < last_vanish["timestamp"])
        )
        vanish_aura = aura_values[VANISH_AURA]
        if fresh_vanish or (vanish_aura is not None and vanish_aura > 0):
            vanish_state: bool | None = True
        elif vanish_aura == 0:
            vanish_state = False
        else:
            vanish_state = None

        # 5. Target context: strictly damage in [timestamp - 1500, timestamp).
        recent_hits = self.damage.between(timestamp - 1500, timestamp)
        targets = {(e["targetID"], e.get("targetInstance", 1)): e for e in recent_hits}
        if len(targets) >= 2:
            target_context = "multiple"
        elif targets and next(iter(targets))[0] == self.boss:
            target_context = "boss"
        else:
            target_context = "unknown"
        state_refs["targets"] = [ev["ref"] for ev in list(targets.values())[:2]]

        auto_hits = [e for e in recent_hits if e.get("abilityGameID") == 1]
        last_auto_target_is_boss = (auto_hits[-1]["targetID"] == self.boss) if auto_hits else None

        # 6. Energy: strictly prior observation always; pre-cast snapshot in Mode A only when enabled.
        last_energy = self.energy_series.previous(timestamp, inclusive=False)
        if last_energy is not None:
            state_refs["energy"] = last_energy["ref"]

        if mode == "time_stepped":
            mode_energy = None
            mode_energy_cap = None
            energy_source = "unavailable_in_time_stepped"
        elif not include_current_cast_energy:
            mode_energy = None
            mode_energy_cap = None
            energy_source = "excluded_by_strict_mode"
        elif cast_pre_energy is not None:
            mode_energy = cast_pre_energy
            mode_energy_cap = cast_pre_energy_cap
            energy_source = "cast_aligned_pre_action_snapshot"
        else:
            mode_energy = None
            mode_energy_cap = None
            energy_source = "missing_on_cast"

        # 7. Observability metadata (strictly computed from `< timestamp` evidence).
        recent_dmg_gap = self.damage.between(timestamp - downtime_threshold_ms, timestamp)
        downtime_unobservable = (
            (time_since_last_cast is None or time_since_last_cast >= downtime_threshold_ms)
            and len(recent_dmg_gap) == 0
            and timestamp > self.start + downtime_threshold_ms
        )
        blades_age = (timestamp - clocks[BLADES]["timestamp"]) if clocks[BLADES] is not None else None

        unobserved_auras = sorted(
            name
            for ability, name in AURA_FIELD_NAMES.items()
            if (vanish_state is None if ability == VANISH_AURA else aura_values[ability] is None)
        )
        if time_since_last_gcd is None:
            gcd_state = "unknown"
        elif time_since_last_gcd < 1000:
            gcd_state = "on_gcd"
        else:
            gcd_state = "inferred_ready"

        observability = {
            "cp_known": cp_val is not None,
            "target_known": target_context != "unknown",
            "target_attackability": "recent_hit_proxy" if target_context != "unknown" else "unknown",
            "gcd_state": gcd_state,
            "energy_exact": mode_energy is not None,
            "energy_source": energy_source,
            "unobserved_auras": unobserved_auras,
            "dance_charge_exact": False,
            "secret_cd_exact": False,
            "blades_cd_verifiable": blades_age is None or blades_age >= 90000,
            "downtime_unobservable": downtime_unobservable,
            "build_matched": build_matched,
            "prior_action_confirmed_none": bool(self.casts_stream_complete and prior_core is None),
        }

        state: dict[str, Any] = {
            "mode": mode,
            "timestamp": timestamp,
            "offset_ms": timestamp - self.start,
            "cp": cp_val,
            "cp_cap": cp_cap,
            "energy": mode_energy,
            "energy_cap": mode_energy_cap,
            "energy_source": energy_source,
            "last_observed_energy": last_energy["amount"] if last_energy is not None else None,
            "last_observed_energy_cap": last_energy["max"] if last_energy is not None else None,
            "last_energy_age_ms": (timestamp - last_energy["timestamp"]) if last_energy is not None else None,
            "dance": aura_values[DANCE_AURA],
            "blades": aura_values[BLADES],
            "art": aura_values[ARTS],
            "stacks": aura_values[SHADOW_STACK],
            "edge": aura_values[ESCALATING],
            "silent": aura_values[SILENT],
            "pre": aura_values[PREMED],
            "vanish": vanish_state,
            "dance_age_ms": (timestamp - clocks[DANCE]["timestamp"]) if clocks[DANCE] is not None else None,
            "secret_age_ms": (timestamp - clocks[SECRET]["timestamp"]) if clocks[SECRET] is not None else None,
            "blades_age_ms": blades_age,
            "gore_age_ms": (timestamp - clocks[GOREMAW]["timestamp"]) if clocks[GOREMAW] is not None else None,
            "vanish_age_ms": (timestamp - clocks[VANISH]["timestamp"]) if clocks[VANISH] is not None else None,
            "trinket_age_ms": (timestamp - clocks[TRINKET]["timestamp"]) if clocks[TRINKET] is not None else None,
            "target_context": target_context,
            "recent_target_count": len(targets),
            "last_auto_target_is_boss": last_auto_target_is_boss,
            "prior_action": prior_core["abilityGameID"] if prior_core is not None else None,
            "prior_was_finisher": (prior_core["abilityGameID"] in FINISHERS) if prior_core is not None else None,
            "prior_gap_ms": (timestamp - prior_core["timestamp"]) if prior_core is not None else None,
            "prior_refill_observed": prior_refill_observed,
            "time_since_last_cast_ms": time_since_last_cast,
            "time_since_last_gcd_cast_ms": time_since_last_gcd,
            "same_ms_dance_applied": same_ms_dance,
            "observability": observability,
        }

        validate_causal_state(
            state,
            timestamp,
            state_refs=state_refs,
            event_timestamps=self.event_timestamps,
            allow_same_ms_refs=allowed_same_ms_refs,
        )

        # Audit metadata (NEVER passed into `state` / policy!).
        same_ms_aura_ties = sorted(
            ability
            for ability in (ESCALATING, SHADOW_STACK, ARTS, SILENT, DANCE_AURA, BLADES, PREMED, VANISH_AURA)
            if self.aura_series[ability].between(timestamp, timestamp + 1)
        )
        same_ms_cp_gains = len(self.cp_gains.between(timestamp, timestamp + 1))
        same_ms_damage_events = len(self.damage.between(timestamp, timestamp + 1))
        same_ms_casts_total = len(self.cast_series.between(timestamp, timestamp + 1))
        same_ms_state_tie = bool(same_ms_aura_ties or same_ms_cp_gains or same_ms_dance)
        same_ms_cross_stream_ambiguous = bool(same_ms_state_tie or same_ms_damage_events)
        audit_meta = {
            "same_ms_aura_ties": same_ms_aura_ties,
            "same_ms_cp_gains": same_ms_cp_gains,
            "same_ms_damage_events": same_ms_damage_events,
            "same_ms_casts_total": same_ms_casts_total,
            "same_ms_state_tie": same_ms_state_tie,
            "same_ms_cross_stream_ambiguous": same_ms_cross_stream_ambiguous,
            "allowed_same_ms_refs": sorted(allowed_same_ms_refs),
        }
        return state, state_refs, audit_meta


def extract_posthoc_windows(timeline: CausalTimeline) -> dict[str, Any]:
    """Post-hoc ONLY: segment complete Dance & Shadow Blades windows for burst evaluation.

    This function looks across the entire pull and MUST NEVER be called to feed
    inputs into any policy decision.
    """
    audit = Counter()
    origin, end = timeline.start, timeline.end
    in_pull_core = [c for c in timeline.casts if origin <= c["timestamp"] <= end and c["abilityGameID"] in CORE_ACTIONS]
    in_pull_dances = [c for c in timeline.casts if origin <= c["timestamp"] <= end and c["abilityGameID"] == DANCE]
    launch_clock = EventSeries([c for c in timeline.casts if c["abilityGameID"] in (DANCE, BLADES, TRINKET, VANISH)])

    def complete_spans(ability: int) -> list[dict[str, Any]]:
        return [
            span
            for span in buff_intervals(timeline.buff_lists.get(ability, []))
            if span["start"] is not None and span["end"] is not None and origin <= span["start"] < span["end"] <= end
        ]

    dance_windows: list[dict[str, Any]] = []
    for span in complete_spans(DANCE_AURA):
        activations: list[tuple[dict, dict]] = []
        for event in span["events"]:
            if event["type"] not in ("applybuff", "refreshbuff"):
                continue
            matching = [c for c in in_pull_dances if abs(c["timestamp"] - event["timestamp"]) <= 120]
            if len(matching) == 1 and all(c["ref"] != matching[0]["ref"] for _, c in activations):
                activations.append((event, matching[0]))
            elif event["type"] == "refreshbuff":
                audit["dance_refresh_without_unique_cast"] += 1
        if not activations or activations[0][0]["timestamp"] != span["start"]:
            audit["dance_without_unique_cast"] += 1
            continue
        audit["dance_refresh_split"] += len(activations) - 1
        for idx, (begin, dance_cast) in enumerate(activations):
            reactivated = idx + 1 < len(activations)
            stop_event, next_dance = activations[idx + 1] if reactivated else (span["events"][-1], None)
            w_start, w_stop = begin["timestamp"], stop_event["timestamp"]
            within = []
            for cast in in_pull_core:
                t = cast["timestamp"]
                begins_in = t > w_start or (t == w_start and cast["_order"] > dance_cast["_order"])
                ends_in = t < w_stop or (
                    t == w_stop and next_dance is not None and cast["_order"] < next_dance["_order"]
                )
                if begins_in and ends_in:
                    within.append(cast)
            dance_windows.append(
                {
                    "start_ms": w_start,
                    "end_ms": w_stop,
                    "start_offset_ms": w_start - origin,
                    "end_offset_ms": w_stop - origin,
                    "refs": [begin["ref"], stop_event["ref"]],
                    "refreshed": reactivated,
                    "entry_cast": dance_cast,
                    "entry_ref": dance_cast["ref"],
                    "core_casts": within,
                    "kind": "solo",
                }
            )

    major_windows: list[dict[str, Any]] = []
    for span in complete_spans(BLADES):
        w_start, w_stop = span["start"], span["end"]
        overlap = [d for d in dance_windows if d["start_ms"] < w_stop and d["end_ms"] > w_start]
        aligned = [d for d in overlap if d["start_ms"] >= w_start - 500]
        for idx, d in enumerate(aligned, 1):
            d["kind"] = f"major-{idx}"
        for d in overlap:
            if d not in aligned:
                d["kind"] = "major-partial"
        bridges = []
        for first, second in pairwise(aligned):
            bridges.append([c for c in in_pull_core if first["end_ms"] <= c["timestamp"] < second["start_ms"]])
        launch = [
            {"spell": e["abilityGameID"], "timestamp": e["timestamp"], "offset_ms": e["timestamp"] - origin, "ref": e["ref"]}
            for e in launch_clock.between(w_start - 3000, w_start + 3001)
        ]
        major_windows.append(
            {
                "start_ms": w_start,
                "end_ms": w_stop,
                "start_offset_ms": w_start - origin,
                "end_offset_ms": w_stop - origin,
                "refs": [span["events"][0]["ref"], span["events"][-1]["ref"]],
                "dances": [d["entry_ref"] for d in aligned],
                "partial": [d["entry_ref"] for d in overlap if d not in aligned],
                "between": bridges,
                "launch": launch,
            }
        )

    return {"dances": dance_windows, "major": major_windows, "audit": dict(audit)}
