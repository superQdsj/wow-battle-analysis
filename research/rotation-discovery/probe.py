"""Retain small, targeted WCL replies used to audit event-filter behavior."""
import json

from battle_analysis import collector, paths
from cohort import MANIFEST, OUTPUT


def main():
    rows = json.loads(MANIFEST.read_bytes())
    destination = OUTPUT / "probes"
    destination.mkdir(parents=True, exist_ok=True)
    client = collector.WCL()
    for code in ("kbFvg7yYjaTh3zAr", "1PYxd8KL36QpjXMH", "PCbRW6ZQ1fMYN3JA"):
        row = next(sample for sample in rows if sample["code"] == code)
        file = destination / f"{code}.json"
        if file.exists():
            continue
        actor = row["actor"]
        def events(kind, start, end, extra=""):
            return (f"events(fightIDs:[{row['fight']}],startTime:{start},endTime:{end},"
                    f"dataType:{kind},includeResources:true,useActorIDs:true,useAbilityIDs:true,"
                    f"limit:2500{extra}){{data nextPageTimestamp}}")

        early, start, end = row["fight_start"], row["start"], row["end"]
        early_end = min(start, early + 120_000)
        fields = {
            "debuffSource": events("Debuffs", start, end, f",sourceID:{actor}"),
            "debuffEnemy": events("Debuffs", start, end, ",hostilityType:Enemies"),
            "debuffFriendly": events("Debuffs", start, end, ",hostilityType:Friendlies"),
            "resourceSource": events("Resources", start, min(end, start + 20_000), f",sourceID:{actor}"),
            "combatant": events("CombatantInfo", early, early_end),
            "allSource": events("All", start, min(end, start + 3_000), f",sourceID:{actor}"),
        }
        query = ("query($code:String!){reportData{report(code:$code){code revision "
                 + " ".join(f"{alias}:{field}" for alias, field in fields.items()) + "}}}")
        variables = {"code": code}
        _, body = client.query(query, variables)
        paths.write_json(destination / f"{code}.request.json", {"query": query, "variables": variables})
        with file.with_suffix(".tmp").open("wb") as handle:
            handle.write(body)
        file.with_suffix(".tmp").rename(file)
        print(paths.display(file), flush=True)


if __name__ == "__main__":
    main()
