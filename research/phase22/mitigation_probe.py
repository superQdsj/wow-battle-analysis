"""Implied damage reduction of every reviewed defensive Buff on the magic AoE mechanics.

Second caller of ``battle_analysis.mitigation`` (the first is Phase 20 finding 1,
Subtlety Rogue Evasion). Unlike Phase 20 it reads every cached pull through the
production reader (``collector.read_sample``, so each hit keeps its ``ref``),
covers every player and spec, and labels every aura of the dungeon skill
configuration instead of six hand-picked rogue Buffs.

    python3 -m research.phase22.mitigation_probe [--output FILE]

Knowledge (which mechanics, which auras are logged on the caster only) is in
``knowledge/dungeon-skills.json#/mitigationProbe``. Zero WCL requests.
"""
import argparse
from collections import defaultdict
import json
from pathlib import Path
from statistics import median

from battle_analysis import buffs, mechanics, mitigation, paths, replay, validator
from battle_analysis.collector import read_report, read_sample
from battle_analysis.events import Pull
from battle_analysis.pipeline import write_json

OUTPUT = Path(__file__).resolve().parent / 'mitigation-probe.json'
PHASE12_PREFIX = 'results/phase12/cache/'
REFS_PER_SIDE = 1
# Phase 22 frozen snapshot preserved the pre-Phase-23 role label on 5277 for byte-identical regression;
# current authoritative skill knowledge is in battle_analysis/skills.py and knowledge/dungeon-skills.json.
PHASE22_ROLE_SNAPSHOT = {5277: '仅时间重叠'}


def pull_refs():
    """(label, cache ref, sample) for every cached pull of the probed bosses, one per report and boss."""
    rows = []
    for sample in replay.read_json(paths.KINGS_REST_COHORT) + replay.read_json(paths.KINGS_REST_PILOT):
        rows.extend((f"{sample['id']}-{boss}", ref, sample, int(boss)) for boss, ref in sample['pulls'].items())
    for sample in replay.read_json(paths.GOLDEN_SERPENT_COHORT):
        rows.append((f"p9-team-{sample['team']:02d}-2139", sample['raw'], sample, 2139))
    for ref in sorted(ref for ref in paths.legacy_layout() if ref.startswith(PHASE12_PREFIX)):
        directory = paths.resolve(ref)
        if not (directory / 'fights.json').is_file():
            continue
        report = read_report(directory / 'fights.json')
        rows.append((f"p12-{report['code']}-2139", ref, {'code': report['code'], 'fight': report['fights'][0]['id']}, 2139))
    seen, unique = set(), []
    for label, ref, sample, boss in rows:
        if (sample['code'], boss) in seen:
            continue
        seen.add((sample['code'], boss))
        unique.append((label, ref, sample, boss))
    return unique


def spans_for(view, intervals, player, labels, party_wide):
    spans = {}
    for aura in labels:
        chosen = [interval for interval in intervals if interval['abilityID'] == aura
                  and (aura in party_wide or interval['targetID'] == player)]
        found = buffs.active_spans(chosen, window_end=view.end)
        if found:
            spans[str(aura)] = found
    return spans


def run():
    settings = replay.load_settings()
    config = replay.skill_config(settings)
    probe = settings['mitigationProbe']
    party_wide = set(probe['partyWideCasterAuras'])
    catalog = replay.load_catalog()
    encounters = mechanics.read_config()
    damage_ids = {}
    for boss, keys in probe['mechanics'].items():
        _, encounter = mechanics.encounter(encounters, int(boss))
        specs = [spec for spec in catalog[int(boss)] if spec['key'] in keys]
        damage_ids[int(boss)] = {aid for spec in specs for aid in replay.engine_rule(spec, encounter)['damageSpellIds']}
    labels = list(config.auras)
    estimates = defaultdict(list)
    pulls = []
    for label, ref, sample, boss in pull_refs():
        if boss not in damage_ids:
            continue
        view = Pull(read_sample(paths.resolve(ref), sample, boss))
        intervals = buffs.buff_intervals(
            [event for event in view.streams['buffs'] if event['abilityGameID'] in config.auras])
        hits_by_stratum = defaultdict(list)
        for hit in view.streams['damage-taken']:
            if hit['type'] == 'damage' and hit['abilityGameID'] in damage_ids[boss] and hit['targetID'] in view.party:
                hits_by_stratum[(hit['targetID'], hit['abilityGameID'], hit.get('sourceID'))].append(hit)
        pulls.append({'pull': label, 'cache': ref, 'code': sample['code'], 'fight': view.fight['id'],
                      'encounterID': boss, 'pullID': view.pull['id']})
        spans_cache = {}
        for (player, ability_id, source_id), hits in sorted(hits_by_stratum.items()):
            if player not in spans_cache:
                spans_cache[player] = spans_for(view, intervals, player, labels, party_wide)
            groups = mitigation.group_by_signature(hits, spans_cache[player])
            for aura in {int(name) for sig in groups for name in sig}:
                for pair in mitigation.paired_estimates(groups, str(aura)):
                    refs = lambda rows: [row['hit']['ref'] for row in rows[:REFS_PER_SIDE]]
                    record = {'pull': label, 'encounterID': boss, 'playerID': player,
                              'abilityID': ability_id, 'sourceID': source_id,
                              'spec': view.spec_of(player), 'baseline': [int(x) for x in pair['baseline']],
                              'baselineHits': len(pair['baselineRows']), 'focalHits': len(pair['focalRows']),
                              'baselineMitigationPct': round(100 * pair['baselineMedian'], 2),
                              'focalMitigationPct': round(100 * pair['focalMedian'], 2),
                              'impliedReductionPct': round(100 * pair['impliedReduction'], 2),
                              'baselineRefs': refs(pair['baselineRows']), 'focalRefs': refs(pair['focalRows'])}
                    validator.verify_references({'refs': record['baselineRefs'] + record['focalRefs']}, view.streams)
                    estimates[aura].append(record)
    auras = {}
    for aura, rows in sorted(estimates.items()):
        values = [row['impliedReductionPct'] for row in rows]
        by_boss = defaultdict(list)
        for row in rows:
            by_boss[str(row['encounterID'])].append(row['impliedReductionPct'])
        auras[str(aura)] = {
            'label': config.auras[aura][0], 'role': PHASE22_ROLE_SNAPSHOT.get(aura, config.auras[aura][1]),
            'specs': sorted({row['spec'] for row in rows}), 'pairs': len(rows),
            'positivePairs': sum(value > 0 for value in values), 'medianPct': round(median(values), 2),
            'minPct': min(values), 'maxPct': max(values),
            'byEncounter': {boss: {'pairs': len(items), 'medianPct': round(median(items), 2)}
                            for boss, items in sorted(by_boss.items())},
            'records': rows,
        }
    return {
        'method': ('Per (pull, player, damage ability, damage source), normal hits (hitType 1) of the probed '
                   'mechanics are grouped by the exact set of dungeon-config auras active on that player '
                   '(caster-only auras counted party-wide). Observed mitigation = 1 - (amount + absorbed) / '
                   'unmitigatedAmount. Each signature containing the focal aura is paired with the same signature '
                   'without it in the same stratum; implied = 1 - (1 - with) / (1 - without). '
                   'Conditional estimate (条件推算): unlabelled modifiers (talents, debuffs, stacking effects) are assumed equal.'),
        'applicability': {
            'pairingStratum': ['pull', 'playerID', 'abilityID', 'sourceID'],
            'hitFilter': 'hitType == 1 (normal hits) with finite positive unmitigatedAmount',
            'unestimablePairs': 'omitted when baseline median mitigation >= 1.0 (zero residual damage)',
            'absorbs': 'counted as taken damage (amount + absorbed); pure absorb shields estimate near 0%',
            'crossStratumSummary': ('auras[*] aggregates pairs across encounters and specs; consult byEncounter '
                                    'and records[*].spec before generalizing across bosses or specs'),
            'unlabelledConfounders': 'assumes unlabelled talents, debuffs, armor/versatility procs and stacking effects are equal between paired signatures',
        },
        'spanPolicy': 'battle_analysis.buffs.active_spans first_evidence (DEFAULT_KEY per source/target/aura); open spans close at pull end',
        'mechanics': {boss: sorted(ids) for boss, ids in damage_ids.items()},
        'pulls': pulls,
        'auras': auras,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--output', type=Path, default=OUTPUT)
    output = parser.parse_args().output
    result = run()
    write_json(output, result)
    print(f"{len(result['pulls'])} pulls; " + '; '.join(
        f"{row['label']} {row['positivePairs']}/{row['pairs']} median {row['medianPct']}%"
        for row in result['auras'].values()))


if __name__ == '__main__':
    main()
