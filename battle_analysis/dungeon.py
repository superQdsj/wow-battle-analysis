"""Replay the cached Kings' Rest pulls and build a dungeon guide input.

Introduced in Phase 13 (formerly ``phase13/run.py``)::

    python3 -m battle_analysis.dungeon [--no-guide] [--output DIR]
"""
import argparse
from collections import Counter, defaultdict
from itertools import combinations
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from battle_analysis import analyzer, damage_done, mechanics, paths, skills, validator
from battle_analysis.collector import EVIDENCE_ROOT, load_events, read_report, read_sample
from battle_analysis.guide_input import table
from battle_analysis.pipeline import write_json

ROOT = paths.REPO_ROOT
MECHANICS_PATH = paths.DUNGEON_MECHANICS
SKILLS_PATH = paths.DUNGEON_SKILLS
SAMPLES_PATH = paths.KINGS_REST_PILOT
SKILL_REVIEW_INPUT = 'phase12-cold'
JOURNAL = 'https://www.wowhead.com/ptr/guide/midnight/kings-rest-dungeon-overview-mythic-plus'
BOSS_SECTIONS = {2139:'the-golden-serpent', 2142:'mchimba-the-embalmer',
                 2140:'the-council-of-tribes', 2143:'dazar-the-first-king'}
PLANS = {
    '2139': [
        '敏锐把短佯攻优先留给 Gust，Spit Gold 先按点名使用自疗或另一个适用技能。暗影斗篷留作指定魔法窗口的备援。'
        '元素萨把星界转移留给点名和群伤接近的一轮，其他轮由队友轮换个人保命。',
        '神圣骑士可从第 2、5 轮 Gust 排复仇之怒，并在一轮不同的 Gust 排光环掌握。'
        '轮到连续 Spit 与 Tail Thrash 时，用点名治疗和坦克单体外部接力。'
        '恢复德先铺持续治疗，把团队治疗技能排在未覆盖的 Gust。',
    ],
    '2142': [
        '开打就分配木乃伊打断和开棺替补。Drain Fluids 点名用个人技能，留出一套不同的群伤保护给 Slam。',
        '先抬 Drain 目标，再准备 Slam。撞地后用常规群疗过渡。漏断或治疗被关时，由未被点名的玩家补团队保护。',
    ],
    '2140': [
        '先完成 Barrel Through 分摊，再用短个人技能应对紧邻的 Arc Lightning；对 Severing Axe 用点名自疗。'
        '固定 Poison Nova 打断和爆炸图腾转火人员。',
        '神圣骑士以一个实测分摊窗口作为团队保护锚点，其他分摊安排群疗、队友保护或个人减伤。'
        'Backhand 后的坦克物理易伤留牺牲祝福或铁木树皮，避免把单体外部与分摊团队资源视为同一个槽位。',
    ],
    '2143': [
        'Gilded Destruction 开头和尾段分开安排个人减伤。Quaking Leap 先靠分散，'
        '暗影斗篷不列为物理跳击或 Blade Combo 的通用替代。Reban 的恐惧另设打断。',
        '把复仇之怒或持续群疗排给 Gilded，光环掌握用于未覆盖的高压段。'
        '坦克按 Maul 到 Blade 的时间轴轮换主动技能，治疗在该轮预留单体外部，'
        '再用瞬发或持续治疗补 Gilded 后段。',
    ],
}
AUDIT_LABELS = {'defensive':'主动防御','recovery':'自疗或被动恢复','healing_modifier':'治疗或护盾修正',
                'utility':'位移或辅助','observed':'保留观察','offensive_deferred':'已识别输出，延后细分',
                'unresolved':'尚待归类'}


def read_json(path):
    return json.loads(path.read_bytes())


def engine_rule(spec, encounter):
    if 'base' in spec:
        return mechanics.select_mechanic(encounter, spec['base'])
    rule = {'name':spec['name'], 'sourceNpcGameIds':spec['npc'], 'castSpellIds':spec['cast'],
            'damageSpellIds':spec['damage'], 'type':'observed', 'targetPolicy':spec.get('target','group'),
            'matchWindowMs':spec['window'], 'pulseToleranceMs':spec.get('pulseToleranceMs', 80), 'absorbMatchMs':80}
    if 'expectedDamageOffsetsMs' in spec:
        rule['expectedDamageOffsetsMs'] = spec['expectedDamageOffsetsMs']
    if 'responseAnalysis' in spec:
        rule['responseAnalysis'] = spec['responseAnalysis']
    return mechanics.select_mechanic({'mechanics':[rule]}, rule['name'])


def events(stream, actors, ids, kind, party=None):
    return [row for row in stream if row['type'] == kind and row['sourceID'] in actors
            and row['abilityGameID'] in ids and (party is None or row['targetID'] in party)]


def hit_batches(hits, tolerance=80):
    # These are observed timestamp batches, even when a DoT produced them.
    groups = []
    last = {}
    for hit in hits:
        key = hit['sourceID'], hit['abilityGameID']
        group = last.get(key)
        if group is None or hit['timestamp'] - group[0]['timestamp'] > tolerance:
            group = []
            groups.append(group)
            last[key] = group
        group.append(hit)
    return groups


def window(spec, number, anchor, hits, start):
    return {'mechanic':spec['key'], 'priority':spec['priority'], 'occurrence':number,
            'anchorRef':anchor['ref'], 'anchorMs':anchor['timestamp']-start,
            'firstMs':hits[0]['timestamp']-start if hits else None,
            'lastMs':hits[-1]['timestamp']-start if hits else None,
            'targets':sorted({hit['targetID'] for hit in hits}), 'hitRefs':[hit['ref'] for hit in hits]}


def analyze_mechanic(spec, loaded, encounter, folder, covered, *, effect_cache=None):
    _, fight, pull, master, streams = loaded
    party = set(fight['friendlyPlayers'])
    rule = engine_rule(spec, encounter) if spec.get('mode','engine') == 'engine' else None
    npc_ids = rule['sourceNpcGameIds'] if rule else spec['npc']
    actors = {actor['id'] for actor in pull['enemyNPCs'] if actor['gameID'] in npc_ids}
    if rule is None:
        actors.update(actor['id'] for actor in master['actors'] if actor['gameID'] in npc_ids)
    if 0 in npc_ids:
        actors.add(-1)
    cast_ids = rule['castSpellIds'] if rule else spec.get('cast', [])
    damage_ids = rule['damageSpellIds'] if rule else spec.get('damage', [])
    enemy = streams['casts-enemies']
    casts = events(enemy, actors, cast_ids, 'cast')
    starts = events(enemy, actors, cast_ids, 'begincast')
    hits = events(streams['damage-taken'], actors, damage_ids, 'damage', party)
    absorbs = [event for event in streams['healing'] if event['type']=='absorbed'
               and event.get('attackerID') in actors and event.get('extraAbilityGameID') in damage_ids
               and event['targetID'] in party]
    covered.update(row['ref'] for row in hits)
    start = pull['startTime']
    batches = hit_batches(hits)
    engine = None
    if rule and casts:
        engine = analyzer.analyze(loaded, encounter, rule, effect_cache=effect_cache)
        validator.verify_accounting(engine, streams, rule)
        validator.verify_references(engine, streams)
        names = {row['gameID']:row['name'] for row in master['abilities']}
        write_json(folder/'evidence.json', engine)
        (folder/'matrix.md').write_text(analyzer.matrix(engine, names, spec['name']), encoding='utf-8')
        windows = [window(spec, wave['round'], wave['cast'],
                          [hit for pulse in wave['pulses'] for hit in pulse['hits']], start)
                   for wave in engine['rounds']]
        windows.extend(window(spec, None, group[0], group, start)
                       for group in hit_batches(engine['unmatchedDamage']))
    else:
        marker = starts if spec.get('mode') == 'attempts' else casts
        windows = [window(spec, i, event, [], start) for i, event in enumerate(marker, 1)]
        windows.extend(window(spec, i, group[0], group, start) for i, group in enumerate(batches, 1))
    mode = spec.get('mode','engine')
    count = len(starts) if mode == 'attempts' else len(batches) if mode == 'hits' else len(casts)
    result = {
        'key':spec['key'], 'mode':mode, 'count':count, 'castsCompleted':len(casts), 'castStarts':len(starts),
        'hitCount':len(hits), 'hitBatches':len(batches), 'absorbRecords':len(absorbs),
        'damageByID':dict(Counter(hit['abilityGameID'] for hit in hits)),
        'earlyCastRefs':[row['ref'] for row in starts], 'completedCastRefs':[row['ref'] for row in casts],
        'windows':windows, 'damageRefs':[hit['ref'] for hit in hits],
        'absorbRefs':[event['ref'] for event in absorbs],
        'engineRun':engine is not None,
        'unmatchedDamageRefs':[hit['ref'] for hit in engine['unmatchedDamage']] if engine else [],
        'unmatchedAbsorbRefs':[event['ref'] for event in engine['unmatchedAbsorbs']] if engine else [],
    }
    if engine and 'responseAnalysis' in rule:
        result['responseRounds'] = [
            {'round':wave['round'], **wave['responseAnalysis']} for wave in engine['rounds']
        ]
    validator.verify_references(result, streams)
    write_json(folder/'observations.json', result)
    return result, engine


def allocation(loaded, results, cooldowns):
    _, fight, pull, master, streams = loaded
    start = pull['startTime']
    actors = {actor['id']:actor for actor in master['actors']}
    party = {actor:{'name':actors[actor]['name'], 'spec':spec, 'class':actors[actor]['subType']}
             for actor, spec in zip(fight['friendlyPlayers'], fight['friendlySpecs'], strict=True)}
    names = {row['gameID']:row['name'] for row in master['abilities']}
    watched = skills.CAST_TO_AURA.keys() | cooldowns.keys() | {185311,633}
    by_actor = defaultdict(list)
    for cast in streams['casts-friendlies']:
        if cast['type']=='cast' and cast['sourceID'] in party and cast['abilityGameID'] in watched:
            by_actor[cast['sourceID']].append(cast)
    intervals = analyzer.buff_intervals([row for row in streams['buffs'] if row['targetID'] in party], set())
    overlaps, usage, near = [], {}, []
    windows = sorted((row for result, _ in results for row in result['windows'] if row['firstMs'] is not None),
                     key=lambda row:row['firstMs'])
    important = [row for row in windows if row['priority'] in {'team','target','tank'}]
    for left, right in combinations(important, 2):
        if left['mechanic'] == right['mechanic'] or right['firstMs'] > left['lastMs']+5000:
            continue
        overlaps.append({'left':left, 'right':right, 'gapMs':right['firstMs']-left['lastMs'],
                         'overlapMs':max(0,min(left['lastMs'], right['lastMs'])-right['firstMs'])})

    # Links from the original analyzer are recipient-specific. Self-only healer Buffs
    # get a separate timing-only association with damage windows.
    damage_index = {row['ref']:row for row in streams['damage-taken']}
    intervals_by_target = defaultdict(list)
    for interval in intervals:
        if interval['abilityID'] in skills.AURAS:
            intervals_by_target[interval['targetID']].append(interval)
    for result, evidence in results:
        if not evidence:
            for row in result['windows']:
                for ref in row['hitRefs']:
                    hit = damage_index[ref]
                    for interval in intervals_by_target[hit['targetID']]:
                        if analyzer.covers(interval, hit) in {'outside','unknown'}:
                            continue
                        cast = analyzer.link_cast_to_interval(interval, by_actor, skills.CAST_TO_AURA)
                        if cast and cast['abilityGameID'] in watched:
                            entry = usage.setdefault(cast['ref'], {'cast':cast, 'links':[]})
                            entry['links'].append({'mechanic':result['key'],'occurrence':row['occurrence'],
                                                   'targetID':hit['targetID'],'scope':'recipient_buff',
                                                   'buffRefs':[e['ref'] for e in interval['events']],
                                                   'hitRefs':[ref]})
            continue
        for wave in evidence['rounds']:
            for aid, player in wave['players'].items():
                for incoming in player['incoming']:
                    cast = incoming['cast']
                    if cast and cast['abilityGameID'] in watched:
                        entry = usage.setdefault(cast['ref'], {'cast':cast, 'links':[]})
                        entry['links'].append({'mechanic':result['key'],'occurrence':wave['round'],
                                               'targetID':int(aid),'scope':'recipient_buff',
                                               'buffRefs':[event['ref'] for event in incoming['events']],
                                               'hitRefs':[hit['hitRef'] for hit in incoming['hitCoverage']]})
    for interval in intervals:
        if interval['abilityID'] not in {31821,31884,391528,740}:
            continue
        cast = analyzer.link_cast_to_interval(interval, by_actor, skills.CAST_TO_AURA)
        if not cast or interval['start'] is None:
            continue
        for row in important:
            onset = row['firstMs']+start
            end = row['lastMs']+start
            if interval['start'] > end or (interval['end'] is not None and interval['end'] < onset):
                continue
            entry = usage.setdefault(cast['ref'], {'cast':cast,'links':[]})
            entry['links'].append({'mechanic':row['mechanic'],'occurrence':row['occurrence'],
                                   'scope':'healer_buff_timing_only',
                                   'buffRefs':[event['ref'] for event in interval['events']],
                                   'hitRefs':row['hitRefs']})
    window_starts = {(row['mechanic'], row['occurrence']):row['firstMs'] for row in important}
    for aid, casts in by_actor.items():
        for row in important:
            for spell, model in cooldowns.items():
                if 'mechanics' in model and row['mechanic'] not in model['mechanics']:
                    continue
                if model['use']=='personal' and aid not in row['targets']:
                    continue
                if model['use']=='healer' and (party[aid]['spec']!='Holy' or row['priority']!='team'):
                    continue
                if model['use']=='external' and row['priority'] not in {'tank','target'}:
                    continue
                onset = start + row['firstMs']
                previous = [cast for cast in casts if cast['abilityGameID']==spell
                            and onset-model['nominalMs'] < cast['timestamp'] < onset]
                if not previous:
                    continue
                cast = previous[-1]
                links = usage.get(cast['ref'], {}).get('links', [])
                if any(link['mechanic']==row['mechanic'] and link['occurrence']==row['occurrence'] for link in links):
                    continue
                prior = sorted({link['mechanic'] for link in links
                                if link['mechanic']!=row['mechanic']
                                and window_starts.get((link['mechanic'], link['occurrence']), float('inf'))<row['firstMs']})
                elapsed = onset-cast['timestamp']
                if prior and elapsed > model['durationMs']:
                    near.append({'actorID':aid,'skillID':spell,'skill':model['name'],
                                 'previousCastRef':cast['ref'],'earlierMechanics':prior,
                                 'nextWindow':row,'elapsedMs':elapsed,'nominalMs':model['nominalMs']})
    timeline = [
        {'actorID':aid, 'skillID':cast['abilityGameID'], 'name':names.get(cast['abilityGameID']),
         'castMs':cast['timestamp']-start, 'cast':cast,
         'links':usage.get(cast['ref'],{}).get('links',[])}
        for aid, casts in by_actor.items() for cast in casts
    ]
    timeline.sort(key=lambda row:row['castMs'])
    shared = [row for row in timeline if len({link['mechanic'] for link in row['links']})>1]
    output = {'party':party,'windows':windows,'casts':timeline,'nearOrOverlapping':overlaps,
              'sharedCasts':shared,'nominalReuseRisks':near}
    validator.verify_references(output, streams)
    return output


def review_queue(path, settings):
    queue = read_json(path/'skill-review.json')
    index = {row['team']:row for row in read_json(path/'sample-index.json')}
    streams = {team:load_events(paths.resolve(sample['raw'])) for team,sample in index.items()}
    wanted = {int(aid) for aid in settings['review']}
    decisions = []
    for item in queue:
        aid = item['abilityID']
        known = settings['review'].get(str(aid))
        if known:
            status, note = known
        elif aid in settings['knownOffensive']:
            status, note = 'offensive_deferred','已识别为输出施法或输出增益，本阶段不加入防御排班。'
        else:
            status, note = 'unresolved','尚未证实对排班有直接用途，保留原队列以便复查。'
        samples = []
        additional = Counter()
        for sample in item['samples']:
            team = sample['team']
            row = sample['observations'][0]
            validator.verify_references(row, streams[team])
            samples.append({'team':team,'code':index[team]['code'], 'fight':index[team]['fight'],
                            'ref':row['event']['ref'], 'signal':row['signal']})
        if aid in wanted:
            for group in streams.values():
                for key in ('healing','casts-friendlies','buffs'):
                    additional.update(event['type'] for event in group[key] if event['abilityGameID']==aid)
        decisions.append({'id':aid,'names':item['names'],'status':status,'note':note,
                          'signals':item['signalCounts'],'examples':samples,
                          'sameIDEventsAcrossFiveFights':dict(additional),
                          'knowledgeSource':settings['reviewSources'].get(str(aid))})
    return decisions


def transition(sample, previous, current, pull, fight, cooldowns, output):
    previous_boss, start = previous
    end = pull['startTime']
    name = f"{sample['id']}-between-{previous_boss}-{current}"
    raw = paths.supplementary_cache()/name
    pages = sorted(raw.glob('casts-friendlies-*.json'), key=lambda p:int(p.stem.rsplit('-',1)[1]))
    if not pages:
        raise ValueError(f'Missing existing-report transition cache: {raw}')
    cursor = start
    events = []
    revisions = set()
    for number, path in enumerate(pages, 1):
        if cursor is None or path.name != f'casts-friendlies-{number:02}.json':
            raise ValueError(f'Unexpected transition page {path}')
        record = read_report(path)
        revisions.add(record.get('revision'))
        paginator = record['events']
        for index, event in enumerate(paginator['data']):
            if event['fight']!=fight['id'] or not cursor<=event['timestamp']<=end:
                raise ValueError(f'Out-of-window transition event at {path}:{index}')
            events.append({**event,'ref':f'{path.name}#{EVIDENCE_ROOT}/events/data/{index}'})
        next_cursor = paginator['nextPageTimestamp']
        if next_cursor is not None and not cursor<next_cursor<=end:
            raise ValueError(f'Invalid transition cursor at {path}')
        cursor = next_cursor
    if cursor is not None or len(revisions)!=1:
        raise ValueError(f'Incomplete or inconsistent transition cache: {raw}')
    party = set(fight['friendlyPlayers'])
    observed = [event for event in events
                if event['type']=='cast' and event['sourceID'] in party
                and event['abilityGameID'] in cooldowns and start<event['timestamp']<end]
    casts = [{'event':event, 'beforeNextBossMs':end-event['timestamp'],
              'withinNominalCooldown':end-event['timestamp']<cooldowns[event['abilityGameID']]['nominalMs']}
             for event in observed]
    last = {}
    for row in sorted(casts, key=lambda row:row['event']['timestamp']):
        event = row['event']
        last[event['sourceID'],event['abilityGameID']] = row
    data = {'from':previous_boss, 'to':current, 'gapMs':end-start, 'file':f'{name}.json',
            'raw':paths.display(raw), 'watchedCasts':len(casts),
            'nominallyRecent':sum(row['withinNominalCooldown'] for row in last.values())}
    validator.verify_references(casts, {'transition':events})
    write_json(output/data['file'], {**data,'casts':casts})
    return data


def render(data):
    titles = {item['key']:item['name'] for boss in data['bosses'].values() for item in boss}
    units = {'engine':'施法','casts':'施法','attempts':'起手','hits':'命中批次'}
    samples = data['samples']
    cols = [f"+{sample['level']}" for sample in samples]
    lines = [
        '# 诸王之眠 · 四 Boss 攻略输入', '',
        '按 Boss 写可执行的 DPS、自保、坦克和治疗安排。把样本事实与建议分开。'
        '计数只适用于所列跑本，优先保留打断、分摊、救援和躲避的职责。', '',
        '[结构化资料](dungeon-input.json) · [190 个技能审核结果](skill-audit.json)', '',
        '## 样本', '',
        table(['钥匙', 'WCL / Fight', '治疗', '全队阵容'], [
            [f"+{entry['level']}",f"[{entry['code']}/{entry['fight']}](https://www.warcraftlogs.com/reports/{entry['code']}?fight={entry['fight']})",
             entry['healer'], '、'.join(entry['specs'])] for entry in samples]), '',
        '每格为主要计数及实测伤害记录数。施法与起手分别来自 WCL 的 cast 和 begincast。'
        '命中批次按同来源同技能 80 ms 聚类，包含持续伤害跳数。'
        '未记录完成施法和伤害的起手仍属于威胁，不从这些日志推断每次都被打断。', '',
    ]
    for bid, specs in data['bosses'].items():
        bid = str(bid)
        name = data['bossNames'][bid]
        observations = [sample['bosses'][bid]['mechanics'] for sample in samples]
        lines += [f'## {name}', '', f'[地下城手册游戏文本]({JOURNAL}#{BOSS_SECTIONS[int(bid)]})', '']
        rows = []
        for spec in specs:
            key = spec['key']
            counts = []
            for sample, boss in zip(samples, observations):
                result = boss[key]
                rel = f"{sample['id']}/{bid}/{key}"
                anchor = f"[{result['count']} {units[result['mode']]} · {result['hitCount']} 笔]({rel}/observations.json)"
                if result['engineRun']:
                    anchor += f" · [矩阵]({rel}/matrix.md)"
                counts.append(anchor)
            rows.append([spec['name'], *counts, spec['dps'], spec['healer']])
        lines += [table(['机制', *cols, 'DPS / 团队动作', '治疗安排'], rows), '']
        for spec in specs:
            if spec.get('note'):
                lines.append(f"- **{spec['name']}** {spec['note']}")
        lines += ['', '### 建议排班', '', *(f'- {line}' for line in PLANS[bid]), '',
                  '### 同一场战斗内的技能分配', '']
        for sample in samples:
            boss = sample['bosses'][bid]
            allocation = boss['allocation']
            lines.append(f"- **+{sample['level']}** 有 {boss['nearOrOverlapping']} 对伤害窗重叠或相隔不超过 5 秒，"
                         f"{boss['sharedCasts']} 次施法的证据涉及多种机制，{boss['nominalReuseRisks']} 条名义冷却提示。"
                         f" [施法与机制时间轴]({sample['id']}/{bid}/allocation.json)")
            for case in boss['allocationExamples']:
                left = titles[case['left']['mechanic']]
                right = titles[case['right']['mechanic']]
                delta = case['gapMs']
                description = (f'后窗在前窗结束前 {abs(delta)/1000:.2f} 秒开始'
                               if delta < 0 else f'相隔 {delta/1000:.2f} 秒')
                lines.append(f"  - {left} → {right}，{description}。后窗首笔在开战 {case['right']['firstMs']/1000:.2f} 秒。")
            for risk in boss['cooldownExamples']:
                prior = '、'.join(titles[key] for key in risk['earlierMechanics'])
                next_name = titles[risk['nextWindow']['mechanic']]
                player = allocation['party'][risk['actorID']]['spec']
                lines.append(f"  - {player} 的{risk['skill']}曾与 {prior} 同窗，到 {next_name} 首笔只过了 "
                             f"{risk['elapsedMs']/1000:.2f} 秒，低于名义 {risk['nominalMs']/1000:g} 秒。")
            if boss['unmatchedDamage'] or boss['unmatchedAbsorbs'] or boss['unmappedDamage']:
                lines.append(f"  - 保留 {boss['unmatchedDamage']} 条未归窗伤害、{boss['unmatchedAbsorbs']} 条未配对吸收、"
                             f"{boss['unmappedDamage']} 条未进目录的敌方伤害。 [异常明细]({sample['id']}/{bid}/anomalies.json)")
        lines.append('')
    lines += [
        '## 冷却模型与排班', '',
        '排班优先级为避免伤害和打断、给可预见的伤害窗分配资源、为漏断和失误保留备援。'
        '同一次施法的多个关联是共用或时序重叠，团队保护不能在不同机制的表里各记一次施法。'
        '如果一个 Buff 已经结束而名义冷却尚未转好，安排另一名玩家的团队技能、另一种个人技能或常规抬血。', '',
        table(['技能', '名义冷却 / 时长', '适用边界'], [
            [f"[{row['name']}]({row['source']})", f"{row['nominalMs']/1000:g} 秒 / {row['durationMs']/1000:g} 秒",
             row['limits']] for row in data['cooldowns'].values()]), '',
        '名义提示以同一玩家的实测施法起算。充能、天赋、被动触发、可驱散性和技能重置需另核对。'
        '光环掌握、复仇之怒等施法的自身 Buff 仅提供团队窗口的时间证据。'
        '覆盖和治疗事件可以同时落在多个机制窗内，不把每窗的治疗量相加当作整场有效治疗。', '',
        'Boss 之间使用同一报告的友方施法页，核对小怪阶段是否消耗了技能。'
        '交接标记只报告实际施法和距下一 Boss 开战的时间，冷却重置与就绪状态仍需在实战确认。', '',
        table(['钥匙', 'Boss 交接', '实测间隔', '监测技能施法 / 名义内'], [
            [f"+{sample['level']}", f"{data['bossNames'][item['from']]} → {data['bossNames'][item['to']]}",
             f"{item['gapMs']/1000:.2f} 秒",
             f"[{item['watchedCasts']} / {item['nominallyRecent']}]({item['file']})"]
            for sample in samples for item in sample['betweenBosses']]), '',
        '## 技能库审核', '',
        '优先核查防御、恢复、治疗修正与位移。缺乏施法或对应效果证据的 Buff 保留观察标签。'
        '保护祝福和猩红之瓶用于本批分析。猩红之瓶的周期治疗值直接读取 heal 事件，不为每跳强行绑定施法。', '',
        table(['结论','技能 ID 数'], [(AUDIT_LABELS[key],count) for key,count in sorted(data['skillAuditCounts'].items())]), '',
        '输出类只登记已识别的技能，其他未决 ID 保留原始证据。'
        '手册机制若未造成伤害，输出会保留零命中或独立起手记录。'
        'Boss 外只加载友方施法，本资料的伤害攻略范围为四个 Boss 和同拉小怪。', '',
    ]
    return '\n'.join(lines)


def run(output, *, write_guide=True, effect_cache=None):
    catalog = {int(key):rows for key,rows in read_json(MECHANICS_PATH).items()}
    settings = read_json(SKILLS_PATH)
    cooldowns = {int(key):value for key,value in settings['cooldowns'].items()}
    reviews = review_queue(paths.derived_data(SKILL_REVIEW_INPUT), settings)
    assert len(reviews)==190 and len({row['id'] for row in reviews})==190
    write_json(output/'skill-audit.json', reviews)

    # Use only the reviewed phase-thirteen additions in this command.
    skills.AURAS.update({1022:('保护祝福','物理免疫'),185311:('猩红之瓶','主动自疗 Buff')})
    skills.CAST_TO_AURA.update({1022:1022,185311:185311})
    skills.RECOVERY.update({185311:'猩红之瓶',326808:'Rune of Sanguination',458245:'Second Wind'})
    config = mechanics.read_config()
    samples = []
    for sample in read_json(SAMPLES_PATH):
        record = {**sample,'bosses':{}, 'betweenBosses':[]}
        previous = None
        for bid, specs in catalog.items():
            key = str(bid)
            path = paths.resolve(sample['pulls'][key])
            meta, fight, pull, master, streams = loaded = read_sample(path, sample, bid)
            if not fight['kill'] or not pull['kill']:
                raise ValueError(f"Incomplete cached sample {sample['id']}/{bid}")
            _, encounter = mechanics.encounter(config, bid)
            record['level'] = fight['keystoneLevel']
            record['specs'] = fight['friendlySpecs']
            record['healer'] = next(spec for spec in fight['friendlySpecs'] if spec in skills.HEALER_SPECS)
            if previous:
                record['betweenBosses'].append(
                    transition(sample, previous, key, pull, fight, cooldowns, output))
            previous = key, pull['endTime']
            folder = output/sample['id']/key
            covered = set()
            results = []
            for spec in specs:
                target = folder/spec['key']
                target.mkdir(parents=True)
                results.append(analyze_mechanic(spec, loaded, encounter, target, covered, effect_cache=effect_cache))

            allocation_data = allocation(loaded, results, cooldowns)
            alloc_file = folder/'allocation.json'
            write_json(alloc_file, allocation_data)
            enemy_ids = {actor['id'] for actor in pull['enemyNPCs']} | {-1}
            unmapped = [row for row in streams['damage-taken'] if row['type']=='damage'
                        and row['sourceID'] in enemy_ids and row['targetID'] in fight['friendlyPlayers']
                        and row['abilityGameID']!=1 and row['ref'] not in covered]
            by_mechanic = {result['key']:{k:v for k,v in result.items() if k not in {'windows','damageRefs','absorbRefs'}}
                           for result, _ in results}
            issues = {'unmappedEnemyDamage':unmapped,
                      'bySkill':dict(Counter(event['abilityGameID'] for event in unmapped)),
                      'association':{result['key']:{'damageRefs':result['unmatchedDamageRefs'],
                                                   'absorbRefs':result['unmatchedAbsorbRefs']}
                                     for result,_ in results
                                     if result['unmatchedDamageRefs'] or result['unmatchedAbsorbRefs']}}
            validator.verify_references(issues, streams)
            write_json(folder/'anomalies.json', issues)
            overlaps = allocation_data['nearOrOverlapping']
            nominal = allocation_data['nominalReuseRisks']
            examples = {}
            for case in sorted(overlaps,key=lambda item:item['gapMs']):
                pair = frozenset({case['left']['mechanic'], case['right']['mechanic']})
                examples.setdefault(pair, case)
            risk_examples = {}
            for risk in sorted(nominal,key=lambda item:item['elapsedMs']):
                risk_examples.setdefault(risk['skillID'],risk)
            record['bosses'][key] = {
                'pull':pull['id'],'lengthMs':pull['endTime']-pull['startTime'],'mechanics':by_mechanic,
                'allocation':{'party':allocation_data['party'], 'file':f"{sample['id']}/{bid}/allocation.json"},
                'allocationExamples':list(examples.values())[:3],
                'cooldownExamples':list(risk_examples.values())[:3],
                'nearOrOverlapping':len(overlaps),'sharedCasts':len(allocation_data['sharedCasts']),
                'nominalReuseRisks':len(nominal),
                'unmatchedDamage':sum(len(row['damageRefs']) for row in issues['association'].values()),
                'unmatchedAbsorbs':sum(len(row['absorbRefs']) for row in issues['association'].values()),
                'unmappedDamage':len(unmapped),
            }
            print(sample['id'], bid, sum(result['engineRun'] for result, _ in results), flush=True)
        samples.append(record)

    data = {'samples':samples, 'bosses':catalog,
            'bossNames':{str(bid):mechanics.encounter(config,bid)[1]['title'] for bid in catalog},
            'journal':JOURNAL,'cooldowns':cooldowns,
            'skillAuditCounts':dict(Counter(row['status'] for row in reviews))}
    write_json(output/'dungeon-input.json', data)
    if write_guide:
        (output/'guide-input.md').write_text(render(data),encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=paths.RESULTS/'phase13/analysis')
    parser.add_argument('--no-guide', action='store_true', help='write structured analysis only')
    damage_done.add_options(parser)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists():
        parser.error(f'Output already exists: {output}')
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as staging:
        destination = Path(staging)/'analysis'
        destination.mkdir()
        run(destination, write_guide=not args.no_guide, effect_cache=damage_done.from_options(args))
        destination.rename(output)
