#!/usr/bin/env python3
"""Minimal batched WCL v2 supplemental fetcher for team survival coordination research.

Fetches and caches to data/experiments/team-survival-coordination/:
  - Pre-pull survival/healer/team CD casts (fight.startTime .. pull.startTime) via filterExpression
  - CombatantInfo (talents, trinkets, gear) at fight start
for all 44 meta-comp Golden Serpent (2139) pulls (18 Cohort A + 26 Cohort B) plus
4 full-stream Resto Shaman +24 pulls (Cohort C).

Idempotent: skips any batch file already present on disk.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
from time import sleep

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from battle_analysis import collector, events, paths

OUT_DIR = paths.data_path('experiments', 'team-survival-coordination')
BATCH_SIZE = 8

META_COMP = (
    'DeathKnight:Blood',
    'Paladin:Holy',
    'Rogue:Subtlety',
    'Shaman:Elemental',
    'Warrior:Arms',
)

# All major healer, team, external, personal defensive, and potion spell IDs to capture pre-pull
PREPULL_SPELL_IDS = (
    31884,    # Avenging Wrath
    31821,    # Aura Mastery
    1291894,  # Soulcoiler Ritual Vessel
    432459,   # Holy Bulwark
    6940,     # Blessing of Sacrifice
    633,      # Lay on Hands
    1022,     # Blessing of Protection
    498,      # Divine Protection
    642,      # Divine Shield
    1254339,  # Unstable Felheart Crystal
    51052,    # Anti-Magic Zone
    97462,    # Rallying Cry
    118038,   # Die by the Sword
    31224,    # Cloak of Shadows
    5277,     # Evasion
    108271,   # Astral Shift
    198103,   # Earth Elemental
    1295132,  # Liquid Luster
    1295247,  # Concentrated Silvermoon Health Potion
    1236994,  # Potion of Recklessness
    1236616,  # Light's Potential
    108280,   # Healing Tide Totem (Resto Shaman)
    98008,    # Spirit Link Totem (Resto Shaman)
    114052,   # Ascendance (Resto Shaman)
    198589,   # Blur
    196718,   # Darkness
    61336,    # Survival Instincts
    264735,   # Survival of the Fittest
    186265,   # Aspect of the Turtle
    48792,    # Icebound Fortitude
    48707,    # Anti-Magic Shell
    642,      # Divine Shield (Ret)
)
FILTER_EXPR = f"ability.id in ({','.join(str(x) for x in sorted(set(PREPULL_SPELL_IDS)))})"


def load_dotenv():
    candidates = [REPO_ROOT / '.env']
    main_wt = paths.main_worktree(REPO_ROOT)
    if main_wt is not None:
        candidates.append(main_wt / '.env')
    for env_path in candidates:
        if not env_path.exists():
            continue
        for line in env_path.read_text(encoding='utf-8').splitlines():
            line = line.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue
            k, v = line.split('=', 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
        break


def discover_targets() -> list[dict]:
    wcl = paths.wcl_cache()
    full_dirs = sorted(
        p.parent for p in wcl.rglob('fights.json')
        if '2139' in p.parent.name and 'issue-18' not in str(p)
    )
    i18_dirs = sorted(
        p.parent for p in (wcl / 'issue-18-party-timelines' / 'runs').rglob('fights.json')
        if '2139' in p.parent.name
    )

    targets = []
    seen = set()
    for cohort, dirs in (('cohort_a', full_dirs), ('cohort_b', i18_dirs)):
        for d in dirs:
            meta = collector.read_report(d / 'fights.json')
            master = collector.read_report(d / 'master-data.json')['masterData']
            parts = d.name.split('-')
            code, fight_id = parts[0], int(parts[1])
            pull_id = None if parts[3] == 'auto' else int(parts[3])
            fight, pull_rec = collector.choose_pull(meta, fight_id, pull_id, 2139)
            k = (code, fight_id, pull_rec['id'])
            if k in seen:
                continue
            seen.add(k)
            actors = {a['id']: a for a in master['actors']}
            party = events.party(fight, actors)
            specs = tuple(sorted(f"{v['subType']}:{v['spec']}" for v in party.values()))
            if specs == META_COMP:
                tag = cohort
            elif cohort == 'cohort_a' and 'Shaman:Restoration' in specs:
                tag = 'cohort_c_rsham'
            else:
                continue
            targets.append({
                'cohort': tag,
                'code': code,
                'fight_id': fight_id,
                'pull_id': pull_rec['id'],
                'dir': paths.display(d),
                'fight_start': fight['startTime'],
                'fight_end': fight['endTime'],
                'pull_start': pull_rec['startTime'],
                'pull_end': pull_rec['endTime'],
                'keystone': fight.get('keystoneLevel'),
            })
    return targets


def build_batch_query(batch: list[dict]) -> str:
    parts = []
    for i, item in enumerate(batch):
        code = item['code']
        fid = int(item['fight_id'])
        fstart = float(item['fight_start'])
        pstart = float(item['pull_start'])
        pend = float(item['pull_end'])
        parts.append(
            f'r{i}: report(code: "{code}") {{ '
            f'code revision '
            f'prepull: events(fightIDs: [{fid}], startTime: {fstart}, endTime: {pstart}, '
            f'dataType: Casts, hostilityType: Friendlies, filterExpression: "{FILTER_EXPR}", '
            f'useActorIDs: true, useAbilityIDs: true, limit: 10000) {{ data nextPageTimestamp }} '
            f'combatant: events(fightIDs: [{fid}], startTime: {fstart}, endTime: {pend}, '
            f'dataType: CombatantInfo, useActorIDs: true, limit: 20) {{ data nextPageTimestamp }} '
            f'}}'
        )
    return 'query { reportData { ' + ' '.join(parts) + ' } }'


def main():
    load_dotenv()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    targets = discover_targets()
    paths.write_json(OUT_DIR / 'targets.json', targets)
    print(f'Discovered {len(targets)} target pulls for pre-pull & CombatantInfo supplement.')

    wcl = collector.WCL()
    for b_idx in range(0, len(targets), BATCH_SIZE):
        batch = targets[b_idx : b_idx + BATCH_SIZE]
        bnum = b_idx // BATCH_SIZE + 1
        req_path = OUT_DIR / f'batch-{bnum:02d}-request.json'
        res_path = OUT_DIR / f'batch-{bnum:02d}-response.json'
        if res_path.exists():
            print(f'  batch-{bnum:02d}: already cached, skipping.')
            continue
        query = build_batch_query(batch)
        paths.write_json(req_path, {'batch': batch, 'query': query})
        print(f'  batch-{bnum:02d}: fetching {len(batch)} pulls ({batch[0]["code"]} .. {batch[-1]["code"]})...')
        data, body = wcl.query(query, {})
        res_path.write_bytes(body)
        # Check truncation
        rep_data = data['reportData']
        for i, item in enumerate(batch):
            r = rep_data[f'r{i}']
            pp = r['prepull']
            ci = r['combatant']
            if pp.get('nextPageTimestamp') is not None:
                print(f'    WARNING: prepull paginated for {item["code"]}-F{item["fight_id"]}')
            print(f'    {item["code"]}-F{item["fight_id"]}: prepull_casts={len(pp["data"])}, combatant_info={len(ci["data"])}')
        sleep(1.0)
    print('Done.')


if __name__ == '__main__':
    main()
