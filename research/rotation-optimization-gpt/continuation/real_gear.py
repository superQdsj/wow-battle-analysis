"""Reconstruct two observed Trickster gear sets and run symmetric robustness checks."""
import argparse
from dataclasses import replace
import json
from pathlib import Path
from shutil import which
from statistics import NormalDist
import sys

from battle_analysis.paths import resolve, write_json

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import experiment as sim
from protocol import FINAL

HERE = sim.PROJECT / "continuation"
BASE = sim.PROFILE
SAMPLES = {
    "exxiw": ("Ghj2TCzv6RfZ9gBJ-3-2-75", 75),
    "liaoluo": ("Lb2JMGxwz1WDTPht-7-2-6", 6),
}
SLOTS = (
    "head", "neck", "shoulders", None, "chest", "waist", "legs", "feet", "wrists", "hands",
    "finger1", "finger2", "trinket1", "trinket2", "back", "main_hand", "off_hand", None,
)
EXTRA_TALENTS = {"class_talents": {117146, 117740}, "spec_talents": {136807}, "hero_talents": set()}


def reconstruct(raw_root):
    profiles = HERE / "profiles"
    profiles.mkdir(exist_ok=True)
    baseline = BASE.read_text().splitlines()
    talents = {key: {int(ident.split(":")[0]) for ident in next(
        s.split("=", 1)[1] for s in baseline if s.startswith(key + "=")).split("/")} | extra
        for key, extra in EXTRA_TALENTS.items()}
    result = {}
    for label, (directory, actor) in SAMPLES.items():
        path = raw_root / directory / "page-01.json"
        raw = path.read_bytes()
        rows = json.loads(raw)["data"]["reportData"]["report"]["combatant"]["data"]
        index, record = next((i, r) for i, r in enumerate(rows) if r["sourceID"] == actor)
        current = {t["id"]: t["rank"] for t in record["talentTree"]}
        if set(current) - {123370} - set().union(*talents.values()):
            raise ValueError(f"Talent category missing for {label}")
        lines = [
            f"# Representative {label} gear and talents; common race and consumables retained.",
            f"# SHA-256 {sim.digest(raw)}",
            f"# Historical WCL raw {directory}/page-01.json#/data/reportData/report/combatant/data/{index}",
        ]
        lines.extend(line for line in baseline if line.startswith(
            ("rogue=", "spec=", "level=", "race=", "role=", "position=")))
        for key, ids in talents.items():
            lines.append(f"{key}=" + "/".join(f"{i}:{current[i]}" for i in sorted(ids & current.keys())))
        for slot, item in zip(SLOTS, record["gear"], strict=True):
            if not slot:
                continue
            fields = [f"id={item['id']}", f"ilevel={item['itemLevel']}"]
            for first, last in (("permanentEnchant", "enchant_id"), ("bonusIDs", "bonus_id"), ("gems", "gem_id")):
                value = item.get(first)
                if value:
                    if first == "gems":
                        value = [gem["id"] for gem in value]
                    field = "/".join(map(str, value)) if isinstance(value, list) else str(value)
                    fields.append(f"{last}={field}")
            lines.append(slot + "=," + ",".join(fields))
        lines.extend(line for line in baseline if line.startswith(
            ("potion=", "flask=", "food=", "augmentation=", "temporary_enchant=")))
        content = "\n".join(lines) + "\n"
        (profiles / f"{label}.simc").write_text(content)
        result[label] = {"source_sha256": sim.digest(raw),
                         "source": f"{directory}/page-01.json#/data/reportData/report/combatant/data/{index}",
                         "observed_haste_rating": record["hasteMelee"],
                         "profile_sha256": sim.digest(content.encode())}
    write_json(sim.OUTPUT / "continuation-real-build-sources.json", result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=resolve, help="Generate common profiles from historical cache before simulation")
    parser.add_argument("--simc", default=which("simc"))
    parser.add_argument("--jobs", default=6, type=int)
    args = parser.parse_args()
    if args.raw:
        reconstruct(args.raw)
    saved = sim.OUTPUT / "continuation-real-build-sources.json"
    if not saved.exists():
        checked = HERE / "evidence/real-build-sources.json"
        write_json(saved, json.loads(checked.read_text()))
    sources = json.loads(saved.read_text())
    for name in SAMPLES:
        profile = HERE / "profiles" / f"{name}.simc"
        if sources[name]["profile_sha256"] != sim.digest(profile.read_bytes()):
            raise ValueError(f"Real-build profile differs from source audit: {name}")
    binary = Path(args.simc).resolve()
    arms = {
        "v2": (sim.PROJECT / "apls/independent-v2.simc").read_text(),
        "community": (sim.PROJECT / "apls/community.simc").read_text(),
    }
    comparisons = {}
    runs = []
    cases = (("waves", "w289h", None), ("waves-bugs-off", "w289h", 0),
             ("duo", "d211m", None), ("duo-long", "d273", None), ("short", "s144", None))
    critical = NormalDist().inv_cdf(1 - .05 / (2 * len(cases) * len(SAMPLES)))
    for name in SAMPLES:
        sim.PROFILE = HERE / "profiles" / f"{name}.simc"
        keys = {f"{name}-{label}": replace(FINAL[scene], profile="didada", bugs=bugs)
                for label, scene, bugs in cases}
        sim.SCENARIOS.update(keys)
        current = sim.execute(binary, f"continuation-real-build-{name}", arms, keys,
                              (4069261, 4079131, 4084079), 1050, args.jobs)
        runs.extend(current)
        for key in keys:
            a = [r for r in current if (r["scenario"], r["strategy"]) == (key, "v2")]
            b = [r for r in current if (r["scenario"], r["strategy"]) == (key, "community")]
            comparisons[key] = sim.compare(a, b, critical=critical)
    write_json(sim.OUTPUT / "continuation-real-build.json", {"comparisons": comparisons, "runs": runs})
    print(json.dumps(comparisons, indent=2))


if __name__ == "__main__":
    main()
