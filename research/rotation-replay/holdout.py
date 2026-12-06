"""Metadata-only holdout selection, deduplication audit, and guarded Stage 5B collection.

Stage 5A strictly restricts WCL queries to fight/pull/actor metadata (never event
streams such as casts, buffs, resources, damage, debuffs, deaths, or combatant info).
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
import json
from tempfile import TemporaryDirectory
from urllib.error import HTTPError

from battle_analysis import collector, events, paths

PROJECT = paths.REPO_ROOT / "research" / "rotation-replay"
DISCOVERY_DIR = paths.REPO_ROOT / "research" / "rotation-discovery"
OUTPUT = paths.REPO_ROOT / "results" / "rotation-replay"
METADATA_DIR = OUTPUT / "metadata"
RAW_DIR = OUTPUT / "raw"
PROBES_DIR = OUTPUT / "probes"
HOLDOUT_MANIFEST = PROJECT / "holdout-manifest.json"
INDEX_REPORT = OUTPUT / "metadata-index.json"

ENCOUNTER_ID = 2139
BOSS_GAME_ID = 135322
RANKING_ENCOUNTER_ID = 61762  # King's Rest M+ ranking encounter ID on WCL
RANKING_SOURCES = (
    "data/experiments/kr-sub-rogue-talents/players-top100.json",
    "data/experiments/kr-sub-rogue-talents/players-extra.json",
)

DATE_START_UTC = "2026-11-15"
DATE_END_UTC = "2026-12-06"
ALLOWED_KEYS = (23, 24)
TARGET_LOG_FORMAT = (1, 17)  # (game_version, log_version)

# Strictly metadata-only GraphQL query: NO events, casts, buffs, resources, damage, combatant.
METADATA_QUERY = """query($code:String!,$fight:Int!){reportData{report(code:$code){
    code revision startTime fights(fightIDs:[$fight]){id startTime friendlyPlayers friendlySpecs keystoneLevel
        dungeonPulls{id encounterID startTime endTime kill enemyNPCs{id gameID}}}
    masterData{gameVersion logVersion actors{id gameID name server}}
}}}"""

RANKING_PAGE_QUERY = """query($encounter:Int!,$page:Int!){worldData{encounter(id:$encounter){
    characterRankings(className:"Rogue",specName:"Subtlety",page:$page)
}}}"""

FORBIDDEN_STAGE5A_QUERY_TOKENS = (
    "events(",
    "dataType:",
    "Casts",
    "Buffs",
    "Debuffs",
    "Resources",
    "DamageDone",
    "CombatantInfo",
    "Deaths",
)

STAGE5B_STREAMS = {
    "casts": ("Casts", "sourceID", True),
    "damage": ("DamageDone", "sourceID", False),
    "buffs": ("Buffs", "targetID", False),
    "debuffs": ("Debuffs", "targetID", False),
    "resources": ("Resources", "targetID", True),
    "deaths": ("Deaths", "targetID", False),
    "combatant": ("CombatantInfo", "sourceID", False),
}


def assert_metadata_only_query(statement: str) -> None:
    """Guardrail ensuring Stage 5A queries never touch event streams."""
    for token in FORBIDDEN_STAGE5A_QUERY_TOKENS:
        if token in statement:
            raise ValueError(f"Forbidden event-stream token {token!r} in Stage 5A metadata query")


def load_prior_samples() -> tuple[list[dict], dict[str, int]]:
    """Load the exact 59 prior samples across rounds 1, 2, and 3."""
    s1_raw = json.loads((DISCOVERY_DIR / "samples.json").read_bytes())
    s1 = [row for row in s1_raw if "cohort" in row]
    s2 = json.loads((DISCOVERY_DIR / "priority-validation.json").read_bytes())
    s3 = json.loads((DISCOVERY_DIR / "round3-validation.json").read_bytes())
    counts = {
        "round1_samples_json": len(s1),
        "round2_priority_validation_json": len(s2),
        "round3_round3_validation_json": len(s3),
        "total_prior": len(s1) + len(s2) + len(s3),
    }
    return s1 + s2 + s3, counts


def verify_deduplication(samples: list[dict], prior: list[dict] | None = None) -> dict:
    """Strictly verify zero intersection with prior 59 samples and internal uniqueness.

    Checks four independent axes:
    1. report code (`code`)
    2. report + fight pair (`(code, fight)`)
    3. character game ID (`character`)
    4. case-folded player name (`player.casefold()`)
    """
    if prior is None:
        prior, _ = load_prior_samples()

    prior_codes = {row["code"] for row in prior}
    prior_fights = {(row["code"], row["fight"]) for row in prior}
    prior_characters = {row["character"] for row in prior}
    prior_names = {row["player"].casefold() for row in prior}

    seen_codes: set[str] = set()
    seen_fights: set[tuple[str, int]] = set()
    seen_characters: set[int] = set()
    seen_names: set[str] = set()

    overlaps = {
        "prior_report_codes": [],
        "prior_report_fights": [],
        "prior_character_ids": [],
        "prior_player_names": [],
        "internal_duplicate_report_codes": [],
        "internal_duplicate_report_fights": [],
        "internal_duplicate_character_ids": [],
        "internal_duplicate_player_names": [],
    }

    for row in samples:
        code = row["code"]
        fight_key = (code, row["fight"])
        char_id = row["character"]
        name_cf = row["player"].casefold()

        if code in prior_codes:
            overlaps["prior_report_codes"].append(code)
        if fight_key in prior_fights:
            overlaps["prior_report_fights"].append(list(fight_key))
        if char_id in prior_characters:
            overlaps["prior_character_ids"].append(char_id)
        if name_cf in prior_names:
            overlaps["prior_player_names"].append(row["player"])

        if code in seen_codes:
            overlaps["internal_duplicate_report_codes"].append(code)
        if fight_key in seen_fights:
            overlaps["internal_duplicate_report_fights"].append(list(fight_key))
        if char_id in seen_characters:
            overlaps["internal_duplicate_character_ids"].append(char_id)
        if name_cf in seen_names:
            overlaps["internal_duplicate_player_names"].append(row["player"])

        seen_codes.add(code)
        seen_fights.add(fight_key)
        seen_characters.add(char_id)
        seen_names.add(name_cf)

    zero_overlap = all(len(items) == 0 for items in overlaps.values())
    return {
        "prior_sample_count": len(prior),
        "holdout_sample_count": len(samples),
        "zero_overlap_passed": zero_overlap,
        "overlaps": overlaps,
    }


def _save_metadata_request(client: collector.WCL, file_path, statement: str, variables: dict) -> dict:
    assert_metadata_only_query(statement)
    file_path.parent.mkdir(parents=True, exist_ok=True)
    if not file_path.exists():
        _, raw = client.query(statement, variables)
        tmp = file_path.with_suffix(".tmp")
        tmp.write_bytes(raw)
        tmp.rename(file_path)
        paths.write_json(file_path.with_suffix(".request.json"), {"query": statement, "variables": variables})
    return collector.read_report(file_path)


def _index_candidate(client: collector.WCL, candidate: dict) -> dict:
    code, fight_id = candidate["reportCode"], candidate["fightID"]
    meta_file = METADATA_DIR / f"{code}-{fight_id}.json"
    try:
        report = _save_metadata_request(client, meta_file, METADATA_QUERY, {"code": code, "fight": fight_id})
    except (ValueError, HTTPError) as error:
        if isinstance(error, HTTPError) and error.code not in (401, 403, 404):
            raise
        return {
            "code": code,
            "fight": fight_id,
            "known_name": candidate["name"],
            "source": candidate.get("source"),
            "excluded": str(error),
        }
    if report is None:
        return {
            "code": code,
            "fight": fight_id,
            "known_name": candidate["name"],
            "source": candidate.get("source"),
            "excluded": "missing report",
        }

    meta_bytes = meta_file.read_bytes()
    summary = {
        "code": code,
        "fight": fight_id,
        "source": candidate.get("source"),
        "metadata_file": paths.display(meta_file),
        "metadata_ref": f"{paths.display(meta_file)}#{collector.EVIDENCE_ROOT}",
        "metadata_sha256": sha256(meta_bytes).hexdigest(),
    }
    try:
        fight, pull = collector.choose_pull(report, fight_id, None, ENCOUNTER_ID)
    except collector.PullSelectionError as error:
        return {**summary, "known_name": candidate["name"], "excluded": str(error)}

    master = report["masterData"]
    all_actors = {actor["id"]: actor for actor in master["actors"]}
    party = events.party(fight, all_actors)
    matched = [
        actor
        for actor in party.values()
        if actor["spec"] == "Subtlety" and actor["name"].casefold() == candidate["name"].casefold()
    ]
    bosses = [npc["id"] for npc in pull["enemyNPCs"] if npc["gameID"] == BOSS_GAME_ID]
    if len(matched) != 1 or len(bosses) != 1 or not pull["kill"]:
        return {**summary, "known_name": candidate["name"], "excluded": "player or boss metadata unsuitable"}

    (actor,) = matched
    (boss,) = bosses
    day = datetime.fromtimestamp((report["startTime"] + pull["startTime"]) / 1000, timezone.utc).date().isoformat()
    return {
        **summary,
        "pull": pull["id"],
        "player": actor["name"],
        "realm": actor["server"],
        "character": actor["gameID"],
        "actor": actor["id"],
        "boss": boss,
        "key": fight["keystoneLevel"],
        "date_utc": day,
        "fight_start": fight["startTime"],
        "start": pull["startTime"],
        "end": pull["endTime"],
        "log_version": master["logVersion"],
        "game_version": master["gameVersion"],
        "revision": report["revision"],
        "party_characters": sorted(a["gameID"] for a in party.values()),
    }


def _fetch_ranking_page(client: collector.WCL, page: int) -> list[dict]:
    assert_metadata_only_query(RANKING_PAGE_QUERY)
    file_path = METADATA_DIR / f"rankings-{RANKING_ENCOUNTER_ID}-page-{page:02d}.json"
    file_path.parent.mkdir(parents=True, exist_ok=True)
    if not file_path.exists():
        _, raw = client.query(RANKING_PAGE_QUERY, {"encounter": RANKING_ENCOUNTER_ID, "page": page})
        tmp = file_path.with_suffix(".tmp")
        tmp.write_bytes(raw)
        tmp.rename(file_path)
        paths.write_json(
            file_path.with_suffix(".request.json"),
            {"query": RANKING_PAGE_QUERY, "variables": {"encounter": RANKING_ENCOUNTER_ID, "page": page}},
        )
    payload = json.loads(file_path.read_bytes())
    raw_rankings = payload["data"]["worldData"]["encounter"]["characterRankings"]
    rows = raw_rankings.get("rankings", []) if isinstance(raw_rankings, dict) else []
    out = []
    for row in rows:
        report = row.get("report") or {}
        server = row.get("server") or {}
        out.append(
            {
                "name": row.get("name"),
                "server": server.get("name"),
                "region": server.get("region"),
                "keystoneLevel": row.get("bracketData"),
                "reportCode": report.get("code"),
                "fightID": report.get("fightID"),
                "source": paths.display(file_path),
            }
        )
    return out


def build_holdout_index(client: collector.WCL, target_count: int = 12, extra_ranking_pages: tuple[int, ...] = ()) -> dict:
    """Select fresh holdout samples using ONLY metadata, zero event-stream reads."""
    prior, prior_counts = load_prior_samples()
    used_codes = {row["code"] for row in prior}
    used_names = {row["player"].casefold() for row in prior}
    used_ids = {row["character"] for row in prior}

    raw_candidates: list[dict] = []
    sources_used: list[str] = []
    for rel in RANKING_SOURCES:
        resolved = paths.resolve(rel)
        if resolved.is_file():
            sources_used.append(rel)
            for row in json.loads(resolved.read_bytes()):
                raw_candidates.append({**row, "source": rel})

    for page in extra_ranking_pages:
        rows = _fetch_ranking_page(client, page)
        src = paths.display(METADATA_DIR / f"rankings-{RANKING_ENCOUNTER_ID}-page-{page:02d}.json")
        sources_used.append(src)
        raw_candidates.extend(rows)

    filtered_candidates: list[dict] = []
    pre_seen_codes = set(used_codes)
    pre_seen_names = set(used_names)
    for row in raw_candidates:
        code = row.get("reportCode")
        fight_id = row.get("fightID")
        name = (row.get("name") or "").casefold()
        key = row.get("keystoneLevel")
        if not code or fight_id is None or key not in ALLOWED_KEYS:
            continue
        if code in pre_seen_codes or name in pre_seen_names:
            continue
        filtered_candidates.append(row)
        pre_seen_codes.add(code)
        pre_seen_names.add(name)

    METADATA_DIR.mkdir(parents=True, exist_ok=True)
    selected: list[dict] = []
    checked: list[dict] = []
    with ThreadPoolExecutor(max_workers=3) as pool:
        for offset in range(0, len(filtered_candidates), 5):
            batch = filtered_candidates[offset : offset + 5]
            for row in pool.map(lambda cand: _index_candidate(client, cand), batch):
                if "excluded" not in row:
                    if row["character"] in used_ids:
                        row["excluded"] = "known or duplicate character"
                    elif not (DATE_START_UTC <= row["date_utc"] <= DATE_END_UTC):
                        row["excluded"] = "outside date window"
                    elif row["key"] not in ALLOWED_KEYS or (row["game_version"], row["log_version"]) != TARGET_LOG_FORMAT:
                        row["excluded"] = "key or log format"
                    elif len(selected) >= target_count:
                        row["excluded"] = "target sample size reached"
                    else:
                        selected.append(row)
                        used_ids.add(row["character"])
                checked.append(row)
                print(
                    row["code"],
                    row["fight"],
                    row.get("player") or row.get("known_name"),
                    row.get("date_utc"),
                    row.get("key"),
                    row.get("excluded", "SELECTED"),
                    flush=True,
                )
            if len(selected) >= target_count:
                break

    dedup = verify_deduplication(selected, prior)
    if not dedup["zero_overlap_passed"]:
        raise ValueError(f"Deduplication failed: {dedup['overlaps']}")

    index_payload = {
        "schema_version": 1,
        "stage": "5A-metadata-only",
        "encounter_id": ENCOUNTER_ID,
        "boss_game_id": BOSS_GAME_ID,
        "selection_criteria": {
            "date_utc_window": [DATE_START_UTC, DATE_END_UTC],
            "allowed_keys": list(ALLOWED_KEYS),
            "target_log_format": {"game_version": TARGET_LOG_FORMAT[0], "log_version": TARGET_LOG_FORMAT[1]},
            "target_count": target_count,
            "metadata_only": True,
            "event_streams_accessed": False,
        },
        "sources": sources_used,
        "prior_breakdown": prior_counts,
        "deduplication": dedup,
        "candidates_checked": len(checked),
        "candidates": checked,
        "selected": selected,
    }
    paths.write_json(INDEX_REPORT, index_payload)
    return index_payload


def freeze_manifest(index_payload: dict) -> dict:
    """Write the frozen Stage 5A holdout manifest tracked in git."""
    manifest = {
        "schema_version": 1,
        "stage": "5A-frozen-metadata-only",
        "frozen_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "encounter_id": ENCOUNTER_ID,
        "boss_game_id": BOSS_GAME_ID,
        "selection_criteria": index_payload["selection_criteria"],
        "sources": index_payload["sources"],
        "prior_breakdown": index_payload["prior_breakdown"],
        "deduplication": index_payload["deduplication"],
        "event_streams_read_during_freeze": False,
        "samples": index_payload["selected"],
    }
    paths.write_json(HOLDOUT_MANIFEST, manifest)
    return manifest


def _stage5b_streams(sample: dict) -> dict:
    start = max(sample["fight_start"], sample["start"] - 60_000)
    return {
        alias: (
            kind,
            side,
            snapshot,
            sample["fight_start"] if alias == "combatant" else start,
            min(sample["end"], sample["fight_start"] + 15_000) if alias == "combatant" else sample["end"],
        )
        for alias, (kind, side, snapshot) in STAGE5B_STREAMS.items()
    }


def _stage5b_request(sample: dict, selected: dict) -> str:
    fields = []
    for alias, (kind, actor_filter, snapshot, start, end) in selected.items():
        fields.append(
            f"{alias}:events(fightIDs:[{sample['fight']}],startTime:{start},endTime:{end},"
            f"dataType:{kind},{actor_filter}:{sample['actor']},"
            f"includeResources:{str(snapshot).lower()},useActorIDs:true,useAbilityIDs:true,"
            "limit:10000){data nextPageTimestamp}"
        )
    return "query($code:String!){reportData{report(code:$code){code revision " + " ".join(fields) + "}}}"


def stage5b_cache_dir(sample: dict, raw_root=RAW_DIR):
    return raw_root / f"{sample['code']}-{sample['fight']}-{sample['pull']}-{sample['actor']}"


def collect_stage5b_events(client: collector.WCL, manifest_path=HOLDOUT_MANIFEST) -> None:
    """Stage 5B ONLY: download event streams for frozen holdout samples after Phase 4 freeze."""
    manifest = json.loads(manifest_path.read_bytes())
    samples = manifest["samples"]
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    for sample in samples:
        destination = stage5b_cache_dir(sample)
        if destination.is_dir():
            print(sample["code"], sample["fight"], "cached", flush=True)
            continue
        with TemporaryDirectory(dir=RAW_DIR) as temporary:
            directory = paths.resolve(temporary)
            pending = _stage5b_streams(sample)
            page_no = 1
            while pending:
                query = _stage5b_request(sample, pending)
                variables = {"code": sample["code"]}
                data, body = client.query(query, variables)
                (directory / f"page-{page_no:02d}.json").write_bytes(body)
                paths.write_json(directory / f"request-{page_no:02d}.json", {"query": query, "variables": variables})
                remaining = {}
                report = data["reportData"]["report"]
                for alias, (kind, side, snapshots, start, stop) in pending.items():
                    cursor = collector.next_event_cursor(report[alias], start, stop)
                    if cursor is not None:
                        remaining[alias] = (kind, side, snapshots, cursor, stop)
                pending = remaining
                page_no += 1
            directory.rename(destination)
        print(sample["code"], sample["fight"], "downloaded", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    idx = sub.add_parser("index", help="Stage 5A: metadata-only candidate indexing & manifest freeze")
    idx.add_argument("--target", type=int, default=12, help="target number of fresh holdout samples")
    idx.add_argument(
        "--extra-ranking-pages",
        type=int,
        nargs="*",
        default=[],
        help="optional extra WCL characterRankings pages (e.g. 2 3) if local top100 lacks enough samples",
    )
    idx.add_argument("--freeze", action="store_true", help="write research/rotation-replay/holdout-manifest.json")

    sub.add_parser("verify", help="Verify frozen holdout-manifest.json deduplication against prior 59 samples")

    col = sub.add_parser("collect-stage5b", help="Stage 5B ONLY: collect event streams after Phase 4 freeze")
    col.add_argument(
        "--confirm-phase4-frozen",
        action="store_true",
        required=True,
        help="Explicit guard: must only be passed in Stage 5B after Phase 4 policy is frozen.",
    )

    args = parser.parse_args()
    if args.command == "verify":
        manifest = json.loads(HOLDOUT_MANIFEST.read_bytes())
        prior, prior_counts = load_prior_samples()
        dedup = verify_deduplication(manifest["samples"], prior)
        print(json.dumps({"prior": prior_counts, "deduplication": dedup}, ensure_ascii=False, indent=2))
        if not dedup["zero_overlap_passed"]:
            raise SystemExit(1)
        return

    client = collector.WCL()
    rate, _ = client.query("query {rateLimitData{limitPerHour pointsSpentThisHour}}", {})
    print("Rate limit:", rate["rateLimitData"], flush=True)
    if args.command == "index":
        payload = build_holdout_index(
            client,
            target_count=args.target,
            extra_ranking_pages=tuple(args.extra_ranking_pages),
        )
        print(f"Selected {len(payload['selected'])}/{args.target} samples (checked {payload['candidates_checked']})")
        if args.freeze:
            freeze_manifest(payload)
            print(f"Frozen manifest written to {paths.display(HOLDOUT_MANIFEST)}")
    elif args.command == "collect-stage5b":
        collect_stage5b_events(client)


if __name__ == "__main__":
    main()
