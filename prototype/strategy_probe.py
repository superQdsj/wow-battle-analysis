#!/usr/bin/env python3
"""Strategy probe: cross-pull evidence for player techniques (research prototype, not part of ``make blueprint``).

Reads the same offline caches as ``make blueprint`` (read-only, no WCL requests) and
prints the tables behind ``research/strategy-discovery/findings.md``. Every row keeps
the ``<pull dir>/<file>#<JSON Pointer>`` of the raw events it rests on.

    python3 prototype/strategy_probe.py all --out results/strategy-probe
    python3 prototype/strategy_probe.py drain-fluids            # one probe, summary only
    python3 prototype/strategy_probe.py --list

Probe names: lust, drain-fluids, taunt-reflect, gust-reflect, barrel-through,
arc-lightning, stoneform, interrupts, serpent-gust, serpent-adds, galvazzt,
avatar-heal, deaths. Standard library only, plus the repository readers.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battle_analysis import collector, paths  # noqa: E402

PULL_DIRECTORY = re.compile(r'(?P<code>[^-]+)-(?P<fight>\d+)-(?P<encounter>\d+)-(?P<pull>\d+|auto)$')
R = 'data/wcl/research-v1'
# Cache roots per boss, mirroring the Makefile ``blueprint`` target.
BOSS_CACHES = {
    2139: ('data/wcl', f'{R}/kings-rest-extra-2139'),
    **{boss: ('data/wcl',) for boss in (2142, 2140, 2143)},
    **{boss: (f'{R}/ruby-life-pools',) for boss in (2609, 2606, 2623)},
    **{boss: (f'{R}/temple-of-sethraliss',) for boss in (2124, 2125, 2126, 2127)},
}
DUNGEON_RUNS = {'kings-rest': (2139, 2142, 2140, 2143), 'ruby-life-pools': (2609, 2606, 2623),
                'temple-of-sethraliss': (2124, 2125, 2126, 2127)}
# Older supplementary exports omit the report code (see boss_discovery.LEGACY_SUPPLEMENTARY_CODES).
DEBUFF_PAGES = {('m4xcJpVKkYvfwbrZ', 2142): 'data/wcl/supplementary/plus22-2142-debuffs/debuffs-01.json'}

TANK_SPECS = {'Blood', 'Guardian', 'Protection', 'Brewmaster', 'Vengeance'}
HEALER_SPECS = {'Holy', 'Restoration', 'Mistweaver', 'Preservation', 'Discipline'}

# Player spells (official zhCN names checked with tools/wow_client_grep.py --spell-id).
LUST = {32182: '英勇', 2825: '嗜血', 80353: '时间扭曲', 264667: '原始暴怒', 390386: '守护巨龙之怒', 466904: '鹞鹰尖啸'}
DROP_OR_IMMUNE = {1856: '消失', 31224: '暗影斗篷', 58984: '影遁', 642: '圣盾术', 110959: '强化隐形术'}
SPELL_REFLECTION, TAUNT = 23920, 355
TANK_TAUNTS = {6795: '低吼', 56222: '黑暗命令', 62124: '清算之手', 115546: '嚎镇八方', 185245: '折磨'}
IMMUNITY_AURAS = {1022: '保护祝福', 642: '圣盾术', 204018: '破咒祝福', 186265: '灵龟守护', 45438: '寒冰屏障'}
STONEFORM_AURA = 65116
KICKS = {6552: '拳击', 1766: '脚踢', 47528: '心灵冰冻', 57994: '风剪', 96231: '责难', 2139: '法术反制',
         106839: '迎头痛击', 93985: '迎头痛击', 187707: '压制', 116705: '切喉手', 183752: '瓦解',
         351338: '镇压', 31935: '复仇者之盾', 15487: '沉默', 147362: '反制射击'}
STOPS = {853: '制裁之锤', 107570: '风暴之锤', 46968: '震荡波', 192058: '电能图腾', 119381: '扫堂腿',
         207167: '致盲冰雨', 408: '肾击', 2094: '致盲', 99: '夺魂咆哮', 49576: '死亡之握', 108199: '血魔之握'}
GUST_AURAS = {23920: '法术反射', 31224: '暗影斗篷', 1966: '佯攻', 118038: '剑在人在'}
ADD_CONTROL = {108199: '血魔之握', 192058: '电能图腾', 46968: '震荡波', 107570: '风暴之锤', 853: '制裁之锤',
               51485: '陷地图腾', 2484: '地缚图腾', 207167: '致盲冰雨', 102793: '乌索尔旋风', 109248: '束缚射击'}
BATTLE_RES = {61999: '复活盟友', 20484: '复生', 391054: '代祷', 20707: '灵魂石'}

# Boss spells (knowledge/boss-abilities.json; names from the client).
DRAIN_FLUIDS, DESICCATION, EXPLOSIVE_ACIDS = 267618, 267626, 1312143
LIGHTNING_BITE = (1290797, 1308838)
GUST = 1288457
SERRATED_CHARGE = 1291399
BARREL_THROUGH, BARREL_SPLIT = 266951, 1310761
ARC_LIGHTNING, ZANAZAL = 1305810, 269810
SERPENTINE_GUST, SERPENTINE_GUST_TICK, LUCRES_CALL = 1311987, 1311988, 265923
FRIGID_SHARD = 372808
GALVANIZED, CONSUME_CHARGE = 266923, 266512
AVATAR_NPC = 133392

# Player defensive auras from the repository knowledge (passive procs excluded).
DEFENSIVES = {aura: skill['nameZh'] for skill in json.loads(paths.DEFENSIVE_SKILLS.read_text(encoding='utf-8'))['skills']
              if not skill.get('isPassive') for aura in skill['auraSpellIds']}


# ---------------------------------------------------------------- loading

def pull_directories(encounter):
    found = []
    for root in BOSS_CACHES[encounter]:
        base = paths.resolve(root)
        found.extend(sorted(p for p in base.glob(f'*-{encounter}-*') if p.is_dir()))
    return found


def load_pull(directory, encounter):
    match = PULL_DIRECTORY.fullmatch(directory.name)
    sample = {'code': match['code'], 'fight': int(match['fight'])}
    if match['pull'] != 'auto':
        sample['pull'] = int(match['pull'])
    meta, fight, pull, master, streams = collector.read_sample(directory, sample, encounter)
    actors = {actor['id']: actor for actor in master['actors']}
    rel = paths.display(directory)
    for events in streams.values():
        for event in events:
            event['ref'] = f"{rel}/{event['ref']}"
            event['t'] = event['timestamp'] - pull['startTime']
    party = {pid: {'name': actors[pid]['name'], 'cls': actors[pid].get('subType'), 'spec': spec}
             for pid, spec in zip(fight['friendlyPlayers'], fight['friendlySpecs'], strict=True)}
    return {'dir': directory.name, 'rel': rel, 'encounter': encounter, 'code': meta['code'],
            'fight': fight['id'], 'key': fight.get('keystoneLevel'), 'start': pull['startTime'],
            'end': pull['endTime'], 'duration': pull['endTime'] - pull['startTime'], 'party': party,
            'actors': actors, 'names': {a['gameID']: a['name'] for a in master['abilities']},
            'streams': streams}


_CACHE = {}


def pulls(encounter):
    if encounter not in _CACHE:
        _CACHE[encounter] = [load_pull(d, encounter) for d in pull_directories(encounter)]
    return _CACHE[encounter]


# ---------------------------------------------------------------- helpers

def label(pull, actor):
    member = pull['party'].get(actor)
    if member:
        return f"{member['name']}（{member['spec']} {member['cls']}）"
    other = pull['actors'].get(actor)
    return f"{other['name']}#{other.get('gameID')}" if other else str(actor)


def spec_of(pull, actor):
    member = pull['party'].get(actor)
    return f"{member['spec']} {member['cls']}" if member else None


def is_tank(pull, actor):
    return pull['party'].get(actor, {}).get('spec') in TANK_SPECS


def owner(pull, actor):
    other = pull['actors'].get(actor)
    return other['petOwner'] if other and other.get('petOwner') in pull['party'] else actor


def casts(pull, ability, kind='cast', stream='casts-enemies'):
    abilities = ability if isinstance(ability, (set, frozenset, tuple, dict)) else {ability}
    return [e for e in pull['streams'][stream] if e['type'] == kind and e['abilityGameID'] in abilities]


def party_casts(pull, abilities, kind='cast'):
    return [e for e in pull['streams']['casts-friendlies']
            if e['type'] == kind and e['abilityGameID'] in abilities and owner(pull, e['sourceID']) in pull['party']]


def damage(pull, abilities, target=None, t0=None, t1=None):
    abilities = abilities if isinstance(abilities, (set, frozenset, tuple)) else {abilities}
    return [e for e in pull['streams']['damage-taken']
            if e['abilityGameID'] in abilities and (target is None or e['targetID'] == target)
            and (t0 is None or e['t'] >= t0) and (t1 is None or e['t'] <= t1)]


def taken(event):
    return event.get('amount', 0) + (event.get('absorbed') or 0)


def active_buffs(event):
    """Aura IDs WCL lists as active on the target of a damage or heal row."""
    return {int(x) for x in (event.get('buffs') or '').split('.') if x}


def aura_events(pull, ability, target, kinds=('applybuff', 'removebuff')):
    return [e for e in pull['streams']['buffs']
            if e['abilityGameID'] == ability and e['targetID'] == target and e['type'] in kinds]


def aura_up(pull, ability, target, t):
    state = None
    for e in pull['streams']['buffs']:
        if e['t'] > t:
            break
        if e['abilityGameID'] == ability and e['targetID'] == target and e['type'] in ('applybuff', 'removebuff', 'refreshbuff'):
            state = e['type']
    return state in ('applybuff', 'refreshbuff')


def seconds(ms):
    return round(ms/1000, 2)


def quartiles(values):
    values = sorted(values)
    if not values:
        return None
    pick = lambda q: values[min(len(values) - 1, int(q*(len(values) - 1) + 0.5))]
    return [round(pick(0.25), 2), round(median(values), 2), round(pick(0.75), 2)]


def episodes(events, gap_ms):
    """Split time-ordered rows into runs whose neighbours are at most ``gap_ms`` apart."""
    runs = []
    for event in sorted(events, key=lambda e: e['t']):
        if runs and event['t'] - runs[-1][-1]['t'] <= gap_ms:
            runs[-1].append(event)
        else:
            runs.append([event])
    return runs


# ---------------------------------------------------------------- probes

def probe_lust():
    """Bloodlust-type casts per run, with the gap from the previous lust in the same run."""
    rows, gaps = [], []
    for dungeon, encounters in DUNGEON_RUNS.items():
        runs = defaultdict(list)
        for encounter in encounters:
            for pull in pulls(encounter):
                runs[pull['code']].append(pull)
        for code, run in sorted(runs.items()):
            previous = None
            for pull in sorted(run, key=lambda p: p['start']):
                lust_casts = party_casts(pull, LUST)
                phases = phase_starts(pull)
                if not lust_casts:
                    rows.append({'dungeon': dungeon, 'report': code, 'encounter': pull['encounter'], 'pull': pull['dir'],
                                 'lust': None, 'pullDurationS': seconds(pull['duration'])})
                for cast in lust_casts:
                    applied = [b for b in pull['streams']['buffs'] if b['abilityGameID'] == cast['abilityGameID']
                               and b['type'] == 'applybuff' and b['targetID'] in pull['party'] and 0 <= b['t'] - cast['t'] <= 500]
                    gap = None if previous is None else seconds(cast['timestamp'] - previous)
                    if gap is not None and applied:
                        gaps.append(gap)
                    rows.append({'dungeon': dungeon, 'report': code, 'encounter': pull['encounter'], 'pull': pull['dir'],
                                 'lust': LUST[cast['abilityGameID']], 'offsetS': seconds(cast['t']),
                                 'phaseStartsS': phases, 'buffAppliedTo': len({b['targetID'] for b in applied}),
                                 'gapFromPreviousLustS': gap, 'ref': cast['ref'],
                                 'buffRef': applied[0]['ref'] if applied else None})
                    if applied:
                        previous = cast['timestamp']
    used = [r for r in rows if r['lust']]
    by_boss = defaultdict(list)
    for row in used:
        if row['buffAppliedTo']:
            by_boss[row['encounter']].append(row['offsetS'])
    without = Counter(r['encounter'] for r in rows if not r['lust'])
    summary = {'gapsBetweenLustsS': sorted(gaps), 'minGapS': min(gaps) if gaps else None,
               'lustOffsetsSByBoss': {boss: sorted(offsets) for boss, offsets in sorted(by_boss.items())},
               'pullsWithoutLustByBoss': dict(sorted(without.items())),
               'pressesWithNoBuff': [{k: r[k] for k in ('pull', 'lust', 'offsetS', 'gapFromPreviousLustS', 'ref')}
                                     for r in used if not r['buffAppliedTo']]}
    return {'summary': summary, 'rows': rows}


def phase_starts(pull):
    """Phase starts the boss timeline would report, read back from results/ when available."""
    timeline = ROOT/'results'/f"boss-{pull['encounter']}"/'timelines.json'
    if not timeline.exists():
        return None
    for row in json.loads(timeline.read_text(encoding='utf-8'))['pulls']:
        if row['pullId'] == pull['dir'] and row.get('phases'):
            return [seconds(phase['startOffsetMs']) for phase in row['phases']]
    return None


def probe_drain_fluids():
    """Mchimba Drain Fluids: ticks per cast, and what the target pressed after the first tick."""
    rows = []
    for pull in pulls(2142):
        debuffs = debuff_page(pull)
        for cast in casts(pull, DRAIN_FLUIDS):
            first = damage(pull, DRAIN_FLUIDS, t0=cast['t'], t1=cast['t'] + 300)
            if not first:
                continue
            target = first[0]['targetID']
            ticks = damage(pull, DRAIN_FLUIDS, target, cast['t'], cast['t'] + 7500)
            cut = [e for e in party_casts(pull, DROP_OR_IMMUNE) if e['sourceID'] == target
                   and 0 <= e['t'] - cast['t'] <= 6500]
            acids = damage(pull, EXPLOSIVE_ACIDS, t0=cast['t'], t1=cast['t'] + 7500)
            row = {'pull': pull['dir'], 'castS': seconds(cast['t']), 'target': label(pull, target),
                   'ticks': len(ticks), 'takenTotal': sum(taken(e) for e in ticks),
                   'maxHitPoints': max((e.get('maxHitPoints') or 0) for e in ticks) or None,
                   'cutBy': DROP_OR_IMMUNE[cut[0]['abilityGameID']] if cut else None,
                   'cutAfterFirstTickS': seconds(cut[0]['t'] - ticks[0]['t']) if cut else None,
                   'truncatedByKill': pull['duration'] - cast['t'] < 6500,
                   'explosiveAcidsHits': len(acids),
                   'refs': {'cast': cast['ref'], 'ticks': [e['ref'] for e in ticks],
                            'cut': cut[0]['ref'] if cut else None}}
            if debuffs is not None:
                applied = [e for e in debuffs if e['abilityGameID'] == DRAIN_FLUIDS and e['type'] == 'applydebuff'
                           and e['targetID'] == target and abs(e['t'] - cast['t']) <= 500]
                removed = [e for e in debuffs if e['abilityGameID'] == DRAIN_FLUIDS and e['type'] == 'removedebuff'
                           and e['targetID'] == target and 0 <= e['t'] - cast['t'] <= 7500]
                desiccation = [e for e in debuffs if e['abilityGameID'] == DESICCATION and e['type'] == 'applydebuff'
                               and e['targetID'] == target and 0 <= e['t'] - cast['t'] <= 8000]
                row['debuff'] = {'durationS': seconds(removed[0]['t'] - applied[0]['t']) if applied and removed else None,
                                 'desiccationApplied': bool(desiccation),
                                 'refs': [e['ref'] for e in applied[:1] + removed[:1] + desiccation[:1]]}
            rows.append(row)
    groups = defaultdict(list)
    for row in rows:
        groups['truncated' if row['truncatedByKill'] and not row['cutBy'] else (row['cutBy'] or 'none')].append(row)
    summary = {key: {'casts': len(rs), 'ticks': dict(Counter(r['ticks'] for r in rs)),
                     'medianTaken': median(r['takenTotal'] for r in rs),
                     'targetMaxHitPointsRange': [min(r['maxHitPoints'] for r in rs), max(r['maxHitPoints'] for r in rs)],
                     'cutAfterFirstTickS': sorted(r['cutAfterFirstTickS'] for r in rs if r['cutAfterFirstTickS'] is not None)}
               for key, rs in groups.items()}
    cut = [r for r in rows if r['cutBy']]
    summary['allCut'] = {'casts': len(cut), 'medianTaken': median(r['takenTotal'] for r in cut),
                         'bySpec': dict(Counter(f"{r['cutBy']} / {r['target'].split('（')[-1].rstrip('）')}" for r in cut))}
    return {'summary': summary, 'rows': rows}


def debuff_page(pull):
    rel = DEBUFF_PAGES.get((pull['code'], pull['encounter']))
    if not rel:
        return None
    path = paths.resolve(rel)
    page = collector.read_report(path)['events']
    events = []
    for index, event in enumerate(page['data']):
        if event['fight'] != pull['fight'] or not pull['start'] <= event['timestamp'] <= pull['end']:
            continue
        events.append({**event, 't': event['timestamp'] - pull['start'],
                       'ref': f"{paths.display(path.parent)}/{path.name}#{collector.EVIDENCE_ROOT}/events/data/{index}"})
    return events


def probe_taunt_reflect():
    """Merektha Lightning Bite: who it targets, taunts before it, reflects during it, damage after it."""
    rows = []
    for pull in pulls(2125):
        for begin in casts(pull, LIGHTNING_BITE[0], 'begincast'):
            done = [c for c in casts(pull, LIGHTNING_BITE[0]) if 0 < c['t'] - begin['t'] <= 4000]
            if not done:
                continue
            target = done[0].get('targetID')
            window = lambda e, lo, hi: lo <= e['t'] - begin['t'] <= hi
            taunt = [e for e in party_casts(pull, {TAUNT}) if window(e, -6000, 500)]
            reflect = [e for e in party_casts(pull, {SPELL_REFLECTION}) if e['sourceID'] == target and window(e, -6000, 3000)]
            taunt_back = [e for e in party_casts(pull, TANK_TAUNTS) if window(e, 0, 3000)]
            hits = damage(pull, set(LIGHTNING_BITE), target, done[0]['t'] - 50, done[0]['t'] + 9000)
            consumed = [e for e in aura_events(pull, SPELL_REFLECTION, target, ('removebuff',)) if abs(e['t'] - done[0]['t']) <= 100]
            # Boss melee (ability 1) on the taunter during the trick, and when it returns to the tank.
            melee = [e for e in pull['streams']['damage-taken'] if e['abilityGameID'] == 1 and e['sourceID'] == begin['sourceID']]
            on_taunter = [e for e in melee if taunt and e['targetID'] == taunt[-1]['sourceID'] and taunt[-1]['t'] <= e['t'] <= begin['t'] + 6000]
            tank = next((a for a in pull['party'] if is_tank(pull, a)), None)
            back = [e for e in melee if e['targetID'] == tank and e['t'] >= begin['t']]
            rows.append({'pull': pull['dir'], 'beginS': seconds(begin['t']), 'target': label(pull, target),
                         'targetIsTank': is_tank(pull, target),
                         'tauntBeforeBeginS': seconds(taunt[-1]['t'] - begin['t']) if taunt else None,
                         'reflectAfterBeginS': seconds(reflect[0]['t'] - begin['t']) if reflect else None,
                         'castTimeS': seconds(done[0]['t'] - begin['t']),
                         'tankTauntBackAfterBeginS': seconds(taunt_back[0]['t'] - begin['t']) if taunt_back else None,
                         'damageRows': len(hits), 'taken': sum(taken(e) for e in hits),
                         'maxHitPoints': max((e.get('maxHitPoints') or 0 for e in hits), default=None),
                         'bossMeleeOnTaunter': [{'afterBeginS': seconds(e['t'] - begin['t']), 'amount': e.get('amount'),
                                                 'hitType': e.get('hitType'), 'ref': e['ref']} for e in on_taunter],
                         'bossMeleeBackOnTankAfterBeginS': seconds(back[0]['t'] - begin['t']) if back else None,
                         'refs': {'begincast': begin['ref'], 'cast': done[0]['ref'], 'taunt': taunt[-1]['ref'] if taunt else None,
                                  'reflect': reflect[0]['ref'] if reflect else None,
                                  'reflectConsumed': consumed[0]['ref'] if consumed else None,
                                  'hits': [e['ref'] for e in hits], 'meleeBack': back[0]['ref'] if back else None}})
    kinds = Counter(('tank' if r['targetIsTank'] else 'non-tank', bool(r['refs']['reflect']), r['damageRows'] > 0) for r in rows)
    tricks = [r for r in rows if r['refs']['taunt']]
    summary = {'casts': {f'{a}/reflect={b}/damaged={c}': n for (a, b, c), n in kinds.items()},
               'tauntBeforeBeginS': sorted(r['tauntBeforeBeginS'] for r in tricks),
               'reflectAfterBeginS': sorted(r['reflectAfterBeginS'] for r in tricks if r['reflectAfterBeginS'] is not None),
               'castTimeS': sorted({r['castTimeS'] for r in rows}),
               'tankTauntBackAfterBeginS': sorted(r['tankTauntBackAfterBeginS'] for r in tricks if r['tankTauntBackAfterBeginS'] is not None),
               'bossMeleeOnTaunterDamage': sum(m['amount'] or 0 for r in tricks for m in r['bossMeleeOnTaunter']),
               'bossMeleeBackOnTankAfterBeginS': sorted(r['bossMeleeBackOnTankAfterBeginS'] for r in tricks if r['bossMeleeBackOnTankAfterBeginS'] is not None),
               'tankTakenWithoutTrick': [{'pull': r['pull'], 'taken': r['taken'], 'maxHitPoints': r['maxHitPoints']} for r in rows if r['targetIsTank']]}
    return {'summary': summary, 'rows': rows}


def probe_gust_reflect():
    """Adderis and Aspix Gust: damage when it targets a warrior with or without Spell Reflection."""
    rows = []
    for pull in pulls(2124):
        for cast in casts(pull, GUST):
            target = cast.get('targetID')
            if target not in pull['party'] or pull['party'][target]['cls'] != 'Warrior':
                continue
            up = aura_up(pull, SPELL_REFLECTION, target, cast['t'])
            removed = [e for e in aura_events(pull, SPELL_REFLECTION, target, ('removebuff',)) if 0 <= e['t'] - cast['t'] <= 3000]
            hits = damage(pull, GUST, target, cast['t'], cast['t'] + 6000)
            begin = [e for e in casts(pull, GUST, 'begincast') if e['sourceID'] == cast['sourceID'] and 0 <= cast['t'] - e['t'] <= 4000]
            late = [e for e in aura_events(pull, SPELL_REFLECTION, target, ('applybuff',)) if 0 < e['t'] - cast['t'] <= 6000]
            rows.append({'pull': pull['dir'], 'castS': seconds(cast['t']), 'target': label(pull, target),
                         'castTimeS': seconds(cast['t'] - begin[-1]['t']) if begin else None,
                         'reflectUpAtCast': up, 'reflectRemovedAfterS': seconds(removed[0]['t'] - cast['t']) if up and removed else None,
                         'reflectAppliedAfterCastS': seconds(late[0]['t'] - cast['t']) if not up and late else None,
                         'damageRows': len(hits), 'taken': sum(taken(e) for e in hits),
                         'unmitigated': sum(e.get('unmitigatedAmount') or 0 for e in hits),
                         'refs': {'cast': cast['ref'], 'reflectRemoved': removed[0]['ref'] if up and removed else None,
                                  'hits': [e['ref'] for e in hits]}})
    groups = defaultdict(list)
    for row in rows:
        groups['reflect up' if row['reflectUpAtCast'] else 'no reflect'].append(row)
    summary = {k: {'casts': len(v), 'withDamage': sum(r['damageRows'] > 0 for r in v),
                   'takenQuartiles': quartiles([r['taken'] for r in v if r['damageRows']]),
                   'takenRange': [min((r['taken'] for r in v), default=None), max((r['taken'] for r in v), default=None)],
                   'reflectRemovedAfterS': sorted(r['reflectRemovedAfterS'] for r in v if r['reflectRemovedAfterS'] is not None),
                   'reflectAppliedAfterCast': [{'pull': r['pull'], 'castS': r['castS'], 'afterS': r['reflectAppliedAfterCastS'], 'taken': r['taken']}
                                               for r in v if r['reflectAppliedAfterCastS'] is not None]}
               for k, v in groups.items()}
    cast_times = [r['castTimeS'] for r in rows if r['castTimeS'] is not None]
    summary['castTimeSRange'] = [min(cast_times), max(cast_times)]
    summary['pullsWithWarrior'] = len({r['pull'] for r in rows})
    return {'summary': summary, 'rows': rows}


def probe_barrel_through():
    """Council Barrel Through: per cast, phase, group damage, defensives on the hit rows, and an immune soaker if any."""
    rows = []
    for pull in pulls(2140):
        p3 = p3_start(pull)
        for cast in casts(pull, BARREL_THROUGH):
            hits = damage(pull, {BARREL_THROUGH, BARREL_SPLIT}, t0=cast['t'], t1=cast['t'] + 4000)
            defensives = sorted({DEFENSIVES[a] for e in hits for a in active_buffs(e) if a in DEFENSIVES})
            immune = [e for e in hits if e['abilityGameID'] == BARREL_THROUGH and e.get('hitType') == 10]
            soaker = immune[0]['targetID'] if immune else None
            aura = None
            if soaker is not None:
                active = active_buffs(immune[0]) & set(IMMUNITY_AURAS)
                applied = [e for ab in active for e in aura_events(pull, ab, soaker, ('applybuff',)) if 0 <= immune[0]['t'] - e['t'] <= 12000]
                aura = {'auras': [IMMUNITY_AURAS[a] for a in sorted(active)],
                        'appliedBeforeHitS': seconds(immune[0]['t'] - applied[-1]['t']) if applied else None,
                        'appliedBy': label(pull, applied[-1]['sourceID']) if applied else None,
                        'ref': applied[-1]['ref'] if applied else None}
            rows.append({'pull': pull['dir'], 'castS': seconds(cast['t']),
                         'phase': 'P3' if p3 is not None and cast['t'] >= p3 else 'P2',
                         'castTarget': label(pull, cast.get('targetID')),
                         'immuneSoakerIsCastTarget': soaker == cast.get('targetID') if soaker is not None else None,
                         'hitRows': len(hits), 'groupTaken': sum(taken(e) for e in hits),
                         'groupUnmitigated': sum(e.get('unmitigatedAmount') or 0 for e in hits),
                         'defensivesOnHitRows': defensives,
                         'immuneSoaker': label(pull, soaker) if soaker is not None else None, 'immunity': aura,
                         'refs': {'cast': cast['ref'], 'hits': [e['ref'] for e in hits]}})
    kinds = Counter((r['phase'], 'immune' if r['immuneSoaker'] else 'hard') for r in rows)
    hard = [r for r in rows if not r['immuneSoaker']]
    summary = {'casts': {f'{a}/{b}': n for (a, b), n in sorted(kinds.items())},
               'hardSoakTakenRange': [min(r['groupTaken'] for r in hard), max(r['groupTaken'] for r in hard)],
               'hardSoakUnmitigated': dict(Counter(r['groupUnmitigated'] for r in hard)),
               'immunityAppliedBeforeHitS': sorted(r['immunity']['appliedBeforeHitS'] for r in rows if r['immunity']),
               'immunityAuras': dict(Counter(a for r in rows if r['immunity'] for a in r['immunity']['auras'])),
               'defensivesSeenOnHardSoaks': dict(Counter(d for r in hard for d in r['defensivesOnHitRows']).most_common()),
               'defensivesSeenOnP2Soaks': dict(Counter(d for r in hard if r['phase'] == 'P2' for d in r['defensivesOnHitRows']).most_common()),
               'immuneSoakerIsCastTarget': f"{sum(bool(r['immuneSoakerIsCastTarget']) for r in rows if r['immuneSoaker'])}/{sum(bool(r['immuneSoaker']) for r in rows)}"}
    by_pull = defaultdict(list)
    for row in rows:
        by_pull[row['pull']].append(row)
    gaps = defaultdict(list)
    for pull_rows in by_pull.values():
        for phase in ('P2', 'P3'):
            times = [r['castS'] for r in pull_rows if r['phase'] == phase]
            gaps[phase] += [round(b - a, 2) for a, b in zip(times, times[1:])]
    summary['castIntervalSRange'] = {phase: [min(v), max(v)] for phase, v in gaps.items() if v}
    summary['p3'] = {pull.split('-')[0]: {'lengthS': seconds(p['duration'] - p3_start(p)),
                                          'sequence': [r['immunity']['auras'][0] if r['immunity'] else '分摊'
                                                       for r in by_pull[pull] if r['phase'] == 'P3']}
                     for pull, p in ((q['dir'], q) for q in pulls(2140))}
    return {'summary': summary, 'rows': rows}


def p3_start(pull):
    """Council phase 3 start: the boss timeline's phase 3, else Zanazal's first Arc Lightning."""
    phases = phase_starts(pull)
    if phases and len(phases) >= 3:
        return round(phases[2]*1000)
    starts = [e['t'] for e in pull['streams']['casts-enemies']
              if pull['actors'].get(e['sourceID'], {}).get('gameID') == ZANAZAL and e['abilityGameID'] == ARC_LIGHTNING]
    return min(starts) if starts else None


def probe_arc_lightning():
    """Council P3 Arc Lightning: jumps per cast, unmitigated damage per jump, warrior reflect, deaths."""
    rows = []
    for pull in pulls(2140):
        warriors = [a for a, m in pull['party'].items() if m['cls'] == 'Warrior']
        p3 = p3_start(pull)
        for index, cast in enumerate(casts(pull, ARC_LIGHTNING), 1):
            hits = sorted(damage(pull, ARC_LIGHTNING, t0=cast['t'], t1=cast['t'] + 3000), key=lambda e: e['t'])
            consumed = [e for w in warriors for e in aura_events(pull, SPELL_REFLECTION, w, ('removebuff',))
                        if -200 <= e['t'] - cast['t'] <= 1500]
            rows.append({'pull': pull['dir'], 'index': index, 'castS': seconds(cast['t']),
                         'sinceP3StartS': seconds(cast['t'] - p3) if p3 is not None else None,
                         'jumps': [{'target': spec_of(pull, e['targetID']), 'tank': is_tank(pull, e['targetID']),
                                    'unmitigated': e.get('unmitigatedAmount'), 'amount': e.get('amount'),
                                    'maxHitPoints': e.get('maxHitPoints'), 'overkill': e.get('overkill'), 'ref': e['ref']} for e in hits],
                         'warriorReflected': bool(consumed), 'reflectRef': consumed[0]['ref'] if consumed else None,
                         'castRef': cast['ref']})
    first = [r for r in rows if r['index'] == 1]
    unmit = [j['unmitigated'] for r in rows for j in r['jumps'] if j['unmitigated']]
    intervals = [b['castS'] - a['castS'] for a, b in zip(rows, rows[1:]) if a['pull'] == b['pull']]
    summary = {'casts': len(rows), 'castIntervalSQuartiles': quartiles(intervals),
               'jumpsPerCastByWarriorReflect': {f'{n} jumps/reflected={w}': c for (n, w), c in
                                                sorted(Counter((len(r['jumps']), r['warriorReflected']) for r in rows).items())},
               'reflectedCastsPerPull': {p: f"{sum(r['warriorReflected'] for r in rows if r['pull'] == p)}/{sum(r['pull'] == p for r in rows)}"
                                         for p in dict.fromkeys(r['pull'] for r in rows)},
               'unmitigatedPerJumpRange': [min(unmit), max(unmit)], 'unmitigatedPerJumpQuartiles': quartiles(unmit),
               'tankIsLastJump': sum(1 for r in rows if r['jumps'] and r['jumps'][-1]['tank']),
               'jumpOrder': dict(Counter(' > '.join('tank' if j['tank'] else 'non-tank' for j in r['jumps']) for r in rows)),
               'firstCastTimeS': sorted(seconds(casts(p, ARC_LIGHTNING)[0]['t'] - casts(p, ARC_LIGHTNING, 'begincast')[0]['t'])
                                        for p in pulls(2140)),
               'firstCastWarriorReflected': {r['pull']: r['warriorReflected'] for r in first},
               'killingBlows': [j | {'pull': r['pull'], 'castS': r['castS']} for r in rows for j in r['jumps'] if j['overkill']]}
    return {'summary': summary, 'rows': rows}


def probe_stoneform():
    """Adderis and Aspix: Serrated Charge bleed ticks with and without a self Stoneform."""
    rows = []
    for pull in pulls(2124):
        hits = damage(pull, SERRATED_CHARGE)
        for start in [e for e in hits if not e.get('tick')]:
            target = start['targetID']
            ticks = [e for e in hits if e['targetID'] == target and e.get('tick') and 0 < e['t'] - start['t'] <= 7000]
            stoneform = [e for e in aura_events(pull, STONEFORM_AURA, target, ('applybuff',)) if -200 <= e['t'] - start['t'] <= 6000]
            rows.append({'pull': pull['dir'], 'hitS': seconds(start['t']), 'source': label(pull, start['sourceID']),
                         'target': label(pull, target), 'bleedTicks': len(ticks),
                         'stoneformAfterS': seconds(stoneform[0]['t'] - start['t']) if stoneform else None,
                         'stoneformSource': label(pull, stoneform[0]['sourceID']) if stoneform else None,
                         'refs': {'hit': start['ref'], 'ticks': [e['ref'] for e in ticks],
                                  'stoneform': stoneform[0]['ref'] if stoneform else None}})
    # Gust DoT already on the player when Stoneform appears: does it keep ticking?
    gust = []
    for pull in pulls(2124):
        for applied in [e for e in pull['streams']['buffs'] if e['abilityGameID'] == STONEFORM_AURA and e['type'] == 'applybuff']:
            target = applied['targetID']
            opened = [e for e in damage(pull, GUST, target, applied['t'] - 6000, applied['t']) if not e.get('tick')]
            if not opened:
                continue
            later = [e for e in damage(pull, GUST, target, applied['t'], opened[-1]['t'] + 6000) if e.get('tick')]
            gust.append({'pull': pull['dir'], 'stoneformS': seconds(applied['t']), 'target': label(pull, target),
                         'gustHitS': seconds(opened[-1]['t']), 'gustTicksAfterStoneform': len(later),
                         'ticksShowingStoneformActive': sum(STONEFORM_AURA in active_buffs(e) for e in later),
                         'refs': {'stoneform': applied['ref'], 'gustHit': opened[-1]['ref'], 'ticks': [e['ref'] for e in later]}})
    summary = Counter(('stoneform' if r['stoneformAfterS'] is not None else 'none', r['bleedTicks']) for r in rows)
    return {'summary': {'serratedCharge': {f'{a}/ticks={b}': n for (a, b), n in sorted(summary.items())},
                        'stoneformAfterHitS': sorted(r['stoneformAfterS'] for r in rows if r['stoneformAfterS'] is not None),
                        'gustAfterStoneform': [{k: r[k] for k in ('pull', 'stoneformS', 'gustTicksAfterStoneform', 'ticksShowingStoneformActive')}
                                               for r in gust]},
            'rows': rows, 'gustAfterStoneform': gust}


def probe_interrupts():
    """Enemy casts that started but never completed, and the party kick or stop that met them."""
    rows, rotations = [], []
    stoppers = {**KICKS, **STOPS}
    for encounter in BOSS_CACHES:
        stats = defaultdict(Counter)
        by = defaultdict(Counter)
        for pull in pulls(encounter):
            open_casts = {}
            sequence = []
            for event in sorted(pull['streams']['casts-enemies'], key=lambda e: e['t']):
                key = (event['sourceID'], event.get('sourceInstance'), event['abilityGameID'])
                if event['type'] == 'begincast':
                    if key in open_casts:
                        stats[event['abilityGameID']]['stopped'] += 1
                        sequence.append(resolve_stop(pull, open_casts.pop(key), event['t'], stoppers, by))
                    open_casts[key] = event
                    stats[event['abilityGameID']]['started'] += 1
                elif event['type'] == 'cast' and key in open_casts:
                    begin = open_casts.pop(key)
                    stats[event['abilityGameID']]['completed'] += 1
                    sequence.append({'ability': event['abilityGameID'], 'beginS': seconds(begin['t']), 'stop': None,
                                     'completed': True, 'ref': begin['ref']})
            for begin in open_casts.values():
                stats[begin['abilityGameID']]['stopped'] += 1
                sequence.append(resolve_stop(pull, begin, begin['t'] + 5000, stoppers, by))
            if encounter == 2609:
                shards = [s for s in sorted(sequence, key=lambda s: s['beginS']) if s['ability'] == FRIGID_SHARD]
                for shard in shards:
                    if shard['completed']:
                        begin_ms = round(shard['beginS']*1000)
                        hits = damage(pull, FRIGID_SHARD, t0=begin_ms, t1=begin_ms + 6000)
                        shard['hits'] = [{'target': spec_of(pull, e['targetID']), 'unmitigated': e.get('unmitigatedAmount'),
                                          'taken': taken(e), 'maxHitPoints': e.get('maxHitPoints'), 'ref': e['ref']} for e in hits]
                rotations.append({'pull': pull['dir'], 'frigidShard': shards})
        names = pulls(encounter)[0]['names']
        for ability, counts in stats.items():
            if counts['stopped']:
                rows.append({'encounter': encounter, 'ability': names.get(ability, ability), 'abilityId': ability,
                             'started': counts['started'], 'completed': counts['completed'], 'notCompleted': counts['stopped'],
                             'metBy': dict(by[ability].most_common())})
    rows.sort(key=lambda r: (r['encounter'], -r['started']))
    shards = [s for r in rotations for s in r['frigidShard']]
    kicks = [s['stop']['afterBeginS'] for s in shards if s['stop']]
    begin_gaps = [round(b['beginS'] - a['beginS'], 2) for r in rotations for a, b in zip(r['frigidShard'], r['frigidShard'][1:])]
    frigid = {'casts': len(shards), 'notCompleted': sum(not s['completed'] for s in shards),
              'beginIntervalSQuartiles': quartiles(begin_gaps),
              'stopFound': len(kicks), 'stopAfterBeginSRange': [min(kicks), max(kicks)], 'stopAfterBeginSQuartiles': quartiles(kicks),
              'stopsBySpecPerPull': {r['pull']: dict(Counter(s['stop']['by'] for s in r['frigidShard'] if s['stop']).most_common())
                                     for r in rotations},
              'completedHits': [h for s in shards if s['completed'] for h in s.get('hits', [])]}
    return {'summary': {'notCompletedOfStarted': {f"{r['encounter']} {r['ability']}": f"{r['notCompleted']}/{r['started']}"
                                                  for r in rows if r['started'] >= 10},
                        'frigidShard': frigid},
            'rows': rows, 'frigidShardRotations': rotations}


def resolve_stop(pull, begin, until, stoppers, tally):
    met = [e for e in pull['streams']['casts-friendlies'] if e['type'] == 'cast' and e['abilityGameID'] in stoppers
           and begin['t'] <= e['t'] <= until and e.get('targetID') == begin['sourceID']]
    stop = None
    if met:
        stop = {'by': spec_of(pull, met[0]['sourceID']), 'spell': stoppers[met[0]['abilityGameID']],
                'afterBeginS': seconds(met[0]['t'] - begin['t']), 'ref': met[0]['ref']}
        tally[begin['abilityGameID']][stop['spell']] += 1
    return {'ability': begin['abilityGameID'], 'beginS': seconds(begin['t']), 'stop': stop, 'completed': False, 'ref': begin['ref']}


def press_bucket(lead_ms):
    """Press time relative to the Serpentine Gust cast completing (the first hit lands then)."""
    return '<=-1.0s' if lead_ms <= -1000 else '-1.0..0s' if lead_ms <= 0 else '0..+0.3s' if lead_ms <= 300 else '>+0.3s'


def probe_serpent_gust():
    """Golden Serpent Serpentine Gust: hit timing, aura coverage by press time, and the most dangerous wave."""
    timing, hits_per_player = defaultdict(list), Counter()
    coverage, covered_counts = defaultdict(lambda: defaultdict(Counter)), defaultdict(Counter)
    ratio, waves, cases, cross_check = defaultdict(list), defaultdict(list), [], Counter()
    for pull in pulls(2139):
        for number, cast in enumerate(casts(pull, SERPENTINE_GUST), 1):
            full = pull['duration'] - cast['t'] >= 6000
            for actor in pull['party']:
                hits = sorted(damage(pull, SERPENTINE_GUST_TICK, actor, cast['t'] - 300, cast['t'] + 6500), key=lambda e: e['t'])
                if not full:
                    continue
                hits_per_player[len(hits)] += 1
                for i, e in enumerate(hits):
                    timing[i + 1].append(e['t'] - cast['t'])
                if pull['party'][actor]['cls'] == 'Warrior':
                    for e in hits:
                        auras = active_buffs(e)
                        key = '法术反射' if SPELL_REFLECTION in auras else 'none' if not auras & set(GUST_AURAS) else 'other'
                        if e.get('unmitigatedAmount'):
                            ratio[key].append(taken(e)/e['unmitigatedAmount'])
                for ability, name in GUST_AURAS.items():
                    for applied in aura_events(pull, ability, actor, ('applybuff',)):
                        lead = applied['t'] - cast['t']
                        if not -6000 <= lead <= 3000:
                            continue
                        # Coverage comes from the aura list WCL records on each damage row.
                        inside = [e for e in hits if ability in active_buffs(e) and e['t'] >= applied['t'] - 50]
                        removed = [e for e in aura_events(pull, ability, actor, ('removebuff',)) if e['t'] >= applied['t']]
                        end = removed[0]['t'] if removed else float('inf')
                        cross_check[len(inside) == sum(applied['t'] <= e['t'] <= end for e in hits)] += 1
                        coverage[name][press_bucket(lead)][f'{len(inside)}/{len(hits)}'] += 1
                        covered_counts[name][len(inside)] += 1
                        cases.append({'pull': pull['dir'], 'wave': number, 'aura': name, 'player': label(pull, actor),
                                      'pressS': seconds(lead), 'hitsCovered': f'{len(inside)}/{len(hits)}',
                                      'auraRef': applied['ref'], 'hitRefs': [e['ref'] for e in hits]})
            if full:
                window = [e for e in pull['streams']['damage-taken'] if e['targetID'] in pull['party'] and not is_tank(pull, e['targetID'])
                          and cast['t'] - 4000 <= e['t'] <= cast['t'] + 5500 and e.get('maxHitPoints')]
                if window:
                    low = min(window, key=lambda e: e['hitPoints']/e['maxHitPoints'])
                    waves[number].append({'pull': pull['dir'], 'minHpPct': round(100*low['hitPoints']/low['maxHitPoints']),
                                          'ref': low['ref']})
    summary = {
        'hitOffsetMsMedian': {i: median(v) for i, v in sorted(timing.items())},
        'hitsPerPlayerPerWave': dict(sorted(hits_per_player.items())),
        'auraCoverageByPressTime': {name: {b: dict(c) for b, c in sorted(buckets.items())} for name, buckets in coverage.items()},
        'hitsInsideAura': {name: dict(sorted(c.items())) for name, c in covered_counts.items()},
        'auraFieldAgreesWithApplyRemove': f'{cross_check[True]}/{sum(cross_check.values())}',
        'warriorTakenOverUnmitigatedMedian': {k: {'hits': len(v), 'median': round(median(v), 3)} for k, v in ratio.items()},
        'waves': {n: {'pulls': len(v), 'medianMinHpPct': median(r['minHpPct'] for r in v),
                      'pullsBelow35Pct': sum(r['minHpPct'] < 35 for r in v)} for n, v in sorted(waves.items())},
    }
    return {'summary': summary, 'auraCases': cases, 'waveLows': waves}


def probe_serpent_adds():
    """Golden Serpent: crowd control pressed within 15 s after each Lucre's Call."""
    rows, totals, intervals = [], Counter(), []
    for pull in pulls(2139):
        calls = casts(pull, LUCRES_CALL)
        intervals += [b['t'] - a['t'] for a, b in zip(calls, calls[1:])]
        for cast in party_casts(pull, ADD_CONTROL):
            totals[ADD_CONTROL[cast['abilityGameID']]] += 1
            after = [(i, c) for i, c in enumerate(calls, 1) if 0 <= cast['t'] - c['t'] <= 15000]
            if not after:
                continue
            index, call = after[-1]
            rows.append({'pull': pull['dir'], 'spell': ADD_CONTROL[cast['abilityGameID']], 'by': spec_of(pull, owner(pull, cast['sourceID'])),
                         'lucresCall': index, 'afterCallS': seconds(cast['t'] - call['t']),
                         'target': label(pull, cast.get('targetID')), 'ref': cast['ref'], 'callRef': call['ref']})
    first_calls = [seconds(casts(p, LUCRES_CALL)[0]['t']) for p in pulls(2139)]
    summary = {'lucresCall': {'firstCallS': [min(first_calls), max(first_calls)],
                              'intervalS': [seconds(min(intervals)), seconds(max(intervals))]}}
    for spell, total in totals.most_common():
        picked = [r for r in rows if r['spell'] == spell]
        summary[spell] = {'within15sOfCall': f'{len(picked)}/{total}', 'byLucresCall': dict(sorted(Counter(r['lucresCall'] for r in picked).items())),
                          'afterCallSQuartiles': quartiles([r['afterCallS'] for r in picked]),
                          'by': dict(Counter(r['by'] for r in picked).most_common())}
    return {'summary': summary, 'rows': rows}


def probe_galvazzt():
    """Galvazzt: Galvanized (beam interception) waves, soakers and roles."""
    rows = []
    for pull in pulls(2126):
        for run in episodes(damage(pull, GALVANIZED), 6000):
            by = defaultdict(list)
            for event in run:
                by[event['targetID']].append(event)
            soakers = [{'player': label(pull, a), 'role': 'tank' if is_tank(pull, a) else
                        'healer' if pull['party'].get(a, {}).get('spec') in HEALER_SPECS else 'dps',
                        'soakS': seconds(evs[-1]['t'] - evs[0]['t'] + 500), 'firstRef': evs[0]['ref']} for a, evs in by.items()]
            rows.append({'pull': pull['dir'], 'startS': seconds(run[0]['t']), 'endS': seconds(run[-1]['t']),
                         'spires': len({(e['sourceID'], e.get('sourceInstance')) for e in run}), 'soakers': soakers})
    roles = Counter(s['role'] for r in rows for s in r['soakers'] if s['soakS'] >= 4)
    healer_any = sum(any(s['role'] == 'healer' for s in r['soakers']) for r in rows)
    healer_long = sum(any(s['role'] == 'healer' and s['soakS'] >= 4 for s in r['soakers']) for r in rows)
    gaps = [b['startS'] - a['startS'] for a, b in zip(rows, rows[1:]) if a['pull'] == b['pull']]
    discharge = sum(len(casts(p, CONSUME_CHARGE)) + len(damage(p, CONSUME_CHARGE)) for p in pulls(2126))
    summary = {'waves': len(rows), 'spiresPerWave': dict(Counter(r['spires'] for r in rows)),
               'waveGapSQuartiles': quartiles(gaps), 'waveLengthSQuartiles': quartiles([r['endS'] - r['startS'] for r in rows]),
               'soakersHolding4sPlus': dict(roles), 'wavesWithHealerSoaking': healer_any,
               'wavesWithHealerSoaking4sPlus': healer_long, 'consumeChargeCastsOrHits': discharge}
    return {'summary': summary, 'rows': rows}


def probe_avatar_heal():
    """Avatar of Sethraliss: healing done to the Avatar by player spec and spell."""
    rows = []
    for pull in pulls(2127):
        avatar = {a for a, actor in pull['actors'].items() if actor.get('gameID') == AVATAR_NPC}
        by, spells, refs = Counter(), defaultdict(Counter), defaultdict(list)
        for event in pull['streams']['healing']:
            if event['type'] == 'heal' and event['targetID'] in avatar:
                source = owner(pull, event['sourceID'])
                who = spec_of(pull, source) or label(pull, source)
                by[who] += event.get('amount', 0)
                name = pull['names'].get(event['abilityGameID'], event['abilityGameID'])
                spells[who][name] += event.get('amount', 0)
                if len(refs[(who, name)]) < 2:
                    refs[(who, name)].append(event['ref'])
        total = sum(by.values())
        rows.append({'pull': pull['dir'], 'total': total,
                     'bySpec': [{'spec': who, 'healing': amount, 'share': round(amount/total, 3),
                                 'topSpells': [{'spell': s, 'healing': a, 'refs': refs[(who, s)]} for s, a in spells[who].most_common(4)]}
                                for who, amount in by.most_common()]})
    return {'summary': {r['pull']: {s['spec']: s['share'] for s in r['bySpec']} for r in rows}, 'rows': rows}


def probe_deaths():
    """Killing blows on party members (overkill rows) and battle resurrections, all 11 bosses."""
    rows = []
    for encounter in BOSS_CACHES:
        for pull in pulls(encounter):
            res = party_casts(pull, BATTLE_RES)
            for event in pull['streams']['damage-taken']:
                if event['targetID'] in pull['party'] and event.get('overkill'):
                    back = [e for e in res if e.get('targetID') == event['targetID'] and e['t'] >= event['t']]
                    rows.append({'encounter': encounter, 'pull': pull['dir'], 'deathS': seconds(event['t']),
                                 'player': label(pull, event['targetID']),
                                 'ability': pull['names'].get(event['abilityGameID'], event['abilityGameID']),
                                 'amount': event.get('amount'), 'unmitigated': event.get('unmitigatedAmount'),
                                 'overkill': event['overkill'], 'maxHitPoints': event.get('maxHitPoints'),
                                 'activeBuffs': sorted(pull['names'].get(b, b) for b in active_buffs(event)),
                                 'battleRes': {'by': label(pull, back[0]['sourceID']), 'spell': BATTLE_RES[back[0]['abilityGameID']],
                                               'afterDeathS': seconds(back[0]['t'] - event['t']), 'ref': back[0]['ref']} if back else None,
                                 'ref': event['ref']})
    return {'summary': {'deaths': len(rows), 'pulls': sum(len(pulls(e)) for e in BOSS_CACHES),
                        'byAbility': dict(Counter(r['ability'] for r in rows))}, 'rows': rows}


PROBES = {
    'lust': probe_lust, 'drain-fluids': probe_drain_fluids, 'taunt-reflect': probe_taunt_reflect,
    'gust-reflect': probe_gust_reflect, 'barrel-through': probe_barrel_through, 'arc-lightning': probe_arc_lightning,
    'stoneform': probe_stoneform, 'interrupts': probe_interrupts, 'serpent-gust': probe_serpent_gust,
    'serpent-adds': probe_serpent_adds, 'galvazzt': probe_galvazzt, 'avatar-heal': probe_avatar_heal,
    'deaths': probe_deaths,
}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('probe', nargs='?', choices=[*PROBES, 'all'], help='probe to run')
    parser.add_argument('--out', type=Path, help='write <probe>.json files into this directory')
    parser.add_argument('--list', action='store_true', help='list probes and exit')
    args = parser.parse_args(argv)
    if args.list or not args.probe:
        for name, func in PROBES.items():
            print(f'{name:<16} {func.__doc__.strip().splitlines()[0]}')
        return 0
    names = list(PROBES) if args.probe == 'all' else [args.probe]
    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
    for name in names:
        result = PROBES[name]()
        print(f'## {name}')
        print(json.dumps(result['summary'], ensure_ascii=False, indent=1, default=str))
        if args.out:
            paths.write_json(args.out/f'{name}.json', result)
            print(f'wrote {args.out/f"{name}.json"}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
