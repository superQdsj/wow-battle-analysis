"""Run reproducible, read-only APL experiments with native SimC controls."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from hashlib import sha256
from itertools import combinations, product
import json
from math import sqrt
import os
from pathlib import Path
import platform
import re
from statistics import mean, NormalDist
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic

from battle_analysis.paths import resolve, write_json
from scenarios import ACCEPTANCE, ACCEPTANCE_ITERATIONS, ACCEPTANCE_SEEDS, DEVELOPMENT, DEVELOPMENT_SEEDS

ROOT = resolve("research/rotation-integration")
OUTPUT = resolve("results/rotation-integration")
GEMINI = resolve("research/rotation-optimization/apls")
GPT = resolve("research/rotation-optimization-gpt")
PROFILE = resolve("research/simc-feasibility/profiles/didada_base.simc")
STOCK = ROOT / "community-explicit.simc"
PIN = "98b7c5e0d0598af4299c36b9dca1d89b25095914"
END = re.compile(r"\bfight_remains\b|\btarget\.time_to_die(?:\.remains|-remains)?\b")
APL_FILES = {
    "gpt": (GPT / "apls/independent-v2.simc", "83f2e1dce843af60d681242619c32890a908506b"),
    "gemini": (GEMINI / "opt_independent_v2.simc", "29b3910"),
    "gemini_practical": (GEMINI / "opt_practical_mplus_v2.simc", "29b3910"),
}


def digest(data):
    return sha256(data if isinstance(data, bytes) else data.encode()).hexdigest()


def arms():
    result = {"community": ""}
    for key, (path, revision) in APL_FILES.items():
        ref = f"{revision}:{path.relative_to(resolve('.'))}"
        frozen = subprocess.check_output(["git", "show", ref], cwd=resolve("."))
        if frozen != path.read_bytes():
            raise ValueError(f"Frozen input differs from {ref}")
        result[key] = frozen.decode()
    if END.search(result["gpt"]):
        raise ValueError("GPT endpoint audit failed")
    result["community_no_end"] = END.sub("99999", STOCK.read_text())
    for key in ("gemini", "gemini_practical"):
        result[f"{key}_no_end"] = END.sub("99999", result[key])
    return result


def render(scene, apl, seed, count):
    profile = PROFILE if scene.profile == "didada" else GPT / f"continuation/profiles/{scene.profile}.simc"
    style = "DungeonRoute" if scene.route_health else "CastingPatchwerk" if scene.events else "Patchwerk"
    config = [
        f"fight_style={style}",
        f"desired_targets={scene.targets}", f"max_time={scene.seconds}",
        f"fixed_time={int(not (scene.health or scene.route_health))}", f"vary_combat_length={scene.vary}",
        "optimal_raid=1", "threads=1", "deterministic=1", "statistics_level=3",
        f"seed={seed}", f"iterations={count + 1}", "report_details=1",
        "report_iteration_data=0", "separate_stats_by_actions=0",
    ]
    if scene.events:
        config.append(f"raid_events={scene.events}")
    if scene.route_health:
        config.append("dungeon_route_smart_targeting=1")
    if scene.health:
        config.append(f"override.target_health={scene.health}")
    character = profile.read_text()
    if re.search(r"^actions", character, re.M):
        raise ValueError(f"Profile contains actions: {profile}")
    return "\n".join(config) + "\n" + character + f"\nbugs={scene.bugs}\n" + apl


def run_one(binary, name, apl, case, scene, seed, count):
    config = render(scene, apl, seed, count)
    tag = f"{case}/{name}/{seed}"
    start = monotonic()
    with TemporaryDirectory(prefix="simc-", dir=OUTPUT) as temp:
        profile = Path(temp) / "input.simc"
        report = Path(temp) / "report.json"
        profile.write_text(config)
        process = subprocess.run(
            ["/usr/bin/time", "-p", str(binary), str(profile), f"json2={report}", "output=/dev/null"],
            capture_output=True, text=True, timeout=240,
        )
        logs = process.stdout + process.stderr
        if process.returncode or not report.exists():
            raise RuntimeError(f"{tag}: {logs[-2500:]}")
        warnings = sorted(set(line.strip() for line in logs.splitlines()
                              if "warning:" in line.lower() or "Implementation Not Yet Verified:" in line))
        if any("Implementation Not Yet Verified:" not in line for line in warnings):
            raise RuntimeError(f"{tag}: {warnings}")
        data = json.loads(report.read_text())
    sim = data["sim"]
    dbc = sim["options"]["dbc"]
    if dbc["version_used"] != "Live" or dbc["Live"]["wow_version"] != "12.1.7.71319":
        raise ValueError(f"{tag}: unexpected DBC")
    if not data.get("git_revision") or not PIN.startswith(data["git_revision"]):
        raise ValueError(f"{tag}: unexpected SimC binary revision")
    player, = sim["players"]
    samples = player["collected_data"]
    metrics = {"dps": samples["dps"], "duration": samples["fight_length"]}
    if scene.targets > 1 or scene.events:
        metrics["priority"] = samples["prioritydps"]
    for value in metrics.values():
        if value["count"] != count:
            raise ValueError(f"{tag}: unexpected effective iterations {value['count']}")
    if scene.route_health:
        metrics["duration"] = sim["statistics"]["simulation_length"]
    if scene.health or scene.route_health:
        if samples["compound_dmg"]["min"] < (scene.health or scene.route_health) - 1 or metrics["duration"]["max"] >= 2 * scene.seconds - 1:
            raise ValueError(f"{tag}: a fixed HP iteration did not complete")
    elif not scene.vary and abs(metrics["duration"]["min"] - scene.seconds) + abs(
        metrics["duration"]["max"] - scene.seconds
    ) > .001:
        raise ValueError(f"{tag}: fixed duration changed")
    if scene.vary and (metrics["duration"]["min"] < scene.seconds * (1-scene.vary) - .001
                       or metrics["duration"]["max"] > scene.seconds * (1+scene.vary) + .001):
        raise ValueError(f"{tag}: randomized combat duration outside configured range")
    if scene.events:
        types = [event.partition(",")[0] for event in scene.events.split("/")]
        if [event["type"] for event in sim.get("raid_events", [])] != types + ([] if scene.route_health else ["casting"]):
            raise ValueError(f"{tag}: SimC did not activate planned raid events")
    actor = {k: player.get(k) for k in ("race", "talents", "bugs", "gear", "potion", "flask", "food",
                                        "augmentation", "temporary_enchant")}
    options = {k: v for k, v in sim["options"].items() if k != "seed"}
    events = sim.get("raid_events", [])
    if scene.route_health or "duration_stddev=" in scene.events:
        # The most recent sampled duration is an outcome, unlike configured event timing.
        events = [{key: value for key, value in event.items() if key != "saved_duration"}
                  for event in events]
    environment = [options, sim["overrides"], events,
                   [entry["name"] for entry in sim["targets"]], actor]
    return {
        "arm": name, "scene": case, "seed": seed, "input_sha256": digest(config),
        "environment_sha256": digest(json.dumps(environment, sort_keys=True)),
        **{key: {k: row[k] for k in ("mean", "mean_std_dev", "min", "max") if k in row}
           for key, row in metrics.items()},
        "damage_min": samples["compound_dmg"]["min"],
        "waiting": samples.get("waiting_time", {}).get("mean", 0),
        "warnings": warnings,
        "casts": {a["name"]: round(a.get("num_executes", {}).get("mean", 0), 4)
                  for a in player["stats"] if a["name"] in (
                      "shadow_blades", "shadow_dance", "secret_technique", "goremaws_bite",
                      "coup_de_grace", "black_powder", "eviscerate", "shuriken_storm", "backstab")},
        "sim_cpu_seconds": sum(map(float, re.findall(r"^(?:user|sys) ([\d.]+)$", logs, re.M))),
        "wall_seconds": round(monotonic() - start, 3),
    }


def compare(left, right, metric, z):
    pairs = list(zip(left, right, strict=True))
    if any((a["seed"], a["environment_sha256"]) != (b["seed"], b["environment_sha256"])
           for a, b in pairs):
        raise ValueError(f"Simulation environments differ: {left[0]['scene']} "
                         f"{left[0]['arm']} / {right[0]['arm']}")
    differences = [a[metric]["mean"] - b[metric]["mean"] for a, b in pairs]
    reference = mean(b[metric]["mean"] for b in right)
    delta = mean(differences)
    # Cauchy-Schwarz upper bound for an unknown within-seed covariance.
    error = sqrt(sum((a[metric]["mean_std_dev"] + b[metric]["mean_std_dev"]) ** 2
                     for a, b in pairs)) / len(pairs)
    return {"delta": delta, "pct": 100 * delta / reference,
            "ci_pct": [100 * (delta + sign * z * error) / reference for sign in (-1, 1)],
            "seed_deltas": differences}


def execute(binary, entries, scenes, seeds, count, jobs, pairings):
    OUTPUT.mkdir(parents=True, exist_ok=True)
    started = monotonic()
    cases = list(product(scenes, entries, seeds))
    with ThreadPoolExecutor(jobs) as pool:
        rows = list(pool.map(lambda c: run_one(binary, c[1], entries[c[1]], c[0],
                                               scenes[c[0]], c[2], count), cases))
    data = {(row["scene"], row["arm"], row["seed"]): row for row in rows}
    by_arm = {case: {arm: [data[case, arm, seed] for seed in seeds] for arm in entries}
              for case in scenes}
    endpoints = {key: ["dps"] + (["priority"] if s.targets > 1 or s.events else [])
                 + (["duration"] if s.health or s.route_health else []) for key, s in scenes.items()}
    family = len(pairings) * sum(map(len, endpoints.values()))
    z = NormalDist().inv_cdf(1 - .05 / (2 * max(1, family)))
    comparisons = {case: {f"{left}/{right}": {
        metric: compare(by_arm[case][left], by_arm[case][right], metric, z)
        for metric in endpoints[case]} for left, right in pairings} for case in scenes}
    return {
        "scenes": {key: asdict(scene) for key, scene in scenes.items()},
        "seeds": seeds, "effective_iterations_per_arm_seed": count,
        "apl_sha256": {k: digest(v) for k, v in entries.items()},
        "binary_sha256": digest(binary.read_bytes()), "simc_commit": PIN,
        "platform": platform.platform(), "jobs": jobs, "interval_family": family, "critical_z": z,
        "batch_wall_seconds": round(monotonic() - started, 3),
        "total_sim_cpu_seconds": round(sum(r["sim_cpu_seconds"] for r in rows), 3),
        "effective_iterations": count * len(rows), "runs": rows, "comparisons": comparisons,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", choices=("smoke", "acceptance"))
    parser.add_argument("--simc", default=os.environ.get("SIMC_BIN", "~/.local/bin/simc"), type=Path)
    parser.add_argument("--jobs", type=int, default=10)
    args = parser.parse_args()
    entries = arms()
    binary = args.simc.expanduser().resolve()
    if args.batch == "smoke":
        scenes = {k: ACCEPTANCE[k] for k in ("s117", "hp91", "waves-mixed", "s332-var")}
        parity_arms = {"community": entries["community"], "explicit": STOCK.read_text()}
        parity = execute(binary, parity_arms, scenes, ACCEPTANCE_SEEDS[:1], 50, args.jobs,
                         [("explicit", "community")])
        if any(value["delta"] for pair in parity["comparisons"].values()
               for value in pair["explicit/community"].values()):
            raise ValueError("Explicit community APL differs from native control")
        write_json(OUTPUT / "parity.json", parity)
        seeds, count = ACCEPTANCE_SEEDS[:1], 50
    else:
        scenes, seeds, count = ACCEPTANCE, ACCEPTANCE_SEEDS, ACCEPTANCE_ITERATIONS
    raw = ("community", "gpt", "gemini", "gemini_practical")
    causal = ("community_no_end", "gpt", "gemini_no_end", "gemini_practical_no_end")
    pairs = list(combinations(raw, 2)) + list(combinations(causal, 2))
    pairs += [(name, f"{name}_no_end") for name in raw if name != "gpt"]
    report = execute(binary, entries, scenes, seeds, count, args.jobs, pairs)
    write_json(OUTPUT / f"{args.batch}.json", report)
    print(f"{args.batch}: {len(report['runs'])} runs / {report['effective_iterations']} iterations", flush=True)


if __name__ == "__main__":
    main()
