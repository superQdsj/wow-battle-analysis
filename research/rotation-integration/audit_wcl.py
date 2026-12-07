"""Spot-check the original event pointers and hash-locked route evidence."""
import argparse
from functools import cache
import json
from pathlib import Path

from battle_analysis.paths import resolve, write_json
from run import GPT, OUTPUT, digest


@cache
def load(path):
    return json.loads(path.read_bytes())


def event(ref, route_checkout):
    name, pointer = ref.split("#")
    path = resolve(name) if name.startswith("data/") else route_checkout / name
    row = load(path)
    for token in pointer.strip("/").split("/"):
        row = row[int(token)] if isinstance(row, list) else row[token]
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--route-checkout", type=resolve, default=resolve("."))
    args = parser.parse_args()
    source = load(resolve("research/rotation-optimization/wcl-v2-crosscheck.json"))
    gemini = []
    for encounter in source["encounters"].values():
        for category, examples in encounter["examples"].items():
            for example in examples:
                ref = example["ptr"]
                row = event(ref, args.route_checkout)
                if category == "gore_pre_dance":
                    assert row["type"] == "cast" and row["abilityGameID"] == 426591, ref
                    name = ref.split("#")[0]
                    rows = load(resolve(name))["data"]["reportData"]["report"]["events"]["data"]
                    next_dance = next(r for r in rows
                                      if r.get("sourceID") == row["sourceID"]
                                      and r.get("abilityGameID") == 185313
                                      and r["timestamp"] >= row["timestamp"])
                    offset = next_dance["timestamp"] - row["timestamp"]
                else:
                    offset = None
                gemini.append({"category": category, "ref": ref, "row": row, "next_dance_ms": offset})
    route = load(GPT / "continuation/evidence/wcl.json")
    openers = []
    for fight in route["audit"]:
        for item in fight["raw"]:
            assert digest((args.route_checkout / item["file"]).read_bytes()) == item["sha256"], item
        for opener in fight["blade_openers"]:
            blade = event(opener["cast"], args.route_checkout)
            secret = next(item for item in opener["offsets"] if item["skill"] == "secret_technique")
            shadow = event(secret["ref"], args.route_checkout)
            assert blade["abilityGameID"] == 121471 and shadow["abilityGameID"] == 280719
            assert blade["sourceID"] == shadow["sourceID"] == fight["actor"]
            assert shadow["timestamp"] - blade["timestamp"] == secret["ms"]
            assert any(r.get("type") == 4 and r.get("cost") == 7 for r in shadow["classResources"])
            aa = opener["before_cast"].get("1269163")
            if aa:
                aura = event(aa["ref"], args.route_checkout)
                assert aura["abilityGameID"] == 1269163 and aura["timestamp"] < blade["timestamp"]
            openers.append({"blade": opener["cast"], "secret": secret,
                            "ancient_arts": aa["ref"] if aa and aa["active"] else None})
    OUTPUT.mkdir(parents=True, exist_ok=True)
    write_json(OUTPUT / "wcl-audit.json", {"gemini_examples": gemini, "gpt_openers": openers})


if __name__ == "__main__":
    main()
