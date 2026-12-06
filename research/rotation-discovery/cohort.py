"""Freeze the cohort from cached encounter metadata, without reading combat events."""
import argparse
from datetime import datetime, timezone

from battle_analysis import collector, events, paths


PROJECT = paths.resolve("research/rotation-discovery")
MANIFEST = PROJECT / "samples.json"
PRIORITY_MANIFEST = PROJECT / "priority-validation.json"
OUTPUT = paths.resolve("results/rotation-discovery")
ENCOUNTER = 2139
COHORTS = ("discovery", "holdout", "transfer", "same-era")


def inventory():
    rows = {}
    for metadata_path in sorted(paths.wcl_cache().rglob("*-2139-*/fights.json")):
        directory = metadata_path.parent
        metadata = collector.read_report(metadata_path)
        if len(metadata["fights"]) != 1 or not (directory / "casts-enemies-01.json").is_file():
            continue
        fight, = metadata["fights"]
        sample = {"code": metadata["code"], "fight": fight["id"]}
        try:
            fight, pull = collector.choose_pull(metadata, fight["id"], None, ENCOUNTER)
        except collector.PullSelectionError:
            continue
        if not pull["kill"] or fight["keystoneLevel"] not in (23, 24):
            continue
        master = collector.read_report(directory / "master-data.json")
        if master["revision"] != metadata["revision"]:
            raise ValueError(f"Mismatched metadata revisions at {directory}")
        actors = {actor["id"]: actor for actor in master["masterData"]["actors"]}
        for actor in events.party(fight, actors).values():
            if actor["spec"] != "Subtlety":
                continue
            key = (sample["code"], sample["fight"], pull["id"], actor["gameID"])
            boss, = [npc for npc in pull["enemyNPCs"] if npc["gameID"] == 135322]
            day = datetime.fromtimestamp(
                (metadata["startTime"] + pull["startTime"]) / 1000, timezone.utc
            ).date().isoformat()
            rows.setdefault(key, {
                **sample, "pull": pull["id"], "raw": paths.display(directory),
                "player": actor["name"], "realm": actor["server"], "character": actor["gameID"],
                "actor": actor["id"], "boss": boss["id"], "key": fight["keystoneLevel"],
                "date_utc": day, "fight_start": fight["startTime"],
                "start": pull["startTime"], "end": pull["endTime"],
                "log_version": master["masterData"]["logVersion"],
                "game_version": master["masterData"]["gameVersion"],
                "revision": metadata["revision"],
            })
    return sorted(rows.values(), key=lambda row: (row["date_utc"], row["code"], row["actor"]))


def assign(rows):
    seen_ids, seen_names, seen_fights = set(), set(), set()
    for row in rows:
        day = row["date_utc"]
        if (row["log_version"], row["game_version"]) != (17, 1):
            reason = "other-log-format"
        elif not "2026-11-22" <= day <= "2026-12-05":
            reason = "outside-date-window"
        elif row["key"] == 23 and day < "2026-12-02":
            reason = "early-plus23"
        elif (row["character"] in seen_ids or row["player"].casefold() in seen_names
              or (row["code"], row["fight"]) in seen_fights):
            reason = "repeat-character-name-or-fight"
        else:
            row["cohort"] = ("discovery" if day < "2026-12-02"
                             else "holdout" if row["key"] == 24 else "transfer")
            seen_ids.add(row["character"])
            seen_names.add(row["player"].casefold())
            seen_fights.add((row["code"], row["fight"]))
            continue
        row["excluded"] = reason
    # Added after the forward holdout: verify on untouched, earlier +24 logs
    # within the 12.1.5 release era, preferring the latest duplicate.
    for row in reversed(rows):
        if (row.get("excluded") != "outside-date-window" or row["key"] != 24
                or not "2026-11-05" <= row["date_utc"] <= "2026-11-21"):
            continue
        name = row["player"].casefold()
        fight = (row["code"], row["fight"])
        if row["character"] in seen_ids or name in seen_names or fight in seen_fights:
            row["excluded"] = "repeat-character-name-or-fight"
            continue
        del row["excluded"]
        row["cohort"] = "same-era"
        seen_ids.add(row["character"])
        seen_names.add(name)
        seen_fights.add(fight)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default="results/rotation-discovery/candidate-manifest.json")
    args = parser.parse_args()
    destination = paths.resolve(args.output)
    destination.parent.mkdir(parents=True, exist_ok=True)
    paths.write_json(destination, assign(inventory()))
