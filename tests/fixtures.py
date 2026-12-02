"""Shared offline cache helpers and inline mechanic rules for micro-analysis tests."""
import json
import unittest

from battle_analysis import analyzer, paths
from battle_analysis.collector import read_sample

KR_PLUS24_SAMPLES = (
    {'id': 'team-01', 'code': '1fPnAdcbGTBJk28C', 'fight': 11},
    {'id': 'team-02', 'code': 'kbFvg7yYjaTh3zAr', 'fight': 8},
    {'id': 'team-03', 'code': 'jm7nPhK9VCx1y2tk', 'fight': 52},
    {'id': 'team-04', 'code': 'ZjgCNa2kAH7GLvrw', 'fight': 1},
    {'id': 'team-05', 'code': 'AF7PD3HBZJvGLxRY', 'fight': 6},
)

KR_PLUS24_BY_ID = {row['id']: row for row in KR_PLUS24_SAMPLES}


def read_json(path):
    return json.loads(path.read_bytes())


def kr_pull_dir(sample, boss_id):
    return paths.wcl_cache() / f"{sample['code']}-{sample['fight']}-{boss_id}-auto"


def load_kr_pull(team_id, boss_id):
    sample = KR_PLUS24_BY_ID[team_id]
    directory = kr_pull_dir(sample, boss_id)
    if not (directory / 'fights.json').is_file():
        raise unittest.SkipTest(f'Requires cached pull {directory}')
    return sample, read_sample(directory, sample, boss_id)


def rule_gilded():
    return analyzer.validate_rule({
        'name': 'Gilded Destruction',
        'sourceNpcGameIds': [136160],
        'castSpellIds': [1303267],
        'damageSpellIds': [1303267],
        'matchWindowMs': [-50, 16200],
        'pulseToleranceMs': 250,
        'absorbMatchMs': 80,
        'targetPolicy': 'group',
        'expectedDamageOffsetsMs': [i * 1000 for i in range(16)],
    })


def rule_drain():
    return analyzer.validate_rule({
        'name': 'Drain Fluids',
        'sourceNpcGameIds': [134993],
        'castSpellIds': [267618],
        'damageSpellIds': [267618],
        'matchWindowMs': [-50, 6900],
        'pulseToleranceMs': 80,
        'absorbMatchMs': 80,
        'targetPolicy': 'group',
        'responseAnalysis': {
            'castSpellIds': [31224, 1856, 58984, 642],
            'expectedDamageOffsetsMs': [0, 2000, 4000, 6000],
        },
    })


def rule_barrel():
    return analyzer.validate_rule({
        'name': 'Barrel Through',
        'sourceNpcGameIds': [269808],
        'castSpellIds': [267494],
        'damageSpellIds': [1310761, 266951],
        'matchWindowMs': [-50, 7000],
        'pulseToleranceMs': 80,
        'absorbMatchMs': 80,
        'targetPolicy': 'group',
        'responseAnalysis': {'castSpellIds': [31224, 1856, 58984, 642]},
    })


def rule_arc():
    return analyzer.validate_rule({
        'name': 'Arc Lightning',
        'sourceNpcGameIds': [269810],
        'castSpellIds': [1305810],
        'damageSpellIds': [1305810],
        'matchWindowMs': [-50, 250],
        'pulseToleranceMs': 80,
        'absorbMatchMs': 80,
        'targetPolicy': 'group',
        'responseAnalysis': {
            'castSpellIds': [23920],
            'preCastLookbackMs': 2000,
            'damageDone': {
                'damageSpellIds': [23920],
                'queryWindowMs': [-100, 300],
                'matchWindowMs': [0, 100],
                'target': 'mechanicCaster',
            },
        },
    })


def rule_quake():
    return analyzer.validate_rule({
        'name': 'Quaking Leap',
        'sourceNpcGameIds': [136976],
        'castSpellIds': [1303324],
        'damageSpellIds': [1303327],
        'matchWindowMs': [-50, 5500],
        'pulseToleranceMs': 80,
        'absorbMatchMs': 80,
        'targetPolicy': 'group',
    })


def rule_sever():
    return analyzer.validate_rule({
        'name': 'Severing Axe',
        'sourceNpcGameIds': [269811],
        'castSpellIds': [266231],
        'damageSpellIds': [266231],
        'matchWindowMs': [-50, 10000],
        'pulseToleranceMs': 80,
        'absorbMatchMs': 80,
        'targetPolicy': 'single',
    })


def rule_gust():
    return analyzer.validate_rule({
        'name': 'Serpentine Gust',
        'sourceNpcGameIds': [135322],
        'castSpellIds': [1311987],
        'damageSpellIds': [1311988],
        'matchWindowMs': [-50, 6500],
        'pulseToleranceMs': 100,
        'absorbMatchMs': 100,
        'targetPolicy': 'group',
    })
