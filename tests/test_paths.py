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


class WorktreeDataRootTests(unittest.TestCase):
    """Without ``WOW_DATA_ROOT``, a linked worktree falls back to the main worktree's ``data/``."""

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name).resolve()
        self.main = root/'main'
        (self.main/'.git'/'worktrees'/'feature').mkdir(parents=True)
        (self.main/'.git'/'worktrees'/'feature'/'commondir').write_text('../..\n')
        self.worktree = root/'feature'
        self.worktree.mkdir()
        (self.worktree/'.git').write_text(f'gitdir: {self.main}/.git/worktrees/feature\n')
        environment = patch.dict(os.environ)
        environment.start()
        self.addCleanup(environment.stop)
        os.environ.pop('WOW_DATA_ROOT', None)

    def test_linked_worktree_uses_main_data(self):
        (self.main/'data').mkdir()
        self.assertEqual(paths.main_worktree(self.worktree), self.main)
        self.assertEqual(paths.data_root(self.worktree), self.main/'data')

    def test_own_data_and_environment_take_precedence(self):
        (self.main/'data').mkdir()
        (self.worktree/'data').mkdir()
        self.assertEqual(paths.data_root(self.worktree), self.worktree/'data')
        os.environ['WOW_DATA_ROOT'] = str(self.main/'elsewhere')
        self.assertEqual(paths.data_root(self.worktree), self.main/'elsewhere')

    def test_without_any_data_stays_local(self):
        self.assertEqual(paths.data_root(self.worktree), self.worktree/'data')
        self.assertIsNone(paths.main_worktree(self.main))
        self.assertEqual(paths.data_root(self.main), self.main/'data')


if __name__ == '__main__':
    unittest.main()
