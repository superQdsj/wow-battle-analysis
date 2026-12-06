"""Index fresh ranked runs by metadata, then collect only after rule freeze."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from urllib.error import HTTPError

from battle_analysis import collector, events, paths
from cohort import ENCOUNTER, OUTPUT
from collect import SUPPLEMENT, cache_dir, collect, read_bundle
from priority_metadata import QUERY as RECHECK, read_checked_metadata
from round3_states import DESTINATION, HOLDOUT, samples


RANKING = "data/experiments/kr-sub-rogue-talents/players-top100.json"
INDEX = DESTINATION / "metadata-index.json"
QUERY = """query($code:String!,$fight:Int!){reportData{report(code:$code){
    code revision startTime fights(fightIDs:[$fight]){id startTime friendlyPlayers friendlySpecs keystoneLevel
        dungeonPulls{id encounterID startTime endTime kill enemyNPCs{id gameID}}}
    masterData{gameVersion logVersion actors{id gameID name server}}
}}}"""


def save_request(client, file, statement, variables):
    if not file.exists():
        _, raw = client.query(statement, variables)
        file.with_suffix(".tmp").write_bytes(raw)
        file.with_suffix(".tmp").rename(file)
        paths.write_json(file.with_suffix(".request.json"), {"query": statement, "variables": variables})
    return collector.read_report(file)


def index_one(client, ranking):
    code, fight_id = ranking["reportCode"], ranking["fightID"]
    file = DESTINATION / "metadata" / f"{code}-{fight_id}.json"
    try:
        report = save_request(client, file, QUERY, {"code": code, "fight": fight_id})
    except (ValueError, HTTPError) as error:
        if isinstance(error, HTTPError) and error.code not in (401, 403, 404):
            raise
        return {"code": code, "fight": fight_id, "known_name": ranking["name"], "excluded": str(error)}
    if report is None:
        return {"code": code, "fight": fight_id, "known_name": ranking["name"], "excluded": "missing report"}
    summary = {"code": code, "fight": fight_id, "raw": paths.display(file),
               "metadata_ref": f"{paths.display(file)}#{collector.EVIDENCE_ROOT}"}
    try:
        fight, pull = collector.choose_pull(report, fight_id, None, ENCOUNTER)
    except collector.PullSelectionError as error:
        return {**summary, "excluded": str(error)}
    master = report["masterData"]
    all_actors = {a["id"]: a for a in master["actors"]}
    party = events.party(fight, all_actors)
    matched = [actor for actor in party.values()
               if actor["spec"] == "Subtlety" and actor["name"].casefold() == ranking["name"].casefold()]
    bosses = [npc["id"] for npc in pull["enemyNPCs"] if npc["gameID"] == 135322]
    if len(matched) != 1 or len(bosses) != 1 or not pull["kill"]:
        return {**summary, "excluded": "player or boss metadata unsuitable"}
    actor, = matched
    boss, = bosses
    day = datetime.fromtimestamp((report["startTime"] + pull["startTime"]) / 1000, timezone.utc).date().isoformat()
    return {**summary, "pull": pull["id"], "player": actor["name"], "realm": actor["server"],
            "character": actor["gameID"], "actor": actor["id"], "boss": boss, "key": fight["keystoneLevel"],
            "date_utc": day, "fight_start": fight["startTime"], "start": pull["startTime"], "end": pull["endTime"],
            "log_version": master["logVersion"], "game_version": master["gameVersion"],
            "revision": report["revision"], "party_characters": sorted(a["gameID"] for a in party.values())}


def new_index(client):
    prior = samples()
    old_reports = {sample["code"] for sample in prior}
    old_names = {sample["player"].casefold() for sample in prior}
    ranking = json.loads(paths.resolve(RANKING).read_bytes())
    candidates = []
    for row in ranking:
        name, code = row["name"].casefold(), row["reportCode"]
        if code and row["fightID"] is not None and row["keystoneLevel"] in (23, 24):
            if code not in old_reports and name not in old_names:
                candidates.append(row)
                old_reports.add(code)
                old_names.add(name)
    (DESTINATION / "metadata").mkdir(parents=True, exist_ok=True)
    old_ids = {row["character"] for row in prior}
    selected, checked = [], []
    with ThreadPoolExecutor(max_workers=3) as pool:
        for offset in range(0, min(30, len(candidates)), 5):
            for row in pool.map(lambda ranking: index_one(client, ranking), candidates[offset:offset + 5]):
                if "excluded" not in row:
                    if row["character"] in old_ids:
                        row["excluded"] = "known or duplicate character"
                    elif not "2026-11-15" <= row["date_utc"] <= "2026-12-05":
                        row["excluded"] = "outside date window"
                    elif row["key"] not in (23, 24) or (row["game_version"], row["log_version"]) != (1, 17):
                        row["excluded"] = "key or log format"
                    elif len(selected) >= 12:
                        row["excluded"] = "target sample size reached"
                    else:
                        selected.append(row)
                        old_ids.add(row["character"])
                checked.append(row)
                print(row["code"], row.get("player"), row.get("date_utc"), row.get("excluded", "selected"), flush=True)
            if len(selected) >= 12:
                break
    paths.write_json(INDEX, {"ranking": RANKING, "candidates": checked, "selected": selected})


def collect_holdout(client):
    SUPPLEMENT.mkdir(parents=True, exist_ok=True)
    rows = json.loads(HOLDOUT.read_bytes())
    with ThreadPoolExecutor(max_workers=3) as pool:
        statuses = pool.map(lambda sample: collect(client, sample), rows)
        for sample, status in zip(rows, statuses, strict=True):
            print(sample["code"], status, flush=True)
    for sample in rows:
        bundle, revision, receipts = read_bundle(sample)
        if sample["revision"] != revision:
            file = cache_dir(sample) / "priority-metadata.json"
            save_request(client, file, RECHECK, {"code": sample["code"], "fight": sample["fight"]})
            read_checked_metadata(sample, revision, receipts)
        if not bundle["combatant"]:
            probe = OUTPUT / "probes" / f"{sample['code']}.json"
            probe.parent.mkdir(parents=True, exist_ok=True)
            query = ("query($code:String!){reportData{report(code:$code){code revision "
                     f"allSource:events(fightIDs:[{sample['fight']}],startTime:{sample['start']},"
                     f"endTime:{sample['start'] + 3000},dataType:All,sourceID:{sample['actor']},"
                     "includeResources:true,useActorIDs:true,useAbilityIDs:true,limit:2500)"
                     "{data nextPageTimestamp}}}}")
            report = save_request(client, probe, query, {"code": sample["code"]})
            candidates = [e for e in report["allSource"]["data"]
                          if e["type"] == "combatantinfo" and e["sourceID"] == sample["actor"]]
            print(sample["code"], "CombatantInfo in All:", len(candidates), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("index", "collect", "check"))
    args = parser.parse_args()
    if args.mode == "check":
        for sample in json.loads(HOLDOUT.read_bytes()):
            _, revision, receipts = read_bundle(sample)
            if sample["revision"] != revision:
                read_checked_metadata(sample, revision, receipts)
    else:
        client = collector.WCL()
        status, _ = client.query("query {rateLimitData{limitPerHour pointsSpentThisHour}}", {})
        print(status["rateLimitData"], flush=True)
        if args.mode == "index":
            new_index(client)
        else:
            collect_holdout(client)
