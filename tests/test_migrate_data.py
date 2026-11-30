import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from battle_analysis import paths
from tools import migrate_data

LEGACY = {
    'raw': 'data/wcl/AAA-1-2139-auto',
    'phase9/samples/team-03/raw': 'data/wcl/BBB-1-2139-auto',
    'results/phase12/cache/CCC-6-2139-auto': 'data/wcl/CCC-6-2139-auto',
}
REAL_RENAME = Path.rename


class Interrupted(Exception):
    pass


def failing_rename(fail_on, after=False):
    """Interrupt the n-th rename, either before it happens or right after it."""
    calls = []

    def rename(self, target):
        calls.append(self)
        if len(calls) == fail_on and not after:
            raise Interrupted
        result = REAL_RENAME(self, target)
        if len(calls) == fail_on:
            raise Interrupted
        return result
    return rename


class MigrationJournalTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.repo = Path(directory.name).resolve()
        layout = self.repo/'data-layout.json'
        layout.write_text(json.dumps({'entries': [{'legacy': k, 'canonical': v} for k, v in LEGACY.items()]}))
        for number, legacy in enumerate(LEGACY):
            folder = self.repo/legacy
            folder.mkdir(parents=True)
            (folder/'fights.json').write_text(json.dumps({'n': number}))
            (folder/'casts-friendlies-01.json').write_text('[]')
        self.original = self.snapshot()
        for patcher in (patch.object(paths, 'REPO_ROOT', self.repo), patch.object(paths, 'DATA_LAYOUT', layout),
                        patch.dict(os.environ, {'WOW_DATA_ROOT': str(self.repo/'data')})):
            patcher.start()
            self.addCleanup(patcher.stop)
        paths.legacy_layout.cache_clear()
        self.addCleanup(paths.legacy_layout.cache_clear)

    def snapshot(self):
        return {path.relative_to(self.repo).as_posix(): path.read_bytes()
                for path in self.repo.rglob('*.json') if path.name not in {'MIGRATION.json', 'data-layout.json'}}

    def migrated(self):
        return {f'{LEGACY[name.rsplit("/", 1)[0]]}/{name.rsplit("/", 1)[1]}': body
                for name, body in self.original.items()}

    def apply(self):
        with patch('builtins.print'):
            migrate_data.apply(migrate_data.plan())

    def revert(self):
        with patch('builtins.print'):
            migrate_data.revert()

    def journal(self):
        return json.loads((self.repo/'data/MIGRATION.json').read_bytes())['moves']

    def test_round_trip(self):
        self.apply()
        self.assertEqual(self.snapshot(), self.migrated())
        self.assertEqual({move['state'] for move in self.journal()}, {'moved'})
        self.assertFalse((self.repo/'results').exists())  # emptied legacy parents are pruned
        self.revert()
        self.assertEqual(self.snapshot(), self.original)
        self.assertFalse((self.repo/'data/MIGRATION.json').exists())

    def test_interrupted_apply_is_resumed_and_fully_revertible(self):
        for fail_on in (1, 2, 3):
            for after in (False, True):
                with self.subTest(fail_on=fail_on, after=after):
                    with patch.object(Path, 'rename', failing_rename(fail_on, after)), self.assertRaises(Interrupted):
                        self.apply()
                    pending = [move for move in self.journal() if move['state'] != 'moved']
                    self.assertEqual(len(pending), 1)  # the interrupted move was journaled first
                    self.apply()
                    self.assertEqual(self.snapshot(), self.migrated())
                    self.assertEqual(len(self.journal()), len(LEGACY))
                    self.revert()
                    self.assertEqual(self.snapshot(), self.original)

    def test_interrupted_revert_is_resumed(self):
        for fail_on in (1, 2, 3):
            for after in (False, True):
                with self.subTest(fail_on=fail_on, after=after):
                    self.apply()
                    with patch.object(Path, 'rename', failing_rename(fail_on, after)), self.assertRaises(Interrupted):
                        self.revert()
                    self.revert()
                    self.assertEqual(self.snapshot(), self.original)
                    self.assertFalse((self.repo/'data/MIGRATION.json').exists())

    def test_moves_missing_from_the_journal_are_adopted(self):
        self.apply()
        (self.repo/'data/MIGRATION.json').unlink()  # journal lost after an old-style crash
        self.apply()
        self.assertEqual(len(self.journal()), len(LEGACY))
        self.revert()
        self.assertEqual(self.snapshot(), self.original)

    def test_ambiguous_interruption_stops_instead_of_guessing(self):
        with patch.object(Path, 'rename', failing_rename(1, after=True)), self.assertRaises(Interrupted):
            self.apply()
        moving, = [move for move in self.journal() if move['state'] == 'moving']
        (self.repo/moving['from']).mkdir(parents=True)  # something reappeared at the legacy path
        with self.assertRaises(SystemExit):
            self.apply()


if __name__ == '__main__':
    unittest.main()
