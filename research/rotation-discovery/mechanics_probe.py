"""Test supplemental positional and target evidence on two named research pulls."""
import json

from battle_analysis import collector, paths
from cohort import MANIFEST, OUTPUT


SAMPLES = ("kbFvg7yYjaTh3zAr", "HGBvLD7nwQhVrjcT")
DIRECTORY = OUTPUT / "mechanics"


def query_for(sample):
    start, stop = sample["start"], min(sample["end"], sample["start"] + 75_000)
    fields = {
        "enemyCasts": ("Casts", ",hostilityType:Enemies", sample["end"]),
        "rogueHits": ("DamageDone", f",sourceID:{sample['actor']}", stop),
        "bossHits": ("DamageDone", f",targetID:{sample['boss']},hostilityType:Friendlies", stop),
        "summons": ("Summons", "", stop),
        "deaths": ("Deaths", "", stop),
    }
    aliases = []
    for alias, (kind, scope, end) in fields.items():
        aliases.append(
            f"{alias}:events(fightIDs:[{sample['fight']}],startTime:{start},endTime:{end},"
            f"limit:10000,dataType:{kind}{scope},includeResources:true,"
            "useActorIDs:true,useAbilityIDs:true){data nextPageTimestamp}"
        )
    return ("query($code:String!){reportData{report(code:$code){code revision "
            + " ".join(aliases) + "}}}")


def summarize(file, sample):
    result = collector.read_report(file)
    if result["code"] != sample["code"] or result["revision"] != sample["revision"]:
        raise ValueError(f"Unexpected identity or revision: {file}")
    actors = {actor["id"]: actor["gameID"] for actor in collector.read_report(
        paths.resolve(sample["raw"]) / "master-data.json")["masterData"]["actors"]}
    print(sample["code"], paths.display(file))
    for alias, page in result.items():
        if not isinstance(page, dict):
            continue
        if page["nextPageTimestamp"] is not None:
            raise ValueError(f"Probe needs pagination: {alias}")
        counts, positions = {}, {}
        for index, event in enumerate(page["data"]):
            stamp = event["timestamp"]
            if event["fight"] != sample["fight"] or not sample["start"] <= stamp <= sample["end"]:
                raise ValueError(f"Out-of-window event: {file}/{alias}/{index}")
            actor = {1: event.get("sourceID"), 2: event.get("targetID")}.get(event.get("resourceActor"))
            unit = actors.get(actor)
            if actor == sample["actor"]:
                unit = "rogue"
            for category in (unit, "all"):
                counts[category] = counts.get(category, 0) + 1
                if actor is not None and all(event.get(key) is not None for key in ("x", "y", "mapID")):
                    positions[category] = positions.get(category, 0) + 1
        print(alias, "events", len(page["data"]), "positions", positions, "by_owner", counts)


def main():
    DIRECTORY.mkdir(parents=True, exist_ok=True)
    client = collector.WCL()
    for sample in json.loads(MANIFEST.read_bytes()):
        if sample["code"] not in SAMPLES:
            continue
        file = DIRECTORY / f"{sample['code']}.json"
        if not file.exists():
            query = query_for(sample)
            variables = {"code": sample["code"]}
            _, body = client.query(query, variables)
            paths.write_json(DIRECTORY / f"{sample['code']}.request.json", {"query": query, "variables": variables})
            file.with_suffix(".tmp").write_bytes(body)
            file.with_suffix(".tmp").rename(file)
        summarize(file, sample)


if __name__ == "__main__":
    main()
