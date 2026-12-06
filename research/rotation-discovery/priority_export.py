"""Check source links and save the reproducible priority scorecard."""
import argparse
import json

from battle_analysis import paths
from cohort import OUTPUT
from export import checked_json, resolve


KEY_EXAMPLES = {
    "entry.full_and_art.yes", "prep.next_finisher_refills.yes", "refill.art_removed.no",
    "exact.280719.no", "exact.441776.no", "secret.with_escalating_4.yes",
    "blades.two_dances.yes", "blades.dance_1.secret_early.yes", "blades.dance_2.secret_early.no",
}


def check_row(row, source, receipts):
    ref = row["refs"]
    cast = resolve(ref["cast"], receipts)
    if cast["fight"] != source["fight"] or cast["abilityGameID"] != row["action"]:
        raise ValueError(f"Wrong cast at {ref['cast']}")
    if cast["timestamp"] != row["timestamp"]:
        raise ValueError(f"Wrong cast time at {ref['cast']}")
    prior = [*ref["cp"], *ref["targets"], *ref["clocks"].values(), *ref["auras"].values()]
    for pointer in prior:
        event = resolve(pointer, receipts)
        if event["fight"] != source["fight"] or event["timestamp"] > row["timestamp"]:
            raise ValueError(f"Wrong pre-action evidence at {pointer}")
    for pointer in ref["refill"]:
        event = resolve(pointer, receipts)
        if (event["fight"] != source["fight"] or event["abilityGameID"] != 426595
                or not 0 <= event["timestamp"] - row["timestamp"] < 250):
            raise ValueError(f"Wrong refill at {pointer}")
    return 1 + len(prior) + len(ref["refill"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default="results/rotation-discovery/priority-scorecard.json")
    args = parser.parse_args()
    data = json.loads((OUTPUT / "priority-results.json").read_bytes())
    checked = 0
    for group, results in data.items():
        sources = {row["code"]: row for row in results["players"]}
        for example in results["examples"].values():
            source = sources[example["code"]]
            for row in example["rows"]:
                checked += check_row(row, source, source["input_sha256"])
            checked_json.cache_clear()
        results["examples"] = ({k: example for k, example in results["examples"].items()
                                if k in KEY_EXAMPLES} if group == "priority-validation" else {})
        for row in results["players"]:
            if talents := row["talents"]:
                event = resolve(talents["ref"], row["input_sha256"])
                ranks = {(entry["id"], entry["rank"]) for entry in event["talentTree"]}
                if event["specID"] != 261 or not all(tuple(entry) in ranks for entry in talents["entries"]):
                    raise ValueError(f"Mismatched talent snapshot for {row['code']}")
                checked += 1
            checked_json.cache_clear()
            gaps = row.pop("observed_secret_gaps_ms")
            row["minimum_observed_secret_gap_ms"] = min(gaps, default=None)
    paths.write_json(paths.resolve(args.output), data)
    print(f"Checked {checked} pre-action, cast and outcome pointers")


if __name__ == "__main__":
    main()
