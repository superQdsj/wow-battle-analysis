"""Multi-fidelity evolutionary search under a robust, family-balanced objective."""
import argparse
import json
from pathlib import Path
import random
from shutil import which
from statistics import mean
import sys

from battle_analysis.paths import write_json

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from experiment import OUTPUT, PROJECT, digest, execute
from policy import ARCHIVE, DEFAULT, GENES, make
from protocol import CONFIRM, FIT

LOW_SEED = 190341
HIGH_SEEDS = (420619, 571733)
COMMUNITY = (PROJECT / "apls/community.simc").read_text()
FAMILIES = {
    "single": ("s118", "s192", "s280", "h56"),
    "duo": ("d156", "d239h"),
    "pack": ("p183", "p218m"),
    "waves": ("w159", "w226h"),
}


def scene_scores(runs):
    baseline = {(r["scenario"], r["seed"]): r["dps"]["mean"] for r in runs if r["strategy"] == "community"}
    differences = {}
    for r in runs:
        if r["strategy"] != "community":
            control = baseline[r["scenario"], r["seed"]]
            differences.setdefault(r["strategy"], {}).setdefault(r["scenario"], []).append(
                100 * (r["dps"]["mean"] / control - 1)
            )
    return {name: {key: mean(values) for key, values in scenes.items()} for name, scenes in differences.items()}


def fitness(scenes):
    families = {name: mean(scenes[key] for key in group if key in scenes)
                for name, group in FAMILIES.items() if any(key in scenes for key in group)}
    score = .45 * min(families.values()) + .40 * mean(families.values()) + .15 * min(scenes.values())
    return score, families


def rank(binary, genomes, keys, seeds, n, jobs, tag):
    genome_by_key = {}
    apls = {"community": COMMUNITY, "archive": ARCHIVE}
    for genome in genomes:
        apl = make(genome)
        key = digest(apl.encode())[:16]
        apls[key] = apl
        genome_by_key.setdefault(key, genome)
    runs = execute(binary, tag, apls, keys, seeds, n, jobs)
    records = []
    for name, scene in scene_scores(runs).items():
        grade, families = fitness(scene)
        records.append({"name": name, "score": grade, "families": families,
                        "scenes": scene, "genome": genome_by_key.get(name)})
    return sorted(records, key=lambda row: (-row["score"], row["name"]))


def mutants(genome):
    for key, values in GENES.items():
        for value in values:
            if genome[key] != value:
                yield genome | {key: value}


def diverse_elites(records, threshold, count):
    selected = []
    known = set()
    by_score = sorted(records, key=lambda row: (-row["score"], row["name"]))
    axes = list(FAMILIES)
    rankings = [by_score] + [
        sorted(records, key=lambda row: (-row["families"][family], -row["score"], row["name"]))
        for family in axes
    ]
    for level in range(len(records)):
        for ranking in rankings:
            row = ranking[level]
            if row["genome"] is None or row["name"] in known or row["score"] < threshold:
                continue
            selected.append(row["genome"])
            known.add(row["name"])
            if len(selected) == count:
                return selected
    return selected


def evolve(seed, selected, count):
    rng = random.Random(seed)
    pool = list(GENES)
    for _ in range(count):
        parent = rng.choice(selected)
        partner = rng.choice(selected)
        genome = dict(parent)
        for key in rng.sample(pool, rng.choice((1, 2, 3, 4))):
            genome[key] = rng.choice((partner[key], rng.choice(GENES[key])))
        yield genome


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--simc", default=which("simc"))
    parser.add_argument("--jobs", type=int, default=8)
    parser.add_argument("--generations", type=int, default=3)
    args = parser.parse_args()
    binary = Path(args.simc).resolve()
    if args.generations < 1:
        parser.error("at least one generation required")
    generations = [[DEFAULT, *mutants(DEFAULT), *evolve(347, [DEFAULT], 64)]]
    all_records = {}
    for index in range(args.generations):
        stage = rank(binary, generations[-1], FIT, (LOW_SEED,), 112, args.jobs, "continuation-search-low")
        write_json(OUTPUT / f"continuation-generation-{index}.json", stage)
        all_records.update({row["name"]: row for row in stage})
        best = next(row for row in stage if row["genome"] is not None)
        print("generation", index, best, flush=True)
        elites = diverse_elites(list(all_records.values()), best["score"] - 2.2, 18)
        proposals = [*evolve(2199 + index, elites, 115)]
        if index == 0:
            champion = best["genome"]
            proposals.extend(mutants(champion))
        generations.append(proposals)
    floor = max(row["score"] for row in all_records.values()) - 1.3
    finalists = diverse_elites(list(all_records.values()), floor, 19)
    high = rank(binary, [DEFAULT, *finalists], CONFIRM, HIGH_SEEDS, 360, args.jobs, "continuation-search-high")
    write_json(OUTPUT / "continuation-evolution.json", {"screened": len(all_records), "confirmed": high})
    best = next(row for row in high if row["genome"] is not None)
    (OUTPUT / "continuation-seed-candidate.simc").write_text(make(best["genome"]))
    print("confirmed", high[:5], flush=True)


if __name__ == "__main__":
    main()
