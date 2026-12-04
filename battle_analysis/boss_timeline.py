"""Discover boss abilities and reconstruct cross-pull timelines from cached WCL events."""
import argparse
from collections import Counter
from os import PathLike
from pathlib import Path
from tempfile import TemporaryDirectory

from . import boss_cycles, boss_discovery, paths
from .paths import write_json


def _number(value):
    return f'{value:,}' if isinstance(value, int) else f'{value:,.2f}'.rstrip('0').rstrip('.')


def _ms(stats):
    if stats is None:
        return '—'
    return f"{_number(stats['median'])} ({_number(stats['min'])}–{_number(stats['max'])})"


def _cell(value):
    return str(value).replace('|', r'\|').replace('\n', ' ')


def _line(*values):
    return '| ' + ' | '.join(map(_cell, values)) + ' |'


def _first_ref(node):
    """First raw-event ref (``<prefix>/<file>#<JSON Pointer>``) inside a JSON record, depth first."""
    if isinstance(node, str):
        return node if '.json#/' in node else None
    values = node.values() if isinstance(node, dict) else node if isinstance(node, list) else ()
    for value in values:
        if found := _first_ref(value):
            return found
    return None


def _pointer(base, *tokens):
    return base + ''.join('/' + str(token).replace('~', '~0').replace('/', '~1') for token in tokens)


def _evidence(record, pointer):
    """Evidence cell: one representative raw ref and the JSON record that holds the full evidence."""
    ref = _first_ref(record)
    return f"`{ref}` · `{pointer}`" if ref else f"— · `{pointer}`"


EVIDENCE_HEADER = 'Evidence (sample ref · full record)'


def _count_events(counts):
    return ', '.join(f'{kind} {count:,}' for kind, count in counts.items()) or '—'


def _render_interrupts(lines, discovery, timelines):
    summary = discovery['interruptSummary']
    coverage = Counter(stem for pull in timelines for stem in pull['supplementaryDirs'])
    lines.extend([
        '', '## Interrupts (现场观察；施法关联为条件推算)', '',
        f"Supplementary coverage includes {coverage['debuffs']} pulls with debuffs and "
        f"{coverage['interrupts']} pulls with interrupts. "
        f"Observed {summary['observedCount']} enemy-cast interrupts. "
        f"{summary['linkedCount']} link to cast starts and {summary['unlinkedCount']} remain unlinked.",
    ])
    if summary['bySpell']:
        spell_names = {row['abilityGameID']: row['name'] for row in discovery['spells']}
        lines.extend([
            '', f'| Interrupted spell | Spell ID | Observed | Linked | Unlinked | {EVIDENCE_HEADER} |',
            '| --- | ---: | ---: | ---: | ---: | --- |',
        ])
        for index, row in enumerate(summary['bySpell']):
            spell = row['spellId']
            lines.append(_line(spell_names.get(spell, spell), spell, row['observedCount'],
                               row['linkedCount'], row['unlinkedCount'],
                               _evidence(row, _pointer('discovery.json#', 'interruptSummary', 'bySpell', index))))


def _render_cycle(lines, detected, pointer, instances=()):
    if not detected:
        lines.append('The scheduled casts did not meet both the sequence and period thresholds for a cycle.')
        return
    lines.append(
        f"{detected['cycleLengthCasts']} casts per cycle with a "
        f"{_ms(detected['periodMs'])} ms start-to-start period (median and range). "
        f"The pooled token match rate is {detected['matchRate']:.1%}. "
        f"{detected['pullsMatched']}/{detected['totalPulls']} pulls meet the repeat thresholds. "
        f"{detected['periodConsistency']:.1%} of matching slot-to-slot "
        "intervals fall within the period tolerance."
    )
    if instances:
        status = Counter(cycle['status'] for pull in instances for cycle in pull['cycles'])
        lines.extend([
            '',
            f"The opening prefix has {detected['openingPrefixCasts']} casts. "
            f"Cycle instances by status are {_count_events(dict(sorted(status.items())))}.",
        ])
    lines.extend([
        '', f'| Slot | Ability | Into cycle, median (min–max) ms | Observed cycles | {EVIDENCE_HEADER} |',
        '| ---: | --- | ---: | ---: | --- |',
    ])
    for index, slot in enumerate(detected['slots']):
        lines.append(_line(slot['slotIndex'], slot['abilityName'], _ms(slot['offsetInCycleMs']), slot['supportCount'],
                           _evidence(slot, _pointer(pointer, 'slots', index))))


def _render_intervals(lines, rows, pointer):
    lines.extend([
        '| Ability | Pulls observed | Opening, median (min–max) ms | Opening spread (ms) | '
        f'Interval, median (min–max) ms | IQR (ms) | Interval cluster medians (observations) | {EVIDENCE_HEADER} |',
        '| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |',
    ])
    for index, row in enumerate(rows):
        iqr = _number(row['intervalMs']['iqr']) if row['intervalMs'] else '—'
        clusters = ', '.join(f"{_number(cluster['median'])} ms ({cluster['supportCount']})"
                             for cluster in row['intervalClustersMs'])
        lines.append(_line(row['abilityName'], f"{row['pullsObserved']}/{row['totalPulls']}", _ms(row['openingOffsetMs']),
                           _number(row['openingOffsetMs']['spread']), _ms(row['intervalMs']), iqr, clusters or '—',
                           _evidence(row, _pointer(pointer, index))))


def _render_analysis(lines, analysis, heading, pointer):
    lines.extend(['', f'{heading} Detected cycle (条件推算：周期拟合)', ''])
    _render_cycle(lines, analysis['detectedCycle'], _pointer(pointer, 'detectedCycle'), analysis['cycleInstances'])

    if analysis['abilityIntervals']:
        lines.extend(['', f'{heading} Per-ability intervals (现场观察)', ''])
        _render_intervals(lines, analysis['abilityIntervals'], _pointer(pointer, 'abilityIntervals'))
    if analysis.get('backgroundAbilityIntervals'):
        lines.extend(['', f'{heading} Post-death and background casts (现场观察)', ''])
        _render_intervals(lines, analysis['backgroundAbilityIntervals'], _pointer(pointer, 'backgroundAbilityIntervals'))
        if analysis['backgroundCycle']:
            lines.extend(['', 'The background loop is aligned to a common opening ability '
                          '(条件推算：周期拟合).', ''])
            _render_cycle(lines, analysis['backgroundCycle'], _pointer(pointer, 'backgroundCycle'))
    if analysis.get('supportAbilityIntervals'):
        lines.extend(['', f'{heading} Conditional and encounter-add casts (现场观察)', ''])
        _render_intervals(lines, analysis['supportAbilityIntervals'], _pointer(pointer, 'supportAbilityIntervals'))
    if analysis['perturbations']:
        lines.extend([
            '', f'{heading} Conditional casts and cycle drift (条件推算)', '',
            'Drift compares intervals spanning each conditional cast with typical repeats of the same cycle slot.',
            '',
            f'| Pull | Ability | Offset (ms) | Drift, median (min–max) ms | Slot pairs | {EVIDENCE_HEADER} |',
            '| --- | --- | ---: | ---: | ---: | --- |',
        ])
        for index, row in enumerate(analysis['perturbations']):
            offset = row.get('phaseOffsetMs', row.get('segmentOffsetMs', row['offsetMs']))
            lines.append(_line(row['pullId'], row['canonicalName'], _number(offset),
                               _ms(row['driftMs']), len(row['intervalEvidence']),
                               _evidence(row, _pointer(pointer, 'perturbations', index))))

    lines.extend([
        '', f'{heading} Cross-pull aligned timeline (条件推算：跨拉对齐)', '',
        'Coverage counts pulls with an observed cast over pulls that reached its median offset. '
        'A pull with an earlier observation also contributes to coverage.',
        '',
        f'| Cycle / slot | Ability | Offset, median (min–max) ms | Pull coverage | {EVIDENCE_HEADER} |',
        '| --- | --- | ---: | ---: | --- |',
    ])
    for index, row in enumerate(analysis['alignedTimeline']):
        location = (f"{row['cycleIndex']} / {row['slotIndex']}" if row['alignment'] == 'cycle'
                    else f"{row['alignment'].capitalize()} {row['occurrenceIndex']}")
        lines.append(_line(location, row['abilityName'], _ms(row['offsetMs']),
                           f"{row['observedPulls']}/{row['activePullsAtThatTime']}",
                           _evidence(row, _pointer(pointer, 'alignedTimeline', index))))


def _render_bosses(lines, rows, npc_names, heading, pointer):
    for index, row in enumerate(rows):
        boss = _pointer(pointer, 'byBoss', index)
        lines.extend(['', f"{heading} {npc_names[row['npcGameId']]} cadence (条件推算：周期拟合)", ''])
        _render_cycle(lines, row['detectedCycle'], _pointer(boss, 'detectedCycle'))
        lines.append('')
        _render_intervals(lines, row['abilityIntervals'], _pointer(boss, 'abilityIntervals'))


def _render_combat_segments(lines, timelines, cycles):
    lines.extend(['', '## Intermissions and combat resets (条件推算：标志施法)', '',
                  'The timeline uses the intermission cast and the first observed return cast as boundaries. '
                  'Intervals compare casts within the same combat segment.', '',
                  f'| Pull | Intermission | Start (ms) | Resume (ms) | Duration (ms) | {EVIDENCE_HEADER} |',
                  '| --- | ---: | ---: | ---: | ---: | --- |'])
    for pull_index, pull in enumerate(timelines):
        for index, segment in enumerate(pull.get('intermissions', ()), 1):
            lines.append(_line(pull['pullId'], index, _number(segment['startOffsetMs']),
                               _number(segment['endOffsetMs']) if segment['endOffsetMs'] is not None else '—',
                               _number(segment['durationMs']) if 'durationMs' in segment else '—',
                               _evidence(segment, _pointer('timelines.json#', 'pulls', pull_index,
                                                           'intermissions', index - 1))))
    if rotation := cycles['resetRotation']:
        lines.extend(['', '### Repeated rotation through the intermission cast (条件推算：周期拟合)', '',
                      f"{rotation['completedSegments']}/{rotation['totalIntermissionBoundaries']} "
                      'observed intermission boundaries complete this cast sequence.', '',
                      f'| Slot | Ability | Into rotation, median (min–max) ms | Observed segments | {EVIDENCE_HEADER} |',
                      '| ---: | --- | ---: | ---: | --- |'])
        for index, slot in enumerate(rotation['slots']):
            lines.append(_line(slot['slotIndex'], slot['abilityName'], _ms(slot['offsetInCycleMs']), slot['supportCount'],
                               _evidence(slot, _pointer('cycles.json#', 'resetRotation', 'slots', index))))
    for segment_index, segment in enumerate(cycles['combatSegments']):
        if rotation and not segment['detectedCycle']:
            continue
        pointer = _pointer('cycles.json#', 'combatSegments', segment_index)
        lines.extend(['', f"### Combat segment {segment['segmentIndex']}", ''])
        _render_cycle(lines, segment['detectedCycle'], _pointer(pointer, 'detectedCycle'))
        if segment['abilityIntervals']:
            lines.append('')
            _render_intervals(lines, segment['abilityIntervals'], _pointer(pointer, 'abilityIntervals'))


def _render_health_and_waves(lines, timelines):
    lines.extend(['', '## Add waves and healing progression (现场观察；波次划分为条件推算)', '',
                  'Wave starts use the first qualifying cast from a new add instance. '
                  'Each health sample is a target resource snapshot from a healing event.', '',
                  f'| Pull | Wave starts (ms) | Healing snapshots | First HP | Last HP | {EVIDENCE_HEADER} |',
                  '| --- | --- | ---: | ---: | ---: | --- |'])
    for pull_index, pull in enumerate(timelines):
        points = pull.get('healthProgression', [])
        waves = ', '.join(_number(wave['startOffsetMs']) for wave in pull.get('waves', ()))
        field = 'waves' if pull.get('waves') else 'healthProgression'
        lines.append(_line(pull['pullId'], waves or '—', len(points),
                           f"{points[0]['healthPercent']}%" if points else '—',
                           f"{points[-1]['healthPercent']}%" if points else '—',
                           _evidence(pull.get(field, ()), _pointer('timelines.json#', 'pulls', pull_index, field))))
    lines.extend(['', f'| Pull | Offset (ms) | HP sample | {EVIDENCE_HEADER} |', '| --- | ---: | ---: | --- |'])
    for pull_index, pull in enumerate(timelines):
        points = pull.get('healthProgression', [])
        indices = sorted({round(i * (len(points) - 1) / 4) for i in range(5)}) if points else []
        for index in indices:
            point = points[index]
            lines.append(_line(pull['pullId'], _number(point['offsetMs']),
                               f"{point['healthPercent']}% ({_number(point['hitPoints'])}/{_number(point['maxHitPoints'])})",
                               _evidence(point, _pointer('timelines.json#', 'pulls', pull_index,
                                                         'healthProgression', index))))
    if any(pull.get('waves') for pull in timelines):
        lines.extend(['', f'| Pull | Wave | Opening evidence | Add casts through next wave | {EVIDENCE_HEADER} |',
                      '| --- | ---: | --- | --- | --- |'])
        for pull_index, pull in enumerate(timelines):
            names = {cast['canonicalKey']: cast['canonicalName'] for cast in pull['occurrences']}
            for index, wave in enumerate(pull.get('waves', ())):
                markers = ', '.join(cast['canonicalName'] for cast in wave['firstCastMarkers'])
                casts = _count_events({names.get(key, key): count for key, count in wave['addCastCounts'].items()})
                lines.append(_line(pull['pullId'], wave['waveIndex'], markers, casts,
                                   _evidence(wave, _pointer('timelines.json#', 'pulls', pull_index, 'waves', index))))
    if any(pull.get('abilityBursts') for pull in timelines):
        lines.extend(['', f'| Pull | Ability | Burst starts (ms) | Events per burst | {EVIDENCE_HEADER} |',
                      '| --- | --- | --- | --- | --- |'])
        for pull_index, pull in enumerate(timelines):
            names = {cast['canonicalKey']: cast['canonicalName'] for cast in pull['occurrences']}
            for ability, groups in pull.get('abilityBursts', {}).items():
                lines.append(_line(pull['pullId'], names.get(ability, ability),
                                   ', '.join(_number(group['startOffsetMs']) for group in groups),
                                   ', '.join(_number(group['eventCount']) for group in groups),
                                   _evidence(groups, _pointer('timelines.json#', 'pulls', pull_index,
                                                              'abilityBursts', ability))))


def render_report(discovery, crosswalk, timelines, cycles):
    title = discovery['encounterName']
    pulls = discovery['totalPulls']
    supplemental = sum(bool(timeline['supplementaryDirs']) for timeline in timelines)
    lines = [
        f"# {title} ({discovery['encounterId']})",
        '',
        f"Analyzed {pulls} cached pulls. Supplementary event pages matched {supplemental} pulls.",
        '',
        'Each table row ends with an evidence cell: one representative raw event as `<prefix>/<file>#<JSON Pointer>` '
        '(map the prefix to its cache directory with `discovery.json#/rawDirectories`), then the JSON record in this '
        'directory that holds the row\'s full evidence. Headings state the confidence of the row values: 现场观察 '
        '(observed raw events), 条件推算 (inferred from observed events under stated rules), 未知 (not established).',
        '',
        '## Discovery (现场观察；来源分类为条件推算)',
        '',
        f'| Actor | NPC ID | Classification | Pulls observed | {EVIDENCE_HEADER} |',
        '| --- | ---: | --- | ---: | --- |',
    ]
    for index, npc in enumerate(discovery['npcs']):
        lines.append(_line(npc['name'], npc['npcGameId'] or '—', npc['classification'], f"{npc['pullsObserved']}/{pulls}",
                           _evidence(npc, _pointer('discovery.json#', 'npcs', index))))
    lines.extend([
        '',
        f'| Spell | Spell ID | Source | School mask | Events | Pulls observed | {EVIDENCE_HEADER} |',
        '| --- | ---: | --- | ---: | --- | ---: | --- |',
    ])
    for index, spell in enumerate(discovery['spells']):
        lines.append(_line(spell['name'], spell['abilityGameID'], ', '.join(spell['sourceClasses']),
                           spell['school'] if spell['school'] is not None else '—',
                           _count_events(spell['eventTypeCounts']), f"{spell['pullsObserved']}/{pulls}",
                           _evidence(spell, _pointer('discovery.json#', 'spells', index))))
    lines.extend([
        '',
        f"Melee context includes {discovery['melee']['eventCount']:,} events. "
        f"Player exclusions account for {discovery['playerExcluded']['eventCount']:,} rows.",
        '',
        '## Wowhead crosswalk (条件推算：知识配置对照)',
        '',
    ])
    if discovery['journalUrl']:
        lines.extend([f"[{discovery['season']} Dungeon Journal]({discovery['journalUrl']})", ''])
    lines.extend([
        f'| Mechanic | Status | Mapped spell IDs | Observed spell IDs | Events | Pulls observed | Notes | {EVIDENCE_HEADER} |',
        '| --- | --- | --- | --- | --- | ---: | --- | --- |',
    ])
    for index, row in enumerate(crosswalk):
        name = row['canonicalName']
        if row.get('wowheadUrl'):
            name = f"[{name}]({row['wowheadUrl']})"
        lines.append(_line(name, row['status'], ', '.join(map(str, row['spellIds'])) or '—',
                           ', '.join(map(str, row['observedSpellIds'])) or '—',
                           _count_events(row['eventTypeCounts']), f"{row['pullsObserved']}/{pulls}", row['reason'],
                           _evidence(row, _pointer('wowhead-crosswalk.json#', 'abilities', index))))

    _render_interrupts(lines, discovery, timelines)
    phases = cycles['phases']
    npc_names = {npc['npcGameId']: npc['name'] for npc in discovery['npcs']}
    if len(phases) > 1:
        for index, phase in enumerate(phases, 1):
            names = " + ".join(npc_names.get(npc, str(npc)) for npc in phase['activeNpcGameIds'])
            label = phase.get('phaseKey')
            if label:
                names = f"{label} ({names})" if names else label
            lines.extend([
                '', f'## Phase {index} — {names}' if names else f'## Phase {index}', '',
                f"Observed in {phase['totalPulls']}/{pulls} pulls. "
                f"The phase starts {_ms(phase['startOffsetMs'])} ms from the pull start (median and range; "
                f"条件推算：阶段边界, evidence `{_pointer('cycles.json#', 'phases', index - 1, 'phaseEvidence')}`). "
                "The tables below use milliseconds from the phase start (`phaseOffsetMs` in evidence records; "
                "their `offsetMs` stays pull-relative).",
            ])
            _render_analysis(lines, phase, '###', _pointer('cycles.json#', 'phases', index - 1))
            _render_bosses(lines, phase.get('byBoss', ()), npc_names, '###', _pointer('cycles.json#', 'phases', index - 1))
    elif phases:
        _render_analysis(lines, phases[0], '##', _pointer('cycles.json#', 'phases', 0))
    else:
        _render_analysis(lines, cycles, '##', 'cycles.json#')
    _render_bosses(lines, cycles.get('byBoss', ()), npc_names, '##', 'cycles.json#')
    if cycles.get('combatSegments'):
        _render_combat_segments(lines, timelines, cycles)
    if any('waves' in pull or 'healthProgression' in pull for pull in timelines):
        _render_health_and_waves(lines, timelines)

    phase_description = (
        '- Phase boundaries follow the configured spell markers. Each marker is an observed cast; the '
        'underlying trigger can require separate evidence.'
        if any(phase.get('phaseKey') for phase in phases) else
        '- Phase boundaries follow the first scheduled cast of a newly active boss. Opening groups and persistent '
        'bosses can be declared in encounter knowledge. Prior boss casts after a transition are treated as background.'
    )
    lines.extend([
        '',
        '## Evidence and interpretation',
        '',
        '- [Raw directory map and discovery evidence](discovery.json) map each ref prefix to its cache directory.',
        '- [Pull timelines](timelines.json) retain cast starts, completions, linked effects, '
        'unanchored events and observed NPC activity intervals.',
        '- [Cycle analysis](cycles.json) retains the raw anchor pairs used for period and interval estimates.',
        '- Effect linking uses the most recent matching cast on the same actor instance within a bounded window. '
        'NPC activity intervals describe observed casts, damage and interrupts. Gaps can reflect either inactivity '
        'or missing event coverage.',
        phase_description,
        '- Cycle inference compares ordered cast positions across pulls. A missing or extra cast can shift subsequent '
        'positions. A partial cycle can end at a phase transition or the end of the pull.',
        '- Interrupts link to a cast start using its actor, instance and spell. A matching raid marker can corroborate '
        'a unique link when WCL uses different actor identities for the cast and interrupt.',
        '',
    ])
    lines.extend(f'- {note}' for note in discovery.get('observationNotes', ()))
    if discovery.get('observationNotes'):
        lines.append('')
    return '\n'.join(lines)


def run(encounter_id, output, *, cache=None, pulls=None, knowledge=paths.BOSS_ABILITIES,
        include_supplementary=False, supplementary_dirs=()):
    output = paths.resolve(output).resolve()
    if output.exists():
        raise ValueError(f'Output already exists: {output}')
    if cache is None:
        caches = [paths.wcl_cache()]
    else:
        roots = [cache] if isinstance(cache, (str, PathLike)) else cache
        caches = [paths.resolve(root) for root in roots]
    book = boss_discovery.load_knowledge(knowledge)
    encounter = book['encounters'].get(str(encounter_id), {})
    directories = ([directory for root in caches for directory in boss_discovery.pull_directories(encounter_id, root)]
                   if pulls is None else list(pulls))
    supplementary = list(supplementary_dirs)
    if include_supplementary:
        supplementary.extend(directories)
        supplementary.extend(path for root in caches for path in (root/'supplementary').glob('*') if path.is_dir())
    samples = boss_discovery.load_pulls(encounter_id, directories, encounter, supplementary_dirs=supplementary)
    discovery, crosswalk = boss_discovery.summarize(samples, encounter)
    timelines = [boss_cycles.reconstruct(sample, encounter) for sample in samples]
    cycles = boss_cycles.analyze(timelines)
    interrupts = boss_cycles.summarize_interrupts(timelines)
    name = encounter.get('name') or samples[0].pull.pull['name']
    metadata = {'schemaVersion': 1, 'encounterId': encounter_id, 'encounterName': name}
    raw_directories = {sample.pull_id: sample.raw_dir for sample in samples}
    for sample in samples:
        for dirs in sample.supplementary.values():
            raw_directories.update((raw.rsplit('/', 1)[-1], raw) for raw in dirs)
    discovery = {
        **metadata, 'season': book.get('season') if encounter else None, 'journalUrl': encounter.get('journalUrl'),
        'rawDirectories': dict(sorted(raw_directories.items())), 'interruptSummary': interrupts, **discovery,
    }
    if encounter.get('observationNotes'):
        discovery['observationNotes'] = encounter['observationNotes']
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as staging:
        destination = Path(staging)/'analysis'
        destination.mkdir()
        write_json(destination/'discovery.json', discovery)
        write_json(destination/'wowhead-crosswalk.json', {**metadata, 'abilities': crosswalk})
        write_json(destination/'timelines.json', {**metadata, 'interruptSummary': interrupts, 'pulls': timelines})
        write_json(destination/'cycles.json', {**metadata, **cycles})
        (destination/'report.md').write_text(render_report(discovery, crosswalk, timelines, cycles), encoding='utf-8')
        destination.rename(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--encounter', type=int, required=True, help='WCL encounter ID')
    parser.add_argument('--output', required=True, help='new directory for analysis files')
    parser.add_argument('--cache', action='append', help='WCL cache root, repeatable (defaults to data/wcl)')
    parser.add_argument('--pulls', nargs='+', help='explicit raw pull directories')
    parser.add_argument('--knowledge', default=paths.BOSS_ABILITIES, help='versioned encounter knowledge JSON')
    parser.add_argument('--include-supplementary', action='store_true', help='look for debuff and interrupt pages')
    parser.add_argument('--supplementary', nargs='+', default=(), help='explicit supplementary cache directories')
    args = parser.parse_args()
    try:
        run(args.encounter, args.output, cache=args.cache, pulls=args.pulls, knowledge=args.knowledge,
            include_supplementary=args.include_supplementary, supplementary_dirs=args.supplementary)
    except (ValueError, OSError) as error:
        parser.error(str(error))


if __name__ == '__main__':
    main()
