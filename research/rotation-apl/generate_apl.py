#!/usr/bin/env python3
"""Generate auditable SimulationCraft APL profiles from Phase 4 frozen Policy v1.0.0.

Pure Python 3.10+ standard library. Reads the frozen Phase 4 policy artifact
(``research/rotation-policy/policy.json``) without modifying it, verifies the
Gate 1 SHA-256 freeze digest and ``MECH-010`` talent/CP build guard against
Phase 6's ``didada_base.simc``, and emits:

  1. Standard strategy ``.simc`` files under ``research/rotation-apl/apls/``:
     - ``community_baseline.simc`` (SimC built-in default APL control)
     - ``research_minimal_fallback.simc`` (Phase 4 15 empirical GCD rules +
       derived burst launch hypotheses CD-010/020/030/035 + minimal fallback)
     - ``research_empirical_only_minimal.simc`` (intermediate control: strictly
       Phase 4 default-enabled 15 empirical GCD rules with NO launch hypotheses
       + minimal fallback)
     - ``research_community_fallback.simc`` (Phase 4 15 empirical GCD rules +
       derived burst launch hypotheses + 100% intact SimC community APL fallback)
     - ``research_empirical_community_fallback.simc`` (intermediate control:
       strictly Phase 4 default-enabled 15 empirical GCD rules + 100% intact
       SimC community APL fallback handling cooldown launches & uncovered states)
  2. Machine-readable provenance and rule mapping table (``mapping.json``)
     strictly isolating the 6 provenance categories:
     ``empirical_log``, ``known_mechanic``, ``realtime_semantic_refinement``,
     ``derived_launch_policy``, ``minimal_fallback``, ``community_fallback``.
  3. Full CLI and Python API ablation toggles for Phase 8 experiments.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass, field
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Any

_BOOTSTRAP_ROOT = Path(__file__).resolve().parents[2]
if str(_BOOTSTRAP_ROOT) not in sys.path:
    sys.path.insert(0, str(_BOOTSTRAP_ROOT))

from battle_analysis import paths  # noqa: E402


PHASE4_DIR = paths.REPO_ROOT / "research" / "rotation-policy"
PHASE6_DIR = paths.REPO_ROOT / "research" / "simc-feasibility"
PHASE7_DIR = paths.REPO_ROOT / "research" / "rotation-apl"
APLS_DIR = PHASE7_DIR / "apls"

FROZEN_POLICY_PATH = PHASE4_DIR / "policy.json"
FROZEN_POLICY_SHA256 = "4f34c60a5e35208be3360fb9242fa7bd69d8da7f9d53e08f74602b7e58d2ffab"
FROZEN_POLICY_VERSION = "1.0.0"

DIDADA_BASE_PROFILE = PHASE6_DIR / "profiles" / "didada_base.simc"

SIMC_LOCKED_COMMIT = "98b7c5e0d0598af4299c36b9dca1d89b25095914"
SIMC_LOCKED_VERSION = "SimulationCraft 1210-01 for World of Warcraft 12.1.7.71319 Live"

# Verbatim executable lines from SimC midnight@98b7c5e ActionPriorityLists/default/rogue_subtlety.simc
# Zero lines removed or simplified; only sublist names are prefixed with `z_comm_` when mounted as fallback
# so that community sublists sort alphabetically AFTER `p1_`/`p2_` research sublists in SimC's
# sorted_action_priority_lists() (engine/player/player.cpp:532-556).
COMMUNITY_PRECOMBAT_LINES: tuple[str, ...] = (
    "apply_poison",
    "snapshot_stats",
    "variable,name=priority_rotation,value=priority_rotation",
    "variable,name=trinket_sync_slot,value=1,if=trinket.1.has_use_buff&(!trinket.2.has_use_buff|trinket.1.cooldown.duration>=trinket.2.cooldown.duration)",
    "variable,name=trinket_sync_slot,value=2,if=trinket.2.has_use_buff&(!trinket.1.has_use_buff|trinket.2.cooldown.duration>trinket.1.cooldown.duration)",
    "stealth",
)

COMMUNITY_DEFAULT_VAR_LINES: tuple[str, ...] = (
    "variable,name=stealth,value=buff.shadow_dance.up|buff.stealth.up|buff.vanish.up",
    "variable,name=targets,value=spell_targets.shuriken_storm",
    "variable,name=racial_sync,value=(buff.shadow_blades.up&buff.shadow_dance.up)|fight_remains<20",
    "variable,name=dance_condition,value=!variable.stealth&energy>=30&buff.slice_and_dice.up&(combo_points<=2&talent.deathstalkers_mark|combo_points>=6)",
    "variable,name=build_at_max_for_apex,value=talent.ancient_arts_3&!buff.ancient_arts.up&buff.shadow_techniques.stack>=5",
)

COMMUNITY_SUBLISTS: dict[str, tuple[str, ...]] = {
    "z_comm_entry": (
        "call_action_list,name=z_comm_race",
        "call_action_list,name=z_comm_item",
        "call_action_list,name=z_comm_cds",
        "shuriken_storm,if=variable.build_at_max_for_apex&variable.targets>=3&(buff.supercharge_1.up|cooldown.secret_technique.ready)",
        "gloomblade,if=variable.build_at_max_for_apex&variable.targets<=2&(buff.darkest_night.up|(talent.unseen_blade&buff.supercharge_1.up)|cooldown.secret_technique.ready)&buff.lingering_shadow.stack>=35",
        "shadowstrike,if=variable.build_at_max_for_apex&variable.targets<=2&(buff.darkest_night.up|(talent.unseen_blade&buff.supercharge_1.up)|cooldown.secret_technique.ready)",
        "call_action_list,name=z_comm_finish,if=combo_points>=cp_max_spend-!buff.darkest_night.up",
        "call_action_list,name=z_comm_build,if=variable.stealth|energy>60",
        "call_action_list,name=z_comm_fill,if=!variable.stealth",
    ),
    "z_comm_build": (
        "shuriken_storm,if=buff.shadow_dance.up&buff.premeditation.up&(debuff.deathstalkers_mark.up|buff.darkest_night.up|!talent.deathstalkers_mark)",
        "shadowstrike,if=!debuff.deathstalkers_mark.up&talent.deathstalkers_mark&!buff.darkest_night.up|variable.targets<=2-set_bonus.midnight_season_2_2pc|variable.priority_rotation",
        "shuriken_storm,if=variable.targets>1",
        "gloomblade,if=variable.targets<2&!variable.stealth",
        "backstab,if=variable.targets<2&!variable.stealth",
    ),
    "z_comm_cds": (
        "goremaws_bite,if=buff.shadow_dance.up&!buff.ancient_arts.up|fight_remains<=14",
        "shadow_blades,if=variable.dance_condition&cooldown.shadow_dance.charges_fractional>=1+0.8*talent.deathstalkers_mark&(buff.ancient_arts.up|!talent.unseen_blade)|(fight_remains<=20|target.time_to_die.remains<=20)",
        "shadow_dance,if=variable.dance_condition&talent.deathstalkers_mark&(variable.targets<=3&(buff.darkest_night.up|cooldown.secret_technique.ready&debuff.deathstalkers_mark.stack<=1)|variable.targets>3&debuff.deathstalkers_mark.stack>=2)&(cooldown.shadow_blades.remains>=35-cooldown.secret_technique.duration)|(fight_remains<=10|target.time_to_die-remains<=9)",
        "shadow_dance,if=variable.dance_condition&talent.unseen_blade&(cooldown.secret_technique.ready&(cooldown.shadow_blades.remains>=25-cooldown.secret_technique.duration))|(fight_remains<=10|target.time_to_die-remains<=9)",
        "shadow_dance,if=buff.shadow_blades.up&(talent.unseen_blade|variable.targets>=3)",
        "vanish,if=!variable.stealth&energy>=50&!buff.subterfuge.up&combo_points<=2",
        "shadowmeld,if=energy>=50&!variable.stealth&combo_points.deficit>=2",
    ),
    "z_comm_fill": (
        "arcane_torrent,if=energy.deficit>=15+energy.regen",
        "arcane_pulse",
        "lights_judgment",
        "bag_of_tricks",
    ),
    "z_comm_finish": (
        "eviscerate,if=buff.darkest_night.up|!buff.slice_and_dice.up",
        "secret_technique,if=buff.shadow_dance.up",
        "secret_technique,if=talent.unseen_blade&cooldown.secret_technique.duration<18&!cooldown.shadow_dance.ready",
        "coup_de_grace,if=cooldown.secret_technique.remains>=3|buff.shadow_dance.up",
        "black_powder,if=talent.unseen_blade&variable.targets>=(3-talent.potent_powder)&(cooldown.secret_technique.remains>=3|buff.shadow_dance.up|buff.shadow_blades.up)",
        "black_powder,if=talent.deathstalkers_mark&variable.targets>=2",
        "eviscerate,if=cooldown.secret_technique.remains>=3&talent.unseen_blade|buff.shadow_dance.up|buff.shadow_blades.up|debuff.deathstalkers_mark.stack>1|debuff.deathstalkers_mark.stack=1&buff.shadow_techniques.stack>=5",
    ),
    "z_comm_item": (
        "potion,if=buff.shadow_blades.up|fight_remains<30",
        "use_item,name=algethar_puzzle_box,if=cooldown.shadow_blades.ready&cooldown.secret_technique.remains<=2&combo_points>=6",
        "use_items,slots=trinket1,if=(variable.trinket_sync_slot=1&(buff.shadow_blades.up|fight_remains<=20)|(variable.trinket_sync_slot=2&(!trinket.2.cooldown.ready&cooldown.shadow_blades.remains>20))|!variable.trinket_sync_slot)",
        "use_items,slots=trinket2,if=(variable.trinket_sync_slot=2&(buff.shadow_blades.up|fight_remains<=20)|(variable.trinket_sync_slot=1&(!trinket.1.cooldown.ready&cooldown.shadow_blades.remains>20))|!variable.trinket_sync_slot)",
    ),
    "z_comm_race": (
        "blood_fury,if=variable.racial_sync",
        "berserking,if=variable.racial_sync",
        "fireblood,if=variable.racial_sync",
        "ancestral_call,if=buff.shadow_blades.up",
        "invoke_external_buff,name=power_infusion,if=variable.racial_sync",
    ),
}

# Total executable lines in upstream rogue_subtlety.simc:
# 6 precombat + 5 vars + 1 stealth + 9 entry + 5 build + 7 cds + 4 fill + 7 finish + 4 item + 5 race = 53
UPSTREAM_COMMUNITY_EXECUTABLE_LINES = 53

VALID_PROVENANCE_CATEGORIES = (
    "empirical_log",
    "known_mechanic",
    "realtime_semantic_refinement",
    "derived_launch_policy",
    "minimal_fallback",
    "community_fallback",
)

# Common SimC predicate fragments
EXPR_NON_DANCE_STEALTH = "(buff.vanish.up|buff.stealth.up|buff.shadowmeld.up)"
EXPR_NOT_NON_DANCE_STEALTH = "(!buff.vanish.up&!buff.stealth.up&!buff.shadowmeld.up)"
EXPR_PRIOR_SECRET_1600 = (
    "prev_gcd.1.secret_technique"
    "&(time-action.secret_technique.last_used)>0"
    "&(time-action.secret_technique.last_used)<=1.6"
)
def _make_prior_finisher_1600_expr(available_actions: set[str]) -> str:
    """Build Phase 4 GCD-062 prior_action in finishers & 0 < gap <= 1.6s expression.

    SimC only resolves ``action.<name>.last_used`` for actions instantiated in the profile's
    APL; finishers absent from the APL can never have been cast so their disjunct is false.
    """
    terms = []
    for fin in ("eviscerate", "secret_technique", "black_powder", "coup_de_grace"):
        if fin in available_actions:
            terms.append(
                f"(prev_gcd.1.{fin}&(time-action.{fin}.last_used)>0&(time-action.{fin}.last_used)<=1.6)"
            )
    if not terms:
        return "0"
    return "(" + "|".join(terms) + ")"
EXPR_SECRET_PROXY_NOT_READY = (
    "(time-action.secret_technique.last_used)<25"
    "&(buff.shadow_dance.elapsed>2.7|(time-action.secret_technique.last_used)<16)"
)
EXPR_IN_MAJOR_BRIDGE = (
    "buff.shadow_blades.elapsed>0.5"
    "&(time-action.shadow_dance.last_used)>=(buff.shadow_blades.elapsed-0.5)"
    "&(time-action.shadow_dance.last_used)<=(buff.shadow_blades.elapsed+0.5)"
)


@dataclass(frozen=True)
class AplLineSpec:
    """Single emitted APL line with complete provenance metadata."""

    action_list: str
    expr: str
    action: str
    rule_id: str | None
    provenance: str  # One of VALID_PROVENANCE_CATEGORIES
    sub_provenance: list[str] = field(default_factory=list)
    scope: str = "core_gcd"  # "precombat" | "dispatch" | "cooldown_launch" | "core_gcd" | "fallback"
    mapping_fidelity: str = "exact"  # "exact" | "semantic_refinement" | "semantic_refinement_hypothesis" | "candidate_resolution" | "approximation" | "fallback" | "verbatim_community"
    candidate_resolution: str | None = None
    comment: str = ""
    condition: str | None = None
    coverage_condition: str | None = None  # Predicate included in variable.research_gcd_covered


@dataclass(frozen=True)
class AplConfig:
    """Configuration and Phase 8 ablation toggles for APL generation."""

    strategy_name: str
    fallback_mode: str = "minimal"  # "community_baseline" | "minimal" | "community"
    launch_mode: str = "derived_all"  # "derived_all" | "derived_prepared_only" | "derived_with_hyp040" | "none"
    full_cp_prep: str = "on"  # "on" | "after_secret_only" | "off" | "always_prep"
    secret_priority: str = "default"  # "default" | "below_coup" | "early_only" | "off"
    double_dance: str = "derived"  # "derived" | "off" | "wait_full_cp"
    gcd060: str = "on"  # "on" | "off"
    realtime_secret_ready: bool = True
    realtime_gcd030_remains: bool = True
    gcd030_candidate: str = "st_shadowstrike_aoe_storm"  # "st_shadowstrike_aoe_storm" | "shadowstrike" | "shuriken_storm" | "silent_storm_shuriken"
    gcd035_candidate: str = "st_shadowstrike_aoe_storm"
    gcd045_candidate: str = "eviscerate"  # "eviscerate" | "black_powder"
    hyp010_action: str = "shuriken_toss"  # "shuriken_toss" | "shiv"
    hyp030_action: str = "backstab"  # "backstab" | "goremaws_bite"
    guard_fallback: bool = True
    community_offgcd_fallback: str = "auto"  # "auto" | "uncovered_only" | "always"
    enable_rules: tuple[str, ...] = ()
    disable_rules: tuple[str, ...] = ()
    # SimC execution header defaults (Phase 6 locked benchmark protocol)
    fixed_time: bool = True
    max_time: int = 240
    target_health: int | None = None
    desired_targets: int = 1
    iterations: int = 201
    seed: int = 20261206
    separate_stats_by_actions: int = 1


PRESET_CONFIGS: dict[str, AplConfig] = {
    "community_baseline": AplConfig(
        strategy_name="community_baseline",
        fallback_mode="community_baseline",
        launch_mode="none",
        separate_stats_by_actions=1,
    ),
    "research_minimal_fallback": AplConfig(
        strategy_name="research_minimal_fallback",
        fallback_mode="minimal",
        launch_mode="derived_all",
        separate_stats_by_actions=1,
    ),
    "research_empirical_only_minimal": AplConfig(
        strategy_name="research_empirical_only_minimal",
        fallback_mode="minimal",
        launch_mode="none",
        separate_stats_by_actions=1,
    ),
    "research_community_fallback": AplConfig(
        strategy_name="research_community_fallback",
        fallback_mode="community",
        launch_mode="derived_all",
        community_offgcd_fallback="uncovered_only",
        separate_stats_by_actions=1,
    ),
    "research_empirical_community_fallback": AplConfig(
        strategy_name="research_empirical_community_fallback",
        fallback_mode="community",
        launch_mode="none",
        community_offgcd_fallback="always",
        separate_stats_by_actions=1,
    ),
}


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_and_verify_frozen_policy(policy_path: Path = FROZEN_POLICY_PATH) -> tuple[dict[str, Any], str]:
    """Load Phase 4 policy.json and assert Gate 1 freeze integrity."""
    digest = sha256_file(policy_path)
    policy = json.loads(policy_path.read_text(encoding="utf-8"))
    if policy.get("policy_version") != FROZEN_POLICY_VERSION or policy.get("freeze_status") != "frozen":
        raise ValueError(
            f"Expected frozen policy v{FROZEN_POLICY_VERSION}, got "
            f"version={policy.get('policy_version')!r}, freeze_status={policy.get('freeze_status')!r}"
        )
    if policy_path.resolve() == FROZEN_POLICY_PATH.resolve() and digest != FROZEN_POLICY_SHA256:
        raise ValueError(
            f"Frozen policy.json SHA-256 mismatch: expected {FROZEN_POLICY_SHA256}, got {digest}"
        )
    return policy, digest


def verify_mech010_build_guard(policy: dict[str, Any], base_profile_path: Path = DIDADA_BASE_PROFILE) -> dict[str, Any]:
    """Verify MECH-010-BUILD-SCOPE-GUARD against the SimC base profile's talent strings."""
    text = base_profile_path.read_text(encoding="utf-8")
    present: dict[int, int] = {}
    for line in text.splitlines():
        m = re.match(r"^(class_talents|spec_talents|hero_talents)=(.+)$", line.strip())
        if not m:
            continue
        for token in m.group(2).split("/"):
            if ":" in token:
                eid_s, rank_s = token.split(":", 1)
                present[int(eid_s)] = int(rank_s)

    checks = []
    all_ok = True
    for req in policy["required_talents"]:
        eid = int(req["entry_id"])
        req_rank = int(req["rank"])
        got_rank = present.get(eid, 0)
        ok = got_rank >= req_rank
        all_ok = all_ok and ok
        checks.append({
            "entry_id": eid,
            "spell_id": req["spell_id"],
            "name_zh": req["name_zh"],
            "required_rank": req_rank,
            "observed_rank": got_rank,
            "matched": ok,
        })

    if not all_ok:
        missing = [c for c in checks if not c["matched"]]
        raise ValueError(f"MECH-010-BUILD-SCOPE-GUARD failed on {base_profile_path}: missing {missing}")

    return {
        "rule_id": "MECH-010-BUILD-SCOPE-GUARD",
        "base_profile": paths.display(base_profile_path),
        "all_required_talents_matched": all_ok,
        "expected_cp_cap": 7,
        "talent_checks": checks,
    }


def _resolve_active_rules(policy: dict[str, Any], cfg: AplConfig) -> tuple[set[str], dict[str, dict[str, Any]]]:
    """Compute the exact active Phase 4 rule_ids under AplConfig toggles."""
    rule_by_id = {r["rule_id"]: r for r in policy["rules"]}
    active: set[str] = {
        r["rule_id"]
        for r in policy["rules"]
        if r.get("enabled_by_default", True) and r["rule_kind"] == "decision"
    }

    # 1. Burst launch mode (Phase 4 default has NONE enabled)
    if cfg.launch_mode == "derived_all":
        active.update({
            "CD-010-MAJOR-BURST-SYNC-LAUNCH",
            "CD-020-MAJOR-SECOND-DANCE-BRIDGE",
            "CD-030-SOLO-DANCE-SECRET-PREPARED",
            "CD-035-SOLO-DANCE-SECRET-LOW-CP-PREMED",
        })
    elif cfg.launch_mode == "derived_prepared_only":
        active.update({
            "CD-010-MAJOR-BURST-SYNC-LAUNCH",
            "CD-020-MAJOR-SECOND-DANCE-BRIDGE",
            "CD-030-SOLO-DANCE-SECRET-PREPARED",
        })
    elif cfg.launch_mode == "derived_with_hyp040":
        active.update({
            "CD-010-MAJOR-BURST-SYNC-LAUNCH",
            "CD-020-MAJOR-SECOND-DANCE-BRIDGE",
            "CD-030-SOLO-DANCE-SECRET-PREPARED",
            "CD-035-SOLO-DANCE-SECRET-LOW-CP-PREMED",
            "HYP-040-SOLO-DANCE-NO-SECRET-CHARGE-CAP",
        })
    elif cfg.launch_mode == "none":
        pass
    else:
        raise ValueError(f"Unsupported launch_mode: {cfg.launch_mode!r}")

    # 2. Thematic ablation toggles
    if cfg.double_dance == "off":
        active.discard("CD-020-MAJOR-SECOND-DANCE-BRIDGE")

    if cfg.full_cp_prep == "after_secret_only":
        active.discard("GCD-035-DANCE-FULL-CP-PREP-EARLY")
    elif cfg.full_cp_prep == "off":
        active.discard("GCD-030-DANCE-FULL-CP-PREP-AFTER-SECRET")
        active.discard("GCD-035-DANCE-FULL-CP-PREP-EARLY")

    if cfg.secret_priority == "early_only":
        active.discard("GCD-015-ANY-DANCE-SECRET-READY")
    elif cfg.secret_priority == "off":
        active.discard("GCD-010-EARLY-DANCE-SECRET")
        active.discard("GCD-015-ANY-DANCE-SECRET-READY")

    if cfg.gcd060 == "off":
        active.discard("GCD-060-ORDINARY-FULL-CP-PRIME-EDGE4")

    # 3. Explicit per-rule overrides
    unknown = (set(cfg.enable_rules) | set(cfg.disable_rules)) - set(rule_by_id)
    if unknown:
        raise ValueError(f"Unknown Phase 4 rule_id(s): {sorted(unknown)}")
    overlap = set(cfg.enable_rules) & set(cfg.disable_rules)
    if overlap:
        raise ValueError(f"Rule_id(s) both enabled and disabled: {sorted(overlap)}")

    active.update(cfg.enable_rules)
    active.difference_update(cfg.disable_rules)
    return active, rule_by_id


def _expand_candidate_builder_lines(
    *,
    action_list: str,
    rule_id: str,
    base_cond: str,
    candidate_mode: str,
    mapping_fidelity: str,
    sub_provenance: list[str],
    comment_prefix: str,
) -> list[AplLineSpec]:
    """Expand a frozen Phase 4 builder candidate_set [shadowstrike, shuriken_storm] into SimC line(s)."""
    lines: list[AplLineSpec] = []
    if candidate_mode == "st_shadowstrike_aoe_storm":
        c_st = f"{base_cond}&active_enemies=1"
        c_mt = f"{base_cond}&active_enemies>=2"
        lines.append(
            AplLineSpec(
                action_list=action_list,
                expr=f"shadowstrike,if={c_st}",
                action="shadowstrike",
                rule_id=rule_id,
                provenance="empirical_log",
                sub_provenance=list(sub_provenance) + ["candidate_resolution:st->shadowstrike"],
                scope="core_gcd",
                mapping_fidelity=mapping_fidelity,
                candidate_resolution="ST(active_enemies=1)->shadowstrike (Phase 7 resolution of frozen [shadowstrike, shuriken_storm] candidate_set; not an empirically ranked Phase 4 claim)",
                comment=f"[{rule_id}][empirical_log + candidate_resolution:ST->shadowstrike] {comment_prefix}",
                condition=c_st,
                coverage_condition=c_st,
            )
        )
        lines.append(
            AplLineSpec(
                action_list=action_list,
                expr=f"shuriken_storm,if={c_mt}",
                action="shuriken_storm",
                rule_id=rule_id,
                provenance="empirical_log",
                sub_provenance=list(sub_provenance) + ["candidate_resolution:mt->shuriken_storm"],
                scope="core_gcd",
                mapping_fidelity=mapping_fidelity,
                candidate_resolution="MT(active_enemies>=2)->shuriken_storm (Phase 7 resolution of frozen [shadowstrike, shuriken_storm] candidate_set)",
                comment=f"[{rule_id}][empirical_log + candidate_resolution:MT->shuriken_storm] {comment_prefix}",
                condition=c_mt,
                coverage_condition=c_mt,
            )
        )
    elif candidate_mode == "shadowstrike":
        lines.append(
            AplLineSpec(
                action_list=action_list,
                expr=f"shadowstrike,if={base_cond}",
                action="shadowstrike",
                rule_id=rule_id,
                provenance="empirical_log",
                sub_provenance=list(sub_provenance) + ["candidate_resolution:always->shadowstrike"],
                scope="core_gcd",
                mapping_fidelity=mapping_fidelity,
                candidate_resolution="Always shadowstrike (Phase 8 ablation resolution)",
                comment=f"[{rule_id}][empirical_log + candidate_resolution:always->shadowstrike] {comment_prefix}",
                condition=base_cond,
                coverage_condition=base_cond,
            )
        )
    elif candidate_mode == "shuriken_storm":
        lines.append(
            AplLineSpec(
                action_list=action_list,
                expr=f"shuriken_storm,if={base_cond}",
                action="shuriken_storm",
                rule_id=rule_id,
                provenance="empirical_log",
                sub_provenance=list(sub_provenance) + ["candidate_resolution:always->shuriken_storm"],
                scope="core_gcd",
                mapping_fidelity=mapping_fidelity,
                candidate_resolution="Always shuriken_storm (Phase 8 ablation resolution)",
                comment=f"[{rule_id}][empirical_log + candidate_resolution:always->shuriken_storm] {comment_prefix}",
                condition=base_cond,
                coverage_condition=base_cond,
            )
        )
    elif candidate_mode == "silent_storm_shuriken":
        c_ss = f"{base_cond}&(active_enemies>=2|buff.silent_storm.up)"
        c_other = f"{base_cond}&active_enemies=1&!buff.silent_storm.up"
        lines.append(
            AplLineSpec(
                action_list=action_list,
                expr=f"shuriken_storm,if={c_ss}",
                action="shuriken_storm",
                rule_id=rule_id,
                provenance="empirical_log",
                sub_provenance=list(sub_provenance) + ["candidate_resolution:silent_storm_or_mt->shuriken_storm"],
                scope="core_gcd",
                mapping_fidelity=mapping_fidelity,
                candidate_resolution="MT or Silent Storm active -> shuriken_storm (Phase 8 ablation resolution)",
                comment=f"[{rule_id}][empirical_log + candidate_resolution:silent_storm->shuriken_storm] {comment_prefix}",
                condition=c_ss,
                coverage_condition=c_ss,
            )
        )
        lines.append(
            AplLineSpec(
                action_list=action_list,
                expr=f"shadowstrike,if={c_other}",
                action="shadowstrike",
                rule_id=rule_id,
                provenance="empirical_log",
                sub_provenance=list(sub_provenance) + ["candidate_resolution:st_no_silent_storm->shadowstrike"],
                scope="core_gcd",
                mapping_fidelity=mapping_fidelity,
                candidate_resolution="ST without Silent Storm -> shadowstrike (Phase 8 ablation resolution)",
                comment=f"[{rule_id}][empirical_log + candidate_resolution:st_no_ss->shadowstrike] {comment_prefix}",
                condition=c_other,
                coverage_condition=c_other,
            )
        )
    else:
        raise ValueError(f"Unsupported builder candidate_mode: {candidate_mode!r}")
    return lines


def build_apl_lines(policy: dict[str, Any], cfg: AplConfig) -> tuple[list[AplLineSpec], set[str]]:
    """Build all APL lines in canonical SimC sublist structure with complete provenance tags."""
    if cfg.fallback_mode == "community_baseline":
        return [], set()

    active, _ = _resolve_active_rules(policy, cfg)
    lines: list[AplLineSpec] = []

    # ------------------------------------------------------------------
    # 1. Precombat (known_mechanic or verbatim community precombat)
    # ------------------------------------------------------------------
    if cfg.fallback_mode == "community":
        for idx, expr in enumerate(COMMUNITY_PRECOMBAT_LINES):
            act = expr.split(",", 1)[0]
            prov = "known_mechanic" if act in ("apply_poison", "snapshot_stats", "stealth") else "community_fallback"
            lines.append(
                AplLineSpec(
                    action_list="precombat",
                    expr=expr,
                    action=act,
                    rule_id=None,
                    provenance=prov,
                    sub_provenance=["precombat_init"],
                    scope="precombat",
                    mapping_fidelity="verbatim_community" if prov == "community_fallback" else "exact",
                    comment=f"[precombat][{prov}]",
                )
            )
    else:
        for act in ("apply_poison", "snapshot_stats", "stealth"):
            lines.append(
                AplLineSpec(
                    action_list="precombat",
                    expr=act,
                    action=act,
                    rule_id=None,
                    provenance="known_mechanic",
                    sub_provenance=["precombat_init"],
                    scope="precombat",
                    mapping_fidelity="exact",
                    comment="[precombat][known_mechanic] baseline combat prep",
                )
            )

    # ------------------------------------------------------------------
    # 2. p1_launch_hyp (derived_launch_policy / unverified_hypothesis)
    # ------------------------------------------------------------------
    launch_lines: list[AplLineSpec] = []
    if "CD-010-MAJOR-BURST-SYNC-LAUNCH" in active:
        c_blades = (
            "!buff.shadow_blades.up&!buff.shadow_dance.up"
            "&cooldown.shadow_blades.ready&trinket.1.cooldown.ready"
            "&cooldown.secret_technique.ready&cooldown.shadow_dance.charges>=1"
            "&combo_points=cp_max_spend&buff.ancient_arts.up"
        )
        c_trinket = "buff.shadow_blades.up&buff.shadow_blades.elapsed<=0.12"
        c_dance1 = (
            "buff.shadow_blades.up&buff.shadow_blades.elapsed<=0.12"
            "&!buff.shadow_dance.up&cooldown.shadow_dance.charges>=1"
            "&combo_points=cp_max_spend&buff.ancient_arts.up"
        )
        launch_lines.extend([
            AplLineSpec(
                action_list="p1_launch_hyp",
                expr=f"shadow_blades,if={c_blades}",
                action="shadow_blades",
                rule_id="CD-010-MAJOR-BURST-SYNC-LAUNCH",
                provenance="derived_launch_policy",
                sub_provenance=["OBS-BURST-01", "bundle_step:1/3"],
                scope="cooldown_launch",
                mapping_fidelity="exact",
                comment="[CD-010][derived_launch_policy] major burst sync launch 1/3 (blades)",
                condition=c_blades,
            ),
            AplLineSpec(
                action_list="p1_launch_hyp",
                expr=f"use_item,slot=trinket1,if={c_trinket}",
                action="use_item",
                rule_id="CD-010-MAJOR-BURST-SYNC-LAUNCH",
                provenance="derived_launch_policy",
                sub_provenance=["OBS-BURST-01", "bundle_step:2/3", "unordered_window_ms:120"],
                scope="cooldown_launch",
                mapping_fidelity="exact",
                comment="[CD-010][derived_launch_policy] major burst sync launch 2/3 (trinket within 120ms)",
                condition=c_trinket,
            ),
            AplLineSpec(
                action_list="p1_launch_hyp",
                expr=f"shadow_dance,if={c_dance1}",
                action="shadow_dance",
                rule_id="CD-010-MAJOR-BURST-SYNC-LAUNCH",
                provenance="derived_launch_policy",
                sub_provenance=["OBS-BURST-01", "bundle_step:3/3", "unordered_window_ms:120"],
                scope="cooldown_launch",
                mapping_fidelity="exact",
                comment="[CD-010][derived_launch_policy] major burst sync launch 3/3 (dance 1 within 120ms)",
                condition=c_dance1,
            ),
        ])

    if "CD-020-MAJOR-SECOND-DANCE-BRIDGE" in active:
        c_bridge = (
            f"buff.shadow_blades.up&!buff.shadow_dance.up"
            f"&cooldown.shadow_dance.charges>=1&{EXPR_IN_MAJOR_BRIDGE}"
        )
        sub_p = ["OBS-BURST-02"]
        note = "[CD-020][derived_launch_policy] second shadow dance bridge during shadow blades"
        if cfg.double_dance == "wait_full_cp":
            c_bridge = f"{c_bridge}&((combo_points=cp_max_spend&buff.ancient_arts.up)|buff.shadow_blades.remains<=6)"
            sub_p.append("ablation_variant:wait_full_cp")
            note = "[CD-020][derived_launch_policy:wait_full_cp] delay second dance until full CP+art or blades<=6s"
        launch_lines.append(
            AplLineSpec(
                action_list="p1_launch_hyp",
                expr=f"shadow_dance,if={c_bridge}",
                action="shadow_dance",
                rule_id="CD-020-MAJOR-SECOND-DANCE-BRIDGE",
                provenance="derived_launch_policy",
                sub_provenance=sub_p,
                scope="cooldown_launch",
                mapping_fidelity="exact" if cfg.double_dance == "derived" else "approximation",
                comment=note,
                condition=c_bridge,
            )
        )

    if "CD-030-SOLO-DANCE-SECRET-PREPARED" in active:
        c_solo = (
            "!buff.shadow_dance.up&!buff.shadow_blades.up&!cooldown.shadow_blades.ready"
            "&cooldown.shadow_dance.charges>=1&cooldown.secret_technique.ready"
            "&combo_points=cp_max_spend&buff.ancient_arts.up"
        )
        launch_lines.append(
            AplLineSpec(
                action_list="p1_launch_hyp",
                expr=f"shadow_dance,if={c_solo}",
                action="shadow_dance",
                rule_id="CD-030-SOLO-DANCE-SECRET-PREPARED",
                provenance="derived_launch_policy",
                sub_provenance=["OBS-BURST-03"],
                scope="cooldown_launch",
                mapping_fidelity="exact",
                comment="[CD-030][derived_launch_policy] solo shadow dance prepared (full CP + ancient_arts + secret ready)",
                condition=c_solo,
            )
        )

    if "CD-035-SOLO-DANCE-SECRET-LOW-CP-PREMED" in active:
        c_solo_low = (
            "!buff.shadow_dance.up&!buff.shadow_blades.up&!cooldown.shadow_blades.ready"
            "&cooldown.shadow_dance.charges>=1&cooldown.secret_technique.ready"
            "&combo_points<=2"
        )
        launch_lines.append(
            AplLineSpec(
                action_list="p1_launch_hyp",
                expr=f"shadow_dance,if={c_solo_low}",
                action="shadow_dance",
                rule_id="CD-035-SOLO-DANCE-SECRET-LOW-CP-PREMED",
                provenance="derived_launch_policy",
                sub_provenance=["OBS-BURST-03"],
                scope="cooldown_launch",
                mapping_fidelity="exact",
                comment="[CD-035][derived_launch_policy] solo shadow dance low-CP premeditation branch",
                condition=c_solo_low,
            )
        )

    if "HYP-040-SOLO-DANCE-NO-SECRET-CHARGE-CAP" in active:
        c_hyp040 = (
            "!buff.shadow_dance.up&!buff.shadow_blades.up&!cooldown.shadow_blades.ready"
            "&!cooldown.secret_technique.ready&cooldown.shadow_dance.charges>=2"
        )
        launch_lines.append(
            AplLineSpec(
                action_list="p1_launch_hyp",
                expr=f"shadow_dance,if={c_hyp040}",
                action="shadow_dance",
                rule_id="HYP-040-SOLO-DANCE-NO-SECRET-CHARGE-CAP",
                provenance="derived_launch_policy",
                sub_provenance=["OBS-BURST-03", "unverified_timing_hypothesis"],
                scope="cooldown_launch",
                mapping_fidelity="exact",
                comment="[HYP-040][derived_launch_policy:unverified_timing_hypothesis] solo dance at 2 charges cap without secret",
                condition=c_hyp040,
            )
        )

    # ------------------------------------------------------------------
    # 3. p2_research_gcd (15 frozen empirical_log core_gcd rules + optional HYP-010/020/030)
    # ------------------------------------------------------------------
    gcd_lines: list[AplLineSpec] = []

    # Determine which spell actions are instantiated in this APL so action.<name>.last_used
    # never references an uninstantiated spell (SimC throws "No expression found" otherwise).
    has_secret_action = (
        "GCD-010-EARLY-DANCE-SECRET" in active
        or "GCD-015-ANY-DANCE-SECRET-READY" in active
        or cfg.fallback_mode == "community"
    )
    prior_secret_1600 = EXPR_PRIOR_SECRET_1600 if has_secret_action else "0"
    not_prior_secret_1600 = f"!({EXPR_PRIOR_SECRET_1600})" if has_secret_action else "1"
    secret_recent_12 = "(time-action.secret_technique.last_used)<12" if has_secret_action else "0"
    secret_proxy_not_ready = EXPR_SECRET_PROXY_NOT_READY if has_secret_action else "1"

    def _make_gcd010() -> AplLineSpec:
        if cfg.realtime_secret_ready:
            c = (
                "combo_points=cp_max_spend&buff.shadow_dance.up&buff.ancient_arts.up"
                "&buff.shadow_dance.elapsed<=2.7&cooldown.secret_technique.ready"
            )
            cov = c
            fid = "semantic_refinement"
            sub = ["realtime_semantic_refinement:secret_ready"]
        else:
            c = (
                "combo_points=cp_max_spend&buff.shadow_dance.up&buff.ancient_arts.up"
                "&buff.shadow_dance.elapsed<=2.7&(time-action.secret_technique.last_used)>=18"
            )
            cov = f"{c}&cooldown.secret_technique.ready"
            fid = "exact"
            sub = ["log_proxy_ablation:secret_since_last>=18s"]
        return AplLineSpec(
            action_list="p2_research_gcd",
            expr=f"secret_technique,if={c}",
            action="secret_technique",
            rule_id="GCD-010-EARLY-DANCE-SECRET",
            provenance="empirical_log",
            sub_provenance=sub,
            scope="core_gcd",
            mapping_fidelity=fid,
            comment="[GCD-010][empirical_log] early dance (<=2.7s) full CP + art -> secret_technique",
            condition=c,
            coverage_condition=cov,
        )

    def _make_gcd015() -> AplLineSpec:
        if cfg.realtime_secret_ready:
            c = (
                "combo_points=cp_max_spend&buff.shadow_dance.up&buff.ancient_arts.up"
                "&cooldown.secret_technique.ready"
            )
            cov = c
            fid = "semantic_refinement"
            sub = ["realtime_semantic_refinement:secret_ready"]
        else:
            c = (
                "combo_points=cp_max_spend&buff.shadow_dance.up&buff.ancient_arts.up"
                "&(time-action.secret_technique.last_used)>=25"
            )
            cov = f"{c}&cooldown.secret_technique.ready"
            fid = "exact"
            sub = ["log_proxy_ablation:secret_since_last>=25s"]
        return AplLineSpec(
            action_list="p2_research_gcd",
            expr=f"secret_technique,if={c}",
            action="secret_technique",
            rule_id="GCD-015-ANY-DANCE-SECRET-READY",
            provenance="empirical_log",
            sub_provenance=sub,
            scope="core_gcd",
            mapping_fidelity=fid,
            comment="[GCD-015][empirical_log] any dance stage full CP + art + secret ready -> secret_technique",
            condition=c,
            coverage_condition=cov,
        )

    def _make_gcd020() -> AplLineSpec:
        if cfg.realtime_secret_ready:
            sec_clause = "!cooldown.secret_technique.ready"
            fid = "semantic_refinement"
            sub = ["realtime_semantic_refinement:!secret_ready", "known_mechanic:MECH-030"]
        else:
            sec_clause = secret_proxy_not_ready
            fid = "exact"
            sub = ["log_proxy_ablation:secret_not_ready_proxy", "known_mechanic:MECH-030"]
        # When secret_priority == "below_coup", drop !secret_ready exclusion so Coup takes priority over Secret!
        if cfg.secret_priority == "below_coup":
            c = (
                "combo_points=cp_max_spend&buff.shadow_dance.up&buff.ancient_arts.up"
                "&buff.escalating_blade.stack=4"
            )
            sub.append("ablation_variant:coup_above_secret")
        else:
            c = (
                f"combo_points=cp_max_spend&buff.shadow_dance.up&buff.ancient_arts.up"
                f"&buff.escalating_blade.stack=4&{sec_clause}"
            )
        return AplLineSpec(
            action_list="p2_research_gcd",
            expr=f"coup_de_grace,if={c}",
            action="coup_de_grace",
            rule_id="GCD-020-DANCE-COUP-WITH-ART",
            provenance="empirical_log",
            sub_provenance=sub,
            scope="core_gcd",
            mapping_fidelity=fid,
            comment="[GCD-020][empirical_log] dance full CP + art + 4-stack escalating_blade -> coup_de_grace",
            condition=c,
            coverage_condition=c,
        )

    # Emit GCD-010, GCD-015, GCD-020 respecting secret_priority ablation toggle
    if cfg.secret_priority == "below_coup":
        if "GCD-020-DANCE-COUP-WITH-ART" in active:
            gcd_lines.append(_make_gcd020())
        if "GCD-010-EARLY-DANCE-SECRET" in active:
            gcd_lines.append(_make_gcd010())
        if "GCD-015-ANY-DANCE-SECRET-READY" in active:
            gcd_lines.append(_make_gcd015())
    else:
        if "GCD-010-EARLY-DANCE-SECRET" in active:
            gcd_lines.append(_make_gcd010())
        if "GCD-015-ANY-DANCE-SECRET-READY" in active:
            gcd_lines.append(_make_gcd015())
        if "GCD-020-DANCE-COUP-WITH-ART" in active:
            gcd_lines.append(_make_gcd020())

    # Optional HYP-010 (priority 86, above GCD-030)
    if "HYP-010-AFTER-SECRET-EDGE4-FLEX-BUILDER" in active:
        window_clause = "buff.shadow_dance.remains>=2" if cfg.realtime_gcd030_remains else "buff.shadow_dance.elapsed<6.5"
        c_hyp010 = (
            f"combo_points=cp_max_spend&buff.shadow_dance.up&!buff.ancient_arts.up"
            f"&buff.shadow_techniques.stack>=5&buff.escalating_blade.stack=4"
            f"&{prior_secret_1600}&{window_clause}"
        )
        gcd_lines.append(
            AplLineSpec(
                action_list="p2_research_gcd",
                expr=f"{cfg.hyp010_action},if={c_hyp010}",
                action=cfg.hyp010_action,
                rule_id="HYP-010-AFTER-SECRET-EDGE4-FLEX-BUILDER",
                provenance="derived_launch_policy",  # unverified_hypothesis bucket (non-empirical)
                sub_provenance=[
                    "unverified_variant_hypothesis",
                    "realtime_semantic_refinement_hypothesis:dance_remains>=2"
                    if cfg.realtime_gcd030_remains
                    else "log_proxy_ablation:dance_elapsed<6.5",
                ],
                scope="core_gcd",
                mapping_fidelity="semantic_refinement_hypothesis" if cfg.realtime_gcd030_remains else "exact",
                candidate_resolution=f"HYP-010 flex builder variant -> {cfg.hyp010_action}",
                comment=f"[HYP-010][unverified_hypothesis] 4-stack after-secret flex builder -> {cfg.hyp010_action}",
                condition=c_hyp010,
                coverage_condition=c_hyp010,
            )
        )

    # GCD-030 (priority 85): full CP prep after secret_technique
    if cfg.full_cp_prep == "always_prep":
        # Phase 8 ablation replacement: always build in dance when full CP, !art, sht>=5
        c_always = (
            "combo_points=cp_max_spend&buff.shadow_dance.up&!buff.ancient_arts.up"
            "&buff.shadow_techniques.stack>=5"
        )
        gcd_lines.extend(
            _expand_candidate_builder_lines(
                action_list="p2_research_gcd",
                rule_id="GCD-030-DANCE-FULL-CP-PREP-AFTER-SECRET",
                base_cond=c_always,
                candidate_mode=cfg.gcd030_candidate,
                mapping_fidelity="approximation",
                sub_provenance=["ablation_replacement:full_cp_prep=always_prep"],
                comment_prefix="ABLATION always_prep full CP dance builder",
            )
        )
    else:
        if "GCD-030-DANCE-FULL-CP-PREP-AFTER-SECRET" in active:
            if cfg.realtime_gcd030_remains:
                win = "buff.shadow_dance.remains>=2"
                fid = "semantic_refinement_hypothesis"
                sub = ["realtime_semantic_refinement_hypothesis:dance_remains>=2"]
            else:
                win = "buff.shadow_dance.elapsed<6.5"
                fid = "exact"
                sub = ["log_proxy_ablation:dance_elapsed<6.5"]
            c_030 = (
                f"combo_points=cp_max_spend&buff.shadow_dance.up&!buff.ancient_arts.up"
                f"&buff.shadow_techniques.stack>=5&{prior_secret_1600}&{win}"
            )
            gcd_lines.extend(
                _expand_candidate_builder_lines(
                    action_list="p2_research_gcd",
                    rule_id="GCD-030-DANCE-FULL-CP-PREP-AFTER-SECRET",
                    base_cond=c_030,
                    candidate_mode=cfg.gcd030_candidate,
                    mapping_fidelity=fid,
                    sub_provenance=sub,
                    comment_prefix="after secret (<=1.6s) full CP !art sht>=5 -> builder prep",
                )
            )

        # GCD-035 (priority 82): early dance (<3.0s) full CP prep (not after secret)
        if "GCD-035-DANCE-FULL-CP-PREP-EARLY" in active:
            c_035 = (
                f"combo_points=cp_max_spend&buff.shadow_dance.up&!buff.ancient_arts.up"
                f"&buff.shadow_techniques.stack>=5&buff.shadow_dance.elapsed<3"
                f"&{not_prior_secret_1600}"
            )
            gcd_lines.extend(
                _expand_candidate_builder_lines(
                    action_list="p2_research_gcd",
                    rule_id="GCD-035-DANCE-FULL-CP-PREP-EARLY",
                    base_cond=c_035,
                    candidate_mode=cfg.gcd035_candidate,
                    mapping_fidelity="candidate_resolution",
                    sub_provenance=["shared_timing:dance_elapsed<3.0"],
                    comment_prefix="early dance (<3.0s, not after secret) full CP !art sht>=5 -> builder prep",
                )
            )

    # GCD-040 (priority 78): dance ST full CP + art + edge<4 + !secret_ready -> eviscerate
    if "GCD-040-DANCE-SINGLE-EVIS-WITH-ART" in active:
        if cfg.realtime_secret_ready:
            sec_clause = "!cooldown.secret_technique.ready"
            fid = "semantic_refinement"
            sub = ["observability_upgrade:active_enemies=1", "realtime_semantic_refinement:!secret_ready"]
        else:
            sec_clause = secret_proxy_not_ready
            fid = "exact"
            sub = ["observability_upgrade:active_enemies=1", "log_proxy_ablation:secret_not_ready_proxy"]
        c_040 = (
            f"combo_points=cp_max_spend&buff.shadow_dance.up&buff.ancient_arts.up"
            f"&buff.escalating_blade.stack<4&active_enemies=1&{sec_clause}"
        )
        gcd_lines.append(
            AplLineSpec(
                action_list="p2_research_gcd",
                expr=f"eviscerate,if={c_040}",
                action="eviscerate",
                rule_id="GCD-040-DANCE-SINGLE-EVIS-WITH-ART",
                provenance="empirical_log",
                sub_provenance=sub,
                scope="core_gcd",
                mapping_fidelity=fid,
                comment="[GCD-040][empirical_log] dance ST full CP + art + edge<4 + !secret -> eviscerate",
                condition=c_040,
                coverage_condition=c_040,
            )
        )

    # GCD-042 (priority 76): dance mid/late (>=3.0s) ST full CP + !art + edge<4 + !after_secret -> eviscerate
    if "GCD-042-DANCE-SINGLE-EVIS-MID-LATE" in active:
        c_042 = (
            f"combo_points=cp_max_spend&buff.shadow_dance.up&!buff.ancient_arts.up"
            f"&buff.escalating_blade.stack<4&buff.shadow_dance.elapsed>=3"
            f"&active_enemies=1&{not_prior_secret_1600}"
        )
        gcd_lines.append(
            AplLineSpec(
                action_list="p2_research_gcd",
                expr=f"eviscerate,if={c_042}",
                action="eviscerate",
                rule_id="GCD-042-DANCE-SINGLE-EVIS-MID-LATE",
                provenance="empirical_log",
                sub_provenance=["observability_upgrade:active_enemies=1", "shared_timing:dance_elapsed>=3.0"],
                scope="core_gcd",
                mapping_fidelity="exact",
                comment="[GCD-042][empirical_log] dance mid/late (>=3.0s) ST full CP !art edge<4 -> eviscerate",
                condition=c_042,
                coverage_condition=c_042,
            )
        )

    # GCD-045 (priority 74): dance late (>=6.5s) multi-target full CP !art edge<4 -> [eviscerate, black_powder]
    if "GCD-045-DANCE-LATE-MULTI-FINISHER" in active:
        c_045 = (
            f"combo_points=cp_max_spend&buff.shadow_dance.up&!buff.ancient_arts.up"
            f"&buff.escalating_blade.stack<4&buff.shadow_dance.elapsed>=6.5"
            f"&active_enemies>=2&{not_prior_secret_1600}"
        )
        act_045 = cfg.gcd045_candidate
        if act_045 not in ("eviscerate", "black_powder"):
            raise ValueError(f"Unsupported gcd045_candidate: {act_045!r}")
        gcd_lines.append(
            AplLineSpec(
                action_list="p2_research_gcd",
                expr=f"{act_045},if={c_045}",
                action=act_045,
                rule_id="GCD-045-DANCE-LATE-MULTI-FINISHER",
                provenance="empirical_log",
                sub_provenance=[
                    "observability_upgrade:active_enemies>=2",
                    "shared_timing:dance_elapsed>=6.5",
                    f"candidate_resolution:mt->{act_045}",
                ],
                scope="core_gcd",
                mapping_fidelity="candidate_resolution",
                candidate_resolution=f"MT(active_enemies>=2)->{act_045} (Phase 7 resolution of frozen [eviscerate, black_powder] candidate_set; inactive on ST Patchwerk)",
                comment=f"[GCD-045][empirical_log + candidate_resolution:{act_045}] late dance (>=6.5s) MT finisher",
                condition=c_045,
                coverage_condition=c_045,
            )
        )

    # Optional HYP-020 (priority 71, above GCD-050): dance ST silent storm -> shuriken_storm
    if "HYP-020-DANCE-SINGLE-SILENT-STORM-CANDIDATE" in active:
        c_hyp020 = "combo_points<cp_max_spend&buff.shadow_dance.up&buff.silent_storm.up&active_enemies=1"
        gcd_lines.append(
            AplLineSpec(
                action_list="p2_research_gcd",
                expr=f"shuriken_storm,if={c_hyp020}",
                action="shuriken_storm",
                rule_id="HYP-020-DANCE-SINGLE-SILENT-STORM-CANDIDATE",
                provenance="derived_launch_policy",
                sub_provenance=["unverified_variant_hypothesis", "observability_upgrade:active_enemies=1"],
                scope="core_gcd",
                mapping_fidelity="candidate_resolution",
                candidate_resolution="HYP-020 ST Silent Storm variant -> shuriken_storm",
                comment="[HYP-020][unverified_hypothesis] dance ST Silent Storm -> shuriken_storm",
                condition=c_hyp020,
                coverage_condition=c_hyp020,
            )
        )

    # GCD-050 (priority 70): stealth/dance ST <cp_cap -> shadowstrike
    if "GCD-050-STEALTH-SINGLE-SHADOWSTRIKE" in active:
        c_050 = f"combo_points<cp_max_spend&(buff.shadow_dance.up|{EXPR_NON_DANCE_STEALTH})&active_enemies=1"
        gcd_lines.append(
            AplLineSpec(
                action_list="p2_research_gcd",
                expr=f"shadowstrike,if={c_050}",
                action="shadowstrike",
                rule_id="GCD-050-STEALTH-SINGLE-SHADOWSTRIKE",
                provenance="empirical_log",
                sub_provenance=["observability_upgrade:active_enemies=1", "known_mechanic:MECH-020"],
                scope="core_gcd",
                mapping_fidelity="exact",
                comment="[GCD-050][empirical_log] stealth/dance ST <7 CP -> shadowstrike",
                condition=c_050,
                coverage_condition=c_050,
            )
        )

    # GCD-055 (priority 66): ordinary ST <cp_cap -> backstab
    if "GCD-055-ORDINARY-SINGLE-BACKSTAB" in active:
        c_055 = f"combo_points<cp_max_spend&!buff.shadow_dance.up&{EXPR_NOT_NON_DANCE_STEALTH}&active_enemies=1"
        gcd_lines.append(
            AplLineSpec(
                action_list="p2_research_gcd",
                expr=f"backstab,if={c_055}",
                action="backstab",
                rule_id="GCD-055-ORDINARY-SINGLE-BACKSTAB",
                provenance="empirical_log",
                sub_provenance=["observability_upgrade:active_enemies=1"],
                scope="core_gcd",
                mapping_fidelity="exact",
                comment="[GCD-055][empirical_log] ordinary ST <7 CP -> backstab",
                condition=c_055,
                coverage_condition=c_055,
            )
        )

    # GCD-056 (priority 65): ordinary MT <cp_cap -> shuriken_storm
    if "GCD-056-ORDINARY-MULTI-SHURIKEN-STORM" in active:
        c_056 = f"combo_points<cp_max_spend&!buff.shadow_dance.up&{EXPR_NOT_NON_DANCE_STEALTH}&active_enemies>=2"
        gcd_lines.append(
            AplLineSpec(
                action_list="p2_research_gcd",
                expr=f"shuriken_storm,if={c_056}",
                action="shuriken_storm",
                rule_id="GCD-056-ORDINARY-MULTI-SHURIKEN-STORM",
                provenance="empirical_log",
                sub_provenance=["observability_upgrade:active_enemies>=2"],
                scope="core_gcd",
                mapping_fidelity="exact",
                comment="[GCD-056][empirical_log] ordinary MT <7 CP -> shuriken_storm",
                condition=c_056,
                coverage_condition=c_056,
            )
        )

    # Optional HYP-030 (priority 56, above GCD-060): hold ancient_arts before imminent dance
    if "HYP-030-ORDINARY-HOLD-ART-BEFORE-DANCE" in active:
        c_hyp030 = (
            f"combo_points=cp_max_spend&!buff.shadow_dance.up&!buff.shadow_blades.up"
            f"&{EXPR_NOT_NON_DANCE_STEALTH}&buff.ancient_arts.up&active_enemies=1"
            f"&cooldown.secret_technique.remains<=3&cooldown.shadow_dance.charges_fractional>=0.85"
        )
        gcd_lines.append(
            AplLineSpec(
                action_list="p2_research_gcd",
                expr=f"{cfg.hyp030_action},if={c_hyp030}",
                action=cfg.hyp030_action,
                rule_id="HYP-030-ORDINARY-HOLD-ART-BEFORE-DANCE",
                provenance="derived_launch_policy",
                sub_provenance=[
                    "unverified_timing_hypothesis",
                    "next_dance_imminent_proxy:secret_cd<=3&dance_charges_frac>=0.85",
                ],
                scope="core_gcd",
                mapping_fidelity="approximation",
                candidate_resolution=f"HYP-030 hold-art filler -> {cfg.hyp030_action}",
                comment=f"[HYP-030][unverified_hypothesis] hold ancient_arts before imminent dance -> {cfg.hyp030_action}",
                condition=c_hyp030,
                coverage_condition=c_hyp030,
            )
        )

    # GCD-060 (priority 55, low confidence, Phase 8 ablation toggle): ordinary full CP !art edge=4 -> backstab
    if "GCD-060-ORDINARY-FULL-CP-PRIME-EDGE4" in active:
        c_060 = (
            f"combo_points=cp_max_spend&!buff.shadow_dance.up&!buff.shadow_blades.up"
            f"&{EXPR_NOT_NON_DANCE_STEALTH}&!buff.ancient_arts.up&buff.escalating_blade.stack=4&active_enemies=1"
        )
        gcd_lines.append(
            AplLineSpec(
                action_list="p2_research_gcd",
                expr=f"backstab,if={c_060}",
                action="backstab",
                rule_id="GCD-060-ORDINARY-FULL-CP-PRIME-EDGE4",
                provenance="empirical_log",
                sub_provenance=["low_confidence_ablation_toggle", "observability_upgrade:active_enemies=1"],
                scope="core_gcd",
                mapping_fidelity="exact",
                comment="[GCD-060][empirical_log:low_confidence] ordinary full CP !art 4-stack edge -> backstab",
                condition=c_060,
                coverage_condition=c_060,
            )
        )

    # GCD-062 (priority 54): ordinary full CP !art edge<4 after finisher (<=1.6s) -> eviscerate
    if "GCD-062-ORDINARY-FULL-CP-CHAIN-EVIS" in active:
        avail_finishers = {"eviscerate", "coup_de_grace"}
        if "GCD-010-EARLY-DANCE-SECRET" in active or "GCD-015-ANY-DANCE-SECRET-READY" in active or cfg.fallback_mode == "community":
            avail_finishers.add("secret_technique")
        if ("GCD-045-DANCE-LATE-MULTI-FINISHER" in active and cfg.gcd045_candidate == "black_powder") or cfg.fallback_mode == "community":
            avail_finishers.add("black_powder")
        prior_fin_expr = _make_prior_finisher_1600_expr(avail_finishers)
        c_062 = (
            f"combo_points=cp_max_spend&!buff.shadow_dance.up&!buff.shadow_blades.up"
            f"&{EXPR_NOT_NON_DANCE_STEALTH}&!buff.ancient_arts.up&buff.escalating_blade.stack<4"
            f"&{prior_fin_expr}&active_enemies=1"
        )
        gcd_lines.append(
            AplLineSpec(
                action_list="p2_research_gcd",
                expr=f"eviscerate,if={c_062}",
                action="eviscerate",
                rule_id="GCD-062-ORDINARY-FULL-CP-CHAIN-EVIS",
                provenance="empirical_log",
                sub_provenance=["observability_upgrade:active_enemies=1"],
                scope="core_gcd",
                mapping_fidelity="exact",
                comment="[GCD-062][empirical_log] ordinary full CP !art edge<4 chain after finisher -> eviscerate",
                condition=c_062,
                coverage_condition=c_062,
            )
        )

    # GCD-064 (priority 53): ordinary full CP + art + edge=4 + secret_since_last<12s -> coup_de_grace
    if "GCD-064-ORDINARY-FULL-CP-COUP-RECENT-SECRET" in active:
        c_064 = (
            f"combo_points=cp_max_spend&!buff.shadow_dance.up&!buff.shadow_blades.up"
            f"&{EXPR_NOT_NON_DANCE_STEALTH}&buff.ancient_arts.up&buff.escalating_blade.stack=4"
            f"&{secret_recent_12}&active_enemies=1"
        )
        gcd_lines.append(
            AplLineSpec(
                action_list="p2_research_gcd",
                expr=f"coup_de_grace,if={c_064}",
                action="coup_de_grace",
                rule_id="GCD-064-ORDINARY-FULL-CP-COUP-RECENT-SECRET",
                provenance="empirical_log",
                sub_provenance=["shared_timing:secret_since_last<12.0", "observability_upgrade:active_enemies=1", "known_mechanic:MECH-030"],
                scope="core_gcd",
                mapping_fidelity="exact",
                comment="[GCD-064][empirical_log] ordinary full CP + art + edge=4 + recent secret (<12s) -> coup_de_grace",
                condition=c_064,
                coverage_condition=c_064,
            )
        )

    # GCD-065 (priority 52): ordinary full CP + art + edge<4 + secret_since_last<12s -> eviscerate
    if "GCD-065-ORDINARY-FULL-CP-EVIS-RECENT-SECRET" in active:
        c_065 = (
            f"combo_points=cp_max_spend&!buff.shadow_dance.up&!buff.shadow_blades.up"
            f"&{EXPR_NOT_NON_DANCE_STEALTH}&buff.ancient_arts.up&buff.escalating_blade.stack<4"
            f"&{secret_recent_12}&active_enemies=1"
        )
        gcd_lines.append(
            AplLineSpec(
                action_list="p2_research_gcd",
                expr=f"eviscerate,if={c_065}",
                action="eviscerate",
                rule_id="GCD-065-ORDINARY-FULL-CP-EVIS-RECENT-SECRET",
                provenance="empirical_log",
                sub_provenance=["shared_timing:secret_since_last<12.0", "observability_upgrade:active_enemies=1"],
                scope="core_gcd",
                mapping_fidelity="exact",
                comment="[GCD-065][empirical_log] ordinary full CP + art + edge<4 + recent secret (<12s) -> eviscerate",
                condition=c_065,
                coverage_condition=c_065,
            )
        )

    # ------------------------------------------------------------------
    # 4. Default dispatcher (variables + call_action_list)
    # ------------------------------------------------------------------
    if cfg.fallback_mode == "community":
        for expr in COMMUNITY_DEFAULT_VAR_LINES:
            lines.append(
                AplLineSpec(
                    action_list="default",
                    expr=expr,
                    action="variable",
                    rule_id=None,
                    provenance="community_fallback",
                    sub_provenance=["community_state_var"],
                    scope="dispatch",
                    mapping_fidelity="verbatim_community",
                    comment="[community_fallback] verbatim SimC default APL helper variable",
                )
            )

    if cfg.guard_fallback and gcd_lines:
        cov_terms = [f"({l.coverage_condition})" for l in gcd_lines if l.coverage_condition]
        cov_expr = "|".join(cov_terms)
        lines.append(
            AplLineSpec(
                action_list="default",
                expr=f"variable,name=research_gcd_covered,value={cov_expr}",
                action="variable",
                rule_id=None,
                provenance="known_mechanic",
                sub_provenance=["fallback_isolation_guard"],
                scope="dispatch",
                mapping_fidelity="exact",
                comment="[dispatch][known_mechanic] prevent fallback from hijacking research-covered states on low energy",
            )
        )

    lines.append(
        AplLineSpec(
            action_list="default",
            expr="stealth",
            action="stealth",
            rule_id=None,
            provenance="known_mechanic",
            sub_provenance=["combat_init"],
            scope="dispatch",
            mapping_fidelity="exact",
            comment="[dispatch][known_mechanic] maintain stealth if out of combat",
        )
    )

    if launch_lines:
        lines.append(
            AplLineSpec(
                action_list="default",
                expr="call_action_list,name=p1_launch_hyp",
                action="call_action_list",
                rule_id=None,
                provenance="derived_launch_policy",
                sub_provenance=["dispatcher"],
                scope="dispatch",
                mapping_fidelity="exact",
                comment="[dispatch] evaluate derived burst launch hypotheses first",
            )
        )

    if gcd_lines:
        lines.append(
            AplLineSpec(
                action_list="default",
                expr="call_action_list,name=p2_research_gcd",
                action="call_action_list",
                rule_id=None,
                provenance="empirical_log",
                sub_provenance=["dispatcher"],
                scope="dispatch",
                mapping_fidelity="exact",
                comment="[dispatch] evaluate Phase 4 frozen empirical core_gcd rules",
            )
        )

    if cfg.fallback_mode == "minimal":
        fb_call = "call_action_list,name=p3_fallback_min,if=!variable.research_gcd_covered" if (cfg.guard_fallback and gcd_lines) else "call_action_list,name=p3_fallback_min"
        lines.append(
            AplLineSpec(
                action_list="default",
                expr=fb_call,
                action="call_action_list",
                rule_id=None,
                provenance="minimal_fallback",
                sub_provenance=["dispatcher"],
                scope="dispatch",
                mapping_fidelity="fallback",
                comment="[dispatch] minimal anti-deadlock fallback only for research-uncovered states",
            )
        )
    elif cfg.fallback_mode == "community":
        offgcd_mode = cfg.community_offgcd_fallback
        if offgcd_mode == "auto":
            offgcd_mode = "always" if not launch_lines else "uncovered_only"
        if cfg.guard_fallback and gcd_lines:
            if offgcd_mode == "always":
                fb_cond = "!variable.research_gcd_covered|gcd.remains>0"
            elif offgcd_mode == "uncovered_only":
                fb_cond = "!variable.research_gcd_covered"
            else:
                raise ValueError(f"Unsupported community_offgcd_fallback: {offgcd_mode!r}")
            fb_call = f"call_action_list,name=z_comm_entry,if={fb_cond}"
        else:
            fb_call = "call_action_list,name=z_comm_entry"
        lines.append(
            AplLineSpec(
                action_list="default",
                expr=fb_call,
                action="call_action_list",
                rule_id=None,
                provenance="community_fallback",
                sub_provenance=["dispatcher", f"offgcd_mode:{offgcd_mode}"],
                scope="dispatch",
                mapping_fidelity="fallback",
                comment=f"[dispatch] intact SimC community APL fallback (offgcd_mode={offgcd_mode})",
            )
        )
    else:
        raise ValueError(f"Unsupported fallback_mode: {cfg.fallback_mode!r}")

    # Append p1_launch_hyp and p2_research_gcd
    lines.extend(launch_lines)
    lines.extend(gcd_lines)

    # ------------------------------------------------------------------
    # 5. Fallback sublists (minimal OR 100% intact community)
    # ------------------------------------------------------------------
    if cfg.fallback_mode == "minimal":
        lines.extend([
            AplLineSpec(
                action_list="p3_fallback_min",
                expr="coup_de_grace,if=combo_points>=cp_max_spend&buff.escalating_blade.stack=4",
                action="coup_de_grace",
                rule_id=None,
                provenance="minimal_fallback",
                sub_provenance=["anti_deadlock:full_cp_edge4", "known_mechanic:MECH-030"],
                scope="fallback",
                mapping_fidelity="fallback",
                comment="[minimal_fallback] spend full CP on 4-stack coup_de_grace in uncovered states",
                condition="combo_points>=cp_max_spend&buff.escalating_blade.stack=4",
            ),
            AplLineSpec(
                action_list="p3_fallback_min",
                expr="eviscerate,if=combo_points>=cp_max_spend",
                action="eviscerate",
                rule_id=None,
                provenance="minimal_fallback",
                sub_provenance=["anti_deadlock:full_cp_basic_finisher"],
                scope="fallback",
                mapping_fidelity="fallback",
                comment="[minimal_fallback] spend full CP on basic eviscerate in uncovered states",
                condition="combo_points>=cp_max_spend",
            ),
            AplLineSpec(
                action_list="p3_fallback_min",
                expr=f"shadowstrike,if=combo_points<cp_max_spend&(buff.shadow_dance.up|{EXPR_NON_DANCE_STEALTH})",
                action="shadowstrike",
                rule_id=None,
                provenance="minimal_fallback",
                sub_provenance=["anti_deadlock:stealth_builder", "known_mechanic:MECH-020"],
                scope="fallback",
                mapping_fidelity="fallback",
                comment="[minimal_fallback] basic stealth builder in uncovered states (e.g. dance MT)",
                condition=f"combo_points<cp_max_spend&(buff.shadow_dance.up|{EXPR_NON_DANCE_STEALTH})",
            ),
            AplLineSpec(
                action_list="p3_fallback_min",
                expr=f"backstab,if=combo_points<cp_max_spend&!buff.shadow_dance.up&{EXPR_NOT_NON_DANCE_STEALTH}",
                action="backstab",
                rule_id=None,
                provenance="minimal_fallback",
                sub_provenance=["anti_deadlock:ordinary_builder"],
                scope="fallback",
                mapping_fidelity="fallback",
                comment="[minimal_fallback] basic non-stealth builder in uncovered states",
                condition=f"combo_points<cp_max_spend&!buff.shadow_dance.up&{EXPR_NOT_NON_DANCE_STEALTH}",
            ),
        ])
    elif cfg.fallback_mode == "community":
        for alist_name in (
            "z_comm_entry",
            "z_comm_build",
            "z_comm_cds",
            "z_comm_fill",
            "z_comm_finish",
            "z_comm_item",
            "z_comm_race",
        ):
            for expr in COMMUNITY_SUBLISTS[alist_name]:
                act = expr.split(",", 1)[0]
                cond = expr.split(",if=", 1)[1] if ",if=" in expr else None
                lines.append(
                    AplLineSpec(
                        action_list=alist_name,
                        expr=expr,
                        action=act,
                        rule_id=None,
                        provenance="community_fallback",
                        sub_provenance=[f"verbatim_rogue_subtlety:{alist_name}"],
                        scope="fallback",
                        mapping_fidelity="verbatim_community",
                        comment=f"[community_fallback][{alist_name}] verbatim SimC default APL line",
                        condition=cond,
                    )
                )

    return lines, active


def render_simc_profile(
    cfg: AplConfig,
    lines: list[AplLineSpec],
    *,
    policy_digest: str,
    active_rules: set[str],
) -> str:
    """Render a complete reproducible .simc profile file."""
    header: list[str] = [
        f"# Phase 7 Rotation APL Strategy: {cfg.strategy_name}",
        f"# Generated deterministically by research/rotation-apl/generate_apl.py",
        f"# Frozen Policy: trickster-subtlety-rogue-gold-serpent v{FROZEN_POLICY_VERSION} (SHA-256: {policy_digest})",
        f"# SimC Target: {SIMC_LOCKED_VERSION} (commit {SIMC_LOCKED_COMMIT[:7]})",
        f"# Config: fallback_mode={cfg.fallback_mode}, launch_mode={cfg.launch_mode}, full_cp_prep={cfg.full_cp_prep}, "
        f"secret_priority={cfg.secret_priority}, double_dance={cfg.double_dance}, gcd060={cfg.gcd060}, "
        f"realtime_secret_ready={cfg.realtime_secret_ready}, realtime_gcd030_remains={cfg.realtime_gcd030_remains}, "
        f"guard_fallback={cfg.guard_fallback}",
        f"# Executable APL Lines: {len(lines) if cfg.fallback_mode != 'community_baseline' else UPSTREAM_COMMUNITY_EXECUTABLE_LINES} "
        f"(SimC separate_stats_by_actions marker cap = 86)",
        f"# Active Phase 4 Decision Rules ({len(active_rules)}): {', '.join(sorted(active_rules)) if active_rules else '(SimC built-in community default APL)'}",
        "",
        "fight_style=Patchwerk",
        f"desired_targets={cfg.desired_targets}",
    ]
    if cfg.target_health is not None:
        header.extend([
            "fixed_time=0",
            f"override.target_health={cfg.target_health}",
        ])
    else:
        header.extend([
            f"fixed_time={1 if cfg.fixed_time else 0}",
            f"max_time={cfg.max_time}",
        ])
    header.extend([
        "vary_combat_length=0",
        f"iterations={cfg.iterations}",
        f"seed={cfg.seed}",
        "deterministic=1",
        "threads=1",
        "report_iteration_data=0.5",
        "report_details=1",
        f"separate_stats_by_actions={cfg.separate_stats_by_actions}",
        "optimal_raid=1",
        "",
        f"input={paths.display(DIDADA_BASE_PROFILE)}",
    ])

    if cfg.fallback_mode == "community_baseline":
        header.extend([
            "",
            "# Uses SimC built-in ActionPriorityLists/default/rogue_subtlety.simc without modification.",
        ])
        return "\n".join(header) + "\n"

    # Group lines by action_list preserving exact emission order
    by_list: dict[str, list[AplLineSpec]] = {}
    list_order: list[str] = []
    for spec in lines:
        if spec.action_list not in by_list:
            by_list[spec.action_list] = []
            list_order.append(spec.action_list)
        by_list[spec.action_list].append(spec)

    body: list[str] = [""]
    for alist in list_order:
        prefix = "actions" if alist == "default" else f"actions.{alist}"
        body.append(f"# === Action List: {alist} ({len(by_list[alist])} lines) ===")
        for idx, spec in enumerate(by_list[alist]):
            op = "=" if idx == 0 else "+=/"
            if spec.comment:
                body.append(f"# {spec.comment}")
            body.append(f"{prefix}{op}{spec.expr}")
        body.append("")

    return "\n".join(header + body).rstrip() + "\n"


def compute_simc_marker_assignment(lines: list[AplLineSpec]) -> list[dict[str, Any]]:
    """Replicate SimC engine/player/player.cpp:532-556 & 4280-4290 marker allocation order.

    Returns each executable APL line in the exact order SimC assigns markers ``0..85`` (and ``.`` past 86).
    """
    grouped: dict[str, list[AplLineSpec]] = {}
    for spec in lines:
        grouped.setdefault(spec.action_list, []).append(spec)

    def _sort_key(name: str) -> tuple[int, str]:
        if name == "precombat":
            return (0, "")
        if name == "default":
            return (1, "")
        return (2, name)

    sorted_names = sorted(grouped.keys(), key=_sort_key)
    assigned: list[dict[str, Any]] = []
    j = 0
    for alist in sorted_names:
        for local_idx, spec in enumerate(grouped[alist]):
            if j < 10:
                marker = chr(ord("0") + j)
            elif j < 36:
                marker = chr(ord("A") + j - 10)
            elif j < 66:
                marker = chr(ord("a") + j - 36)
            elif j < 79:
                marker = chr(ord("!") + j - 66)
            elif j < 86:
                marker = chr(ord(":") + j - 79)
            else:
                marker = "."
            assigned.append({
                "global_index": j,
                "predicted_marker": marker,
                "marker_folded": j >= 86,
                "action_list": spec.action_list,
                "list_line_index": local_idx,
                "action": spec.action,
                "expr": spec.expr,
                "rule_id": spec.rule_id,
                "provenance": spec.provenance,
                "sub_provenance": list(spec.sub_provenance),
                "scope": spec.scope,
                "mapping_fidelity": spec.mapping_fidelity,
                "candidate_resolution": spec.candidate_resolution,
            })
            j += 1
    return assigned


def build_rule_mapping_catalog(policy: dict[str, Any]) -> list[dict[str, Any]]:
    """Build a complete rule-by-rule mapping table for all 27 Phase 4 rules."""
    # Generate lines with ALL hypotheses enabled so every rule's exact SimC expression is captured
    all_hyp_cfg = AplConfig(
        strategy_name="catalog_all_rules",
        fallback_mode="minimal",
        launch_mode="derived_with_hyp040",
        enable_rules=(
            "HYP-010-AFTER-SECRET-EDGE4-FLEX-BUILDER",
            "HYP-020-DANCE-SINGLE-SILENT-STORM-CANDIDATE",
            "HYP-030-ORDINARY-HOLD-ART-BEFORE-DANCE",
        ),
    )
    all_lines, _ = build_apl_lines(policy, all_hyp_cfg)
    lines_by_rule: dict[str, list[AplLineSpec]] = {}
    for l in all_lines:
        if l.rule_id:
            lines_by_rule.setdefault(l.rule_id, []).append(l)

    catalog: list[dict[str, Any]] = []
    for rule in sorted(policy["rules"], key=lambda r: (r["scope"], -int(r["priority"]), r["rule_id"])):
        rid = rule["rule_id"]
        matched = lines_by_rule.get(rid, [])
        if rule["rule_kind"] in ("guard", "constraint"):
            simc_enforcement = {
                "MECH-010-BUILD-SCOPE-GUARD": "Static generator/verifier talent check on didada_base.simc (5 required entry_ids) + runtime resources_max.combo_points==7",
                "MECH-020-SHADOWSTRIKE-STEALTH-CONSTRAINT": "SimC engine native stealth/dance prerequisite + explicit (buff.shadow_dance.up|buff.vanish.up|buff.stealth.up|buff.shadowmeld.up) in APL",
                "MECH-030-COUP-ESCALATING-CONSTRAINT": "SimC engine native 4-stack escalating_blade prerequisite + explicit buff.escalating_blade.stack=4 in APL",
                "MECH-040-FINISHER-CP-ENERGY-CONSTRAINT": "SimC engine native CP>=1 and real-time energy cost enforcement (including Midnight S2 2pc Backstab -10 energy); fallback guard prevents energy-cost hijacking",
            }[rid]
            catalog.append({
                "rule_id": rid,
                "scope": rule["scope"],
                "rule_kind": rule["rule_kind"],
                "priority": rule["priority"],
                "phase4_source_type": rule["source_type"],
                "phase7_provenance": "known_mechanic",
                "enabled_by_default_in_phase4": rule.get("enabled_by_default", True),
                "confidence": rule["confidence"],
                "decision_type": rule["decision_type"],
                "simc_action_list": None,
                "simc_expressions": [],
                "simc_enforcement": simc_enforcement,
                "mapping_fidelity": "exact",
                "realtime_refinements": [],
                "candidate_resolution": None,
                "ablation_toggles": [],
            })
            continue

        # Collect prefer_exact refinements from Phase 4 JSON
        refinements = _extract_prefer_exact_relations(rule["condition"])
        toggles = _rule_ablation_toggles(rid)
        phase7_prov = "empirical_log" if rule["source_type"] == "empirical_log" else "derived_launch_policy"
        if rule.get("hypothesis_kind") and rule["hypothesis_kind"] != "derived_launch_policy":
            phase7_prov = "derived_launch_policy" if rule["scope"] == "cooldown_launch" else "unverified_hypothesis"

        catalog.append({
            "rule_id": rid,
            "scope": rule["scope"],
            "rule_kind": rule["rule_kind"],
            "priority": rule["priority"],
            "phase4_source_type": rule["source_type"],
            "hypothesis_kind": rule.get("hypothesis_kind"),
            "phase7_provenance": phase7_prov,
            "enabled_by_default_in_phase4": rule.get("enabled_by_default", True),
            "confidence": rule["confidence"],
            "decision_type": rule["decision_type"],
            "action": rule.get("action"),
            "candidates": [c["action"] for c in rule.get("candidates", ())],
            "simc_action_list": matched[0].action_list if matched else None,
            "simc_expressions": [m.expr for m in matched],
            "mapping_fidelity": matched[0].mapping_fidelity if matched else "unmapped",
            "realtime_refinements": refinements,
            "candidate_resolution": [m.candidate_resolution for m in matched if m.candidate_resolution] or None,
            "ablation_toggles": toggles,
            "notes": rule.get("simc_mapping_notes", ""),
        })

    return catalog


def _extract_prefer_exact_relations(expr: dict[str, Any]) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    op = expr.get("op")
    if op == "prefer_exact":
        out.append({
            "mapping_relation": expr.get("mapping_relation", "unknown"),
            "mapping_note": expr.get("mapping_note", ""),
        })
        out.extend(_extract_prefer_exact_relations(expr["exact"]))
        out.extend(_extract_prefer_exact_relations(expr["proxy"]))
    elif op in ("all_of", "any_of"):
        for item in expr.get("items", ()):
            out.extend(_extract_prefer_exact_relations(item))
    elif op == "not":
        out.extend(_extract_prefer_exact_relations(expr["item"]))
    return out


def _rule_ablation_toggles(rule_id: str) -> list[str]:
    toggles = [f"--disable-rule {rule_id}", f"--enable-rule {rule_id}"]
    if rule_id in ("GCD-030-DANCE-FULL-CP-PREP-AFTER-SECRET", "GCD-035-DANCE-FULL-CP-PREP-EARLY"):
        toggles.append("--full-cp-prep {on,after_secret_only,off,always_prep}")
        toggles.append(f"--{rule_id[:6].lower().replace('-', '')}-candidate {{st_shadowstrike_aoe_storm,shadowstrike,shuriken_storm,silent_storm_shuriken}}")
    if rule_id == "GCD-030-DANCE-FULL-CP-PREP-AFTER-SECRET":
        toggles.append("--realtime-gcd030-remains {on,off}")
    if rule_id in ("GCD-010-EARLY-DANCE-SECRET", "GCD-015-ANY-DANCE-SECRET-READY", "GCD-020-DANCE-COUP-WITH-ART"):
        toggles.append("--secret-priority {default,below_coup,early_only,off}")
    if rule_id in (
        "GCD-010-EARLY-DANCE-SECRET",
        "GCD-015-ANY-DANCE-SECRET-READY",
        "GCD-020-DANCE-COUP-WITH-ART",
        "GCD-040-DANCE-SINGLE-EVIS-WITH-ART",
    ):
        toggles.append("--realtime-secret-ready {on,off}")
    if rule_id == "GCD-045-DANCE-LATE-MULTI-FINISHER":
        toggles.append("--gcd045-candidate {eviscerate,black_powder}")
    if rule_id == "GCD-060-ORDINARY-FULL-CP-PRIME-EDGE4":
        toggles.append("--gcd060 {on,off}")
    if rule_id == "CD-020-MAJOR-SECOND-DANCE-BRIDGE":
        toggles.append("--double-dance {derived,off,wait_full_cp}")
    if rule_id.startswith("CD-") or rule_id == "HYP-040-SOLO-DANCE-NO-SECRET-CHARGE-CAP":
        toggles.append("--launch-mode {derived_all,derived_prepared_only,derived_with_hyp040,none}")
    return toggles


def generate_standard_suite(output_dir: Path = APLS_DIR, mapping_path: Path = PHASE7_DIR / "mapping.json") -> dict[str, Any]:
    """Generate all 5 standard strategy .simc files and machine-readable mapping.json."""
    policy, policy_digest = load_and_verify_frozen_policy()
    mech010 = verify_mech010_build_guard(policy)

    output_dir.mkdir(parents=True, exist_ok=True)
    strategies_meta: dict[str, Any] = {}

    for name, cfg in PRESET_CONFIGS.items():
        lines, active = build_apl_lines(policy, cfg)
        rendered = render_simc_profile(cfg, lines, policy_digest=policy_digest, active_rules=active)
        out_path = output_dir / f"{name}.simc"
        out_path.write_text(rendered, encoding="utf-8")

        marker_map = compute_simc_marker_assignment(lines)
        folded_count = sum(1 for m in marker_map if m["marker_folded"])
        prov_line_counts: dict[str, int] = {}
        for m in marker_map:
            prov_line_counts[m["provenance"]] = prov_line_counts.get(m["provenance"], 0) + 1

        strategies_meta[name] = {
            "profile_path": paths.display(out_path),
            "config": asdict(cfg),
            "active_phase4_rules": sorted(active),
            "executable_apl_lines": len(lines) if cfg.fallback_mode != "community_baseline" else UPSTREAM_COMMUNITY_EXECUTABLE_LINES,
            "simc_marker_cap": 86,
            "predicted_folded_lines_separate_stats": folded_count,
            "line_counts_by_provenance": dict(sorted(prov_line_counts.items())),
            "lines": marker_map,
        }

    mapping_payload = {
        "schema_version": "1.0.0",
        "phase": "Phase 7 (Issue #35)",
        "frozen_policy": {
            "path": paths.display(FROZEN_POLICY_PATH),
            "policy_id": policy["policy_id"],
            "policy_version": policy["policy_version"],
            "freeze_status": policy["freeze_status"],
            "sha256": policy_digest,
        },
        "simc_environment": {
            "version": SIMC_LOCKED_VERSION,
            "git_commit": SIMC_LOCKED_COMMIT,
            "base_profile": paths.display(DIDADA_BASE_PROFILE),
            "upstream_community_apl_executable_lines": UPSTREAM_COMMUNITY_EXECUTABLE_LINES,
            "separate_stats_marker_cap": 86,
        },
        "mech010_build_guard": mech010,
        "provenance_categories": list(VALID_PROVENANCE_CATEGORIES),
        "rule_catalog": build_rule_mapping_catalog(policy),
        "strategies": strategies_meta,
    }
    paths.write_json(mapping_path, mapping_payload)
    return mapping_payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate Phase 7 SimC APLs from Phase 4 frozen Policy v1.0.0.")
    parser.add_argument(
        "--strategy",
        choices=["all", *PRESET_CONFIGS.keys()],
        default="all",
        help="Generate all standard strategies + mapping.json, or a single custom strategy",
    )
    parser.add_argument("--output", default=None, help="Output .simc path when generating a single custom strategy")
    parser.add_argument("--launch-mode", choices=["derived_all", "derived_prepared_only", "derived_with_hyp040", "none"], default=None)
    parser.add_argument("--full-cp-prep", choices=["on", "after_secret_only", "off", "always_prep"], default=None)
    parser.add_argument("--secret-priority", choices=["default", "below_coup", "early_only", "off"], default=None)
    parser.add_argument("--double-dance", choices=["derived", "off", "wait_full_cp"], default=None)
    parser.add_argument("--gcd060", choices=["on", "off"], default=None)
    parser.add_argument("--realtime-secret-ready", choices=["on", "off"], default=None)
    parser.add_argument("--realtime-gcd030-remains", choices=["on", "off"], default=None)
    parser.add_argument("--gcd030-candidate", choices=["st_shadowstrike_aoe_storm", "shadowstrike", "shuriken_storm", "silent_storm_shuriken"], default=None)
    parser.add_argument("--gcd035-candidate", choices=["st_shadowstrike_aoe_storm", "shadowstrike", "shuriken_storm", "silent_storm_shuriken"], default=None)
    parser.add_argument("--gcd045-candidate", choices=["eviscerate", "black_powder"], default=None)
    parser.add_argument("--guard-fallback", choices=["on", "off"], default=None)
    parser.add_argument("--community-offgcd-fallback", choices=["auto", "uncovered_only", "always"], default=None)
    parser.add_argument("--enable-rule", action="append", default=[], help="Explicitly enable a Phase 4 rule_id")
    parser.add_argument("--disable-rule", action="append", default=[], help="Explicitly disable a Phase 4 rule_id")
    parser.add_argument("--iterations", type=int, default=None)
    parser.add_argument("--max-time", type=int, default=None)
    parser.add_argument("--target-health", type=int, default=None)
    parser.add_argument("--desired-targets", type=int, default=None)
    parser.add_argument("--separate-stats", type=int, choices=[0, 1], default=None)
    args = parser.parse_args(argv)

    if args.strategy == "all" and not any([
        args.output,
        args.launch_mode,
        args.full_cp_prep,
        args.secret_priority,
        args.double_dance,
        args.gcd060,
        args.realtime_secret_ready,
        args.realtime_gcd030_remains,
        args.gcd030_candidate,
        args.gcd035_candidate,
        args.gcd045_candidate,
        args.guard_fallback,
        args.community_offgcd_fallback,
        args.enable_rule,
        args.disable_rule,
    ]):
        mapping = generate_standard_suite()
        summary = {
            name: {
                "profile_path": meta["profile_path"],
                "executable_apl_lines": meta["executable_apl_lines"],
                "predicted_folded_lines": meta["predicted_folded_lines_separate_stats"],
                "line_counts_by_provenance": meta["line_counts_by_provenance"],
            }
            for name, meta in mapping["strategies"].items()
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0

    if args.strategy == "all":
        raise SystemExit("Pass a specific --strategy when overriding ablation flags or --output.")

    policy, digest = load_and_verify_frozen_policy()
    verify_mech010_build_guard(policy)

    base = PRESET_CONFIGS[args.strategy]
    overrides = asdict(base)
    if args.launch_mode is not None:
        overrides["launch_mode"] = args.launch_mode
    if args.full_cp_prep is not None:
        overrides["full_cp_prep"] = args.full_cp_prep
    if args.secret_priority is not None:
        overrides["secret_priority"] = args.secret_priority
    if args.double_dance is not None:
        overrides["double_dance"] = args.double_dance
    if args.gcd060 is not None:
        overrides["gcd060"] = args.gcd060
    if args.realtime_secret_ready is not None:
        overrides["realtime_secret_ready"] = args.realtime_secret_ready == "on"
    if args.realtime_gcd030_remains is not None:
        overrides["realtime_gcd030_remains"] = args.realtime_gcd030_remains == "on"
    if args.gcd030_candidate is not None:
        overrides["gcd030_candidate"] = args.gcd030_candidate
    if args.gcd035_candidate is not None:
        overrides["gcd035_candidate"] = args.gcd035_candidate
    if args.gcd045_candidate is not None:
        overrides["gcd045_candidate"] = args.gcd045_candidate
    if args.guard_fallback is not None:
        overrides["guard_fallback"] = args.guard_fallback == "on"
    if args.community_offgcd_fallback is not None:
        overrides["community_offgcd_fallback"] = args.community_offgcd_fallback
    if args.enable_rule:
        overrides["enable_rules"] = tuple(args.enable_rule)
    if args.disable_rule:
        overrides["disable_rules"] = tuple(args.disable_rule)
    if args.iterations is not None:
        overrides["iterations"] = args.iterations
    if args.max_time is not None:
        overrides["max_time"] = args.max_time
    if args.target_health is not None:
        overrides["target_health"] = args.target_health
        overrides["fixed_time"] = False
    if args.desired_targets is not None:
        overrides["desired_targets"] = args.desired_targets
    if args.separate_stats is not None:
        overrides["separate_stats_by_actions"] = args.separate_stats

    cfg = AplConfig(**overrides)
    lines, active = build_apl_lines(policy, cfg)
    rendered = render_simc_profile(cfg, lines, policy_digest=digest, active_rules=active)
    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(rendered, encoding="utf-8")
        print(f"Wrote {out_path} ({len(lines)} executable APL lines)")
    else:
        sys.stdout.write(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
