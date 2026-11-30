"""Build the Phase 19 Gilded Destruction guide companion from offline evidence."""

import argparse
import json
from pathlib import Path

from battle_analysis.cooldown import assess_timeline
from battle_analysis.pipeline import write_json


HERE = Path(__file__).resolve().parent


def cast_evidence(event):
    return {'castMs': event['msFromDazarStart'], 'rawDirectory': event['rawDirectory'],
            'eventRef': event['eventRef']}


def summarize_team(team, interval_ms):
    prepull = team['prepull']
    transition = prepull['councilToDazar']
    history_start = (prepull['continuousCastCoverageStartMsFromDazar']
                     if transition['status'] == 'cached' else 0)
    in_pull = team.get('allInPullCloakCasts')
    timeline = [cast_evidence(cast) for cast in transition['casts'] + (in_pull or [])]
    # Council casts remain context only. The adjacent transition is a validated capture.
    coverage = (history_start, team['pullDurationMs']) if in_pull is not None else None
    waves = team['rounds']
    warning_times = [wave['bossBeginCast']['msFromDazarStart'] if wave['bossBeginCast'] else None
                     for wave in waves]
    first_hit_times = [wave['firstRaidDamageMs'] for wave in waves]
    checks = assess_timeline(
        timeline if in_pull is not None else None, [0, *warning_times, *first_hit_times],
        fixed_interval_ms=interval_ms, coverage_ms=coverage,
        unmodeled_modifier=team.get('unmodeledModifier', False),
    )
    initial, *by_wave = checks['checks']

    rounds = []
    for wave, warning_scenario, hit_scenario in zip(
            waves, by_wave[:len(waves)], by_wave[len(waves):], strict=True):
        observed = [dict(cast_evidence(cast), msFromFirstDamage=cast['msFromFirstDamage'])
                    for cast in wave['observedCloakCasts']]
        rounds.append({
            'round': wave['round'],
            'bossBeginCast': wave['bossBeginCast'],
            'bossCast': wave['bossCast'],
            'firstRaidDamageMs': wave['firstRaidDamageMs'],
            'lastRaidDamageMs': wave['lastRaidDamageMs'],
            'firstRaidDamageRef': wave['firstRaidDamageRef'],
            'lifecycle': wave['lifecycle'],
            'actualAvailabilityAtFirstRaidDamage': 'unknown',
            'mechanicLinkedCastObservation': 'observed' if observed else 'none_observed',
            'observedCasts': observed,
            'linkedAuraRefs': wave['cloakBuffRefs'],
            'playerFirstDamageMs': wave.get('firstRogueDamageMs'),
            'playerFirstDamageRef': wave.get('firstRogueDamageRef'),
            'playerHitSummary': wave['rogueHitSummary'],
            'recordedPlayerDamageAmount': wave['rogueDamageAmount'],
            'fixedScenarioAtBossBeginCast': warning_scenario,
            'fixedScenarioAtFirstRaidDamage': hit_scenario,
        })
    return {
        **{key: team[key] for key in ('team', 'reportCode', 'fightId', 'pullId', 'rawDirectory',
                                     'pullDurationMs', 'keystoneLevel', 'reportRevision')},
        'continuousCastCoverageMs': coverage,
        'observedPullCasts': None if in_pull is None else [cast_evidence(cast) for cast in in_pull],
        'prepull': {
            'councilCasts': [cast_evidence(cast) for cast in prepull['council']['casts']],
            'transitionCapture': transition['status'],
            'transitionCasts': [cast_evidence(cast) for cast in transition['casts']],
            'actualAvailabilityAtPullStart': 'unknown',
            'fixedScenarioAtPullStart': initial,
        },
        'fixedScenarioContradictions': checks['conflicts'],
        'rounds': rounds,
    }


def build_input(experiment, config):
    spell_id = experiment['skillSpellId']
    skill = config.get('skills', {}).get(str(spell_id), {})
    interval_ms = skill.get('fixedIntervalMs') if config.get('referenceBuild') else None
    return {
        'encounterId': experiment['encounterId'],
        'mechanic': experiment['mechanic'],
        'mechanicSpellId': experiment['mechanicSpellId'],
        'playerSpec': experiment['playerSpec'],
        'skillSpellId': spell_id,
        'skill': experiment['skill'],
        'fixedScenario': {
            **{key: config.get(key) for key in ('patch', 'referenceBuild', 'patchMatch', 'patchSources')},
            'skillConfig': skill,
            'intervalMs': interval_ms,
            'assumptions': [
                'Single available use. The fixed timer starts at the last captured completed cast.',
                'No cooldown or charge adjustments, rate changes, resets or uncaptured casts '
                'between that cast and the checkpoint.',
                'The dated client configuration is a reference. Effective actor loadouts, '
                'cooldown changes and actual checkpoint availability are unobserved.',
            ],
        },
        'readingNotes': [
            'Times are milliseconds from pull start unless an offset is explicitly named.',
            'A mechanism-linked cast shows successful use at that observed cast time. '
            'The boss-begins-casting and first-damage scenarios check the timer at separate '
            'times. With a precast, the first-damage scenario checks the timer after that use.',
            'An elapsed fixed timer means possibly ready under the stated assumptions. '
            'A missing use does not establish whether the player could cast.',
            'A round cut short by the boss kill does not show how the missing tail would have resolved.',
        ],
        'teams': [summarize_team(team, interval_ms) for team in experiment['teams']],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--experiment', type=Path, default=HERE / 'experiment.json')
    parser.add_argument('--config', type=Path, default=HERE / 'skill-config.json')
    parser.add_argument('--output', type=Path, default=HERE / 'guide-input.json')
    args = parser.parse_args()
    if args.output.resolve() in {args.experiment.resolve(), args.config.resolve()}:
        parser.error('output must be separate from the inputs')
    experiment = json.loads(args.experiment.read_bytes())
    config = json.loads(args.config.read_bytes())
    write_json(args.output, build_input(experiment, config))


if __name__ == '__main__':
    main()
