"""Multi-Objective Automated Coordinator-Descent + Cross-Seed Pruning Optimizer for Phase 8.5 v2.

Optimizes over a structured Trickster Subtlety Rogue decision space using a 4-scenario
dev composite objective (dev_100m_hp 45%, dev_240s 25%, dev_3t 15%, dev_hac 15%) strictly
on dev seeds (`20261299` for search, `20261297` for cross-seed leave-one-out pruning).
Never touches official Phase 8 seeds (`20261206/13/20`) or V2 Holdout seeds (`20270201-03`).
"""

from __future__ import annotations

import json
import sys
import time
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any

OPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = OPT_DIR.parent.parent
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(OPT_DIR))

from sim_harness import DEV_SEED_FAST, Scenario, SimResult, run_sim, welch_test

DEV_SEED_PRUNE = 20261297  # Independent second dev seed exclusively for v2 pruning

DM_STORM = "(time-action.shuriken_storm.last_used>buff.shadow_dance.elapsed)"
DM_BS = "(time-action.backstab.last_used>buff.shadow_dance.elapsed)"
DM_SHIV = "(time-action.shiv.last_used>buff.shadow_dance.elapsed)"


@dataclass
class StrategyConfig:
    ood_apex: str = "st_st5_all"          # off, st_st5_noSB, st_st5_all, st_st5_cp7, st_st6_all
    dance_aa_guard: bool = True           # wait 1 GCD for Backstab to proc AA if ST>=5 before regular Dance
    sb_res: str = "dur-8"                 # 25-dur, 28-dur, dur-10, dur-8, dur-6, fix10, fix11, fix12
    pool_st: float = 6.0                  # 5.0, 5.5, 6.0, 6.5, 7.0
    gore_pre_mode: str = "v1_1.5"         # v1_1.5, pre_sb_1.5, pre_all_2.0, pre_all_1.0
    gore_hold: int = 25                   # 0, 15, 20, 25, 30
    sb_wait_gore: bool = True             # prevent off-GCD SB firing 0.25s ahead of on-GCD Goremaw
    d2_mode: str = "smart_aa_eb4"         # imm, v1_6.0, v1_5.5, smart_aa_eb4
    apex_sec_pre: str = "gcd.max"         # 0, gcd.max, 1.2
    hold_last_sc: bool = True             # hold last Supercharge charge 1 GCD for SecTech <= 1.5s
    trinket_with_gore: bool = True        # sync 20s Trinket + 30s Potion with pre-SB Goremaw
    energy_pool: int = 60                 # 50, 55, 60, 65
    cp_sec_coup: str = "7_both"           # 6, 7_sec_only, 7_both
    bp_aoe_mode: str = "t3_6_t4_0_aoedance"  # t3_6_t4_0, t3_5_t4_0, t3_6_t4_0_aoedance, t3_4_t4_0_aoedance
    dansemacabre_micro: str = "storm+bs"  # practical_storm_only, storm+bs, storm+bs+shiv
    vanish_meld_mode: str = "simple"      # simple, vanish_no_ss, vanish_no_ss+meld_ls25
    opener_storm: bool = False            # False, True


def render_apl(cfg: StrategyConfig) -> str:
    sb_res_map = {
        "25-dur": "cooldown.shadow_blades.remains>=25-cooldown.secret_technique.duration",
        "28-dur": "cooldown.shadow_blades.remains>=28-cooldown.secret_technique.duration",
        "dur-10": "cooldown.shadow_blades.remains>=cooldown.secret_technique.duration-10",
        "dur-8": "cooldown.shadow_blades.remains>=cooldown.secret_technique.duration-8",
        "dur-6": "cooldown.shadow_blades.remains>=cooldown.secret_technique.duration-6",
        "fix10": "cooldown.shadow_blades.remains>=10",
        "fix11": "cooldown.shadow_blades.remains>=11",
        "fix12": "cooldown.shadow_blades.remains>=12",
    }
    sb_res_expr = sb_res_map[cfg.sb_res]

    aoe_dance_bypass = "aoedance" in cfg.bp_aoe_mode
    sb_res_full = (
        f"({sb_res_expr})|(variable.targets>=3&cooldown.shadow_dance.charges_fractional>=1.90)"
        if aoe_dance_bypass
        else f"({sb_res_expr})"
    )

    gore_hold_expr = f"&(buff.shadow_blades.up|cooldown.shadow_blades.remains>{cfg.gore_hold})" if cfg.gore_hold > 0 else ""
    if cfg.gore_pre_mode == "v1_1.5":
        gore_sb = "cooldown.shadow_blades.ready&cooldown.shadow_dance.charges_fractional>=1&buff.ancient_arts.up&cooldown.secret_technique.ready"
        gore_sd_rem = "1.5"
    elif cfg.gore_pre_mode == "pre_sb_1.5":
        gore_sb = "cooldown.shadow_blades.remains<=1.5&cooldown.shadow_dance.charges_fractional>=1&buff.ancient_arts.up&cooldown.secret_technique.remains<=1.5"
        gore_sd_rem = "1.5"
    elif cfg.gore_pre_mode == "pre_all_2.0":
        gore_sb = "cooldown.shadow_blades.ready&cooldown.shadow_dance.charges_fractional>=1&buff.ancient_arts.up&cooldown.secret_technique.ready"
        gore_sd_rem = "2.0"
    elif cfg.gore_pre_mode == "pre_all_1.0":
        gore_sb = "cooldown.shadow_blades.ready&cooldown.shadow_dance.charges_fractional>=1&buff.ancient_arts.up&cooldown.secret_technique.ready"
        gore_sd_rem = "1.0"
    else:
        raise ValueError(cfg.gore_pre_mode)

    gore_guard_sb = "&(cooldown.goremaws_bite.remains>1.5|fight_remains<=20)" if cfg.sb_wait_gore else ""
    dance_aa_g = "&(buff.ancient_arts.up|buff.shadow_techniques.stack<5)" if cfg.dance_aa_guard else ""

    if cfg.d2_mode == "imm":
        d2_cond = "buff.shadow_blades.up"
    elif cfg.d2_mode == "v1_6.0":
        d2_cond = "buff.shadow_blades.up&(cooldown.secret_technique.remains<=6.0|buff.shadow_blades.remains<=6.0)"
    elif cfg.d2_mode == "v1_5.5":
        d2_cond = "buff.shadow_blades.up&(cooldown.secret_technique.remains<=5.5|buff.shadow_blades.remains<=5.5)"
    elif cfg.d2_mode == "smart_aa_eb4":
        d2_cond = "buff.shadow_blades.up&(cooldown.secret_technique.remains<=6.0|buff.shadow_blades.remains<=6.0|(combo_points>=6&(buff.ancient_arts.up|buff.escalating_blade.stack=4)))"
    else:
        raise ValueError(cfg.d2_mode)

    if cfg.trinket_with_gore:
        pre_sb_ready = "(cooldown.shadow_blades.ready&cooldown.shadow_dance.charges_fractional>=1&buff.ancient_arts.up&cooldown.secret_technique.ready&buff.slice_and_dice.up&combo_points>=6)"
        pot_cond = f"buff.shadow_blades.up|{pre_sb_ready}|fight_remains<30"
        trk1_sb = f"(buff.shadow_blades.up|{pre_sb_ready}|fight_remains<=20)"
    else:
        pot_cond = "buff.shadow_blades.up|fight_remains<30"
        trk1_sb = "(buff.shadow_blades.up|fight_remains<=20)"

    if cfg.vanish_meld_mode == "simple":
        vanish_cond = "!variable.in_stealth&energy>=50&combo_points<=2"
        meld_cond = "energy>=50&!variable.in_stealth&combo_points.deficit>=2"
    elif cfg.vanish_meld_mode == "vanish_no_ss":
        vanish_cond = "!variable.in_stealth&energy>=40&combo_points<=2&(time<5|!buff.silent_storm.up|buff.shadow_blades.up|fight_remains<20)"
        meld_cond = "energy>=50&!variable.in_stealth&combo_points.deficit>=2"
    elif cfg.vanish_meld_mode == "vanish_no_ss+meld_ls25":
        vanish_cond = "!variable.in_stealth&energy>=40&combo_points<=2&(time<5|!buff.silent_storm.up|buff.shadow_blades.up|fight_remains<20)"
        meld_cond = "energy>=50&!variable.in_stealth&combo_points.deficit>=2&(buff.shadow_blades.up|buff.lingering_shadow.stack<25|fight_remains<20)"
    else:
        raise ValueError(cfg.vanish_meld_mode)

    apex_sec = "cooldown.secret_technique.ready" if cfg.apex_sec_pre == "0" else f"cooldown.secret_technique.remains<={cfg.apex_sec_pre}"
    apex_trig = f"(buff.supercharge_1.up|{apex_sec})"

    apex_lines = [
        f"actions.apex_prep=shuriken_storm,if=variable.need_aa&{apex_trig}&variable.targets>=3-set_bonus.midnight_season_2_2pc&combo_points>=6",
    ]
    if cfg.dansemacabre_micro == "practical_storm_only":
        apex_lines.append(f"actions.apex_prep+=/shuriken_storm,if=variable.need_aa&{apex_trig}&buff.shadow_dance.up&buff.silent_storm.up&combo_points>=6")
    elif cfg.dansemacabre_micro == "storm+bs":
        apex_lines.extend([
            f"actions.apex_prep+=/shuriken_storm,if=variable.need_aa&{apex_trig}&buff.shadow_dance.up&(buff.silent_storm.up|(talent.danse_macabre&{DM_STORM}))&combo_points>=6",
            f"actions.apex_prep+=/backstab,if=variable.need_aa&{apex_trig}&buff.shadow_dance.up&talent.danse_macabre&{DM_BS}&variable.targets<2&combo_points>=6",
        ])
    elif cfg.dansemacabre_micro == "storm+bs+shiv":
        apex_lines.extend([
            f"actions.apex_prep+=/shiv,if=variable.need_aa&{apex_trig}&buff.shadow_dance.up&talent.danse_macabre&{DM_SHIV}&buff.escalating_blade.stack=4&variable.targets<2&combo_points>=6",
            f"actions.apex_prep+=/shuriken_storm,if=variable.need_aa&{apex_trig}&buff.shadow_dance.up&(buff.silent_storm.up|(talent.danse_macabre&{DM_STORM}))&combo_points>=6",
            f"actions.apex_prep+=/backstab,if=variable.need_aa&{apex_trig}&buff.shadow_dance.up&talent.danse_macabre&{DM_BS}&variable.targets<2&combo_points>=6",
        ])
    apex_lines.append(f"actions.apex_prep+=/shadowstrike,if=variable.need_aa&{apex_trig}&combo_points>=6")

    # AoE SB unlock + Out-of-dance Mastery-scaled Finisher Shadow Clone overcap
    apex_lines.append("actions.apex_prep+=/shuriken_storm,if=!variable.in_stealth&variable.need_aa&cooldown.shadow_blades.ready&variable.targets>=3-set_bonus.midnight_season_2_2pc&combo_points>=6")
    if cfg.ood_apex == "st_st5_noSB":
        apex_lines.extend([
            "actions.apex_prep+=/gloomblade,if=!variable.in_stealth&!buff.shadow_blades.up&variable.need_aa&variable.targets<2&combo_points>=6",
            "actions.apex_prep+=/backstab,if=!variable.in_stealth&!buff.shadow_blades.up&variable.need_aa&variable.targets<2&combo_points>=6",
        ])
    elif cfg.ood_apex == "st_st5_all":
        apex_lines.extend([
            "actions.apex_prep+=/gloomblade,if=!variable.in_stealth&variable.need_aa&variable.targets<2&combo_points>=6",
            "actions.apex_prep+=/backstab,if=!variable.in_stealth&variable.need_aa&variable.targets<2&combo_points>=6",
        ])
    elif cfg.ood_apex == "st_st5_cp7":
        apex_lines.extend([
            "actions.apex_prep+=/gloomblade,if=!variable.in_stealth&variable.need_aa&variable.targets<2&combo_points>=7",
            "actions.apex_prep+=/backstab,if=!variable.in_stealth&variable.need_aa&variable.targets<2&combo_points>=7",
        ])
    elif cfg.ood_apex == "st_st6_all":
        apex_lines.extend([
            "actions.apex_prep+=/gloomblade,if=!variable.in_stealth&variable.need_aa&buff.shadow_techniques.stack>=6&variable.targets<2&combo_points>=6",
            "actions.apex_prep+=/backstab,if=!variable.in_stealth&variable.need_aa&buff.shadow_techniques.stack>=6&variable.targets<2&combo_points>=6",
        ])

    sec_cp = 6 if cfg.cp_sec_coup == "6" else 7
    coup_cp = 7 if cfg.cp_sec_coup == "7_both" else 6
    sc_hold_evis = "&!(buff.supercharge_1.up&!buff.supercharge_2.up&cooldown.secret_technique.remains<=1.5)" if cfg.hold_last_sc else ""

    if cfg.bp_aoe_mode.startswith("t3_6"):
        t3_pool = 6
    elif cfg.bp_aoe_mode.startswith("t3_5"):
        t3_pool = 5
    elif cfg.bp_aoe_mode.startswith("t3_4"):
        t3_pool = 4
    else:
        t3_pool = 6

    bp_cond = (
        f"variable.targets>=(3-talent.potent_powder)&("
        f"(variable.targets>=4&(!cooldown.shadow_blades.ready|buff.ancient_arts.up))|"
        f"(variable.targets=3&cooldown.secret_technique.remains>={t3_pool})|"
        f"(variable.targets<=2&cooldown.secret_technique.remains>={cfg.pool_st:g})|"
        f"fight_remains<=8|buff.shadow_dance.up|buff.shadow_blades.up)"
    )

    build_lines = []
    if cfg.opener_storm:
        build_lines.append("shuriken_storm,if=buff.stealth.up&buff.silent_storm.up&buff.premeditation.up")
    build_lines.extend([
        "shuriken_storm,if=buff.shadow_dance.up&buff.premeditation.up",
        "shadowstrike,if=variable.targets<=2-set_bonus.midnight_season_2_2pc",
        "shuriken_storm,if=variable.targets>1",
        "gloomblade,if=variable.targets<2&!variable.in_stealth",
        "backstab,if=variable.targets<2",
    ])

    lines = [
        "actions.precombat=apply_poison",
        "actions.precombat+=/snapshot_stats",
        "actions.precombat+=/variable,name=trinket_sync_slot,value=1,if=trinket.1.has_use_buff&(!trinket.2.has_use_buff|trinket.1.cooldown.duration>=trinket.2.cooldown.duration)",
        "actions.precombat+=/variable,name=trinket_sync_slot,value=2,if=trinket.2.has_use_buff&(!trinket.1.has_use_buff|trinket.2.cooldown.duration>trinket.1.cooldown.duration)",
        "actions.precombat+=/stealth",
        "",
        "actions=variable,name=in_stealth,value=buff.shadow_dance.up|buff.stealth.up|buff.vanish.up",
        "actions+=/variable,name=targets,value=spell_targets.shuriken_storm",
        "actions+=/variable,name=ready_dance,value=!variable.in_stealth&energy>=30&buff.slice_and_dice.up&combo_points>=6",
        "actions+=/variable,name=need_aa,value=talent.ancient_arts_3&!buff.ancient_arts.up&buff.shadow_techniques.stack>=5",
        "actions+=/stealth",
        "actions+=/call_action_list,name=cds",
        "actions+=/call_action_list,name=apex_prep",
        "actions+=/call_action_list,name=finish,if=combo_points>=6",
        f"actions+=/call_action_list,name=build,if=variable.in_stealth|energy>{cfg.energy_pool}",
        "",
        f"actions.cds=potion,if={pot_cond}",
        f"actions.cds+=/use_items,slots=trinket1,if=(variable.trinket_sync_slot=1&{trk1_sb}|(variable.trinket_sync_slot=2&(!trinket.2.cooldown.ready&cooldown.shadow_blades.remains>20))|!variable.trinket_sync_slot)",
        "actions.cds+=/use_items,slots=trinket2,if=(variable.trinket_sync_slot=2&(buff.shadow_blades.up|fight_remains<=20)|(variable.trinket_sync_slot=1&(!trinket.1.cooldown.ready&cooldown.shadow_blades.remains>20))|!variable.trinket_sync_slot)",
        "actions.cds+=/blood_fury,if=(buff.shadow_blades.up&buff.shadow_dance.up)|fight_remains<20",
        "actions.cds+=/berserking,if=(buff.shadow_blades.up&buff.shadow_dance.up)|fight_remains<20",
        "actions.cds+=/fireblood,if=(buff.shadow_blades.up&buff.shadow_dance.up)|fight_remains<20",
        "actions.cds+=/ancestral_call,if=buff.shadow_blades.up",
        f"actions.cds+=/goremaws_bite,if=!variable.in_stealth&buff.slice_and_dice.up&({gore_sb}|cooldown.shadow_dance.ready&cooldown.secret_technique.remains<={gore_sd_rem}&({sb_res_full}){gore_hold_expr})",
        f"actions.cds+=/shadow_blades,if=variable.ready_dance&cooldown.shadow_dance.charges_fractional>=1&buff.ancient_arts.up&cooldown.secret_technique.ready{gore_guard_sb}|fight_remains<=20",
        f"actions.cds+=/shadow_dance,if=variable.ready_dance&cooldown.secret_technique.ready{dance_aa_g}&({sb_res_full})|fight_remains<=10",
        f"actions.cds+=/shadow_dance,if={d2_cond}",
        f"actions.cds+=/goremaws_bite,if=buff.shadow_dance.up&!buff.ancient_arts.up{gore_hold_expr}|fight_remains<=14",
        f"actions.cds+=/vanish,if={vanish_cond}",
        f"actions.cds+=/shadowmeld,if={meld_cond}",
        "",
        *apex_lines,
        "",
        "actions.finish=eviscerate,if=!buff.slice_and_dice.up",
        f"actions.finish+=/secret_technique,if=buff.shadow_dance.up&combo_points>={sec_cp}",
        f"actions.finish+=/secret_technique,if=cooldown.secret_technique.duration<18&!cooldown.shadow_dance.ready&combo_points>={sec_cp}",
        f"actions.finish+=/coup_de_grace,if=(cooldown.secret_technique.remains>={cfg.pool_st:g}|fight_remains<=8|buff.shadow_dance.up)&combo_points>={coup_cp}",
        f"actions.finish+=/black_powder,if={bp_cond}",
        f"actions.finish+=/eviscerate,if=(cooldown.secret_technique.remains>={cfg.pool_st:g}|fight_remains<=8|buff.shadow_dance.up|buff.shadow_blades.up){sc_hold_evis}",
        "",
        "actions.build=" + build_lines[0],
        *("actions.build+=/" + b for b in build_lines[1:]),
    ]
    return "\n".join(lines) + "\n"


SCENARIOS = [
    ("100m", Scenario(name="dev_100m_hp", fixed_time=0, max_time=2400, target_health=100_000_000), 0.45),
    ("240s", Scenario(name="dev_240s", fixed_time=1, max_time=240), 0.25),
    ("3t", Scenario(name="dev_3t", fixed_time=1, max_time=180, desired_targets=3), 0.15),
    ("hac", Scenario(name="dev_hac", fixed_time=1, max_time=240, fight_style="HecticAddCleave"), 0.15),
]


def evaluate_config(
    label: str,
    cfg: StrategyConfig,
    baselines: dict[str, SimResult],
    seed: int,
    iters: int,
    cache: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    apl = render_apl(cfg)
    key = f"{seed}:{iters}:{apl}"
    if key in cache:
        return cache[key]

    pcts: dict[str, float] = {}
    diffs: dict[str, float] = {}
    dps_map: dict[str, float] = {}
    score = 0.0
    for short, sc, weight in SCENARIOS:
        r = run_sim(f"{label}_{short}", apl, sc, seed=seed, effective_iterations=iters)
        assert len(r.non_item_warnings) == 0, r.non_item_warnings
        assert r.folded_markers == 0, r.folded_markers
        b = baselines[short]
        d = r.dps_mean - b.dps_mean
        p = d / b.dps_mean * 100.0
        pcts[short] = round(p, 3)
        diffs[short] = round(d, 1)
        dps_map[short] = round(r.dps_mean, 1)
        score += weight * p

    rec = {
        "label": label,
        "score_pct": round(score, 4),
        "pcts": pcts,
        "diffs": diffs,
        "dps": dps_map,
        "exec_lines": sum(1 for l in apl.splitlines() if l.strip() and not l.strip().startswith("#")),
        "config": asdict(cfg),
    }
    cache[key] = rec
    return rec


def main() -> None:
    t0 = time.time()
    cache: dict[str, dict[str, Any]] = {}
    sim_jobs = 0
    sim_iters = 0

    def tracked_eval(label: str, cfg: StrategyConfig, baselines: dict[str, SimResult], seed: int, iters: int) -> dict[str, Any]:
        nonlocal sim_jobs, sim_iters
        apl = render_apl(cfg)
        key = f"{seed}:{iters}:{apl}"
        was_cached = key in cache
        rec = evaluate_config(label, cfg, baselines, seed, iters, cache)
        if not was_cached:
            sim_jobs += len(SCENARIOS)
            sim_iters += len(SCENARIOS) * iters
        return rec

    print("=== STAGE 0: BASELINES ON DEV_SEED_FAST (20261299, N=500) ===", flush=True)
    base_fast: dict[str, SimResult] = {}
    for short, sc, _ in SCENARIOS:
        base_fast[short] = run_sim(f"B0_{short}", None, sc, seed=DEV_SEED_FAST, effective_iterations=500)
        sim_jobs += 1
        sim_iters += 500

    best_cfg = StrategyConfig()
    best_rec = tracked_eval("init", best_cfg, base_fast, DEV_SEED_FAST, 500)
    print(f"Init score={best_rec['score_pct']:+.4f}% | pcts={best_rec['pcts']} | diffs={best_rec['diffs']}", flush=True)

    # Coordinate Descent search space
    axes: list[tuple[str, list[Any]]] = [
        ("ood_apex", ["off", "st_st5_noSB", "st_st5_all", "st_st5_cp7", "st_st6_all"]),
        ("sb_res", ["25-dur", "28-dur", "dur-10", "dur-8", "dur-6", "fix10", "fix11", "fix12"]),
        ("pool_st", [5.0, 5.5, 6.0, 6.5, 7.0]),
        ("bp_aoe_mode", ["t3_6_t4_0", "t3_5_t4_0", "t3_6_t4_0_aoedance", "t3_4_t4_0_aoedance"]),
        ("dance_aa_guard", [False, True]),
        ("d2_mode", ["imm", "v1_6.0", "v1_5.5", "smart_aa_eb4"]),
        ("gore_pre_mode", ["v1_1.5", "pre_sb_1.5", "pre_all_2.0", "pre_all_1.0"]),
        ("gore_hold", [0, 15, 20, 25, 30]),
        ("sb_wait_gore", [False, True]),
        ("apex_sec_pre", ["0", "gcd.max", "1.2"]),
        ("hold_last_sc", [False, True]),
        ("trinket_with_gore", [False, True]),
        ("energy_pool", [50, 55, 60, 65]),
        ("cp_sec_coup", ["6", "7_sec_only", "7_both"]),
        ("dansemacabre_micro", ["practical_storm_only", "storm+bs", "storm+bs+shiv"]),
        ("vanish_meld_mode", ["simple", "vanish_no_ss", "vanish_no_ss+meld_ls25"]),
        ("opener_storm", [False, True]),
    ]

    trace_history = [best_rec]
    print("\n=== STAGE 1: COORDINATE DESCENT (2 PASSES, DEV_SEED_FAST=20261299, N=500) ===", flush=True)
    for p_idx in range(1, 3):
        improved_any = False
        print(f"--- Pass {p_idx} ---", flush=True)
        for field, values in axes:
            cur_val = getattr(best_cfg, field)
            best_local_val = cur_val
            best_local_rec = best_rec
            for v in values:
                if v == cur_val:
                    continue
                cand = StrategyConfig(**asdict(best_cfg))
                setattr(cand, field, v)
                rec = tracked_eval(f"p{p_idx}_{field}={v}", cand, base_fast, DEV_SEED_FAST, 500)
                if rec["score_pct"] > best_local_rec["score_pct"] + 0.04:  # require >= +0.04% composite gain
                    best_local_rec = rec
                    best_local_val = v
            if best_local_val != cur_val:
                setattr(best_cfg, field, best_local_val)
                best_rec = best_local_rec
                improved_any = True
                trace_history.append(best_rec)
                print(
                    f"  ACCEPT {field}: {cur_val} -> {best_local_val} | score={best_rec['score_pct']:+.4f}% | "
                    f"100M={best_rec['diffs']['100m']:+.0f} ({best_rec['pcts']['100m']:+.2f}%) "
                    f"240s={best_rec['diffs']['240s']:+.0f} ({best_rec['pcts']['240s']:+.2f}%) "
                    f"3T={best_rec['diffs']['3t']:+.0f} HAC={best_rec['diffs']['hac']:+.0f}",
                    flush=True,
                )
        if not improved_any:
            print("  Converged (no axis gained >= +0.04%).", flush=True)
            break

    # STAGE 2: Cross-Seed Confirmation & Anti-Overfitting Pruning on DEV_SEED_PRUNE (20261297, N=1000)
    print(f"\n=== STAGE 2: CROSS-SEED PRUNING ON DEV_SEED_PRUNE={DEV_SEED_PRUNE} (N=1000) ===", flush=True)
    base_prune: dict[str, SimResult] = {}
    for short, sc, _ in SCENARIOS:
        base_prune[short] = run_sim(f"B0_{short}", None, sc, seed=DEV_SEED_PRUNE, effective_iterations=1000)
        sim_jobs += 1
        sim_iters += 1000

    cd_prune = tracked_eval("cd_winner_prune", best_cfg, base_prune, DEV_SEED_PRUNE, 1000)
    print(f"CD winner on prune seed: score={cd_prune['score_pct']:+.4f}% | diffs={cd_prune['diffs']} | pcts={cd_prune['pcts']}", flush=True)

    # Test dropping/simplifying every optional micro-rule on DEV_SEED_PRUNE (N=1000)
    simplifications: list[tuple[str, str, Any]] = [
        ("drop_opener_storm", "opener_storm", False),
        ("simplify_vanish_meld", "vanish_meld_mode", "simple"),
        ("simplify_dm_practical", "dansemacabre_micro", "practical_storm_only"),
        ("drop_hold_last_sc", "hold_last_sc", False),
        ("drop_trinket_with_gore", "trinket_with_gore", False),
        ("drop_sb_wait_gore", "sb_wait_gore", False),
        ("simplify_d2_v1_6", "d2_mode", "v1_6.0"),
        ("simplify_d2_imm", "d2_mode", "imm"),
        ("drop_gore_hold", "gore_hold", 0),
        ("simplify_cp_6", "cp_sec_coup", "6"),
        ("drop_dance_aa_guard", "dance_aa_guard", False),
        ("drop_ood_apex", "ood_apex", "off"),
        ("drop_apex_sec_pre", "apex_sec_pre", "0"),
    ]
    prune_report = []
    pruned_cfg = StrategyConfig(**asdict(best_cfg))
    for sname, field, simple_val in simplifications:
        if getattr(pruned_cfg, field) == simple_val:
            continue
        test_cfg = StrategyConfig(**asdict(best_cfg))
        setattr(test_cfg, field, simple_val)
        rec = tracked_eval(sname, test_cfg, base_prune, DEV_SEED_PRUNE, 1000)
        delta = rec["score_pct"] - cd_prune["score_pct"]
        keep_complex = delta < -0.05  # Keep complex rule ONLY if removing it costs > 0.05% composite on 2nd dev seed!
        prune_report.append({
            "test": sname,
            "field": field,
            "simple_val": simple_val,
            "delta_score_pct": round(delta, 4),
            "diffs": rec["diffs"],
            "pcts": rec["pcts"],
            "decision": "KEEP_COMPLEX" if keep_complex else "PRUNE_TO_SIMPLE",
        })
        print(
            f"  {sname:24s} | Δscore={delta:+.4f}% | 100M={rec['diffs']['100m']:+.0f} 240s={rec['diffs']['240s']:+.0f} 3T={rec['diffs']['3t']:+.0f} HAC={rec['diffs']['hac']:+.0f} -> {'KEEP' if keep_complex else 'PRUNE'}",
            flush=True,
        )

    # Build final Pruned Independent v2 AND Ultra-Simple Practical v2
    for row in prune_report:
        if row["decision"] == "PRUNE_TO_SIMPLE":
            # Apply non-conflicting simplifications (d2_mode handled carefully: pick highest simple)
            if row["field"] == "d2_mode" and row["test"] == "simplify_d2_imm":
                continue
            setattr(pruned_cfg, row["field"], row["simple_val"])

    pruned_eval = tracked_eval("pruned_v2", pruned_cfg, base_prune, DEV_SEED_PRUNE, 1000)

    prac_cfg = StrategyConfig(**asdict(pruned_cfg))
    prac_cfg.dansemacabre_micro = "practical_storm_only"
    prac_cfg.vanish_meld_mode = "simple"
    prac_cfg.opener_storm = False
    prac_cfg.hold_last_sc = False
    prac_cfg.trinket_with_gore = False
    prac_eval = tracked_eval("practical_v2", prac_cfg, base_prune, DEV_SEED_PRUNE, 1000)

    print(f"\n=== FINAL CROSS-SEED SUMMARY (DEV_SEED_PRUNE={DEV_SEED_PRUNE}, N=1000) ===", flush=True)
    print(f"CD raw    ({cd_prune['exec_lines']} lines): score={cd_prune['score_pct']:+.4f}% | diffs={cd_prune['diffs']} | pcts={cd_prune['pcts']}")
    print(f"Pruned v2 ({pruned_eval['exec_lines']} lines): score={pruned_eval['score_pct']:+.4f}% | diffs={pruned_eval['diffs']} | pcts={pruned_eval['pcts']}")
    print(f"Prac   v2 ({prac_eval['exec_lines']} lines): score={prac_eval['score_pct']:+.4f}% | diffs={prac_eval['diffs']} | pcts={prac_eval['pcts']}")

    out = {
        "elapsed_seconds": round(time.time() - t0, 1),
        "sim_jobs": sim_jobs,
        "sim_effective_iterations": sim_iters,
        "cd_winner": cd_prune,
        "pruned_v2": pruned_eval,
        "practical_v2": prac_eval,
        "prune_report": prune_report,
        "trace_history": trace_history,
    }
    out_path = OPT_DIR / "v2-optimizer-log.json"
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Saved optimizer log to {out_path} ({sim_jobs} jobs, {sim_iters:,} iters, {out['elapsed_seconds']}s)", flush=True)


if __name__ == "__main__":
    main()
