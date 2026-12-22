"""Reproduce Phase 8.5 simulations from the repository root."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
import hashlib
import itertools
import json
from math import sqrt
from pathlib import Path
import re
from shutil import which
from statistics import NormalDist, mean, stdev
import subprocess
import time

from battle_analysis.paths import display, resolve, write_json

PROJECT = resolve("research/rotation-optimization-gpt")
OUTPUT = resolve("results/rotation-optimization-gpt")
PROFILE = resolve("research/simc-feasibility/profiles/didada_base.simc")
SIMC_COMMIT = "98b7c5e0d0598af4299c36b9dca1d89b25095914"
VERSION = "12.1.7.71319"


@dataclass(frozen=True)
class Scenario:
    duration: int
    targets: int = 1
    hp: int = 0
    profile: str = "didada"
    events: str = ""
    bugs: int | None = None


DEV = {
    "single": Scenario(240),
    "cleave": Scenario(162, 4),
    "mid": Scenario(201, 2),
}
# A seed block is the replication unit for direction checks. Fight choices
# come from this manifest and never become APL input.
HOLDOUT = {
    "short": Scenario(127),
    "long": Scenario(307),
    "health": Scenario(2400, hp=83_000_000),
    "duo": Scenario(223, 2, profile="haste"),
    "pack": Scenario(269, 6, profile="mastery"),
    "waves": Scenario(251, profile="haste", events=(
        "adds,count=4,first=9,duration=16,cooldown=49"
        "/adds,count=2,first=34,duration=10,cooldown=49"
        "/invulnerable,first=47,duration=2.5,cooldown=49"
    )),
}
PHASE8 = {"phase8_time": Scenario(240), "phase8_health": Scenario(2400, hp=100_000_000)}
DIAGNOSTIC = {
    "mechanic_single": Scenario(184, bugs=0),
    "mechanic_duo": Scenario(184, 2, bugs=0),
    "mechanic_duo_default": Scenario(184, 2),
    "health_smoke": Scenario(1500, hp=41_000_000),
    "waves_smoke": Scenario(100, events=(
        "adds,count=3,first=8,duration=13,cooldown=33"
        "/invulnerable,first=28,duration=2,cooldown=33"
    )),
}
SCENARIOS = DEV | HOLDOUT | PHASE8 | DIAGNOSTIC
DEV_SEED = 874103
HOLDOUT_SEEDS = (36422173, 64281301, 93930217)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def character(name):
    profile = PROFILE.read_text()
    if name == "didada":
        return profile
    # Controlled differential gear ratings, preserving all item and talent IDs.
    if name == "haste":
        # Exxiw's logged spec utility choice; core Trickster DPS talents are shared.
        return profile.replace("/112586:1", "/136807:1") + "\ngear_haste_rating=3600\n"
    if name == "mastery":
        return profile + "\ngear_mastery_rating=3600\n"
    raise ValueError(f"Unknown character {name}")


def render(scenario, apl, seed, count):
    if any(line.startswith("actions") for line in character(scenario.profile).splitlines()):
        raise ValueError("The common character profile contains an APL")
    if any(not line.startswith(("actions", "#")) for line in apl.splitlines() if line.strip()):
        raise ValueError("APL includes non-action options")
    # Plain Patchwerk clears explicit raid events in sim_t::init_fight_style.
    style = "CastingPatchwerk" if scenario.events else "Patchwerk"
    settings = [
        f"fight_style={style}", f"desired_targets={scenario.targets}",
        f"max_time={scenario.duration}", f"fixed_time={int(not scenario.hp)}",
        "vary_combat_length=0", "optimal_raid=1", "threads=1", "deterministic=1",
        f"seed={seed}", f"iterations={count + 1}", "report_details=1",
        "report_iteration_data=0.5", "separate_stats_by_actions=0",
    ]
    if scenario.events:
        settings.append(f"raid_events={scenario.events}")
    if scenario.hp:
        settings.append(f"override.target_health={scenario.hp}")
    actor_options = "" if scenario.bugs is None else f"bugs={scenario.bugs}\n"
    return "\n".join(settings) + "\n\n" + character(scenario.profile) + "\n" + actor_options + apl


def stat(entry):
    return {k: entry[k] for k in ("mean", "min", "max", "std_dev") if k in entry}


def percentile(values, q):
    position = (len(values) - 1) * q
    lower = int(position)
    return values[lower] + (values[min(lower + 1, len(values) - 1)] - values[lower]) * (position - lower)


def metrics(data, scenario, count):
    sim = data["sim"]
    player, = sim["players"]
    cd = player["collected_data"]
    if scenario.events:
        planned = [event.partition(",")[0] for event in scenario.events.split("/")]
        active = [event["type"] for event in sim.get("raid_events", [])]
        if active != planned + ["casting"]:
            raise ValueError(f"Configured raid events differ from SimC report: {planned} vs {active}")
    if cd["dps"]["count"] != count:
        raise ValueError(f"Expected {count} iterations, got {cd['dps']['count']}")
    dps = stat(cd["dps"])
    if scenario.hp:
        if cd["dmg"]["min"] < scenario.hp or cd["fight_length"]["max"] >= 2 * scenario.duration - 1:
            raise ValueError("Fixed-health target failed the complete-kill audit")
    elif any(abs(cd["fight_length"][k] - scenario.duration) > 0.001 for k in ("min", "max")):
        raise ValueError(f"Unexpected fixed duration: {cd['fight_length']}")
    iteration = sim.get("iteration_data", {})
    scores = sorted(row["metric"] for key in ("high", "low") for row in iteration.get(key, []))
    if len(scores) != count or abs(mean(scores) - dps["mean"]) > 1:
        raise ValueError(f"Unexpected DPS sample count or mean: {len(scores)}")
    dps["percentiles"] = [round(percentile(scores, q), 3) for q in (.05, .50, .95)]
    dps["se"] = stdev(scores) / sqrt(count)
    duration = stat(cd["fight_length"])
    duration["se"] = sim["statistics"]["simulation_length"]["mean_std_dev"]
    actor = {key: player.get(key) for key in
             ("race", "level", "talents", "bugs", "gear", "dbc", "potion", "flask",
              "food", "augmentation", "temporary_enchant")}
    alignment = {}
    actions = cd["action_sequence"]
    for name in ("shadow_blades", "shadow_dance", "secret_technique", "goremaws_bite", "coup_de_grace"):
        selected = [a for a in actions if a["name"] == name and not a["queue_failed"]]
        alignment[name] = [
            [round(a["time"], 3), a["resources"].get("combo_points"),
             a["resources"].get("energy"),
             [b["name"] for b in a["buffs"] if b["name"] in
              ("shadow_dance", "shadow_blades", "ancient_arts", "the_rotten")]]
            for a in selected
        ]
    environment = {
        "options": {key: value for key, value in sim["options"].items() if key != "seed"},
        "overrides": sim["overrides"],
        "raid_events": sim.get("raid_events", []),
        "target_names": [t["name"] for t in sim["targets"]],
    }
    return {
        "dps": dps, "duration": duration, "damage": stat(cd["dmg"]),
        "alignment_first_iteration": alignment,
        "overflow": {r: v["mean"] for r, v in cd.get("resource_overflowed", {}).items()},
        "environment_sha256": digest(json.dumps(environment, sort_keys=True).encode()),
        "environment_audit_version": 2,
        "combatant_sha256": digest(json.dumps(actor, sort_keys=True).encode()),
        "waiting": cd.get("waiting_time", {}).get("mean", 0.0),
        "stats": cd.get("buffed_stats", {}),
        "actions": {
            a["name"]: [a.get("num_executes", {}).get("mean", 0),
                        a.get("compound_amount", 0) / duration["mean"]]
            for a in player.get("stats", [])
        },
        "buffs": {buff["name"]: buff.get("uptime", 0) for buff in player.get("buffs", [])},
    }


def run(binary, binary_hash, batch, name, apl, key, seed, count):
    scenario = SCENARIOS[key]
    profile = render(scenario, apl, seed, count)
    target = OUTPUT / batch / f"{key}--{name}--{seed}--{count}"
    target.mkdir(parents=True, exist_ok=True)
    profile_hash = digest(profile.encode())
    result_path = target / "metrics.json"
    report = target / "raw.json"
    if result_path.is_file():
        existing = json.loads(result_path.read_text())
        if existing["profile_sha256"] == profile_hash and existing["binary_sha256"] == binary_hash:
            if existing.get("environment_audit_version") == 2:
                return existing
            log = target / "run.log"
            if report.is_file() and log.is_file():
                existing.update(metrics(json.loads(report.read_text()), scenario, count))
                existing["warnings"] = extract_warnings(log.read_text())
                write_json(result_path, existing)
                return existing
            # A pruned legacy cache must run SimC again before the new audit.
    (target / "input.simc").write_text(profile)
    # /usr/bin/time uses POSIX seconds for process CPU time on both macOS and Linux.
    started = time.monotonic()
    process = subprocess.run(
        ["/usr/bin/time", "-p", str(binary), str(target / "input.simc"),
         f"json2={report}", "output=/dev/null"],
        capture_output=True, text=True, timeout=900,
    )
    output = process.stdout + process.stderr
    (target / "run.log").write_text(output)
    if process.returncode:
        raise RuntimeError(f"{display(target)} returned {process.returncode}\n{output[-2000:]}")
    warnings = extract_warnings(output)
    if any("Implementation Not Yet Verified:" not in line for line in warnings):
        raise RuntimeError(f"{display(target)} warnings: {warnings}")
    data = json.loads(report.read_text())
    dbc = data["sim"]["options"]["dbc"]
    if dbc["version_used"] != "Live" or dbc["Live"]["wow_version"] != VERSION:
        raise ValueError(f"{display(target)} SimC client version differs from {VERSION}")
    if not data.get("git_revision") or not SIMC_COMMIT.startswith(data["git_revision"]):
        raise ValueError(f"{display(target)} SimC revision differs from {SIMC_COMMIT}")
    result = {
        "strategy": name, "scenario": key, "settings": asdict(scenario),
        "seed": seed, "iterations": count, "profile_sha256": profile_hash,
        "apl_sha256": digest(apl.encode()), "binary_sha256": binary_hash,
        "reported_git_revision": data.get("git_revision"), "warnings": warnings,
        "wall_seconds": round(time.monotonic() - started, 3),
        "cpu_seconds": sum(float(val) for val in re.findall(r"^(?:user|sys) (\d+\.\d+)\s*$", output, re.M)),
        **metrics(data, scenario, count),
    }
    write_json(result_path, result)
    return result


def extract_warnings(output):
    return [line for line in output.splitlines()
            if "warning:" in line.lower() or "Implementation Not Yet Verified:" in line]


def compare(candidate, reference, metric="dps", critical=1.96):
    pairs = list(zip(sorted(candidate, key=lambda r: r["seed"]),
                     sorted(reference, key=lambda r: r["seed"]), strict=True))
    for a, b in pairs:
        fields = ("seed", "scenario", "settings", "iterations", "stats", "combatant_sha256",
                  "binary_sha256", "environment_sha256")
        if any(a[field] != b[field] for field in fields):
            raise ValueError("A/B simulation environment or combatant differs")
    left = mean(a[metric]["mean"] for a, _ in pairs)
    right = mean(b[metric]["mean"] for _, b in pairs)
    se = sqrt(sum(a[metric]["se"] ** 2 + b[metric]["se"] ** 2 for a, b in pairs)) / len(pairs)
    delta = left - right
    return {
        "candidate": left, "reference": right, "delta": delta,
        "relative_pct": 100 * delta / right,
        "interval": [delta - critical * se, delta + critical * se],
        "seed_deltas": [a[metric]["mean"] - b[metric]["mean"] for a, b in pairs],
    }


def execute(binary, batch, entries, scenarios, seeds, count, jobs):
    keys = list(itertools.product(entries, scenarios, seeds))
    binary_hash = digest(binary.read_bytes())
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        futures = [
            pool.submit(run, binary, binary_hash, batch, name, entries[name], key, seed, count)
            for name, key, seed in keys
        ]
        return [future.result() for future in futures]


def verify_acceptance(path, apl, control):
    if path is None:
        raise SystemExit("Official comparisons require the reviewed Phase 8 acceptance manifest.")
    protocol = json.loads(path.read_text())
    if not re.fullmatch(r"[0-9a-f]{40}", protocol["phase8_accepted_commit"]):
        raise ValueError("Invalid accepted Phase 8 commit")
    if protocol["simc_commit"] != SIMC_COMMIT:
        raise ValueError("Update the runner to match the corrected SimC version")
    if protocol["character_sha256"] != digest(PROFILE.read_bytes()):
        raise ValueError("Update the runner to use the accepted common character")
    expected = json.loads((PROJECT / "freeze.json").read_text())
    if (
        expected["candidate_sha256"] != digest(apl.encode())
        or expected["community_sha256"] != digest(control.encode())
        or expected["holdout"] != {key: asdict(scenario) for key, scenario in HOLDOUT.items()}
        or expected["holdout_seeds"] != list(HOLDOUT_SEEDS)
        or expected["effective_iterations_per_arm_per_seed"] != 1000
    ):
        raise ValueError("Candidate or holdout protocol differs from its freeze")
    subprocess.run(["git", "merge-base", "--is-ancestor", expected["phase8_exploration_base"],
                    protocol["phase8_accepted_commit"]], check=True, cwd=resolve("."))
    return protocol


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", choices=("smoke", "dev", "diagnostic", "calibrate", "holdout", "phase8"))
    parser.add_argument("--simc", default=which("simc"))
    parser.add_argument("--jobs", type=int, default=5)
    parser.add_argument("--accepted-protocol", type=resolve,
                        help="Reviewed Phase 8 acceptance manifest, required for official runs.")
    args = parser.parse_args()
    binary = Path(args.simc).resolve()
    apls = {name: (PROJECT / "apls" / f"{name}.simc").read_text() for name in ("community", "independent")}
    protocol = None
    if args.batch in ("holdout", "phase8"):
        protocol = verify_acceptance(args.accepted_protocol, apls["independent"], apls["community"])
    keys, seeds, count = {
        "smoke": (["single"], [DEV_SEED], 20),
        "dev": (DEV, [DEV_SEED], 300),
        "diagnostic": (DIAGNOSTIC, (124067, 224071), 450),
        "holdout": (HOLDOUT, HOLDOUT_SEEDS, 1000),
        "phase8": (PHASE8, (20261206, 20261213, 20261220), 1000),
        "calibrate": (PHASE8, (20261206, 20261213, 20261220), 1000),
    }[args.batch]
    if args.batch == "calibrate":
        runs = execute(binary, args.batch, {"community": apls["community"]}, keys, seeds, count, args.jobs)
        write_json(OUTPUT / "calibrate.json", {"runs": runs})
        for key in keys:
            selected = [r for r in runs if r["scenario"] == key]
            print(key, mean(r["dps"]["mean"] for r in selected),
                  mean(r["duration"]["mean"] for r in selected))
        return
    runs = execute(binary, args.batch, apls, keys, seeds, count, args.jobs)
    comparisons = {}
    families = len(keys) + sum(bool(SCENARIOS[key].hp) for key in keys)
    critical = NormalDist().inv_cdf(1 - .05 / (2 * families)) if args.batch == "holdout" else 1.96
    for key in keys:
        a = [r for r in runs if r["strategy"] == "independent" and r["scenario"] == key]
        b = [r for r in runs if r["strategy"] == "community" and r["scenario"] == key]
        comparisons[key] = {"dps": compare(a, b, critical=critical)}
        if SCENARIOS[key].hp:
            comparisons[key]["ttk"] = compare(a, b, "duration", critical)
    result = {"comparisons": comparisons, "runs": runs}
    if protocol:
        result["accepted_phase8"] = protocol
    if args.batch == "holdout":
        result["stable_improvement"] = all(
            delta["interval"][0] > 0 and all(x > 0 for x in delta["seed_deltas"])
            for delta in (cell["dps"] for cell in comparisons.values())
        ) and all(
            delta["interval"][1] < 0 and all(x < 0 for x in delta["seed_deltas"])
            for delta in (cell["ttk"] for cell in comparisons.values() if "ttk" in cell)
        )
    write_json(OUTPUT / f"{args.batch}.json", result)
    print(json.dumps({k: v for k, v in result.items() if k != "runs"}, indent=2))


if __name__ == "__main__":
    main()
