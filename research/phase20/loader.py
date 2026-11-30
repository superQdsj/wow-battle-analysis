"""Reusable offline WCL cache loader for Phase 20 Subtlety Rogue micro-operation research."""
from __future__ import annotations

import glob
import json
import os
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from battle_analysis import paths

REPO_ROOT = paths.REPO_ROOT

# 5 full +24 runs (all 4 bosses) from phase14/samples.json
FULL_4BOSS_SAMPLES_PATH = paths.KINGS_REST_COHORT

# All 19 unique +24 Golden Serpent pulls split into:
# - Exploration set (11 pulls: phase9 team-01..team-10 + phase12 kbFvg7yYjaTh3zAr etc.?
#   Actually let's keep the 5 full-4-boss teams + 6 phase9 teams = 11 exploration pulls,
#   and reserve 8 unseen +24 Golden Serpent pulls for held-out validation!)
EXPLORATION_2139_CODES = {
    # 5 full-4-boss teams
    "1fPnAdcbGTBJk28C",  # team-01 (等一只七影蝶)
    "kbFvg7yYjaTh3zAr",  # team-02 (Didada)
    "jm7nPhK9VCx1y2tk",  # team-03 (驱夜断愁)
    "ZjgCNa2kAH7GLvrw",  # team-04 (圣糖刺客)
    "AF7PD3HBZJvGLxRY",  # team-05 (丶吮指原味鸡)
    # 6 additional phase9 +24 teams
    "1b9v7Z4FqkCwxpdX",  # p9-team-02 (叶落初冬)
    "GJgWMpTVHcwqkYtA",  # p9-team-03 (斗篷小王子)
    "6Fvn7bLgTdaGpyD1",  # p9-team-04 (Qingxinlucky)
    "tBqcKNg7W96nFGHr",  # p9-team-05 (黑川茜贼贼)
    "qPA7pCNtzcwF29YM",  # p9-team-06 (小草莓丶)
    "189gnHqXw3rWC4Qa",  # p9-team-07 (芜碘公园)
}

HOLDOUT_2139_CODES = {
    # 8 held-out +24 Golden Serpent pulls (NOT touched during initial hypothesis generation)
    "Wvkyb1AVZpm26tHa",  # p9-team-08 (驱夜断愁)
    "cXbdMFxawr7qDRtT",  # p9-team-09 (Flowervv)
    "vNHF8mLjBPwn16ah",  # p9-team-10 (Soulzz)
    "3RqCaFm7fhDWQjcK",  # p12 (黑川茜贼贼)
    "CjrmV1Ht8MBLNAQZ",  # p12 (Serog)
    "DTNp3wMR7jdCnKWr",  # p12 (Paparan)
    "N4Zq8TgJhBajdDAy",  # p12 (爺怕你受不了)
    "hLDXVWNBCwaR3j6r",  # p12 (Mysticrogue)
}


@dataclass
class PullData:
    pull_id: str
    code: str
    fight: int
    encounter_id: str
    cache_dir: Path
    # Manifest or legacy reference to cache_dir, as recorded in evidence.
    cache_ref: str
    rogue_id: int
    rogue_name: str
    start_ms: int
    end_ms: int
    actors: dict[int, dict[str, Any]]
    abilities: dict[int, str]
    friendly_casts: list[dict[str, Any]]
    enemy_casts: list[dict[str, Any]]
    buffs: list[dict[str, Any]]
    damage_taken: list[dict[str, Any]]
    healing: list[dict[str, Any]]

    @property
    def duration_s(self) -> float:
        return (self.end_ms - self.start_ms) / 1000.0

    def rel_s(self, ts_ms: int) -> float:
        return (ts_ms - self.start_ms) / 1000.0

    def ability_name(self, aid: int) -> str:
        return self.abilities.get(aid, str(aid))

    def actor_name(self, actor_id: int | None) -> str:
        if actor_id is None:
            return "?"
        return self.actors.get(actor_id, {}).get("name", str(actor_id))

    def rogue_casts(self, include_begincast: bool = False) -> list[dict[str, Any]]:
        types = ("cast", "begincast") if include_begincast else ("cast",)
        return [
            e for e in self.friendly_casts
            if e.get("sourceID") == self.rogue_id and e.get("type") in types
        ]

    def rogue_buff_events(self) -> list[dict[str, Any]]:
        return [
            e for e in self.buffs
            if e.get("targetID") == self.rogue_id
        ]

    def rogue_damage_taken(self) -> list[dict[str, Any]]:
        return [
            e for e in self.damage_taken
            if e.get("targetID") == self.rogue_id and e.get("type") == "damage"
        ]


def load_event_stream(cache_dir: Path, prefix: str) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for path in sorted(glob.glob(str(cache_dir / f"{prefix}-*.json"))):
        with open(path, "r", encoding="utf-8") as fh:
            j = json.load(fh)
        data = j.get("data", j)
        if "reportData" in data:
            events.extend(data["reportData"]["report"]["events"]["data"])
        elif "events" in data:
            events.extend(data["events"].get("data", []))
    return events


def load_pull(cache_ref: str, pull_id: str, encounter_id: str) -> PullData:
    cache_dir = paths.resolve(cache_ref)
    with open(cache_dir / "master-data.json", "r", encoding="utf-8") as fh:
        md = json.load(fh)
    m = md.get("data", md).get("reportData", {}).get("report", {}).get("masterData", md)
    actors = {a["id"]: a for a in m.get("actors", [])}
    abilities = {a["gameID"]: a["name"] for a in m.get("abilities", [])}

    with open(cache_dir / "fights.json", "r", encoding="utf-8") as fh:
        fj = json.load(fh)
    rep = fj.get("data", fj).get("reportData", {}).get("report", fj)
    code = rep.get("code", "?")
    flist = rep.get("fights", [])
    fight_id = flist[0].get("id", -1) if flist else -1

    fcasts = load_event_stream(cache_dir, "casts-friendlies")
    ecasts = load_event_stream(cache_dir, "casts-enemies")
    buffs = load_event_stream(cache_dir, "buffs")
    dt = load_event_stream(cache_dir, "damage-taken")
    heal = load_event_stream(cache_dir, "healing")

    rogue_counts = Counter(
        e["sourceID"] for e in fcasts
        if e.get("type") == "cast" and actors.get(e.get("sourceID"), {}).get("subType") == "Rogue"
    )
    if not rogue_counts:
        raise ValueError(f"No active Rogue found in {cache_dir}")
    rogue_id = rogue_counts.most_common(1)[0][0]
    rogue_name = actors[rogue_id]["name"]

    # Determine fight start/end from earliest/latest event across casts & damage
    all_ts = [e["timestamp"] for e in fcasts] + [e["timestamp"] for e in ecasts]
    start_ms = min(all_ts)
    end_ms = max(all_ts)

    return PullData(
        pull_id=pull_id,
        code=code,
        fight=fight_id,
        encounter_id=encounter_id,
        cache_dir=cache_dir,
        cache_ref=str(cache_ref),
        rogue_id=rogue_id,
        rogue_name=rogue_name,
        start_ms=start_ms,
        end_ms=end_ms,
        actors=actors,
        abilities=abilities,
        friendly_casts=fcasts,
        enemy_casts=ecasts,
        buffs=buffs,
        damage_taken=dt,
        healing=heal,
    )


def load_4boss_cohort() -> list[PullData]:
    """Load the 5 full +24 teams across all 4 Kings' Rest bosses (20 pulls)."""
    with open(FULL_4BOSS_SAMPLES_PATH, "r", encoding="utf-8") as fh:
        samples = json.load(fh)
    pulls: list[PullData] = []
    for s in samples:
        for enc_id, rel_dir in s["pulls"].items():
            pulls.append(load_pull(rel_dir, f"{s['id']}-{enc_id}", enc_id))
    return pulls


def discover_all_2139_pulls(split: str = "all") -> list[PullData]:
    """Discover all 19 unique +24 Golden Serpent Subtlety Rogue pulls.

    split: 'all' (19), 'exploration' (11), or 'holdout' (8).
    """
    candidates: list[tuple[str, str]] = []
    # Phase 14 5-team mapping first (canonical)
    with open(FULL_4BOSS_SAMPLES_PATH, "r", encoding="utf-8") as fh:
        for s in json.load(fh):
            candidates.append((s["id"], s["pulls"]["2139"]))
    # Phase 9 cohort
    with open(paths.GOLDEN_SERPENT_COHORT, "r", encoding="utf-8") as fh:
        for s in json.load(fh):
            candidates.append((f"p9-team-{s['team']:02d}", s["raw"]))
    # Phase 12 cache
    # Phase 12 cache, enumerated by its pre-Phase 21 location (now under data/wcl)
    p12 = "results/phase12/cache/"
    for ref in sorted(ref for ref in paths.legacy_layout() if ref.startswith(p12)):
        name = ref[len(p12):]
        if (paths.resolve(ref) / "master-data.json").exists():
            candidates.append((f"p12-{name.split('-')[0]}", ref))

    seen_codes: set[str] = set()
    pulls: list[PullData] = []
    for label, d in candidates:
        try:
            p = load_pull(d, label, "2139")
        except Exception:
            continue
        if p.code in seen_codes:
            continue
        seen_codes.add(p.code)
        if split == "exploration" and p.code not in EXPLORATION_2139_CODES:
            continue
        if split == "holdout" and p.code not in HOLDOUT_2139_CODES:
            continue
        pulls.append(p)
    return pulls
