"""Fetch CombatantInfo talents for top 100 distinct Subtlety Rogues in Kings' Rest.

Reads the already-cached Kings' Rest ranking pages under
``data/wcl/issue-18-party-timelines/rankings/page-*.json``, deduplicates
Subtlety Rogue players by (name, server, region) in rank order, and queries
only WCL v2 ``CombatantInfo`` events (batched 10 reports per GraphQL request)
to minimize API cost. Raw responses are cached under
``data/experiments/kr-sub-rogue-talents/``.
"""
from collections import Counter
import glob
import json
import os
from pathlib import Path
import sys
from time import sleep

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))

from battle_analysis import collector, paths  # noqa: E402

RANKING_GLOB = "data/wcl/issue-18-party-timelines/rankings/page-*.json"
OUT_DIR = paths.resolve("data/experiments/kr-sub-rogue-talents", ROOT)
TARGET_PLAYERS = 100
BATCH_SIZE = 10


def load_top_sub_rogues(limit: int = TARGET_PLAYERS):
    seen = {}
    ordered = []
    for p in sorted(glob.glob(str(ROOT / RANKING_GLOB))):
        if p.endswith(".request.json"):
            continue
        doc = json.loads(Path(p).read_text(encoding="utf-8"))
        rows = doc["data"]["worldData"]["encounter"]["fightRankings"]["rankings"]
        for rank_idx, r in enumerate(rows, 1):
            srv = r.get("server") or {}
            rep = r.get("report") or {}
            code = rep.get("code")
            fight_id = rep.get("fightID")
            if not code or not fight_id:
                continue
            for pl in r.get("team", []):
                if pl.get("class") == "Rogue" and pl.get("spec") == "Subtlety":
                    key = (pl.get("name"), srv.get("name"), srv.get("region"))
                    if key in seen:
                        continue
                    entry = {
                        "name": pl.get("name"),
                        "server": srv.get("name"),
                        "region": srv.get("region"),
                        "keystoneLevel": r.get("bracketData"),
                        "reportCode": code,
                        "fightID": fight_id,
                    }
                    seen[key] = entry
                    ordered.append(entry)
                    if len(ordered) >= limit:
                        return ordered
    return ordered


def build_batch_query(batch):
    parts = []
    for i, item in enumerate(batch):
        code = item["reportCode"]
        fid = int(item["fightID"])
        parts.append(
            f'r{i}: report(code: "{code}") {{ '
            f'code fights(fightIDs: [{fid}]) {{ id keystoneLevel startTime endTime }} '
            f'masterData {{ actors(type: "Player") {{ id name server subType }} }} '
            f'events(fightIDs: [{fid}], startTime: 0, endTime: 999999999, dataType: CombatantInfo, limit: 20) {{ data }} '
            f'}}'
        )
    return "query { reportData { " + " ".join(parts) + " } }"


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    players = load_top_sub_rogues(TARGET_PLAYERS)
    (OUT_DIR / "players-top100.json").write_text(
        json.dumps(players, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Selected {len(players)} distinct Sub Rogues (key levels: {Counter(p['keystoneLevel'] for p in players)})")

    wcl = collector.WCL()
    for b_idx in range(0, len(players), BATCH_SIZE):
        batch = players[b_idx : b_idx + BATCH_SIZE]
        out_path = OUT_DIR / f"batch-{b_idx // BATCH_SIZE + 1:02d}.json"
        if out_path.exists():
            print(f"Cached: {out_path.name}")
            continue
        q = build_batch_query(batch)
        data, raw = wcl.query(q, {})
        out_path.write_bytes(raw)
        print(f"Fetched {out_path.name} ({len(batch)} players)")
        sleep(0.5)


if __name__ == "__main__":
    main()
