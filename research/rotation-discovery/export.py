"""Check each generated evidence pointer and export a compact result snapshot."""
import argparse
from functools import lru_cache
from hashlib import sha256
import json

from battle_analysis import paths
from cohort import COHORTS, OUTPUT


@lru_cache
def checked_json(file, checksum):
    body = paths.resolve(file).read_bytes()
    if sha256(body).hexdigest() != checksum:
        raise ValueError(f"Source changed: {file}")
    return json.loads(body)


def resolve(reference, checksums):
    file, pointer = reference.split("#", 1)
    value = checked_json(file, checksums[file])
    for part in pointer.removeprefix("/").split("/"):
        key = part.replace("~1", "/").replace("~0", "~")
        value = value[int(key)] if isinstance(value, list) else value[key]
    return value


def audit(row):
    receipts = row["input_sha256"]
    evidence = [item for groups in (row["time_events"], row["evidence"])
                for events in groups.values() for item in events]
    for file, digest in receipts.items():
        checked_json(file, digest)
    for item in evidence:
        event = resolve(item["ref"], receipts)
        if event["timestamp"] != item["timestamp"] or event["abilityGameID"] != item["ability"]:
            raise ValueError(f"Mismatched event at {item['ref']}")
        if event["fight"] != row["fight"]:
            raise ValueError(f"Wrong fight at {item['ref']}")
    if row["combatant"]:
        event = resolve(row["combatant"]["ref"], receipts)
        if event["type"] != "combatantinfo" or event["sourceID"] != row["actor"]:
            raise ValueError(f"Wrong combatant: {row['code']}")
    checked_json.cache_clear()
    return len(evidence) + bool(row["combatant"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default="results/rotation-discovery/snapshot.json")
    args = parser.parse_args()
    result = {}
    total = 0
    for group in COHORTS:
        rows = json.loads((OUTPUT / f"{group}-detail.json").read_bytes())
        summary = json.loads((OUTPUT / f"{group}-summary.json").read_bytes())
        for row in rows:
            total += audit(row)
            del row["evidence"]
        result[group] = {**summary, "samples": rows}
    builds = [combatant for group in result.values() for row in group["samples"]
              if (combatant := row["combatant"])]
    common = set.intersection(*(set(map(tuple, build["talents"])) for build in builds))
    for build in builds:
        build["other_talents"] = [entry for entry in build.pop("talents") if tuple(entry) not in common]
    paths.write_json(paths.resolve(args.output), {"shared_talents": sorted(common), "cohorts": result})
    print(f"Checked {total} JSON pointers across {sum(group['pulls'] for group in result.values())} pulls")


if __name__ == "__main__":
    main()
