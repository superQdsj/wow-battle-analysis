"""Build a review queue from mechanic-adjacent WCL events."""
from collections import defaultdict
import json
from pathlib import Path

from .skills import (AURAS, CAST_TO_AURA, CAST_TO_HEAL, CROSS_SPEC_EFFECTS,
                     PERIODIC_HEAL_AURAS, RECOVERY, SUPPORT)

DEFAULT_REVIEWS = Path(__file__).with_name('skill_reviews.json')
STATUSES = {'observed_only', 'reviewed_non_defensive', 'reviewed_defensive'}
KNOWN = AURAS.keys() | CAST_TO_AURA.keys() | CAST_TO_HEAL.keys() | set(CAST_TO_HEAL.values()) | (
    SUPPORT | RECOVERY.keys() | PERIODIC_HEAL_AURAS.keys() | CROSS_SPEC_EFFECTS.keys()
)


def load_reviews(path):
    reviews = {}
    for key, record in json.loads(path.read_bytes()).items():
        if int(key) <= 0 or record['status'] not in STATUSES or not record['note'].strip() or not record['sources']:
            raise ValueError(f'Invalid skill review for {key}')
        for source in record['sources']:
            if not isinstance(source['code'], str) or type(source['fight']) is not int or '#' not in source['ref']:
                raise ValueError(f'Invalid review source for {key}')
        reviews[int(key)] = record
    return reviews


def candidates(evidence, loaded, reviews):
    _, _, _, master, streams = loaded
    party = evidence['party']
    names = {ability['gameID']:ability['name'] for ability in master['abilities']}
    windows = [(wave['round'], evidence['startReportMs'] + wave['firstMs'],
                evidence['startReportMs'] + wave['lastMs'])
               for wave in evidence['rounds'] if wave['firstMs'] is not None]
    observations = defaultdict(dict)

    def add(event, signal, rounds):
        aid = event['abilityGameID']
        if type(aid) is not int or aid <= 0 or (aid in KNOWN and aid not in reviews):
            return
        observations[aid][event['ref']] = {
            'event':event, 'signal':signal, 'rounds':rounds,
        }

    for stem, kind, actor_key in [('casts-friendlies', 'cast', 'sourceID'),
                                  ('buffs', None, 'targetID')]:
        for event in streams[stem]:
            if event[actor_key] not in party or (kind and event['type'] != kind):
                continue
            stamp = event['timestamp']
            before = 3000 if kind else 0
            nearby = [number for number, first, last in windows if first-before <= stamp <= last]
            if nearby:
                add(event, 'nearby_cast' if kind else 'buff_event_in_damage_window', nearby)
    for wave in evidence['rounds']:
        for player in wave['players'].values():
            for row in player['absorbs']:
                add(row['event'], 'matched_mechanic_absorb', [wave['round']])
    for event in evidence['unmatchedAbsorbs']:
        add(event, 'unmatched_mechanic_absorb', [])

    return {aid:{'name':names.get(aid), 'observations':list(rows.values())}
            for aid, rows in sorted(observations.items())}


def build_queue(samples, reviews):
    by_id = defaultdict(list)
    for team, observations in samples:
        for aid, entry in observations.items():
            by_id[aid].append({'team':team, **entry})
    rows = []
    for aid, items in sorted(by_id.items()):
        decision = reviews.get(aid)
        counts = defaultdict(int)
        for item in items:
            for row in item['observations']:
                counts[row['signal']] += 1
        rows.append({'abilityID':aid,
                     'names':sorted({item['name'] for item in items if item['name']}),
                     'status':decision['status'] if decision else 'pending',
                     'decision':decision, 'signalCounts':dict(counts), 'samples':items})
    return rows
