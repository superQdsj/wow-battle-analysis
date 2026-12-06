"""Save the round-three scorecard and auditable full-window teaching cases."""
import argparse
import json

from battle_analysis import paths
from export import checked_json, resolve
from round3_states import DESTINATION, states_file


# These are teaching examples selected after validation, not extra test events.
CASES = [
    ("major-low-second", "mFD8vgdPW2GJhBrC", 57130, "major"),
    ("major-full-second", "mFD8vgdPW2GJhBrC", 189728, "major"),
    ("major-late-secret", "mgVQD1JLjprT9FCA", 164053, "major"),
    ("major-refresh", "Ghj2TCzv6RfZ9gBJ", 47476, "major"),
    ("solo-prepared", "mFD8vgdPW2GJhBrC", 20633, "dance"),
    ("solo-low-points", "Lb2JMGxwz1WDTPht", 9259, "dance"),
    ("solo-without-secret", "Ghj2TCzv6RfZ9gBJ", 87688, "dance"),
]
ROW_FIELDS = ("action", "t", "cp", "actual_cp", "energy", "cost", "art",
              "stacks", "edge", "blades", "secret_age", "refill", "target_context", "refs")


def build_case(pull, anchor, kind):
    rows = {row["refs"]["cast"]: row for row in pull["rows"]}
    dances = {dance["entry"]: dance for dance in pull["dances"]}

    def read(pointer, *, row=None):
        event = resolve(pointer, pull["sha256"])
        if event["fight"] != pull["sample"]["fight"]:
            raise ValueError(f"Wrong fight: {pointer}")
        if row and (event["timestamp"] != row["t"] + pull["sample"]["start"]
                    or event["abilityGameID"] != row["action"]):
            raise ValueError(f"Event does not match reconstructed cast: {pointer}")
        return event

    def row_detail(pointer):
        row = rows[pointer]
        read(pointer, row=row)
        time = pull["sample"]["start"] + row["t"]
        for key in ("cp", "targets"):
            for evidence in row["refs"][key]:
                if read(evidence)["timestamp"] >= time:
                    raise ValueError(f"Expected pre-cast {key}: {evidence}")
        for evidence in row["refs"]["refill"]:
            event = read(evidence)
            if event["abilityGameID"] != 426595 or not 0 <= event["timestamp"] - time < 250:
                raise ValueError(f"Unexpected refill event: {evidence}")
        prior = [*row["refs"]["auras"].values(),
                 *(row["refs"][key] for key in ("secret", "dance", "prior") if row["refs"][key])]
        for evidence in prior:
            if read(evidence)["timestamp"] > time:
                raise ValueError(f"Expected evidence no later than the cast: {evidence}")
        return {name: row[name] for name in ROW_FIELDS}

    def dance_detail(dance):
        for pointer in dance["refs"]:
            read(pointer)
        for event in dance["utility"] + dance["prepull"]:
            read(event["ref"])
        return {**dance, "entry": row_detail(dance["entry"]),
                "setup": [row_detail(p) for p in dance["setup"]],
                "core": [row_detail(p) for p in dance["core"]]}

    if kind == "dance":
        dance, = [d for d in dances.values() if d["start"] == anchor]
        result = dance_detail(dance)
    else:
        major, = [w for w in pull["major"] if w["start"] == anchor]
        for pointer in major["refs"]:
            read(pointer)
        for event in major["launch"]:
            read(event["ref"])
        result = {**major, "dances": [dance_detail(dances[ref]) for ref in major["dances"]],
                  "between": [[row_detail(ref) for ref in bridge] for bridge in major["between"]]}
    checked_json.cache_clear()
    return {"report": pull["sample"]["code"], "fight": pull["sample"]["fight"],
            "name": pull["sample"]["player"], "input_sha256": pull["sha256"], "window": result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", default=paths.display(DESTINATION))
    args = parser.parse_args()
    destination = paths.resolve(args.directory)
    destination.mkdir(parents=True, exist_ok=True)
    exploration = json.loads((DESTINATION / "exploration-summary.json").read_bytes())
    validation = json.loads((DESTINATION / "validation-summary.json").read_bytes())
    states = {p["sample"]["code"]: p for p in json.loads(states_file("validation").read_bytes())}
    for player in validation["players"]:
        player["talents"] = states[player["code"]]["talents"]
        player["input_sha256"] = states[player["code"]]["sha256"]
        if player["talents"]:
            event = resolve(player["talents"]["ref"], player["input_sha256"])
            ranks = {(row["id"], row["rank"]) for row in event["talentTree"]}
            if event["specID"] != 261 or not all(tuple(entry) in ranks for entry in player["talents"]["entries"]):
                raise ValueError(f"Inconsistent talent snapshot for {player['code']}")
    checked_json.cache_clear()
    casebook = {label: build_case(states[report], anchor, kind) for label, report, anchor, kind in CASES}
    scorecard = {"exploration": exploration["groups"]["all"],
                 "prior_cohorts": {name: {key: group[key] for key in ("players", "actions", "counts")}
                                   for name, group in exploration["groups"].items()
                                   if name not in ("all", "matched")},
                 "validation": validation}
    paths.write_json(destination / "round3-scorecard.json", scorecard)
    paths.write_json(destination / "round3-cases.json", casebook)
    print(f"Exported {len(states)} validated players and {len(casebook)} audited examples")


if __name__ == "__main__":
    main()
