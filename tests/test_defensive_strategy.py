import json
import unittest
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from battle_analysis import boss_discovery, boss_timeline, defensive_strategy as ds, paths, skills
from battle_analysis.events import Pull

EVENT_ROOT = '/data/reportData/report/events/data/'
PULL_ID = 'synthetic-1-1-auto'
START = 1000
STREAMS = ('casts-friendlies', 'casts-enemies', 'damage-taken', 'buffs', 'healing')
CATALOG = ds.Catalog.load()

ROGUE, PALADIN, WARRIOR, SHAMAN = 1, 2, 3, 4
PLAYERS = {ROGUE: ('Rogue', 'Subtlety'), PALADIN: ('Paladin', 'Holy'),
           WARRIOR: ('Warrior', 'Arms'), SHAMAN: ('Shaman', 'Elemental')}
GUST, SPIT = 9001, 9002          # synthetic boss damage abilities: fire (4) and physical (1)


def ev(offset, kind, source, ability, target=-1, **extra):
    return {'timestamp': START + offset, 'type': kind, 'sourceID': source, 'targetID': target,
            'abilityGameID': ability, 'fight': 1, **extra}


def make_pull(streams, *, players=PLAYERS, schools=None, end=400000):
    actors = [{'id': pid, 'gameID': pid, 'name': f'P{pid}', 'type': 'Player', 'subType': cls, 'server': 'S'}
              for pid, (cls, _) in players.items()]
    abilities = [{'gameID': ability, 'name': f'Spell {ability}', 'type': str(school)}
                 for ability, school in {GUST: 4, SPIT: 1, **(schools or {})}.items()]
    fight = {'id': 1, 'friendlyPlayers': list(players), 'friendlySpecs': [spec for _, spec in players.values()]}
    pull = {'id': 1, 'startTime': START, 'endTime': START + end}
    complete = {name: sorted(streams.get(name, []), key=lambda event: event['timestamp']) for name in STREAMS}
    normalized = {name: [{**event, 'ref': f'{name}-01.json#{EVENT_ROOT}{index}'} for index, event in enumerate(rows)]
                  for name, rows in complete.items()}
    return Pull(({'code': 'synthetic'}, fight, pull, {'actors': actors, 'abilities': abilities}, normalized))


def occurrence(key, start, hits, *, scheduled=True, index=1, end=None, phase=1):
    """Boss occurrence with damage hits ``(offset, target, ability)`` as ``boss_timeline`` writes them."""
    return {'canonicalKey': key, 'canonicalName': key.title(), 'offsetMs': start, 'endOffsetMs': end or start,
            'ref': f'{PULL_ID}/casts-enemies-01.json#{EVENT_ROOT}{index + start}', 'scheduled': scheduled,
            'occurrenceIndex': index, 'phaseIndex': phase, 'sourceClass': 'boss' if scheduled else 'co_pulled_trash',
            'status': 'completed',
            'events': [{'type': 'damage', 'ref': f'{PULL_ID}/damage-taken-01.json#{EVENT_ROOT}{n}', 'targetID': target,
                        'abilityGameID': ability, 'offsetMs': offset} for n, (offset, target, ability) in enumerate(hits)]}


def analyze(streams, occurrences=(), *, slots=None, **options):
    """Run the per-pull analysis on synthetic streams; boss hits must also exist as damage-taken events."""
    pull = make_pull(streams, **{k: v for k, v in options.items() if k in ('players', 'schools')})
    damage = {event['ref']: event for event in pull.streams['damage-taken'] if event['type'] == 'damage'}
    boss = ds.build_boss({'occurrences': list(occurrences)}, damage, set(pull.party), slots or {}, False)
    return pull, boss, ds.analyze_pull(CATALOG, pull, PULL_ID, boss, include_tanks=options.get('tanks', False))


def hit_events(offsets, target, ability=GUST, amount=1000, absorbed=0):
    return [ev(offset, 'damage', 99, ability, target, amount=amount, absorbed=absorbed) for offset in offsets]


def only(result, key, player=None):
    rows = [e for e in result['events'] if e['skillKey'] == key and (player is None or e['caster']['id'] == player)]
    return rows


class CatalogTests(unittest.TestCase):
    def test_six_categories_and_detection_semantics(self):
        categories = {skill.category for skill in CATALOG.skills}
        self.assertEqual(categories, {'personal_defensive', 'healer_cd', 'external', 'trinket', 'consumable', 'racial'})
        self.assertEqual(set(CATALOG.categories), categories)
        self.assertGreaterEqual(len(CATALOG.skills), 81)
        self.assertEqual(CATALOG.by_key['stoneform'].mode, 'aura_only')
        self.assertEqual(CATALOG.by_key['stoneform'].cast_ids, ())
        for key in ('natures_guardian', 'will_of_the_necropolis', 'preternatural_antivenom'):
            self.assertTrue(CATALOG.by_key[key].passive, key)
        for key in ('blessing_of_sacrifice', 'feint', 'soulcoiler_ritual_vessel', 'healthstone'):
            self.assertFalse(CATALOG.by_key[key].passive, key)

    def test_applicability_and_cast_id_uniqueness(self):
        keys = {skill.key for skill in CATALOG.applicable('Rogue', 'Subtlety')}
        self.assertIn('feint', keys)
        self.assertIn('stoneform', keys)             # racial: anyone
        self.assertIn('healthstone', keys)           # consumable: anyone
        self.assertNotIn('holy_bulwark', keys)
        owners = Counter(cast for skill in CATALOG.skills for cast in skill.cast_ids)
        self.assertEqual([cast for cast, count in owners.items() if count > 1], [])

    def test_retribution_paladin_applicability_excludes_holy_avenging_wrath(self):
        keys = {skill.key for skill in CATALOG.applicable('Paladin', 'Retribution')}
        self.assertEqual(CATALOG.by_key['avenging_wrath'].category, 'healer_cd')
        self.assertNotIn('avenging_wrath', keys)
        for key in ('blessing_of_protection', 'blessing_of_sacrifice', 'divine_protection_ret'):
            self.assertIn(key, keys)

    def test_unknown_category_is_rejected(self):
        document = json.loads(json.dumps(CATALOG.document))
        document['skills'][0]['category'] = 'bogus'
        with self.assertRaisesRegex(ValueError, 'Unknown defensive category'):
            ds.Catalog(document)


class ExtractionTests(unittest.TestCase):
    def test_cast_links_aura_boss_window_and_traceable_ref(self):
        # Feint cast at 10 000 ms; the aura is logged 6 ms earlier. Gust cast at 9 000, hits at 11 000 and 13 000.
        streams = {
            'casts-friendlies': [ev(10000, 'cast', ROGUE, 1966)],
            'buffs': [ev(9994, 'applybuff', ROGUE, 1966, ROGUE), ev(16000, 'removebuff', ROGUE, 1966, ROGUE)],
            'damage-taken': hit_events([11000, 13000], ROGUE, amount=2000, absorbed=500)}
        boss = [occurrence('serpentine_gust', 9000, [(11000, ROGUE, GUST), (13000, ROGUE, GUST)], end=9000)]
        _, _, result = analyze(streams, boss, slots={boss[0]['ref']: (1, 2)})
        event, = only(result, 'feint')
        self.assertEqual(event['evidenceType'], 'observed_cast_and_effect')
        self.assertEqual(event['category'], 'personal_defensive')
        self.assertEqual(event['ref'], f'{PULL_ID}/casts-friendlies-01.json#{EVENT_ROOT}0')
        self.assertEqual(event['aura']['refs'][0], f'{PULL_ID}/buffs-01.json#{EVENT_ROOT}0')
        self.assertEqual((event['aura']['startOffsetMs'], event['aura']['endOffsetMs']), (9994, 16000))
        self.assertEqual(event['aura']['endBoundary'], 'removed')
        primary = event['boss']['primary']
        self.assertEqual((primary['matchedBossAbility'], primary['cycleIndex'], primary['slotIndex'],
                          primary['slotLabel']), ('Serpentine_Gust', 1, 2, 'C1S2'))
        self.assertEqual(primary['timingOffsetMs'], {'fromBossStartMs': 1000, 'fromFirstHitMs': -1000,
                                                     'auraStartFromBossStartMs': 994})
        self.assertEqual((primary['coveredHitCount'], primary['totalHitCount']), (2, 2))
        self.assertEqual((primary['damageTakenDuringWindow'], primary['damageAbsorbedOnCoveredHits']), (4000, 1000))
        self.assertFalse(event['boss']['unmatchedToScheduledMechanic'])

    def test_use_outside_scheduled_mechanics_is_flagged_not_forced(self):
        streams = {'casts-friendlies': [ev(100000, 'cast', ROGUE, 1966)],
                   'buffs': [ev(99990, 'applybuff', ROGUE, 1966, ROGUE), ev(105000, 'removebuff', ROGUE, 1966, ROGUE)]}
        trash = occurrence('trash_slam', 100500, [], scheduled=False)
        boss = [occurrence('serpentine_gust', 9000, [], end=9000), trash]
        _, _, result = analyze(streams, boss)
        event, = only(result, 'feint')
        self.assertTrue(event['boss']['unmatchedToScheduledMechanic'])
        self.assertIsNone(event['boss']['primary'])
        self.assertEqual([row['abilityKey'] for row in event['boss']['overlappingUnscheduled']], ['trash_slam'])

    def test_instant_heal_uses_timing_window_and_links_heal_events(self):
        # Healthstone: cast then a 6262 heal; boss cast 3 s after the use falls in the -4 s ... +8 s window.
        streams = {
            'casts-friendlies': [ev(20000, 'cast', ROGUE, 6262), ev(21000, 'cast', ROGUE, 1295247)],
            'healing': [ev(20010, 'heal', ROGUE, 6262, ROGUE, amount=5000, overheal=100),
                        ev(21010, 'heal', ROGUE, 1295247, ROGUE, amount=7000)]}
        _, _, result = analyze(streams, [occurrence('serpentine_gust', 23000, [])])
        stone, = only(result, 'healthstone')
        potion, = only(result, 'silvermoon_health_potion')
        self.assertEqual((stone['category'], potion['category']), ('consumable', 'consumable'))
        self.assertEqual((stone['heal']['total'], stone['heal']['overheal']), (5000, 100))
        self.assertEqual(potion['heal']['total'], 7000)
        self.assertEqual(stone['boss']['primary']['matchKinds'], ['use_window'])
        self.assertEqual(stone['boss']['primary']['timingOffsetMs']['fromBossStartMs'], -3000)

    def test_aura_only_stoneform_dedupes_and_ignores_censored_intervals(self):
        streams = {'buffs': [
            ev(500, 'removebuff', WARRIOR, 65116, WARRIOR),          # left-censored: aura began before the log
            ev(20000, 'applybuff', WARRIOR, 65116, WARRIOR), ev(20300, 'removebuff', WARRIOR, 65116, WARRIOR),
            ev(20600, 'applybuff', WARRIOR, 65116, WARRIOR), ev(28000, 'removebuff', WARRIOR, 65116, WARRIOR),
            ev(150000, 'applybuff', WARRIOR, 65116, WARRIOR), ev(158000, 'removebuff', WARRIOR, 65116, WARRIOR)]}
        _, _, result = analyze(streams)
        uses = only(result, 'stoneform')
        self.assertEqual([use['useOffsetMs'] for use in uses], [20000, 150000])
        for use in uses:
            self.assertEqual((use['evidenceType'], use['category'], use['castLogged']),
                             ('observed_aura_only', 'racial', False))
            self.assertTrue(use['ref'].startswith(f'{PULL_ID}/buffs-01.json#'))
        self.assertEqual(uses[0]['aura']['intervalCount'], 2)

    def test_shadowmeld_cast_and_aura(self):
        streams = {'casts-friendlies': [ev(30000, 'cast', WARRIOR, 58984)],
                   'buffs': [ev(30001, 'applybuff', WARRIOR, 58984, WARRIOR), ev(33000, 'removebuff', WARRIOR, 58984, WARRIOR)]}
        _, _, result = analyze(streams)
        event, = only(result, 'shadowmeld')
        self.assertEqual((event['category'], event['evidenceType']), ('racial', 'observed_cast_and_effect'))

    def test_percent_damage_reduction_is_never_a_shield_pool(self):
        self.assertEqual(skills.absorb_kind(386208), 'percent_damage_reduction')
        streams = {
            'casts-friendlies': [ev(10000, 'cast', WARRIOR, 386208), ev(40000, 'cast', ROGUE, 5277)],
            'buffs': [ev(10001, 'applybuff', WARRIOR, 386208, WARRIOR), ev(13000, 'removebuff', WARRIOR, 386208, WARRIOR)],
            'healing': [ev(11000, 'absorbed', WARRIOR, 386208, WARRIOR, amount=800),
                        ev(12000, 'absorbed', WARRIOR, 386208, WARRIOR, amount=200)]}
        _, _, result = analyze(streams)
        stance, = only(result, 'defensive_stance')
        self.assertEqual(stance['absorb']['absorbKinds'], ['percent_damage_reduction'])
        self.assertEqual((stance['absorb']['percentDamageReductionTotal'], stance['absorb']['shieldAbsorbTotal']), (1000, 0))
        self.assertTrue(stance['percentDrAsAbsorb'])

    def test_real_shield_absorb_is_counted_as_shield(self):
        streams = {
            'casts-friendlies': [ev(10000, 'cast', ROGUE, 1291894)],       # trinket on a Rogue: universal category
            'buffs': [ev(12000, 'applybuff', ROGUE, 1307578, ROGUE), ev(30000, 'removebuff', ROGUE, 1307578, ROGUE),
                      ev(12001, 'applybuff', ROGUE, 1307578, WARRIOR), ev(30000, 'removebuff', ROGUE, 1307578, WARRIOR)],
            'healing': [ev(15000, 'absorbed', ROGUE, 1307578, WARRIOR, amount=9000)]}
        _, _, result = analyze(streams)
        event, = only(result, 'soulcoiler_ritual_vessel')
        self.assertEqual(event['category'], 'trinket')
        self.assertEqual((event['absorb']['shieldAbsorbTotal'], event['absorb']['percentDamageReductionTotal']), (9000, 0))
        self.assertEqual(event['aura']['targets'], [ROGUE, WARRIOR])      # aura 2 s after the cast: castLinkMs 2200

    def test_school_mismatch_for_blessing_of_protection_on_magic_hits(self):
        def run(hits):
            streams = {
                'casts-friendlies': [ev(10000, 'cast', PALADIN, 1022, ROGUE)],
                'buffs': [ev(10002, 'applybuff', PALADIN, 1022, ROGUE), ev(20000, 'removebuff', PALADIN, 1022, ROGUE)],
                'damage-taken': [ev(offset, 'damage', 99, ability, ROGUE, amount=1000) for offset, ability in hits]}
            boss_rows = [occurrence('mixed', 10500, [(offset, ROGUE, ability) for offset, ability in hits], end=10500)]
            _, boss, result = analyze(streams, boss_rows, slots={boss_rows[0]['ref']: (1, 0)})
            encounter = ds.new_encounter(1, 'Synthetic', 'boss', {1: 65000}, {1: {0: 0}})
            ds.add_pull(encounter, {'pullId': PULL_ID, 'durationMs': 240000, 'kill': True}, result, boss)
            profile = ds.spec_profile(encounter, 'Paladin:Holy', CATALOG, 1, 65000)
            roles = ds.role_comparison([encounter], CATALOG)
            return only(result, 'blessing_of_protection')[0], profile, roles

        magic, magic_profile, magic_roles = run([(11000, GUST)])
        self.assertTrue(magic['schoolMismatch'])
        self.assertEqual(magic['schoolLimitMask'], 1)
        self.assertFalse(magic['boss']['unmatchedToScheduledMechanic'])      # timing match is preserved
        self.assertEqual(magic['boss']['primary']['coveredHitCount'], 0)
        self.assertEqual(magic['boss']['primary']['windowHitCount'], 1)
        self.assertFalse(magic['boss']['primary']['effectiveCoverage'])
        self.assertEqual(magic_profile['cycleSlotMatrix'][0]['coverageRate'], 0.0)
        self.assertEqual(magic_profile['mechanicCoverage'][0]['playerOccurrencesWithDefensive'], 0)
        self.assertEqual(magic_roles['healer']['occurrencesWithDefensive'], 0)

        physical, phys_profile, _ = run([(11000, SPIT)])
        self.assertFalse(physical['schoolMismatch'])                         # physical hit is covered
        self.assertEqual(physical['boss']['primary']['coveredHitCount'], 1)
        self.assertEqual(phys_profile['cycleSlotMatrix'][0]['coverageRate'], 1.0)

        mixed, mixed_profile, _ = run([(11000, GUST), (12000, SPIT)])
        self.assertFalse(mixed['schoolMismatch'])
        self.assertEqual((mixed['boss']['primary']['coveredHitCount'], mixed['boss']['primary']['windowHitCount']), (1, 2))
        self.assertEqual(mixed_profile['cycleSlotMatrix'][0]['coverageRate'], 1.0)

    def test_aura_coverage_uses_the_hit_targets_intervals(self):
        streams = {
            'casts-friendlies': [ev(10000, 'cast', ROGUE, 1291894)],
            'buffs': [ev(10001, 'applybuff', ROGUE, 1307578, ROGUE),
                      ev(10500, 'removebuff', ROGUE, 1307578, ROGUE),
                      ev(10501, 'applybuff', ROGUE, 1307578, WARRIOR),
                      ev(11500, 'applybuff', ROGUE, 1307578, ROGUE),
                      ev(12000, 'removebuff', ROGUE, 1307578, ROGUE),
                      ev(18000, 'removebuff', ROGUE, 1307578, WARRIOR)],
            'damage-taken': hit_events([11000], ROGUE) + hit_events([14000], WARRIOR),
        }
        boss = [occurrence('during_gap', 10800, [(11000, ROGUE, GUST)]),
                occurrence('while_protected', 13500, [(14000, WARRIOR, GUST)])]
        _, _, result = analyze(streams, boss)
        event, = only(result, 'soulcoiler_ritual_vessel')
        match, = event['boss']['matches']
        self.assertEqual((match['abilityKey'], match['coveredHitCount']), ('while_protected', 1))
        overlap, = event['boss']['weakOverlaps']
        self.assertEqual((overlap['abilityKey'], overlap['coveredHitCount'], overlap['effectiveCoverage']),
                         ('during_gap', 0, False))

    def test_school_mismatch_survives_other_matches(self):
        streams = {
            'casts-friendlies': [ev(10000, 'cast', PALADIN, 1022, ROGUE)],
            'buffs': [ev(10001, 'applybuff', PALADIN, 1022, ROGUE), ev(19000, 'removebuff', PALADIN, 1022, ROGUE)],
            'damage-taken': hit_events([12000], ROGUE) + hit_events([14000], ROGUE, ability=9999)
                            + hit_events([16000], ROGUE, ability=SPIT),
        }
        boss_rows = [occurrence('timing_only', 10100, []),
                     occurrence('magic', 11500, [(12000, ROGUE, GUST)]),
                     occurrence('unknown_school', 13500, [(14000, ROGUE, 9999)]),
                     occurrence('physical', 15500, [(16000, ROGUE, SPIT)])]
        _, boss, result = analyze(streams, boss_rows)
        event, = only(result, 'blessing_of_protection')
        self.assertEqual(event['boss']['primary']['abilityKey'], 'physical')
        self.assertTrue(event['schoolMismatch'])
        self.assertEqual({m['abilityKey']: m['effectiveCoverage'] for m in event['boss']['matches']},
                         {'timing_only': False, 'magic': False, 'unknown_school': False, 'physical': True})
        encounter = ds.new_encounter(1, 'Synthetic', 'boss', {}, {})
        ds.add_pull(encounter, {'pullId': PULL_ID, 'durationMs': 240000, 'kill': True}, result, boss)
        profile = ds.spec_profile(encounter, 'Paladin:Holy', CATALOG, None, None)
        self.assertEqual(profile['skills'][0]['schoolMismatchUses'], 1)
        self.assertEqual({m['abilityKey']: m['coverageRate'] for m in profile['mechanicCoverage']},
                         {'timing_only': 0.0, 'magic': 0.0, 'unknown_school': 0.0, 'physical': 1.0})

    def test_orphan_aura_is_separated_from_active_uses_and_reuse_intervals(self):
        players = {SHAMAN: ('Shaman', 'Restoration')}
        streams = {
            'casts-friendlies': [ev(10000, 'cast', SHAMAN, 114052), ev(195000, 'cast', SHAMAN, 114052)],
            'buffs': [
                ev(10001, 'applybuff', SHAMAN, 114052, SHAMAN), ev(25000, 'removebuff', SHAMAN, 114052, SHAMAN),
                # Three proc-triggered auras without a cast (Deeply Rooted Elements style).
                ev(55000, 'applybuff', SHAMAN, 114052, SHAMAN), ev(61000, 'removebuff', SHAMAN, 114052, SHAMAN),
                ev(95000, 'applybuff', SHAMAN, 114052, SHAMAN), ev(101000, 'removebuff', SHAMAN, 114052, SHAMAN),
                ev(140000, 'applybuff', SHAMAN, 114052, SHAMAN), ev(146000, 'removebuff', SHAMAN, 114052, SHAMAN),
                ev(195001, 'applybuff', SHAMAN, 114052, SHAMAN), ev(210000, 'removebuff', SHAMAN, 114052, SHAMAN),
                # Stoneform is aura_only (never has a cast) and must remain an active use.
                ev(30000, 'applybuff', SHAMAN, 65116, SHAMAN), ev(38000, 'removebuff', SHAMAN, 65116, SHAMAN),
            ],
        }
        _, boss, result = analyze(streams, players=players)
        self.assertEqual([e['useOffsetMs'] for e in only(result, 'ascendance')], [10000, 195000])
        self.assertEqual(len(only(result, 'stoneform')), 1)
        self.assertEqual([e['useOffsetMs'] for e in result['orphanAuras']], [55000, 95000, 140000])
        self.assertTrue(all(e['orphanAura'] and not e['castLogged'] for e in result['orphanAuras']))
        ids = [event['eventId'] for event in result['events'] + result['orphanAuras']]
        self.assertEqual(len(set(ids)), len(ids))
        encounter = ds.new_encounter(1, 'Synthetic', 'boss', {1: 65000}, {1: {0: 0}})
        ds.add_pull(encounter, {'pullId': PULL_ID, 'durationMs': 240000, 'kill': True}, result, boss)
        profile = ds.spec_profile(encounter, 'Shaman:Restoration', CATALOG, 1, 65000)
        self.assertEqual(profile['activeUses'], 3)                           # 2 cast Ascendance + 1 Stoneform
        asc = next(row for row in profile['skills'] if row['skillKey'] == 'ascendance')
        self.assertEqual(asc['uses'], 2)
        self.assertEqual(asc['cooldownCycleAlignment']['observedReuseMs']['median'], 185000)
        self.assertEqual(profile['orphanAuraObservations']['ascendance']['observations'], 3)
        self.assertFalse(profile['orphanAuraObservations']['ascendance']['countedAsActiveUse'])

    def test_orphan_and_active_auras_share_effect_attribution_without_double_counting(self):
        streams = {
            'casts-friendlies': [ev(10000, 'cast', ROGUE, 1291894)],
            'buffs': [ev(10001, 'applybuff', ROGUE, 1307578, ROGUE), ev(30000, 'removebuff', ROGUE, 1307578, ROGUE),
                      ev(15000, 'applybuff', ROGUE, 1307578, WARRIOR), ev(21000, 'removebuff', ROGUE, 1307578, WARRIOR)],
            'healing': [ev(16000, 'absorbed', ROGUE, 1307578, WARRIOR, amount=9000),
                        ev(17000, 'absorbed', ROGUE, 1307578, ROGUE, amount=3000)],
        }
        pull, _, result = analyze(streams)
        active, = only(result, 'soulcoiler_ritual_vessel')
        orphan, = result['orphanAuras']
        self.assertEqual(active['absorb']['totalAbsorbed'], 3000)
        self.assertEqual(orphan['absorb']['totalAbsorbed'], 9000)
        self.assertEqual(orphan['absorb']['refs'], [f"{PULL_ID}/{pull.streams['healing'][0]['ref']}"])

    def test_external_caster_and_recipient_attribution(self):
        streams = {
            'casts-friendlies': [ev(10000, 'cast', PALADIN, 6940, ROGUE), ev(50000, 'cast', PALADIN, 1022, -1)],
            'buffs': [ev(10001, 'applybuff', PALADIN, 6940, ROGUE), ev(10002, 'applybuff', PALADIN, 6940, PALADIN),
                      ev(22000, 'removebuff', PALADIN, 6940, ROGUE), ev(22001, 'removebuff', PALADIN, 6940, PALADIN),
                      ev(50003, 'applybuff', PALADIN, 1022, WARRIOR), ev(60000, 'removebuff', PALADIN, 1022, WARRIOR)]}
        _, _, result = analyze(streams)
        sacrifice, = only(result, 'blessing_of_sacrifice')
        self.assertEqual(sacrifice['category'], 'external')
        self.assertEqual((sacrifice['caster']['id'], sacrifice['caster']['spec']), (PALADIN, 'Holy'))
        self.assertEqual((sacrifice['recipient']['id'], sacrifice['recipient']['spec']), (ROGUE, 'Subtlety'))
        self.assertEqual(sacrifice['recipientsBasis'], 'cast_target')
        self.assertFalse(sacrifice['selfCast'])
        # No cast target: the aura target other than the caster is the recipient.
        protection, = only(result, 'blessing_of_protection')
        self.assertEqual((protection['recipient']['id'], protection['recipientsBasis']), (WARRIOR, 'aura_targets'))

    def test_healer_cooldown_matches_party_hits_and_all_six_categories_appear(self):
        streams = {
            'casts-friendlies': [ev(10000, 'cast', PALADIN, 31821), ev(10100, 'cast', PALADIN, 498),
                                 ev(10200, 'cast', PALADIN, 6940, ROGUE), ev(10300, 'cast', PALADIN, 1295247),
                                 ev(10400, 'cast', PALADIN, 1295132)],
            'buffs': [ev(10001, 'applybuff', PALADIN, 31821, PALADIN), ev(18000, 'removebuff', PALADIN, 31821, PALADIN),
                      ev(10101, 'applybuff', PALADIN, 498, PALADIN), ev(18000, 'removebuff', PALADIN, 498, PALADIN),
                      ev(10201, 'applybuff', PALADIN, 6940, ROGUE), ev(22000, 'removebuff', PALADIN, 6940, ROGUE),
                      ev(10401, 'applybuff', PALADIN, 1295132, PALADIN), ev(40000, 'removebuff', PALADIN, 1295132, PALADIN),
                      ev(30000, 'applybuff', PALADIN, 65116, PALADIN), ev(38000, 'removebuff', PALADIN, 65116, PALADIN)],
            'healing': [ev(10310, 'heal', PALADIN, 1295247, PALADIN, amount=4000)],
            'damage-taken': hit_events([12000, 12000], ROGUE) + hit_events([12000], WARRIOR)}
        boss = [occurrence('serpentine_gust', 11000, [(12000, ROGUE, GUST), (12000, ROGUE, GUST), (12000, WARRIOR, GUST)])]
        _, _, result = analyze(streams, boss)
        aura_mastery, = only(result, 'aura_mastery')
        self.assertEqual(aura_mastery['category'], 'healer_cd')
        self.assertEqual(aura_mastery['boss']['primary']['totalHitCount'], 3)       # party-wide effect
        self.assertEqual(Counter(e['category'] for e in result['events']),
                         {'healer_cd': 1, 'personal_defensive': 1, 'external': 1, 'consumable': 2, 'racial': 1})
        potion, = only(result, 'silvermoon_health_potion')
        luster, = only(result, 'liquid_luster')
        self.assertEqual(potion['heal']['total'], 4000)
        self.assertIn('offensive', luster['caveat'])                              # Liquid Luster caveat

    def test_chained_casts_are_one_use_and_late_aura_continues_it(self):
        streams = {
            'casts-friendlies': [ev(10000, 'cast', PALADIN, 432459, ROGUE)],
            'buffs': [ev(10001, 'applybuff', PALADIN, 432496, ROGUE), ev(12400, 'applybuff', PALADIN, 432496, WARRIOR),
                      ev(30000, 'removebuff', PALADIN, 432496, ROGUE), ev(30000, 'removebuff', PALADIN, 432496, WARRIOR)]}
        _, _, result = analyze(streams)
        use, = only(result, 'holy_bulwark')
        self.assertEqual(use['aura']['intervalCount'], 2)
        self.assertFalse(use['orphanAura'])


class PassiveTests(unittest.TestCase):
    def test_passive_procs_are_observations_not_active_uses(self):
        streams = {
            'healing': [ev(50000, 'heal', SHAMAN, 31616, SHAMAN, amount=40000),
                        ev(50100, 'heal', SHAMAN, 31616, SHAMAN, amount=1000),
                        ev(90000, 'absorbed', SHAMAN, 31616, SHAMAN, amount=10)],
            'casts-friendlies': [ev(10000, 'cast', SHAMAN, 108271)],
            'buffs': [ev(10001, 'applybuff', SHAMAN, 108271, SHAMAN), ev(22000, 'removebuff', SHAMAN, 108271, SHAMAN)]}
        pull, boss, result = analyze(streams)
        self.assertEqual([e['skillKey'] for e in result['events']], ['astral_shift'])
        self.assertEqual({row['skillKey'] for row in result['passive']}, {'natures_guardian'})
        episode = result['passive'][0]
        self.assertEqual((episode['evidenceType'], episode['isPassive']), ('observed_passive_proc', True))
        self.assertEqual(episode['healTotal'], 41000)
        self.assertEqual(episode['refCount'], 2)
        encounter = ds.new_encounter(1, 'Synthetic', 'boss', {}, {})
        ds.add_pull(encounter, {'pullId': PULL_ID, 'durationMs': 400000, 'kill': True}, result, boss)
        profile = ds.spec_profile(encounter, 'Shaman:Elemental', CATALOG, None, None)
        self.assertEqual(profile['activeUses'], 1)
        self.assertEqual([row['skillKey'] for row in profile['skills']], ['astral_shift'])
        self.assertEqual(profile['passiveObservations']['natures_guardian']['episodes'], 1)
        self.assertFalse(profile['passiveObservations']['natures_guardian']['countedAsActiveUse'])

    def test_percent_dr_passive_never_counts_as_shield(self):
        streams = {'healing': [ev(7000, 'absorbed', 5, 206967, 5, amount=500)]}
        players = {5: ('DeathKnight', 'Frost')}
        _, _, result = analyze(streams, players=players)
        self.assertEqual(result['events'], [])
        episode, = result['passive']
        self.assertEqual(episode['skillKey'], 'will_of_the_necropolis')
        self.assertEqual((episode['absorbTotals']['percent_damage_reduction'], episode['absorbTotals']['shield_absorb']),
                         (500, 0))

    def test_antivenom_is_a_passive_trinket(self):
        streams = {'buffs': [ev(5000, 'applybuff', PALADIN, 1305846, PALADIN), ev(35000, 'removebuff', PALADIN, 1305846, PALADIN)],
                   'healing': [ev(6000, 'heal', PALADIN, 1305921, ROGUE, amount=3000)]}
        _, _, result = analyze(streams)
        self.assertEqual(result['events'], [])
        episode, = result['passive']
        self.assertEqual((episode['category'], episode['skillKey']), ('trinket', 'preternatural_antivenom'))

    def test_tanks_are_skipped_unless_requested(self):
        players = {7: ('DeathKnight', 'Blood'), ROGUE: ('Rogue', 'Subtlety')}
        _, _, default = analyze({}, players=players)
        _, _, tanks = analyze({}, players=players, tanks=True)
        self.assertEqual([p['id'] for p in default['players']], [ROGUE])
        self.assertEqual(default['skipped'], [{'classSpec': 'DeathKnight:Blood', 'role': 'tank'}])
        self.assertEqual([p['id'] for p in tanks['players']], [ROGUE, 7])


class AlignmentMathTests(unittest.TestCase):
    def test_cooldown_cycle_alignment(self):
        sixty_five = 65000
        two_cycles = ds.cooldown_alignment(120000, sixty_five, [130000, 131000, 129000], 240000)
        self.assertEqual((two_cycles['minCyclesBetweenUses'], two_cycles['cycleAlignedReuseMs'], two_cycles['slackMs']),
                         (2, 130000, 10000))
        self.assertEqual(two_cycles['cooldownCycles'], 1.846)
        self.assertEqual(two_cycles['observedReuseMs'], {'count': 3, 'median': 130000, 'min': 129000, 'max': 131000})
        self.assertEqual((two_cycles['observedReuseCycles'], two_cycles['nearestWholeCycles']), (2.0, 2))
        self.assertEqual(two_cycles['nominalMaxUsesInMedianPull'], 3)
        self.assertEqual(two_cycles['availabilityBetweenUses'], 'conditional_estimate')
        self.assertIn('CombatantInfo', two_cycles['availabilityBasis'])
        feint = ds.cooldown_alignment(15000, sixty_five, [28000, 37000], 240000)
        self.assertEqual((feint['minCyclesBetweenUses'], feint['nominalMaxUsesPerCycle']), (1, 4))
        potion = ds.cooldown_alignment(300000, sixty_five, [], 240000)
        self.assertEqual((potion['minCyclesBetweenUses'], potion['nominalMaxUsesInMedianPull']), (5, 1))
        self.assertIsNone(potion['observedReuseMs'])
        three_minutes = ds.cooldown_alignment(180000, sixty_five, [])
        self.assertEqual(three_minutes['minCyclesBetweenUses'], 3)           # 2.77 cycles, 15 s slack
        self.assertEqual(three_minutes['slackMs'], 15000)
        self.assertNotIn('minCyclesBetweenUses', ds.cooldown_alignment(None, sixty_five, []))

    def test_stats(self):
        self.assertIsNone(ds.stats([]))
        self.assertEqual(ds.stats([3, 1, 2, 10]), {'count': 4, 'median': 2.5, 'min': 1, 'max': 10})

    def test_matrix_and_recurring_assignments_from_synthetic_cycle(self):
        # Two pulls, one Rogue each; Feint on both Gusts of a two-slot cycle, Cloak only on the first Gust.
        encounter = ds.new_encounter(1, 'Synthetic', 'boss', {1: 65000}, {1: {0: 0, 1: 28000}})
        for number in (1, 2):
            pull_id = f'pull-{number}'
            streams = {
                'casts-friendlies': [ev(9000, 'cast', ROGUE, 1966), ev(9500, 'cast', ROGUE, 31224),
                                     ev(37000, 'cast', ROGUE, 1966)],
                'buffs': [ev(8995, 'applybuff', ROGUE, 1966, ROGUE), ev(14000, 'removebuff', ROGUE, 1966, ROGUE),
                          ev(36995, 'applybuff', ROGUE, 1966, ROGUE), ev(42000, 'removebuff', ROGUE, 1966, ROGUE),
                          ev(9501, 'applybuff', ROGUE, 31224, ROGUE), ev(14000, 'removebuff', ROGUE, 31224, ROGUE)]}
            pull = make_pull(streams, players={ROGUE: PLAYERS[ROGUE]})
            gusts = [occurrence('serpentine_gust', 8000, [(10000, ROGUE, GUST)], index=1),
                     occurrence('serpentine_gust', 36000, [(38000, ROGUE, GUST)], index=2)]
            slots = {gusts[0]['ref']: (1, 0), gusts[1]['ref']: (1, 1)}
            boss = ds.build_boss({'occurrences': gusts}, {}, set(pull.party), slots, False)
            analysis = ds.analyze_pull(CATALOG, pull, pull_id, boss)
            ds.add_pull(encounter, {'pullId': pull_id, 'durationMs': 240000, 'kill': True}, analysis, boss)
        profile = ds.spec_profile(encounter, 'Rogue:Subtlety', CATALOG, 1, 65000)
        matrix = {row['label']: row for row in profile['cycleSlotMatrix']}
        self.assertEqual(set(matrix), {'C1S0', 'C1S1'})
        self.assertEqual(matrix['C1S0']['exposures'], 2)
        self.assertEqual(matrix['C1S0']['skills']['feint'],
                         {'players': 2, 'rate': 1.0, 'eventIds': ['pull-1:1:feint:1', 'pull-2:1:feint:1']})
        self.assertEqual(matrix['C1S0']['skills']['cloak_of_shadows']['players'], 2)
        self.assertEqual(matrix['C1S1']['skills'],
                         {'feint': {'players': 2, 'rate': 1.0, 'eventIds': ['pull-1:1:feint:2', 'pull-2:1:feint:2']}})
        # The any-defensive cell lists every covering use, so the matrix traces back to events.json.
        self.assertEqual(matrix['C1S0']['eventIds'], sorted(
            matrix['C1S0']['skills']['feint']['eventIds'] + matrix['C1S0']['skills']['cloak_of_shadows']['eventIds']))
        recurring = {(row['label'], row['skillKey']) for row in profile['recurringAssignments']}
        # Exposures per row (2) are below the recurrence minimum (3), so nothing is claimed as a pattern.
        self.assertEqual(recurring, set())
        self.assertEqual(profile['pullCount'], 2)
        self.assertEqual(profile['uniquePlayerCount'], 1)
        self.assertEqual(profile['bossOccurrenceCount'], {'serpentine_gust': 4})
        mechanic, = profile['mechanicCoverage']
        self.assertEqual((mechanic['totalExposures'], mechanic['playerOccurrencesWithDefensive']), (4, 4))

    def test_slot_index_map_reads_combat_segments_and_reset_rotation(self):
        # 1) combatSegments (Melidrussa 2609 style): phases has no detectedCycle, each combatSegment has its own.
        seg_cycles = {
            'phases': [{'phaseIndex': 1, 'detectedCycle': None, 'cycleInstances': []}],
            'combatSegments': [
                {'segmentIndex': 1,
                 'detectedCycle': {'periodMs': {'median': 24267}, 'slots': [{'slotIndex': 0, 'offsetInCycleMs': {'median': 0}}]},
                 'cycleInstances': [{'pullId': PULL_ID, 'opening': [], 'cycles': [{'cycleIndex': 1, 'slots': [{'slotIndex': 0, 'ref': 'r1'}]}]}]},
                {'segmentIndex': 2,
                 'detectedCycle': {'periodMs': {'median': 24292}, 'slots': [{'slotIndex': 0, 'offsetInCycleMs': {'median': 0}}]},
                 'cycleInstances': [{'pullId': PULL_ID, 'opening': [], 'cycles': [{'cycleIndex': 1, 'slots': [{'slotIndex': 0, 'ref': 'r2'}]}]}]},
            ],
        }
        refs, periods, offsets, scope = ds._cycle_layout(seg_cycles)
        self.assertEqual(scope, 'combat_segment')
        self.assertEqual(periods, {1: 24267, 2: 24292})
        self.assertEqual(refs[PULL_ID], {'r1': (1, 0), 'r2': (1, 0)})
        occ1 = {**occurrence('hailburst', 6000, []), 'ref': 'r1', 'combatSegmentIndex': 1}
        occ2 = {**occurrence('hailburst', 80000, []), 'ref': 'r2', 'combatSegmentIndex': 2}
        boss = ds.build_boss({'occurrences': [occ1, occ2]}, {}, set(PLAYERS), refs[PULL_ID], True, segment_scope=scope)
        self.assertEqual([(o['alignment'], o['label'], o['phaseIndex']) for o in boss],
                         [('cycle', 'Seg1.C1S0', 1), ('cycle', 'Seg2.C1S0', 2)])

        # 2) resetRotation (Merektha 2125 style): fixed rotation reset across combat segments.
        t_occs = [
            {**occurrence('bite', 0, [], index=1), 'ref': 'm1', 'combatSegmentIndex': 1},
            {**occurrence('burrow', 44000, [], index=1), 'ref': 'm2', 'combatSegmentIndex': 1},
            {**occurrence('bite', 100000, [], index=2), 'ref': 'm3', 'combatSegmentIndex': 2},
            {**occurrence('burrow', 144000, [], index=2), 'ref': 'm4', 'combatSegmentIndex': 2},
        ]
        rot_cycles = {
            'phases': [{'phaseIndex': 1, 'detectedCycle': None, 'cycleInstances': []}],
            'combatSegments': [{'segmentIndex': 1, 'detectedCycle': None, 'cycleInstances': []},
                               {'segmentIndex': 2, 'detectedCycle': None, 'cycleInstances': []}],
            'resetRotation': {
                'pattern': ['bite', 'burrow'],
                'slots': [{'slotIndex': 0, 'offsetInCycleMs': {'median': 0}},
                          {'slotIndex': 1, 'offsetInCycleMs': {'median': 44000}}],
                'matches': [
                    {'pullId': PULL_ID, 'segmentIndex': 1, 'status': 'complete', 'startRef': 'm1', 'endRef': 'm2'},
                    {'pullId': PULL_ID, 'segmentIndex': 2, 'status': 'complete', 'startRef': 'm3', 'endRef': 'm4'},
                ],
            },
        }
        refs, periods, offsets, scope = ds._cycle_layout(rot_cycles, [{'pullId': PULL_ID, 'occurrences': t_occs}])
        self.assertEqual(scope, 'reset_rotation')
        self.assertEqual(periods, {1: 100000})
        self.assertEqual(refs[PULL_ID], {'m1': (1, 0), 'm2': (1, 1), 'm3': (2, 0), 'm4': (2, 1)})
        boss = ds.build_boss({'occurrences': t_occs}, {}, set(PLAYERS), refs[PULL_ID], False, segment_scope=scope)
        self.assertEqual([(o['alignment'], o['label']) for o in boss],
                         [('cycle', 'C1S0'), ('cycle', 'C1S1'), ('cycle', 'C2S0'), ('cycle', 'C2S1')])
        for occ in t_occs[2:]:
            occ['combatSegmentIndex'] = 3
            occ['offsetMs'] += 100000
        rot_cycles['resetRotation']['matches'][1]['segmentIndex'] = 3
        _, periods, _, _ = ds._cycle_layout(rot_cycles, [{'pullId': PULL_ID, 'occurrences': t_occs}])
        self.assertEqual(periods, {})                                      # two rounds apart, no one-round sample

    def test_slot_gaps_keep_round_numbers_without_inventing_a_wrap(self):
        encounter = ds.new_encounter(1, 'Synthetic', 'boss', {1: 100000}, {1: {0: 0}})
        encounter['rows'].update({
            (1, 'cycle', 1, 0, 'bite'): {'label': 'C1S0'},
            (1, 'cycle', 3, 0, 'bite'): {'label': 'C3S0'},
        })
        recurring = [{'skillKey': 'feint', 'label': label} for label in ('C1S0', 'C3S0')]
        gaps = ds._slot_gaps(encounter, recurring, 'feint', 120000, 1, 100000)
        self.assertEqual(gaps['cycleIndexes'], [1, 3])
        self.assertEqual(gaps['slotIndexes'], [0, 0])
        self.assertEqual(gaps['gapsMs'], [200000])
        self.assertEqual(gaps['nominalFits'], ['could_be_ready_under_nominal_cd'])
        self.assertIsNone(ds._slot_gaps(encounter, recurring[:1], 'feint', 120000, 1, 100000))


class OutputTests(unittest.TestCase):
    def synthetic_encounter(self):
        encounter = ds.new_encounter(1, 'Synthetic', 'boss', {1: 65000}, {1: {0: 0}})
        streams = {
            'casts-friendlies': [ev(9000, 'cast', ROGUE, 1966)],
            'buffs': [ev(8995, 'applybuff', ROGUE, 1966, ROGUE), ev(14000, 'removebuff', ROGUE, 1966, ROGUE)],
            'damage-taken': hit_events([10000], ROGUE)}
        boss_rows = [occurrence('serpentine_gust', 8000, [(10000, ROGUE, GUST)])]
        pull, boss, analysis = analyze(streams, boss_rows, slots={boss_rows[0]['ref']: (1, 0)})
        ds.add_pull(encounter, {'pullId': PULL_ID, 'durationMs': 240000, 'kill': True}, analysis, boss)
        return encounter

    def test_evidence_index_includes_supplementary_caches(self):
        encounter = self.synthetic_encounter()
        encounter['pulls'][0].update(rawDir='data/wcl/research/synthetic-1-1-auto',
                                     supplementaryDirs={'interrupts': ['data/wcl/supplementary/interrupt-export']})
        self.assertEqual(ds.build_events([encounter], ds.SKILLS_FILE)['rawDirectories'], {
            PULL_ID: 'data/wcl/research/synthetic-1-1-auto',
            'interrupt-export': 'data/wcl/supplementary/interrupt-export',
        })

    def test_outputs_are_deterministic_atomic_and_never_overwrite(self):
        with TemporaryDirectory() as folder, mock.patch.object(ds, 'load_encounter', lambda *a, **k: self.synthetic_encounter()):
            first, second = Path(folder)/'first', Path(folder)/'second'
            summary = ds.run(['boss-dir'], first)
            ds.run(['boss-dir'], second)
            self.assertEqual(sorted(path.name for path in first.iterdir()), ['events.json', 'report.md', 'summary.json'])
            for name in ('events.json', 'report.md', 'summary.json'):
                self.assertEqual((first/name).read_bytes(), (second/name).read_bytes(), name)
            self.assertTrue((first/'summary.json').read_text(encoding='utf-8').endswith('}\n'))
            self.assertEqual(summary['overall']['activeEventsByCategory']['personal_defensive'], 1)
            with self.assertRaisesRegex(ValueError, 'already exists'):
                ds.run(['boss-dir'], first)
            self.assertEqual(sorted(path.name for path in Path(folder).iterdir()), ['first', 'second'])

    def test_failed_run_leaves_no_partial_output(self):
        with TemporaryDirectory() as folder, mock.patch.object(ds, 'load_encounter', lambda *a, **k: self.synthetic_encounter()):
            target = Path(folder)/'out'
            with mock.patch.object(ds, 'render_report', side_effect=RuntimeError('boom')):
                with self.assertRaises(RuntimeError):
                    ds.run(['boss-dir'], target)
            self.assertEqual(list(Path(folder).iterdir()), [])

    def test_run_requires_an_input(self):
        with self.assertRaisesRegex(ValueError, 'boss-dir'):
            ds.run([], 'results/never-written')

    def test_manifest_selects_pulls_and_checks_encounter(self):
        with TemporaryDirectory() as folder:
            manifest = Path(folder)/'manifest.json'
            manifest.write_text(json.dumps([{'encounterId': 2139, 'bossDir': 'results/boss-2139',
                                             'pullDirs': ['data/wcl/a-1-2139-auto']}]))
            self.assertEqual(ds.read_manifest(manifest)[0]['pullDirs'], ['data/wcl/a-1-2139-auto'])
            manifest.write_text(json.dumps({'bosses': [{'encounterId': 2139}]}))
            with self.assertRaisesRegex(ValueError, 'bossDir'):
                ds.read_manifest(manifest)


class GoldenSerpentIntegrationTests(unittest.TestCase):
    """Rebuilds the boss timeline into a temporary directory, so the test never reads ``results/``."""

    @classmethod
    def setUpClass(cls):
        directories = boss_discovery.pull_directories(2139, paths.wcl_cache())
        if len(directories) < 3:
            raise unittest.SkipTest(f'Missing cached encounter 2139 pulls: {paths.wcl_cache()}')
        folder = TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.root = paths.resolve(folder.name)
        boss_timeline.run(2139, cls.root/'boss-2139', pulls=directories[:3])
        cls.first = cls.root/'first'
        cls.summary = ds.run([cls.root/'boss-2139'], cls.first)
        cls.events = json.loads((cls.first/'events.json').read_bytes())

    def test_outputs_exist_and_are_deterministic(self):
        again = self.root/'second'
        ds.run([self.root/'boss-2139'], again)
        for name in ('summary.json', 'events.json', 'report.md'):
            self.assertEqual((self.first/name).read_bytes(), (again/name).read_bytes(), name)
        self.assertEqual(self.summary['overall']['pullCount'], 3)
        self.assertEqual(set(self.summary['overall']['activeEventsByCategory']), set(CATALOG.categories))
        self.assertTrue(self.summary['overall']['activeEvents'] > 0)
        self.assertIn('Epistemic boundaries', (self.first/'report.md').read_text(encoding='utf-8'))

    def test_every_event_ref_resolves_to_a_matching_raw_event(self):
        checked = Counter()
        rows = self.events['events'] + self.events['orphanAuraObservations']
        self.assertTrue(rows)
        for row in rows:
            self.assertEqual(row['boss']['matchCount'], len(row['boss']['matches']))
            skill = CATALOG.by_key[row['skillKey']]
            expected = set(skill.cast_ids) if row['castLogged'] else set(skill.aura_ids)
            event = self.raw_event(row['ref'])
            self.assertIn(event['abilityGameID'], expected, row['eventId'])
            self.assertEqual(event['sourceID'], row['caster']['id'] if row['castLogged'] else event['sourceID'])
            for ref in row['aura']['refs'] if row['aura'] else ():
                self.assertIn(self.raw_event(ref)['abilityGameID'], skill.aura_ids)
            for ref in row['absorb']['refs']:
                raw = self.raw_event(ref)
                self.assertEqual((raw['type'], raw['sourceID']), ('absorbed', row['caster']['id']))
            for ref in row['heal']['refs']:
                self.assertEqual(self.raw_event(ref)['type'], 'heal')
            checked[row['category']] += 1
        for episode in self.events['passiveObservations']:
            self.assertTrue(CATALOG.by_key[episode['skillKey']].passive)
            for ref in episode['refs']:
                self.raw_event(ref)
        self.assertGreater(len(checked), 1)

    def raw_event(self, ref):
        directory, rest = ref.split('/', 1)
        name, pointer = rest.split('#', 1)
        self.assertTrue(pointer.startswith('/data/reportData/report/events/data/'), ref)
        page = json.loads((paths.resolve(self.events['rawDirectories'][directory])/name).read_bytes())
        row = int(pointer.rsplit('/', 1)[1])
        return page['data']['reportData']['report']['events']['data'][row]

    def test_boss_alignment_and_epistemic_flags(self):
        profiles = self.summary['encounters'][0]['specProfiles']
        self.assertTrue(profiles)
        self.assertAlmostEqual(self.summary['encounters'][0]['primaryCyclePeriodMs'], 65000, delta=200)
        for profile in profiles:
            self.assertGreater(profile['pullCount'], 0)
            self.assertEqual(set(profile['categoryBreakdown']), set(CATALOG.categories))
            labels = {row['label'] for row in profile['cycleSlotMatrix']}
            self.assertIn('C1S2', labels)                                     # first Serpentine Gust
            for row in profile['skills']:
                self.assertEqual(row['cooldownCycleAlignment']['availabilityBetweenUses'], 'conditional_estimate')
            self.assertFalse(any(info['countedAsActiveUse'] for info in profile['passiveObservations'].values()))
        for event in self.events['events']:
            self.assertFalse(CATALOG.by_key[event['skillKey']].passive)
            self.assertIs(type(event['boss']['unmatchedToScheduledMechanic']), bool)
            self.assertIn(event['evidenceType'], ds.EVIDENCE_TYPES)
            if event['absorb']['percentDamageReductionTotal']:
                self.assertEqual(event['absorb']['shieldAbsorbTotal'], 0)


if __name__ == '__main__':
    unittest.main()
