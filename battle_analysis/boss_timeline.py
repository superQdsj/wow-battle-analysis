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

    lines.extend(['', '## Detected cycle', ''])
    detected = cycles['detectedCycle']
    if detected:
        status = Counter(cycle['status'] for pull in cycles['cycleInstances'] for cycle in pull['cycles'])
        lines.extend([
            f"{detected['cycleLengthCasts']} casts per cycle with a "
            f"{_ms(detected['periodMs'])} ms start-to-start period (median and range). "
            f"The token match rate is {detected['matchRate']:.1%} across {detected['pullsMatched']}/{pulls} "
            f"pulls with repeat support. {detected['periodConsistency']:.1%} of matching slot-to-slot "
            "intervals fall within the period tolerance.",
            '',
            f"The opening prefix has {detected['openingPrefixCasts']} casts. "
            f"Cycle instances by status are {_count_events(dict(sorted(status.items())))}.",
            '',
            '| Slot | Ability | Into cycle, median (min–max) ms | Observed cycles |',
            '| ---: | --- | ---: | ---: |',
        ])
        for slot in detected['slots']:
            lines.append(_line(slot['slotIndex'], slot['abilityName'], _ms(slot['offsetInCycleMs']),
                               slot['supportCount']))
    else:
        lines.append('The scheduled casts did not meet both the sequence and period thresholds for a cycle.')

    lines.extend([
        '',
        '## Per-ability intervals',
        '',
        '| Ability | Pulls observed | Opening, median (min–max) ms | Opening spread (ms) | '
        'Interval, median (min–max) ms | IQR (ms) | Interval cluster medians (observations) |',
        '| --- | ---: | ---: | ---: | ---: | ---: | --- |',
    ])
    for row in cycles['abilityIntervals']:
        iqr = _number(row['intervalMs']['iqr']) if row['intervalMs'] else '—'
        clusters = ', '.join(f"{_number(cluster['median'])} ms ({cluster['supportCount']})"
                             for cluster in row['intervalClustersMs'])
        lines.append(_line(row['abilityName'], f"{row['pullsObserved']}/{pulls}", _ms(row['openingOffsetMs']),
                           _number(row['openingOffsetMs']['spread']), _ms(row['intervalMs']), iqr, clusters or '—'))

    lines.extend([
        '',
        '## Cross-pull aligned timeline',
        '',
        'Coverage counts pulls with an observed cast over pulls that reached its median offset. '
        'A pull with an earlier observation also contributes to coverage.',
        '',
        '| Cycle / slot | Ability | Offset, median (min–max) ms | Pull coverage |',
        '| --- | --- | ---: | ---: |',
    ])
    for row in cycles['alignedTimeline']:
        location = (f"{row['cycleIndex']} / {row['slotIndex']}" if row['alignment'] == 'cycle'
                    else f"{row['alignment'].capitalize()} {row['occurrenceIndex']}")
        lines.append(_line(location, row['abilityName'], _ms(row['offsetMs']),
                           f"{row['observedPulls']}/{row['activePullsAtThatTime']}"))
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
        '- Cycle inference compares ordered cast positions across pulls. A missing or extra cast can shift subsequent '
        'positions. Cycle truncation describes a partial observed sequence at the end of the pull.',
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
    name = encounter.get('name') or samples[0].pull.pull['name']
    metadata = {'schemaVersion': 1, 'encounterId': encounter_id, 'encounterName': name}
    raw_directories = {sample.pull_id: sample.raw_dir for sample in samples}
    for sample in samples:
        for dirs in sample.supplementary.values():
            raw_directories.update((raw.rsplit('/', 1)[-1], raw) for raw in dirs)
    discovery = {
        **metadata, 'season': book.get('season') if encounter else None, 'journalUrl': encounter.get('journalUrl'),
        'rawDirectories': dict(sorted(raw_directories.items())), **discovery,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as staging:
        destination = Path(staging)/'analysis'
        destination.mkdir()
        write_json(destination/'discovery.json', discovery)
        write_json(destination/'wowhead-crosswalk.json', {**metadata, 'abilities': crosswalk})
        write_json(destination/'timelines.json', {**metadata, 'pulls': timelines})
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
