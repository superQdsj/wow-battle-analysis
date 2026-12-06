"""Recheck frozen sample identity when WCL increments a report revision."""
import json
from hashlib import sha256

from battle_analysis import collector, events, paths
from collect import cache_dir, read_bundle
from cohort import ENCOUNTER, PRIORITY_MANIFEST


QUERY = """query($code:String!,$fight:Int!){reportData{report(code:$code){
    code revision
    fights(fightIDs:[$fight]){id startTime endTime friendlyPlayers friendlySpecs keystoneLevel
        dungeonPulls{id encounterID startTime endTime kill enemyNPCs{id gameID}}}
    masterData{gameVersion logVersion actors{id gameID name server}}
}}}"""


def read_checked_metadata(sample, revision, receipts):
    file = cache_dir(sample) / "priority-metadata.json"
    report = collector.read_report(file)
    fight, pull = collector.choose_pull(report, sample["fight"], sample["pull"], ENCOUNTER)
    master = report["masterData"]
    actor = events.party(fight, {a["id"]: a for a in master["actors"]}).get(sample["actor"], {})
    expected = [sample["code"], revision, sample["key"], sample["fight_start"],
                sample["start"], sample["end"], sample["game_version"], sample["log_version"],
                sample["character"], sample["player"], sample["realm"], "Subtlety"]
    actual = [report["code"], report["revision"], fight["keystoneLevel"], fight["startTime"],
              pull["startTime"], pull["endTime"], master["gameVersion"], master["logVersion"],
              *[actor.get(field) for field in ("gameID", "name", "server", "spec")]]
    if actual != expected or not pull["kill"] or {"id": sample["boss"], "gameID": 135322} not in pull["enemyNPCs"]:
        raise ValueError(f"Current metadata changes a frozen sample: {file}")
    receipts[paths.display(file)] = sha256(file.read_bytes()).hexdigest()


def main():
    client = collector.WCL()
    for sample in json.loads(PRIORITY_MANIFEST.read_bytes()):
        _, revision, receipts = read_bundle(sample)
        if revision == sample["revision"]:
            continue
        file = cache_dir(sample) / "priority-metadata.json"
        variables = {"code": sample["code"], "fight": sample["fight"]}
        if not file.exists():
            _, body = client.query(QUERY, variables)
            file.with_suffix(".tmp").write_bytes(body)
            file.with_suffix(".tmp").rename(file)
            paths.write_json(file.with_suffix(".request.json"), {"query": QUERY, "variables": variables})
        read_checked_metadata(sample, revision, receipts)
        print(sample["code"], "checked", sample["revision"], "→", revision)


if __name__ == "__main__":
    main()
