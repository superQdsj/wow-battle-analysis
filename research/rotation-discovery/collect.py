"""Cache source-scoped WCL v2 raw pages, with one initial request per pull."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from tempfile import TemporaryDirectory

from battle_analysis import collector, paths
from cohort import COHORTS, MANIFEST, OUTPUT, PRIORITY_MANIFEST


BOSS_STREAMS = {
    "casts": ("Casts", "sourceID", True),
    "damage": ("DamageDone", "sourceID", False),
    "buffs": ("Buffs", "targetID", False),
    "debuffs": ("Debuffs", "targetID", False),
    "resources": ("Resources", "targetID", True),
    "deaths": ("Deaths", "targetID", False),
    "combatant": ("CombatantInfo", "sourceID", False),
}
SUPPLEMENT = OUTPUT / "raw"


def streams(sample):
    start = max(sample["fight_start"], sample["start"] - 60_000)
    return {
        alias: (kind, side, snapshot,
                sample["fight_start"] if alias == "combatant" else start,
                min(sample["end"], sample["fight_start"] + 15_000)
                if alias == "combatant" else sample["end"])
        for alias, (kind, side, snapshot) in BOSS_STREAMS.items()
    }


def request(sample, selected):
    fields = []
    for alias, (kind, actor_filter, snapshot, start, end) in selected.items():
        fields.append(
            f"{alias}:events(fightIDs:[{sample['fight']}],startTime:{start},endTime:{end},"
            f"dataType:{kind},{actor_filter}:{sample['actor']},"
            f"includeResources:{str(snapshot).lower()},useActorIDs:true,useAbilityIDs:true,"
            "limit:10000){data nextPageTimestamp}"
        )
    return ("query($code:String!){reportData{report(code:$code){code revision "
            + " ".join(fields) + "}}}")


def cache_dir(sample):
    return SUPPLEMENT / f"{sample['code']}-{sample['fight']}-{sample['pull']}-{sample['actor']}"


def read_bundle(sample, directory=None):
    """Validate raw pages before analysis and attach their file/JSON pointers."""
    directory = directory or cache_dir(sample)
    selected = streams(sample)
    revisions = set()
    result = {alias: [] for alias in selected}
    cursor = {alias: spec[3] for alias, spec in selected.items()}
    receipts = {}
    for number, file in enumerate(sorted(directory.glob("page-*.json")), 1):
        if file.name != f"page-{number:02}.json":
            raise ValueError(f"Missing page before {file}")
        body = file.read_bytes()
        receipts[paths.display(file)] = sha256(body).hexdigest()
        report = json.loads(body)["data"]["reportData"]["report"]
        if report["code"] != sample["code"]:
            raise ValueError(f"Unexpected report in {file}")
        revisions.add(report["revision"])
        if set(report) - {"code", "revision"} != set(cursor):
            raise ValueError(f"Unexpected streams in {file}")
        for alias in tuple(cursor):
            page = report[alias]
            stop = selected[alias][4]
            for index, event in enumerate(page["data"]):
                if event["fight"] != sample["fight"] or not cursor[alias] <= event["timestamp"] <= stop:
                    raise ValueError(f"Unexpected event at {file}/{alias}/{index}")
                ref = f"{paths.display(file)}#{collector.EVIDENCE_ROOT}/{alias}/data/{index}"
                result[alias].append({**event, "ref": ref})
            following = collector.next_event_cursor(page, cursor[alias], stop)
            if following is None:
                del cursor[alias]
            else:
                cursor[alias] = following
    if cursor or len(revisions) != 1:
        raise ValueError(f"Incomplete or inconsistent WCL response at {directory}")
    for series in result.values():
        series.sort(key=lambda event: event["timestamp"])
    return result, revisions.pop(), receipts


def collect(client, sample):
    destination = cache_dir(sample)
    if destination.is_dir():
        read_bundle(sample)
        return "cached"
    with TemporaryDirectory(dir=SUPPLEMENT) as temporary:
        directory = paths.resolve(temporary)
        pending = streams(sample)
        number = 1
        while pending:
            query = request(sample, pending)
            variables = {"code": sample["code"]}
            data, body = client.query(query, variables)
            (directory / f"page-{number:02}.json").write_bytes(body)
            paths.write_json(directory / f"request-{number:02}.json",
                             {"query": query, "variables": variables})
            remaining = {}
            report = data["reportData"]["report"]
            for alias, (kind, side, snapshots, start, stop) in pending.items():
                cursor = collector.next_event_cursor(report[alias], start, stop)
                if cursor is not None:
                    remaining[alias] = (kind, side, snapshots, cursor, stop)
            pending = remaining
            number += 1
        read_bundle(sample, directory)
        directory.rename(destination)
    return "downloaded"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cohort", choices=(*COHORTS, "priority-validation"))
    parser.add_argument("--check", action="store_true", help="verify cache without network access")
    args = parser.parse_args()
    manifest = PRIORITY_MANIFEST if args.cohort == "priority-validation" else MANIFEST
    rows = [row for row in json.loads(manifest.read_bytes()) if row.get("cohort") == args.cohort]
    if args.check or all(cache_dir(sample).is_dir() for sample in rows):
        for sample in rows:
            read_bundle(sample)
        print(f"Validated {len(rows)} cached pulls")
        return
    SUPPLEMENT.mkdir(parents=True, exist_ok=True)
    client = collector.WCL()
    data, _ = client.query("query {rateLimitData{limitPerHour pointsSpentThisHour}}", {})
    print(data["rateLimitData"], flush=True)
    with ThreadPoolExecutor(max_workers=3) as pool:
        for row, status in zip(rows, pool.map(lambda sample: collect(client, sample), rows), strict=True):
            print(row["code"], row["fight"], status, flush=True)


if __name__ == "__main__":
    main()
