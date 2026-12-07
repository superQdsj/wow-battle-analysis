"""Read actor-scoped route logs and report causal, recent-hit target contexts."""
import argparse
from collections import Counter, deque
import json
from pathlib import Path
import sys

from battle_analysis import collector, paths

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from experiment import OUTPUT, digest

ROOT = OUTPUT / "continuation-wcl"
# Four fixed source reports chosen before reading route casts: two existing +24
# benchmarks and two third-round characters, one per log at most.
SAMPLES = (
    ("kbFvg7yYjaTh3zAr", 8, "Didada", 34),
    ("p4wfvDc728qnW1yY", 1, "啊晴丶", None),
    ("Lb2JMGxwz1WDTPht", 7, "寥落晨星", 6),
    ("Ghj2TCzv6RfZ9gBJ", 3, "Exxiw", 75),
)
META = """query($code:String!,$fight:Int!){reportData{report(code:$code){
    code revision startTime fights(fightIDs:[$fight]){
        id startTime endTime kill keystoneLevel friendlyPlayers friendlySpecs
        dungeonPulls{id encounterID startTime endTime kill enemyNPCs{id gameID minimumInstanceID maximumInstanceID}}
    }
    masterData{gameVersion logVersion actors{id name gameID type subType}}
}}}"""
SPELLS = {
    121471: "shadow_blades", 185313: "shadow_dance", 280719: "secret_technique",
    441776: "coup_de_grace", 196819: "eviscerate", 319175: "black_powder",
    185438: "shadowstrike", 197835: "shuriken_storm", 426591: "goremaws_bite",
    53: "backstab", 200758: "gloomblade",
}
SPENDERS = {280719, 441776, 196819, 319175}


class Cache:
    def __init__(self, offline):
        self.offline = offline
        self.client = collector.WCL()
        self.requests = 0

    def query(self, path, statement, variables):
        if not path.exists():
            if self.offline:
                raise FileNotFoundError(path)
            _, raw = self.client.query(statement, variables)
            path.with_suffix(".tmp").write_bytes(raw)
            path.with_suffix(".tmp").replace(path)
            paths.write_json(path.with_suffix(".request.json"), {"query": statement, "variables": variables})
            self.requests += 1
        raw = path.read_bytes()
        return json.loads(raw)["data"]["reportData"]["report"], {
            "file": paths.display(path), "sha256": digest(raw),
        }


def route(cache, code, fight_id, player, actor_hint):
    directory = ROOT / f"{code}-{fight_id}"
    directory.mkdir(parents=True, exist_ok=True)
    report, receipt = cache.query(directory / "metadata.json", META, {"code": code, "fight": fight_id})
    fight, = report["fights"]
    actors = [a for a in report["masterData"]["actors"]
              if a["id"] in fight["friendlyPlayers"] and a["name"].casefold() == player.casefold()]
    actor, = actors
    if actor_hint is not None and actor["id"] != actor_hint:
        raise ValueError(f"Unexpected actor selected for {code}")
    pulls = [pull for pull in fight["dungeonPulls"] if pull["endTime"] > pull["startTime"]]
    first = min(pull["startTime"] for pull in pulls)
    last = min(fight["endTime"], first + 420_000)
    streams = {
        "casts": ("Casts", "sourceID", "true"),
        "damage": ("DamageDone", "sourceID", "false"),
        "buffs": ("Buffs", "targetID", "false"),
    }
    pending = dict.fromkeys(streams, first)
    events = {key: [] for key in streams}
    receipts = [receipt]
    page = 0
    while pending:
        page += 1
        fields = []
        for alias, cursor in pending.items():
            data_type, side, resources = streams[alias]
            fields.append(f"{alias}:events(fightIDs:[{fight_id}],startTime:{cursor},endTime:{last},"
                          f"dataType:{data_type},{side}:{actor['id']},includeResources:{resources},"
                          "useActorIDs:true,useAbilityIDs:true,limit:10000){data nextPageTimestamp}")
        statement = "query($code:String!){reportData{report(code:$code){code revision " + " ".join(fields) + "}}}"
        reply, receipt = cache.query(directory / f"events-{page:02}.json", statement, {"code": code})
        receipts.append(receipt)
        if reply["revision"] != report["revision"]:
            raise ValueError(f"Report revision changed for {code}")
        for alias, cursor in tuple(pending.items()):
            response = reply[alias]
            for index, event in enumerate(response["data"]):
                if event["fight"] != fight_id or not cursor <= event["timestamp"] <= last:
                    raise ValueError(f"Out-of-window WCL event for {code}")
                ref = f"{receipt['file']}#{collector.EVIDENCE_ROOT}/{alias}/data/{index}"
                events[alias].append(event | {"ref": ref})
            following = collector.next_event_cursor(response, cursor, last)
            if following is None:
                del pending[alias]
            else:
                pending[alias] = following
    for rows in events.values():
        rows.sort(key=lambda row: row["timestamp"])
    return report, fight, actor, events, receipts


def analyze(fight, streams, enemies):
    counts = Counter()
    tail = deque()
    buff_i = damage_i = 0
    dance = False
    active_blade = None
    blade_openers = []
    decay_starts = Counter()
    decay_examples = []
    latest_decay = None
    observed = {}
    decay_consumed = None
    two_examples = []
    all_spells = Counter()
    # Damage strictly before each cast. It proxies recent contact only.
    damage = [r for r in streams["damage"] if r.get("type") == "damage"
              and r.get("amount", 0) > 0 and r.get("targetID") in enemies]
    buffs = [r for r in streams["buffs"] if r.get("abilityGameID") in (185422, 1269163, 196911, 385960, 315496)]
    if not any(r["abilityGameID"] == 185422 for r in buffs):
        raise ValueError("Shadow Dance aura missing from source-scoped buff stream")
    for cast in streams["casts"]:
        if cast.get("type") != "cast":
            continue
        spell = cast.get("abilityGameID")
        if spell not in SPELLS:
            continue
        t = cast["timestamp"]
        while buff_i < len(buffs) and buffs[buff_i]["timestamp"] < t:
            event = buffs[buff_i]
            aura = event["abilityGameID"]
            if event["type"] in ("applybuff", "refreshbuff", "removebuff", "applybuffstack", "removebuffstack"):
                observed[aura] = {"active": event["type"] != "removebuff", "ref": event["ref"],
                                  "stacks": event.get("stack"), "time": event["timestamp"]}
            if aura == 185422 and event["type"] in ("applybuff", "refreshbuff", "removebuff"):
                dance = event["type"] != "removebuff"
            if aura == 385960 and event["type"] == "applybuff":
                latest_decay = event
            buff_i += 1
        while damage_i < len(damage) and damage[damage_i]["timestamp"] < t:
            tail.append(damage[damage_i])
            damage_i += 1
        while tail and tail[0]["timestamp"] < t - 1600:
            tail.popleft()
        targets = {(d["targetID"], d.get("targetInstance", 0)) for d in tail}
        all_spells[SPELLS[spell]] += 1
        cp = next((r.get("cost") for r in cast.get("classResources", []) if r["type"] == 4), None)
        if spell == 121471:
            active_blade = {"cast": cast["ref"], "time_from_start_ms": t - fight["startTime"],
                            "before_cast": {str(k): v for k, v in observed.items()}, "offsets": []}
            blade_openers.append(active_blade)
        elif active_blade and t - fight["startTime"] - active_blade["time_from_start_ms"] <= 5100:
            active_blade["offsets"].append({
                "skill": SPELLS[spell], "ms": t - fight["startTime"] - active_blade["time_from_start_ms"],
                "point_cost": cp, "ref": cast["ref"],
            })
        if (latest_decay and latest_decay["ref"] != decay_consumed and spell not in (121471, 185313)
                and t - latest_decay["timestamp"] <= 2100 and not dance):
            decay_consumed = latest_decay["ref"]
            decay_starts[SPELLS[spell]] += 1
            if len(decay_examples) < 8:
                decay_examples.append({"aura_apply": latest_decay["ref"], "action": cast["ref"],
                                       "spell": SPELLS[spell], "ms": t - latest_decay["timestamp"],
                                       "recent_targets": len(targets)})
        if spell in SPENDERS and dance:
            key = f"{min(len(targets), 3)}:{SPELLS[spell]}:{cp}"
            counts[key] += 1
            if len(targets) == 2 and len(two_examples) < 12:
                two_examples.append({"skill": SPELLS[spell], "point_cost": cp, "cast": cast["ref"],
                                     "recent_hits": list(dict.fromkeys(r["ref"] for r in tail))[-12:]})
    return dict(counts), blade_openers, dict(all_spells), two_examples, dict(decay_starts), decay_examples


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    cache = Cache(args.offline)
    result = []
    for code, fight_id, player, actor_hint in SAMPLES:
        report, fight, actor, events, receipts = route(cache, code, fight_id, player, actor_hint)
        enemies = {a["id"] for a in report["masterData"]["actors"] if a["type"] == "NPC"}
        counts, openers, spells, examples, decay_spells, decay_examples = analyze(fight, events, enemies)
        result.append({"report": code, "fight": fight_id, "actor": actor["id"], "key": fight["keystoneLevel"],
                       "log_version": report["masterData"]["logVersion"],
                       "counts": counts, "blade_openers": openers, "casts": spells,
                       "two_recent_targets_examples": examples, "post_dance_first_core_casts": decay_spells,
                       "post_dance_examples": decay_examples, "raw": receipts})
    paths.write_json(OUTPUT / "continuation-wcl.json", {"audit": result, "api_requests_this_run": cache.requests})
    print([(row["report"], row["key"], sum(row["counts"].values())) for row in result])
    print("GraphQL requests", cache.requests)


if __name__ == "__main__":
    main()
