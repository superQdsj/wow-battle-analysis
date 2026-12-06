"""Resolve WCL talent entry IDs and base recovery categories against a pinned DB2 export."""
import csv
from hashlib import sha256
from urllib.request import Request

from battle_analysis import collector, paths
from mechanics_probe import DIRECTORY


BUILD = "12.1.5.70961"
TABLES = ("TraitNodeEntry", "TraitDefinition", "SpellCooldowns", "SpellCategories", "SpellCategory")
# Only traits used by the state interpretation or relevant to actual vs effective CP.
ENTRIES = (112642, 112610, 112525, 112523, 112588, 117145, 117168, 117170,
           112625, 125619, 137062, 137063, 137064, 117712, 112643, 112603, 112614)
SPELLS = {185313, 121471, 280719, 426591, 441776}


def verify():
    DIRECTORY.mkdir(parents=True, exist_ok=True)
    tables, hashes = {}, {}
    for name in TABLES:
        file = DIRECTORY / f"{name}.csv"
        if not file.exists():
            request = Request(f"https://wago.tools/db2/{name}/csv?build={BUILD}")
            file.write_bytes(collector.request_bytes(request))
        hashes[name] = sha256(file.read_bytes()).hexdigest()
        with file.open(encoding="utf-8-sig", newline="") as handle:
            tables[name] = list(csv.DictReader(handle))
    entries = {int(r["ID"]): r for r in tables["TraitNodeEntry"]}
    definitions = {r["ID"]: r for r in tables["TraitDefinition"]}
    charges = {r["ID"]: r for r in tables["SpellCategory"]}
    linked = [r for r in tables["SpellCategories"] if int(r["SpellID"]) in SPELLS
              and r["DifficultyID"] == "0"]
    return {
        "build": BUILD, "input_sha256": hashes,
        "talent_entries": {entry: {
            "definition": int(entries[entry]["TraitDefinitionID"]),
            "spell": int(definitions[entries[entry]["TraitDefinitionID"]]["SpellID"]),
            "max_rank": int(entries[entry]["MaxRanks"]),
        } for entry in ENTRIES},
        "cooldowns": [row for row in tables["SpellCooldowns"] if int(row["SpellID"]) in SPELLS
                      and row["DifficultyID"] == "0"],
        "charge_categories": {r["SpellID"]: charges.get(r["ChargeCategory"]) for r in linked},
    }


if __name__ == "__main__":
    paths.write_json(DIRECTORY / "mechanic-tables.json", verify())
