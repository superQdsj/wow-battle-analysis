import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from battle_analysis import paths


class PathResolutionTests(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.data = Path(self.directory.name).resolve()/'data'
        environment = patch.dict(os.environ, {'WOW_DATA_ROOT': str(self.data)})
        environment.start()
        self.addCleanup(environment.stop)

    def test_data_prefix_follows_the_configured_root(self):
        self.assertEqual(paths.wcl_cache(), self.data/'wcl')
        self.assertEqual(paths.resolve('data/wcl/abc-1-2139-auto'), self.data/'wcl/abc-1-2139-auto')
        self.assertEqual(paths.display(self.data/'wcl'/'x'), 'data/wcl/x')

    def test_legacy_locations_map_through_the_layout(self):
        self.assertEqual(paths.resolve('raw'), self.data/'wcl/1fPnAdcbGTBJk28C-11-2139-auto')
        self.assertEqual(paths.resolve('phase9/samples/team-03/raw'), self.data/'wcl/GJgWMpTVHcwqkYtA-1-2139-auto')
        self.assertEqual(paths.resolve('results/phase13/cache/plus24-between-2140-2143'),
                         self.data/'wcl/supplementary/plus24-between-2140-2143')
        nested = 'results/experiments/drain-fluids/candidates.json'
        self.assertEqual(paths.resolve(nested), self.data/'experiments/drain-fluids/candidates.json')
        absolute = paths.REPO_ROOT/'results/phase12/cache/kbFvg7yYjaTh3zAr-8-2139-auto'
        self.assertEqual(paths.resolve(str(absolute)), self.data/'wcl/kbFvg7yYjaTh3zAr-8-2139-auto')

    def test_absolute_paths_from_another_checkout_map_by_legacy_location(self):
        recorded = '/elsewhere/checkout/results/phase12/cache/kbFvg7yYjaTh3zAr-8-2139-auto'
        self.assertEqual(paths.resolve(recorded), self.data/'wcl/kbFvg7yYjaTh3zAr-8-2139-auto')
        self.assertEqual(paths.resolve('/elsewhere/phase9/samples/team-03/raw/fights.json'),
                         self.data/'wcl/GJgWMpTVHcwqkYtA-1-2139-auto/fights.json')
        self.assertEqual(paths.resolve('/elsewhere/raw'), Path('/elsewhere/raw'))

    def test_existing_literal_path_wins(self):
        base = Path(self.directory.name)/'old-checkout'
        (base/'raw').mkdir(parents=True)
        self.assertEqual(paths.resolve('raw', base), base/'raw')
        self.assertEqual(paths.resolve('elsewhere', base), base/'elsewhere')

    def test_every_manifest_reference_is_in_the_layout_or_data_root(self):
        layout = paths.legacy_layout()
        references = [row['raw'] for row in json.loads(paths.GOLDEN_SERPENT_COHORT.read_bytes())]
        for manifest in (paths.KINGS_REST_PILOT, paths.KINGS_REST_COHORT):
            references += [ref for row in json.loads(manifest.read_bytes()) for ref in row['pulls'].values()]
        for reference in references:
            self.assertTrue(reference in layout or reference.startswith('data/'), reference)
        self.assertTrue(all(value.startswith('data/') for value in layout.values()))
        self.assertEqual(len(set(layout.values())), len(layout) - sum(
            entry.get('duplicate', False) for entry in json.loads(paths.DATA_LAYOUT.read_bytes())['entries']))


if __name__ == '__main__':
    unittest.main()
