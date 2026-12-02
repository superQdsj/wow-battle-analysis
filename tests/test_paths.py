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

    def test_relative_paths_use_base_and_absolute_paths_stay(self):
        base = Path(self.directory.name)/'checkout'
        self.assertEqual(paths.resolve('raw', base), base/'raw')
        self.assertEqual(paths.resolve('/elsewhere/raw'), Path('/elsewhere/raw'))


if __name__ == '__main__':
    unittest.main()
