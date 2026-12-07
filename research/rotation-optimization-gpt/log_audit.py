"""Read-only check of directly logged spender resources in the historical +23/+24 cohort."""
import argparse
from collections import Counter
from hashlib import sha256
import json

from battle_analysis.paths import display, resolve, write_json

from experiment import OUTPUT

MANIFEST = resolve("research/rotation-discovery/round3-validation.json")
SPENDERS = {280719: "secret_technique", 441776: "coup_de_grace",
            196819: "eviscerate", 319175: "black_powder"}


def count_logged_spends(cohort, cache):
    totals = {name: Counter() for name in SPENDERS.values()}
    sources = []
    for member in cohort:
        fight, actor = member["fight"], member["actor"]
        path = cache / f"{member['code']}-{fight}-{member['pull']}-{actor}"
        pages = sorted(path.glob("page-*.json"))
        if not pages:
            raise FileNotFoundError(f"Historical read-only cache missing: {path}")
        for page in pages:
            counts = {name: Counter() for name in SPENDERS.values()}
            examples = {}
            raw = page.read_bytes()
            report = json.loads(raw)["data"]["reportData"]["report"]
            for index, cast in enumerate(report["casts"]["data"]):
                action = SPENDERS.get(cast.get("abilityGameID"))
                if not (action and cast.get("type") == "cast" and cast["sourceID"] == actor
                        and member["start"] <= cast["timestamp"] <= member["end"]):
                    continue
                cp = next((r for r in cast.get("classResources", ()) if r["type"] == 4), {})
                spent = str(cp.get("cost", "missing"))
                counts[action][spent] += 1
                examples.setdefault(action, {}).setdefault(
                    spent, f"{display(page)}#/data/reportData/report/casts/data/{index}"
                )
            for name, count in counts.items():
                totals[name].update(count)
            sources.append({"fight": fight, "key": member["key"], "file": display(page),
                            "sha256": sha256(raw).hexdigest(), "counts": counts,
                            "first_example": examples})
    return {"encounter": 2139, "fights": len(cohort), "point_cost": totals, "sources": sources}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", required=True, help="Historical rotation-discovery raw cache directory")
    args = parser.parse_args()
    data = count_logged_spends(json.loads(MANIFEST.read_text()), resolve(args.raw))
    OUTPUT.mkdir(parents=True, exist_ok=True)
    write_json(OUTPUT / "wcl-spends.json", data)
    print(json.dumps(data["point_cost"], indent=2))


if __name__ == "__main__":
    main()
