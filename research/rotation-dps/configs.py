#!/usr/bin/env python3
"""Phase 8 experiment matrix, controlled-variable APL builders, and provenance tags.

Pure Python 3.10+ standard library. Reuses Phase 7's ``generate_apl.py`` without
modifying Phase 4 frozen rules, Phase 5B replay results, or Phase 7 artifacts.
Every simulation-only hypothesis added for Phase 8 ablations is explicitly tagged
with ``provenance="simulation_experiment_hypothesis"`` and NEVER masquerades as
log-verified empirical theory.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
import importlib.util
from pathlib import Path
import sys
from typing import Any

_BOOTSTRAP_ROOT = Path(__file__).resolve().parents[2]
if str(_BOOTSTRAP_ROOT) not in sys.path:
    sys.path.insert(0, str(_BOOTSTRAP_ROOT))

from battle_analysis import paths  # noqa: E402


def load_phase7_modules() -> tuple[Any, Any]:
    """Load Phase 7 generate_apl and verify_parity cleanly (Python 3.10-3.14 safe)."""
    phase7_dir = paths.REPO_ROOT / "research" / "rotation-apl"

    def _load(mod_name: str, file_path: Path) -> Any:
        if mod_name in sys.modules:
            return sys.modules[mod_name]
        spec = importlib.util.spec_from_file_location(mod_name, str(file_path))
        if spec is None or spec.loader is None:
            raise RuntimeError(f"Unable to load {file_path}")
        mod = importlib.util.module_from_spec(spec)
        sys.modules[mod_name] = mod
        spec.loader.exec_module(mod)
        return mod

    gen = _load("phase7_generate_apl", phase7_dir / "generate_apl.py")
    vp = _load("phase7_verify_parity", phase7_dir / "verify_parity.py")
    return gen, vp


# ---------------------------------------------------------------------------
# Controlled Experiment Protocol Constants
# ---------------------------------------------------------------------------

PRIMARY_SEED = 20261206
REPLICATION_SEEDS: tuple[int, ...] = (20261213, 20261220)
BENCHMARK_SEEDS: tuple[int, ...] = (PRIMARY_SEED, *REPLICATION_SEEDS)
EXPLORATION_SEED = 20261299
CONFIRMATION_SEEDS: tuple[int, ...] = (PRIMARY_SEED, 20261213)

FORMAL_ITERATIONS = 1001  # 1 warmup + 1,000 effective iterations under threads=1, deterministic=1
EXPLORATION_ITERATIONS = 501  # 1 warmup + 500 effective iterations for exploration sweeps

SCENARIO_240S = {
    "scenario_id": "fixed_240s",
    "label": "固定 240 秒单目标战斗",
    "fixed_time": True,
    "max_time": 240,
    "target_health": None,
}

# max_time=2400 ensures:
#   (1) hard cutoff = 4800s (far above A0's ~1,650s max TTK -> zero timeout truncation),
#   (2) fight_remains stays >20 throughout real kills so community APL does not trigger
#       premature execute-window cooldown dumps (verified bit-identical for max_time in 600..2400).
SCENARIO_100M_HP = {
    "scenario_id": "fixed_100m_hp",
    "label": "固定一亿血量单目标战斗",
    "fixed_time": False,
    "max_time": 2400,
    "target_health": 100_000_000,
}

# Provenance extension for Phase 8 simulation hypotheses
SIM_HYP_PROVENANCE = "simulation_experiment_hypothesis"


@dataclass(frozen=True)
class ExperimentSpec:
    """Definition of one Phase 8 benchmark or ablation experiment arm."""

    exp_id: str
    group: str  # "benchmark" | "exp_a" | "exp_b" | "exp_c" | "exp_d" | "exp_e" | "exp_f" | "exp_g"
    label: str
    description: str
    builder_kind: str  # "phase7_preset" | "phase7_custom" | "phase8_variant" | "isolated_factorial"
    provenance_note: str
    ref_exp_id: str | None = None  # Primary comparison reference within group
    run_100m: bool = True
    params: dict[str, Any] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Custom APL Builders (extending Phase 7 without touching Phase 7 files)
# ---------------------------------------------------------------------------

def _spec_line(gen: Any, **kwargs: Any) -> Any:
    return gen.AplLineSpec(**kwargs)


def _rebuild_coverage_guard(gen: Any, lines: list[Any]) -> list[Any]:
    """Recompute variable.research_gcd_covered after mutating p2_research_gcd lines."""
    gcd_lines = [l for l in lines if l.action_list == "p2_research_gcd" and l.coverage_condition]
    cov_expr = "|".join(f"({l.coverage_condition})" for l in gcd_lines)
    updated: list[Any] = []
    for l in lines:
        if l.action_list == "default" and l.action == "variable" and l.expr.startswith("variable,name=research_gcd_covered,"):
            if cov_expr:
                updated.append(replace(l, expr=f"variable,name=research_gcd_covered,value={cov_expr}"))
            else:
                updated.append(replace(l, expr="variable,name=research_gcd_covered,value=0"))
        else:
            updated.append(l)
    return updated


def _build_phase8_variant_lines(
    gen: Any,
    policy: dict[str, Any],
    base_cfg: Any,
    variant_ops: dict[str, Any],
) -> tuple[list[Any], set[str]]:
    """Apply well-scoped, explicitly tagged Phase 8 simulation hypothesis mutations."""
    lines, active = gen.build_apl_lines(policy, base_cfg)

    # 1. Experiment A: custom GCD-030 remaining shadow_dance time threshold
    if "gcd030_min_remains" in variant_ops:
        min_rem = variant_ops["gcd030_min_remains"]
        mutated: list[Any] = []
        for l in lines:
            if l.rule_id == "GCD-030-DANCE-FULL-CP-PREP-AFTER-SECRET":
                if min_rem is None or min_rem <= 0:
                    new_expr = l.expr.replace("&buff.shadow_dance.remains>=2", "")
                    new_cond = l.condition.replace("&buff.shadow_dance.remains>=2", "") if l.condition else None
                    new_cov = l.coverage_condition.replace("&buff.shadow_dance.remains>=2", "") if l.coverage_condition else None
                    tag = "simulation_experiment_hypothesis:gcd030_no_remains_guard"
                else:
                    rem_str = f"{min_rem:g}"
                    new_expr = l.expr.replace("buff.shadow_dance.remains>=2", f"buff.shadow_dance.remains>={rem_str}")
                    new_cond = l.condition.replace("buff.shadow_dance.remains>=2", f"buff.shadow_dance.remains>={rem_str}") if l.condition else None
                    new_cov = l.coverage_condition.replace("buff.shadow_dance.remains>=2", f"buff.shadow_dance.remains>={rem_str}") if l.coverage_condition else None
                    tag = f"simulation_experiment_hypothesis:gcd030_remains>={rem_str}"
                mutated.append(
                    replace(
                        l,
                        expr=new_expr,
                        condition=new_cond,
                        coverage_condition=new_cov,
                        sub_provenance=[s for s in l.sub_provenance if not s.startswith("realtime_semantic_refinement_hypothesis")] + [tag],
                        comment=f"[GCD-030][{tag}] custom dance remains threshold",
                    )
                )
            else:
                mutated.append(l)
        lines = _rebuild_coverage_guard(gen, mutated)

    # 2. Experiment C: modify GCD-060 to require shadow_techniques >= 5
    if variant_ops.get("gcd060_require_sht5"):
        mutated = []
        for l in lines:
            if l.rule_id == "GCD-060-ORDINARY-FULL-CP-PRIME-EDGE4":
                extra = "&buff.shadow_techniques.stack>=5"
                mutated.append(
                    replace(
                        l,
                        expr=l.expr + extra,
                        condition=(l.condition + extra) if l.condition else None,
                        coverage_condition=(l.coverage_condition + extra) if l.coverage_condition else None,
                        provenance=SIM_HYP_PROVENANCE,
                        sub_provenance=list(l.sub_provenance) + ["simulation_experiment_hypothesis:gcd060_add_sht5"],
                        mapping_fidelity="approximation",
                        comment="[GCD-060-MOD][simulation_experiment_hypothesis] ordinary full CP !art edge=4 + sht>=5 -> backstab",
                    )
                )
            else:
                mutated.append(l)
        lines = _rebuild_coverage_guard(gen, mutated)

    # 3. Experiment C: standalone anti-deadlock prep rule (with GCD-060 OFF)
    antideadlock_mode = variant_ops.get("antideadlock_prep")
    if antideadlock_mode:
        if antideadlock_mode == "cd_ready_sht5":
            c_ad = (
                f"combo_points=cp_max_spend&!buff.shadow_dance.up&!buff.shadow_blades.up"
                f"&{gen.EXPR_NOT_NON_DANCE_STEALTH}&!buff.ancient_arts.up"
                f"&buff.shadow_techniques.stack>=5"
                f"&(cooldown.shadow_blades.ready|cooldown.secret_technique.ready)&active_enemies=1"
            )
            tag = "anti_deadlock_cd_ready_sht5"
            note = "[SIM-AD-01][simulation_experiment_hypothesis] anti-deadlock burst prep when blades/secret ready & sht>=5"
        elif antideadlock_mode == "any_sht5":
            c_ad = (
                f"combo_points=cp_max_spend&!buff.shadow_dance.up&!buff.shadow_blades.up"
                f"&{gen.EXPR_NOT_NON_DANCE_STEALTH}&!buff.ancient_arts.up"
                f"&buff.shadow_techniques.stack>=5&active_enemies=1"
            )
            tag = "anti_deadlock_any_sht5"
            note = "[SIM-AD-02][simulation_experiment_hypothesis] ordinary full CP !art sht>=5 -> backstab (independent of edge)"
        elif antideadlock_mode == "hold_for_art_cd_ready":
            c_ad = (
                f"combo_points=cp_max_spend&!buff.shadow_dance.up&!buff.shadow_blades.up"
                f"&{gen.EXPR_NOT_NON_DANCE_STEALTH}&!buff.ancient_arts.up"
                f"&(cooldown.shadow_blades.ready|cooldown.secret_technique.ready)&active_enemies=1"
            )
            tag = "anti_deadlock_hold_for_art_cd_ready"
            note = "[SIM-AD-03][simulation_experiment_hypothesis] bank CP at 7CP with backstab until ancient_arts procs when blades/secret ready"
        else:
            raise ValueError(f"Unknown antideadlock_prep mode: {antideadlock_mode!r}")

        ad_spec = _spec_line(
            gen,
            action_list="p2_research_gcd",
            expr=f"backstab,if={c_ad}",
            action="backstab",
            rule_id=f"SIM-HYP-{tag.upper()}",
            provenance=SIM_HYP_PROVENANCE,
            sub_provenance=[tag],
            scope="core_gcd",
            mapping_fidelity="approximation",
            comment=note,
            condition=c_ad,
            coverage_condition=c_ad,
        )
        # Insert right before GCD-062 (same priority slot as GCD-060)
        inserted = False
        mutated = []
        for l in lines:
            if not inserted and l.rule_id == "GCD-062-ORDINARY-FULL-CP-CHAIN-EVIS":
                mutated.append(ad_spec)
                inserted = True
            mutated.append(l)
        if not inserted:
            # Append at end of p2_research_gcd
            last_gcd_idx = max((i for i, l in enumerate(mutated) if l.action_list == "p2_research_gcd"), default=len(mutated) - 1)
            mutated.insert(last_gcd_idx + 1, ad_spec)
        lines = _rebuild_coverage_guard(gen, mutated)

    # 4. Experiment D: cooldown reservation guard on solo dance (CD-030 / CD-035)
    reserve_expr = variant_ops.get("solo_dance_reserve_expr")
    reserve_label = variant_ops.get("solo_dance_reserve_label", "blades_reserve")
    if reserve_expr:
        mutated = []
        for l in lines:
            if l.rule_id in ("CD-030-SOLO-DANCE-SECRET-PREPARED", "CD-035-SOLO-DANCE-SECRET-LOW-CP-PREMED"):
                extra = f"&({reserve_expr})"
                mutated.append(
                    replace(
                        l,
                        expr=l.expr + extra,
                        condition=(l.condition + extra) if l.condition else None,
                        provenance=SIM_HYP_PROVENANCE,
                        sub_provenance=list(l.sub_provenance) + [f"simulation_experiment_hypothesis:{reserve_label}"],
                        mapping_fidelity="approximation",
                        comment=f"[{l.rule_id}][simulation_experiment_hypothesis:{reserve_label}] solo dance with blades reservation",
                    )
                )
            else:
                mutated.append(l)
        lines = mutated

    # 5. Experiment D: alternate second-dance bridge waiting rule (wait_cp_or_energy / wait_any_cp_ready)
    if variant_ops.get("bridge_wait_mode") == "wait_full_cp_only":
        mutated = []
        for l in lines:
            if l.rule_id == "CD-020-MAJOR-SECOND-DANCE-BRIDGE":
                extra = "&(combo_points=cp_max_spend|buff.shadow_blades.remains<=6)"
                mutated.append(
                    replace(
                        l,
                        expr=l.expr + extra,
                        condition=(l.condition + extra) if l.condition else None,
                        provenance=SIM_HYP_PROVENANCE,
                        sub_provenance=list(l.sub_provenance) + ["simulation_experiment_hypothesis:bridge_wait_full_cp_only"],
                        mapping_fidelity="approximation",
                        comment="[CD-020][simulation_experiment_hypothesis] wait for 7 CP (not requiring art) or blades<=6s",
                    )
                )
            else:
                mutated.append(l)
        lines = mutated

    return lines, active


def _build_isolated_factorial_lines(
    gen: Any,
    policy: dict[str, Any],
    *,
    cd_mode: str,
    gcd_mode: str,
    cfg_overrides: dict[str, Any] | None = None,
    variant_ops: dict[str, Any] | None = None,
) -> tuple[list[Any], set[str]]:
    """Build clean Experiment E factorial APL with hoisted Cooldown Layer + decoupled Core GCD Layer.

    ``cd_mode``:
      - ``"none"``: no cooldown launcher
      - ``"derived"``: Phase 7 p1_launch_hyp (CD-010/020/030/035)
      - ``"derived_res"``: Phase 8 simulation hypothesis (CD-010/020/030 + blades reservation)
      - ``"comm_core_cds"``: verbatim community Blades + Dance + Trinkets ONLY (no potion/vanish/shadowmeld/goremaw)
      - ``"comm_core_plus_potion"``: comm_core_cds + verbatim community potion
      - ``"comm_offgcd_all"``: verbatim community race + item + off-GCD cds (Blades/Dance/Vanish/Shadowmeld, NO Goremaw)
      - ``"comm_full_cds"``: verbatim community race + item + ALL z_comm_cds (including Goremaw's Bite)

    ``gcd_mode``:
      - ``"naive_min_only"``: 4-line minimal GCD (no Secret Technique, no research rules)
      - ``"naive_min_plus_secret"``: 5-line minimal GCD (basic dance Secret Technique + 4-line minimal)
      - ``"research_min_fb"``: Phase 4 15 empirical GCD rules + 4-line minimal fallback
      - ``"research_comm_fb"``: Phase 4 15 empirical GCD rules + verbatim community GCD fallback (no CD duplication)
      - ``"community_gcd"``: verbatim community GCD (apex prep + finish + build + fill)
    """
    overrides = dict(cfg_overrides or {})
    vops = dict(variant_ops or {})
    needs_comm_vars = cd_mode.startswith("comm_") or gcd_mode in ("research_comm_fb", "community_gcd")

    lines: list[Any] = []
    active_rules: set[str] = set()

    # 1. Precombat
    if needs_comm_vars:
        for expr in gen.COMMUNITY_PRECOMBAT_LINES:
            act = expr.split(",", 1)[0]
            prov = "known_mechanic" if act in ("apply_poison", "snapshot_stats", "stealth") else "community_fallback"
            lines.append(_spec_line(gen, action_list="precombat", expr=expr, action=act, rule_id=None, provenance=prov, scope="precombat", mapping_fidelity="verbatim_community" if prov == "community_fallback" else "exact"))
    else:
        for act in ("apply_poison", "snapshot_stats", "stealth"):
            lines.append(_spec_line(gen, action_list="precombat", expr=act, action=act, rule_id=None, provenance="known_mechanic", scope="precombat", mapping_fidelity="exact"))

    # 2. Build research GCD lines (if needed) via Phase 7 generator so rules stay 100% faithful
    research_gcd_lines: list[Any] = []
    if gcd_mode in ("research_min_fb", "research_comm_fb"):
        base_cfg = gen.AplConfig(
            strategy_name="isolated_helper",
            fallback_mode="minimal",
            launch_mode="none",
            **overrides,
        )
        if vops:
            tmp_lines, tmp_active = _build_phase8_variant_lines(gen, policy, base_cfg, vops)
        else:
            tmp_lines, tmp_active = gen.build_apl_lines(policy, base_cfg)
        research_gcd_lines = [l for l in tmp_lines if l.action_list == "p2_research_gcd"]
        active_rules.update(tmp_active)

    # 3. Build Cooldown Layer sublists
    cd_sublists: list[str] = []
    cd_lines: list[Any] = []
    if cd_mode == "none":
        pass
    elif cd_mode in ("derived", "derived_res"):
        lmode = "derived_all" if cd_mode == "derived" else "derived_prepared_only"
        d_cfg = gen.AplConfig(strategy_name="isolated_cd", fallback_mode="minimal", launch_mode=lmode)
        d_vops = {}
        if cd_mode == "derived_res":
            d_vops["solo_dance_reserve_expr"] = vops.get(
                "solo_dance_reserve_expr",
                "cooldown.shadow_blades.remains>=25-cooldown.secret_technique.duration",
            )
            d_vops["solo_dance_reserve_label"] = vops.get("solo_dance_reserve_label", "blades_reserve_dynamic")
        tmp_lines, tmp_active = _build_phase8_variant_lines(gen, policy, d_cfg, d_vops)
        cd_lines = [l for l in tmp_lines if l.action_list == "p1_launch_hyp"]
        active_rules.update(r for r in tmp_active if r.startswith(("CD-", "HYP-040")))
        cd_sublists = ["p1_launch_hyp"]
    elif cd_mode in ("comm_core_cds", "comm_core_plus_potion", "comm_offgcd_all", "comm_full_cds"):
        # Hoisted community cooldown lists using `p1_comm_*` so they run BEFORE any GCD list
        if cd_mode in ("comm_offgcd_all", "comm_full_cds"):
            cd_sublists.append("p1_comm_race")
            for expr in gen.COMMUNITY_SUBLISTS["z_comm_race"]:
                cd_lines.append(_spec_line(gen, action_list="p1_comm_race", expr=expr, action=expr.split(",", 1)[0], rule_id=None, provenance="community_fallback", sub_provenance=["isolated_cd:z_comm_race"], scope="cooldown_launch", mapping_fidelity="verbatim_community"))

        # Item list
        cd_sublists.append("p1_comm_item")
        for expr in gen.COMMUNITY_SUBLISTS["z_comm_item"]:
            act = expr.split(",", 1)[0]
            if cd_mode == "comm_core_cds" and act == "potion":
                continue
            cd_lines.append(_spec_line(gen, action_list="p1_comm_item", expr=expr, action=act, rule_id=None, provenance="community_fallback", sub_provenance=["isolated_cd:z_comm_item"], scope="cooldown_launch", mapping_fidelity="verbatim_community"))

        # CDs list
        cd_sublists.append("p1_comm_cds")
        for expr in gen.COMMUNITY_SUBLISTS["z_comm_cds"]:
            act = expr.split(",", 1)[0]
            if cd_mode in ("comm_core_cds", "comm_core_plus_potion") and act in ("goremaws_bite", "vanish", "shadowmeld"):
                continue
            if cd_mode == "comm_offgcd_all" and act == "goremaws_bite":
                continue
            cd_lines.append(_spec_line(gen, action_list="p1_comm_cds", expr=expr, action=act, rule_id=None, provenance="community_fallback", sub_provenance=["isolated_cd:z_comm_cds"], scope="cooldown_launch", mapping_fidelity="verbatim_community"))
    else:
        raise ValueError(f"Unsupported cd_mode: {cd_mode!r}")

    # 4. Default dispatcher
    if needs_comm_vars:
        for expr in gen.COMMUNITY_DEFAULT_VAR_LINES:
            lines.append(_spec_line(gen, action_list="default", expr=expr, action="variable", rule_id=None, provenance="community_fallback", sub_provenance=["community_state_var"], scope="dispatch", mapping_fidelity="verbatim_community"))

    guard_fb = overrides.get("guard_fallback", True)
    if guard_fb and research_gcd_lines:
        cov_expr = "|".join(f"({l.coverage_condition})" for l in research_gcd_lines if l.coverage_condition)
        lines.append(_spec_line(gen, action_list="default", expr=f"variable,name=research_gcd_covered,value={cov_expr}", action="variable", rule_id=None, provenance="known_mechanic", sub_provenance=["fallback_isolation_guard"], scope="dispatch", mapping_fidelity="exact"))

    lines.append(_spec_line(gen, action_list="default", expr="stealth", action="stealth", rule_id=None, provenance="known_mechanic", scope="dispatch", mapping_fidelity="exact"))

    # Hoisted cooldown calls (ALWAYS run BEFORE GCD!)
    for sub in cd_sublists:
        prov = "derived_launch_policy" if sub == "p1_launch_hyp" else "community_fallback"
        lines.append(_spec_line(gen, action_list="default", expr=f"call_action_list,name={sub}", action="call_action_list", rule_id=None, provenance=prov, scope="dispatch", mapping_fidelity="exact"))

    # Core GCD dispatch
    if gcd_mode in ("naive_min_only", "naive_min_plus_secret"):
        lines.append(_spec_line(gen, action_list="default", expr="call_action_list,name=p2_naive_gcd", action="call_action_list", rule_id=None, provenance="minimal_fallback", scope="dispatch", mapping_fidelity="fallback"))
    elif gcd_mode == "research_min_fb":
        lines.append(_spec_line(gen, action_list="default", expr="call_action_list,name=p2_research_gcd", action="call_action_list", rule_id=None, provenance="empirical_log", scope="dispatch", mapping_fidelity="exact"))
        fb_call = "call_action_list,name=p3_fallback_min,if=!variable.research_gcd_covered" if guard_fb else "call_action_list,name=p3_fallback_min"
        lines.append(_spec_line(gen, action_list="default", expr=fb_call, action="call_action_list", rule_id=None, provenance="minimal_fallback", scope="dispatch", mapping_fidelity="fallback"))
    elif gcd_mode == "research_comm_fb":
        lines.append(_spec_line(gen, action_list="default", expr="call_action_list,name=p2_research_gcd", action="call_action_list", rule_id=None, provenance="empirical_log", scope="dispatch", mapping_fidelity="exact"))
        fb_call = "call_action_list,name=z_comm_gcd,if=!variable.research_gcd_covered" if guard_fb else "call_action_list,name=z_comm_gcd"
        lines.append(_spec_line(gen, action_list="default", expr=fb_call, action="call_action_list", rule_id=None, provenance="community_fallback", scope="dispatch", mapping_fidelity="fallback"))
    elif gcd_mode == "community_gcd":
        lines.append(_spec_line(gen, action_list="default", expr="call_action_list,name=z_comm_gcd", action="call_action_list", rule_id=None, provenance="community_fallback", scope="dispatch", mapping_fidelity="verbatim_community"))
    else:
        raise ValueError(f"Unsupported gcd_mode: {gcd_mode!r}")

    # Append cooldown sublists & research GCD
    lines.extend(cd_lines)
    lines.extend(research_gcd_lines)

    # 5. Append GCD / fallback sublists
    if gcd_mode in ("naive_min_only", "naive_min_plus_secret"):
        if gcd_mode == "naive_min_plus_secret":
            lines.append(_spec_line(gen, action_list="p2_naive_gcd", expr="secret_technique,if=combo_points>=cp_max_spend&buff.shadow_dance.up", action="secret_technique", rule_id=None, provenance="minimal_fallback", sub_provenance=["naive_secret_baseline"], scope="core_gcd", mapping_fidelity="fallback"))
        lines.extend([
            _spec_line(gen, action_list="p2_naive_gcd", expr="coup_de_grace,if=combo_points>=cp_max_spend&buff.escalating_blade.stack=4", action="coup_de_grace", rule_id=None, provenance="minimal_fallback", scope="core_gcd", mapping_fidelity="fallback"),
            _spec_line(gen, action_list="p2_naive_gcd", expr="eviscerate,if=combo_points>=cp_max_spend", action="eviscerate", rule_id=None, provenance="minimal_fallback", scope="core_gcd", mapping_fidelity="fallback"),
            _spec_line(gen, action_list="p2_naive_gcd", expr=f"shadowstrike,if=combo_points<cp_max_spend&(buff.shadow_dance.up|{gen.EXPR_NON_DANCE_STEALTH})", action="shadowstrike", rule_id=None, provenance="minimal_fallback", scope="core_gcd", mapping_fidelity="fallback"),
            _spec_line(gen, action_list="p2_naive_gcd", expr=f"backstab,if=combo_points<cp_max_spend&!buff.shadow_dance.up&{gen.EXPR_NOT_NON_DANCE_STEALTH}", action="backstab", rule_id=None, provenance="minimal_fallback", scope="core_gcd", mapping_fidelity="fallback"),
        ])
    elif gcd_mode == "research_min_fb":
        lines.extend([
            _spec_line(gen, action_list="p3_fallback_min", expr="coup_de_grace,if=combo_points>=cp_max_spend&buff.escalating_blade.stack=4", action="coup_de_grace", rule_id=None, provenance="minimal_fallback", scope="fallback", mapping_fidelity="fallback"),
            _spec_line(gen, action_list="p3_fallback_min", expr="eviscerate,if=combo_points>=cp_max_spend", action="eviscerate", rule_id=None, provenance="minimal_fallback", scope="fallback", mapping_fidelity="fallback"),
            _spec_line(gen, action_list="p3_fallback_min", expr=f"shadowstrike,if=combo_points<cp_max_spend&(buff.shadow_dance.up|{gen.EXPR_NON_DANCE_STEALTH})", action="shadowstrike", rule_id=None, provenance="minimal_fallback", scope="fallback", mapping_fidelity="fallback"),
            _spec_line(gen, action_list="p3_fallback_min", expr=f"backstab,if=combo_points<cp_max_spend&!buff.shadow_dance.up&{gen.EXPR_NOT_NON_DANCE_STEALTH}", action="backstab", rule_id=None, provenance="minimal_fallback", scope="fallback", mapping_fidelity="fallback"),
        ])
    elif gcd_mode in ("research_comm_fb", "community_gcd"):
        # Verbatim community GCD lines from z_comm_entry (excluding the 3 hoisted CD calls)
        for expr in gen.COMMUNITY_SUBLISTS["z_comm_entry"]:
            if expr.startswith("call_action_list,name=z_comm_") and any(k in expr for k in ("z_comm_race", "z_comm_item", "z_comm_cds")):
                continue
            lines.append(_spec_line(gen, action_list="z_comm_gcd", expr=expr, action=expr.split(",", 1)[0], rule_id=None, provenance="community_fallback", sub_provenance=["verbatim_community_gcd"], scope="fallback" if gcd_mode == "research_comm_fb" else "core_gcd", mapping_fidelity="verbatim_community"))
        for alist_name in ("z_comm_build", "z_comm_fill", "z_comm_finish"):
            for expr in gen.COMMUNITY_SUBLISTS[alist_name]:
                lines.append(_spec_line(gen, action_list=alist_name, expr=expr, action=expr.split(",", 1)[0], rule_id=None, provenance="community_fallback", sub_provenance=[f"verbatim_community_gcd:{alist_name}"], scope="fallback" if gcd_mode == "research_comm_fb" else "core_gcd", mapping_fidelity="verbatim_community"))

    return lines, active_rules


def _ensure_max_time_on_fixed_hp(prof: str, scenario: dict[str, Any]) -> str:
    """Ensure max_time is explicitly emitted for fixed-HP profiles (generate_apl omits it on target_health)."""
    if scenario.get("target_health") is None:
        return prof
    marker = f"override.target_health={scenario['target_health']}"
    if "max_time=" not in prof and marker in prof:
        return prof.replace(marker, f"{marker}\nmax_time={scenario['max_time']}", 1)
    return prof


def render_experiment_profile(
    gen: Any,
    policy: dict[str, Any],
    policy_digest: str,
    spec: ExperimentSpec,
    *,
    scenario: dict[str, Any],
    iterations: int,
    seed: int,
) -> tuple[str, list[dict[str, Any]], int, set[str]]:
    """Build and render the exact SimC .simc profile for an ExperimentSpec."""
    sc_kwargs = {
        "fixed_time": scenario["fixed_time"],
        "max_time": scenario["max_time"],
        "target_health": scenario["target_health"],
        "iterations": iterations,
        "seed": seed,
        "separate_stats_by_actions": 1,
    }

    if spec.builder_kind == "phase7_preset":
        preset_name = spec.params["preset"]
        cfg = replace(gen.PRESET_CONFIGS[preset_name], strategy_name=spec.exp_id, **sc_kwargs)
        lines, active = gen.build_apl_lines(policy, cfg)
        prof = _ensure_max_time_on_fixed_hp(
            gen.render_simc_profile(cfg, lines, policy_digest=policy_digest, active_rules=active),
            scenario,
        )
        if cfg.fallback_mode == "community_baseline":
            return prof, [], gen.UPSTREAM_COMMUNITY_EXECUTABLE_LINES, active
        return prof, gen.compute_simc_marker_assignment(lines), len(lines), active

    if spec.builder_kind == "phase7_custom":
        base_preset = spec.params["base_preset"]
        overrides = dict(spec.params.get("overrides", {}))
        cfg = replace(gen.PRESET_CONFIGS[base_preset], strategy_name=spec.exp_id, **overrides, **sc_kwargs)
        lines, active = gen.build_apl_lines(policy, cfg)
        prof = _ensure_max_time_on_fixed_hp(
            gen.render_simc_profile(cfg, lines, policy_digest=policy_digest, active_rules=active),
            scenario,
        )
        return prof, gen.compute_simc_marker_assignment(lines), len(lines), active

    if spec.builder_kind == "phase8_variant":
        base_preset = spec.params["base_preset"]
        overrides = dict(spec.params.get("overrides", {}))
        variant_ops = dict(spec.params.get("variant_ops", {}))
        cfg = replace(gen.PRESET_CONFIGS[base_preset], strategy_name=spec.exp_id, **overrides, **sc_kwargs)
        lines, active = _build_phase8_variant_lines(gen, policy, cfg, variant_ops)
        prof = _ensure_max_time_on_fixed_hp(
            gen.render_simc_profile(cfg, lines, policy_digest=policy_digest, active_rules=active),
            scenario,
        )
        return prof, gen.compute_simc_marker_assignment(lines), len(lines), active

    if spec.builder_kind == "isolated_factorial":
        cfg = gen.AplConfig(
            strategy_name=spec.exp_id,
            fallback_mode="minimal",
            launch_mode="none",
            **sc_kwargs,
        )
        lines, active = _build_isolated_factorial_lines(
            gen,
            policy,
            cd_mode=spec.params["cd_mode"],
            gcd_mode=spec.params["gcd_mode"],
            cfg_overrides=spec.params.get("cfg_overrides"),
            variant_ops=spec.params.get("variant_ops"),
        )
        prof = _ensure_max_time_on_fixed_hp(
            gen.render_simc_profile(cfg, lines, policy_digest=policy_digest, active_rules=active),
            scenario,
        )
        return prof, gen.compute_simc_marker_assignment(lines), len(lines), active

    raise ValueError(f"Unsupported builder_kind: {spec.builder_kind!r}")


# ---------------------------------------------------------------------------
# Complete Formal Experiment Matrix (Benchmarks + Experiments A-G)
# ---------------------------------------------------------------------------

def build_benchmark_specs() -> list[ExperimentSpec]:
    """Section III: The 5 standard strategies from Phase 7."""
    return [
        ExperimentSpec(
            exp_id="B0_community_baseline",
            group="benchmark",
            label="社区默认 APL（基线）",
            description="SimC 内置 ActionPriorityLists/default/rogue_subtlety.simc（53 行，零修改）",
            builder_kind="phase7_preset",
            provenance_note="100% community_fallback",
            ref_exp_id=None,
            params={"preset": "community_baseline"},
        ),
        ExperimentSpec(
            exp_id="B1_empirical_only_minimal",
            group="benchmark",
            label="独立研究规则 + 最小兜底（无主动爆发，A0）",
            description="Phase 4 冻结默认基线（15 empirical_log + 4 known_mechanic）+ 4 行最小兜底，零主动爆发启动",
            builder_kind="phase7_preset",
            provenance_note="empirical_log + minimal_fallback (0 launch hypotheses)",
            ref_exp_id="B0_community_baseline",
            params={"preset": "research_empirical_only_minimal"},
        ),
        ExperimentSpec(
            exp_id="B2_research_minimal",
            group="benchmark",
            label="独立研究规则 + 推导爆发启动 + 最小兜底（策略 A）",
            description="Phase 4 冻结 15 条实证规则 + 推导爆发启动假设 CD-010/020/030/035 + 4 行最小兜底",
            builder_kind="phase7_preset",
            provenance_note="empirical_log + derived_launch_policy + minimal_fallback",
            ref_exp_id="B0_community_baseline",
            params={"preset": "research_minimal_fallback"},
        ),
        ExperimentSpec(
            exp_id="B3_empirical_community",
            group="benchmark",
            label="独立研究规则 + 社区兜底（无推导爆发启动，B0）",
            description="Phase 4 冻结 15 条实证规则 + 100% 完整社区默认 APL 兜底（由社区处理爆发启动与未覆盖态）",
            builder_kind="phase7_preset",
            provenance_note="empirical_log + community_fallback",
            ref_exp_id="B0_community_baseline",
            params={"preset": "research_empirical_community_fallback"},
        ),
        ExperimentSpec(
            exp_id="B4_research_community",
            group="benchmark",
            label="独立研究规则 + 推导爆发启动 + 社区兜底（策略 B）",
            description="Phase 4 冻结 15 条实证规则 + 推导爆发启动假设 CD-010/020/030/035 + 100% 完整社区默认 APL 兜底",
            builder_kind="phase7_preset",
            provenance_note="empirical_log + derived_launch_policy + community_fallback",
            ref_exp_id="B0_community_baseline",
            params={"preset": "research_community_fallback"},
        ),
    ]


def build_exploration_specs() -> list[ExperimentSpec]:
    """Exploration sweeps (run on dedicated EXPLORATION_SEED=20261299 before locking confirmation)."""
    specs: list[ExperimentSpec] = []

    # Exp A exploration: GCD-030 remaining shadow_dance time thresholds on Strategy A & Controlled-CD
    for rem in (0.0, 1.0, 1.5, 2.0, 2.5, 3.0):
        r_tag = f"{rem:g}".replace(".", "p")
        specs.append(
            ExperimentSpec(
                exp_id=f"EXP_EXPL_A_rem_{r_tag}",
                group="explore_a",
                label=f"探索 A：GCD-030 舞余量 >={rem:g}s（策略 A）",
                description=f"探索种子扫描 GCD-030 剩余舞时间阈值 >={rem:g}s",
                builder_kind="phase8_variant",
                provenance_note=f"simulation_experiment_hypothesis:gcd030_remains>={rem:g}",
                ref_exp_id="EXP_EXPL_A_rem_2",
                run_100m=False,
                params={
                    "base_preset": "research_minimal_fallback",
                    "variant_ops": {"gcd030_min_remains": rem},
                },
            )
        )

    # Exp D exploration: Blades reservation threshold sweep on solo dance (CD-030 only, no CD-035)
    for label, expr in (
        ("none", None),
        ("rem10", "cooldown.shadow_blades.remains>=10"),
        ("rem15", "cooldown.shadow_blades.remains>=15"),
        ("rem20", "cooldown.shadow_blades.remains>=20"),
        ("rem25", "cooldown.shadow_blades.remains>=25"),
        ("dyn_sec_dur", "cooldown.shadow_blades.remains>=cooldown.secret_technique.duration"),
        ("dyn_25m_sec", "cooldown.shadow_blades.remains>=25-cooldown.secret_technique.duration"),
        ("rem20_or_2chg", "cooldown.shadow_blades.remains>=20|cooldown.shadow_dance.charges_fractional>=1.7"),
    ):
        specs.append(
            ExperimentSpec(
                exp_id=f"EXP_EXPL_D_res_{label}",
                group="explore_d",
                label=f"探索 D：独立小舞预留条件 {label}（禁 CD-035）",
                description=f"探索种子扫描 CD-030 对暗影之刃的冷却预留条件 ({expr or '无预留'})",
                builder_kind="phase8_variant" if expr else "phase7_custom",
                provenance_note=f"simulation_experiment_hypothesis:{label}" if expr else "derived_launch_policy",
                ref_exp_id="EXP_EXPL_D_res_none",
                run_100m=False,
                params={
                    "base_preset": "research_minimal_fallback",
                    "overrides": {"launch_mode": "derived_prepared_only"},
                    **({"variant_ops": {"solo_dance_reserve_expr": expr, "solo_dance_reserve_label": label}} if expr else {}),
                },
            )
        )

    return specs


def build_ablation_specs() -> list[ExperimentSpec]:
    """Formal confirmation suite for Experiments A through G (independent confirmation seeds)."""
    specs: list[ExperimentSpec] = []

    # =========================================================================
    # Experiment A: Full-CP Prep Strategy (GCD-030, GCD-035)
    # =========================================================================
    # Carrier 1: Strategy A (research_minimal_fallback)
    specs.extend([
        ExperimentSpec(
            exp_id="A1_min_prep_off",
            group="exp_a",
            label="实验 A（策略 A）：关闭满点补生成（GCD-030/035 OFF）",
            description="关闭 GCD-030 与 GCD-035，舞内满点缺诡谋承袭时直接终结",
            builder_kind="phase7_custom",
            provenance_note="empirical_log ablation (full_cp_prep=off)",
            ref_exp_id="B2_research_minimal",
            params={"base_preset": "research_minimal_fallback", "overrides": {"full_cp_prep": "off"}},
        ),
        ExperimentSpec(
            exp_id="A2_min_after_secret_only",
            group="exp_a",
            label="实验 A（策略 A）：仅影分身后补生成（GCD-030 ON, GCD-035 OFF）",
            description="保留 GCD-030（影分身后补生成），关闭 GCD-035（其他舞初补生成）",
            builder_kind="phase7_custom",
            provenance_note="empirical_log ablation (full_cp_prep=after_secret_only)",
            ref_exp_id="B2_research_minimal",
            params={"base_preset": "research_minimal_fallback", "overrides": {"full_cp_prep": "after_secret_only"}},
        ),
        ExperimentSpec(
            exp_id="A3_min_always_prep",
            group="exp_a",
            label="实验 A（策略 A）：全舞段满点补生成（always_prep）",
            description="不论舞早/中/尾段，只要满点且 !ancient_arts 且 sht>=5 即补生成",
            builder_kind="phase7_custom",
            provenance_note="simulation_experiment_hypothesis (full_cp_prep=always_prep)",
            ref_exp_id="B2_research_minimal",
            params={"base_preset": "research_minimal_fallback", "overrides": {"full_cp_prep": "always_prep"}},
        ),
        ExperimentSpec(
            exp_id="A4_min_cand_shuriken_storm",
            group="exp_a",
            label="实验 A（策略 A）：候选生成技改用袖剑风暴",
            description="GCD-030/035 单目标候选落点从 shadowstrike 替换为 shuriken_storm",
            builder_kind="phase7_custom",
            provenance_note="candidate_resolution ablation (shuriken_storm)",
            ref_exp_id="B2_research_minimal",
            params={
                "base_preset": "research_minimal_fallback",
                "overrides": {"gcd030_candidate": "shuriken_storm", "gcd035_candidate": "shuriken_storm"},
            },
        ),
        ExperimentSpec(
            exp_id="A5_min_cand_silent_storm",
            group="exp_a",
            label="实验 A（策略 A）：静默风暴时用袖剑风暴补生成",
            description="GCD-030/035 候选落点在 silent_storm 在场时用 shuriken_storm，否则 shadowstrike",
            builder_kind="phase7_custom",
            provenance_note="candidate_resolution ablation (silent_storm_shuriken)",
            ref_exp_id="B2_research_minimal",
            params={
                "base_preset": "research_minimal_fallback",
                "overrides": {"gcd030_candidate": "silent_storm_shuriken", "gcd035_candidate": "silent_storm_shuriken"},
            },
        ),
        ExperimentSpec(
            exp_id="A6_min_rem_0s",
            group="exp_a",
            label="实验 A（策略 A）：GCD-030 无剩余舞时间限制（remains>=0）",
            description="移除 GCD-030 的 buff.shadow_dance.remains>=2 条件",
            builder_kind="phase8_variant",
            provenance_note="simulation_experiment_hypothesis (gcd030_remains>=0)",
            ref_exp_id="B2_research_minimal",
            run_100m=False,
            params={"base_preset": "research_minimal_fallback", "variant_ops": {"gcd030_min_remains": 0.0}},
        ),
        ExperimentSpec(
            exp_id="A7_min_rem_1s",
            group="exp_a",
            label="实验 A（策略 A）：GCD-030 舞余量 >=1.0s",
            description="将 GCD-030 剩余舞时间条件改为 buff.shadow_dance.remains>=1",
            builder_kind="phase8_variant",
            provenance_note="simulation_experiment_hypothesis (gcd030_remains>=1)",
            ref_exp_id="B2_research_minimal",
            run_100m=False,
            params={"base_preset": "research_minimal_fallback", "variant_ops": {"gcd030_min_remains": 1.0}},
        ),
        ExperimentSpec(
            exp_id="A8_min_rem_3s",
            group="exp_a",
            label="实验 A（策略 A）：GCD-030 舞余量 >=3.0s",
            description="将 GCD-030 剩余舞时间条件改为 buff.shadow_dance.remains>=3",
            builder_kind="phase8_variant",
            provenance_note="simulation_experiment_hypothesis (gcd030_remains>=3)",
            ref_exp_id="B2_research_minimal",
            run_100m=False,
            params={"base_preset": "research_minimal_fallback", "variant_ops": {"gcd030_min_remains": 3.0}},
        ),
        # Carrier 2: Controlled Community CDs + Research GCD + Minimal Fallback (E3_ctrl)
        ExperimentSpec(
            exp_id="A9_ctrl_prep_off",
            group="exp_a",
            label="实验 A（控冷却 E3）：关闭满点补生成（GCD-030/035 OFF）",
            description="在锁定社区全冷却控制组 E3 上关闭满点补生成，检验结论是否独立于爆发启动器",
            builder_kind="isolated_factorial",
            provenance_note="empirical_log ablation under controlled community CDs",
            ref_exp_id="E3_commfull_resmin",
            params={"cd_mode": "comm_full_cds", "gcd_mode": "research_min_fb", "cfg_overrides": {"full_cp_prep": "off"}},
        ),
        ExperimentSpec(
            exp_id="A10_ctrl_after_secret_only",
            group="exp_a",
            label="实验 A（控冷却 E3）：仅影分身后补生成（GCD-030 ON, GCD-035 OFF）",
            description="在锁定社区全冷却控制组 E3 上仅保留影分身后补生成",
            builder_kind="isolated_factorial",
            provenance_note="empirical_log ablation under controlled community CDs",
            ref_exp_id="E3_commfull_resmin",
            params={"cd_mode": "comm_full_cds", "gcd_mode": "research_min_fb", "cfg_overrides": {"full_cp_prep": "after_secret_only"}},
        ),
        ExperimentSpec(
            exp_id="A11_ctrl_always_prep",
            group="exp_a",
            label="实验 A（控冷却 E3）：全舞段满点补生成（always_prep）",
            description="在锁定社区全冷却控制组 E3 上启用全舞段满点补生成",
            builder_kind="isolated_factorial",
            provenance_note="simulation_experiment_hypothesis under controlled community CDs",
            ref_exp_id="E3_commfull_resmin",
            params={"cd_mode": "comm_full_cds", "gcd_mode": "research_min_fb", "cfg_overrides": {"full_cp_prep": "always_prep"}},
        ),
    ])

    # =========================================================================
    # Experiment B: Secret Technique Priority vs 4-Stack Coup de Grâce
    # =========================================================================
    specs.extend([
        ExperimentSpec(
            exp_id="B_min_secret_below_coup",
            group="exp_b",
            label="实验 B（策略 A）：4 层致命一击优先于影分身（below_coup）",
            description="将 GCD-020 置于 GCD-010/015 之前，检验 4 层锋化竞争下影分身优先的收益",
            builder_kind="phase7_custom",
            provenance_note="empirical_log priority ablation (secret_priority=below_coup)",
            ref_exp_id="B2_research_minimal",
            params={"base_preset": "research_minimal_fallback", "overrides": {"secret_priority": "below_coup"}},
        ),
        ExperimentSpec(
            exp_id="B_min_secret_early_only",
            group="exp_b",
            label="实验 B（策略 A）：仅早舞影分身（GCD-015 OFF）",
            description="关闭晚舞影分身规则 GCD-015，仅保留 <=2.7s 早舞影分身 GCD-010",
            builder_kind="phase7_custom",
            provenance_note="empirical_log ablation (secret_priority=early_only)",
            ref_exp_id="B2_research_minimal",
            params={"base_preset": "research_minimal_fallback", "overrides": {"secret_priority": "early_only"}},
        ),
        ExperimentSpec(
            exp_id="B_min_secret_off",
            group="exp_b",
            label="实验 B（策略 A）：完全关闭影分身（secret_priority=off）",
            description="关闭 GCD-010 与 GCD-015，量化影分身本身对循环的整体贡献",
            builder_kind="phase7_custom",
            provenance_note="empirical_log ablation (secret_priority=off)",
            ref_exp_id="B2_research_minimal",
            run_100m=False,
            params={"base_preset": "research_minimal_fallback", "overrides": {"secret_priority": "off"}},
        ),
        ExperimentSpec(
            exp_id="B_ctrl_secret_below_coup",
            group="exp_b",
            label="实验 B（控冷却 E3）：4 层致命一击优先于影分身（below_coup）",
            description="在锁定社区全冷却控制组 E3 上将 4 层致命一击置于影分身之前",
            builder_kind="isolated_factorial",
            provenance_note="empirical_log priority ablation under controlled community CDs",
            ref_exp_id="E3_commfull_resmin",
            params={"cd_mode": "comm_full_cds", "gcd_mode": "research_min_fb", "cfg_overrides": {"secret_priority": "below_coup"}},
        ),
        ExperimentSpec(
            exp_id="B_ctrl_secret_early_only",
            group="exp_b",
            label="实验 B（控冷却 E3）：仅早舞影分身（GCD-015 OFF）",
            description="在锁定社区全冷却控制组 E3 上关闭晚舞影分身 GCD-015",
            builder_kind="isolated_factorial",
            provenance_note="empirical_log ablation under controlled community CDs",
            ref_exp_id="E3_commfull_resmin",
            params={"cd_mode": "comm_full_cds", "gcd_mode": "research_min_fb", "cfg_overrides": {"secret_priority": "early_only"}},
        ),
    ])

    # =========================================================================
    # Experiment C: GCD-060 & Burst Launch Deadlock Separation
    # =========================================================================
    specs.extend([
        ExperimentSpec(
            exp_id="C1_min_gcd060_off_deadlock",
            group="exp_c",
            label="实验 C（策略 A）：关闭 GCD-060（复现启动死锁）",
            description="直接关闭 GCD-060，复现干净起手下 ancient_arts 无法触发导致 CD-010 全程死锁",
            builder_kind="phase7_custom",
            provenance_note="empirical_log ablation (gcd060=off; exposes CD-010 launch deadlock)",
            ref_exp_id="B2_research_minimal",
            params={"base_preset": "research_minimal_fallback", "overrides": {"gcd060": "off"}},
        ),
        ExperimentSpec(
            exp_id="C2_min_gcd060_sht5",
            group="exp_c",
            label="实验 C（策略 A）：GCD-060 增加暗影技巧 >=5 条件",
            description="保留 4 层锋化条件并新增 buff.shadow_techniques.stack>=5，消除低层空转背刺",
            builder_kind="phase8_variant",
            provenance_note="simulation_experiment_hypothesis (gcd060 + sht>=5)",
            ref_exp_id="B2_research_minimal",
            params={"base_preset": "research_minimal_fallback", "variant_ops": {"gcd060_require_sht5": True}},
        ),
        ExperimentSpec(
            exp_id="C3_min_gcd060_off_antideadlock_cd",
            group="exp_c",
            label="实验 C（策略 A）：关闭 GCD-060 + 独立防死锁准备（冷却就绪且 sht>=5）",
            description="关闭 GCD-060，加入明确标注来源的防启动死锁规则：舞外满点无诡谋且 sht>=5 且（刃或影分身就绪）时背刺",
            builder_kind="phase8_variant",
            provenance_note="simulation_experiment_hypothesis (anti_deadlock_cd_ready_sht5, gcd060=off)",
            ref_exp_id="B2_research_minimal",
            params={
                "base_preset": "research_minimal_fallback",
                "overrides": {"gcd060": "off"},
                "variant_ops": {"antideadlock_prep": "cd_ready_sht5"},
            },
        ),
        ExperimentSpec(
            exp_id="C4_min_gcd060_off_antideadlock_any",
            group="exp_c",
            label="实验 C（策略 A）：关闭 GCD-060 + 无条件舞外 sht>=5 补诡谋",
            description="关闭 GCD-060，舞外满点无诡谋且 sht>=5（不限锋化层数与冷却）时打背刺触发诡谋承袭",
            builder_kind="phase8_variant",
            provenance_note="simulation_experiment_hypothesis (anti_deadlock_any_sht5, gcd060=off)",
            ref_exp_id="B2_research_minimal",
            params={
                "base_preset": "research_minimal_fallback",
                "overrides": {"gcd060": "off"},
                "variant_ops": {"antideadlock_prep": "any_sht5"},
            },
        ),
        # Non-deadlock carrier (E3 controlled community CDs): isolates pure direct effect of GCD-060!
        ExperimentSpec(
            exp_id="C5_ctrl_gcd060_off",
            group="exp_c",
            label="实验 C（控冷却 E3）：关闭 GCD-060（无死锁纯直接效应）",
            description="在锁定社区全冷却控制组 E3 上关闭 GCD-060，严格剥离爆发死锁后测算规则自身直接收益",
            builder_kind="isolated_factorial",
            provenance_note="empirical_log ablation (pure direct effect without launch deadlock)",
            ref_exp_id="E3_commfull_resmin",
            params={"cd_mode": "comm_full_cds", "gcd_mode": "research_min_fb", "cfg_overrides": {"gcd060": "off"}},
        ),
        ExperimentSpec(
            exp_id="C6_ctrl_gcd060_sht5",
            group="exp_c",
            label="实验 C（控冷却 E3）：GCD-060 增加暗影技巧 >=5 条件",
            description="在锁定社区全冷却控制组 E3 上为 GCD-060 增加 sht>=5 前置条件",
            builder_kind="isolated_factorial",
            provenance_note="simulation_experiment_hypothesis under controlled community CDs",
            ref_exp_id="E3_commfull_resmin",
            params={
                "cd_mode": "comm_full_cds",
                "gcd_mode": "research_min_fb",
                "variant_ops": {"gcd060_require_sht5": True},
            },
        ),
        ExperimentSpec(
            exp_id="C7_b0_gcd060_off",
            group="exp_c",
            label="实验 C（对照 B0）：关闭 GCD-060",
            description="在 Phase 7 中间对照 B0（实证 GCD + 社区兜底）上关闭 GCD-060 交叉核验",
            builder_kind="phase7_custom",
            provenance_note="empirical_log ablation on B0",
            ref_exp_id="B3_empirical_community",
            run_100m=False,
            params={"base_preset": "research_empirical_community_fallback", "overrides": {"gcd060": "off"}},
        ),
        ExperimentSpec(
            exp_id="C8_min_gcd060_off_hold_for_art",
            group="exp_c",
            label="实验 C（策略 A）：关闭 GCD-060 + 防死锁持续蓄层（冷却就绪不限 sht）",
            description="关闭 GCD-060，舞外满点无诡谋且（刃或影分身就绪）时持续打背刺蓄暗影技巧直至触发诡谋，验证死锁解除机制",
            builder_kind="phase8_variant",
            provenance_note="simulation_experiment_hypothesis (anti_deadlock_hold_for_art_cd_ready, gcd060=off)",
            ref_exp_id="B2_research_minimal",
            params={
                "base_preset": "research_minimal_fallback",
                "overrides": {"gcd060": "off"},
                "variant_ops": {"antideadlock_prep": "hold_for_art_cd_ready"},
            },
        ),
        ExperimentSpec(
            exp_id="C9_e4_gcd060_off",
            group="exp_c",
            label="实验 C（无死锁 E4）：关闭 GCD-060（纯直接收益对照）",
            description="在无爆发死锁且冷却完全解耦的 E4 上关闭 GCD-060，测量该条规则自身纯粹的直接 DPS 效应",
            builder_kind="isolated_factorial",
            provenance_note="empirical_log ablation (pure direct effect on E4, zero deadlock)",
            ref_exp_id="E4_commfull_rescomm",
            params={"cd_mode": "comm_full_cds", "gcd_mode": "research_comm_fb", "cfg_overrides": {"gcd060": "off"}},
        ),
        ExperimentSpec(
            exp_id="C10_e4_gcd060_sht5",
            group="exp_c",
            label="实验 C（无死锁 E4）：GCD-060 增加暗影技巧 >=5 条件",
            description="在无爆发死锁的 E4 上为 GCD-060 增加 sht>=5 前置条件，对比原始 GCD-060 与关闭",
            builder_kind="isolated_factorial",
            provenance_note="simulation_experiment_hypothesis (gcd060 + sht>=5 on E4)",
            ref_exp_id="E4_commfull_rescomm",
            params={
                "cd_mode": "comm_full_cds",
                "gcd_mode": "research_comm_fb",
                "variant_ops": {"gcd060_require_sht5": True},
            },
        ),
    ])

    # =========================================================================
    # Experiment D: Solo Dance vs Major Burst Resource Competition & Double Dance Bridge
    # =========================================================================
    specs.extend([
        ExperimentSpec(
            exp_id="D1_no_cd035",
            group="exp_d",
            label="实验 D（策略 A）：禁用低点独立小舞（CD-035 OFF）",
            description="关闭 CD-035，仅保留 CD-010/020/030（满点带诡谋才开独立小舞）",
            builder_kind="phase7_custom",
            provenance_note="derived_launch_policy ablation (launch_mode=derived_prepared_only)",
            ref_exp_id="B2_research_minimal",
            params={"base_preset": "research_minimal_fallback", "overrides": {"launch_mode": "derived_prepared_only"}},
        ),
        ExperimentSpec(
            exp_id="D2_with_hyp040",
            group="exp_d",
            label="实验 D（策略 A）：启用 HYP-040（2 层舞充能防溢出）",
            description="在默认推导启动上叠加未验证假设 HYP-040（无影分身但满 2 层舞充能时开小舞）",
            builder_kind="phase7_custom",
            provenance_note="derived_launch_policy + unverified_timing_hypothesis (HYP-040)",
            ref_exp_id="B2_research_minimal",
            params={"base_preset": "research_minimal_fallback", "overrides": {"launch_mode": "derived_with_hyp040"}},
        ),
        ExperimentSpec(
            exp_id="D3_res_blades_with_cd035",
            group="exp_d",
            label="实验 D（策略 A）：保留 CD-035 + 暗影之刃动态冷却预留（模拟假设）",
            description="为 CD-030/CD-035 增加模拟实验假设：blades.remains >= secret.duration 时才开独立小舞",
            builder_kind="phase8_variant",
            provenance_note="simulation_experiment_hypothesis (solo_dance blades reserve with CD-035)",
            ref_exp_id="B2_research_minimal",
            params={
                "base_preset": "research_minimal_fallback",
                "variant_ops": {
                    "solo_dance_reserve_expr": "cooldown.shadow_blades.remains>=cooldown.secret_technique.duration",
                    "solo_dance_reserve_label": "blades_ge_secret_dur",
                },
            },
        ),
        ExperimentSpec(
            exp_id="D4_res_blades_no_cd035_dyn",
            group="exp_d",
            label="实验 D（策略 A）：禁 CD-035 + 暗影之刃动态预留（blades>=secret.dur）",
            description="关闭 CD-035，且 CD-030 仅在 blades.remains >= secret.duration 时开启，避免抢占下一轮大爆发",
            builder_kind="phase8_variant",
            provenance_note="simulation_experiment_hypothesis (no CD-035 + blades>=secret.dur)",
            ref_exp_id="B2_research_minimal",
            params={
                "base_preset": "research_minimal_fallback",
                "overrides": {"launch_mode": "derived_prepared_only"},
                "variant_ops": {
                    "solo_dance_reserve_expr": "cooldown.shadow_blades.remains>=cooldown.secret_technique.duration",
                    "solo_dance_reserve_label": "blades_ge_secret_dur",
                },
            },
        ),
        ExperimentSpec(
            exp_id="D5_res_blades_no_cd035_fixed20",
            group="exp_d",
            label="实验 D（策略 A）：禁 CD-035 + 暗影之刃固定 20s 预留",
            description="关闭 CD-035，且 CD-030 仅在 cooldown.shadow_blades.remains>=20 时开启",
            builder_kind="phase8_variant",
            provenance_note="simulation_experiment_hypothesis (no CD-035 + blades>=20s)",
            ref_exp_id="B2_research_minimal",
            params={
                "base_preset": "research_minimal_fallback",
                "overrides": {"launch_mode": "derived_prepared_only"},
                "variant_ops": {
                    "solo_dance_reserve_expr": "cooldown.shadow_blades.remains>=20",
                    "solo_dance_reserve_label": "blades_ge_20",
                },
            },
        ),
        ExperimentSpec(
            exp_id="D6_res_no_cd035_plus_hyp030",
            group="exp_d",
            label="实验 D（策略 A）：D4 预留策略 + HYP-030 舞前保留诡谋承袭",
            description="在 D4 基础上启用 Phase 4 未验证假设 HYP-030（影分身临近 <=3s 时舞外保诡谋打背刺）",
            builder_kind="phase8_variant",
            provenance_note="simulation_experiment_hypothesis (D4 + HYP-030)",
            ref_exp_id="D4_res_blades_no_cd035_dyn",
            params={
                "base_preset": "research_minimal_fallback",
                "overrides": {
                    "launch_mode": "derived_prepared_only",
                    "enable_rules": ("HYP-030-ORDINARY-HOLD-ART-BEFORE-DANCE",),
                },
                "variant_ops": {
                    "solo_dance_reserve_expr": "cooldown.shadow_blades.remains>=cooldown.secret_technique.duration",
                    "solo_dance_reserve_label": "blades_ge_secret_dur",
                },
            },
        ),
        ExperimentSpec(
            exp_id="D7_bridge_wait_full_cp_orig",
            group="exp_d",
            label="实验 D（策略 A）：第二舞等待满点+诡谋（原启动器）",
            description="CD-020 改为等待 7 点+诡谋承袭或暗影之刃剩余 <=6s 再续第二舞",
            builder_kind="phase7_custom",
            provenance_note="derived_launch_policy variant (double_dance=wait_full_cp)",
            ref_exp_id="B2_research_minimal",
            params={"base_preset": "research_minimal_fallback", "overrides": {"double_dance": "wait_full_cp"}},
        ),
        ExperimentSpec(
            exp_id="D8_bridge_off_orig",
            group="exp_d",
            label="实验 D（策略 A）：关闭第二舞桥接（CD-020 OFF）",
            description="完全关闭 CD-020，检验暗影之刃双舞桥接本身的伤害收益",
            builder_kind="phase7_custom",
            provenance_note="derived_launch_policy ablation (double_dance=off)",
            ref_exp_id="B2_research_minimal",
            params={"base_preset": "research_minimal_fallback", "overrides": {"double_dance": "off"}},
        ),
        ExperimentSpec(
            exp_id="D9_bridge_wait_full_cp_on_D4",
            group="exp_d",
            label="实验 D（无饿死 D4）：第二舞等待满点+诡谋",
            description="在解决大爆发饿死后的 D4 上对照第二舞立即衔接 vs 等待满点+诡谋",
            builder_kind="phase8_variant",
            provenance_note="simulation_experiment_hypothesis (D4 + wait_full_cp)",
            ref_exp_id="D4_res_blades_no_cd035_dyn",
            params={
                "base_preset": "research_minimal_fallback",
                "overrides": {"launch_mode": "derived_prepared_only", "double_dance": "wait_full_cp"},
                "variant_ops": {
                    "solo_dance_reserve_expr": "cooldown.shadow_blades.remains>=cooldown.secret_technique.duration",
                    "solo_dance_reserve_label": "blades_ge_secret_dur",
                },
            },
        ),
        ExperimentSpec(
            exp_id="D10_bridge_wait_cp_only_on_D4",
            group="exp_d",
            label="实验 D（无饿死 D4）：第二舞仅等满点（不要求诡谋）",
            description="在 D4 上测试第二舞仅等待 7 点（或刃余量 <=6s）再开舞",
            builder_kind="phase8_variant",
            provenance_note="simulation_experiment_hypothesis (D4 + bridge_wait_full_cp_only)",
            ref_exp_id="D4_res_blades_no_cd035_dyn",
            run_100m=False,
            params={
                "base_preset": "research_minimal_fallback",
                "overrides": {"launch_mode": "derived_prepared_only"},
                "variant_ops": {
                    "solo_dance_reserve_expr": "cooldown.shadow_blades.remains>=cooldown.secret_technique.duration",
                    "solo_dance_reserve_label": "blades_ge_secret_dur",
                    "bridge_wait_mode": "wait_full_cp_only",
                },
            },
        ),
        ExperimentSpec(
            exp_id="D11_d6_plus_hold_for_art",
            group="exp_d",
            label="实验 D（策略 A 补充）：D6（禁 CD-035+刃预留+HYP-030）+ 冷却就绪蓄诡谋",
            description="在 D6 基础上补齐舞外冷却就绪蓄诡谋准备，检验补齐资源准备后的完整预留爆发表现",
            builder_kind="phase8_variant",
            provenance_note="simulation_experiment_hypothesis (D6 + hold_for_art_cd_ready)",
            ref_exp_id="B2_research_minimal",
            params={
                "base_preset": "research_minimal_fallback",
                "overrides": {
                    "launch_mode": "derived_prepared_only",
                    "enable_rules": ("HYP-030-ORDINARY-HOLD-ART-BEFORE-DANCE",),
                },
                "variant_ops": {
                    "solo_dance_reserve_expr": "cooldown.shadow_blades.remains>=cooldown.secret_technique.duration",
                    "solo_dance_reserve_label": "blades_ge_secret_dur",
                    "antideadlock_prep": "hold_for_art_cd_ready",
                },
            },
        ),
        ExperimentSpec(
            exp_id="D12_b4_no_cd035_res",
            group="exp_d",
            label="实验 D（策略 B 补充）：禁 CD-035 + 暗影之刃动态预留",
            description="在具备社区保诡谋兜底的策略 B 上测试禁 CD-035 + 刃预留，验证资源准备存在时的冷却预留效应",
            builder_kind="phase8_variant",
            provenance_note="simulation_experiment_hypothesis (Strategy B + no CD-035 + blades reserve)",
            ref_exp_id="B4_research_community",
            run_100m=False,
            params={
                "base_preset": "research_community_fallback",
                "overrides": {"launch_mode": "derived_prepared_only"},
                "variant_ops": {
                    "solo_dance_reserve_expr": "cooldown.shadow_blades.remains>=cooldown.secret_technique.duration",
                    "solo_dance_reserve_label": "blades_ge_secret_dur",
                },
            },
        ),
        ExperimentSpec(
            exp_id="D13_orig_plus_hyp030",
            group="exp_d",
            label="实验 D（策略 A 补充）：原始启动器 + HYP-030（不关 CD-035、不加预留）",
            description="单独量化 HYP-030（舞前保诡谋）对原始推导启动器的贡献",
            builder_kind="phase7_custom",
            provenance_note="unverified_timing_hypothesis (HYP-030 on Strategy A)",
            ref_exp_id="B2_research_minimal",
            run_100m=False,
            params={
                "base_preset": "research_minimal_fallback",
                "overrides": {"enable_rules": ("HYP-030-ORDINARY-HOLD-ART-BEFORE-DANCE",)},
            },
        ),
    ])

    # =========================================================================
    # Experiment E: Factorial Isolation of Core GCD, Burst Launch, and Community Fallback
    # =========================================================================
    specs.extend([
        # Row 1: Fixed Community Full Cooldowns (hoisted above GCD) × 5 Core GCD Engines
        ExperimentSpec(
            exp_id="E1_commfull_naive_min",
            group="exp_e",
            label="实验 E：社区全冷却 + 朴素最小 GCD（无影分身）",
            description="相同顶层社区冷却（刃/舞/饰品/药水/消失/影遁/赤喉），仅使用 4 行朴素最小 GCD",
            builder_kind="isolated_factorial",
            provenance_note="factorial control: comm_full_cds + naive_min_only",
            ref_exp_id="E5_commfull_commgcd",
            params={"cd_mode": "comm_full_cds", "gcd_mode": "naive_min_only"},
        ),
        ExperimentSpec(
            exp_id="E2_commfull_naive_secret",
            group="exp_e",
            label="实验 E：社区全冷却 + 朴素最小 GCD 含基础影分身",
            description="相同顶层社区冷却，使用 5 行朴素 GCD（舞内满点打影分身 + 4 行最小兜底），用于剥离研究优先级净增值",
            builder_kind="isolated_factorial",
            provenance_note="factorial control: comm_full_cds + naive_min_plus_secret",
            ref_exp_id="E5_commfull_commgcd",
            params={"cd_mode": "comm_full_cds", "gcd_mode": "naive_min_plus_secret"},
        ),
        ExperimentSpec(
            exp_id="E3_commfull_resmin",
            group="exp_e",
            label="实验 E：社区全冷却 + 独立研究 GCD + 最小兜底",
            description="相同顶层社区冷却 + Phase 4 冻结 15 条实证 GCD + 4 行最小兜底（零社区 GCD 逻辑）",
            builder_kind="isolated_factorial",
            provenance_note="factorial control: comm_full_cds + research_min_fb",
            ref_exp_id="E5_commfull_commgcd",
            params={"cd_mode": "comm_full_cds", "gcd_mode": "research_min_fb"},
        ),
        ExperimentSpec(
            exp_id="E4_commfull_rescomm",
            group="exp_e",
            label="实验 E：社区全冷却 + 独立研究 GCD + 社区 GCD 兜底",
            description="相同顶层社区冷却 + Phase 4 冻结 15 条实证 GCD + 社区未覆盖 GCD 兜底（消除 Phase 7 冷却时机干扰）",
            builder_kind="isolated_factorial",
            provenance_note="factorial control: comm_full_cds + research_comm_fb",
            ref_exp_id="E5_commfull_commgcd",
            params={"cd_mode": "comm_full_cds", "gcd_mode": "research_comm_fb"},
        ),
        ExperimentSpec(
            exp_id="E5_commfull_commgcd",
            group="exp_e",
            label="实验 E：社区全冷却 + 社区 GCD（等价验证组）",
            description="解耦重构后的社区全冷却 + 社区 GCD，用于核验与 B0_community_baseline 逐位等价",
            builder_kind="isolated_factorial",
            provenance_note="factorial equivalence check vs B0_community_baseline",
            ref_exp_id="B0_community_baseline",
            params={"cd_mode": "comm_full_cds", "gcd_mode": "community_gcd"},
        ),
        # Column 2: Fixed Research GCD + Minimal Fallback × Cooldown Launcher Waterfall
        ExperimentSpec(
            exp_id="E6_commcore_resmin",
            group="exp_e",
            label="实验 E（差距拆解）：仅社区核心冷却（刃+舞+饰品）+ 研究 GCD",
            description="剥离药水/消失/影遁/赤喉，仅比较社区核心爆发启动 vs 推导启动（策略 A）",
            builder_kind="isolated_factorial",
            provenance_note="factorial bridge: comm_core_cds (no potion/vanish/meld/goremaw) + research_min_fb",
            ref_exp_id="B2_research_minimal",
            params={"cd_mode": "comm_core_cds", "gcd_mode": "research_min_fb"},
        ),
        ExperimentSpec(
            exp_id="E7_commcore_pot_resmin",
            group="exp_e",
            label="实验 E（差距拆解）：社区核心冷却 + 药水 + 研究 GCD",
            description="在 E6 基础上仅增加社区爆发药水，量化药水贡献",
            builder_kind="isolated_factorial",
            provenance_note="factorial bridge: comm_core_plus_potion + research_min_fb",
            ref_exp_id="E6_commcore_resmin",
            params={"cd_mode": "comm_core_plus_potion", "gcd_mode": "research_min_fb"},
        ),
        ExperimentSpec(
            exp_id="E8_commoffgcd_resmin",
            group="exp_e",
            label="实验 E（差距拆解）：社区全部非 GCD 冷却（含消失/影遁，无赤喉）+ 研究 GCD",
            description="在 E7 基础上增加消失/影遁/种族，仍不含赤喉之咬，量化潜行类冷却贡献",
            builder_kind="isolated_factorial",
            provenance_note="factorial bridge: comm_offgcd_all (no goremaw) + research_min_fb",
            ref_exp_id="E7_commcore_pot_resmin",
            params={"cd_mode": "comm_offgcd_all", "gcd_mode": "research_min_fb"},
        ),
        # Cross-cell: Derived Launch × Community GCD (tests interaction between launch policy & GCD engine!)
        ExperimentSpec(
            exp_id="E9_derived_commgcd",
            group="exp_e",
            label="实验 E（交互项）：推导爆发启动 + 社区 GCD",
            description="将社区 GCD 与我方推导启动器 CD-010/020/030/035 组合，测定启动器与 GCD 的交互效应",
            builder_kind="isolated_factorial",
            provenance_note="factorial interaction: derived_launch_policy + community_gcd",
            ref_exp_id="B2_research_minimal",
            params={"cd_mode": "derived", "gcd_mode": "community_gcd"},
        ),
        ExperimentSpec(
            exp_id="E10_derivedres_commgcd",
            group="exp_e",
            label="实验 E（交互项）：预留改进推导启动 + 社区 GCD",
            description="将社区 GCD 与 D4 改进启动器（禁 CD-035 + 刃预留）组合，对比 D4",
            builder_kind="isolated_factorial",
            provenance_note="factorial interaction: derived_res + community_gcd",
            ref_exp_id="D4_res_blades_no_cd035_dyn",
            run_100m=False,
            params={
                "cd_mode": "derived_res",
                "gcd_mode": "community_gcd",
                "variant_ops": {
                    "solo_dance_reserve_expr": "cooldown.shadow_blades.remains>=cooldown.secret_technique.duration",
                    "solo_dance_reserve_label": "blades_ge_secret_dur",
                },
            },
        ),
        ExperimentSpec(
            exp_id="E11_derived_naive_secret",
            group="exp_e",
            label="实验 E（交互项）：推导爆发启动 + 朴素含影分身 GCD",
            description="相同推导启动器下，对比研究 GCD（策略 A）与朴素含影分身 GCD",
            builder_kind="isolated_factorial",
            provenance_note="factorial interaction: derived_launch_policy + naive_min_plus_secret",
            ref_exp_id="B2_research_minimal",
            run_100m=False,
            params={"cd_mode": "derived", "gcd_mode": "naive_min_plus_secret"},
        ),
    ])

    # =========================================================================
    # Experiment F: Realtime Semantic Refinements & Energy Waiting (guard_fallback)
    # =========================================================================
    specs.extend([
        ExperimentSpec(
            exp_id="F1_min_proxy_secret",
            group="exp_f",
            label="实验 F（策略 A）：影分身就绪退回历史间隔代理（>=18s/25s）",
            description="关闭 realtime_secret_ready，退回 Phase 4 日志间隔代理条件",
            builder_kind="phase7_custom",
            provenance_note="realtime_semantic_refinement ablation (realtime_secret_ready=off)",
            ref_exp_id="B2_research_minimal",
            params={"base_preset": "research_minimal_fallback", "overrides": {"realtime_secret_ready": False}},
        ),
        ExperimentSpec(
            exp_id="F2_min_proxy_gcd030_elapsed",
            group="exp_f",
            label="实验 F（策略 A）：GCD-030 舞余量退回已持续代理（elapsed<6.5s）",
            description="关闭 realtime_gcd030_remains，退回 Phase 4 日志代理 buff.shadow_dance.elapsed<6.5",
            builder_kind="phase7_custom",
            provenance_note="realtime_semantic_refinement ablation (realtime_gcd030_remains=off)",
            ref_exp_id="B2_research_minimal",
            params={"base_preset": "research_minimal_fallback", "overrides": {"realtime_gcd030_remains": False}},
        ),
        ExperimentSpec(
            exp_id="F3_min_unguarded",
            group="exp_f",
            label="实验 F（策略 A）：关闭防能量抢占守卫（guard_fallback=off）",
            description="允许低能量时直接降级落入低能耗兜底终结技，不等待回能",
            builder_kind="phase7_custom",
            provenance_note="energy waiting guard ablation (guard_fallback=off)",
            ref_exp_id="B2_research_minimal",
            params={"base_preset": "research_minimal_fallback", "overrides": {"guard_fallback": False}},
        ),
        ExperimentSpec(
            exp_id="F4_min_all_proxy_unguarded",
            group="exp_f",
            label="实验 F（策略 A）：全退回日志代理 + 关闭能量等待守卫",
            description="同时关闭两项实时语义改进与兜底防抢占守卫，量化 Phase 7 工程语义改进的合计影响",
            builder_kind="phase7_custom",
            provenance_note="combined realtime + energy guard ablation",
            ref_exp_id="B2_research_minimal",
            params={
                "base_preset": "research_minimal_fallback",
                "overrides": {
                    "realtime_secret_ready": False,
                    "realtime_gcd030_remains": False,
                    "guard_fallback": False,
                },
            },
        ),
        # Repeat key Experiment F ablations on controlled-CD carrier E3 & Strategy B
        ExperimentSpec(
            exp_id="F5_ctrl_proxy_secret",
            group="exp_f",
            label="实验 F（控冷却 E3）：影分身就绪退回历史间隔代理",
            description="在控冷却 E3 上验证影分身实时就绪 vs 历史间隔代理",
            builder_kind="isolated_factorial",
            provenance_note="realtime_semantic_refinement ablation on E3",
            ref_exp_id="E3_commfull_resmin",
            params={"cd_mode": "comm_full_cds", "gcd_mode": "research_min_fb", "cfg_overrides": {"realtime_secret_ready": False}},
        ),
        ExperimentSpec(
            exp_id="F6_ctrl_proxy_gcd030",
            group="exp_f",
            label="实验 F（控冷却 E3）：GCD-030 舞余量退回 elapsed<6.5s",
            description="在控冷却 E3 上验证 GCD-030 剩余舞时间 vs 已持续时间代理",
            builder_kind="isolated_factorial",
            provenance_note="realtime_semantic_refinement ablation on E3",
            ref_exp_id="E3_commfull_resmin",
            params={"cd_mode": "comm_full_cds", "gcd_mode": "research_min_fb", "cfg_overrides": {"realtime_gcd030_remains": False}},
        ),
        ExperimentSpec(
            exp_id="F7_ctrl_unguarded",
            group="exp_f",
            label="实验 F（控冷却 E3）：关闭防能量抢占守卫",
            description="在控冷却 E3 上关闭能量等待守卫，对比等待时间、施法数与 DPS",
            builder_kind="isolated_factorial",
            provenance_note="energy waiting guard ablation on E3",
            ref_exp_id="E3_commfull_resmin",
            params={"cd_mode": "comm_full_cds", "gcd_mode": "research_min_fb", "cfg_overrides": {"guard_fallback": False}},
        ),
        ExperimentSpec(
            exp_id="F8_b_unguarded",
            group="exp_f",
            label="实验 F（策略 B）：关闭防能量抢占守卫",
            description="在策略 B（社区兜底）上关闭守卫，检验低能量时落入社区兜底的抢占效应",
            builder_kind="phase7_custom",
            provenance_note="energy waiting guard ablation on Strategy B",
            ref_exp_id="B4_research_community",
            run_100m=False,
            params={"base_preset": "research_community_fallback", "overrides": {"guard_fallback": False}},
        ),
        ExperimentSpec(
            exp_id="F9_e4_unguarded",
            group="exp_f",
            label="实验 F（解耦 E4）：关闭防能量抢占守卫（剥离冷却阻塞混淆）",
            description="在冷却已顶置的 E4 上关闭守卫，纯测量社区 GCD 兜底在低能量下抢占研究规则的效应",
            builder_kind="isolated_factorial",
            provenance_note="energy waiting guard ablation on E4 (decoupled CDs)",
            ref_exp_id="E4_commfull_rescomm",
            run_100m=False,
            params={"cd_mode": "comm_full_cds", "gcd_mode": "research_comm_fb", "cfg_overrides": {"guard_fallback": False}},
        ),
    ])

    # =========================================================================
    # Experiment G: Phase 5B New Structural Variants (HYP-020 & HYP-010)
    # =========================================================================
    specs.extend([
        ExperimentSpec(
            exp_id="G1_min_hyp020",
            group="exp_g",
            label="实验 G（策略 A）：启用 HYP-020（静默风暴打袖剑风暴）",
            description="单目标舞内低点且静默风暴在场时用 shuriken_storm 替代 shadowstrike",
            builder_kind="phase7_custom",
            provenance_note="unverified_variant_hypothesis (HYP-020 on Strategy A)",
            ref_exp_id="B2_research_minimal",
            params={
                "base_preset": "research_minimal_fallback",
                "overrides": {"enable_rules": ("HYP-020-DANCE-SINGLE-SILENT-STORM-CANDIDATE",)},
            },
        ),
        ExperimentSpec(
            exp_id="G2_min_hyp020_plus_prep_ss",
            group="exp_g",
            label="实验 G（策略 A）：HYP-020 + 满点补生成静默风暴用袖剑风暴",
            description="低点与满点补生成均在静默风暴在场时消费袖剑风暴",
            builder_kind="phase7_custom",
            provenance_note="unverified_variant_hypothesis (HYP-020 + silent_storm_shuriken)",
            ref_exp_id="B2_research_minimal",
            params={
                "base_preset": "research_minimal_fallback",
                "overrides": {
                    "enable_rules": ("HYP-020-DANCE-SINGLE-SILENT-STORM-CANDIDATE",),
                    "gcd030_candidate": "silent_storm_shuriken",
                    "gcd035_candidate": "silent_storm_shuriken",
                },
            },
        ),
        ExperimentSpec(
            exp_id="G3_min_hyp010_toss",
            group="exp_g",
            label="实验 G（策略 A）：启用 HYP-010（4 层影分身后飞镖投掷）",
            description="影分身后满点 4 层锋化缺诡谋时用 shuriken_toss（40 能量）替代 shadowstrike（50 能量）",
            builder_kind="phase7_custom",
            provenance_note="unverified_variant_hypothesis (HYP-010 shuriken_toss on Strategy A)",
            ref_exp_id="B2_research_minimal",
            params={
                "base_preset": "research_minimal_fallback",
                "overrides": {
                    "enable_rules": ("HYP-010-AFTER-SECRET-EDGE4-FLEX-BUILDER",),
                    "hyp010_action": "shuriken_toss",
                },
            },
        ),
        ExperimentSpec(
            exp_id="G4_min_hyp010_shiv",
            group="exp_g",
            label="实验 G（策略 A）：启用 HYP-010（4 层影分身后毒刃）",
            description="影分身后满点 4 层锋化缺诡谋时用 shiv（10 能量，25s CD）替代 shadowstrike",
            builder_kind="phase7_custom",
            provenance_note="unverified_variant_hypothesis (HYP-010 shiv on Strategy A)",
            ref_exp_id="B2_research_minimal",
            params={
                "base_preset": "research_minimal_fallback",
                "overrides": {
                    "enable_rules": ("HYP-010-AFTER-SECRET-EDGE4-FLEX-BUILDER",),
                    "hyp010_action": "shiv",
                },
            },
        ),
        # Replicate HYP-020 & HYP-010 on controlled-CD carrier E3
        ExperimentSpec(
            exp_id="G5_ctrl_hyp020",
            group="exp_g",
            label="实验 G（控冷却 E3）：启用 HYP-020（静默风暴打袖剑风暴）",
            description="在控冷却 E3 上独立检验 HYP-020 的单目标 DPS 净收益",
            builder_kind="isolated_factorial",
            provenance_note="unverified_variant_hypothesis (HYP-020 on E3)",
            ref_exp_id="E3_commfull_resmin",
            params={
                "cd_mode": "comm_full_cds",
                "gcd_mode": "research_min_fb",
                "cfg_overrides": {"enable_rules": ("HYP-020-DANCE-SINGLE-SILENT-STORM-CANDIDATE",)},
            },
        ),
        ExperimentSpec(
            exp_id="G6_ctrl_hyp010_toss",
            group="exp_g",
            label="实验 G（控冷却 E3）：启用 HYP-010（飞镖投掷）",
            description="在控冷却 E3 上独立检验 HYP-010（shuriken_toss）的单目标 DPS 净收益",
            builder_kind="isolated_factorial",
            provenance_note="unverified_variant_hypothesis (HYP-010 shuriken_toss on E3)",
            ref_exp_id="E3_commfull_resmin",
            params={
                "cd_mode": "comm_full_cds",
                "gcd_mode": "research_min_fb",
                "cfg_overrides": {
                    "enable_rules": ("HYP-010-AFTER-SECRET-EDGE4-FLEX-BUILDER",),
                    "hyp010_action": "shuriken_toss",
                },
            },
        ),
        ExperimentSpec(
            exp_id="G7_ctrl_hyp010_shiv",
            group="exp_g",
            label="实验 G（控冷却 E3）：启用 HYP-010（毒刃）",
            description="在控冷却 E3 上独立检验 HYP-010（shiv）的单目标 DPS 净收益",
            builder_kind="isolated_factorial",
            provenance_note="unverified_variant_hypothesis (HYP-010 shiv on E3)",
            ref_exp_id="E3_commfull_resmin",
            params={
                "cd_mode": "comm_full_cds",
                "gcd_mode": "research_min_fb",
                "cfg_overrides": {
                    "enable_rules": ("HYP-010-AFTER-SECRET-EDGE4-FLEX-BUILDER",),
                    "hyp010_action": "shiv",
                },
            },
        ),
        ExperimentSpec(
            exp_id="G8_ctrl_hyp020_plus_prep_ss",
            group="exp_g",
            label="实验 G（控冷却 E3）：HYP-020 + 满点补生成静默风暴用袖剑风暴",
            description="在控冷却 E3 上组合检验低点与满点补生成均消费静默风暴的单目标 DPS 收益",
            builder_kind="isolated_factorial",
            provenance_note="unverified_variant_hypothesis (HYP-020 + silent_storm_shuriken on E3)",
            ref_exp_id="E3_commfull_resmin",
            params={
                "cd_mode": "comm_full_cds",
                "gcd_mode": "research_min_fb",
                "cfg_overrides": {
                    "enable_rules": ("HYP-020-DANCE-SINGLE-SILENT-STORM-CANDIDATE",),
                    "gcd030_candidate": "silent_storm_shuriken",
                    "gcd035_candidate": "silent_storm_shuriken",
                },
            },
        ),
    ])

    return specs


def all_experiment_specs() -> list[ExperimentSpec]:
    return build_benchmark_specs() + build_ablation_specs()
