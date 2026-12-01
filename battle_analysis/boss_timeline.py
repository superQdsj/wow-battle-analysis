"""Discover boss abilities and reconstruct cross-pull timelines from cached WCL events."""
import argparse
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from . import boss_cycles, boss_discovery, paths
from .pipeline import write_json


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


def _count_events(counts):
    return ', '.join(f'{kind} {count:,}' for kind, count in counts.items()) or '—'


def _render_interrupts(lines, discovery, timelines):
    summary = discovery['interruptSummary']
    coverage = Counter(stem for pull in timelines for stem in pull['supplementaryDirs'])
    lines.extend([
        '', '## Interrupts', '',
        f"Supplementary coverage includes {coverage['debuffs']} pulls with debuffs and "
        f"{coverage['interrupts']} pulls with interrupts. "
        f"Observed {summary['observedCount']} enemy-cast interrupts. "
        f"{summary['linkedCount']} link to cast starts and {summary['unlinkedCount']} remain unlinked.",
    ])
    if summary['bySpell']:
        spell_names = {row['abilityGameID']: row['name'] for row in discovery['spells']}
        lines.extend([
            '', '| Interrupted spell | Spell ID | Observed | Linked | Unlinked |',
            '| --- | ---: | ---: | ---: | ---: |',
        ])
        for row in summary['bySpell']:
            spell = row['spellId']
            lines.append(_line(spell_names.get(spell, spell), spell, row['observedCount'],
                               row['linkedCount'], row['unlinkedCount']))


def _render_cycle(lines, detected, instances=()):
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
        '', '| Slot | Ability | Into cycle, median (min–max) ms | Observed cycles |',
        '| ---: | --- | ---: | ---: |',
    ])
    for slot in detected['slots']:
        lines.append(_line(slot['slotIndex'], slot['abilityName'], _ms(slot['offsetInCycleMs']), slot['supportCount']))


def _render_intervals(lines, rows):
    lines.extend([
        '| Ability | Pulls observed | Opening, median (min–max) ms | Opening spread (ms) | '
        'Interval, median (min–max) ms | IQR (ms) | Interval cluster medians (observations) |',
        '| --- | ---: | ---: | ---: | ---: | ---: | --- |',
    ])
    for row in rows:
        iqr = _number(row['intervalMs']['iqr']) if row['intervalMs'] else '—'
        clusters = ', '.join(f"{_number(cluster['median'])} ms ({cluster['supportCount']})"
                             for cluster in row['intervalClustersMs'])
        lines.append(_line(row['abilityName'], f"{row['pullsObserved']}/{row['totalPulls']}", _ms(row['openingOffsetMs']),
                           _number(row['openingOffsetMs']['spread']), _ms(row['intervalMs']), iqr, clusters or '—'))


def _render_analysis(lines, analysis, heading):
    lines.extend(['', f'{heading} Detected cycle', ''])
    _render_cycle(lines, analysis['detectedCycle'], analysis['cycleInstances'])

    if analysis['abilityIntervals']:
        lines.extend(['', f'{heading} Per-ability intervals', ''])
        _render_intervals(lines, analysis['abilityIntervals'])
    if analysis.get('backgroundAbilityIntervals'):
        lines.extend(['', f'{heading} Post-death and background casts', ''])
        _render_intervals(lines, analysis['backgroundAbilityIntervals'])
        if analysis['backgroundCycle']:
            lines.extend(['', 'The background loop is aligned to a common opening ability.', ''])
            _render_cycle(lines, analysis['backgroundCycle'])
    if analysis.get('supportAbilityIntervals'):
        lines.extend(['', f'{heading} Conditional and encounter-add casts', ''])
        _render_intervals(lines, analysis['supportAbilityIntervals'])
    if analysis['perturbations']:
        lines.extend([
            '', f'{heading} Conditional casts and cycle drift', '',
            'Drift compares intervals spanning each conditional cast with typical repeats of the same cycle slot.',
            '',
            '| Pull | Ability | Offset (ms) | Drift, median (min–max) ms | Slot pairs |',
            '| --- | --- | ---: | ---: | ---: |',
        ])
        for row in analysis['perturbations']:
            lines.append(_line(row['pullId'], row['canonicalName'], _number(row['offsetMs']),
                               _ms(row['driftMs']), len(row['intervalEvidence'])))

    lines.extend([
        '', f'{heading} Cross-pull aligned timeline', '',
        'Coverage counts pulls with an observed cast over pulls that reached its median offset. '
        'A pull with an earlier observation also contributes to coverage.',
        '',
        '| Cycle / slot | Ability | Offset, median (min–max) ms | Pull coverage |',
        '| --- | --- | ---: | ---: |',
    ])
    for row in analysis['alignedTimeline']:
        location = (f"{row['cycleIndex']} / {row['slotIndex']}" if row['alignment'] == 'cycle'
                    else f"{row['alignment'].capitalize()} {row['occurrenceIndex']}")
        lines.append(_line(location, row['abilityName'], _ms(row['offsetMs']),
                           f"{row['observedPulls']}/{row['activePullsAtThatTime']}"))


def render_report(discovery, crosswalk, timelines, cycles):
    title = discovery['encounterName']
    pulls = discovery['totalPulls']
    supplemental = sum(bool(timeline['supplementaryDirs']) for timeline in timelines)
    lines = [
        f"# {title} ({discovery['encounterId']})",
        '',
        f"Analyzed {pulls} cached pulls. Supplementary event pages matched {supplemental} pulls.",
        '',
        '## Discovery',
        '',
        '| Actor | NPC ID | Classification | Pulls observed |',
        '| --- | ---: | --- | ---: |',
    ]
    for npc in discovery['npcs']:
        lines.append(_line(npc['name'], npc['npcGameId'] or '—', npc['classification'], f"{npc['pullsObserved']}/{pulls}"))
    lines.extend([
        '',
        '| Spell | Spell ID | Source | School mask | Events | Pulls observed |',
        '| --- | ---: | --- | ---: | --- | ---: |',
    ])
    for spell in discovery['spells']:
        lines.append(_line(spell['name'], spell['abilityGameID'], ', '.join(spell['sourceClasses']),
                           spell['school'] if spell['school'] is not None else '—',
                           _count_events(spell['eventTypeCounts']), f"{spell['pullsObserved']}/{pulls}"))
    lines.extend([
        '',
        f"Melee context includes {discovery['melee']['eventCount']:,} events. "
        f"Player exclusions account for {discovery['playerExcluded']['eventCount']:,} rows.",
        '',
        '## Wowhead crosswalk',
        '',
    ])
    if discovery['journalUrl']:
        lines.extend([f"[{discovery['season']} Dungeon Journal]({discovery['journalUrl']})", ''])
    lines.extend([
        '| Mechanic | Status | Mapped spell IDs | Observed spell IDs | Events | Pulls observed | Notes |',
        '| --- | --- | --- | --- | --- | ---: | --- |',
    ])
    for row in crosswalk:
        name = row['canonicalName']
        if row.get('wowheadUrl'):
            name = f"[{name}]({row['wowheadUrl']})"
        lines.append(_line(name, row['status'], ', '.join(map(str, row['spellIds'])) or '—',
                           ', '.join(map(str, row['observedSpellIds'])) or '—',
                           _count_events(row['eventTypeCounts']), f"{row['pullsObserved']}/{pulls}", row['reason']))

    _render_interrupts(lines, discovery, timelines)
    phases = cycles['phases']
    if len(phases) > 1:
        npc_names = {npc['npcGameId']: npc['name'] for npc in discovery['npcs']}
        for index, phase in enumerate(phases, 1):
            names = " + ".join(npc_names.get(npc, str(npc)) for npc in phase['activeNpcGameIds'])
            lines.extend([
                '', f'## Phase {index} — {names}' if names else f'## Phase {index}', '',
                f"Observed in {phase['totalPulls']}/{pulls} pulls. "
                f"The phase starts {_ms(phase['startOffsetMs'])} ms from the pull start (median and range). "
                "The tables below use milliseconds from the phase start.",
            ])
            _render_analysis(lines, phase, '###')
    else:
        _render_analysis(lines, phases[0] if phases else cycles, '##')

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
        '- Phase boundaries follow the first scheduled cast of a newly active boss. Opening groups and persistent '
        'bosses can be declared in encounter knowledge. Prior boss casts after a transition are treated as background.',
        '- Cycle inference compares ordered cast positions across pulls. A missing or extra cast can shift subsequent '
        'positions. A partial cycle can end at a phase transition or the end of the pull.',
        '- Interrupts link to a cast start using its actor, instance and spell. A matching raid marker can corroborate '
        'a unique link when WCL uses different actor identities for the cast and interrupt.',
        '',
    ])
    return '\n'.join(lines)


def run(encounter_id, output, *, cache=None, pulls=None, knowledge=paths.BOSS_ABILITIES,
        include_supplementary=False, supplementary_dirs=()):
    output = paths.resolve(output).resolve()
    if output.exists():
        raise ValueError(f'Output already exists: {output}')
    cache = paths.wcl_cache() if cache is None else paths.resolve(cache)
    book = boss_discovery.load_knowledge(knowledge)
    encounter = book['encounters'].get(str(encounter_id), {})
    directories = boss_discovery.pull_directories(encounter_id, cache) if pulls is None else list(pulls)
    supplementary = list(supplementary_dirs)
    if include_supplementary:
        supplementary.extend(directories)
        supplementary.extend(path for path in (cache/'supplementary').glob('*') if path.is_dir())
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
    parser.add_argument('--cache', help='WCL cache root (defaults to data/wcl)')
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
