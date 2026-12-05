"""Build party casting timelines and an offline, evidence-linked modeling report."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import json
from tempfile import TemporaryDirectory

from . import boss_cycles, boss_discovery, paths
from .defensive_strategy import Catalog
from .party_pilot_data import CACHE, read_pull
from . import party_timeline_model as model

CONFIG = paths.KNOWLEDGE/'party-timeline-pilot.json'
FOCUS = ('Warrior:Arms', 'Paladin:Holy')
RESPONSES = {'personal_defensive', 'external', 'healer_cd', 'utility'}


def match_roster(pull, entry, catalog):
    remaining = list(entry['team'])
    by_actor = {}
    for actor_id, actor in pull.party.items():
        matches = [player for player in remaining if player['class'] == actor['subType']
                   and player['name'].casefold() == actor['name'].casefold()]
        if len(matches) > 1:
            matches = [player for player in matches if player['spec'] == actor['spec']]
        if len(matches) != 1:
            raise ValueError(f"Could not match ranked player to WCL actor {actor_id} in {entry['code']}")
        player = matches[0]
        remaining.remove(player)
        role = catalog.role_of(actor['subType'], actor['spec'])
        if role is None and player['spec'] == actor['spec']:
            role = player['role'].lower()
        if role not in {'tank', 'dps', 'healer'} or player['role'].lower() != role:
            raise ValueError(f"Party role mismatch for actor {actor_id} in {entry['code']}")
        by_actor[actor_id] = {'actorId': actor_id, 'playerId': player['id'], 'name': actor['name'],
                              'classSpec': f"{actor['subType']}:{actor['spec']}",
                              'role': role, 'rankingSpec': player['spec'], 'specMismatch': player['spec'] != actor['spec']}
    if remaining or Counter(row['role'] for row in by_actor.values()) != {'dps': 3, 'healer': 1, 'tank': 1}:
        raise ValueError(f"Expected a verified five-player roster in {entry['code']}")
    return by_actor


def highlight_book(config, catalog, class_spec):
    cls, spec = class_spec.split(':')
    book = {}
    for skill in sorted(catalog.applicable(cls, spec), key=lambda skill: (not skill.specs, not skill.classes, skill.key)):
        if skill.passive:
            continue
        for spell_id in skill.cast_ids:
            book.setdefault(spell_id, (skill.key, skill.category, skill.name_zh))
    for spell_id, (key, category) in config['extraHighlights'].get(class_spec, {}).items():
        book[int(spell_id)] = (key, category, None)
    return book


def timeline_ref(raw_dir, ref):
    if ref is None:
        return None
    prefix = raw_dir.rsplit('/', 1)[-1] + '/'
    if not ref.startswith(prefix):
        raise ValueError(f'Unrecognized evidence prefix: {ref}')
    return f'{raw_dir}/{ref.removeprefix(prefix)}'


def boss_axis(timeline, encounter, response_names, party):
    raw_dir = timeline['rawDir']
    phases = [{**phase, 'activationRef': timeline_ref(raw_dir, phase['activationRef'])}
              for phase in timeline['phases']]
    counts = Counter()
    events = []
    for cast in timeline['occurrences']:
        key = cast['canonicalKey']
        if key not in encounter['abilities'] or (cast['sourceClass'] != 'boss' and key not in response_names):
            continue
        phase = phases[cast['phaseIndex'] - 1].get('phaseKey')
        prefix = f'{phase}/{key}' if phase else key
        counts[prefix] += 1
        effect = next((event for event in cast['events'] if event['type'] == 'damage'
                       and event.get('targetID') in party and event['offsetMs'] >= cast['offsetMs']), None)
        basis, offset, ref = 'cast_start', cast['offsetMs'], cast['ref']
        if effect is not None and cast['status'] != 'interrupted':
            basis, offset, ref = 'first_party_damage', effect['offsetMs'], effect['ref']
        elif cast['status'] in {'completed', 'cast_only', 'event_only'} and cast['endOffsetMs'] is not None:
            basis, offset = 'cast_end', cast['endOffsetMs']
            ref = next((row['ref'] for row in cast['events'] if row['offsetMs'] == offset
                        and row['type'] == 'cast' and row['spellId'] == cast['anchorSpellId']), ref)
        response_anchor = key in response_names and basis != 'cast_start'
        name = encounter['abilities'][key].get('nameZh') or cast['canonicalName']
        events.append({'id': f'{prefix}#{counts[prefix]}:{basis}', 'key': key, 'name': name,
                       'startMs': cast['offsetMs'], 'offsetMs': offset, 'basis': basis,
                       'status': cast['status'], 'phaseIndex': cast['phaseIndex'],
                       'isResponseAnchor': response_anchor, 'ref': timeline_ref(raw_dir, ref),
                       'castRef': timeline_ref(raw_dir, cast['ref'])})
    return sorted(events, key=lambda row: (row['offsetMs'], row['id'])), phases


def nearest_anchor(offset, anchors):
    candidates = sorted((abs(offset - anchor['offsetMs']), anchor['id'], anchor)
                        for anchor in anchors
                        if -model.RESPONSE_BEFORE_MS <= offset - anchor['offsetMs'] <= model.RESPONSE_AFTER_MS)
    if len(candidates) > 1 and candidates[1][0] - candidates[0][0] <= 500:
        return None, True
    return (candidates[0][2] if candidates else None), False


def player_axis(casts, pull, raw_dir, highlights, model_keys, anchors):
    raw, featured = [], []
    last_seen = {}
    for cast in casts:
        offset = pull.offset(cast['timestamp'])
        spell_id = cast['abilityGameID']
        label = pull.names.get(spell_id, str(spell_id))
        ref = f"{raw_dir}/{cast['ref']}"
        raw.append({'offsetMs': offset, 'spellId': spell_id, 'name': label, 'targetId': cast.get('targetID'), 'ref': ref})
        if spell_id not in highlights:
            continue
        key, category, name_zh = highlights[spell_id]
        anchor, ambiguous = nearest_anchor(offset, anchors) if category in RESPONSES else (None, False)
        previous = last_seen.get(key)
        event = {**raw[-1], 'name': name_zh or label, 'skillKey': key, 'category': category,
                 'modeled': key in model_keys, 'anchor': anchor['id'] if anchor else None,
                 'anchorOffsetMs': anchor['offsetMs'] if anchor else None,
                 'anchorDeltaMs': offset - anchor['offsetMs'] if anchor else None,
                 'alignmentAmbiguous': ambiguous, 'previousSameSkillDeltaMs': offset - previous if previous is not None else None}
        featured.append(event)
        last_seen[key] = offset
    return raw, featured


def analyze_fight(entry, encounter_id, encounter, config, catalog):
    record = entry['bosses'][str(encounter_id)]
    directory = paths.resolve(record['rawDir'])
    pull = read_pull(directory, entry['code'], entry['fight'], encounter_id, record['pullId'])
    if not pull.pull['kill'] or pull.fight['keystoneLevel'] != entry['level']:
        raise ValueError(f'Expected a Boss kill at recorded key level: {directory}')
    players = match_roster(pull, entry, catalog)
    sample = boss_discovery.discover_pull(pull, directory, encounter)
    timeline = boss_cycles.reconstruct(sample, encounter)
    raw_dir = timeline['rawDir']
    boss_events, phases = boss_axis(timeline, encounter, config['responseMechanics'].get(str(encounter_id), []), pull.party)
    anchors = [event for event in boss_events if event['isResponseAnchor']]
    fight_id = f"{entry['code']}-{entry['fight']}-{encounter_id}"
    casts = pull.casts_by_source()
    axes, observations = [], []
    for actor_id, player in players.items():
        if player['role'] == 'tank':
            continue
        spec = player['classSpec']
        model_keys = config['modelSkills'].get(spec, ())
        all_casts, featured = player_axis(casts.get(actor_id, ()), pull, raw_dir,
                                          highlight_book(config, catalog, spec), model_keys, anchors)
        sample_id = f'{fight_id}-{actor_id}'
        axes.append({**player, 'sampleId': sample_id, 'highlights': featured, 'casts': all_casts})
        if model_keys:
            observations.append((spec, {'id': sample_id, 'playerId': player['playerId'],
                                 'roster': frozenset(x['playerId'] for x in players.values()), 'level': entry['level'],
                                 'observed': bool(all_casts), 'firstCastMs': all_casts[0]['offsetMs'] if all_casts else None,
                                 'durationMs': pull.duration, 'anchors': anchors,
                                 'actions': [ev for ev in featured if ev['modeled']]}))
    fight = {'id': fight_id, 'reportCode': entry['code'], 'fightId': entry['fight'], 'pullId': record['pullId'],
             'epochMs': entry['epochMs'], 'keystoneLevel': entry['level'], 'durationMs': pull.duration,
             'bossStartTime': pull.start, 'bossEndTime': pull.end, 'bossEvents': boss_events, 'phases': phases,
             'gameVersion': pull.master.get('gameVersion'), 'logVersion': pull.master.get('logVersion'),
             'rawDir': raw_dir, 'rankingRef': entry['rankingRef'],
             'players': sorted(axes, key=lambda row: (row['role'], row['classSpec'], row['actorId']))}
    return fight, observations


def analyze(cohort, config, book, catalog):
    if cohort['schemaVersion'] != 1 or config['schemaVersion'] != 1:
        raise ValueError('Unsupported pilot schema')
    runs = sorted(cohort['runs'], key=lambda row: (row['code'], row['fight']))
    if not runs or len({(run['code'], run['fight']) for run in runs}) != len(runs):
        raise ValueError('Cohort must contain unique recorded runs')
    has_offense = {}
    for spec, keys in config['modelSkills'].items():
        available = {key: category for key, category, _ in highlight_book(config, catalog, spec).values()}
        has_offense[spec] = any(available.get(key) == 'offensive' for key in keys)
        if missing := set(keys) - available.keys():
            raise ValueError(f'Modeled skill without an active cast for {spec}: {sorted(missing)}')
    encounters, all_profiles = [], []
    for encounter_id in cohort['encounters']:
        encounter = book['encounters'][str(encounter_id)]
        fights, observation_groups, coverage = [], defaultdict(list), Counter()
        for entry in runs:
            fight, observations = analyze_fight(entry, encounter_id, encounter, config, catalog)
            fights.append(fight)
            coverage.update(player['classSpec'] for player in fight['players'])
            for spec, observation in observations:
                observation_groups[spec].append(observation)
        name = encounter.get('nameZh') or encounter['name']
        encounters.append({'encounterId': encounter_id, 'name': name, 'fights': fights})
        all_profiles.append({'encounterId': encounter_id, 'name': name,
                             'specCoverage': dict(sorted(coverage.items())),
                             'profiles': [{'classSpec': spec, 'skillKeys': config['modelSkills'][spec],
                                           'cohorts': model.build_profiles(rows, has_offense=has_offense[spec])}
                                          for spec, rows in sorted(observation_groups.items())]})
    levels = Counter(entry['level'] for entry in runs)
    return {'schemaVersion': 1, 'season': book.get('season'), 'runCount': len(runs),
            'runsByKeyLevel': dict(sorted(levels.items())),
            'dateRangeUtc': [utc_day(stamp) for stamp in (min(row['epochMs'] for row in runs),
                                                         max(row['epochMs'] for row in runs))],
            'distinctRosterCount': len({tuple(sorted(x['id'] for x in r['team'])) for r in runs}),
            'encounters': encounters, 'specProfiles': all_profiles}


def utc_day(timestamp_ms):
    return datetime.fromtimestamp(timestamp_ms/1000, timezone.utc).date().isoformat()


def pct(value):
    return f'{value:.0%}' if value is not None else '—'


def report(result):
    fights = [fight for boss in result['encounters'] for fight in boss['fights']]
    players = [player for fight in fights for player in fight['players']]
    mismatches = sum(player['specMismatch'] for player in players)
    casts = sum(len(player['casts']) for player in players)
    start, end = result['dateRangeUtc']
    levels = '、'.join(f'+{key} {n} 把' for key, n in result['runsByKeyLevel'].items())
    lines = ['# 诸王之眠队伍技能轴试点', '',
             f'WCL 公共排行榜样本覆盖 {start} 至 {end}（UTC），共 {result["runCount"]} 把完整通关，{levels}。',
             f'{len(fights)} 场 Boss 击杀、{len(players)} 个非坦克玩家位置、{casts:,} 条 WCL cast 记录。',
             f'{mismatches} 个玩家位置的排行榜与战斗专精标签不同，按战斗专精分组。',
             '数值描述这批高层通关。玩家进入 Boss 战时的冷却、天赋、死亡后的可施法机会，以及开怪前施法属于未知。',
             '',
             '## 武器战和神圣骑士的开场 45 秒', '',
             '同类交法要求技能顺序和时机相似。每一组的代表来自一场实际战斗。',
             '组外命中指把重叠队伍或重复玩家整组留出以后，仍匹配某个训练中由至少两组共同出现的模式。',
             '逐槽共同出现检验只纳入所有相应窗口都可观察的样本。',
             '',
             '| Boss | 专精 | 可观察 / 依赖组 | 最大模式 | 依赖组等权占比 | 组外命中 | 稳健多数 |',
             '| --- | --- | ---: | ---: | ---: | ---: | --- |']
    for boss in result['specProfiles']:
        for spec in boss['profiles']:
            if spec['classSpec'] not in FOCUS:
                continue
            opening = next((row for row in spec['cohorts'] if row['scope'] == 'opening'), None)
            if opening is None:
                continue
            lead = next(iter(opening['patterns']), None)
            held = opening['heldOutValidation']
            lines.append(f'| {boss["name"]} | {spec["classSpec"]} | {opening["eligibleCount"]}/{opening["groupCount"]} '
                         f'| {lead["memberCount"] if lead else 0}/{opening["eligibleCount"]} '
                         f'| {pct(lead["groupWeightedShare"] if lead else None)} '
                         f'| {held["matched"]}/{held["eligible"]} '
                         f'| {"有" if opening["hasRobustMajorityPattern"] else "样本未证实"} |')
    lines.extend(['', '## 拆开看技能顺序和施法时刻', '',
                  '| Boss | 专精 | 首个爆发技能对齐后最大模式 | 完整顺序相同 | 本组首个爆发技能时间 |',
                  '| --- | --- | ---: | ---: | ---: |'])
    for boss in result['specProfiles']:
        for spec in boss['profiles']:
            relative = next((row for row in spec['cohorts'] if row['scope'] == 'opening_burst_relative'
                             and row['hasRobustMajorityPattern']), None)
            if relative is None:
                continue
            lead = relative['patterns'][0]
            bounds = lead['firstCastOffsetMs']
            lines.append(f'| {boss["name"]} | {spec["classSpec"]} | {lead["memberCount"]}/{relative["eligibleCount"]}'
                         f' | {lead["sameOrderedSequenceInCohort"]}/{relative["eligibleCount"]}'
                         f' | {bounds["min"]/1000:.2f}–{bounds["max"]/1000:.2f} 秒 |')
    lines.extend(['', '## 结果文件', '', '- `index.html` 可切换每场队伍轴、玩家施法及跨场排轴。',
                  '- `fight-timelines.json` 保留完整玩家施法、Boss 机制和原始事件引用。',
                  '- `spec-profiles.json` 保留全部模型分组、代表场次、成员、阈值敏感性和逐槽统计。', ''])
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cohort', default=f'{CACHE}/cohort.json')
    parser.add_argument('--config', default=str(CONFIG))
    parser.add_argument('--output', default='results/party-timeline-pilot')
    args = parser.parse_args()
    output = paths.resolve(args.output)
    if output.exists():
        raise ValueError(f'Output already exists: {output}')
    cohort = json.loads(paths.resolve(args.cohort).read_bytes())
    config = json.loads(paths.resolve(args.config).read_bytes())
    result = analyze(cohort, config, boss_discovery.load_knowledge(), Catalog.load())
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as staging:
        destination = paths.resolve(staging)/'analysis'
        destination.mkdir()
        header = {key: value for key, value in result.items() if key not in {'encounters', 'specProfiles'}}
        paths.write_json(destination/'fight-timelines.json', {**header, 'encounters': result['encounters']})
        paths.write_json(destination/'spec-profiles.json', {**header, 'encounters': result['specProfiles']})
        (destination/'report.md').write_text(report(result), encoding='utf-8')
        from .party_timeline_view import render_html
        (destination/'index.html').write_text(render_html(result), encoding='utf-8')
        destination.rename(output)
    print(output)


if __name__ == '__main__':
    main()
