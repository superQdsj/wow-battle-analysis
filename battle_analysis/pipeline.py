"""Run collection, analysis, validation and reporting for one cohort."""
import json
from pathlib import Path

from . import aggregator, analyzer, cohort, mechanics, skill_review, validator
from .collector import PullSelectionError, WCL, cached_sample
from .guide_input import guide_input

ROOT = Path(__file__).resolve().parent.parent
FROZEN = ROOT/'phase9/cohort.json'


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')


def case_anomalies(team, evidence, rule):
    rows = []
    for wave in evidence['rounds']:
        count, expected = wave['pulseCount'], rule.get('expectedPulses')
        if not count or (expected is not None and count != expected):
            rows.append({'team':team, 'round':wave['round'], 'kind':'pulse_count',
                         'description':f'观察到 {count} 段伤害，常规段数 {expected}。' if expected
                         else '施法窗口内无可匹配伤害。',
                         'observed':count, 'expected':expected, 'bossCastRef':wave['cast']['ref']})
    for key, description, events in [
        ('unmatched_damage', '伤害记录无法唯一归入机制施法窗口。', evidence['unmatchedDamage']),
        ('unmatched_absorb', '吸收无法唯一匹配伤害记录。', evidence['unmatchedAbsorbs']),
        ('unclassified_absorb', '实际吸收已记录，技能分类与触发条件待确认。',
         evidence['unknown']['unclassifiedMechanismAbsorbs']),
    ]:
        if events:
            rows.append({'team':team, 'kind':key, 'description':f'{len(events)} 条{description}',
                         'refs':[event['ref'] for event in events]})
    return rows


def tolerance_changes(team, legacy, current):
    rows = [
        {'round':before['round'], 'at80ms':before['pulseCount'], 'at100ms':after['pulseCount']}
        for before, after in zip(legacy['rounds'], current['rounds'], strict=True)
        if before['pulseCount'] != after['pulseCount']
    ]
    before = {event['ref'] for event in legacy['unmatchedAbsorbs']}
    after = {event['ref'] for event in current['unmatchedAbsorbs']}
    if rows or before != after:
        rematched = []
        restored = before-after
        for wave in current['rounds']:
            for player in wave['players'].values():
                for item in player['absorbs']:
                    event = item['event']
                    if event['ref'] in restored:
                        rematched.append({'round':wave['round'], 'pulse':item['pulse'],
                                          'absorbRef':event['ref'], 'hitRef':item['hitRef'],
                                          'distanceMs':abs(item['deltaMs'])})
        return {'team':team, 'pulseCountChanges':rows, 'rematchedAbsorbRefs':sorted(restored),
                'rematchedAbsorbs':rematched, 'newUnmatchedAbsorbRefs':sorted(after-before)}
    return None


def process(options, destination):
    encounter_id, encounter = mechanics.encounter(mechanics.read_config(), options.encounter)
    rule = mechanics.select_mechanic(encounter, options.mechanic)
    manifest = options.manifest
    if not manifest and not options.discover:
        if encounter_id != 2139 or options.key_level != 24:
            raise ValueError('Use --manifest or --discover for a different encounter or key level')
        manifest = FROZEN
    default_manifest = manifest is not None and manifest.resolve() == FROZEN
    frozen = default_manifest and options.samples == 10
    raw_root = ROOT if default_manifest or not manifest else manifest.parent
    required = cohort.TRACKED if encounter_id == 2139 else cohort.HEALER_SPECS[options.healer]
    client = WCL()
    candidates = (cohort.load_manifest(manifest, options.samples) if manifest else
                  cohort.ranked_candidates(client, rule, options.key_level, options.cache, options.ranking_pages))
    reviews = skill_review.load_reviews(options.skill_reviews)
    used_names, version = set(), None
    samples, sample_index, anomalies, queued, checks = [], [], [], [], []
    legacy_samples, regression_samples = [], []
    changed_rounds = []
    clocks = {}
    first_streams = None
    for candidate in candidates:
        try:
            raw, loaded = cached_sample(client, candidate, encounter_id, options.cache,
                                        raw_root, options.offline)
        except PullSelectionError as error:
            if manifest:
                raise
            print(f"Skipped {candidate['code']} fight {candidate['fight']}: {error}", flush=True)
            continue
        meta, fight, pull, master, streams = loaded
        roster_error = cohort.validate_roster(loaded, options.key_level, used_names, version,
                                              required)
        if roster_error:
            message = f"{candidate['code']} fight {candidate['fight']}: {roster_error}"
            if manifest:
                raise ValueError(message)
            print(f'Skipped {message}', flush=True)
            continue
        if first_streams is None:
            first_streams = streams
            version = (master['gameVersion'], master['logVersion'])
        team = len(samples)+1
        entry = {**candidate, 'team':team}
        evidence = analyzer.analyze(loaded, encounter, rule, baseline_streams=first_streams)
        sample = aggregator.summarize_sample(entry, fight, meta, evidence, streams, rule['damageSpellIds'])
        skill_review_obs = skill_review.candidates(evidence, loaded, reviews)
        queued.append((team, skill_review_obs))
        team_issues = case_anomalies(team, evidence, rule)
        anomalies.extend(team_issues)

        if frozen:
            old_rule = {**rule, 'pulseToleranceMs':rule['phase9ToleranceMs'],
                        'absorbMatchMs':rule['phase9ToleranceMs']}
            regression_samples.append(validator.canonical(sample))
            old = analyzer.analyze(loaded, encounter, old_rule, baseline_streams=first_streams)
            legacy_samples.append(aggregator.summarize_sample(entry, fight, meta, old, streams, rule['damageSpellIds']))
            change = tolerance_changes(team, old, evidence)
            if change:
                changed_rounds.append(change)

        folder = destination/f'team-{team:02}'
        folder.mkdir()
        names = {a['gameID']:a['name'] for a in master['abilities']}
        write_json(folder/'evidence.json', evidence)
        title = f'{encounter["title"]} · {rule["name"]}'
        (folder/'matrix.md').write_text(analyzer.matrix(evidence, names, title), encoding='utf-8')
        summary_source = {key:value for key, value in sample.items() if key not in entry}
        accounting = validator.verify_accounting(evidence, streams, rule)
        for wave in sample['rounds']:
            aggregator.classify_casts(wave['rogue'])
        check = validator.verify_references(
            [evidence, summary_source, team_issues, list(skill_review_obs.values())], streams)
        checks.append({'team':team, **accounting, 'verifiedRawRefs':check})
        validator.verify_review_sources(reviews, meta, fight, streams)
        sample_index.append({'team':team, 'code':meta['code'], 'fight':fight['id'], 'pull':pull['id'],
                             'raw':str(raw.resolve()), 'matrix':f'{folder.name}/matrix.md',
                             'evidence':f'{folder.name}/evidence.json'})
        for wave in evidence['rounds']:
            clocks.setdefault(wave['round'], []).append({
                'team':team, 'pulseCount':wave['pulseCount'], 'firstMs':wave['firstMs'], 'lastMs':wave['lastMs'],
                'castMs':wave['cast']['timestamp']-evidence['startReportMs']})
        samples.append(sample)
        print(f"Team {team}: {meta['code']} fight {fight['id']} · {len(evidence['rounds'])} rounds", flush=True)
        if len(samples) == options.samples:
            break

    if len(samples) != options.samples:
        raise ValueError(f'Only {len(samples)} of {options.samples} eligible samples found')

    regression = None
    if frozen:
        old_rates, old_timing = aggregator.aggregate(legacy_samples)
        current_rates, current_timing = aggregator.aggregate(regression_samples)
        regression = validator.regression(
            validator.comparison(legacy_samples, old_rates, old_timing),
            validator.comparison(regression_samples, current_rates, current_timing),
            changed_rounds)
        write_json(destination/'regression.json', regression)

    rates, timing = aggregator.aggregate(samples)
    stats = {**validator.comparison(samples, rates, timing), 'selection':{
             'encounterID':encounter_id, 'keyLevel':options.key_level, 'healer':options.healer,
             'gameVersion':version[0], 'logVersion':version[1],
             'source':'discovery' if options.discover else 'manifest', 'samples':len(samples)},
             'rules':rule,
             'method':{'unlinkedCastLookbackMs':aggregator.CAST_LOOKBACK_MS,
                       'rogueCastBuffToleranceMs':aggregator.ROGUE_CAST_BUFF_TOLERANCE_MS,
                       'itemAbsorbIDs':aggregator.ITEM_ABSORBS, 'healerBuffIDs':aggregator.HEALER_AURAS},
             'roundClocks':clocks, 'timingByRole':aggregator.timing_distribution(timing, rates)}
    write_json(destination/'sample-index.json', sample_index)
    write_json(destination/'statistics.json', stats)
    write_json(destination/'skill-review.json', skill_review.build_queue(queued, reviews))
    write_json(destination/'anomalies.json', {'validation':checks, 'anomalies':anomalies})
    (destination/'guide-input.md').write_text(guide_input(encounter['title'], rule, stats, anomalies, regression),
                                              encoding='utf-8')
