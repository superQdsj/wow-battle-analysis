"""Shared offline cache helpers for tests that read the Kings' Rest +24 pulls."""
import unittest

from battle_analysis import paths
from battle_analysis.collector import read_sample

KR_PLUS24_SAMPLES = (
    {'id': 'team-01', 'code': '1fPnAdcbGTBJk28C', 'fight': 11},
    {'id': 'team-02', 'code': 'kbFvg7yYjaTh3zAr', 'fight': 8},
    {'id': 'team-03', 'code': 'jm7nPhK9VCx1y2tk', 'fight': 52},
    {'id': 'team-04', 'code': 'ZjgCNa2kAH7GLvrw', 'fight': 1},
    {'id': 'team-05', 'code': 'AF7PD3HBZJvGLxRY', 'fight': 6},
)

KR_PLUS24_BY_ID = {row['id']: row for row in KR_PLUS24_SAMPLES}


def kr_pull_dir(sample, boss_id):
    return paths.wcl_cache() / f"{sample['code']}-{sample['fight']}-{boss_id}-auto"


def load_kr_pull(team_id, boss_id):
    sample = KR_PLUS24_BY_ID[team_id]
    directory = kr_pull_dir(sample, boss_id)
    if not (directory / 'fights.json').is_file():
        raise unittest.SkipTest(f'Requires cached pull {directory}')
    return sample, read_sample(directory, sample, boss_id)
