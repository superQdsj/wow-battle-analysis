import json
import unittest

from battle_analysis import paths, survival, validator
from battle_analysis.collector import read_sample



def ev(ref, timestamp, kind, source, target, ability, **fields):
    return {
        'ref': ref,
        'timestamp': timestamp,
        'type': kind,
        'sourceID': source,
        'targetID': target,
        'abilityGameID': ability,
        **fields,
    }


def make_loaded(
    *,
    damage=None,
    healing=None,
    buffs=None,
    casts_friendlies=None,
    casts_enemies=None,
    start=100000,
    end=250000,
    party=None,
    extra_actors=None,
    abilities=None,
):
    if party is None:
        party = [
            (1, 'TankDK', 'Blood'),
            (2, 'RogueDPS', 'Subtlety'),
            (3, 'WarriorDPS', 'Arms'),
            (4, 'HolyPala', 'Holy'),
        ]
    actors = [{'id': aid, 'name': name} for aid, name, _ in party]
    actors.append({'id': 10, 'name': 'BossA'})
    actors.append({'id': 11, 'name': 'BossB'})
    if extra_actors:
        actors.extend(extra_actors)
    ability_list = [
        {'gameID': 1, 'name': 'Melee'},
        {'gameID': 1966, 'name': 'Feint'},
        {'gameID': 61999, 'name': 'Raise Ally'},
        {'gameID': 46585, 'name': 'Raise Dead'},
        {'gameID': 114556, 'name': 'Purgatory'},
        {'gameID': 116888, 'name': 'Shroud of Purgatory'},
        {'gameID': 1305810, 'name': 'Arc Lightning'},
        {'gameID': 1303327, 'name': 'Quaking Leap'},
        {'gameID': 82326, 'name': 'Holy Light'},
    ]
    if abilities:
        ability_list.extend(abilities)
    streams = {
        'casts-enemies': casts_enemies or [],
        'casts-friendlies': casts_friendlies or [],
        'damage-taken': damage or [],
        'healing': healing or [],
        'buffs': buffs or [],
    }
    fight = {
        'id': 1,
        'friendlyPlayers': [aid for aid, _, _ in party],
        'friendlySpecs': [spec for _, _, spec in party],
        'kill': True,
    }
    pull = {
        'id': 1,
        'startTime': start,
        'endTime': end,
        'kill': True,
        'enemyNPCs': [{'id': 10, 'gameID': 1001}, {'id': 11, 'gameID': 1002}],
    }
    master = {
        'actors': actors,
        'abilities': ability_list,
        'logVersion': 17,
        'gameVersion': 1,
    }
    return ({'code': 'synthetic'}, fight, pull, master, streams)


class SurvivalSyntheticTests(unittest.TestCase):
    def test_one_shot_lethal_with_battle_rez(self):
        loaded = make_loaded(
            damage=[
                ev(
                    'dmg-pre', 150000, 'damage', 10, 3, 1,
                    amount=0, absorbed=10000, hitPoints=1000000, maxHitPoints=1000000, resourceActor=2,
                ),
                ev(
                    'dmg-lethal', 152000, 'damage', 10, 3, 1305810,
                    amount=1000000, overkill=50000, mitigated=50000, unmitigatedAmount=1100000,
                    hitPoints=0, maxHitPoints=1000000, resourceActor=2, buffs='',
                ),
            ],
            casts_friendlies=[
                ev('rez-1', 155000, 'cast', 1, 3, 61999),
                ev('next-cast', 158000, 'cast', 3, 10, 1),
            ],
        )
        res = survival.analyze_survival(loaded)
        validator.verify_references(res, loaded[-1])

        self.assertEqual(res['summary']['lethalEventCount'], 1)
        self.assertEqual(res['summary']['cheatDeathCount'], 0)
        self.assertEqual(res['summary']['battleRezCount'], 1)
        self.assertEqual(res['summary']['unmatchedBattleRezCount'], 0)

        event = res['events'][0]
        self.assertEqual(event['eventType'], 'lethal_damage')
        self.assertEqual(event['evidence']['classification'], 'confirmed_lethal_damage_and_inferred_death')
        self.assertEqual(event['triggerHit']['overkill'], 50000)
        self.assertEqual(event['triggerHit']['hitPoints'], 0)
        self.assertEqual(len(event['postWindow']['battleRezCasts']), 1)
        self.assertEqual(event['postWindow']['battleRezCasts'][0]['abilityID'], 61999)
        self.assertEqual(event['postWindow']['nextPlayerCast']['ref'], 'next-cast')
        self.assertEqual(event['preWindow']['lastHpBeforeTrigger']['hpPct'], 100.0)
        self.assertTrue(event['evidence']['missingData'])

    def test_multi_source_stacked_and_death_strip_boundary_feint(self):
        loaded = make_loaded(
            damage=[
                ev(
                    'dmg-1', 198000, 'damage', 11, 2, 1,
                    amount=300000, hitPoints=600000, maxHitPoints=900000, resourceActor=2,
                    buffs='1966.',
                ),
                ev(
                    'dmg-2', 199036, 'damage', 10, 2, 1303327,
                    amount=600000, absorbed=2000, mitigated=620000, unmitigatedAmount=1252000,
                    overkill=30000, hitPoints=0, maxHitPoints=900000, resourceActor=2,
                    buffs='1966.157128.',
                ),
            ],
            buffs=[
                ev('buff-apply', 196106, 'applybuff', 2, 2, 1966),
                ev('buff-remove', 199035, 'removebuff', 2, 2, 1966),
            ],
            casts_friendlies=[
                ev('cast-feint', 196106, 'cast', 2, 2, 1966),
            ],
        )
        res = survival.analyze_survival(loaded)
        validator.verify_references(res, loaded[-1])

        self.assertEqual(res['summary']['lethalEventCount'], 1)
        event = res['events'][0]
        self.assertTrue(event['preWindow']['multiSourceStacked'])
        self.assertEqual(event['preWindow']['distinctSourceCount'], 2)
        self.assertEqual(event['preWindow']['distinctAbilityCount'], 2)
        self.assertAlmostEqual(event['triggerHit']['mitigationPct'], round(620000 / 1252000 * 100, 2))

        feints = [d for d in event['activeDefensives'] if d['abilityID'] == 1966]
        self.assertEqual(len(feints), 1)
        self.assertEqual(feints[0]['coverageEvidence'], 'snapshot_and_death_strip_boundary')
        self.assertEqual(feints[0]['castRef'], 'cast-feint')

    def test_purgatory_cheat_death_survived(self):
        loaded = make_loaded(
            damage=[
                ev(
                    'dmg-purg', 149840, 'damage', 10, 1, 1,
                    amount=973400, absorbed=1121193, mitigated=851297, unmitigatedAmount=2945890,
                    hitPoints=1, maxHitPoints=1748665, resourceActor=2, buffs='195181.',
                ),
            ],
            healing=[
                ev('abs-purg', 149840, 'absorbed', 1, 1, 114556, amount=542024, attackerID=10, extraAbilityGameID=1),
                ev('heal-1', 152162, 'heal', 4, 1, 82326, amount=60481, absorbed=582118, hitPoints=60482, maxHitPoints=1748665, resourceActor=2),
                ev('rem-shroud', 152857, 'removedebuff', 1, 1, 116888),
            ],
        )
        res = survival.analyze_survival(loaded)
        validator.verify_references(res, loaded[-1])

        self.assertEqual(res['summary']['lethalEventCount'], 0)
        self.assertEqual(res['summary']['cheatDeathCount'], 1)

        event = res['events'][0]
        self.assertEqual(event['eventType'], 'cheat_death_trigger')
        self.assertEqual(event['evidence']['classification'], 'cheat_death_triggered_survived')
        self.assertEqual(event['postWindow']['healingSummary']['totalHealingAbsorbed'], 582118)
        self.assertEqual(len(event['postWindow']['auraRemovals']), 1)
        self.assertEqual(event['postWindow']['auraRemovals'][0]['abilityID'], 116888)
        self.assertIsNone(event['postWindow']['subsequentLethalEvent'])

    def test_negative_controls_low_hp_missing_hp_wrong_resource_actor_and_raise_dead(self):
        loaded = make_loaded(
            damage=[
                # Normal low HP survival (hitPoints > 1, overkill == 0)
                ev('low-hp', 120000, 'damage', 10, 2, 1305810, amount=880000, hitPoints=20000, maxHitPoints=900000, resourceActor=2),
                # Missing HP with amount == 0 (should NOT be treated as hitPoints == 0)
                ev('missing-hp-zero', 121000, 'damage', 10, 2, 1305810, amount=0, absorbed=50000),
                # Missing HP with positive amount
                ev('missing-hp-pos', 122000, 'damage', 10, 2, 1305810, amount=10000),
                # Wrong resourceActor (enemy->player expects resourceActor==2, here it is 1)
                ev('wrong-ra', 123000, 'damage', 10, 2, 1305810, amount=50000, hitPoints=0, maxHitPoints=900000, resourceActor=1),
            ],
            casts_friendlies=[
                # Raise Dead (46585) is DK ghoul summon, NOT a battle rez
                ev('raise-dead', 125000, 'cast', 1, 1, 46585),
            ],
        )
        res = survival.analyze_survival(loaded)
        validator.verify_references(res, loaded[-1])

        self.assertEqual(res['events'], [])
        self.assertEqual(res['summary']['lethalEventCount'], 0)
        self.assertEqual(res['summary']['cheatDeathCount'], 0)
        self.assertEqual(res['summary']['battleRezCount'], 0)
        self.assertEqual(res['summary']['unmatchedBattleRezCount'], 0)
        self.assertEqual(res['summary']['hpMissingDamageCount'], 3)
        self.assertEqual(res['summary']['hpMissingPositiveDamageCount'], 2)

    def test_suspected_death_rez_only_without_lethal_damage(self):
        loaded = make_loaded(
            damage=[
                ev('non-lethal', 140000, 'damage', 10, 3, 1, amount=200000, hitPoints=500000, maxHitPoints=1000000, resourceActor=2),
            ],
            casts_friendlies=[
                ev('rez-only', 145000, 'cast', 1, 3, 61999),
            ],
        )
        res = survival.analyze_survival(loaded)
        validator.verify_references(res, loaded[-1])

        self.assertEqual(res['summary']['lethalEventCount'], 0)
        self.assertEqual(res['summary']['battleRezCount'], 1)
        self.assertEqual(res['summary']['unmatchedBattleRezCount'], 1)
        self.assertEqual(len(res['events']), 1)
        self.assertEqual(res['events'][0]['eventType'], 'suspected_death_rez_only')
        self.assertEqual(res['events'][0]['evidence']['classification'], 'suspected_death_rez_only')
        self.assertIsNone(res['events'][0]['triggerHit'])


class SurvivalOfflineCacheIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        samples = json.loads((paths.KINGS_REST_COHORT).read_bytes())
        cls.samples = {s['id']: s for s in samples}

    def _load(self, team_id, boss_id):
        sample = self.samples[team_id]
        path = paths.resolve(sample['pulls'][str(boss_id)])
        if not (path / 'fights.json').is_file():
            self.skipTest(f'Requires the offline cache {path}')
        return read_sample(path, sample, boss_id)

    def test_team02_council_2140_lethal_and_purgatory(self):
        loaded = self._load('team-02', 2140)
        res = survival.analyze_survival(loaded)
        validator.verify_references(res, loaded[-1])

        self.assertEqual(res['summary']['lethalEventCount'], 1)
        self.assertEqual(res['summary']['cheatDeathCount'], 1)
        self.assertEqual(res['summary']['battleRezCount'], 1)
        self.assertEqual(res['summary']['unmatchedBattleRezCount'], 0)

        by_type = {ev['eventType']: ev for ev in res['events']}
        lethal = by_type['lethal_damage']
        self.assertEqual(lethal['player']['name'], 'Mjtwarrior')
        self.assertEqual(lethal['triggerHit']['abilityID'], 1305810)
        self.assertGreater(lethal['triggerHit']['overkill'], 0)
        self.assertEqual(lethal['evidence']['classification'], 'confirmed_lethal_damage_and_inferred_death')
        self.assertEqual(len(lethal['postWindow']['battleRezCasts']), 1)

        purg = by_type['cheat_death_trigger']
        self.assertEqual(purg['player']['name'], 'Warme')
        self.assertEqual(purg['triggerHit']['hitPoints'], 1)
        self.assertEqual(purg['evidence']['classification'], 'cheat_death_triggered_survived')
        self.assertTrue(any(ab['abilityID'] == 114556 for ab in purg['triggerAbsorbs']))
        self.assertTrue(any(rem['abilityID'] == 116888 for rem in purg['postWindow']['auraRemovals']))

    def test_team01_dazar_2143_rogue_lethal_with_feint_boundary(self):
        loaded = self._load('team-01', 2143)
        res = survival.analyze_survival(loaded)
        validator.verify_references(res, loaded[-1])

        self.assertEqual(res['summary']['lethalEventCount'], 1)
        self.assertEqual(res['summary']['cheatDeathCount'], 0)
        self.assertEqual(res['summary']['battleRezCount'], 1)
        self.assertEqual(res['summary']['unmatchedBattleRezCount'], 0)

        lethal = res['events'][0]
        self.assertEqual(lethal['player']['name'], '等一只七影蝶')
        self.assertTrue(lethal['preWindow']['multiSourceStacked'])
        self.assertGreater(lethal['triggerHit']['mitigationPct'], 48.0)
        feints = [d for d in lethal['activeDefensives'] if d['abilityID'] == 1966]
        self.assertEqual(len(feints), 1)
        self.assertEqual(feints[0]['coverageEvidence'], 'snapshot_and_death_strip_boundary')

    def test_team03_council_2140_negative_control_low_hp_survival(self):
        loaded = self._load('team-03', 2140)
        res = survival.analyze_survival(loaded)
        validator.verify_references(res, loaded[-1])

        self.assertEqual(res['summary']['lethalEventCount'], 0)
        self.assertEqual(res['summary']['cheatDeathCount'], 0)
        self.assertEqual(res['events'], [])

    def test_cheat_death_trigger_does_not_get_death_strip_grace(self):
        loaded = make_loaded(
            damage=[
                ev(
                    'dmg-purg', 149840, 'damage', 10, 1, 1,
                    amount=973400, absorbed=1121193, mitigated=851297, unmitigatedAmount=2945890,
                    hitPoints=1, maxHitPoints=1748665, resourceActor=2, buffs='1966.',
                ),
            ],
            buffs=[
                ev('buff-apply', 148000, 'applybuff', 1, 1, 1966),
                ev('buff-remove', 149839, 'removebuff', 1, 1, 1966),
            ],
            healing=[
                ev('abs-purg', 149840, 'absorbed', 1, 1, 114556, amount=542024, attackerID=10, extraAbilityGameID=1),
            ],
        )
        res = survival.analyze_survival(loaded)
        self.assertEqual(res['summary']['cheatDeathCount'], 1)
        self.assertEqual(res['events'][0]['activeDefensives'], [])


if __name__ == '__main__':
    unittest.main()
