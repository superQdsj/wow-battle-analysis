"""Structured answers to Phase 15 issues ISS-002, ISS-003, ISS-005 (and the state of ISS-019).

Everything is recomputed from the cached +24 cohort (and, for ISS-005, the
pilot pulls) through the production modules with the dungeon skill
configuration: ``analyzer.analyze`` (lifecycle, coverage, school mismatch,
response candidates), ``buffs`` and ``events``. Every row cites raw refs
relative to its pull's cache directory (``cache``). Zero WCL requests.

    python3 -m research.phase22.issue_evidence [--output FILE]

The output states observations and conditional readings separately; it does
not decide guide wording (that is Phase 23).
"""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from battle_analysis import analyzer, buffs, mechanics, paths, replay, validator
from battle_analysis.collector import read_sample
from battle_analysis.events import Pull, hit_amount
from battle_analysis.pipeline import write_json

OUTPUT = Path(__file__).resolve().parent / 'issue-evidence.json'
BOP = 1022
PHYSICAL = 1
CLOAK = 31224


class Context:
    def __init__(self):
        self.settings = replay.load_settings()
        self.config = replay.skill_config(self.settings)
        self.catalog = replay.load_catalog()
        self.encounters = mechanics.read_config()
        self.pulls = {}

    def pull(self, sample, boss):
        key = sample['id'], boss
        if key not in self.pulls:
            ref = sample['pulls'][str(boss)]
            self.pulls[key] = (ref, read_sample(paths.resolve(ref), sample, boss))
        return self.pulls[key]

    def evidence(self, loaded, boss, mechanic, **overrides):
        _, encounter = mechanics.encounter(self.encounters, boss)
        spec = {**next(spec for spec in self.catalog[boss] if spec['key'] == mechanic), **overrides}
        return analyzer.analyze(loaded, encounter, replay.engine_rule(spec, encounter), skill_config=self.config)


def samples(manifest):
    return replay.read_json(manifest)


def iss005(ctx):
    """Blessing of Protection: which hits landed inside each interval, by school and outcome."""
    intervals = []
    for manifest in (paths.KINGS_REST_COHORT, paths.KINGS_REST_PILOT):
        for sample in samples(manifest):
            for boss in map(int, sample['pulls']):
                ref, loaded = ctx.pull(sample, boss)
                view = Pull(loaded)
                for interval in buffs.buff_intervals(view.party_buffs()):
                    if interval['abilityID'] != BOP:
                        continue
                    cast = analyzer.link_cast_to_interval(interval, view.casts_by_source(), ctx.config.cast_to_aura)
                    groups = defaultdict(list)
                    for hit in view.streams['damage-taken']:
                        if (hit['type'] == 'damage' and hit['targetID'] == interval['targetID']
                                and buffs.covers(interval, hit) not in buffs.NOT_CONFIRMED):
                            groups[hit['abilityGameID']].append(hit)
                    rows = []
                    for ability, hits in groups.items():
                        school = view.schools.get(ability)
                        inherited = ability in ctx.config.inherited_school_abilities
                        rows.append({'abilityID': ability, 'ability': view.names.get(ability), 'school': school,
                                     'schoolClass': ('inherited_from_source' if inherited else 'unknown' if not school
                                                     else 'physical' if school & PHYSICAL else 'non_physical'),
                                     'hits': len(hits), 'zeroDamageHits': sum(hit_amount(h) == 0 for h in hits),
                                     'damage': sum(hit_amount(h) for h in hits), 'hitRefs': [h['ref'] for h in hits]})
                    validator.verify_references(rows, view.streams)
                    intervals.append({
                        'manifest': manifest.name, 'team': sample['id'], 'encounterID': boss, 'cache': ref,
                        'casterSpec': view.spec_of(interval['sourceID']), 'targetSpec': view.spec_of(interval['targetID']),
                        'startMs': view.offset(interval['start']), 'endMs': view.offset(interval['end']),
                        'boundary': buffs.boundaries(interval), 'castRef': cast['ref'] if cast else None,
                        'buffRefs': [event['ref'] for event in interval['events']], 'hitsByAbility': rows})
    totals = Counter()
    for item in intervals:
        for row in item['hitsByAbility']:
            totals[row['schoolClass'], 'hits'] += row['hits']
            totals[row['schoolClass'], 'zeroDamageHits'] += row['zeroDamageHits']
    # Engine result after the school-limit fix: rounds where BoP overlaps mechanic hits of another school.
    mismatches = []
    for sample in samples(paths.KINGS_REST_COHORT):
        for boss, mechanic in ((2139, 'gust'), (2139, 'spit'), (2140, 'arc'), (2143, 'gilded')):
            ref, loaded = ctx.pull(sample, boss)
            evidence = ctx.evidence(loaded, boss, mechanic)
            for round_data in evidence['rounds']:
                for player, data in round_data['players'].items():
                    for row in data.get('schoolMismatch', []):
                        if row['abilityID'] == BOP:
                            mismatches.append({'team': sample['id'], 'encounterID': boss, 'mechanic': mechanic,
                                               'round': round_data['round'], 'cache': ref,
                                               'targetSpec': evidence['party'][int(player)]['spec'],
                                               'pulses': [hit['pulse'] for hit in row['hits']],
                                               'hitSchools': sorted({hit['hitSchool'] for hit in row['hits']}),
                                               'hitRefs': [hit['hitRef'] for hit in row['hits']]})
    dazar = [{key: item[key] for key in ('team', 'casterSpec', 'targetSpec', 'startMs', 'endMs', 'boundary', 'castRef')}
             | {'hits': {row['ability']: f"{row['zeroDamageHits']}/{row['hits']} zero" for row in item['hitsByAbility']}}
             for item in intervals if item['encounterID'] == 2143 and item['manifest'] == paths.KINGS_REST_COHORT.name]
    return {
        'question': 'Is Blessing of Protection credited for magic mechanics, and were the Dazar casts missed?',
        'answer': {
            'observed': (f"{len(intervals)} BoP intervals (cohort + pilot). Physical hits inside them: "
                         f"{totals['physical', 'zeroDamageHits']}/{totals['physical', 'hits']} dealt 0 damage. "
                         f"Non-physical hits: {totals['non_physical', 'zeroDamageHits']}/{totals['non_physical', 'hits']} "
                         f"dealt 0 damage. Blessing of Sacrifice transfers under BoP (school inherited): "
                         f"{totals['inherited_from_source', 'zeroDamageHits']}/{totals['inherited_from_source', 'hits']} zero."),
            'engine': (f"Since the Phase 22 school-limit fix the engine no longer counts BoP as coverage for magic hits; "
                       f"{len(mismatches)} cohort player-rounds keep the overlap as schoolMismatch."),
            'dazar': (f"{len(dazar)} BoP casts on Dazar in the +24 cohort, each with its cast ref; only team-05's covered "
                      "mechanic hits (Impaling Spear, Quaking Leap: physical, 0 damage). Bleed removal cannot be checked: "
                      "the cohort caches have no debuff stream (ISS-018)."),
            'unknown': 'Why BoP was cast when no physical damage followed (team-01, team-02 Dazar) is not observable.',
        },
        'totalsBySchoolClass': {f'{key[0]}.{key[1]}': value for key, value in sorted(totals.items())},
        'engineSchoolMismatch': mismatches,
        'dazarCasts': dazar,
        'intervals': intervals,
    }


def iss002(ctx):
    """Gilded Destruction: round lifecycle and per-player ticks against the ticks due before the kill."""
    rounds = []
    for sample in samples(paths.KINGS_REST_COHORT):
        ref, loaded = ctx.pull(sample, 2143)
        evidence = ctx.evidence(loaded, 2143, 'gilded')
        for round_data in evidence['rounds']:
            life = round_data['lifecycle']
            due = life['expectedPulsesBeforeBossEnd']
            players = []
            for player, data in round_data['players'].items():
                summary = data['hitSummary']
                immune = [row for row in summary['zeroUnabsorbedHits'] if row['hitType'] == 0]
                cloak = [row for row in data['incoming'] if row['abilityID'] == CLOAK]
                observed = summary['totalHits']
                state = ('all_due_ticks_observed' if observed == due
                         else 'fewer_ticks_than_due' if observed < due else 'more_hits_than_due')
                players.append({'spec': evidence['party'][int(player)]['spec'], 'observedHits': observed,
                                'dueBeforeBossEnd': due, 'state': state,
                                'immuneHits': [row['ref'] for row in immune],
                                'cloakCoverage': bool(cloak),
                                'firstHitRef': data['incoming'][0]['hitCoverage'][0]['hitRef'] if data['incoming'] and data['incoming'][0]['hitCoverage'] else None})
            rounds.append({'team': sample['id'], 'round': round_data['round'], 'cache': ref,
                           'castRef': round_data['cast']['ref'], 'castMs': round_data['cast']['timestamp'] - evidence['startReportMs'],
                           'completeness': life['completeness'], 'msCastToBossEnd': life['msCastToBossEnd'],
                           'expectedPulses': life['expectedPulses'], 'expectedPulsesBeforeBossEnd': due,
                           'observedPulses': life['observedPulses'], 'players': players})
    truncated = [row for row in rounds if row['completeness'] != 'complete']
    short = Counter((row['completeness'], player['spec'], player['cloakCoverage'])
                    for row in rounds for player in row['players'] if player['state'] == 'fewer_ticks_than_due')
    full_in_truncated = [(row, player) for row in truncated for player in row['players']
                         if player['state'] == 'all_due_ticks_observed' and (player['cloakCoverage'] or player['immuneHits'])]
    return {
        'question': 'Are boss-kill-truncated Gilded rounds separated from complete rounds, per round and per player?',
        'status': ('Round level already solved in Phase 17 (analyzer.round_lifecycle, production since 7b896e3); '
                   'Phase 22 adds the per-player comparison with the ticks due before the kill.'),
        'answer': {
            'observed': (f"{len(rounds)} rounds, {len(truncated)} truncated by the boss kill: "
                         + '; '.join(f"{row['team']} R{row['round']} cast {row['msCastToBossEnd']} ms before the kill, "
                                     f"{row['expectedPulsesBeforeBossEnd']}/{row['expectedPulses']} ticks due"
                                     for row in truncated) + '. '
                        'Player-rounds with fewer ticks than due, by (round state, spec, Cloak coverage): '
                        + ', '.join(f'{state} / {spec} / {"Cloak" if cloak else "no Cloak"} ×{count}'
                                    for (state, spec, cloak), count in sorted(short.items())) + '. '
                        'Cloak or immune first hit in a truncated round with every due tick observed: '
                        + ('; '.join(f"{row['team']} R{row['round']} {player['spec']} "
                                     f"({player['observedHits']}/{player['dueBeforeBossEnd']} due)"
                                     for row, player in full_in_truncated) or 'none') + '.'),
            'reading': ('In a truncated round a player who took all ticks due before the kill is not evidence of '
                        'immunity; only a player with fewer ticks than due (and an immune first hit) is. '
                        'team-04 R6 had 1 tick due, so the Subtlety Cloak there cannot show DoT prevention.'),
        },
        'rounds': rounds,
    }


def response_rounds(ctx, boss, mechanic):
    rows = []
    for sample in samples(paths.KINGS_REST_COHORT):
        ref, loaded = ctx.pull(sample, boss)
        evidence = ctx.evidence(loaded, boss, mechanic)
        party = evidence['party']
        for round_data in evidence['rounds']:
            window = round_data['responseAnalysis']
            rows.append({'team': sample['id'], 'round': round_data['round'], 'cache': ref,
                         'bossCastRef': window['bossCastRef'],
                         'targetSpecs': [party[target]['spec'] for target in window['bossCastTargetIDs']],
                         'pulses': round_data['pulseCount'], 'observedPositivePulses': window['observedPositivePulses'],
                         'truncatedByBossEndMs': window['truncatedByBossEndMs'],
                         'expectedOffsetsAfterBossEndMs': window['expectedDamageOffsetsAfterBossEndMs'],
                         'candidates': [{'spell': row['abilityName'], 'spellID': row['playerCast']['abilityGameID'],
                                         'spec': party[row['playerCast']['sourceID']]['spec'],
                                         'msFromMechanicCast': row['msFromMechanicCompletion'],
                                         'classification': row['classification'],
                                         'targetEvidence': row['targetEvidence'],
                                         'castRef': row['playerCast']['ref']}
                                        for row in window['candidates']]})
    return rows


def iss003(ctx):
    drain = response_rounds(ctx, 2142, 'drain')
    barrel = response_rounds(ctx, 2140, 'barrel')
    # Drain Fluids casts carry no target; a candidate is the targeted player when it took the round's damage.
    on_target = [(row, cand) for row in drain for cand in row['candidates'] if cand['targetEvidence'] != 'none']
    by_spell = Counter((cand['spell'], cand['classification'], row['observedPositivePulses']) for row, cand in on_target)
    own = lambda row: any(cand['targetEvidence'] != 'none' for cand in row['candidates'])
    table = Counter((row['observedPositivePulses'], own(row)) for row in drain)
    lone = [row for row in drain if row['observedPositivePulses'] == 1 and not own(row)]
    zero = [row for row in barrel if row['pulses'] == 0]
    drop = {1856, 58984}
    return {
        'question': 'Does the engine see casts that cancel a mechanic without any damage event?',
        'status': ('Drain Fluids: solved in Phase 16 (responses module, production responseRounds). '
                   'Barrel Through: Phase 22 enables the same module (knowledge only, 4e09766). '
                   'Arc Lightning Spell Reflection: Phase 16 damage_done and Phase 19 (outside this file).'),
        'answer': {
            'drainObserved': (f"{len(drain)} Drain Fluids rounds; {len(on_target)} target-own response casts. "
                              'By (spell, classification, positive pulses on the round): '
                              + ', '.join(f'{spell} / {kind} / {pulses} ×{count}'
                                          for (spell, kind, pulses), count in sorted(by_spell.items())) + '. '
                              'Rounds by (positive pulses, target-own cast): '
                              + ', '.join(f'{pulses} pulses / {"cast" if cast else "no cast"} ×{count}'
                                          for (pulses, cast), count in sorted(table.items()))
                              + '. One-pulse rounds without a cast: '
                              + ('; '.join(f"{row['team']} R{row['round']} ({len(row['expectedOffsetsAfterBossEndMs'])} "
                                           f"expected ticks after the boss kill)" for row in lone) or 'none') + '.'),
            'barrelObserved': (f"{len(barrel)} Barrel Through rounds, {len(zero)} without any hit: "
                               + '; '.join(f"{row['team']} R{row['round']} "
                                           + (', '.join(f"{c['spell']} ({c['spec']}, +{c['msFromMechanicCast']} ms)" for c in row['candidates']) or 'no candidate')
                                           for row in zero)
                               + f". Rounds with hits containing Vanish or Shadowmeld: "
                               f"{sum(any(c['spellID'] in drop for c in row['candidates']) for row in barrel if row['pulses'])}."),
            'reading': ('Barrel Through: a drop-threat cast inside the window coincides with 2 of 5 zero-hit rounds and '
                        'with no hit round. This is consistent with cancellation but not proof: the preview cast has '
                        'no target, so the charged player is unknown, and 3 zero-hit rounds have no candidate.'),
        },
        'drainFluids': drain,
        'barrelThrough': barrel,
    }


def iss019(ctx):
    """Current segmentation tolerances and the four rounds named by ISS-019."""
    named = [('team-04', 2143, 'gilded', 4), ('team-04', 2139, 'spit', 7), ('team-04', 2140, 'arc', 8),
             ('team-02', 2143, 'hunting', 5)]
    cohort = {sample['id']: sample for sample in samples(paths.KINGS_REST_COHORT)}
    rows = []
    for team, boss, mechanic, number in named:
        ref, loaded = ctx.pull(cohort[team], boss)
        spec = next(spec for spec in ctx.catalog[boss] if spec['key'] == mechanic)
        current = spec.get('pulseToleranceMs', 80)
        counts = {}
        for tolerance in sorted({current, 80, 100}):
            evidence = ctx.evidence(loaded, boss, mechanic, pulseToleranceMs=tolerance)
            counts[str(tolerance)] = evidence['rounds'][number - 1]['pulseCount']
        rows.append({'team': team, 'encounterID': boss, 'mechanic': mechanic, 'round': number, 'cache': ref,
                     'currentToleranceMs': current, 'pulseCountByToleranceMs': counts})
    return {
        'question': 'Are pulse segmentation tolerances still split between 80 and 100 ms?',
        'status': ('Partly addressed before Phase 22: Gilded Destruction uses 250 ms with expected offsets (Phase 17/19); '
                   'Serpentine Gust uses 100 ms in main.py; other dungeon mechanics keep 80 ms and absorb matching 80 ms. '
                   'Phase 22 does not change tolerances (it would rewrite frozen research references); see report.'),
        'rounds': rows,
    }


def run():
    ctx = Context()
    return {'ISS-002': iss002(ctx), 'ISS-003': iss003(ctx), 'ISS-005': iss005(ctx), 'ISS-019': iss019(ctx)}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--output', type=Path, default=OUTPUT)
    output = parser.parse_args().output
    result = run()
    write_json(output, result)
    for issue, body in result.items():
        print(issue, json.dumps(body.get('answer', body.get('rounds')), ensure_ascii=False)[:900])


if __name__ == '__main__':
    main()
