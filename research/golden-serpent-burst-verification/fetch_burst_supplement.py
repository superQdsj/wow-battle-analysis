#!/usr/bin/env python3
"""Minimal batched WCL v2 supplemental fetcher for Q2 burst strategy verification.

Fetches and caches to data/experiments/golden-serpent-burst-supplement/:
  1. DamageDone tables (total pull + Boss-only) for 18 representative +24 runs
     (all 8 +24 3-SB runs, 6 +24 2-SB-hold-pot runs, 4 +24 2-SB-no-pot runs).
  2. Filtered pre-pull (up to 180s before Boss) and post-boss (up to 120s after Boss)
     Rogue CD casts for 10 representative +24 runs (including within-player pairs).
"""
import json
import os
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from battle_analysis import paths
from battle_analysis.collector import WCL, choose_pull, read_report
from analyze_burst_verification import find_2139_dirs, load_stream_pages, SB_ID, SD_ID

OUT_DIR = paths.data_path('experiments', 'golden-serpent-burst-supplement')

# 18 representative +24 runs for DamageDone tables
DAMAGE_TARGETS = [
    # All 8 +24 3-SB runs (4 delayed-1st, 4 opener)
    'HGBvLD7nwQhVrjcT',  # 綾瀬沙季 3-SB delayed
    '3RqCaFm7fhDWQjcK',  # 黑川茜贼贼 3-SB delayed (within-player pair 1A)
    'GJgWMpTVHcwqkYtA',  # 斗篷小王子 3-SB delayed
    'hLDXVWNBCwaR3j6r',  # Mysticrogue 3-SB delayed
    'jgc6YzqMKhbxwT7V',  # 丶吮指原味鸡 3-SB opener (within-player pair 2A)
    'qwXvFN8ham621TZC',  # Ratziel 3-SB opener
    'at2R4N9TZBdLwkz1',  # 帝国的黄昏 3-SB opener
    '189gnHqXw3rWC4Qa',  # 芜碘公园 3-SB opener
    # 6 representative +24 2-SB-hold-pot runs
    'tBqcKNg7W96nFGHr',  # 黑川茜贼贼 2-SB-hold-pot (within-player pair 1B)
    '1fPnAdcbGTBJk28C',  # 等一只七影蝶 2-SB-hold-pot
    '1PYxd8KL36QpjXMH',  # 等一只七影蝶 2-SB-hold-pot
    '6Fvn7bLgTdaGpyD1',  # Qingxinlucky 2-SB-hold-pot
    'PDgqncz2jhyaLHpW',  # Mortíz 2-SB-hold-pot
    'fAvBRtjbKxGqdMWL',  # 小草莓丶 2-SB-hold-pot
    # 4 representative +24 2-SB-no-pot runs
    'AF7PD3HBZJvGLxRY',  # 丶吮指原味鸡 2-SB-no-pot (within-player pair 2B)
    '2jdBfTmcZa1Pvp79',  # 风为为 2-SB-no-pot
    'cXbdMFxawr7qDRtT',  # Flowervv 2-SB-no-pot
    'ZjgCNa2kAH7GLvrw',  # 圣糖刺客 2-SB-no-pot
]

# 10 representative +24 runs for pre-pull & post-boss CD casts
PREPOST_TARGETS = [
    '3RqCaFm7fhDWQjcK',  # 黑川茜贼贼 3-SB delayed (pair 1A)
    'tBqcKNg7W96nFGHr',  # 黑川茜贼贼 2-SB hold-pot (pair 1B)
    'jgc6YzqMKhbxwT7V',  # 丶吮指原味鸡 3-SB opener (pair 2A)
    'AF7PD3HBZJvGLxRY',  # 丶吮指原味鸡 2-SB no-pot (pair 2B)
    '189gnHqXw3rWC4Qa',  # 芜碘公园 3-SB opener
    'qwXvFN8ham621TZC',  # Ratziel 3-SB opener
    'GJgWMpTVHcwqkYtA',  # 斗篷小王子 3-SB delayed
    'HGBvLD7nwQhVrjcT',  # 綾瀬沙季 3-SB delayed
    '2jdBfTmcZa1Pvp79',  # 风为为 2-SB no-pot
    'cXbdMFxawr7qDRtT',  # Flowervv 2-SB no-pot
]

FILTER_EXPR = 'ability.id in (121471,185313,1856,1236994,1236616,1295132,31224,5277,114018,426591)'


def load_dotenv():
    env_path = REPO_ROOT / '.env'
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        k, v = line.split('=', 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def build_metadata_index():
    """Map report code -> {dir, fight_id, fight, pull, rogue_id, rogue_name, boss_id}."""
    idx = {}
    for d in find_2139_dirs():
        meta = read_report(d / 'fights.json')
        code = meta['code']
        if code not in set(DAMAGE_TARGETS) | set(PREPOST_TARGETS):
            continue
        master = read_report(d / 'master-data.json')['masterData']
        parts = d.name.split('-')
        fight_id = int(parts[1])
        pull_arg = None if parts[3] == 'auto' else int(parts[3])
        fight, pull = choose_pull(meta, fight_id, pull_arg, 2139)
        cf = load_stream_pages(d, 'casts-friendlies')
        rogue_id = None
        rogue_name = None
        for a in master['actors']:
            if a.get('subType') == 'Rogue':
                ab_ids = {e.get('abilityGameID') for e in cf if e.get('sourceID') == a['id'] and e.get('type') == 'cast'}
                if SD_ID in ab_ids or SB_ID in ab_ids:
                    rogue_id = a['id']
                    rogue_name = a['name']
                    break
        # Find Golden Serpent boss actor ID (gameID 135322)
        boss_id = None
        for npc in pull.get('enemyNPCs', []):
            if npc.get('gameID') == 135322:
                boss_id = npc['id']
                break
        if boss_id is None:
            for a in master['actors']:
                if a.get('gameID') == 135322:
                    boss_id = a['id']
                    break
        idx[code] = {
            'dir': paths.display(d),
            'code': code,
            'fight_id': fight['id'],
            'fight_start': fight['startTime'],
            'fight_end': fight['endTime'],
            'pull_id': pull['id'],
            'pull_start': pull['startTime'],
            'pull_end': pull['endTime'],
            'rogue_id': rogue_id,
            'rogue_name': rogue_name,
            'boss_id': boss_id,
        }
    return idx


def run_batch(client, name, query, meta_records):
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    req_path = OUT_DIR / f'{name}-request.json'
    res_path = OUT_DIR / f'{name}-response.json'
    if res_path.exists():
        print(f'Cached: {res_path.name} (skipping API call)')
        return
    req_path.write_text(json.dumps({'query': query, 'targets': meta_records}, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    _, raw_bytes = client.query(query, {})
    res_path.write_bytes(raw_bytes)
    print(f'Fetched: {res_path.name} ({len(raw_bytes)} bytes)')


def main():
    load_dotenv()
    idx = build_metadata_index()
    print(f'Resolved metadata for {len(idx)} target reports.')
    missing = (set(DAMAGE_TARGETS) | set(PREPOST_TARGETS)) - set(idx)
    if missing:
        raise RuntimeError(f'Missing local cache for: {missing}')

    client = WCL()

    # Batch 1A & 1B: DamageDone tables (9 reports per batch)
    for b_num, chunk in enumerate([DAMAGE_TARGETS[:9], DAMAGE_TARGETS[9:]], 1):
        blocks = []
        recs = []
        for i, code in enumerate(chunk):
            m = idx[code]
            recs.append(m)
            boss_clause = f'targetID: {m["boss_id"]}, ' if m['boss_id'] else ''
            blocks.append(f'''
  r{i}: report(code: "{code}") {{
    code
    revision
    totalDmg: table(dataType: DamageDone, fightIDs: [{m["fight_id"]}], startTime: {m["pull_start"]}, endTime: {m["pull_end"]})
    bossDmg: table(dataType: DamageDone, fightIDs: [{m["fight_id"]}], startTime: {m["pull_start"]}, endTime: {m["pull_end"]}, {boss_clause}hostilityType: Friendlies)
  }}''')
        query = 'query { reportData {' + ''.join(blocks) + '\n} }'
        run_batch(client, f'damage-tables-batch{b_num}', query, recs)

    # Batch 2A & 2B: Pre-pull & post-boss casts (5 reports per batch)
    for b_num, chunk in enumerate([PREPOST_TARGETS[:5], PREPOST_TARGETS[5:]], 1):
        blocks = []
        recs = []
        for i, code in enumerate(chunk):
            m = idx[code]
            recs.append(m)
            pre_start = max(m['fight_start'], m['pull_start'] - 180000)
            pre_end = m['pull_start'] - 1
            post_start = m['pull_end'] + 1
            post_end = min(m['fight_end'], m['pull_end'] + 120000)
            blocks.append(f'''
  r{i}: report(code: "{code}") {{
    code
    revision
    prepull: events(dataType: Casts, fightIDs: [{m["fight_id"]}], sourceID: {m["rogue_id"]}, startTime: {pre_start}, endTime: {pre_end}, filterExpression: "{FILTER_EXPR}", useActorIDs: true, useAbilityIDs: true, limit: 1000) {{
      data nextPageTimestamp
    }}
    postboss: events(dataType: Casts, fightIDs: [{m["fight_id"]}], sourceID: {m["rogue_id"]}, startTime: {post_start}, endTime: {post_end}, filterExpression: "{FILTER_EXPR}", useActorIDs: true, useAbilityIDs: true, limit: 1000) {{
      data nextPageTimestamp
    }}
  }}''')
        query = 'query { reportData {' + ''.join(blocks) + '\n} }'
        run_batch(client, f'pre-post-casts-batch{b_num}', query, recs)


if __name__ == '__main__':
    main()
